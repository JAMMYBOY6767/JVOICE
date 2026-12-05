import numpy as np

from jammyvoice.stt.guarded import GuardedSTT

SR = 16000
rng = np.random.default_rng(0)


def speech_clip(lead=1.5, speech=1.0, trail=1.0) -> np.ndarray:
    t = np.arange(int(speech * SR)) / SR
    parts = [rng.normal(0, 15, int(lead * SR)), 3000 * np.sin(2 * np.pi * 220 * t), rng.normal(0, 15, int(trail * SR))]
    return np.concatenate(parts).astype(np.int16)


class Engine:
    """Records what it was given; answers from a script."""

    def __init__(self, name, answers):
        self.name, self._answers, self.seen = name, list(answers), []

    def transcribe(self, audio):
        self.seen.append(audio.size)
        return self._answers.pop(0)

    def warmup(self):
        self.seen.append("warm")


def test_primary_gets_trimmed_audio():
    p = Engine("moon", ["hello"])
    g = GuardedSTT(p, fallback=None)
    a = speech_clip()
    assert g.transcribe(a) == "hello"
    assert p.seen[0] < a.size * 0.6  # leading/trailing silence removed


def test_silence_never_reaches_engines():
    p, f = Engine("moon", []), Engine("whisper", [])
    g = GuardedSTT(p, fallback=f)
    assert g.transcribe(rng.normal(0, 15, 3 * SR).astype(np.int16)) == ""
    assert p.seen == [] and f.seen == []


def test_fallback_used_when_primary_empty_but_speech_present():
    p, f = Engine("moon", [""]), Engine("whisper", ["who wrote it"])
    g = GuardedSTT(p, fallback=f)
    assert g.transcribe(speech_clip()) == "who wrote it"
    assert g.last_engine == "whisper"


def test_no_fallback_for_tiny_blip():
    p, f = Engine("moon", [""]), Engine("whisper", ["phantom"])
    g = GuardedSTT(p, fallback=f, min_speech_s=0.3)
    assert g.transcribe(speech_clip(speech=0.1)) == ""
    assert f.seen == []


def test_name_and_warmup_cover_both():
    p, f = Engine("moon", []), Engine("whisper", [])
    g = GuardedSTT(p, fallback=f)
    g.warmup()
    assert p.seen == ["warm"] and f.seen == ["warm"]
    assert g.name == "moon+whisper"


def test_hallucinated_repeats_count_as_nothing():
    from jammyvoice.stt.guarded import looks_hallucinated

    assert looks_hallucinated("4, 4, 4, 4, 4, 4, 4, 4, 4, 4")
    assert looks_hallucinated("Check check check check check check check")
    assert not looks_hallucinated("Tell me a long story")
    assert not looks_hallucinated("no no no")  # short repeats are real speech
    assert not looks_hallucinated("set a timer for five minutes and then five more minutes")


def test_primary_loop_falls_back():
    p, f = Engine("moon", ["4, 4, 4, 4, 4, 4, 4, 4"]), Engine("whisper", ["four"])
    g = GuardedSTT(p, fallback=f)
    assert g.transcribe(speech_clip()) == "four"


def test_quick_drops_loops():
    p = Engine("moon", ["check check check check check check"])
    assert GuardedSTT(p, fallback=None).transcribe_quick(speech_clip()) == ""


def test_quiet_speech_is_raised_loud_speech_left_alone():
    from jammyvoice.stt.guarded import level, louder

    t = np.arange(SR) / SR
    quiet = (300 * np.sin(2 * np.pi * 220 * t)).astype(np.int16)
    up = louder(quiet)
    assert level(up) > 4 * level(quiet) and np.abs(up).max() <= 32767
    loud = (9000 * np.sin(2 * np.pi * 220 * t)).astype(np.int16)
    assert louder(loud) is loud


def test_vocabulary_reaches_whisper_engines_only():
    from jammyvoice.stt.whisper import WhisperSTT

    w = WhisperSTT("tiny.en")
    g = GuardedSTT(Engine("moonshine", []), w)
    g.set_vocabulary(lambda: ["OderSo"])
    assert w.vocabulary() == ["OderSo"] and not hasattr(g.primary, "vocabulary")


def test_whisper_gets_the_names_as_a_hint():
    from jammyvoice.stt.whisper import WhisperSTT

    seen = {}

    class Model:
        def transcribe(self, audio, **kw):
            seen.update(kw)
            return [type("S", (), {"text": " Open OderSo."})()], None

    w = WhisperSTT("tiny.en")
    w._model = Model()
    w.vocabulary = lambda: ["OderSo", "Claude"]
    assert w.transcribe(np.ones(SR, np.int16)) == "Open OderSo."
    assert seen["initial_prompt"] == "Names: OderSo, Claude."
