"""Tray icon: the same dial in miniature, plus the few things you need without talking."""

from collections.abc import Callable

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from jammyvoice.ui.icon import BRASS, SIGNAL, dial_icon

STATE_WORDS = {
    "starting": "Warming up", "idle": "Standing by", "listening": "Listening", "followup": "Still listening",
    "thinking": "Thinking", "speaking": "Speaking", "confirming": "Waiting for yes or no",
    "countdown": "Counting down", "muted": "Muted", "error": "Can't start",
}


class Tray:
    def __init__(self, *, on_toggle_overlay: Callable[[], None], on_mute: Callable[[bool], None],
                 on_settings: Callable[[], None], on_edit_config: Callable[[], None], on_logs: Callable[[], None], on_quit: Callable[[], None],
                 on_startup: Callable[[bool], None] | None = None, startup_on: bool = False,
                 on_open_app: Callable[[], None] | None = None):
        self._icons = {"normal": dial_icon(BRASS), "alert": dial_icon(SIGNAL)}
        self.icon = QSystemTrayIcon(self._icons["normal"])
        self.icon.setToolTip("JammyVoice: Warming up")
        menu = QMenu()
        self.show_action = QAction("Hide overlay", menu)
        self.show_action.triggered.connect(on_toggle_overlay)
        self.mute_action = QAction("Mute microphone", menu, checkable=True)
        self.mute_action.triggered.connect(on_mute)
        settings = QAction("Settings…", menu)
        settings.triggered.connect(on_settings)
        edit_config = QAction("Edit config file", menu)
        edit_config.triggered.connect(on_edit_config)
        self.startup_action = QAction("Start with Windows", menu, checkable=True)
        self.startup_action.setChecked(startup_on)
        if on_startup is not None:
            self.startup_action.triggered.connect(on_startup)
        logs = QAction("Open logs folder", menu)
        logs.triggered.connect(on_logs)
        quit_ = QAction("Quit JammyVoice", menu)
        quit_.triggered.connect(on_quit)
        if on_open_app is not None:
            open_app = QAction("Open Jarvis app", menu)
            open_app.triggered.connect(on_open_app)
            menu.addAction(open_app)
            menu.addSeparator()
        for a in (self.show_action, self.mute_action):
            menu.addAction(a)
        menu.addSeparator()
        if on_startup is not None:
            menu.addAction(self.startup_action)
        menu.addAction(settings)
        menu.addAction(edit_config)
        menu.addAction(logs)
        menu.addSeparator()
        menu.addAction(quit_)
        self._menu = menu  # keep a reference: Qt doesn't own it
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(
            lambda reason: on_toggle_overlay() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def set_state(self, state: str, notice: str = "", tutorial: str = "") -> None:
        word = "No microphone" if notice and state != "error" else STATE_WORDS.get(state, state)
        self.icon.setToolTip(f"JammyVoice: {word}" + (" (tutorial mode: watching your screen)" if tutorial else ""))
        alert = bool(notice) or state in ("muted", "error")
        self.icon.setIcon(self._icons["alert" if alert else "normal"])
        self.mute_action.setChecked(state == "muted")

    def set_overlay_visible(self, visible: bool) -> None:
        self.show_action.setText("Hide overlay" if visible else "Show overlay")
