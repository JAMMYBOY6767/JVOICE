import asyncio
import json
import socket
import urllib.error
import urllib.request

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from jammyvoice.holodeck.server import HoloServer


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def holo(tmp_path):
    web = tmp_path / "web"
    (web / "vendor").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>JARVIS Holodeck</title>")
    (web / "holodeck.js").write_text("// page")
    (tmp_path / "secret.py").write_text("SECRET")
    models = tmp_path / "models"
    (models / "abc").mkdir(parents=True)
    (models / "abc" / "scene.glb").write_bytes(b"glTF" + b"\0" * 100)
    (models / "abc" / "scene.gltf").write_text("{}")
    (models / "abc" / "t.ktx2").write_bytes(b"x")
    events = []
    clock = [1000.0]
    port = free_port()
    srv = HoloServer(web, models, port, events.append, now=lambda: clock[0])
    await srv.start()
    srv.events, srv.clock, srv.url = events, clock, f"http://127.0.0.1:{port}"
    yield srv
    await srv.aclose()


def get(url, cookie=None, host=None):
    req = urllib.request.Request(url)
    if cookie:
        req.add_header("Cookie", cookie)
    if host:
        req.add_header("Host", host)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310 -- local test server
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


async def aget(*a, **kw):
    return await asyncio.get_running_loop().run_in_executor(None, lambda: get(*a, **kw))


async def signed_in(holo) -> str:
    st, h, _ = await aget(f"{holo.url}/auth?code={holo.new_launch_code()}")
    assert st == 204
    return h["Set-Cookie"].split(";")[0]


async def test_models_need_a_cookie_but_page_code_does_not(holo):
    # the page's own code must load before it can sign in; it holds nothing private
    st, _, body = await aget(f"{holo.url}/static/holodeck.js")
    assert st == 200 and body == b"// page"
    assert (await aget(f"{holo.url}/models/abc/scene.glb"))[0] == 401
    cookie = await signed_in(holo)
    assert (await aget(f"{holo.url}/models/abc/scene.glb", cookie))[0] == 200


async def test_launch_code_is_single_use_and_expires(holo):
    code = holo.new_launch_code()
    st, h, _ = await aget(f"{holo.url}/auth?code={code}")
    assert st == 204 and "HttpOnly" in h["Set-Cookie"] and "SameSite=Strict" in h["Set-Cookie"]
    assert (await aget(f"{holo.url}/auth?code={code}"))[0] == 403
    old = holo.new_launch_code()
    holo.clock[0] += 61
    assert (await aget(f"{holo.url}/auth?code={old}"))[0] == 403


async def test_wrong_host_refused(holo):
    port = holo.url.rsplit(":", 1)[1]
    assert (await aget(f"{holo.url}/", host=f"localhost:{port}"))[0] == 421


async def test_no_path_traversal(holo):
    cookie = await signed_in(holo)
    for path in ("/static/../secret.py", "/models/abc/../../secret.py", "/static/vendor%2F..%2F..%2Fsecret.py",
                 "/static/..%5Csecret.py", "/models/abc/nope.glb"):
        assert (await aget(holo.url + path, cookie))[0] == 404, path


async def test_link_needs_cookie_and_filters_events(holo):
    ws_url = holo.url.replace("http", "ws") + "/link"
    with pytest.raises(InvalidStatus):
        async with connect(ws_url, origin=holo.url):
            pass
    cookie = await signed_in(holo)
    async with connect(ws_url, origin=holo.url, additional_headers={"Cookie": cookie}) as ws:
        await ws.send(json.dumps({"type": "loaded", "id": "a", "parts": ["Fan"]}))
        await ws.send(json.dumps({"type": "command", "text": "format c"}))
        await ws.send(json.dumps({"type": "selected", "part": None}))
        for _ in range(50):
            if len(holo.events) >= 2:
                break
            await asyncio.sleep(0.02)
        assert holo.connected
        assert await holo.send({"type": "notice", "text": "hi"}) is True
        assert json.loads(await ws.recv()) == {"type": "notice", "text": "hi"}
    assert holo.events == [{"type": "loaded", "id": "a", "parts": ["Fan"]}, {"type": "selected", "part": None}]


async def test_session_ends(holo):
    cookie = await signed_in(holo)
    holo.end_session()
    assert (await aget(f"{holo.url}/models/abc/scene.glb", cookie))[0] == 401


async def test_model_file_served_with_type(holo):
    cookie = await signed_in(holo)
    for name, ctype in (("scene.glb", "model/gltf-binary"), ("scene.gltf", "model/gltf+json"), ("t.ktx2", "image/ktx2")):
        st, h, _ = await aget(f"{holo.url}/models/abc/{name}", cookie)
        assert st == 200 and h["Content-Type"] == ctype
    st, h, body = await aget(f"{holo.url}/", None)
    assert st == 200 and "default-src 'self'" in h["Content-Security-Policy"] and b"Holodeck" in body
    # glTF textures inside a .glb are read back from blob: and data: addresses: blocking them leaves models white
    connect = [d for d in h["Content-Security-Policy"].split(";") if d.strip().startswith("connect-src")][0]
    assert "blob:" in connect and "data:" in connect and "https:" not in connect and "http:" not in connect
