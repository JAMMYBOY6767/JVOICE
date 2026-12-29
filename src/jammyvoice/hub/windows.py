"""Jarvis's windows: the command centre, the compact orb it folds into, and the box for typing while
you're in another app. One process, one tray icon; the assistant runs beside them on its own thread.

Closing or minimising the command centre folds it into the orb, so what Jarvis hears, says and asks
is always on screen somewhere."""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication, QSurfaceFormat
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle

QML = Path(__file__).parent / "qml"
MARGIN = 20
SETTINGS_PAGE = 4  # its place in Main.qml's pages

log = logging.getLogger(__name__)
V = QQuickWindow.Visibility


def prepare() -> None:
    """Before the QApplication: thin HUD lines need multisampling, and our own control style."""
    fmt = QSurfaceFormat.defaultFormat()
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)
    QQuickStyle.setStyle("Basic")


def _dark_title_bar(hwnd: int, color: str) -> None:
    """Windows 11's dark caption, coloured to match the app. Ignored on older Windows."""
    try:
        dwm = ctypes.WinDLL("dwmapi")
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(on), ctypes.sizeof(on))
        col = ctypes.c_uint32(int(color[5:7] + color[3:5] + color[1:3], 16))  # 0x00BBGGRR
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 35, ctypes.byref(col), ctypes.sizeof(col))
    except Exception:  # noqa: BLE001 -- cosmetic
        pass


class WindowFailure(RuntimeError):
    pass


