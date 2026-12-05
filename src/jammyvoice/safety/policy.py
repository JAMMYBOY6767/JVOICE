"""Tool safety classes. The hard-blocked set can never be loosened by config."""

from enum import StrEnum


class SafetyClass(StrEnum):
    SAFE = "SAFE"
    CONFIRM = "CONFIRM"
    BLOCKED = "BLOCKED"


HARD_BLOCKED: frozenset[str] = frozenset(
    {"delete_file", "registry_edit", "install_software", "send_message", "send_email"}
)


class Policy:
    """Tool name -> class. Anything not listed is BLOCKED; HARD_BLOCKED always is."""

    def __init__(self, classes: dict[str, SafetyClass]):
        self._classes = dict(classes)

    @classmethod
    def from_config(cls, safety_cfg) -> "Policy":
        return cls(safety_cfg.tools)

    def class_of(self, tool: str) -> SafetyClass:
        if tool in HARD_BLOCKED:
            return SafetyClass.BLOCKED
        return SafetyClass(self._classes.get(tool, SafetyClass.BLOCKED))

    def allowed_names(self) -> list[str]:
        return [n for n in self._classes if self.class_of(n) is not SafetyClass.BLOCKED]
