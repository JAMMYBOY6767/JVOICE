"""What the app shows, built from Jarvis's events. Lives on the UI thread.

The conversation and the activity feed are list models (rows update in place as Jarvis speaks, so
the view never jumps); integrations, tasks and permissions are plain lists from "overview"."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlsplit

from PySide6.QtCore import (
    Property, QAbstractListModel, QByteArray, QModelIndex, QObject, Qt, QTimer, QUrl, Signal, Slot,
)
from PySide6.QtGui import QDesktopServices

from jammyvoice.ui.bridge import _FRIENDLY_TOOL

MAX_ROWS = 200
LEVEL_DECAY = 0.86  # the meter falls back when levels stop coming


_NAMES = {"spotify_play": "Spotify", "spotify_queue": "Spotify queue", "spotify_like": "Spotify like",
          "spotify_now_playing": "Now playing", "holodeck": "Holodeck", "spotify_shuffle": "Shuffle", "spotify_save_playlist": "Saved playlist",
          "ask_web": "Web search", "web_search": "Web search", "read_webpage": "Read a page", "model_3d": "3D model",
          "model_3d_edit": "3D model", "simulate": "Simulation", "simulate_edit": "Simulation", "hand_control": "Hand control", "look_at_screen": "Looked at screen",
          "phone_open_music": "Phone music", "install_software": "Install"}


def tool_name(tool: str) -> str:
    if tool in _NAMES:
        return _NAMES[tool]
    return _FRIENDLY_TOOL.get(tool, tool.replace("_", " ").capitalize() if tool else "Action")


def clock(ts: float | None) -> str:
    return datetime.fromtimestamp(ts or time.time()).strftime("%H:%M")


def web_link(url) -> str:
    """The address if it's an ordinary web page, else "". Links come from outside, so nothing else is opened."""
    if not isinstance(url, str) or len(url) > 2000 or any(c.isspace() or ord(c) < 32 for c in url):
        return ""
    try:
        u = urlsplit(url)
        ok = u.scheme in ("http", "https") and bool(u.hostname) and "@" not in u.netloc
    except ValueError:
        return ""
    return url if ok else ""


def search_row(web: dict) -> dict:
    links = [{"title": str(x.get("title") or "")[:150], "url": x["url"],
              "site": (urlsplit(x["url"]).hostname or "").removeprefix("www.")}
             for x in web.get("links") or [] if isinstance(x, dict) and web_link(x.get("url"))]
    return {"query": str(web.get("query") or "")[:200], "busy": False, "links": links[:6]}


class RowModel(QAbstractListModel):
    """A list of dicts with fixed keys; QML reads each key as a role."""

    def __init__(self, keys: list[str], parent=None):
        super().__init__(parent)
        self._keys = keys
        self._roles = {Qt.ItemDataRole.UserRole + i: k.encode() for i, k in enumerate(keys)}
        self._by_key = {k: Qt.ItemDataRole.UserRole + i for i, k in enumerate(keys)}
        self.rows: list[dict] = []

    countChanged = Signal()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def roleNames(self) -> dict[int, QByteArray]:  # noqa: N802
        return {r: QByteArray(k) for r, k in self._roles.items()}

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        key = self._roles.get(role)
        return self.rows[index.row()].get(key.decode()) if key else None

    count = Property(int, lambda s: len(s.rows), notify=countChanged)

    def append(self, row: dict) -> None:
        if len(self.rows) >= MAX_ROWS:
            self.beginRemoveRows(QModelIndex(), 0, 0)
            self.rows.pop(0)
            self.endRemoveRows()
        n = len(self.rows)
        self.beginInsertRows(QModelIndex(), n, n)
        self.rows.append({k: row.get(k) for k in self._keys})
        self.endInsertRows()
        self.countChanged.emit()

    def update(self, i: int, **changes) -> None:
        if not 0 <= i < len(self.rows):
            return
        self.rows[i].update(changes)
        idx = self.index(i)
        self.dataChanged.emit(idx, idx, [self._by_key[k] for k in changes if k in self._by_key])

    def clear(self) -> None:
        self.beginResetModel()
        self.rows = []
        self.endResetModel()
        self.countChanged.emit()

    def find_last(self, pred: Callable[[dict], bool], within: int = 12) -> int:
        for i in range(len(self.rows) - 1, max(-1, len(self.rows) - 1 - within), -1):
            if pred(self.rows[i]):
                return i
        return -1


