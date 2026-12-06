"""Jammy Mobile over a real socket: pairing, the phone's hello, push-to-talk audio up, speech down."""

import asyncio
import json

import numpy as np
import pytest
from websockets.asyncio.client import connect

from jammyvoice.api.phones import CODE_TRIES, Phones, RemotePlayer
from jammyvoice.api.server import LocalApi, PhoneHooks
from jammyvoice.core.events import Event, EventBus
from tests.test_api import TOKEN, free_port, get

REMOTE = "laptop.tail12ab.ts.net"


@pytest.fixture
async def api(tmp_path):
    bus = EventBus()
    seen = {"audio": [], "commands": [], "answers": [], "gone": 0, "links": []}

    def audio(pcm, link):
        seen["audio"].append(pcm)
        seen["links"].append(link)
        return None if pcm.size else "empty"

    def command(text, link):
        seen["commands"].append(text)
        seen["links"].append(link)

    def answer(yes, link):
        seen["answers"].append(yes)
        return None if yes else "That question is waiting for an answer on the PC."

    def gone(link):
        seen["gone"] += 1

    phones = Phones(tmp_path / "phones.json")
    srv = LocalApi(bus, TOKEN, status=lambda: {"state": "idle"}, command=lambda t: None, stop=lambda: None,
                   port=free_port(), remote_host=REMOTE, phones=phones,
                   phone_hooks=PhoneHooks(command=command, audio=audio, answer=answer, gone=gone,
                                          owns=lambda tid, link: tid == "mine"))
    await srv.start()
    srv.seen, srv.bus_ = seen, bus
    yield srv
    await srv.aclose()


async def pair(api, code, name="James's iPhone"):
    async with connect(f"ws://127.0.0.1:{api.port}/events") as ws:
        await ws.send(json.dumps({"type": "pair", "code": code, "name": name}))
        return json.loads(await ws.recv())


async def test_pairing_gives_a_token_once_and_stores_only_its_hash(api, tmp_path):
    code = api.phones.new_code()
    got = await pair(api, code)
    assert got["type"] == "paired" and len(got["token"]) >= 40
    stored = (tmp_path / "phones.json").read_text()
    assert got["token"] not in stored and "James's iPhone" in stored
    assert (await pair(api, code))["type"] == "pair_failed"  # a code works once


async def test_wrong_codes_use_up_the_code(api):
    code = api.phones.new_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(CODE_TRIES):
        assert (await pair(api, wrong))["type"] == "pair_failed"
    assert (await pair(api, code))["type"] == "pair_failed"


async def test_expired_code_is_refused(tmp_path):
    t = [1000.0]
    p = Phones(tmp_path / "p.json", now=lambda: t[0])
    code = p.new_code()
    t[0] += 301
    assert p.redeem(code, "x") is None


async def test_unknown_phone_token_and_the_desktop_token_are_kept_apart(api):
    async with connect(f"ws://127.0.0.1:{api.port}/events") as ws:
        await ws.send(json.dumps({"type": "hello", "phone_token": "x" * 43}))
        with pytest.raises(Exception):
            await ws.recv()
    assert ws.close_code == 4003
    # the desktop API token is not a phone token
    async with connect(f"ws://127.0.0.1:{api.port}/events") as ws:
        await ws.send(json.dumps({"type": "hello", "phone_token": TOKEN}))
        with pytest.raises(Exception):
            await ws.recv()
    assert ws.close_code == 4003


async def phone(api, origin=None):
    token = (await pair(api, api.phones.new_code()))["token"]
    if origin:  # as Tailscale Serve passes it on: Host is the tailnet name, the socket is 127.0.0.1
        ws = await connect(f"ws://{REMOTE}/events", origin=origin, host="127.0.0.1", port=api.port)
    else:
        ws = await connect(f"ws://127.0.0.1:{api.port}/events")
    await ws.send(json.dumps({"type": "hello", "phone_token": token}))
    ready = json.loads(await ws.recv())
    assert ready["type"] == "ready" and ready["phone"] == "James's iPhone"
    return ws


async def test_the_tailnet_origin_and_host_are_let_in_but_no_other(api):
    ws = await phone(api, origin=f"https://{REMOTE}")
    await ws.close()
    with pytest.raises(Exception):
        async with connect(f"ws://127.0.0.1:{api.port}/events", origin="https://evil.example"):
            pass
    loop = asyncio.get_running_loop()
    assert (await loop.run_in_executor(None, get, api.port, "/status", TOKEN, REMOTE))[0] == 200
    assert (await loop.run_in_executor(None, get, api.port, "/status", TOKEN, "evil.example"))[0] == 421
    # a tailnet Host is still no use without the right Origin
    with pytest.raises(Exception):
        async with connect(f"ws://{REMOTE}/events", origin="https://evil.example", host="127.0.0.1", port=api.port):
            pass


async def test_push_to_talk_audio_arrives_whole(api):
    ws = await phone(api)
    pcm = (np.sin(np.arange(16000 * 2) / 7) * 8000).astype(np.int16)
    data = pcm.astype("<i2").tobytes()
    await ws.send(json.dumps({"type": "audio_start", "rate": 16000}))
    for i in range(0, len(data), 4096):
        await ws.send(data[i:i + 4096])
    await ws.send(json.dumps({"type": "audio_end"}))
    assert json.loads(await ws.recv()) == {"type": "accepted"}
    assert np.array_equal(api.seen["audio"][0], pcm)
    # a cancelled recording never reaches Jarvis
    await ws.send(json.dumps({"type": "audio_start", "rate": 16000}))
    await ws.send(data[:4096])
    await ws.send(json.dumps({"type": "audio_cancel"}))
    await ws.send(json.dumps({"type": "audio_end"}))
    await ws.send(json.dumps({"type": "ping"}))
    assert json.loads(await ws.recv())["type"] == "pong"
    assert len(api.seen["audio"]) == 1
    # the wrong rate is refused, not resampled by guesswork
    await ws.send(json.dumps({"type": "audio_start", "rate": 44100}))
    assert json.loads(await ws.recv())["type"] == "error"
    await ws.close()
    await asyncio.sleep(0.05)
    assert api.seen["gone"] == 1 and not api.links


