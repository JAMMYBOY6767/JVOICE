"""Jarvis's one tray icon: the dial in miniature, plus the few things you need without talking."""

from collections.abc import Callable

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from jammyvoice.ui.icon import ACCENT, SIGNAL, dial_icon

STATE_WORDS = {
    "offline": "Not connected", "starting": "Warming up", "idle": "Standing by", "listening": "Listening",
    "followup": "Still listening", "thinking": "Thinking", "speaking": "Speaking",
    "confirming": "Waiting for yes or no", "countdown": "Counting down", "muted": "Muted", "error": "Can't start",
}


class Tray:
    def __init__(self, *, on_open: Callable[[], None], on_compact: Callable[[], None], on_hide: Callable[[], None],
                 on_stop: Callable[[], None], on_mute: Callable[[bool], None], on_settings: Callable[[], None],
                 on_edit_config: Callable[[], None], on_logs: Callable[[], None], on_quit: Callable[[], None],
                 on_startup: Callable[[bool], None], startup_on: bool = False):
        self._icons = {"normal": dial_icon(ACCENT), "alert": dial_icon(SIGNAL)}
        self.icon = QSystemTrayIcon(self._icons["normal"])
        self.icon.setToolTip("Jarvis: Warming up")
        menu = QMenu()

        def item(text: str, fn, checkable: bool = False) -> QAction:
            a = QAction(text, menu, checkable=checkable)
            a.triggered.connect((lambda on: fn(on)) if checkable else (lambda *_: fn()))
            menu.addAction(a)
            return a

        item("Open Jarvis", on_open)
        item("Compact orb", on_compact)
        item("Hide everything", on_hide)
        menu.addSeparator()
        self.mute_action = item("Mute microphone", on_mute, checkable=True)
        self.stop_action = item("Stop what Jarvis is doing", on_stop)
        menu.addSeparator()
        self.startup_action = item("Start with Windows", on_startup, checkable=True)
        self.startup_action.setChecked(startup_on)
        item("Full settings…", on_settings)
        item("Edit config file", on_edit_config)
        item("Open logs folder", on_logs)
        menu.addSeparator()
        item("Quit Jarvis", on_quit)
        self._menu = menu  # keep a reference: Qt doesn't own it
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(
            lambda reason: on_open() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def set_state(self, state: str, mic_lost: bool = False, tutorial: str = "") -> None:
        word = "No microphone" if mic_lost and state != "error" else STATE_WORDS.get(state, state)
        self.icon.setToolTip(f"Jarvis: {word}" + (" (tutorial mode: watching your screen)" if tutorial else ""))
        self.icon.setIcon(self._icons["alert" if mic_lost or state in ("muted", "error") else "normal"])
        self.mute_action.setChecked(state == "muted")
