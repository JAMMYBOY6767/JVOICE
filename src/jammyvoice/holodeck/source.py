"""Where Holodeck models come from: Sketchfab's Data API v3 (live search, downloadable models only).

Checked against the live API on 2026-12-11: search results carry uid, name, faceCount,
archives.{glb,gltf}.size, license.label, user.displayName, viewerUrl and thumbnails.images; the
search's archives_max_size / archives_max_face_count parameters are ignored, so the caps are applied
here. Downloading needs the user's own API key (Authorization: Token <key>) and returns short-lived
links to the glb and a zipped gltf.

The key comes from .env and goes only to api.sketchfab.com in a header: never to a URL, log or AI.
"""

import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from jammyvoice.holodeck import HoloError

log = logging.getLogger(__name__)

API = "https://api.sketchfab.com/v3"
DOWNLOAD_HOSTS = ("sketchfab-prod-media.s3.amazonaws.com",)  # besides *.sketchfab.com
NO_KEY = "Downloading needs your Sketchfab key. Add it in Jarvis's Settings under Holodeck"
_STOP = {"a", "an", "the", "of", "me", "my", "show", "model", "3d"}
MB = 1024 * 1024


@dataclass(frozen=True)
class Candidate:
    uid: str
    name: str
    author: str
    license: str
    faces: int
    size_mb: float
    thumb: str
    page: str


class ModelSource(Protocol):
    def has_key(self) -> bool: ...

    def search(self, query: str) -> list[Candidate]: ...

    def download(self, c: Candidate, dest: Path) -> Path: ...


def _http(url: str, token: str | None = None) -> tuple[int, dict]:
    headers = {"Accept": "application/json", "User-Agent": "JammyVoice-Holodeck"}
    if token:
        headers["Authorization"] = "Token " + token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 -- fixed Sketchfab host
            return r.status, json.loads(r.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise HoloError("I couldn't reach Sketchfab") from None


def stream_to(body, dest: Path, cap: int) -> None:
    """Copy a response body to dest in 1 MB pieces, stopping past cap (the partial file is removed)."""
    n = 0
    try:
        with open(dest, "wb") as f:
            while True:
                chunk = body.read(MB)
                if not chunk:
                    break
                n += len(chunk)
                if n > cap:
                    raise HoloError("That model is bigger than I'll download")
                f.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def _stream(url: str, dest: Path, cap: int) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "JammyVoice-Holodeck"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 -- host checked by the caller
            stream_to(r, dest, cap)
    except (urllib.error.URLError, TimeoutError, OSError):
        dest.unlink(missing_ok=True)
        raise HoloError("The download from Sketchfab failed") from None


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 1 and w not in _STOP}


def host_ok(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and (host == "sketchfab.com" or host.endswith(".sketchfab.com")
                                    or host in DOWNLOAD_HOSTS)


class Sketchfab:
    def __init__(self, token: Callable[[], str | None], http: Callable = _http, stream: Callable = _stream,
                 max_faces: int = 500_000, max_download_mb: int = 60):
        self.token, self.http, self.stream = token, http, stream
        self.max_faces, self.max_mb = max_faces, max_download_mb

    def has_key(self) -> bool:
        return bool(self.token())

    def _size(self, archives: dict) -> int | None:
        sizes = [(archives.get(k) or {}).get("size") for k in ("glb", "gltf")]
        sizes = [s for s in sizes if isinstance(s, int) and s > 0]
        return min(sizes) if sizes else None

    def search(self, query: str) -> list[Candidate]:
        q = urllib.parse.urlencode({"type": "models", "downloadable": "true", "q": query[:120], "count": 24})
        status, d = self.http(f"{API}/search?{q}")
        if status != 200:
            raise HoloError("Sketchfab's search didn't answer")
        want = _words(query)
        out: list[Candidate] = []
        for r in d.get("results") or []:
            if not isinstance(r, dict) or not r.get("uid"):
                continue
            size = self._size(r.get("archives") or {})
            faces = int(r.get("faceCount") or 0)
            if size is None or size > self.max_mb * MB or faces > self.max_faces:
                continue
            name = str(r.get("name") or "")[:120]
            if want and not (want & _words(name)):
                continue
            thumbs = sorted((r.get("thumbnails") or {}).get("images") or [], key=lambda i: abs((i.get("width") or 0) - 256))
            thumb = next((t["url"] for t in thumbs if str(t.get("url", "")).startswith("https://media.sketchfab.com/")), "")
            out.append(Candidate(str(r["uid"])[:64], name, str((r.get("user") or {}).get("displayName") or "")[:80],
                                 str((r.get("license") or {}).get("label") or "")[:60], faces,
                                 round(size / MB, 1), thumb, str(r.get("viewerUrl") or "")[:200]))
        if not out:
            raise HoloError(f"I couldn't find a model of {query} light enough for this laptop")
        return out

    def download(self, c: Candidate, dest: Path) -> Path:
        key = self.token()
        if not key:
            raise HoloError(NO_KEY)
        if not re.fullmatch(r"[0-9a-f]{20,64}", c.uid):
            raise HoloError("That isn't a Sketchfab model")
        status, d = self.http(f"{API}/models/{c.uid}/download", key)
        if status in (401, 403):
            raise HoloError("Sketchfab didn't accept your key. Check it in Jarvis's Settings")
        if status != 200:
            raise HoloError("Sketchfab wouldn't let me download that one")
        for kind, ext in (("glb", ".glb"), ("gltf", ".zip")):
            link = (d.get(kind) or {}).get("url")
            size = (d.get(kind) or {}).get("size") or 0
            if not link or size > self.max_mb * MB:
                continue
            if not host_ok(link):
                log.warning("holodeck: refused a download host",
                            extra={"host": urllib.parse.urlsplit(link).hostname or "?"})
                raise HoloError("Sketchfab sent a download link I don't trust")
            dest.mkdir(parents=True, exist_ok=True)
            out = dest / f"{c.uid}{ext}"
            self.stream(link, out, self.max_mb * MB)
            return out
        raise HoloError("That model is bigger than I'll download")
