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


@pytest.mark.parametrize("text", ["Why is the sky blue?", "explain photosynthesis", "why do cats purr", "who won the first world war", "What's the capital of Peru?",
                                  "hey jar, is a tomato a fruit", "could you tell me about planets"])
def test_questions_go_to_the_big_model_without_thinking_first(text):
    r = route(text, CFG, ALIASES)
    assert r.tier == 2 and not r.reasoning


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
    assert route("planets are lovely", CFG, ALIASES).tier == 1  # "plan" inside "planets"


def test_think_harder_turns_reasoning_on():
    r = route("think harder about whether I should buy a car", CFG, ALIASES)
    assert r.tier == 2 and r.reasoning


def test_plain_question_is_tier_1():
    r = route("tell me a fun fact", CFG, ALIASES)
    assert r.tier == 1 and r.intent is None


@pytest.mark.parametrize("text", [
    "open spotify and turn the volume to 30", "can you open my downloads folder", "what song is this", "is the wifi on",
    "how long is left on my timer", "what's on my screen", "set a timer for ten minutes and tell me a joke",
    "i had pasta for lunch and it was lovely", "what's playing", "how much battery do i have left",
])
def test_things_to_do_and_this_pc_stay_with_the_model_that_really_acts(text):
    assert route(text, CFG, ALIASES).tier in (0, 1)


@pytest.mark.parametrize("text", [
    "should i learn python or rust first", "should i buy a gaming pc now or wait six months",
    "i bought 3 shirts at 12.50 each and got 20 percent off, what did i pay", "solve this riddle what has keys but no locks",
    "if a train leaves at 9:40 and travels 120 miles at 60 miles an hour when does it get there",
    "a bat and a ball cost 1.10 in total and the bat costs 1 more so how much is the ball",
])
def test_hard_questions_get_thinking_time(text):
    r = route(text, CFG, ALIASES)
    assert r.tier == 2 and r.reasoning


@pytest.mark.parametrize("text", ["make ur colours festive", "hey jarvis. design yourself to have festive colours",
                                  "i want you to change your theme to something spooky"])
def test_restyling_him_goes_to_the_model_with_taste(text):
    assert route(text, CFG, ALIASES).tier == 2


def test_a_sum_never_reaches_a_model():
    r = route("hey jar, what is 90x5", CFG, ALIASES)
    assert r.tier == 0 and r.intent == FastIntent("calculate", {"sum": "90x5"})


@pytest.mark.parametrize("text, args", [
    ("change your theme to iron man", {"theme": "iron"}), ("switch to the matrix theme", {"theme": "matrix"}),
    ("go back to the original colours", {"theme": "arc"}), ("set the theme to sunset", {"theme": "sunset"}),
    ("turn yourself red", {"main_colour": "red", "second_colour": "red"}),
    ("make your colour green", {"main_colour": "green", "second_colour": "green"}),
    ("be less sarcastic", {"sarcasm": "less"}), ("be a bit more funny", {"humour": "more"}),
    ("stop calling me sir", {"sir": 0}),
])
def test_his_own_settings_said_plainly(text, args):
    r = route(text, CFG, ALIASES)
    assert r.tier == 0 and r.intent == FastIntent("change_settings", args)


@pytest.mark.parametrize("text", ["play sunset", "open matrix", "play the iron man theme", "turn the lights red",
                                  "what colour is the sky", "dark mode", "make a red box", "who wrote the matrix theme"])
def test_other_things_with_those_words_are_not_settings(text):
    r = route(text, CFG, ALIASES)
    assert getattr(r.intent, "tool", "") != "change_settings"


@pytest.mark.parametrize("text", ["open netflix and mute yourself", "play some music and keep it down yourself",
                                  "turn yourself off", "check yourself over"])
def test_yourself_alone_is_not_his_look(text):
    from jammyvoice.brain.router import wants_restyle

    assert not wants_restyle(text)


@pytest.mark.parametrize("text", ["design yourself to have festive colours", "make urself look like the hulk",
                                  "dress yourself up for christmas", "turn yourself green", "make yourself more spooky"])
def test_dressing_him_up_still_is(text):
    from jammyvoice.brain.router import wants_restyle

    assert wants_restyle(text)
