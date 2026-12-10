"""Qt side of the event bus. Lives on the Qt thread; the assistant runs its own
asyncio loop on another thread and hands events over with post() (a queued signal).
QML binds to the properties; the buttons call the slots."""

import math
import time
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import Property, QObject, Signal, Slot

from jammyvoice.core.events import Event

MAX_ACTIONS = 6
LEVEL_INTERVAL = 1 / 30  # QML never needs levels faster than ~30 Hz

METER_FLOOR_DB, METER_TOP_DB = -55.0, -15.0  # quiet room .. loud speech


def meter(rms: float) -> float:
    """Raw RMS (0..1 of full scale) to a 0..1 meter on a dB scale, like a VU needle."""
    if rms <= 0:
        return 0.0
    db = 20 * math.log10(rms)
    return round(min(1.0, max(0.0, (db - METER_FLOOR_DB) / (METER_TOP_DB - METER_FLOOR_DB))), 3)


_FRIENDLY_TOOL = {
    "volume_set": "Volume", "volume_step": "Volume", "mute": "Sound", "media": "Media",
    "open_app": "Open app", "focus_app": "Switch app", "system_info": "System", "time_now": "Time",
    "date_today": "Date", "lock_screen": "Lock",
}


class Bridge(QObject):
    stateChanged = Signal()
    heardChanged = Signal()
    replyChanged = Signal()
    detailsChanged = Signal()
    actionsChanged = Signal()
    micLevelChanged = Signal()
    outLevelChanged = Signal()
    noticeChanged = Signal()
    tutorialChanged = Signal()
    confirmTextChanged = Signal()
    reducedMotionChanged = Signal()
    toggleRequested = Signal()  # hotkey: show/hide the overlay
    typeRequested = Signal()  # hotkey or the Type button: open the text box
    settingsRequested = Signal()  # the desktop app asked for the Settings window
    hubPresent = Signal(int)  # how many desktop apps are connected (the dial hides while any are)
    _incoming = Signal(object)

    def __init__(self, reduced_motion: bool = False, hint: str = "", stop_key: str = "", type_key: str = "",
                 parent=None):
        super().__init__(parent)
        self._hint, self._stopKey, self._typeKey = hint, stop_key, type_key
        self.on_submit: Callable[[str], None] = lambda text: None
        self.on_typing_closed: Callable[[bool], None] = lambda give_back: None
        self._state = "starting"
        self._heard = ""
        self._reply = ""
        self._details = ""
        self._actions: list[dict] = []
        self._micLevel = 0.0
        self._outLevel = 0.0
        self._notice = ""
        self._tutorial = ""  # the goal while tutorial mode watches the screen
        self._confirmText = ""
        self.on_confirm: Callable[[bool], None] = lambda yes: None
        self._reducedMotion = reduced_motion
        self._last_level_t = -1.0
        self.on_stop: Callable[[], None] = lambda: None
        self._incoming.connect(self.apply)  # cross-thread: delivered on the Qt thread

    # ---------- properties ----------
    state = Property(str, lambda s: s._state, notify=stateChanged)
    heard = Property(str, lambda s: s._heard, notify=heardChanged)
    reply = Property(str, lambda s: s._reply, notify=replyChanged)
    details = Property(str, lambda s: s._details, notify=detailsChanged)
    actions = Property("QVariantList", lambda s: s._actions, notify=actionsChanged)
    micLevel = Property(float, lambda s: s._micLevel, notify=micLevelChanged)
    outLevel = Property(float, lambda s: s._outLevel, notify=outLevelChanged)
    notice = Property(str, lambda s: s._notice, notify=noticeChanged)
    tutorial = Property(str, lambda s: s._tutorial, notify=tutorialChanged)
    confirmText = Property(str, lambda s: s._confirmText, notify=confirmTextChanged)
    reducedMotion = Property(bool, lambda s: s._reducedMotion, notify=reducedMotionChanged)
    hint = Property(str, lambda s: s._hint, constant=True)
    stopKey = Property(str, lambda s: s._stopKey, constant=True)
    typeKey = Property(str, lambda s: s._typeKey, constant=True)

    def _set(self, name: str, value) -> None:
        if getattr(self, "_" + name) != value:
            setattr(self, "_" + name, value)
            getattr(self, name + "Changed").emit()

    # ---------- input ----------
    def post(self, ev: Event) -> None:
        """Any thread."""
        self._incoming.emit(ev)

    @Slot(object)
    def apply(self, ev: Event) -> None:
        d = ev.data
        if ev.type == "state":
            if d["state"] == "listening":
                self._set("heard", "")
                self._set("reply", "")
                self._set("details", "")
            if d["state"] not in ("confirming", "thinking", "speaking"):
                self._set("confirmText", "")
            self._set("state", d["state"])
        elif ev.type == "confirm":
            self._set("confirmText", d.get("readback", ""))
        elif ev.type == "confirm_done":
            self._set("confirmText", "")
        elif ev.type == "transcript":
            self._set("heard", d.get("text", ""))
        elif ev.type == "say":
            self._set("reply", f"{self._reply} {d['text']}".strip())
        elif ev.type == "show":
            self._set("details", d.get("text", ""))
        elif ev.type == "action":
            ok = d.get("result") == "ok"
            entry = {
                "tool": _FRIENDLY_TOOL.get(d.get("tool", ""), d.get("tool", "").replace("_", " ").capitalize()),
                "detail": d.get("detail") or d.get("result", ""),
                "ok": ok,
                "time": datetime.now().strftime("%H:%M"),
            }
            self._actions = ([entry] + self._actions)[:MAX_ACTIONS]
            self.actionsChanged.emit()
        elif ev.type == "tutorial":
            self._set("tutorial", d.get("goal") or "")
        elif ev.type == "mic_lost":
            self._set("notice", "Microphone unplugged. Trying again every 2 seconds.")
        elif ev.type == "mic_restored":
            self._set("notice", "")
        elif ev.type == "fatal":
            self._set("notice", d.get("message", "Something went wrong. See the logs folder."))
            self._set("state", "error")

    def feed_levels(self, mic: float, out: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if now - self._last_level_t < LEVEL_INTERVAL - 1e-6:
            return
        self._last_level_t = now
        self._set("micLevel", meter(mic))
        self._set("outLevel", meter(out))

    def set_reduced_motion(self, on: bool) -> None:
        self._set("reducedMotion", on)

    # ---------- from QML ----------
    @Slot()
    def stop(self) -> None:
        self.on_stop()

    @Slot(bool)
    def confirm(self, yes: bool) -> None:
        self.on_confirm(yes)

    @Slot()
    def openTyping(self) -> None:
        self.typeRequested.emit()

    @Slot(str)
    def submitText(self, text: str) -> None:
        if text.strip():
            self.on_submit(text)

    @Slot(bool)
    def closeTyping(self, give_back: bool) -> None:
        """Esc: put the box away and refocus your app. Clicked elsewhere: just put it away."""
        self.on_typing_closed(give_back)
