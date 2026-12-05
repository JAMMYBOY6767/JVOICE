import pytest

from jammyvoice.core.events import Event

QtCore = pytest.importorskip("PySide6.QtCore")


@pytest.fixture
def bridge(app):
    from jammyvoice.ui.bridge import Bridge

    return Bridge()


def test_state_event_sets_state(bridge):
    bridge.apply(Event("state", None, {"state": "speaking"}))
    assert bridge.state == "speaking"


def test_new_listen_clears_the_last_exchange(bridge):
    bridge.apply(Event("transcript", None, {"text": "volume to thirty"}))
    bridge.apply(Event("say", None, {"text": "Volume at 30, sir."}))
    bridge.apply(Event("state", None, {"state": "listening"}))
    assert bridge.heard == "" and bridge.reply == ""


def test_reply_sentences_join(bridge):
    bridge.apply(Event("say", None, {"text": "One."}))
    bridge.apply(Event("say", None, {"text": "Two."}))
    assert bridge.reply == "One. Two."


def test_actions_cap_at_six_newest_first(bridge):
    for i in range(8):
        bridge.apply(Event("action", None, {"tool": "volume_set", "result": "ok", "detail": f"Volume at {i}, sir."}))
    acts = bridge.actions
    assert len(acts) == 6 and acts[0]["detail"] == "Volume at 7, sir."
    assert acts[0]["ok"] is True and acts[0]["time"]


def test_failed_action_marked(bridge):
    bridge.apply(Event("action", None, {"tool": "open_app", "result": "denied", "detail": "not allowed"}))
    assert bridge.actions[0]["ok"] is False


def test_levels_throttled_to_30hz(bridge):
    seen = []
    bridge.micLevelChanged.connect(lambda: seen.append(bridge.micLevel))
    t = 0.0
    for i in range(100):  # 100 updates in 1 s
        bridge.feed_levels(0.003 * 1.03 ** i, 0.0, now=t)  # always a new meter value
        t += 0.01
    assert 25 <= len(seen) <= 31


def test_mic_lost_shows_notice(bridge):
    bridge.apply(Event("mic_lost", None, {"error": "x"}))
    assert "microphone" in bridge.notice.lower()
    bridge.apply(Event("mic_restored", None, {}))
    assert bridge.notice == ""


def test_stop_calls_back(bridge):
    hits = []
    bridge.on_stop = lambda: hits.append(1)
    bridge.stop()
    assert hits == [1]


def test_meter_scale():
    from jammyvoice.ui.bridge import meter

    assert meter(0.0) == 0.0 and meter(1e-4) == 0.0  # silence floor
    assert meter(1.0) == 1.0  # clipped at the top
    assert 0.3 < meter(0.02) < 0.7  # normal speech sits mid-scale


def test_confirm_text_and_buttons(bridge):
    hits = []
    bridge.on_confirm = hits.append
    bridge.apply(Event("confirm", None, {"readback": "Restarting in 10 seconds, sir."}))
    bridge.apply(Event("state", None, {"state": "confirming"}))
    assert bridge.confirmText.startswith("Restarting")
    bridge.confirm(True)
    assert hits == [True]
    bridge.apply(Event("confirm_done", None, {"ok": True}))
    assert bridge.confirmText == ""


def test_text_box_slots(bridge):
    sent, closed, opened = [], [], []
    bridge.on_submit = sent.append
    bridge.on_typing_closed = closed.append
    bridge.typeRequested.connect(lambda: opened.append(1))
    bridge.submitText("   ")
    bridge.submitText("what's the weather")
    bridge.closeTyping(True)
    bridge.openTyping()
    assert sent == ["what's the weather"] and closed == [True] and opened == [1]


def test_tutorial_sign_follows_the_event(bridge):
    bridge.apply(Event("tutorial", None, {"goal": "install OBS"}))
    assert bridge.tutorial == "install OBS"
    bridge.apply(Event("tutorial", None, {"goal": ""}))
    assert bridge.tutorial == ""


def test_tray_tooltip_says_tutorial_mode(app):
    from jammyvoice.ui.tray import Tray

    t = Tray(on_toggle_overlay=lambda: None, on_mute=lambda on: None, on_settings=lambda: None,
             on_edit_config=lambda: None, on_logs=lambda: None, on_quit=lambda: None)
    t.set_state("idle", "", "install OBS")
    assert "tutorial mode" in t.icon.toolTip()
    t.set_state("idle")
    assert "tutorial" not in t.icon.toolTip()
