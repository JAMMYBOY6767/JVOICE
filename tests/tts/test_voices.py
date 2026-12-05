import hashlib

import pytest

from jammyvoice.tts.voices import VoiceError, ensure_voice


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def fake_fetch(content: dict[str, bytes]):
    calls = []

    def fetch(url: str, dest):
        calls.append(url)
        name = url.rsplit("/", 1)[-1]
        dest.write_bytes(content[name])

    return fetch, calls


def test_downloads_and_verifies(tmp_path):
    files = {"v.onnx": b"model", "v.onnx.json": b"{}"}
    pins = {"v": {"path": "en/v", "onnx": sha(b"model"), "json": sha(b"{}")}}
    fetch, calls = fake_fetch(files)
    p = ensure_voice("v", tmp_path, pins=pins, fetch=fetch)
    assert p == tmp_path / "v.onnx" and p.read_bytes() == b"model"
    assert len(calls) == 2
    # second call: already there and valid, no download
    ensure_voice("v", tmp_path, pins=pins, fetch=fetch)
    assert len(calls) == 2


def test_checksum_mismatch_raises_and_deletes(tmp_path):
    files = {"v.onnx": b"tampered", "v.onnx.json": b"{}"}
    pins = {"v": {"path": "en/v", "onnx": sha(b"model"), "json": sha(b"{}")}}
    fetch, _ = fake_fetch(files)
    with pytest.raises(VoiceError, match="checksum"):
        ensure_voice("v", tmp_path, pins=pins, fetch=fetch)
    assert not (tmp_path / "v.onnx").exists()
    assert not list(tmp_path.glob("*.part"))


def test_unknown_voice(tmp_path):
    with pytest.raises(VoiceError, match="unknown voice"):
        ensure_voice("nope", tmp_path, pins={}, fetch=lambda u, d: None)
