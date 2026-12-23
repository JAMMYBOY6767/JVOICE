import asyncio

from jammyvoice.config.schema import HudConfig
from jammyvoice.holodeck import HoloError
from jammyvoice.hud.controller import CONFIRM_TEXT, HudController, clean_event, pack
from jammyvoice.tools.registry import Registry, Tool, ToolResult


class FakeServer:
    def __init__(self):
        self.sent, self.binary, self.started, self.ended = [], [], 0, 0

    async def start(self):
        self.started += 1

    def new_launch_code(self):
        return "code"

    def end_session(self):
        self.ended += 1

    async def send(self, msg):
        self.sent.append(msg)
        return True

    async def send_bytes(self, data):
        self.binary.append(data)
        return True


class FakeWindow:
    def __init__(self, fail=None):
        self.opened, self.closed, self.alive, self.fail = [], 0, True, fail

    def open(self, url, mode):
        if self.fail:
            raise self.fail
        self.opened.append((url, mode))

    def close(self):
        self.closed += 1
        self.alive = False

    def is_open(self):
        return self.alive

    def pids(self):
        return {4242}


class FakeHands:
    def __init__(self, running=False, fail=None):
        self.running, self.route, self.hud_sink, self.skip_pids = running, "pointer", None, set()
        self.fail, self.started, self.stopped = fail, 0, 0

    def start(self):
        if self.fail:
            from jammyvoice.tools.gesture import GestureError

            raise GestureError(self.fail)
        self.running = True
        self.started += 1

    def stop(self):
        self.running = False
        self.stopped += 1


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def make(hands=None, window=None, closer=None, registry=None):
    said = []
    clock = Clock()
    c = HudController(HudConfig(), FakeServer(), window or FakeWindow(), hands if hands is not None else FakeHands(),
                      said.append, registry=registry, closer=closer or (lambda keep, pids: ["notepad", "chrome"]),
                      watch_s=0.02, now=clock)
    return c, said, clock


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


async def test_open_starts_the_camera_and_takes_the_hands_and_close_gives_them_back():
    hands = FakeHands()
    c, _, _ = make(hands)
    assert await c.open() == "Hand camera on"
    assert c.is_open and hands.route == "hud" and hands.hud_sink is not None and hands.started == 1
    assert hands.skip_pids == {4242} and c.window.opened == [("http://127.0.0.1:8769/#code", "full")]
    assert await c.close() == "Hand camera off"
    assert hands.route == "pointer" and hands.hud_sink is None and hands.stopped == 1 and c.server.ended == 1
    assert await c.close() == "The hand camera isn't open"


async def test_already_running_hand_control_keeps_running_after_close():
    hands = FakeHands(running=True)
    hands.route = "desktop"
    c, _, _ = make(hands)
    await c.open()
    await c.close()
    assert hands.running and hands.stopped == 0 and hands.route == "desktop"


async def test_no_camera_means_no_window_left_behind_and_a_clear_reason():
    c, _, _ = make(FakeHands(fail="I can't see the Camo camera"))
    try:
        await c.open()
    except HoloError as e:
        assert "Camo" in e.message
    else:
        raise AssertionError("should have said why")
    assert not c.is_open and c.window.closed == 1 and c.hands.route == "pointer"


async def test_no_browser_is_a_clear_error():
    c, _, _ = make(window=FakeWindow(fail=HoloError("I need Edge, Brave or Chrome")))
    try:
        await c.open()
    except HoloError as e:
        assert "Brave" in e.message
    assert not c.is_open and c.hands.route == "pointer"


async def test_the_rival_is_closed_first():
    c, _, _ = make()
    order = []

    async def rival():
        order.append("holodeck closed")

    c.rival = rival
    await c.open()
    assert order == ["holodeck closed"]


async def test_closing_the_window_by_hand_closes_the_view():
    c, _, _ = make()
    await c.open()
    c.window.alive = False
    await asyncio.sleep(0.1)
    assert not c.is_open and c.hands.route == "pointer"


async def test_frames_go_to_the_page_as_one_binary_message():
    c, _, _ = make()
    await c.open()
    c._hud_frame({"hands": [[[0.1, 0.2]]], "events": [{"type": "tap", "x": 0.5, "y": 0.5}], "mirror": True}, b"JPEG")
    await settle()
    assert len(c.server.binary) == 1
    raw = c.server.binary[0]
    n = int.from_bytes(raw[:4], "big")
    import json

    head = json.loads(raw[4:4 + n])
    assert head["hands"] == [[[0.1, 0.2]]] and head["events"][0]["type"] == "tap" and raw[4 + n:] == b"JPEG"
    assert pack({"a": 1}, None)[4:].endswith(b'{"a":1}')
    await c.close()


async def test_events_are_kept_when_pictures_are_dropped():
    c, _, _ = make()
    await c.open()
    c._sending = True  # a send is still going
    c._hud_frame({"hands": [], "events": [{"type": "palms", "x": 0.5, "y": 0.5}]}, b"A")
    c._hud_frame({"hands": [], "events": []}, b"B")
    c._sending = False
    c._hud_frame({"hands": [], "events": [{"type": "tap", "x": 0.1, "y": 0.1}]}, b"C")
    await settle()
    import json

    raw = c.server.binary[0]
    head = json.loads(raw[4:4 + int.from_bytes(raw[:4], "big")])
    assert [e["type"] for e in head["events"]] == ["palms", "tap"] and raw.endswith(b"C")
    await c.close()


