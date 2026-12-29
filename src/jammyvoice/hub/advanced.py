"""Settings > Advanced: signing in to Spotify, the extension inside Spotify, MCP servers, what Jarvis
remembers, and the files. Lives on the UI thread; the slow jobs report back through signals.

MCP servers: add one by its command (a program and its arguments, run without a shell) or its URL, see
whether it connected and why not, and choose for each tool: asks first (the default), safe, or blocked.
Nothing is saved until "Save and reconnect"; then it goes to config.yaml. These go straight to the
assistant, never over the local API, so nothing that holds the API token can add a program to run."""

from __future__ import annotations

import copy
import re
import shlex
from collections.abc import Callable

from PySide6.QtCore import Property, QObject, Signal, Slot

CLASSES = ("CONFIRM", "SAFE", "BLOCKED")
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,23}")


def parse_target(text: str, keys: str) -> dict | str:
    """What was typed -> a server entry, or what's wrong with it."""
    text = text.strip()
    env = [k for k in re.split(r"[\s,]+", keys.strip()) if k]
    if not text:
        return "Type the server's command or URL."
    if re.match(r"https?://", text, re.I):
        entry: dict = {"url": text}
        if env:
            entry["headers"] = {"Authorization": env[0]}
        return entry
    try:
        argv = [a.strip('"') for a in shlex.split(text, posix=False)]
    except ValueError:
        return "The command has an unmatched quote."
    entry = {"command": [a for a in argv if a]}
    if env:
        entry["env"] = env
    return entry


def describe(st: dict | None) -> tuple[str, bool]:
    """(status line, is it a problem)"""
    if st is None:
        return "Not connected yet. Save and reconnect to try it.", False
    s, d = st.get("status"), st.get("detail") or ""
    if s == "connected":
        return f"Connected. {d}".strip(), False
    if s == "connecting":
        return "Connecting…", False
    if s == "failed":
        return f"Couldn't connect: {d}", True
    return "Turned off" if d == "turned off" else "Not connected", False


