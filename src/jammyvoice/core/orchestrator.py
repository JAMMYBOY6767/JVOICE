"""The assistant: mic -> wake/VAD -> STT -> brain -> TTS, driven by the state machine.

Threading rule: every state change happens on the event-loop thread via dispatch().
Wake + VAD inference runs on one dedicated worker thread (frames in order); STT and
TTS run on the default executor. Workers never touch state.

Turn ownership: each turn has an id. Only the *current* turn may send triggers
(REPLY_START / REPLY_DONE / NO_SPEECH); a cancelled turn's cleanup sends nothing, so
it can never clobber a barge-in that already moved us on.
"""

import asyncio
import json
import logging
import os
import random
import re
import time
import uuid
from dataclasses import replace
from collections import OrderedDict, deque
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from jammyvoice.audio.capture import MicStream
from jammyvoice.audio.endpointer import Endpointer
from jammyvoice.audio.gate import MicGate
from jammyvoice.audio.playback import Player
from jammyvoice.brain.manner import SLIDERS, Sirs, unlabel
from jammyvoice.brain.agent import Agent, ModelSlot, log_action
from jammyvoice.brain.client import LLMClient
from jammyvoice.brain.fastpath import FastIntent, KillIntent, classify_confirm, normalise
from jammyvoice.brain.memory import SessionMemory
from jammyvoice.brain.router import Route, route
from jammyvoice.config.loader import Secrets
from jammyvoice.config.edit import set_mcp, set_values
from jammyvoice.config.schema import AppConfig
from jammyvoice.core.lines import Voice
from jammyvoice.core.events import Event, EventBus
from jammyvoice.core.latency import FIRST_AUDIO, FIRST_TOKEN, ROUTED, SPEECH_END, STT_DONE, TurnTimer
from jammyvoice.core.greeting import welcome
from jammyvoice.core.tutor import Tutor
from jammyvoice.arcade.games import is_game_control
from jammyvoice.core.lexicon import Refused as LexRefused
from jammyvoice.core.lexicon import closest_span, is_music
from jammyvoice.core.lexicon import parse as parse_teaching
from jammyvoice.core.phrases import called_by_name, name_position, is_echo, is_kill, strip_wake, words
from jammyvoice.safety.gate import Deny, NeedConfirm, TurnContext, check
from jammyvoice.safety.policy import Policy, lock_of
from jammyvoice.safety.untrusted import wrap_untrusted
from jammyvoice.core.sites import site_url
from jammyvoice.core.states import AssistantState as S
from jammyvoice.core.states import Effect as E
from jammyvoice.core.states import Trigger as T
from jammyvoice.core.states import transition
from jammyvoice.stt.factory import make_guarded_stt
from jammyvoice.tools.commands import CommandAllowlist
from jammyvoice.tools.apps import AppIndex
from jammyvoice.tools.defs import PlatformThread, register_all
from jammyvoice.tools.power import COUNTDOWN_S, PowerControl
from jammyvoice.tools.scheduler import Scheduler
from jammyvoice.tools import args as A
from jammyvoice.tools.registry import Registry, Tool, ToolArgError, ToolResult
from jammyvoice.tts.eleven import make_tts
from jammyvoice.tts.split import clean_for_speech, split_for_speech
from jammyvoice.vad.silero import SileroVAD
from jammyvoice.wake.oww import OwwWake

log = logging.getLogger(__name__)
# the user's words might hold something about them worth keeping ("my dog Biscuit...", "I play...")
FACT_CUE = re.compile(r"\b(?:my|i'm|i am|i've|i have|i play|i like|i love|i hate|i prefer|call me|we have|our)\b",
                      re.I)
NOTICE_PROMPT = (
    "Decide whether the user's message states a lasting fact about them worth remembering in future "
    "conversations: their name, people's or pets' names, birthdays, favourite games, music, teams or "
    "foods, what they own or play, where things are, their school or job. Not requests, questions, moods, "
    "today's plans, or anything about health, money or passwords. Reply with only JSON: "
    '{"fact": "a short note in the third person"} or {"fact": null}. '
    'Example: "my dog Biscuit barks at the postman" -> {"fact": "Their dog is called Biscuit"}.'
)
# names often said to an assistant that small speech models get wrong ("clawed", "fortnight")
COMMON_NAMES = ("Spotify", "Minecraft", "Fortnite", "Roblox", "Steam", "Discord", "YouTube", "Claude", "OBS",
                "Windows", "Google", "Wikipedia")

FRAME_MS = 32  # 512 samples at 16 kHz
ACK_WAIT_S = 0.6  # quiet this long after "hey jarvis" -> say "Sir?"; a comma pause is ~0.4 s
VOICED_KEEP, VOICED_CHARS = 64, 120  # short lines kept voiced in memory (about 8 MB at most)
# everyday jobs he may add a dry remark to when the humour or sarcasm slider is up; never anything serious
QUIP_AFTER = frozenset({"volume_set", "volume_step", "mute", "media", "open_app", "focus_app", "close_app", "open_folder",
                        "spotify_play", "timer_set", "screenshot", "time_now"})
HOLD_S = 0.8  # an action slower than this says "One moment, sir." first (the line is made at start)
THINKING = ("Let me think about that, {a}.", "One moment while I think it through, {a}.", "Allow me a moment to consider that, {a}.")
ACK_TAIL_S = 0.15  # mic stays shut this long after our ack ends
REPLY_TAIL_S = 0.30  # ...and this long after a reply ends (room echo, output buffer)
# said during tutorial mode: "look again and tell me what's next" (otherwise "next" skips a song)
TUTOR_NEXT = {"next", "what now", "what next", "whats next", "what's next", "what do i do now", "what do i do next",
              "now what", "done", "ok done", "okay done", "i've done that", "i did that", "done that", "ok", "okay",
              "next step", "what's the next step", "whats the next step", "and now", "then what"}
PTT_TAP_S = 0.2  # held for less: a tap, not speech (a longer press that heard nothing is dropped after STT)
WAKE_TAIL_MAX_FRAMES = 10  # the "...vis" after a wake hit lasts ~0.1 s; past 0.3 s it's you talking
PREROLL_FRAMES = 6  # ~200 ms kept before the kill listener's speech start
_LISTENING_STATES = (S.LISTENING, S.FOLLOWUP, S.CONFIRMING, S.COUNTDOWN)
CONFIRM_WAIT_S = 8.0  # spec: listen for yes/no this long, then cancel
SCHEDULER_TICK_S = 1.0
_POWER_WORD = {"shutdown": "Shutdown", "restart": "Restart", "sleep": "Sleep"}


class _AppNames:
    """What 'open X' may name for the instant (no-AI) path: a config alias or a Start menu app."""

    def __init__(self, aliases: set[str], index: AppIndex):
        self._aliases, self._index = aliases, index

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and (name in self._aliases or name in self._index)


KILL_MAX_S = 2.5  # longest sound the kill listener transcribes while I'm talking


_ON_PHONE = re.compile(
    r"\s+(?:on|in|from|with|using|through)\s+(?:my\s+|the\s+)?(?:i\s?phone|phone|ios|mobile|jammy(?: mobile)?|"
    r"amazon\s?music|amazon|youtube\s?music|youtube|spotify|music app)(?=\s|$).*$", re.I)


def _phone_query(q: str) -> str:
    """'cliffs of dover on my iOS' -> 'cliffs of dover': where to play it isn't part of the song."""
    out = _ON_PHONE.sub("", q.strip()).strip(" .,!?")
    return out or q.strip()


def mcp_problem(e) -> str:
    """A pydantic error about Settings > Connections, said plainly ("files: command must start ...")."""
    from jammyvoice.config.loader import _first_error

    err = _first_error(e)
    where = err.key.removeprefix("servers.").split(".")[0]
    reason = err.reason.removeprefix("Value error, ")
    return f"{where}: {reason}" if where and where != "servers" else reason


