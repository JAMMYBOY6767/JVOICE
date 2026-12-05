"""Fetch Piper voices once into models/, pinned by sha256."""

import hashlib
import logging
import urllib.request
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0"

# sha256 pins. Add a voice: download once, check it, paste the hashes here.
PINS: dict[str, dict[str, str]] = {
    "en_GB-alan-medium": {
        "path": "en/en_GB/alan/medium",
        "onnx": "0a309668932205e762801f1efc2736cd4b0120329622adf62be09e56339d3330",  # = HF LFS oid
        "json": "c0f0d124e5895c00e7c03b35dcc8287f319a6998a365b182deb5c8e752ee8c1e",
    },
}


class VoiceError(Exception):
    pass


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _http_fetch(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as r, dest.open("wb") as f:  # noqa: S310 - fixed https host
        while block := r.read(1 << 20):
            f.write(block)


def ensure_voice(
    name: str,
    models_dir: Path,
    pins: dict[str, dict[str, str]] | None = None,
    fetch: Callable[[str, Path], None] = _http_fetch,
) -> Path:
    pins = PINS if pins is None else pins
    if name not in pins:
        raise VoiceError(f"unknown voice '{name}'; known: {', '.join(pins) or 'none'}")
    pin = pins[name]
    models_dir.mkdir(parents=True, exist_ok=True)
    for suffix, key in ((".onnx", "onnx"), (".onnx.json", "json")):
        dest = models_dir / f"{name}{suffix}"
        if dest.exists() and (not pin[key] or _sha(dest) == pin[key]):
            continue
        part = dest.with_name(dest.name + ".part")
        url = f"{HF_BASE}/{pin['path']}/{name}{suffix}"
        log.info("downloading voice file", extra={"url": url})
        try:
            fetch(url, part)
            got = _sha(part)
            if pin[key] and got != pin[key]:
                raise VoiceError(f"checksum mismatch for {dest.name}: got {got[:12]}…")
            part.replace(dest)
        finally:
            part.unlink(missing_ok=True)
    return models_dir / f"{name}.onnx"
