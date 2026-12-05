"""Interruptible audio output. Audio is written in ~40 ms slices so stop() bites fast."""

import asyncio
import logging
import threading
from collections.abc import AsyncIterator

import numpy as np
import sounddevice as sd

from jammyvoice.audio.capture import find_device

log = logging.getLogger(__name__)
SLICE_SECONDS = 0.04


class Player:
    def __init__(self, device: str | None = None):
        self._device = device
        self._stop = threading.Event()
        self._level = 0.0
        self._stream: sd.OutputStream | None = None
        self._lock = threading.Lock()

    def level(self) -> float:
        return self._level

    @property
    def device(self) -> str | None:
        return self._device

    def switch(self, device: str | None) -> None:
        """Takes effect from the next thing said."""
        self._device = device

    def stop(self) -> None:
        """Safe from any thread. Cuts audio within one slice."""
        self._stop.set()
        with self._lock:
            if self._stream is not None:
                try:
                    self._stream.abort()
                except Exception:  # noqa: BLE001
                    log.debug("abort failed", exc_info=True)

    def _write_blocking(self, stream: sd.OutputStream, pcm: np.ndarray, rate: int) -> bool:
        step = max(1, int(rate * SLICE_SECONDS))
        for i in range(0, len(pcm), step):
            if self._stop.is_set():
                return False
            part = pcm[i : i + step]
            self._level = float(np.sqrt(np.mean(part.astype(np.float32) ** 2)) / 32768.0)
            stream.write(part.reshape(-1, 1))
        return True

    async def play(self, chunks: AsyncIterator[np.ndarray], rate: int, on_first_audio=None) -> bool:
        """Play int16 mono chunks as they arrive. Returns False if stopped early."""
        self._stop.clear()
        loop = asyncio.get_running_loop()
        stream = sd.OutputStream(
            device=find_device(self._device, "output"), samplerate=rate, channels=1, dtype="int16"
        )
        with self._lock:
            self._stream = stream
        stream.start()
        first = True
        try:
            async for pcm in chunks:
                if self._stop.is_set():
                    return False
                if first and on_first_audio is not None:
                    on_first_audio()
                    first = False
                ok = await loop.run_in_executor(None, self._write_blocking, stream, pcm, rate)
                if not ok:
                    return False
            if not self._stop.is_set():
                await loop.run_in_executor(None, stream.stop)  # drain the tail
            return not self._stop.is_set()
        finally:
            with self._lock:
                self._stream = None
            self._level = 0.0
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                log.debug("close failed", exc_info=True)
