import asyncio
import json
import socket
import subprocess

import pytest
from websockets.asyncio.client import connect

from jammyvoice.config.schema import AppConfig
from jammyvoice.tools import spicetify as S
from jammyvoice.tools.defs import register_all
from jammyvoice.tools.registry import Registry
from tests.tools.test_defs import FakePlatform, direct

ORIGIN = "https://xpui.app.spotify.com"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def link():
    lk = S.SpicetifyLink("k" * 40, free_port())
    await lk.start()
    yield lk
    await lk.aclose()


async def fake_spotify(lk, token, answer, origin=ORIGIN):
    """Plays the extension: says hello, then answers each command with answer(msg)."""
    ws = await connect(f"ws://127.0.0.1:{lk.port}", origin=origin)
    await ws.send(json.dumps({"type": "hello", "token": token, "version": "1.3"}))

    async def serve():
        try:
            async for raw in ws:
                msg = json.loads(raw)
                reply = answer(msg)
                if reply is not None:
                    await ws.send(json.dumps({"id": msg["id"], **reply}))
        except Exception:  # noqa: BLE001
            pass

    task = asyncio.ensure_future(serve())
    return ws, task


async def test_commands_go_and_answers_come_back(link):
    seen = []

    def answer(msg):
        seen.append(msg)
        return {"ok": True, "data": {"label": "Blinding Lights by The Weeknd"}}

    ws, task = await fake_spotify(link, "k" * 40, answer)
    assert await link.wait_connected(2)
    got = await link.call("play", query="blinding lights", kind="track")
    assert got == {"label": "Blinding Lights by The Weeknd"}
    assert seen[0]["cmd"] == "play" and seen[0]["args"] == {"query": "blinding lights", "kind": "track"}
    await ws.close()
    task.cancel()


async def test_wrong_key_is_dropped(link):
    ws, task = await fake_spotify(link, "wrong", lambda m: {"ok": True})
    await asyncio.sleep(0.2)
    assert not link.connected
    assert ws.close_code == 4401 or (await asyncio.wait_for(ws.wait_closed(), 2)) is None
    task.cancel()


async def test_other_websites_cannot_connect(link):
    with pytest.raises(Exception):  # noqa: B017 -- the handshake itself is refused (403)
        await fake_spotify(link, "k" * 40, lambda m: {"ok": True}, origin="https://evil.example")
    assert not link.connected


async def test_errors_and_silence_become_spicetify_errors(link):
    def answer(msg):
        if msg["cmd"] == "queue":
            return {"ok": False, "error": "Spotify found nothing for zzz"}
        return None  # never answers

    ws, task = await fake_spotify(link, "k" * 40, answer)
    await link.wait_connected(2)
    with pytest.raises(S.SpicetifyError, match="found nothing"):
        await link.call("queue", query="zzz")
    with pytest.raises(S.SpicetifyError, match="didn't answer"):
        await link.call("now_playing", timeout=0.2)
    with pytest.raises(ValueError):
        await link.call("eval", code="x")
    await ws.close()
    task.cancel()


async def test_not_connected():
    lk = S.SpicetifyLink("k" * 40, free_port())
    with pytest.raises(S.SpicetifyError, match="isn't connected"):
        await lk.call("now_playing")


def test_only_127_0_0_1():
    with pytest.raises(ValueError):
        S.SpicetifyLink("k" * 40, 8766, host="0.0.0.0")


def test_key_is_made_once_and_kept(tmp_path):
    p = tmp_path / "data" / "key.txt"
    k = S.load_token(p)
    assert len(k) >= 32 and S.load_token(p) == k


def test_extension_gets_port_and_key():
    js = S.extension_js("abc_DEF-123" * 4, 9001)
    assert 'ws://127.0.0.1:9001"' in js and '"' + "abc_DEF-123" * 4 + '"' in js
    assert "__TOKEN__" not in js and "__PORT__" not in js
    assert "eval(" not in js and "Function(" not in js


