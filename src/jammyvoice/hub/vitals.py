"""This PC's own numbers for the console: processor, memory, disk and battery. Read every few
seconds and only while the window is showing."""

from __future__ import annotations

import os

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

EVERY_MS = 3000


def read() -> dict:
    import psutil

    out = {"cpu": psutil.cpu_percent(None), "memory": psutil.virtual_memory().percent, "disk": -1.0, "free_gb": 0,
           "battery": -1, "charging": False}
    try:
        d = psutil.disk_usage(os.environ.get("SystemDrive", "/") + os.sep)
        out.update(disk=d.percent, free_gb=round(d.free / 1e9))
    except OSError:
        pass
    b = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if b is not None:
        out.update(battery=round(b.percent), charging=bool(b.power_plugged))
    return out


class Vitals(QObject):
    changed = Signal()

    def __init__(self, reader=read, parent=None):
        super().__init__(parent)
        self._read, self._v = reader, {}
        self._timer = QTimer(self)
        self._timer.setInterval(EVERY_MS)
        self._timer.timeout.connect(self.refresh)

    now = Property("QVariantMap", lambda s: s._v, notify=changed)

    @Slot()
    def refresh(self) -> None:
        try:
            v = self._read()
        except Exception:  # noqa: BLE001 -- a missing reading must never take the window down
            return
        if v != self._v:
            self._v = v
            self.changed.emit()

    @Slot(bool)
    def run(self, on: bool) -> None:
        if on and not self._timer.isActive():
            self.refresh()
            self._timer.start()
        elif not on:
            self._timer.stop()
