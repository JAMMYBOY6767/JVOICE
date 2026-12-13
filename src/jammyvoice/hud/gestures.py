"""Hand points -> hand camera events: both palms, a pinch tap, a fist and a clap.

Pure code, fed by the hand-control loop at camera rate (about 12 a second on this laptop) and tested
on synthetic hands. Landmarks are MediaPipe's 21 points, (x, y) from 0 to 1 in the camera picture,
before any mirroring: the page flips them.

Events (each frame also carries the points to draw):
  palms   both open palms held PALMS_S: open (or move) the ring menu at x, y (between the hands)
  tap     a pinch begins: x, y is the index fingertip
  (and "points": the index fingertips of hands that are pointing: only those pick a tab by hovering;
   "pinches": where each hand that is pinching right now holds on, which is how a window is dragged)
  fist    one fist held FIST_S (cancel / close the menu)
  clap    the hands, at least CLAP_FAR apart a moment ago, meet near the middle of the picture
"""

import math
from collections import deque
from collections.abc import Sequence

from jammyvoice.holodeck.gestures import FINGERS, MIDDLE_MCP, curled, extended, is_fist, is_open_palm
from jammyvoice.tools.gesture import INDEX_TIP, Pinch, pinch_point, pinch_ratio

Point = tuple[float, float]

PALMS_S = 0.6
FIST_S = 0.7
CLAP_FAR = 0.35  # of the picture's width: how far apart the hands were
CLAP_NEAR = 0.14  # ...and how close they come
CLAP_WINDOW_S = 0.5  # the whole movement is this quick
CLAP_COOLDOWN_S = 1.5
MERGE_NEAR = 0.22  # one hand lost while the two were this close: they met
CENTRE_X, CENTRE_Y = 0.25, 0.3  # how far from the middle of the picture the clap may be


def is_pointing(lm: Sequence[Point]) -> bool:
    """The index finger out and the other three curled: the only hand that picks a tab by hovering."""
    return extended(lm, FINGERS[0]) and all(curled(lm, f) for f in FINGERS[1:])


class HudGestures:
    def __init__(self) -> None:
        self._palms_since: float | None = None
        self._palms_fired = False
        self._fist_since: float | None = None
        self._fist_fired = False
        self._pinch = [Pinch(), Pinch()]
        self._was_pinched = [False, False]
        self._gaps: deque[tuple[float, float]] = deque()  # (time, distance between the hands)
        self._last_two: tuple[float, float, Point] | None = None  # time, distance, midpoint
        self._clap_at = -1e9

    @staticmethod
    def _gap(a: Sequence[Point], b: Sequence[Point], aspect: float) -> tuple[float, Point]:
        pa, pb = a[MIDDLE_MCP], b[MIDDLE_MCP]
        return (math.hypot(pa[0] - pb[0], (pa[1] - pb[1]) / aspect),  # in widths of the picture
                ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2))

    def update(self, found: Sequence[Sequence[Point]], aspect: float, now: float) -> dict:
        events: list[dict] = []
        hands = sorted(found, key=lambda h: h[MIDDLE_MCP][0])[:2]  # left to right: stable slots for the pinches

        # ---- both palms ----
        both = len(hands) == 2 and all(is_open_palm(h) for h in hands)
        if both:
            if self._palms_since is None:
                self._palms_since = now
            if not self._palms_fired and now - self._palms_since >= PALMS_S:
                self._palms_fired = True
                _, mid = self._gap(hands[0], hands[1], aspect)
                events.append({"type": "palms", "x": round(mid[0], 3), "y": round(mid[1], 3)})
        else:
            self._palms_since, self._palms_fired = None, False

        # ---- a fist ----
        if any(is_fist(h) for h in hands):
            if self._fist_since is None:
                self._fist_since = now
            if not self._fist_fired and now - self._fist_since >= FIST_S:
                self._fist_fired = True
                events.append({"type": "fist"})
        else:
            self._fist_since, self._fist_fired = None, False

        # ---- pinch taps ----
        for i in range(2):
            if i < len(hands):
                on = self._pinch[i].update(pinch_ratio(hands[i], aspect))
                if on and not self._was_pinched[i]:
                    tip = hands[i][INDEX_TIP]
                    events.append({"type": "tap", "x": round(tip[0], 3), "y": round(tip[1], 3)})
                self._was_pinched[i] = on
            else:
                self._pinch[i].update(None)
                self._was_pinched[i] = self._pinch[i].on

        # ---- a clap ----
        d = mid = None
        if len(hands) == 2:
            d, mid = self._gap(hands[0], hands[1], aspect)
            self._last_two = (now, d, mid)
        elif self._last_two is not None and now - self._last_two[0] <= 0.25 and self._last_two[1] <= MERGE_NEAR:
            d, mid = 0.0, self._last_two[2]  # the hands met and the tracker lost one of them
        if d is not None:
            self._gaps.append((now, d))
        while self._gaps and now - self._gaps[0][0] > CLAP_WINDOW_S:
            self._gaps.popleft()
        if (d is not None and d <= CLAP_NEAR and now - self._clap_at >= CLAP_COOLDOWN_S
                and any(g >= CLAP_FAR for _, g in self._gaps)
                and abs(mid[0] - 0.5) <= CENTRE_X and abs(mid[1] - 0.5) <= CENTRE_Y):
            self._clap_at = now
            self._gaps.clear()
            events.append({"type": "clap"})

        points = [[round(h[INDEX_TIP][0], 3), round(h[INDEX_TIP][1], 3)] for h in hands if is_pointing(h)]
        pinches = [[round(pinch_point(h)[0], 3), round(pinch_point(h)[1], 3)]
                   for i, h in enumerate(hands) if self._was_pinched[i]]
        return {"hands": [[[round(x, 3), round(y, 3)] for x, y in h] for h in found], "points": points,
                "pinches": pinches, "events": events}
