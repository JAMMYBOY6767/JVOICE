"""The one window: it loads without a single QML complaint, folds into the orb and back, never hides a
question, and every launcher blade is something Jarvis does at once."""

import json
import re
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtQuick")
from PySide6.QtCore import QObject, QPointF  # noqa: E402

from jammyvoice.brain import fastpath  # noqa: E402
from jammyvoice.core.events import Event  # noqa: E402

QML = Path(__file__).parents[2] / "src" / "jammyvoice" / "hub" / "qml"


INFO = {"spotify_id": "abc", "spotify_connected": True, "ext_installed": False, "ext_connected": False,
        "redirect_uri": "http://127.0.0.1/x", "memory_count": 3,
        "mcp_servers": {"blender": {"command": ["uvx", "blender-mcp"], "tools": {"look": "SAFE"}}, "bad": {"url": "https://x.y"}}}
STATUS = [{"name": "blender", "status": "connected", "detail": "2 tools", "tools": [{"name": "look"}, {"name": "draw"}]},
          {"name": "bad", "status": "failed", "detail": "no answer"}]


class Focus:
    def __init__(self):
        self.log = []

    def foreground(self):
        return 77

    def take_focus(self, hwnd):
        self.log.append("take")

    def give_back(self, hwnd):
        self.log.append(("back", hwnd))


# Windows already used. If one is freed, the next can land on its memory, and now and then Qt then takes the
# new hub or look for the old and reads every value as undefined. Jarvis himself only ever makes one.
USED = []


@pytest.fixture
def wins(app):
    from jammyvoice.config.schema import UiConfig
    from jammyvoice.hub.advanced import Advanced
    from jammyvoice.hub.look import Look
    from jammyvoice.hub.state import HubState
    from jammyvoice.hub.vitals import Vitals
    from jammyvoice.hub.windows import Windows

    sent = []
    hub = HubState(lambda m: sent.append(m) or True, reduced_motion=True)
    w = Windows(hub, Vitals(lambda: {"cpu": 5, "memory": 50, "disk": 90, "free_gb": 9, "battery": -1, "charging": False}),
                Look(UiConfig(), lambda values: sent.append(("look", values)), on_motion=hub.set_reduced_motion),
                Advanced(read=lambda: dict(INFO), mcp_status=lambda: STATUS),
                on_mute=lambda on: sent.append(("mute", on)), focus=Focus())
    USED.append(w)
    w.sent = sent
    yield w
    assert w.qml_problems == []
    w.close()
    app.processEvents()
    w.dispose()
    assert w.qml_problems == []


def ev(w, kind, tid=None, **d):
    w.hub.on_message({"type": "event", "event": kind, "turn_id": tid, "data": d, "ts": 0})


def test_every_state_and_page_draws_without_complaint(wins, app):
    wins.showMain()
    wins.hub.on_link(True)
    wins.hub.on_message({"type": "weather", "place": "Lincoln", "now": 6, "low": 2, "high": 8, "rain_chance": None,
                         "sky_now": "clear", "unit": "celsius"})
    wins.hub.on_message({"type": "overview", "tasks": [{"kind": "timer", "text": None, "due": "2026-12-23T20:00:00+00:00"}],
                         "running": [{"id": "holodeck", "name": "Holodeck", "detail": "Open"}], "permissions": [],
                         "integrations": []})
    for st in ("idle", "listening", "followup", "thinking", "speaking", "confirming", "countdown", "muted"):
        ev(wins, "state", state=st)
        app.processEvents()
    ev(wins, "say", "t", text="Hello.")
    for page in (0, 1, 2, 3, 4, -1):
        wins.main.setProperty("page", page)
        app.processEvents()
    wins.hub.on_core_event(Event("fatal", None, {"message": "boom"}))
    app.processEvents()
    assert wins.hub.state == "error" and "boom" in wins.hub.problem


def test_only_one_of_them_shows_at_a_time(wins, app):
    wins.showMain()
    assert wins.main.isVisible() and not wins.compact.isVisible()
    wins.showCompact()
    assert wins.compact.isVisible() and not wins.main.isVisible()
    wins.showMain()
    assert wins.main.isVisible() and not wins.compact.isVisible()


def test_it_comes_back_the_way_it_was(wins, app):
    from PySide6.QtQuick import QQuickWindow

    V = QQuickWindow.Visibility
    for v in (V.FullScreen, V.Windowed, V.Maximized):
        wins.main.setVisibility(v)
        app.processEvents()
        wins.showCompact()
        app.processEvents()
        wins.showMain()
        app.processEvents()
        assert wins.main.visibility() == v


def test_closing_the_window_leaves_the_orb(wins, app):
    wins.showMain()
    wins.main.close()
    app.processEvents()
    assert wins.compact.isVisible() and not wins.main.isVisible()


