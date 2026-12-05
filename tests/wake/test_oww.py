import numpy as np
import pytest

from jammyvoice.wake.oww import OwwWake


def test_unknown_model_named():
    with pytest.raises(ValueError, match="hey_jarvis"):
        OwwWake("ok_computer")


def test_silence_scores_low_and_buffers_partial_frames():
    w = OwwWake()
    for _ in range(40):  # 40 * 512 = 1.3 s
        s = w.score(np.zeros(512, np.int16))
    assert s < 0.1
    assert w._buf.size < 1280  # leftover kept for the next chunk


def _peak(name):
    import wave
    from pathlib import Path

    with wave.open(str(Path(__file__).parents[1] / "fixtures" / name)) as f:
        a = np.frombuffer(f.readframes(f.getnframes()), np.int16)
    a = np.concatenate([np.zeros(16000, np.int16), a, np.zeros(16000, np.int16)])
    w = OwwWake()
    return max(w.score(a[i : i + 512]) for i in range(0, a.size - 511, 512))


def test_hey_jarvis_fires_and_other_speech_does_not():
    assert _peak("hey_jarvis.wav") > 0.9
    assert _peak("hey_jarvis_question.wav") > 0.9
    for name in ("not_wake.wav", "volume_forty.wav", "silence_room.wav", "hiss.wav"):
        assert _peak(name) < 0.2, name
