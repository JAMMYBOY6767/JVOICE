"""Argument models for every tool in spec section 6.

Every model forbids extra fields, and every number and string is bounded: the LLM
can only ever hand a tool values these models accept. Blocked tools have no model.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AnyUrl, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from jammyvoice.core.palette import THEMES


class _A(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class NoArgs(_A):
    pass


class OpenApp(_A):
    alias: Short = Field(description="The app the user named, as they said it (any installed app or desktop "
                               "shortcut works, e.g. 'oderso', 'spotify', 'browser').")


class FocusApp(OpenApp):
    pass


class CloseApp(OpenApp):
    pass


class VolumeSet(_A):
    level: int = Field(ge=0, le=100, description="Volume percent, 0-100.")


class VolumeStep(_A):
    delta: int = Field(ge=-50, le=50, description="Change in percent, e.g. 10 or -10.")


class Mute(_A):
    on: bool | None = Field(None, description="true = mute, false = unmute, null = toggle.")
    who: Literal["pc", "jarvis"] = Field("pc", description="pc = all the computer's sound. jarvis = only your own voice "
                                         "('mute yourself'): films and music carry on")


class Media(_A):
    action: Literal["play_pause", "next", "previous", "stop"]


InfoField = Literal["cpu", "ram", "disk", "battery", "temps", "gpu"]


class SystemInfo(_A):
    fields: list[InfoField] = Field(default_factory=lambda: ["cpu", "ram", "disk", "battery"], min_length=1, max_length=6)


class OpenUrl(_A):
    url: AnyUrl

    @field_validator("url")
    @classmethod
    def _web_only(cls, v: AnyUrl) -> AnyUrl:
        if v.scheme not in ("http", "https"):
            raise ValueError("only http(s) links can be opened")
        return v


class WebSearch(_A):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ReadWebpage(_A):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class News(_A):
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None


class Weather(_A):
    place: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    day: Literal["today", "tomorrow"] = "today"


def _s(lo: int, hi: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=lo, max_length=hi)]


class ReadFile(_A):
    name: _s(1, 260) = Field(description="A file name as the user said it ('my resume', 'notes.txt') or a path")


class AppendToFile(_A):
    name: _s(1, 200) = Field(description="Which text file, as the user said it ('shopping list')")
    text: _s(1, 2000)


class TakeNote(_A):
    text: _s(1, 2000)


class Lookup(_A):
    query: _s(1, 120)


class Define(_A):
    word: _s(1, 60)


class LookAtScreen(_A):
    question: _s(0, 300) = Field("What's on my screen?", description="What the user wants to know about the screen")


class WindowAction(_A):
    action: Literal["left", "right", "top", "bottom", "maximize", "minimize", "restore", "next_screen",
                    "minimize_all"]
    app: _s(1, 80) | None = Field(None, description="An app by name; empty = the window the user is using")


class SpotifyPlay(_A):
    query: _s(1, 120)
    kind: Literal["track", "album", "artist", "playlist", "liked"] = "track"  # liked: your liked songs


class SpotifySavePlaylist(_A):
    name: _s(1, 60) = Field(description="What the user calls the playlist ('best music ever')")
    link: _s(10, 300) = Field(description="Its Spotify share link or URI, copied exactly as the user gave it")


HandAction = Literal["click", "double_click", "right_click", "scroll_up", "scroll_down"]


class HandControl(_A):
    on: bool = Field(True, description="false = turn hand control off")
    mode: Literal["pointer", "windows"] | None = Field(
        None, description="pointer = the hand is the mouse (pinch clicks); windows = pinch to grab and move windows")
    action: HandAction | None = Field(
        None, description="a click or scroll at the hand's cursor, by voice (pointer mode)")


HoloAction = Literal["activate", "close", "hybrid", "full", "show", "next", "previous", "explode", "assemble",
                     "select", "explain", "xray", "compare", "library", "reset", "recalibrate", "hands", "add", "remove"]


class Holodeck(_A):
    action: HoloAction = Field(description="activate/close the Holodeck, hybrid = in a window, full = full screen, "
                               "show = find and show a 3D model, next/previous = other search results, explode/"
                               "assemble = take apart/put back, select = pick a part, explain = explain the selected "
                               "part, xray, add (or compare) = put another model next to what's already shown, e.g. a brain next to the "
                               "heart, remove = take one model off, library = models already downloaded, "
                               "reset, recalibrate = re-fit the hands, hands = hands on the holodeck or desktop")
    query: str | None = Field(None, max_length=120, description="for show/add/compare: what to find, e.g. 'RTX 5090'; for remove: which "
                       "model (empty = the newest, 'all' = everything)")
    part: str | None = Field(None, max_length=80, description="for select: the part's name")
    on: bool | None = Field(None, description="for xray: on or off")
    target: Literal["holodeck", "desktop"] | None = Field(None, description="for hands")

    @model_validator(mode="after")
    def _needs(self):
        if self.action in ("show", "compare", "add") and not (self.query or "").strip():
            raise ValueError("say what to show")
        if self.action == "select" and not (self.part or "").strip():
            raise ValueError("say which part")
        if self.action == "hands" and self.target is None:
            raise ValueError("holodeck or desktop?")
        return self


Capability = Literal["scout", "atlas", "autopilot", "overwatch", "mentor"]


class NexusDelegate(_A):
    objective: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)] = Field(
        description="What NEXUS should do, in the user's own words, complete enough to work on alone")
    capability: Capability = Field("scout", description=(
        "scout: research the web or GitHub and write it up; atlas: organise or look through long-term notes; "
        "autopilot: write, fix or test code; overwatch: plan a desktop automation; mentor: make a learning plan"))
    folders: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = Field(
        [], max_length=10, description="Only for autopilot: the project folders the user named for this job")


class NexusJob(_A):
    job: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = Field(
        "", description="Which job, in a few of the user's words ('the camera report'); empty = the latest one")


class NexusAnswer(_A):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] = Field(
        description="The user's answer to the question NEXUS asked, in their words")
    job: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class NexusQuiet(_A):
    on: bool = Field(True, description="true: stop announcing finished and failed NEXUS jobs; false: announce them again")


class NexusRecall(_A):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)] = Field(
        description="What to look up in the long-term notes (ATLAS)")


class UpdatesPause(_A):
    minutes: int = Field(60, ge=0, le=1440, description="How long to keep quiet about things you notice; 0 = start again")


class HandHud(_A):
    on: bool = Field(True, description="true to show the hand camera view (the camera with the hand skeleton and a "
                                       "menu of News, PC, Clock and Weather when both hands are held out), false to hide it")


class SpotifyLike(_A):
    on: bool = Field(True, description="false = remove it from Liked Songs")


class SpotifyQueue(_A):
    query: _s(1, 120)


class SpotifyShuffle(_A):
    on: bool | None = Field(None, description="Leave out to flip it")


class PhoneNotify(_A):
    text: _s(1, 500) = Field(description="Exactly what the notification should say")


class Remember(_A):
    text: _s(3, 200)


class Recall(_A):
    query: str | None = Field(None, max_length=100, description="What to look for; leave out for everything")


class Forget(_A):
    what: _s(1, 200) = Field(description="Words from the thing to forget, or 'everything'")


class MakeShortcut(_A):
    phrase: _s(2, 60) = Field(description="What the user will say, e.g. 'Minecraft Bedrock'")
    does: _s(2, 200) = Field(description="What to do instead, as a spoken request, e.g. 'open OderSo launcher'")
    edit: bool = Field(False, description="True when changing a shortcut the user already has")


class RemoveShortcut(_A):
    phrase: _s(1, 60)


class LearnedForget(_A):
    word: _s(1, 40) = Field(description="The word or name to stop reinterpreting, as heard or as meant")


class DjPlay(_A):
    mood: str = Field("", max_length=80, description="A preset (late night, gaming, focus, energetic, chill, "
                      "cinematic, discovery, minecraft building, coding, relaxing) or any mood in words")
    count: int = Field(5, ge=3, le=10)
    start_now: bool = Field(False, description="true only if the user asked to play it now / switch the music; "
                            "otherwise it's queued after what's playing")


class MusicRate(_A):
    stars: int = Field(ge=1, le=5)


class TasteEdit(_A):
    action: Literal["add", "remove"]
    which: Literal["likes", "dislikes"]
    value: _s(1, 40) = Field(description="A genre or artist")


class GameStart(_A):
    game: Literal["trivia", "music_trivia", "riddles", "twenty_questions", "would_you_rather", "guess_the_song",
                  "guess_the_artist", "roulette", "random"]
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    rounds: int = Field(5, ge=1, le=10)
    genre: str = Field("", max_length=40, description="For music games: a genre to stick to")


class KnowledgeView(_A):
    view: Literal["universe", "hologram"] = Field("universe", description="universe = the knowledge "
                                                  "universe art piece; hologram = the cyan 3D graph")


class PhoneOpenMusic(_A):
    query: _s(1, 120)
    # "app": just open the music app itself (query is then its name)
    kind: Literal["search", "artist", "song", "album", "playlist", "liked", "app"] = "search"


class Visualize(_A):
    topic: str = Field("", max_length=200, description="What to draw up. Empty = what was just explained")
    material: str = Field("", max_length=4000, description="Text the user dictated to be drawn up as it is")


class Model3D(_A):
    description: _s(3, 2000) = Field(description="The part to make, with every size and part the user gave (or "
                                     "look_at_screen saw), e.g. 'a 40 mm cable clip for a 6 mm cable'")


class Model3DEdit(_A):
    change: _s(2, 600) = Field(description="What to change, e.g. 'make it 10 mm taller', 'label each part'")
    model: str = Field("", max_length=80, description="Which model, by the name the user said, e.g. 'smart "
                       "glasses'. Empty = the last one made.")


class Simulate(_A):
    description: _s(3, 2000) = Field(description="The experiment to simulate, with every value the user gave, e.g. "
                                     "'a pendulum 1.5 m long with air resistance', 'how a rumour spreads in a "
                                     "town of 10,000'")


class SimulateEdit(_A):
    change: _s(2, 600) = Field(description="What to change, e.g. 'add air resistance', 'plot the energy too'")
    experiment: str = Field("", max_length=80, description="Which simulation, by the name the user said. Empty = "
                            "the last one made.")


class GameAnswer(_A):
    text: _s(1, 200)


class TutorialStart(_A):
    goal: str = Field("", max_length=200,
                      description="What the user wants to do, e.g. 'install OBS'. Empty if they didn't say.")


class VoiceSpeed(_A):
    change: Literal["faster", "slower", "normal"] | None = None
    speed: float | None = Field(None, ge=0.5, le=2.0, description="An exact speed, 1.0 = normal")


class Calculate(_A):
    sum: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = Field(
        description="Numbers with + - * / ^, brackets, sqrt and %, e.g. (18.50*4)*1.2 or 15% of 80")


Level = Annotated[int, Field(ge=0, le=100)] | Literal["more", "less"]
Colour = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=40)]


class ChangeSettings(_A):
    """Only what the user could undo with a word. Permissions, keys, devices and connections aren't here."""
    theme: Literal[tuple(i for i, *_ in THEMES)] | None = Field(
        None, description="arc = the original blue, iron = Iron Man red and gold")
    main_colour: Colour | None = Field(None, description="The orb and buttons, #RRGGBB or a plain colour name. Give second_colour too to recolour everything")
    second_colour: Colour | None = Field(None, description="The frame and background tint: a name or #RRGGBB")
    background: Literal["tinted", "black"] | None = None
    animations: Literal["windows", "on", "off"] | None = None
    humour: Level | None = Field(None, description="0-100, or more / less")
    sarcasm: Level | None = None
    sophistication: Level | None = Field(None, description="How posh your words are")
    sir: Level | None = Field(None, description='How often you say "sir"; 0 = never')
    speed: float | None = Field(None, ge=0.5, le=2.0, description="Talking speed, 1.0 = normal")
    speak: bool | None = Field(None, description="false = answer on screen only")
    home_town: Short | None = None
    hearing: Literal["fast", "balanced", "accurate"] | None = None
    start_with_windows: bool | None = None


