"""A notification on your phone, in your own words; and seeing and removing what he remembers."""

import asyncio

import pytest

from jammyvoice.brain.fastpath import match
from jammyvoice.core import serverwatch as sw
from jammyvoice.core.lexicon import Lexicon
from jammyvoice.tools.args import PhoneNotify
from jammyvoice.tools.longmemory import LongMemory
from tests.core.test_orchestrator import make


@pytest.mark.parametrize("said,text", [
    ("Send a notification on my phone saying Dinner's ready, Sam!", "Dinner's ready, Sam!"),
    ("hey jarvis, can you send a notification to my phone saying hello", "hello"),
    ("Send me a notification saying buy milk", "buy milk"),
    ("send a message to my iPhone that says \"on my way\"", "on my way"),
    ("notify my phone saying the PC is done", "the PC is done"),
    ("Send a notification saying it works to my phone", "it works"),
])
def test_what_it_should_say_is_kept_as_you_said_it(said, text):
    hit = match(said, set())
    assert hit.tool == "phone_notify" and hit.args == {"text": text}


@pytest.mark.parametrize("said", ["send a message saying hi", "send a notification on my phone", "send a notification to sam saying hi",
                                  "send a notification on my phone in ten minutes saying hi"])
def test_other_things_are_left_to_the_model(said):
    hit = match(said, set())
    assert hit is None or hit.tool != "phone_notify"


async def test_it_goes_to_your_phone_or_says_why_not(tmp_path, monkeypatch):
    a, sent = make(), []
    a.root = tmp_path
    tool = a.registry.get("phone_notify")
    monkeypatch.setattr(sw, "push", lambda *x: sent.append(x) or len(sent) == 1)
    r = await tool.run(PhoneNotify(text="hi"))
    assert not r.ok and "Settings" in r.say and not sent
    (tmp_path / ".env").write_text("NTFY_TOPIC=secret-topic\n")
    r = await tool.run(PhoneNotify(text="hi"))
    assert r.ok and sent == [("secret-topic", "Jarvis", "hi")] and "secret-topic" not in str(r)
    assert not (await tool.run(PhoneNotify(text="hi"))).ok


@pytest.mark.parametrize("said,tool,args", [
    ("show me your memories", "recall", {}), ("what memories do you have", "recall", {}),
    ("delete the memory about my brother", "forget", {"what": "my brother"}),
    ("remove chess from your memory", "forget", {"what": "chess"}),
    ("delete all your memories", "forget", {"what": "everything"}), ("forget about chess", "forget", {"what": "chess"}),
])
def test_by_voice(said, tool, args):
    hit = match(said, set())
    assert hit.tool == tool and hit.args == args


async def test_the_page_lists_them_and_removes_only_the_one_you_pressed(tmp_path):
    a = make()
    a._loop = asyncio.get_running_loop()
    a.long_memory, a.lexicon = LongMemory(tmp_path / "m.json"), Lexicon(tmp_path / "l.json")
    for f in ("Likes chess", "Likes chess puzzles at night", "Has a PS5"):
        a.long_memory.add(f)
    a.lexicon.teach("sean", "Chon")
    a.lexicon.teach("shaun", "Chon")
    s = a.settings()
    assert [m["text"] for m in s["memories"]] == ["Has a PS5", "Likes chess puzzles at night", "Likes chess"]
    assert a.change_setting("forget_memory", "Likes chess") is None
    assert a.change_setting("forget_word", "sean") is None
    s = a.settings()
    assert [m["text"] for m in s["memories"]] == ["Has a PS5", "Likes chess puzzles at night"]
    assert [w["heard"] for w in s["learned_words"]] == ["shaun"]
    assert len(LongMemory(tmp_path / "m.json")) == 2 and len(Lexicon(tmp_path / "l.json").entries) == 1  # saved
    for bad in ("Likes chess", None, 3):
        assert "already gone" in a.change_setting("forget_memory", bad) and "already gone" in a.change_setting("forget_word", bad)
