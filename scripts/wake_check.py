"""Peak wake score per WAV (or live mic with --mic SECONDS).

  uv run python scripts/wake_check.py tests/fixtures/hey_jarvis.wav
  uv run python scripts/wake_check.py --mic 15     (say "hey jarvis" a few times)
"""

import sys
import wave

import numpy as np

from jammyvoice.wake.oww import OwwWake


def peaks(audio: np.ndarray) -> list[float]:
    w, out = OwwWake(), []
    pad = np.zeros(16000, np.int16)  # let the feature window fill and drain
    a = np.concatenate([pad, audio, pad])
    for i in range(0, a.size - 511, 512):
        out.append(w.score(a[i : i + 512]))
    return out


def main() -> None:
    if sys.argv[1] == "--mic":
        import sounddevice as sd

        from jammyvoice.audio.capture import find_device
        from jammyvoice.config.loader import load_config
        from pathlib import Path

        dev = find_device(load_config(Path("config.yaml")).audio.input_device, "input")
        secs = float(sys.argv[2])
        print(f"recording {secs:.0f}s - say 'hey jarvis' a few times")
        a = sd.rec(int(secs * 16000), samplerate=16000, channels=1, dtype="int16", device=dev)
        sd.wait()
        s = peaks(a[:, 0])
        hits = [round(i * 0.032, 1) for i in range(1, len(s)) if s[i] >= 0.5 > s[i - 1]]
        print(f"peak {max(s):.3f}  hits at s: {hits}  noise median {np.median(s):.3f}")
        return
    for path in sys.argv[1:]:
        with wave.open(path) as f:
            a = np.frombuffer(f.readframes(f.getnframes()), np.int16)
        print(f"{path}: peak {max(peaks(a)):.3f}")


if __name__ == "__main__":
    main()
