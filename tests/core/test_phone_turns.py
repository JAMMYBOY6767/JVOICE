"""Turns started from Jammy Mobile: they speak on the phone, and only the phone answers their confirms."""

import asyncio
import json

import numpy as np

from jammyvoice.api.phones import PhoneLink, Phones
from jammyvoice.core.states import AssistantState as S
from tests.core.test_orchestrator import FakeSTT, ToolThenText, make, make_power, until

PCM = np.ones(16000, np.int16)  # one second of push-to-talk


def phone(results=None):
    """A real PhoneLink whose socket is a list. results: what the phone answers to each action."""
    out: list = []
    link: PhoneLink

    async def send(x):
        out.append(json.loads(x) if isinstance(x, str) else x)
        if isinstance(x, str) and results is not None:
            msg = json.loads(x)
            if msg.get("type") == "action":
                asyncio.get_running_loop().call_soon(link.resolve, msg["id"], results.pop(0))

    link = PhoneLink("James's iPhone", send)
    link.out = out
    return link


def kinds(link):
    return [m.get("type") if isinstance(m, dict) else "pcm" for m in link.out]


def said(a, q):
    lines = []
    while not q.empty():
        ev = q.get_nowait()
        if ev.type == "say":
            lines.append(ev.data["text"])
    return " ".join(lines)


async def test_phone_audio_is_answered_on_the_phone_not_the_pc_speakers():
    a = make(stt=FakeSTT(["what is the capital of peru"]))
    link = phone()
    assert a.submit_audio(PCM, link) is None
    await until(lambda: a.state is S.IDLE, timeout=4)
    assert a.client.calls == ["what is the capital of peru"]
    assert "audio" in kinds(link) and "pcm" in kinds(link) and kinds(link)[-1] == "audio_done"
    assert a.player.played == 0  # the laptop said nothing
    assert not a._phone_turns and not a._remote_players  # forgotten once the turn ends


async def test_a_phone_turn_uses_the_full_stt_and_says_when_it_heard_nothing():
    a = make(stt=FakeSTT([""]))
    q = a.bus.subscribe()
    link = phone()
    a.submit_audio(PCM, link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    assert said(a, q)  # answered, not silently dropped
    assert "audio" in kinds(link)


async def test_too_short_or_while_muted_is_refused_with_a_reason():
    a = make()
    assert "short" in a.submit_audio(np.ones(100, np.int16), phone())
    from jammyvoice.core.states import Trigger as T

    a.dispatch(T.MUTE, source="test")
    assert "muted" in a.submit_audio(PCM, phone())


async def test_only_the_phone_answers_its_own_confirm():
    a, ran = make_power(FakeSTT(["restart the computer"]), ToolThenText("power", '{"action":"restart"}'))
    link = phone()
    a.submit_audio(PCM, link)
    await until(lambda: a.state is S.CONFIRMING, timeout=4)
    assert a.phone_owns(a._turn_id, link) and not a.phone_owns(a._turn_id, phone())
    a.resolve_confirm(True)                       # the PC's button
    assert "phone" in a.submit_text("yes")        # typed on the PC
    assert a.submit_audio(PCM, phone()) is not None  # a different phone
    await asyncio.sleep(0.1)
    assert ran == [] and a.state is S.CONFIRMING
    a.phone_answer(True, link)
    await until(lambda: ran == [["shutdown", "/r", "/t", "10"]], timeout=4)


async def test_the_phone_can_say_yes_out_loud():
    a, ran = make_power(FakeSTT(["restart the computer"], quick=["Yes."]), ToolThenText("power", '{"action":"restart"}'))
    link = phone()
    a.submit_audio(PCM, link)
    await until(lambda: a.state is S.CONFIRMING, timeout=4)
    assert a.submit_audio(PCM, link) is None
    await until(lambda: ran == [["shutdown", "/r", "/t", "10"]], timeout=4)


async def test_a_phone_that_drops_mid_confirm_means_no():
    a, ran = make_power(FakeSTT(["restart the computer"]), ToolThenText("power", '{"action":"restart"}'))
    link = phone()
    a.submit_audio(PCM, link)
    await until(lambda: a.state is S.CONFIRMING, timeout=4)
    link.close()
    a.phone_gone(link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    assert ran == []


async def test_a_phone_cannot_answer_the_pcs_confirm():
    a, ran = make_power(FakeSTT([]), ToolThenText("power", '{"action":"restart"}'))
    a.submit_text("restart the computer")
    await until(lambda: a.state is S.CONFIRMING)
    link = phone()
    assert "PC" in a.phone_answer(True, link)  # refused, and the phone is told so
    assert a.phone_owns(a._turn_id, link) is False
    assert "PC" in a.submit_text("yes", origin="phone", link=link)
    assert "PC" in a.submit_audio(PCM, link)
    await asyncio.sleep(0.1)
    assert ran == [] and a.state is S.CONFIRMING
    a.resolve_confirm(False)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP))


