import numpy as np

from jammyvoice.audio.trim import speech_seconds, trim_silence

SR = 16000
rng = np.random.default_rng(0)


def noise(sec: float, level: float) -> np.ndarray:
    return rng.normal(0, level, int(sec * SR))


def tone(sec: float, amp: float) -> np.ndarray:
    t = np.arange(int(sec * SR)) / SR
    return amp * np.sin(2 * np.pi * 220 * t)


def clip(*parts) -> np.ndarray:
    return np.clip(np.concatenate(parts), -32768, 32767).astype(np.int16)


def test_trims_long_leading_and_trailing_silence():
    a = clip(noise(2.0, 15), tone(1.0, 3000), noise(1.5, 15))
    out = trim_silence(a, margin_ms=200)
    assert 1.0 <= out.size / SR <= 1.5  # speech + up to 200 ms margin each side


def test_keeps_quiet_speech_in_quiet_room():
    a = clip(noise(1.5, 10), tone(1.0, 150), noise(1.0, 10))  # laptop mic: speech only ~15x floor
    out = trim_silence(a)
    assert 0.9 <= out.size / SR <= 1.5


def test_all_silence_returns_empty():
    assert trim_silence(clip(noise(3.0, 15))).size == 0


def test_digital_zero_returns_empty():
    assert trim_silence(np.zeros(SR * 2, dtype=np.int16)).size == 0


def test_too_short_input_returned_as_is():
    a = clip(tone(0.02, 3000))
    assert trim_silence(a).size == a.size


def test_gap_inside_speech_is_kept():
    a = clip(noise(1.0, 15), tone(0.5, 3000), noise(0.6, 15), tone(0.5, 3000), noise(1.0, 15))
    out = trim_silence(a, margin_ms=100)
    assert out.size / SR >= 1.6  # both words and the pause between them


def test_speech_seconds_counts_loud_frames():
    a = clip(noise(1.0, 15), tone(0.8, 3000), noise(1.0, 15))
    assert 0.7 <= speech_seconds(a) <= 0.9
    assert speech_seconds(clip(noise(2.0, 15))) == 0.0


def test_all_speech_clip_kept_whole():
    a = clip(tone(2.0, 3000))
    assert trim_silence(a).size / SR >= 1.9


def test_key_click_does_not_extend_trim():
    click = clip(tone(0.02, 20000))  # Right Ctrl release click picked up by the mic
    a = clip(noise(1.0, 15), tone(0.8, 3000), noise(1.5, 15), click.astype(float), noise(0.1, 15))
    out = trim_silence(a, margin_ms=200)
    assert out.size / SR <= 1.3
