import pytest

from jammyvoice.brain.fastpath import FastIntent, KillIntent
from jammyvoice.brain.router import route
from jammyvoice.config.schema import BrainConfig

CFG = BrainConfig()
ALIASES = {"browser"}


@pytest.mark.parametrize("text", ["", "uh", ".", "  ", "um.", "you"])
def test_route_empty_or_noise(text):
    r = route(text, CFG, ALIASES)
    assert r.tier is None and r.reason == "empty"


def test_fast_hit_is_tier_0():
    r = route("volume to 30", CFG, ALIASES)
    assert r.tier == 0 and isinstance(r.intent, FastIntent)


def test_kill_is_tier_0():
    r = route("stand down", CFG, ALIASES)
    assert r.tier == 0 and isinstance(r.intent, KillIntent)


@pytest.mark.parametrize("text", ["explain how a jet engine works", "compare tea and coffee", "Why is the sky blue?",
                                  "write me a poem", "plan my week"])
def test_complex_keyword_is_tier_2(text):
    r = route(text, CFG, ALIASES)
    assert r.tier == 2 and not r.reasoning


def test_long_request_is_tier_2():
    assert route(" ".join(["word"] * 26), CFG, ALIASES).tier == 2


def test_keyword_must_be_a_whole_word():
    assert route("tell me about planets", CFG, ALIASES).tier == 1  # "plan" inside "planets"


def test_think_harder_turns_reasoning_on():
    r = route("think harder about whether I should buy a car", CFG, ALIASES)
    assert r.tier == 2 and r.reasoning


def test_plain_question_is_tier_1():
    r = route("tell me a fun fact", CFG, ALIASES)
    assert r.tier == 1 and r.intent is None
