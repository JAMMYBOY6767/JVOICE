import asyncio

import pytest

from jammyvoice.core.lexicon import APPLY_AT, Lexicon, Refused, closest_span, likeness, parse, sound_key
from tests.shipped import SHIPPED_CONFIG


def lex(tmp_path=None, auto=True):
    return Lexicon(tmp_path / "learned.json" if tmp_path else None, auto, today=lambda: "2026-12-05")


# ---------- what you say ----------
@pytest.mark.parametrize("text,kind,heard,meant,cat", [
    ("When I say Sean in a music context, I mean Chon", "teach", "Sean", "Chon", "music"),
    ("when i say sean about music i mean Chon.", "teach", "sean", "Chon", "music"),
    ("If I say Spot, I mean Spotify", "teach", "Spot", "Spotify", "general"),
    ("Remember that I call Spotify Spot", "teach", "Spot", "Spotify", "general"),  # Spot is what I'll say
    ("Jarvis, remember I call Hollow Knight HK", "teach", "HK", "Hollow Knight", "general"),
    ("remember that bedrock means Minecraft Bedrock", "teach", "bedrock", "Minecraft Bedrock", "general"),
    ("JARVIS, I meant Chon", "meant", "", "Chon", "general"),
    ("No, I meant Chon.", "meant", "", "Chon", "general"),
])
def test_parse(text, kind, heard, meant, cat):
    t = parse(text)
    assert (t.kind, t.heard, t.meant, t.category) == (kind, heard, meant, cat)


@pytest.mark.parametrize("text", ["I meant to call mum", "remember to buy milk", "play Sean Paul",
                                  "I said hello to her", "what do I mean to you", "I call my mum every day",
                                  "I call it a day", "I refer to the manual",
                                  "when I say I'm fine I mean I'm not"])
def test_ordinary_speech_is_not_a_lesson(text):
    assert parse(text) is None


# ---------- hearing it ----------
def test_sound_alikes():
    assert sound_key("Sean") == sound_key("Chon") == sound_key("Shaun")
    assert likeness("Sean", "Chon") >= 0.85 and likeness("table", "Chon") < 0.5


@pytest.mark.parametrize("text,meant,span", [
    ("play Sean", "Chon", "Sean"), ("play some Sean on Spotify", "Chon", "Sean"),
    ("open hollow night", "Hollow Knight", "hollow night"), ("play chon", "Chon", None),
    ("what's the capital of France", "Germany", None),
])
def test_closest_span(text, meant, span):
    assert closest_span(text, meant) == span


# ---------- learning ----------
def test_taught_applies_at_once_and_only_in_its_context(tmp_path):
    lx = lex(tmp_path)
    lx.teach("Sean", "Chon", "music")
    assert lx.apply("play Sean")[0] == "play Chon"
    text, made, hints = lx.apply("Sean called me")  # not about music: half as sure, so only a hint
    assert text == "Sean called me" and not made and hints
    assert Lexicon(tmp_path / "learned.json").entries[0].meant == "Chon"  # kept on disk


def test_corrections_grow_more_sure(tmp_path):
    lx = lex(tmp_path)
    e = lx.correct("sean", "Chon", "music")
    assert e.confidence >= APPLY_AT and not e.explicit
    assert lx.apply("play Sean")[0] == "play Chon"
    assert lx.apply("Sean called")[1] == []  # one correction is not enough outside music
    lx.correct("sean", "Chon", "music")
    lx.confirm("sean")
    assert lx.entries[0].confidence == 0.9 and lx.entries[0].confirmations == 3
    assert lx.apply("Sean called")[0] == "Sean called"  # 0.45 out of context: still only a hint


def test_doubt_lowers_and_drops_a_guess(tmp_path):
    lx = lex(tmp_path)
    lx.correct("sean", "Chon", "music")
    lx.doubt("sean")
    assert lx.entries == []
    lx.teach("spot", "Spotify")
    lx.doubt("spot")
    assert lx.entries[0].confidence == 0.6  # what you taught outright survives one doubt


def test_never_touches_what_already_says_the_meant_word():
    lx = lex()
    lx.teach("spot", "Spotify")
    assert lx.apply("open spotify, spot on")[0] == "open spotify, spot on"
    assert lx.apply("open spot")[0] == "open Spotify"
    assert lx.apply("spotless")[0] == "spotless"  # whole words only


