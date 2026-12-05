"""Load the QML overlay and pin it to a screen corner."""

from pathlib import Path

from PySide6.QtCore import QMetaObject
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from shiboken6 import Shiboken

from jammyvoice.ui.bridge import Bridge

QML_DIR = Path(__file__).parent / "qml"
MARGIN = 16


class OverlayError(RuntimeError):
    pass


def create_overlay(bridge: Bridge) -> tuple[QQmlApplicationEngine, QQuickWindow]:
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.load(str(QML_DIR / "Overlay.qml"))
    roots = engine.rootObjects()
    if not roots:
        raise OverlayError("the overlay QML failed to load (see the log for the QML error)")
    win = Shiboken.wrapInstance(Shiboken.getCppPointer(roots[0])[0], QQuickWindow)
    g = QGuiApplication.primaryScreen().availableGeometry()
    win.setProperty("rightEdge", g.x() + g.width() - MARGIN)
    win.setProperty("bottomEdge", g.y() + g.height() - MARGIN)
    QMetaObject.invokeMethod(win, "place")
    return engine, win
