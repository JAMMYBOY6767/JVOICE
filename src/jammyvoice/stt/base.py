"""STT interface: int16 16 kHz mono in, stripped text out ("" if nothing heard)."""

from typing import Protocol

import numpy as np

MIN_SAMPLES = 1600  # 0.1 s: below this nothing useful can be heard


class STT(Protocol):
    name: str

    def transcribe(self, audio: np.ndarray) -> str: ...

    def warmup(self) -> None: ...


def to_float(audio: np.ndarray) -> np.ndarray:
    return audio.astype(np.float32) / 32768.0
