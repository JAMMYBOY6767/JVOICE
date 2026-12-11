"""The Holodeck's brain on Jarvis's side: opens and closes it, hands the hands over, and keeps
track of what the page shows. Lives on the assistant's loop; blocking work goes to an executor.

Lines it returns are spoken with ", sir." (or the user's address) added by the tool.
"""

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from jammyvoice.config.schema import HolodeckConfig
from jammyvoice.holodeck import HoloError

log = logging.getLogger(__name__)

Mode = Literal["full", "hybrid"]


class HolodeckController:
    def __init__(self, cfg: HolodeckConfig, root: Path | None, server, window, hands,
                 say_notice: Callable[[str], None], watch_s: float = 2.0):
        self.cfg, self.root = cfg, root
        self.server, self.window, self.hands = server, window, hands
        self.say_notice = say_notice
        self._watch_s = watch_s
        self._started = False
        self._open = False
        self.mode: Mode = "full"
        self._prev_hands: tuple[bool, str] | None = None
        self._watch: asyncio.Task | None = None
        self.state: dict = {"object": None, "name": "", "parts": [], "selected": None}

    @property
    def is_open(self) -> bool:
        return self._open

    async def _run(self, fn, *a):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *a)

    # ---------- open / close ----------
    async def _open_window(self, mode: Mode) -> None:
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
        h.skip_pids = set()
        if h.running and not was_running:
            await self._run(h.stop)
        self._prev_hands = None

    # ---------- the page ----------
    def on_page_event(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "loaded":
            self.state.update(object=ev["id"], parts=list(ev["parts"]), selected=None)
        elif kind == "selected":
            self.state["selected"] = ev.get("part")
        elif kind == "failed":
            log.warning("holodeck page failed", extra={"why": ev.get("why", "")[:200]})
            self.say_notice(f"The Holodeck couldn't show that: {ev.get('why') or 'see the log'}")
