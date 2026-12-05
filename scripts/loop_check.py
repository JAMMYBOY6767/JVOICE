"""End-to-end check without a human: feed a WAV through STT -> Nemotron -> Piper -> speakers.

    uv run python scripts/loop_check.py tests/fixtures/weather.wav
"""

import asyncio
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from jammyvoice.__main__ import _console  # noqa: E402
from jammyvoice.config.loader import load_config, load_secrets  # noqa: E402
from jammyvoice.core.events import EventBus  # noqa: E402
from jammyvoice.core.logging import setup_logging  # noqa: E402
from jammyvoice.core.orchestrator import Assistant  # noqa: E402


async def main(paths: list[str]) -> None:
    cfg, secrets = load_config(ROOT / "config.yaml"), load_secrets(ROOT / ".env")
    setup_logging(ROOT / "logs", [secrets.nvidia_api_key.get_secret_value(), secrets.api_token.get_secret_value()])
    bus = EventBus()
    asst = Assistant(cfg, secrets, bus, ROOT)
    console = asyncio.ensure_future(_console(bus))
    await asst.start()
    for p in paths:
        with wave.open(p) as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        print(f"\n>>> {Path(p).name}")
        await asst.handle_utterance(audio, origin="check")
        await asyncio.sleep(0.2)
    console.cancel()
    await asst.aclose()


sys.stdout.reconfigure(encoding="utf-8", errors="replace")
asyncio.run(main(sys.argv[1:] or [str(ROOT / "tests/fixtures/weather.wav")]))
