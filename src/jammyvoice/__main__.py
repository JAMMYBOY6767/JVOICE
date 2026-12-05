"""Start JammyVoice:  uv run jammyvoice   (or double-click start.bat)."""

import asyncio
import logging
import sys
from pathlib import Path

from jammyvoice.config.loader import ConfigError, load_config, load_secrets
from jammyvoice.core.events import EventBus
from jammyvoice.core.logging import setup_logging

ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger("jammyvoice")


async def _console(bus: EventBus) -> None:
    """Phase 2 stand-in for the overlay: print what's happening."""
    q = bus.subscribe()
    while True:
        ev = await q.get()
        if ev.type == "state":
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


async def _amain() -> int:
    import keyboard

    from jammyvoice.core.orchestrator import Assistant

    try:
        cfg = load_config(ROOT / "config.yaml")
        secrets = load_secrets(ROOT / ".env")
    except ConfigError as e:
        print(f"Can't start: {e}")
        return 2
    setup_logging(
        ROOT / "logs", [secrets.nvidia_api_key.get_secret_value(), secrets.api_token.get_secret_value()]
    )
    bus = EventBus()
    asst = Assistant(cfg, secrets, bus, ROOT)
    console = asyncio.ensure_future(_console(bus))
    print("Loading models...", flush=True)
    await asst.start()
    loop = asyncio.get_running_loop()
    ptt = cfg.hotkeys.push_to_talk
    keyboard.on_press_key(ptt, lambda e: loop.call_soon_threadsafe(asst.ptt_down))
    keyboard.on_release_key(ptt, lambda e: loop.call_soon_threadsafe(asst.ptt_up))
    keyboard.add_hotkey(cfg.hotkeys.kill, lambda: loop.call_soon_threadsafe(asst.cancel_turn, "kill_hotkey"))
    print(f"Ready. Hold [{ptt}] and talk. [{cfg.hotkeys.kill}] stops. Ctrl+C quits.", flush=True)
    log.info("started", extra={"fast_model": asst.fast_model, "stt": asst.stt.name})
    try:
        await asst.run_mic()
    finally:
        keyboard.unhook_all()
        console.cancel()
        await asst.aclose()
    return 0


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(asyncio.run(_amain()))
    except KeyboardInterrupt:
        print("Goodbye, sir.")


if __name__ == "__main__":
    main()
