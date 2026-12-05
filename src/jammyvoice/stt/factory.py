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


# Settings > Hearing. Measured on this i5-6300U: moonshine 0.25 s, whisper tiny.en 0.8 s,
# base.en 1.7 s per command; with the names hint whisper got the hard names right.
HEARING = {
    "fast": {"engine": "moonshine", "size": "base", "fallback": "tiny.en"},
    "balanced": {"engine": "whisper", "size": "tiny.en", "fallback": None},
    "accurate": {"engine": "whisper", "size": "base.en", "fallback": None},
}


def hearing_of(cfg: SttConfig) -> str:
    for name, v in HEARING.items():
        if (cfg.engine, cfg.size) == (v["engine"], v["size"]):
            return name
    return "custom"


def make_guarded_stt(cfg: SttConfig) -> GuardedSTT:
    fallback = WhisperSTT(cfg.fallback) if cfg.fallback and cfg.engine != "whisper" else None
    return GuardedSTT(make_stt(cfg), fallback)
