"""Piper (local, CPU). Speed maps to Piper's length_scale (higher speed = shorter)."""

import threading
from pathlib import Path

import numpy as np

from jammyvoice.tts.voices import ensure_voice


class PiperTTS:
    def __init__(self, voice: str, models_dir: Path, speed: float = 1.0):
        from piper_tts import PiperVoice, SynthesisConfig

        self._voice = PiperVoice.load(str(ensure_voice(voice, models_dir)))
        self._cfg = SynthesisConfig(length_scale=1.0 / speed)
        self.rate: int = self._voice.config.sample_rate
        self._lock = threading.Lock()  # one ONNX session; serialize calls

    def set_speed(self, speed: float) -> None:
        from piper_tts import SynthesisConfig

        with self._lock:
            self._cfg = SynthesisConfig(length_scale=1.0 / speed)

    def synthesize(self, text: str) -> np.ndarray:
        text = text.strip()
        if not text:
            return np.zeros(0, dtype=np.int16)
        with self._lock:
            parts = [c.audio_int16_array for c in self._voice.synthesize(text, self._cfg)]
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)
