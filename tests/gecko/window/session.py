"""A private headless Sway with a temporary home, and real Wayland input for it."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time

PROBE = Path(sys.argv[1]).resolve()
APP_ID = "foxcult-gecko-test"


def wait(what, check, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.1)
    raise SystemExit(f"FAIL {what}\n--- output\n{log.read_text()[-3000:]}")


def descendants(pid):
    found = []
    for task in Path(f"/proc/{pid}/task").glob("*/children"):
        for child in task.read_text().split():
            found += [int(child), *descendants(child)]
    return found


def status(pid):
    text = Path(f"/proc/{pid}/status").read_text()
    return dict(line.split(":\t", 1) for line in text.splitlines() if ":\t" in line)


def sway(*command):
    return json.loads(subprocess.run(["swaymsg", "-r", *command], env=env, check=True,
                                     capture_output=True, text=True).stdout)


def windows():
    found, todo = [], [sway("-t", "get_tree")]
    while todo:
        node = todo.pop()
        todo += node["nodes"] + node["floating_nodes"]
        if node.get("pid") and node["type"] != "root":
            found.append(node)
    return found


class Pointer:
    """A mouse for headless Sway, which has none, over wlr-virtual-pointer-unstable-v1."""

    def __init__(self):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.connect(str(runtime / env["WAYLAND_DISPLAY"]))
        self.send(1, 1, "I", 2)  # wl_display.get_registry
        self.send(1, 0, "I", 3)  # wl_display.sync
        data = b""
        while not (found := re.search(rb"zwlr_virtual_pointer_manager_v1\0", data)):
            data += self.socket.recv(65536)
        name = struct.unpack_from("I", data, found.start() - 8)[0]
        interface = b"zwlr_virtual_pointer_manager_v1\0"
        self.send(2, 0, f"II{len(interface)}sII", name, len(interface), interface, 1, 4)
        self.send(4, 0, "II", 0, 5)  # create_virtual_pointer on the default seat

    def send(self, target, opcode, layout, *values):
        body = struct.pack("=" + layout, *values)
        self.socket.sendall(struct.pack("=II", target, (len(body) + 8) << 16 | opcode) + body)

    def event(self, opcode, layout, *values):
        self.send(5, opcode, "I" + layout, int(time.monotonic() * 1000) & 0xFFFFFFFF, *values)
        self.send(5, 4, "")  # frame
        time.sleep(0.1)

    def move(self, x, y):
        self.event(1, "IIII", x, y, 1200, 800)

    def click(self, x, y):
        self.move(x, y)
        self.event(2, "II", 0x110, 1)
        self.event(2, "II", 0x110, 0)

    def wheel(self, clicks):
        self.event(7, "Iii", 0, clicks * 15 * 256, clicks)


def keys(*arguments):
    # Let the window notice this keyboard's layout before typing, and handle the keys before the
    # keyboard goes: Qt matches shortcuts against the current layout.
    subprocess.run(["wtype", "-s", "300", *arguments, "-s", "300"], env=env, check=True)


def pixels(name):
    image = home / f"{name}.ppm"
    subprocess.run(["grim", "-t", "ppm", image], env=env, check=True)
    if SHOTS:
        subprocess.run(["grim", SHOTS / f"{name}.png"], env=env, check=True)
    data = image.read_bytes()
    header = re.match(rb"P6\s+(\d+)\s+\d+\s+255\s", data)
    width, start = int(header[1]), header.end()

    def at(x, y):
        offset = start + (y * width + x) * 3
        return tuple(data[offset:offset + 3])
    return at


def near(a, b):
    return all(abs(x - y) < 6 for x, y in zip(a, b))


def tab(pattern):
    """Match the newest tab state."""
    lines = [line for line in log.read_text().splitlines() if line.startswith("tab ")]
    return bool(lines) and re.fullmatch(f"tab {pattern}", lines[-1])


@contextmanager
def session(*arguments, shots=None, preferences="", command=None, app_id=APP_ID, scale=1,
            environment=None):
    """Run the test window, or another command, with these arguments and yield its process."""
    global home, runtime, log, env, SHOTS, pointer
    SHOTS = shots
    with tempfile.TemporaryDirectory(prefix="foxcult-gecko-") as scratch:
        home = Path(scratch)
        runtime = home / "runtime"
        runtime.mkdir(mode=0o700)
        log = home / "log"
        # EmbedLite keeps the profile in .mozilla below the directory it is given.
        (home / "profile/.mozilla").mkdir(parents=True)
        (home / "profile/.mozilla/user.js").write_text(preferences)
        config = home / "sway"
        config.write_text(
            f"output HEADLESS-1 resolution {scale * 1200}x{scale * 800} position 0 0 scale {scale}\n"
            "default_border none\ndefault_floating_border none\nfocus_follows_mouse no\n"
            f'for_window [app_id="{app_id}"] floating enable, resize set 800 520, '
            "move absolute position 0 0\n")
        env = {key: value for key, value in os.environ.items()
               if key not in ("DISPLAY", "WAYLAND_DISPLAY", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE")
               and not key.startswith(("MOZ_", "PULSE_", "PIPEWIRE_"))}
        env.update(HOME=str(home), XDG_RUNTIME_DIR=str(runtime), XDG_CONFIG_HOME=str(home / "config"),
                   XDG_CACHE_HOME=str(home / "cache"), SWAYSOCK=str(runtime / "sway.sock"),
                   WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1",
                   DBUS_SESSION_BUS_ADDRESS="disabled:", QT_QPA_PLATFORM="wayland",
                   # Omarchy's Qt theme sets the font size, on which the places to click depend.
                   QT_QPA_PLATFORMTHEME="qtengine")
        env.update(environment or {})
        compositor = subprocess.Popen(["sway", "-c", config], env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        browser = keyboard = None
        if not command:
            env["LD_LIBRARY_PATH"] = str(PROBE / "engine")
            command = [PROBE / "window/gecko-window", PROBE / "engine", home / "profile"]
        try:
            end = time.monotonic() + 10
            while not (runtime / "sway.sock").exists() or not list(runtime.glob("wayland-?")):
                assert time.monotonic() < end, "sway did not start"
                time.sleep(0.1)
            env["WAYLAND_DISPLAY"] = next(runtime.glob("wayland-?")).name
            pointer = Pointer()
            # Headless Sway has no keyboard of its own. Without this one the window is inactive
            # between calls to keys().
            keyboard = subprocess.Popen(["wtype", "-s", "3600000"], env=env)
            with log.open("w") as output:
                browser = subprocess.Popen(
                    [*command, *arguments],
                    env=env, stdout=output, stderr=output)
            yield browser
        finally:
            if SHOTS and log.exists():
                (SHOTS / "log.txt").write_text(log.read_text())
            for process in (browser, keyboard, compositor):
                if process and process.poll() is None:
                    process.kill()
                    process.wait()
