"""Start the desktop app: one copy at a time, a main window, a compact orb and a tray icon.

Closing the window keeps the app in the tray; minimising turns it into the compact orb; "Quit the
app" closes only the app. Jarvis itself keeps running throughout."""

from __future__ import annotations

import ctypes
import getpass
import logging
import subprocess
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
QML = Path(__file__).parent / "qml"
APP_ID = "Jammy.JarvisApp"
CYAN = "#4FD8FF"
ABYSS_COLORREF = 0x00120A06  # #060A12 as 0x00BBGGRR

log = logging.getLogger("jammyvoice.hub")


def _logging() -> None:
    d = ROOT / "logs"
    d.mkdir(exist_ok=True)
    h = RotatingFileHandler(d / "hub.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)


def _settings() -> tuple[int, str, bool | None]:
    """The API port and token (read here, never logged), and the reduced-motion override."""
    from dotenv import dotenv_values

    port, reduced = 8767, None
    try:
        from jammyvoice.config.loader import load_config

        cfg = load_config(ROOT / "config.yaml")
        port, reduced = cfg.api.port, cfg.ui.reduced_motion
    except Exception:  # noqa: BLE001 -- a broken config.yaml is Jarvis's to report
        log.warning("couldn't read config.yaml; using port %s", port)
    token = (dotenv_values(ROOT / ".env").get("JAMMYVOICE_API_TOKEN") or "") if (ROOT / ".env").exists() else ""
    return port, token, reduced


def _dark_title_bar(hwnd: int) -> None:
    """Windows 11's dark caption, coloured to match the app. Ignored on older Windows."""
    try:
        dwm = ctypes.WinDLL("dwmapi")
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(on), ctypes.sizeof(on))
        col = ctypes.c_uint32(ABYSS_COLORREF)
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 35, ctypes.byref(col), ctypes.sizeof(col))
    except Exception:  # noqa: BLE001
        pass


