"""Render the window in each state to PNGs, for design review. No assistant, no audio, no network.

    uv run python scripts/ui_preview.py [out_dir] [--size=1366x700] [--reduced] [--only=idle,speaking]
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from jammyvoice.config.schema import UiConfig
from jammyvoice.core.events import Event
from jammyvoice.hub.advanced import Advanced
from jammyvoice.core.doctor import Finding
from jammyvoice.hub.health import Health
from jammyvoice.hub.look import Look
from jammyvoice.hub.state import HubState
from jammyvoice.hub.vitals import Vitals
from jammyvoice.hub.windows import Windows, prepare

WEATHER = {"type": "weather", "place": "Lincoln", "now": 6, "low": 2, "high": 8, "rain_chance": 40,
           "sky_now": "partly cloudy", "sky": "cloudy", "unit": "celsius"}
SONG = {"type": "now_playing", "title": "Midnight City", "artist": "M83", "playing": True, "progress": 61, "duration": 243}
LONG = "The heart has four chambers. The right side sends blood to the lungs, and the left side sends it to the rest of the body. "


def opt(name: str, default: str) -> str:
    return next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith(f"--{name}=")), default)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0] if args else "logs/ui_preview")
    out.mkdir(parents=True, exist_ok=True)
    only = set(filter(None, opt("only", "").split(",")))
    w, h = map(int, opt("size", "1366x700").split("x"))
    prepare()
    app = QApplication(sys.argv)
    hub = HubState(lambda m: True, reduced_motion="--reduced" in sys.argv, stop_key="Ctrl+Alt+Q",
                   hint="Say \u201CHey Jarvis\u201D, hold Ctrl, or type", type_key="Ctrl+Alt+K")
    look = Look(UiConfig(), lambda values: None, on_motion=hub.set_reduced_motion)
    look.setTheme(opt("theme", "arc"))
    look.setBackdrop(opt("backdrop", "tinted"))
    look.setAccent(opt("accent", look.accent))
    look.setFrame(opt("frame", look.frame))
    adv = Advanced(
        read=lambda: {"spotify_id": "0123456789abcdef", "spotify_connected": True, "ext_installed": False,
                      "ext_connected": False, "redirect_uri": "", "memory_count": 12,
                      "mcp_servers": {"blender": {"command": ["uvx", "blender-mcp"], "tools": {"get_scene": "SAFE"}},
                                      "notes": {"url": "https://example.com/mcp"}}},
        mcp_status=lambda: [{"name": "blender", "status": "connected", "detail": "2 tools",
                             "tools": [{"name": "get_scene"}, {"name": "run_code"}]},
                            {"name": "notes", "status": "failed", "detail": "it didn't answer"}], level=lambda: 0.6)
    health = Health()
    wins = Windows(hub, Vitals(lambda: {"cpu": 23, "memory": 71, "disk": 93, "free_gb": 14, "battery": 86,
                                        "charging": True}), look, adv, health)
    wins._back_to = wins.main.Visibility.Windowed

    def ev(kind, tid=None, **d):
        hub.on_message({"type": "event", "event": kind, "turn_id": tid, "data": d, "ts": None})

    def link():
        hub.on_link(True)
        hub.on_message({"type": "ready", "status": {"state": "idle"}})
        hub.on_message(WEATHER)
        soon = [("timer", "Pizza", 25), ("reminder", "Call the dentist", 300)]
        hub.on_message({"type": "overview", "integrations": [
            {"id": "spotify", "name": "Spotify", "ok": True, "detail": "Account connected, linked to the Spotify app."},
            {"id": "obsidian", "name": "Obsidian", "ok": False, "detail": "No vault yet."}],
            "tasks": [{"kind": k, "text": t, "due": (datetime.now().astimezone() + timedelta(minutes=m)).isoformat()}
                      for k, t, m in soon],
            "running": [{"id": "hands", "name": "Hand mouse", "detail": "On"}], "phones": ["iPhone"],
            "permissions": [{"tool": "weather", "class": "SAFE", "about": "The weather", "lock": None},
                            {"tool": "power", "class": "CONFIRM", "about": "Shut down or restart", "lock": "confirm"}]})
        hub.on_message({"type": "settings", "speed": 1.0, "speak": True, "hearing": "balanced", "inputs": ["Mic"],
                        "outputs": ["Speakers"], "home": "Lincoln", "spotify_control": "web", "startup": True,
                        "server_name": "jserver", "alert_topic": "jarvis-example2example2",
                        "server_setup": "cd ~/jvoice && git fetch -q && git show origin/main:deploy/allow-laptop.sh | bash -s -- ssh-ed25519 AAAA",
                        "server_login": "me",
                        "memories": [{"text": "Their brother is called Sam", "added": "2026-12-20"}, {"text": "Likes chess, and is learning the London System because a friend keeps beating them with it", "added": "2026-12-12"}],
                        "learned_words": [{"heard": "sean", "meant": "Chon"}], "backup_code": "ABCDE-FGHJK-MNPQR-STUVW-XYZ23", "backup_last": "today at 03:04"})

    def talk():
        ev("transcript", "a", text="play midnight city")
        ev("action", "a", tool="spotify_play", result="ok", detail="Playing Midnight City by M83")
        ev("say", "a", text="Playing Midnight City by M83, sir.")
        ev("turn_done", "a", status="ok", latency_ms={"total": 2140})

    def level(mic=0.0, voice=0.0):
        hub._decay.stop()
        hub._mic, hub._out = mic, voice
        hub.levelsChanged.emit()

    def page(i):
        wins.main.setProperty("page", i)

    def find(item, name):
        for c in item.childItems():
            hit = c if c.metaObject().className().startswith(name) else find(c, name)
            if hit is not None:
                return hit
        return None

    def tab(name):
        find(wins.main.contentItem(), "SettingsPage").setProperty("tab", name)

    def scroll(y, opened=""):
        t = find(wins.main.contentItem(), "AdvancedTab")
        t.setProperty("opened", opened)
        app.processEvents()
        t.setProperty("contentY", max(0, min(y, t.property("contentHeight") - t.height())))

    def general_end():
        f = find(wins.main.contentItem(), "SettingsPage")
        page(next(i for i in range(5) if (page(i), f.isVisible())[1]))
        f = find(f, "QQuickFlickable")
        f.setProperty("contentY", f.property("contentHeight") - f.height())

    scenes = [
        ("starting", lambda: None),
        ("offline", lambda: hub.on_link(False)),
        ("idle", link),
        ("listening", lambda: (talk(), ev("state", state="listening"), level(0.05))),
        ("thinking", lambda: (level(), ev("transcript", "b", text="tell me about the heart"), ev("state", state="thinking"))),
        ("speaking", lambda: (ev("say", "b", text=LONG), ev("state", state="speaking"), level(0, 0.09))),
        ("longchat", lambda: ([(ev("transcript", f"l{i}", text="and then?"), ev("say", f"l{i}", text=LONG)) for i in range(6)],
                              level(), ev("state", state="idle"), hub.on_message(SONG))),
        ("confirming", lambda: (ev("state", state="confirming"), ev("confirm", "c", readback="Restart the computer, sir?"))),
        ("muted", lambda: (ev("confirm_done"), ev("state", state="muted"))),
        ("miclost", lambda: (ev("state", state="idle"), ev("mic_lost"))),
        ("notown", lambda: (ev("mic_restored"), hub.on_message({"type": "weather", "no_town": True}))),
        *[(f"page{i}", (lambda i=i: page(i))) for i in range(5)],
        ("general_end", general_end),
        ("appearance", lambda: tab("appearance")),
        ("advanced", lambda: tab("advanced")),
        ("advanced_tools", lambda: scroll(330, opened="blender")),
        ("advanced_end", lambda: scroll(99999)),
        ("memories", lambda: tab("memories")),
        ("health", lambda: (tab("health"), health._show([
            Finding("Settings", True, "config.yaml"), Finding("Settings", True, ".env"),
            Finding("Thinking", False, "NVIDIA is down", "Nothing is wrong on your PC, and your internet works. Try again in a "
                    "while. Simple commands still work until it's back."),
            Finding("Voice and hearing", True, "Voice: kokoro"), Finding("Voice and hearing", True, "Microphone: Windows default")]))),
        ("brain_down", lambda: (wins.main.setProperty("page", -1), hub._set(_state="idle", _brain_down=True))),
        ("compact_music", lambda: (page(-1), wins.showCompact())),
        ("compact_speaking", lambda: (ev("say", "d", text=LONG), ev("state", state="speaking"), level(0, 0.09))),
        ("compact_confirm", lambda: (level(), ev("state", state="confirming"), ev("confirm", "c", readback="Restart the computer, sir?"))),
        ("compact_song", lambda: (ev("state", state="listening"), ev("state", state="idle"))),
        ("typing", lambda: (ev("state", state="idle"), wins.type_box.show())),
        ("fatal", lambda: (wins.type_box.hide(), wins.showMain(),
                           hub.on_core_event(Event("fatal", None, {"message": "RuntimeError: x. See the logs folder."})))),
    ]

    def step():
        if not scenes:
            for p in dict.fromkeys(wins.qml_problems):
                print("QML:", p)
            print("problems:", len(wins.qml_problems))
            app.quit()
            return
        name, do = scenes.pop(0)
        do()
        win = wins.type_box if name == "typing" else wins.compact if name.startswith("compact") else wins.main

        def shoot():
            if not only or name in only:
                win.grabWindow().save(str(out / f"{name}.png"))
            step()

        QTimer.singleShot(700, shoot)

    wins.main.resize(w, h)
    wins.showMain()
    wins.main.resize(w, h)
    QTimer.singleShot(600, step)
    app.exec()
    wins.dispose()


if __name__ == "__main__":
    main()
