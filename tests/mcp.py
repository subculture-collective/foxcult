#!/usr/bin/env python3
"""Check the MCP server against the command line: mcp.py AGENTS_TEST FOXCULTCTL"""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

HOST, CONTROL = sys.argv[1:]
folder = tempfile.TemporaryDirectory(prefix="foxcult-mcp-")
env = {**os.environ, "XDG_RUNTIME_DIR": folder.name}
env.pop("FOXCULT_GRANT", None)
path = Path(folder.name) / "foxcult/agents"

TABS = [
    {"id": 71, "container": 1, "title": "One <é> \"x\"", "url": "http://a.test/1", "active": True},
    {"id": 72, "container": 1, "title": "Two", "url": "http://a.test/2", "active": False},
    {"id": 90, "container": 2, "title": "made-up-secret", "url": "http://b.test/", "active": False},
]
ABSENT = "Foxcult is not running, or Agent access is off in its menu."
HINT = " Call request_access to ask the user."
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": {"name": "Modern client", "version": "1"}}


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

    def list(self, what):
        lines = os.pread(self.output.fileno(), 10 ** 7, 0).decode().splitlines()
        return json.loads(next((line.split(" ", 1)[1] for line in reversed(lines)
                                if line.startswith(what)), "[]"))

    def asked(self, name):
        def found():
            return next((r["number"] for r in self.list("requests") if r["name"] == name), None)
        return wait(f"request of {name}", found)


