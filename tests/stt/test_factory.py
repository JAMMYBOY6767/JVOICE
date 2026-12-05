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
