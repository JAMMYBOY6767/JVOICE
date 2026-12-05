"""The assistant: mic -> STT -> brain -> TTS, one turn at a time, cancellable.

Phase 2 shape: push-to-talk only, tier-1 model, no tools. Later phases add wake
word, router, agent and safety gate here.
"""

import asyncio
import logging
import random
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import numpy as np

from jammyvoice.audio.capture import MicStream
from jammyvoice.audio.gate import MicGate
from jammyvoice.audio.playback import Player
from jammyvoice.brain.client import BrainError, LLMClient, TextDelta
from jammyvoice.brain.memory import SessionMemory
from jammyvoice.brain.prompts import request_options, system_prompt
from jammyvoice.brain.spoken import SpokenReply
from jammyvoice.config.loader import Secrets
from jammyvoice.config.schema import AppConfig
from jammyvoice.core.events import Event, EventBus
from jammyvoice.core.latency import FIRST_AUDIO, FIRST_TOKEN, ROUTED, SPEECH_END, STT_DONE, TurnTimer
from jammyvoice.stt.factory import make_guarded_stt
from jammyvoice.tts.piper import PiperTTS
from jammyvoice.tts.split import clean_for_speech

log = logging.getLogger(__name__)

ERROR_LINES = {
    "network": "I can't reach my brain, {a}. Check the internet connection.",
    "timeout": "My brain is taking too long to answer, {a}.",
    "rate_limit": "I'm being rate-limited, {a}. Give me a moment.",
    "auth": "My API key was refused, {a}. Please check the key in the dot env file.",
    "server": "The language service is having trouble, {a}.",
    "bad_request": "The language service rejected that request, {a}.",
}


