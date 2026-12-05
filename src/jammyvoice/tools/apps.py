"""Installed apps, by spoken name. The list comes from the Start menu (the same one
Windows shows under "All apps"), so Spotify, the Minecraft Launcher, Store apps and
desktop programs all work without adding aliases.

Pure matching here; reading the Start menu is the platform's job.
"""

import difflib
import re
from dataclasses import dataclass

# Start-menu entries that are not "the app": never open these by voice
_SKIP = re.compile(r"\b(uninstall|uninstaller|remove|readme|read me|help|manual|license|release notes|"
                   r"website|support|documentation|safe mode|debug|repair)\b", re.I)
_NOISE = re.compile(r"\b(app|application|launcher|for windows|desktop|the|my|exe)\b")


@dataclass(frozen=True)
class App:
    name: str  # as Windows shows it, e.g. "Minecraft Launcher"
    app_id: str  # AppUserModelID or path: launched via shell:AppsFolder\<app_id>
    path: str | None = None  # a desktop shortcut or exe: opened directly, not through the Start menu
    exe: str | None = None  # the program it runs, for focus and close


# Desktop items that run scripts or aren't programs: never opened as an "app"
_NOT_APPS = {".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi", ".reg", ".scr", ".hta",
             ".py", ".pyw", ".com", ".pif"}
_COPY = re.compile(r"\s*(?:-\s*shortcut|\(\d+\))\s*$", re.I)


def desktop_apps(folders, resolve_lnk) -> list[App]:
    """Programs and shortcuts in these folders (and one folder down): the Desktop, where
    launchers like OderSo live without a Start menu entry. Scripts are never included."""
    from pathlib import Path

    out: list[App] = []
    seen: set[str] = set()
    for root in folders:
        root = Path(root)
        if not root.is_dir():
            continue
        items = list(root.iterdir())
        for d in [i for i in items if i.is_dir()]:
            try:
                items += list(d.iterdir())
            except OSError:
                continue
        for f in items:
            ext = f.suffix.lower()
            if not f.is_file() or ext not in (".lnk", ".exe"):
                continue
            exe = str(f) if ext == ".exe" else None
            if ext == ".lnk":
                target = resolve_lnk(str(f)) or ""
                t = target.lower()
                if not t or t.endswith(tuple(_NOT_APPS)) or Path(target).is_dir():
                    continue
                exe = target if t.endswith(".exe") else None
            name = f.stem
            while True:  # "Steam (2)", "Spotify - Shortcut", "NOT A VIRUS.exe"
                new = _COPY.sub("", name)
                new = new[:-4] if new.lower().endswith(".exe") else new
                if new == name:
                    break
                name = new
            if not name or key(name) in seen:
                continue
            seen.add(key(name))
            out.append(App(name, str(f), path=str(f), exe=exe))
    return out


def key(name: str) -> str:
    t = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    return re.sub(r"\s+", " ", t).strip()


def short_key(name: str) -> str:
    """'Minecraft Launcher' -> 'minecraft', 'Spotify - Music and Podcasts' -> 'spotify music and podcasts'."""
    return re.sub(r"\s+", " ", _NOISE.sub(" ", key(name))).strip()


class AppIndex:
    def __init__(self, apps: list[App] | None = None):
        self.set(apps or [])

    def set(self, apps: list[App]) -> None:
        keep = [a for a in apps if a.name and not _SKIP.search(a.name)]
        self._apps = sorted(keep, key=lambda a: len(a.name))  # shorter name wins ties
        self._by_key: dict[str, App] = {}
        for a in self._apps:
            for k in {key(a.name), short_key(a.name)}:
                if k:
                    self._by_key.setdefault(k, a)

    def __len__(self) -> int:
        return len(self._apps)

    def resolve(self, spoken: str) -> App | None:
        """Exact name, then the name without 'launcher'/'app', then the first word(s),
        then a close spelling ('spotafy'). None if nothing is a confident match."""
        k = key(spoken)
        sk = short_key(spoken)
        if not k:
            return None
        for cand in (k, sk):
            if cand in self._by_key:
                return self._by_key[cand]
        # "spotify" -> "Spotify - Music and Podcasts"; whole words only
        for a in self._apps:
            words = short_key(a.name).split()
            n = len(sk.split())
            if n and words[:n] == sk.split():
                return a
        # "edge" -> "Microsoft Edge": every spoken word is a word of exactly one app name
        want = set(sk.split())
        hits = [a for a in self._apps if want and want <= set(key(a.name).split())]
        if len(hits) == 1:
            return hits[0]
        close = difflib.get_close_matches(sk or k, list(self._by_key), n=1, cutoff=0.82)
        return self._by_key[close[0]] if close else None

    def __contains__(self, spoken: object) -> bool:
        return isinstance(spoken, str) and self.resolve(spoken) is not None

    def desktop_names(self) -> list[str]:
        """Launchers found on the Desktop: odd names ("OderSo") worth teaching the ears."""
        return [a.name for a in self._apps if a.path]

    def names(self) -> list[str]:
        return [a.name for a in self._apps]
