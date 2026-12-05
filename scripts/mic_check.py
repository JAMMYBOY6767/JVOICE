"""Record 3 s from the mic (in memory only), print the peak, play it back."""

import asyncio
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from jammyvoice.audio.capture import MicStream  # noqa: E402
from jammyvoice.audio.playback import Player  # noqa: E402
from jammyvoice.config.loader import load_config  # noqa: E402
from jammyvoice.core.events import EventBus  # noqa: E402

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0


async def main() -> None:
    cfg = load_config(Path(__file__).resolve().parents[1] / "config.yaml")
    mic = MicStream(cfg.audio.input_device, EventBus(), rate=16000)
    print(f"Recording {SECONDS:.0f} s... talk now")
    frames = []
    async for f in mic.frames():
        frames.append(f)
        if len(frames) * 512 >= SECONDS * 16000:
            break
    mic.close()
    pcm = np.concatenate(frames)
    peak = np.abs(pcm).max() / 32768
    print(f"peak level {peak:.4f} ({'OK' if peak > 0.05 else 'TOO QUIET - check mic'})")

    async def one():
        yield pcm

    print("Playing back...")
    await Player(cfg.audio.output_device).play(one(), 16000)


asyncio.run(main())
