import pytest

pytest.importorskip("PySide6.QtWidgets")


def test_meter_scale():
    from jammyvoice.ui.bridge import meter

    assert meter(0.0) == 0.0 and meter(1e-4) == 0.0  # silence floor
    assert meter(1.0) == 1.0  # clipped at the top
    assert 0.3 < meter(0.02) < 0.7  # normal speech sits mid-scale


def tray(**over):
    from jammyvoice.ui.tray import Tray

    calls = dict.fromkeys(("on_open", "on_compact", "on_hide", "on_stop", "on_settings", "on_edit_config", "on_logs",
                           "on_quit"), lambda: None)
    return Tray(**{**calls, "on_mute": lambda on: None, "on_startup": lambda on: None, **over})


def test_tray_tooltip_says_tutorial_mode(app):
    t = tray()
    t.set_state("idle", False, "install OBS")
    assert "tutorial mode" in t.icon.toolTip()
    t.set_state("idle")
    assert "tutorial" not in t.icon.toolTip()


def test_tray_items_do_their_thing_and_follow_the_microphone(app):
    did = []
    t = tray(on_open=lambda: did.append("open"), on_mute=did.append, on_quit=lambda: did.append("quit"))
    by = {a.text(): a for a in t._menu.actions()}
    by["Open Jarvis"].trigger()
    by["Mute microphone"].trigger()
    by["Quit Jarvis"].trigger()
    assert did == ["open", True, "quit"]
    t.set_state("idle")
    assert not t.mute_action.isChecked()
    t.set_state("muted")
    assert t.mute_action.isChecked() and "Muted" in t.icon.toolTip()
    t.set_state("idle", mic_lost=True)
    assert "No microphone" in t.icon.toolTip()