class ScreenControl(_A):
    action: Literal["click", "scroll", "show_numbers", "hide_numbers"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = Field(
        None, description="click: the words on the button, link, tab or box")
    number: int | None = Field(None, ge=1, le=99, description="click: a number from show_numbers, instead of a name")
    double: bool = False
    direction: Literal["up", "down"] = "down"
    amount: Literal["bit", "page", "lot", "end"] = "page"


class FindFiles(_A):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    limit: int = Field(5, ge=1, le=20)


class OpenPath(_A):
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=260)]


class CreateFile(_A):
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = Field(
        description="File name, optionally in a folder: 'shopping list.txt', 'Desktop/notes.md', 'work/plan.txt'. "
                    "Relative paths go in Documents. No extension = .txt.")
    text: Annotated[str, StringConstraints(max_length=100_000)] = Field("", description="What to put in the file.")


class CreateFolder(_A):
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = Field(
        description="Folder name, e.g. 'Projects' or 'Desktop/Photos 2026'. Relative paths go in Documents.")


class ClipboardWrite(_A):
    text: Annotated[str, StringConstraints(max_length=10_000)]


class TypeText(_A):
    text: Annotated[str, StringConstraints(min_length=1, max_length=2_000)]


class TimerSet(_A):
    seconds: int = Field(ge=1, le=86_400)
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""


