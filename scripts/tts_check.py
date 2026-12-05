"""Speak a line with the configured Piper voice; print synth time per sentence."""

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from jammyvoice.audio.playback import Player  # noqa: E402
from jammyvoice.config.loader import load_config  # noqa: E402
from jammyvoice.tts.piper import PiperTTS  # noqa: E402
from jammyvoice.tts.split import SentenceSplitter, clean_for_speech  # noqa: E402

TEXT = " ".join(sys.argv[1:]) or "Good evening, sir. All systems nominal."
cfg = load_config(ROOT / "config.yaml")
t = time.perf_counter()
tts = PiperTTS(cfg.tts.voice, ROOT / "models", cfg.tts.speed)
print(f"voice load {1000 * (time.perf_counter() - t):.0f} ms, {tts.rate} Hz")
tts.synthesize("Warm up.")

sp = SentenceSplitter()
sentences = sp.feed(TEXT) + sp.flush()
pcm = []
for s in sentences:
    t = time.perf_counter()
    a = tts.synthesize(clean_for_speech(s))
    print(f"  {1000 * (time.perf_counter() - t):4.0f} ms synth, {len(a) / tts.rate:.1f} s audio  '{s}'")
    pcm.append(a)


async def chunks():
    for a in pcm:
        yield a


if "--silent" not in sys.argv:
    asyncio.run(Player(cfg.audio.output_device).play(chunks(), tts.rate))
