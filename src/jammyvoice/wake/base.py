"""Wake word interface: one score per audio frame, 0..1."""

from typing import Protocol

import numpy as np


class WakeDetector(Protocol):
    name: str

    def score(self, frame: np.ndarray) -> float: ...

    def reset(self) -> None: ...

    def warmup(self) -> None: ...
