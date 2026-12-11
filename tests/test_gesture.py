"""Hand control's logic, on made-up hand landmarks: no camera, no MediaPipe needed."""

import asyncio

from pathlib import Path

import pytest

from jammyvoice.tools import gesture as G


def hand(pinch: float, at=(0.5, 0.5), size=0.2):
    """21 landmarks: wrist below, middle knuckle above, thumb and index tips `pinch` hand-sizes apart."""
    x, y = at
    lm = [(x, y)] * 21
    lm[G.WRIST] = (x, y + size)
    lm[G.MIDDLE_MCP] = (x, y)
    lm[G.THUMB_TIP] = (x - pinch * size / 2, y - 0.05)
    lm[G.INDEX_TIP] = (x + pinch * size / 2, y - 0.05)
    return lm


def test_pinch_ratio_is_the_same_near_and_far():
    assert G.pinch_ratio(hand(0.2, size=0.1)) == pytest.approx(G.pinch_ratio(hand(0.2, size=0.3)))


def test_pinch_needs_two_frames_and_has_a_gap_before_letting_go():
    p = G.Pinch()
    assert p.update(0.2) is False  # one frame is a flicker
    assert p.update(0.2) is True
    assert p.update(0.45) is True  # between on and off: still held
    assert p.update(0.7) is False
    assert p.update(None) is False


def test_pinch_survives_a_lost_frame():
    p = G.Pinch()
    p.update(0.1)
    p.update(0.1)
    assert p.update(None) is True


def test_screen_map_mirrors_and_uses_the_middle_of_the_picture():
    m = G.ScreenMap(0, 0, 1000, 500, mirror=True, margin=0.2)
    assert m.raw((0.8, 0.2)) == (0, 0)  # mirrored: the camera's right is your left
    assert m.raw((0.1, 0.95)) == (999, 499)  # past the margin: clamped to the edge
    assert m.raw((0.5, 0.5)) == pytest.approx((499.5, 249.5))


class FakeWindows(G.Windows):
    def __init__(self):
        self.rects = {7: (100, 100, 400, 300)}
        self.lifted = []

    def at(self, x, y):
        for h, (l, t, w, hh) in self.rects.items():
            if l <= x < l + w and t <= y < t + hh:
                return h
        return None

    def rect(self, h):
        return self.rects.get(h)

    def lift(self, h):
        self.lifted.append(h)

    def place(self, h, r):
        self.rects[h] = r


def test_pinch_grabs_moves_and_drops_a_window():
    w = FakeWindows()
    g = G.Grabber(w)
    g.update(((150, 150), False))
    assert not g.holding
    g.update(((150, 150), True))
    assert g.holding and w.lifted == [7]
    g.update(((250, 200), True))
    assert w.rects[7] == (200, 150, 400, 300)
    g.update(((250, 200), False))
    assert not g.holding
    g.update(((500, 500), False))
    assert w.rects[7] == (200, 150, 400, 300)


def test_pinching_empty_desktop_grabs_nothing():
    w = FakeWindows()
    g = G.Grabber(w)
    g.update(((900, 900), True))
    assert not g.holding


def test_two_hands_resize_around_the_middle():
    w = FakeWindows()
    g = G.Grabber(w)
    g.update(((200, 200), True))
    g.update(((200, 200), True), ((400, 200), True))  # second hand pinches: 200 px apart
    g.update(((100, 200), True), ((500, 200), True))  # 400 px apart: twice the size
    x, y, ww, hh = w.rects[7]
    assert (ww, hh) == (800, 600)
    assert (x + ww / 2, y + hh / 2) == (300, 250)  # same centre: the hands' midpoint didn't move


def test_resize_never_goes_below_the_minimum():
    w = FakeWindows()
    g = G.Grabber(w)
    g.update(((200, 200), True))
    g.update(((200, 200), True), ((400, 200), True))
    g.update(((299, 200), True), ((301, 200), True))
    assert w.rects[7][2] >= G.MIN_W and w.rects[7][3] >= G.MIN_H


def test_window_that_refuses_to_move_is_let_go():
    class Stuck(FakeWindows):
        def place(self, h, r):
            raise OSError("access denied")

    g = G.Grabber(Stuck())
    g.update(((150, 150), True))
    g.update(((300, 300), True))
    assert not g.holding


def test_choose_camera_finds_camo_by_name():
    assert G.choose_camera(["Integrated Camera", "Camo"], "camo") == 1
    assert G.choose_camera(["Integrated Camera"], "camo") is None
    assert G.choose_camera(["Integrated Camera"], "") == 0


def test_main_hand_is_the_one_nearest_where_it_was():
    left, right = hand(1, at=(0.2, 0.5)), hand(1, at=(0.8, 0.5))
    assert G.pair_hands([left, right], G.pinch_point(right)) == (1, 0)
    assert G.pair_hands([left], None) == (0, None)
    assert G.pair_hands([], None) == (None, None)


def test_no_camo_says_what_to_open(tmp_path):
    ctl = G.HandControl(tmp_path / "m.task", cameras=lambda: ["Integrated Camera"])
    with pytest.raises(G.GestureError, match="Camo Studio"):
        ctl.pick()


def test_tool_says_what_is_missing(monkeypatch, tmp_path):
    from jammyvoice.tools.registry import Registry

    monkeypatch.setattr(G, "missing_parts", lambda model: ["MediaPipe"])
    reg = Registry()
    G.register_hand_control(reg, G.HandControl(tmp_path / "m.task", cameras=lambda: []), "sir")
    run = reg.get("hand_control").run
    from jammyvoice.tools import args as A

    res = asyncio.run(run(A.HandControl(on=True)))
    assert not res.ok and "MediaPipe" in res.say
    off = asyncio.run(run(A.HandControl(on=False)))
    assert off.ok and "already off" in off.say


