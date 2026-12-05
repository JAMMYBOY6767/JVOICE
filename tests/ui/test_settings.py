
import pytest

pytest.importorskip("PySide6.QtWidgets")

MICS = ["Microphone Array (Realtek High Definition Audio)", "Microphone (Voicemod Virtual Audio Device (WDM))"]
SPEAKERS = ["Speaker/HP (Realtek High Definition Audio)"]


def make(app, **kw):
    from jammyvoice.ui.settings import SettingsWindow

    calls = []
    args = dict(
        inputs=MICS, outputs=SPEAKERS, current_input="Microphone Array", current_output=None,
        on_devices=lambda m, s: calls.append((m, s)), on_test_sound=lambda: calls.append("test"),
        level=lambda: 0.5, startup_on=False, on_startup=lambda on: True, on_edit_config=lambda: None,
    )
    args.update(kw)
    return SettingsWindow(**args), calls


def test_partial_config_name_selects_the_full_device(app):
    w, _ = make(app)
    assert w.mic.currentData() == MICS[0]
    assert w.speaker.currentText() == "System default" and w.speaker.currentData() is None


def test_unplugged_device_stays_listed(app):
    w, _ = make(app, current_output="USB Headset")
    assert w.speaker.currentText() == "USB Headset (not connected)"
    assert w.speaker.currentData() == "USB Headset"


def test_choosing_a_device_applies_both(app):
    w, calls = make(app)
    w.mic.setCurrentIndex(2)
    assert calls == [(MICS[1], None)]
    w.speaker.setCurrentIndex(1)
    assert calls[-1] == (MICS[1], SPEAKERS[0])
    assert "Saved" in w.status.text()


def test_save_error_is_shown(app):
    w, _ = make(app, on_devices=lambda m, s: "In use now, but not saved: locked")
    w.mic.setCurrentIndex(0)
    assert "not saved" in w.status.text()


def test_startup_failure_unticks(app):
    w, _ = make(app, on_startup=lambda on: False)
    w.startup.setChecked(True)
    assert not w.startup.isChecked() and "Couldn't" in w.status.text()


def test_home_town_saves_on_enter(app):
    got = []
    w, _ = make(app, home="Leeds", on_home=lambda t: got.append(t))
    assert w.home.text() == "Leeds"
    w.home.setText("  Manchester ")
    w.home.editingFinished.emit()
    w.home.editingFinished.emit()  # unchanged: not saved twice
    assert got == ["Manchester"] and "Manchester" in w.status.text()
    w.home.setText("")
    w.home.editingFinished.emit()
    assert got[-1] is None


def test_voice_speed_and_spoken_answers(app):
    from PySide6.QtTest import QTest

    speeds, speak = [], []
    w, _ = make(app, speed=1.0, on_speed=speeds.append, speak=True, on_speak=speak.append)
    assert w.speed_label.text() == "Normal"
    w.speed.setValue(125)
    assert w.speed_label.text() == "1.25×"
    QTest.qWait(450)  # applied once the slider settles
    assert speeds == [1.25]
    w.speak.setChecked(False)
    assert speak == [False] and "on screen only" in w.status.text()


def test_spotify_connect_reports_back(app):
    started = []
    w, _ = make(app, on_spotify=lambda cid, done: started.append((cid, done)))
    w.spotify_btn.click()
    assert started == [] and "client ID" in w.status.text()
    w.spotify_id.setText("abc123")
    w.spotify_btn.click()
    assert started[0][0] == "abc123" and not w.spotify_btn.isEnabled()
    started[0][1](None)  # signed in
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.processEvents()
    assert w.spotify_btn.isEnabled() and w.spotify_btn.text() == "Reconnect"


def test_spotify_mode_shows_the_right_controls_and_installs(app):
    modes, installs = [], []
    w, _ = make(app, spotify_control="spicetify", on_spotify_control=modes.append,
                on_install=lambda done: installs.append(done))
    w.show()
    assert w.install_btn.isVisible() and not w.spotify_id.isVisible()
    assert w.install_btn.text() == "Install in Spotify" and "Spicetify" in w.install_hint.text()
    w.install_btn.click()
    assert len(installs) == 1 and not w.install_btn.isEnabled() and "close and open" in w.status.text()
    installs[0]("Installed. Spotify restarted with JammyVoice in it.")
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.processEvents()
    assert w.install_btn.isEnabled() and w.install_btn.text() == "Reinstall in Spotify"
    w.spotify_mode.setCurrentIndex(w.spotify_mode.findData("web"))
    assert modes == ["web"] and w.spotify_id.isVisible() and not w.install_btn.isVisible()
    w.spotify_mode.setCurrentIndex(w.spotify_mode.findData("search"))
    assert modes == ["web", "search"] and w.search_hint.isVisible() and not w.spotify_btn.isVisible()
    w.close()


def test_failed_install_is_shown_as_an_error(app):
    w, _ = make(app, on_install=lambda done: done("Couldn't install it: Spicetify isn't installed"))
    w.install_btn.click()
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.processEvents()
    assert "Spicetify isn't installed" in w.status.text() and w.install_btn.text() == "Install in Spotify"


def test_forget_everything_needs_two_clicks(app):
    cleared = []
    w, _ = make(app, memory_count=3, on_forget_all=lambda: cleared.append(1))
    assert w.forget_btn.text() == "Forget all 3 memories"
    w.forget_btn.click()
    assert cleared == [] and "Click again" in w.forget_btn.text()
    w.forget_btn.click()
    assert cleared == [1] and w.forget_btn.text() == "Memory is empty" and "Forgotten" in w.status.text()


def test_hearing_choice_loads_then_confirms_or_reverts(app):
    asked = []
    w, _ = make(app, hearing="balanced", on_hearing=lambda mode, done: asked.append((mode, done)))
    assert w.hearing.currentData() == "balanced"
    w.hearing.setCurrentIndex(w.hearing.findData("accurate"))
    assert asked[0][0] == "accurate" and not w.hearing.isEnabled()
    asked[0][1]("couldn't load that speech model")
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.processEvents()
    assert w.hearing.isEnabled() and w.hearing.currentData() == "balanced" and "wasn't changed" in w.status.text()
