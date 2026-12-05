"""TTS interface: text in, int16 mono PCM out at `rate`."""

from typing import Protocol

import numpy as np


class TTS(Protocol):
    rate: int

    def synthesize(self, text: str) -> np.ndarray: ...
