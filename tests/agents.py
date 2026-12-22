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


def listed(said):
    """The tabs that `tabs` printed, without their documents, which the fake engine makes up."""
    reply = json.loads(said)
    assert set(reply) == {"session", "tabs"} and len(reply["session"]) == 16, reply
    for tab in reply["tabs"]:
        assert tab.pop("document") > 0, tab
    return reply["tabs"]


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
        return code, listed(said) if code == 0 else said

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
             talk({"do": "close", "tab": 1}), talk({"do": "steal"}),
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


def said_count(line):
    """How often the host has been asked to focus or close a tab."""
    return os.pread(host.output.fileno(), 10 ** 7, 0).decode().count(line + "\n")


def seen(what, at=-1):
    """What the host printed about a command for the engine or itself."""
    lines = os.pread(host.output.fileno(), 10 ** 7, 0).decode().splitlines()
    found = [line.split(" ", 1)[1] for line in lines if line.startswith(what + " ")]
    return [json.loads(line) for line in found] if at is None else json.loads(found[at])


class Connection:
    """A socket with a grant, so that commands can wait."""

    def __init__(self, name="Raw", tab=0, container=1, token=None):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(10)
        self.socket.connect(str(path))
        self.got = self.socket.makefile("rb")
        if token:
            self.send("join", token=token)
            self.session = self.read()["session"]
        else:
            self.send("ask", name=name)
            host.tell("allow", host.asked(name), tab, container)
            reply = self.read()
            self.token, self.session = reply["token"], reply["session"]

    def send(self, what, **more):
        self.socket.sendall(json.dumps({"do": what, **more}).encode() + b"\n")

    def read(self):
        line = self.got.readline()
        return json.loads(line) if line else None

    def ask(self, what, **more):
        self.send(what, **more)
        return self.read()

    def code(self, what, **more):
        reply = self.ask(what, **more)
        assert reply["ok"] is False and reply["message"], reply
        return reply["error"]

    def close(self):
        self.got.close()
        self.socket.close()


def tabs_are(*tabs):
    host.tell("tabs", json.dumps(list(tabs)))


ONE, TWO, THREE = ({"id": id, "container": container, "title": title, "url": url,
                    "active": active, "discarded": False} for id, container, title, url, active in (
    (71, 1, "One", "http://a.test/1", True), (72, 1, "Two", "http://a.test/2", False),
    (90, 2, SECRET, "http://b.test/", False)))
host = Host()
tabs_are(ONE, TWO, THREE)
host.tell("spaces", json.dumps([{"container": 1}, {"container": 2}]))
host.tell("rules", json.dumps([{"host": "ruled.test", "container": 2},
                               {"host": "mine.test", "container": 1}]))
host.tell("essentials", json.dumps([{"url": "https://pinned.test/start", "container": 2},
                                    {"url": "https://anywhere.test/", "container": -1}]))
host.tell("on")
wait("socket", path.is_socket)

first = Connection("First")
tabs = first.ask("tabs")["tabs"]
assert [(tab["tab"], tab["document"]) for tab in tabs] == [(1, 1), (2, 2)], tabs
second = Connection("Second", container=2)
assert second.session != first.session
reply = first.ask("go", tab=2, url="HTTP://A.test/x y", document=2)
assert reply == {"ok": True, "session": first.session, "tab": 2, "title": TWO["title"],
                 "url": TWO["url"], "active": False, "document": 2}, reply
command = seen("engine")
assert command == {"number": command["number"], "what": "go", "tab": 72, "container": 1,
                   "url": "http://a.test/x%20y", "document": 720}, command
for what in ("back", "forward", "reload"):
    assert first.ask(what, tab=1)["ok"]
    assert seen("engine") == {"number": seen("engine")["number"], "what": what, "tab": 71}
