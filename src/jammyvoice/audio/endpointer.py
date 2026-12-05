"""Decides when you started and stopped talking, from per-frame speech probabilities.

Pure logic: feed one VAD probability per frame, get an event back when something
happens. No audio, no clocks, so it's fully testable.
"""

from typing import Literal

EndpointEvent = Literal["start", "end", "no_speech", "max"]


class Endpointer:
    def __init__(
        self,
        silence_ms: int = 400,
        no_speech_ms: int = 5000,
        max_ms: int = 15000,
        frame_ms: int = 32,
        speech_threshold: float = 0.5,
    ):
        self.silence_ms, self.no_speech_ms, self.max_ms = silence_ms, no_speech_ms, max_ms
        self.frame_ms, self.threshold = frame_ms, speech_threshold
        self.reset()

    def reset(self) -> None:
        self._elapsed = 0
        self._started = False
        self._silence = 0
        self._done = False
        self.speech_end_offset_ms = 0

    @property
    def elapsed_ms(self) -> int:
        return self._elapsed

    @property
    def started(self) -> bool:
        return self._started

    def feed(self, prob: float) -> EndpointEvent | None:
        if self._done:
            return None
        self._elapsed += self.frame_ms
        voiced = prob >= self.threshold
        if not self._started:
            if voiced:
                self._started = True
                self.speech_end_offset_ms = self._elapsed
                return "start"
            if self._elapsed >= self.no_speech_ms:
                return self._finish("no_speech")
            return None
        if voiced:
            self._silence = 0
            self.speech_end_offset_ms = self._elapsed
        else:
            self._silence += self.frame_ms
            if self._silence >= self.silence_ms:
                return self._finish("end")
        if self._elapsed >= self.max_ms:
            return self._finish("max")
        return None

    def _finish(self, ev: EndpointEvent) -> EndpointEvent:
        self._done = True
        return ev
