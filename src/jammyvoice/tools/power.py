"""Sleep / shutdown / restart, always with a cancel window.

Shutdown and restart go through Windows' own timer (shutdown /t), so they still
happen if this app dies, and `shutdown /a` cancels them. Sleep has no Windows
timer, so we hold it ourselves for the same window.
"""

import logging
import subprocess
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

COUNTDOWN_S = 10
_FLAG = {"shutdown": "/s", "restart": "/r"}


def _suspend() -> None:
    import ctypes

    # hibernate=False, force=False, wakeup events allowed
    ctypes.windll.powrprof.SetSuspendState(False, False, False)


def _run(argv: list[str]) -> None:
    subprocess.run(argv, check=True, capture_output=True, timeout=10,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class PowerControl:
    def __init__(self, runner: Callable[[list[str]], None] = _run, suspend: Callable[[], None] = _suspend):
        self._runner, self._suspend = runner, suspend
        self._pending: str | None = None
        self._sleep_timer: threading.Timer | None = None
        self._lock = threading.Lock()

    @property
    def pending(self) -> str | None:
        return self._pending

    def schedule(self, action: str, seconds: int = COUNTDOWN_S) -> None:
        with self._lock:
            self._cancel_locked()
            if action == "sleep":
                t = threading.Timer(seconds, self._do_sleep)
                t.daemon = True
                self._sleep_timer = t
                t.start()
            else:
                self._runner(["shutdown", _FLAG[action], "/t", str(seconds)])
            self._pending = action
            log.info("power scheduled", extra={"action": action, "seconds": seconds})

    def _do_sleep(self) -> None:
        with self._lock:
            if self._pending != "sleep":
                return
            self._pending, self._sleep_timer = None, None
        self._suspend()

    def abort(self) -> str | None:
        """Cancel whatever is pending. Returns what was cancelled (None if nothing)."""
        with self._lock:
            return self._cancel_locked()

    def _cancel_locked(self) -> str | None:
        was = self._pending
        if self._sleep_timer is not None:
            self._sleep_timer.cancel()
            self._sleep_timer = None
        if was in _FLAG:
            try:
                self._runner(["shutdown", "/a"])
            except Exception:  # nothing scheduled at the OS level: fine
                log.info("shutdown /a had nothing to abort")
        self._pending = None
        if was:
            log.info("power aborted", extra={"action": was})
        return was

    def done(self) -> None:
        """The countdown ran out: the OS has it now."""
        with self._lock:
            if self._pending != "sleep":
                self._pending = None
