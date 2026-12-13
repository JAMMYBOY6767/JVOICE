"""Session memory trimmed to a token budget, dropping whole turns oldest-first.

A turn = a user message plus everything after it (assistant, tool calls, tool
results) up to the next user message, so tool calls never lose their results.
"""

import json
from typing import Any

Msg = dict[str, Any]


def _tokens(m: Msg) -> int:
    n = len(m.get("content") or "")
    if m.get("tool_calls"):
        n += len(json.dumps(m["tool_calls"]))
    return n // 4 + 1


class SessionMemory:
    def __init__(self, max_tokens: int):
        self.max_tokens = max_tokens
        self._system: Msg | None = None
        self._msgs: list[Msg] = []

    def set_system(self, m: Msg) -> None:
        self._system = m

    def add(self, m: Msg) -> None:
        self._msgs.append(m)

    def clear(self) -> None:
        self._msgs.clear()

    def recent(self) -> list[Msg]:
        """A copy of the conversation so far (not the system prompt)."""
        return list(self._msgs)

    def _turns(self) -> list[list[Msg]]:
        turns: list[list[Msg]] = []
        for m in self._msgs:
            if m["role"] == "user" or not turns:
                turns.append([m])
            else:
                turns[-1].append(m)
        return turns

    def window(self) -> list[Msg]:
        head = [self._system] if self._system else []
        budget = self.max_tokens - sum(_tokens(m) for m in head)
        kept: list[list[Msg]] = []
        for turn in reversed(self._turns()):
            cost = sum(_tokens(m) for m in turn)
            if kept and cost > budget:
                break
            kept.insert(0, turn)
            budget -= cost
        return head + [m for t in kept for m in t]