class Assistant:
    def __init__(
        self,
        cfg: AppConfig,
        secrets: Secrets,
        bus: EventBus,
        root: Path,
        *,
        stt=None,
        tts=None,
        player=None,
        mic=None,
        wake=None,
        vad=None,
        client=None,
        platform=None,
        power=None,
        scheduler=None,
        web_fetch=None,
        vision=None,
        spotify=None,
        spotify_link=None,
        long_memory=None,
        shortcuts=None,
        lexicon=None,
        server: bool = False,
    ):
        self.cfg, self.secrets, self.bus, self.root = cfg, secrets, bus, root
        # server mode (core/headless.py): no desktop, no mic or speakers; phones only
        self.server = server
        self.stt = stt or make_guarded_stt(cfg.stt)
        self.stt_cfg = cfg.stt  # what Settings > Hearing shows
        self.tts = tts
        self.player = player or Player(cfg.audio.output_device)
        self.mic = mic or MicStream(cfg.audio.input_device, bus, rate=cfg.audio.sample_rate)
        self.wake = wake or OwwWake(cfg.wake.model)
        self.vad = vad or SileroVAD(cfg.audio.sample_rate)
        self.client = client or LLMClient(secrets)
        self.memory = SessionMemory(cfg.brain.memory_tokens)
        models = cfg.brain.models
        self.fast_model = models.fast.id or secrets.nvidia_fast_model or secrets.nvidia_model
        slots = {1: ModelSlot(self.fast_model, models.fast), 2: ModelSlot(models.ultra.id or secrets.nvidia_model, models.ultra)}
        # tools: registry (what exists) + policy (what's allowed) + gate (per call)
        if platform is None:
            from jammyvoice.tools.platform.windows import WindowsPlatform

            platform = WindowsPlatform()
        self._platform_thread = PlatformThread()
        self.power = power or PowerControl()
        if scheduler is None and root is not None and not server:  # timers speak out loud: not on a server yet
            scheduler = Scheduler(root / "data" / "reminders.json", platform.now)
        self.scheduler = scheduler
        self._phoned: dict[str, asyncio.Task | None] = {}  # reminders already sent to your phone
        self._power_pending: str | None = None  # a power tool ran this turn; scheduled at countdown start
        self._countdown: asyncio.Task | None = None
        self._confirm_waiter: asyncio.Future | None = None
        # Jammy Mobile: turns a phone started (turn id -> its link), and their speakers
        self._phone_turns: dict = {}
        self._remote_players: dict = {}
        self.phones = None            # api.phones.Phones, set by __main__
        self.on_forget_phones = None  # closes phone connections after "forget my phones"
        self._say_line = None  # the current turn's "speak this and wait" (set by _respond)
        self._platform = platform
        self.app_index = AppIndex()  # Start menu apps, read while the models load
        self.registry = Registry()
        self.web_home = cfg.web.home  # the weather's town; the settings window can change it
        self.speak = cfg.tts.speak  # False: answers on screen only
        self.hushed = False  # "mute yourself": on screen only until told otherwise or restarted
        self.speed = cfg.tts.speed
        self.sirs = Sirs(cfg.brain.address)
        self.manner = Voice(cfg.brain.address, manner=lambda: (cfg.brain.humour, cfg.brain.sarcasm))
        if vision is None and root is not None and not server:
            from jammyvoice.brain.vision import Vision

            vision = Vision(secrets, cfg.brain.vision_model)
        self.vision = vision
        if spotify is None and root is not None and not server:
            from jammyvoice.tools.spotify import Spotify

            spotify = Spotify(cfg.spotify.client_id, root / "data" / "spotify.json")
        self.spotify = spotify
        self.spotify_control = cfg.spotify.control
        if spotify_link is None and root is not None and not server:
            from jammyvoice.tools.spicetify import SpicetifyLink, load_token

            spotify_link = SpicetifyLink(load_token(root / "data" / "spicetify_key.txt"), cfg.spotify.link_port)
        self.spotify_link = spotify_link
        register_all(self.registry, platform, cfg, self._platform_thread, scheduler=scheduler,
                     power=self.power, on_power=self._on_power, app_index=self.app_index,
                     fetch=web_fetch, get_home=lambda: self.web_home, vision=vision, spotify=spotify,
                     link=spotify_link, get_control=lambda: self.spotify_control, hush=self.hush)
        self.registry.register(Tool("voice_speed", "Make your own voice faster, slower or normal (or an exact "
                                    "speed, 1.0 = normal).", A.VoiceSpeed, self._voice_speed_tool))
        self.look = None  # the window's colours: (apply, now), set by __main__; None = no window
        self.registry.register(Tool("calculate", "Work out a sum exactly.", A.Calculate, self._calculate_tool))
        if root is not None and not server:
            self.registry.register(Tool("health_check", "Check that you're working: NVIDIA, the AI models, your voice, the "
                                        "microphone and speaker. Only when asked about yourself.", A.NoArgs,
                                        self._health_tool))
        self.registry.register(Tool("change_settings", "Change your own settings: the window's theme and colours, how "
                                    "you talk, and a few habits. Give only what should change. With nothing given, "
                                    "it reads them out to you.", A.ChangeSettings, self._change_settings_tool))
        if long_memory is None and root is not None:
            from jammyvoice.tools.longmemory import LongMemory

            long_memory = LongMemory(root / "data" / "memory.json")
        self.long_memory = long_memory
        if long_memory is not None:
            from jammyvoice.tools.longmemory import register_memory

            register_memory(self.registry, long_memory, cfg.brain.address)
        if shortcuts is None and root is not None:
            from jammyvoice.tools.shortcuts import Shortcuts

            shortcuts = Shortcuts(root / "data" / "shortcuts.json")
        self.shortcuts = shortcuts
        if shortcuts is not None:
            from jammyvoice.tools.shortcuts import register_shortcuts

            register_shortcuts(self.registry, shortcuts, cfg.brain.address, check=self._shortcut_problem)
        if lexicon is None:
            from jammyvoice.core.lexicon import Lexicon

            lexicon = Lexicon(root / "data" / "learned.json" if root is not None else None, cfg.learning.auto)
        self.lexicon = lexicon
        self._last_heard = ""  # your last request as I heard it, for "I meant ..."
        self._lex_made: list[str] = []  # what I reinterpreted last turn, not yet challenged
        self._register_learning()
        self._register_fun()
        self._register_visualize()
        self._register_cad()
        self._register_lab()
        self._register_hands()
        if root is not None and not server and os.name == "nt":
            from jammyvoice.tools.screen import register_screen

            register_screen(self.registry, cfg.brain.address, self._confirm)
        self._register_holodeck()
        self._register_hud()
        self._register_nexus()
        self._register_proactive()
        self._register_server_watch()
        self._register_phone()
        self._register_install()
        self.tutor = Tutor(cfg.tutorial, cfg.brain.address, self._tutor_fingerprint, self._tutor_look,
                           self._tutor_say, self._tutor_free,
                           lambda goal: self.emit("tutorial", None, goal=goal or ""))
        for name, desc, model, fn in [
            ("tutorial_start", "Tutorial mode: watch the screen and talk the user through a task step by step "
             "(installing software, changing a setting). The user does the clicking.", A.TutorialStart,
             self._tutorial_start_tool),
            ("tutorial_stop", "End tutorial mode.", A.NoArgs, self._tutorial_stop_tool),
            ("tutorial_next", "In tutorial mode: look at the screen now and say the next step.", A.NoArgs,
             self._tutorial_next_tool),
        ]:
            self.registry.register(Tool(name, desc, model, fn))
        if server:  # only what works without the PC's desktop; MCP tools join later (mcp__...)
            from jammyvoice.core.headless import server_tool

            for name in self.registry.names():
                if not server_tool(name):
                    self.registry.unregister(name)
        if hasattr(self.stt, "set_vocabulary"):
            self.stt.set_vocabulary(self._vocabulary)
        self._routines = {normalise(p): name for name, r in cfg.routines.items() for p in r.phrases}
        self.policy = Policy.from_config(cfg.safety)
        from jammyvoice.core.logging import add_secrets
        from jammyvoice.tools.mcp import McpManager

        self.mcp = McpManager(self.registry, self.policy, cfg.brain.address, env_values=self._env_values,
                              on_secrets=add_secrets)
        self.mcp.on_change = lambda: self.emit("mcp", None, servers=self.mcp.status())
        self._mcp_task: asyncio.Task | None = None
        self.allowlist = CommandAllowlist(cfg.commands.allowlist)
        self.aliases = _AppNames({k.lower() for k in cfg.apps}, self.app_index)
        self.agent = Agent(self.client, self.registry, self.policy, self.allowlist, self.memory, cfg.brain, slots,
                           self._confirm, self.bus.publish)
        if long_memory is not None:
            self.agent.notes = long_memory.prompt_block
        self._ack: list[np.ndarray] = []
        self._holds: list[str] = []  # "One moment, sir.": said at once when an action is slow
        self._canned: dict[str, np.ndarray] = {}  # those lines, made once at start
        self._voiced: OrderedDict[tuple[int, str], np.ndarray] = OrderedDict()  # recent short lines, said again at once
        self._pending_wake = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._audio_pool = ThreadPoolExecutor(1, thread_name_prefix="jv-audio")
        self.state = S.IDLE
        self._gate = MicGate(tail_s=ACK_TAIL_S)
        # recording (LISTENING / FOLLOWUP / ...)
        self._recording = False
        self._frames: list[np.ndarray] = []
        self._ep = self._new_endpointer()
        self._ptt_held = False
        self._ptt_tail: tuple[int, float] | None = None  # frames still queued when the key came up
        self._by_ptt = False  # this recording was started with the key, not the wake word
        self._ptt_since = self._ptt_held_s = 0.0
        self._origin = "voice"
        # the wake word fires before "...jarvis" has finished; that tail is not the request
        self._in_wake_tail = False
        self._tail_frames: list[np.ndarray] = []
        self._quiet_since: float | None = None
        self._saying = ""  # what the current reply is saying (kill-listener echo check)
        # current turn
        self._turn: asyncio.Task | None = None
        self._turn_id: str | None = None
        self._last_reply = ""
        # kill-phrase listener (SPEAKING only)
        self._kill_ep = self._new_kill_endpointer()
        self._kill_frames: list[np.ndarray] = []
        self._kill_pre: deque[np.ndarray] = deque(maxlen=PREROLL_FRAMES)
        # idle: "morning, Jarvis" scores under the wake threshold; a near miss gets its words checked
        self._name_pre: deque[np.ndarray] = deque(maxlen=PREROLL_FRAMES)
        self._name_busy = False
        self._name_stale = False
        self._reset_name_listener()
        self._kill_busy = False

    def _new_endpointer(self, **over) -> Endpointer:
        v = self.cfg.vad
        kw = dict(silence_ms=v.silence_ms, no_speech_ms=v.no_speech_ms, max_ms=v.max_ms,
                  frame_ms=FRAME_MS, speech_threshold=v.speech_threshold)
        kw.update(over)
        return Endpointer(**kw)

    def _new_kill_endpointer(self) -> Endpointer:
        return self._new_endpointer(silence_ms=300, no_speech_ms=10**9, max_ms=3000)

    # ---------- lifecycle ----------
    def emit(self, type_: str, turn_id: str | None = None, **data) -> None:
        self.bus.publish(Event(type_, turn_id, data))

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.bus.bind(self._loop)
        self.emit("state", state="starting")
        t = time.perf_counter()
        await asyncio.gather(
            self._read_apps(),
            self._loop.run_in_executor(None, self.stt.warmup),
            self._loop.run_in_executor(None, self._load_tts),
            self._loop.run_in_executor(self._audio_pool, self.wake.warmup),
        )
        log.info("models ready", extra={"ms": round(1000 * (time.perf_counter() - t)), "stt": self.stt.name})
        self.emit("state", state=self.state.value)
        if self.scheduler is not None:
            self._ticker = asyncio.ensure_future(self._tick_scheduler())
        self._open_watch = asyncio.ensure_future(self._watch_open())
        if self.cfg.mcp.servers:  # in the background: a slow server never holds up the wake word
            self._mcp_task = asyncio.ensure_future(self.mcp.start(self.cfg.mcp))
        if self.nexus is not None:  # the same: NEXUS being slow or absent never holds anything up
            self._nexus_task = asyncio.ensure_future(self._nexus_start())
        if self.proactive is not None:
            self._proactive_task = asyncio.ensure_future(self.proactive.run())
        self._start_server_watch()
        if self.spotify_link is not None:
            try:
                await self.spotify_link.start()
            except OSError:
                log.warning("couldn't open the Spotify link port; Spotify control by voice is off", exc_info=True)
        if not self.server:  # the tutor watches the screen
            self._tutor_task = asyncio.ensure_future(self._tutor_loop())
        if self.cfg.brain.greet_on_start and self.cfg.tts.speak and not self.server:
            await self._announce([welcome(datetime.now(), self.cfg.brain.address)], followup=False)

    async def _read_apps(self) -> None:
        try:
            self.app_index.set(await self._platform_thread(self._platform.list_apps))
            log.info("start menu read", extra={"apps": len(self.app_index)})
        except Exception:
            log.warning("couldn't read the Start menu; only config aliases will open", exc_info=True)

    def _load_tts(self) -> None:
        if self.tts is None:
            key = self.secrets.elevenlabs_api_key
            self.tts = make_tts(self.cfg.tts, key.get_secret_value() if key else None, self.root / "models")
            log.info("voice", extra={"tts": getattr(self.tts, "name", "piper")})
        self._ack = [self.tts.synthesize(p) for p in self._ack_lines()]  # pre-rendered once
        self._load_holds()

    def _ack_lines(self) -> list[str]:
        """"Sir?" and friends, with as many "sir"s as the slider allows."""
        sirs = Sirs(self.cfg.brain.address)
        return [sirs(p, self.cfg.brain.sir) for p in self.cfg.brain.ack_phrases]

    def _load_holds(self) -> None:
        a = self.cfg.brain.address
        self._holds = [f"One moment, {a}.", f"Right away, {a}.", f"Just a moment, {a}."]
        lines = set(self._holds)
        if self.cfg.brain.sir < 100:
            lines |= {Sirs(a)(h, 0) for h in self._holds}
        self._canned = {h: self.tts.synthesize(h) for h in lines}

    async def aclose(self) -> None:
        if getattr(self, "_ticker", None):
            self._ticker.cancel()
        if getattr(self, "_open_watch", None):
            self._open_watch.cancel()
        if getattr(self, "_tutor_task", None):
            self._tutor_task.cancel()
        self.dispatch(T.KILL, source="shutdown")
        self.mic.close()
        self._audio_pool.shutdown(wait=False, cancel_futures=True)
        self._platform_thread.shutdown()
        await self.client.aclose()
        if getattr(self, "_mcp_task", None) is not None:
            self._mcp_task.cancel()
        if getattr(self, "_nexus_task", None) is not None:
            self._nexus_task.cancel()
        if getattr(self, "_proactive_task", None) is not None:
            self._proactive_task.cancel()
        for task in (self._server_task, self._backup_task):
            if task is not None:
                task.cancel()
        if getattr(self, "_nexus_mcp", None) is not None:
            await self._nexus_mcp.aclose()
        if getattr(self, "mcp", None) is not None:
            await self.mcp.aclose()
        if self.vision is not None:
            await self.vision.aclose()
        if self.spotify_link is not None:
            await self.spotify_link.aclose()

    # ---------- the state machine ----------
    def dispatch(self, trigger: T, source: str = "") -> None:
        """Apply one trigger. Loop thread only."""
        old = self.state
        new, effects = transition(old, trigger)
        if trigger is T.KILL and getattr(self, "tutor", None) is not None:
            self.tutor.stop(source or "kill")  # "stand down" ends the tutorial too
        if trigger is T.KILL and getattr(self, "arcade", None) is not None and self.arcade.active:
            self.arcade.stop()  # and the game
        if trigger in (T.KILL, T.WAKE) or source:
            log.info("trigger", extra={"trigger": trigger.value, "source": source, "from": old.value,
                                       "to": new.value, "effects": [e.value for e in effects]})
        for eff in effects:
            self._apply(eff, trigger, new)
        self.state = new
        if new is S.SPEAKING and old is not S.SPEAKING:
            self._reset_kill_listener()
        if new is not old:
            self.emit("state", self._turn_id, state=new.value)

    def _apply(self, eff: E, trigger: T, new: S) -> None:
        if eff is E.STOP_AUDIO:
            self.player.stop()
            for p in list(self._remote_players.values()):
                p.stop()
        elif eff is E.CANCEL_TURN:
            self._cancel_turn()
        elif eff is E.ABORT_POWER:
            self._abort_power(announce=trigger is not T.KILL)
        elif eff is E.START_RECORDING:
            self._start_recording(new)
        elif eff is E.PLAY_ACK:
            if trigger is T.WAKE:
                asyncio.ensure_future(self._ack_unless_talking())
            else:
                self._play_ack_now()

    def _cancel_turn(self) -> None:
        self._turn_id = None  # detach first: the old turn may no longer send triggers
        if self._power_pending is not None:  # "shutting down in 10..." then barge-in or kill: never mind
            self._abort_power(announce=False)
        t = self._turn
        if t and not t.done() and t is not asyncio.current_task():
            t.cancel()

    def _start_recording(self, new: S) -> None:
        self._frames, self._recording = [], True
        self._quiet_since = None
        self._by_ptt = False
        if new is S.LISTENING:
            self._origin = "voice"
            self._ep = self._new_endpointer()
            self._in_wake_tail = self._pending_wake
            self._pending_wake = False
            self._tail_frames = []
        else:  # FOLLOWUP / CONFIRMING / COUNTDOWN: we just spoke; wait out the echo
            self._origin = new.value
            wait_s = {S.CONFIRMING: CONFIRM_WAIT_S, S.COUNTDOWN: COUNTDOWN_S + 2}.get(new, self.cfg.brain.followup_seconds)
            self._ep = self._new_endpointer(no_speech_ms=int(wait_s * 1000))
            self._gate.close()
            self._gate.reopen(REPLY_TAIL_S)

    # ---------- inputs: hotkeys (loop thread) ----------
    def ptt_down(self) -> None:
        if self._ptt_held:
            return  # key auto-repeat
        self._ptt_held, self._ptt_tail = True, None
        self._ptt_since = time.perf_counter()
        self.dispatch(T.PTT_DOWN, source="ptt")
        self._by_ptt = self._recording

    def ptt_cancel(self) -> None:
        """The talk key turned out to be part of a shortcut (Ctrl+V): drop it, say nothing."""
        if not self._ptt_held:
            return
        self._ptt_held, self._ptt_tail = False, None
        if self._recording and self.state in _LISTENING_STATES:
            self._recording, self._frames, self._by_ptt = False, [], False
            self.dispatch(T.NO_SPEECH, source="ptt_shortcut")

    def ptt_up(self) -> None:
        if not self._ptt_held:
            return
        self._ptt_held = False
        self._ptt_held_s = time.perf_counter() - self._ptt_since
        if self._recording and self.state in _LISTENING_STATES:
            # a busy CPU leaves frames waiting in the mic queue: they hold the end of what you
            # said, so finish once they're in (live: a 6 s press came out as 0 s of audio)
            backlog = getattr(getattr(self.mic, "_q", None), "qsize", lambda: 0)()
            if backlog > 0:
                self._ptt_tail = (backlog + 1, time.perf_counter())
            else:
                self._finish_recording(speech_end_at=time.perf_counter())

    def kill(self, source: str = "kill_hotkey") -> None:
        # Ctrl is push-to-talk, so Ctrl+Alt+Q may start a recording first: drop it
        self._ptt_held, self._recording, self._frames, self._ptt_tail = False, False, [], None
        self.dispatch(T.KILL, source=source)

    # ---------- inputs: audio ----------
    def _analyze(self, frame: np.ndarray) -> tuple[float, float]:
        """Worker thread. Pure inference, no state."""
        return self.wake.score(frame), self.vad.prob(frame)

    async def run_mic(self) -> None:
        loop = asyncio.get_running_loop()
        async for frame in self.mic.frames():
            if self.state is S.MUTED:
                continue
            score, prob = await loop.run_in_executor(self._audio_pool, self._analyze, frame)
            self.on_frame(frame, score, prob)

    def on_frame(self, frame: np.ndarray, score: float, prob: float) -> None:
        """Loop thread. One 32 ms frame with its wake score and speech probability."""
        st = self.state
        if st is S.MUTED:
            return
        threshold = self.cfg.wake.threshold_while_speaking if st is S.SPEAKING else self.cfg.wake.threshold
        if score >= threshold and st is not S.LISTENING and not self._ptt_held:
            t0 = time.perf_counter()
            self.wake.reset()
            log.info("wake", extra={"score": round(score, 3), "state": st.value})
            self.emit("wake", score=round(score, 3))
            self._pending_wake = prob >= self.cfg.vad.speech_threshold  # "...jarvis" still voiced?
            self.dispatch(T.WAKE, source="wake_word")
            self._pending_wake = False
            if st in (S.SPEAKING, S.THINKING):
                # frames waiting in the mic queue = how far behind real time detection ran
                backlog = getattr(getattr(self.mic, "_q", None), "qsize", lambda: 0)()
                log.info("barge_in", extra={"from": st.value, "stop_ms": round(1000 * (time.perf_counter() - t0)),
                                            "backlog_ms": backlog * FRAME_MS, "score": round(score, 3)})
            return
        if st is S.IDLE and self.cfg.wake.by_name and not self._ptt_held:
            if self._name_stale:
                self._name_stale = False
                self._reset_name_listener()
            self._name_listen(frame, score, prob)
            return
        self._name_stale = True  # back to idle later: start the name listener fresh
        if st is S.SPEAKING:
            self._kill_listen(frame, prob)
            return
        if not self._recording or not self._gate.is_open() or st not in _LISTENING_STATES:
            return
        if self._in_wake_tail:
            voiced = prob >= self.cfg.vad.speech_threshold
            if voiced and len(self._tail_frames) < WAKE_TAIL_MAX_FRAMES:
                self._tail_frames.append(frame)  # maybe just the end of "...jarvis"
                return
            if voiced:  # no pause after the wake word: this is the request, keep all of it
                self._frames.extend(self._tail_frames)
            self._tail_frames, self._in_wake_tail = [], False
        if not self._ep.started and prob < self.cfg.vad.speech_threshold and self._quiet_since is None:
            self._quiet_since = time.monotonic()
        self._frames.append(frame)
        if self._ptt_tail is not None:
            left, released = self._ptt_tail
            self._ptt_tail = (left - 1, released) if left > 1 else None
            if left <= 1:
                self._finish_recording(speech_end_at=released)
            return
        if self._ptt_held:
            return  # push-to-talk: the key decides when you're done
        ev = self._ep.feed(prob)
        if ev in ("end", "max"):
            lag = (self._ep.elapsed_ms - self._ep.speech_end_offset_ms) / 1000
            self._finish_recording(speech_end_at=time.perf_counter() - lag)
        elif ev == "no_speech":
            self._recording = False
            if st is S.CONFIRMING and self._phone_turn() is not None:
                return  # the phone answers this one, not the room
            if st is S.CONFIRMING and self._confirm_waiter is not None:
                if not self._confirm_waiter.done():
                    self._confirm_waiter.set_result(("silence", None))
                return
            self.dispatch(T.NO_SPEECH, source=f"{self._origin}_no_speech")

    def _finish_recording(self, speech_end_at: float) -> None:
        audio = np.concatenate(self._frames) if self._frames else np.zeros(0, np.int16)
        self._frames, self._recording, self._ptt_tail = [], False, None
        if self.state is S.CONFIRMING:  # the answer belongs to the turn that asked
            if self._phone_turn() is not None:
                return  # a phone turn's "yes" comes from the phone, never the laptop mic
            if self._confirm_waiter is not None and not self._confirm_waiter.done():
                self._confirm_waiter.set_result(("audio", audio))
            return
        if self.state is S.COUNTDOWN:
            asyncio.ensure_future(self._countdown_heard(audio))
            return
        origin = self._origin
        by_ptt, self._by_ptt = self._by_ptt, False
        if by_ptt and self._ptt_held_s < PTT_TAP_S:
            self.dispatch(T.NO_SPEECH, source="ptt_tap")  # a tap of the key, not a request: say nothing
            return
        self._power_pending = None  # a new turn: nothing left over from an old one may fire
        self.dispatch(T.SPEECH_END)
        tid = uuid.uuid4().hex[:8]
        self._turn_id = tid
        self._turn = asyncio.ensure_future(self._run_turn(tid, audio, origin, speech_end_at, by_ptt=by_ptt))

    # ---------- the "Sir?" ack ----------
    def _play_ack_now(self) -> None:
        if not self._ack or self.hushed:
            return
        self._gate.close()  # now, not when the task starts: no frame slips in
        asyncio.ensure_future(self._play_ack(random.choice(self._ack)))

    async def _ack_unless_talking(self) -> None:
        """'Hey Jarvis, what time is it' in one breath: don't talk over (or gate out) the
        question. Only ack once you've been quiet ACK_WAIT_S after the wake word."""
        while self.state is S.LISTENING and self._recording and not self._ep.started:
            q = self._quiet_since
            if q is not None and time.monotonic() - q >= ACK_WAIT_S:
                self._play_ack_now()
                return
            await asyncio.sleep(0.03)

    async def _play_ack(self, pcm: np.ndarray) -> None:
        async def one():
            yield pcm

        try:
            await self.player.play(one(), self.tts.rate)
        finally:
            self._gate.reopen()

    # ---------- kill phrase while speaking ----------
    def _reset_name_listener(self) -> None:
        self._name_ep = self._new_endpointer(silence_ms=350, no_speech_ms=10**9, max_ms=4000)
        self._name_frames: list[np.ndarray] = []
        self._name_pre.clear()
        self._name_peak = 0.0

    def _name_listen(self, frame: np.ndarray, score: float, prob: float) -> None:
        """Idle only. One spoken stretch at a time; its best wake score says whether it's worth a listen."""
        was_started = self._name_ep.started
        ev = self._name_ep.feed(prob)
        if not was_started:
            self._name_pre.append(frame)
            if ev == "start":
                self._name_frames = list(self._name_pre)
                self._name_peak = score
            return
        self._name_frames.append(frame)
        self._name_peak = max(self._name_peak, score)
        if ev in ("end", "max"):
            seg, peak = np.concatenate(self._name_frames), self._name_peak
            self._reset_name_listener()
            secs = seg.size / self.cfg.audio.sample_rate
            worth = peak >= self.cfg.wake.name_check_from or 0.25 <= secs <= self.cfg.wake.name_check_short_s
            if worth and not self._name_busy:
                self._name_busy = True
                asyncio.ensure_future(self._check_name(seg, peak))

    async def _check_name(self, seg: np.ndarray, peak: float) -> None:
        """Were you talking to me? What was overheard is never logged, only whether it was."""
        t = time.perf_counter()
        try:
            text = await self._loop.run_in_executor(None, self.stt.transcribe_quick, seg)
        finally:
            self._name_busy = False
        rest = called_by_name(text)
        # never the words: only how many, and where (if anywhere) something like my name was
        log.info("name check", extra={"called": rest is not None, "score": round(peak, 3),
                                      "stt_ms": round(1000 * (time.perf_counter() - t)),
                                      "words": len(words(text)), "name_at": name_position(text)})
        if rest is None or self.state is not S.IDLE or self._ptt_held:
            return
        self.wake.reset()
        log.info("wake", extra={"score": round(peak, 3), "state": "idle", "by": "name"})
        self.emit("wake", score=round(peak, 3))
        if len(words(rest)) >= 2 and not is_kill(rest):  # "Jarvis, what time is it": that's the request
            self.dispatch(T.TYPED, source="name_call")
            self.emit("transcript", None, text=rest)
            tid = uuid.uuid4().hex[:8]
            self._turn_id = tid
            self._turn = asyncio.ensure_future(self._run_turn(tid, None, "voice", time.perf_counter(), text=rest))
        else:  # "Morning, Jarvis": I'm listening
            self.dispatch(T.WAKE, source="name_call")

    def _reset_kill_listener(self) -> None:
        self._kill_ep = self._new_kill_endpointer()
        self._kill_frames = []
        self._kill_pre.clear()

    def _kill_listen(self, frame: np.ndarray, prob: float) -> None:
        was_started = self._kill_ep.started
        ev = self._kill_ep.feed(prob)
        if not was_started:
            self._kill_pre.append(frame)
            if ev == "start":
                self._kill_frames = list(self._kill_pre)
            return
        self._kill_frames.append(frame)
        if ev in ("end", "max"):
            seg = np.concatenate(self._kill_frames)
            self._reset_kill_listener()
            # "stand down" and "Jarvis, stop" are short: longer sound (my own echo, a video, the room)
            # isn't worth a Whisper pass, which on a slow CPU starves my voice and leaves long pauses
            if ev == "max" or seg.size > KILL_MAX_S * 16000:
                return
            if not self._kill_busy:  # one check at a time; STT must never block wake
                self._kill_busy = True
                asyncio.ensure_future(self._check_kill(seg))

    async def _check_kill(self, seg: np.ndarray) -> None:
        t = time.perf_counter()
        try:
            text = await self._loop.run_in_executor(None, self.stt.transcribe_quick, seg)
        finally:
            self._kill_busy = False
        hit = is_kill(text, strict=True, said=self._saying)
        log.info("kill listen", extra={"heard": text, "kill": hit,
                                       "stt_ms": round(1000 * (time.perf_counter() - t))})
        if hit and self.state in (S.SPEAKING, S.THINKING):
            self.dispatch(T.KILL, source="kill_phrase")
            # from the end of "stand down": the endpoint wait plus STT
            log.info("kill_phrase", extra={"heard": text, "ms_after_speech": self._kill_ep.silence_ms
                                           + round(1000 * (time.perf_counter() - t))})

    # ---------- a turn ----------
    async def _run_turn(self, tid: str, audio: np.ndarray | None, origin: str, speech_end_at: float,
                        text: str | None = None, by_ptt: bool = False) -> None:
        try:
            if text is not None:
                outcome = await self.handle_text(text, origin, tid)
            else:
                outcome = await self.handle_utterance(audio, origin, speech_end_at, tid, by_ptt=by_ptt)
        except asyncio.CancelledError:
            self._forget_phone_turn(tid)
            raise
        except Exception:  # never let a turn crash the assistant
            log.exception("turn failed", extra={"turn_id": tid})
            outcome = "done"
        self._forget_phone_turn(tid)
        if self._turn_id != tid:
            return  # superseded (barge-in / kill): the new owner drives state
        self._turn_id = None
        if outcome == "done" and self._power_pending is not None:
            self._start_countdown()
            return
        self._power_pending = None  # the turn didn't finish cleanly: never act on it later
        if outcome == "kill":
            self.dispatch(T.KILL, source="kill_phrase")
        elif outcome == "drop":
            self.dispatch(T.NO_SPEECH, source=f"{origin}_dropped")
        else:
            self.dispatch(T.REPLY_DONE)
            if origin in ("typed", "api", "phone") and self.state is S.FOLLOWUP:
                self.dispatch(T.FOLLOWUP_TIMEOUT)
                self._recording, self._frames = False, []  # typing isn't talking: don't take the room as the next request

    async def handle_utterance(self, audio: np.ndarray, origin: str, speech_end_at: float | None = None,
                               tid: str | None = None, by_ptt: bool = False) -> str:
        """Returns 'done', 'kill' or 'drop'. by_ptt: a key press that heard nothing is dropped quietly
        (you may have just knocked Ctrl), not answered or logged as a turn."""
        tid = tid or uuid.uuid4().hex[:8]
        timer = TurnTimer(tid)
        timer.mark(SPEECH_END, at=speech_end_at)
        # follow-up windows mostly catch noise: skip the slow fallback engine there
        # (live run: a stray "it." took 6.6 s in Whisper while the browser was starting)
        stt = self.stt.transcribe if origin in ("voice", "phone") else self.stt.transcribe_quick
        raw = await self._loop.run_in_executor(None, stt, audio)
        timer.mark(STT_DONE)
        text = strip_wake(raw)
        self.emit("transcript", tid, text=text)
        text, r = self._route(text)
        timer.mark(ROUTED)
        if by_ptt and r.tier is None:
            log.debug("push-to-talk heard nothing", extra={"turn_id": tid})
            return "drop"
        quiet = origin not in ("voice", "phone")  # follow-up etc: noise and echo end the window silently
        if isinstance(r.intent, KillIntent):
            self._log_turn(tid, origin, text, "", "kill", timer, raw=raw)
            return "kill"
        too_short = r.tier != 0 and len(text.split()) < 2  # one-word scraps in a follow-up are noise
        # a game answer often repeats words of the question ("fly, or be invisible?" - "fly")
        echo = is_echo(text, self._last_reply) and not (r.reason == "game" and len(text.split()) <= 5)
        if quiet and (r.tier is None or too_short or echo):
            self._log_turn(tid, origin, text, "", "echo" if text else "empty", timer, raw=raw)
            return "drop"
        spoke = await self._respond(tid, timer, text, origin, r, audio_s=round(audio.size / 16000, 2), raw=raw)
        # a silent action ("play") must not open a follow-up window: it would transcribe the music
        return "done" if spoke else "drop"

    async def handle_text(self, text: str, origin: str, tid: str | None = None) -> str:
        """A typed request: the same router, gate and confirms as speech. 'done' or 'drop'."""
        tid = tid or uuid.uuid4().hex[:8]
        timer = TurnTimer(tid)
        timer.mark(SPEECH_END)
        timer.mark(STT_DONE)
        text, r = self._route(text)
        timer.mark(ROUTED)
        spoke = await self._respond(tid, timer, text, origin, r)
        return "done" if spoke else "drop"

    def type_request(self, text: str) -> None:
        """Loop thread, from the text box: run it, or show why not."""
        why = self.submit_text(text)
        if why:
            self.emit("show", None, text=why)

    def status(self) -> dict:
        """Loop thread. For the local API."""
        g = self.arcade.game if getattr(self, "arcade", None) is not None else None
        return {"state": self.state.value, "busy": self._turn_id is not None,
                "game": g.kind if g is not None else None,
                "tutorial": self.tutor.goal if self.tutor.active else None}

    # ---------- the desktop app: Settings and Permissions ----------
    def settings(self) -> dict:
        """Loop thread. What the app's Settings page shows."""
        from jammyvoice.core.backup import said_when
        from jammyvoice.stt.factory import hearing_of

        try:
            from jammyvoice.audio.capture import list_devices

            ins, outs = list_devices("input"), list_devices("output")
        except Exception:  # noqa: BLE001
            ins, outs = [], []
        try:
            from jammyvoice.ui.shortcuts import startup_enabled

            startup = startup_enabled()
        except Exception:  # noqa: BLE001
            startup = None
        sp = getattr(self, "spotify", None)
        return {"input": getattr(self.mic, "device", None), "output": getattr(self.player, "device", None),
                "inputs": ins, "outputs": outs, "speed": self.speed, "speak": self.speak,
                **{k: getattr(self.cfg.brain, k) for k in SLIDERS},
                "home": self.web_home or "", "hearing": hearing_of(self.stt_cfg),
                "spotify_control": self.spotify_control, "spotify_connected": bool(sp is not None and sp.connected),
                "startup": startup, "sketchfab_key_set": bool(self.sketchfab_key()),
                "server_name": self.server_host or "", "alert_topic": self.alert_topic() or "",
                "server_login": self.server_login or "", "server_setup": self.server_setup(),
                "backup_code": self.backup_code() or "", "backup_last": said_when(self.backup.last()) if self.backup else "",
                "memories": [{"text": f.text, "added": f.added} for f in reversed(self.long_memory.facts)] if self.long_memory is not None else [],
                "learned_words": [{"heard": e.heard, "meant": e.meant} for e in self.lexicon.entries] if self.lexicon is not None else []}

    def change_setting(self, key: str, value) -> str | None:
        """Loop thread. From the app's Settings page: applied now and saved. None = done (or started)."""
        def done(ok: bool = True, error: str = "") -> None:
            self.emit("setting", None, key=key, ok=ok, error=error)

        if key in ("input", "output"):
            if value is not None and not isinstance(value, str):
                return "pick a device from the list"
            mic = value if key == "input" else getattr(self.mic, "device", None)
            spk = value if key == "output" else getattr(self.player, "device", None)
            self.set_audio_devices(mic, spk)
            if self.root is not None:
                try:
                    from jammyvoice.config.edit import set_audio

                    set_audio(self.root / "config.yaml", mic, spk)
                except Exception:  # noqa: BLE001
                    log.warning("couldn't save the audio devices", exc_info=True)
        elif key == "speed":
            try:
                self.set_speed(float(value))
            except (TypeError, ValueError):
                return "speed must be a number"
        elif key in SLIDERS:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
                return f"{key} must be 0 to 100"
            self.set_manner(key, round(value))
        elif key == "speak":
            self.set_speak(value is True)
        elif key == "home":
            town = " ".join(str(value or "").split())[:60] or None
            self.set_home(town)
            self._save("web", {"home": town})
        elif key == "spotify_control":
            if value not in ("spicetify", "web", "search"):
                return "unknown Spotify mode"
            self.set_spotify_control(value)
        elif key == "startup":
            try:
                from jammyvoice.ui.shortcuts import set_startup

                set_startup(value is True)
            except Exception:  # noqa: BLE001
                log.warning("start with windows failed", exc_info=True)
                return "couldn't change start with Windows"
        elif key == "server_name":
            why = self._set_server(value)
            if why:
                return why
        elif key in ("server_key", "server_login"):
            why = self._set_server_login(key, value, done)
            if why:
                return why
            return None
        elif key == "forget_memory":
            if self.long_memory is None or not isinstance(value, str) or not self.long_memory.remove(value):
                return "that one's already gone"
        elif key == "forget_word":
            if self.lexicon is None or not isinstance(value, str) or not self.lexicon.remove(value):
                return "that one's already gone"
        elif key == "backup_now":
            return self._backup_from_settings(key, done)
        elif key == "alert_test":
            from jammyvoice.core.serverwatch import push

            topic = self.alert_topic()
            if not topic:
                return "save your server's name first"

            async def test() -> None:
                ok = await self._loop.run_in_executor(None, push, topic, "Jarvis", "Test alert. This is what it'll look like.")
                done(ok, "" if ok else "the test alert didn't go; check this PC is online")
            asyncio.ensure_future(test())
            return None
        elif key == "sketchfab_key":
            why = self._set_sketchfab_key(value)
            if why:
                return why
        elif key == "hearing":
            async def swap() -> None:
                why = await self._loop.run_in_executor(None, self.set_hearing, str(value))
                done(why is None, why or "")
            asyncio.ensure_future(swap())  # loads a model: seconds; the result comes as a "setting" event
            return None
        else:
            return "unknown setting"
        log.info("setting changed", extra={"key": key})
        done()
        return None

    def sketchfab_key(self) -> str | None:
        """The Sketchfab key, from the environment or .env. Only the Holodeck's downloads ever see it."""
        import os

        if os.environ.get("SKETCHFAB_API_TOKEN"):
            return os.environ["SKETCHFAB_API_TOKEN"]
        if self.root is None or not (self.root / ".env").exists():
            return None
        from dotenv import dotenv_values

        return dotenv_values(self.root / ".env").get("SKETCHFAB_API_TOKEN") or None

    def _set_sketchfab_key(self, value) -> str | None:
        """From Settings: saved to .env (never to config.yaml), used at once. Empty clears it."""
        import os
        import re

        from jammyvoice.config.edit import set_env

        if value is not None and not isinstance(value, str):
            return "that doesn't look like a Sketchfab key"
        key = (value or "").strip()
        if key and not re.fullmatch(r"[A-Za-z0-9]{16,64}", key):
            return "that doesn't look like a Sketchfab key"
        if self.root is None:
            return "I can't save a key here"
        try:
            set_env(self.root / ".env", "SKETCHFAB_API_TOKEN", key)
        except (OSError, ValueError):
            log.warning("couldn't save the Sketchfab key")
            return "couldn't save the key"
        if key:
            os.environ["SKETCHFAB_API_TOKEN"] = key
        else:
            os.environ.pop("SKETCHFAB_API_TOKEN", None)
        return None

    # ---------- watching the home server (core/serverwatch.py) ----------
    def alert_topic(self) -> str | None:
        """The ntfy topic your phone listens to. It works like a password: .env only, never logged."""
        from jammyvoice.core.serverwatch import TOPIC_ENV

        if self.root is None or not (self.root / ".env").exists():
            return None
        from dotenv import dotenv_values

        return dotenv_values(self.root / ".env").get(TOPIC_ENV) or None

    def _set_server(self, value) -> str | None:
        """From Settings: watch this server from now on. Empty stops."""
        from jammyvoice.config.edit import set_env
        from jammyvoice.core.serverwatch import NAME, TOPIC_ENV, new_topic

        name = re.sub(r"^https?://|/.*$", "", str(value or "").strip()).rstrip(".")
        if name and not NAME.fullmatch(name):
            return "that doesn't look like a server's name"
        if name and self.root is not None and not self.alert_topic():
            try:
                set_env(self.root / ".env", TOPIC_ENV, new_topic())
            except (OSError, ValueError):
                log.warning("couldn't save the alert topic")
                return "couldn't save the phone alert code"
        self.server_host = name or None
        if self.root is not None:
            from jammyvoice.config.edit import ensure_section

            ensure_section(self.root / "config.yaml", "server_watch")
        self._save("server_watch", {"host": self.server_host})
        self._start_server_watch()
        return None

    def server_setup(self) -> str:
        from jammyvoice.core.serverdoctor import setup_command

        return setup_command(self.root) if self.root is not None else ""

    def _set_server_login(self, key: str, value, done) -> str | None:
        """From Settings: make this PC's key, or save the login name once it has worked."""
        from jammyvoice.core import serverdoctor as sd

        if not self.server_host or self.root is None:
            return "save your server's name first"
        login = str(value or "").strip()
        if key == "server_login" and login and not sd.LOGIN.fullmatch(login):
            return "that doesn't look like a login name"

        def work() -> None:
            if key == "server_key":
                sd.make_key(self.root)
            elif login:
                sd.Doctor(self.root, self.server_host, login).facts()

        async def go() -> None:
            try:
                await self._loop.run_in_executor(None, work)
            except sd.DoctorError as e:
                done(False, e.message)
                return
            if key == "server_login":
                self.server_login = login or None
                self._save("server_watch", {"login": self.server_login})
                self._start_server_watch()
            done()
        self._server_setup_task = asyncio.ensure_future(go())
        return None

    def _start_server_watch(self) -> None:
        from jammyvoice.core.logging import add_secrets
        from jammyvoice.core.proactive import Notice
        from jammyvoice.core.serverwatch import ServerWatch

        if self._server_task is not None:
            self._server_task.cancel()
            self.server_watch.stop()
        if self._backup_task is not None:
            self._backup_task.cancel()
        self._server_task = self.server_watch = self._backup_task = self.backup = None
        if self.server or not self.server_host:
            return
        add_secrets([self.alert_topic() or ""])
        c, p = self.cfg.server_watch, self.proactive

        def tell(text: str) -> None:
            if p is not None:
                p._add(Notice("server", text), p.now())

        from jammyvoice.core.serverdoctor import Doctor

        doctor = Doctor(self.root, self.server_host, self.server_login) if self.root is not None and self.server_login else None
        self.server_watch = ServerWatch(self.server_host, self.alert_topic, tell, doctor=doctor,
                                        show=lambda text: self.emit("show", None, text=text),
                                        quiet=p.quiet_hours if p is not None else lambda: False,
                                        every_s=c.every_s, fails=c.fails)
        self._server_task = asyncio.ensure_future(self.server_watch.run())
        if doctor is not None:
            from jammyvoice.core.backup import Backup

            w = self.server_watch
            add_secrets([self.backup_code() or ""])

            def failed(text: str) -> None:
                tell(text)
                w.alert(text, 3)

            self.backup = Backup(self.root, doctor, self.backup_code, failed, server_up=lambda: w.state == "up")
            self._backup_task = asyncio.ensure_future(self.backup.run())

    # ---------- backups (core/backup.py) ----------
    def backup_code(self) -> str | None:
        """What opens the backups. In .env; you keep a copy somewhere that isn't this PC."""
        from jammyvoice.core.backup import CODE_ENV

        if self.root is None or not (self.root / ".env").exists():
            return None
        from dotenv import dotenv_values

        return dotenv_values(self.root / ".env").get(CODE_ENV) or None

    def _backup_from_settings(self, key: str, done) -> str | None:
        from jammyvoice.config.edit import set_env
        from jammyvoice.core.backup import CODE_ENV, new_code
        from jammyvoice.core.serverdoctor import DoctorError

        if self.backup is None:
            return "connect Jarvis to your server first, above"
        if not self.backup_code():
            try:
                set_env(self.root / ".env", CODE_ENV, new_code())
            except (OSError, ValueError):
                return "couldn't save the recovery code"
            from jammyvoice.core.logging import add_secrets

            add_secrets([self.backup_code() or ""])

        async def go() -> None:
            try:
                await self.backup.run_now()
                done()
            except DoctorError as e:
                done(False, e.message)
        self._backup_now = asyncio.ensure_future(go())
        return None

    def _register_server_watch(self) -> None:
        self.server_host, self.server_login = self.cfg.server_watch.host, self.cfg.server_watch.login
        self.server_watch = self.backup = None
        self._server_task: asyncio.Task | None = None
        self._backup_task: asyncio.Task | None = None
        a = self.cfg.brain.address

        async def status(_: A.NoArgs) -> ToolResult:
            from jammyvoice.core.serverwatch import DOWN, SAID, STOPPED, UP

            w = self.server_watch
            if w is None:
                return ToolResult(False, {"error": "no server set"},
                                  f"I don't know your server's name yet, {a}. Add it in Settings.")
            s = await w.check()
            return ToolResult(s in (UP, STOPPED, DOWN), {"server": s}, SAID[s].format(n=w.name))

        def doctor():
            return self.server_watch.doctor if self.server_watch is not None else None

        not_yet = ToolResult(False, {"error": "not set up"},
                             f"I can't log in to your server yet, {a}. Set that up in Settings, under Server alerts.")

        async def restart(_: A.NoArgs) -> ToolResult:
            d = doctor()
            if d is None:
                return not_yet
            ok, text = await self._loop.run_in_executor(None, d.restart)
            return ToolResult(ok, {"restarted": ok}, text)

        async def investigate(x: A.NoArgs) -> ToolResult:
            d = doctor()
            if d is None:
                return not_yet
            f = await self._loop.run_in_executor(None, d.investigate)
            shown = "The last lines of his log there:\n" + "\n".join(f.log) if f.log else None
            if not f.restart:
                return ToolResult(True, {"finding": f.text}, f.text, show=shown)
            if shown:
                self.emit("show", self._turn_id, text=shown)
            if await self._confirm(f"{f.text} Shall I restart him there, {a}?"):
                return await restart(x)
            return ToolResult(True, {"finding": f.text, "restart": "the user said no"}, f"Left as it is, {a}.")

        async def backup(_: A.NoArgs) -> ToolResult:
            from jammyvoice.core.serverdoctor import DoctorError

            if self.backup is None:
                return not_yet
            try:
                await self.backup.run_now()
            except DoctorError as e:
                return ToolResult(False, {"error": e.message}, f"The backup didn't work, {a}: {e.message}.")
            return ToolResult(True, {"backed_up": True}, f"I'm backed up on {self.backup.doctor.name}, {a}.")

        async def notify(x: A.PhoneNotify) -> ToolResult:
            from jammyvoice.core.serverwatch import push

            topic = self.alert_topic()
            if not topic:
                return ToolResult(False, {"error": "phone alerts aren't set up"},
                                  f"Your phone isn't set up for that yet, {a}. It's in Settings, under Server alerts.")
            ok = await asyncio.get_running_loop().run_in_executor(None, push, topic, "Jarvis", x.text)
            if not ok:
                return ToolResult(False, {"error": "it didn't go"}, f"That didn't reach your phone, {a}. Is this PC online?")
            return ToolResult(True, {"sent": True}, f"Sent to your phone, {a}.")

        self.registry.register(Tool("phone_notify", "Show a notification on the user's own phone, right now. Only when they "
                                    "ask for one. It can't go to anyone else, and it isn't a reminder for later.",
                                    A.PhoneNotify, notify))
        self.registry.register(Tool("backup_now", "Back up your own settings and memories, encrypted, to the user's "
                                    "home server.", A.NoArgs, backup))
        self.registry.register(Tool("server_investigate", "Find out what's wrong on the user's home server. It asks the "
                                    "user itself before restarting anything.", A.NoArgs, investigate))
        self.registry.register(Tool("server_restart", "Restart Jarvis on the user's home server.", A.NoArgs, restart,
                                    readback=lambda _: "I'll restart Jarvis on your server."))
        self.registry.register(Tool("server_status", "Whether the user's home server is up, checked now.", A.NoArgs, status))

    def set_permission(self, tool: str, klass: str) -> str | None:
        """Loop thread. From the app's Permissions page: applied now, saved to config.yaml. The locks
        (never allowed; always asks) can't be loosened, and MCP tools are set in Connections."""
        from jammyvoice.safety.policy import SafetyClass

        if klass not in ("SAFE", "CONFIRM", "BLOCKED"):
            return "unknown permission level"
        if tool not in self.registry.names():
            return f"there's no tool called {tool.replace('_', ' ')}"
        old = self.policy.class_of(tool).value
        if old == klass:
            return None
        try:
            self.policy.set(tool, SafetyClass(klass))
        except ValueError as e:
            return str(e).replace(tool, tool.replace("_", " "))
        if self.root is not None:
            try:
                from jammyvoice.config.edit import set_tool_class

                set_tool_class(self.root / "config.yaml", tool, klass)
            except Exception:  # noqa: BLE001 -- applies until restart
                log.warning("couldn't save the permission", exc_info=True)
        log.info("permission changed", extra={"tool": tool, "from": old, "to": klass})
        self.emit("permission", None, tool=tool, old=old, new=klass)
        return None

    async def weather_card(self) -> dict:
        """Loop thread. The window's weather for the home town, numbers only. {"no_town": True} = none set."""
        from jammyvoice.tools import args as A

        if self.policy.class_of("weather").value != "SAFE":
            return {"off": True}
        if not self.web_home:
            return {"no_town": True}
        res = await self.registry.get("weather").run(A.Weather())
        return dict(res.data) if res.ok else {"error": str(res.data.get("error") or "no weather")}

    async def now_playing_card(self) -> dict:
        """Loop thread. The app's now-playing card: from the Spotify app when its extension is
        connected, else from your account. {} = nothing to show."""
        from jammyvoice.tools.spicetify import SpicetifyError
        from jammyvoice.tools.spotify import SpotifyError, art_url

        def short(v, n: int = 120) -> str:
            return str(v or "")[:n]

        link = self.spotify_link
        if link is not None and link.connected:
            try:
                got = await link.call("now_playing", timeout=3)
            except SpicetifyError:
                got = None
            if got is not None:
                if not got.get("title"):
                    return {}
                card = {"title": short(got.get("title")), "artist": short(got.get("artist")),
                        "album": short(got.get("album")), "image": art_url(str(got.get("image") or "")),
                        "playing": bool(got.get("playing")), "progress": float(got.get("progress") or 0),
                        "duration": float(got.get("duration") or 0), "liked": bool(got.get("liked"))}
                sp = self.spotify
                if not card["duration"] and sp is not None and sp.connected:
                    # an older extension says only the song: the cover and position come from your account
                    try:
                        acc = await self._loop.run_in_executor(None, sp.now_playing)
                    except Exception:  # noqa: BLE001
                        acc = {}
                    if acc.get("title") == card["title"]:
                        card.update(image=acc.get("image", ""), progress=acc.get("progress", 0),
                                    duration=acc.get("duration", 0))
                return card
        sp = self.spotify
        if sp is not None and sp.connected:
            try:
                d = await self._loop.run_in_executor(None, sp.now_playing)
            except SpotifyError:
                return {}
            except Exception:  # noqa: BLE001
                log.warning("now playing failed", exc_info=True)
                return {}
            return {k: (short(v) if isinstance(v, str) and k != "image" else v) for k, v in d.items()}
        return {}

    def media_key(self, action: str) -> str | None:
        """Loop thread. The card's buttons press the media keys, through the media tool and its
        permission: they work only while it's set to run on its own."""
        from jammyvoice.safety.policy import SafetyClass

        if action not in ("play_pause", "next", "previous"):
            return "unknown button"
        if "media" not in self.registry.names() or self.policy.class_of("media") is not SafetyClass.SAFE:
            return "the media keys are turned off in Permissions"
        tool = self.registry.get("media")

        async def press() -> None:
            try:
                await tool.run(self.registry.validate("media", {"action": action}))
            except Exception:  # noqa: BLE001
                log.warning("media key failed", exc_info=True)
        asyncio.ensure_future(press())
        return None

    def test_speaker_now(self) -> None:
        self.test_speaker()

    def overview(self) -> dict:
        """Loop thread. For the desktop app: what's connected, what's running, and what may run."""
        integ: list[dict] = []

        def add(id_: str, name: str, ok: bool, detail: str) -> None:
            integ.append({"id": id_, "name": name, "ok": ok, "detail": detail})

        sp, link = getattr(self, "spotify", None), getattr(self, "spotify_link", None)
        if sp is not None:
            acct = bool(sp.connected)
            ext = bool(link is not None and link.connected)
            how = {"spicetify": "Controls the Spotify app on this PC",
                   "web": "Controls Spotify through your account",
                   "search": "Opens searches in Spotify"}.get(self.spotify_control, "")
            add("spotify", "Spotify", acct or ext,
                ("Account connected" if acct else "Account not connected")
                + (", linked to the Spotify app" if ext else "") + (f". {how}." if how else "."))
        vault = getattr(self, "vault", None)
        if vault is not None:
            root = Path(vault.root)
            add("obsidian", "Obsidian", root.is_dir(),
                f"Vault at {root}" if root.is_dir() else "No vault yet. Say \"visualize\" to make one.")
        cad = getattr(self, "cad", None)
        if cad is not None:
            now = time.monotonic()
            cached = getattr(self, "_scad_seen", None)
            if cached is None or now - cached[0] > 60:
                try:
                    found = cad.exes() is not None
                except Exception:  # noqa: BLE001
                    found = False
                self._scad_seen = cached = (now, found)
            add("openscad", "OpenSCAD", cached[1],
                f"Models go to {cad.folder}" if cached[1] else "Not installed")
        hands = getattr(self, "hands", None)
        if hands is not None:
            add("hands", "Hand control", hands.running,
                f"On with {hands.camera_name}" if hands.running else (hands.problem or "Off"))
        for srv in (self.mcp.status() if getattr(self, "mcp", None) is not None else []):
            n = len(srv.get("tools") or [])
            up = srv.get("status") == "connected"
            add(f"mcp:{srv['name']}", srv["name"], up,
                f"MCP server, {n} tool{'s' if n != 1 else ''}" if up
                else f"MCP server, {srv.get('status') or 'off'}" + (f": {srv['detail']}" if srv.get("detail") else ""))

        tasks: list[dict] = []
        if self.scheduler is not None:
            for it in self.scheduler.upcoming()[:20]:
                tasks.append({"kind": it.kind, "text": it.text, "due": it.due})
        running: list[dict] = []
        if hands is not None and hands.running:
            running.append({"id": "hands", "name": "Hand control", "detail": f"Watching {hands.camera_name}"})
        if getattr(self, "holodeck", None) is not None and self.holodeck.is_open:
            running.append({"id": "holodeck", "name": "Holodeck", "detail": "Open"})
        if getattr(self, "hud", None) is not None and self.hud.is_open:
            running.append({"id": "hand_camera", "name": "Hand camera", "detail": "Open"})
        if self.tutor.active:
            running.append({"name": "Tutorial mode", "detail": self.tutor.goal or ""})
        g = self.arcade.game if getattr(self, "arcade", None) is not None else None
        if g is not None:
            running.append({"name": "Game", "detail": str(g.kind)})
        if self._turn_id is not None:
            running.append({"name": "Answering you", "detail": self.state.value})

        perms = []
        order = {"CONFIRM": 0, "SAFE": 1, "BLOCKED": 2}
        for name in sorted(self.registry.names(), key=lambda n: (order.get(self.policy.class_of(n).value, 3), n)):
            try:
                desc = self.registry.get(name).description
            except Exception:  # noqa: BLE001
                desc = ""
            perms.append({"tool": name, "class": self.policy.class_of(name).value,
                          "about": desc.split(". ")[0][:160],
                          "lock": "mcp" if self.policy.is_runtime(name) else lock_of(name)})
        return {"integrations": integ, "tasks": tasks, "running": running, "permissions": perms}

    def submit_text(self, text: str, origin: str = "typed", link=None) -> str | None:
        """Loop thread. The overlay's text box. Returns a line to show if it can't be done now."""
        text = " ".join(text.split())[:500]
        if not text:
            return None
        st = self.state
        if st is S.CONFIRMING:  # typed answer to "yes, or cancel?"
            if (self._phone_turn() is not None) != (link is not None) or \
                    (link is not None and self._phone_turn() is not link):
                return "That question is waiting for an answer " + ("on your phone." if link is None else "on the PC.")
            ans = "no" if is_kill(text) else classify_confirm(text)
            if ans != "unclear" and self._confirm_waiter is not None and not self._confirm_waiter.done():
                self._confirm_waiter.set_result(("button", ans == "yes"))
                return None
            return "Type yes or cancel."
        if st is S.COUNTDOWN:
            if is_kill(text) or classify_confirm(text) == "no" or set(words(text)) & {"cancel", "abort", "wait", "stop"}:
                self.dispatch(T.CANCEL_PHRASE, source="typed_cancel")
                return None
            return "Type cancel to stop it."
        if st is S.MUTED:
            return "I'm muted. Unmute me from the tray first."
        if st not in (S.IDLE, S.LISTENING, S.FOLLOWUP, S.THINKING, S.SPEAKING):
            return "Still starting up."
        if is_kill(text):
            self.kill("typed")
            return None
        self._recording, self._frames, self._ptt_held = False, [], False
        self._power_pending = None
        self.dispatch(T.TYPED, source="typed")
        self.emit("transcript", None, text=text)
        tid = uuid.uuid4().hex[:8]
        self._turn_id = tid
        if link is not None:
            self._phone_turns[tid] = link
        self._turn = asyncio.ensure_future(self._run_turn(tid, None, origin, time.perf_counter(), text=text))
        return None

    # ---------- Jammy Mobile (loop thread) ----------
    def _phone_turn(self):
        """The phone that started the current turn, if a phone did."""
        return self._phone_turns.get(self._turn_id) if self._turn_id else None

    def _forget_phone_turn(self, tid: str) -> None:
        self._phone_turns.pop(tid, None)
        self._remote_players.pop(tid, None)

    def _player_for(self, tid: str):
        """A phone turn speaks on the phone; everything else on the PC speakers."""
        link = self._phone_turns.get(tid)
        if link is None:
            return self.player
        from jammyvoice.api.phones import RemotePlayer

        p = self._remote_players.get(tid)
        if p is None:
            p = self._remote_players[tid] = RemotePlayer(link, tid)
        return p

    def submit_audio(self, pcm: np.ndarray, link) -> str | None:
        """A push-to-talk recording from a phone (16 kHz mono int16). Returns why not, or None."""
        st = self.state
        if st is S.CONFIRMING:
            if self._phone_turn() is link and self._confirm_waiter is not None and not self._confirm_waiter.done():
                self._confirm_waiter.set_result(("phone_audio", pcm))
                return None
            return "Jarvis is waiting for an answer on the PC."
        if st is S.COUNTDOWN:
            return "Something is counting down on the PC. Press stop to cancel it."
        if st is S.MUTED:
            return "Jarvis is muted on the PC."
        if st not in (S.IDLE, S.LISTENING, S.FOLLOWUP, S.THINKING, S.SPEAKING):
            return "Jarvis is still starting up."
        if pcm.size < 16000 * 0.25:
            return "That was too short to hear anything."
        self._recording, self._frames, self._ptt_held = False, [], False
        self._power_pending = None
        self.dispatch(T.TYPED, source="phone")  # like a typed request: whatever was going on stops
        tid = uuid.uuid4().hex[:8]
        self._turn_id = tid
        self._phone_turns[tid] = link
        self._turn = asyncio.ensure_future(self._run_turn(tid, pcm, "phone", time.perf_counter()))
        return None

    def phone_answer(self, yes: bool, link) -> str | None:
        """The phone's Yes / Cancel, for a confirm its own turn asked. Returns why not, or None."""
        if self.state is S.CONFIRMING and self._phone_turn() is link and self._confirm_waiter is not None \
                and not self._confirm_waiter.done():
            self._confirm_waiter.set_result(("button", yes))
            return None
        if self.state is S.CONFIRMING:
            return "That question is waiting for an answer on the PC."
        return "There's no question waiting for an answer."

    def phone_owns(self, turn_id, link) -> bool:
        """Whether this phone started that turn (so its confirm is the phone's to answer)."""
        return turn_id is not None and self._phone_turns.get(turn_id) is link

    def phone_gone(self, link) -> None:
        """A phone disconnected: its turn's speech has nowhere to go, and its confirm is a no."""
        for tid, l in list(self._phone_turns.items()):
            if l is link:
                p = self._remote_players.get(tid)
                if p is not None:
                    p.stop()
                if tid == self._turn_id and self.state is S.CONFIRMING and self._confirm_waiter is not None \
                        and not self._confirm_waiter.done():
                    self._confirm_waiter.set_result(("button", False))

    def _log_turn(self, tid, origin, text, reply, status, timer, **extra) -> None:
        log.info("turn", extra={"turn_id": tid, "origin": origin, "transcript": text,
                                "reply": reply, "status": status, "latency_ms": timer.durations(),
                                "stt": getattr(self.stt, "last_engine", ""),
                                "speech_level": getattr(self.stt, "last_level", 0), **extra})
        self.emit("turn_done", tid, status=status, latency_ms=timer.durations())

    # ---------- tier 0 ----------
    def _action(self, tid, text, tool, args, result, detail, tainted, origin, web=None) -> None:
        log_action(tid, text, tool, args, result, detail, tainted, origin)
        self.emit("action", tid, tool=tool, result=result, detail=detail, **({"web": web} if web else {}))

    async def _run_fast(self, tid: str, text: str, intent: FastIntent, origin: str,
                        on_slow: Callable[[], None] | None = None, may_pass: bool = False) -> str | None:
        """A grammar hit: validate, gate, run. No LLM. Returns the line to speak. may_pass: None when
        Wikipedia hasn't got it, so the model can search the web instead."""
        a = self.cfg.brain.address
        if origin == "phone":
            intent = self._phone_intent(intent)
            if isinstance(intent, str):
                return intent
        try:
            args = self.registry.validate(intent.tool, intent.args)
        except ToolArgError as e:
            log.warning("fast path tool unavailable", extra={"tool": intent.tool, "error": e.message})
            return f"I can't do that yet, {a}."
        decision = check(intent.tool, args, TurnContext(origin), self.policy, self.allowlist, a)
        if isinstance(decision, NeedConfirm) and self.registry.get(intent.tool).prepare is not None:
            decision = Deny("needs its own readback; ask in a sentence")  # installs and MCP go through the agent
        if isinstance(decision, Deny):
            self._action(tid, text, intent.tool, args, "denied", decision.reason, False, origin)
            return f"I'm not allowed to do that, {a}."
        if isinstance(decision, NeedConfirm) and not await self._confirm(decision.readback):
            self._action(tid, text, intent.tool, args, "declined", "", False, origin)
            return f"Cancelled, {a}."
        run = asyncio.ensure_future(self.registry.get(intent.tool).run(args))
        try:
            if on_slow is not None:
                done, _ = await asyncio.wait({run}, timeout=HOLD_S)
                if not done:
                    on_slow()  # "One moment, sir.": the camera, a download or an app is taking its time
            res = await run
        except asyncio.CancelledError:
            run.cancel()
            raise
        except Exception as e:
            log.exception("tool crashed", extra={"tool": intent.tool})
            self._action(tid, text, intent.tool, args, "failed", type(e).__name__, False, origin)
            return f"That didn't work, {a}."
        self._action(tid, text, intent.tool, args, "ok" if res.ok else "failed", res.say, False, origin, web=res.web)
        if may_pass and res.data.get("not_found"):
            return None
        # keep the exchange in memory so "a bit louder" after "volume 40" has context
        self.memory.add({"role": "user", "content": text})
        said = res.say or "Done."
        if self.registry.get(intent.tool).untrusted_output:
            # headlines etc. are outside text: the next turn's model sees them as data, never as orders
            said = wrap_untrusted(intent.tool, said)
        self.memory.add({"role": "assistant", "content": said})
        if res.ok and res.say and not self.hushed and intent.tool in QUIP_AFTER and not res.say.rstrip().endswith("?"):
            quip = self.manner.aside()  # not kept in memory: the model would copy it
            return f"{res.say} {quip}" if quip else res.say
        return res.say

    # ---------- settings window ----------
    def set_audio_devices(self, input_device: str | None, output_device: str | None) -> None:
        """Loop thread. The mic reopens at once; the speaker from the next reply."""
        self.mic.switch(input_device)
        self.player.switch(output_device)

    # ---------- voice ----------
    def set_speed(self, speed: float, save: bool = True) -> float:
        """Loop thread. 0.5 (slow) .. 2.0 (fast). Takes effect from the next sentence."""
        speed = round(max(0.5, min(2.0, speed)), 2)
        self.speed = speed
        self._voiced.clear()  # made at the old speed
        if self.tts is not None and hasattr(self.tts, "set_speed"):
            self.tts.set_speed(speed)
            asyncio.ensure_future(self._rerender_acks())
        if save:
            self._save("tts", {"speed": speed})
        return speed

    async def _rerender_acks(self) -> None:
        tts = self.tts
        self._ack = await self._loop.run_in_executor(None, lambda: [tts.synthesize(p) for p in self._ack_lines()])
        await self._loop.run_in_executor(None, self._load_holds)

    def set_manner(self, key: str, level: int, save: bool = True) -> None:
        """Loop thread. One of the "how he talks" sliders: heard from the next reply."""
        setattr(self.cfg.brain, key, level)
        if key == "sir" and self.tts is not None:
            asyncio.ensure_future(self._rerender_acks())
        if save:
            self._save("brain", {key: level})

    def set_speak(self, on: bool, save: bool = True) -> None:
        """Loop thread. False: answers on screen only."""
        self.speak = bool(on)
        if on:
            self.hushed = False
        if save:
            self._save("tts", {"speak": self.speak})

    def hush(self, on: bool | None) -> bool:
        """'Mute yourself': no voice on this PC, everything else keeps its sound. Alarms, questions that need your
        yes and the battery about to die are still said. Never saved, so a restart always brings the voice back."""
        self.hushed = not self.hushed if on is None else on
        if not self.hushed and not self.speak:
            self.set_speak(True)  # it was off in Settings: "talk to me again" means it
        return self.hushed

    def set_spotify_control(self, control: str, save: bool = True) -> None:
        """Loop thread. spicetify / web / search."""
        if control not in ("spicetify", "web", "search"):
            return
        self.spotify_control = control
        if save:
            self._save("spotify", {"control": control})

    def install_spotify_extension(self) -> str:
        """Any thread (blocking: it runs spicetify, which restarts Spotify). Returns what to show."""
        from jammyvoice.tools.spicetify import SpicetifyError, enable_in_spotify, write_extension

        if self.spotify_link is None:
            return "The Spotify link is off in this build."
        try:
            write_extension(self.spotify_link.token, self.spotify_link.port)
            enable_in_spotify()
        except SpicetifyError as e:
            log.warning("spotify extension install failed", extra={"error": e.message})
            return f"Couldn't install it: {e.message}"
        except Exception:  # noqa: BLE001
            log.warning("spotify extension install failed", exc_info=True)
            return "Couldn't install it. See the log."
        log.info("spotify extension installed")
        return "Installed. Spotify restarted with JammyVoice in it."

    def _route(self, text: str) -> tuple[str, Route]:
        """What you taught me first ("Sean" -> Chon), then your shortcuts ("Minecraft Bedrock" ->
        "open OderSo launcher"), once, then the router. The kill phrase is never reinterpreted."""
        if self.tutor.active and " ".join(words(strip_wake(text))) in TUTOR_NEXT:
            return text, Route(0, FastIntent("tutorial_next", {}), "tutorial")
        if is_kill(text):
            return text, route(text, self.cfg.brain, self.aliases, self._routines)
        if self.arcade.active and is_game_control(text):  # "skip", "hint", "stop the game": the game's, not Spotify's
            return text, Route(0, FastIntent("game_answer", {"text": text[:200]}), "game")
        made_before, self._lex_made = self._lex_made, []
        taught = parse_teaching(strip_wake(text))
        if taught is not None:
            got = self._teach(text, taught, made_before)
            if got is not None:
                return got
        for h in made_before:  # you let it stand: a little more sure next time
            self.lexicon.confirm(h)
        heard, hints = text, []
        text, made, hints = self.lexicon.apply(text)
        if made:
            log.info("understood", extra={"heard": heard, "understood": text,
                                          "corrections": [[m.entry.heard, m.entry.meant, m.confidence] for m in made]})
            self._lex_made = [m.entry.heard for m in made]
        self._last_heard = heard
        self._said = heard  # what was really said: a shortcut's stored text never counts as naming a site
        sc = self.shortcuts.expand(text) if self.shortcuts is not None else None
        if sc is not None:
            log.info("shortcut", extra={"phrase": sc.phrase, "does": sc.does})
            text = sc.does
            steps = self._steps(text)
            if len(steps) > 1:
                return text, Route(0, FastIntent("_steps", {"steps": steps}), "shortcut")
        r = route(text, self.cfg.brain, self.aliases, self._routines)
        if r.tier in (1, 2) and not self.arcade.active and len(steps := self._steps(text)) > 1 and all(
                (x := route(s, self.cfg.brain, self.aliases, self._routines)).tier == 0 and isinstance(x.intent, FastIntent)
                for s in steps):  # "open netflix and mute yourself": every part is plain, so no model has to be trusted
            return text, Route(0, FastIntent("_steps", {"steps": steps}), "several things")
        if self.arcade.active and (r.tier in (1, 2) or getattr(r.intent, "tool", "") == "calculate"):  # a game is on: what you say is your answer
            return text, Route(0, FastIntent("game_answer", {"text": text[:200]}), "game")
        if r.intent is not None and getattr(r.intent, "tool", "") == "game_again" and self.arcade.last is None:
            return text, Route(1, reason="no game to replay")  # "play that again" about a song
        if hints and r.tier in (1, 2):  # not sure enough to change your words: let the model weigh it
            text += " [" + "; ".join(f'"{h.entry.heard}" may mean "{h.entry.meant}"' for h in hints) + "]"
        return text, r

    def _teach(self, text: str, t, made_before: list[str]) -> tuple[str, Route] | None:
        """'When I say Sean about music I mean Chon' / 'I meant Chon'. None: not a teaching after all."""
        a = self.cfg.brain.address
        if t.kind == "teach":
            try:
                e = self.lexicon.teach(t.heard, t.meant, t.category)
            except LexRefused as x:
                line = f"{x.message}, {a}."
            else:
                about = " and we're talking music" if e.category == "music" else ""
                line = f"Very good, {a}. When you say {e.heard}{about}, I'll take it you mean {e.meant}."
                log.info("taught", extra={"heard": e.heard, "meant": e.meant, "category": e.category})
            return text, Route(0, FastIntent("_say", {"text": line}), "learning")
        # "I meant Chon": which words of the last request should have been Chon?
        for h in made_before:  # what I changed last time was wrong
            self.lexicon.doubt(h)
        if not self._last_heard:
            return None
        span = closest_span(strip_wake(self._last_heard), t.meant)
        if span is None:
            return None  # nothing to swap: the model can take it from the conversation
        try:
            e = self.lexicon.correct(span, t.meant, "music" if is_music(self._last_heard) else "general")
        except LexRefused:
            return None
        log.info("corrected", extra={"heard": span, "meant": t.meant, "learned": e is not None,
                                     "confidence": e.confidence if e else None})
        fixed = re.sub(rf"(?<![A-Za-z0-9']){re.escape(span)}(?![A-Za-z0-9'])", t.meant, self._last_heard,
                       flags=re.I)
        again, r = self._route(fixed)  # the corrected request runs like any other, through the same gate
        return again, replace(r, preface=f"Ah, {t.meant}. My apologies, {a}.")

    def _register_fun(self) -> None:
        """After Hours: the DJ, Music Roulette and the arcade."""
        from jammyvoice.arcade.games import Arcade
        from jammyvoice.music.dj import DJ
        from jammyvoice.music.port import MusicPort
        from jammyvoice.music.taste import Taste
        from jammyvoice.tools.fun import register_fun

        a = self.cfg.brain.address
        self.taste = Taste(self.root / "data" / "taste.json" if self.root is not None else None)
        voice = self.manner
        port = MusicPort(self.registry)
        self.dj = DJ(self._ask_fast, port, self.taste, voice)
        self.arcade = Arcade(self._ask_fast, port, self.taste, voice)
        register_fun(self.registry, self.dj, self.arcade, self.taste, a)

    def _register_visualize(self) -> None:
        from pathlib import Path as _P

        from jammyvoice.music.dj import parse_json
        from jammyvoice.tools import visualize as V

        a = self.cfg.brain.address
        root = _P(self.cfg.visualize.vault).expanduser() if self.cfg.visualize.vault else \
            _P.home() / "Documents" / "Jarvis"
        self.vault = V.Vault(root, plugins=self.root / "models" / "obsidian" if self.root is not None else None)
        self.obsidian_config = None  # None = Obsidian's own list (tests point it elsewhere)

        def last_exchange() -> tuple[str, str]:
            """Your last question and my answer, skipping the "visualize" request itself."""
            msgs = [m for m in self.memory.window() if m.get("role") in ("user", "assistant")
                    and isinstance(m.get("content"), str)]
            asked = said = ""
            for m in reversed(msgs):
                text = m["content"]
                if m["role"] == "assistant" and not said:
                    said = text
                elif m["role"] == "user" and said and not re.search(r"\bvisuali[sz]e", text, re.I):
                    asked = text
                    break
            return asked, said

        async def visualize(x: A.Visualize) -> ToolResult:
            if x.material:
                asked = " ".join(x.material.split())[:200]
                material = f"Visualise what the user told you, keeping every fact they gave: {x.material}"
            elif x.topic:
                asked, material = x.topic, f"Explain and visualise: {x.topic}"
            else:
                asked, said = last_exchange()
                if not said:
                    return ToolResult(False, {}, f"There's nothing to visualise yet, {a}. Ask me something "
                                      "first, or say visualize and a topic.")
                material = f"Question: {asked}\nAnswer: {said}"
            plan = None
            for _ in range(2):  # the fast model now and then garbles its JSON: one more go
                try:
                    plan = parse_json(await self._ask_fast(V.VIS_SYSTEM, material[:6000], 1100))
                except Exception:  # noqa: BLE001
                    log.warning("visualize: the model didn't answer", exc_info=True)
                if isinstance(plan, dict) and (plan.get("diagram") or plan.get("points")):
                    break
                plan = None
            if plan is None:
                return ToolResult(False, {}, f"I'm afraid I couldn't draw that up just now, {a}. Do try again.")
            from jammyvoice.tools import knowledge as K

            vault = self.vault
            chk, judged = None, None
            try:  # one note per thing: what does the vault already have that this might duplicate?
                chk = await self._loop.run_in_executor(None, vault.check, plan)
                if chk.needs_judging:
                    judged = K.verdict(parse_json(await self._ask_fast(K.JUDGE_SYSTEM, chk.prompt(plan), 700)), chk)
            except (OSError, ValueError):
                log.warning("visualize: couldn't check the vault for duplicates", exc_info=True)
            except Exception:  # noqa: BLE001 - no judgement: only exact name matches are merged
                log.warning("visualize: the duplicate check didn't answer", exc_info=True)
            try:
                drawn = await self._loop.run_in_executor(None, vault.draw, plan, asked or x.topic, chk, judged)
                registered = await self._loop.run_in_executor(None, V.register, vault.root, self.obsidian_config)
            except (OSError, ValueError):
                log.warning("visualize: couldn't write the vault", exc_info=True)
                return ToolResult(False, {}, f"I couldn't write to the Jarvis vault, {a}.")
            log.info("visualized", extra={"concepts": len(drawn.concepts), "vault": registered, **(drawn.stats or {})})
            if registered == "no-obsidian":
                await self._platform_thread(self._platform.launch, str(drawn.path))
                return ToolResult(True, {"note": str(drawn.path)}, f"I've written it up, {a}, but Obsidian "
                                  "doesn't seem to be installed, so it opens as a plain note.")
            await self._platform_thread(self._platform.launch, vault.uri(drawn.path))
            ideas = ", ".join(drawn.concepts[:3])
            if drawn.merged_into:
                line = f"You already have a note on that, {a}: I've added what's new to {drawn.merged_into}."
            else:
                line = f"Drawn up in Obsidian, {a}: {drawn.title}" + (f", with {ideas} and more." if ideas else ".")
            n = (drawn.stats or {}).get("contradictions", 0)
            if n:
                line += (" One thing disagrees" if n == 1 else f" {n} things disagree") + \
                    " with what's written there; it's in your Review Queue to settle."
            if drawn.new_vault:
                line += " Press Control G there to see the whole map glow."
            if registered == "added":
                line += " If Obsidian says it can't find the vault, close it and ask me again."
            return ToolResult(True, {"note": str(drawn.path), "title": drawn.title, "ideas": drawn.concepts},
                              line, show=str(drawn.path))

        self.registry.register(Tool(
            "visualize", "Draw up an explanation as linked notes with a diagram in the user's Obsidian vault "
            "'Jarvis' and open it ('visualize', 'visualize that', 'visualise photosynthesis'). Empty topic = "
            "what you just explained.", A.Visualize, visualize))

        async def knowledge_view(x: A.KnowledgeView) -> ToolResult:
            pid = V.UNIVERSE_ID if x.view == "universe" else V.GRAPH_3D_ID
            name = "the knowledge universe" if x.view == "universe" else "the hologram"
            try:
                await self._loop.run_in_executor(None, self.vault.ensure)
                registered = await self._loop.run_in_executor(None, V.register, self.vault.root,
                                                              self.obsidian_config)
            except OSError:
                log.warning("knowledge_view: couldn't set up the vault", exc_info=True)
                return ToolResult(False, {}, f"I couldn't get the Jarvis vault ready, {a}.")
            if registered == "no-obsidian":
                return ToolResult(False, {}, f"Obsidian doesn't seem to be installed, {a}.")
            if not self.vault.has(pid):
                return ToolResult(False, {}, f"I don't have {name} to hand, {a}. Its plugin isn't in models.")
            await self._platform_thread(self._platform.launch, self.vault.view_uri(x.view))
            line = f"Bringing up {name}, {a}." if x.view == "hologram" else \
                f"Bringing up the knowledge universe, {a}. Every star is something we've talked through."
            if registered == "added":
                line += " If Obsidian says it can't find the vault, close it and ask me again."
            return ToolResult(True, {"view": x.view}, line)

        self.registry.register(Tool(
            "knowledge_view", "Open a 3D view of everything in the Jarvis vault: 'universe' (the animated "
            "knowledge universe, an abstract art piece; 'bring up the knowledge universe') or 'hologram' "
            "(the cyan 3D graph).", A.KnowledgeView, knowledge_view))

    def _register_cad(self) -> None:
        """3D models: the senior model writes OpenSCAD, the user's OpenSCAD renders it to STL and shows it."""
        from jammyvoice.tools import cad as C

        a = self.cfg.brain.address
        folder = Path(self.cfg.cad.folder).expanduser() if self.cfg.cad.folder else \
            Path.home() / "Documents" / "Jarvis 3D"
        self.cad = C.Cad(folder, self.cfg.cad.openscad, machina=self.cfg.cad.machina)

        def blocking(fn, *args):
            return self._loop.run_in_executor(None, fn, *args)

        def heard_too(text: str) -> str:
            """The user's own words as well: the tool's argument is the model's paraphrase, which can lose a size."""
            heard = " ".join((self._last_heard or "").split())
            if heard and heard.lower() not in text.lower():
                return f"{text}\nThe user's words: {heard}"
            return text

        def early(line: str) -> None:
            if self._say_line is not None:  # spoken while the model works; not waited for
                asyncio.ensure_future(self._say_line(line))

        async def design(system: str, request: str, fallback_title: str, old: Path | None) -> ToolResult:
            cad = self.cad
            if cad.exes() is None:
                return ToolResult(False, {"error": "no OpenSCAD"},
                                  f"I can't find OpenSCAD on this PC, {a}. Once it's installed I can make models.")
            early(f"Designing it now, {a}. Big models can take a few minutes.")
            ask, path, done = request, None, None
            usable: tuple[str, C.Rendered, int] | None = None  # rendered, but with pieces hanging in the air
            floats = 0
            try:
                was = await blocking(C.floating_pieces, old.with_suffix(".stl")) if old is not None else 0
                for attempt in range(3):  # more goes with OpenSCAD's errors when it doesn't render or join up
                    try:
                        reply = await self._ask_senior(system, ask, C.MAX_TOKENS)
                    except Exception:  # noqa: BLE001
                        log.warning("model_3d: the model didn't answer", exc_info=True)
                        break
                    code = C.extract_code(reply)
                    if C.cut_off(reply):  # half a file only ever fails to parse: ask for a shorter one
                        log.info("model_3d: try failed", extra={"attempt": attempt + 1, "problem": "cut off",
                                                                "chars": len(reply)})
                        ask = f"{request}\n\nYour last reply failed: {C.CUT_OFF}."
                        continue
                    problem = C.problem_with(code)
                    if problem is None:
                        try:
                            if path is None:
                                path = await blocking(cad.save, C.title_of(code, fallback_title), code)
                            else:
                                await blocking(cad.rewrite, path, code)
                        except (OSError, ValueError):
                            log.warning("model_3d: couldn't write the file", exc_info=True)
                            return ToolResult(False, {}, f"I couldn't save the model in {cad.folder.name}, {a}.")
                        done = await blocking(cad.render, path)
                        if done.ok:
                            floats = await blocking(C.floating_pieces, done.stl)
                            if floats <= was:
                                break
                            if usable is None or floats < usable[2]:
                                usable = (code, done, floats)
                            problem = (f"it renders, but {floats} piece(s) float in the air, joined to nothing. Work "
                                       "out the heights again so each shape sinks into the one below it")
                        else:
                            problem = done.errors
                    log.info("model_3d: try failed", extra={"attempt": attempt + 1, "problem": problem[:300]})
                    ask = (f"{request}\n\nYour last code failed: {problem}\nThe code was:\n```openscad\n{code}\n```\n"
                           "Fix it and reply with the whole file again.")
                if usable is not None and not (done.ok and floats <= usable[2]):
                    # out of goes: back to the best that did render, and he says what's wrong with it
                    await blocking(cad.rewrite, path, usable[0])
                    done, floats = await blocking(cad.render, path), usable[2]
            except asyncio.CancelledError:  # "stop" or a barge-in: end the render, leave no half-made model
                cad.stop()  # not awaited: a second cancel mustn't leave the render running
                if path is not None:
                    cad.discard(path)
                raise
            if done is None or not done.ok:
                if path is not None:
                    await blocking(cad.discard, path)  # a broken file would be "the last model" next time
                return ToolResult(False, {"error": (done.errors if done else "no answer")[:300]},
                                  f"I'm afraid that one wouldn't come out, {a}. Try describing it a little "
                                  "differently.")
            try:
                app = await blocking(cad.open, path)
                opened = f" It's open in {app}." if app else f" It's in {cad.folder.name}."
            except OSError:
                log.warning("model_3d: couldn't open the model", exc_info=True)
                opened = f" It's in {cad.folder.name}."
            size = C.say_size(done.size)
            title = path.stem
            log.info("model_3d", extra={"scad": path.name, "size_mm": [round(v, 2) for v in done.size],
                                        "edit": old is not None})
            said = re.sub(r"\s*\(\d+\)$", "", title).lower()  # "Cable Clip (2)" is still the cable clip
            line = (f"Done, {a}: the {said} is now {size}.{opened}" if old is not None
                    else f"Here's your {said}, {a}: {size}.{opened}")
            if floats > was:
                line += " I'm afraid part of it isn't joined on properly. Ask me to try again before you print it."
            return ToolResult(True, {"title": title, "scad": str(path), "stl": str(done.stl),
                                     "size_mm": [round(v, 2) for v in done.size]}, line, show=str(done.stl))

        async def model_3d(x: A.Model3D) -> ToolResult:
            return await design(C.SCAD_SYSTEM, f"Make this part: {heard_too(x.description)}",
                                " ".join(x.description.split()[:5]), None)

        async def model_3d_edit(x: A.Model3DEdit) -> ToolResult:
            if x.model.strip():
                old = await blocking(self.cad.named, x.model)
                if old is None:
                    return ToolResult(False, {}, f"I can't find a model called {x.model} in {self.cad.folder.name}, {a}.")
            else:
                old = await blocking(self.cad.last)
            if old is None:
                return ToolResult(False, {}, f"There's no 3D model to change yet, {a}. Ask me to make one first.")
            try:
                current = (await blocking(old.read_text, "utf-8"))[:C.MAX_CODE]
            except (OSError, UnicodeDecodeError):
                return ToolResult(False, {}, f"I couldn't read {old.stem}, {a}.")
            request = (f"The current file, {old.name}:\n```openscad\n{current}\n```\n\n"
                       f"The change: {heard_too(x.change)}")
            return await design(C.EDIT_SYSTEM, request, old.stem, old)

        self.registry.register(Tool(
            "model_3d", "Design a 3D-printable part and show it: writes an OpenSCAD model, renders it to STL and "
            "opens it in MACHINA, the parts workshop (or OpenSCAD) ('make this: a 40 mm cable clip for a 6 mm "
            "cable', 'make me a 3D model of a phone stand', 'design a case for these parts'). Put every size and "
            "part the user gave in the description; if the parts are on their screen, call look_at_screen first "
            "and pass on what it saw. Never write OpenSCAD code yourself or with create_file: this tool has it "
            "written.", A.Model3D, model_3d))
        self.registry.register(Tool(
            "model_3d_edit", "Change a 3D model in the user's Jarvis 3D folder (Documents/Jarvis 3D): the last one made, "
            "or one they name ('make it 10 mm taller', 'make the hole bigger', 'label each part of the smart glasses'). "
            "Saves it as a new version and shows it in MACHINA. A request that starts 'Change my 3D model \"<name>\":' "
            "comes from MACHINA: pass <name> as model. It finds and reads the file itself: never use find_files or "
            "read_file for it.", A.Model3DEdit, model_3d_edit))

    def _register_lab(self) -> None:
        """Simulations: the senior model writes them, a sandbox runs them, PRISM shows them."""
        from jammyvoice.lab.lab import Lab

        folder = Path(self.cfg.lab.folder).expanduser() if self.cfg.lab.folder else \
            Path.home() / "Documents" / "Jarvis Lab"
        self._register_lab_with(Lab(folder, prism=self.cfg.lab.prism))

    def _register_lab_with(self, lab) -> None:
        from jammyvoice.lab.tool import register_lab

        self.lab = lab

        def blocking(fn, *args):
            return self._loop.run_in_executor(None, fn, *args)

        def heard_too(text: str) -> str:
            heard = " ".join((self._last_heard or "").split())
            return f"{text}\nThe user's words: {heard}" if heard and heard.lower() not in text.lower() else text

        def early(line: str) -> None:
            if self._say_line is not None:
                asyncio.ensure_future(self._say_line(line))

        register_lab(self.registry, self.lab, self.cfg.brain.address,
                     lambda system, user, n: self._ask_senior(system, user, n), heard_too, early, blocking)

    async def _ask_senior(self, system: str, user: str, max_tokens: int = 3000) -> str:
        """One long answer from the senior model (the fast one if it fails), for work like 3D models.
        Never sees tools."""
        from jammyvoice.brain.client import TextDelta
        from jammyvoice.brain.prompts import request_options

        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user[:60000]}]
        for tier in (2, 1):
            slot = self.agent.models[tier]
            extra = request_options(slot.cfg, False).get("extra_body")
            out = ""
            try:
                async for d in self.client.stream_chat(slot.id, msgs, extra_body=extra, max_tokens=max_tokens,
                                                       read_timeout=90.0 if tier == 2 else 30.0):
                    if isinstance(d, TextDelta):
                        out += d.text
            except Exception:  # noqa: BLE001
                if tier == 1:
                    raise
                log.warning("senior model failed; asking the fast one", exc_info=True)
                continue
            if out.strip() or tier == 1:
                return out
        return ""

    def _register_phone(self) -> None:
        a = self.cfg.brain.address

        async def phone_spotify(link, query: str, kind: str) -> ToolResult:
            """Spotify will take orders from the PC: find the song with your account and start it on the
            iPhone's Spotify. If Spotify isn't running there, the phone opens it first."""
            from jammyvoice.tools.spotify import SpotifyError, phone_device

            sp = self.spotify
            if sp is None or not sp.connected:
                return ToolResult(False, {"why": "Spotify isn't connected"},
                                  f"Spotify isn't connected on the PC yet, {a}. In my Settings, under Spotify, "
                                  "paste the client ID and press Connect.")
            loop = asyncio.get_running_loop()

            def wake() -> None:  # on the executor thread: ask the phone to open Spotify, and wait
                ask = link.ask({"action": "open_music", "query": "Spotify", "kind": "app"}, timeout=10)
                try:
                    asyncio.run_coroutine_threadsafe(ask, loop).result(12)
                except Exception:  # noqa: BLE001 -- then there's still no device, and that is said
                    pass

            what = {"artist": "artist", "album": "album", "playlist": "playlist", "liked": "liked"}.get(kind, "track")
            try:
                label = await loop.run_in_executor(None, lambda: sp.play(
                    query, what, wake=wake, pick=phone_device(link.name), wait_s=12,
                    nowhere="Spotify didn't show up on your phone"))
            except SpotifyError as e:
                return ToolResult(False, {"why": e.message}, f"I couldn't play that on your phone, {a}: {e.message}.")
            return ToolResult(True, {"app": "Spotify", "query": label, "playing": True},
                              f"Playing {label} on Spotify, {a}.")

        async def phone_open_music(x: A.PhoneOpenMusic) -> ToolResult:
            link = self._phone_turn()
            if link is None:
                return ToolResult(False, {}, f"That opens music on your phone, {a}. Ask me from Jammy Mobile.")
            query = _phone_query(x.query) if x.kind != "app" else x.query
            if link.music == "spotify" and x.kind != "app":
                return await phone_spotify(link, query, x.kind)
            # long enough for an iOS Shortcut to run and hand back to Jammy (Amazon Music auto-play)
            res = await link.ask({"action": "open_music", "query": query, "kind": x.kind}, timeout=30)
            if not res.get("ok"):
                why = res.get("detail") or "it didn't work"
                return ToolResult(False, {"why": why}, f"I couldn't play that on your phone, {a}: {why}")
            app = res.get("detail") or "your music app"
            if x.kind == "app":
                return ToolResult(True, {"app": app}, f"I've opened {app} on your phone, {a}.")
            if res.get("playing"):  # the phone's shortcut reported that the music app played it
                return ToolResult(True, {"app": app, "query": query, "playing": True},
                                  f"Playing {query} on {app}, {a}.")
            hint = {"off": " To have me play songs myself, set Jammy's Settings to \"Play it\".",
                    "unsupported": ""}.get(res.get("autoplay"),
                                           " Your Jammy app is out of date: install the latest and I can "
                                           "play songs for you.")
            return ToolResult(True, {"app": app, "query": query},
                              f"I've opened {query} in {app}, {a}. Tap play when you're ready.{hint}")

        async def pair_phone(_: A.NoArgs) -> ToolResult:
            if self._phone_turn() is not None:
                return ToolResult(False, {}, f"A phone can only be paired from the PC itself, {a}.")
            if self.phones is None:
                return ToolResult(False, {}, f"Phone pairing isn't available right now, {a}.")
            code = self.phones.new_code()
            # on the PC's screen only: never in the spoken reply, the log, or the conversation sent to the model
            self.emit("show", self._turn_id, text=f"Jammy Mobile pairing code: {code}  (for 5 minutes)")
            return ToolResult(True, {"minutes": 5}, f"The pairing code is on the PC's screen, {a}. "
                              "Type it into Jammy within five minutes.")

        async def phones_forget(_: A.NoArgs) -> ToolResult:
            if self.phones is None:
                return ToolResult(False, {}, f"There are no phones to forget, {a}.")
            n = self.phones.forget_all()
            if self.on_forget_phones is not None:
                self.on_forget_phones()
            return ToolResult(True, {"forgotten": n}, f"Done, {a}. " + (
                f"I've forgotten {n} phone{'s' if n != 1 else ''}; they'll need pairing again." if n
                else "There weren't any paired phones."))

        self.registry.register(Tool(
            "phone_open_music", "On the user's phone (only when they're talking to you from Jammy Mobile): play or open "
            "an artist, song, album or search in their music app (Spotify, Amazon Music or YouTube Music), or with kind "
            "\"app\" just open the music app. You can't pause, skip or see what's playing on the phone.", A.PhoneOpenMusic, phone_open_music))
        self.registry.register(Tool(
            "pair_phone", "Show a 6-digit code to pair the user's phone with Jammy Mobile ('pair my phone').",
            A.NoArgs, pair_phone))
        self.registry.register(Tool(
            "phones_forget", "Unpair every phone from Jammy Mobile ('forget my phones').", A.NoArgs, phones_forget))

    def _phone_intent(self, intent):
        """A fast-path hit from the phone: music means the phone's music app, never the laptop's Spotify.
        Returns the intent to run, or a line to say instead."""
        a = self.cfg.brain.address
        t, args = intent.tool, intent.args
        if t in ("spotify_play", "spotify_queue"):
            kind = {"artist": "artist", "album": "album", "playlist": "playlist", "track": "song",
                    "liked": "liked"}.get(
                args.get("kind"), "search")
            return FastIntent("phone_open_music", {"query": args.get("query", ""), "kind": kind})
        if t == "dj_play":
            mood = (args.get("mood") or "").strip()
            return FastIntent("phone_open_music", {"query": f"{mood} music" if mood else "music for you",
                                                   "kind": "search"})
        if t in ("media", "spotify_now_playing", "spotify_like", "spotify_shuffle", "dj_why"):
            return (f"I can't control or see the music on your phone, {a}. Your headphone buttons and the "
                    "lock screen can pause and skip it.")
        return intent

    async def _ask_fast(self, system: str, user: str, max_tokens: int = 400) -> str:
        """One quick answer from the fast model, for the DJ and the games. Never sees tools."""
        from jammyvoice.brain.client import TextDelta
        from jammyvoice.brain.prompts import request_options

        slot = self.agent.models[1]
        extra = request_options(slot.cfg, False).get("extra_body")
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user[:4000]}]
        out = ""
        async for d in self.client.stream_chat(slot.id, msgs, extra_body=extra, max_tokens=max_tokens):
            if isinstance(d, TextDelta):
                out += d.text
        return out

    def _register_learning(self) -> None:
        a = self.cfg.brain.address

        async def listing(_: A.NoArgs) -> ToolResult:
            es = self.lexicon.entries
            if not es:
                return ToolResult(True, {"count": 0}, f"I haven't learned anything yet, {a}. Tell me, say, "
                                  "'when I say Sean about music, I mean Chon'.")
            items = [f"{e.heard} means {e.meant}" + (" in music" if e.category == "music" else "") for e in es]
            data = {"count": len(es), "entries": [
                {"heard": e.heard, "meant": e.meant, "category": e.category, "confidence": e.confidence,
                 "confirmations": e.confirmations, "taught": e.explicit} for e in es[:30]]}
            first = "; ".join(items[:3]) + (f"; and {len(items) - 3} more" if len(items) > 3 else "")
            return ToolResult(True, data, f"I've learned {len(es)}, {a}: {first}.", show="\n".join(items))

        async def forgetting(x: A.LearnedForget) -> ToolResult:
            gone = self.lexicon.forget(x.word)
            if not gone:
                return ToolResult(False, {}, f"I haven't learned anything about {x.word}, {a}.")
            return ToolResult(True, {"forgot": [e.heard for e in gone]},
                              f"Forgotten. {gone[0].heard} means {gone[0].heard} again, {a}.")

        async def clearing(_: A.NoArgs) -> ToolResult:
            n = self.lexicon.clear()
            return ToolResult(True, {"forgot": n}, f"Done, {a}. I've forgotten all {n} of them." if n
                              else f"There was nothing to forget, {a}.")

        for tool in [
            Tool("learned_list", "List what I've learned the user means by words I mishear ('Sean' -> Chon).",
                 A.NoArgs, listing),
            Tool("learned_forget", "Stop reinterpreting one word I learned (the user says it's wrong).",
                 A.LearnedForget, forgetting),
            Tool("learned_clear", "Forget everything learned about what the user means by misheard words.",
                 A.NoArgs, clearing, readback=lambda _: f"Forget everything I've learned about how you speak, {a}?"),
        ]:
            self.registry.register(tool)

    async def _shortcut_problem(self, does: str) -> str | None:
        """Will this shortcut work? Each step on its own: an app it opens must exist, or be a website I know.
        Anything else the router or model handles."""
        for step in self._steps(does):
            r = route(step, self.cfg.brain, self.aliases, self._routines)
            if isinstance(r.intent, KillIntent):
                return f"\"{step}\" is how you stop me, so it can't be part of a shortcut"
            m = re.fullmatch(r"(?:open|launch|start|run|load)(?: up)? (.+)", normalise(step))
            if r.tier != 0 and m and not self._opens(m.group(1)):
                return f"I can't find an app or website called {m.group(1)}"
        return None

    def _opens(self, name: str) -> bool:
        return name in self.aliases or site_url(name) is not None

    def _steps(self, does: str) -> list[str]:
        from jammyvoice.tools.shortcuts import split_steps

        return split_steps(does, self._opens)

    async def _notice_fact(self, text: str) -> str | None:
        """Ask the fast model whether the user's own words hold a lasting fact; save it if so.
        Only ever the user's transcript, never tool or web text. Returns the note kept."""
        from jammyvoice.brain.client import TextDelta
        from jammyvoice.brain.prompts import request_options
        from jammyvoice.tools.longmemory import MemoryRefused

        slot = self.agent.models[1]
        extra = request_options(slot.cfg, False).get("extra_body")
        msgs = [{"role": "system", "content": NOTICE_PROMPT}, {"role": "user", "content": text[:500]}]
        out = ""
        try:
            async for d in self.client.stream_chat(slot.id, msgs, extra_body=extra, max_tokens=80):
                if isinstance(d, TextDelta):
                    out += d.text
        except Exception:  # noqa: BLE001 -- a missed note is fine; a crashed turn isn't
            log.info("fact check failed", exc_info=True)
            return None
        m = re.search(r"\{.*\}", out, re.S)
        try:
            fact = json.loads(m.group())["fact"] if m else None
        except (ValueError, KeyError, TypeError):
            return None
        if not isinstance(fact, str) or not fact.strip():
            return None
        try:
            kept, _ = self.long_memory.add(fact)
        except MemoryRefused:
            return None
        log.info("remembered on its own", extra={"chars": len(kept.text)})
        return kept.text

    def _vocabulary(self) -> list[str]:
        """Names Whisper should spell right: yours from config, your Desktop launchers, apps you
        use and the names in what you asked to be remembered. Any thread."""
        words = list(self.cfg.stt.vocabulary)
        if getattr(self, "lexicon", None) is not None:  # what you taught me ("Chon")
            words += self.lexicon.words()[:15]
        if getattr(self, "shortcuts", None) is not None:  # your shortcut words, so "Chon" isn't heard as "Sean"
            for s in self.shortcuts.all:
                words.append(s.phrase)
                words += re.findall(r"\b[A-Z][a-zA-Z0-9]{2,}\b", s.does)
        words += list(COMMON_NAMES)
        words += [re.sub(r"\s+(?:Launcher|Client)$", "", n) for n in self.app_index.desktop_names()]
        words += [k.title() for k in self.cfg.apps if len(k) > 3]
        if self.long_memory is not None:
            for f in self.long_memory.facts[-40:]:
                words += re.findall(r"(?<!^)(?<![.!?] )\b[A-Z][a-zA-Z0-9]{2,}\b", f.text)
        seen, out = set(), []
        for w in words:
            if w.lower() not in seen and w.lower() not in ("their", "the", "they", "sir"):
                seen.add(w.lower())
                out.append(w)
        return out[:45]

    def set_hearing(self, mode: str, save: bool = True) -> str | None:
        """Any thread but the loop (loads a model, seconds). Swap the speech model; None if it worked."""
        from jammyvoice.config.schema import SttConfig
        from jammyvoice.stt.factory import HEARING, make_guarded_stt

        if mode not in HEARING:
            return "unknown setting"
        cfg = SttConfig(**{**HEARING[mode], "vocabulary": self.cfg.stt.vocabulary})
        try:
            stt = make_guarded_stt(cfg)
            stt.set_vocabulary(self._vocabulary)
            stt.warmup()
        except Exception:  # noqa: BLE001 -- keep the old ears
            log.warning("couldn't load the speech model", exc_info=True)
            return "couldn't load that speech model; see the log"
        self.stt, self.stt_cfg = stt, cfg
        log.info("hearing changed", extra={"mode": mode, "stt": stt.name})
        if save:
            self._save("stt", {"engine": cfg.engine, "size": cfg.size, "fallback": cfg.fallback})
        return None

    def forget_everything(self) -> int:
        """Loop thread (Settings button, after its own second click). How many were forgotten."""
        if self.long_memory is None:
            return 0
        n = len(self.long_memory.forget("everything"))
        log.info("memory cleared", extra={"facts": n})
        self.emit("setting", None, key="forget_all", ok=True, error="")  # so the page reads them again
        return n

    # ---------- MCP connections and installs ----------
    def _env_values(self, keys: list[str]) -> dict[str, str]:
        """Only the .env keys a server's config names. Never logged; added to the log's redaction."""
        if not keys or self.root is None:
            return {}
        from dotenv import dotenv_values

        vals = dotenv_values(self.root / ".env") if (self.root / ".env").exists() else {}
        return {k: vals[k] for k in keys if vals.get(k)}

    def apply_mcp(self, servers: dict, done) -> None:
        """From Settings: check, save and reconnect. done(None) or done(what's wrong). Loop thread."""
        from jammyvoice.config.schema import McpConfig

        from pydantic import ValidationError

        try:
            new = McpConfig.model_validate({**self.cfg.mcp.model_dump(exclude={"servers"}), "servers": servers})
        except ValidationError as e:
            done(mcp_problem(e))
            return
        if self.root is not None:
            try:
                set_mcp(self.root / "config.yaml", new.model_dump(mode="json", exclude_defaults=False))
            except Exception:  # noqa: BLE001
                log.warning("couldn't save the MCP connections", exc_info=True)
                done("couldn't write config.yaml")
                return
        self.cfg = self.cfg.model_copy(update={"mcp": new})
        if self._mcp_task is not None:
            self._mcp_task.cancel()
        self._mcp_task = asyncio.ensure_future(self.mcp.reload(new))
        log.info("mcp connections changed", extra={"servers": list(servers)})
        done(None)

    def _register_hands(self) -> None:
        """Hand control: pinch in front of the camera (the phone through Camo) to move windows."""
        from jammyvoice.tools.gesture import MODEL_FILE, HandControl, register_hand_control

        h = self.cfg.hands
        root = self.root if self.root is not None else Path(".")
        self.hands = HandControl(root / "data" / "models" / MODEL_FILE, camera=h.camera, mirror=h.mirror,
                                 margin=h.margin, mode=h.mode)
        from jammyvoice.brain.fastpath import set_hand_pointer

        set_hand_pointer(lambda: self.hands.running and self.hands.route == "pointer")
        register_hand_control(self.registry, self.hands, self.cfg.brain.address)

    def _register_proactive(self) -> None:
        """Speaking first about what this PC can see (core/proactive.py). The voice tools are always there, so
        "no updates for an hour" works whether or not it's switched on."""
        from jammyvoice.core.proactive import Proactive, real_probes

        pc, a = self.cfg.proactive, self.cfg.brain.address
        self.proactive = None
        if pc.enabled and not self.server:  # it watches this PC and speaks out loud
            async def weather_today() -> dict | None:
                res = await self.registry.get("weather").run(A.Weather())
                return res.data if res.ok else None

            folder = Path(pc.downloads_dir).expanduser() if pc.downloads_dir else Path.home() / "Downloads"
            self.proactive = Proactive(pc, a, real_probes(folder, weather_today), self._announce_if_free,
                                       emit=lambda type_, **d: self.emit(type_, None, **d), muted=lambda: self.hushed)

        async def pause(x: A.UpdatesPause) -> ToolResult:
            if self.proactive is None:
                return ToolResult(False, {"error": "off"}, f"I'm not set to tell you things unprompted, {a}.")
            self.proactive.pause(x.minutes)
            if x.minutes == 0:
                return ToolResult(True, {"paused_min": 0}, f"I'll let you know about things again, {a}.")
            span = f"{x.minutes} minutes" if x.minutes < 120 else f"{round(x.minutes / 60, 1):g} hours"
            return ToolResult(True, {"paused_min": x.minutes}, f"I'll keep things to myself for {span}, {a}.")

        async def recent(_: A.NoArgs) -> ToolResult:
            told = self.proactive.told[-5:] if self.proactive is not None else []
            waiting = self.proactive.pending if self.proactive is not None else []
            items = [t.text for t in told] + [n.text for n in waiting]
            if not items:
                return ToolResult(True, {"items": []}, f"Nothing to report, {a}.")
            return ToolResult(True, {"items": items[-6:]},
                              " ".join(i[0].upper() + i[1:] for i in items[-3:]),
                              show="\n".join(i[0].upper() + i[1:] for i in items[-6:]))

        self.registry.register(Tool("updates_pause", "Stop (for some minutes) or restart the things you mention "
                                    "unprompted: battery, downloads finished, breaks, rain, a busy PC.",
                                    A.UpdatesPause, pause))
        self.registry.register(Tool("updates_recent", "What you told the user unprompted lately (battery, downloads, "
                                    "breaks, rain, a busy PC): for 'what did I miss?'.", A.NoArgs, recent))

    def _register_nexus(self) -> None:
        """NEXUS (docs/nexus-integration.md): only when switched on. Its MCP connection is private: its raw
        tools never reach the model, only the nexus_* tools do."""
        self.nexus = None
        if not self.cfg.nexus.enabled:
            return
        import time as _time

        from jammyvoice.core.logging import add_secrets
        from jammyvoice.nexus.context import build_packet
        from jammyvoice.nexus.ledger import Ledger
        from jammyvoice.nexus.port import McpPort
        from jammyvoice.nexus.service import NexusService
        from jammyvoice.nexus.tool import register_nexus
        from jammyvoice.tools.longmemory import _words
        from jammyvoice.tools.mcp import McpManager

        nc, a = self.cfg.nexus, self.cfg.brain.address
        self._nexus_mcp = McpManager(Registry(), Policy({}), a, env_values=self._env_values, on_secrets=add_secrets)
        ledger = Ledger(self.root / "data" / "delegations.json" if self.root is not None else None, _time.time)
        self.nexus = NexusService(McpPort(self._nexus_mcp), ledger, nc, a,
                                  emit=lambda type_, **d: self.emit(type_, None, **d), speak=self._announce_unless_hushed)

        def packet_for(objective: str) -> dict:
            facts = []
            if nc.share_facts and self.long_memory is not None and _words(objective):
                facts = [f.text for f in self.long_memory.find(objective)]
            return build_packet(objective, self.memory.recent(), facts, nc.context_chars)

        register_nexus(self.registry, self.nexus, a, packet_for)

    async def _nexus_start(self) -> None:
        from jammyvoice.config.schema import McpConfig

        nc = self.cfg.nexus
        mcfg = McpConfig(servers={"nexus": nc.server}, connect_timeout_s=nc.connect_timeout_s,
                         call_timeout_s=nc.call_timeout_s)

        async def reopen() -> None:
            # only when the connection itself is down (NEXUS not started yet, or it stopped): a NEXUS that
            # answers but refuses (a version mismatch) is left alone rather than restarted again and again
            if self._nexus_mcp.status()[0]["status"] != "connected":
                await self._nexus_mcp.reload(mcfg)

        try:
            await self._nexus_mcp.start(mcfg)
            self.nexus.reopen = reopen
            await self.nexus.run()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("nexus stopped")

    def _register_holodeck(self) -> None:
        """The Holodeck: 3D models in a browser window, by voice and hands. Its server starts when it opens."""
        from jammyvoice.brain.fastpath import set_holodeck_open
        from jammyvoice.holodeck.controller import HolodeckController
        from jammyvoice.holodeck.server import HoloServer
        from jammyvoice.holodeck.tool import register_holodeck
        from jammyvoice.holodeck.window import BrowserWindow

        root = self.root if self.root is not None else Path(".")
        data = root / "data" / "holodeck"
        notices: list[str] = []
        holder: dict = {}
        server = HoloServer(Path(__file__).parents[1] / "holodeck" / "web", data / "models", self.cfg.holodeck.port,
                            lambda ev: holder["ctl"].on_page_event(ev))

        def notice(text: str) -> None:
            notices.append(text)
            asyncio.ensure_future(server.send({"type": "notice", "text": text}))

        from jammyvoice.holodeck.cache import ModelCache
        from jammyvoice.holodeck.source import Sketchfab
        from jammyvoice.tools import args as A

        hc = self.cfg.holodeck
        cache = ModelCache(data, hc.max_unpacked_mb, hc.cache_gb)
        source = Sketchfab(self.sketchfab_key, max_faces=hc.max_faces, max_download_mb=hc.max_download_mb)

        async def lookup(query: str):
            """The Wikipedia summary for a thing, from the same lookup tool Jarvis uses by voice."""
            tool = self.registry.get("lookup")
            res = await tool.run(A.Lookup(query=query)) if tool is not None else None
            if res is None or not res.ok or not res.data.get("summary"):
                return None
            return res.data["summary"], res.data.get("source", "Wikipedia")

        self.holodeck = holder["ctl"] = HolodeckController(hc, self.root, server, BrowserWindow(data / "browser"),
                                                           self.hands, notice, source=source, cache=cache,
                                                           lookup=lookup)
        set_holodeck_open(lambda: self.holodeck.is_open)
        register_holodeck(self.registry, self.holodeck, self.cfg.brain.address, notices)

    def _register_hud(self) -> None:
        """The hand camera view: the camera with your hand skeleton and a ring menu. Its server starts when it opens."""
        from jammyvoice.brain.fastpath import set_hud_open
        from jammyvoice.holodeck.server import HoloServer
        from jammyvoice.holodeck.window import BrowserWindow
        from jammyvoice.hud.controller import HudController, clean_event
        from jammyvoice.hud.tool import register_hud

        root = self.root if self.root is not None else Path(".")
        data = root / "data" / "hud"
        notices: list[str] = []
        holder: dict = {}
        server = HoloServer(Path(__file__).parents[1] / "hud" / "web", data / "unused", self.cfg.hud.port,
                            lambda ev: holder["ctl"].on_page_event(ev), clean=clean_event)

        def notice(text: str) -> None:
            pass  # the view shows everything itself (the confirm banner, what was closed); nothing is queued to be spoken

        async def close_holodeck() -> None:
            if self.holodeck.is_open:
                await self.holodeck.close()

        async def close_hud() -> None:
            if self.hud.is_open:
                await self.hud.close()

        self.hud = holder["ctl"] = HudController(self.cfg.hud, server, BrowserWindow(data / "browser", title="JARVIS Hand View"),
                                                 self.hands, notice, registry=self.registry, rival=close_holodeck)
        self.holodeck.rival = close_hud
        set_hud_open(lambda: self.hud.is_open)
        register_hud(self.registry, self.hud, self.cfg.brain.address, notices)

    def _register_install(self) -> None:
        from jammyvoice.tools.install import register_install

        def notify(line: str) -> None:
            self.emit("show", None, text=line)
            if self._loop is not None:
                asyncio.ensure_future(self._announce([line], followup=False))

        folder = Path.home() / "Downloads" / "Jarvis installers"
        register_install(self.registry, self.cfg.brain.address, self._confirm, notify, folder)

    def _save(self, section: str, values: dict) -> None:
        if self.root is None:
            return
        try:
            set_values(self.root / "config.yaml", section, values)
        except Exception:  # noqa: BLE001 -- the change still applies until restart
            log.warning("couldn't save the setting", exc_info=True)

    # ---------- tutorial mode ----------
    async def _tutor_loop(self) -> None:
        while True:
            await asyncio.sleep(self.cfg.tutorial.settle_s)
            try:
                await self.tutor.tick()
            except Exception:  # noqa: BLE001 -- never let the watcher die
                log.warning("tutorial tick failed", exc_info=True)

    def _tutor_free(self) -> bool:
        """Free to look and talk: not mid-turn, not muted."""
        return self.state in (S.IDLE, S.FOLLOWUP) and self._turn_id is None

    async def _tutor_fingerprint(self) -> bytes:
        return await self._platform_thread(self._platform.screen_fingerprint)

    async def _tutor_look(self, goal: str, steps: list[str]) -> str:
        jpeg = await self._platform_thread(self._platform.capture_screen)
        return await self.vision.tutor(jpeg, goal, steps)

    def _tutor_say(self, line: str) -> None:
        if self._tutor_free():
            asyncio.ensure_future(self._announce([line]))
        else:  # you started talking while I looked: at least it's on screen
            self.emit("show", None, text=line)

    async def _tutorial_start_tool(self, x: A.TutorialStart) -> ToolResult:
        a = self.cfg.brain.address
        if self.vision is None:
            return ToolResult(False, {}, f"I can't see the screen on this setup, {a}.")
        if not x.goal.strip():
            return ToolResult(True, {}, f"What would you like to do, {a}?")
        line = self.tutor.start(x.goal, announce=False)
        return ToolResult(True, {"goal": self.tutor.goal}, line)

    async def _tutorial_stop_tool(self, _: A.NoArgs) -> ToolResult:
        a = self.cfg.brain.address
        if not self.tutor.active:
            return ToolResult(True, {}, f"Tutorial mode isn't on, {a}.")
        self.tutor.stop("asked")
        return ToolResult(True, {}, f"Tutorial mode off, {a}.")

    async def _tutorial_next_tool(self, _: A.NoArgs) -> ToolResult:
        if not self.tutor.active:
            return ToolResult(False, {}, f"Tutorial mode isn't on, {self.cfg.brain.address}.")
        self.tutor.next()
        return ToolResult(True, {}, "")

    async def _voice_speed_tool(self, x: A.VoiceSpeed) -> ToolResult:
        a = self.cfg.brain.address
        if x.speed is not None:
            new = x.speed
        elif x.change == "normal":
            new = 1.0
        elif x.change in ("faster", "slower"):
            new = self.speed + (0.15 if x.change == "faster" else -0.15)
        else:
            return ToolResult(True, {"speed": self.speed}, f"I'm speaking at {self.speed:g} times normal, {a}.")
        new = self.set_speed(new)
        return ToolResult(True, {"speed": new}, f"Like this, {a}?" if new != 1.0 else f"Back to normal, {a}.")

    async def _calculate_tool(self, x: A.Calculate) -> ToolResult:
        from jammyvoice.tools.maths import SumError, work_out

        a = self.cfg.brain.address
        try:
            answer, _ = work_out(x.sum)
        except SumError as e:
            return ToolResult(False, {"error": str(e)}, f"I'm afraid {e}, {a}.")
        return ToolResult(True, {"answer": answer}, f"That's {answer}, {a}.")

    async def _health_tool(self, _: A.NoArgs) -> ToolResult:
        """Said without the model, so it works when NVIDIA doesn't."""
        from jammyvoice.core.doctor import check

        a = self.cfg.brain.address
        found = await check(self.root)
        wrong = [f for f in found if not f.ok]
        if not wrong:
            return ToolResult(True, {"problems": []}, f"Everything is working, {a}: my models, my voice, the microphone and the speaker.")
        self.emit("show", self._turn_id, text="\n\n".join(f"{f.what}. {f.fix}" for f in wrong))
        count = "" if len(wrong) == 1 else f"I've found {len(wrong)} problems, {a}. The first: "
        say = f"{count}{wrong[0].what}{f', {a}' if not count else ''}. {wrong[0].fix}"
        return ToolResult(True, {"problems": [f.what for f in wrong]}, say)

    async def _change_settings_tool(self, x: A.ChangeSettings) -> ToolResult:
        """His own settings, by asking. Goes through the same change_setting as the Settings page."""
        from jammyvoice.core.palette import THEMES, colour_of

        a, want = self.cfg.brain.address, x.model_dump(exclude_none=True)
        if not want:
            now = {k: getattr(self.cfg.brain, k) for k in SLIDERS}
            now |= {"speed": self.speed, "speak": self.speak, "home_town": self.web_home}
            return ToolResult(True, now | (self.look[1]() if self.look is not None else {}), "")
        done, wrong, look = [], [], {}
        for key, second in (("main_colour", False), ("second_colour", True)):
            if key in want:
                code = colour_of(want[key], second)
                if code is None:
                    wrong.append(f"I don't know the colour {want[key]}; a code like #5CC8FF works")
                else:
                    look[key] = code
        look |= {k: want[k] for k in ("theme", "background", "animations") if k in want}
        if look and self.look is None:
            wrong.append("there's no window here to recolour")
        elif look:
            self.look[0](look)
            if "theme" in look:
                done.append(f"the {next(n for i, n, *_ in THEMES if i == look['theme'])} theme is on")
            if "main_colour" in look or "second_colour" in look:
                done.append("I've changed colour")
            if "background" in look:
                done.append(f"the background is {look['background']}")
            if "animations" in look:
                done.append({"on": "animations are on", "off": "animations are off",
                             "windows": "animations follow Windows"}[look["animations"]])
        for key in SLIDERS:
            if key in want:
                v, was = want[key], getattr(self.cfg.brain, key)
                v = {"more": min(100, was + 20), "less": max(0, was - 20)}.get(v, v)
                if why := self.change_setting(key, v):
                    wrong.append(why)
                else:
                    done.append(f'"{a}" is at {v} percent' if key == "sir" else f"{key} is at {v} percent")
        for key, setting, line in (("speed", "speed", "I'm talking at {} times normal speed"),
                                   ("speak", "speak", "answers are {}"), ("home_town", "home", "your home town is {}"),
                                   ("hearing", "hearing", "I'm switching to {} hearing"),
                                   ("start_with_windows", "startup", "starting with Windows is {}")):
            if key in want:
                if why := self.change_setting(setting, want[key]):
                    wrong.append(why)
                else:
                    v = want[key]
                    shown = {"speak": "spoken" if v else "on screen only", "start_with_windows": "on" if v else "off",
                             "speed": f"{v:g}" if key == "speed" else ""}.get(key, v)
                    done.append(line.format(shown))
        log.info("settings changed by request", extra={"keys": sorted(want), "problems": wrong})
        said = "; ".join([*done, *wrong])
        return ToolResult(not wrong, {"done": done, "problems": wrong}, f"{said[:1].upper()}{said[1:]}, {a}.")

    def set_home(self, town: str | None) -> None:
        """Loop thread. The town 'what's the weather' means."""
        self.web_home = town or None

    def test_speaker(self) -> None:
        """Loop thread. Says one line through the chosen speaker (skipped mid-turn).
        No follow-up listening after it: the settings window invites you to talk to
        check the meter, and that talk must not become a command."""
        asyncio.ensure_future(self._announce([f"This is how I sound, {self.cfg.brain.address}."], followup=False))

    # ---------- confirm (spec 7) ----------
    def resolve_confirm(self, yes: bool) -> None:
        """The overlay's Yes / Cancel buttons. Loop thread."""
        if self._phone_turn() is not None:
            self.emit("show", self._turn_id, text="That question is waiting for an answer on your phone.")
            return
        if self.state is S.CONFIRMING and self._confirm_waiter is not None and not self._confirm_waiter.done():
            self._confirm_waiter.set_result(("button", yes))

    async def _confirm(self, readback: str) -> bool:
        """Speak the readback, listen (no wake word) for yes/no. Unclear -> ask once more.
        Silence, timeout, or still unclear -> no. Runs inside the turn that needs it."""
        a, tid = self.cfg.brain.address, self._turn_id
        answer, heard, line = "unclear", "", ""
        asked, listens, echo = 0, 0, False
        while listens < 5:
            listens += 1
            if not echo:  # an echo just means listen again, without asking again
                if asked == 2:
                    break
                line = readback if asked == 0 else f"Sorry, {a}. Yes, or cancel?"
                asked += 1
                if self._say_line is not None:
                    await self._say_line(line)
            echo = False
            if self._turn_id != tid:
                raise asyncio.CancelledError  # killed while reading back
            self._confirm_waiter = self._loop.create_future()
            self.emit("confirm", tid, readback=readback)
            self.dispatch(T.CONFIRM_NEEDED, source="confirm")
            try:
                wait = 30 if self._phone_turns.get(tid) is not None else CONFIRM_WAIT_S + 1
                kind, val = await asyncio.wait_for(self._confirm_waiter, wait)
            except TimeoutError:
                kind, val = "silence", None
            finally:
                self._confirm_waiter = None
                if self.state is S.CONFIRMING:
                    self._recording, self._frames = False, []
            if kind == "button":
                answer = "yes" if val else "no"
            elif kind == "silence":
                answer = "no"
            else:
                heard = await self._loop.run_in_executor(None, self.stt.transcribe_quick, val)
                if kind == "audio" and is_echo(heard, line):  # our own "...or cancel" off the speakers: not an answer
                    log.info("confirm echo ignored", extra={"heard": heard})
                    echo = True
                    self._start_recording(S.CONFIRMING)
                    continue
                self.emit("transcript", tid, text=strip_wake(heard))
                answer = "no" if is_kill(heard) else classify_confirm(heard)
            if self._turn_id == tid:
                self.dispatch(T.CONFIRM_RESOLVED, source=f"confirm_{answer}")
            if answer != "unclear":
                break
        ok = answer == "yes"
        log.info("confirm", extra={"turn_id": tid, "readback": readback, "heard": heard, "answer": answer, "ok": ok})
        self.emit("confirm_done", tid, ok=ok)
        return ok

    # ---------- power countdown ----------
    def _on_power(self, action: str) -> None:
        self._power_pending = action

    def _start_countdown(self) -> None:
        action, self._power_pending = self._power_pending, None
        self.dispatch(T.POWER_SCHEDULED, source=action)  # listening for "cancel" from now
        self._countdown = asyncio.ensure_future(self._countdown_run(action))

    async def _countdown_run(self, action: str) -> None:
        try:
            # same single platform thread as abort(): an abort queued behind this runs after it
            await self._platform_thread(self.power.schedule, action, COUNTDOWN_S)
        except Exception:
            log.exception("power schedule failed", extra={"action": action})
            self._countdown = None
            self.emit("action", None, tool="power", result="failed", detail=f"{_POWER_WORD.get(action, action)} failed.")
            if self.state is S.COUNTDOWN:
                self.dispatch(T.COUNTDOWN_DONE, source="power_failed")
                await self._announce([f"That didn't work, {self.cfg.brain.address}."])
            return
        await asyncio.sleep(COUNTDOWN_S)
        self._countdown = None
        self.power.done()
        if self.state is S.COUNTDOWN:
            self.dispatch(T.COUNTDOWN_DONE, source="countdown")

    async def _countdown_heard(self, audio: np.ndarray) -> None:
        text = await self._loop.run_in_executor(None, self.stt.transcribe_quick, audio)
        if self.state is not S.COUNTDOWN:
            return
        if is_echo(text, self._last_reply):  # our own line off the speakers
            self._start_recording(S.COUNTDOWN)
            return
        self.emit("transcript", None, text=strip_wake(text))
        w = set(words(text))
        if is_kill(text) or classify_confirm(text) == "no" or w & {"cancel", "abort", "wait", "don't", "stop"}:
            self.dispatch(T.CANCEL_PHRASE, source="countdown_cancel")
        else:
            self._start_recording(S.COUNTDOWN)  # not a cancel: keep listening

    def _abort_power(self, announce: bool) -> None:
        self._power_pending = None
        if self._countdown is not None:
            self._countdown.cancel()
            self._countdown = None

        async def go() -> None:
            was = await self._platform_thread(self.power.abort)
            if was:
                word = _POWER_WORD.get(was, was)
                self.emit("action", None, tool="power", result="ok", detail=f"{word} cancelled.")
                if announce:
                    await self._announce([f"{word} cancelled, {self.cfg.brain.address}."])

        asyncio.ensure_future(go())

    # ---------- timers / reminders ----------
    def _open_now(self) -> tuple[bool, ...]:
        """Hand mouse, Holodeck, hand camera: on or off."""
        hands, holo, hud = (getattr(self, n, None) for n in ("hands", "holodeck", "hud"))
        return (bool(hands is not None and hands.running), bool(holo is not None and holo.is_open),
                bool(hud is not None and hud.is_open))

    async def _watch_open(self, every_s: float = 0.5) -> None:
        """Tells the window when one of them opens or closes, however it happened: asked for, its own way
        out, or its window closed by hand."""
        was = self._open_now()
        while True:
            await asyncio.sleep(every_s)
            if (now := self._open_now()) != was:
                was = now
                self.emit("open_changed")

    def _reminders_to_phone(self) -> None:
        """Each reminder whose time has come, once, if phone alerts are set up. He still says it here too."""
        ready = [i for i in self.scheduler.waiting() if i.kind == "reminder" and i.id not in self._phoned]
        if not ready:
            return
        topic = self.alert_topic()
        for i in ready:
            self._phoned[i.id] = asyncio.ensure_future(self._phone_reminder(topic, i)) if topic else None

    async def _phone_reminder(self, topic: str, item, sleep=asyncio.sleep) -> None:
        from jammyvoice.core.serverwatch import push

        late = (self.scheduler.now().astimezone() - item.due_at).total_seconds() > 300  # this PC was off or asleep
        text = f"{item.text} (this was for {item.due_at.astimezone():%H:%M on %d %B})" if late else item.text
        for wait in (0, 15, 60, 300, 900):  # the internet may be out for a moment
            await sleep(wait)
            if await asyncio.get_running_loop().run_in_executor(None, push, topic, "Reminder", text):
                return
        log.warning("a reminder didn't reach the phone")

    async def _tick_scheduler(self) -> None:
        while True:
            await asyncio.sleep(SCHEDULER_TICK_S)
            try:
                self._reminders_to_phone()  # on time, even while he's muted or busy
            except Exception:  # noqa: BLE001
                log.exception("reminders to the phone failed")
            if self.state is not S.IDLE or self._turn_id is not None:
                continue  # never talk over a turn: it waits (and stays due) a moment
            try:
                items = self.scheduler.due()
            except Exception:
                log.exception("scheduler tick failed")
                continue
            if items:
                a = self.cfg.brain.address
                lines = []
                for i in items:
                    if i.kind == "timer":
                        lines.append(f"{a.capitalize()}, your {i.text + ' ' if i.text else ''}timer is done.")
                    else:
                        lines.append(f"{a.capitalize()}, a reminder: {i.text}")
                    self.emit("action", None, tool=i.kind, result="ok", detail=lines[-1])
                await self._announce(lines)

    async def _announce_if_free(self, lines: list[str]) -> bool:
        """Speak unprompted news only at a quiet moment: not during a turn, a confirm, listening, or a game.
        False means 'not now': the caller keeps the news and tries again later."""
        if self.state not in (S.IDLE, S.FOLLOWUP) or self._turn_id is not None:
            return False
        if getattr(self, "arcade", None) is not None and self.arcade.active:
            return False
        await self._announce(lines)
        return True

    async def _announce_unless_hushed(self, lines: list[str]) -> bool:
        return not self.hushed and await self._announce_if_free(lines)

    async def _announce(self, lines: list[str], followup: bool = True) -> None:
        """Speak without being asked (timer done, shutdown cancelled). A real turn, so the
        wake word or 'stand down' can cut it off."""
        if self.state not in (S.IDLE, S.FOLLOWUP) or self._turn_id is not None:
            return
        if self.state is S.FOLLOWUP:
            self.dispatch(T.FOLLOWUP_TIMEOUT)
        tid = uuid.uuid4().hex[:8]
        self._turn_id = tid
        self._recording = False

        async def run() -> None:
            await self._speak_lines(tid, TurnTimer(tid), lines)
            if self._turn_id == tid:
                self._turn_id = None
                self.dispatch(T.REPLY_DONE)
                if not followup and self.state is S.FOLLOWUP:
                    self.dispatch(T.FOLLOWUP_TIMEOUT)
                    self._recording, self._frames = False, []

        self._turn = asyncio.ensure_future(run())

    async def _respond(self, tid: str, timer: TurnTimer, text: str, origin: str, r: Route, **extra) -> bool:
        """Speaks the reply. Returns whether anything was said."""
        a = self.cfg.brain.address
        status, said, model = "ok", [], ""
        sentences: asyncio.Queue[str | None] = asyncio.Queue()
        speaker = asyncio.ensure_future(self._speak_queue(tid, timer, sentences))

        def put(s: str) -> None:
            if s:
                said.append(s)
                sentences.put_nowait(s)

        async def say_and_wait(s: str) -> None:
            done = self._loop.create_future()
            said.append(s)
            sentences.put_nowait((s, done))
            await done

        self._say_line = say_and_wait
        own_words: list[str | None] = []

        def hold() -> None:
            if self._holds and self.speak and not self.hushed:
                put(random.choice(self._holds))

        async def one(text: str, r: Route) -> Route:
            """One request, through the gate like any other. Returns the route it ended up taking."""
            nonlocal model
            if r.tier == 0 and origin == "phone" and r.intent.tool == "open_url":
                r = Route(1, reason="on the phone")  # YouTube there means the phone's app: the model sorts it out
            if r.tier == 0:
                model = "tier0"
                timer.mark(FIRST_TOKEN)  # no model: the "first token" is the routing decision
                if r.intent.tool == "_say":  # learning: a line, no tool
                    put(r.intent.args["text"])
                elif r.intent.tool == "routine":
                    for step in self.cfg.routines[r.intent.args["name"]].steps:
                        if step.say is not None:
                            put(step.say.replace("{a}", a))
                        else:  # every step through the gate, like any request
                            put(await self._run_fast(tid, text, FastIntent(step.tool, dict(step.args)), origin,
                                                     on_slow=hold))
                else:
                    line = await self._run_fast(tid, text, r.intent, origin, on_slow=hold, may_pass=True)
                    if line is None:
                        r = Route(1, reason="not on Wikipedia")
                    else:
                        put(line)
            if r.tier:
                ctx = TurnContext(origin if origin in ("voice", "typed", "api", "phone") else "followup")
                if not own_words:  # once a turn: every step of a shortcut is judged by what was really said
                    own_words.append(getattr(self, "_said", None))
                    self._said = None
                # alongside the answer: did they mention something worth remembering?
                noticing = (asyncio.ensure_future(self._notice_fact(text))
                            if self.cfg.brain.auto_remember and self.long_memory is not None
                            and FACT_CUE.search(text) else None)
                try:
                    async for s in self.agent.run(text, r, ctx, tid, said=own_words[0],
                                                  on_first_text=lambda: timer.mark(FIRST_TOKEN)):
                        put(s)
                    if noticing is not None:
                        fact = await asyncio.wait_for(noticing, 6)
                        if fact:
                            self.emit("show", tid, text=f"Remembered: {fact}")
                            if not any("remember" in s.lower() for s in said):
                                put(f"I'll remember that, {a}.")
                except TimeoutError:
                    pass
                finally:
                    if noticing is not None and not noticing.done():
                        noticing.cancel()
                model = self.agent.last_model
            return r

        try:
            try:
                if r.preface:
                    put(r.preface)
                if r.reasoning:  # ten seconds or so: say why it's quiet
                    put(random.choice(THINKING).format(a=a))
                if r.tier is None:
                    status = "empty"
                    put(f"I'm afraid I didn't quite catch that, {a}.")
                elif r.tier == 0 and r.intent.tool == "_steps":  # a shortcut that does several things, in order
                    for step in r.intent.args["steps"]:
                        nxt = route(step, self.cfg.brain, self.aliases, self._routines)
                        if nxt.tier is not None and not isinstance(nxt.intent, KillIntent):
                            await one(step, nxt)
                else:
                    r = await one(text, r)
            finally:
                sentences.put_nowait(None)
            await speaker
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            if self._say_line is say_and_wait:
                self._say_line = None
            if not speaker.done():
                speaker.cancel()  # cancelled turn: stop the speaker task too
            self._log_turn(tid, origin, text, " ".join(said), status, timer, tier=r.tier, route=r.reason,
                           model=model, **extra)
        return bool(said)

    # ---------- speech ----------
    async def _speak_lines(self, tid: str, timer: TurnTimer, lines: list[str]) -> None:
        q: asyncio.Queue[str | None] = asyncio.Queue()
        for line in lines:
            q.put_nowait(line)
        q.put_nowait(None)
        await self._speak_queue(tid, timer, q, always=True)  # alarms and notices: spoken even in text mode

    async def _speak_queue(self, tid: str, timer: TurnTimer, sentences: asyncio.Queue, always: bool = False) -> None:
        """Synthesis runs ahead of playback: sentence 2 is rendered while 1 plays."""
        pcm_q: asyncio.Queue[np.ndarray | None] = asyncio.Queue()
        spoken: list[str] = []
        self._saying = ""

        def aloud() -> bool:  # asked per line: "mute yourself" counts from the next one. A phone has its own speaker
            return self.speak and not (self.hushed and self._player_for(tid) is self.player)

        async def synth() -> None:
            try:
                while (item := await sentences.get()) is not None:
                    s, played = item if isinstance(item, tuple) else (item, None)
                    s = self.sirs(unlabel(clean_for_speech(s)), self.cfg.brain.sir)
                    if s and not (aloud() or always or played is not None):
                        if spoken:  # "mute yourself" part way: after the lines still being said
                            pcm_q.put_nowait((None, None, s))
                        else:
                            self.emit("say", tid, text=s)  # text mode: on screen only
                    elif s:
                        # piece by piece: the first plays while the next is made (a line that waits on its
                        # playback goes whole, so its "played" means all of it)
                        pieces = [s] if played is not None else split_for_speech(s)
                        spoken.append(s)
                        self._saying = " ".join(spoken)
                        for i, piece in enumerate(pieces):
                            pcm = self._canned.get(piece)
                            key = (id(self.tts), piece)
                            if pcm is None and (pcm := self._voiced.get(key)) is not None:
                                self._voiced.move_to_end(key)
                            if pcm is None:
                                pcm = await self._loop.run_in_executor(None, self.tts.synthesize, piece)
                                if len(piece) <= VOICED_CHARS:
                                    self._voiced[key] = pcm
                                    while len(self._voiced) > VOICED_KEEP:
                                        self._voiced.popitem(last=False)
                            # the whole line goes on screen when its first piece starts playing (see chunks),
                            # so it keeps pace with the voice instead of running a synthesis ahead of it
                            pcm_q.put_nowait((pcm, played if i == len(pieces) - 1 else None, s if i == 0 else None))
                    elif played is not None:
                        played.set_result(None)
            finally:
                pcm_q.put_nowait(None)

        async def chunks() -> AsyncIterator[np.ndarray]:
            while (item := await pcm_q.get()) is not None:
                pcm, played, text = item
                if pcm is None:
                    self.emit("say", tid, text=text)
                    continue
                if self._turn_id == tid and self.state is S.THINKING:
                    self.dispatch(T.REPLY_START)  # speaking again after a confirm
                if text is not None:
                    self.emit("say", tid, text=text)
                yield pcm
                if played is not None and not played.done():
                    played.set_result(None)  # the player asked for more: that line is out

        def first_audio() -> None:
            timer.mark(FIRST_AUDIO)
            if self._turn_id == tid:
                self.dispatch(T.REPLY_START)

        producer = asyncio.ensure_future(synth())
        try:
            await self._player_for(tid).play(chunks(), self.tts.rate, on_first_audio=first_audio)
        finally:
            producer.cancel()
            self._last_reply = " ".join(spoken)  # for the follow-up echo check