reply = first.ask("go", tab=1, url="http://mine.test/")
assert reply["ok"], reply
assert first.ask("go", tab=1, url="http://anywhere.test/")["ok"]
assert second.ask("tabs")["ok"]
assert second.ask("go", tab=1, url="http://pinned.test/")["ok"]
print("PASS a command goes to the engine for the tab with the program's number, with a session")

asked = len(seen("engine", None))
for tab in (0, 3, -1, "1", 1.5, None):
    assert first.code("go", tab=tab, url="http://a.test/") == "missing", tab
assert first.code("close", tab=3) == "missing"
for url in ("file:///etc/passwd", "about:config", "javascript:alert(1)", "a.test", "", 5):
    assert first.code("open", url=url) == "invalid", url
    assert first.code("go", tab=1, url=url) == "invalid", url
assert first.code("back", tab=1, document="1") == "invalid"
assert first.code("back", tab=1, document=710) == "stale"  # The engine's number, never given.
messages = set()
for url in ("http://ruled.test/", "https://user@ruled.test:8/a", "http://pinned.test/other"):
    for reply in (first.ask("open", url=url), first.ask("go", tab=1, url=url)):
        assert reply["error"] == "refused", reply
        messages.add(reply["message"])
assert messages == {"Foxcult does not open this address in this Space."}, messages
for space in ({"container": 1, "archived": True}, {"container": 1, "missing": True}):
    host.tell("spaces", json.dumps([space]))
    for what, more in (("open", {"url": "http://a.test/"}), ("go", {"tab": 1, "url": "http://a.test/"}),
                       ("back", {"tab": 1}), ("focus", {"tab": 1}), ("close", {"tab": 1})):
        assert first.code(what, **more) == "refused", (space, what)
    assert first.ask("tabs")["ok"]
host.tell("spaces", json.dumps([{"container": 1}]))
asked += 2  # The two lists.
tabs_are(ONE, {**TWO, "discarded": True}, THREE)
assert first.code("reload", tab=2) == "refused"
tabs_are(ONE, {**TWO, "crashed": True}, THREE)
assert first.code("back", tab=2) == "refused"
tabs_are(ONE, TWO, THREE)
assert len(seen("engine", None)) == asked
assert not [line for line in os.pread(host.output.fileno(), 10 ** 7, 0).decode().splitlines()
            if line.startswith(("focus ", "close "))]
print("PASS each refusal has its code, and nothing is asked of the engine")

host.tell("busy", 1)
assert first.code("focus", tab=2) == "busy"
for what, more in (("close", {}), ("reload", {}), ("go", {"url": "http://a.test/"})):
    assert first.code(what, tab=1, **more) == "busy", what  # The tab in front.
assert first.ask("reload", tab=2)["ok"]
first.send("close", tab=2)
wait("close", lambda: said_count("close 72") == 1)
tabs_are(ONE, THREE)
assert first.read() == {"ok": True, "session": first.session, "tab": 2}
assert first.code("back", tab=2) == "missing"
host.tell("busy", 0)
tabs_are(ONE, TWO, THREE)  # Another tab, which gets its own number.
tabs_are(ONE, {**TWO, "id": 73}, THREE)
assert [tab["tab"] for tab in first.ask("tabs")["tabs"]] == [1, 3]
first.send("focus", tab=3)
wait("focus", lambda: said_count("focus 73") == 1)
tabs_are({**ONE, "active": False}, {**TWO, "id": 73, "active": True}, THREE)
reply = first.read()
assert reply["ok"] and reply["active"] and reply["document"] == 3, reply
print("PASS what changes the page in front is refused while the user is busy")

tabs_are(ONE, TWO, THREE)
first.ask("tabs")
host.tell("leave", 72)
for what, more in (("go", {"url": "http://a.test/"}), ("reload", {}), ("close", {})):
    assert first.code(what, tab=2, **more) == "asks"
    assert first.code(what, tab=1, **more) == "busy"  # Another question would answer this one.
