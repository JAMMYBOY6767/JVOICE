"""Press things on the screen by voice: "click the search button", "scroll down", "show numbers", "click 7".

The numbers (how they're laid out, how long they last, and refusing an old or unclear one instead of guessing) and
the rule of asking first only when it matters are adapted from Opensky (app/controls/numbers.js, map.js),
Copyright (c) 2026 Saad Kamal and Opensky contributors, MIT License: see licenses/opensky.txt.

What's on the screen is other people's text: names from it are only compared with what you said, and read back to
you before something risky. They never go to the model."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from difflib import SequenceMatcher

from jammyvoice.tools import args as A
from jammyvoice.tools.registry import Registry, Tool, ToolResult

log = logging.getLogger(__name__)
LIMIT, LIFETIME_S, HALF = 48, 30.0, 14
NOTCHES = {"bit": 2, "page": 6, "lot": 20, "end": 200}

# never pressed: money is yours to spend. A tab, a search result or a long link with these in it ("Best laptops to
# buy") only goes somewhere, so that's asked about instead.
PRICE = re.compile(r"\s*(?:from |only |just )?(?:[£$€¥]\s?\d[\d,.]*|\d[\d,.]*\s?(?:[£$€¥]|gbp|usd|eur))\s*", re.I)
PAY = re.compile(r"\b(?:pay|pay ?pal|payment|buy|purchase|donate|(?:place|complete|confirm|submit)(?: your| my| the)? order|order now|"
                 r"top ?up|withdraw|deposit|sell|trade|transfer|bet|send money)\b", re.I)
# asked about every time, whoever asked
ASK = re.compile(r"\b(?:send|post|publish|share|tweet|submit|delete|remove|erase|discard|uninstall|install|format|empty|clear|reset|"
                 r"run|agree|accept|allow|authori[sz]e|grant|confirm|approve|sign out|log ?out|unsubscribe|move|rename|replace|overwrite|"
                 r"don.?t save|restart|shut ?down|end task|call|yes|ok|okay|turn off|disable|subscribe|check ?out|book|rent|bid|renew|upgrade|order|free trial|start trial|continue to payment)\b", re.I)
# Windows' own guards: what's in these is only ever changed by hand
GUARDS_EXE = {"consent.exe", "credentialuibroker.exe", "sechealthui.exe"}
GUARDS_TITLE = {"windows security", "user account control"}
_ROLE_SAID = {"button": "button", "link": "link", "tab": "tab", "box": "box", "field": "box", "checkbox": "checkbox",
              "menu": "menu", "icon": None, "option": None}


def spends(c) -> bool:
    return bool(PRICE.fullmatch(c.name)) or bool(PAY.search(c.name)) and (
        c.role in ("button", "menu") or c.role == "link" and len(c.name.split()) <= 4)


def plain(s: str) -> str:
    return " ".join(re.sub(r"[^\w' ]+", " ", s.lower().replace("&", " and ").replace("’", "'")).split())


def find(controls: list, said: str) -> list:
    """The controls these words could mean: the closest kind of match only."""
    q, role = plain(said), None
    q = q.removeprefix("the ")
    head, _, last = q.rpartition(" ")
    if head and last in _ROLE_SAID and not any(plain(c.name) == q for c in controls):
        q, role = head, _ROLE_SAID[last]
    if not q:
        return []
    named = [(c, n) for c in controls if (n := plain(c.name)) and (role is None or c.role == role
                                                                  or role == "button" and c.role in ("menu", "tab", "link"))]
    word = re.compile(rf"\b{re.escape(q)}\b")
    for test in (lambda n: n == q, lambda n: n.startswith(q + " "), lambda n: word.search(n),
                 lambda n: len(q) >= 5 and SequenceMatcher(None, q, n).ratio() >= 0.85):
        hits = [c for c, n in named if test(n)]
        if hits:
            return only(hits)
    return []


def only(hits: list) -> list:
    """An entry in a list can hold a button with the same name; a button can hold a link. Those are one thing."""
    if len(hits) > 1 and any(c.role != "item" for c in hits):
        hits = [c for c in hits if c.role != "item"]
    out = []
    for c in hits:
        x, y = c.center
        if not any(o.x <= x < o.x + o.w and o.y <= y < o.y + o.h for o in out):
            out.append(c)
    return out


def layout(controls: list, bounds: tuple[int, int, int, int]) -> list[tuple[int, int, object]]:
    """(x, y, control): each number beside its control where there's room, else on its corner."""
    left, top, right, bottom = bounds
    items = sorted(controls, key=lambda c: (c.y, c.x))
    points: list[tuple[int, int, object]] = []

    def inside(x, y):
        return left + HALF + 2 <= x <= right - HALF - 2 and top + HALF + 2 <= y <= bottom - HALF - 2

    def crowded(x, y):
        return any(abs(px - x) < 33 and abs(py - y) < 32 for px, py, _ in points)

    def free(x, y):
        return inside(x, y) and not crowded(x, y) and not any(
            x + HALF > c.x and x - HALF < c.x + c.w and y + HALF > c.y and y - HALF < c.y + c.h for c in items)

    for c in items:
        cx, cy = c.center
        spot = next((p for p in ((c.x - HALF - 5, cy), (c.x + c.w + HALF + 5, cy), (cx, c.y + c.h + HALF + 3),
                                 (cx, c.y - HALF - 3)) if free(*p)), None)
        if spot is None:
            spot = (max(left + HALF + 2, min(right - HALF - 2, c.x)), max(top + HALF + 2, min(bottom - HALF - 2, c.y)))
            if crowded(*spot):
                continue
        points.append((*spot, c))
        if len(points) == LIMIT:
            break
    return points


