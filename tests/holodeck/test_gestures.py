import math

from jammyvoice.holodeck.gestures import HoloGestures

# finger columns: (mcp, pip, dip, tip) landmark indices
FINGERS = [(5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (17, 18, 19, 20)]


def hand(cx=0.5, cy=0.5, pose="open", angle=0.0, spread=0.03):
    """21 points, hand pointing up. pose: open (spread palm), relaxed, pinch, fist."""
    pts = [(0.0, 0.0)] * 21
    pts[0] = (0.0, 0.15)  # wrist below the knuckles
    gaps = spread if pose == "open" else 0.012
    for i, (m, p, d, t) in enumerate(FINGERS):
        x = (i - 1.5) * gaps
        pts[m] = (x, 0.06)
        if pose == "fist":
            pts[p], pts[d], pts[t] = (x, 0.02), (x, 0.06), (x, 0.09)  # tips curl back towards the wrist
        else:
            pts[p], pts[d], pts[t] = (x * 1.3, 0.0), (x * 1.5, -0.03), (x * 1.7, -0.06)
    if pose == "pinch":
        pts[1], pts[2], pts[3], pts[4] = (-0.05, 0.12), (-0.06, 0.07), (-0.05, -0.03), pts[8]
    elif pose == "fist":
        pts[1], pts[2], pts[3], pts[4] = (-0.04, 0.12), (-0.04, 0.08), (-0.02, 0.05), (-0.005, 0.05)
    else:
        pts[1], pts[2], pts[3], pts[4] = (-0.05, 0.12), (-0.08, 0.08), (-0.11, 0.05), (-0.14, 0.02)
    c, s = math.cos(angle), math.sin(angle)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def run(g, clock, frames, dt=1 / 15):
    out = []
    for f in frames:
        clock.t += dt
        out.append(g.update(f, 1.0))
    return out


def make():
    clock = Clock()
    return HoloGestures(mirror=False, box=(0.0, 0.0, 1.0, 1.0), now=clock), clock


def gestures(frames):
    return [f["gesture"] for f in frames if f["gesture"]]


def test_tap():
    g, c = make()
    out = run(g, c, [[hand(pose="relaxed")]] * 3 + [[hand(pose="pinch")]] * 3 + [[hand(pose="relaxed")]] * 3)
    assert gestures(out) == ["tap"]
    assert any(h["pinch"] for f in out for h in f["hands"])


def test_no_tap_from_long_pinch():
    g, c = make()
    out = run(g, c, [[hand(pose="relaxed")]] * 2 + [[hand(pose="pinch")]] * 12 + [[hand(pose="relaxed")]] * 3)
    assert gestures(out) == []


def test_release_from_a_still_open_palm():
    g, c = make()
    out = run(g, c, [[hand(pose="open")]] * 12)
    assert gestures(out) == ["release"]  # once per hold
    assert max(f["hold"] for f in out) > 0.9


def test_relaxed_hand_never_releases():
    g, c = make()
    assert gestures(run(g, c, [[hand(pose="relaxed")]] * 20)) == []


def test_fist_pauses_and_resumes():
    g, c = make()
    out = run(g, c, [[hand(pose="fist")]] * 14)
    assert gestures(out) == ["pause"] and g.paused
    assert not any(h["pinch"] for f in out for h in f["hands"])  # a fist isn't a pinch
    out = run(g, c, [[hand(pose="relaxed")]] * 3 + [[hand(pose="fist")]] * 14)
    assert gestures(out) == ["resume"] and not g.paused


def test_paused_suppresses_everything_but_resume():
    g, c = make()
    run(g, c, [[hand(pose="fist")]] * 14)
    out = run(g, c, [[hand(pose="relaxed")]] * 3 + [[hand(pose="pinch")]] * 2 + [[hand(pose="relaxed")]] * 2
              + [[hand(cx=0.2 + 0.15 * i, pose="relaxed")] for i in range(4)] + [[hand(pose="open")]] * 12)
    assert gestures(out) == []


def test_swipe():
    g, c = make()
    out = run(g, c, [[hand(cx=0.2, pose="relaxed")]] * 3 + [[hand(cx=0.2 + 0.15 * i, pose="relaxed")] for i in range(1, 5)])
    assert gestures(out) == ["swipe_right"]
    g, c = make()
    out = run(g, c, [[hand(cx=0.8, pose="relaxed")]] * 3 + [[hand(cx=0.8 - 0.15 * i, pose="relaxed")] for i in range(1, 5)])
    assert gestures(out) == ["swipe_left"]


def test_swipe_ignored_while_pinched():
    g, c = make()
    out = run(g, c, [[hand(cx=0.2, pose="pinch")]] * 6 + [[hand(cx=0.2 + 0.15 * i, pose="pinch")] for i in range(1, 5)])
    assert "swipe_right" not in gestures(out)


def test_roll_angle():
    g, c = make()
    flat = run(g, c, [[hand(pose="relaxed")]])[-1]["hands"][0]["roll"]
    turned = run(g, c, [[hand(pose="relaxed", angle=math.radians(30))]])[-1]["hands"][0]["roll"]
    assert abs((turned - flat) - 0.52) < 0.05


def test_two_hands_left_to_right_and_mapped_into_the_box():
    clock = Clock()
    g = HoloGestures(mirror=True, box=(0.25, 0.25, 0.75, 0.75), now=clock)
    clock.t += 0.1
    f = g.update([hand(cx=0.3), hand(cx=0.7)], 1.0)
    xs = [h["x"] for h in f["hands"]]
    assert xs == sorted(xs) and len(xs) == 2
    assert all(0.0 <= h["x"] <= 1.0 and 0.0 <= h["y"] <= 1.0 for h in f["hands"])
    assert g.update([], 1.0)["hands"] == []