class Assistant:
    def __init__(self, cfg: AppConfig, secrets: Secrets, bus: EventBus, root: Path):
        self.cfg, self.secrets, self.bus, self.root = cfg, secrets, bus, root
        self.stt = make_guarded_stt(cfg.stt)
        self.tts: PiperTTS | None = None
        self.player = Player(cfg.audio.output_device)
        self.mic = MicStream(cfg.audio.input_device, bus, rate=cfg.audio.sample_rate)
        self.client = LLMClient(secrets)
        self.memory = SessionMemory(cfg.brain.memory_tokens)
        fast = cfg.brain.models.fast
        self.fast_model = fast.id or secrets.nvidia_fast_model or secrets.nvidia_model
        opts = request_options(fast, reasoning=False)
        self._extra_body = opts.get("extra_body")
        self.memory.set_system(
            {"role": "system", "content": system_prompt(cfg.brain, 1, False, opts.get("system_prefix", ""), has_tools=False)}
        )
        self._ack: list[np.ndarray] = []
        self._recording = False
        self._gate = MicGate()  # mutes the mic while our ack plays
        self._frames: list[np.ndarray] = []
        self._turn: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._state = ""

    # ---------- lifecycle ----------
    def emit(self, type_: str, turn_id: str | None = None, **data) -> None:
        self.bus.publish(Event(type_, turn_id, data))

    def _set_state(self, state: str, tid: str | None = None) -> None:
        if state != self._state:
            self._state = state
            self.emit("state", tid, state=state)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.bus.bind(self._loop)
        self._set_state("starting")
        t = time.perf_counter()
        await asyncio.gather(
            self._loop.run_in_executor(None, self.stt.warmup),
            self._loop.run_in_executor(None, self._load_tts),
        )
        log.info("models ready", extra={"ms": round(1000 * (time.perf_counter() - t)), "stt": self.stt.name})
        self._set_state("idle")

    def _load_tts(self) -> None:
        self.tts = PiperTTS(self.cfg.tts.voice, self.root / "models", self.cfg.tts.speed)
        self._ack = [self.tts.synthesize(p) for p in self.cfg.brain.ack_phrases]  # pre-rendered once

    async def run_mic(self) -> None:
        async for frame in self.mic.frames():
            if self._recording and self._gate.is_open():
                self._frames.append(frame)

    # ---------- push-to-talk (called on the loop thread) ----------
    def ptt_down(self) -> None:
        if self._recording:
            return  # key auto-repeat
        self.cancel_turn("ptt")  # talking over it = barge-in
        self._frames, self._recording = [], True
        self._set_state("listening")
        if self._ack:
            self._gate.close()  # now, not when the task starts: no frame slips in
            asyncio.ensure_future(self._play_ack(random.choice(self._ack)))

    def ptt_up(self) -> None:
        if not self._recording:
            return
        self._recording = False
        audio = np.concatenate(self._frames) if self._frames else np.zeros(0, np.int16)
        self._frames = []
        self._turn = asyncio.ensure_future(self.handle_utterance(audio, origin="voice"))

    def cancel_turn(self, source: str = "unknown") -> None:
        active = bool(self._turn and not self._turn.done())
        log.info("cancel", extra={"source": source, "active_turn": active, "state": self._state})
        self.player.stop()
        if active:
            self._turn.cancel()
        self._set_state("idle")

    # ---------- a turn ----------
    async def handle_utterance(self, audio: np.ndarray, origin: str) -> None:
        tid = uuid.uuid4().hex[:8]
        timer = TurnTimer(tid)
        timer.mark(SPEECH_END)
        self._set_state("thinking", tid)
        text = await self._loop.run_in_executor(None, self.stt.transcribe, audio)
        timer.mark(STT_DONE)
        self.emit("transcript", tid, text=text)
        await self._respond(tid, timer, text, origin, audio_s=round(audio.size / 16000, 2))

    async def handle_text(self, text: str, origin: str) -> None:
        tid = uuid.uuid4().hex[:8]
        timer = TurnTimer(tid)
        timer.mark(SPEECH_END)
        timer.mark(STT_DONE)
        await self._respond(tid, timer, text, origin)

    async def _respond(self, tid: str, timer: TurnTimer, text: str, origin: str, **extra) -> None:
        a = self.cfg.brain.address
        reply = SpokenReply(self.cfg.brain.max_spoken_sentences, a)
        status = "ok"
        try:
            if len(text.strip(" .,!?").split()) == 0 or text.strip().lower() in {"uh", "um", "hmm", "mm"}:
                status = "empty"
                await self._speak_lines(tid, timer, [f"I didn't catch that, {a}."])
                return
            timer.mark(ROUTED)
            self.memory.add({"role": "user", "content": text})
            sentences: asyncio.Queue[str | None] = asyncio.Queue()
            speaker = asyncio.ensure_future(self._speak_queue(tid, timer, sentences))
            try:
                async for d in self.client.stream_chat(
                    self.fast_model, self.memory.window(), extra_body=self._extra_body
                ):
                    if isinstance(d, TextDelta):
                        timer.mark(FIRST_TOKEN)
                        for s in reply.feed(d.text):
                            sentences.put_nowait(s)
                for s in reply.flush():
                    sentences.put_nowait(s)
            except BrainError as e:
                status = f"error:{e.kind}"
                log.warning("brain error", extra={"turn_id": tid, "kind": e.kind})
                if not reply.full_text:
                    sentences.put_nowait(ERROR_LINES[e.kind].format(a=a))
            finally:
                sentences.put_nowait(None)
            await speaker
            if reply.full_text:
                self.memory.add({"role": "assistant", "content": reply.full_text})
            if reply.screen_text:
                self.emit("show", tid, text=reply.screen_text)
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            log.info(
                "turn",
                extra={
                    "turn_id": tid, "origin": origin, "transcript": text, "model": self.fast_model,
                    "reply": reply.full_text, "status": status, "latency_ms": timer.durations(),
                    "stt": self.stt.last_engine, **extra,
                },
            )
            self.emit("turn_done", tid, status=status, latency_ms=timer.durations())
            self._set_state("idle", tid)

    # ---------- speech ----------
    async def _speak_lines(self, tid: str, timer: TurnTimer, lines: list[str]) -> None:
        q: asyncio.Queue[str | None] = asyncio.Queue()
        for line in lines:
            q.put_nowait(line)
        q.put_nowait(None)
        await self._speak_queue(tid, timer, q)

    async def _speak_queue(self, tid: str, timer: TurnTimer, sentences: asyncio.Queue) -> None:
        """Synthesis runs ahead of playback: sentence 2 is rendered while 1 plays."""
        pcm_q: asyncio.Queue[np.ndarray | None] = asyncio.Queue()

        async def synth() -> None:
            try:
                while (s := await sentences.get()) is not None:
                    s = clean_for_speech(s)
                    if s:
                        self.emit("say", tid, text=s)
                        pcm_q.put_nowait(await self._loop.run_in_executor(None, self.tts.synthesize, s))
            finally:
                pcm_q.put_nowait(None)

        async def chunks() -> AsyncIterator[np.ndarray]:
            while (p := await pcm_q.get()) is not None:
                yield p

        def first_audio() -> None:
            timer.mark(FIRST_AUDIO)
            self._set_state("speaking", tid)

        producer = asyncio.ensure_future(synth())
        try:
            await self.player.play(chunks(), self.tts.rate, on_first_audio=first_audio)
        finally:
            producer.cancel()

    async def _play_ack(self, pcm: np.ndarray) -> None:
        """Play "Sir?" with the mic gated, so it never lands in the transcript."""

        async def one():
            yield pcm

        try:
            await self.player.play(one(), self.tts.rate)
        finally:
            self._gate.reopen()

    async def aclose(self) -> None:
        self.cancel_turn("shutdown")
        self.mic.close()
        await self.client.aclose()
