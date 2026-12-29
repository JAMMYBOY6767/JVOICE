"""The numbers beside everything clickable ("show numbers"). Click-through, and never takes focus."""

from PySide6.QtCore import QObject, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from jammyvoice.ui.handcursor import _FLAGS

SIZE = 28


class _Sheet(QWidget):
    def __init__(self) -> None:
        super().__init__(None, _FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.points: list[tuple[int, float, float]] = []
        self.colour = "#5CC8FF"

    def paintEvent(self, _) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont("Bahnschrift")
        f.setPixelSize(15)
        f.setBold(True)
        p.setFont(f)
        for n, x, y in self.points:
            r = QRectF(x - SIZE / 2, y - SIZE / 2 + 2, SIZE, SIZE - 4)
            p.setPen(QPen(QColor(self.colour), 1.5))
            p.setBrush(QColor(2, 8, 24, 240))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(255, 255, 255))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(n))


class Numbers(QObject):
    """shown([(number, x, y)]) may be emitted from any thread: x and y are screen pixels (physical). [] hides."""

    shown = Signal(object)

    def __init__(self, colour=lambda: "#5CC8FF") -> None:
        super().__init__()
        self._sheet, self._colour = _Sheet(), colour
        self.shown.connect(self._show, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def _show(self, points: list) -> None:
        if not points:
            self._sheet.hide()
            return
        _, x, y = points[0]
        # Qt keeps each screen's corner in real pixels and scales only what's inside it
        for screen in QGuiApplication.screens():
            g, k = screen.geometry(), screen.devicePixelRatio() or 1.0
            if g.x() <= x < g.x() + g.width() * k and g.y() <= y < g.y() + g.height() * k:
                break
        else:
            screen = QGuiApplication.primaryScreen()
            g, k = screen.geometry(), screen.devicePixelRatio() or 1.0
        self._sheet.colour = self._colour()
        self._sheet.points = [(n, (px - g.x()) / k, (py - g.y()) / k) for n, px, py in points]
        self._sheet.setGeometry(g)
        self._sheet.show()
        self._sheet.update()
