"""The desktop app's state: Jarvis's events in, conversation and activity rows out. No window needed."""

import pytest
from PySide6.QtWidgets import QApplication

from jammyvoice.hub.state import HubState, tool_name


@pytest.fixture(scope="module", autouse=True)
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def hub():
    sent = []
    h = HubState(lambda m: sent.append(m) or True)
    h.sent = sent
    h.on_link(True)
    return h


def ev(h, kind, tid=None, **data):
    h.on_message({"type": "event", "event": kind, "turn_id": tid, "data": data, "ts": 0})


def test_a_turn_becomes_your_line_then_jarvis_filling_in(hub):
    ev(hub, "transcript", "t1", text="what's the weather")
    ev(hub, "say", "t1", text="Rain tomorrow, sir.")
    assert hub.chat.rows[-1]["live"] is True
    ev(hub, "say", "t1", text="Take a coat.")
    ev(hub, "turn_done", "t1", status="ok", latency_ms={"total": 2140})
    assert [(r["who"], r["text"], r["live"]) for r in hub.chat.rows] == [
        ("you", "what's the weather", False), ("jarvis", "Rain tomorrow, sir. Take a coat.", False)]
    assert hub.lastLatency == "2.1 s"
    assert hub.feed.rows[-1]["title"] == "Answered"


def test_actions_show_as_chips_and_in_the_feed(hub):
    ev(hub, "transcript", "t2", text="play my gym playlist")
    ev(hub, "action", "t2", tool="spotify_play", result="ok", detail="Playing gym")
    ev(hub, "action", "t2", tool="open_app", result="failed", detail="Not found")
    row = hub.chat.rows[-1]
    assert row["who"] == "jarvis" and row["chips"] == [{"label": "Spotify", "ok": True},
                                                       {"label": "Open app", "ok": False}]
    assert [r["ok"] for r in hub.feed.rows] == [True, False]


def test_a_greeting_without_turn_done_stops_being_live_when_idle(hub):
    ev(hub, "say", None, text="Good evening, sir.")
    assert hub.chat.rows[-1]["live"] is True
    ev(hub, "state", None, state="idle")
    assert hub.chat.rows[-1]["live"] is False


def test_confirm_shows_and_clears(hub):
    ev(hub, "state", "t3", state="confirming")
    ev(hub, "confirm", "t3", readback="Install OBS?")
    assert hub.confirmText == "Install OBS?"
    hub.answer(True)
    assert hub.sent[-1] == {"type": "answer", "yes": True}
    ev(hub, "state", "t3", state="thinking")
    assert hub.confirmText == ""


def test_history_replays_rows_without_changing_the_live_state(hub):
    hub.on_message({"type": "ready", "status": {"state": "idle"}})
    hub.on_message({"type": "history", "items": [
        {"event": "state", "turn_id": None, "data": {"state": "speaking"}, "ts": 0},
        {"event": "transcript", "turn_id": "h", "data": {"text": "hi"}, "ts": 0},
        {"event": "say", "turn_id": "h", "data": {"text": "Hello."}, "ts": 0}]})
    assert hub.state == "idle"
    assert [r["who"] for r in hub.chat.rows] == ["you", "jarvis"]
    assert hub.chat.rows[-1]["live"] is False


def test_reconnect_clears_rows_so_history_isnt_doubled(hub):
    ev(hub, "say", "x", text="One.")
    hub.on_link(False)
    assert hub.state == "offline" and not hub.linked
    hub.on_link(True)
    assert hub.chat.rows == [] and hub.feed.rows == []


def test_typing_while_offline_says_it_wasnt_sent():
    h = HubState(lambda m: False)
    assert h.submit("hello") is False
    assert "isn't connected" in h.chat.rows[-1]["text"]
    assert h.submit("   ") is False


def test_overview_fills_the_lists(hub):
    hub.on_message({"type": "overview", "integrations": [{"id": "spotify", "name": "Spotify", "ok": True,
                                                         "detail": "x"}],
                    "tasks": [{"kind": "timer", "text": "tea", "due": "2026-12-10T20:00:00+00:00"}],
                    "running": [], "permissions": [{"tool": "install_software", "class": "CONFIRM", "about": ""}],
                    "phones": ["iPhone"]})
    assert hub.integrations[0]["id"] == "spotify" and hub.tasks[0]["text"] == "tea"
    assert hub.phones == ["iPhone"] and hub.permissions[0]["class"] == "CONFIRM"


def test_levels_rise_at_once_and_fall_slowly(hub):
    hub.on_message({"type": "levels", "mic": 0.5, "out": 0.0})
    assert hub.micLevel == 0.5
    hub._fall()
    assert 0.4 < hub.micLevel < 0.5


def test_friendly_tool_names():
    assert tool_name("spotify_play") == "Spotify"
    assert tool_name("open_app") == "Open app"
    assert tool_name("something_new") == "Something new"


