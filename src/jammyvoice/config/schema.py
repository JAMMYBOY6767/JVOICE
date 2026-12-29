"""Typed config. Every section forbids unknown keys so typos fail loudly."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from jammyvoice.safety.policy import ALWAYS_CONFIRM, HARD_BLOCKED, SafetyClass


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AudioConfig(_S):
    input_device: str | None = None  # None = system default; else case-insensitive substring
    output_device: str | None = None
    sample_rate: int = 16000


class WakeConfig(_S):
    model: str = "hey_jarvis"
    threshold: float = Field(0.5, gt=0, lt=1)
    threshold_while_speaking: float = Field(0.7, gt=0, lt=1)
    # "Jarvis" with any greeting: when the "hey jarvis" model nearly fires, check the words themselves
    by_name: bool = True
    name_check_from: float = Field(0.03, gt=0, lt=1)  # how near a miss is worth a listen
    # "Jarvis" without "hey" barely moves the model, so anything this short is always checked
    # (the words are checked for the name and thrown away, never logged or kept)
    name_check_short_s: float = Field(3.0, ge=0, le=4)


class VadConfig(_S):
    silence_ms: int = Field(400, ge=100, le=3000)
    no_speech_ms: int = Field(5000, ge=500)
    max_ms: int = Field(15000, ge=1000)
    speech_threshold: float = Field(0.5, gt=0, lt=1)


class SttConfig(_S):
    engine: str = "moonshine"  # moonshine | whisper
    size: str = "base"
    fallback: str | None = "tiny.en"  # whisper size tried when the primary hears nothing; null = off
    vocabulary: list[str] = []  # names to listen out for (whisper): your apps and memories are added too


class TtsConfig(_S):
    engine: Literal["piper", "kokoro", "elevenlabs"] = "piper"
    kokoro_voice: str = Field("bm_george", pattern=r"^[a-z]{2}_[a-z]{2,20}$")  # the free local voice
    voice: str = "en_GB-alan-medium"  # the local Piper voice (also the fallback for ElevenLabs)
    eleven_voice: str = Field("", pattern=r"^([A-Za-z0-9]{10,40})?$")  # ElevenLabs voice id
    eleven_model: str = Field("eleven_flash_v2_5", pattern=r"^[a-z0-9_]{3,40}$")
    speed: float = Field(1.0, gt=0.25, le=3.0)
    speak: bool = True  # False = answers on screen only (confirms and alarms are still spoken)


class ModelConfig(_S):
    id: str = ""  # empty = take from .env (NVIDIA_MODEL / NVIDIA_FAST_MODEL)
    tool_mode: Literal["native", "json"] = "native"
    # how thinking is toggled: "kwargs" = chat_template_kwargs.enable_thinking (phase 1),
    # "prompt" = the on/off system prompts below, "none" = model can't toggle
    reasoning_switch: Literal["kwargs", "prompt", "none"] = "kwargs"
    reasoning_on_prompt: str = ""
    reasoning_off_prompt: str = ""
    reasoning: bool = False


class BrainModels(_S):
    fast: ModelConfig = ModelConfig()
    ultra: ModelConfig = ModelConfig()


class BrainConfig(_S):
    address: str = "sir"
    # how he talks, 0 to 100 (sliders in Settings; see brain/manner.py)
    humour: int = Field(50, ge=0, le=100)
    sarcasm: int = Field(50, ge=0, le=100)
    sophistication: int = Field(75, ge=0, le=100)
    sir: int = Field(100, ge=0, le=100)  # how often he says "sir"
    models: BrainModels = BrainModels()
    complexity_keywords: list[str] = ["explain", "compare", "plan", "write", "why"]
    think_harder_phrases: list[str] = ["think harder", "think carefully"]
    complex_word_count: int = 25
    max_spoken_sentences: int = Field(6, ge=1, le=20)
    max_tool_rounds: int = 4
    memory_tokens: int = 6000
    ack_phrases: list[str] = ["Sir?", "Yes, sir?", "You rang, sir?", "At your service, sir."]
    followup_seconds: float = 4.0
    greet_on_start: bool = True  # "Good morning, sir." when the app starts
    vision_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"  # for "what's on my screen"
    auto_remember: bool = True  # remember lasting facts you mention (and say so), not only when asked


class HotkeyConfig(_S):
    push_to_talk: str = "ctrl"  # either Ctrl, held on its own (Ctrl+C etc. never count)
    kill: str = "ctrl+alt+q"
    toggle_overlay: str = "ctrl+alt+j"
    type_request: str = "ctrl+alt+k"  # open the text box


class FilesConfig(_S):
    roots: list[str] = []


class WebConfig(_S):
    search_url: str = "https://www.google.com/search?q={q}"  # {q} = the query
    home: str | None = None  # town for the weather; None = ask
    locale: str | None = None  # e.g. en-GB, for news and units; None = Windows' own

    @field_validator("search_url")
    @classmethod
    def _web(cls, v: str) -> str:
        if not v.startswith(("https://", "http://")) or "{q}" not in v:
            raise ValueError("must be an http(s) URL containing {q}")
        return v


class CommandsConfig(_S):
    allowlist: list[str] = []


class SafetyConfig(_S):
    tools: dict[str, SafetyClass] = {}

    @field_validator("tools")
    @classmethod
    def _no_loosening(cls, v: dict[str, SafetyClass]) -> dict[str, SafetyClass]:
        for name, klass in v.items():
            if name in HARD_BLOCKED and klass != SafetyClass.BLOCKED:
                # raised as ValueError; loader maps it to safety.tools.<name>
                raise ValueError(f"__key__:{name}:is hard-blocked and cannot be set to {klass}")
            if name in ALWAYS_CONFIRM and klass == SafetyClass.SAFE:
                raise ValueError(f"__key__:{name}:always needs a yes; it can be CONFIRM or BLOCKED, not SAFE")
        return v


_MCP_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,23}")
_ENV_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_SHELLS = {"cmd", "powershell", "pwsh", "bash", "sh", "wsl", "wscript", "cscript", "mshta"}


class McpServer(_S):
    """One MCP server: a program started as an argv list (stdio), or a remote URL. Never a shell."""
    command: list[str] = []  # e.g. ["npx", "-y", "@modelcontextprotocol/server-memory"]
    url: str = ""  # e.g. https://example.com/mcp (streamable HTTP); http only for this PC
    env: list[str] = []  # names of .env keys handed to the server's environment (values stay in .env)
    headers: dict[str, str] = {}  # HTTP header -> .env key name, e.g. {Authorization: MY_SERVER_TOKEN}
    enabled: bool = True
    tools: dict[str, SafetyClass] = {}  # per tool: SAFE / CONFIRM / BLOCKED; unlisted tools are CONFIRM

    @model_validator(mode="after")
    def _one_way_in(self) -> "McpServer":
        if bool(self.command) == bool(self.url):
            raise ValueError("give either command (a program and its arguments) or url, not both")
        if self.command:
            first = self.command[0].replace("/", "\\").rsplit("\\", 1)[-1].strip().lower()
            for ext in (".exe", ".com"):
                first = first.removesuffix(ext)
            if first in _SHELLS or first.endswith((".bat", ".cmd", ".ps1", ".vbs")):
                raise ValueError("command must start the server program itself, not a shell or script")
            if any(not a or len(a) > 500 for a in self.command) or len(self.command) > 40:
                raise ValueError("command: up to 40 arguments, none empty")
        if self.url:
            from urllib.parse import urlsplit

            u = urlsplit(self.url)
            local = (u.hostname or "") in ("localhost", "127.0.0.1", "::1")
            if u.scheme != "https" and not (u.scheme == "http" and local):
                raise ValueError("url must be https (http only for this PC)")
        for k in (*self.env, *self.headers.values()):
            if not _ENV_KEY.fullmatch(k):
                raise ValueError(f"{k!r} is not a .env key name")
        return self


class McpConfig(_S):
    """MCP connections: their tools become tools Jarvis can use, each with a safety class."""
    servers: dict[str, McpServer] = {}
    connect_timeout_s: float = Field(30.0, ge=2.0, le=300.0)
    call_timeout_s: float = Field(60.0, ge=2.0, le=600.0)

    @field_validator("servers")
    @classmethod
    def _names(cls, v: dict[str, McpServer]) -> dict[str, McpServer]:
        for name in v:
            if not _MCP_NAME.fullmatch(name):
                raise ValueError(f"__key__:{name}:server names are lower-case letters, digits, - and _ (24 max)")
        return v


class UiConfig(_S):
    reduced_motion: bool | None = None  # None = follow Windows setting
    position: str = "bottom-right"
    # the window's colours (Settings > Appearance), as "#RRGGBB"; null = the original blues
    accent: str | None = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")
    frame: str | None = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")
    backdrop: Literal["tinted", "black"] = "tinted"


class ApiConfig(_S):
    host: str = "127.0.0.1"
    port: int = Field(8765, ge=1024, le=65535)
    # Jammy Mobile through Tailscale Serve: this PC's tailnet name, e.g. "laptop.tail1234.ts.net".
    # The API still listens on 127.0.0.1 only; this is just the one other name it answers to.
    remote_host: str = ""

    @field_validator("remote_host")
    @classmethod
    def _tailnet_name(cls, v: str) -> str:
        v = v.strip().lower()
        if v and not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net", v):
            raise ValueError("remote_host must be this PC's Tailscale name, ending in .ts.net")
        return v

    @field_validator("host")
    @classmethod
    def _local_only(cls, v: str) -> str:
        if v not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("API must bind to localhost only")
        return v


class SpotifyConfig(_S):
    client_id: str | None = None  # from developer.spotify.com; not a secret (PKCE)
    # spicetify: the JammyVoice extension inside the Spotify app; web: your Spotify account
    # (needs Premium); search: only open Spotify's search
    control: Literal["spicetify", "web", "search"] = "spicetify"
    link_port: int = Field(8766, ge=1024, le=65535)  # 127.0.0.1 only


class RoutineStep(_S):
    tool: str | None = None
    args: dict = {}
    say: str | None = None  # "{a}" = how it addresses you

    @model_validator(mode="after")
    def _one(self) -> "RoutineStep":
        if (self.tool is None) == (self.say is None):
            raise ValueError("each step is either a tool (with args) or a say line")
        if self.tool is not None:
            from jammyvoice.tools.args import ARG_MODELS

            if self.tool not in ARG_MODELS:
                raise ValueError(f"there is no tool called {self.tool}")
            ARG_MODELS[self.tool].model_validate(self.args)
        return self


class Routine(_S):
    phrases: list[str] = Field(min_length=1)
    steps: list[RoutineStep] = Field(min_length=1)


class TutorialConfig(_S):
    """Tutorial mode: watch the screen and say the next step."""
    look_every_s: float = Field(4.0, ge=1.0, le=60.0)  # at most one look this often
    settle_s: float = Field(1.5, ge=0.5, le=10.0)  # how often the screen is compared (locally)
    idle_stop_min: float = Field(20.0, ge=1.0, le=240.0)  # stop after this long with no progress
    change_threshold: float = Field(2.0, gt=0, le=50.0)  # mean grey difference (0-255) that counts as a change


class VisualizeConfig(_S):
    """"Visualize": what I explained, drawn up as linked notes in an Obsidian vault of its own."""
    vault: str = ""  # empty = Documents/Jarvis


class CadConfig(_S):
    """3D models: OpenSCAD files written for you, rendered to STL for printing."""
    folder: str = ""  # empty = Documents/Jarvis 3D
    openscad: str = ""  # empty = found in Program Files; or the path to openscad.exe
    # where finished parts are shown: empty = JammyCORE's MACHINA when it's installed, else OpenSCAD;
    # a path to MACHINA.exe; or "off" = always OpenSCAD
    machina: str = ""


class LabConfig(_S):
    """Simulations: small Python files written for you, run in a sandbox, shown in PRISM."""
    folder: str = ""  # empty = Documents/Jarvis Lab
    prism: str = ""  # empty = JammyCORE's PRISM when it's installed; a path to PRISM.exe; or "off"


class HandsConfig(_S):
    """Hand control: move windows by pinching in front of a camera."""
    camera: str = "camo"  # part of the camera's name; Camo is your phone through Camo Studio
    mirror: bool = True  # the camera faces you, so your right is its left
    margin: float = 0.15  # the middle of the picture covers the whole screen
    mode: Literal["pointer", "windows"] = "pointer"  # pointer: the hand is the mouse. windows: pinch moves windows


class LearningConfig(_S):
    """What you mean by what I hear ("Sean" -> Chon). Things you teach outright are always kept."""
    auto: bool = True  # learn from "I meant ..." corrections too


class HolodeckConfig(_S):
    """The Holodeck: 3D models from Sketchfab in Edge, on this PC only."""
    port: int = 8768  # its own server on 127.0.0.1; never forwarded to phones
    max_faces: int = 500_000  # heavier models are skipped: this laptop's graphics are modest
    max_download_mb: int = 60
    max_unpacked_mb: int = 200
    cache_gb: float = 2.0  # the oldest unused models go past this
    calibration: list[float] | None = None  # "recalibrate hands": [x0, y0, x1, y1] of the camera picture


class HudConfig(_S):
    """The hand camera view: the camera with your hand skeleton and a ring menu, on this PC only."""
    port: int = 8769  # its own server on 127.0.0.1; never forwarded to phones
    # apps a clap never closes (Jarvis itself, the HUD and the desktop shell are always kept)
    keep: list[str] = ["explorer.exe", "claude.exe", "searchhost.exe", "startmenuexperiencehost.exe",
                       "shellexperiencehost.exe", "textinputhost.exe"]


class ProactiveConfig(_S):
    """JARVIS speaking first about what this PC can see (core/proactive.py). 0 turns a watcher off."""
    enabled: bool = True
    quiet_from: int = Field(23, ge=0, le=23)  # quiet hours, 24-hour clock: only an urgent battery warning
    quiet_until: int = Field(8, ge=0, le=23)
    battery_low: int = Field(20, ge=0, le=90)
    battery_critical: int = Field(10, ge=0, le=50)
    disk_low_pct: float = Field(10, ge=0, le=50)
    busy_pct: float = Field(90, ge=0, le=100)  # memory or processor this busy for two minutes
    downloads: bool = True
    downloads_dir: str = ""  # empty = your Downloads folder
    break_after_min: int = Field(120, ge=0, le=600)
    rain_likely: int = Field(60, ge=0, le=100)  # morning rain warning from this chance
    min_gap_s: float = Field(120, ge=0, le=3600)  # at least this long between unprompted tellings
    away_after_s: float = Field(300, ge=30, le=7200)  # no keyboard or mouse this long: you're away

    @model_validator(mode="after")
    def _critical_below_low(self) -> "ProactiveConfig":
        if self.battery_low and self.battery_critical >= self.battery_low:
            raise ValueError("battery_critical must be below battery_low")
        return self


class ServerWatchConfig(_S):
    """Watching the home server from this PC (core/serverwatch.py). No name = off."""
    host: str | None = Field(None, pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$")  # its name in Tailscale
    login: str | None = Field(None, pattern=r"^[a-z_][a-z0-9_-]{0,31}$")  # your user name on it: then I can investigate
    every_s: float = Field(60, ge=20, le=3600)
    fails: int = Field(3, ge=1, le=20)  # misses in a row before an alert


class NexusConfig(_S):
    """NEXUS, the deeper-intelligence service (docs/nexus-integration.md). Off unless switched on; JARVIS
    works the same without it. Its connection is an MCP server whose tools are kept away from the model:
    only the nexus_* tools use it."""
    enabled: bool = False
    server: McpServer | None = None
    connect_timeout_s: float = Field(30.0, ge=1, le=300)
    call_timeout_s: float = Field(20.0, ge=1, le=120)  # every contract call returns at once; jobs run on
    poll_s: float = Field(5.0, ge=1, le=60)  # how often open jobs are checked
    poll_max_s: float = Field(15.0, ge=1, le=300)  # backed off to this while nothing changes
    job_minutes: int = Field(60, ge=1, le=1440)  # a job's time limit unless asked otherwise
    context_chars: int = Field(4000, ge=0, le=20000)  # most context sent with a job
    share_facts: bool = True  # include the few remembered facts that match the objective
    announce: bool = True  # say when a job finishes or fails (a job that needs you is always shown)

    @model_validator(mode="after")
    def _needs_a_server(self) -> "NexusConfig":
        if self.enabled and self.server is None:
            raise ValueError("server: say how to reach NEXUS (command or url) before turning it on")
        if self.poll_max_s < self.poll_s:
            raise ValueError("poll_max_s can't be shorter than poll_s")
        return self


class AppConfig(_S):
    audio: AudioConfig = AudioConfig()
    wake: WakeConfig = WakeConfig()
    vad: VadConfig = VadConfig()
    stt: SttConfig = SttConfig()
    tts: TtsConfig = TtsConfig()
    brain: BrainConfig = BrainConfig()
    hotkeys: HotkeyConfig = HotkeyConfig()
    apps: dict[str, str] = {}
    files: FilesConfig = FilesConfig()
    web: WebConfig = WebConfig()
    commands: CommandsConfig = CommandsConfig()
    safety: SafetyConfig = SafetyConfig()
    ui: UiConfig = UiConfig()
    hud: HudConfig = HudConfig()
    api: ApiConfig = ApiConfig()
    spotify: SpotifyConfig = SpotifyConfig()
    tutorial: TutorialConfig = TutorialConfig()
    learning: LearningConfig = LearningConfig()
    visualize: VisualizeConfig = VisualizeConfig()
    cad: CadConfig = CadConfig()
    lab: LabConfig = LabConfig()
    hands: HandsConfig = HandsConfig()
    holodeck: HolodeckConfig = HolodeckConfig()
    mcp: McpConfig = McpConfig()
    nexus: NexusConfig = NexusConfig()
    proactive: ProactiveConfig = ProactiveConfig()
    server_watch: ServerWatchConfig = ServerWatchConfig()
    routines: dict[str, Routine] = {}