def test_enable_lists_it_once_then_applies(tmp_path, monkeypatch):
    ini = tmp_path / "config-xpui.ini"
    ini.write_text("[AdditionalOptions]\nextensions = spicetifydeck-bridge.js\n")
    monkeypatch.setattr(S, "config_path", lambda: ini)
    monkeypatch.setattr(S, "spicetify_exe", lambda: tmp_path / "spicetify.exe")
    ran = []

    def run(argv, **kw):
        ran.append(argv[1:])
        assert "shell" not in kw
        return subprocess.CompletedProcess(argv, 0, "", "")

    S.enable_in_spotify(run)
    assert ran == [["config", "extensions", "jammyvoice.js"], ["apply"]]
    ini.write_text("extensions = spicetifydeck-bridge.js|jammyvoice.js\n")
    ran.clear()
    S.enable_in_spotify(run)
    assert ran == [["apply"]]  # already listed: asking again could switch it off


def test_enable_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "config_path", lambda: tmp_path / "none.ini")
    monkeypatch.setattr(S, "spicetify_exe", lambda: tmp_path / "spicetify.exe")
    with pytest.raises(S.SpicetifyError, match="spicetify config: spotify is not installed"):
        S.enable_in_spotify(lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "spotify is not installed"))
    monkeypatch.setattr(S, "spicetify_exe", lambda: None)
    with pytest.raises(S.SpicetifyError, match="isn't installed"):
        S.enable_in_spotify()


# ---------- the tools ----------
class FakeLink:
    def __init__(self, connected=True, installed=True):
        self._connected, self.calls, self.answers = connected, [], {}
        self.installed = lambda: installed
        self.waited = 0

    @property
    def connected(self):
        return self._connected

    async def wait_connected(self, timeout):
        self.waited += 1
        return self._connected

    async def call(self, cmd, timeout=8.0, **args):
        self.calls.append((cmd, args))
        a = self.answers.get(cmd, {})
        if isinstance(a, Exception):
            raise a
        return a


def tools(link, control="spicetify", spotify=None):
    r, p = Registry(), FakePlatform()
    register_all(r, p, AppConfig(), run=direct, link=link, get_control=lambda: control, spotify=spotify)

    async def call(name, args=None):
        return await r.get(name).run(r.validate(name, args or {}))

    return call, p, r


async def test_play_goes_through_the_extension():
    lk = FakeLink()
    lk.answers["play"] = {"label": "Blinding Lights by The Weeknd"}
    call, p, _ = tools(lk)
    res = await call("spotify_play", {"query": "blinding lights"})
    assert res.ok and res.say == "Playing Blinding Lights by The Weeknd, sir."
    assert lk.calls == [("play", {"query": "blinding lights", "kind": "track"})]
    assert not [c for c in p.calls if c[0] == "launch"]


async def test_play_opens_spotify_and_waits_when_installed_but_closed():
    lk = FakeLink(connected=False)
    call, p, _ = tools(lk)
    res = await call("spotify_play", {"query": "levitating"})
    assert ("launch", "spotify:") in p.calls and lk.waited == 1
    assert ("launch", "spotify:search:levitating") in p.calls and res.data == {"opened": "search"}


async def test_play_nothing_found_and_other_modes():
    lk = FakeLink()
    lk.answers["play"] = S.SpicetifyError("Spotify found nothing for qqq")
    call, _, _ = tools(lk)
    assert "found nothing" in (await call("spotify_play", {"query": "qqq"})).say
    assert [c[1]["kind"] for c in lk.calls] == ["track", "artist", "album"]  # every kind tried before giving up
    lk.calls.clear()
    call, p, _ = tools(lk, control="search")
    await call("spotify_play", {"query": "qqq"})
    assert lk.calls == [] and ("launch", "spotify:search:qqq") in p.calls


async def test_a_band_with_no_song_of_that_name_plays_as_the_artist():
    class BandLink(FakeLink):
        async def call(self, cmd, timeout=8.0, **args):
            self.calls.append((cmd, args))
            if args["kind"] == "track":
                raise S.SpicetifyError("Spotify found nothing for chon")
            return {"label": "Chon"}

    lk = BandLink()
    call, _, _ = tools(lk)
    res = await call("spotify_play", {"query": "chon"})
    assert res.ok and res.say == "Playing Chon, sir." and res.data["kind"] == "artist"
    assert [c[1]["kind"] for c in lk.calls] == ["track", "artist"]


