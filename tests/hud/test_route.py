from pathlib import Path

from jammyvoice.tools import gesture as G
from tests.holodeck.test_gestures import hand
from tests.test_gesture import FakeWindows


def control(route="hud"):
    w = FakeWindows()
    got = []
    hc = G.HandControl(Path("x.task"), windows=w, cursor=lambda *a: None, mouse=object())
    hc.route, hc.hud_sink = route, lambda frame, jpeg: got.append((frame, jpeg))
    return hc, hc._new_state(w, screen=(0, 0, 1000, 500)), got


def test_hud_route_sends_points_and_the_small_picture_not_a_click():
    hc, st, got = control()
    st.jpeg = b"\xff\xd8picture"
    hc._process(st, [hand(0.3, 0.5), hand(0.7, 0.5)], 640, 480, 100.0)
    frame, jpeg = got[0]
    assert len(frame["hands"]) == 2 and frame["mirror"] is True and jpeg == b"\xff\xd8picture"
    assert st.jpeg is None  # a picture is sent once, then dropped


def test_hud_route_never_touches_the_mouse_or_windows():
    class Mouse:
        events = []

        def __getattr__(self, name):
            return lambda *a, **k: self.events.append(name)

    w = FakeWindows()
    hc = G.HandControl(Path("x.task"), windows=w, cursor=lambda *a: None, mouse=Mouse())
    hc.route, hc.hud_sink = "hud", lambda f, j: None
    st = hc._new_state(w, screen=(0, 0, 1000, 500))
    for i in range(8):
        hc._process(st, [hand(pose="pinch")], 640, 480, 100.0 + i / 12)
    assert Mouse.events == [] or set(Mouse.events) <= {"up"}  # at most a released button, never a press or a move


def test_a_sink_that_breaks_does_not_stop_the_camera():
    hc, st, _ = control()
    hc.hud_sink = lambda f, j: 1 / 0
    hc._process(st, [hand()], 640, 480, 100.0)  # no exception


def test_small_jpeg_is_small_and_a_jpeg():
    import numpy as np

    pic = np.zeros((480, 640, 3), dtype=np.uint8)
    jpg = G.small_jpeg(pic)
    assert jpg[:2] == b"\xff\xd8" and len(jpg) < 6000
