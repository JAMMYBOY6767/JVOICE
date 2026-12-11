"""Models already downloaded: one folder each under models/, listed in library.json.

Zips are unpacked defensively: only model and texture files, nothing outside the model's folder,
and a cap on the unpacked size. Nothing in a model is ever run.
"""

import json
import logging
import os
import re
import shutil
import time
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from jammyvoice.holodeck import HoloError
from jammyvoice.holodeck.source import Candidate

log = logging.getLogger(__name__)

ALLOWED = {".gltf", ".glb", ".bin", ".png", ".jpg", ".jpeg", ".webp", ".ktx2"}
MB = 1024 * 1024


@dataclass
class CachedModel:
    uid: str
    name: str
    author: str
    license: str
    page: str
    entry: str  # the .glb or .gltf inside the model's folder, as a relative posix path
    size_mb: float
    last_used: float
    query: str = ""


def norm(q: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", q.lower()))


def safe_member(name: str) -> str | None:
    """A zip entry's path if it's a plain relative path to an allowed file, else None."""
    if "\\" in name or ":" in name or name.startswith("/"):
        return None
    p = PurePosixPath(name)
    if any(part in ("", ".", "..") for part in p.parts) or p.suffix.lower() not in ALLOWED:
        return None
    return p.as_posix()


class ModelCache:
    def __init__(self, root: Path, max_unpacked_mb: int = 200, cache_gb: float = 2.0,
                 now: Callable[[], float] = time.time):
        self.root = Path(root)
        self.models = self.root / "models"
        self.max_unpacked = max_unpacked_mb * MB
        self.cap = cache_gb * 1024 * MB
        self._now = now
        self._lib: dict[str, CachedModel] = {}
        self._load()

    # ---------- library.json ----------
    def _load(self) -> None:
        try:
            rows = json.loads((self.root / "library.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for r in rows if isinstance(rows, list) else []:
            try:
                m = CachedModel(**r)
            except TypeError:
                continue
            if (self.models / m.uid / m.entry).is_file():
                self._lib[m.uid] = m

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / "library.json.tmp"
        tmp.write_text(json.dumps([asdict(m) for m in self.entries()], indent=1), encoding="utf-8")
        os.replace(tmp, self.root / "library.json")

    # ---------- reading ----------
    def get(self, uid: str) -> CachedModel | None:
        return self._lib.get(uid)

    def find(self, query: str) -> CachedModel | None:
        q = norm(query)
        hits = [m for m in self._lib.values() if m.query == q]
        return max(hits, key=lambda m: m.last_used) if hits else None

    def entries(self) -> list[CachedModel]:
        return sorted(self._lib.values(), key=lambda m: m.last_used, reverse=True)

    def touch(self, uid: str) -> None:
        if uid in self._lib:
            self._lib[uid].last_used = self._now()
            self._save()

    # ---------- adding ----------
    def add(self, c: Candidate, archive: Path, query: str = "") -> CachedModel:
        folder = self.models / c.uid
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        try:
            if archive.suffix.lower() == ".glb":
                shutil.move(str(archive), folder / "scene.glb")
                entry = "scene.glb"
            else:
                entry = self._unzip(archive, folder)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        finally:
            archive.unlink(missing_ok=True)
        size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        m = CachedModel(c.uid, c.name, c.author, c.license, c.page, entry, round(size / MB, 1), self._now(), norm(query))
        self._lib[c.uid] = m
        self._save()
        return m

    def _unzip(self, archive: Path, folder: Path) -> str:
        try:
            z = zipfile.ZipFile(archive)
        except zipfile.BadZipFile:
            raise HoloError("Sketchfab sent a broken file") from None
        with z:
            members = [(i, safe_member(i.filename)) for i in z.infolist() if not i.is_dir()]
            members = [(i, rel) for i, rel in members if rel is not None]
            if sum(i.file_size for i, _ in members) > self.max_unpacked:
                raise HoloError("That model is too big once unpacked")
            total = 0
            for info, rel in members:
                dest = folder / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(dest, "wb") as out:
                    while chunk := src.read(MB):
                        total += len(chunk)
                        if total > self.max_unpacked:  # the sizes in a zip's index can lie
                            raise HoloError("That model is too big once unpacked")
                        out.write(chunk)
        models = sorted((rel for _, rel in members if rel.lower().endswith((".gltf", ".glb"))),
                        key=lambda r: (r.count("/"), r))
        if not models:
            raise HoloError("That download had no model in it")
        return models[0]

    def prune(self) -> None:
        """Past the cache cap, the least recently used models go."""
        sizes = {m.uid: sum(p.stat().st_size for p in (self.models / m.uid).rglob("*") if p.is_file())
                 for m in self._lib.values()}
        total = sum(sizes.values())
        for m in sorted(self._lib.values(), key=lambda m: m.last_used):
            if total <= self.cap:
                break
            shutil.rmtree(self.models / m.uid, ignore_errors=True)
            total -= sizes[m.uid]
            del self._lib[m.uid]
            log.info("holodeck: removed an old model", extra={"uid": m.uid})
        self._save()
