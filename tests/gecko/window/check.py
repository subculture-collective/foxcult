#!/usr/bin/env python3
"""Drive the Gecko test window in a private headless Sway with real Wayland input."""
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

HERE = Path(__file__).resolve().parent
PROBE = Path(sys.argv[1]).resolve()
SHOTS = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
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
    # Headless Sway has no keyboard until wtype adds one. Let Qt notice it before typing.
    subprocess.run(["wtype", "-s", "300", *arguments], env=env, check=True)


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


with tempfile.TemporaryDirectory(prefix="foxcult-gecko-") as scratch:
    home = Path(scratch)
    runtime = home / "runtime"
    runtime.mkdir(mode=0o700)
    log = home / "log"
    config = home / "sway"
    config.write_text(
        "output HEADLESS-1 resolution 1200x800 position 0 0\n"
        "default_border none\ndefault_floating_border none\nfocus_follows_mouse no\n"
        f'for_window [app_id="{APP_ID}"] floating enable, resize set 800 520, '
        "move absolute position 0 0\n")
    env = {key: value for key, value in os.environ.items()
           if key not in ("DISPLAY", "WAYLAND_DISPLAY", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE")
           and not key.startswith("MOZ_")}
    env.update(HOME=str(home), XDG_RUNTIME_DIR=str(runtime), XDG_CONFIG_HOME=str(home / "config"),
               XDG_CACHE_HOME=str(home / "cache"), SWAYSOCK=str(runtime / "sway.sock"),
               WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1",
               DBUS_SESSION_BUS_ADDRESS="disabled:", QT_QPA_PLATFORM="wayland",
               LD_LIBRARY_PATH=str(PROBE / "engine"))
    compositor = subprocess.Popen(["sway", "-c", config], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = None
    try:
        end = time.monotonic() + 10
        while not (runtime / "sway.sock").exists() or not list(runtime.glob("wayland-?")):
            assert time.monotonic() < end, "sway did not start"
            time.sleep(0.1)
        env["WAYLAND_DISPLAY"] = next(runtime.glob("wayland-?")).name
        pointer = Pointer()
        with log.open("w") as output:
            browser = subprocess.Popen(
                [PROBE / "window/gecko-window", PROBE / "engine", home / "profile",
                 (HERE / "first.html").as_uri()], env=env, stdout=output, stderr=output)

        wait("first page", lambda: tab(r"loaded back=0 file://.*/first.html first 800x480 \[\] y=0"),
             90)
        time.sleep(1)
        at = pixels("first")
        assert near(at(600, 300), (0x21, 0x56, 0x4C)), at(600, 300)
        assert near(at(330, 260), (0xE0, 0xA0, 0x30)), at(330, 260)
        assert near(at(780, 500), (255, 0, 255)), at(780, 500)
        print("PASS page drawn the right way up, below a QML overlay")

        [window] = windows()
        assert window["pid"] == browser.pid and window["app_id"] == APP_ID, window
        print("PASS the Qt process owns the only Wayland window")

        children = descendants(browser.pid)
        own = {name: os.readlink(f"/proc/{browser.pid}/ns/{name}") for name in ("user", "net")}
        content = []
        for pid in children:
            args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            exe = os.readlink(f"/proc/{pid}/exe")
            assert exe.startswith(str(PROBE)), exe
            state = status(pid)
            spaces = [name for name in own
                      if os.readlink(f"/proc/{pid}/ns/{name}") != own[name]]
            kind = args[-2].decode() if len(args) > 1 else "?"
            print(f"     {Path(exe).name} {kind}: seccomp={state['Seccomp']} "
                  f"no_new_privs={state['NoNewPrivs']} own namespaces={spaces}")
            if kind == "tab":
                content.append((state["Seccomp"], state["NoNewPrivs"], spaces))
        assert content, "no content process"
        assert all(entry[0] == "2" and entry[1] == "1" for entry in content), content
        print("PASS every content process runs under seccomp")

        pointer.click(200, 160)
        keys("Hello, Gecko")
        wait("typing", lambda: tab(r".* first 800x480 \[Hello, Gecko\] y=0"))
        keys("-k", "BackSpace")
        wait("backspace", lambda: tab(r".* first 800x480 \[Hello, Geck\] y=0"))
        print("PASS click to focus, typing and Backspace")

        sway(f'[app_id="{APP_ID}"] resize set 1000 700, move absolute position 0 0')
        wait("resize", lambda: tab(r".* first 1000x660 \[Hello, Geck\] y=0"))
        wait("resized frame", lambda: "frame 1000x660" in log.read_text())
        time.sleep(0.5)
        at = pixels("resized")
        assert near(at(960, 600), (0x21, 0x56, 0x4C)), at(960, 600)
        print("PASS resize keeps the document and repaints")

        pointer.move(600, 400)
        pointer.wheel(2)
        wait("wheel", lambda: tab(r".* y=[1-9]\d*"))
        pointer.wheel(-4)
        wait("wheel back", lambda: tab(r".* y=0"))
        print("PASS wheel scrolling")

        pointer.click(200, 260)
        wait("link", lambda: tab(r"loaded back=1 file://.*/second.html second"))
        time.sleep(0.5)
        at = pixels("second")
        assert near(at(600, 300), (0x57, 0x41, 0x77)), at(600, 300)
        print("PASS link navigation")

        keys("-M", "alt", "-k", "Left", "-m", "alt")
        wait("back", lambda: tab(r"loaded back=0 file://.*/first.html first 1000x660 "
                                 r"\[Hello, Geck\] y=0"))
        time.sleep(0.5)
        at = pixels("back")
        assert near(at(600, 300), (0x21, 0x56, 0x4C)), at(600, 300)
        print("PASS Back restores the first page and its text")

        sway(f'[app_id="{APP_ID}"] kill')
        wait("shutdown", lambda: browser.poll() is not None)
        assert browser.returncode == 0, (browser.returncode, log.read_text()[-3000:])
        assert "engine stopped" in log.read_text()
        assert not [pid for pid in children if Path(f"/proc/{pid}").exists()], "children survived"
        print("PASS clean shutdown")
    finally:
        if SHOTS and log.exists():
            (SHOTS / "log.txt").write_text(log.read_text())
        for process in (browser, compositor):
            if process and process.poll() is None:
                process.kill()
                process.wait()