def test_voice_phrases():
    from jammyvoice.brain.fastpath import match

    assert match("turn on hand control", set()).args == {"on": True}
    assert match("stop hand control", set()).args == {"on": False}


# ---------- the Holodeck route ----------
def _lm(cx, cy, pinch=False):
    """A crude hand: thumb tip next to the index tip when pinching."""
    pts = [(cx, cy)] * 21
    pts[0] = (cx, cy + 0.15)
    pts[9] = (cx, cy + 0.05)
    pts[8] = (cx, cy - 0.05)
    pts[4] = (cx + 0.005, cy - 0.05) if pinch else (cx - 0.1, cy)
    return pts


def _control(route):
    w = FakeWindows()
    frames = []
    hc = G.HandControl(Path("x.task"), windows=w, cursor=lambda *a: None)
    hc.route, hc.holo_sink = route, frames.append
    st = hc._new_state(w, screen=(0, 0, 1000, 500))
    return hc, w, st, frames


def _feed(hc, st, seq):
    t = 100.0
    for found in seq:
        t += 1 / 15
        hc._process(st, found, 640, 480, t)


def test_holodeck_route_sends_frames_not_window_moves():
    hc, w, st, frames = _control("holodeck")
    before = dict(w.rects)
    _feed(hc, st, [[_lm(0.5, 0.4, pinch=True)]] * 4 + [[_lm(0.3, 0.4, pinch=True)]] * 4)
    assert w.rects == before and w.lifted == []
    assert len(frames) == 8 and frames[-1]["hands"] and frames[-1]["hands"][0]["pinch"]


def test_route_back_to_desktop_moves_windows_again():
    hc, w, st, frames = _control("holodeck")
    _feed(hc, st, [[_lm(0.5, 0.4)]] * 2)
    hc.route = "desktop"
    n = len(frames)
    # the window at (100..500, 100..400) on a 1000x500 screen, mirrored
    _feed(hc, st, [[_lm(0.65, 0.4, pinch=True)]] * 4 + [[_lm(0.55, 0.4, pinch=True)]] * 4)
    assert len(frames) == n and w.lifted == [7] and w.rects[7] != (100, 100, 400, 300)


def test_holodeck_route_sends_an_empty_frame_when_hands_go():
    hc, w, st, frames = _control("holodeck")
    _feed(hc, st, [[_lm(0.5, 0.4)]] * 2 + [[]])
    assert frames[-1]["hands"] == []


def test_grabber_skips_holodeck_pids(monkeypatch):
    import win32gui
    import win32process

    wins = {1: ("JARVIS Holodeck", 4242), 2: ("Notepad", 77)}
    monkeypatch.setattr(win32gui, "EnumWindows", lambda fn, _: [fn(h, None) for h in wins])
    monkeypatch.setattr(win32gui, "IsWindowVisible", lambda h: True)
    monkeypatch.setattr(win32gui, "IsIconic", lambda h: False)
    monkeypatch.setattr(win32gui, "GetWindowText", lambda h: wins[h][0])
    monkeypatch.setattr(win32gui, "GetClassName", lambda h: "Chrome_WidgetWin_1")
    monkeypatch.setattr(win32process, "GetWindowThreadProcessId", lambda h: (0, wins[h][1]))
    skip = {4242}
    rw = G.RealWindows(skip=lambda: skip)
    monkeypatch.setattr(rw, "_cloaked", lambda h: False)
    monkeypatch.setattr(rw, "rect", lambda h: (0, 0, 500, 500))
    assert rw.at(10, 10) == 2
    skip.clear()
    assert rw.at(10, 10) == 1


def test_capture_box_from_recorded_points():
    assert G.box_from_points([(0.3, 0.3), (0.7, 0.6), (0.5, 0.5)]) == pytest.approx((0.25, 0.25, 0.75, 0.65))
    assert G.box_from_points([(0.5, 0.5)] * 3) is None  # the hand didn't move: no box


# ---------- always the newest camera picture ----------
class FakeCap:
    """A camera that has a picture ready every 5 ms, numbered."""

    def __init__(self, fail_after=None):
        import time as _t
        self.n, self.fail_after, self._t = 0, fail_after, _t

    def read(self):
        self._t.sleep(0.005)
        self.n += 1
        if self.fail_after is not None and self.n > self.fail_after:
            return False, None
        return True, self.n


def test_newest_frame_skips_the_backlog():
    import time

    cam = G.NewestFrame(FakeCap())
    cam.start()
    try:
        got = []
        for _ in range(5):
            ok, f = cam.read(timeout=1)
            assert ok
            got.append(f)
            time.sleep(0.1)  # slow tracking: about 20 pictures arrive meanwhile
        ok, f = cam.read(timeout=1)
        # fresh, not the next one in a queue
        assert f - got[-1] > 10
        assert got == sorted(got) and len(set(got)) == 5
    finally:
        cam.stop()


def test_newest_frame_reports_a_dead_camera():
    cam = G.NewestFrame(FakeCap(fail_after=3), dead_after=10)
    cam.start()
    try:
        results = [cam.read(timeout=0.5)[0] for _ in range(6)]
        assert results[0] is True and results[-1] is False and cam.dead
    finally:
        cam.stop()