# the numbers on the screen: set by __main__. Called with [(number, x, y)], [] hides them. Any thread.
_show: Callable[[list], None] = lambda points: None
_step_aside: Callable[[], None] | None = None  # Jarvis's own window is in front: shrink it to the orb


def set_overlay(show: Callable[[list], None], step_aside: Callable[[], None] | None = None) -> None:
    global _show, _step_aside
    _show, _step_aside = show, step_aside


class Screen:
    def __init__(self, a: str, confirm: Callable[[str], Awaitable[bool]], ui=None, now: Callable[[], float] = time.monotonic):
        if ui is None:
            from jammyvoice.tools.platform import controls as ui
        self.a, self.confirm, self.ui, self.now = a, confirm, ui, now
        self._view = None
        self._targets: list = []
        self._seen: set[int] = set()
        self._until = 0.0
        self._timer: asyncio.TimerHandle | None = None

    async def _run(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *args)

    def hide(self) -> bool:
        had, self._targets = bool(self._targets), []
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if had:
            _show([])
        return had

    async def _look(self):
        view = await self._run(self.ui.read)
        if view is None and _step_aside is not None:
            _step_aside()
            await asyncio.sleep(0.5)
            if await self._run(self.ui.bring_up_next):
                view = await self._run(self.ui.read)
        return view

    def waiting(self) -> bool:
        """Numbers are on the screen: "two" alone means one of them."""
        return bool(self._targets) and self.now() < self._until

    async def _again(self, view):
        """Browsers and apps built like them only list a page's buttons once something has asked: ask twice."""
        await asyncio.sleep(0.9)
        return await self._run(self.ui.read) or view

    def _number(self, view, controls: list) -> int:
        self.hide()
        spots = layout(controls, view.rect)
        if not spots:
            return 0
        self._view, self._targets, self._until = view, [c for *_, c in spots], self.now() + LIFETIME_S
        _show([(i, x, y) for i, (x, y, _) in enumerate(spots, 1)])
        self._timer = asyncio.get_running_loop().call_later(LIFETIME_S, self.hide)
        return len(spots)

    def _no(self, error: str, say: str) -> ToolResult:
        return ToolResult(False, {"error": error}, say)

    async def run(self, x: A.ScreenControl) -> ToolResult:
        a = self.a
        try:
            if x.action == "hide_numbers":
                self.hide()
                return ToolResult(True, {}, f"Numbers hidden, {a}.")
            if x.action == "scroll":
                self.hide()
                n = NOTCHES[x.amount] * (1 if x.direction == "up" else -1)
                how = await self._run(self.ui.scroll, n)
                if how == "none" and await self._look() is not None:
                    how = await self._run(self.ui.scroll, n)
                if how == "none":
                    return self._no("no window", f"There's no window to scroll, {a}.")
                if how == "still":
                    return self._no("it didn't move", f"It didn't move, {a}.")
                if how == "end":
                    return ToolResult(True, {"already": "there"},
                                      f"That's already the {'top' if x.direction == 'up' else 'bottom'}, {a}.")
                return ToolResult(True, {"scroll": how}, f"Scrolled, {a}." if how == "moved" else
                                  f"I turned the wheel, {a}. That app doesn't say whether it moved.")
            if x.action == "show_numbers":
                self.hide()
                view = await self._look()
                if view is None:
                    return self._no("no window", f"There's no window in front, {a}.")
                if view.hwnd not in self._seen:
                    self._seen.add(view.hwnd)
                    view = await self._again(view)
                n = self._number(view, await self._run(self.ui.reachable, view, only(view.controls), LIMIT * 2))
                if not n:
                    return self._no("nothing to press", f"This app doesn't tell Windows what can be clicked, {a}.")
                return ToolResult(True, {"count": n}, f'Say "click" and a number, {a}.')
            return await self._click(x)
        except TimeoutError:
            return self._no("no answer", f"That app isn't answering, {a}.")
        except Exception as e:  # noqa: BLE001 -- UI Automation raises COM errors when a window closes under it
            if hasattr(e, "message"):
                return self._no(e.message, f"I didn't click it, {a}: {e.message}. Try again.")
            log.warning("screen control failed", exc_info=True)
            return self._no(type(e).__name__, f"That window wouldn't let me, {a}.")

    async def _click(self, x: A.ScreenControl) -> ToolResult:
        a = self.a
        if x.number is not None:
            fresh = self.now() < self._until
            c = self._targets[x.number - 1] if fresh and 1 <= x.number <= len(self._targets) else None
            view = self._view
            self.hide()
            if c is None:
                return self._no("no such number", f'There\'s no number {x.number} on screen, {a}. Say "show numbers" first.')
            await asyncio.sleep(0.12)  # the numbers must be off the screen before checking what's under them
        elif x.name:
            self.hide()
            view = await self._look()
            if view is None:
                return self._no("no window", f"There's no window in front, {a}.")
            hits = await self._run(self.ui.reachable, view, find(view.controls, x.name), LIMIT)
            sure = any(plain(c.name) in plain(x.name) for c in hits if c.name)
            if not hits or not sure and view.hwnd not in self._seen:  # maybe the page's own one isn't listed yet
                view = await self._again(view)
                hits = await self._run(self.ui.reachable, view, find(view.controls, x.name), LIMIT)
            if not hits:
                return self._no("not found", f'I can\'t see "{x.name}" there, {a}. "Show numbers" shows what I can click.')
            self._seen.add(view.hwnd)
            if len(hits) > 1:
                n = self._number(view, hits)
                return ToolResult(False, {"error": f"{n} match; they are numbered on screen, the user must pick"},
                                  f"There are {n} of those, {a}. Which number?")
            c = hits[0]
        else:
            return self._no("nothing named", f"Click what, {a}?")
        if view.exe.lower() in GUARDS_EXE or view.title.strip().lower() in GUARDS_TITLE:
            return self._no("a security window", f"That's a Windows security window, {a}. You'll have to do that one yourself.")
        label = c.name[:60] or "that, which has no name"
        if spends(c):
            return self._no("money", f"That one spends money, {a}, so I'll leave the clicking to you.")
        # putting the cursor in a "Send a message" box sends nothing
        if c.role != "box" and (ASK.search(c.name) or PAY.search(c.name) or not c.name) and not await self.confirm(f"Click {label}, {a}? Say yes to proceed, or cancel."):
            return self._no("the user declined; do not retry", f"Left alone, {a}.")
        if await self._run(self.ui.ours_in_front):  # the yes, or the number, was given in Jarvis's own window
            if _step_aside is not None:
                _step_aside()
                await asyncio.sleep(0.5)
            await self._run(self.ui.bring_back, view)
        await self._run(self.ui.press, view, c, x.double)
        log.info("clicked", extra={"role": c.role, "exe": view.exe, "chars": len(c.name)})  # never the name
        return ToolResult(True, {"clicked": x.name or x.number}, f"Done, {a}.",
                          show=f"Clicked {label}" if c.name else None)


def register_screen(reg: Registry, a: str, confirm: Callable[[str], Awaitable[bool]], ui=None) -> Screen:
    s = Screen(a, confirm, ui)
    reg.register(Tool("screen_control", "Press something in the window in front by the name on it (action click, name "
                      "'Search'), scroll it, or show numbers on everything clickable. Only what the user asked for; one "
                      "press at a time. It can't pay for anything.", A.ScreenControl, s.run))
    from jammyvoice.brain.fastpath import set_numbers_up

    set_numbers_up(s.waiting)
    return s