class Windows(QObject):
    changed = Signal()

    def __init__(self, hub, vitals, look, advanced, health=None, *, on_mute: Callable[[bool], None] = lambda on: None, focus=None, parent=None):
        super().__init__(parent)
        self.hub, self.vitals, self._on_mute, self._focus = hub, vitals, on_mute, focus
        if health is None:
            from jammyvoice.hub.health import Health

            health = Health()
        self.look, self.advanced, self.health = look, advanced, health  # QML keeps no hold on them
        self._back_to = V.Maximized  # how the command centre was last shown
        self._placed = False
        self._typing_from = 0
        self._asked = ""  # the question the orb has already come up for
        self._beside = False  # the orb is up next to the command centre, for a question
        self.qml_problems: list[str] = []
        self.engine = QQmlApplicationEngine()
        self.engine.addImportPath(str(QML))
        self.engine.warnings.connect(self._qml_warnings)
        ctx = self.engine.rootContext()
        ctx.setContextProperty("hub", hub)
        ctx.setContextProperty("vitals", vitals)
        ctx.setContextProperty("look", look)
        ctx.setContextProperty("advanced", advanced)
        ctx.setContextProperty("health", health)
        ctx.setContextProperty("ctl", self)
        for name in ("Main", "Compact", "TypeBox"):
            self.engine.load(str(QML / f"{name}.qml"))
        roots = {o.objectName(): o for o in self.engine.rootObjects()}
        if not {"main", "compact", "typeBox"} <= roots.keys():
            raise WindowFailure("the window's QML failed to load (see the log)")
        self.main, self.compact, self.type_box = roots["main"], roots["compact"], roots["typeBox"]
        self.main.visibilityChanged.connect(self._main_visibility)
        hub.changed.connect(self._never_ask_unseen)
        look.changed.connect(self._recolour)

    def _qml_warnings(self, ws) -> None:
        for w in ws:
            self.qml_problems.append(w.toString())
            log.error("qml: %s", w.toString())

    # ---------- which window ----------
    mainShown = Property(bool, lambda s: s.main.isVisible(), notify=changed)

    def _main_visibility(self, v) -> None:
        if v == V.Minimized:
            self.showCompact()
        elif v in (V.Windowed, V.Maximized, V.FullScreen):
            self._back_to = v
        self.vitals.run(v not in (V.Hidden, V.Minimized))
        self.changed.emit()

    @Slot()
    def showMain(self) -> None:  # noqa: N802
        self._beside = False
        self.compact.hide()
        self.type_box.hide()
        if not self.main.isVisible() or self.main.visibility() == V.Minimized:
            self.main.setVisibility(self._back_to)
            self._recolour()
        self.main.raise_()
        self.main.requestActivate()
        self.hub.refresh()

    def _recolour(self) -> None:
        if self.main.isVisible():
            _dark_title_bar(int(self.main.winId()), self.look.caption())

    @Slot()
    def showSettings(self) -> None:  # noqa: N802
        self.showMain()
        self.main.setProperty("page", SETTINGS_PAGE)
        self.hub.loadSettings()

    @Slot()
    def showCompact(self) -> None:  # noqa: N802
        """Fold into the orb. It never takes the keyboard from the app you're in."""
        self._beside = False
        self.main.hide()
        self._show_orb()
        self.changed.emit()

    def _show_orb(self) -> None:
        if not self._placed:
            self._placed = True  # after this it stays where you drag it
            g = QGuiApplication.primaryScreen().availableGeometry()
            self.compact.setProperty("rightEdge", g.x() + g.width() - MARGIN)
            self.compact.setProperty("bottomEdge", g.y() + g.height() - MARGIN)
        self.compact.show()

    @Slot()
    def hideAll(self) -> None:  # noqa: N802
        self.main.hide()
        self.compact.hide()
        self.changed.emit()

    @Slot()
    def toggle(self) -> None:
        """The show/hide hotkey."""
        if self.main.isVisible() and self.main.isActive():
            self.showCompact()
        else:
            self.showMain()

    @Slot()
    def toggleFullScreen(self) -> None:  # noqa: N802
        self.main.setVisibility(V.Maximized if self.main.visibility() == V.FullScreen else V.FullScreen)

    def _never_ask_unseen(self) -> None:
        """A yes-or-no question must be on screen, even when you've hidden everything or the command centre
        is behind another app. The orb is always on top, so it asks; then it goes away again."""
        q, new = self.hub.confirmText, self.hub.confirmText != self._asked
        self._asked = q
        if q and not self.compact.isVisible():
            if not self.main.isVisible():
                self.showCompact()
            elif new and not self.main.isActive():
                self._beside = True
                self._show_orb()
        elif not q and self._beside:
            self._beside = False
            self.compact.hide()

    # ---------- the microphone ----------
    @Slot(bool)
    def mute(self, on: bool) -> None:
        self._on_mute(on)

    # ---------- typing from another app: focus in, then back before the request runs ----------
    @Slot()
    def openTyping(self) -> None:  # noqa: N802
        if self.main.isVisible() and self.main.isActive():
            self.main.metaObject().invokeMethod(self.main, "focusInput")
            return
        if not self.main.isVisible():
            self.showCompact()
        if self._focus is not None and not self.type_box.isVisible():
            self._typing_from = self._focus.foreground()
        g = QGuiApplication.primaryScreen().availableGeometry()
        beside = self.compact if self.compact.isVisible() else None
        bottom = beside.y() if beside is not None else g.y() + g.height()
        right = beside.x() + beside.width() if beside is not None else g.x() + g.width() - MARGIN
        self.type_box.setPosition(max(g.x(), right - self.type_box.width()),
                                  max(g.y(), bottom - self.type_box.height() - 8))
        self.type_box.show()
        self.type_box.raise_()
        self.type_box.requestActivate()
        if self._focus is not None:
            self._focus.take_focus(int(self.type_box.winId()))

    @Slot(bool)
    def closeTyping(self, give_back: bool = True) -> None:  # noqa: N802
        if self.type_box.isVisible():
            self.type_box.hide()
            if give_back and self._focus is not None:
                self._focus.give_back(self._typing_from)

    @Slot(str)
    def submitTyped(self, text: str) -> None:  # noqa: N802
        if text.strip():
            self.closeTyping(True)  # "type hello" must land in the app you were in
            self.hub.submit(text)

    def close(self) -> None:
        self.vitals.run(False)
        for w in (self.type_box, self.compact, self.main):
            w.hide()

    def dispose(self) -> None:
        """After the event loop: the QML goes first, while everything it reads is still there."""
        from shiboken6 import delete

        self.main.visibilityChanged.disconnect(self._main_visibility)
        self.hub.changed.disconnect(self._never_ask_unseen)
        self.look.changed.disconnect(self._recolour)
        self.main = self.compact = self.type_box = None
        delete(self.engine)
