"""The nexus_* voice tools, the real fake NEXUS end to end, and the wiring into the assistant."""

import asyncio
import sys
from pathlib import Path

from jammyvoice.nexus.tool import register_nexus
from jammyvoice.tools import args as A
from jammyvoice.tools.registry import Registry, ToolArgError
from tests.nexus.test_service import make

SERVER = str(Path(__file__).parents[2] / "fake_nexus" / "server.py")


def tools(svc, packets=None):
    reg = Registry()
    register_nexus(reg, svc, "sir", lambda o: (packets.append(o) if packets is not None else None) or {"o": o})
    return reg


async def run(reg, name, **args):
    return await reg.get(name).run(reg.validate(name, args))


async def test_delegate_reads_back_first_and_says_why_not_when_nexus_is_down():
    svc, port, *_ = make()
    reg = tools(svc)
    t = reg.get("nexus_delegate")
    x = A.NexusDelegate(objective="fix the failing test in JVOICE", capability="autopilot", folders=["C:/code/jvoice"])
    try:
        await t.prepare(x)
        raise AssertionError("should have refused")
    except ToolArgError as e:
        assert e.message == svc.why  # not connected yet: said before anything is asked
    await svc.connect()
    assert await t.prepare(x) == "Hand this to NEXUS as coding in C:/code/jvoice: fix the failing test in JVOICE?"
    res = await t.run(x)
    assert res.ok and res.say == "Handed to NEXUS, sir. I'll tell you when it's done."


async def test_the_untrusted_tools_are_marked_and_the_rest_are_not():
    svc, *_ = make()
    reg = tools(svc)
    marked = {n for n in reg.names() if reg.get(n).untrusted_output}
    assert marked == {"nexus_jobs", "nexus_result", "nexus_recall"}


async def test_jobs_result_cancel_answer_quiet_and_recall_by_voice():
    svc, port, ledger, said, *_ = make()
    await svc.connect()
    packets = []
    reg = tools(svc, packets)
    assert (await run(reg, "nexus_jobs")).say == "Nothing is running with NEXUS, sir."
    await run(reg, "nexus_delegate", objective="research local vision models")
    await run(reg, "nexus_delegate", objective="compare cheap microphones")
    assert packets == ["research local vision models", "compare cheap microphones"]
    port.move("j1", "running", progress=0.4)
    res = await run(reg, "nexus_jobs")
    assert res.say == "NEXUS has 2 jobs, sir: research local vision models: working, 40 percent; " \
                      "compare cheap microphones: working."
    assert (await run(reg, "nexus_result")).say == "There's no finished NEXUS job, sir."
    port.move("j1", "succeeded")
    await svc.poll_once()
    res = await run(reg, "nexus_result", job="the vision one")
    assert res.ok and res.say == "Summary of j1" and "Sources:\nSrc https://x.example" in res.show
    port.move("j2", "waiting_for_user", "Which budget?")
    await svc.poll_once()
    assert (await run(reg, "nexus_answer", text="under 50 pounds")).say == "Passed that on to NEXUS, sir."
    assert (await run(reg, "nexus_answer", text="again")).say == "NEXUS isn't waiting for an answer, sir."
    assert (await run(reg, "nexus_cancel", job="microphones")).say == "Cancelled compare cheap microphones, sir."
    assert (await run(reg, "nexus_cancel")).say == "There's no NEXUS job running, sir."
    assert (await run(reg, "nexus_result", job="microphones")).say == "compare cheap microphones cancelled, sir."
    assert (await run(reg, "nexus_quiet", on=True)).say == "I'll keep NEXUS news to the screen, sir." and ledger.quiet
    res = await run(reg, "nexus_recall", query="vision models")
    assert res.ok and res.data["found"][0]["source"] == "ATLAS/x.md"


async def test_recall_is_refused_plainly_when_nexus_has_no_notes():
    from tests.nexus.test_service import MemPort

    svc, *_ = make(port=MemPort(recall=False))
    await svc.connect()
    res = await run(tools(svc), "nexus_recall", query="anything")
    assert not res.ok and res.say == "NEXUS has no long-term notes to search yet, sir."


