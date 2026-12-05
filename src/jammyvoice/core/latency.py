"""Per-turn stage stamps. The latency target is SPEECH_END -> FIRST_AUDIO (the reply,
never the "Sir?" ack, which is reported apart as `ack`)."""

import time
from collections.abc import Callable

SPEECH_END = "speech_end"
ACK_AUDIO = "ack_audio"
STT_DONE = "stt_done"
ROUTED = "routed"
FIRST_TOKEN = "first_token"
FIRST_AUDIO = "first_audio"

# (report name, start stage, end stage)
_SPANS = [
    ("ack", SPEECH_END, ACK_AUDIO),
    ("stt", SPEECH_END, STT_DONE),
    ("route", STT_DONE, ROUTED),
    ("llm_ttft", ROUTED, FIRST_TOKEN),
    ("tts_first", FIRST_TOKEN, FIRST_AUDIO),
    ("total", SPEECH_END, FIRST_AUDIO),
]


class TurnTimer:
    def __init__(self, turn_id: str, clock: Callable[[], float] = time.perf_counter):
        self.turn_id = turn_id
        self._clock = clock
        self._t: dict[str, float] = {}

    def mark(self, stage: str, at: float | None = None) -> None:
        """`at` backdates a stamp (same clock), e.g. speech end = last voiced frame."""
        self._t.setdefault(stage, self._clock() if at is None else at)  # first mark wins

    def durations(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for name, a, b in _SPANS:
            if a in self._t and b in self._t:
                out[name] = round((self._t[b] - self._t[a]) * 1000)
        return out
