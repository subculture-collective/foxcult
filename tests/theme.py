#!/usr/bin/env python3
"""Checks what Foxcult takes from the desktop: theme.py THEME_TEST"""
import json
import os
import selectors
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

OWN = {"Window": "#1a1b26", "WindowText": "#ffffff", "Highlight": "#7aa2f7"}
# Omarchy's hardest to read, for a computer without its themes.
HARD = {"rose-pine": ("faf4ed", "575279", "56949f", "b4637a", "56949f", "ea9d34"),
        "white": ("ffffff", "000000", "6e6e6e", "2a2a2a", "3a3a3a", "4a4a4a"),
        "pale": ("eff1f5", "4c4f69", "eeeeee", "ffffff", "eff1f5", "dddddd")}


def theme(background, foreground, accent, red, green, yellow):
    names = dict(background=background, foreground=foreground, accent=accent, red=red, green=green,
                 yellow=yellow)
    return "".join(f'{name} = "#{color}"\n' for name, color in names.items())


def light(color):
    parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
             for v in (part / 255 for part in bytes.fromhex(color[1:]))]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(one, other):
    dark, bright = sorted((light(one), light(other)))
    return (bright + 0.05) / (dark + 0.05)


def readable(name, found):
    text, window = found["WindowText"], found["Window"]
    assert contrast(text, window) >= 4.5, name
    for under in ("Base", "Button", "AlternateBase", "chosen", "ToolTipBase"):
        assert contrast(text, found[under]) >= 4.5, (name, under, found)
    for over in ("bad", "good", "warning", "PlaceholderText", "Link"):
        assert contrast(found[over], window) >= 4.5, (name, over, found)
    assert contrast(found["PlaceholderText"], found["chosen"]) >= 4.5, (name, found)
    assert contrast(found["Highlight"], window) >= 3, (name, found)
    assert contrast(found["HighlightedText"], found["Highlight"]) >= 4.5, (name, found)


with tempfile.TemporaryDirectory(prefix="foxcult-theme-") as scratch:
    home = Path(scratch)
    current = home / ".local/state/omarchy/current"
    file = current / "theme/colors.toml"
    runtime = home / "run"
    (runtime / "hypr/test").mkdir(parents=True)

    # A stand-in for Hyprland, which answers and tells when its settings changed.
    rounding = 12
    asked = []
    requests, events = (socket.socket(socket.AF_UNIX) for _ in range(2))
    requests.bind(str(runtime / "hypr/test/.socket.sock"))
    events.bind(str(runtime / "hypr/test/.socket2.sock"))
    requests.listen()
    events.listen()

    def answer():
        while True:
            client, _ = requests.accept()
            asked.append(client.recv(100).decode())
            client.sendall(json.dumps({"option": "decoration:rounding", "int": rounding,
                                       "set": True}).encode())
            client.close()
    threading.Thread(target=answer, daemon=True).start()

    class Foxcult:
        def __init__(self, **environment):
            self.process = subprocess.Popen(
                [sys.argv[1]], stdout=subprocess.PIPE,
                env={**{key: value for key, value in os.environ.items()
                        if key != "HYPRLAND_INSTANCE_SIGNATURE"}, "HOME": str(home),
                     "XDG_RUNTIME_DIR": str(runtime), "QT_QPA_PLATFORM": "offscreen",
                     "QT_QPA_PLATFORMTHEME": "", **environment})
            os.set_blocking(self.process.stdout.fileno(), False)
            self.wait = selectors.DefaultSelector()
            self.wait.register(self.process.stdout, selectors.EVENT_READ)
            self.found, self.rest = {}, b""

        def until(self, **wanted):
            """What it has once these are so."""
            end = time.monotonic() + 10
            while not self.found or any(self.found[key] != value for key, value in wanted.items()):
                left = end - time.monotonic()
                assert left > 0 and self.wait.select(left), (wanted, self.found)
                *lines, self.rest = (self.rest + self.process.stdout.read()).split(b"\n")
                for line in lines:
                    self.found = json.loads(line)
            return self.found

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.process.kill()
            self.process.wait()
            self.process.stdout.close()

    def change(text):
        """Replace the folder with the theme's files, as Omarchy does."""
        following = current / "next-theme"
        following.mkdir(parents=True)
        if text is not None:
            (following / file.name).write_text(text)
        if file.parent.exists():
            shutil.rmtree(file.parent)
        following.rename(file.parent)

    # Without Omarchy.
    with Foxcult() as browser:
        readable("own", browser.until(**OWN, radius=0, font=13, small=11))
    print("PASS a computer without Omarchy gets readable colours")
    current.mkdir(parents=True)  # As for a moment while Omarchy replaces the theme.
    with Foxcult() as browser:
        browser.until(**OWN)
        change(theme("190b29", "f4ebff", "00ff88", "ff718b", "00ff88", "eea86d"))
        browser.until(Window="#190b29")
    print("PASS a theme that comes after the start is followed")

    themes = {name: theme(*colors) for name, colors in HARD.items()}
    shipped = {path.parent.name: path.read_text()
               for path in Path("/usr/share/omarchy/themes").glob("*/colors.toml")}
    change(theme("190b29", "f4ebff", "00ff88", "ff718b", "00ff88", "eea86d"))
    with Foxcult() as browser:
        found = browser.until(Window="#190b29", WindowText="#f4ebff", Highlight="#00ff88",
                              bad="#ff718b", good="#00ff88", warning="#eea86d")
        readable("purple", found)
        for name, text in (themes | shipped).items():
            background = next(line for line in text.splitlines() if line.startswith("background"))
            change(text)
            readable(name, browser.until(Window=background.split("=")[1].strip(" \"'").lower()))
            change(themes["white"])
            browser.until(Window="#ffffff")
        print(f"PASS all parts can be read in {len(themes)} hard themes and {len(shipped)} of Omarchy's")

        file.write_text(themes["rose-pine"])
        browser.until(Window="#faf4ed")
        # Older themes have other names. Colours can also have comments, or other quotes or none.
        change("  bg='#101010' # dark\ncolor7 = #E0E0E0\ncolor4=\"#7090ff\"\ncolor1 = \"#ff8080\"\n"
               "accent_note = \"#123456\"\n")
        browser.until(Window="#101010", WindowText="#e0e0e0", Highlight="#7090ff", bad="#ff8080")
        print("PASS a changed file and an older theme change the colours")

        for name, text in {"missing": None, "empty": "", "nonsense": "\0background\n=1,2",
                           "unfinished": 'background = "{{ x }}"\nforeground = "#ffffff"',
                           "one colour": theme(*["808080"] * 6)}.items():
            change(text)
            readable(name, browser.until(**OWN))
            change(themes["white"])
            browser.until(Window="#ffffff")
        print("PASS a theme that is missing or broken gives readable colours")

    settings = home / ".config/omarchy/shell.toml"
    settings.parent.mkdir(parents=True)
    settings.write_text("[font]\n# base-size = 30\nbase-size = 18\n")
    with Foxcult(HYPRLAND_INSTANCE_SIGNATURE="test") as browser:
        listener, _ = events.accept()
        browser.until(radius=12, font=20, small=17)
        rounding = 4
        listener.sendall(b"workspace>>2\nconfigrel")
        time.sleep(0.2)
        assert len(asked) == 1, asked
        listener.sendall(b"oaded>>\n")
        browser.until(radius=4, Window="#ffffff")
        assert asked == ["j/getoption decoration:rounding"] * 2, asked
    print("PASS the corners follow Hyprland, and the text has the desktop's size")