def test_a_question_shows_even_when_everything_is_hidden(wins, app):
    wins.hub.on_link(True)
    wins.hideAll()
    ev(wins, "state", state="confirming")
    ev(wins, "confirm", readback="Restart the computer?")
    assert wins.compact.isVisible()


def test_a_question_closes_the_page_in_front_of_it(wins, app):
    wins.showMain()
    wins.hub.on_link(True)
    wins.main.setProperty("page", 3)
    ev(wins, "state", state="confirming")
    ev(wins, "confirm", readback="Restart the computer?")
    app.processEvents()
    assert wins.main.property("page") == -1


def test_a_question_behind_another_app_brings_the_orb_up_too(wins, app, monkeypatch):
    wins.showMain()
    wins.hub.on_link(True)
    app.processEvents()
    monkeypatch.setattr(type(wins.main), "isActive", lambda self: False)
    ev(wins, "state", state="confirming")
    ev(wins, "confirm", readback="Restart the computer?")
    assert wins.main.isVisible() and wins.compact.isVisible()
    ev(wins, "confirm_done")
    assert wins.main.isVisible() and not wins.compact.isVisible()


@pytest.mark.parametrize("lit", [False, True])
def test_a_click_on_each_blade_sends_its_own_line(wins, app, lit):
    import math

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    wins.main.resize(1366, 700)
    wins.main.setVisibility(wins.main.Visibility.Windowed)
    wins.hub.on_link(True)
    if lit:
        wins.hub.on_message({"type": "overview", "running": [{"id": b["id"], "name": "x"} for b in blades()]})
    app.processEvents()
    dial = wins.main.findChild(QObject, "launcher")
    p = dial.property
    for i, b in enumerate(blades()):
        a = math.radians(p("first") + (i + 0.5) * p("step"))
        r = (p("r1") + p("r2")) / 2
        at = dial.mapToScene(QPointF(p("cx") + r * math.cos(a), p("cy") + r * math.sin(a)))
        QTest.mouseClick(wins.main, Qt.LeftButton, Qt.NoModifier, QPoint(round(at.x()), round(at.y())))
        app.processEvents()
        assert wins.sent[-1] == {"type": "command", "text": b.get("off", b["say"]) if lit else b["say"]}


def test_typing_hands_the_keyboard_back_before_it_runs(wins, app):
    wins.hub.on_link(True)
    wins.showCompact()
    wins.openTyping()
    assert wins.type_box.isVisible()
    wins.submitTyped("   ")
    assert wins.type_box.isVisible()
    wins.submitTyped("type hello")
    assert not wins.type_box.isVisible() and wins._focus.log == ["take", ("back", 77)]
    assert wins.sent[-1] == {"type": "command", "text": "type hello"}


def blades() -> list[dict]:
    src = (QML / "Launcher.qml").read_text(encoding="utf-8")
    body = src[src.index("blades: [") + 8:src.index("]", src.index("blades: ["))] + "]"
    return json.loads(re.sub(r"(\w+): \"", r'"\1": "', body))


def test_each_blade_is_done_at_once_without_the_ai():
    want = {"holodeck": "holodeck", "hand_camera": "hand_hud", "hands": "hand_control", "news": "news",
            "map": "knowledge_view", "game": "game_start"}
    got = blades()
    assert {b["id"] for b in got} == want.keys()
    for b in got:
        assert fastpath.match(b["say"], {}).tool == want[b["id"]], b
        if "off" in b:
            assert fastpath.match(b["off"], {}).tool == want[b["id"]], b
            assert fastpath.match(b["off"], {}).args != fastpath.match(b["say"], {}).args


def test_vitals_only_reads_while_showing_and_survives_a_bad_reading(app):
    from jammyvoice.hub.vitals import Vitals

    n = []

    def bad():
        n.append(1)
        raise OSError

    v = Vitals(bad)
    v.run(True)
    v.run(False)
    assert n == [1] and v.now == {} and not v._timer.isActive()


def test_vitals_reads_this_pc():
    from jammyvoice.hub.vitals import read

    v = read()
    assert 0 < v["memory"] <= 100 and v["free_gb"] >= 0


def test_the_type_box_field_exists(wins):
    assert wins.type_box.findChild(QObject, "typeField") is not None


def find(item, test):
    for c in item.childItems():
        if test(c):
            return c
        hit = find(c, test)
        if hit is not None:
            return hit
    return None


def test_settings_tabs_live_in_the_one_window(wins, app):
    wins.hub.on_link(True)
    wins.showSettings()
    app.processEvents()
    assert wins.main.property("page") == 4 and {"type": "settings"} in wins.sent
    page = find(wins.main.contentItem(), lambda c: c.metaObject().className().startswith("SettingsPage"))
    for tab in ("general", "appearance", "health", "advanced"):
        page.setProperty("tab", tab)
        app.processEvents()
    advanced = find(page, lambda c: c.metaObject().className().startswith("AdvancedTab"))
    assert advanced.isVisible() and advanced.property("contentHeight") > advanced.height() > 100  # it scrolls
    assert advanced.width() < wins.main.width()
    advanced.setProperty("opened", "blender")
    app.processEvents()


