"""Hold-to-talk that stays out of the way of shortcuts.

The key starts a recording only when it is held on its own for a moment; pressing any other
key with it (Ctrl+C, Ctrl+V) means it was a shortcut, so nothing starts, or what started is
dropped quietly. Pure logic: the keyboard hook feeds it events, a timer calls fire().
"""

import threading
from collections.abc import Callable

HOLD_S = 0.3  # held alone this long = you want to talk


class PttGate:
    def __init__(self, start: Callable[[], None], stop: Callable[[], None], cancel: Callable[[], None],
                 hold_s: float = HOLD_S,
                 timer: Callable[[float, Callable[[], None]], object] | None = None):
        self._start, self._stop, self._cancel = start, stop, cancel
        self.hold_s = hold_s
        self._timer = timer or self._thread_timer
        self._lock = threading.Lock()
        self.pressed = self.started = self.combo = False
        self._gen = 0

    @staticmethod
    def _thread_timer(delay: float, fn: Callable[[], None]) -> object:
        t = threading.Timer(delay, fn)
        t.daemon = True
        t.start()
        return t

    def key_down(self) -> None:
        with self._lock:
            if self.pressed:
                return  # auto-repeat
            self.pressed, self.started, self.combo = True, False, False
            self._gen += 1
            gen = self._gen
        self._timer(self.hold_s, lambda: self.fire(gen))

    def fire(self, gen: int | None = None) -> None:
        with self._lock:
            if not self.pressed or self.combo or self.started or (gen is not None and gen != self._gen):
                return
            self.started = True
        self._start()

    def other_key(self) -> None:
        """Another key went down while ours is held: it's a shortcut, not talking."""
        with self._lock:
            if not self.pressed or self.combo:
                return
            self.combo = True
            was = self.started
            self.started = False
        if was:
            self._cancel()

    def key_up(self) -> None:
        with self._lock:
            if not self.pressed:
                return
            self.pressed = False
            self._gen += 1
            was = self.started
            self.started = False
        if was:
            self._stop()
