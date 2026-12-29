"""Between the assistant's thread and the window's: the core emits these from its own thread and Qt
delivers them on the UI thread. What the window shows lives in hub/state.py."""

import math

from PySide6.QtCore import QObject, Signal

from jammyvoice.core.events import Event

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
    event = Signal(object)  # an Event that must reach the window even when the local link is down
    ready = Signal(bool)  # the assistant is up; True when its local API is too
    toggleRequested = Signal()  # hotkey: full window or compact orb
    typeRequested = Signal()  # hotkey: open the text box
    settingsRequested = Signal()  # something asked for the Settings page

    asideRequested = Signal()  # something behind the window is about to be clicked: shrink to the orb
    lookRequested = Signal(object)  # Jarvis was asked to change his theme or colours

    def post(self, ev: Event) -> None:
        """Any thread."""
        self.event.emit(ev)
