"""Opens and closes the hand camera view, carries its camera pictures and hand points to the page,
and does the things the page asks for: tab content, and the clap that closes every app (asked twice)."""

import asyncio
import json
import logging
import os
import struct
import time
from collections.abc import Awaitable, Callable

from jammyvoice.holodeck import HoloError

log = logging.getLogger(__name__)

TABS = {"news", "weather", "pc"}  # the clock is the page's own
PAGE_EVENTS = {"ready", "closing", "tab", "exit"}
CONFIRM_S = 6.0
CONFIRM_TEXT = "Clap again to close every app, or make a fist to cancel"
CACHE_S = {"news": 300.0, "weather": 300.0, "pc": 0.0}


def clean_event(msg) -> dict | None:
    """What the page may say: it can ask for a tab's content, say it's ready, or end the view. Nothing else."""
    if not isinstance(msg, dict) or msg.get("type") not in PAGE_EVENTS:
        return None
    if msg["type"] == "tab":
        return {"type": "tab", "id": msg["id"]} if msg.get("id") in TABS else None
    return {"type": msg["type"]}


def pack(frame: dict, jpeg: bytes | None) -> bytes:
    """One binary message: 4 bytes of header length, the header (JSON: hands, events, mirror), the JPEG."""
    head = json.dumps(frame, separators=(",", ":")).encode()
    return struct.pack(">I", len(head)) + head + (jpeg or b"")


