"""File access is limited to the folders in files.roots. Every path is fully resolved
(.., symlinks, junctions) before the check, so nothing can climb out of a root."""

import os
import time
from pathlib import Path

# Opening these runs code rather than showing a document.
RUNNABLE_EXT = frozenset({
    ".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta",
    ".msi", ".msp", ".msc", ".scr", ".pif", ".cpl", ".reg", ".lnk", ".url", ".jar", ".py", ".pyw", ".appref-ms",
    ".application", ".settingcontent-ms", ".library-ms", ".inf", ".sys", ".dll",
    ".msix", ".msixbundle", ".appx", ".appxbundle", ".chm", ".diagcab", ".search-ms", ".theme",
})
SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", "$recycle.bin", ".cache", ".idea"})


class PathDenied(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def expand_roots(roots: list[str]) -> list[Path]:
    out = []
    for r in roots:
        p = Path(os.path.expandvars(os.path.expanduser(r)))
        if p.is_dir():
            out.append(p.resolve())
    return out


def _inside(p: Path, root: Path) -> bool:
    a, b = os.path.normcase(str(p)), os.path.normcase(str(root))
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def resolve_under_roots(raw: str, roots: list[Path]) -> Path:
    """An absolute path inside a root, or a path relative to one. Raises PathDenied."""
    if not roots:
        raise PathDenied("no folders are allowed (files.roots is empty)")
    raw = os.path.expandvars(os.path.expanduser(raw.strip().strip('"')))
    p = Path(raw)
    candidates = [p] if p.is_absolute() else [r / p for r in roots]
    for c in candidates:
        real = c.resolve()  # follows .., symlinks and junctions
        if any(_inside(real, r) for r in roots):
            if real.exists():
                return real
        elif p.is_absolute():
            raise PathDenied("that's outside the folders I'm allowed to use")
    if any(".." in part for part in p.parts):
        raise PathDenied("that's outside the folders I'm allowed to use")
    raise PathDenied("I can't find that")


def new_path(raw: str, roots: list[Path], default: Path | None = None) -> Path:
    """Where a NEW file or folder may go: inside a root, never on top of something.
    'notes.txt' -> <default>/notes.txt; 'Desktop/notes.txt' -> the Desktop root.
    An existing name gets ' (2)', ' (3)'... Raises PathDenied."""
    if not roots:
        raise PathDenied("no folders are allowed (files.roots is empty)")
    raw = os.path.expandvars(os.path.expanduser(raw.strip().strip('"')))
    p = Path(raw)
    if p.is_absolute():
        target = p
    else:
        first = p.parts[0].lower() if p.parts else ""
        named = [r for r in roots if r.name.lower() == first]
        target = (named[0] / Path(*p.parts[1:])) if named and len(p.parts) > 1 else (default or roots[0]) / p
    parent = target.parent.resolve()
    root = next((r for r in roots if _inside(parent, r)), None)
    if root is None or ".." in p.parts:
        raise PathDenied("that's outside the folders I'm allowed to use")
    target = parent / target.name
    if not target.name or target.name in (".", ".."):
        raise PathDenied("that isn't a valid name")
    stem, suffix, n = target.stem, target.suffix, 2
    while target.exists():
        target = parent / f"{stem} ({n}){suffix}"
        n += 1
    return target


def is_runnable(p: Path) -> bool:
    return p.suffix.lower() in RUNNABLE_EXT


def find_files(query: str, roots: list[Path], limit: int = 5, budget_s: float = 3.0,
               max_entries: int = 200_000) -> list[Path]:
    """Names containing every word of the query, newest first. Bounded in time and size."""
    words = [w for w in query.lower().split() if w]
    if not words:
        return []
    hits: list[tuple[float, Path]] = []
    seen, deadline = 0, time.monotonic() + budget_s
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            for name in filenames + dirnames:
                seen += 1
                low = name.lower()
                if all(w in low for w in words):
                    full = Path(dirpath) / name
                    try:
                        hits.append((full.stat().st_mtime, full))
                    except OSError:
                        pass
            if seen > max_entries or time.monotonic() > deadline:
                break
    hits.sort(key=lambda t: t[0], reverse=True)
    return [p for _, p in hits[:limit]]
