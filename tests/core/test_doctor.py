"""The health check: what it says when each thing goes wrong. NVIDIA and the internet are faked, except where a
real client is pointed at an address where nothing answers."""

import pytest
from pydantic import SecretStr

from jammyvoice.brain.client import BrainError, Done, LLMClient, TextDelta
from jammyvoice.brain.fastpath import FastIntent
from jammyvoice.brain.router import route
from jammyvoice.config.loader import Secrets
from jammyvoice.config.schema import AppConfig, BrainConfig
from jammyvoice.core import doctor
from jammyvoice.core.doctor import Finding, brain, summary
from tests.core.test_orchestrator import S, make, until

CFG = AppConfig()
SECRETS = Secrets(nvidia_api_key=SecretStr("nvapi-secret"), nvidia_model="n/big", nvidia_fast_model="n/fast",
                  api_token=SecretStr("t"), nvidia_base_url="http://127.0.0.1:9/v1")


class Models:
    """Answers, unless told how that model fails."""

    def __init__(self, default=None, **wrong):
        self.default, self.wrong, self.asked = default, {k.replace("_", "/"): v for k, v in wrong.items()}, []

    async def stream_chat(self, model, messages, **kw):
        self.asked.append(model)
        err = self.wrong.get(model, self.default)
        if err is not None:
            raise err
        yield TextDelta("Yes.")
        yield Done("stop")


async def yes():
    return True


async def no():
    return False


async def test_all_well():
    found = await brain(CFG, SECRETS, Models(), yes)
    assert len(found) == 3 and all(f.ok for f in found) and summary(found) == "Everything is working."


@pytest.mark.parametrize("kind,internet,says", [
    ("network", yes, "NVIDIA is down"), ("server", yes, "NVIDIA is down"), ("timeout", yes, "NVIDIA is down"),
    ("network", no, "This PC can't reach the internet"), ("timeout", no, "This PC can't reach the internet"),
    ("auth", yes, "NVIDIA refused your key"), ("rate_limit", yes, "NVIDIA says you've asked too much too quickly")])
async def test_one_cause_gives_one_problem(kind, internet, says):
    found = await brain(CFG, SECRETS, Models(BrainError(kind)), internet)
    assert [f.what for f in found] == [says] and found[0].fix and "secret" not in repr(found)


async def test_one_model_gone_names_it_and_where_to_change_it():
    found = await brain(CFG, SECRETS, Models(n_fast=BrainError("server", detail="HTTP 404")), yes)
    bad = [f for f in found if not f.ok]
    assert len(bad) == 1 and bad[0].gone and "removed fast" in bad[0].what and "NVIDIA_FAST_MODEL" in bad[0].fix


async def test_a_refused_request_is_not_called_an_outage():
    found = await brain(CFG, SECRETS, Models(BrainError("bad_request", detail="HTTP 400")), yes)
    assert len(found) == 3 and not any("down" in f.what for f in found)


async def test_the_real_client_with_nobody_answering():
    client = LLMClient(SECRETS, connect_timeout=1.0, read_timeout=1.0)
    try:
        assert [f.what for f in await brain(CFG, SECRETS, client, yes)] == ["NVIDIA is down"]
    finally:
        await client.aclose()


async def test_a_mistake_in_the_settings_is_named(tmp_path):
    (tmp_path / "config.yaml").write_text("brain: {nonsense: 1}", encoding="utf-8")
    found = await doctor.check(tmp_path)
    assert len(found) == 1 and "brain.nonsense" in found[0].what


@pytest.mark.parametrize("text", ["run a health check", "hey jarvis, check yourself", "is nvidia down", "is nvidia down?",
                                  "check nvidia", "run diagnostics", "do a health check please"])
def test_asking_for_it_needs_no_model(text):
    r = route(text, BrainConfig(), {})
    assert r.tier == 0 and r.intent == FastIntent("health_check", {})


@pytest.mark.parametrize("text", ["check my health insurance", "is nvidia a good stock", "who is the doctor"])
def test_other_questions_are_not_a_health_check(text):
    r = route(text, BrainConfig(), {})
    assert r.intent is None or r.intent.tool != "health_check"


async def test_he_says_whats_wrong_while_nvidia_is_down(monkeypatch, tmp_path):
    from jammyvoice.tools import args as A
    from jammyvoice.tools.registry import Tool

    async def check(root):
        return [Finding("Settings", True, "config.yaml"), Finding("Thinking", False, "NVIDIA is down", "Try again in a while.")]

    monkeypatch.setattr(doctor, "check", check)
    a = make()
    a.registry.register(Tool("health_check", "", A.NoArgs, a._health_tool))
    a.submit_text("is nvidia down")
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP) and a._turn_id is None and a.memory.window())
    assert a.memory.window()[-1]["content"] == "NVIDIA is down, sir. Try again in a while."
