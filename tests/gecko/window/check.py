#!/usr/bin/env python3
"""Drive the Gecko test window in a private headless Sway with real Wayland input."""
import os
from pathlib import Path
import sys
import time

import session
from session import APP_ID, PROBE, descendants, keys, near, pixels, status, sway, tab, wait, windows

HERE = Path(__file__).resolve().parent
SHOTS = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None

with session.session((HERE / "first.html").as_uri(), shots=SHOTS) as browser:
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

    session.pointer.click(200, 160)
    keys("Hello, Gecko")
    wait("typing", lambda: tab(r".* first 800x480 \[Hello, Gecko\] y=0"))
    keys("-k", "BackSpace")
    wait("backspace", lambda: tab(r".* first 800x480 \[Hello, Geck\] y=0"))
    print("PASS click to focus, typing and Backspace")

    sway(f'[app_id="{APP_ID}"] resize set 1000 700, move absolute position 0 0')
    wait("resize", lambda: tab(r".* first 1000x660 \[Hello, Geck\] y=0"))
    wait("resized frame", lambda: "frame 1000x660" in session.log.read_text())
    time.sleep(0.5)
    at = pixels("resized")
    assert near(at(960, 600), (0x21, 0x56, 0x4C)), at(960, 600)
    print("PASS resize keeps the document and repaints")

    session.pointer.move(600, 400)
    session.pointer.wheel(2)
    wait("wheel", lambda: tab(r".* y=[1-9]\d*"))
    session.pointer.wheel(-4)
    wait("wheel back", lambda: tab(r".* y=0"))
    print("PASS wheel scrolling")

    session.pointer.click(200, 260)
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
    assert browser.returncode == 0, (browser.returncode, session.log.read_text()[-3000:])
    assert "engine stopped" in session.log.read_text()
    assert not [pid for pid in children if Path(f"/proc/{pid}").exists()], "children survived"
    print("PASS clean shutdown")
