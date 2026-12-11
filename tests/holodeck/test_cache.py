import json
import zipfile

import pytest

from jammyvoice.holodeck import HoloError
from jammyvoice.holodeck.cache import ModelCache
from jammyvoice.holodeck.source import Candidate


def cand(uid, name="Jet Engine"):
    return Candidate(uid, name, "maker", "CC Attribution", 1000, 1.0, "", f"https://sketchfab.com/x-{uid}")


def test_glb_goes_into_its_folder(tmp_path):
    cache = ModelCache(tmp_path)
    arc = tmp_path / "a.glb"
    arc.write_bytes(b"glTF....")
    m = cache.add(cand("a"), arc, query="jet engine")
    assert m.entry == "scene.glb" and (tmp_path / "models" / "a" / "scene.glb").exists() and not arc.exists()
    assert cache.get("a").name == "Jet Engine" and cache.find("Jet  engine").uid == "a"
    assert json.loads((tmp_path / "library.json").read_text())[0]["uid"] == "a"


def test_zip_rejects_traversal_and_types(tmp_path):
    cache = ModelCache(tmp_path)
    arc = tmp_path / "b.zip"
    with zipfile.ZipFile(arc, "w") as z:
        z.writestr("scene.gltf", "{}")
        z.writestr("textures/base.png", "png")
        z.writestr("../evil.bin", "x")
        z.writestr("C:/evil.glb", "x")
        z.writestr("run.exe", "MZ")
    m = cache.add(cand("b"), arc, query="jet")
    root = tmp_path / "models" / "b"
    assert m.entry == "scene.gltf"
    assert sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()) == \
        ["scene.gltf", "textures/base.png"]
    assert not (tmp_path / "evil.bin").exists() and not (tmp_path / "models" / "evil.bin").exists()
    assert not arc.exists()


def test_zip_unpacked_cap(tmp_path):
    cache = ModelCache(tmp_path, max_unpacked_mb=1)
    arc = tmp_path / "c.zip"
    with zipfile.ZipFile(arc, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("scene.gltf", "{}")
        z.writestr("big.bin", b"\0" * (2 * 1024 * 1024))
    with pytest.raises(HoloError):
        cache.add(cand("c"), arc, query="x")
    assert not (tmp_path / "models" / "c").exists()


def test_zip_without_a_model(tmp_path):
    cache = ModelCache(tmp_path)
    arc = tmp_path / "d.zip"
    with zipfile.ZipFile(arc, "w") as z:
        z.writestr("readme.png", "x")
    with pytest.raises(HoloError):
        cache.add(cand("d"), arc, query="x")


def test_library_roundtrip_and_prune(tmp_path):
    clock = [100.0]
    cache = ModelCache(tmp_path, cache_gb=2.5e-6, now=lambda: clock[0])  # ~2.6 KB
    for uid in ("a", "b", "c"):
        arc = tmp_path / f"{uid}.glb"
        arc.write_bytes(b"x" * 1000)
        cache.add(cand(uid), arc, query=uid)
        clock[0] += 10
    cache.touch("a")  # used again: now the newest
    cache.prune()
    assert sorted(m.uid for m in cache.entries()) == ["a", "c"]
    assert not (tmp_path / "models" / "b").exists()
    assert ModelCache(tmp_path).get("a") is not None  # reloads from library.json
