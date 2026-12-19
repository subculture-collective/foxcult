#!/usr/bin/env python3
"""Run the offscreen host with this script as Firefox's debugger server."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time


def packet(message):
    data = json.dumps(message).encode()
    return str(len(data)).encode() + b":" + data


def receive(stream):
    length = b""
    while (byte := stream.read(1)) != b":":
        assert byte.isdigit() and len(length) < 6
        length += byte
    return json.loads(stream.read(int(length)))


def firefox():
    home = Path.home()
    path = home / "startup/rdp"
    assert home.is_absolute() and home.stat().st_mode & 0o077 == 0
    assert sys.argv.count("--start-debugger-server") == 1
    assert sys.argv[sys.argv.index("--start-debugger-server") + 1] == str(path)
    extension = home / "extension"
    manifest = json.loads((extension / "manifest.json").read_text())
    addon_id = manifest["browser_specific_settings"]["gecko"]["id"]
    assert addon_id == "title@foxcult.local"
    assert (extension / "title.js").stat().st_size

    with socket.socket(socket.AF_UNIX) as server:
        server.settimeout(5)
        server.bind(str(path))
        # The path is visible before Firefox is ready to accept a connection.
        time.sleep(0.1)
        server.listen()
        client, _ = server.accept()
        client.settimeout(5)
        with client, client.makefile("rb") as stream:
            greeting = packet({"from": "root", "applicationType": "browser"})
            client.sendall(greeting[:4])
            # The host must unlink the socket before waiting for a complete packet.
            deadline = time.monotonic() + 2
            while path.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not path.exists()
            client.sendall(greeting[4:])
            assert receive(stream) == {"to": "root", "type": "getRoot"}
            root = {"from": "root", "addonsActor": "abc"}
            if os.environ["STARTUP_CASE"] == "error":
                root["error"] = "noSuchActor"
            client.sendall(packet(root))
            if "error" not in root:
                request = receive(stream)
                assert request["to"] == "abc" and request["type"] == "installTemporaryAddon"
                assert request["addonPath"] == str(extension)
                client.sendall(packet({"from": "abc", "addon": {"id": addon_id}}))
            assert stream.read(1) == b""


if Path(sys.argv[0]).name == "firefox":
    firefox()
else:
    with tempfile.TemporaryDirectory() as runtime:
        browser = Path(runtime) / "firefox"
        shutil.copyfile(__file__, browser)
        browser.chmod(0o700)
        env = dict(os.environ, PATH=runtime + os.pathsep + os.environ["PATH"],
                   XDG_RUNTIME_DIR=runtime, QT_QPA_PLATFORM="offscreen",
                   QT_QUICK_BACKEND="software", WAYLAND_DISPLAY="outer-display",
                   FOXCULT_KEEP_TEST_PROFILE="0", PYTHONOPTIMIZE="0")
        for case in ("success", "error"):
            result = subprocess.run([sys.argv[1]], env=dict(env, STARTUP_CASE=case),
                                    check=True, timeout=10, stderr=subprocess.PIPE)
            assert (b"Could not load the Foxcult extension" in result.stderr) == (case == "error")
