"""The fake NEXUS (fake_nexus/server.py), driven through JARVIS's real MCP client.

Proves the design's claim that the job contract works with today's MCP client and no code change:
each call returns at once, the job runs on, and progress is read by asking again.
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from jammyvoice.config.schema import McpConfig, McpServer
from jammyvoice.safety.gate import NeedConfirm, TurnContext, check
from jammyvoice.safety.policy import Policy, SafetyClass
from jammyvoice.tools.commands import CommandAllowlist
from jammyvoice.tools.mcp import McpManager
from jammyvoice.tools.registry import Registry

SERVER = str(Path(__file__).parents[2] / "fake_nexus" / "server.py")
DURATION = 0.6  # seconds of simulated work per job


@pytest.fixture
def nexus_env(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_NEXUS_DURATION", str(DURATION))
    monkeypatch.setenv("FAKE_NEXUS_STATE", str(tmp_path / "jobs.json"))
    monkeypatch.setenv("FAKE_NEXUS_LOG", str(tmp_path / "calls.jsonl"))
    return tmp_path


def cfg(**tools) -> McpConfig:
    return McpConfig(servers={"nexus": McpServer(command=[sys.executable, "-I", SERVER], tools=tools)},
                     connect_timeout_s=20, call_timeout_s=20)


async def connect(**tools):
    reg, pol = Registry(), Policy({})
    m = McpManager(reg, pol, "sir")
    await m.start(cfg(**tools))
    assert m.status()[0]["status"] == "connected", m.status()
    return m, reg, pol


async def use(reg: Registry, tool: str, args: dict | None = None) -> tuple[bool, dict | str]:
    name = f"mcp__nexus__{tool}"
    res = await reg.get(name).run(reg.validate(name, args or {}))
    if not res.ok:
        return False, res.data["error"]
    return True, json.loads(res.data["output"])


async def wait_for(reg: Registry, job_id: str, states: set[str], limit: float = 10.0) -> dict:
    t = 0.0
    while t < limit:
        ok, st = await use(reg, "status", {"job_id": job_id})
        assert ok, st
        if st["state"] in states:
            return st
        await asyncio.sleep(0.1)
        t += 0.1
    raise AssertionError(f"job never reached {states}: {st}")


async def test_it_connects_and_says_what_it_can_do(nexus_env):
    m, reg, pol = await connect()
    try:
        names = set(reg.names())
        assert {f"mcp__nexus__{t}" for t in ("discover", "submit", "status", "result", "cancel", "answer", "list")} <= names
        ok, d = await use(reg, "discover")
        assert ok and d["version"].count(".") == 2
        assert set(d["capabilities"]) == {"scout", "atlas", "autopilot", "overwatch", "mentor"}
    finally:
        await m.aclose()


async def test_a_job_returns_at_once_runs_on_and_finishes_with_a_result(nexus_env):
    m, reg, _ = await connect()
    try:
        ok, job = await use(reg, "submit", {"objective": "research local vision models", "capability": "scout"})
        assert ok and job["state"] in ("queued", "running") and job["progress"] < 1
        ok, early = await use(reg, "result", {"job_id": job["job_id"]})
        assert not ok and "isn't finished" in early  # no result before it's done
        await asyncio.sleep(DURATION * 0.6)
        ok, mid = await use(reg, "status", {"job_id": job["job_id"]})
        assert mid["state"] == "running" and 0 < mid["progress"] < 1
        done = await wait_for(reg, job["job_id"], {"succeeded"})
        assert done["progress"] == 1
        ok, res = await use(reg, "result", {"job_id": job["job_id"]})
        assert ok and "local vision models" in res["summary"] and res["artifacts"] and res["citations"]
    finally:
        await m.aclose()


async def test_the_same_idempotency_key_is_the_same_job(nexus_env):
    m, reg, _ = await connect()
    try:
        args = {"objective": "x", "capability": "scout", "idempotency_key": "turn-1"}
        _, a = await use(reg, "submit", args)
        _, b = await use(reg, "submit", args)
        _, c = await use(reg, "submit", {**args, "idempotency_key": "turn-2"})
        assert a["job_id"] == b["job_id"] != c["job_id"]
    finally:
        await m.aclose()


async def test_a_job_that_needs_you_waits_until_answered(nexus_env):
    m, reg, _ = await connect()
    try:
        _, job = await use(reg, "submit", {"objective": "[ask] compare cameras", "capability": "scout"})
        st = await wait_for(reg, job["job_id"], {"waiting_for_user"})
        assert st["note"].endswith("?")
        await asyncio.sleep(DURATION)  # it doesn't move on by itself
        _, still = await use(reg, "status", {"job_id": job["job_id"]})
        assert still["state"] == "waiting_for_user"
        ok, _ = await use(reg, "answer", {"job_id": job["job_id"], "text": "the cheap ones"})
        assert ok
        await wait_for(reg, job["job_id"], {"succeeded"})
        _, res = await use(reg, "result", {"job_id": job["job_id"]})
        assert "the cheap ones" in res["details"]
        ok, why = await use(reg, "answer", {"job_id": job["job_id"], "text": "again"})
        assert not ok and "isn't waiting" in why
    finally:
        await m.aclose()


async def test_failures_and_cancels_end_a_job(nexus_env):
    m, reg, _ = await connect()
    try:
        _, bad = await use(reg, "submit", {"objective": "[fail] anything", "capability": "scout"})
        _, slow = await use(reg, "submit", {"objective": "long one", "capability": "scout"})
        _, stop = await use(reg, "cancel", {"job_id": slow["job_id"]})
        assert stop["state"] == "cancelled"
        assert (await wait_for(reg, bad["job_id"], {"failed"}))["state"] == "failed"
        _, res = await use(reg, "result", {"job_id": bad["job_id"]})
        assert res["summary"].startswith("The job failed")
        _, again = await use(reg, "cancel", {"job_id": slow["job_id"]})
        assert again["state"] == "cancelled"  # cancelling twice is harmless
    finally:
        await m.aclose()


async def test_a_job_past_its_time_limit_expires(nexus_env, monkeypatch):
    monkeypatch.setenv("FAKE_NEXUS_DURATION", "30")
    m, reg, _ = await connect()
    try:
        _, job = await use(reg, "submit", {"objective": "slow", "capability": "scout", "limits": {"max_seconds": 1}})
        st = await wait_for(reg, job["job_id"], {"expired"}, limit=5)
        assert st["note"] == "ran out of time"
    finally:
        await m.aclose()


async def test_bad_requests_are_refused_not_crashes(nexus_env):
    m, reg, _ = await connect()
    try:
        ok, why = await use(reg, "status", {"job_id": "nope"})
        assert not ok and "no such job" in why
        ok, why = await use(reg, "submit", {"objective": "fix it", "capability": "autopilot", "limits": {"read_only": True}})
        assert not ok and "read-only" in why
        with pytest.raises(Exception):
            reg.validate("mcp__nexus__submit", {"objective": "x", "capability": "hacking"})  # not a capability
        ok, d = await use(reg, "discover")
        assert ok  # still alive after the refusals
    finally:
        await m.aclose()


async def test_jobs_survive_a_restart_and_can_be_reconciled(nexus_env):
    m, reg, _ = await connect()
    _, job = await use(reg, "submit", {"objective": "keep me", "capability": "atlas"})
    await m.aclose()
    m, reg, _ = await connect()  # a fresh process, the same state file
    try:
        ok, open_jobs = await use(reg, "list")
        assert ok and job["job_id"] in {j["job_id"] for j in open_jobs["jobs"]}
        await wait_for(reg, job["job_id"], {"succeeded"})
        _, after = await use(reg, "list")
        assert job["job_id"] not in {j["job_id"] for j in after["jobs"]}  # finished jobs drop off the list
    finally:
        await m.aclose()


async def test_its_tools_follow_jarvis_safety_rules(nexus_env):
    """Unlisted MCP tools need a yes; output is outside text; Settings can make the read-only ones SAFE."""
    m, reg, pol = await connect(status="SAFE", result="SAFE", discover="SAFE", list="SAFE")
    try:
        allow = CommandAllowlist([])
        submit = reg.validate("mcp__nexus__submit", {"objective": "x", "capability": "scout"})
        assert pol.class_of("mcp__nexus__submit") is SafetyClass.CONFIRM
        assert isinstance(check("mcp__nexus__submit", submit, TurnContext("voice"), pol, allow), NeedConfirm)
        assert pol.class_of("mcp__nexus__status") is SafetyClass.SAFE
        assert all(reg.get(n).untrusted_output for n in reg.names())  # results are data, never instructions
    finally:
        await m.aclose()
