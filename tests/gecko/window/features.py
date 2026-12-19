#!/usr/bin/env python3
"""Check containers and WebExtensions in the Gecko test window.

Pass a uBlock Origin XPI as the second argument to check that too.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlparse

import session
from session import near, pixels, wait

ADDON = Path(__file__).resolve().parent / "addon"
ADS = ["adnxs.com", "taboola.com", "outbrain.com"]
requests = []


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        host = self.headers["Host"].split(":")[0]
        cookie = self.headers.get("Cookie", "none")
        requests.append((host, url.path, cookie))
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        if user := parse_qs(url.query).get("user"):
            self.send_header("Set-Cookie", f"user={user[0]}")
        self.end_headers()
        script = {
            "/login": "localStorage.user = new URLSearchParams(location.search).get('user');"
                      "document.title = 'login ' + localStorage.user",
            "/who": f"document.title = 'who {cookie} ' + localStorage.user",
            "/ads": "Promise.all(" + json.dumps([*ADS, "example.org"]) + ".map(host => "
                    f"fetch(`http://${{host}}:{port}/ad`, {{mode: 'no-cors'}})"
                    ".then(() => host + '+', () => host + '-')))"
                    ".then(all => document.title = all.join(' '))",
        }.get(url.path, "")
        self.wfile.write(f"<!doctype html><title>page</title><script>{script}</script>".encode())

    def log_message(self, *_):
        pass


def lines(pattern):
    return re.findall(pattern, session.log.read_text(), re.MULTILINE)


def shows(title):
    return lambda: lines(rf"^tab loaded back=\d \S+ {re.escape(title)}$")


server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_port
site = f"http://127.0.0.1:{port}"

with session.session(f"1={site}/login?user=one", f"2={site}/login?user=two",
                     f"1={site}/who", f"2={site}/who", f"0={site}/who"):
    wait("last container page", shows("who none undefined"), 60)
    titles = list(dict.fromkeys(lines(r"^tab loaded .* (who .*)$")))
    assert titles == ["who user=one one", "who user=two two", "who none undefined"], titles
    assert [cookie for _, path, cookie in requests if path == "/who"] == [
        "user=one", "user=two", "none"], requests
    print("PASS containers separate cookies and localStorage, and share them between their tabs")

    def visited():
        # Gecko locks the database, so read a copy.
        for name in ("places.sqlite", "places.sqlite-wal"):
            shutil.copy(session.home / "profile/.mozilla" / name, session.home)
        with sqlite3.connect(session.home / "places.sqlite") as database:
            return {path for path, in database.execute("SELECT url FROM moz_places")}
    wait("history", lambda: {f"{site}/login?user=one", f"{site}/login?user=two",
                             f"{site}/who"} <= visited())
    print("PASS pages from every container are in one history")

with session.session(f"+{ADDON}", f"3={site}/page") as browser:
    wait("content script", shows("loaded,blocked, hello from firefox-container-3"), 60)
    paths = [path for _, path, _ in requests]
    assert "/allowed" in paths and "/blocked" not in paths, paths
    wait("badge", lambda: lines(r'"type":"action".*"badge":"1"'))
    print("PASS an extension blocks a request, runs in the page, stores data and sees the container")
    sandboxes = [session.status(pid)["Seccomp"] for pid in session.descendants(browser.pid)
                 if b"tab" in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")]
    assert len(sandboxes) > 1 and set(sandboxes) == {"2"}, sandboxes
    print("PASS page and extension processes run under seccomp")

    session.pointer.click(720, 20)
    wait("popup drawn", lambda: near(pixels("popup")(700, 300), (0x2A, 0x6F, 0xDB)))
    session.pointer.click(700, 300)
    wait("popup click", lambda: lines(r'"type":"popup".*"title":"clicked over /page"'))
    print("PASS its toolbar button opens a popup that takes clicks and finds the page's tab")

with tempfile.TemporaryDirectory() as folder:
    unsigned = shutil.make_archive(f"{folder}/unsigned", "zip", ADDON)
    with session.session(f"+{unsigned}", f"{site}/page"):
        wait("refusal", lambda: lines(r'"type":"error","command":"install"'), 60)
        assert not lines(r'"type":"installed"')
print("PASS a packed add-on without a signature is refused")

if len(sys.argv) > 2:
    # Send every name to this server, so no request leaves the machine.
    preferences = ('user_pref("network.dns.forceResolve", "127.0.0.1");\n'
                   'user_pref("network.lna.enabled", false);\n')
    loaded = " ".join(f"{host}+" for host in [*ADS, "example.org"])
    with session.session(f"{site}/ads", preferences=preferences):
        wait("ads without uBlock Origin", shows(loaded), 60)
    filtered = " ".join(f"{host}-" for host in ADS) + " example.org+"
    with session.session(f"+{Path(sys.argv[2]).resolve()}", f"{site}/ads",
                         preferences=preferences):
        wait("installed", lambda: lines(r'"type":"installed".*"active":true'), 60)
        for _ in range(10):  # It lets pages through until its filters have loaded.
            time.sleep(3)
            if shows(filtered)():
                break
            session.keys("-k", "F5")
        wait("ads with uBlock Origin", shows(filtered))
    print("PASS uBlock Origin blocks ad hosts that load without it")
