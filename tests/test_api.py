import asyncio
import json
import socket
import urllib.error
import urllib.request

import pytest
from websockets.asyncio.client import connect

from jammyvoice.api.server import LocalApi
from jammyvoice.core.events import Event, EventBus

TOKEN = "t" * 32


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def api():
    bus = EventBus()
    seen = {"commands": [], "stops": 0}

    def command(text):
        seen["commands"].append(text)
        return None if text != "busy" else "Still starting up."

    def stop():
        seen["stops"] += 1

    port = free_port()
    srv = LocalApi(bus, TOKEN, status=lambda: {"state": "idle"}, command=command, stop=stop, port=port)
    await srv.start()
    srv.seen, srv.bus_ = seen, bus
    yield srv
    await srv.aclose()


def get(port, path, token=TOKEN, host=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if host:
        req.add_header("Host", host)
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


async def test_status_and_history_need_the_token(api):
    loop = asyncio.get_running_loop()
    code, body = await loop.run_in_executor(None, get, api.port, "/status")
    assert code == 200 and json.loads(body) == {"state": "idle"}
    assert (await loop.run_in_executor(None, get, api.port, "/status", None))[0] == 401
    assert (await loop.run_in_executor(None, get, api.port, "/status", "wrong" * 8))[0] == 401
    api.bus_.publish(Event("say", "ab", {"text": "Hello, sir."}))
    api.bus_.publish(Event("level", None, {"rms": 1}))  # mic levels aren't history
    await asyncio.sleep(0.05)
    code, body = await loop.run_in_executor(None, get, api.port, "/history?n=5")
    assert code == 200 and [h["event"] for h in json.loads(body)] == ["say"]


async def test_a_rebound_host_name_is_refused(api):
    code, _ = await asyncio.get_running_loop().run_in_executor(None, get, api.port, "/status", TOKEN, "evil.example")
    assert code == 421


async def test_websocket_hello_then_events_and_commands(api):
    async with connect(f"ws://127.0.0.1:{api.port}/events") as ws:
        await ws.send(json.dumps({"type": "hello", "token": TOKEN}))
        assert json.loads(await ws.recv())["type"] == "ready"
        await ws.send(json.dumps({"type": "command", "text": "what time is it"}))
        assert json.loads(await ws.recv()) == {"type": "accepted"}
        await ws.send(json.dumps({"type": "command", "text": "busy"}))
        assert json.loads(await ws.recv())["type"] == "refused"
        await ws.send(json.dumps({"type": "stop"}))
        assert json.loads(await ws.recv()) == {"type": "stopped"}
        api.bus_.publish(Event("state", None, {"state": "idle"}))
        ev = json.loads(await ws.recv())
        assert ev["type"] == "event" and ev["event"] == "state"
    assert api.seen == {"commands": ["what time is it", "busy"], "stops": 1}


async def test_websocket_wrong_token_or_browser_origin_is_refused(api):
    async with connect(f"ws://127.0.0.1:{api.port}/events") as ws:
        await ws.send(json.dumps({"type": "hello", "token": "nope"}))
        with pytest.raises(Exception):
            await ws.recv()
    assert ws.close_code == 4003
    with pytest.raises(Exception):
        async with connect(f"ws://127.0.0.1:{api.port}/events", origin="https://evil.example"):
            pass
    assert api.seen["commands"] == []


def test_only_localhost():
    with pytest.raises(ValueError):
        LocalApi(EventBus(), TOKEN, status=dict, command=lambda t: None, stop=lambda: None, host="0.0.0.0")


@pytest.fixture
async def hub_api():
    bus = EventBus()
    seen = {"answers": [], "settings": 0}
    state = {"state": "listening"}
    port = free_port()

    def settings():
        seen["settings"] += 1

    srv = LocalApi(bus, TOKEN, status=lambda: dict(state), command=lambda t: None, stop=lambda: None, port=port,
                   answer=seen["answers"].append,
                   overview=lambda: {"integrations": [{"id": "spotify", "ok": True}], "tasks": [], "running": [],
                                     "permissions": []},
                   levels=lambda: (0.25, 0.5), open_settings=settings)
    await srv.start()
    srv.seen, srv.bus_, srv.state = seen, bus, state
    yield srv
    await srv.aclose()


async def _next(ws, kind):
    for _ in range(50):
        msg = json.loads(await asyncio.wait_for(ws.recv(), 2))
        if msg.get("type") == kind:
            return msg
    raise AssertionError(f"no {kind}")


async def test_desktop_app_answers_reads_overview_and_history(hub_api):
    hub_api.bus_.publish(Event("say", "t1", {"text": "Done, sir."}))
    await asyncio.sleep(0.05)
    async with connect(f"ws://127.0.0.1:{hub_api.port}/events") as ws:
        await ws.send(json.dumps({"type": "hello", "token": TOKEN, "client": "hub"}))
        assert json.loads(await ws.recv())["type"] == "ready"
        await ws.send(json.dumps({"type": "answer", "yes": True}))
        assert (await _next(ws, "accepted")) == {"type": "accepted"}
        await ws.send(json.dumps({"type": "overview"}))
        ov = await _next(ws, "overview")
        assert ov["integrations"][0]["id"] == "spotify" and ov["phones"] == []
        await ws.send(json.dumps({"type": "history", "n": 5}))
        hist = await _next(ws, "history")
        assert [h["event"] for h in hist["items"]] == ["say"]
        await ws.send(json.dumps({"type": "open_settings"}))
        await _next(ws, "accepted")
        assert hub_api.hubs == 1
    for _ in range(20):
        if hub_api.hubs == 0:
            break
        await asyncio.sleep(0.05)
    assert hub_api.seen == {"answers": [True], "settings": 1}


async def test_levels_only_when_asked_and_only_while_live(hub_api):
    async with connect(f"ws://127.0.0.1:{hub_api.port}/events") as ws:
        await ws.send(json.dumps({"type": "hello", "token": TOKEN, "levels": True}))
        await ws.recv()
        lv = await _next(ws, "levels")
        assert lv == {"type": "levels", "mic": 0.25, "out": 0.5}
        hub_api.state["state"] = "idle"
        await asyncio.sleep(0.15)
        with pytest.raises(TimeoutError):
            while True:  # drain what was already sent, then nothing more
                await asyncio.wait_for(ws.recv(), 0.3)
    assert hub_api.hubs == 0  # a script, not the window


async def test_a_phone_style_message_from_a_script_without_hooks_is_refused(api):
    async with connect(f"ws://127.0.0.1:{api.port}/events") as ws:
        await ws.send(json.dumps({"type": "hello", "token": TOKEN}))
        await ws.recv()
        await ws.send(json.dumps({"type": "overview"}))
        assert json.loads(await ws.recv())["type"] == "error"


async def test_desktop_settings_and_permissions_go_to_the_assistant():
    class Desk:
        def __init__(self):
            self.calls = []

        def settings(self):
            return {"speed": 1.0}

        def change_setting(self, key, value):
            self.calls.append((key, value))
            return None if key == "speed" else "unknown setting"

        def set_permission(self, tool, klass):
            self.calls.append((tool, klass))
            return None if tool == "close_app" else "install_software always asks first"

        def test_speaker_now(self):
            self.calls.append("speaker")

    desk, port = Desk(), free_port()
    srv = LocalApi(EventBus(), TOKEN, status=lambda: {"state": "idle"}, command=lambda t: None, stop=lambda: None,
                   port=port, desktop=desk)
    await srv.start()
    try:
        async with connect(f"ws://127.0.0.1:{port}/events") as ws:
            await ws.send(json.dumps({"type": "hello", "token": TOKEN}))
            await ws.recv()
            for msg, want in ((({"type": "settings"}), {"type": "settings", "speed": 1.0}),
                              ({"type": "set_setting", "key": "speed", "value": 1.2}, {"type": "accepted"}),
                              ({"type": "set_setting", "key": "moon", "value": 1}, "refused"),
                              ({"type": "set_permission", "tool": "close_app", "class": "SAFE"}, {"type": "accepted"}),
                              ({"type": "set_permission", "tool": "install_software", "class": "SAFE"}, "refused"),
                              ({"type": "set_permission", "tool": 5}, "refused"),
                              ({"type": "test_speaker"}, {"type": "accepted"})):
                await ws.send(json.dumps(msg))
                got = await _next(ws, want if isinstance(want, str) else want["type"])
                if not isinstance(want, str):
                    assert got == want
        assert desk.calls == [("speed", 1.2), ("moon", 1), ("close_app", "SAFE"), ("install_software", "SAFE"),
                              "speaker"]
    finally:
        await srv.aclose()


async def test_the_app_gets_the_now_playing_card_and_can_press_its_keys():
    class Desk:
        pressed = []

        async def now_playing_card(self):
            return {"title": "Midnight City", "artist": "M83", "playing": False}

        def media_key(self, action):
            self.pressed.append(action)
            return None if action == "next" else "unknown button"

    port = free_port()
    srv = LocalApi(EventBus(), TOKEN, status=lambda: {"state": "idle"}, command=lambda t: None, stop=lambda: None,
                   port=port, desktop=Desk())
    await srv.start()
    try:
        async with connect(f"ws://127.0.0.1:{port}/events") as ws:
            await ws.send(json.dumps({"type": "hello", "token": TOKEN, "client": "hub", "music": True}))
            await ws.recv()
            got = await _next(ws, "now_playing")
            assert got["title"] == "Midnight City" and got["artist"] == "M83"
            await ws.send(json.dumps({"type": "media", "action": "next"}))
            assert (await _next(ws, "accepted")) == {"type": "accepted"}
            await ws.send(json.dumps({"type": "media", "action": "eject"}))
            assert (await _next(ws, "refused"))["why"] == "unknown button"
        assert Desk.pressed == ["next", "eject"]
    finally:
        await srv.aclose()


async def test_the_window_gets_the_weather_and_again_when_the_town_changes():
    class Desk:
        town = "Lincoln"

        async def weather_card(self):
            return {"place": self.town, "now": 6, "unit": "celsius"}

        def change_setting(self, key, value):
            self.town = value

    port = free_port()
    srv = LocalApi(EventBus(), TOKEN, status=lambda: {"state": "idle"}, command=lambda t: None, stop=lambda: None,
                   port=port, desktop=Desk())
    await srv.start()
    try:
        async with connect(f"ws://127.0.0.1:{port}/events") as ws:
            await ws.send(json.dumps({"type": "hello", "token": TOKEN, "client": "hub", "weather": True}))
            await ws.recv()
            got = await _next(ws, "weather")
            assert (got["place"], got["now"], got["unit"]) == ("Lincoln", 6, "celsius")
            await ws.send(json.dumps({"type": "set_setting", "key": "home", "value": "York"}))
            assert (await _next(ws, "weather"))["place"] == "York"
    finally:
        await srv.aclose()
