"""Getting words out sooner: replies are voiced piece by piece, and a slow action says 'one moment' first.

On a slow CPU the voice takes longer to make than to say (Kokoro on the T470: about 3 s for 2.5 s of speech),
so a reply made in one go keeps you waiting for all of it. Made sentence by sentence, the first plays while
the rest is still being made.
"""

import asyncio

import numpy as np

from jammyvoice.core.states import AssistantState as S
from jammyvoice.tools import args as A
from jammyvoice.tools.registry import Tool, ToolResult
from jammyvoice.tts.split import split_for_speech
from tests.core.test_orchestrator import make, until


class RecordingTTS:
    rate = 16000

    def __init__(self):
        self.made: list[str] = []

    def synthesize(self, text):
        self.made.append(text)
        return np.zeros(160, np.int16)


def test_split_for_speech():
    assert split_for_speech("Hand camera off, sir.") == ["Hand camera off, sir."]
    assert split_for_speech("Hand camera on, sir. Hold out both hands for the menu. Clap to close.") == \
        ["Hand camera on, sir.", "Hold out both hands for the menu.", "Clap to close."]
    # a long first sentence is cut at its first comma, so the first sound comes sooner
    assert split_for_speech("Here's the Combat Steampunk Robot, sir, a model by someone with a long name and more.") == \
        ["Here's the Combat Steampunk Robot,", "sir, a model by someone with a long name and more."]
    assert split_for_speech("Dr. Who is on at nine.") == ["Dr. Who is on at nine."]  # not cut at an abbreviation
    assert split_for_speech("") == [] and split_for_speech("   ") == []
    assert split_for_speech("no full stop at the end") == ["no full stop at the end"]


def tool(a, name, say, delay=0.0):
    async def run(_):
        await asyncio.sleep(delay)
        return ToolResult(True, {}, say)

    a.registry._tools[name] = Tool(name, "t", A.News, run)


def said(q) -> list[str]:
    out = []
    while not q.empty():
        e = q.get_nowait()
        if e.type == "say":
            out.append(e.data["text"])
    return out


async def test_a_long_reply_is_voiced_sentence_by_sentence():
    a = make()
    a.tts = RecordingTTS()
    tool(a, "news", "Here are the top stories, sir. One. Two.")
    a.submit_text("what's the news")
    await until(lambda: a.state is S.IDLE)
    assert a.tts.made == ["Here are the top stories, sir.", "One.", "Two."]


async def test_a_slow_action_says_one_moment_first_and_a_quick_one_does_not():
    a = make()
    a.tts = RecordingTTS()
    a._load_holds()
    q = a.bus.subscribe()
    tool(a, "news", "Here are the top stories, sir.", delay=1.2)
    a.submit_text("what's the news")
    await until(lambda: a.state is S.IDLE, 5)
    out = said(q)
    assert out[0] in a._holds and out[-1] == "Here are the top stories, sir."
    held = len(a.tts.made)
    tool(a, "news", "Quick stories, sir.")
    a.submit_text("what's the news")
    await until(lambda: a.state is S.IDLE, 5)
    assert said(q) == ["Quick stories, sir."]
    assert all(h not in a.tts.made[held:] for h in a._holds)


async def test_the_one_moment_line_is_made_once_at_start_not_each_time():
    a = make()
    a.tts = RecordingTTS()
    a._load_holds()
    made_at_start = list(a.tts.made)
    assert set(made_at_start) == set(a._holds)
    tool(a, "news", "Done, sir.", delay=1.2)
    a.submit_text("what's the news")
    await until(lambda: a.state is S.IDLE, 5)
    assert a.tts.made[len(made_at_start):] == ["Done, sir."]  # the hold line came from the cache


async def test_a_line_said_before_is_said_again_without_making_it_again():
    a = make()
    a.tts = RecordingTTS()
    tool(a, "news", "Hand camera off, sir. A much longer second sentence that is still short enough.")
    for _ in range(2):
        a.submit_text("what's the news")
        await until(lambda: a.state is S.IDLE)
    assert a.tts.made.count("Hand camera off, sir.") == 1
    a.set_speed(1.3, save=False)  # a new speed: the kept lines are out of date
    a.submit_text("what's the news")
    await until(lambda: a.state is S.IDLE)
    assert a.tts.made.count("Hand camera off, sir.") == 2
