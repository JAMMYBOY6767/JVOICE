"""Tool safety classes. The hard-blocked set can never be loosened by config."""

from enum import StrEnum


class SafetyClass(StrEnum):
    SAFE = "SAFE"
    CONFIRM = "CONFIRM"
    BLOCKED = "BLOCKED"


HARD_BLOCKED: frozenset[str] = frozenset(
    {"delete_file", "registry_edit", "install_software", "send_message", "send_email"}
)
