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


@pytest.mark.parametrize("text", ["compare tea and coffee", "write me a poem", "plan my week",
                                  "explain how a jet engine turns fuel into thrust and why the fan matters so much",
                                  "why did the Roman empire in the west collapse while the eastern half lasted on"])
def test_complex_keyword_is_tier_2(text):
    r = route(text, CFG, ALIASES)
    assert r.tier == 2 and not r.reasoning


def test_long_request_is_tier_2():
    assert route("can you " + " ".join(["word"] * 26), CFG, ALIASES).tier == 2


@pytest.mark.parametrize("text", ["Why is the sky blue?", "explain photosynthesis", "why do cats purr"])
def test_short_why_and_explain_stay_fast(text):
    assert route(text, CFG, ALIASES).tier == 1


def test_a_long_thing_you_tell_me_stays_fast():
    told = ("I am really into computers and I am hopefully going to build my own computer soon with a Ryzen "
            "processor and a new graphics card from AMD")
    assert route(told, CFG, ALIASES).tier == 1


def test_dictated_visualize_goes_straight_to_the_tool():
    r = route("Visualize this. My routine is that I get up, go to university, then come home at three.", CFG, ALIASES)
    assert r.tier == 0 and r.intent.tool == "visualize"
    assert r.intent.args["material"].startswith("My routine is that I get up")
    assert route("visualize that", CFG, ALIASES).intent.args == {"topic": ""}


def test_keyword_must_be_a_whole_word():
    assert route("tell me about planets", CFG, ALIASES).tier == 1  # "plan" inside "planets"


def test_think_harder_turns_reasoning_on():
    r = route("think harder about whether I should buy a car", CFG, ALIASES)
    assert r.tier == 2 and r.reasoning


def test_plain_question_is_tier_1():
    r = route("tell me a fun fact", CFG, ALIASES)
    assert r.tier == 1 and r.intent is None
