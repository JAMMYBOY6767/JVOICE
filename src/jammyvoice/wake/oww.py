"""openWakeWord "hey jarvis" (ONNX, bundled with the package, no download).

openWakeWord eats 1280-sample (80 ms) chunks; mic frames are 512, so we buffer.
score() returns the newest score, or the last one when no chunk completed.
"""

import os
import threading

import numpy as np

CHUNK = 1280
_MODELS = {"hey_jarvis": "hey_jarvis_v0.1"}


def _resources() -> str:
    import openwakeword

    return os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models")


class OwwWake:
    def __init__(self, model: str = "hey_jarvis"):
        if model not in _MODELS:
            raise ValueError(f"unknown wake model {model!r}; choose from {sorted(_MODELS)}")
        self.name = model
        self._key = _MODELS[model]
        self._model = None
        self._buf = np.zeros(0, np.int16)
        self._last = 0.0
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            import warnings

            from openwakeword.model import Model

            with warnings.catch_warnings():  # it asks for CUDA first; we have no GPU, CPU is fine
                warnings.simplefilter("ignore", UserWarning)
                self._model = Model(wakeword_model_paths=[os.path.join(_resources(), self._key + ".onnx")])
        return self._model

    def warmup(self) -> None:
        with self._lock:
            m = self._load()
            m.predict(np.zeros(CHUNK, np.int16))
            m.reset()

    def score(self, frame: np.ndarray) -> float:
        with self._lock:
            m = self._load()
            self._buf = np.concatenate([self._buf, frame.astype(np.int16)])
            while self._buf.size >= CHUNK:
                chunk, self._buf = self._buf[:CHUNK], self._buf[CHUNK:]
                self._last = float(m.predict(chunk)[self._key])
            return self._last

    def reset(self) -> None:
        """After a hit: clear history so the same 'hey jarvis' can't fire twice."""
        with self._lock:
            if self._model is not None:
                self._model.reset()
            self._buf, self._last = np.zeros(0, np.int16), 0.0
