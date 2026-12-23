"""Start JammyVoice:  uv run jammyvoice   (or double-click start.bat).

One app: the command centre, the compact orb and the tray icon run on the main (Qt) thread, and the
assistant runs its own asyncio loop on a background thread. The window follows it over the local API
(hub/client.py), as a phone does; Bridge carries the few things that can't wait for that, and UI
actions that aren't in the API cross back with loop.call_soon_threadsafe.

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
                    on_settings=None, server: bool = False) -> None:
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
                           open_settings=on_settings, desktop=asst)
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
            on_ready(asst, api is not None)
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


# ---------- the app ----------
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

    def _ready(self, asst, api_up: bool) -> None:
        self.asst = asst
        self.bridge.ready.emit(api_up)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self._task = self.loop.create_task(_run_core(
                self.cfg, self.secrets, on_ready=self._ready, on_event=self.bridge.post,
                on_toggle=self.bridge.toggleRequested.emit, on_type=self.bridge.typeRequested.emit,
                on_settings=self.bridge.settingsRequested.emit))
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


_mutex = None  # held for the life of the process


def _first_copy() -> bool:
    """Whether this is the only Jarvis. A named mutex, because two starts at the same moment can both find
    nobody listening and both open a pipe."""
    global _mutex
    if sys.platform != "win32":
        return True
    import ctypes
    import getpass

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    _mutex = k.CreateMutexW(None, False, f"Local\\jammyvoice-{getpass.getuser()}")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def _single_instance(on_again):
    """Returns a server if we are the only copy; None if another copy is running
    (that copy is asked to show itself)."""
    import getpass
    import time

    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    key = f"jammyvoice-{getpass.getuser()}"
    first = _first_copy()
    for _ in range(1 if first else 10):  # the other copy may still be opening its pipe
        sock = QLocalSocket()
        sock.connectToServer(key)
        if sock.waitForConnected(500):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            return None
        if not first:
            time.sleep(0.3)
    if not first:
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


def _main_app() -> int:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from jammyvoice.audio.capture import list_devices
    from jammyvoice.config.edit import set_audio, set_values
    from jammyvoice.core.states import Trigger
    from jammyvoice.hub.client import HubClient
    from jammyvoice.hub.state import HubState
    from jammyvoice.hub.vitals import Vitals
    from jammyvoice.hub.windows import Windows, prepare
    from jammyvoice.stt.factory import hearing_of
    from jammyvoice.tools import gesture
    from jammyvoice.tools.spicetify import is_installed as spicetify_installed
    from jammyvoice.ui import focus, shortcuts
    from jammyvoice.ui.bridge import Bridge, meter
    from jammyvoice.ui.handcursor import HandCursor
    from jammyvoice.ui.icon import dial_icon
    from jammyvoice.ui.motion import reduced_motion_enabled
    from jammyvoice.ui.settings import SettingsWindow
    from jammyvoice.ui.tray import Tray

    shortcuts.set_process_app_id()
    prepare()
    app = QApplication(sys.argv)
    app.setApplicationName("Jarvis")
    app.setWindowIcon(dial_icon())
    app.setQuitOnLastWindowClosed(False)
    wins: Windows | None = None

    server = _single_instance(lambda: wins is not None and wins.showMain())
    if server is None:
        return 0  # already running: it has been asked to show itself

    prepared = _prepare()
    if isinstance(prepared, str):
        QMessageBox.critical(None, "Jarvis can't start",
                             f"{prepared}\n\nFix it in config.yaml or .env in:\n{ROOT}")
        return 2
    cfg, secrets = prepared
    hk = cfg.hotkeys
    bridge = Bridge()
    core = _Core(cfg, secrets, bridge)
    queued = Qt.ConnectionType.QueuedConnection  # these come from other threads

    client = HubClient(f"ws://127.0.0.1:{cfg.api.port}/events", secrets.api_token.get_secret_value())
    hub = HubState(client.send, reduced_motion=reduced_motion_enabled(cfg.ui.reduced_motion),
                   hint=f"Say \u201CHey Jarvis\u201D, hold {_key_label(hk.push_to_talk)}, or type",
                   stop_key=_key_label(hk.kill), type_key=_key_label(hk.type_request))
    client.message.connect(hub.on_message, queued)
    client.linkChanged.connect(hub.on_link, queued)
    client.problem.connect(hub.on_problem, queued)
    bridge.event.connect(hub.on_core_event, queued)

    def core_ready(api_up: bool) -> None:
        if api_up:
            client.start()
        else:  # it still listens and talks, but the window has nothing to follow
            hub.on_problem(f"Another program is using port {cfg.api.port}, so this window can't follow Jarvis. "
                           "Close that program and start Jarvis again.")

    bridge.ready.connect(core_ready, queued)

    def mute(on: bool) -> None:
        if core.asst is not None:
            core.call(core.asst.dispatch, Trigger.MUTE if on else Trigger.UNMUTE, "tray")

    wins = Windows(hub, Vitals(), on_mute=mute, focus=focus)
    bridge.typeRequested.connect(wins.openTyping, queued)
    bridge.toggleRequested.connect(wins.toggle, queued)

    hand_cursor = HandCursor()  # the dot that follows your hand while hand control is on
    gesture.set_cursor_sink(hand_cursor.moved.emit)

    def quit_() -> None:
        tray.hide()
        wins.close()
        client.stop()
        core.stop()
        server.close()
        app.quit()

    def startup(on: bool) -> None:
        try:
            shortcuts.set_startup(on)
        except Exception as e:  # noqa: BLE001
            log.exception("start with windows failed")
            tray.startup_action.setChecked(shortcuts.startup_enabled())
            tray.icon.showMessage("Jarvis", f"Couldn't change start with Windows: {e}")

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
        finally:
            hub.refreshWeather()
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
            level=lambda: meter(core.asst.mic.level()) if core.asst is not None else 0.0,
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
        on_open=wins.showMain,
        on_compact=wins.showCompact,
        on_hide=wins.hideAll,
        on_stop=hub.stop,
        on_mute=mute,
        on_settings=open_settings,
        on_edit_config=edit_config,
        on_logs=lambda: os.startfile(ROOT / "logs"),  # noqa: S606
        on_quit=quit_,
        on_startup=startup,
        startup_on=shortcuts.startup_enabled(),
    )
    bridge.settingsRequested.connect(open_settings, queued)
    hub.changed.connect(lambda: tray.set_state(hub.state, hub.micLost, hub.tutorial))
    tray.show()
    if "--startup" in sys.argv:  # started with Windows: out of the way, in the corner
        wins.showCompact()
    else:
        wins.showMain()

    def tidy_shortcuts() -> None:
        try:
            shortcuts.tidy()
        except Exception:  # noqa: BLE001 -- cosmetic: the app works without them
            log.warning("couldn't tidy the shortcuts", exc_info=True)

    QTimer.singleShot(1500, tidy_shortcuts)

    signal.signal(signal.SIGINT, lambda *_: quit_())  # Ctrl+C in the terminal
    wake_py = QTimer()  # Qt's loop blocks Python signal handling; wake it up now and then
    wake_py.timeout.connect(lambda: None)
    wake_py.start(250)

    core.start()
    code = app.exec()
    wins.dispose()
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
    sys.exit(_main_app())


if __name__ == "__main__":
    main()
