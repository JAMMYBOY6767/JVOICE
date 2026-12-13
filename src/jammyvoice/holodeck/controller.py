"""The Holodeck's brain on Jarvis's side: opens and closes it, hands the hands over, and keeps
track of what the page shows. Lives on the assistant's loop; blocking work goes to an executor.

Lines it returns are spoken with ", sir." (or the user's address) added by the tool.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

from jammyvoice.config.schema import HolodeckConfig
from jammyvoice.holodeck import HoloError

log = logging.getLogger(__name__)

Mode = Literal["full", "hybrid"]
_ARTICLES = {"a", "an", "the", "some"}
NOTHING_YET = "I haven't shown anything yet. Say show me, and what you'd like to see"


def clean_query(q: str) -> str:
    words = " ".join(str(q).split()).split(" ")
    while len(words) > 1 and words[0].lower() in _ARTICLES:
        words.pop(0)
    return " ".join(words)[:120]


def spec_rows(text: str) -> list[list[str]]:
    """A web page's summary as up to six short plain-text rows. Nothing that could be markup survives."""
    cleaned = re.sub(r"[<>\x00-\x1f]+", " ", str(text))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(cleaned.split())) if s.strip()][:6]
    return [["Overview" if i == 0 else "Detail", s if len(s) <= 160 else s[:160] + "…"] for i, s in enumerate(sentences)]


