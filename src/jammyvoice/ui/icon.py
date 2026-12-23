"""The app icon: the overlay's dial in miniature. One drawing for the tray, the
window and the .ico used by the shortcuts."""

import math
import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap

ACCENT, SIGNAL, NIGHT, RULE = "#5CC8FF", "#FF6B5E", "#050B18", "#17335F"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render_dial(size: int, accent: str = ACCENT) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = size / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(NIGHT))
    p.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    pen = QPen()
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    detailed = size >= 48  # minor ticks vanish at small sizes
    for i in range(60 if detailed else 12):
        major = (i % 5 == 0) if detailed else True
        a = math.radians(i * (6 if detailed else 30))
        pen.setColor(QColor(accent if major else RULE))
        pen.setWidthF(max(1.2, size / ((24 if major else 70) if detailed else 13)))
        p.setPen(pen)
        r2 = size * 0.44
        r1 = size * (0.30 if major else 0.38)
        p.drawLine(QPointF(c + r1 * math.sin(a), c - r1 * math.cos(a)),
                   QPointF(c + r2 * math.sin(a), c - r2 * math.cos(a)))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent))
    d = max(2.0, size * 0.16)
    p.drawEllipse(QRectF(c - d / 2, c - d / 2, d, d))
    p.end()
    return img


def dial_icon(accent: str = ACCENT) -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(render_dial(s, accent)))
    return icon


def _png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def write_ico(path: Path, sizes=ICO_SIZES, accent: str = ACCENT) -> Path:
    """A multi-size .ico with PNG payloads (Windows Vista+ reads these)."""
    pngs = [(s, _png(render_dial(s, accent))) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, data = b"", b""
    for s, png in pngs:
        dim = 0 if s >= 256 else s  # 0 means 256
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + entries + data)
    return path
