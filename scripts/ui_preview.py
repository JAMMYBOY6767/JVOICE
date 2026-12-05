"""Render the overlay in each state to PNGs, for design review. No assistant, no audio.

    uv run python scripts/ui_preview.py [out_dir] [--reduced]
"""

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter
from PySide6.QtQuick import QQuickWindow
from shiboken6 import Shiboken

from jammyvoice.core.events import Event
from jammyvoice.ui.bridge import Bridge
from jammyvoice.ui.overlay import create_overlay

SCENES = [
    ("starting", [("state", {"state": "starting"})], 0.0, 0.0),
    ("idle-open", [("state", {"state": "idle"}),
                   ("action", {"tool": "open_app", "result": "ok", "detail": "Opening browser, sir."}),
                   ("action", {"tool": "volume_set", "result": "ok", "detail": "Volume at 30, sir."})], 0.0, 0.0),
    ("listening", [("state", {"state": "listening"})], 0.035, 0.0),
    ("thinking", [("transcript", {"text": "what's the capital of Australia"}), ("state", {"state": "thinking"})], 0.0, 0.0),
    ("speaking", [("say", {"text": "Canberra, sir. It was chosen as a compromise between Sydney and Melbourne."}),
                  ("state", {"state": "speaking"})], 0.0, 0.09),
    ("followup", [("state", {"state": "followup"})], 0.01, 0.0),
    ("tool-fail", [("state", {"state": "listening"}), ("transcript", {"text": "open spotify"}),
                   ("action", {"tool": "open_app", "result": "denied", "detail": "Spotify isn't on the app list."}),
                   ("say", {"text": "I can't open Spotify yet, sir. It isn't on my list of apps."}),
                   ("state", {"state": "speaking"})], 0.0, 0.05),
    ("confirming", [("state", {"state": "listening"}), ("transcript", {"text": "restart the computer"}),
                    ("say", {"text": "Restart the computer, sir? Say yes to proceed, or cancel."}),
                    ("confirm", {"readback": "Restart the computer, sir?"}), ("state", {"state": "confirming"})], 0.0, 0.0),
    ("countdown", [("state", {"state": "thinking"}), ("transcript", {"text": "yes"}),
                   ("say", {"text": "Restarting in 10 seconds, sir. Say cancel to stop it."}),
                   ("state", {"state": "countdown"})], 0.004, 0.0),
    ("muted", [("state", {"state": "muted"})], 0.0, 0.0),
    ("mic-lost", [("state", {"state": "idle"}), ("mic_lost", {"error": "x"})], 0.0, 0.0),
    ("collapsed", [("mic_restored", {}), ("state", {"state": "idle"})], 0.0, 0.0),
]


def backdrop(img: QImage) -> QImage:
    """Composite onto a desktop-ish background so translucency reads as it will on screen."""
    out = QImage(img.width() + 80, img.height() + 80, QImage.Format.Format_ARGB32)
    p = QPainter(out)
    g = QLinearGradient(0, 0, out.width(), out.height())
    g.setColorAt(0, QColor("#3d5a80"))
    g.setColorAt(1, QColor("#c9d6df"))
    p.fillRect(out.rect(), g)
    p.drawImage(40, 40, img)
    p.end()
    return out


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0] if args else "logs/ui_preview")
    out.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv)
    bridge = Bridge(reduced_motion="--reduced" in sys.argv,
                    hint='Say "Hey Jarvis" or hold Right Ctrl', stop_key="Ctrl+Alt+Q",
                    type_key="Ctrl+Alt+K")
    engine, win = create_overlay(bridge)
    queue = list(SCENES)

    def next_scene():
        if not queue:
            shoot_typing()
            return
        name, events, mic, outl = queue.pop(0)
        for t, d in events:
            bridge.apply(Event(t, None, d))
        if name == "collapsed":
            win.setProperty("expanded", False)
        bridge._last_level_t = -1
        bridge.feed_levels(mic, outl, now=1e9)
        QTimer.singleShot(1500, lambda: shoot(name))

    def shoot(name):
        img = win.grabWindow()
        backdrop(img).save(str(out / f"{name}.png"))
        from PySide6.QtCore import QObject
        panel = win.findChild(QObject, "panel")
        body = win.findChild(QObject, "body")
        print(name, img.width(), img.height(), "targetH", win.property("targetH"),
              "panel", panel.property("height") if panel else None,
              "body", body.property("implicitHeight") if body else None, flush=True)
        next_scene()

    def shoot_typing():
        from PySide6.QtCore import QObject
        from PySide6.QtGui import QWindow
        box = engine.rootObjects()[0].findChild(QWindow, "typeBox")
        box.show()

        def grab():
            field = box.findChild(QObject, "typeField")
            for name, text in (("typing_empty", ""), ("typing", "what's the weather tomorrow in Manchester")):
                field.setProperty("text", text)
                app.processEvents()
                img = Shiboken.wrapInstance(Shiboken.getCppPointer(box)[0], QQuickWindow).grabWindow()
                backdrop(img).save(str(out / f"{name}.png"))
                print(name, img.width(), img.height(), flush=True)
            app.quit()

        QTimer.singleShot(700, grab)

    QTimer.singleShot(800, next_scene)
    app.exec()
    del engine


if __name__ == "__main__":
    main()
