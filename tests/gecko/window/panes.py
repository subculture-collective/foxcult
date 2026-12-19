#!/usr/bin/env python3
"""Check two live pages side by side, each in its own Gecko window inside one Qt window."""
import os
from pathlib import Path
import re
import sys
import time

import session
from session import keys, near, pixels, sway, wait, windows

HERE = Path(__file__).resolve().parent
page = (HERE / "first.html").as_uri()


def title(name, pattern):
    """Match the newest title in one pane."""
    def check():
        lines = [line for line in session.log.read_text().splitlines()
                 if line.startswith(f"{name}tab loaded")]
        return bool(lines) and re.search(pattern, lines[-1])
    return check


os.environ["SPLIT"] = "1"
with session.session(f"1={page}", f"2={page}",
                     shots=Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None) as browser:
    wait("left page", title("", r"first 400x480 \[\] y=0$"), 60)
    wait("right page", title("pane ", r"first 400x480 \[\] y=0$"), 60)
    time.sleep(1)
    at = pixels("panes")
    for x in (350, 390, 410, 790):
        assert near(at(x, 400), (0x21, 0x56, 0x4C)), (x, at(x, 400))
    for x in (200, 600):
        assert near(at(x, 270), (0xE0, 0xA0, 0x30)), (x, at(x, 270))
    [window] = windows()
    assert window["pid"] == browser.pid
    print("PASS two pages are drawn side by side in one Wayland window")

    for x, name, text in ((600, "pane ", "right"), (200, "", "left"), (600, "pane ", " again")):
        session.pointer.click(x, 160)
        keys(text)
        wait(text, title(name, rf"\[.*{text}\]"))
    wait("left text", title("", r"\[left\] y=0$"))
    wait("right text", title("pane ", r"\[right again\] y=0$"))
    print("PASS typing goes only to the pane that was clicked")

    session.pointer.move(600, 400)
    session.pointer.wheel(2)
    wait("wheel", title("pane ", r"y=[1-9]\d*$"))
    assert title("", r"y=0$")()
    print("PASS the wheel scrolls only the pane below the pointer")

    sway(f'[app_id="{session.APP_ID}"] resize set 1000 700, move absolute position 0 0')
    wait("left resize", title("", r"first 500x660 \[left\]"))
    wait("right resize", title("pane ", r"first 500x660 \[right again\]"))
    print("PASS both panes resize")

    session.pointer.click(200, 260)
    wait("left link", title("", r"second.html second"))
    assert title("pane ", r"first.html first")()
    print("PASS navigation in one pane leaves the other alone")

    sway(f'[app_id="{session.APP_ID}"] kill')
    wait("shutdown", lambda: browser.poll() is not None)
    assert browser.returncode == 0, browser.returncode
    print("PASS clean shutdown")
