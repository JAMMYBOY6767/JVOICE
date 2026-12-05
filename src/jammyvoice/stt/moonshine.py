"""Moonshine (ONNX, CPU). Built for short commands on weak hardware."""

import os
import threading

import numpy as np

from jammyvoice.stt.base import MIN_SAMPLES, to_float

SIZES = ("tiny", "base")
_REPO = "UsefulSensors/moonshine"
_FILES = ("encoder_model", "decoder_model_merged")
MAX_SAMPLES = 16000 * 60  # model limit is 64 s


def _weights_dir(size: str) -> str:
    """Use the local HF cache if present (no network at boot); download only the first time."""
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    sub = f"onnx/merged/{size}/float"
    try:
        paths = [hf_hub_download(_REPO, f"{x}.onnx", subfolder=sub, local_files_only=True) for x in _FILES]
    except LocalEntryNotFoundError:
        paths = [hf_hub_download(_REPO, f"{x}.onnx", subfolder=sub) for x in _FILES]
    return os.path.dirname(paths[0])


def token_budget(samples: int) -> int:
    """Speech is ~3-4 tokens/s; allow 8/s. The model's default (192 for any clip)
    lets it loop on noise for seconds."""
    return min(192, int(samples / 16000 * 8) + 8)


class MoonshineSTT:
    def __init__(self, size: str):
        self.size = size
        self.name = f"moonshine/{size}"
        self._model = None
        self._tok = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from moonshine_onnx import MoonshineOnnxModel, load_tokenizer

                self._model = MoonshineOnnxModel(models_dir=_weights_dir(self.size), model_name=self.name)
                self._tok = load_tokenizer()
        return self._model

    def warmup(self) -> None:
        self.transcribe(np.zeros(16000, dtype=np.int16))

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size < MIN_SAMPLES:
            return ""
        model = self._load()
        x = to_float(audio[:MAX_SAMPLES])[None, :]
        tokens = model.generate(x, max_len=token_budget(x.shape[1]))
        return self._tok.decode_batch(tokens)[0].strip()
