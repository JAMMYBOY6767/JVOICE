"""Settings > Health: runs core/doctor.py and shows what it found. On a thread of its own, not the
assistant's, so it works even when the assistant has crashed. Lives on the UI thread."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import Property, QObject, Signal, Slot

from jammyvoice.core.doctor import Finding, summary

log = logging.getLogger(__name__)


class Health(QObject):
    changed = Signal()
    healthy = Signal()  # a check found nothing wrong
    _found = Signal(object)

    def __init__(self, check: Callable[[], list[Finding]] = lambda: [], parent=None):
        super().__init__(parent)
        self._check = check  # blocking, any thread
        self._running = False
        self._rows: list[dict] = []
        self._summary = ""
        self._found.connect(self._show)

    running = Property(bool, lambda s: s._running, notify=changed)
    rows = Property("QVariantList", lambda s: s._rows, notify=changed)
    summary = Property(str, lambda s: s._summary, notify=changed)
    ok = Property(bool, lambda s: all(r["ok"] for r in s._rows), notify=changed)

    @Slot()
    def run(self) -> None:
        if self._running:
            return
        self._running = True
        self.changed.emit()

        def go() -> None:
            try:
                found = self._check()
            except Exception as e:  # noqa: BLE001
                log.exception("health check failed")
                found = [Finding("Health check", False, f"The check itself failed: {type(e).__name__}",
                                 "Restart Jarvis and try again. The log says more.")]
            self._found.emit(found)

        threading.Thread(target=go, name="jv-health", daemon=True).start()

    def _show(self, found: list[Finding]) -> None:
        self._running = False
        found = sorted(found, key=lambda f: f.ok)  # what's wrong comes first
        self._rows = [{"ok": f.ok, "what": f.what, "fix": f.fix} for f in found]
        self._summary = summary(found)
        self.changed.emit()
        if found and all(f.ok for f in found):
            self.healthy.emit()
