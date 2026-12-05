"""Command allowlist. Entries are exact argv patterns; {host} matches one hostname
or IP token. Anything else is not allowlisted (and needs a spoken confirm)."""

import re

_HOST = re.compile(r"^(?!-)[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
_SLOTS = {"{host}": _HOST}


class CommandAllowlist:
    def __init__(self, patterns: list[str]):
        self._patterns = [p.split() for p in patterns]

    def allows(self, argv: list[str]) -> bool:
        return any(self._match(p, argv) for p in self._patterns)

    @staticmethod
    def _match(pattern: list[str], argv: list[str]) -> bool:
        if len(pattern) != len(argv):
            return False
        for p, a in zip(pattern, argv):
            slot = _SLOTS.get(p)
            if slot is not None:
                if not slot.match(a):
                    return False
            elif p.lower() != a.lower():  # Windows commands are case-insensitive
                return False
        return True