def test_every_theme_draws_and_the_original_comes_back_exactly(wins, app):
    wins.showMain()
    look = wins.look
    before = wins.main.property("color").name()
    assert before == "#02050e"
    for t in look.themes:
        look.setTheme(t["id"])
        app.processEvents()
        # QML's sum and Python's (the title bar) agree, give or take rounding
        a, b = wins.main.property("color"), look.caption()
        assert all(abs(x - int(b[i:i + 2], 16)) <= 2 for x, i in ((a.red(), 1), (a.green(), 3), (a.blue(), 5))), t
    look.setBackdrop("black")
    app.processEvents()
    assert wins.main.property("color").name() == "#000000" == look.caption()
    look.reset()
    app.processEvents()
    assert wins.main.property("color").name() == before


def test_a_typed_code_gives_exactly_that_colour(wins, app):
    wins.hub.on_link(True)
    wins.showSettings()
    page = find(wins.main.contentItem(), lambda c: c.metaObject().className().startswith("SettingsPage"))
    page.setProperty("tab", "appearance")
    app.processEvents()
    box = find(page, lambda c: c.metaObject().className().startswith("ColourCode"))
    assert box.property("text") == "#5CC8FF"

    def enter(text):
        box.setProperty("text", text)
        box.editingFinished.emit()
        app.processEvents()

    enter("e07a5f")
    assert wins.look.accent == box.property("text") == "#E07A5F" and box.property("wrong") is False
    enter("nonsense")
    assert box.property("wrong") is True and wins.look.accent == "#E07A5F"
    wins.look.setTheme("arc")
    app.processEvents()
    assert box.property("text") == "#5CC8FF" and box.property("wrong") is False


def test_asking_jarvis_recolours_the_real_window(wins, app):
    """From the assistant's thread, over the bridge, to the pixels."""
    import threading
    import time

    from PySide6.QtCore import Qt

    from jammyvoice.ui.bridge import Bridge

    wins.showMain()
    bridge = Bridge()
    bridge.lookRequested.connect(wins.look.apply, Qt.ConnectionType.QueuedConnection)
    t = threading.Thread(target=lambda: bridge.lookRequested.emit({"main_colour": "#FF5A5A", "second_colour": "#1FAF4E"}))
    t.start()
    t.join()
    end = time.time() + 2
    while wins.look.accent != "#FF5A5A" and time.time() < end:
        app.processEvents()
    app.processEvents()
    assert (wins.look.accent, wins.look.frame) == ("#FF5A5A", "#1FAF4E")
    c = wins.main.property("color")
    assert c.green() > c.blue()  # the background went green too


def test_the_health_check_button_shows_when_nvidia_is_down_and_finds_out_why(wins, app):
    import time

    from jammyvoice.core.doctor import Finding
    from jammyvoice.core.events import Event

    answers = [[Finding("Settings", True, "config.yaml"), Finding("Thinking", False, "NVIDIA is down", "Try later.")],
               [Finding("Thinking", True, "Questions: big")]]
    wins.health._check = lambda: answers.pop(0)
    wins.health.healthy.connect(wins.hub.brain_is_back)
    wins.hub.on_link(True)
    ev(wins, "state", state="idle")
    wins.showMain()

    def button():
        app.processEvents()
        return find(wins.main.contentItem(), lambda c: c.property("text") == "Check what's wrong")

    def wait():
        end = time.time() + 3
        while wins.health.running and time.time() < end:
            app.processEvents()

    assert not button().isVisible()
    wins.hub.on_core_event(Event("brain", "t", {"ok": False}))
    assert button().isVisible()
    button().clicked.emit()
    wait()
    assert wins.main.property("page") == 4
    assert [r["what"] for r in wins.health.rows] == ["NVIDIA is down", "config.yaml"]  # the problem first
    assert wins.health.summary == "1 problem found." and wins.hub.brainDown
    wins.health.run()
    wait()
    assert wins.health.ok and not wins.hub.brainDown


def test_the_button_is_there_when_jarvis_has_crashed(wins, app):
    from jammyvoice.core.events import Event

    wins.showMain()
    wins.hub.on_core_event(Event("fatal", None, {"message": "It broke."}))
    app.processEvents()
    assert find(wins.main.contentItem(), lambda c: c.property("text") == "Check what's wrong").isVisible()


def test_a_check_that_breaks_still_says_something(app):
    import time

    from jammyvoice.hub.health import Health

    h = Health(lambda: 1 / 0)
    h.run()
    end = time.time() + 3
    while h.running and time.time() < end:
        app.processEvents()
    assert not h.ok and h.rows[0]["fix"]
