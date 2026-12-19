"""Start JammyVoice:  uv run jammyvoice   (or double-click start.bat).

The overlay and tray run on the main (Qt) thread. The assistant runs its own asyncio
loop on a background thread; events cross over through Bridge.post (a queued signal)
and UI actions cross back with loop.call_soon_threadsafe.

    uv run jammyvoice --console    no window, prints to the terminal (the old mode)
"""

import asyncio
import logging
import os
import signal
import sys
import threading
from pathlib import Path

from jammyvoice.config.loader import ConfigError, load_config, load_secrets
from jammyvoice.core.events import Event, EventBus
from jammyvoice.core.logging import setup_logging

ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger("jammyvoice")


async def _console(bus: EventBus) -> None:
    """Print what's happening (also useful under the overlay when started from a terminal)."""
    q = bus.subscribe()
    while True:
        ev = await q.get()
        if ev.type == "wake":
            print(f"  (wake {ev.data['score']})", flush=True)
        elif ev.type == "state":
            print(f"[{ev.data['state']}]", flush=True)
        elif ev.type == "transcript":
            print(f"  you: {ev.data['text']!r}", flush=True)
        elif ev.type == "say":
            print(f"  jarvis: {ev.data['text']}", flush=True)
        elif ev.type == "show":
            print(f"  (on screen)\n{ev.data['text']}", flush=True)
        elif ev.type == "turn_done":
            print(f"  latency ms: {ev.data['latency_ms']}", flush=True)
        elif ev.type == "mic_open":
            print(f"  mic: {ev.data['name']}", flush=True)
            if ev.data["virtual"]:
                print("  ! that's a virtual mic (an app like Voicemod). If that app is off it sends"
                      " silence. Set audio.input_device in config.yaml, e.g. \"Microphone Array\".", flush=True)
        elif ev.type in ("mic_lost", "mic_restored"):
            print(f"  ! {ev.type}", flush=True)


def _prepare():
    """Config, secrets, logging. Returns (cfg, secrets), or the reason it can't start."""
    try:
        cfg = load_config(ROOT / "config.yaml")
        secrets = load_secrets(ROOT / ".env")
    except ConfigError as e:
        return str(e)
    setup_logging(
        ROOT / "logs", [secrets.nvidia_api_key.get_secret_value(), secrets.api_token.get_secret_value()]
        + ([secrets.elevenlabs_api_key.get_secret_value()] if secrets.elevenlabs_api_key else [])
    )
    return cfg, secrets


def _key_label(combo: str) -> str:
    return "+".join(p.strip().title() for p in combo.split("+"))


