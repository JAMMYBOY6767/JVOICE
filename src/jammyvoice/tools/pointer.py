"""Pointer mode: your hand is the mouse.

  point            the cursor follows the knuckles (not the fingertips: pinching moves those)
  pinch            left button down; open the fingers and it comes up. Click, drag, select text
                   and move windows by their title bars are all the same thing
  thumb + middle   right click
  second hand      pinch and move it up or down to scroll, like dragging the page
  fist (0.7 s)     pause / resume: rest your hands without clicking anything

A click lands where the cursor was a moment BEFORE the pinch closed (closing the fingers nudges
the knuckles), and the cursor stays put until the hand moves DEAD_PX, so a click is a click and a
drag is a drag. The left button is always let go when the hand is lost, on pause, when hand control
changes route or stops, or if the loop crashes: a stuck button would make the PC unusable.

Pure logic on screen pixels and a `Mouse` object; RealMouse is the Windows one (SendInput).
"""

import logging
import math
import threading
from collections import deque
from dataclasses import dataclass
from typing import Protocol

log = logging.getLogger(__name__)

DEAD_PX = 14  # how far a pinched hand must move before it counts as a drag
PRE_S = 0.25  # a click lands where the cursor was this long before the pinch closed
FIST_S = 0.7
LOST_DROP_S = 0.6  # the hand gone this long: let go of the button
DOUBLE_S = 0.5  # a second pinch this soon, close by, lands on the first one's spot (a double click)
DOUBLE_PX = 20
SCROLL_PX = 60  # hand travel per wheel notch
SCROLL_STEP = 3  # notches for "scroll up" / "scroll down" by voice


class Mouse(Protocol):
    def move(self, x: int, y: int) -> None: ...
    def down(self, button: str = "left") -> None: ...
    def up(self, button: str = "left") -> None: ...
    def scroll(self, notches: int) -> None: ...  # positive = up


@dataclass(frozen=True)
class PointerHand:
    pos: tuple[int, int]  # smoothed screen pixels
    left: bool  # thumb + index pinch
    right: bool  # thumb + middle pinch
    fist: bool


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


