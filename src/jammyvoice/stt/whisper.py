"""faster-whisper fallback (CPU int8, greedy, English)."""

import threading

import numpy as np

from jammyvoice.stt.base import MIN_SAMPLES, to_float


class WhisperSTT:
    def __init__(self, size: str, device: str = "cpu"):
        self.size, self.device = size, device
        self.name = f"whisper/{size}"
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                compute = "int8" if self.device == "cpu" else "float16"
                self._model = WhisperModel(self.size, device=self.device, compute_type=compute)
        return self._model

    def warmup(self) -> None:
        self.transcribe(np.zeros(16000, dtype=np.int16))

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size < MIN_SAMPLES:
            return ""
        segs, _ = self._load().transcribe(
            to_float(audio), beam_size=1, language="en", vad_filter=False, condition_on_previous_text=False
        )
        return " ".join(s.text.strip() for s in segs).strip()