async def _run_core(cfg, secrets, on_ready=None, on_event=None, on_toggle=None, on_type=None,
                    on_settings=None, on_hub=None, server: bool = False) -> None:
    from jammyvoice.core.orchestrator import Assistant

    bus = EventBus()
    if server:  # no desktop, mic or speakers: phones only (core/headless.py)
        from jammyvoice.core.headless import NullMic, NullPlayer, NullWake, ServerPlatform

        asst = Assistant(cfg, secrets, bus, ROOT, server=True, platform=ServerPlatform(), mic=NullMic(),
                         player=NullPlayer(), wake=NullWake())
    else:
        asst = Assistant(cfg, secrets, bus, ROOT)
    tasks = [asyncio.ensure_future(_console(bus))]
    if on_event is not None:
        async def forward() -> None:
            q = bus.subscribe()
            while True:
                on_event(await q.get())

        tasks.append(asyncio.ensure_future(forward()))
        await asyncio.sleep(0)  # let the subscriber attach before "starting" goes out
    hk = api = None
    try:
        print("Loading models...", flush=True)
        await asst.start()
        try:  # the local API for JammyHub: 127.0.0.1 only, token from .env
            from jammyvoice.api.server import LocalApi

            from jammyvoice.api.phones import Phones
            from jammyvoice.api.server import PhoneHooks

            asst.phones = Phones(ROOT / "data" / "phones.json")
            api = LocalApi(bus, secrets.api_token.get_secret_value(), status=asst.status,
                           command=lambda t: asst.submit_text(t, origin="api"), stop=lambda: asst.kill("api"),
                           host=cfg.api.host, port=cfg.api.port, remote_host=cfg.api.remote_host,
                           phones=asst.phones,
                           phone_hooks=PhoneHooks(command=lambda t, link: asst.submit_text(t, origin="phone", link=link),
                                                  audio=asst.submit_audio, answer=asst.phone_answer,
                                                  gone=asst.phone_gone, owns=asst.phone_owns),
                           answer=asst.resolve_confirm, overview=asst.overview,
                           levels=lambda: (asst.mic.level(), asst.player.level()),
                           open_settings=on_settings, on_hub=on_hub, desktop=asst)
            asst.on_forget_phones = lambda: asyncio.ensure_future(api.drop_phones())
            await api.start()
        except OSError:
            log.warning("couldn't open the local API port; the API is off", exc_info=True)
            api = None
        if server:
            print("Ready (server mode). Talk to me from Jammy Mobile; pair a phone with "
                  "`python -m jammyvoice.pair`.", flush=True)
            log.info("started", extra={"fast_model": asst.fast_model, "stt": asst.stt.name, "mode": "server"})
            if api is None:
                raise SystemExit("the API port is taken, so no phone can reach me")
            stop = asyncio.Event()
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGTERM, signal.SIGINT):  # systemd stops services with SIGTERM
                try:
                    loop.add_signal_handler(sig, stop.set)
                except (NotImplementedError, RuntimeError):  # Windows: Ctrl+C still raises KeyboardInterrupt
                    pass
            await stop.wait()
            return
        from jammyvoice.core.hotkeys import Hotkeys

        hk = Hotkeys(cfg.hotkeys, asyncio.get_running_loop(), asst.ptt_down, asst.ptt_up, asst.kill, on_toggle, on_type,
                     on_ptt_cancel=asst.ptt_cancel)
        hk.start()
        print(f'Ready. Say "Hey Jarvis", or hold [{cfg.hotkeys.push_to_talk}] and talk. '
              f'"Stand down" or [{cfg.hotkeys.kill}] stops it.', flush=True)
        log.info("started", extra={"fast_model": asst.fast_model, "stt": asst.stt.name})
        if on_ready is not None:
            on_ready(asst)
        await asst.run_mic()
    finally:
        if api is not None:
            await api.aclose()
        if hk is not None:
            hk.stop()
        for t in tasks:
            t.cancel()
        await asst.aclose()


# ---------- console mode ----------
def _main_console(cfg, secrets) -> int:
    try:
        asyncio.run(_run_core(cfg, secrets))
    except KeyboardInterrupt:
        print("Goodbye, sir.")
    return 0


# ---------- overlay mode ----------
class _Core:
    """The assistant's asyncio loop, on its own thread."""

    def __init__(self, cfg, secrets, bridge):
        self.cfg, self.secrets, self.bridge = cfg, secrets, bridge
        self.loop = asyncio.new_event_loop()
        self.asst = None
        self._task: asyncio.Task | None = None
        self.thread = threading.Thread(target=self._run, name="jv-core", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def _ready(self, asst) -> None:
        self.asst = asst

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self._task = self.loop.create_task(_run_core(
                self.cfg, self.secrets, on_ready=self._ready, on_event=self.bridge.post,
                on_toggle=self.bridge.toggleRequested.emit, on_type=self.bridge.typeRequested.emit,
                on_settings=self.bridge.settingsRequested.emit, on_hub=self.bridge.hubPresent.emit))
            self.loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001 -- show it on screen, not just in a dead thread
            log.exception("core crashed")
            self.bridge.post(Event("fatal", None, {"message": f"{type(e).__name__}: {e}. See the logs folder."}))
        finally:
            self.loop.close()

    def call(self, fn, *args) -> None:
        """From the Qt thread: run fn on the assistant's loop."""
        if self.asst is not None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(fn, *args)

    def stop(self, timeout: float = 4.0) -> None:
        if self._task is not None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self._task.cancel)
        self.thread.join(timeout)


def _single_instance(on_again):
    """Returns a server if we are the only copy; None if another copy is running
    (that copy is asked to show itself)."""
    import getpass

    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    key = f"jammyvoice-{getpass.getuser()}"
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(500):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(key)  # a crashed copy may have left it behind
    server = QLocalServer()
    server.listen(key)

    def knock() -> None:
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.disconnectFromServer()
        on_again()

    server.newConnection.connect(knock)
    return server


