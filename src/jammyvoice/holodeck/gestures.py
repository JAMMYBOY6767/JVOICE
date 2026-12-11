"""Hand landmarks -> Holodeck hand frames: smoothed pointers, pinches, wrist roll and a few gestures.

Pure code: fed by the hand-control loop at camera rate (about 15 a second on this laptop), tested
on synthetic hands. Landmarks are MediaPipe's 21 points, (x, y) from 0 to 1 in the camera picture.

Gestures:
  tap          a pinch shorter than TAP_MAX_S (select what the pointer is on)
  release      a spread open palm held still for PALM_S (let go / deselect)
  pause/resume a fist held for FIST_S (toggles; while paused only a fist counts)
  swipe_left/right  the hand sweeps SWIPE_DIST of the view within SWIPE_S, not pinching
"""

import math
import time
from collections import deque
from collections.abc import Callable, Sequence

from jammyvoice.tools.gesture import OneEuro, Pinch, pinch_point, pinch_ratio

Point = tuple[float, float]
WRIST = 0
THUMB_IP, THUMB_TIP = 3, 4
FINGERS = [(5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)]  # (mcp, pip, tip)
INDEX_MCP, PINKY_MCP, INDEX_TIP, PINKY_TIP, MIDDLE_MCP = 5, 17, 8, 20, 9

TAP_MAX_S = 0.25
PALM_S = 0.5
PALM_STILL = 0.03  # how far the hand may drift while holding the palm
FIST_S = 0.7
SWIPE_DIST, SWIPE_S, SWIPE_COOLDOWN_S = 0.35, 0.3, 0.6


def _d(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def extended(lm: Sequence[Point], f: tuple[int, int, int]) -> bool:
    return _d(lm[WRIST], lm[f[2]]) > _d(lm[WRIST], lm[f[1]]) * 1.1


def curled(lm: Sequence[Point], f: tuple[int, int, int]) -> bool:
    return _d(lm[WRIST], lm[f[2]]) < _d(lm[WRIST], lm[f[1]])


def is_fist(lm: Sequence[Point]) -> bool:
    return all(curled(lm, f) for f in FINGERS)


def is_open_palm(lm: Sequence[Point]) -> bool:
    size = _d(lm[WRIST], lm[MIDDLE_MCP])
    return (all(extended(lm, f) for f in FINGERS)
            and _d(lm[WRIST], lm[THUMB_TIP]) > _d(lm[WRIST], lm[THUMB_IP])
            and size > 1e-6 and _d(lm[INDEX_TIP], lm[PINKY_TIP]) > 0.8 * size)


def roll_of(lm: Sequence[Point], aspect: float) -> float:
    a, b = lm[INDEX_MCP], lm[PINKY_MCP]
    return math.atan2(b[1] - a[1], (b[0] - a[0]) * aspect)


class _Hand:
    def __init__(self) -> None:
        self.pinch = Pinch()
        self.fx, self.fy = OneEuro(), OneEuro()
        self.pinched_at: float | None = None
        self.palm_since: float | None = None
        self.palm_at: Point = (0.0, 0.0)
        self.palm_fired = False
        self.fist_since: float | None = None
        self.fist_fired = False
        self.trail: deque[tuple[float, float]] = deque()

    def reset(self) -> None:
        self.__init__()


class HoloGestures:
    def __init__(self, mirror: bool = True, box: tuple[float, float, float, float] = (0.15, 0.15, 0.85, 0.85),
                 now: Callable[[], float] = time.monotonic):
        self.mirror, self.box, self._now = mirror, box, now
        self._hands = [_Hand(), _Hand()]
        self.paused = False
        self._swipe_at = -1e9

    def _map(self, p: Point) -> Point:
        x0, y0, x1, y1 = self.box
        x = min(1.0, max(0.0, (p[0] - x0) / max(x1 - x0, 1e-6)))
        y = min(1.0, max(0.0, (p[1] - y0) / max(y1 - y0, 1e-6)))
        return (1.0 - x if self.mirror else x), y

    def update(self, hands: Sequence[Sequence[Point]], aspect: float) -> dict:
        now = self._now()
        seen = sorted(hands[:2], key=lambda lm: self._map(pinch_point(lm))[0])
        for st in self._hands[len(seen):]:
            st.reset()
        out, gesture, who, hold = [], None, None, 0.0
        for i, lm in enumerate(seen):
            st = self._hands[i]
            raw = self._map(pinch_point(lm))
            fist = is_fist(lm)
            pinched = st.pinch.update(9.0 if fist else pinch_ratio(lm, aspect))
            x, y = st.fx(raw[0], now), st.fy(raw[1], now)
            if self.paused:
                pinched = False
            out.append({"x": round(x, 4), "y": round(y, 4), "pinch": pinched, "roll": round(roll_of(lm, aspect), 4)})

            g, h = self._gestures(st, lm, raw, pinched, fist, now)
            if g and gesture is None:
                gesture, who = g, i
            hold = max(hold, h)
        return {"t": round(now * 1000), "hands": out, "gesture": gesture, "who": who, "hold": round(hold, 3),
                "paused": self.paused}

    def _gestures(self, st: _Hand, lm, raw: Point, pinched: bool, fist: bool, now: float) -> tuple[str | None, float]:
        # fist: the only thing that counts while paused
        if fist:
            if st.fist_since is None:
                st.fist_since, st.fist_fired = now, False
            held = now - st.fist_since
            if held >= FIST_S and not st.fist_fired:
                st.fist_fired = True
                self.paused = not self.paused
                return ("pause" if self.paused else "resume"), 1.0
            return None, (0.0 if st.fist_fired else min(1.0, held / FIST_S))
        st.fist_since = None
        if self.paused:
            st.pinched_at, st.palm_since = None, None
            st.trail.clear()
            return None, 0.0

        # tap: a short pinch, counted when it opens
        if pinched and st.pinched_at is None:
            st.pinched_at = now
        elif not pinched and st.pinched_at is not None:
            short = now - st.pinched_at < TAP_MAX_S + 0.1  # +1 frame: the pinch needs two frames to start
            st.pinched_at = None
            if short:
                return "tap", 0.0

        # release: a spread open palm, held still
        if is_open_palm(lm) and not pinched:
            if st.palm_since is None or _d(raw, st.palm_at) > PALM_STILL:
                st.palm_since, st.palm_at, st.palm_fired = now, raw, False
            held = now - st.palm_since
            if held >= PALM_S and not st.palm_fired:
                st.palm_fired = True
                return "release", 1.0
            hold = 0.0 if st.palm_fired else min(1.0, held / PALM_S)
        else:
            st.palm_since, hold = None, 0.0

        # swipe: a quick sweep across, not pinching
        if pinched:
            st.trail.clear()
            return None, hold
        st.trail.append((now, raw[0]))
        while st.trail and now - st.trail[0][0] > SWIPE_S:
            st.trail.popleft()
        if now - self._swipe_at > SWIPE_COOLDOWN_S and st.trail:
            moved = raw[0] - st.trail[0][1]
            if abs(moved) > SWIPE_DIST:
                self._swipe_at = now
                st.trail.clear()
                return ("swipe_right" if moved > 0 else "swipe_left"), hold
        return None, hold