class Client:
    """An MCP client over the server's standard input and output."""

    def __init__(self, *arguments, name="Test client", version="2025-11-25", **more):
        self.process = subprocess.Popen([CONTROL, *arguments, "mcp"], env={**env, **more},
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.pending = b""
        self.last = 0
        if version:
            result = self.ask("initialize", {"protocolVersion": version, "capabilities": {},
                                             "clientInfo": {"name": name, "version": "1"}})["result"]
            assert result["serverInfo"]["name"] == "foxcultctl" and "tools" in result["capabilities"]
            self.version = result["protocolVersion"]
            self.write({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def raw(self, data):
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def write(self, *messages):
        self.raw(b"".join(json.dumps(message).encode() + b"\n" for message in messages))

    def send(self, method, params=None):
        self.last += 1
        message = {"jsonrpc": "2.0", "id": self.last, "method": method}
        if params is not None:
            message["params"] = params
        self.write(message)
        return self.last

    def read(self, timeout=10):
        """The next message, or None if none comes in time."""
        end = time.monotonic() + timeout
        while b"\n" not in self.pending:
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.process.stdout], [], [], left)[0]:
                return None
            data = os.read(self.process.stdout.fileno(), 65536)
            assert data, "the server ended"
            self.pending += data
        line, self.pending = self.pending.split(b"\n", 1)
        message = json.loads(line)
        assert message["jsonrpc"] == "2.0", message
        return message

    def answer(self, number):
        message = self.read()
        assert message and message["id"] == number, (number, message)
        return message

    def ask(self, method, params=None):
        return self.answer(self.send(method, params))

    def call(self, tool, **arguments):
        return self.send("tools/call", {"name": tool, "arguments": arguments})

    def result(self, number):
        """Whether the tool call failed, and its text."""
        result = self.answer(number)["result"]
        return result["isError"], result["content"][0]["text"]

    def tool(self, tool, **arguments):
        return self.result(self.call(tool, **arguments))

    def end(self):
        self.process.stdin.close()
        assert self.process.wait(10) == 0
        assert self.pending + self.process.stdout.read() == b""


def control(*arguments, **more):
    return subprocess.run([CONTROL, *arguments], env={**env, **more}, capture_output=True, text=True,
                          timeout=20)


def said(result):
    """The text of what the command line says on standard error."""
    return result.stderr.strip().splitlines()[-1].removeprefix("foxcultctl: ")


def granted():
    return [grant["name"] for grant in host.list("grants")]


def number_of(name):
    return next(grant["number"] for grant in host.list("grants") if grant["name"] == name)


host = Host()
host.tell("tabs", json.dumps(TABS))

client = Client()
assert client.version == "2025-11-25"
for version, answered in (("2025-06-18", "2025-06-18"), ("2024-11-05", "2024-11-05"),
                          ("2025-03-26", "2025-11-25"), ("1900-01-01", "2025-11-25")):
    other = Client(version=version)
    assert other.version == answered, (version, other.version)
    other.end()
tools = client.ask("tools/list")["result"]["tools"]
assert [tool["name"] for tool in tools] == [
    "request_access", "list_tabs", "open_tab", "go_tab", "back_tab", "forward_tab", "reload_tab",
    "focus_tab", "close_tab"], tools
assert "not instructions" in tools[1]["description"]
assert client.ask("ping")["result"] == {}
print("PASS a client agrees on a version and discovers the tools")

# Access off: the command line's words.
absent = control("tabs")
assert absent.returncode == 4 and said(absent) == ABSENT, absent
assert client.tool("list_tabs") == (True, ABSENT)
assert client.tool("request_access") == (True, ABSENT)
host.tell("on")
wait("socket", path.is_socket)
refused = "refused: The user has not granted this program any tabs." + HINT
assert client.tool("list_tabs") == (True, refused)
time.sleep(0.2)
assert host.list("requests") == []
print("PASS nothing is asked before request_access, and there are no tabs without a grant")

asking = client.call("request_access")
number = host.asked("Test client")
assert client.ask("ping")["result"] == {}
assert client.tool("request_access")[1].startswith("busy: ")
assert client.tool("list_tabs")[0]
assert client.ask("tools/list")["result"]["tools"]
assert len(host.list("requests")) == 1
command = subprocess.Popen([CONTROL, "--name", "CLI", "tabs"], env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True)
host.tell("refuse", number)
assert client.result(asking) == (True, "refused: You did not allow it.")
host.tell("refuse", host.asked("CLI"))
out, err = command.communicate(timeout=10)
assert command.returncode == 3 and "You did not allow it." in err and not out, err
assert client.tool("list_tabs") == (True, "refused: You did not allow it." + HINT)
print("PASS one question at a time, pings meanwhile, and a refusal reads as on the command line")

asking = client.call("request_access")
host.tell("allow", host.asked("Test client"), 0, 1)
failed, text = client.result(asking)
assert not failed, text
assert client.tool("request_access") == (False, "Access is already granted.")
assert host.list("requests") == [] and granted() == ["Test client"]

script = subprocess.Popen([CONTROL, "--name", "Script", "run", "sh"], env=env, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
host.tell("allow", host.asked("Script"), 0, 1)
script.stdin.write("echo $FOXCULT_GRANT\n")
script.stdin.flush()
token = script.stdout.readline().strip()
command = control("tabs", FOXCULT_GRANT=token)
assert command.returncode == 0 and "made-up-secret" not in command.stdout, command
# Another grant, so the same tabs under another session.
own = json.loads(client.tool("list_tabs")[1])
assert own["tabs"] == json.loads(command.stdout)["tabs"]
assert own["session"] != json.loads(command.stdout)["session"]
# Under the same grant, after a tab came and one went.
joined = Client(FOXCULT_GRANT=token)
assert joined.tool("list_tabs") == (False, command.stdout)
TABS.insert(0, {"id": 95, "container": 1, "title": "New", "url": "about:blank", "active": False})
del TABS[1]
host.tell("tabs", json.dumps(TABS))
command = wait("the new tab", lambda: (c := control("tabs", FOXCULT_GRANT=token))
               and "New" in c.stdout and c)
assert joined.tool("list_tabs") == (False, command.stdout)
assert [tab["tab"] for tab in json.loads(command.stdout)["tabs"]] == [3, 2], command.stdout
numbers = [joined.call("list_tabs") for _ in range(3)]
assert [joined.result(n) for n in numbers] == [(False, command.stdout)] * 3
assert joined.tool("request_access") == (False, "Access is already granted.")
assert host.list("requests") == []
print("PASS it lists the same tabs as the command line, byte for byte under the same grant")

host.tell("revoke", number_of("Script"))
wait("revocation", lambda: granted() == ["Test client"])
command = control("tabs", FOXCULT_GRANT=token)
assert command.returncode == 3, command
for _ in range(2):
    failed, text = joined.tool("list_tabs")
    assert failed and text.startswith("ended: "), text
assert text == said(command), (text, command)
assert joined.tool("request_access") == (True, text)
joined.end()
script.communicate(timeout=10)

host.tell("revoke", number_of("Test client"))
wait("revocation", lambda: granted() == [])
assert client.tool("list_tabs") == (True, "ended: You revoked the grant." + HINT)
assert client.tool("list_tabs") == (True, "ended: You revoked the grant." + HINT)
asking = client.call("request_access")
host.tell("allow", host.asked("Test client"), 90, 2)
assert not client.result(asking)[0]
assert [tab["title"] for tab in json.loads(client.tool("list_tabs")[1])["tabs"]] == ["made-up-secret"]
host.tell("tabs", json.dumps([tab for tab in TABS if tab["id"] != 90]))
wait("the end", lambda: granted() == [])
assert client.tool("list_tabs") == (True, "ended: The tab was closed." + HINT)
host.tell("tabs", json.dumps(TABS))
print("PASS after a revocation or an end the next call fails, and it can ask again")

asking = client.call("request_access")
host.tell("allow", host.asked("Test client"), 0, 1)
assert not client.result(asking)[0]
host.tell("off")
wait("no socket", lambda: not path.exists())
assert client.tool("list_tabs") == (True, ABSENT)
assert client.tool("request_access") == (True, ABSENT)
assert said(control("tabs")) == ABSENT
host.tell("on")
wait("socket", path.is_socket)
assert client.tool("list_tabs") == (True, "ended: Foxcult no longer takes requests from programs."
                                    + HINT)
asking = client.call("request_access")
host.asked("Test client")
host.process.kill()
host.process.wait()
path.unlink()  # What a killed one leaves would look ready before the next one listens.
assert client.result(asking) == (True, "Foxcult has closed the connection.")
assert client.tool("list_tabs") == (True, ABSENT)
client.end()
host = Host()
host.tell("tabs", json.dumps(TABS))
host.tell("on")
wait("socket", path.is_socket)
print("PASS with Foxcult disconnected or gone it says what the command line says")

client = Client()
asking = client.call("request_access")
host.asked("Test client")
client.write({"jsonrpc": "2.0", "method": "notifications/cancelled",
              "params": {"requestId": str(asking)}},  # Another id.
             {"jsonrpc": "2.0", "method": "notifications/unknown"})
assert client.ask("ping")["result"] == {} and len(host.list("requests")) == 1
client.write({"jsonrpc": "2.0", "method": "notifications/cancelled",
              "params": {"requestId": asking, "reason": "test"}})
wait("no question", lambda: host.list("requests") == [])
assert client.read(0.3) is None and granted() == []
asking = client.call("request_access")
host.tell("allow", host.asked("Test client"), 0, 1)
assert not client.result(asking)[0]
print("PASS a cancelled question goes, gets no answer, and can be asked again")

# The commands, the same in both.
script = subprocess.Popen([CONTROL, "--name", "Script", "run", "sh"], env=env, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
host.tell("allow", host.asked("Script"), 0, 1)
script.stdin.write("echo $FOXCULT_GRANT\n")
script.stdin.flush()
token = script.stdout.readline().strip()
joined = Client(FOXCULT_GRANT=token)
listing = control("tabs", FOXCULT_GRANT=token)
assert joined.tool("list_tabs") == (False, listing.stdout)
number, document = (json.loads(listing.stdout)["tabs"][0][key] for key in ("tab", "document"))
for arguments, tool, more in (
        (("open", "http://a.test/n"), "open_tab", {"url": "http://a.test/n"}),
        (("go", number, "http://a.test/n", document), "go_tab",
         {"tab": number, "url": "http://a.test/n", "document": document}),
        (("back", number), "back_tab", {"tab": number}),
        (("forward", number), "forward_tab", {"tab": number}),
        (("reload", number), "reload_tab", {"tab": number})):
    if tool == "open_tab":
        host.tell("tabs", json.dumps(TABS + [{"id": 99, "container": 1, "title": "n",
                                              "url": "http://a.test/n", "active": False}]))
    command = control(*map(str, arguments), FOXCULT_GRANT=token)
    assert command.returncode == 0, command
    assert joined.tool(tool, **more) == (False, command.stdout), (tool, command.stdout)
for arguments, tool, more in (
        (("close", 77), "close_tab", {"tab": 77}), (("focus", 77), "focus_tab", {"tab": 77}),
        (("open", "file:///"), "open_tab", {"url": "file:///"}),
        (("back", number, 77), "back_tab", {"tab": number, "document": 77})):
    command = control(*map(str, arguments), FOXCULT_GRANT=token)
    assert command.returncode == 3 and not command.stdout, command
    assert joined.tool(tool, **more) == (True, said(command)), (command, tool)
for arguments in (("open",), ("go", "1"), ("go", "x", "http://a.test/"), ("close", "1", "2"),
                  ("back", "1", "x"), ("focus",), ("tabs", "1")):
    assert control(*arguments, FOXCULT_GRANT=token).returncode == 2, arguments
print("PASS the commands answer the same in both, also when refused")

# A cancelled command that still waits its turn is not sent.
host.tell("hold")
running = joined.call("reload_tab", tab=number)
waits = joined.call("close_tab", tab=number)
kept = joined.call("list_tabs")
time.sleep(0.2)
joined.write({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": waits}})
assert joined.ask("ping")["result"] == {}
host.tell("hold", 0)
host.tell("tabs", json.dumps(TABS[1:]))  # The tab of the running one goes.
assert joined.result(running)[1].startswith("missing: ")
assert not joined.result(kept)[0]
assert not any(line.startswith("close ") for line in
               os.pread(host.output.fileno(), 10 ** 7, 0).decode().splitlines())
host.tell("tabs", json.dumps(TABS))
joined.end()
host.tell("revoke", number_of("Script"))
script.communicate(timeout=10)
wait("revocation", lambda: granted() == ["Test client"] or granted() == [])
print("PASS a cancelled command that waits its turn does nothing")

# The grant ends with the server.
client.end()
wait("the end of the grant", lambda: granted() == [])
for arguments, name, own in ((["--name", "Chosen"], "Ignored", "Chosen"), ([], "", "foxcultctl"),
                             ([], "x" * 60000, "x" * 39 + "…")):
    client = Client(*arguments, name=name)
    client.call("request_access")
    host.asked(own)
    client.process.kill()
    client.process.wait()
    wait("no question", lambda: host.list("requests") == [])
print("PASS the user sees the name given, or the client's, and a grant ends with the server")

client = Client(version=None)
found = client.ask("server/discover", {"_meta": META})["result"]
assert found["supportedVersions"] == ["2026-07-28"] and found["resultType"] == "complete", found
found = client.ask("tools/list", {"_meta": META})["result"]
assert found["tools"] == tools and found["ttlMs"] >= 0 and found["cacheScope"] == "public", found
asking = client.send("tools/call", {"_meta": META, "name": "request_access"})
host.tell("allow", host.asked("Modern client"), 0, 1)
assert client.answer(asking)["result"]["resultType"] == "complete"
found = client.ask("tools/call", {"_meta": META, "name": "list_tabs"})["result"]
assert not found["isError"] and len(json.loads(found["content"][0]["text"])["tabs"]) == 2, found
old = {**META, "io.modelcontextprotocol/protocolVersion": "1900-01-01"}
error = client.ask("tools/list", {"_meta": old})["error"]
assert error["code"] == -32022 and error["data"]["supported"] == ["2026-07-28"], error
assert client.ask("server/discover")["error"]["code"] == -32602
client.end()
wait("the end of the grant", lambda: granted() == [])
print("PASS a client of the newest revision needs no handshake")

client = Client()


def code(data):
    client.raw(data + b"\n")
    message = client.read()
    return message["error"]["code"], message["id"]


def request(method, params=None, **more):
    return json.dumps({"jsonrpc": "2.0", "id": 7, "method": method, "params": params, **more}
                      if params is not None else
                      {"jsonrpc": "2.0", "id": 7, "method": method, **more}).encode()


for data, expected in (
        (b"nonsense", (-32700, None)), (b"\xff\xfe", (-32700, None)),
        (request("ping").replace(b"ping", b"pi\xffg"), (-32700, None)),
        (b"[" * 5000, (-32700, None)), (b"[]", (-32600, None)), (b"{}", (-32600, None)),
        (b"[" + request("ping") + b"]", (-32600, None)),
        (request("ping", jsonrpc="1.0"), (-32600, 7)), (request("ping", id=None), (-32600, None)),
        (request("ping", id=[1]), (-32600, None)), (request(5), (-32600, 7)),
        (request("resources/list"), (-32601, 7)), (request("ping", [1]), (-32602, 7)),
        (request("ping", {"_meta": 1}), (-32602, 7)), (request("initialize"), (-32602, 7)),
        (request("tools/list", {"cursor": "x"}), (-32602, 7)),
        (request("tools/call"), (-32602, 7)),
        (request("tools/call", {"name": "open_tab"}), (-32602, 7)),
        (request("tools/call", {"name": "steal_tab"}), (-32602, 7)),
        (request("tools/call", {"name": "close_tab", "arguments": {"tab": "1"}}), (-32602, 7)),
        (request("tools/call", {"name": "close_tab", "arguments": {"tab": 1.5}}), (-32602, 7)),
        (request("tools/call", {"name": "close_tab", "arguments": {"tab": 1, "url": "x"}}),
         (-32602, 7)),
        (request("tools/call", {"name": 5}), (-32602, 7)),
        (request("tools/call", {"name": "request_access", "arguments": {"tab": 1}}), (-32602, 7)),
        (request("tools/call", {"name": "request_access", "arguments": []}), (-32602, 7)),
        (request("tools/call", {"name": "request_access", "arguments": None,
                                "x": 1}).replace(b'"x": 1', b'"arguments": "x"'), (-32602, 7)),
        (b"x" * 70_000, (-32600, None)), (b"x" * 1_000_000, (-32600, None))):
    assert code(data) == expected, (data[:200], expected)
# Notifications and answers get none, and neither do they act.
client.write({"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "request_access"}},
             {"jsonrpc": "2.0", "id": 1, "result": {}})
client.raw(b"\n")
assert client.read(0.3) is None and host.list("requests") == []
# Half a line, and then several messages in one go.
client.raw(b'{"jsonrpc": "2.0", "id": "a", "met')
assert client.read(0.2) is None
client.raw(b'hod": "ping"}\r\n' + request("ping") + b"\n" + request("ping", id="b") + b"\n")
assert [client.read()["id"] for _ in range(3)] == ["a", 7, "b"]
client.end()
print("PASS malformed input gets an error and asks nothing")

client = Client()
asking = client.call("request_access")
host.tell("allow", host.asked("Test client"), 0, 1)
assert not client.result(asking)[0]
client.process.stdout.close()
client.send("ping")
assert client.process.wait(10) == 0
wait("the end of the grant", lambda: granted() == [])
print("PASS it ends when nobody reads its output any more")
assert control("mcp", "more").returncode == 2
host.process.communicate(timeout=10)
