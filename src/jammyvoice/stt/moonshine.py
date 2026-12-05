"""Moonshine (ONNX, CPU). Built for short commands on weak hardware."""

import threading

import numpy as np

from jammyvoice.stt.base import MIN_SAMPLES, to_float

SIZES = ("tiny", "base")
MAX_SAMPLES = 16000 * 60  # model limit is 64 s


class MoonshineSTT:
    def __init__(self, size: str):
        self.size = size
        self.name = f"moonshine/{size}"
        self._model = None
        self._tok = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from moonshine_onnx import MoonshineOnnxModel, load_tokenizer

                self._model = MoonshineOnnxModel(model_name=self.name)
                self._tok = load_tokenizer()
        return self._model

    def warmup(self) -> None:
        self.transcribe(np.zeros(16000, dtype=np.int16))

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size < MIN_SAMPLES:
            return ""
        model = self._load()
        x = to_float(audio[:MAX_SAMPLES])[None, :]
        tokens = model.generate(x)
        return self._tok.decode_batch(tokens)[0].strip()
