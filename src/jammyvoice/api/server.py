"""The local API, for JammyHub and your own scripts. 127.0.0.1 only, token on every request.

  GET /status              what I'm doing:  {"state", "game", "tutorial"}
  GET /history?n=20        the last events (what was heard, said and done)
  WS  /events              first message {"type": "hello", "token": "..."}; then every event as
                           JSON, and you may send {"type": "command", "text": "..."} (runs like a
                           typed request: same router, same gate, CONFIRM still needs your voice
                           or a click) or {"type": "stop"} (the kill switch).
                           Jarvis's own window may also send answer {yes}, overview, history {n},
                           weather and open_settings. Its hello carries client: "hub", and may ask
                           for levels: true (levels {mic, out} ~20 times a second while listening
                           or speaking), music: true and weather: true (cards, as they change).

Jammy Mobile (a paired phone) reaches this through Tailscale Serve, which forwards
https://<laptop>.<tailnet>.ts.net to 127.0.0.1: the server still listens on 127.0.0.1 only. A phone
connects to /events and sends {"type": "pair", "code", "name"} once (the 6-digit code Jarvis shows
on the PC) to get its own token, then {"type": "hello", "phone_token": "..."} each time. A phone may
send command, stop, answer (yes/no to a confirm its own turn asked), audio_start + binary PCM
frames + audio_end (push-to-talk), and action_result. Its turns' speech comes back as "audio"
headers each followed by binary 16-bit PCM frames. See api/phones.py.

HTTP needs "Authorization: Bearer <JAMMYVOICE_API_TOKEN>" (from .env). Web pages can't use it:
a browser can't add that header without a preflight this server never answers, WebSockets
with an Origin header (every browser sends one) are refused, except the one tailnet address the
phone's WebSocket names itself by, and the Host header must be this machine (or that address), so
a rebound DNS name gets nowhere.
"""

import asyncio
import hmac
import json
import logging
import re
from collections import deque
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import numpy as np

from jammyvoice.api.phones import PhoneLink, Phones
from jammyvoice.core.events import Event, EventBus

log = logging.getLogger(__name__)
_KEEP = 200
_SHOWN = {"state", "transcript", "say", "show", "action", "turn_done", "tutorial", "confirm", "confirm_done",
          "error", "mcp", "permission", "setting", "mic_lost", "mic_restored"}
PHONE_RATE = 16000
_LIVE = {"listening", "followup", "speaking"}
PHONE_MAX_S = 35  # one push-to-talk recording, at most


MUSIC_APPS = ("spotify", "amazon", "youtube")  # what a phone may say it plays music with

class PhoneHooks:
    """What a phone may do. The orchestrator provides these (loop thread)."""

    def __init__(self, command, audio, answer, gone, owns=lambda turn_id, link: False):
        self.command, self.audio, self.answer, self.gone = command, audio, answer, gone
        self.owns = owns


