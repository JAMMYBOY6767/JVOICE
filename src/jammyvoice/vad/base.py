"""Voice activity interface: speech probability for one frame, 0..1."""

from typing import Protocol

import numpy as np


class VAD(Protocol):
    def prob(self, frame: np.ndarray) -> float: ...

    def reset(self) -> None: ...
