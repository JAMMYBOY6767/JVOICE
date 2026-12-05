import numpy as np
import pytest

from jammyvoice.config.loader import ConfigError
from jammyvoice.config.schema import SttConfig
from jammyvoice.stt.factory import make_stt
from jammyvoice.stt.moonshine import MoonshineSTT
from jammyvoice.stt.whisper import WhisperSTT


def test_moonshine_selected_and_lazy():
    stt = make_stt(SttConfig(engine="moonshine", size="base"))
    assert isinstance(stt, MoonshineSTT)
    assert stt.name == "moonshine/base"
    assert stt._model is None  # nothing downloaded until first use


def test_whisper_selected():
    stt = make_stt(SttConfig(engine="whisper", size="tiny.en"))
    assert isinstance(stt, WhisperSTT)
    assert stt.name == "whisper/tiny.en"


def test_unknown_engine_names_key():
    with pytest.raises(ConfigError) as e:
        make_stt(SttConfig(engine="siri", size="base"))
    assert "stt.engine" in str(e.value)


def test_bad_moonshine_size_names_key():
    with pytest.raises(ConfigError) as e:
        make_stt(SttConfig(engine="moonshine", size="huge"))
    assert "stt.size" in str(e.value)


def test_too_short_audio_returns_empty_without_loading():
    stt = make_stt(SttConfig(engine="moonshine", size="tiny"))
    assert stt.transcribe(np.zeros(800, dtype=np.int16)) == ""  # 50 ms: below model minimum
    assert stt._model is None


def test_guarded_default_has_whisper_fallback():
    from jammyvoice.stt.factory import make_guarded_stt

    g = make_guarded_stt(SttConfig())
    assert g.name == "moonshine/base+whisper/tiny.en"


def test_guarded_fallback_can_be_off():
    from jammyvoice.stt.factory import make_guarded_stt

    assert make_guarded_stt(SttConfig(fallback=None)).fallback is None


def test_moonshine_token_budget_scales_with_audio():
    from jammyvoice.stt.moonshine import token_budget

    assert token_budget(16000) < token_budget(16000 * 5) <= 192
    assert token_budget(16000) >= 10  # a 1 s clip still fits a short sentence


def test_hearing_presets_round_trip():
    from jammyvoice.config.schema import SttConfig
    from jammyvoice.stt.factory import HEARING, hearing_of

    for name, v in HEARING.items():
        assert hearing_of(SttConfig(**v)) == name
    assert hearing_of(SttConfig(engine="whisper", size="small.en")) == "custom"
