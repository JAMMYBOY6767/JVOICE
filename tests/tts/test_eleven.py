import io
import json
import logging
import urllib.error

import numpy as np
import pytest

from jammyvoice.config.schema import TtsConfig
from jammyvoice.tts.eleven import RATE, ElevenLabsTTS, make_tts

VOICE = "ynTHHllfDmGsZ3G8QJt9"


class Local:
    rate = RATE

    def __init__(self):
        self.said, self.speed = [], None

    def synthesize(self, text):
        self.said.append(text)
        return np.ones(10, np.int16)

    def set_speed(self, s):
        self.speed = s


def http_error(code, status=""):
    body = io.BytesIO(json.dumps({"detail": {"status": status}}).encode())
    return urllib.error.HTTPError("https://api.elevenlabs.io/x", code, "err", {}, body)


def make(post, speed=1.0):
    local = Local()
    return ElevenLabsTTS("sk-secret", VOICE, "eleven_flash_v2_5", speed, lambda: local, post=post), local


def test_speaks_with_the_chosen_voice_and_never_sends_more_than_the_text():
    sent = []

    def post(url, key, body, timeout):
        sent.append((url, key, body))
        return np.arange(4, dtype="<i2").tobytes()

    tts, local = make(post, speed=1.68)
    out = tts.synthesize(" Good evening, sir. ")
    assert out.tolist() == [0, 1, 2, 3] and local.said == []
    url, key, body = sent[0]
    assert VOICE in url and "pcm_22050" in url and key == "sk-secret"
    assert body == {"text": "Good evening, sir.", "model_id": "eleven_flash_v2_5", "voice_settings": {"speed": 1.2}}


def test_a_network_blip_uses_the_local_voice_for_that_sentence_only():
    calls = iter([OSError("offline"), np.zeros(2, "<i2").tobytes()])

    def post(*a):
        r = next(calls)
        if isinstance(r, Exception):
            raise r
        return r

    tts, local = make(post)
    tts.synthesize("one")
    tts.synthesize("two")
    assert local.said == ["one"] and tts.off is None


@pytest.mark.parametrize("err", [http_error(401), http_error(402), http_error(429, "quota_exceeded")])
def test_bad_key_or_no_credit_turns_it_off(err, caplog):
    n = []

    def post(*a):
        n.append(1)
        raise err

    tts, local = make(post)
    with caplog.at_level(logging.WARNING):
        tts.synthesize("one")
        tts.synthesize("two")
    assert len(n) == 1 and local.said == ["one", "two"] and tts.off and tts.name.startswith("piper")
    assert "sk-secret" not in caplog.text


def test_busy_server_is_not_fatal():
    def post(*a):
        raise http_error(429, "too_many_concurrent_requests")

    tts, local = make(post)
    tts.synthesize("one")
    assert tts.off is None and local.said == ["one"]


def test_bad_voice_id_refused():
    with pytest.raises(ValueError):
        ElevenLabsTTS("k", "../v1/user", "m", 1.0, Local)


def test_no_key_means_the_local_voice(tmp_path, monkeypatch):
    import jammyvoice.tts.piper as piper

    monkeypatch.setattr(piper, "PiperTTS", lambda voice, d, speed: ("piper", voice))
    cfg = TtsConfig(engine="elevenlabs", eleven_voice=VOICE)
    assert make_tts(cfg, None, tmp_path) == ("piper", "en_GB-alan-medium")
    assert isinstance(make_tts(cfg, "k", tmp_path), ElevenLabsTTS)


def test_key_read_from_env(tmp_path):
    from jammyvoice.config.loader import load_secrets

    env = tmp_path / ".env"
    env.write_text("NVIDIA_API_KEY=a\nNVIDIA_MODEL=m\nJAMMYVOICE_API_TOKEN=t\n")
    assert load_secrets(env, environ={}).elevenlabs_api_key is None
    env.write_text("NVIDIA_API_KEY=a\nNVIDIA_MODEL=m\nJAMMYVOICE_API_TOKEN=t\nELEVENLABS_API_KEY=sk-x\n")
    s = load_secrets(env, environ={})
    assert s.elevenlabs_api_key.get_secret_value() == "sk-x" and "sk-x" not in repr(s)
