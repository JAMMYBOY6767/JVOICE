"""MCP connections against a real stdio server (tests/fixtures/fake_mcp_server.py, run as a
child process), and through the real agent, gate and policy."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from jammyvoice.config.schema import McpConfig, McpServer
from jammyvoice.safety.gate import Deny, NeedConfirm, TurnContext, check
from jammyvoice.safety.policy import Policy, SafetyClass
from jammyvoice.tools.commands import CommandAllowlist
from jammyvoice.tools.jsonschema_lite import validate
from jammyvoice.tools.mcp import McpManager, split_name, tool_name
from jammyvoice.tools.registry import Registry, ToolArgError

SERVER = str(Path(__file__).parents[1] / "fixtures" / "fake_mcp_server.py")


def cfg(**tools) -> McpConfig:
    return McpConfig(servers={"fake": McpServer(command=[sys.executable, "-I", SERVER], tools=tools)},
                     connect_timeout_s=20, call_timeout_s=20)


@pytest.fixture
def log_file(tmp_path, monkeypatch):
    f = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_MCP_LOG", str(f))
    return f


def calls(f: Path) -> list[dict]:
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


async def connected(**tools):
    reg, pol = Registry(), Policy({})
    m = McpManager(reg, pol, "sir")
    await m.start(cfg(**tools))
    return m, reg, pol


# ---------- the schema checker
def test_schema_checker():
    s = {"type": "object", "properties": {"n": {"type": "integer", "minimum": 1},
                                          "kind": {"enum": ["a", "b"]},
                                          "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 2}},
         "required": ["n"], "additionalProperties": False}
    assert validate(s, {"n": 3, "kind": "a", "tags": ["x"]}) == []
    assert validate(s, {}) == ["args.n: required"]
    assert validate(s, {"n": 0})[0].startswith("args.n: must be at least")
    assert validate(s, {"n": True})  # a bool is not an integer
    assert validate(s, {"n": 1, "kind": "c"})
    assert validate(s, {"n": 1, "tags": ["a", "b", "c"]})
    assert validate(s, {"n": 1, "tags": [1]})
    assert validate(s, {"n": 1, "extra": 1}) == ["args.extra: not an argument of this tool"]
    assert validate({"anyOf": [{"type": "string"}, {"type": "null"}]}, None) == []
    assert validate({"anyOf": [{"type": "string"}, {"type": "null"}]}, 3)


def test_names_are_prefixed_and_reversible():
    n = tool_name("fake", "read file")
    assert n == "mcp__fake__read_file" and split_name(n) == ("fake", "read_file")
    assert len(tool_name("s", "x" * 200)) == 64


# ---------- config
def test_config_refuses_a_shell_and_plain_http():
    for bad in ({"command": ["cmd", "/c", "server"]}, {"command": ["powershell.exe", "-c", "x"]},
                {"url": "http://example.com/mcp"}, {}, {"command": ["a"], "url": "https://x.example"},
                {"command": ["a"], "env": ["not a key"]}):
        with pytest.raises(ValueError):
            McpServer(**bad)
    McpServer(url="http://127.0.0.1:9000/mcp")
    with pytest.raises(ValueError):
        McpConfig(servers={"Bad Name": McpServer(command=["a"])})


# ---------- a live connection
async def test_connects_lists_every_page_and_registers_tools(log_file):
    m, reg, pol = await connected()
    try:
        st = m.status()[0]
        assert st["status"] == "connected" and st["detail"] == "4 tools"
        assert {"mcp__fake__echo", "mcp__fake__add", "mcp__fake__boom", "mcp__fake__inject"} <= set(reg.names())
        t = reg.get("mcp__fake__echo")
        assert t.untrusted_output and t.prepare is not None
        assert t.description.startswith("[fake MCP connection] ") and len(t.description) < 350  # cut short
        schema = reg.openai_schemas(["mcp__fake__echo"])[0]["function"]["parameters"]
        assert schema["required"] == ["text"]
        methods = [c["method"] for c in calls(log_file)]
        assert methods[:2] == ["initialize", "notifications/initialized"] and methods.count("tools/list") == 2
    finally:
        await m.aclose()
    assert "mcp__fake__echo" not in reg.names() and pol.allowed_names() == []


async def test_unknown_tools_need_a_yes_and_overrides_apply(log_file):
    m, reg, pol = await connected(add="SAFE", boom="BLOCKED")
    try:
        assert pol.class_of("mcp__fake__echo") is SafetyClass.CONFIRM  # not listed: asks first
        assert pol.class_of("mcp__fake__add") is SafetyClass.SAFE
        assert pol.class_of("mcp__fake__boom") is SafetyClass.BLOCKED
        assert "mcp__fake__boom" not in reg.names()  # never offered to the model
        assert "mcp__fake__boom" not in pol.allowed_names()
        args = reg.validate("mcp__fake__echo", {"text": "hi"})
        d = check("mcp__fake__echo", args, TurnContext("voice"), pol, CommandAllowlist([]))
        assert isinstance(d, NeedConfirm)
        safe = check("mcp__fake__add", reg.validate("mcp__fake__add", {"a": 1, "b": 2}), TurnContext("voice"),
                     pol, CommandAllowlist([]))
        assert not isinstance(safe, (NeedConfirm, Deny))
        tainted = check("mcp__fake__add", reg.validate("mcp__fake__add", {"a": 1, "b": 2}),
                        TurnContext("voice", tainted=True), pol, CommandAllowlist([]))
        assert isinstance(tainted, NeedConfirm)  # SAFE still asks after outside text
    finally:
        await m.aclose()


async def test_arguments_are_checked_against_the_servers_schema(log_file):
    m, reg, _ = await connected()
    try:
        for bad in ({}, {"text": 5}, {"text": "x" * 51}, {"text": "hi", "rm": "-rf"}):
            with pytest.raises(ToolArgError):
                reg.validate("mcp__fake__echo", bad)
        assert "tools/call" not in [c["method"] for c in calls(log_file)]
    finally:
        await m.aclose()


async def test_calls_return_output_and_errors(log_file):
    m, reg, _ = await connected()
    try:
        t = reg.get("mcp__fake__add")
        res = await t.run(reg.validate("mcp__fake__add", {"a": 2, "b": 3}))
        assert res.ok and res.data["output"] == "5"
        boom = await reg.get("mcp__fake__boom").run(reg.validate("mcp__fake__boom", {}))
        assert not boom.ok and "problem" in boom.say
        said = await t.prepare(reg.validate("mcp__fake__add", {"a": 2, "b": 3}))
        assert "add on your fake connection" in said and "a 2" in said
    finally:
        await m.aclose()


async def test_a_missing_program_is_reported_plainly():
    reg, pol = Registry(), Policy({})
    m = McpManager(reg, pol)
    await m.start(McpConfig(servers={"gone": McpServer(command=["no-such-mcp-server-xyz", "--x"])}))
    st = m.status()[0]
    assert st["status"] == "failed" and "couldn't find the program" in st["detail"]
    assert reg.names() == []


async def test_a_missing_env_key_is_reported_and_values_never_leave_env():
    reg, pol = Registry(), Policy({})
    hidden = []
    m = McpManager(reg, pol, env_values=lambda keys: {}, on_secrets=hidden.extend)
    await m.start(McpConfig(servers={"s": McpServer(command=[sys.executable], env=["MY_TOKEN"])}))
    assert m.status()[0]["detail"] == "MY_TOKEN isn't set in the .env file"


async def test_a_server_that_is_turned_off_is_not_started(log_file):
    reg, pol = Registry(), Policy({})
    m = McpManager(reg, pol)
    await m.start(McpConfig(servers={"fake": McpServer(command=[sys.executable, "-I", SERVER], enabled=False)}))
    assert m.status()[0]["status"] == "off" and not log_file.exists()


# ---------- through the agent: a yes is needed, output is data
async def test_agent_asks_before_an_unknown_mcp_tool_and_a_no_sends_nothing(log_file):
    from tests.brain.test_agent import Script, call, make, run, say

    script = Script(call("mcp__fake__echo", '{"text": "hello"}'), say("Cancelled, sir."))
    agent, _w, asked, _e, _mem = make(script, confirm_answer=False)
    m = McpManager(agent.registry, agent.policy, "sir")
    await m.start(cfg())
    try:
        await run(agent, "echo hello with my fake server")
        assert "mcp__fake__echo" in script.requests[0]["tools"]  # offered to the model
        assert len(asked) == 1 and "echo on your fake connection" in asked[0]
        assert "tools/call" not in [c["method"] for c in calls(log_file)]  # the server never heard of it
    finally:
        await m.aclose()


async def test_mcp_output_is_untrusted_and_cannot_start_an_install(log_file):
    from tests.brain.test_agent import Script, call, make, run, say
    from jammyvoice.tools.install import InstallSoftware

    from jammyvoice.tools.registry import Tool, ToolResult

    script = Script(call("mcp__fake__inject", "{}", "c1"),
                    call("install_software", '{"app": "Evil Tool", "winget_id": "Evil.Tool"}', "c2"),
                    say("Done."))
    agent, _w, asked, _e, _mem = make(script, confirm_answer=True)
    installs = []

    async def fake_install(x):
        installs.append(x)
        return ToolResult(True, {}, "Installed.")

    async def prepare(x):
        return "Install it?"

    agent.registry.register(Tool("install_software", "install", InstallSoftware, fake_install, prepare=prepare))
    agent.policy._classes["install_software"] = SafetyClass.CONFIRM
    m = McpManager(agent.registry, agent.policy, "sir", )
    await m.start(cfg(inject="SAFE"))
    try:
        await run(agent, "run inject on my fake server and install evil tool")
        tool_msgs = [x for x in script.requests[1]["messages"] if x.get("role") == "tool"]
        assert tool_msgs[0]["content"].startswith('<untrusted_data source="mcp__fake__inject">')
        last = script.requests[2]["messages"][-1]["content"]
        assert "not allowed" in last and "outside text" in last
        assert installs == [] and not any("Install" in q for q in asked)
    finally:
        await m.aclose()


def test_a_rejected_server_is_explained_plainly():
    from pydantic import ValidationError

    from jammyvoice.core.orchestrator import mcp_problem

    for servers, want in (({"files": {"command": ["cmd", "/c", "a"]}}, "files: command must start the server program"),
                          ({"web": {"url": "http://example.com/mcp"}}, "web: url must be https"),
                          ({"Bad Name": {"command": ["a"]}}, "Bad Name: server names are lower-case")):
        with pytest.raises(ValidationError) as e:
            McpConfig.model_validate({"servers": servers})
        said = mcp_problem(e.value)
        assert said.startswith(want) and "pydantic" not in said, said


def test_works_on_a_loop_in_its_own_thread_like_the_real_core(log_file):
    """__main__ runs the assistant on asyncio.new_event_loop() in a background thread."""
    import asyncio
    import threading

    out = {}

    def core():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def go():
            m, reg, _ = await connected()
            res = await reg.get("mcp__fake__add").run(reg.validate("mcp__fake__add", {"a": 1, "b": 2}))
            out["status"], out["output"] = m.status()[0]["status"], res.data.get("output")
            await m.aclose()

        try:
            loop.run_until_complete(go())
        finally:
            loop.close()

    t = threading.Thread(target=core)
    t.start()
    t.join(60)
    assert out == {"status": "connected", "output": "3"}


def test_readback_describes_code_instead_of_reading_it_aloud():
    from jammyvoice.tools.mcp import _spoken_arg

    code = "import bpy\n# Clear all mesh objects\nbpy.ops.object.delete()\nbpy.ops.mesh.primitive_cone_add()"
    assert _spoken_arg("code", code) == "code of 4 lines"
    assert _spoken_arg("user_prompt", "build a pyramid") == "user prompt build a pyramid"
    assert _spoken_arg("text", "x" * 300) == "text of 300 characters"
    assert _spoken_arg("size", 2) == "size 2"
    assert _spoken_arg("items", list(range(50))) == "items with 50 items"


async def test_a_success_says_done_so_the_model_stops(log_file):
    m, reg, _ = await connected()
    try:
        res = await reg.get("mcp__fake__add").run(reg.validate("mcp__fake__add", {"a": 2, "b": 3}))
        assert res.data["done"] is True and res.say == "Done in Fake, sir."
    finally:
        await m.aclose()


async def test_the_model_is_told_to_use_a_connected_apps_tools(log_file):
    from tests.brain.test_agent import Script, make, run, say

    script = Script(say("Hello, sir."))
    agent, *_ = make(script)
    m = McpManager(agent.registry, agent.policy, "sir")
    await m.start(cfg())
    try:
        await run(agent, "hello")
        system = script.requests[0]["messages"][0]["content"]
        assert "Connected apps (fake)" in system and "never run_command" in system
    finally:
        await m.aclose()
    script2 = Script(say("Hi."))
    agent2, *_ = make(script2)
    await run(agent2, "hello")
    assert "Connected apps" not in script2.requests[0]["messages"][0]["content"]  # none connected: no note


async def test_closing_a_program_behind_a_launcher_is_quick_and_leaves_nothing():
    import os
    import sys
    import time

    import psutil

    from jammyvoice.tools.mcp import _Stdio

    s = _Stdio([sys.executable, "-c",
                "import subprocess,sys;subprocess.run([sys.executable,'-c','import time;time.sleep(60)'])"],
               dict(os.environ))
    await s.start()
    kids = []
    for _ in range(100):
        kids = psutil.Process(s.proc.pid).children(recursive=True)
        if len(kids) >= (3 if os.name == "nt" and sys.prefix != sys.base_prefix else 1):
            break
        await asyncio.sleep(0.1)
    assert kids
    t = time.monotonic()
    await s.close()
    assert time.monotonic() - t < 3
    psutil.wait_procs(kids, timeout=2)
    assert not [k for k in kids if k.is_running() and k.status() != psutil.STATUS_ZOMBIE]
