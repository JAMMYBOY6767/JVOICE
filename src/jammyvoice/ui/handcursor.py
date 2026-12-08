"""The dot that follows your hand while hand control is on, and a small "Hand control on" badge.

Both are click-through and never take focus. The badge is the sign that the camera is being watched:
it shows the whole time hand control is on, hand or no hand."""

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from jammyvoice.tools.gesture import NO_HAND, OFF, PINCHED

DOT = 30
_FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
          | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)


class _Dot(QWidget):
    def __init__(self) -> None:
        super().__init__(None, _FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(DOT, DOT)
        self.pinched = False

    def paintEvent(self, _) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(4, 4, DOT - 8, DOT - 8)
        p.setPen(QPen(QColor(0, 0, 0, 160), 5))  # dark edge: visible on white pages too
        p.drawEllipse(r)
        p.setPen(QPen(QColor(255, 255, 255), 2.5))
        p.setBrush(QColor(255, 255, 255, 230) if self.pinched else Qt.BrushStyle.NoBrush)
        p.drawEllipse(r)


class _Badge(QWidget):
    TEXT = "Hand control on"

    def __init__(self) -> None:
        super().__init__(None, _FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._font = QFont(self.font())
        self._font.setPointSize(10)
        self.setFixedSize(150, 30)

    def paintEvent(self, _) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 24, 210))
        p.drawRoundedRect(QRectF(self.rect()), 15, 15)
        p.setBrush(QColor(235, 64, 52))  # red: the camera is on
        p.drawEllipse(QRectF(12, 10, 10, 10))
        p.setPen(QColor(255, 255, 255))
        p.setFont(self._font)
        p.drawText(QRectF(30, 0, self.width() - 36, self.height()), Qt.AlignmentFlag.AlignVCenter, self.TEXT)


class HandCursor(QObject):
    """moved(x, y, state) may be emitted from any thread: x and y are screen pixels (physical)."""

    moved = Signal(int, int, int)

    def __init__(self) -> None:
        super().__init__()
        self._dot = _Dot()
        self._badge = _Badge()
        self.moved.connect(self._show, Qt.ConnectionType.QueuedConnection)

    @Slot(int, int, int)
    def _show(self, x: int, y: int, state: int) -> None:
        if state == OFF:
            self._dot.hide()
            self._badge.hide()
            return
        screen = QGuiApplication.primaryScreen()
        if not self._badge.isVisible():
            g = screen.availableGeometry()
            self._badge.move(g.x() + (g.width() - self._badge.width()) // 2, g.y() + 12)
            self._badge.show()
        if state == NO_HAND:
            self._dot.hide()
            return
        ratio = screen.devicePixelRatio() or 1.0
        self._dot.move(QPoint(round(x / ratio) - DOT // 2, round(y / ratio) - DOT // 2))
        if self._dot.pinched != (state == PINCHED):
            self._dot.pinched = state == PINCHED
            self._dot.update()
        if not self._dot.isVisible():
            self._dot.show()
