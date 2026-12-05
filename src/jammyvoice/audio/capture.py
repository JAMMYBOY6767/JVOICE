"""Mic capture that never blocks and survives unplugging.

The PortAudio callback only copies the frame into an asyncio queue. If the device
vanishes (headset unplugged), we announce `mic_lost` once, retry every 2 s forever,
and announce `mic_restored` when it comes back.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from typing import Any, Literal

import numpy as np
import sounddevice as sd

from jammyvoice.core.events import Event, EventBus

log = logging.getLogger(__name__)

RETRY_SECONDS = 2.0


def next_retry_delay(attempt: int) -> float:
    return RETRY_SECONDS


# Apps that pose as a mic. When they're off they still exist and send silence.
_VIRTUAL_HINTS = ("voicemod", "vb-audio", "cable output", "camo", "virtual", "stereo mix", "nvidia broadcast")


def is_virtual(name: str) -> bool:
    n = name.lower()
    return any(h in n for h in _VIRTUAL_HINTS)


def device_name(index: int | None, kind: Literal["input", "output"]) -> str:
    try:
        return str(sd.query_devices(index, kind)["name"]) if index is not None else str(sd.query_devices(kind=kind)["name"])
    except Exception:  # name is only for display; never block opening the mic
        return "unknown"


def find_device(
    name: str | None, kind: Literal["input", "output"], devices: Sequence[dict[str, Any]] | None = None
) -> int | None:
    """None = system default. Otherwise first device whose name contains `name`."""
    if name is None:
        return None
    devs = list(sd.query_devices()) if devices is None else list(devices)
    key = "max_input_channels" if kind == "input" else "max_output_channels"
    usable = [(i, d["name"]) for i, d in enumerate(devs) if d[key] > 0]
    for i, n in usable:
        if name.lower() in n.lower():
            return i
    choices = ", ".join(sorted({n for _, n in usable}))
    raise LookupError(f"no {kind} device matching '{name}'. Available: {choices}")


def _open_sd_stream(device: int | None, rate: int, block: int, callback: Callable) -> Any:
    return sd.InputStream(
        device=device, samplerate=rate, blocksize=block, channels=1, dtype="int16", callback=callback
    )


class MicStream:
    def __init__(
        self,
        device: str | None,
        bus: EventBus,
        rate: int = 16000,
        block: int = 512,
        open_stream: Callable[..., Any] = _open_sd_stream,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        stall_timeout: float = 1.0,
    ):
        self._device, self._bus, self._rate, self._block = device, bus, rate, block
        self._open, self._sleep, self._stall = open_stream, sleep, stall_timeout
        self._q: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=200)  # ~6 s of audio
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: Any = None
        self._closed = False
        self._level = 0.0

    # runs on the PortAudio thread: copy and hand off, nothing else
    def _callback(self, indata, frames, time_info, status) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._push, indata[:, 0].copy())

    def _push(self, frame: np.ndarray) -> None:
        if self._q.full():
            self._q.get_nowait()  # drop oldest rather than block capture
        self._q.put_nowait(frame)

    def level(self) -> float:
        return self._level

    def _emit(self, kind: str, **data: Any) -> None:
        self._bus.publish(Event(kind, None, data))

    async def frames(self) -> AsyncIterator[np.ndarray]:
        self._loop = asyncio.get_running_loop()
        attempt, lost = 0, False
        while not self._closed:
            try:
                index = find_device(self._device, "input")
                self._stream = self._open(index, self._rate, self._block, self._callback)
                self._stream.start()
            except (sd.PortAudioError, LookupError, OSError) as e:
                if not lost:
                    log.warning("mic lost", extra={"error": str(e)})
                    self._emit("mic_lost", error=str(e))
                    lost = True
                await self._sleep(next_retry_delay(attempt))
                attempt += 1
                continue
            name = device_name(index, "input")
            log.info("mic open", extra={"device": name, "virtual": is_virtual(name)})
            self._emit("mic_open", name=name, virtual=is_virtual(name))
            if lost:
                log.info("mic restored")
                self._emit("mic_restored")
                lost, attempt = False, 0

            while not self._closed:
                try:
                    frame = await asyncio.wait_for(self._q.get(), self._stall)
                except TimeoutError:
                    if self._stream is not None and self._stream.active:
                        continue
                    break  # stream died under us
                self._level = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)) / 32768.0)
                yield frame

            self._close_stream()
            if not self._closed:
                log.warning("mic stream stopped")
                self._emit("mic_lost", error="stream stopped")
                lost = True

    def _close_stream(self) -> None:
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:  # noqa: BLE001 - closing a dead device may fail; nothing to do
                log.debug("closing mic stream failed", exc_info=True)

    def close(self) -> None:
        self._closed = True
        self._close_stream()
