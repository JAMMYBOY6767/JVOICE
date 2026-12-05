"""Wrap an STT engine: trim silence first, and retry with a fallback engine when the
primary hears nothing although the clip clearly holds speech.

Why: Moonshine returns "" if ~1.5 s of silence comes before the words (measured in
phase 2), which push-to-talk always has. Whisper doesn't, but is 3x slower, so it
only runs on that miss.
"""

import logging
import threading

import numpy as np

from jammyvoice.audio.trim import speech_seconds, trim_silence
from jammyvoice.stt.base import STT

log = logging.getLogger(__name__)


def looks_hallucinated(text: str) -> bool:
    """Models loop on noise ("4, 4, 4, 4...", "check check check..."). Live run."""
    w = [x.strip(".,!?;:'\"").lower() for x in text.split()]
    w = [x for x in w if x]
    if len(w) < 6:
        return False
    top = max(w.count(x) for x in set(w))
    return top / len(w) >= 0.5


def level(clip: np.ndarray) -> int:
    """How loud the speech was (95th percentile of 20 ms RMS): logged, never the audio."""
    if clip.size < 320:
        return 0
    n = clip.size // 320
    f = clip[: n * 320].astype(np.float32).reshape(n, 320)
    return int(np.percentile(np.sqrt((f**2).mean(axis=1)), 95))


def louder(clip: np.ndarray, target: float = 6000.0, max_gain: float = 8.0) -> np.ndarray:
    """Quiet speech (far from the mic, soft voice) is raised to a normal level before STT."""
    lvl = level(clip)
    if lvl <= 0 or lvl >= target / 1.5:
        return clip
    gain = min(max_gain, target / lvl)
    return np.clip(clip.astype(np.float32) * gain, -32768, 32767).astype(np.int16)


class GuardedSTT:
    def __init__(self, primary: STT, fallback: STT | None, min_speech_s: float = 0.3):
        self.primary, self.fallback, self.min_speech_s = primary, fallback, min_speech_s
        self.name = primary.name + (f"+{fallback.name}" if fallback else "")
        self.last_engine = ""
        self.last_level = 0
        # the kill listener and a turn may transcribe at once; engines aren't promised
        # to be thread-safe, and a 0.2 s wait is harmless
        self._lock = threading.Lock()

    def set_vocabulary(self, words) -> None:
        """() -> names. Given to every Whisper engine here as a spelling hint."""
        for e in (self.primary, self.fallback):
            if e is not None and hasattr(e, "vocabulary"):
                e.vocabulary = words

    def warmup(self) -> None:
        self.primary.warmup()
        if self.fallback:
            self.fallback.warmup()

    def transcribe_quick(self, audio: np.ndarray) -> str:
        """Primary engine only, no fallback: for the kill-phrase listener, where a
        0.8 s Whisper retry on our own echo would only waste CPU."""
        clip = trim_silence(audio)
        if not clip.size:
            return ""
        clip = louder(clip)
        with self._lock:
            text = self.primary.transcribe(clip)
        return "" if looks_hallucinated(text) else text

    def transcribe(self, audio: np.ndarray) -> str:
        with self._lock:
            return self._transcribe(audio)

    def _transcribe(self, audio: np.ndarray) -> str:
        self.last_level = level(audio)  # before trimming: a silent press shows as ~10, not 0
        clip = trim_silence(audio)
        self.last_engine = ""
        if clip.size == 0:
            return ""
        clip = louder(clip)
        text = self.primary.transcribe(clip)
        self.last_engine = self.primary.name
        if looks_hallucinated(text):
            log.info("stt loop dropped", extra={"engine": self.primary.name, "chars": len(text)})
            text = ""
        if text or self.fallback is None:
            return text
        speech = speech_seconds(clip)
        if speech < self.min_speech_s:
            return ""
        log.info("stt fallback", extra={"primary": self.primary.name, "speech_s": round(speech, 2)})
        self.last_engine = self.fallback.name
        text = self.fallback.transcribe(clip)
        return "" if looks_hallucinated(text) else text
