from jammyvoice.core.pttgate import PttGate


class Rig:
    def __init__(self):
        self.log: list[str] = []
        self.timers: list = []
        self.gate = PttGate(lambda: self.log.append("start"), lambda: self.log.append("stop"),
                            lambda: self.log.append("cancel"), timer=lambda d, fn: self.timers.append(fn))

    def time_passes(self):
        for fn in self.timers:
            fn()
        self.timers.clear()


def test_held_alone_talks():
    r = Rig()
    r.gate.key_down()
    assert r.log == []  # not yet: could still be Ctrl+C
    r.time_passes()
    r.gate.key_up()
    assert r.log == ["start", "stop"]


def test_ctrl_c_never_starts():
    r = Rig()
    r.gate.key_down()
    r.gate.other_key()  # C
    r.time_passes()
    r.gate.key_up()
    assert r.log == []


def test_slow_ctrl_v_drops_what_started():
    r = Rig()
    r.gate.key_down()
    r.time_passes()
    r.gate.other_key()  # V after holding a while
    r.gate.key_up()
    assert r.log == ["start", "cancel"]


def test_a_quick_tap_does_nothing():
    r = Rig()
    r.gate.key_down()
    r.gate.key_up()
    r.time_passes()  # the old timer must not start a recording after release
    assert r.log == []


def test_auto_repeat_and_a_stale_timer_are_ignored():
    r = Rig()
    r.gate.key_down()
    r.gate.key_down()
    r.gate.key_down()
    assert len(r.timers) == 1
    r.gate.key_up()
    r.gate.key_down()  # pressed again before the first timer ran
    r.time_passes()
    assert r.log == ["start"]  # once, from the second press


def test_other_keys_without_ctrl_held_do_nothing():
    r = Rig()
    r.gate.other_key()
    r.gate.key_up()
    assert r.log == []


def test_right_ctrl_is_not_left_ctrl():
    from jammyvoice.core.hotkeys import ptt_matcher

    is_ptt = ptt_matcher("right ctrl", (57629, 29, 57373))  # what the library gives: 29 is left Ctrl too
    assert is_ptt("right ctrl", 29) and not is_ptt("ctrl", 29) and not is_ptt("c", 46)


def test_unsided_key_still_matches_by_scan_code():
    from jammyvoice.core.hotkeys import ptt_matcher

    is_ptt = ptt_matcher("f9", (67,))
    assert is_ptt("f9", 67) and is_ptt(None, 67) and not is_ptt("f10", 68)


def test_plain_ctrl_means_either_ctrl():
    from jammyvoice.core.hotkeys import ptt_matcher

    is_ptt = ptt_matcher("ctrl", (29, 57629, 57373))
    assert is_ptt("ctrl", 29) and is_ptt("right ctrl", 29) and not is_ptt("c", 46)
