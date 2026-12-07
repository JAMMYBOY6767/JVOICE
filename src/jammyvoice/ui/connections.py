"""Settings > Connections: MCP servers whose tools Jarvis can use.

Add a server by its command (a program and its arguments, run without a shell) or its URL,
see whether it connected and why not, and choose for each tool: asks first (the default),
safe, or blocked. Nothing is saved until "Save and reconnect"; then it goes to config.yaml."""

import copy
import re
import shlex
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from jammyvoice.ui.icon import dial_icon
from jammyvoice.ui.settings import _QSS, SIGNAL

CLASSES = (("Asks first", "CONFIRM"), ("Safe", "SAFE"), ("Blocked", "BLOCKED"))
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
        return f"Connected · {d}", False
    if s == "connecting":
        return "Connecting…", False
    if s == "failed":
        return f"Couldn't connect: {d}", True
    return "Turned off" if d == "turned off" else "Not connected", False


class ConnectionsWindow(QWidget):
    _saved = Signal(object)  # None = saved, str = what went wrong (from the assistant's thread)

    def __init__(self, *, servers: dict, status: Callable[[], list[dict]],
                 on_save: Callable[[dict, Callable[[str | None], None]], None], parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setObjectName("settings")
        self.setWindowTitle("JammyVoice connections")
        self.setWindowIcon(dial_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(_QSS + "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }")
        self.setFixedWidth(460)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._servers = copy.deepcopy(servers)
        self._status_fn, self._on_save = status, on_save
        self._shown_tools: tuple = ()

        def label(text: str, role: str = "label") -> QLabel:
            lab = QLabel(text)
            lab.setProperty("role", role)
            lab.setWordWrap(True)
            return lab

        title = QLabel("Connections")
        title.setProperty("role", "title")
        title.setFont(QFont("Bahnschrift", 18, QFont.Weight.DemiBold))
        intro = label("MCP servers. Their tools become tools Jarvis can use. Each one asks you first, "
                      "unless you make it Safe. What they send back is never taken as an instruction.", "hint")

        self.server = QComboBox()
        self.server.setAccessibleName("Connection")
        self.server.setMinimumHeight(38)
        self.server.currentIndexChanged.connect(lambda _i: self._refresh(force=True))
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setProperty("role", "link")
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.clicked.connect(self._remove)
        self.state = label(" ", "hint")
        self.state.setAccessibleName("Connection status")

        self.tools_box = QWidget()
        self.tools_lay = QVBoxLayout(self.tools_box)
        self.tools_lay.setContentsMargins(0, 0, 0, 0)
        self.tools_lay.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.tools_box)
        scroll.setMaximumHeight(220)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("Name, e.g. memory")
        self.new_name.setAccessibleName("New connection name")
        self.new_target = QLineEdit()
        self.new_target.setPlaceholderText("Command or URL, e.g. npx -y @modelcontextprotocol/server-memory")
        self.new_target.setAccessibleName("New connection command or URL")
        self.new_keys = QLineEdit()
        self.new_keys.setPlaceholderText(".env key names it needs (optional)")
        self.new_keys.setAccessibleName("Keys from the .env file")
        self.new_keys.setToolTip("Names only, never the values: the values stay in your .env file.\n"
                                 "For a command they are passed in its environment;\n"
                                 "for a URL the first one is sent as its Authorization header.")
        add = QPushButton("Add")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._add)
        self.new_target.returnPressed.connect(self._add)

        self.status = label(" ", "hint")
        self.status.setAccessibleName("Status")
        self.save_btn = QPushButton("Save and reconnect")
        self.save_btn.setProperty("role", "primary")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._save)
        close = QPushButton("Close")
        close.setProperty("role", "link")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close)
        self._saved.connect(self._save_result)

        rule = QFrame()
        rule.setProperty("role", "rule")
        rule.setFixedHeight(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 18)
        lay.setSpacing(0)
        lay.addWidget(title)
        lay.addSpacing(6)
        lay.addWidget(intro)
        lay.addSpacing(16)
        head = QHBoxLayout()
        head.addWidget(label("Connection"))
        head.addStretch(1)
        head.addWidget(self.remove_btn)
        lay.addLayout(head)
        lay.addSpacing(8)
        lay.addWidget(self.server)
        lay.addSpacing(6)
        lay.addWidget(self.state)
        lay.addSpacing(12)
        lay.addWidget(scroll)
        lay.addSpacing(16)
        lay.addWidget(rule)
        lay.addSpacing(16)
        lay.addWidget(label("Add a connection"))
        lay.addSpacing(8)
        lay.addWidget(self.new_name)
        lay.addSpacing(8)
        lay.addWidget(self.new_target)
        lay.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.new_keys, 1)
        row.addWidget(add)
        lay.addLayout(row)
        lay.addSpacing(16)
        lay.addWidget(self.status)
        lay.addSpacing(10)
        foot = QHBoxLayout()
        foot.addWidget(close)
        foot.addStretch(1)
        foot.addWidget(self.save_btn)
        lay.addLayout(foot)

        self._remove_armed = QTimer(self)
        self._remove_armed.setSingleShot(True)
        self._remove_armed.setInterval(4000)
        self._remove_armed.timeout.connect(lambda: self.remove_btn.setText("Remove"))
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._refresh)
        self._fill_servers()

    # ---------- what's shown
    def _fill_servers(self, pick: str | None = None) -> None:
        self.server.blockSignals(True)
        self.server.clear()
        for name in self._servers:
            self.server.addItem(name, name)
        if pick is not None and self.server.findData(pick) >= 0:
            self.server.setCurrentIndex(self.server.findData(pick))
        self.server.blockSignals(False)
        has = bool(self._servers)
        self.server.setEnabled(has)
        self.remove_btn.setVisible(has)
        if not has:
            self.server.addItem("No connections yet")
        self._refresh(force=True)

    def _current(self) -> str | None:
        return self.server.currentData() if self._servers else None

    def _refresh(self, force: bool = False) -> None:
        name = self._current()
        if name is None:
            self.state.setText("Add one below: a command (run without a shell) or an https URL.")
            self.state.setStyleSheet("")
            self._set_tools([], force)
            return
        st = next((s for s in self._status_fn() if s.get("name") == name), None)
        text, bad = describe(st)
        self.state.setText(text)
        self.state.setStyleSheet(f"color: {SIGNAL};" if bad else "")
        names = [t["name"] for t in (st or {}).get("tools", [])]
        names += [n for n in self._servers[name].get("tools", {}) if n not in names]  # set before, not listed now
        self._set_tools(names, force)

    def _set_tools(self, names: list[str], force: bool) -> None:
        key = (self._current(), tuple(names))
        if key == self._shown_tools and not force:
            return
        self._shown_tools = key
        while self.tools_lay.count():
            w = self.tools_lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        name = self._current()
        chosen = self._servers.get(name, {}).get("tools", {}) if name else {}
        for tool in names:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            lab = QLabel(tool)
            lab.setToolTip(tool)
            box = QComboBox()
            box.setAccessibleName(f"Safety for {tool}")
            for text, value in CLASSES:
                box.addItem(text, value)
            box.setCurrentIndex(box.findData(chosen.get(tool, "CONFIRM")))
            box.currentIndexChanged.connect(lambda _i, t=tool, b=box: self._set_class(t, b.currentData()))
            h.addWidget(lab, 1)
            h.addWidget(box)
            self.tools_lay.addWidget(row)
        if not names and name:
            self.tools_lay.addWidget(QLabel("Its tools appear here once it connects."))

    # ---------- changes
    def _set_class(self, tool: str, klass: str) -> None:
        name = self._current()
        if name is None:
            return
        tools = self._servers[name].setdefault("tools", {})
        if klass == "CONFIRM":
            tools.pop(tool, None)  # the default: no need to write it down
        else:
            tools[tool] = klass
        self._say("Not saved yet: Save and reconnect.")

    def _add(self) -> bool:
        name = self.new_name.text().strip().lower()
        if not _NAME.fullmatch(name):
            self._say("Name: lower-case letters, digits, - or _ (up to 24).", error=True)
            return False
        if name in self._servers:
            self._say(f"There's already a connection called {name}.", error=True)
            return False
        entry = parse_target(self.new_target.text(), self.new_keys.text())
        if isinstance(entry, str):
            self._say(entry, error=True)
            return False
        self._servers[name] = entry
        for w in (self.new_name, self.new_target, self.new_keys):
            w.clear()
        self._fill_servers(pick=name)
        self._say(f"Added {name}. Save and reconnect to start it.")
        return True

    def _remove(self) -> None:
        name = self._current()
        if name is None:
            return
        if not self._remove_armed.isActive():
            self._remove_armed.start()
            self.remove_btn.setText(f"Click again to remove {name}")
            return
        self._remove_armed.stop()
        self.remove_btn.setText("Remove")
        del self._servers[name]
        self._fill_servers()
        self._say(f"Removed {name}. Save and reconnect to apply.")

    def _save(self) -> None:
        # a connection typed in but not added yet is what the user means to save
        if (self.new_name.text().strip() or self.new_target.text().strip()) and not self._add():
            return
        self.save_btn.setEnabled(False)
        self._say("Saving…")
        self._on_save(copy.deepcopy(self._servers), self._saved.emit)

    def _save_result(self, err) -> None:
        self.save_btn.setEnabled(True)
        if err:
            self._say(f"Not saved: {err}", error=True)
        elif not self._servers:
            self._say("Saved. There are no connections to start.")
        else:
            self._say("Saved. Starting them; the line under the name shows how it went.")

    def _say(self, text: str, error: bool = False) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {SIGNAL};" if error else "")

    def showEvent(self, event) -> None:  # noqa: N802
        self._poll.start(1000)
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._poll.stop()
        super().hideEvent(event)
