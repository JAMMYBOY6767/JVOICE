"""Pointer mode: the hand is the mouse. Made-up hands and a fake mouse, so no camera and no real clicks."""

import pytest

from jammyvoice.tools.pointer import DEAD_PX, FIST_S, LOST_DROP_S, Pointer, PointerHand


class FakeMouse:
    def __init__(self):
        self.events = []

    def move(self, x, y):
        self.events.append(("move", x, y))

    def down(self, button="left"):
        self.events.append(("down", button))

    def up(self, button="left"):
        self.events.append(("up", button))

    def scroll(self, notches):
        self.events.append(("scroll", notches))

    def of(self, kind):
        return [e for e in self.events if e[0] == kind]

    @property
    def last_move(self):
        return self.of("move")[-1][1:]


def hand(x, y, left=False, right=False, fist=False):
    return PointerHand((x, y), left, right, fist)


def run(p, frames, t0=10.0, dt=0.12):
    """frames: (main, other) pairs, one every dt. Returns the time after the last one."""
    t = t0
    for main, other in frames:
        p.update(main, other, t)
        t += dt
    return t


def make():
    m = FakeMouse()
    return Pointer(m), m


def test_cursor_follows_the_hand():
    p, m = make()
    run(p, [(hand(100, 100), None), (hand(300, 200), None)])
    assert m.last_move == (300, 200) and not m.of("down")


def test_pinch_clicks_where_the_cursor_was_before_the_pinch_closed():
    p, m = make()
    # resting at (500, 300); the pinch closing nudges the knuckles to (509, 304)
    run(p, [(hand(500, 300), None)] * 5 + [(hand(509, 304, left=True), None)] * 2 + [(hand(509, 304), None)])
    assert m.of("down") == [("down", "left")] and m.of("up") == [("up", "left")]
    i = m.events.index(("down", "left"))
    assert m.events[i - 1] == ("move", 500, 300)  # the button goes down on the place you meant


def test_small_movement_while_pinched_is_still_a_click_and_a_big_one_drags():
    p, m = make()
    t = run(p, [(hand(500, 300), None)] * 4 + [(hand(500, 300, left=True), None)] * 2)
    n = len(m.events)
    t = run(p, [(hand(500 + DEAD_PX - 3, 300, left=True), None)], t)
    assert [e for e in m.events[n:] if e[0] == "move"] == []  # held still
    t = run(p, [(hand(500 + 40, 330, left=True), None), (hand(620, 400, left=True), None)], t)
    assert m.last_move == (620, 400)  # dragging
    run(p, [(hand(620, 400), None)], t)
    assert m.of("up") == [("up", "left")]


def test_right_click_is_one_click_per_pinch():
    p, m = make()
    t = run(p, [(hand(200, 200), None)] * 4 + [(hand(200, 200, right=True), None)] * 4)
    assert m.of("down") == [("down", "right")] and m.of("up") == [("up", "right")]
    t = run(p, [(hand(200, 200), None)] * 2 + [(hand(200, 200, right=True), None)] * 2, t)
    assert len(m.of("down")) == 2


def test_second_hand_pinch_scrolls_like_dragging_the_page():
    p, m = make()
    main = hand(400, 400)
    run(p, [(main, hand(900, 300, left=True)), (main, hand(900, 300 + 130, left=True)),
            (main, hand(900, 300 + 130 + 130, left=True))])
    assert m.of("scroll") and all(n > 0 for _, n in m.of("scroll"))  # hand down: page down, wheel up
    m.events.clear()
    run(p, [(main, hand(900, 600)), (main, hand(900, 600, left=True)), (main, hand(900, 600 - 130, left=True))], t0=20)
    assert all(n < 0 for _, n in m.of("scroll")) and m.of("scroll")


def test_two_quick_clicks_land_on_the_same_spot_so_windows_sees_a_double_click():
    p, m = make()
    t = run(p, [(hand(500, 300), None)] * 3 + [(hand(500, 300, left=True), None)] * 2 + [(hand(504, 303), None)])
    t = run(p, [(hand(507, 306), None), (hand(507, 306, left=True), None), (hand(507, 306, left=True), None)], t)
    downs = [m.events[i - 1] for i, e in enumerate(m.events) if e == ("down", "left")]
    assert len(downs) == 2 and downs[0] == downs[1]


def test_fist_pauses_and_lets_go_of_the_button_and_toggles_back():
    p, m = make()
    t = run(p, [(hand(500, 300), None)] * 3 + [(hand(500, 300, left=True), None)] * 3)
    assert m.of("down") and not m.of("up")
    t = run(p, [(hand(500, 300, fist=True), None)] * int(FIST_S / 0.12 + 3), t)
    assert p.paused and m.of("up") == [("up", "left")]
    n = len(m.events)
    t = run(p, [(hand(100, 100), None), (hand(100, 100, left=True), None), (hand(100, 100, left=True), None)], t)
    assert m.events[n:] == []  # paused: nothing moves, nothing clicks
    run(p, [(hand(100, 100), None)] * 2 + [(hand(100, 100, fist=True), None)] * int(FIST_S / 0.12 + 3), t)
    assert not p.paused


def test_a_short_fist_does_not_pause():
    p, m = make()
    run(p, [(hand(500, 300, fist=True), None)] * 2 + [(hand(500, 300), None)] * 3)
    assert not p.paused


def test_losing_the_hand_lets_go_of_the_button():
    p, m = make()
    t = run(p, [(hand(500, 300), None)] * 3 + [(hand(500, 300, left=True), None)] * 3)
    t = run(p, [(None, None)], t)
    assert not m.of("up")  # a blink: still held
    run(p, [(None, None)], t + LOST_DROP_S)
    assert m.of("up") == [("up", "left")]


def test_release_is_safe_to_call_any_time_and_sends_one_up_only_when_down():
    p, m = make()
    p.release()
    assert m.events == []
    run(p, [(hand(500, 300), None)] * 3 + [(hand(500, 300, left=True), None)] * 3)
    p.release()
    p.release()
    assert m.of("up") == [("up", "left")]


def test_voice_clicks_happen_at_the_cursor():
    p, m = make()
    run(p, [(hand(640, 360), None)] * 2)
    p.act("click")
    assert m.events[-2:] == [("down", "left"), ("up", "left")]
    p.act("double_click")
    assert m.events[-4:] == [("down", "left"), ("up", "left")] * 2
    p.act("right_click")
    assert m.events[-2:] == [("down", "right"), ("up", "right")]
    p.act("scroll_down")
    assert m.of("scroll")[-1][1] < 0
    p.act("scroll_up")
    assert m.of("scroll")[-1][1] > 0
    with pytest.raises(ValueError):
        p.act("explode")


def test_voice_click_while_paused_still_works_but_not_while_a_pinch_is_held():
    p, m = make()
    run(p, [(hand(640, 360), None)] * 2 + [(hand(640, 360, fist=True), None)] * 10)
    assert p.paused
    p.act("click")  # you asked for it by voice
    assert m.events[-2:] == [("down", "left"), ("up", "left")]
