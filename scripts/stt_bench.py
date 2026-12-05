"""Compare STT engines on the same clip. Text + ms per engine.

    uv run python scripts/stt_bench.py tests/fixtures/volume_forty.wav
    uv run python scripts/stt_bench.py --seconds 4        # record from the mic instead
"""

import argparse
import asyncio
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from jammyvoice.config.schema import SttConfig  # noqa: E402
from jammyvoice.stt.factory import make_stt  # noqa: E402

ENGINES = [("moonshine", "tiny"), ("moonshine", "base"), ("whisper", "tiny.en"), ("whisper", "base.en")]


def read_wav(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, "need 16k mono 16-bit"
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


async def record(seconds: float) -> np.ndarray:
    from jammyvoice.audio.capture import MicStream
    from jammyvoice.core.events import EventBus

    mic, frames = MicStream(None, EventBus()), []
    print(f"Recording {seconds:.0f} s... talk now")
    async for f in mic.frames():
        frames.append(f)
        if len(frames) * 512 >= seconds * 16000:
            break
    mic.close()
    return np.concatenate(frames)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", nargs="*")
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    clips = [(p, read_wav(Path(p))) for p in a.wav]
    if a.seconds:
        clips.append(("mic", asyncio.run(record(a.seconds))))
    for engine, size in ENGINES:
        stt = make_stt(SttConfig(engine=engine, size=size))
        t = time.perf_counter()
        stt.warmup()
        print(f"\n{stt.name}  (load+warmup {1000 * (time.perf_counter() - t):.0f} ms)")
        for name, audio in clips:
            times, text = [], ""
            for _ in range(a.runs):
                t = time.perf_counter()
                text = stt.transcribe(audio)
                times.append(1000 * (time.perf_counter() - t))
            print(f"  {Path(name).name:18s} {len(audio) / 16000:.1f}s audio -> {min(times):5.0f} ms  '{text}'")


if __name__ == "__main__":
    main()
