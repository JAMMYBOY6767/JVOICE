"""Tray icon: the same dial in miniature, plus the few things you need without talking."""

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

BRASS, RULE, SIGNAL, NIGHT = "#E8B65A", "#26344D", "#F0544F", "#0E1626"

STATE_WORDS = {
    "starting": "Warming up", "idle": "Standing by", "listening": "Listening", "followup": "Still listening",
    "thinking": "Thinking", "speaking": "Speaking", "confirming": "Waiting for yes or no",
    "countdown": "Counting down", "muted": "Muted", "error": "Can't start",
}


def dial_icon(accent: str = BRASS) -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = size / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(NIGHT))
        p.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
        pen = QPen(QColor(accent))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        for i in range(12):  # the majors only; minors vanish at tray size
            a = math.radians(i * 30)
            pen.setWidthF(max(1.2, size / 14))
            p.setPen(pen)
            r1, r2 = size * 0.30, size * 0.44
            p.drawLine(QPointF(c + r1 * math.sin(a), c - r1 * math.cos(a)),
                       QPointF(c + r2 * math.sin(a), c - r2 * math.cos(a)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent))
        d = max(2.0, size * 0.16)
        p.drawEllipse(QRectF(c - d / 2, c - d / 2, d, d))
        p.end()
        icon.addPixmap(pm)
    return icon


class Tray:
    def __init__(self, *, on_toggle_overlay: Callable[[], None], on_mute: Callable[[bool], None],
                 on_settings: Callable[[], None], on_logs: Callable[[], None], on_quit: Callable[[], None]):
        self._icons = {"normal": dial_icon(BRASS), "alert": dial_icon(SIGNAL)}
        self.icon = QSystemTrayIcon(self._icons["normal"])
        self.icon.setToolTip("JammyVoice: Warming up")
        menu = QMenu()
        self.show_action = QAction("Hide overlay", menu)
        self.show_action.triggered.connect(on_toggle_overlay)
        self.mute_action = QAction("Mute microphone", menu, checkable=True)
        self.mute_action.triggered.connect(on_mute)
        settings = QAction("Open settings", menu)
        settings.triggered.connect(on_settings)
        logs = QAction("Open logs folder", menu)
        logs.triggered.connect(on_logs)
        quit_ = QAction("Quit JammyVoice", menu)
        quit_.triggered.connect(on_quit)
        for a in (self.show_action, self.mute_action):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(settings)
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

    def set_state(self, state: str, notice: str = "") -> None:
        word = "No microphone" if notice and state != "error" else STATE_WORDS.get(state, state)
        self.icon.setToolTip(f"JammyVoice: {word}")
        alert = bool(notice) or state in ("muted", "error")
        self.icon.setIcon(self._icons["alert" if alert else "normal"])
        self.mute_action.setChecked(state == "muted")

    def set_overlay_visible(self, visible: bool) -> None:
        self.show_action.setText("Hide overlay" if visible else "Show overlay")