class Pointer:
    def __init__(self, mouse: Mouse):
        self.m = mouse
        self.paused = False
        self.down = False  # the left button is held by us
        self.dragging = False
        self._lock = threading.RLock()  # the camera thread and a voice command both come in here
        self._cur: tuple[int, int] | None = None
        self._hist: deque[tuple[float, tuple[int, int]]] = deque()
        self._anchor = (0, 0)
        self._lost_at: float | None = None
        self._fist_since: float | None = None
        self._fist_fired = False
        self._right_on = False
        self._last_click: tuple[float, tuple[int, int]] | None = None
        self._scroll_y: int | None = None
        self._scroll_acc = 0.0

    # ---------- the mouse ----------
    def _move(self, p: tuple[int, int]) -> None:
        if p != self._cur:
            self._cur = p
            self.m.move(p[0], p[1])

    def _before(self, t: float) -> tuple[int, int]:
        cut = t - PRE_S
        best = self._hist[0][1]
        for ts, pos in self._hist:
            if ts > cut:
                break
            best = pos
        return best

    def _spot(self, t: float) -> tuple[int, int]:
        """Where a click should land: before the pinch closed, or the last click's spot for a double click."""
        p = self._before(t)
        last = self._last_click
        if last is not None and t - last[0] < DOUBLE_S and _dist(p, last[1]) < DOUBLE_PX:
            return last[1]
        return p

    def release(self) -> None:
        """Safe any time: lets go of the left button if we hold it, and forgets the hand."""
        with self._lock:
            if self.down:
                self.down = self.dragging = False
                self.m.up("left")
            self._right_on = False
            self._scroll_y = None
            self._hist.clear()

    # ---------- one camera picture ----------
    def update(self, main: PointerHand | None, other: PointerHand | None, t: float) -> None:
        with self._lock:
            if main is None:
                if self._lost_at is None:
                    self._lost_at = t
                if t - self._lost_at > LOST_DROP_S:
                    self.release()
                    self._fist_since = None
                return
            self._lost_at = None

            if main.fist:  # a fist never moves or clicks; held, it pauses or resumes
                if self.down:
                    self.release()
                if self._fist_since is None:
                    self._fist_since, self._fist_fired = t, False
                elif t - self._fist_since >= FIST_S and not self._fist_fired:
                    self._fist_fired = True
                    self.paused = not self.paused
                    self.release()
                return
            self._fist_since = None
            if self.paused:
                self.release()
                return

            self._hist.append((t, main.pos))
            while self._hist and t - self._hist[0][0] > 1.0:
                self._hist.popleft()

            if self.down:
                if not main.left:
                    self.down = self.dragging = False
                    self.m.up("left")
                    self._last_click = (t, self._anchor)
                    self._move(main.pos)
                else:
                    if not self.dragging and _dist(main.pos, self._anchor) >= DEAD_PX:
                        self.dragging = True
                    if self.dragging:
                        self._move(main.pos)
            elif main.left:
                self._anchor = self._spot(t)
                self._move(self._anchor)
                self.m.down("left")
                self.down, self.dragging = True, False
            elif main.right and not self._right_on:
                self._right_on = True
                spot = self._before(t)
                self._move(spot)
                self.m.down("right")
                self.m.up("right")
            else:
                self._move(main.pos)
            if not main.right:
                self._right_on = False

            self._scroll(other, t)

    def _scroll(self, other: PointerHand | None, t: float) -> None:
        if other is None or not other.left:
            self._scroll_y = None
            return
        y = other.pos[1]
        if self._scroll_y is None:
            self._scroll_y, self._scroll_acc = y, 0.0
            return
        self._scroll_acc += y - self._scroll_y  # hand down: the page goes down, the wheel goes up
        self._scroll_y = y
        n = int(self._scroll_acc / SCROLL_PX)
        if n:
            self._scroll_acc -= n * SCROLL_PX
            self.m.scroll(n)

    # ---------- by voice ----------
    def act(self, action: str) -> None:
        """"click", "double_click", "right_click", "scroll_up", "scroll_down", at the cursor where it is."""
        clicks = {"click": ("left", 1), "double_click": ("left", 2), "right_click": ("right", 1)}
        with self._lock:
            if action in clicks:
                button, n = clicks[action]
                for _ in range(n):
                    self.m.down(button)
                    self.m.up(button)
            elif action == "scroll_up":
                self.m.scroll(SCROLL_STEP)
            elif action == "scroll_down":
                self.m.scroll(-SCROLL_STEP)
            else:
                raise ValueError(f"unknown hand action: {action}")


class RealMouse:
    """Windows: SendInput with normalised absolute coordinates (0..65535 over the screen), which work
    whatever the display scaling and which apps respect even while a button is held (SetCursorPos
    doesn't). Elevated windows (a UAC prompt, Task Manager as admin) ignore injected input."""

    _MOVE, _LDOWN, _LUP, _RDOWN, _RUP, _WHEEL, _ABS = 0x0001, 0x0002, 0x0004, 0x0008, 0x0010, 0x0800, 0x8000

    def __init__(self) -> None:
        import ctypes

        from jammyvoice.tools.gesture import primary_screen

        self._ct = ctypes
        _, _, self._w, self._h = primary_screen()
        self._warned = 0.0

    def _send(self, flags: int, x: int = 0, y: int = 0, data: int = 0) -> None:
        import time

        from jammyvoice.tools.platform.windows import _INPUT, _INPUTUNION, _MOUSEINPUT

        ev = _INPUT(0, _INPUTUNION(mi=_MOUSEINPUT(x, y, data & 0xFFFFFFFF, flags, 0, 0)))
        arr = (_INPUT * 1)(ev)
        if self._ct.windll.user32.SendInput(1, arr, self._ct.sizeof(_INPUT)) != 1:
            now = time.monotonic()
            if now - self._warned > 10:  # blocked (an admin window in front?): say so, don't crash the loop
                self._warned = now
                log.warning("Windows blocked a mouse event from hand control")

    def move(self, x: int, y: int) -> None:
        nx = round(min(max(x, 0), self._w - 1) * 65535 / max(self._w - 1, 1))
        ny = round(min(max(y, 0), self._h - 1) * 65535 / max(self._h - 1, 1))
        self._send(self._MOVE | self._ABS, nx, ny)

    def down(self, button: str = "left") -> None:
        self._send(self._RDOWN if button == "right" else self._LDOWN)

    def up(self, button: str = "left") -> None:
        self._send(self._RUP if button == "right" else self._LUP)

    def scroll(self, notches: int) -> None:
        self._send(self._WHEEL, data=notches * 120)
