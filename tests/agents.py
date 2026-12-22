#!/usr/bin/env python3
"""Check who sees which tabs: agents.py AGENTS_TEST FOXCULTCTL"""
import contextlib
import json
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

HOST, CONTROL = sys.argv[1:]
folder = tempfile.TemporaryDirectory(prefix="foxcult-agents-")
env = {**os.environ, "XDG_RUNTIME_DIR": folder.name}
env.pop("FOXCULT_GRANT", None)
path = Path(folder.name) / "foxcult/agents"

SECRET = "made-up-secret"
TABS = [
    {"id": 71, "container": 1, "title": "One", "url": "http://a.test/1", "active": True},
    {"id": 72, "container": 1, "title": "Two", "url": "http://a.test/2", "active": False},
    {"id": 90, "container": 2, "title": SECRET, "url": f"http://b.test/{SECRET}", "active": False},
]


def wait(what, check, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.02)
    raise SystemExit(f"FAIL {what}")


class Host:
    def __init__(self):
        self.output = tempfile.TemporaryFile("w+")
        self.process = subprocess.Popen([HOST], env=env, stdin=subprocess.PIPE, stdout=self.output,
                                        text=True)

    def tell(self, *words):
        self.process.stdin.write(" ".join(map(str, words)) + "\n")
        self.process.stdin.flush()

    def last(self, what):
        """What it printed last about requests, grants or a problem, or None."""
        lines = os.pread(self.output.fileno(), 10 ** 7, 0).decode().splitlines()
        return next((line.split(" ", 1)[1] for line in reversed(lines) if line.startswith(what)), None)

    def asked(self, name):
        """The number of a waiting program."""
        def found():
            return next((r["number"] for r in json.loads(self.last("requests") or "[]")
                         if r["name"] == name), None)
        return wait(f"request of {name}", found)

    def granted(self):
        return [grant["name"] for grant in json.loads(self.last("grants") or "[]")]


class Script:
    """A shell inside `foxcultctl run`, which gets its commands one by one."""

    def __init__(self, name):
        self.process = subprocess.Popen([CONTROL, "--name", name, "run", "sh"], env=env, text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL)

    def tabs(self):
        """The exit code of `foxcultctl tabs`, and the tabs or what it says instead."""
        self.process.stdin.write(f'said=$("{CONTROL}" tabs 2>&1); code=$?\n'
                                 'printf "%s\\n%s\\n\\0\\n" "$code" "$said"\n')
        self.process.stdin.flush()
        lines = []
        while (line := self.process.stdout.readline()) != "\0\n":
            assert line, "the script ended"
            lines.append(line)
        code, said = int(lines[0]), "".join(lines[1:])
        return code, json.loads(said) if code == 0 else said

    def end(self, code=0):
        self.process.communicate(f"exit {code}\n", timeout=10)
        return self.process.returncode


def control(*arguments, **more):
    return subprocess.run([CONTROL, *arguments], env={**env, **more}, capture_output=True, text=True,
                          timeout=20)


def talk(*lines, answers=1, end=False):
    """Send lines to the socket, and return the answers."""
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(10)
        client.connect(str(path))
        with contextlib.suppress(BrokenPipeError):  # It can hang up in the middle.
            client.sendall(b"".join(line if isinstance(line, bytes) else json.dumps(line).encode()
                                    + b"\n" for line in lines))
        got = client.makefile("rb")
        found = [json.loads(got.readline()) for _ in range(answers)]
        if end:
            with contextlib.suppress(ConnectionResetError):
                assert got.readline() == b""
        return found


host = Host()
host.tell("tabs", json.dumps(TABS))
time.sleep(0.2)
assert not path.exists()
said = control("tabs")
assert said.returncode == 4 and not said.stdout, said
host.tell("on")
wait("socket", path.is_socket)
assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
assert host.last("problem") == "", host.last("problem")
print("PASS nothing listens until the user turns it on, and only the user can reach it")

one, two = Script("One"), Script("Two")
host.tell("allow", host.asked("One"), 0, 1)
wait("grant", lambda: host.granted() == ["One"])
number = host.asked("Two")
code, tabs = one.tabs()
assert code == 0 and tabs == [
    {"tab": 1, "title": "One", "url": "http://a.test/1", "active": True},
    {"tab": 2, "title": "Two", "url": "http://a.test/2", "active": False}], tabs
print("PASS a program sees the tabs of the granted Space and no others")

host.tell("allow", number, 90, 2)
code, tabs = two.tabs()
assert code == 0 and [tab["title"] for tab in tabs] == [SECRET] and tabs[0]["tab"] == 1, tabs
assert SECRET not in json.dumps(one.tabs())
print("PASS a second program sees only the tab that it was granted")

