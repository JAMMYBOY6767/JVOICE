from jammyvoice.hud.gestures import HudGestures
from tests.holodeck.test_gestures import hand


def pointing(cx=0.5, cy=0.5):
    """An index finger out, the rest curled."""
    h, fist = hand(cx, cy, "relaxed"), hand(cx, cy, "fist")
    for i in (10, 11, 12, 14, 15, 16, 18, 19, 20):
        h[i] = fist[i]
    return h

DT = 1 / 12  # about what this laptop's camera gives


def run(g, frames, t0=100.0):
    out, t = [], t0
    for f in frames:
        t += DT
        out.append(g.update(f, 1.0, t))
    return out


def kinds(frames):
    return [e["type"] for f in frames for e in f["events"]]


def test_frame_carries_the_skeleton_points():
    g = HudGestures()
    [f] = run(g, [[hand(0.3, 0.4), hand(0.7, 0.4)]])
    assert len(f["hands"]) == 2 and len(f["hands"][0]) == 21
    assert all(len(p) == 2 and 0 <= p[0] <= 1 for p in f["hands"][0])
    assert run(HudGestures(), [[]])[0]["hands"] == []


def test_both_palms_held_open_open_the_menu_between_the_hands():
    g = HudGestures()
    out = run(g, [[hand(0.3, 0.5), hand(0.7, 0.5)]] * 10)
    ev = [e for f in out for e in f["events"] if e["type"] == "palms"]
    assert len(ev) == 1  # once, not every frame
    assert abs(ev[0]["x"] - 0.5) < 0.05 and abs(ev[0]["y"] - 0.55) < 0.1


def test_one_palm_or_a_brief_flash_does_not_open_it():
    assert "palms" not in kinds(run(HudGestures(), [[hand(0.3, 0.5)]] * 12))
    assert "palms" not in kinds(run(HudGestures(), [[hand(0.3, 0.5), hand(0.7, 0.5)]] * 3 + [[]] * 5))
    assert "palms" not in kinds(run(HudGestures(), [[hand(0.3, 0.5, "fist"), hand(0.7, 0.5)]] * 12))


def test_palms_again_after_dropping_the_hands_moves_the_menu():
    g = HudGestures()
    out = run(g, [[hand(0.3, 0.5), hand(0.7, 0.5)]] * 10 + [[]] * 3 + [[hand(0.2, 0.3), hand(0.4, 0.3)]] * 10)
    assert kinds(out).count("palms") == 2


def test_pinch_is_a_tap_at_the_fingertip():
    g = HudGestures()
    out = run(g, [[hand(pose="relaxed")]] * 3 + [[hand(pose="pinch")]] * 4 + [[hand(pose="relaxed")]] * 3)
    taps = [e for f in out for e in f["events"] if e["type"] == "tap"]
    assert len(taps) == 1 and 0 <= taps[0]["x"] <= 1 and 0 <= taps[0]["y"] <= 1


def test_a_held_fist_is_one_fist_event():
    g = HudGestures()
    assert kinds(run(g, [[hand(pose="fist")]] * 12)).count("fist") == 1
    assert "fist" not in kinds(run(HudGestures(), [[hand(pose="fist")]] * 3 + [[hand()]] * 5))


def apart_then_together(steps):
    far = [[hand(0.15, 0.5), hand(0.85, 0.5)]] * 3
    return far + steps


def test_hands_meeting_in_the_middle_is_a_clap():
    g = HudGestures()
    out = run(g, apart_then_together([[hand(0.38, 0.5), hand(0.62, 0.5)], [hand(0.47, 0.5), hand(0.53, 0.5)]]))
    assert kinds(out).count("clap") == 1


def test_a_clap_where_one_hand_vanishes_into_the_other_still_counts():
    g = HudGestures()
    out = run(g, apart_then_together([[hand(0.4, 0.5), hand(0.6, 0.5)], [hand(0.5, 0.5)], [hand(0.5, 0.5)]]))
    assert kinds(out).count("clap") == 1


def test_slow_drifting_together_or_clapping_off_to_the_side_is_not_a_clap():
    slow = [[hand(0.5 - d, 0.5), hand(0.5 + d, 0.5)] for d in [0.35 - 0.0125 * i for i in range(29)]]  # two and a half seconds
    assert "clap" not in kinds(run(HudGestures(), slow))
    side = [[hand(0.05, 0.5), hand(0.3, 0.5)]] * 3 + [[hand(0.12, 0.5), hand(0.16, 0.5)]] * 2
    assert "clap" not in kinds(run(HudGestures(), side))
    assert "clap" not in kinds(run(HudGestures(), [[hand(0.45, 0.5), hand(0.55, 0.5)]] * 12))  # already together


def test_two_claps_need_a_pause_between_them():
    g = HudGestures()
    clap = apart_then_together([[hand(0.47, 0.5), hand(0.53, 0.5)]])
    assert kinds(run(g, clap + clap)).count("clap") == 1  # the second came inside the cooldown
    out = run(g, [[]] * 25 + clap, t0=200.0)
    assert kinds(out).count("clap") == 1


def test_only_a_pointing_hand_can_pick_a_tab_by_hovering():
    g = HudGestures()
    [f] = run(g, [[pointing(0.5, 0.5), hand(0.8, 0.5)]])
    assert len(f["points"]) == 1  # the pointing hand's index fingertip, not the open palm's
    assert run(HudGestures(), [[hand(0.3, 0.5), hand(0.7, 0.5)]])[0]["points"] == []  # palms out: nothing hovers
    assert run(HudGestures(), [[hand(pose="fist")]])[0]["points"] == []


def test_a_held_pinch_reports_where_it_is_so_a_window_can_be_dragged():
    g = HudGestures()
    out = run(g, [[hand(0.4, 0.5, "relaxed")]] * 2 + [[hand(0.4, 0.5, "pinch")]] * 4 + [[hand(0.6, 0.5, "pinch")]] * 3
              + [[hand(0.6, 0.5, "relaxed")]] * 3)
    held = [f["pinches"] for f in out]
    assert held[0] == [] and held[-1] == []
    assert all(len(p) == 1 for p in held[4:9])
    assert held[8][0][0] > held[4][0][0] + 0.1  # it moved right with the hand
