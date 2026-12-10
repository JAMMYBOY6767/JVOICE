"""Tool safety classes. The hard-blocked set can never be loosened by config, and the
always-confirm set can never be made SAFE."""

from enum import StrEnum


class SafetyClass(StrEnum):
    SAFE = "SAFE"
    CONFIRM = "CONFIRM"
    BLOCKED = "BLOCKED"


HARD_BLOCKED: frozenset[str] = frozenset(
    {"delete_file", "registry_edit", "send_message", "send_email"}
)
# Allowed only with a yes, every time: config may block these but never make them SAFE.
# Installing software was BLOCKED until the user asked for it with consent (2026-12-07).
# Running programs, shutting down, and letting a phone in are locked to "ask first" too (2026-12-10):
# the desktop app can change permissions, and these must never become silent.
ALWAYS_CONFIRM: frozenset[str] = frozenset({"install_software", "run_command", "power", "pair_phone"})


def lock_of(tool: str) -> str | None:
    """Why a tool's level can't be loosened: "never" (always blocked) or "ask" (never SAFE)."""
    if tool in HARD_BLOCKED:
        return "never"
    if tool in ALWAYS_CONFIRM:
        return "ask"
    return None


class Policy:
    """Tool name -> class. Anything not listed is BLOCKED; HARD_BLOCKED always is.

    Tools that appear at runtime (MCP servers) are added with add(); they default to CONFIRM."""

    def __init__(self, classes: dict[str, SafetyClass]):
        self._classes = dict(classes)
        self._runtime: dict[str, SafetyClass] = {}

    @classmethod
    def from_config(cls, safety_cfg) -> "Policy":
        return cls(safety_cfg.tools)

    def add(self, tool: str, klass: SafetyClass = SafetyClass.CONFIRM) -> None:
        if tool in self._classes or tool in HARD_BLOCKED or tool in ALWAYS_CONFIRM:
            raise ValueError(f"{tool} is a built-in tool")
        self._runtime[tool] = SafetyClass(klass)

    def set(self, tool: str, klass: SafetyClass) -> None:
        """Change a built-in tool's class now (the desktop app's Permissions page). The locks hold."""
        klass = SafetyClass(klass)
        if tool in self._runtime:
            raise ValueError(f"{tool} belongs to an MCP server; set it in Connections")
        if tool in HARD_BLOCKED and klass is not SafetyClass.BLOCKED:
            raise ValueError(f"{tool} is never allowed")
        if tool in ALWAYS_CONFIRM and klass is SafetyClass.SAFE:
            raise ValueError(f"{tool} always asks first")
        self._classes[tool] = klass

    def is_runtime(self, tool: str) -> bool:
        return tool in self._runtime

    def remove(self, tool: str) -> None:
        self._runtime.pop(tool, None)

    def class_of(self, tool: str) -> SafetyClass:
        if tool in HARD_BLOCKED:
            return SafetyClass.BLOCKED
        klass = SafetyClass(self._classes.get(tool, self._runtime.get(tool, SafetyClass.BLOCKED)))
        if tool in ALWAYS_CONFIRM and klass is SafetyClass.SAFE:
            return SafetyClass.CONFIRM
        return klass

    def allowed_names(self) -> list[str]:
        return [n for n in (*self._classes, *self._runtime) if self.class_of(n) is not SafetyClass.BLOCKED]
