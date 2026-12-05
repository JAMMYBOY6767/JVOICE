import wave
from pathlib import Path

import numpy as np

from jammyvoice.vad.silero import FRAME, SileroVAD

FIX = Path(__file__).parents[1] / "fixtures"


def load(name):
    with wave.open(str(FIX / name)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)


def probs(audio):
    v = SileroVAD()
    return [v.prob(audio[i : i + FRAME]) for i in range(0, audio.size - FRAME + 1, FRAME)]


def test_speech_clip_has_speech():
    assert max(probs(load("volume_forty.wav"))) > 0.8


def test_room_silence_and_hum_have_none():
    for name in ("silence_room.wav", "hum.wav"):
        assert max(probs(load(name))) < 0.5, name
