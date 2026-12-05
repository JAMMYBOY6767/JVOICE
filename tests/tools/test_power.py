import time

from jammyvoice.tools.power import PowerControl


def make():
    ran, slept = [], []
    return PowerControl(runner=ran.append, suspend=lambda: slept.append(1)), ran, slept


def test_shutdown_uses_windows_timer():
    p, ran, _ = make()
    p.schedule("shutdown")
    assert ran == [["shutdown", "/s", "/t", "10"]] and p.pending == "shutdown"


def test_power_cancel_runs_abort():
    p, ran, _ = make()
    p.schedule("restart")
    assert p.abort() == "restart"
    assert ran[-1] == ["shutdown", "/a"] and p.pending is None


def test_abort_with_nothing_pending():
    p, ran, _ = make()
    assert p.abort() is None and ran == []


def test_sleep_waits_then_suspends():
    p, ran, slept = make()
    p.schedule("sleep", seconds=0.05)
    time.sleep(0.2)
    assert slept == [1] and ran == []


def test_sleep_cancelled_never_suspends():
    p, _, slept = make()
    p.schedule("sleep", seconds=0.1)
    assert p.abort() == "sleep"
    time.sleep(0.25)
    assert slept == []