@pytest.mark.parametrize("heard,meant", [("stop", "play"), ("stand down", "x"), ("yes", "no"), ("Jarvis", "Bob"),
                                         ("cancel", "go"), ("my password", "x"), ("card", "4111 1111 1111 1111")])
def test_refuses_kill_confirm_and_secrets(heard, meant):
    with pytest.raises(Refused):
        lex().teach(heard, meant)


def test_auto_off_learns_only_what_you_teach():
    lx = lex(auto=False)
    assert lx.correct("sean", "Chon") is None and lx.entries == []
    lx.teach("sean", "Chon")
    lx.confirm("sean")
    assert len(lx.entries) == 1


def test_forget_and_clear(tmp_path):
    lx = lex(tmp_path)
    lx.teach("sean", "Chon", "music")
    lx.teach("spot", "Spotify")
    assert [e.heard for e in lx.forget("Chon")] == ["sean"]
    assert lx.clear() == 1 and lx.entries == []
    assert lx.words() == []


# ---------- in the assistant ----------
def assistant():
    from tests.core.test_orchestrator import make

    return make()


async def run(a, text):
    q = a.bus.subscribe()
    await a.handle_text(text, "typed")
    said = []
    while not q.empty():
        ev = q.get_nowait()
        if ev.type == "say":
            said.append(ev.data["text"])
    return said


async def test_i_meant_reruns_the_request_and_learns():
    a = assistant()
    a.lexicon = lex()
    await run(a, "play Sean")
    said = await run(a, "Jarvis, I meant Chon")
    assert said[0] == "Ah, Chon. My apologies, sir."
    assert a.fake_platform.calls[-1] == ("launch", "spotify:search:chon")  # the request ran again, corrected
    e = a.lexicon.entries[0]
    assert (e.heard, e.meant, e.category) == ("sean", "Chon", "music")
    text, r = a._route("play Sean")  # next time, understood at once
    assert text == "play Chon"


async def test_teaching_is_answered_without_the_model():
    a = assistant()
    a.lexicon = lex()
    said = await run(a, "When I say Sean in a music context, I mean Chon")
    assert said == ["Very good, sir. When you say sean and we're talking music, I'll take it you mean Chon."]
    assert a.client.calls == []
    said = await run(a, "remember that I call Spotify Spot")  # not saved as a plain memory
    assert "you mean Spotify" in said[0] and a.client.calls == []


async def test_kill_phrase_is_never_reinterpreted():
    a = assistant()
    a.lexicon = lex()
    with pytest.raises(Refused):
        a.lexicon.teach("stand down", "dance")
    _, r = a._route("stand down")
    assert type(r.intent).__name__ == "KillIntent"


async def test_a_correction_you_challenge_is_doubted():
    a = assistant()
    a.lexicon = lex()
    a.lexicon.correct("sean", "Chon", "music")
    a._route("play Sean")
    assert a._lex_made == ["sean"]
    a._route("I meant Sean Paul")  # it was Sean Paul after all: Chon is dropped, Sean Paul learned instead
    assert [(e.heard, e.meant) for e in a.lexicon.entries] == [("sean", "Sean Paul")]


async def test_unsure_entries_become_a_hint_for_the_model():
    a = assistant()
    a.lexicon = lex()
    a.lexicon.teach("sean", "Chon", "music")
    text, r = a._route("tell me about Sean and his history please")
    assert r.tier in (1, 2) and text.endswith('["sean" may mean "Chon"]')


def test_learning_tools_are_classified():
    from pathlib import Path

    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.policy import Policy, SafetyClass

    pol = Policy.from_config(load_config(SHIPPED_CONFIG).safety)
    assert pol.class_of("learned_list") is SafetyClass.SAFE
    assert pol.class_of("learned_clear") is SafetyClass.CONFIRM


async def test_learning_tools():
    a = assistant()
    a.lexicon = lex()
    reg = a.registry
    res = await reg.get("learned_list").run(reg.validate("learned_list", {}))
    assert "haven't learned" in res.say
    a.lexicon.teach("sean", "Chon", "music")
    res = await reg.get("learned_list").run(reg.validate("learned_list", {}))
    assert res.say == "I've learned 1, sir: sean means Chon in music."
    res = await reg.get("learned_forget").run(reg.validate("learned_forget", {"word": "Chon"}))
    assert res.ok and a.lexicon.entries == []
    assert reg.get("learned_clear").readback is not None
    asyncio.get_running_loop()
