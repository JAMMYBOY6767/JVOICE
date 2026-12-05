"""Energy-based silence trim before STT.

Moonshine returns "" when an utterance starts with ~1.5 s of silence (measured), and
push-to-talk always has some. The threshold adapts to the room: 3x the quiet floor,
but never above half the loud level (so an all-speech clip survives) and never
below an absolute minimum (so a silent room stays silent).
"""

import numpy as np

SR = 16000
FRAME = 320  # 20 ms
ABS_MIN_RMS = 35.0  # this laptop mic: room ~9, so soft or distant speech still counts
MIN_RUN = 3  # 60 ms: shorter bursts (key clicks) are not speech


def _frame_rms(audio: np.ndarray) -> np.ndarray:
    n = audio.size // FRAME
    x = audio[: n * FRAME].astype(np.float32).reshape(n, FRAME)
    return np.sqrt((x**2).mean(axis=1))


def _speech_mask(rms: np.ndarray) -> np.ndarray:
    floor = np.percentile(rms, 20)
    loud = np.percentile(rms, 95)
    thr = max(ABS_MIN_RMS, min(floor * 3, loud * 0.5))
    mask = rms > thr
    # drop runs shorter than MIN_RUN frames
    out = np.zeros_like(mask)
    i = 0
    while i < mask.size:
        if mask[i]:
            j = i
            while j < mask.size and mask[j]:
                j += 1
            if j - i >= MIN_RUN:
                out[i:j] = True
            i = j
        else:
            i += 1
    return out


def speech_seconds(audio: np.ndarray) -> float:
    if audio.size < FRAME * MIN_RUN:
        return 0.0
    return float(_speech_mask(_frame_rms(audio)).sum() * FRAME / SR)


def trim_silence(audio: np.ndarray, margin_ms: int = 200) -> np.ndarray:
    if audio.size < FRAME * MIN_RUN:
        return audio
    mask = _speech_mask(_frame_rms(audio))
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return audio[:0]
    pad = int(margin_ms / 1000 * SR)
    start = max(0, idx[0] * FRAME - pad)
    end = min(audio.size, (idx[-1] + 1) * FRAME + pad)
    return audio[start:end]