class LocalApi:
    def __init__(self, bus: EventBus, token: str, *, status: Callable[[], dict], command: Callable[[str], str | None],
                 stop: Callable[[], None], host: str = "127.0.0.1", port: int = 8765, remote_host: str = "",
                 phones: Phones | None = None, phone_hooks: PhoneHooks | None = None,
                 answer: Callable[[bool], None] | None = None, overview: Callable[[], dict] | None = None,
                 levels: Callable[[], tuple[float, float]] | None = None,
                 open_settings: Callable[[], None] | None = None, desktop=None):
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
        self._origins: list[str | None] = [None]
        self.remote_host = remote_host.strip().lower()
        if self.remote_host:  # Tailscale Serve's name for this PC: Host as the phone sends it
            self._hosts |= {self.remote_host, f"{self.remote_host}:443"}
            self._origins.append(f"https://{self.remote_host}")
        self.phones, self._hooks = phones, phone_hooks
        self.links: set[PhoneLink] = set()
        self._answer, self._overview, self._levels = answer, overview, levels
        self._open_settings = open_settings
        self.hubs = 0  # desktop apps connected now
        self._desk = desktop  # settings(), change_setting(), set_permission(), test_speaker_now(), media_key()
        self._music_kick = asyncio.Event()
        self._weather_kick = asyncio.Event()

    # ---------- life ----------
    async def start(self) -> None:
        from websockets.asyncio.server import serve

        self._q = self.bus.subscribe()
        self._tasks.append(asyncio.ensure_future(self._record()))
        self._server = await serve(self._ws, self.host, self.port, process_request=self._http, origins=self._origins,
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
        hosts = request.headers.get_all("Host")
        if len(hosts) != 1 or hosts[0] not in self._hosts:  # two Host headers is a trick, not a request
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
        kind = hello.get("type") if isinstance(hello, dict) else None
        if kind == "pair" and self.phones is not None:
            token = self.phones.redeem(hello.get("code"), hello.get("name"))
            if token is None:
                log.warning("local api: wrong or expired pairing code")
                await conn.send(json.dumps({"type": "pair_failed", "why": "That code is wrong or has expired. "
                                            "Ask Jarvis on the PC to pair a phone for a new one."}))
                await conn.close(4003, "bad code")
            else:
                await conn.send(json.dumps({"type": "paired", "token": token}))
                await conn.close(1000, "paired")
            return
        if kind == "hello" and self.phones is not None and self._hooks is not None and "phone_token" in hello:
            name = self.phones.check(hello.get("phone_token"))
            if name is None:
                log.warning("local api: unknown phone")
                await conn.close(4003, "not paired")
                return
            app = re.sub(r"[^0-9A-Za-z.\-]", "", str(hello.get("app") or ""))[:16] or "before 1.1.2"
            await self._phone(conn, name, app, hello.get("music"))
            return
        if not (kind == "hello" and self._token_ok(hello.get("token"))):
            log.warning("local api: bad token")
            await conn.close(4003, "bad token")
            return
        q = self.bus.subscribe()
        await conn.send(json.dumps({"type": "ready", "status": self._status()}))
        sender = asyncio.ensure_future(self._send_events(conn, q))
        meter = asyncio.ensure_future(self._send_levels(conn)) if hello.get("levels") is True and \
            self._levels is not None else None
        hub = hello.get("client") == "hub"
        music = asyncio.ensure_future(self._send_music(conn)) if hub and hello.get("music") is True and \
            self._desk is not None and hasattr(self._desk, "now_playing_card") else None
        weather = asyncio.ensure_future(self._send_weather(conn)) if hub and hello.get("weather") is True and \
            self._desk is not None and hasattr(self._desk, "weather_card") else None
        if hub:
            self._hub_count(+1)
        try:
            async for raw in conn:
                await conn.send(json.dumps(self._handle(raw)))
        except Exception:  # noqa: BLE001 -- a client dropping must not touch the assistant
            pass
        finally:
            sender.cancel()
            if meter is not None:
                meter.cancel()
            if music is not None:
                music.cancel()
            if weather is not None:
                weather.cancel()
            self.bus.unsubscribe(q)
            if hub:
                self._hub_count(-1)

    def _hub_count(self, d: int) -> None:
        self.hubs = max(0, self.hubs + d)
        log.info("desktop app connected" if d > 0 else "desktop app disconnected", extra={"apps": self.hubs})

    async def _send_weather(self, conn) -> None:
        """The window's weather: now, every 15 minutes, and at once when the home town changes. A failed
        look-up is tried again in a minute, and what was last known stays up meanwhile."""
        while True:
            self._weather_kick.clear()
            try:
                card = await self._desk.weather_card()
            except Exception:  # noqa: BLE001
                log.warning("weather card failed", exc_info=True)
                card = {"error": "I couldn't get the weather"}
            await conn.send(json.dumps({"type": "weather", **card}))
            try:
                await asyncio.wait_for(self._weather_kick.wait(), 60 if card.get("error") else 900)
            except TimeoutError:
                pass

    async def _send_music(self, conn) -> None:
        """The now-playing card: every 4 s while something plays, 10 s otherwise, and soon after
        a button on the card is pressed."""
        last = None
        while True:
            try:
                card = await self._desk.now_playing_card()
            except Exception:  # noqa: BLE001
                card = {}
            if card != last or card.get("playing"):
                await conn.send(json.dumps({"type": "now_playing", **card}))
                last = card
            self._music_kick.clear()
            try:
                await asyncio.wait_for(self._music_kick.wait(), 4 if card.get("playing") else 10)
                await asyncio.sleep(0.7)  # let Spotify catch up with the key
            except TimeoutError:
                pass

    async def _send_levels(self, conn) -> None:
        """The orb's meter: mic while listening, voice while speaking. Quiet otherwise."""
        while True:
            await asyncio.sleep(0.05)
            if self._status().get("state") not in _LIVE:
                continue
            try:
                mic, out = self._levels()
            except Exception:  # noqa: BLE001
                continue
            await conn.send(json.dumps({"type": "levels", "mic": round(float(mic), 4),
                                        "out": round(float(out), 4)}))

    # ---------- a paired phone ----------
    async def _phone(self, conn, name: str, app: str = "", music=None) -> None:
        link = PhoneLink(name, conn.send)
        link.conn = conn
        link.music = music if music in MUSIC_APPS else ""
        self.links.add(link)
        q = self.bus.subscribe()
        log.info("phone connected", extra={"phone": name, "app": app})
        await link.send({"type": "ready", "status": self._status(), "phone": name})
        sender = asyncio.ensure_future(self._send_events(conn, q, link))
        rec: list[bytes] | None = None
        size = 0
        try:
            async for raw in conn:
                if isinstance(raw, bytes):
                    if rec is not None:
                        size += len(raw)
                        if size > PHONE_RATE * 2 * PHONE_MAX_S:
                            rec = None
                            await link.send({"type": "error", "error": "That recording was too long."})
                        else:
                            rec.append(raw)
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    await link.send({"type": "error", "error": "not JSON"})
                    continue
                kind = msg.get("type") if isinstance(msg, dict) else None
                if kind == "audio_start":
                    if msg.get("rate", PHONE_RATE) != PHONE_RATE:
                        await link.send({"type": "error", "error": f"Audio must be {PHONE_RATE} Hz mono 16-bit."})
                    else:
                        rec, size = [], 0
                elif kind == "audio_cancel":
                    rec = None
                elif kind == "audio_end":
                    if rec is None:
                        continue
                    data = b"".join(rec)
                    rec = None
                    pcm = np.frombuffer(data[: len(data) // 2 * 2], dtype="<i2").astype(np.int16)
                    why = self._hooks.audio(pcm, link)
                    await link.send({"type": "accepted"} if why is None else {"type": "refused", "why": why})
                elif kind == "command":
                    text = msg.get("text")
                    if not isinstance(text, str) or not text.strip():
                        await link.send({"type": "error", "error": "text required"})
                    else:
                        why = self._hooks.command(text[:500], link)
                        await link.send({"type": "accepted"} if why is None else {"type": "refused", "why": why})
                elif kind == "answer":
                    why = self._hooks.answer(bool(msg.get("yes")), link)
                    await link.send({"type": "accepted"} if why is None else {"type": "refused", "why": why})
                elif kind == "stop":
                    self._stop()
                    await link.send({"type": "stopped"})
                elif kind == "action_result":
                    link.resolve(msg.get("id"), {"ok": bool(msg.get("ok")),
                                                 "detail": str(msg.get("detail") or "")[:300],
                                                 "playing": msg.get("playing") is True,
                                                 # why it only opened the song: "off" (set to open the
                                                 # search) or "unsupported" (YouTube Music); None from
                                                 # an app too old to say
                                                 "autoplay": msg.get("autoplay")
                                                 if msg.get("autoplay") in ("off", "unsupported") else None})
                elif kind == "prefs":  # the phone's Settings changed
                    if msg.get("music") in MUSIC_APPS:
                        link.music = msg["music"]
                elif kind == "ping":
                    await link.send({"type": "pong", "status": self._status()})
                else:
                    await link.send({"type": "error", "error": "unknown message type"})
        except Exception:  # noqa: BLE001 -- a phone dropping must not touch the assistant
            pass
        finally:
            sender.cancel()
            self.bus.unsubscribe(q)
            link.close()
            self.links.discard(link)
            self._hooks.gone(link)
            log.info("phone disconnected", extra={"phone": name})

    async def drop_phones(self) -> None:
        """After "forget my phones": close every phone connection now."""
        for link in list(self.links):
            link.close()
            try:
                await link.conn.close(4003, "unpaired")
            except Exception:  # noqa: BLE001
                pass

    async def _send_events(self, conn, q, link: PhoneLink | None = None) -> None:
        while True:
            ev = await q.get()
            msg = json.dumps({"type": "event", **_jsonable(ev)})
            if link is not None:  # through the link's lock: never between an audio header and its frames
                obj = json.loads(msg)
                if ev.type == "confirm":  # only the phone whose turn asked may answer it
                    obj["data"]["mine"] = bool(self._hooks.owns(ev.turn_id, link))
                await link.send(obj)
            else:
                await conn.send(msg)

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
        if kind == "answer" and self._answer is not None:
            self._answer(msg.get("yes") is True)
            return {"type": "accepted"}
        if kind == "overview" and self._overview is not None:
            try:
                data = self._overview()
            except Exception:  # noqa: BLE001
                log.exception("overview failed")
                return {"type": "error", "error": "overview failed"}
            data["phones"] = sorted(link.name for link in self.links)
            return {"type": "overview", **json.loads(json.dumps(data, default=str))}
        if kind == "history":
            try:
                n = max(1, min(_KEEP, int(msg.get("n", 50))))
            except (TypeError, ValueError):
                n = 50
            return {"type": "history", "items": list(self.history)[-n:]}
        if self._desk is not None and kind == "settings":
            return {"type": "settings", **json.loads(json.dumps(self._desk.settings(), default=str))}
        if self._desk is not None and kind == "set_setting":
            key = msg.get("key")
            if not isinstance(key, str):
                return {"type": "refused", "why": "which setting?", "for": kind}
            why = self._desk.change_setting(key, msg.get("value"))
            if why is None and key == "home":
                self._weather_kick.set()
            return {"type": "accepted"} if why is None else {"type": "refused", "why": why, "for": kind}
        if self._desk is not None and kind == "set_permission":
            tool, klass = msg.get("tool"), msg.get("class")
            if not isinstance(tool, str) or not isinstance(klass, str):
                return {"type": "refused", "why": "which tool, and which level?", "for": kind}
            why = self._desk.set_permission(tool, klass)
            return {"type": "accepted"} if why is None else {"type": "refused", "why": why, "for": kind}
        if self._desk is not None and kind == "media":
            action = msg.get("action")
            why = self._desk.media_key(action) if isinstance(action, str) else "which button?"
            if why is None:
                self._music_kick.set()
                return {"type": "accepted"}
            return {"type": "refused", "why": why, "for": kind}
        if self._desk is not None and kind == "weather":
            self._weather_kick.set()
            return {"type": "accepted"}
        if self._desk is not None and kind == "test_speaker":
            self._desk.test_speaker_now()
            return {"type": "accepted"}
        if kind == "open_settings" and self._open_settings is not None:
            self._open_settings()
            return {"type": "accepted"}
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
