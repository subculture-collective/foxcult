#!/usr/bin/env python3
"""Drive Foxcult in a private headless Sway: app.py BUILD_DIRECTORY [SCREENSHOT_DIRECTORY]"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent / "gecko/window"))
import session  # noqa: E402
from session import descendants, keys, near, pixels, status, wait, windows  # noqa: E402

BUILD = Path(sys.argv[1]).resolve()
SHOTS = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
PAGES = {
    "/login": "<script>document.title = 'login ' + document.cookie</script>",
    "/who": "<script>document.title = 'who ' + document.cookie</script>",
    "/size": "<script>document.title = `${innerWidth}x${innerHeight} at ${devicePixelRatio}x`</script>"
             "<body style='margin:0;background:#574177'><div onclick=\"document.title='hit'\" "
             "style='width:200px;height:200px;background:#21564c'></div>",
    "/link": "<title>link</title><a href=/who target=_blank rel=noopener "
             "style='position:fixed;inset:0;background:#21564c'>open</a>",
    "/leave": "<title>leave</title><body style='background:#574177'>"
              "<script>onbeforeunload = event => event.preventDefault();"
              "onclick = () => document.title = 'clicked'</script>",
    "/frame": "<script>onmessage = event => document.title = 'frame ' + event.data;"
              "document.write(`<iframe src='http://localhost:${location.port}/framed'></iframe>`)"
              "</script>",
    "/framed": "<script>parent.postMessage(document.cookie || 'no login', '*')</script>",
    "/agent": "<script>document.title = navigator.userAgent</script>",
    "/program": "<title>program</title><body style='background:#574177'>"
                "<a href=foxcult-test:link style='position:fixed;inset:0'>open</a><script>"
                "onclick = () => { document.title = 'opening'; setTimeout(() => {"
                "document.body.append(Object.assign(document.createElement('iframe'),"
                "{src: 'foxcult-test:frame'})); document.title = 'opened'}, 1000)}</script>",
    "/ask": "<title>ask</title><body style='background:#574177'><script>onclick = () => {"
            "let place = 'waiting'; Notification.requestPermission();"
            "navigator.geolocation.getCurrentPosition(() => place = 'granted', () => place = 'refused');"
            "setTimeout(() => document.title = `${isSecureContext} ${Notification.permission} "
            "${place}`, 3000)}</script>",
}
AGENTS = set()


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        AGENTS.add(self.headers["User-Agent"])
        self.send_response(200 if url.path in PAGES else 404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        if user := parse_qs(url.query).get("user"):
            self.send_header("Set-Cookie", f"user={user[0]}; Max-Age=86400")
        self.end_headers()
        self.wfile.write(f"<!doctype html>{PAGES.get(url.path, '')}".encode())

    def log_message(self, *_):
        pass


def title(text, timeout=30):
    expected = f"{text} — Foxcult" if text else "Foxcult"
    end = time.monotonic() + timeout
    while (names := [window["name"] for window in windows()]) != [expected]:
        if time.monotonic() > end:
            pixels("failed")
            raise SystemExit(f"FAIL title {expected!r}, not {names}\n"
                             f"--- output\n{session.log.read_text()[-3000:]}")
        time.sleep(0.1)


def click(x, y):
    session.pointer.click(x, y)
    time.sleep(0.3)


def space(name):
    click(700, {"Work": 58, "Personal": 94, "Unassigned": 130}[name])


def visit(path):
    keys("-M", "ctrl", "l", "-m", "ctrl")
    keys(site + path, "-k", "Return")


def close_window(browser):
    children = descendants(browser.pid)
    session.sway('[app_id="foxcult"] kill')
    wait("shutdown", lambda: browser.poll() is not None)
    assert browser.returncode == 0, (browser.returncode, session.log.read_text()[-3000:])
    assert not [pid for pid in children if Path(f"/proc/{pid}").exists()], "children survived"


def listening(pids):
    """TCP ports and socket paths on which these processes accept connections."""
    inodes = set()
    for pid in pids:
        for link in Path(f"/proc/{pid}/fd").iterdir():
            try:
                target = os.readlink(link)
            except FileNotFoundError:
                continue
            if target.startswith("socket:["):
                inodes.add(target[8:-1])
    found = []
    for name in ("tcp", "tcp6"):
        for line in Path(f"/proc/net/{name}").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[3] == "0A" and fields[9] in inodes:
                found.append(fields[1])
    for line in Path("/proc/net/unix").read_text().splitlines()[1:]:
        fields = line.split()
        if int(fields[3], 16) & 0x10000 and fields[6] in inodes:
            found.append(" ".join(fields[7:]))
    return found


def tree(folder):
    return {path: (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
            for path in [folder, *folder.rglob("*")]}


server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{server.server_port}"

with tempfile.TemporaryDirectory(prefix="foxcult-data-") as scratch:
    data = Path(scratch)
    firefox = data / "home/.mozilla/firefox/test.default"
    firefox.mkdir(parents=True)
    (firefox / "prefs.js").write_text('user_pref("test", 1);\n')
    (firefox.parent / "profiles.ini").write_text("[Profile0]\nPath=test.default\n")
    opened = data / "opened"
    handler = data / "handler"
    handler.write_text(f'#!/bin/sh\necho "$1" >> "{opened}"\n')
    handler.chmod(0o755)
    programs = data / "share/applications"
    programs.mkdir(parents=True)
    (programs / "foxcult-test.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=Test\nExec={handler} %u\n"
        "MimeType=x-scheme-handler/foxcult-test;\n")
    (programs / "mimeapps.list").write_text(
        "[Default Applications]\nx-scheme-handler/foxcult-test=foxcult-test.desktop\n")
    untouched = tree(data / "home/.mozilla")

    def foxcult(*arguments, **options):
        # Ask for what the launcher must refuse.
        return session.session(*arguments, command=[BUILD / "foxcult"], app_id="foxcult",
                               shots=SHOTS, environment={
                                   "HOME": str(data / "home"), "XDG_DATA_HOME": str(data / "share"),
                                   "MOZ_DISABLE_CONTENT_SANDBOX": "1"}, **options)

    with foxcult() as browser:
        title("", 60)
        time.sleep(2)
        keys(f"{site}/who", "-k", "Return")
        title("who")
        print("PASS a first launch opens one tab that takes an address straight away")

        processes = [browser.pid, *descendants(browser.pid)]
        programs = {os.readlink(f"/proc/{pid}/exe") for pid in processes}
        assert {Path(program).name for program in programs} == {
            "foxcult-browser", "plugin-container"}, programs
        content = [status(pid) for pid in processes
                   if b"tab" in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")]
        assert content and all(state["Seccomp"] == "2" and state["NoNewPrivs"] == "1"
                               for state in content), content
        assert not listening(processes), listening(processes)
        print("PASS only Foxcult and its engine run, pages are sandboxed and nothing listens")

        for name in ("Work", "Personal"):
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
        space("Work")
        title("login user=Work")
        space("Unassigned")
        title("who")
        print("PASS Work, Personal and Unassigned keep separate logins")

        space("Work")
        visit("/link")
        title("link")
        time.sleep(0.5)
        assert near(pixels("app")(300, 400), (0x21, 0x56, 0x4C)), "page not drawn"
        click(300, 300)
        title("who user=Work")
        keys("-M", "ctrl", "t", "-m", "ctrl")
        title("")
        keys(f"{site}/who", "-k", "Return")
        title("who user=Work")
        print("PASS a link to a new tab stays in its Space, and so does Ctrl+T after it")

        visit("/leave")
        title("leave")
        click(300, 300)
        title("clicked")
        keys("-M", "ctrl", "w", "-m", "ctrl")
        time.sleep(1)
        pixels("leave")
        keys("-k", "Escape")
        time.sleep(1)
        title("clicked")
        keys("-M", "ctrl", "w", "-m", "ctrl")
        time.sleep(1)
        click(458, 298)
        wait("closed tab", lambda: "clicked — Foxcult" not in [w["name"] for w in windows()])
        space("Unassigned")  # Which tab Gecko selects next is up to #44.
        title("who")
        print("PASS a page with unsaved input can keep its tab or let it go")

        visit("/program")
        title("program")
        click(300, 300)
        title("opened")
        time.sleep(3)
        assert not opened.exists(), opened.read_text()
        subprocess.run(["gio", "open", "foxcult-test:control"], env=session.env, check=True)
        wait("test handler", opened.exists)
        assert opened.read_text() == "foxcult-test:control\n", opened.read_text()
        print("PASS a page cannot start the program registered for its link")

        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys(f"{site.replace('127.0.0.1', 'localhost')}/login?user=first", "-k", "Return")
        title("login user=first")
        visit("/frame")
        title("frame no login")
        visit("/ask")
        title("ask")
        click(300, 300)
        title("true default waiting")
        print("PASS other sites' frames see no login, and location and notifications stay off")

        visit("/agent")
        version = re.search(r"Firefox/(\d+)", next(iter(AGENTS)))[1]
        agent = f"Mozilla/5.0 (X11; Linux x86_64; rv:{version}.0) Gecko/20100101 Firefox/{version}.0"
        title(agent)
        assert AGENTS == {agent}, AGENTS
        print("PASS sites see desktop Firefox")

        visit("/who")
        title("who")
        second = subprocess.Popen([BUILD / "foxcult"], env=session.env, stderr=subprocess.PIPE)
        wait("second window", lambda: len(windows()) == 2)
        pixels("running")
        second.kill()
        assert b"already running" in second.communicate()[1]
        title("who")
        print("PASS a second launch explains itself and leaves the first one alone")
        close_window(browser)
        print("PASS closing the window stops the engine with status 0")

    with foxcult() as browser:
        title("", 60)
        time.sleep(2)
        for name in ("Work", "Personal"):
            space(name)
            title("")
            visit("/who")
            title(f"who user={name}")
        close_window(browser)
    profile = data / "share/foxcult/profile"
    assert profile.stat().st_mode & 0o777 == 0o700
    shutil.copytree(profile / ".mozilla", data / "copy")
    with sqlite3.connect(data / "copy/places.sqlite") as database:
        history = {url for url, in database.execute("SELECT url FROM moz_places")}
    assert {f"{site}/login?user=Work", f"{site}/login?user=Personal"} <= history, history
    print("PASS a relaunch opens once and keeps both logins and the history")

    before = tree(data / "share")
    with foxcult("--disposable", scale=2) as browser:
        title("", 60)
        time.sleep(2)
        space("Work")
        title("")
        visit("/size")
        title("600x480 at 2x")
        time.sleep(0.5)
        at = pixels("scaled")
        assert near(at(380, 460), (0x21, 0x56, 0x4C)), at(380, 460)
        assert near(at(420, 500), (0x57, 0x41, 0x77)), at(420, 500)
        click(190, 230)
        title("hit")
        assert list(session.runtime.glob("foxcult-*"))
        close_window(browser)
        assert not list(session.runtime.glob("foxcult-*")), "disposable profile left behind"
    assert tree(data / "share") == before
    print("PASS a disposable run at 2x scale leaves nothing behind")
    assert tree(data / "home/.mozilla") == untouched
    print("PASS the Firefox profile in the same home is untouched")