LEVEL_WORDS = {"SAFE": "runs on its own", "CONFIRM": "asks first", "BLOCKED": "never runs"}

CHAT_KEYS = ["who", "text", "time", "turn", "chips", "live", "searches"]
SEARCH_TOOLS = {"ask_web", "web_search", "lookup"}
FEED_KEYS = ["kind", "title", "detail", "ok", "time"]


class HubState(QObject):
    changed = Signal()  # any scalar property
    overviewChanged = Signal()
    levelsChanged = Signal()
    musicChanged = Signal()
    weatherChanged = Signal()

    def __init__(self, send: Callable[[dict], bool], reduced_motion: bool = False, hint: str = "",
                 stop_key: str = "", type_key: str = "", parent=None):
        super().__init__(parent)
        self._send = send
        self._hint, self._stop_key, self._type_key = hint, stop_key, type_key
        self._fatal = False
        self._mic_lost = False
        self._brain_down = False  # the last question got no answer from NVIDIA
        self._weather: dict = {}
        self._reply = ""
        self._settings: dict = {}
        self._busy_setting = ""
        self.chat = RowModel(CHAT_KEYS, self)
        self.feed = RowModel(FEED_KEYS, self)
        self._linked = False
        self._problem = "Loading voice models"
        self._state = "starting"
        self._heard = ""
        self._confirm = ""
        self._tutorial = ""
        self._notice = ""
        self._reduced = reduced_motion
        self._mic = self._out = 0.0
        self._np: dict = {}  # the now-playing card; {} hides it
        self._integrations: list = []
        self._tasks: list = []
        self._running: list = []
        self._permissions: list = []
        self._phones: list = []
        self._last_latency = ""
        self._decay = QTimer(self)
        self._decay.setInterval(50)
        self._decay.timeout.connect(self._fall)
        self._decay.start()
        self._poll = QTimer(self)
        self._poll.setInterval(15000)
        self._poll.timeout.connect(self.refresh)
        self._poll.start()

    # ---------- properties ----------
    def _p(name: str, sig=changed):  # noqa: N805 -- a tiny property factory (sig bound at class creation)
        return Property(str, lambda s: getattr(s, name), notify=sig)

    linked = Property(bool, lambda s: s._linked, notify=changed)
    problem = _p("_problem")
    state = _p("_state")
    heard = _p("_heard")
    reply = _p("_reply")  # what Jarvis is saying, for the line under the orb
    hint = Property(str, lambda s: s._hint, constant=True)
    stopKey = Property(str, lambda s: s._stop_key, constant=True)  # noqa: N815
    typeKey = Property(str, lambda s: s._type_key, constant=True)  # noqa: N815
    micLost = Property(bool, lambda s: s._mic_lost, notify=changed)  # noqa: N815
    brainDown = Property(bool, lambda s: s._brain_down, notify=changed)  # noqa: N815
    weather = Property("QVariantMap", lambda s: s._weather, notify=weatherChanged)
    confirmText = _p("_confirm")  # noqa: N815
    tutorial = _p("_tutorial")
    notice = _p("_notice")
    lastLatency = _p("_last_latency")  # noqa: N815
    reducedMotion = Property(bool, lambda s: s._reduced, notify=changed)  # noqa: N815
    micLevel = Property(float, lambda s: s._mic, notify=levelsChanged)  # noqa: N815
    outLevel = Property(float, lambda s: s._out, notify=levelsChanged)  # noqa: N815
    nowPlaying = Property("QVariantMap", lambda s: s._np, notify=musicChanged)  # noqa: N815
    integrations = Property("QVariantList", lambda s: s._integrations, notify=overviewChanged)
    tasks = Property("QVariantList", lambda s: s._tasks, notify=overviewChanged)
    running = Property("QVariantList", lambda s: s._running, notify=overviewChanged)
    permissions = Property("QVariantList", lambda s: s._permissions, notify=overviewChanged)
    phones = Property("QVariantList", lambda s: s._phones, notify=overviewChanged)
    settings = Property("QVariantMap", lambda s: s._settings, notify=overviewChanged)
    busySetting = _p("_busy_setting")  # noqa: N815 -- a setting still being applied (hearing loads a model)
    chatModel = Property(QObject, lambda s: s.chat, constant=True)  # noqa: N815
    feedModel = Property(QObject, lambda s: s.feed, constant=True)  # noqa: N815

    def _set(self, **kv) -> None:
        dirty = False
        for k, v in kv.items():
            if getattr(self, k) != v:
                setattr(self, k, v)
                dirty = True
        if dirty:
            self.changed.emit()

    # ---------- from the link ----------
    @Slot(bool)
    def on_link(self, up: bool) -> None:
        if up:
            self._send({"type": "settings"})
            self.chat.clear()  # history follows and fills it again
            self.feed.clear()
            self._set(_linked=True, _problem="")
        elif not self._fatal:
            self._set(_linked=False, _state="offline", _problem="Lost the connection to Jarvis. Trying again.",
                      _confirm="", _heard="", _reply="")
            self._np = {}
            self.musicChanged.emit()

    @Slot(str)
    def on_problem(self, why: str) -> None:
        if not self._linked and why and not self._fatal:
            self._set(_problem=why)

    @Slot(object)
    def on_core_event(self, ev) -> None:
        """Straight from the assistant's thread, for what must show even when the link never came up."""
        if ev.type == "brain":
            self._set(_brain_down=not ev.data.get("ok"))
        elif ev.type == "fatal":
            self._fatal = True
            self._set(_linked=False, _state="error", _confirm="",
                      _problem=str(ev.data.get("message") or "Something went wrong. See the logs folder."))

    @Slot(object)
    def on_message(self, msg: dict) -> None:
        kind = msg.get("type") if isinstance(msg, dict) else None
        if kind == "event":
            self.apply(msg.get("event", ""), msg.get("turn_id"), msg.get("data") or {}, msg.get("ts"))
        elif kind == "now_playing":
            card = {k: v for k, v in msg.items() if k != "type"}
            if card.get("title"):
                card["at"] = time.time() * 1000  # the card counts the position on from here
                self._np = card
            else:
                self._np = {}
            self.musicChanged.emit()
        elif kind == "weather":
            self._weather = {k: v for k, v in msg.items() if k != "type"}
            self.weatherChanged.emit()
        elif kind == "levels":
            self._mic = max(self._mic * LEVEL_DECAY, float(msg.get("mic") or 0))
            self._out = max(self._out * LEVEL_DECAY, float(msg.get("out") or 0))
            self.levelsChanged.emit()
        elif kind == "ready":
            st = msg.get("status") or {}
            self._set(_state=st.get("state") or "idle", _tutorial=st.get("tutorial") or "")
        elif kind == "history":
            for h in msg.get("items") or []:
                self.apply(h.get("event", ""), h.get("turn_id"), h.get("data") or {}, h.get("ts"), replay=True)
            if self._state not in ("speaking", "thinking"):
                self._settle()
        elif kind == "overview":
            self._integrations = list(msg.get("integrations") or [])
            self._tasks = list(msg.get("tasks") or [])
            self._running = list(msg.get("running") or [])
            self._permissions = list(msg.get("permissions") or [])
            self._phones = list(msg.get("phones") or [])
            self.overviewChanged.emit()
        elif kind == "settings":
            self._settings = {k: v for k, v in msg.items() if k != "type"}
            self.overviewChanged.emit()
        elif kind == "refused":
            why = msg.get("why") or "Jarvis can't do that right now."
            if msg.get("for") in ("set_permission", "set_setting"):
                self._set(_notice=why[0].upper() + why[1:] + ".", _busy_setting="")
                self.refresh()
            else:
                self._note(why)
        elif kind == "error" and msg.get("error"):
            self._feed("error", "Problem", str(msg["error"]), False)

    def _settle(self) -> None:
        """Jarvis has stopped talking: no line is still being spoken."""
        for i in range(max(0, len(self.chat.rows) - 12), len(self.chat.rows)):
            if self.chat.rows[i]["live"]:
                self.chat.update(i, live=False)

    def _fall(self) -> None:
        if self._mic > 0.002 or self._out > 0.002:
            self._mic *= LEVEL_DECAY
            self._out *= LEVEL_DECAY
            self.levelsChanged.emit()

    # ---------- events into rows ----------
    def _feed(self, kind: str, title: str, detail: str, ok: bool, ts: float | None = None) -> None:
        self.feed.append({"kind": kind, "title": title, "detail": detail, "ok": ok, "time": clock(ts)})

    def _note(self, text: str, ts: float | None = None) -> None:
        self.chat.append({"who": "note", "text": text, "time": clock(ts), "turn": "", "chips": [], "live": False})

    def _jarvis_row(self, tid: str | None, ts: float | None) -> int:
        i = self.chat.find_last(lambda r: r["who"] == "jarvis" and tid is not None and r["turn"] == tid)
        if i < 0 and tid is not None:
            last = self.chat.rows[-1] if self.chat.rows else None
            if last is not None and last["who"] == "jarvis" and not last["turn"] and last["live"]:
                self.chat.update(len(self.chat.rows) - 1, turn=tid)
                return len(self.chat.rows) - 1
        if i < 0:
            self.chat.append({"who": "jarvis", "text": "", "time": clock(ts), "turn": tid or "", "chips": [],
                              "live": True})
            i = len(self.chat.rows) - 1
        return i

    def _searches(self, i: int) -> list[dict]:
        return self.chat.rows[i]["searches"] or []

    def _put_searches(self, i: int, rows: list[dict]) -> None:
        self.chat.update(i, searches=rows[-5:])

    def _searched(self, i: int, done: dict) -> None:
        """A search is back: it takes the place of the line that said it was running."""
        rows = list(self._searches(i))
        k = next((k for k, s in enumerate(rows) if s["busy"]), None)
        if k is None:
            if done["query"] or done["links"]:
                rows.append(done)
        else:
            rows[k] = {**done, "query": done["query"] or rows[k]["query"]}
        self._put_searches(i, rows)

    def apply(self, ev: str, tid: str | None, d: dict, ts: float | None = None, replay: bool = False) -> None:
        if ev == "state":
            st = d.get("state") or "idle"
            if st in ("idle", "muted", "listening"):
                self._settle()
            changes = {"_state": st}
            if st not in ("confirming", "countdown"):
                changes["_confirm"] = ""
            if st == "listening":
                changes["_heard"] = changes["_reply"] = ""
            if not replay:
                self._set(**changes)
        elif ev == "transcript":
            text = (d.get("text") or "").strip()
            if not text:
                return
            i = self.chat.find_last(lambda r: r["who"] == "you" and tid is not None and r["turn"] == tid, 3)
            if i >= 0:
                self.chat.update(i, text=text)
            else:
                self.chat.append({"who": "you", "text": text, "time": clock(ts), "turn": tid or "", "chips": [],
                                  "live": False})
            if not replay:
                self._set(_heard=text)
        elif ev == "say":
            text = (d.get("text") or "").strip()
            if text:
                i = self._jarvis_row(tid, ts)
                old = self.chat.rows[i]["text"]
                self.chat.update(i, text=f"{old} {text}".strip())
                if not replay:
                    self._set(_reply=self.chat.rows[i]["text"])
        elif ev == "show":
            text = (d.get("text") or "").strip()
            if text:
                self._note(text, ts)
        elif ev == "action":
            tool, ok = d.get("tool") or "", d.get("result") == "ok"
            detail = str(d.get("detail") or d.get("result") or "")
            self._feed("action", tool_name(tool), detail, ok, ts)
            i = self._jarvis_row(tid, ts)
            chips = list(self.chat.rows[i]["chips"] or []) + [{"label": tool_name(tool), "ok": ok}]
            self.chat.update(i, chips=chips[-6:])
            if d.get("web") or tool in SEARCH_TOOLS:
                self._searched(i, search_row(d.get("web") or {}))
        elif ev == "tool":
            if d.get("status") == "running" and d.get("query") and not replay:  # on screen while he looks
                i = self._jarvis_row(tid, ts)
                self._put_searches(i, [*self._searches(i), {"query": str(d["query"])[:200], "busy": True, "links": []}])
        elif ev == "confirm":
            text = d.get("readback") or "Shall I go ahead?"
            self._feed("confirm", "Asked for your yes", text, True, ts)
            if not replay:
                self._set(_confirm=text)
        elif ev == "confirm_done":
            if not replay:
                self._set(_confirm="")
        elif ev == "turn_done":
            i = self.chat.find_last(lambda r: r["who"] == "jarvis" and r["turn"] == tid)
            if i >= 0:
                self.chat.update(i, live=False)
                if any(s["busy"] for s in self._searches(i)):  # stopped half way
                    self._put_searches(i, [{**s, "busy": False} for s in self._searches(i)])
            ms = (d.get("latency_ms") or {}).get("total")
            status = d.get("status") or "ok"
            if isinstance(ms, (int, float)):
                secs = f"{ms / 1000:.1f} s"
                if not replay:
                    self._set(_last_latency=secs)
                self._feed("turn", "Answered" if status == "ok" else status.capitalize(), f"Took {secs}",
                           status == "ok", ts)
        elif ev == "tutorial":
            if not replay:
                self._set(_tutorial=d.get("goal") or "")
        elif ev == "mcp":
            self._feed("mcp", "Connections changed", f"{len(d.get('servers') or [])} MCP servers", True, ts)
            if not replay:
                self.refresh()
        elif ev == "open_changed":
            self.refresh()
        elif ev in ("mic_lost", "mic_restored"):
            self._set(_mic_lost=ev == "mic_lost")  # from history too: it may have gone before the window was up
        elif ev == "error":
            self._feed("error", "Problem", str(d.get("message") or d.get("error") or ""), False, ts)
        elif ev == "permission":
            name = str(d.get("tool") or "").replace("_", " ").capitalize()
            self._feed("permission", "Permission changed",
                       f"{name} now {LEVEL_WORDS.get(d.get('new'), d.get('new'))} "
                       f"(it {LEVEL_WORDS.get(d.get('old'), d.get('old'))} before)", True, ts)
            if not replay:
                self.refresh()
        elif ev == "setting":
            if not replay:
                if d.get("key") == self._busy_setting:
                    self._set(_busy_setting="")
                if d.get("ok") is False:
                    self._set(_notice=f"Couldn't change that: {d.get('error') or 'see the log'}.")
                self._send({"type": "settings"})
            if d.get("ok") is False:
                self._feed("error", "Setting not changed", str(d.get("error") or ""), False, ts)

    # ---------- from the UI ----------
    @Slot(str, result=bool)
    def submit(self, text: str) -> bool:
        text = " ".join(text.split())[:500]
        if not text:
            return False
        if not self._send({"type": "command", "text": text}):
            self._note("Jarvis isn't connected, so that wasn't sent.")
            return False
        return True

    @Slot(str)
    def openLink(self, url: str) -> None:  # noqa: N802
        """A page from the log, in your own browser."""
        if web_link(url) and not QDesktopServices.openUrl(QUrl(url)):
            self._note("Windows couldn't open that link.")

    @Slot()
    def stop(self) -> None:
        self._send({"type": "stop"})

    @Slot(bool)
    def answer(self, yes: bool) -> None:
        self._send({"type": "answer", "yes": yes})

    @Slot()
    def refresh(self) -> None:
        self._send({"type": "overview"})

    @Slot()
    def loadSettings(self) -> None:  # noqa: N802
        self._send({"type": "settings"})

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value) -> None:  # noqa: N802
        self._set(_notice="")
        if key == "hearing":
            self._set(_busy_setting="hearing")
        self._send({"type": "set_setting", "key": key, "value": value})

    @Slot(str, str)
    def setPermission(self, tool: str, klass: str) -> None:  # noqa: N802
        self._set(_notice="")
        self._send({"type": "set_permission", "tool": tool, "class": klass})

    @Slot(str)
    def media(self, action: str) -> None:
        """The card's buttons. Play/pause flips at once; the next update confirms it."""
        if self._send({"type": "media", "action": action}) and action == "play_pause" and self._np:
            now = time.time() * 1000
            np = dict(self._np)
            if np.get("playing"):
                np["progress"] = np.get("progress", 0) + (now - np.get("at", now)) / 1000
            np["playing"], np["at"] = not np.get("playing"), now
            self._np = np
            self.musicChanged.emit()

    @Slot()
    def testSpeaker(self) -> None:  # noqa: N802
        self._send({"type": "test_speaker"})

    @Slot()
    def clearNotice(self) -> None:  # noqa: N802
        self._set(_notice="")

    def brain_is_back(self) -> None:
        self._set(_brain_down=False)

    def set_reduced_motion(self, on: bool) -> None:
        self._set(_reduced=on)

    @Slot()
    def refreshWeather(self) -> None:  # noqa: N802
        self._send({"type": "weather"})
