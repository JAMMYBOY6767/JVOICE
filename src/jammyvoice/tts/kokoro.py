"""Kokoro (local, CPU, free, no limit): a natural modern voice that runs on this PC.

The model and voices live in models/kokoro/ (kokoro-v1.0.int8.onnx, voices-v1.0.bin, from
github.com/thewh1teagle/kokoro-onnx releases). Nothing leaves the PC. British voices are the
b* ones: bm_george (older, posh), bm_daniel, bm_fable, bm_lewis; bf_* are female.
"""

import threading
from pathlib import Path

import numpy as np

MODEL = "kokoro-v1.0.int8.onnx"
VOICES = "voices-v1.0.bin"
RATE = 24000
MIN_SPEED, MAX_SPEED = 0.5, 2.0


def files(models_dir: Path) -> tuple[Path, Path]:
    d = Path(models_dir) / "kokoro"
    return d / MODEL, d / VOICES


def available(models_dir: Path) -> bool:
    return all(p.is_file() for p in files(models_dir))


class KokoroTTS:
    rate = RATE

    def __init__(self, voice: str, models_dir: Path, speed: float = 1.0):
        import os

        import onnxruntime as ort
        from kokoro_onnx import Kokoro

        model, voices = files(models_dir)
        # Measured on a 2-core, 4-thread laptop: all four threads, busy-waiting on each other (onnxruntime's
        # default), took 85% of the CPU; three that sleep while they wait are just as fast at 33%.
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, min(6, (os.cpu_count() or 2) - 1))
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        session = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
        self._k = Kokoro.from_session(session, str(voices))
        if voice not in self._k.get_voices():
            raise ValueError(f"Kokoro has no voice called {voice}")
        self._voice = voice
        self._lang = "en-gb" if voice.startswith("b") else "en-us"
        self._lock = threading.Lock()  # one ONNX session; serialize calls
        self.set_speed(speed)

    @property
    def name(self) -> str:
        return f"kokoro/{self._voice}"

    def set_speed(self, speed: float) -> None:
        self._speed = min(MAX_SPEED, max(MIN_SPEED, float(speed)))

    def synthesize(self, text: str) -> np.ndarray:
        text = text.strip()
        if not text:
            return np.zeros(0, dtype=np.int16)
        with self._lock:
            audio, _ = self._k.create(text, voice=self._voice, speed=self._speed, lang=self._lang)
        return (np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0) * 32767).astype(np.int16)
