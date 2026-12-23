import asyncio

import pytest

from jammyvoice.config.schema import HolodeckConfig
from jammyvoice.holodeck import HoloError
from jammyvoice.holodeck.controller import HolodeckController


class FakeServer:
    def __init__(self):
        self.sent, self.ended, self.codes, self.started = [], 0, 0, 0
        self.connected = True

    async def start(self):
        self.started += 1

    async def aclose(self):
        pass

    def new_launch_code(self):
        self.codes += 1
        return f"code{self.codes}"

    def end_session(self):
        self.ended += 1

    async def send(self, msg):
        self.sent.append(msg)
        return True


class FakeWindow:
    def __init__(self, fail=None):
        self.opened, self.closed, self.fail, self.open_now = [], 0, fail, False

    def open(self, url, mode):
        if self.fail:
            raise HoloError(self.fail)
        self.opened.append((url, mode))
        self.open_now = True

    def close(self):
        self.closed += 1
        self.open_now = False

    def is_open(self):
        return self.open_now

    def pids(self):
        return {9} if self.open_now else set()


class FakeHands:
    def __init__(self, running=False, fail=None):
        self.running, self.route, self.fail = running, "desktop", fail
        self.started = self.stopped = 0
        self.skip_pids = set()
        self.holo_sink = None

    def start(self):
        if self.fail:
            from jammyvoice.tools.gesture import GestureError
            raise GestureError(self.fail)
        self.running = True
        self.started += 1
        return "Integrated Camera"

    def stop(self):
        self.running = False
        self.stopped += 1


def make(window=None, hands=None):
    notices = []
    c = HolodeckController(HolodeckConfig(), None, FakeServer(), window or FakeWindow(), hands,
                           say_notice=notices.append, watch_s=0.05)
    c.notices = notices
    return c


async def test_activate_opens_window_with_code():
    c = make()
    line = await c.activate()
    assert line == "Holodeck online"
    assert c.window.opened == [("http://127.0.0.1:8768/#code1", "full")]
    assert c.is_open and c.server.started == 1
    await c.close()


async def test_close_restores_hand_state():
    hands = FakeHands(running=False)
    c = make(hands=hands)
    await c.activate()
    assert hands.running and hands.route == "holodeck" and hands.skip_pids == {9}
    assert await c.close() == "Holodeck closed"
    assert not hands.running and hands.route == "desktop" and hands.stopped == 1


async def test_close_keeps_hands_on_when_they_were_on():
    hands = FakeHands(running=True)
    c = make(hands=hands)
    await c.activate()
    await c.close()
    assert hands.running and hands.route == "desktop" and hands.started == 0


async def test_close_ends_the_session():
    c = make()
    await c.activate()
    await c.close()
    assert c.server.ended == 1 and c.window.closed == 1 and not c.is_open


async def test_window_closed_by_hand_counts_as_close():
    hands = FakeHands(running=True)
    c = make(hands=hands)
    await c.activate()
    c.window.open_now = False  # Alt+F4
    for _ in range(40):
        if not c.is_open:
            break
        await asyncio.sleep(0.02)
    assert not c.is_open and hands.route == "desktop" and c.server.ended == 1


async def test_no_browser_message():
    c = make(window=FakeWindow(fail="I need Edge, Brave or Chrome to open the Holodeck, and none is installed"))
    try:
        await c.activate()
    except HoloError as e:
        assert "none is installed" in e.message
    else:
        raise AssertionError("should have raised")
    assert not c.is_open


async def test_activate_without_camera_still_opens():
    c = make(hands=FakeHands(fail="I can't find a camera called Camo"))
    assert await c.activate() == "Holodeck online"
    assert c.is_open
    assert c.notices == ["Hands are off: I can't find a camera called Camo"]
    await c.close()


async def test_hybrid_reopens_in_a_window():
    c = make()
    await c.activate()
    assert await c.set_mode("hybrid") == "Holodeck in a window"
    assert c.window.opened[-1] == ("http://127.0.0.1:8768/#code2", "hybrid")
    await c.close()


async def test_page_events_update_state():
    c = make()
    await c.activate()
    c.on_page_event({"type": "loaded", "id": "test", "parts": ["Base", "Fan"]})
    c.on_page_event({"type": "selected", "part": "Fan"})
    assert c.state["parts"] == ["Base", "Fan"] and c.state["selected"] == "Fan" and c.state["object"] == "test"
    await c.close()