host.tell("leave", 0)
for what, more in (("close", {}), ("reload", {})):
    number = [t["tab"] for t in first.ask("tabs")["tabs"] if t["title"] == "Two"][0]
    host.tell("hold")
    first.send(what, tab=number, **more)
    time.sleep(0.2)
    host.tell("leave", 72)
    reply = first.read()
    assert reply["error"] == "asks", reply
    host.tell("leave", 0)
    host.tell("hold", 0)
print("PASS a page that asks before it is left answers with asks")

third = Connection("Third", container=2)
number = third.ask("tabs")["tabs"][0]["tab"]
first.send("close", tab=2)
wait("close", lambda: said_count("close 72") == 3)
assert third.code("close", tab=number) == "busy"
tabs_are(ONE, THREE)
assert first.read()["ok"]
third.send("close", tab=number)
wait("the other close", lambda: said_count("close 90") == 1)
tabs_are(ONE)
assert third.read()["ok"]
third.close()
tabs_are(ONE, TWO, THREE)
print("PASS one tab closes at a time")

host.tell("hold")
first.send("go", tab=1, url="http://a.test/slow")
first.send("tabs")  # Waits for its turn.
also = Connection(token=first.token)
also.send("tabs")
wait("the other connection's list", lambda: seen("engine")["what"] == "tabs")
number = seen("engine")["number"]
host.tell("done", json.dumps({"number": number, "documents": {}}))
assert also.read()["ok"]
assert [c["what"] for c in seen("engine", None)[-2:]] == ["go", "tabs"]
first.socket.settimeout(0.3)
with contextlib.suppress(TimeoutError):
    raise AssertionError(first.read())
first.socket.settimeout(10)
first.got = first.socket.makefile("rb")
number = seen("engine", -2)["number"]
host.tell("done", json.dumps({"number": number, "error": "stale"}))
assert first.read()["error"] == "stale"
wait("the next command", lambda: seen("engine")["number"] > number + 1)
host.tell("done", json.dumps({"number": seen("engine")["number"], "documents": {}}))
assert first.read()["ok"]
print("PASS one connection's commands run one after the other, and do not hold up another's")

host.tell("limit", 300)
assert first.code("reload", tab=1) == "timeout"
host.tell("limit", 30000)
first.send("open", url="http://a.test/new")
wait("the command", lambda: seen("engine")["what"] == "open")
number = seen("engine")["number"]
host.tell("done", json.dumps({"number": number, "tab": 99, "url": "http://a.test/new",
                              "title": "Fresh", "document": 990}))
time.sleep(0.2)  # Not yet in the list.
tabs_are(ONE, TWO, THREE, {**ONE, "id": 99, "active": False})
reply = first.read()
assert reply["ok"] and reply["title"] == "Fresh" and reply["document"] > 3, reply
print("PASS a command gives up in time, and a new tab is told once it is listed")

first.send("go", tab=1, url="http://a.test/slow")
wait("the command", lambda: seen("engine")["what"] == "go")
pending = seen("engine")["number"]
host.tell("revoke", next(g["number"] for g in json.loads(host.last("grants"))
                         if g["name"] == "First"))
reply = first.read()
assert reply["error"] == "ended" and reply["over"] and first.read() is None, reply
assert also.read()["error"] == "ended"
host.tell("done", json.dumps({"number": pending, "tab": 71, "document": 1}))
print("PASS revoking while a command waits ends it at once")

host.tell("hold", 0)
third = Connection("Third", tab=72)
assert third.ask("tabs")["tabs"][0]["tab"] == 1
assert third.code("open", url="http://a.test/") == "refused"
assert third.code("close", tab=2) == "missing"
closed = said_count("close 72")
third.send("close", tab=1)
wait("close", lambda: said_count("close 72") > closed)
tabs_are(ONE, THREE)
assert third.read() == {"ok": True, "session": third.session, "tab": 1}
assert third.read()["error"] == "ended"
print("PASS a grant for one tab opens none, and closing it is answered before the grant ends")
host.process.communicate(timeout=10)