async def test_play_from_the_phone_opens_the_phones_music_app_and_reports_what_happened():
    a = make()
    q = a.bus.subscribe()
    link = phone(results=[{"ok": True, "detail": "YouTube Music"}])
    a.submit_text("play radiohead", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    acts = [m for m in link.out if isinstance(m, dict) and m.get("type") == "action"]
    assert acts == [{"type": "action", "id": acts[0]["id"], "action": "open_music", "query": "radiohead", "kind": "song"}]
    assert "YouTube Music" in said(a, q)
    assert not a.fake_platform.calls or all("spotify" not in str(c) for c in a.fake_platform.calls)


async def test_when_the_phone_says_it_is_playing_jarvis_says_so():
    a = make()
    q = a.bus.subscribe()
    link = phone(results=[{"ok": True, "detail": "Amazon Music", "playing": True}])
    a.submit_text("play radiohead", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    line = said(a, q)
    assert "Playing radiohead on Amazon Music" in line and "Tap play" not in line


async def test_where_to_play_it_is_not_part_of_the_song():
    from jammyvoice.core.orchestrator import _phone_query

    assert _phone_query("cliffs of dover eric johnson on my ios") == "cliffs of dover eric johnson"
    assert _phone_query("chon on amazon music") == "chon"
    assert _phone_query("muse on my phone please") == "muse"
    assert _phone_query("songs from the big chair") == "songs from the big chair"  # an album title stays
    a = make()
    link = phone(results=[{"ok": True, "detail": "Amazon Music", "playing": True}])
    a.submit_text("play cliffs of dover by eric johnson on my iOS", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    acts = [m for m in link.out if isinstance(m, dict) and m.get("type") == "action"]
    assert acts[0]["query"] == "cliffs of dover eric johnson"


async def test_phone_turns_tell_the_model_where_they_came_from():
    a = make()
    a.agent._origin = "phone"
    msgs, _ = a.agent._prepare(a.agent.models[1], 1, False, False)
    assert "iPhone" in msgs[0]["content"] and "never a PC app" in msgs[0]["content"]
    a.agent._origin = "voice"
    msgs, _ = a.agent._prepare(a.agent.models[1], 1, False, False)
    assert "iPhone" not in msgs[0]["content"]


async def test_when_the_phone_only_opened_the_song_jarvis_says_why():
    for autoplay, expect, never in ((None, "out of date", "Play it"), ("off", "Play it", "out of date"),
                                    ("unsupported", "Tap play", "Jammy")):
        a = make()
        q = a.bus.subscribe()
        link = phone(results=[{"ok": True, "detail": "Amazon Music", "playing": False, "autoplay": autoplay}])
        a.submit_text("play chon", origin="phone", link=link)
        await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
        line = said(a, q)
        assert expect in line and never not in line, (autoplay, line)


async def test_a_failed_open_is_reported_as_a_failure():
    a = make()
    q = a.bus.subscribe()
    link = phone(results=[{"ok": False, "detail": "Neither music app is installed."}])
    a.submit_text("play some chill music", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    line = said(a, q)
    assert "couldn't" in line and "installed" in line


async def test_pausing_from_the_phone_is_honest():
    a = make()
    q = a.bus.subscribe()
    link = phone()
    a.submit_text("pause the music", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    assert "can't control" in said(a, q)
    assert not [m for m in link.out if isinstance(m, dict) and m.get("type") == "action"]


async def test_phone_music_tool_needs_a_phone():
    a = make()
    q = a.bus.subscribe()
    from jammyvoice.core.orchestrator import FastIntent

    line = await a._run_fast("t", "x", FastIntent("phone_open_music", {"query": "muse"}), "typed")
    assert "Jammy Mobile" in line


async def test_pairing_is_asked_for_on_the_pc_and_refused_from_a_phone():
    a = make()
    a.phones = Phones(None)
    q = a.bus.subscribe()
    a.submit_text("pair my phone")
    await until(lambda: a.state is S.CONFIRMING, timeout=4)
    a.resolve_confirm(True)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    shown = []
    while not q.empty():
        ev = q.get_nowait()
        if ev.type == "show":
            shown.append(ev.data.get("text", ""))
    code = a.phones._code
    assert code and any(code in s for s in shown)
    # the code is shown on the PC only: not spoken, not in the action log, not in the model's memory
    assert code not in said(a, q)
    assert all(code not in str(m) for m in a.memory.window())
    assert a.phones.redeem(code, "phone")
    link = phone()
    a.submit_text("pair my phone", origin="phone", link=link)
    await until(lambda: a.state is S.CONFIRMING, timeout=4)
    a.phone_answer(True, link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    assert a.phones._code is None  # no new code from a phone


async def test_the_model_cannot_play_laptop_music_from_the_phone_even_if_it_tries():
    a = make(client=ToolThenText("spotify_play", '{"query": "muse", "kind": "artist"}', reply="Done."))
    link = phone()
    a.submit_text("put on something by muse please, whatever you like", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    assert not [c for c in a.fake_platform.calls if "spotify" in str(c)]
    assert not [m for m in link.out if isinstance(m, dict) and m.get("type") == "action"]


async def test_the_model_offers_phone_music_only_to_phone_turns():
    a = make()
    ag = a.agent
    ag._origin = "phone"
    from_phone = ag._offered(1)
    ag._origin = "voice"
    from_pc = ag._offered(1)
    assert "phone_open_music" in from_phone and "spotify_play" not in from_phone and "media" not in from_phone
    assert "phone_open_music" not in from_pc and "spotify_play" in from_pc


class FakeSpotify:
    def __init__(self, connected=True, wake_first=False, fail=None):
        self.connected, self.wake_first, self.fail, self.calls = connected, wake_first, fail, []

    def play(self, query, kind="track", wake=None, pick=None, wait_s=8, nowhere=""):
        self.calls.append((query, kind, pick([{"id": "ph", "type": "Smartphone", "name": "James's iPhone"},
                                              {"id": "pc", "type": "Computer", "is_active": True}])))
        if self.wake_first:
            wake()
        if self.fail:
            from jammyvoice.tools.spotify import SpotifyError

            raise SpotifyError(self.fail)
        return f"{query.title()} by Chon"


async def test_a_phone_set_to_spotify_plays_it_there_through_the_pc():
    a = make()
    a.spotify = FakeSpotify()
    q = a.bus.subscribe()
    link = phone(results=[])
    link.music = "spotify"
    a.submit_text("play chon on my phone", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    assert a.spotify.calls == [("chon", "track", "ph")]  # the iPhone, though the PC was the active device
    assert "playing chon by chon on spotify" in said(a, q).lower()
    assert not [m for m in link.out if isinstance(m, dict) and m.get("type") == "action"]  # nothing to open


async def test_spotify_not_running_on_the_phone_is_opened_first():
    a = make()
    a.spotify = FakeSpotify(wake_first=True)
    link = phone(results=[{"ok": True, "detail": "Spotify"}])
    link.music = "spotify"
    a.submit_text("play chon", origin="phone", link=link)
    await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
    acts = [m for m in link.out if isinstance(m, dict) and m.get("type") == "action"]
    assert len(acts) == 1 and acts[0]["kind"] == "app"


async def test_spotify_problems_are_said_and_never_called_playing():
    for sp, expect in ((FakeSpotify(connected=False), "Settings"), (None, "Settings"),
                       (FakeSpotify(fail="Spotify won't take orders from apps without Premium"), "Premium")):
        a = make()
        a.spotify = sp
        q = a.bus.subscribe()
        link = phone(results=[])
        link.music = "spotify"
        a.submit_text("play chon", origin="phone", link=link)
        await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
        line = said(a, q)
        assert expect in line and "Playing" not in line, line


async def test_liked_songs_and_playlists_from_the_phone_reach_spotify_as_such():
    for said_, want in (("play my liked songs", ("liked songs", "liked")), ("play my gym playlist", ("gym", "playlist"))):
        a = make()
        a.spotify = FakeSpotify()
        link = phone(results=[])
        link.music = "spotify"
        a.submit_text(said_, origin="phone", link=link)
        await until(lambda: a.state in (S.IDLE, S.FOLLOWUP), timeout=4)
        assert a.spotify.calls[0][:2] == want, a.spotify.calls
