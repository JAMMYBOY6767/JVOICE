"""Join streamed tool-call fragments into whole calls (OpenAI streaming format)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from jammyvoice.brain.client import ToolCallDelta


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args_json: str


def assemble(deltas: Iterable[ToolCallDelta]) -> list[ToolCall]:
    parts: dict[int, dict] = {}
    for d in deltas:
        p = parts.setdefault(d.index, {"id": None, "name": None, "args": []})
        p["id"] = p["id"] or d.id
        p["name"] = p["name"] or d.name  # sent once, in the first fragment
        p["args"].append(d.args_fragment)
    return [
        ToolCall(p["id"] or f"call_{uuid.uuid4().hex[:8]}", p["name"] or "", "".join(p["args"]))
        for _, p in sorted(parts.items())
    ]
