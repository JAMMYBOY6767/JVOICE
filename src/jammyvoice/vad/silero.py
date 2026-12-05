"""Silero VAD via onnxruntime (no torch). Uses the model file openWakeWord ships.

The model keeps an LSTM state (h, c) between calls, so reset() between utterances.
Frames must be 512 samples at 16 kHz (32 ms), which is the mic block size.
"""

import os
import threading

import numpy as np

FRAME = 512


class SileroVAD:
    def __init__(self, rate: int = 16000):
        self._rate = np.array(rate, dtype=np.int64)
        self._sess = None
        self._lock = threading.Lock()
        self.reset()

    def _load(self):
        if self._sess is None:
            import onnxruntime as ort
            import openwakeword

            path = os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models", "silero_vad.onnx")
            opts = ort.SessionOptions()
            opts.inter_op_num_threads = opts.intra_op_num_threads = 1
            self._sess = ort.InferenceSession(path, sess_options=opts, providers=["CPUExecutionProvider"])
        return self._sess

    def reset(self) -> None:
        self._h = np.zeros((2, 1, 64), np.float32)
        self._c = np.zeros((2, 1, 64), np.float32)

    def prob(self, frame: np.ndarray) -> float:
        """Max probability over the 512-sample pieces of `frame`."""
        with self._lock:
            s = self._load()
            x = frame.astype(np.float32) / 32768.0
            best = 0.0
            for i in range(0, x.size - FRAME + 1, FRAME):
                out, self._h, self._c = s.run(
                    None, {"input": x[None, i : i + FRAME], "sr": self._rate, "h": self._h, "c": self._c}
                )
                best = max(best, float(out[0][0]))
            return best