async def test_one_clap_only_asks_and_a_second_closes_everything():
    closed = []
    c, said, clock = make(closer=lambda keep, pids: closed.append((keep, pids)) or ["notepad", "chrome"])
    await c.open()
    c._hud_frame({"hands": [], "events": [{"type": "clap"}]}, None)
    await settle()
    assert closed == [] and {"type": "hud.confirm", "text": CONFIRM_TEXT} in c.server.sent and said == [CONFIRM_TEXT]
    clock.t += 2
    c._hud_frame({"hands": [], "events": [{"type": "clap"}]}, None)
    await asyncio.sleep(0.05)
    assert len(closed) == 1 and "explorer.exe" in closed[0][0] and 4242 in closed[0][1]
    assert any(m.get("text") == "Closing 2 apps: notepad, chrome" for m in c.server.sent)
    await c.close()


async def test_a_second_clap_too_late_asks_again_and_a_fist_cancels():
    closed = []
    c, _, clock = make(closer=lambda keep, pids: closed.append(1) or ["x"])
    await c.open()
    c._hud_frame({"hands": [], "events": [{"type": "clap"}]}, None)
    await settle()
    clock.t += 10  # too late
    c._hud_frame({"hands": [], "events": [{"type": "clap"}]}, None)
    await settle()
    assert closed == []  # asked again instead
    c._hud_frame({"hands": [], "events": [{"type": "fist"}]}, None)
    await settle()
    assert c._pending_until is None and c.server.sent[-1] == {"type": "hud.confirm", "text": ""}
    clock.t += 1
    c._hud_frame({"hands": [], "events": [{"type": "clap"}]}, None)
    await settle()
    assert closed == []  # after a cancel, a clap asks afresh
    await c.close()


async def test_nothing_to_close_says_so():
    c, said, _ = make(closer=lambda keep, pids: [])
    await c.open()
    assert await c.close_everything() == "There was nothing to close"
    await c.close()


def test_the_page_may_only_ask_for_known_tabs():
    assert clean_event({"type": "tab", "id": "news"}) == {"type": "tab", "id": "news"}
    assert clean_event({"type": "tab", "id": "../etc"}) is None
    assert clean_event({"type": "exit", "x": 1}) == {"type": "exit"}
    assert clean_event({"type": "clap"}) is None and clean_event("x") is None


def registry_with(**tools):
    reg = Registry()
    from jammyvoice.tools import args as A

    classes = {"news": A.News, "weather": A.Weather, "system_info": A.SystemInfo}
    for name, res in tools.items():
        async def run(x, res=res):
            return res

        reg.register(Tool(name, name, classes[name], run))
    return reg


async def test_tabs_fetch_from_the_normal_tools_and_are_cached():
    calls = []

    async def news_run(x):
        calls.append(1)
        return ToolResult(True, {"headlines": [{"title": "Big thing happened", "source": "BBC"}] * 9})

    from jammyvoice.tools import args as A

    reg = Registry()
    reg.register(Tool("news", "n", A.News, news_run))
    reg.register(Tool("system_info", "s", A.SystemInfo, lambda x: _ok({"cpu_percent": 12.4, "ram_percent": 50, "ram_total_gb": 12,
                                                                    "disk_percent": 70, "disk_free_gb": 100,
                                                                    "battery_percent": 80, "plugged_in": True})))
    c, _, clock = make(registry=reg)
    await c.open()
    c.on_page_event({"type": "tab", "id": "news"})
    await asyncio.sleep(0.05)
    data = [m for m in c.server.sent if m.get("type") == "hud.data"][0]
    assert data["id"] == "news" and len(data["rows"]) == 6 and data["rows"][0] == ["BBC", "Big thing happened"]
    c.on_page_event({"type": "tab", "id": "news"})
    await asyncio.sleep(0.05)
    assert len(calls) == 1  # five minutes of cache
    c.on_page_event({"type": "tab", "id": "pc"})
    await asyncio.sleep(0.05)
    pc = [m for m in c.server.sent if m.get("id") == "pc"][0]
    assert pc["rows"][0] == ["CPU", "12%", 12] and pc["rows"][-1] == ["Battery", "80%, charging", 80]
    await c.close()


async def _ok(d):
    return ToolResult(True, d)


async def test_a_failing_tab_says_so_instead_of_staying_blank():
    from jammyvoice.tools import args as A

    reg = Registry()
    reg.register(Tool("weather", "w", A.Weather, lambda x: _bad()))
    c, _, _ = make(registry=reg)
    await c.open()
    c.on_page_event({"type": "tab", "id": "weather"})
    await asyncio.sleep(0.05)
    msg = [m for m in c.server.sent if m.get("type") == "hud.data"][0]
    assert msg["rows"] == [] and msg["error"] == "I couldn't get the weather: no network"
    await c.close()


async def _bad():
    return ToolResult(False, {"error": "x"}, "I couldn't get the weather: no network, sir.")


async def test_the_view_asks_for_a_sharp_picture_and_gives_it_back():
    hands = FakeHands()
    hands.capture = (640, 480)
    c, _, _ = make(hands)
    await c.open()
    assert hands.capture == (1280, 720)
    await c.close()
    assert hands.capture == (640, 480)


async def test_it_opens_again_after_being_closed_even_by_the_page_or_the_window():
    c, _, _ = make()
    for how in ("close", "exit", "window"):
        assert await c.open() == "Hand camera on"
        if how == "close":
            await c.close()
        elif how == "exit":  # the Exit tab
            c.on_page_event({"type": "exit"})
        else:  # Alt+F4
            c.window.alive = False
        for _ in range(200):  # up to 2 s: a busy PC is slow to get round to it
            if not c.is_open and c.hands.hud_sink is None:
                break
            await asyncio.sleep(0.01)
        assert not c.is_open and c.hands.route == "pointer" and c.hands.hud_sink is None
        c.window.alive = True
    assert c.server.started == 1 and len(c.window.opened) == 3
    assert await c.open() == "Hand camera on"
    await c.close()
