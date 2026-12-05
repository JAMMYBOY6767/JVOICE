"""Real pipeline, fake mic + speaker: WAV frames fed in real time.

Real: openWakeWord, Silero VAD, Moonshine/Whisper, Nemotron, Piper, state machine.
Fake: the mic (plays WAV files) and the speaker (sleeps for the audio's length).

  uv run python scripts/wake_loop_check.py
Checks:
  1. "Hey, did you see the game..." while idle -> no wake, stays idle
  2. "Hey Jarvis, what time is it?" -> wake, transcript without "jarvis", reply
  3. while it speaks, the mic hears its own reply -> no kill, and the follow-up
     window drops the echo instead of answering itself
  4. "Hey Jarvis tell me a long story about a fox" with no pause -> whole question kept
"""

import asyncio
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jammyvoice.config.loader import load_config, load_secrets  # noqa: E402
from jammyvoice.core.events import EventBus  # noqa: E402
from jammyvoice.core.logging import setup_logging  # noqa: E402
from jammyvoice.core.orchestrator import Assistant  # noqa: E402
from jammyvoice.core.states import AssistantState as S  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
rng = np.random.default_rng(1)


def wav(name: str) -> np.ndarray:
    with wave.open(str(FIX / name)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), np.int16)


def room(seconds: float) -> np.ndarray:
    return rng.normal(0, 20, int(seconds * 16000)).astype(np.int16)


class WavMic:
    """Plays a queue of audio as 512-sample frames at real-time pace; room noise otherwise."""

    def __init__(self):
        self.q: list[np.ndarray] = []

    def say(self, audio: np.ndarray) -> None:
        self.q.append(audio)

    async def frames(self):
        # paced by an absolute clock like a sound card, so the mic never drifts behind
        loop = asyncio.get_running_loop()
        buf, n, t0 = np.zeros(0, np.int16), 0, loop.time()
        while True:
            if buf.size < 512:
                buf = np.concatenate([buf, self.q.pop(0) if self.q else room(0.032)])
            frame, buf = buf[:512], buf[512:]
            yield frame
            n += 1
            await asyncio.sleep(max(0.0, t0 + n * 0.032 - loop.time()))

    def close(self):
        pass


class SleepPlayer:
    def __init__(self, mic: WavMic, echo: bool):
        self.mic, self.echo, self.stops = mic, echo, 0
        self._stop = asyncio.Event()

    def stop(self):
        self.stops += 1
        self._stop.set()

    async def play(self, chunks, rate, on_first_audio=None):
        self._stop = asyncio.Event()
        first = True
        async for pcm in chunks:
            if first and on_first_audio:
                on_first_audio()
                first = False
            if self.echo and pcm.size > rate:  # replies (not the short ack) leak into the mic
                # resample to the mic's 16 kHz so the echo lasts exactly as long as playback
                n = int(pcm.size * 16000 / rate)
                echo = np.interp(np.linspace(0, pcm.size - 1, n), np.arange(pcm.size), pcm.astype(np.float32))
                self.mic.say((echo * 0.5).astype(np.int16))
            try:
                await asyncio.wait_for(self._stop.wait(), pcm.size / rate)
                return False
            except TimeoutError:
                pass
        return True


async def wait_state(a, states, timeout):
    end = asyncio.get_running_loop().time() + timeout
    while a.state not in states:
        if asyncio.get_running_loop().time() > end:
            return False
        await asyncio.sleep(0.02)
    return True


async def main() -> int:
    cfg = load_config(ROOT / "config.yaml")
    secrets = load_secrets(ROOT / ".env")
    setup_logging(ROOT / "logs", [secrets.nvidia_api_key.get_secret_value(), secrets.api_token.get_secret_value()])
    bus = EventBus()
    mic = WavMic()
    player = SleepPlayer(mic, echo=True)
    a = Assistant(cfg, secrets, bus, ROOT, mic=mic, player=player)
    q = bus.subscribe()
    await a.start()
    runner = asyncio.ensure_future(a.run_mic())
    seen: list[str] = []

    async def watch():
        while True:
            ev = await q.get()
            if ev.type in ("state", "transcript", "say", "turn_done", "wake"):
                line = f"{ev.type}: {ev.data}"
                seen.append(line)
                print("   ", line, flush=True)

    watcher = asyncio.ensure_future(watch())
    ok = True

    print("1. not a wake word, while idle")
    mic.say(room(0.5))
    mic.say(wav("not_wake.wav"))
    await asyncio.sleep(len(wav("not_wake.wav")) / 16000 + 1.0)
    r = a.state is S.IDLE and not any(s.startswith("wake") for s in seen)
    print("   ->", "PASS" if r else "FAIL", flush=True)
    ok &= r

    print("2. 'Hey Jarvis, what time is it?' (one breath), reply echoes into the mic")
    mic.say(wav("hey_jarvis_question.wav"))
    r = await wait_state(a, {S.SPEAKING}, 15)
    print("   -> reached SPEAKING:", r, flush=True)
    ok &= r
    print("3. own reply in the mic: no kill; follow-up drops the echo")
    r = await wait_state(a, {S.IDLE}, 30)
    transcripts = [s for s in seen if s.startswith("transcript")]
    dones = [s for s in seen if s.startswith("turn_done")]
    print("   transcripts:", transcripts, flush=True)
    print("   turn results:", dones, flush=True)
    first_ok = transcripts and "jarvis" not in transcripts[0].lower() and "time" in transcripts[0].lower()
    no_kill = "'kill'" not in " ".join(dones)
    answered_once = sum("'ok'" in d for d in dones) == 1
    print(f"   -> back to IDLE {r}, wake stripped {bool(first_ok)}, no self-kill {no_kill}, "
          f"answered once {answered_once}", flush=True)
    ok &= bool(r and first_ok and no_kill and answered_once)

    print("4. 'Hey Jarvis tell me a long story about a fox' with NO pause (live-run bug)")
    seen.clear()
    mic.say(room(0.5))
    mic.say(wav("hey_jarvis_nopause.wav"))
    r = await wait_state(a, {S.SPEAKING}, 15)
    await asyncio.sleep(0.1)
    t = [s for s in seen if s.startswith("transcript")]
    good = bool(t) and "story" in t[-1].lower() and "fox" in t[-1].lower()
    print(f"   -> transcript {t[-1:]}: {'PASS' if r and good else 'FAIL'}", flush=True)
    ok &= bool(r and good)
    a.kill("check_done")

    runner.cancel()
    watcher.cancel()
    await a.aclose()
    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
