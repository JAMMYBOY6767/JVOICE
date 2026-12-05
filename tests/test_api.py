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
