import random

import pytest

from jammyvoice.brain.manner import SLIDERS, Sirs, band, reminder, style, unlabel
from jammyvoice.config.schema import BrainConfig
from jammyvoice.core.lines import DROLL, LINES, SARCASTIC, Voice


@pytest.mark.parametrize("line,plain", [
    ("Volume at 40, sir.", "Volume at 40."),
    ("Sorry, sir, I couldn't do that.", "Sorry, I couldn't do that."),
    ("Sir, your tea timer is done.", "Your tea timer is done."),
    ("Good morning, sir. At your service.", "Good morning. At your service."),
    ("Still up, sir? I'm here.", "Still up? I'm here."),
    ("The moon, sir, is far away.", "The moon is far away."),
    ("Everest, sir, stands tall.", "Everest stands tall."),
    ("Yes, sir?", "Yes?"), ("Yes sir!", "Yes!"), ("Sir?", "Yes?"),
    ("Very well, sir - it's done.", "Very well - it's done."),
    ("That's by Sir Elton John.", "That's by Sir Elton John."),
    ("It means a knight, called sir by custom.", "It means a knight, called sir by custom.")])
def test_never_means_no_sir_and_a_tidy_sentence(line, plain):
    assert Sirs("sir")(line, 0) == plain
    assert Sirs("sir")(line, 100) == line


@pytest.mark.parametrize("share", [25, 50, 75])
def test_in_between_lets_that_share_through_evenly(share):
    sirs = Sirs("sir")
    kept = ["sir" in sirs("Done, sir.", share) for _ in range(100)]
    assert sum(kept) == share and 2 <= sum(kept[:12]) <= 10


def test_another_name_works_too():
    assert Sirs("Boss")("Done, Boss.", 0) == "Done."


def test_the_prompt_follows_the_sliders():
    seen = {style(BrainConfig(**{k: v})) for k in SLIDERS[:3] for v in (0, 25, 50, 75, 100)}
    assert len(seen) == 13  # each slider has five steps, and one of each is the default
    assert "Never call the user" in style(BrainConfig(sir=0)) and "once in every reply" in style(BrainConfig(sir=5))
    assert "Drop it entirely for errors" in style(BrainConfig(sarcasm=100, humour=0))
    assert [band(v) for v in (0, 10, 11, 50, 89, 90, 100)] == [0, 0, 1, 2, 3, 4, 4]


def test_stock_lines_and_asides_follow_the_sliders():
    def voice(h, s):
        return Voice("sir", random.Random(1), manner=lambda: (h, s))

    teasing = {x[1:].format(a="sir") for x in LINES["wrong"] if x.startswith("~")}
    kind, cheeky = voice(0, 0), voice(100, 100)
    assert not teasing & {kind.say("wrong") for _ in range(40)}
    assert {cheeky.say("wrong") for _ in range(40)} <= teasing
    assert not any(kind.aside() or kind.maybe_joke() for _ in range(40))
    assert not any(voice(50, 50).aside() for _ in range(40))  # the usual setting: as before
    said = [x for x in (cheeky.aside() for _ in range(200)) if x]
    assert 60 < len(said) < 140 and {*said} & {*DROLL} and {*said} & {*SARCASTIC}
    assert {x for x in (voice(0, 100).aside() for _ in range(20)) if x} <= {*SARCASTIC}


def test_the_reminder_only_comes_with_a_slider_turned_up():
    assert reminder(BrainConfig()) == ""
    dry = reminder(BrainConfig(sarcasm=75))
    assert "sarcastic" in dry and "one quick joke" not in dry and "be kind and sincere" in dry
    assert "joke" in reminder(BrainConfig(humour=100, sarcasm=0))


@pytest.mark.parametrize("said,upset", [("my dog is ill and im worried", True), ("i feel really down today", True),
                                        ("I've been feeling low", True), ("my nan died", True),
                                        ("turn the volume down", False), ("how low is the battery", False),
                                        ("play some sick beats", False)])
def test_no_jokes_when_youre_upset(said, upset):
    assert ("no time for wit" in reminder(BrainConfig(humour=100, sarcasm=100), said)) is upset


@pytest.mark.parametrize("text,said", [
    ('A biting, withering sarcastic remark: "Oh, do stop. I\'m practically blushing."',
     "Oh, do stop. I'm practically blushing."),
    ("Good morning. Here's a joke: the toaster is on strike.", "Good morning. the toaster is on strike."),
    ("The time is 10:30.", "The time is 10:30."), ("Two options: tea or coffee.", "Two options: tea or coffee."),
    ('She said "hello".', 'She said "hello".')])
def test_his_notes_are_never_read_out(text, said):
    assert unlabel(text) == said


def test_the_note_has_no_phrase_to_read_out():
    assert "remark at" not in reminder(BrainConfig(humour=100, sarcasm=100))
