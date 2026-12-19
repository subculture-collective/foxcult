#!/usr/bin/env python3
"""Check that Gecko downloads and applies Mozilla's lists: lists.py PREPARED_DIRECTORY ADDON.xpi

This needs the internet and takes about a minute. Pass a signed add-on, such as uBlock Origin.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
import threading
import time

import session
from session import wait

TRACKERS = ["crypto-loot.com", "bluecava.com"]  # On Mozilla's cryptominer and fingerprinter lists.
HOSTS = [*TRACKERS, "example.org"]


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(f"""<!doctype html><title>page</title><script>
            Promise.all({json.dumps(HOSTS)}.map(host =>
                fetch(`http://${{host}}:{port}/script`, {{mode: 'no-cors'}})
                    .then(() => host + '+', () => host + '-')))
                .then(all => document.title = all.join(' '))</script>""".encode())

    def log_message(self, *_):
        pass


def lines(pattern):
    return re.findall(pattern, session.log.read_text(), re.MULTILINE)


def event(pattern):
    found = wait(pattern, lambda: lines(rf"^extensions (.*{pattern}.*)$"), 120)
    return json.loads(found[0])


server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_port
# Only the names on the page lead to this server. Mozilla's keep working.
preferences = (f'user_pref("network.dns.localDomains", "{",".join(HOSTS)}");\n'
               'user_pref("network.lna.enabled", false);\n')
manifest = Path(__file__).resolve().parent / "listed/listed.manifest"

environment = {"TEST_MANIFEST": str(manifest)}

with session.session(f"http://127.0.0.1:{port}/", preferences=preferences,
                     environment=environment):
    wait("page before the lists", lambda: lines(re.escape(" ".join(f"{h}+" for h in HOSTS))), 60)
    blocked = " ".join([*(f"{host}-" for host in TRACKERS), "example.org+"])
    end = time.monotonic() + 120  # Gecko waits up to 63 seconds, so browsers do not all ask at once.
    while not lines(re.escape(blocked)):
        assert time.monotonic() < end, session.log.read_text()[-3000:]
        session.keys("-k", "F5")
        time.sleep(3)
    print("PASS known trackers load until their list is downloaded, then only they are blocked")

    downloaded = event('"type":"downloaded"')
    assert downloaded["daily"] and downloaded["blocked"], downloaded
    print("PASS the daily download includes blocked add-ons, and a real entry counts as blocked")

with session.session(f"+{Path(sys.argv[2]).resolve()}", environment=environment):
    before, after = event('"step":"before"'), event('"step":"after"')
    assert before["active"] and not after["active"], (before, after)
    print("PASS an installed add-on is turned off once it is on that list")
