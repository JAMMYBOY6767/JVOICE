"""How the window looks: its two colours, how dark it is, and whether it moves. Settings > Appearance.

Every blue in the QML is written as the original colour and shifted by Theme.hi() or Theme.lo(), so a new
main colour changes all of it and the original look comes back exactly. Changes show at once and are
saved to the ui: section of config.yaml a moment later. Lives on the UI thread."""

from __future__ import annotations

import colorsys
import re
from collections.abc import Callable

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

ACCENT, FRAME = "#5CC8FF", "#2E7BFF"  # the original pair; Theme.qml holds the same two
ABYSS = "#02050E"
# id, name, main colour, frame colour
THEMES = (("arc", "Arc reactor", ACCENT, FRAME), ("iron", "Iron suit", "#FFC44D", "#FF3B30"),
          ("emerald", "Emerald", "#4DFFB0", "#12B76A"), ("violet", "Violet", "#C79BFF", "#8447FF"),
          ("sunset", "Sunset", "#FF9A5C", "#E8418A"), ("rose", "Rose", "#FF8FC0", "#E0408A"),
          ("matrix", "Matrix", "#6BFF5C", "#1FAF2E"), ("mono", "Mono", "#C8C8C8", "#8C8C8C"))
BACKDROPS = ("tinted", "black")
MOTION = {"windows": None, "on": False, "off": True}  # -> ui.reduced_motion


def parse_color(text: str) -> str | None:
    """"#RRGGBB" from what people paste: #5CC8FF, 5cc8ff, #5cf, rgb(92, 200, 255) or 92, 200, 255."""
    t = text.strip()
    if m := re.fullmatch(r"#?([0-9A-Fa-f]{6})", t):
        return "#" + m[1].upper()
    if m := re.fullmatch(r"#?([0-9A-Fa-f]{3})", t):
        return "#" + "".join(c * 2 for c in m[1]).upper()
    if m := re.fullmatch(r"(?:rgb\s*\(\s*)?([0-9]{1,3})[\s,]+([0-9]{1,3})[\s,]+([0-9]{1,3})\s*\)?", t, re.IGNORECASE):
        rgb = [int(v) for v in m.groups()]
        if max(rgb) <= 255:
            return "#" + "".join(f"{v:02X}" for v in rgb)
    return None


def shift(color: str, to: str, was: str) -> str:
    """`color` moved round the colour wheel the way `was` moves to `to`. Same sum as Theme.qml's."""
    def hls(c: str) -> tuple[float, float, float]:
        return colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))

    if to.lower() == was.lower():
        return color
    (h, lum, s), (th, _, ts), (wh, _, _) = hls(color), hls(to), hls(was)
    rgb = colorsys.hls_to_rgb((h - wh + th) % 1, lum, s * ts)
    return "#" + "".join(f"{round(v * 255):02X}" for v in rgb)


class Look(QObject):
    changed = Signal()

    def __init__(self, ui, save: Callable[[dict], None], windows_reduced: Callable[[], bool] = lambda: False,
                 on_motion: Callable[[bool], None] = lambda reduced: None, parent=None):
        super().__init__(parent)
        self._accent, self._frame = ui.accent or ACCENT, ui.frame or FRAME
        self._backdrop = ui.backdrop
        self._reduced = ui.reduced_motion
        self._save_fn, self._windows_reduced, self._on_motion = save, windows_reduced, on_motion
        self._unsaved = False
        self._saving = QTimer(self)  # dragging a slider is many changes and one save
        self._saving.setSingleShot(True)
        self._saving.setInterval(400)
        self._saving.timeout.connect(self.flush)

    accent = Property(str, lambda s: s._accent, notify=changed)
    frame = Property(str, lambda s: s._frame, notify=changed)
    backdrop = Property(str, lambda s: s._backdrop, notify=changed)
    motion = Property(str, lambda s: next(k for k, v in MOTION.items() if v is s._reduced), notify=changed)
    themes = Property("QVariantList", lambda s: [{"id": i, "name": n, "accent": a, "frame": f}
                                                 for i, n, a, f in THEMES], constant=True)

    @Property(str, notify=changed)
    def theme(self) -> str:
        """The theme these two colours are, or "" for your own mix."""
        mine = (self._accent.lower(), self._frame.lower())
        return next((i for i, _, a, f in THEMES if (a.lower(), f.lower()) == mine), "")

    def caption(self) -> str:
        """The title bar's colour: the window's own background."""
        return "#000000" if self._backdrop == "black" else shift(ABYSS, self._frame, FRAME)

    def _now(self, **kv) -> None:
        if all(getattr(self, k) == v for k, v in kv.items()):
            return
        for k, v in kv.items():
            setattr(self, k, v)
        self.changed.emit()
        self._unsaved = True
        self._saving.start()

    @Slot(str)
    def setTheme(self, name: str) -> None:  # noqa: N802
        for i, _, accent, frame in THEMES:
            if i == name:
                self._now(_accent=accent, _frame=frame)

    @Slot(str, result=bool)
    def setAccent(self, color: str) -> bool:  # noqa: N802
        c = parse_color(color)
        if c is not None:
            self._now(_accent=c)
        return c is not None

    @Slot(str, result=bool)
    def setFrame(self, color: str) -> bool:  # noqa: N802
        c = parse_color(color)
        if c is not None:
            self._now(_frame=c)
        return c is not None

    @Slot(str)
    def setBackdrop(self, name: str) -> None:  # noqa: N802
        if name in BACKDROPS:
            self._now(_backdrop=name)

    @Slot(str)
    def setMotion(self, name: str) -> None:  # noqa: N802
        if name in MOTION:
            self._now(_reduced=MOTION[name])
            self._on_motion(self._windows_reduced() if self._reduced is None else self._reduced)

    @Slot()
    def reset(self) -> None:
        self._now(_accent=ACCENT, _frame=FRAME, _backdrop="tinted")

    def flush(self) -> None:
        """Save now if something is waiting to be saved (also when Jarvis quits)."""
        self._saving.stop()
        if not self._unsaved:
            return
        self._unsaved = False
        values = {"accent": None if self._accent.upper() == ACCENT else self._accent,
                  "frame": None if self._frame.upper() == FRAME else self._frame,
                  "backdrop": self._backdrop, "reduced_motion": self._reduced}
        self._save_fn(values)
