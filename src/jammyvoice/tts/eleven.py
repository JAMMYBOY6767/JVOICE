"""ElevenLabs voice (online), with the local Piper voice behind it.

Only the sentence being spoken is sent. The key comes from .env (ELEVENLABS_API_KEY) and is
never logged. Any failure speaks that sentence with the local voice instead; a rejected key or
used-up credit turns ElevenLabs off until restart, so every sentence doesn't wait on a dead call.
"""

import json
import logging
import re
import threading
import urllib.error
import urllib.request
from collections.abc import Callable

import numpy as np

log = logging.getLogger(__name__)

RATE = 22050  # same as the local voice: a fallback mid-reply needs no resampling
URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=pcm_22050"
VOICE_ID = re.compile(r"[A-Za-z0-9]{10,40}")
MIN_SPEED, MAX_SPEED = 0.7, 1.2  # what ElevenLabs accepts
_FATAL = {401: "the key was rejected", 402: "the plan doesn't allow it or the credit is used up",
          403: "the key isn't allowed to do that", 404: "that voice wasn't found"}


def _post(url: str, key: str, body: dict, timeout: float) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"xi-api-key": key, "Content-Type": "application/json",
                                          "Accept": "audio/pcm"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 -- fixed https URL
        return r.read()


def _reason(e: urllib.error.HTTPError) -> str:
    """ElevenLabs says why in the body ({"detail": {"status": "quota_exceeded", ...}})."""
    try:
        detail = json.loads(e.read().decode("utf-8", "replace")).get("detail")
        status = detail.get("status") if isinstance(detail, dict) else None
        return str(status or "")[:60]
    except Exception:  # noqa: BLE001
        return ""


def _resample(pcm: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or not pcm.size:
        return pcm
    n = int(round(pcm.size * dst / src))
    return np.interp(np.linspace(0, pcm.size - 1, n), np.arange(pcm.size), pcm).astype(np.int16)


class ElevenLabsTTS:
    rate = RATE

    def __init__(self, key: str, voice: str, model: str, speed: float, local: Callable[[], object],
                 post: Callable[[str, str, dict, float], bytes] = _post, timeout: float = 8.0):
        if not VOICE_ID.fullmatch(voice):
            raise ValueError("an ElevenLabs voice id is 10-40 letters and digits")
        self._key, self._voice, self._model = key, voice, model
        self._make_local, self._local = local, None
        self._post, self._timeout = post, timeout
        self._lock = threading.Lock()
        self.off: str | None = None  # why ElevenLabs was turned off, if it was
        self.set_speed(speed)

    @property
    def name(self) -> str:
        return "piper (ElevenLabs off)" if self.off else "elevenlabs"

    def set_speed(self, speed: float) -> None:
        self._speed = min(MAX_SPEED, max(MIN_SPEED, speed))
        if self._local is not None and hasattr(self._local, "set_speed"):
            self._local.set_speed(speed)
        self._wanted = speed

    def _local_voice(self, text: str) -> np.ndarray:
        with self._lock:
            if self._local is None:
                self._local = self._make_local()
                if hasattr(self._local, "set_speed"):
                    self._local.set_speed(self._wanted)
        return _resample(self._local.synthesize(text), self._local.rate, RATE)

    def synthesize(self, text: str) -> np.ndarray:
        text = text.strip()
        if not text:
            return np.zeros(0, np.int16)
        if self.off:
            return self._local_voice(text)
        body = {"text": text, "model_id": self._model, "voice_settings": {"speed": self._speed}}
        try:
            raw = self._post(URL.format(voice=self._voice), self._key, body, self._timeout)
        except urllib.error.HTTPError as e:
            why = _reason(e)
            if e.code in _FATAL or why == "quota_exceeded":
                self.off = _FATAL.get(e.code, "the credit is used up")
                log.warning("ElevenLabs is off until restart; using the local voice",
                            extra={"http": e.code, "why": self.off, "detail": why})
            else:
                log.warning("ElevenLabs failed; this sentence uses the local voice",
                            extra={"http": e.code, "detail": why})
            return self._local_voice(text)
        except (OSError, TimeoutError) as e:  # offline, DNS, timeout
            log.warning("ElevenLabs unreachable; this sentence uses the local voice", extra={"error": type(e).__name__})
            return self._local_voice(text)
        pcm = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.int16)
        return pcm if pcm.size else self._local_voice(text)


def make_tts(cfg, eleven_key: str | None, models_dir):
    """The voice config.yaml asks for. The local voice behind it (for ElevenLabs without a key or
    out of credit) is Kokoro when its files are there, else Piper."""
    from jammyvoice.tts.piper import PiperTTS

    def piper():
        return PiperTTS(cfg.voice, models_dir, cfg.speed)

    def local():
        from jammyvoice.tts import kokoro

        if kokoro.available(models_dir):
            try:
                return kokoro.KokoroTTS(cfg.kokoro_voice, models_dir, cfg.speed)
            except Exception:  # noqa: BLE001 -- a broken Kokoro must not leave me mute
                log.warning("Kokoro voice failed to load; using Piper", exc_info=True)
        elif cfg.engine == "kokoro":
            log.warning("tts.engine is kokoro but models/kokoro/ is missing its files; using Piper")
        return piper()

    if cfg.engine == "elevenlabs":
        if eleven_key:
            return ElevenLabsTTS(eleven_key, cfg.eleven_voice, cfg.eleven_model, cfg.speed, local)
        log.warning("tts.engine is elevenlabs but .env has no ELEVENLABS_API_KEY; using the local voice")
    return local()