class Advanced(QObject):
    changed = Signal()
    levelChanged = Signal()  # noqa: N815
    # from other threads: None = it worked, str = what went wrong (install: what to show)
    _spotify_done = Signal(object)
    _install_done = Signal(str)
    _mcp_done = Signal(object)

    def __init__(self, *, read: Callable[[], dict], mcp_status: Callable[[], list[dict]] = lambda: [],
                 on_spotify: Callable = lambda cid, done: None, on_install: Callable = lambda done: None,
                 on_mcp: Callable = lambda servers, done: None, on_forget_all: Callable[[], None] = lambda: None,
                 on_edit_config: Callable[[], None] = lambda: None, on_logs: Callable[[], None] = lambda: None,
                 level: Callable[[], float] = lambda: 0.0, parent=None):
        super().__init__(parent)
        self._read, self._status, self._level_fn = read, mcp_status, level
        self._on_spotify, self._on_install, self._on_mcp = on_spotify, on_install, on_mcp
        self._on_forget_all, self._on_edit, self._on_logs = on_forget_all, on_edit_config, on_logs
        self._info: dict = {}
        self._servers: dict = {}  # what's on screen: your edits until they're saved
        self._dirty = False
        self._busy = ""  # "spotify", "install" or "mcp"
        self._notes = {"spotify": ("", False), "install": ("", False), "mcp": ("", False)}  # text, is it a problem
        self._shown: list[dict] = []
        self._level = 0.0
        self._spotify_done.connect(self._spotify_result)
        self._install_done.connect(self._install_result)
        self._mcp_done.connect(self._mcp_result)

    info = Property("QVariantMap", lambda s: s._info, notify=changed)
    servers = Property("QVariantList", lambda s: s._shown, notify=changed)
    dirty = Property(bool, lambda s: s._dirty, notify=changed)
    busy = Property(str, lambda s: s._busy, notify=changed)
    notes = Property("QVariantMap", lambda s: {k: {"text": t, "bad": b} for k, (t, b) in s._notes.items()},
                     notify=changed)
    level = Property(float, lambda s: s._level, notify=levelChanged)

    def _note(self, where: str, text: str, bad: bool = False) -> None:
        self._notes[where] = (text, bad)
        self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        """Every second while the page shows. Only a real change redraws it."""
        info = dict(self._read())
        servers = info.pop("mcp_servers", None) or {}
        if not self._dirty and self._busy != "mcp":
            self._servers = copy.deepcopy(servers)
        self._show(info)

    def _show(self, info: dict | None = None) -> None:
        live = {s.get("name"): s for s in self._status()}
        shown = []
        for name, entry in self._servers.items():
            st = live.get(name)
            text, bad = describe(st)
            chosen = entry.get("tools") or {}
            names = [t["name"] for t in (st or {}).get("tools", [])]
            names += [n for n in chosen if n not in names]  # set before, not listed now
            shown.append({"name": name, "status": text, "bad": bad, "ok": (st or {}).get("status") == "connected",
                          "target": entry.get("url") or " ".join(entry.get("command") or []),
                          "tools": [{"name": n, "class": str(chosen.get(n, "CONFIRM"))} for n in names]})
        if shown != self._shown or (info is not None and info != self._info):
            self._shown = shown
            self._info = self._info if info is None else info
            self.changed.emit()

    @Slot()
    def pollLevel(self) -> None:  # noqa: N802
        self._level = self._level_fn()
        self.levelChanged.emit()

    # ---------- Spotify ----------
    @Slot(str)
    def connectSpotify(self, client_id: str) -> None:  # noqa: N802
        cid = client_id.strip()
        if self._busy:
            return
        if not cid:
            self._note("spotify", "Paste your Spotify client ID first.", True)
            return
        self._busy = "spotify"
        self._note("spotify", "Finish signing in in your browser.")
        self._on_spotify(cid, self._spotify_done.emit)

    def _spotify_result(self, err) -> None:
        self._busy = ""
        self._note("spotify", f"Spotify wasn't connected: {err}." if err else "Spotify is connected.", bool(err))
        self.refresh()

    @Slot()
    def installExtension(self) -> None:  # noqa: N802
        if self._busy:
            return
        self._busy = "install"
        self._note("install", "Installing. Spotify will close and open again…")
        self._on_install(self._install_done.emit)

    def _install_result(self, text: str) -> None:
        self._busy = ""
        self._note("install", text, text.startswith("Couldn"))
        self.refresh()

    # ---------- memory and files ----------
    @Slot()
    def forgetAll(self) -> None:  # noqa: N802
        self._on_forget_all()
        self._info = {**self._info, "memory_count": 0}
        self.changed.emit()

    @Slot()
    def editConfig(self) -> None:  # noqa: N802
        self._on_edit()

    @Slot()
    def openLogs(self) -> None:  # noqa: N802
        self._on_logs()

    # ---------- MCP servers ----------
    def _edited(self, text: str) -> None:
        self._dirty = True
        self._notes["mcp"] = (text, False)
        self._show()
        self.changed.emit()

    @Slot(str, str, str, result=bool)
    def addServer(self, name: str, target: str, keys: str) -> bool:  # noqa: N802
        name = name.strip().lower()
        if self._busy == "mcp":
            return False
        if not _NAME.fullmatch(name):
            self._note("mcp", "Name: lower-case letters, digits, - or _ (up to 24).", True)
            return False
        if name in self._servers:
            self._note("mcp", f"There's already a server called {name}.", True)
            return False
        entry = parse_target(target, keys)
        if isinstance(entry, str):
            self._note("mcp", entry, True)
            return False
        self._servers[name] = entry
        self._edited(f"Added {name}. Save and reconnect to start it.")
        return True

    @Slot(str)
    def removeServer(self, name: str) -> None:  # noqa: N802
        if self._busy != "mcp" and self._servers.pop(name, None) is not None:
            self._edited(f"Removed {name}. Save and reconnect to apply.")

    @Slot(str, str, str)
    def setToolClass(self, server: str, tool: str, klass: str) -> None:  # noqa: N802
        if self._busy == "mcp" or server not in self._servers or klass not in CLASSES:
            return
        tools = dict(self._servers[server].get("tools") or {})
        if klass == "CONFIRM":
            tools.pop(tool, None)  # the default: no need to write it down
        else:
            tools[tool] = klass
        self._servers[server]["tools"] = tools
        self._edited("Not saved yet. Save and reconnect to apply.")

    @Slot()
    def undoServers(self) -> None:  # noqa: N802
        if self._busy != "mcp":
            self._dirty = False
            self._notes["mcp"] = ("", False)
            self.refresh()
            self.changed.emit()

    @Slot()
    def saveServers(self) -> None:  # noqa: N802
        if self._busy:
            return
        self._busy = "mcp"
        self._note("mcp", "Saving…")
        self._on_mcp(copy.deepcopy(self._servers), self._mcp_done.emit)

    def _mcp_result(self, err) -> None:
        self._busy = ""
        if err:
            self._note("mcp", f"Not saved: {err}", True)
            return
        self._dirty = False
        self._note("mcp", "Saved. Each server's line shows how it went." if self._servers else
                          "Saved. There are no servers to start.")
        self.refresh()