class HolodeckController:
    def __init__(self, cfg: HolodeckConfig, root: Path | None, server, window, hands,
                 say_notice: Callable[[str], None], watch_s: float = 2.0, source=None, cache=None,
                 lookup: Callable[[str], Awaitable[tuple[str, str] | None]] | None = None):
        self.cfg, self.root = cfg, root
        self.source, self.cache, self.lookup = source, cache, lookup
        self._query = ""
        self._results: list = []
        self._idx = 0
        self._searched = False
        self._gen = 0  # which show the specs on the way belong to
        self.server, self.window, self.hands = server, window, hands
        self.say_notice = say_notice
        self._watch_s = watch_s
        self._started = False
        self._open = False
        self.mode: Mode = "full"
        self._prev_hands: tuple[bool, str] | None = None
        self._watch: asyncio.Task | None = None
        self.state: dict = {"object": None, "name": "", "parts": [], "selected": None}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._sending = False
        if hands is not None and cfg.calibration:
            hands.holo_box = tuple(cfg.calibration)

    @property
    def is_open(self) -> bool:
        return self._open

    async def _run(self, fn, *a):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *a)

    # ---------- open / close ----------
    async def _open_window(self, mode: Mode) -> None:
        self._loop = asyncio.get_running_loop()
        if not self._started:
            await self.server.start()
            self._started = True
        url = f"http://127.0.0.1:{self.cfg.port}/#{self.server.new_launch_code()}"
        await self._run(self.window.open, url, mode)  # raises HoloError when there's no browser
        self.mode = mode

    async def activate(self, mode: Mode = "full") -> str:
        if self._open:
            if mode != self.mode:
                return await self.set_mode(mode)
            return "The Holodeck is already open"
        await self._open_window(mode)
        self._open = True
        await self._hands_in()
        self._watch = asyncio.ensure_future(self._watch_window())
        log.info("holodeck open", extra={"mode": mode})
        return "Holodeck online"

    async def set_mode(self, mode: Mode) -> str:
        if not self._open:
            return await self.activate(mode)
        if mode == self.mode:
            return "It's already like that"
        self._open = False  # the watcher mustn't take the reopen for a close
        try:
            await self._open_window(mode)
        finally:
            self._open = True
        if self.hands is not None:
            self.hands.skip_pids = set(self.window.pids())
        return "Holodeck in a window" if mode == "hybrid" else "Holodeck full screen"

    async def close(self) -> str:
        if not self._open:
            return "The Holodeck isn't open"
        self._open = False
        if self._watch is not None and self._watch is not asyncio.current_task():
            self._watch.cancel()
        self._watch = None
        await self._run(self.window.close)
        self.server.end_session()
        await self._hands_out()
        self.state = {"object": None, "name": "", "parts": [], "selected": None}
        log.info("holodeck closed")
        return "Holodeck closed"

    async def _watch_window(self) -> None:
        """Closing the window by hand (Alt+F4) is a close."""
        try:
            while self._open:
                await asyncio.sleep(self._watch_s)
                if self._open and not await self._run(self.window.is_open):
                    log.info("holodeck window closed by hand")
                    await self.close()
                    return
        except asyncio.CancelledError:
            pass

    # ---------- hands ----------
    async def _hands_in(self) -> None:
        h = self.hands
        if h is None:
            return
        self._prev_hands = (h.running, getattr(h, "route", "desktop"))
        h.route = "holodeck"
        h.holo_sink = self._hand_frame
        h.skip_pids = set(self.window.pids())
        if not h.running:
            from jammyvoice.tools.gesture import GestureError

            try:
                await self._run(h.start)
            except GestureError as e:
                h.route = self._prev_hands[1]
                self.say_notice(f"Hands are off: {e.message}")

    async def _hands_out(self) -> None:
        h, prev = self.hands, self._prev_hands
        if h is None or prev is None:
            return
        was_running, route = prev
        h.route = route
        h.holo_sink = None
        h.skip_pids = set()
        if h.running and not was_running:
            await self._run(h.stop)
        self._prev_hands = None

    def _hand_frame(self, frame: dict) -> None:
        """From the camera thread: pass the newest frame on, skipping frames while one is still being sent."""
        loop = self._loop
        if loop is None or self._sending or not self._open:
            return
        self._sending = True

        async def send() -> None:
            try:
                await self.server.send({"type": "hands", **frame})
            finally:
                self._sending = False

        try:
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(send()))
        except RuntimeError:  # the loop has closed
            self._sending = False

    async def set_hands(self, target: str) -> str:
        h = self.hands
        if h is None:
            return "Hand control isn't set up"
        h.route = "holodeck" if target == "holodeck" else getattr(h, "desk_route", "desktop")
        return "Hands in the Holodeck" if target == "holodeck" else "Hands on the desktop"

    async def recalibrate(self) -> str:
        """Three seconds of sweeping the hand around: that becomes the space the page maps to."""
        from jammyvoice.tools.gesture import box_from_points

        h = self.hands
        if h is None or not h.running:
            return "Hand control needs to be on to calibrate"
        self.say_notice("Sweep your hand around the space you want to use")
        box = box_from_points(await self._run(h.record, 3.0))
        if box is None:
            return "I didn't see your hand move. Try again and sweep it around"
        box = tuple(round(v, 3) for v in box)
        h.holo_box = box
        self.cfg.calibration = list(box)
        if self.root is not None:
            from jammyvoice.config.edit import ensure_section, set_values

            path = self.root / "config.yaml"
            await self._run(ensure_section, path, "holodeck")
            await self._run(set_values, path, "holodeck", {"calibration": list(box)})
        return "Calibrated"

    # ---------- models ----------
    async def _notice(self, text: str) -> None:
        await self.server.send({"type": "notice", "text": text})

    async def show(self, query: str) -> tuple[str, str]:
        """Find a model (what's already downloaded first), download it if needed and put it on the plinth."""
        if self.source is None or self.cache is None:
            raise HoloError("Models aren't set up yet")
        q = clean_query(query)
        if not q:
            raise HoloError("Tell me what you'd like to see")
        cached = await self._run(self.cache.find, q)
        if cached is not None:
            results, searched = [self._candidate(cached)], False
        else:
            if not self.source.has_key():
                from jammyvoice.holodeck.source import NO_KEY

                raise HoloError(NO_KEY)
            await self._notice(f"Looking for {q}")
            results, searched = await self._run(self.source.search, q), True
        self._query, self._results, self._idx, self._searched = q, results, 0, searched
        return await self._present(results[0])

    @staticmethod
    def _candidate(m):
        from jammyvoice.holodeck.source import Candidate

        return Candidate(m.uid, m.name, m.author, m.license, 0, m.size_mb, "", m.page)

    async def _present(self, c) -> tuple[str, str]:
        m = self.cache.get(c.uid)
        if m is None:
            if not self.source.has_key():
                from jammyvoice.holodeck.source import NO_KEY

                raise HoloError(NO_KEY)
            await self._notice(f"Downloading {c.name}")
            archive = await self._run(self.source.download, c, self.cache.root / "incoming")
            m = await self._run(self.cache.add, c, archive, self._query)
            await self._run(self.cache.prune)
        else:
            await self._run(self.cache.touch, c.uid)
        self._gen += 1
        self.state.update(name=m.name)
        await self.server.send({"type": "scene.show", "id": m.uid, "url": f"/models/{m.uid}/{m.entry}",
                                "meta": {"name": m.name, "author": m.author, "license": m.license, "page": m.page}})
        await self.server.send({"type": "panel.specs", "rows": [], "source": None})
        asyncio.ensure_future(self._specs(self._query, self._gen))
        credit = ", ".join(p for p in (f"Model by {m.author}" if m.author else "", m.license) if p)
        return f"Here's the {m.name}", (credit + "." if credit else "")

    async def _specs(self, query: str, gen: int) -> None:
        if self.lookup is None:
            return
        try:
            got = await self.lookup(query)
        except Exception:  # noqa: BLE001 -- no specs is fine
            log.info("holodeck specs lookup failed")
            return
        if not got or gen != self._gen or not self._open:
            return
        text, source = got
        rows = spec_rows(text)
        if rows:
            await self.server.send({"type": "panel.specs", "rows": rows, "source": str(source)[:80]})

    async def step(self, delta: int) -> str | tuple[str, str]:
        """The next or previous model from the last search."""
        if not self._results:
            return NOTHING_YET
        i = self._idx + delta
        if i >= len(self._results) and not self._searched and self.source is not None and self.source.has_key():
            have = {c.uid for c in self._results}  # the shown model came from the library: look for others now
            more = await self._run(self.source.search, self._query)
            self._results += [c for c in more if c.uid not in have]
            self._searched = True
        if i >= len(self._results):
            return "That's the last one I found"
        if i < 0:
            return "That's the first one I found"
        self._idx = i
        return await self._present(self._results[i])

    async def library(self) -> str:
        names = [m.name for m in (self.cache.entries() if self.cache else [])]
        if not names:
            return "Your library is empty so far"
        shown = names[:5]
        listed = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
        more = f", and {len(names) - 5} more" if len(names) > 5 else ""
        return f"You have {len(names)} model{'s' if len(names) != 1 else ''}: {listed}{more}"

    async def handle(self, x) -> str | tuple[str, str]:
        """The actions beyond open, close and the window mode."""
        if x.action == "hands":
            return await self.set_hands(x.target)
        if x.action == "recalibrate":
            return await self.recalibrate()
        if x.action == "show":
            if not self._open:
                await self.activate("full")  # the Holodeck opens even if the model can't be found
            return await self.show(x.query)
        if x.action in ("next", "previous"):
            return await self.step(1 if x.action == "next" else -1) if self._open else "The Holodeck isn't open"
        if x.action == "library":
            return await self.library()
        if not self._open:
            return "Open the Holodeck first"
        return "That part of the Holodeck isn't built yet"

    # ---------- the page ----------
    def on_page_event(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "ready":  # a fresh page (or a reload): tell it how it's shown
            asyncio.ensure_future(self.server.send({"type": "mode", "mode": self.mode}))
        elif kind == "loaded":
            self.state.update(object=ev["id"], parts=list(ev["parts"]), selected=None)
        elif kind == "selected":
            self.state["selected"] = ev.get("part")
        elif kind == "failed":
            log.warning("holodeck page failed", extra={"why": ev.get("why", "")[:200]})
            self.say_notice(f"The Holodeck couldn't show that: {ev.get('why') or 'see the log'}")