def test_a_refused_permission_change_shows_why_and_refreshes(hub):
    hub.setPermission("install_software", "SAFE")
    assert hub.sent[-1] == {"type": "set_permission", "tool": "install_software", "class": "SAFE"}
    hub.on_message({"type": "refused", "why": "install software always asks first", "for": "set_permission"})
    assert hub.notice == "Install software always asks first."
    assert hub.sent[-1] == {"type": "overview"}


def test_a_permission_change_lands_in_the_feed(hub):
    ev(hub, "permission", tool="close_app", old="CONFIRM", new="SAFE")
    assert "Close app now runs on its own" in hub.feed.rows[-1]["detail"]


def test_settings_reply_fills_the_page(hub):
    hub.on_message({"type": "settings", "speed": 1.2, "speak": True})
    assert hub.settings["speed"] == 1.2


def test_now_playing_card_and_optimistic_pause(hub):
    hub.on_message({"type": "now_playing", "title": "Midnight City", "artist": "M83", "playing": True,
                    "progress": 10, "duration": 243})
    assert hub.nowPlaying["title"] == "Midnight City" and "at" in hub.nowPlaying
    hub.media("play_pause")
    assert hub.sent[-1] == {"type": "media", "action": "play_pause"}
    assert hub.nowPlaying["playing"] is False and hub.nowPlaying["progress"] >= 10
    hub.on_message({"type": "now_playing"})
    assert hub.nowPlaying == {}


def test_it_says_warming_up_until_jarvis_is_there():
    h = HubState(lambda m: False)
    assert h.state == "starting" and not h.linked
    h.on_link(True)
    h.on_message({"type": "ready", "status": {"state": "idle"}})
    assert h.state == "idle"


def test_a_crash_stays_on_screen(hub):
    from jammyvoice.core.events import Event

    hub.on_core_event(Event("fatal", None, {"message": "no voice model"}))
    hub.on_link(False)
    hub.on_problem("Can't reach Jarvis yet. Trying again.")
    assert (hub.state, hub.problem) == ("error", "no voice model")


def test_a_lost_microphone_shows_even_if_it_went_before_the_window_came(hub):
    hub.on_message({"type": "history", "items": [{"event": "mic_lost", "turn_id": None, "data": {}, "ts": 0}]})
    assert hub.micLost
    ev(hub, "mic_restored")
    assert not hub.micLost


def test_the_line_under_the_orb_is_this_answer_only(hub):
    ev(hub, "say", "a", text="One.")
    ev(hub, "say", "a", text="Two.")
    assert hub.reply == "One. Two."
    ev(hub, "state", state="listening")
    assert hub.reply == ""
    ev(hub, "say", "b", text="Three.")
    assert hub.reply == "Three."


def test_weather_keeps_its_unit(hub):
    hub.on_message({"type": "weather", "place": "Lincoln", "now": 44, "unit": "fahrenheit"})
    assert hub.weather["unit"] == "fahrenheit" and "type" not in hub.weather


def test_when_something_opens_or_closes_it_asks_again_what_is_on():
    sent = []
    h = HubState(lambda m: sent.append(m) or True)
    ev(h, "open_changed")
    assert sent == [{"type": "overview"}]


def test_a_search_shows_while_it_runs_then_its_pages(hub):
    ev(hub, "transcript", "s1", text="build the suit")
    ev(hub, "tool", "s1", name="ask_web", status="running", query="iron man suit")
    assert hub.chat.rows[-1]["searches"] == [{"query": "iron man suit", "busy": True, "links": []}]
    ev(hub, "action", "s1", tool="ask_web", result="ok", detail="...", web={"query": "iron man suit", "links": [
        {"title": "Ironman-Suit", "url": "https://github.com/x/Ironman-Suit"}, {"title": "Bad", "url": "file:///C:/x.exe"},
        {"title": "Worse", "url": "javascript:alert(1)"}]})
    (s,) = hub.chat.rows[-1]["searches"]
    assert s["busy"] is False and [(x["title"], x["site"]) for x in s["links"]] == [("Ironman-Suit", "github.com")]


def test_a_search_that_failed_or_was_stopped_stops_saying_searching(hub):
    ev(hub, "tool", "s2", name="ask_web", status="running", query="a")
    ev(hub, "action", "s2", tool="ask_web", result="failed", detail="offline")
    ev(hub, "tool", "s2", name="ask_web", status="running", query="b")
    ev(hub, "turn_done", "s2", status="cancelled")
    assert [(s["query"], s["busy"]) for s in hub.chat.rows[-1]["searches"]] == [("a", False), ("b", False)]


def test_only_web_pages_are_opened(hub, monkeypatch):
    from jammyvoice.hub import state

    opened = []
    monkeypatch.setattr(state.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()) or True)
    for u in ("https://github.com/a/b", "file:///C:/Windows/notepad.exe", "ms-settings:", "https://bank.com@evil.com/",
              "javascript:1", "https://a b.com", ""):
        hub.openLink(u)
    assert opened == ["https://github.com/a/b"]