async def test_end_to_end_with_the_fake_nexus_through_the_real_mcp_client(tmp_path, monkeypatch):
    from jammyvoice.config.schema import McpConfig, McpServer, NexusConfig
    from jammyvoice.nexus.ledger import Ledger
    from jammyvoice.nexus.port import McpPort
    from jammyvoice.nexus.service import NexusService
    from jammyvoice.safety.policy import Policy
    from jammyvoice.tools.mcp import McpManager

    monkeypatch.setenv("FAKE_NEXUS_DURATION", "0.5")
    mgr = McpManager(Registry(), Policy({}))
    await mgr.start(McpConfig(servers={"nexus": McpServer(command=[sys.executable, "-I", SERVER])},
                              connect_timeout_s=20, call_timeout_s=20))
    said = []

    async def speak(lines):
        said.append(lines)
        return True

    svc = NexusService(McpPort(mgr), Ledger(tmp_path / "d.json", lambda: __import__("time").time()),
                       NexusConfig(), "sir", emit=lambda *a, **k: None, speak=speak)
    reg = tools(svc)
    try:
        assert await svc.connect() and svc.caps.can_recall and svc.caps.version == "0.2.0"
        res = await run(reg, "nexus_delegate", objective="research local vision models")
        assert res.ok
        for _ in range(50):
            await svc.poll_once()
            await svc.deliver()
            if said:
                break
            await asyncio.sleep(0.1)
        assert said == [["Sir, NEXUS has finished research local vision models. Shall I read it?"]]
        res = await run(reg, "nexus_result")
        assert res.ok and res.say == "Finished: research local vision models." and "example.com" in res.show
        found = await run(reg, "nexus_recall", query="vision models")
        assert found.ok and "vision models" in found.data["found"][0]["text"]
        bad = await run(reg, "nexus_delegate", objective="fix things", capability="autopilot", folders=[])
        assert bad.ok  # autopilot without folders: works in its own workspace
    finally:
        await mgr.aclose()


async def test_off_by_default_no_nexus_tools_and_no_connection():
    from tests.core.test_orchestrator import make as make_assistant

    a = make_assistant()
    assert a.nexus is None and not [n for n in a.registry.names() if n.startswith("nexus_")]


async def test_switched_on_the_tools_appear_and_news_waits_for_a_quiet_moment():
    from jammyvoice.core.states import AssistantState as S
    from tests.core.test_orchestrator import make as make_assistant

    a = make_assistant(nexus={"enabled": True, "server": {"command": [sys.executable, "-I", SERVER]}})
    assert a.nexus is not None
    assert {"nexus_delegate", "nexus_jobs", "nexus_result", "nexus_cancel", "nexus_answer", "nexus_quiet",
            "nexus_recall"} <= set(a.registry.names())
    assert not [n for n in a.registry.names() if n.startswith("mcp__nexus")]  # its raw tools stay private
    spoken = []

    async def fake_announce(lines, followup=True):
        spoken.append(lines)

    a._announce = fake_announce
    a.state = S.THINKING
    assert await a._announce_if_free(["news"]) is False and spoken == []
    a.state = S.IDLE
    a._turn_id = "t1"
    assert await a._announce_if_free(["news"]) is False
    a._turn_id = None
    assert await a._announce_if_free(["news"]) is True and spoken == [["news"]]


def test_turning_it_on_without_saying_how_to_reach_it_is_a_config_error():
    import pytest

    from jammyvoice.config.schema import NexusConfig

    with pytest.raises(ValueError, match="say how to reach NEXUS"):
        NexusConfig(enabled=True)
    with pytest.raises(ValueError):
        NexusConfig(server={"command": ["cmd", "/c", "nexus"]})  # never through a shell
    with pytest.raises(ValueError, match="poll_max_s"):
        NexusConfig(poll_s=30, poll_max_s=10)


async def test_the_assistant_connects_on_start_and_announces_a_finished_job(monkeypatch):
    from tests.core.test_orchestrator import make as make_assistant

    monkeypatch.setenv("FAKE_NEXUS_DURATION", "0.4")
    a = make_assistant(nexus={"enabled": True, "poll_s": 1, "poll_max_s": 1,
                              "server": {"command": [sys.executable, "-I", SERVER]}})
    spoken = []

    async def fake_announce(lines, followup=True):
        spoken.append(lines)

    a._announce = fake_announce
    task = asyncio.ensure_future(a._nexus_start())
    try:
        for _ in range(100):
            if a.nexus.ready:
                break
            await asyncio.sleep(0.1)
        assert a.nexus.ready, a.nexus.why
        res = await a.registry.get("nexus_delegate").run(A.NexusDelegate(objective="research desk lamps"))
        assert res.ok
        for _ in range(60):
            if spoken:
                break
            await asyncio.sleep(0.1)
        assert spoken == [["Sir, NEXUS has finished research desk lamps. Shall I read it?"]]
    finally:
        task.cancel()
        await a._nexus_mcp.aclose()


async def test_a_nexus_that_isnt_there_is_reported_and_nothing_else_breaks():
    from tests.core.test_orchestrator import make as make_assistant

    a = make_assistant(nexus={"enabled": True, "connect_timeout_s": 5,
                              "server": {"command": ["no-such-nexus-program-xyz"]}})
    task = asyncio.ensure_future(a._nexus_start())
    try:
        for _ in range(50):
            if "isn't working" in a.nexus.why:
                break
            await asyncio.sleep(0.1)
        assert not a.nexus.ready and "isn't working" in a.nexus.why
        res = await a.registry.get("nexus_jobs").run(A.NoArgs())
        assert not res.ok and res.say.endswith(", sir.")
    finally:
        task.cancel()
        await a._nexus_mcp.aclose()
