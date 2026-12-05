"""faster-whisper fallback (CPU int8, greedy, English)."""

import os
import threading

import numpy as np

from jammyvoice.stt.base import MIN_SAMPLES, to_float


class WhisperSTT:
    def __init__(self, size: str, device: str = "cpu"):
        self.size, self.device = size, device
        self.name = f"whisper/{size}"
        self._model = None
        self._lock = threading.Lock()
        self.vocabulary = None  # () -> list of names to listen out for ("OderSo", "Claude")

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                compute = "int8" if self.device == "cpu" else "float16"
                self._model = WhisperModel(self.size, device=self.device, compute_type=compute,
                                           cpu_threads=max(1, (os.cpu_count() or 2) // 2))
                # half the cores: the wake word and voice detection must keep up in real time
        return self._model

    def warmup(self) -> None:
        self.transcribe(np.zeros(16000, dtype=np.int16))

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size < MIN_SAMPLES:
            return ""
        words = self.vocabulary() if self.vocabulary else []
        # a hint, not a script: Whisper spells these names right when it hears them
        prompt = ("Names: " + ", ".join(words) + ".") if words else None
        segs, _ = self._load().transcribe(
            to_float(audio), beam_size=1, language="en", vad_filter=False, condition_on_previous_text=False,
            initial_prompt=prompt, without_timestamps=True,
        )
        return " ".join(s.text.strip() for s in segs).strip()
