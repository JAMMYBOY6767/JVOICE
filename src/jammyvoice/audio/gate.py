"""Keeps our own voice out of the recording.

The "Sir?" ack plays right as recording starts; the mic hears it (laptop mic +
headphone leak) and STT turns it into "Yes, so ...". Frames are dropped while the
ack plays and for a short tail after, covering the output buffer and echo.
"""

import time
from collections.abc import Callable


class MicGate:
    def __init__(self, clock: Callable[[], float] = time.monotonic, tail_s: float = 0.15):
        self._clock, self._tail = clock, tail_s
        self._closed = False
        self._open_at = 0.0

    def close(self) -> None:
        self._closed = True

    def reopen(self, tail_s: float | None = None) -> None:
        """Playback finished: open again once the tail has passed."""
        self._closed = False
        self._open_at = self._clock() + (self._tail if tail_s is None else tail_s)

    def reset(self) -> None:
        self._closed, self._open_at = False, 0.0

    def is_open(self) -> bool:
        return not self._closed and self._clock() >= self._open_at
