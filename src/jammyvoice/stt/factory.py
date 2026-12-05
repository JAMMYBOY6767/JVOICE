from jammyvoice.config.loader import ConfigError
from jammyvoice.config.schema import SttConfig
from jammyvoice.stt.base import STT
from jammyvoice.stt.guarded import GuardedSTT
from jammyvoice.stt.moonshine import SIZES, MoonshineSTT
from jammyvoice.stt.whisper import WhisperSTT


def make_stt(cfg: SttConfig) -> STT:
    if cfg.engine == "moonshine":
        if cfg.size not in SIZES:
            raise ConfigError("stt.size", f"moonshine sizes are {', '.join(SIZES)}")
        return MoonshineSTT(cfg.size)
    if cfg.engine == "whisper":
        return WhisperSTT(cfg.size)
    raise ConfigError("stt.engine", "use 'moonshine' or 'whisper'")


def make_guarded_stt(cfg: SttConfig) -> GuardedSTT:
    fallback = WhisperSTT(cfg.fallback) if cfg.fallback and cfg.engine != "whisper" else None
    return GuardedSTT(make_stt(cfg), fallback)