TABS.insert(0, {"id": 95, "container": 1, "title": "New", "url": "about:blank", "active": False})
del TABS[1]
host.tell("tabs", json.dumps(TABS))
wait("the new tab", lambda: [(tab["tab"], tab["title"]) for tab in one.tabs()[1]]
     == [(3, "New"), (2, "Two")])
print("PASS a tab keeps its number, and a closed one's number is not given to another")

host.tell("revoke", json.loads(host.last("grants"))[0]["number"])
wait("revocation", lambda: host.granted() == ["Two"])
code, said = one.tabs()
assert code == 3 and "ended" in said and "Two" not in said, said
assert two.tabs()[0] == 0
assert one.end(7) == 7
print("PASS after a revocation the program's next call fails, and another's grant stays")

host.tell("tabs", json.dumps([tab for tab in TABS if tab["id"] != 90]))
wait("the end of the grant", lambda: host.granted() == [])
host.tell("tabs", json.dumps(TABS))
assert two.tabs()[0] == 3
two.end()
print("PASS a grant for one tab ends when that tab closes")

for name, stop in (("Ends", lambda script: script.end()),
                   ("Killed", lambda script: script.process.kill())):
    script = Script(name)
    host.tell("allow", host.asked(name), 0, 1)
    assert script.tabs()[0] == 0
    script.process.stdin.write("echo $FOXCULT_GRANT\n")
    script.process.stdin.flush()
    token = script.process.stdout.readline().strip()
    assert len(token) == 64, token
    assert control("tabs", FOXCULT_GRANT=token).returncode == 0
    stop(script)
    wait("the end of the grant", lambda: host.granted() == [])
    said = control("tabs", FOXCULT_GRANT=token)
    assert said.returncode == 3 and not said.stdout, said
script.process.stdin.close()
print("PASS a grant ends with the program that asked for it, also when that is killed")

asking = subprocess.Popen([CONTROL, "tabs"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True)
host.tell("refuse", host.asked("foxcultctl"))
out, said = asking.communicate(timeout=10)
assert asking.returncode == 3 and not out and "did not allow" in said, said
asking = subprocess.Popen([CONTROL, "--name", "Gone", "tabs"], env=env, stderr=subprocess.DEVNULL)
number = host.asked("Gone")
asking.send_signal(signal.SIGINT)
asking.wait(10)
wait("no request", lambda: host.last("requests") == "[]")
host.tell("allow", number, 0, 1)
time.sleep(0.2)
assert host.granted() == []
print("PASS a refused program gets nothing, and the question goes when its program does")

for said in (talk({"do": "tabs"}), talk({"do": "join", "token": ""}), talk({"do": "join"}),
             talk({"do": "join", "token": token}), talk({"do": "ask"}), talk({"do": "ask", "name": 5}),
             talk({"do": "ask", "name": "\u202e\n"}), talk({"do": "open", "url": "http://a.test/"}),
             talk(b"nonsense\n"), talk(b"[]\n"), talk(b"\xff\xfe\n")):
    assert said[0]["ok"] is False and SECRET not in json.dumps(said), said
talk(b"x" * 100_000, answers=0, end=True)
began = time.monotonic()
talk(answers=0, end=True)
assert time.monotonic() - began < 5
assert host.last("requests") == "[]" and host.granted() == []
print("PASS a caller without a grant, and one that talks nonsense, get no tabs")

many = [subprocess.Popen([CONTROL, "--name", f"<b>&\u202e{n}\x1b[31m" + "x" * 90, "tabs"], env=env,
                         stderr=subprocess.DEVNULL) for n in range(8)]
wait("the ones too many", lambda: sum(program.poll() == 3 for program in many) == 3)
requests = json.loads(host.last("requests"))
assert len(requests) == 5, requests
for request in requests:
    assert len(request["name"]) == 40 and request["name"].isprintable(), request
    assert request["startedBy"].endswith("foxcultctl") and " › " in request["startedBy"], request
print("PASS few programs can wait at the same time, and their names cannot trick the eye")

other = Host()
other.tell("on")
wait("the problem", lambda: "Another Foxcult" in (other.last("problem") or ""))
other.process.communicate(timeout=10)
assert path.exists()
host.tell("off")
for program in many:
    assert program.wait(10) == 3
wait("no socket", lambda: not path.exists())
host.process.kill()
host.process.wait()
host = Host()
path.touch()
host.tell("on")
wait("socket", path.is_socket)
asking = subprocess.Popen([CONTROL, "tabs"], env=env, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
host.asked("foxcultctl")
host.process.communicate(timeout=10)
assert asking.wait(10) == 3 and not path.exists()
print("PASS turning it off or closing ends everything, and what a crash left does not matter")