def start_jarvis() -> None:
    """Start the assistant if it isn't running (it refuses a second copy by itself)."""
    exe = Path(sys.executable)
    gui = exe.with_name("pythonw.exe")
    try:
        subprocess.Popen([str(gui if gui.exists() else exe), "-m", "jammyvoice"], cwd=str(ROOT),  # noqa: S603
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        log.info("started jarvis")
    except OSError:
        log.exception("couldn't start jarvis")


def main() -> int:
    _logging()
    from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
    from PySide6.QtGui import QAction, QGuiApplication
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from jammyvoice.hub.client import HubClient
    from jammyvoice.hub.state import HubState
    from jammyvoice.ui.icon import dial_icon
    from jammyvoice.ui.motion import reduced_motion_enabled

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:  # noqa: BLE001
        pass
    QQuickStyle.setStyle("Basic")
    app = QApplication(sys.argv)
    app.setApplicationName("Jarvis")
    app.setQuitOnLastWindowClosed(False)
    icon = dial_icon(CYAN)
    app.setWindowIcon(icon)

    # one copy: a second launch just shows the first
    key = f"jammyhub-{getpass.getuser()}"
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(400):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(400)
        return 0
    QLocalServer.removeServer(key)
    server = QLocalServer()
    server.listen(key)

    port, token, reduced_cfg = _settings()
    if not token:
        log.warning("no JAMMYVOICE_API_TOKEN in .env yet; start Jarvis once to make one")
    client = HubClient(f"ws://127.0.0.1:{port}/events", token)
    hub = HubState(client.send, start_jarvis, reduced_motion=reduced_motion_enabled(reduced_cfg))
    client.message.connect(hub.on_message, Qt.ConnectionType.QueuedConnection)
    client.linkChanged.connect(hub.on_link, Qt.ConnectionType.QueuedConnection)
    client.problem.connect(hub.on_problem, Qt.ConnectionType.QueuedConnection)
    if not token:
        hub.on_problem("Jarvis hasn't made the app's key yet. Start Jarvis once, then reopen this.")

    class Ctl(QObject):
        changed = Signal()

        def __init__(self) -> None:
            super().__init__()
            self.main: QQuickWindow | None = None
            self.compact: QQuickWindow | None = None
            self._told_tray = False
            self._placed = False

        def _place_compact(self) -> None:
            g = QGuiApplication.primaryScreen().availableGeometry()
            if self.compact is not None and not self._placed:
                self._placed = True  # after this it stays where you drag it
                self.compact.setPosition(g.x() + g.width() - self.compact.width() - 20,
                                         g.y() + g.height() - self.compact.height() - 20)

        @Slot()
        def showMain(self) -> None:  # noqa: N802
            if self.compact is not None:
                self.compact.hide()
            if self.main is not None:
                self.main.showNormal()
                self.main.raise_()
                self.main.requestActivate()
                hub.refresh()

        @Slot()
        def hideMain(self) -> None:  # noqa: N802
            if self.main is not None:
                self.main.hide()
            if not self._told_tray:
                self._told_tray = True
                tray.showMessage("Jarvis is still here", "The app is in the tray, and Jarvis keeps listening.",
                                 icon, 4000)

        @Slot()
        def toggleCompact(self) -> None:  # noqa: N802
            if self.compact is None:
                return
            if self.compact.isVisible():
                self.showMain()
            else:
                if self.main is not None:
                    self.main.hide()
                self._place_compact()
                self.compact.show()

        @Slot()
        def minimized(self) -> None:
            """Minimise turns the window into the compact orb."""
            if self.main is not None:
                self.main.showNormal()
                self.main.hide()
            self._place_compact()
            if self.compact is not None:
                self.compact.show()

        @Slot()
        def quitApp(self) -> None:  # noqa: N802
            tray.hide()
            client.stop()
            server.close()
            app.quit()

    ctl = Ctl()
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML))
    engine.warnings.connect(lambda ws: [log.error("qml: %s", w.toString()) for w in ws])
    ctx = engine.rootContext()
    ctx.setContextProperty("hub", hub)
    ctx.setContextProperty("ctl", ctl)
    engine.load(str(QML / "Main.qml"))
    engine.load(str(QML / "Compact.qml"))
    from shiboken6 import Shiboken

    roots = {o.objectName(): Shiboken.wrapInstance(Shiboken.getCppPointer(o)[0], QQuickWindow)
             for o in engine.rootObjects()}
    if "main" not in roots or "compact" not in roots:
        log.error("the app's QML failed to load")
        return 2
    ctl.main, ctl.compact = roots["main"], roots["compact"]
    ctl.main.visibilityChanged.connect(
        lambda v: ctl.minimized() if v == QQuickWindow.Visibility.Minimized else None)

    # tray
    tray = QSystemTrayIcon(icon)
    tray.setToolTip("Jarvis")
    menu = QMenu()
    for text, fn in (("Open Jarvis", ctl.showMain), ("Compact orb", ctl.toggleCompact)):
        a = QAction(text, menu)
        a.triggered.connect(fn)
        menu.addAction(a)
    start_action = QAction("Start Jarvis", menu)
    start_action.triggered.connect(hub.startJarvis)
    menu.addAction(start_action)
    stop_action = QAction("Stop what Jarvis is doing", menu)
    stop_action.triggered.connect(hub.stop)
    menu.addAction(stop_action)
    menu.addSeparator()
    quit_action = QAction("Quit the app (Jarvis keeps running)", menu)
    quit_action.triggered.connect(ctl.quitApp)
    menu.addAction(quit_action)

    def tray_state() -> None:
        start_action.setVisible(not hub.linked)
        stop_action.setEnabled(hub.linked)
        tray.setToolTip(f"Jarvis: {hub.state if hub.linked else 'not connected'}")

    hub.changed.connect(tray_state)
    tray_state()
    tray.setContextMenu(menu)
    tray.activated.connect(lambda r: ctl.showMain() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()

    server.newConnection.connect(lambda: (server.nextPendingConnection(), ctl.showMain()))

    if "--compact" in sys.argv:
        ctl.minimized()
    elif "--tray" not in sys.argv:
        ctl.main.show()
    _dark_title_bar(int(ctl.main.winId()))
    client.start()

    def ensure_shortcut() -> None:
        """First run: a "Jarvis" entry in the Start menu, so the app opens like any other."""
        try:
            from jammyvoice.ui.shortcuts import _programs_dir, make_hub_shortcut

            if not (_programs_dir() / "Jarvis.lnk").exists():
                make_hub_shortcut()
                log.info("added the Start menu shortcut")
        except Exception:  # noqa: BLE001 -- cosmetic: the app works without it
            log.warning("couldn't add the Start menu shortcut", exc_info=True)

    QTimer.singleShot(1500, ensure_shortcut)
    QTimer.singleShot(0, lambda: log.info("app started"))
    code = app.exec()
    client.stop()
    return code