class ReminderSet(_A):
    at: datetime
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TimerCancel(_A):
    id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]


class Power(_A):
    action: Literal["sleep", "shutdown", "restart"]


class RunCommand(_A):
    argv: list[Annotated[str, StringConstraints(min_length=1, max_length=200)]] = Field(min_length=1, max_length=20)


class Escalate(_A):
    reason: Annotated[str, StringConstraints(max_length=200)] = ""


ARG_MODELS: dict[str, type[BaseModel]] = {
    "time_now": NoArgs,
    "date_today": NoArgs,
    "volume_set": VolumeSet,
    "volume_step": VolumeStep,
    "mute": Mute,
    "media": Media,
    "system_info": SystemInfo,
    "open_app": OpenApp,
    "focus_app": FocusApp,
    "close_app": CloseApp,
    "open_url": OpenUrl,
    "web_search": WebSearch,
    "read_webpage": ReadWebpage,
    "ask_web": WebSearch,
    "remember": Remember,
    "make_shortcut": MakeShortcut,
    "list_shortcuts": NoArgs,
    "remove_shortcut": RemoveShortcut,
    "recall": Recall,
    "forget": Forget,
    "news": News,
    "paste": NoArgs,
    "read_file": ReadFile,
    "append_to_file": AppendToFile,
    "take_note": TakeNote,
    "current_page": NoArgs,
    "lookup": Lookup,
    "define": Define,
    "look_at_screen": LookAtScreen,
    "window": WindowAction,
    "spotify_play": SpotifyPlay,
    "voice_speed": VoiceSpeed,
    "calculate": Calculate,
    "screen_control": ScreenControl,
    "health_check": NoArgs,
    "server_status": NoArgs,
    "server_investigate": NoArgs,
    "server_restart": NoArgs,
    "backup_now": NoArgs,
    "phone_notify": PhoneNotify,
    "change_settings": ChangeSettings,
    "tutorial_start": TutorialStart,
    "tutorial_stop": NoArgs,
    "tutorial_next": NoArgs,
    "learned_list": NoArgs,
    "learned_forget": LearnedForget,
    "learned_clear": NoArgs,
    "dj_play": DjPlay,
    "dj_why": NoArgs,
    "music_rate": MusicRate,
    "taste_show": NoArgs,
    "taste_edit": TasteEdit,
    "taste_clear": NoArgs,
    "game_start": GameStart,
    "game_answer": GameAnswer,
    "game_stop": NoArgs,
    "game_again": NoArgs,
    "visualize": Visualize,
    "model_3d": Model3D,
    "model_3d_edit": Model3DEdit,
    "simulate": Simulate,
    "simulate_edit": SimulateEdit,
    "phone_open_music": PhoneOpenMusic,
    "pair_phone": NoArgs,
    "phones_forget": NoArgs,
    "knowledge_view": KnowledgeView,
    "spotify_now_playing": NoArgs,
    "spotify_like": SpotifyLike,
    "spotify_save_playlist": SpotifySavePlaylist,
    "hand_control": HandControl,
    "holodeck": Holodeck,
    "hand_hud": HandHud,
    "updates_pause": UpdatesPause,
    "updates_recent": NoArgs,
    "nexus_delegate": NexusDelegate,
    "nexus_jobs": NoArgs,
    "nexus_result": NexusJob,
    "nexus_cancel": NexusJob,
    "nexus_answer": NexusAnswer,
    "nexus_quiet": NexusQuiet,
    "nexus_recall": NexusRecall,
    "close_all_apps": NoArgs,
    "spotify_queue": SpotifyQueue,
    "spotify_shuffle": SpotifyShuffle,
    "weather": Weather,
    "find_files": FindFiles,
    "open_file": OpenPath,
    "open_folder": OpenPath,
    "create_file": CreateFile,
    "create_folder": CreateFolder,
    "screenshot": NoArgs,
    "clipboard_read": NoArgs,
    "clipboard_write": ClipboardWrite,
    "type_text": TypeText,
    "timer_set": TimerSet,
    "reminder_set": ReminderSet,
    "timer_list": NoArgs,
    "timer_cancel": TimerCancel,
    "lock_screen": NoArgs,
    "power": Power,
    "run_command": RunCommand,
    "escalate": Escalate,
}