async def test_speech_comes_back_as_headers_and_pcm(api):
    ws = await phone(api)
    await ws.send(json.dumps({"type": "command", "text": "hello"}))
    assert json.loads(await ws.recv()) == {"type": "accepted"}
    link = api.seen["links"][0]
    pcm = np.arange(24000, dtype=np.int16)  # 1 s at 24 kHz, 48000 bytes: two frames

    async def chunks():
        yield pcm

    player = RemotePlayer(link, "t1")
    RemotePlayer.LEAD_S = 1.5
    play = asyncio.ensure_future(player.play(chunks(), 24000))
    head = json.loads(await ws.recv())
    assert head == {"type": "audio", "turn_id": "t1", "seq": 0, "rate": 24000, "bytes": 48000}
    got = b""
    while len(got) < 48000:
        frame = await ws.recv()
        assert isinstance(frame, bytes)
        got += frame
    assert np.array_equal(np.frombuffer(got, "<i2"), pcm)
    assert await play is True
    assert json.loads(await ws.recv()) == {"type": "audio_done", "turn_id": "t1"}
    await ws.close()


async def test_an_action_reports_what_the_phone_said(api):
    ws = await phone(api)
    await ws.send(json.dumps({"type": "command", "text": "x"}))
    await ws.recv()
    link = api.seen["links"][0]
    ask = asyncio.ensure_future(link.ask({"action": "open_music", "query": "Muse"}, timeout=2))
    msg = json.loads(await ws.recv())
    assert msg["type"] == "action" and msg["action"] == "open_music"
    await ws.send(json.dumps({"type": "action_result", "id": msg["id"], "ok": False, "detail": "no app"}))
    assert await ask == {"ok": False, "detail": "no app", "playing": False, "autoplay": None}
    ask = asyncio.ensure_future(link.ask({"action": "open_music", "query": "Muse"}, timeout=2))
    msg = json.loads(await ws.recv())
    await ws.send(json.dumps({"type": "action_result", "id": msg["id"], "ok": True, "detail": "Amazon Music",
                              "playing": True}))
    assert (await ask)["playing"] is True
    # no answer is a failure, never a success
    assert (await link.ask({"action": "open_music"}, timeout=0.2))["ok"] is False
    await ws.close()


async def test_forgetting_phones_closes_them_and_their_tokens_stop_working(api):
    token = (await pair(api, api.phones.new_code()))["token"]
    ws = await connect(f"ws://127.0.0.1:{api.port}/events")
    await ws.send(json.dumps({"type": "hello", "phone_token": token}))
    await ws.recv()
    assert api.phones.forget_all() == 1
    await api.drop_phones()
    with pytest.raises(Exception):
        while True:
            await ws.recv()
    assert ws.close_code == 4003
    async with connect(f"ws://127.0.0.1:{api.port}/events") as ws2:
        await ws2.send(json.dumps({"type": "hello", "phone_token": token}))
        with pytest.raises(Exception):
            await ws2.recv()


async def test_a_confirm_says_whose_it_is_and_an_ignored_answer_is_refused(api):
    ws = await phone(api)
    api.bus_.publish(Event("confirm", "mine", {"readback": "Restart?"}))
    api.bus_.publish(Event("confirm", "pcs", {"readback": "Restart?"}))
    first, second = json.loads(await ws.recv()), json.loads(await ws.recv())
    assert first["data"]["mine"] is True and second["data"]["mine"] is False
    await ws.send(json.dumps({"type": "answer", "yes": True}))
    assert json.loads(await ws.recv()) == {"type": "accepted"}
    await ws.send(json.dumps({"type": "answer", "yes": False}))
    assert json.loads(await ws.recv())["type"] == "refused"
    await ws.close()


async def test_events_reach_the_phone(api):
    ws = await phone(api)
    api.bus_.publish(Event("say", "ab", {"text": "Hello, sir."}))
    ev = json.loads(await ws.recv())
    assert ev["type"] == "event" and ev["event"] == "say"
    await ws.close()


async def test_two_host_headers_are_refused_not_crashed(api):
    reader, writer = await asyncio.open_connection("127.0.0.1", api.port)
    writer.write(f"GET /status HTTP/1.1\r\nHost: 127.0.0.1:{api.port}\r\nHost: evil.example\r\n"
                 f"Authorization: Bearer {TOKEN}\r\n\r\n".encode())
    await writer.drain()
    line = await asyncio.wait_for(reader.readline(), 3)
    writer.close()
    assert b" 421 " in line


async def test_the_phone_says_which_music_app_it_uses(api):
    token = (await pair(api, api.phones.new_code()))["token"]
    ws = await connect(f"ws://127.0.0.1:{api.port}/events")
    await ws.send(json.dumps({"type": "hello", "phone_token": token, "app": "1.2.0", "music": "spotify"}))
    await ws.recv()
    link = next(iter(api.links))
    assert link.music == "spotify"
    await ws.send(json.dumps({"type": "prefs", "music": "amazon"}))
    await ws.send(json.dumps({"type": "prefs", "music": "rm -rf"}))  # not a music app: ignored
    await ws.send(json.dumps({"type": "ping"}))
    assert json.loads(await ws.recv())["type"] == "pong"
    assert link.music == "amazon"
    await ws.close()
