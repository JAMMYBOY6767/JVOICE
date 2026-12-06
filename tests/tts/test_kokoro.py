from pathlib import Path

import numpy as np
import pytest

from jammyvoice.config.schema import TtsConfig
from jammyvoice.tts import kokoro
from jammyvoice.tts.eleven import ElevenLabsTTS, make_tts

MODELS = Path(__file__).parents[2] / "models"


@pytest.fixture
def fakes(monkeypatch):
    import jammyvoice.tts.piper as piper

    monkeypatch.setattr(piper, "PiperTTS", lambda voice, d, speed: ("piper", voice))
    monkeypatch.setattr(kokoro, "KokoroTTS", lambda voice, d, speed: ("kokoro", voice))


def test_kokoro_when_its_files_are_there(tmp_path, fakes, monkeypatch):
    cfg = TtsConfig(engine="kokoro")
    assert make_tts(cfg, None, tmp_path) == ("piper", "en_GB-alan-medium")  # no files yet: never mute
    monkeypatch.setattr(kokoro, "available", lambda d: True)
    assert make_tts(cfg, None, tmp_path) == ("kokoro", "bm_george")


def test_elevenlabs_out_of_credit_falls_back_to_kokoro(tmp_path, fakes, monkeypatch):
    monkeypatch.setattr(kokoro, "available", lambda d: True)
    tts = make_tts(TtsConfig(engine="elevenlabs", eleven_voice="onwK4e9ZLuTAKqWW03F9"), "k", tmp_path)
    assert isinstance(tts, ElevenLabsTTS) and tts._make_local() == ("kokoro", "bm_george")


def test_a_broken_kokoro_falls_back_to_piper(tmp_path, monkeypatch):
    import jammyvoice.tts.piper as piper

    def boom(*a):
        raise RuntimeError("bad model")

    monkeypatch.setattr(piper, "PiperTTS", lambda voice, d, speed: ("piper", voice))
    monkeypatch.setattr(kokoro, "available", lambda d: True)
    monkeypatch.setattr(kokoro, "KokoroTTS", boom)
    assert make_tts(TtsConfig(engine="kokoro"), None, tmp_path) == ("piper", "en_GB-alan-medium")


@pytest.mark.skipif(not kokoro.available(MODELS), reason="models/kokoro not downloaded")
def test_the_real_voice_speaks():
    tts = kokoro.KokoroTTS("bm_george", MODELS, 1.0)
    pcm = tts.synthesize("Good evening, sir.")
    assert pcm.dtype == np.int16 and 0.5 < pcm.size / tts.rate < 4 and np.abs(pcm).max() > 1000
    assert tts.synthesize("  ").size == 0
    with pytest.raises(ValueError):
        kokoro.KokoroTTS("xx_nobody", MODELS, 1.0)
