"""Tutorial mode: watch the screen and say the next step toward what you're doing.

The tutor only decides; everything it touches is handed in. It looks (one screenshot to the
vision model) when the screen has changed since the last look and then stopped changing, or
when you say "next". The quick change check uses a tiny grey fingerprint that never leaves the
PC. It never clicks or types: what it says is only spoken and shown.
"""

import difflib
import logging
import re
import time
from collections.abc import Awaitable, Callable

import numpy as np

from jammyvoice.config.schema import TutorialConfig

log = logging.getLogger(__name__)

MAX_BACKOFF_S = 30.0
_REPEAT = 0.85  # a step this close to the last one is the same step
_KEEP = 6  # steps the model is reminded of


def _diff(a: bytes | None, b: bytes | None) -> float:
    if a is None or b is None or len(a) != len(b) or not a:
        return float("inf")
    return float(np.abs(np.frombuffer(a, np.uint8).astype(np.int16) - np.frombuffer(b, np.uint8)).mean())


def parse(reply: str) -> tuple[str, str]:
    """('same' | 'done' | 'unsure' | 'step' | 'empty', text)."""
    r = reply.strip().strip("\"'")
    word = re.match(r"(same|done|unsure)\b[\s.:!-]*", r, re.I)
    if word:
        kind, rest = word.group(1).lower(), r[word.end():].strip()
        if kind == "same" and not rest:
            return "same", ""
        if kind != "same":
            return kind, rest
    return ("step", r) if r else ("empty", "")


class Tutor:
    def __init__(self, cfg: TutorialConfig, address: str,
                 fingerprint: Callable[[], Awaitable[bytes]],
                 look: Callable[[str, list[str]], Awaitable[str]],
                 say: Callable[[str], None],
                 is_idle: Callable[[], bool],
                 on_sign: Callable[[str | None], None],
                 clock: Callable[[], float] = time.monotonic):
        self.cfg, self.a = cfg, address
        self._fingerprint, self._look, self._say = fingerprint, look, say
        self._is_idle, self._on_sign, self._clock = is_idle, on_sign, clock
        self.goal: str | None = None
        self._gen = 0
        self._reset()

    def _reset(self) -> None:
        self.steps: list[str] = []
        self._force = False
        self._busy = False
        self._look_fp: bytes | None = None
        self._prev_fp: bytes | None = None
        self._last_look = float("-inf")
        self._last_progress = self._clock()
        self._fails = 0
        self._retry_at = float("-inf")
        self._unsure_said = False
        self.looks = 0

    @property
    def active(self) -> bool:
        return self.goal is not None

    def start(self, goal: str, announce: bool = True) -> str:
        """Returns the opening line; announce=False when the caller says it (mid-turn)."""
        self._gen += 1
        self.goal = " ".join(goal.split())[:200]
        self._reset()
        self._force = True
        log.info("tutorial start", extra={"goal": self.goal})
        self._on_sign(self.goal)
        line = f"Right, {self.a}. I'll watch and tell you each step."
        if announce:
            self._say(line)
        return line

    def stop(self, reason: str) -> None:
        if self.goal is None:
            return
        self._gen += 1
        log.info("tutorial stop", extra={"reason": reason, "looks": self.looks, "steps": len(self.steps)})
        self.goal = None
        self._reset()
        self._on_sign(None)

    def next(self) -> None:
        """'Next', 'what now?': look as soon as I'm free."""
        if self.active:
            self._force = True
            self._last_progress = self._clock()

    async def tick(self) -> None:
        if not self.active or self._busy:
            return
        now = self._clock()
        if now - self._last_progress > self.cfg.idle_stop_min * 60:
            self.stop("idle")
            self._say(f"I'll stop watching now, {self.a}.")
            return
        if not self._is_idle():
            return
        gen = self._gen
        fp = await self._fingerprint()
        if gen != self._gen:
            return
        changed = _diff(fp, self._look_fp) > self.cfg.change_threshold
        settled = _diff(fp, self._prev_fp) <= self.cfg.change_threshold
        self._prev_fp = fp
        if now < self._retry_at:
            return
        if not (self._force or (changed and settled and now - self._last_look >= self.cfg.look_every_s)):
            return
        await self._look_now(fp, now)

    async def _look_now(self, fp: bytes, now: float) -> None:
        gen = self._gen
        self._force, self._busy = False, True
        self._last_look, self._look_fp = now, fp
        self.looks += 1
        try:
            reply = await self._look(self.goal or "", self.steps[-_KEEP:])
            kind, text = parse(reply)
            if kind == "empty":
                raise ValueError("empty reply")
        except Exception as e:  # noqa: BLE001 -- network, model, capture: try again later
            if gen != self._gen:
                return
            self._fails += 1
            log.warning("tutorial look failed", extra={"error": type(e).__name__, "fails": self._fails})
            self._force = True  # retry once the back-off is over
            if self._fails >= 2:
                self._retry_at = now + min(MAX_BACKOFF_S, self.cfg.look_every_s * 2 ** (self._fails - 1))
            if self._fails == 2:
                self._say(f"I can't see the screen right now, {self.a}.")
            return
        finally:
            if gen == self._gen:
                self._busy = False
        if gen != self._gen:
            return  # stopped or restarted while looking: this answer is stale
        self._fails, self._retry_at = 0, float("-inf")
        if kind == "same":
            return
        if kind == "done":
            self.stop("done")
            self._say(text or f"That's done, {self.a}.")
            return
        if kind == "unsure":
            if not self._unsure_said:
                self._unsure_said = True
                self._say(text or f"I'm not sure what's on screen, {self.a}.")
            return
        last = self.steps[-1] if self.steps else ""
        if last and difflib.SequenceMatcher(None, last.lower(), text.lower()).ratio() >= _REPEAT:
            return
        self.steps.append(text)
        self._unsure_said = False
        self._last_progress = now
        log.info("tutorial step", extra={"step": text})
        self._say(text)