async def test_tool_lines():
    from jammyvoice.holodeck.tool import register_holodeck
    from jammyvoice.tools import args as A
    from jammyvoice.tools.registry import Registry

    reg = Registry()
    c = make(hands=FakeHands(fail="I can't find a camera called Camo"))
    notices = c.notices  # the controller's notice list is the tool's
    register_holodeck(reg, c, "sir", notices)
    res = await reg.get("holodeck").run(A.Holodeck(action="activate"))
    assert res.ok and res.say == "Holodeck online, sir. Hands are off: I can't find a camera called Camo."
    res = await reg.get("holodeck").run(A.Holodeck(action="close"))
    assert res.say == "Holodeck closed, sir."

    bad = make(window=FakeWindow(fail="I need Edge, Brave or Chrome to open the Holodeck, and none is installed"))
    reg2 = Registry()
    register_holodeck(reg2, bad, "sir", bad.notices)
    res = await reg2.get("holodeck").run(A.Holodeck(action="activate"))
    assert not res.ok and res.say == "I need Edge, Brave or Chrome to open the Holodeck, and none is installed, sir."


async def test_hand_frames_reach_the_page():
    hands = FakeHands(running=True)
    c = make(hands=hands)
    await c.activate()
    hands.holo_sink({"hands": [{"x": 0.5, "y": 0.5, "pinch": False, "roll": 0}], "gesture": None})
    for _ in range(20):
        if any(m.get("type") == "hands" for m in c.server.sent):
            break
        await asyncio.sleep(0.01)
    assert any(m["type"] == "hands" and m["hands"][0]["x"] == 0.5 for m in c.server.sent)
    await c.close()
    assert hands.holo_sink is None


async def test_hands_action_switches_route():
    from jammyvoice.tools import args as A

    hands = FakeHands(running=True)
    c = make(hands=hands)
    await c.activate()
    assert await c.handle(A.Holodeck(action="hands", target="desktop")) == "Hands on the desktop"
    assert hands.route == "desktop"
    assert await c.handle(A.Holodeck(action="hands", target="holodeck")) == "Hands in the Holodeck"
    assert hands.route == "holodeck"
    await c.close()


async def test_recalibrate_saves_the_box(tmp_path):
    from jammyvoice.config.schema import HolodeckConfig

    (tmp_path / "config.yaml").write_bytes(b"brain:\r\n  address: sir\r\n")
    hands = FakeHands(running=True)
    hands.record = lambda seconds: [(0.3, 0.3), (0.7, 0.6), (0.5, 0.5)]
    c = HolodeckController(HolodeckConfig(), tmp_path, FakeServer(), FakeWindow(), hands, say_notice=lambda t: None,
                           watch_s=0.05)
    await c.activate()
    assert await c.recalibrate() == "Calibrated"
    assert hands.holo_box == pytest.approx((0.25, 0.25, 0.75, 0.65))
    text = (tmp_path / "config.yaml").read_bytes()
    assert b"holodeck:\r\n  calibration: [0.25, 0.25, 0.75, 0.65]" in text and b"brain:\r\n  address: sir" in text
    hands.record = lambda seconds: [(0.5, 0.5)] * 5
    assert await c.recalibrate() == "I didn't see your hand move. Try again and sweep it around"
    await c.close()


def test_saved_calibration_is_used():
    hands = FakeHands()
    HolodeckController(HolodeckConfig(calibration=[0.1, 0.2, 0.9, 0.8]), None, FakeServer(), FakeWindow(), hands,
                       say_notice=lambda t: None)
    assert hands.holo_box == (0.1, 0.2, 0.9, 0.8)


async def test_page_ready_gets_the_mode():
    c = make()
    await c.activate()
    await c.set_mode("hybrid")
    c.on_page_event({"type": "ready"})
    for _ in range(20):
        if {"type": "mode", "mode": "hybrid"} in c.server.sent:
            break
        await asyncio.sleep(0.01)
    assert {"type": "mode", "mode": "hybrid"} in c.server.sent
    await c.close()


async def test_back_to_jarvis_closes_it():
    from jammyvoice.holodeck.server import clean_event

    c = make()
    await c.activate()
    c.on_page_event(clean_event({"type": "exit"}))
    for _ in range(20):
        if not c.is_open:
            break
        await asyncio.sleep(0.01)
    assert not c.is_open