def launch_hub() -> None:
    """Start the desktop app as its own process: closing it never touches the assistant."""
    import subprocess

    exe = Path(sys.executable)
    gui = exe.with_name("pythonw.exe") if exe.name.lower() == "python.exe" else exe
    try:
        subprocess.Popen([str(gui if gui.exists() else exe), "-m", "jammyvoice.hub"], cwd=str(ROOT),  # noqa: S603
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    except OSError:
        log.exception("couldn't start the desktop app")


def _main_overlay() -> int:
    from PySide6.QtCore import QMetaObject, Qt, QTimer
    from PySide6.QtGui import QWindow
    from PySide6.QtWidgets import QApplication, QMessageBox

    from jammyvoice.audio.capture import list_devices
    from jammyvoice.config.edit import set_audio, set_values
    from jammyvoice.core.states import Trigger
    from jammyvoice.stt.factory import hearing_of
    from jammyvoice.tools.spicetify import is_installed as spicetify_installed
    from jammyvoice.ui import focus, shortcuts
    from jammyvoice.ui.bridge import Bridge
    from jammyvoice.ui.icon import dial_icon
    from jammyvoice.ui.motion import reduced_motion_enabled
    from jammyvoice.ui.overlay import create_overlay
    from jammyvoice.ui.settings import SettingsWindow
    from jammyvoice.ui.tray import Tray

    shortcuts.set_process_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName("JammyVoice")
    app.setWindowIcon(dial_icon())
    app.setQuitOnLastWindowClosed(False)
    win = None

    def show_overlay() -> None:
        if win is None:
            return
        win.show()
        tray.set_overlay_visible(True)
        if not win.property("expanded"):
            QMetaObject.invokeMethod(win, "toggle")

    server = _single_instance(lambda: show_overlay())
    if server is None:
        return 0  # already running: it has been asked to show itself

    prepared = _prepare()
    if isinstance(prepared, str):
        QMessageBox.critical(None, "JammyVoice can't start",
                             f"{prepared}\n\nFix it in config.yaml or .env in:\n{ROOT}")
        return 2
    cfg, secrets = prepared
    hk = cfg.hotkeys
    bridge = Bridge(
        reduced_motion=reduced_motion_enabled(cfg.ui.reduced_motion),
        hint=f"Say “Hey Jarvis” or hold {_key_label(hk.push_to_talk)}",
        stop_key=_key_label(hk.kill),
        type_key=_key_label(hk.type_request),
    )
    engine, win = create_overlay(bridge)
    from jammyvoice.tools import gesture
    from jammyvoice.ui.handcursor import HandCursor

    hand_cursor = HandCursor()  # the dot that follows your hand while hand control is on
    gesture.set_cursor_sink(hand_cursor.moved.emit)
    core = _Core(cfg, secrets, bridge)
    bridge.on_stop = lambda: core.asst is not None and core.call(core.asst.kill, "overlay")
    bridge.on_confirm = lambda yes: core.asst is not None and core.call(core.asst.resolve_confirm, yes)

    # ----- the text box: focus in, then back to the app you were in before anything runs
    type_box = engine.rootObjects()[0].findChild(QWindow, "typeBox")
    typing_from = [0]

    def open_typing() -> None:
        if type_box is None:
            return
        if not win.isVisible():
            show_overlay()
        if not type_box.isVisible():
            typing_from[0] = focus.foreground()
        type_box.show()
        type_box.raise_()
        type_box.requestActivate()
        focus.take_focus(int(type_box.winId()))

    def close_typing(give_back: bool = True) -> None:
        if type_box is not None and type_box.isVisible():
            type_box.hide()
            if give_back:
                focus.give_back(typing_from[0])

    def submit_typed(text: str) -> None:
        close_typing()  # the app you were in has focus again before the request runs
        if core.asst is not None:
            core.call(core.asst.type_request, text)

    bridge.on_submit = submit_typed
    bridge.on_typing_closed = close_typing
    bridge.typeRequested.connect(open_typing, Qt.ConnectionType.QueuedConnection)  # hotkey thread too

    def toggle_overlay() -> None:
        win.setVisible(not win.isVisible())
        tray.set_overlay_visible(win.isVisible())

    def mute(on: bool) -> None:
        if core.asst is not None:
            core.call(core.asst.dispatch, Trigger.MUTE if on else Trigger.UNMUTE, "tray")

    def quit_() -> None:
        tray.hide()
        win.hide()
        core.stop()
        server.close()
        app.quit()

    def startup(on: bool) -> None:
        try:
            shortcuts.set_startup(on)
        except Exception as e:  # noqa: BLE001
            log.exception("start with windows failed")
            tray.startup_action.setChecked(shortcuts.startup_enabled())
            tray.icon.showMessage("JammyVoice", f"Couldn't change start with Windows: {e}")

    def edit_config() -> None:
        os.startfile(ROOT / "config.yaml")  # noqa: S606 -- the user's own file

    def set_devices(mic: str | None, speaker: str | None) -> str | None:
        """From the settings window: use them now, and keep them for next time."""
        if core.asst is not None:
            core.call(core.asst.set_audio_devices, mic, speaker)
        try:
            set_audio(ROOT / "config.yaml", mic, speaker)
        except Exception as e:  # noqa: BLE001
            log.exception("saving audio devices failed")
            return f"In use now, but not saved: {e}"
        return None

    def set_speed(speed: float) -> None:
        if core.asst is not None:
            core.call(core.asst.set_speed, speed)  # applies and saves

    def set_speak(on: bool) -> None:
        if core.asst is not None:
            core.call(core.asst.set_speak, on)

    def connect_spotify(client_id: str, done) -> None:
        """Save the client ID, then sign in through the browser (on a thread: it waits for you)."""
        a = core.asst
        if a is None or a.spotify is None:
            done("I'm still starting up")
            return
        try:
            set_values(ROOT / "config.yaml", "spotify", {"client_id": client_id})
        except Exception:  # noqa: BLE001
            log.exception("saving the Spotify client ID failed")
        a.spotify.client_id = client_id

        def go() -> None:
            from jammyvoice.tools.spotify import SpotifyError

            try:
                a.spotify.login(lambda url: os.startfile(url))  # noqa: S606 -- Spotify's own sign-in page
                done(None)
            except SpotifyError as e:
                done(e.message)
            except Exception:  # noqa: BLE001
                log.exception("spotify sign-in failed")
                done("something went wrong, see the log")

        threading.Thread(target=go, name="jv-spotify-login", daemon=True).start()

    def set_spotify_control(mode: str) -> None:
        if core.asst is not None:
            core.call(core.asst.set_spotify_control, mode)

    def install_in_spotify(done) -> None:
        """Write the extension and run Spicetify (restarts Spotify). On a thread: it takes a while."""
        a = core.asst
        if a is None:
            done("Couldn't install it: I'm still starting up")
            return
        threading.Thread(target=lambda: done(a.install_spotify_extension()), name="jv-spicetify",
                         daemon=True).start()

    def set_hearing(mode: str, done) -> None:
        """Load the other speech model on a thread (it takes a few seconds), then swap it in."""
        a = core.asst
        if a is None:
            done("I'm still starting up")
            return
        threading.Thread(target=lambda: done(a.set_hearing(mode)), name="jv-hearing", daemon=True).start()

    def save_mcp(servers: dict, done) -> None:
        """Settings > Connections: check, save to config.yaml and reconnect, on the assistant's loop."""
        if core.asst is None:
            done("I'm still starting up")
            return
        core.call(core.asst.apply_mcp, servers, done)

    def set_home(town: str | None) -> str | None:
        if core.asst is not None:
            core.call(core.asst.set_home, town)
        try:
            set_values(ROOT / "config.yaml", "web", {"home": town})
        except Exception as e:  # noqa: BLE001
            log.exception("saving home town failed")
            return f"In use now, but not saved: {e}"
        return None

    def startup_from_settings(on: bool) -> bool:
        try:
            shortcuts.set_startup(on)
        except Exception:  # noqa: BLE001
            log.exception("start with windows failed")
            return False
        tray.startup_action.setChecked(on)
        return True

    settings_win = None

    def open_settings() -> None:
        nonlocal settings_win
        if settings_win is not None and settings_win.isVisible():
            settings_win.raise_()
            settings_win.activateWindow()
            return
        try:
            inputs, outputs = list_devices("input"), list_devices("output")
        except Exception:  # noqa: BLE001
            log.exception("listing audio devices failed")
            inputs, outputs = [], []
        a = core.asst
        settings_win = SettingsWindow(
            inputs=inputs, outputs=outputs,
            current_input=a.mic.device if a is not None else cfg.audio.input_device,
            current_output=a.player.device if a is not None else cfg.audio.output_device,
            on_devices=set_devices,
            on_test_sound=lambda: core.asst is not None and core.call(core.asst.test_speaker),
            level=lambda: bridge.micLevel,
            startup_on=shortcuts.startup_enabled(),
            on_startup=startup_from_settings,
            on_edit_config=edit_config,
            home=a.web_home if a is not None else cfg.web.home,
            on_home=set_home,
            speed=a.speed if a is not None else cfg.tts.speed,
            on_speed=set_speed,
            speak=a.speak if a is not None else cfg.tts.speak,
            on_speak=set_speak,
            spotify_id=(a.spotify.client_id if a is not None and a.spotify else cfg.spotify.client_id),
            spotify_connected=bool(a is not None and a.spotify and a.spotify.connected),
            on_spotify=connect_spotify,
            spotify_control=a.spotify_control if a is not None else cfg.spotify.control,
            on_spotify_control=set_spotify_control,
            ext_installed=spicetify_installed(),
            ext_connected=bool(a is not None and a.spotify_link and a.spotify_link.connected),
            on_install=install_in_spotify,
            memory_count=len(a.long_memory) if a is not None and a.long_memory is not None else None,
            on_forget_all=lambda: core.asst is not None and core.call(core.asst.forget_everything),
            hearing=hearing_of(a.stt_cfg if a is not None else cfg.stt),
            on_hearing=set_hearing,
            mcp_servers=(a.cfg if a is not None else cfg).mcp.model_dump(mode="json")["servers"],
            mcp_status=lambda: core.asst.mcp.status() if core.asst is not None else [],
            on_mcp=save_mcp,
        )
        settings_win.show()
        settings_win.raise_()
        settings_win.activateWindow()

    tray = Tray(
        on_toggle_overlay=toggle_overlay,
        on_mute=mute,
        on_settings=open_settings,
        on_edit_config=edit_config,
        on_logs=lambda: os.startfile(ROOT / "logs"),  # noqa: S606
        on_quit=quit_,
        on_startup=startup,
        startup_on=shortcuts.startup_enabled(),
        on_open_app=launch_hub,
    )
    bridge.settingsRequested.connect(open_settings, Qt.ConnectionType.QueuedConnection)  # from the app

    dial_was_visible = [True]

    def hub_present(n: int) -> None:
        """One orb at a time: the dial hides while the desktop app is open, and comes back after."""
        if n > 0 and win.isVisible():
            dial_was_visible[0] = True
            win.hide()
            close_typing(False)
        elif n > 0:
            dial_was_visible[0] = False
        elif n == 0 and dial_was_visible[0] and not win.isVisible():
            win.show()
        tray.set_overlay_visible(win.isVisible())

    bridge.hubPresent.connect(hub_present, Qt.ConnectionType.QueuedConnection)
    bridge.toggleRequested.connect(toggle_overlay, Qt.ConnectionType.QueuedConnection)  # hook thread
    for sig in (bridge.stateChanged, bridge.noticeChanged, bridge.tutorialChanged):
        sig.connect(lambda: tray.set_state(bridge.state, bridge.notice, bridge.tutorial))
    tray.show()
    if sys.stdin is None and "--startup" not in sys.argv:  # opened from a shortcut, not a terminal
        tray.icon.showMessage("JammyVoice is starting",
                              f"Say \u201CHey Jarvis\u201D or hold {_key_label(hk.push_to_talk)}. "
                              "It lives in the tray, by the clock.", dial_icon(), 6000)

    def poll_levels() -> None:
        a = core.asst
        if a is not None:
            bridge.feed_levels(a.mic.level(), a.player.level())

    levels = QTimer()
    levels.timeout.connect(poll_levels)
    levels.start(33)

    signal.signal(signal.SIGINT, lambda *_: quit_())  # Ctrl+C in the terminal
    wake_py = QTimer()  # Qt's loop blocks Python signal handling; wake it up now and then
    wake_py.timeout.connect(lambda: None)
    wake_py.start(250)

    core.start()
    code = app.exec()
    del engine
    print("Goodbye, sir.")
    return code


def _fix_streams() -> None:
    """pythonw (the shortcuts) has no console: printing would crash. Send it nowhere;
    everything that matters is in logs/jammyvoice.log."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115
        else:
            stream.reconfigure(encoding="utf-8", errors="replace")


def main() -> None:
    _fix_streams()
    if "--server" in sys.argv:  # a headless box (Debian homelab): phones only, see core/headless.py
        prepared = _prepare()
        if isinstance(prepared, str):
            print(f"Can't start: {prepared}")
            sys.exit(2)
        try:
            asyncio.run(_run_core(*prepared, server=True))
        except KeyboardInterrupt:
            pass
        sys.exit(0)
    if "--console" in sys.argv:
        prepared = _prepare()
        if isinstance(prepared, str):
            print(f"Can't start: {prepared}")
            sys.exit(2)
        sys.exit(_main_console(*prepared))
    sys.exit(_main_overlay())


if __name__ == "__main__":
    main()
