"""Argument models for every tool in spec section 6.

Every model forbids extra fields, and every number and string is bounded: the LLM
can only ever hand a tool values these models accept. Blocked tools have no model.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AnyUrl, BaseModel, ConfigDict, Field, StringConstraints, field_validator


class _A(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class NoArgs(_A):
    pass


class OpenApp(_A):
    alias: Short = Field(description="App name from the user's alias list, e.g. 'browser', 'notepad'.")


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
    "news": News,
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
