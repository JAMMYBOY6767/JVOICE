"""The settings window: which mic and speaker to use, a live meter to prove the mic
hears you, a test sound, and start with Windows. Changes apply at once and are saved
to config.yaml, so there is nothing to "apply" and nothing to forget."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider, QVBoxLayout,
    QWidget,
)

from jammyvoice.tools.spotify import REDIRECT_URI
from jammyvoice.ui.icon import ACCENT, NIGHT, RULE, dial_icon

PAPER, MIST, SIGNAL = "#E3F0FF", "#86A0C4", "#FF6B5E"
DEFAULT = "System default"
_IMG = (Path(__file__).parent / "img").as_posix()

_QSS = f"""
QWidget#settings {{ background: {NIGHT}; }}
QLabel {{ color: {PAPER}; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; }}
QLabel[role="title"] {{ font-family: Bahnschrift; font-size: 18pt; font-weight: 600; }}
QLabel[role="label"] {{ color: {PAPER}; font-weight: 600; }}
QLabel[role="hint"] {{ color: {MIST}; font-size: 9pt; }}
QComboBox {{
    color: {PAPER}; background: #091730; border: 1px solid {RULE}; border-radius: 8px;
    padding: 7px 12px; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt;
}}
QComboBox:hover, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit {{
    color: {PAPER}; background: #091730; border: 1px solid {RULE}; border-radius: 8px;
    padding: 7px 12px; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt;
    selection-background-color: #1A4C80;
}}
QLineEdit:hover, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({_IMG}/chevron.svg); width: 12px; height: 8px; margin-right: 12px; }}
QComboBox QAbstractItemView {{
    color: {PAPER}; background: #091730; border: 1px solid {RULE}; outline: none; padding: 4px;
    selection-background-color: #143A66; selection-color: {PAPER};
}}
QPushButton {{
    color: {ACCENT}; background: transparent; border: 1px solid {ACCENT}; border-radius: 8px;
    padding: 7px 14px; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; font-weight: 600;
}}
QPushButton:hover {{ background: rgba(232, 182, 90, 0.12); }}
QPushButton:focus {{ outline: none; border-width: 2px; }}
QPushButton[role="primary"] {{ color: {NIGHT}; background: {ACCENT}; }}
QPushButton[role="primary"]:hover {{ background: #8EDBFF; }}
QPushButton[role="link"] {{ color: {MIST}; border: none; padding: 7px 0; font-weight: 400; text-align: left; }}
QPushButton[role="link"]:hover {{ color: {PAPER}; text-decoration: underline; background: transparent; }}
QPushButton[role="link"]:focus {{ color: {PAPER}; text-decoration: underline; }}
QCheckBox {{ color: {PAPER}; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; spacing: 10px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {MIST}; border-radius: 5px; background: #091730; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({_IMG}/check.svg); }}
QCheckBox:focus {{ color: {ACCENT}; }}
QSlider::groove:horizontal {{ height: 4px; background: {RULE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {PAPER}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus {{ background: {ACCENT}; }}
QFrame[role="rule"] {{ background: {RULE}; max-height: 1px; border: none; }}
"""


class TickMeter(QWidget):
    """The dial's ticks laid flat: one lit tick per step of loudness. Same language as
    the overlay, so 'the mic hears me' looks the same in both places."""

    TICKS = 36

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._level = 0.0
        self._peak = 0.0
        self.setFixedHeight(22)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Microphone level")

    def set_level(self, level: float) -> None:
        level = max(0.0, min(1.0, level))
        self._peak = max(level, self._peak - 0.02)  # the peak tick falls back slowly
        if abs(level - self._level) > 0.005 or self._peak > 0:
            self._level = level
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 -- Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, n = self.width(), self.height(), self.TICKS
        gap = w / n
        lit = round(self._level * n)
        peak = min(n - 1, round(self._peak * n) - 1)
        for i in range(n):
            x = i * gap + gap / 2 - 1.5
            major = i % 6 == 0
            th = h if major else h * 0.62
            if i < lit:
                color = QColor(SIGNAL if i >= n - 3 else ACCENT)  # the last three: too loud
            elif i == peak and peak >= 0:
                color = QColor(ACCENT)
                color.setAlphaF(0.55)
            else:
                color = QColor(RULE)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x, (h - th) / 2, 3, th), 1.5, 1.5)
        p.end()


def _pick(combo: QComboBox, names: list[str], current: str | None) -> None:
    """Fill a device list and select what config.yaml points at. config.yaml may hold
    part of a name ('Microphone Array'): select the device it means. A device that is
    unplugged stays listed, so the choice isn't silently lost."""
    combo.blockSignals(True)
    combo.clear()
    combo.addItem(DEFAULT, None)
    for n in names:
        combo.addItem(n, n)
    index = 0
    if current:
        want = current.lower()
        hit = next((i for i, n in enumerate(names) if want in n.lower()), None)
        if hit is None:
            combo.addItem(f"{current} (not connected)", current)
            index = combo.count() - 1
        else:
            index = hit + 1
    combo.setCurrentIndex(index)
    combo.blockSignals(False)


class SettingsWindow(QWidget):
    _spotify_done = Signal(object)  # from the sign-in thread: None = connected, str = what went wrong
    _install_done = Signal(str)  # from the install thread: what to show
    _hearing_done = Signal(object)  # from the model-loading thread: None = ready, str = what went wrong

    def __init__(self, *, inputs: list[str], outputs: list[str], current_input: str | None,
                 current_output: str | None, on_devices: Callable[[str | None, str | None], str | None],
                 on_test_sound: Callable[[], None], level: Callable[[], float],
                 startup_on: bool | None, on_startup: Callable[[bool], bool], on_edit_config: Callable[[], None],
                 home: str | None = None, on_home: Callable[[str | None], str | None] | None = None,
                 speed: float = 1.0, on_speed: Callable[[float], None] | None = None,
                 speak: bool = True, on_speak: Callable[[bool], None] | None = None,
                 spotify_id: str | None = None, spotify_connected: bool = False,
                 on_spotify: Callable[[str, Callable[[str | None], None]], None] | None = None,
                 spotify_control: str = "spicetify", on_spotify_control: Callable[[str], None] | None = None,
                 ext_installed: bool = False, ext_connected: bool = False,
                 on_install: Callable[[Callable[[str], None]], None] | None = None,
                 memory_count: int | None = None, on_forget_all: Callable[[], None] | None = None,
                 hearing: str = "balanced",
                 on_hearing: Callable[[str, Callable[[str | None], None]], None] | None = None,
                 mcp_servers: dict | None = None, mcp_status: Callable[[], list[dict]] | None = None,
                 on_mcp: Callable[[dict, Callable[[str | None], None]], None] | None = None):
        super().__init__(None, Qt.WindowType.Window)
        self.setObjectName("settings")
        self.setWindowTitle("JammyVoice settings")
        self.setWindowIcon(dial_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(_QSS)
        self.setFixedWidth(460)
        self._on_devices, self._level = on_devices, level

        title = QLabel("Settings")
        title.setProperty("role", "title")

        self.mic = QComboBox()
        self.mic.setAccessibleName("Microphone")
        self.speaker = QComboBox()
        self.speaker.setAccessibleName("Speaker")
        _pick(self.mic, inputs, current_input)
        _pick(self.speaker, outputs, current_output)
        for c in (self.mic, self.speaker):
            c.setMinimumHeight(38)
            c.currentIndexChanged.connect(self._devices_changed)

        # how hard Jarvis listens: speed against accuracy (times measured on this laptop)
        self.hearing = QComboBox()
        self.hearing.setAccessibleName("Hearing")
        self.hearing.setMinimumHeight(34)
        for text, value in (("Fastest", "fast"), ("Balanced", "balanced"), ("Most accurate", "accurate")):
            self.hearing.addItem(text, value)
        if self.hearing.findData(hearing) < 0:
            self.hearing.addItem("Custom (config file)", hearing)
        self.hearing.setCurrentIndex(self.hearing.findData(hearing))
        self._hearing_was = self.hearing.currentIndex()
        self.hearing.setToolTip("Fastest: about a quarter second, mishears names more.\n"
                                "Balanced: under a second, knows your app names.\n"
                                "Most accurate: about two seconds, best with names and accents.")

        def hearing_changed() -> None:
            mode = self.hearing.currentData()
            if on_hearing is None or mode not in ("fast", "balanced", "accurate"):
                return
            self.hearing.setEnabled(False)
            self._say("Loading the new hearing… a few seconds.")
            on_hearing(mode, self._hearing_done.emit)

        def hearing_result(err) -> None:
            self.hearing.setEnabled(True)
            if err:
                self.hearing.blockSignals(True)
                self.hearing.setCurrentIndex(self._hearing_was)
                self.hearing.blockSignals(False)
                self._say(f"Hearing wasn't changed: {err}.", error=True)
            else:
                self._hearing_was = self.hearing.currentIndex()
                self._say("Saved. Try saying something with a name in it.")

        self.hearing.currentIndexChanged.connect(hearing_changed)
        self._hearing_done.connect(hearing_result)
        if on_hearing is None:
            self.hearing.setEnabled(False)

        self.meter = TickMeter()
        mic_hint = QLabel("Say something. The ticks should move.")
        mic_hint.setProperty("role", "hint")

        test = QPushButton("Play test sound")
        test.setCursor(Qt.CursorShape.PointingHandCursor)
        test.clicked.connect(on_test_sound)
        speaker_row = QHBoxLayout()
        speaker_row.setSpacing(10)
        speaker_row.addWidget(self.speaker, 1)
        speaker_row.addWidget(test)

        self.home = QLineEdit(home or "")
        self.home.setPlaceholderText("Your town, for the weather")
        self.home.setAccessibleName("Home town")
        self.home.setMinimumHeight(38)
        self.home.setMaxLength(80)
        self._home_saved = home or ""

        def home_done() -> None:
            town = " ".join(self.home.text().split())
            if town == self._home_saved or on_home is None:
                return
            err = on_home(town or None)
            if err:
                self._say(err, error=True)
            else:
                self._home_saved = town
                self._say(f"Saved. Weather is for {town} now." if town else "Saved. I'll ask which town.")

        self.home.editingFinished.connect(home_done)
        if on_home is None:
            self.home.setEnabled(False)

        # ----- voice
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(60, 160)
        self.speed.setSingleStep(5)
        self.speed.setPageStep(10)
        self.speed.setValue(round(speed * 100))
        self.speed.setAccessibleName("Voice speed")
        self.speed_label = QLabel(self._speed_text(speed))
        self.speed_label.setProperty("role", "hint")
        self.speed_label.setMinimumWidth(64)
        self.speed_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._speed_apply = QTimer(self)
        self._speed_apply.setSingleShot(True)
        self._speed_apply.setInterval(350)  # apply once the slider settles, not on every pixel

        def speed_moved(v: int) -> None:
            self.speed_label.setText(self._speed_text(v / 100))
            self._speed_apply.start()

        def speed_apply() -> None:
            if on_speed is not None:
                on_speed(self.speed.value() / 100)
                self._say("Saved. Press Play test sound to hear it.")

        self.speed.valueChanged.connect(speed_moved)
        self._speed_apply.timeout.connect(speed_apply)
        self.speak = QCheckBox("Speak answers out loud")
        self.speak.setChecked(speak)
        self.speak.setAccessibleDescription("When off, answers only appear on screen. Questions before "
                                            "risky actions and timers are still spoken.")

        def speak_changed(on: bool) -> None:
            if on_speak is not None:
                on_speak(on)
                self._say("Saved. Answers are spoken." if on else
                          "Saved. Answers appear on screen only. Confirmations and timers still speak.")

        self.speak.toggled.connect(speak_changed)

        # ----- Spotify
        self.spotify_id = QLineEdit(spotify_id or "")
        self.spotify_id.setPlaceholderText("Client ID from developer.spotify.com")
        self.spotify_id.setAccessibleName("Spotify client ID")
        self.spotify_id.setMinimumHeight(38)
        self.spotify_id.setMaxLength(64)
        self.spotify_btn = QPushButton("Reconnect" if spotify_connected else "Connect")
        self.spotify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.spotify_hint = QLabel("Connected. Say \u201cplay\u201d and a song name." if spotify_connected else
                                   "Sign in once. Playing needs Spotify Premium. In your app on "
                                   f"developer.spotify.com, add the Redirect URI {REDIRECT_URI}")
        self.spotify_hint.setProperty("role", "hint")
        self.spotify_hint.setWordWrap(True)

        def spotify_result(err) -> None:
            self.spotify_btn.setEnabled(True)
            if err:
                self.spotify_btn.setText("Connect")
                self._say(f"Spotify wasn't connected: {err}.", error=True)
            else:
                self.spotify_btn.setText("Reconnect")
                self.spotify_hint.setText("Connected. Say \u201cplay\u201d and a song name.")
                self._say("Spotify is connected.")

        self._spotify_done.connect(spotify_result)

        def spotify_connect() -> None:
            cid = self.spotify_id.text().strip()
            if not cid:
                self._say("Paste your Spotify client ID first.", error=True)
                return
            if on_spotify is None:
                return
            self.spotify_btn.setEnabled(False)
            self.spotify_btn.setText("Waiting\u2026")
            self._say("Finish signing in in your browser.")
            on_spotify(cid, self._spotify_done.emit)

        self.spotify_btn.clicked.connect(spotify_connect)
        if on_spotify is None:
            self.spotify_btn.setEnabled(False)

        # how Spotify is controlled: the extension inside the app, the account, or just search
        self.spotify_mode = QComboBox()
        self.spotify_mode.setAccessibleName("Spotify control")
        self.spotify_mode.setMinimumHeight(34)
        for text, value in (("Inside the Spotify app", "spicetify"), ("With your account", "web"),
                            ("Open search only", "search")):
            self.spotify_mode.addItem(text, value)
        self.spotify_mode.setCurrentIndex(max(0, self.spotify_mode.findData(spotify_control)))
        self.install_btn = QPushButton("Reinstall in Spotify" if ext_installed else "Install in Spotify")
        self.install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_hint = QLabel(self._ext_text(ext_installed, ext_connected))
        self.install_hint.setProperty("role", "hint")
        self.install_hint.setWordWrap(True)
        self.search_hint = QLabel("“Play …” opens Spotify’s search. You press play.")
        self.search_hint.setProperty("role", "hint")

        def show_mode() -> None:
            mode = self.spotify_mode.currentData()
            for w, on in ((self.install_btn, mode == "spicetify"), (self.install_hint, mode == "spicetify"),
                          (self.spotify_id, mode == "web"), (self.spotify_btn, mode == "web"),
                          (self.spotify_hint, mode == "web"), (self.search_hint, mode == "search")):
                w.setVisible(on)

        def mode_changed() -> None:
            show_mode()
            if on_spotify_control is not None:
                on_spotify_control(self.spotify_mode.currentData())
                self._say("Saved.")

        self.spotify_mode.currentIndexChanged.connect(mode_changed)

        def install_result(text: str) -> None:
            self.install_btn.setEnabled(True)
            failed = text.startswith("Couldn")
            if not failed:
                self.install_btn.setText("Reinstall in Spotify")
                self.install_hint.setText(self._ext_text(True, False))
            self._say(text, error=failed)

        self._install_done.connect(install_result)

        def install() -> None:
            if on_install is None:
                return
            self.install_btn.setEnabled(False)
            self._say("Installing. Spotify will close and open again…")
            on_install(self._install_done.emit)

        self.install_btn.clicked.connect(install)
        if on_install is None:
            self.install_btn.setEnabled(False)

        self.startup = QCheckBox("Start with Windows")
        if startup_on is None:
            self.startup.hide()
        else:
            self.startup.setChecked(startup_on)

            def startup_changed(on: bool) -> None:
                ok = on_startup(on)
                if not ok:
                    self.startup.blockSignals(True)
                    self.startup.setChecked(not on)
                    self.startup.blockSignals(False)
                    self._say("Couldn't change start with Windows. See the log.", error=True)

            self.startup.toggled.connect(startup_changed)

        # memory: forgetting everything takes a second click
        self.forget_btn = QPushButton(self._memory_text(memory_count))
        self.forget_btn.setProperty("role", "link")
        self.forget_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.forget_btn.setAccessibleName("Forget everything Jarvis remembers")
        self._forget_armed = QTimer(self)
        self._forget_armed.setSingleShot(True)
        self._forget_armed.setInterval(4000)
        self._forget_armed.timeout.connect(lambda: self.forget_btn.setText(self._memory_text(memory_count)))

        def forget_clicked() -> None:
            nonlocal memory_count
            if not self._forget_armed.isActive():
                self._forget_armed.start()
                self.forget_btn.setText("Click again to forget it all")
                return
            self._forget_armed.stop()
            if on_forget_all is not None:
                on_forget_all()
            memory_count = 0
            self.forget_btn.setText(self._memory_text(0))
            self._say("Forgotten. Jarvis remembers nothing now.")

        self.forget_btn.clicked.connect(forget_clicked)
        self.forget_btn.setVisible(bool(memory_count) and on_forget_all is not None)

        # MCP connections: their own window (a list, tools and a form don't fit this column)
        self._mcp_servers = dict(mcp_servers or {})
        self._mcp_status = mcp_status or (lambda: [])
        self.mcp_hint = QLabel(self._mcp_text(self._mcp_servers, self._mcp_status()))
        self.mcp_hint.setProperty("role", "hint")
        self.mcp_btn = QPushButton("Manage")
        self.mcp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mcp_btn.setAccessibleName("Manage connections")
        self.mcp_btn.setEnabled(on_mcp is not None)
        self._connections = None

        def open_connections() -> None:
            from jammyvoice.ui.connections import ConnectionsWindow

            if self._connections is not None and self._connections.isVisible():
                self._connections.raise_()
                return

            def save(servers: dict, done: Callable[[str | None], None]) -> None:
                def finished(err) -> None:
                    if not err:
                        self._mcp_servers = servers
                    done(err)
                on_mcp(servers, finished)

            self._connections = ConnectionsWindow(servers=self._mcp_servers, status=self._mcp_status, on_save=save)
            self._connections.destroyed.connect(lambda: setattr(self, "_connections", None))
            self._connections.show()

        self.mcp_btn.clicked.connect(open_connections)

        self.status = QLabel(" ")
        self.status.setProperty("role", "hint")
        self.status.setAccessibleName("Status")

        edit = QPushButton("Edit config file")
        edit.setProperty("role", "link")
        edit.setCursor(Qt.CursorShape.PointingHandCursor)
        edit.clicked.connect(on_edit_config)
        done = QPushButton("Done")
        done.setProperty("role", "primary")
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.setDefault(True)
        done.clicked.connect(self.close)

        def label(text: str) -> QLabel:
            lab = QLabel(text)
            lab.setProperty("role", "label")
            return lab

        def rule() -> QFrame:
            f = QFrame()
            f.setProperty("role", "rule")
            f.setFixedHeight(1)
            return f

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 18)
        lay.setSpacing(0)
        lay.addWidget(title)
        lay.addSpacing(14)
        mic_head = QHBoxLayout()
        mic_head.addWidget(label("Microphone"))
        mic_head.addStretch(1)
        hear = QLabel("Hearing")
        hear.setProperty("role", "hint")
        mic_head.addWidget(hear)
        mic_head.addSpacing(8)
        mic_head.addWidget(self.hearing)
        lay.addLayout(mic_head)
        lay.addSpacing(8)
        lay.addWidget(self.mic)
        lay.addSpacing(12)
        lay.addWidget(self.meter)
        lay.addSpacing(6)
        lay.addWidget(mic_hint)
        lay.addSpacing(16)
        lay.addWidget(label("Speaker"))
        lay.addSpacing(8)
        lay.addLayout(speaker_row)
        lay.addSpacing(16)
        lay.addWidget(label("Voice speed"))
        lay.addSpacing(8)
        speed_row = QHBoxLayout()
        speed_row.setSpacing(12)
        speed_row.addWidget(self.speed, 1)
        speed_row.addWidget(self.speed_label)
        lay.addLayout(speed_row)
        lay.addSpacing(12)
        lay.addWidget(self.speak)
        lay.addSpacing(16)
        lay.addWidget(label("Home town"))
        lay.addSpacing(8)
        lay.addWidget(self.home)
        lay.addSpacing(16)
        spotify_head = QHBoxLayout()
        spotify_head.addWidget(label("Spotify"))
        spotify_head.addStretch(1)
        spotify_head.addWidget(self.spotify_mode)
        lay.addLayout(spotify_head)
        lay.addSpacing(8)
        spotify_row = QHBoxLayout()
        spotify_row.setSpacing(10)
        spotify_row.addWidget(self.spotify_id, 1)
        spotify_row.addWidget(self.spotify_btn)
        spotify_row.addWidget(self.install_btn)
        spotify_row.addWidget(self.install_hint, 1)
        spotify_row.addWidget(self.search_hint, 1)
        lay.addLayout(spotify_row)
        lay.addSpacing(6)
        lay.addWidget(self.spotify_hint)
        lay.addSpacing(16)
        lay.addWidget(label("Connections"))
        lay.addSpacing(8)
        mcp_row = QHBoxLayout()
        mcp_row.setSpacing(10)
        mcp_row.addWidget(self.mcp_hint, 1)
        mcp_row.addWidget(self.mcp_btn)
        lay.addLayout(mcp_row)
        lay.addSpacing(16)
        lay.addWidget(rule())
        lay.addSpacing(16)
        bottom = QHBoxLayout()
        bottom.addWidget(self.startup)
        bottom.addStretch(1)
        bottom.addWidget(self.forget_btn)
        lay.addLayout(bottom)
        lay.addSpacing(16)
        lay.addWidget(self.status)
        lay.addSpacing(10)
        foot = QHBoxLayout()
        foot.addWidget(edit)
        foot.addStretch(1)
        foot.addWidget(done)
        lay.addLayout(foot)

        show_mode()
        title.setFont(QFont("Bahnschrift", 18, QFont.Weight.DemiBold))
        self._timer = QTimer(self)
        self._timer.timeout.connect(lambda: self.meter.set_level(self._level()))
        self._clear = QTimer(self)
        self._clear.setSingleShot(True)
        self._clear.timeout.connect(lambda: self.status.setText(" "))

    def showEvent(self, event) -> None:  # noqa: N802
        self._timer.start(33)
        self.mcp_hint.setText(self._mcp_text(self._mcp_servers, self._mcp_status()))
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    @staticmethod
    def _memory_text(n: int | None) -> str:
        if not n:
            return "Memory is empty"
        return f"Forget all {n} memories" if n != 1 else "Forget the 1 memory"

    @staticmethod
    def _mcp_text(servers: dict, status: list[dict]) -> str:
        if not servers:
            return "No MCP servers yet. Add one to give Jarvis its tools."
        up = sum(1 for s in status if s.get("status") == "connected")
        bad = sum(1 for s in status if s.get("status") == "failed")
        n = len(servers)
        text = f"{up} of {n} connected" if n != 1 else ("Connected" if up else "1 server, not connected")
        return text + (f" · {bad} couldn't connect" if bad else "")

    @staticmethod
    def _ext_text(installed: bool, connected: bool) -> str:
        if connected:
            return "Connected. Say “play” and a song name."
        if installed:
            return "Installed. It connects while Spotify is open."
        return "Needs Spicetify. Spotify restarts once."

    @staticmethod
    def _speed_text(speed: float) -> str:
        if abs(speed - 1.0) < 0.025:
            return "Normal"
        return f"{speed:.2f}".rstrip("0").rstrip(".") + "\u00d7"

    def _say(self, text: str, error: bool = False) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {SIGNAL};" if error else "")
        self._clear.start(5000)

    def _devices_changed(self) -> None:
        err = self._on_devices(self.mic.currentData(), self.speaker.currentData())
        if err:
            self._say(err, error=True)
        else:
            self._say("Saved. In use now.")
