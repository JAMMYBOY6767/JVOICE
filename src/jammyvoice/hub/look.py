"""How the window looks: its two colours, how dark it is, and whether it moves. Settings > Appearance.

Every blue in the QML is written as the original colour and shifted by Theme.hi() or Theme.lo(), so a new
main colour changes all of it and the original look comes back exactly. Changes show at once and are
saved to the ui: section of config.yaml a moment later. Lives on the UI thread."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from jammyvoice.core.palette import ABYSS, ACCENT, BACKDROPS, FRAME, MOTION, THEMES, parse_color, shift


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

    def now(self) -> dict:
        """Any thread: what it's set to, in the words change_settings uses."""
        return {"theme": self.theme or "custom", "main_colour": self._accent, "second_colour": self._frame,
                "background": self._backdrop, "animations": self.motion}

    @Slot(object)
    def apply(self, changes: dict) -> None:
        """What Jarvis was asked to change, already checked. The same steps as a click."""
        for key, do in (("theme", self.setTheme), ("main_colour", self.setAccent), ("second_colour", self.setFrame),
                        ("background", self.setBackdrop), ("animations", self.setMotion)):
            if changes.get(key) is not None:
                do(changes[key])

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
