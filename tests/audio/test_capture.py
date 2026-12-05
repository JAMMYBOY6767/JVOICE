import asyncio

import numpy as np
import sounddevice as sd

from jammyvoice.audio.capture import MicStream, find_device, next_retry_delay
from jammyvoice.core.events import EventBus

DEVICES = [
    {"name": "Microsoft Sound Mapper - Input", "max_input_channels": 2, "max_output_channels": 0},
    {"name": "Microphone (Realtek High Definition Audio)", "max_input_channels": 2, "max_output_channels": 0},
    {"name": "Headphones (Realtek High Definition Audio)", "max_input_channels": 0, "max_output_channels": 2},
    {"name": "Microphone (Voicemod Virtual Audio Device)", "max_input_channels": 2, "max_output_channels": 0},
]


def test_find_device_by_substring_case_insensitive():
    assert find_device("voicemod", "input", DEVICES) == 3
    assert find_device("REALTEK", "input", DEVICES) == 1  # skips output-only entries
    assert find_device("realtek", "output", DEVICES) == 2


def test_find_device_none_means_default():
    assert find_device(None, "input", DEVICES) is None


def test_find_device_missing_raises_with_choices():
    try:
        find_device("blue yeti", "input", DEVICES)
    except LookupError as e:
        assert "blue yeti" in str(e) and "Realtek" in str(e)
    else:
        raise AssertionError("expected LookupError")


def test_retry_delay_is_constant_forever():
    assert [next_retry_delay(n) for n in (0, 1, 5, 500)] == [2.0, 2.0, 2.0, 2.0]


class FakeStream:
    """Stands in for sd.InputStream: on start it feeds `n` frames, then goes inactive."""

    def __init__(self, callback, n):
        self._cb, self._n = callback, n
        self.active = False

    def start(self):
        self.active = True
        for _ in range(self._n):
            self._cb(np.ones((512, 1), dtype=np.int16), 512, None, None)
        if self._n < 10:
            self.active = False  # simulate unplug after feeding

    def stop(self):
        self.active = False

    def close(self):
        self.active = False


async def test_mic_reconnect_policy():
    bus = EventBus()
    events = bus.subscribe()
    fails = {"left": 2}
    sleeps: list[float] = []

    def open_stream(device, rate, block, callback):
        if fails["left"]:
            fails["left"] -= 1
            raise sd.PortAudioError("Device unavailable")
        return FakeStream(callback, 50)

    async def fake_sleep(s):
        sleeps.append(s)

    mic = MicStream(None, bus=bus, open_stream=open_stream, sleep=fake_sleep)
    frames = mic.frames()
    first = await asyncio.wait_for(anext(frames), 1)
    assert first.dtype == np.int16 and first.shape == (512,)
    assert sleeps == [2.0, 2.0]
    types = [t for _ in range(events.qsize()) if (t := events.get_nowait().type) != "mic_open"]
    assert types == ["mic_lost", "mic_restored"]  # lost announced once, not per retry
    mic.close()


async def test_mic_reconnects_after_mid_stream_unplug():
    bus = EventBus()
    events = bus.subscribe()
    opened = []

    def open_stream(device, rate, block, callback):
        s = FakeStream(callback, 3 if not opened else 50)
        opened.append(s)
        return s

    async def fake_sleep(s):
        await asyncio.sleep(0)

    mic = MicStream(None, bus=bus, open_stream=open_stream, sleep=fake_sleep, stall_timeout=0.05)
    frames = mic.frames()
    got = [await asyncio.wait_for(anext(frames), 2) for _ in range(5)]
    assert len(got) == 5
    assert len(opened) == 2
    types = [t for _ in range(events.qsize()) if (t := events.get_nowait().type) != "mic_open"]
    assert types == ["mic_lost", "mic_restored"]
    mic.close()


async def test_level_tracks_last_frame():
    def open_stream(device, rate, block, callback):
        return FakeStream(callback, 50)

    mic = MicStream(None, bus=EventBus(), open_stream=open_stream)
    await anext(mic.frames())
    assert 0 < mic.level() <= 1.0
    mic.close()


def test_virtual_mics_are_flagged():
    from jammyvoice.audio.capture import is_virtual

    assert is_virtual("Microphone (Voicemod)")
    assert is_virtual("CABLE Output (VB-Audio Virtual Cable)")
    assert is_virtual("Camo")
    assert not is_virtual("Microphone Array (Realtek High Definition Audio)")
    assert not is_virtual("Headset Microphone (Jabra)")