async def test_an_album_or_artist_request_is_not_retried():
    lk = FakeLink()
    lk.answers["play"] = S.SpicetifyError("Spotify found nothing for zzz")
    call, _, _ = tools(lk)
    await call("spotify_play", {"query": "zzz", "kind": "album"})
    assert len(lk.calls) == 1


async def test_now_playing_like_queue_shuffle():
    lk = FakeLink()
    lk.answers.update(now_playing={"playing": True, "title": "Bad Guy", "artist": "Billie Eilish", "album": "x"},
                      queue={"label": "Levitating by Dua Lipa"}, shuffle={"on": True})
    call, _, r = tools(lk)
    assert (await call("spotify_now_playing")).say == "This is Bad Guy by Billie Eilish, sir."
    assert r.get("spotify_now_playing").untrusted_output
    assert (await call("spotify_like")).say == "Added to your Liked Songs, sir."
    assert (await call("spotify_like", {"on": False})).say == "Removed it from your Liked Songs, sir."
    assert (await call("spotify_queue", {"query": "levitating"})).say == "Queued Levitating by Dua Lipa, sir."
    assert (await call("spotify_shuffle")).say == "Shuffle's on, sir."
    assert lk.calls[1:] == [("like", {"on": True}), ("like", {"on": False}), ("queue", {"query": "levitating"}),
                            ("shuffle", {})]


async def test_extras_explain_what_they_need():
    call, _, _ = tools(FakeLink(connected=False))
    assert "isn't open" in (await call("spotify_now_playing")).say
    call, _, _ = tools(FakeLink(connected=False, installed=False))
    assert "Settings" in (await call("spotify_like")).say
    call, _, _ = tools(None)
    assert "Settings" in (await call("spotify_shuffle")).say


async def test_liked_songs_go_through_your_account_never_the_extension():
    class Account:
        connected = True

        def __init__(self):
            self.played = []

        def play(self, query, kind="track", wake=None, **kw):
            self.played.append((query, kind))
            return "your liked songs"

    lk = FakeLink()
    acct = Account()
    call, _, _ = tools(lk, spotify=acct)
    res = await call("spotify_play", {"query": "liked songs", "kind": "liked"})
    assert res.ok and acct.played == [("liked songs", "liked")] and lk.calls == []
    call, _, _ = tools(FakeLink())
    res = await call("spotify_play", {"query": "liked songs", "kind": "liked"})
    assert not res.ok and "Settings" in res.say


async def test_a_saved_playlist_plays_through_your_account_not_the_extension(tmp_path):
    from jammyvoice.tools.spotify import Spotify

    class Played(Spotify):
        played = []

        def play(self, query, kind="track", wake=None, **kw):
            self.played.append((query, kind))
            return "your playlist best music ever"

    sp = Played("cid", tmp_path / "spotify.json")
    (tmp_path / "spotify.json").write_text('{"refresh_token": "r"}')
    sp.save_playlist("best music ever", "spotify:playlist:3cEYpjA9oz9GiPac4AsH4n")
    lk = FakeLink()
    call, _, _ = tools(lk, spotify=sp)
    res = await call("spotify_play", {"query": "best music ever", "kind": "playlist"})
    assert res.ok and sp.played == [("best music ever", "playlist")] and lk.calls == []
    res = await call("spotify_play", {"query": "road trip", "kind": "playlist"})  # not saved: the extension, as before
    assert lk.calls and sp.played == [("best music ever", "playlist")]
    saved = await call("spotify_save_playlist", {"name": "gym", "link": "spotify:playlist:" + "A" * 22})
    assert saved.ok and "gym" in saved.say
    bad = await call("spotify_save_playlist", {"name": "gym", "link": "https://evil.example/x"})
    assert not bad.ok
