"""The local API, for JammyHub and your own scripts. 127.0.0.1 only, token on every request.

  GET /status              what I'm doing:  {"state", "game", "tutorial"}
  GET /history?n=20        the last events (what was heard, said and done)
  WS  /events              first message {"type": "hello", "token": "..."}; then every event as
                           JSON, and you may send {"type": "command", "text": "..."} (runs like a
                           typed request: same router, same gate, CONFIRM still needs your voice
                           or a click) or {"type": "stop"} (the kill switch).

HTTP needs "Authorization: Bearer <JAMMYVOICE_API_TOKEN>" (from .env). Web pages can't use it:
a browser can't add that header without a preflight this server never answers, WebSockets
with an Origin header (every browser sends one) are refused, and the Host header must be
this machine, so a rebound DNS name gets nowhere.
"""

import asyncio
import hmac
import json
import logging
from collections import deque
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

from jammyvoice.core.events import Event, EventBus

log = logging.getLogger(__name__)
_KEEP = 200
_SHOWN = {"state", "transcript", "say", "show", "action", "turn_done", "tutorial", "confirm", "error"}


class LocalApi:
    def __init__(self, bus: EventBus, token: str, *, status: Callable[[], dict], command: Callable[[str], str | None],
                 stop: Callable[[], None], host: str = "127.0.0.1", port: int = 8765):
        if host != "127.0.0.1":
            raise ValueError("the local API only listens on 127.0.0.1")
        if len(token) < 16:
            raise ValueError("the API token is too short")
        self.bus, self.token, self.host, self.port = bus, token, host, port
        self._status, self._command, self._stop = status, command, stop
        self.history: deque[dict] = deque(maxlen=_KEEP)
        self._server = None
        self._tasks: list[asyncio.Task] = []
        self._hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    # ---------- life ----------
    async def start(self) -> None:
        from websockets.asyncio.server import serve

        self._q = self.bus.subscribe()
        self._tasks.append(asyncio.ensure_future(self._record()))
        self._server = await serve(self._ws, self.host, self.port, process_request=self._http, origins=[None],
                                   max_size=64 * 1024, ping_interval=20, server_header=None)
        log.info("local api listening", extra={"port": self.port})

    async def aclose(self) -> None:
        for t in self._tasks:
            t.cancel()
        self.bus.unsubscribe(self._q)
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _record(self) -> None:
        while True:
            ev = await self._q.get()
            if ev.type in _SHOWN:
                self.history.append(_jsonable(ev))

    # ---------- checks ----------
    def _token_ok(self, given: str | None) -> bool:
        return isinstance(given, str) and hmac.compare_digest(given.encode(), self.token.encode())

    def _http(self, conn, request):
        """Plain HTTP GETs (and the WebSocket handshake, which passes through)."""
        if request.headers.get("Host", "") not in self._hosts:
            return conn.respond(421, "wrong host\n")
        path = urlsplit(request.path)
        if path.path == "/events":
            return None  # the WebSocket: checked by origin here, by token in its first message
        auth = request.headers.get("Authorization", "")
        if not self._token_ok(auth[7:] if auth.startswith("Bearer ") else None):
            return conn.respond(401, "token required\n")
        if path.path == "/status":
            return _json(conn, self._status())
        if path.path == "/history":
            try:
                n = max(1, min(_KEEP, int(parse_qs(path.query).get("n", ["20"])[0])))
            except ValueError:
                n = 20
            return _json(conn, list(self.history)[-n:])
        return conn.respond(404, "not found\n")

    async def _ws(self, conn) -> None:
        try:
            hello = json.loads(await asyncio.wait_for(conn.recv(), 5))
        except (TimeoutError, ValueError, TypeError):
            await conn.close(4001, "hello first")
            return
        if not (isinstance(hello, dict) and hello.get("type") == "hello" and self._token_ok(hello.get("token"))):
            log.warning("local api: bad token")
            await conn.close(4003, "bad token")
            return
        q = self.bus.subscribe()
        await conn.send(json.dumps({"type": "ready", "status": self._status()}))
        sender = asyncio.ensure_future(self._send_events(conn, q))
        try:
            async for raw in conn:
                await conn.send(json.dumps(self._handle(raw)))
        except Exception:  # noqa: BLE001 -- a client dropping must not touch the assistant
            pass
        finally:
            sender.cancel()
            self.bus.unsubscribe(q)

    async def _send_events(self, conn, q) -> None:
        while True:
            ev = await q.get()
            await conn.send(json.dumps({"type": "event", **_jsonable(ev)}))

    def _handle(self, raw) -> dict:
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError):
            return {"type": "error", "error": "not JSON"}
        kind = msg.get("type") if isinstance(msg, dict) else None
        if kind == "command":
            text = msg.get("text")
            if not isinstance(text, str) or not text.strip():
                return {"type": "error", "error": "text required"}
            why = self._command(text[:500])
            return {"type": "accepted"} if why is None else {"type": "refused", "why": why}
        if kind == "stop":
            self._stop()
            return {"type": "stopped"}
        return {"type": "error", "error": "unknown message type"}


def _jsonable(ev: Event) -> dict:
    return {"event": ev.type, "turn_id": ev.turn_id, "ts": round(ev.ts, 3),
            "data": json.loads(json.dumps(ev.data, default=str))}


def _json(conn, obj):
    from websockets.datastructures import Headers
    from websockets.http11 import Response

    body = json.dumps(obj).encode()
    return Response(200, "OK", Headers([("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                                        ("Cache-Control", "no-store")]), body)