class HudController:
    def __init__(self, cfg, server, window, hands, say_notice: Callable[[str], None], registry=None,
                 closer: Callable[..., list[str]] | None = None, watch_s: float = 2.0,
                 rival: Callable[[], Awaitable[object]] | None = None, now: Callable[[], float] = time.monotonic):
        self.cfg, self.server, self.window, self.hands = cfg, server, window, hands
        self.say_notice, self.registry = say_notice, registry
        self._closer = closer
        self._watch_s = watch_s
        self.rival = rival  # closes whatever else wants the hands (the Holodeck)
        self._now = now
        self._open = False
        self._started = False
        self._prev: tuple[bool, str] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._watch: asyncio.Task | None = None
        self._sending = False
        self._latest: tuple[dict, bytes | None] | None = None
        self._events: list[dict] = []
        self._pending_until: float | None = None  # the first clap, waiting for the second
        self._cache: dict[str, tuple[float, dict]] = {}

    @property
    def is_open(self) -> bool:
        return self._open

    async def _run(self, fn, *a):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *a)

    # ---------- open / close ----------
    async def open(self) -> str:
        if self._open:
            return "The hand camera is already open"
        if self.rival is not None:
            await self.rival()
        self._loop = asyncio.get_running_loop()
        if not self._started:
            await self.server.start()
            self._started = True
        url = f"http://127.0.0.1:{self.cfg.port}/#{self.server.new_launch_code()}"
        await self._run(self.window.open, url, "full")  # raises HoloError when there's no browser
        try:
            await self._hands_in()
        except HoloError:
            await self._run(self.window.close)
            self.server.end_session()
            raise
        self._open = True
        self._watch = asyncio.ensure_future(self._watch_window())
        log.info("hand camera open")
        return "Hand camera on"

    async def close(self) -> str:
        if not self._open:
            return "The hand camera isn't open"
        self._open = False
        if self._watch is not None and self._watch is not asyncio.current_task():
            self._watch.cancel()
        self._watch = None
        await self._run(self.window.close)
        self.server.end_session()
        await self._hands_out()
        self._pending_until = None
        self._events.clear()
        self._latest = None
        log.info("hand camera closed")
        return "Hand camera off"

    async def _watch_window(self) -> None:
        try:
            while self._open:
                await asyncio.sleep(self._watch_s)
                if self._open and not await self._run(self.window.is_open):
                    await self.close()
                    return
        except asyncio.CancelledError:
            pass

    async def _hands_in(self) -> None:
        h = self.hands
        if h is None:
            raise HoloError("Hand control isn't set up")
        self._prev = (h.running, getattr(h, "route", "pointer"))
        h.route, h.hud_sink = "hud", self._hud_frame
        h.skip_pids = set(self.window.pids())
        if not h.running:
            from jammyvoice.tools.gesture import GestureError

            h.capture = (1280, 720)  # a sharp picture to look at; tracking works on a downsized copy
            try:
                await self._run(h.start)
            except GestureError as e:
                await self._hands_out()
                raise HoloError(e.message) from None

    async def _hands_out(self) -> None:
        h, prev = self.hands, self._prev
        if h is None or prev is None:
            return
        was_running, route = prev
        h.route, h.hud_sink, h.skip_pids, h.capture = route, None, set(), (640, 480)
        if h.running and not was_running:
            await self._run(h.stop)
        self._prev = None

    # ---------- camera thread -> page ----------
    def _hud_frame(self, frame: dict, jpeg: bytes | None) -> None:
        """From the camera thread. Events are never dropped; pictures are, while the last is still being sent."""
        loop = self._loop
        if loop is None or not self._open:
            return
        self._events.extend(frame.get("events") or [])
        self._latest = (frame, jpeg)
        if self._sending:
            return
        self._sending = True
        try:
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._flush()))
        except RuntimeError:  # the loop has closed
            self._sending = False

    async def _flush(self) -> None:
        try:
            latest, events = self._latest, self._events
            self._latest, self._events = None, []
            if latest is None:
                return
            frame, jpeg = latest
            send = []
            for ev in events:
                if ev["type"] == "clap":
                    await self._clap()
                elif ev["type"] == "fist" and self._pending_until is not None:
                    await self._cancel()
                    send.append(ev)
                else:
                    send.append(ev)
            await self.server.send_bytes(pack({**frame, "events": send}, jpeg))
        except Exception:  # noqa: BLE001 -- a hiccup mustn't stop the view
            log.exception("hand camera frame failed")
        finally:
            self._sending = False

    # ---------- the clap ----------
    async def _clap(self) -> None:
        now = self._now()
        if self._pending_until is not None and now <= self._pending_until:
            self._pending_until = None
            await self.server.send({"type": "hud.confirm", "text": ""})
            await self.close_everything()
            return
        self._pending_until = now + CONFIRM_S
        await self.server.send({"type": "hud.confirm", "text": CONFIRM_TEXT})
        self.say_notice(CONFIRM_TEXT)

    async def _cancel(self) -> None:
        self._pending_until = None
        await self.server.send({"type": "hud.confirm", "text": ""})

    async def close_everything(self) -> str:
        """Politely closes every open app except Jarvis, this view and the keep list. Returns what was said."""
        from jammyvoice.hud.apps import close_all

        keep_pids = set(self.window.pids()) | {os.getpid()}
        names = await self._run(lambda: (self._closer or close_all)(set(self.cfg.keep), keep_pids))
        if not names:
            line = "There was nothing to close"
        else:
            line = f"Closing {len(names)} app{'s' if len(names) != 1 else ''}: {', '.join(names[:6])}" + \
                   (" and more" if len(names) > 6 else "")
        await self.server.send({"type": "hud.notice", "text": line})
        self.say_notice(line)
        return line

    # ---------- the page ----------
    def on_page_event(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "tab":
            asyncio.ensure_future(self._send_tab(ev["id"]))
        elif kind == "exit":
            asyncio.ensure_future(self.close())

    async def _send_tab(self, tab: str) -> None:
        got = self._cache.get(tab)
        if got is None or self._now() - got[0] >= CACHE_S[tab]:
            try:
                data = await self._tab(tab)
            except Exception:  # noqa: BLE001
                log.exception("hand camera tab failed", extra={"tab": tab})
                data = {"rows": [], "error": "I couldn't get that"}
            if not data.get("error"):
                self._cache[tab] = (self._now(), data)
        else:
            data = got[1]
        await self.server.send({"type": "hud.data", "id": tab, **data})

    async def _tab(self, tab: str) -> dict:
        from jammyvoice.tools import args as A

        names = {"news": ("news", A.News, "Headlines"), "weather": ("weather", A.Weather, "Weather"),
                 "pc": ("system_info", A.SystemInfo, "This PC")}
        tool_name, cls, title = names[tab]
        tool = self.registry.get(tool_name) if self.registry is not None else None
        if tool is None:
            return {"title": title, "rows": [], "error": "That isn't available"}
        res = await tool.run(cls())
        if not res.ok:
            return {"title": title, "rows": [], "error": (res.say or "I couldn't get that").split(",")[0][:120]}
        return {"title": title, "rows": ROWS[tab](res.data)}


def _news(d: dict) -> list:
    return [[str(h.get("source") or "")[:30], str(h.get("title") or "")[:140]] for h in (d.get("headlines") or [])[:6]]


def _weather(d: dict) -> list:
    rows = []
    if "now" in d:
        rows.append(["Now", f"{d['now']}° {d.get('sky_now', '')}".strip()])
    if "feels_like" in d and d.get("feels_like") != d.get("now"):
        rows.append(["Feels like", f"{d['feels_like']}°"])
    rows.append(["Today", f"{d.get('low')}° to {d.get('high')}°, {d.get('sky', '')}"])
    if d.get("rain_chance") is not None:
        rows.append(["Rain", f"{d['rain_chance']}% chance"])
    rows.append(["Place", str(d.get("place", ""))[:60]])
    return rows


def _pc(d: dict) -> list:
    rows = []
    if "cpu_percent" in d:
        rows.append(["CPU", f"{round(d['cpu_percent'])}%", round(d["cpu_percent"])])
    if "ram_percent" in d:
        rows.append(["Memory", f"{round(d['ram_percent'])}% of {d.get('ram_total_gb', '?')} GB", round(d["ram_percent"])])
    if "disk_percent" in d:
        rows.append(["Disk", f"{round(d['disk_percent'])}% used, {d.get('disk_free_gb', '?')} GB free", round(d["disk_percent"])])
    if "battery_percent" in d:
        state = "charging" if d.get("plugged_in") else "on battery"
        rows.append(["Battery", f"{d['battery_percent']}%, {state}", d["battery_percent"]])
    elif d.get("battery"):
        rows.append(["Battery", "no reading"])
    return rows


ROWS = {"news": _news, "weather": _weather, "pc": _pc}
