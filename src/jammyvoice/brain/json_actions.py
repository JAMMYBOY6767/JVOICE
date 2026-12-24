"""Fallback for models without native tool calling: one JSON object per reply.

  {"action": "tool", "name": "<tool>", "args": {...}}
  {"action": "say", "text": "<what to say>"}
"""

import json
import re
import uuid
from dataclasses import dataclass

from jammyvoice.brain.toolcalls import ToolCall

JSON_INSTRUCTIONS = (
    'Reply with exactly one JSON object and nothing else. To use a tool: '
    '{"action": "tool", "name": "<tool name>", "args": {<arguments>}}. '
    'To speak: {"action": "say", "text": "<your reply>"}.'
)


@dataclass(frozen=True)
class FinalText:
    text: str


@dataclass(frozen=True)
class ParseError:
    reason: str


_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def parse_action(text: str) -> ToolCall | FinalText | ParseError:
    m = _FENCE.search(text)
    raw = m.group(1) if m else text.strip()
    if not m and not raw.startswith("{"):
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            return ParseError("reply was not a JSON object")
        raw = raw[start : end + 1]
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as e:
        return ParseError(f"reply was not valid JSON ({e.msg})")
    if not isinstance(obj, dict):
        return ParseError("reply JSON must be an object")
    action = obj.get("action")
    if action == "say" and isinstance(obj.get("text"), str):
        return FinalText(obj["text"])
    if action == "tool" and isinstance(obj.get("name"), str) and obj["name"]:
        args = obj.get("args", {})
        return ToolCall(f"call_{uuid.uuid4().hex[:8]}", obj["name"], json.dumps(args))
    return ParseError('"action" must be "tool" (with "name") or "say" (with "text")')


def written_calls(text: str) -> list[ToolCall]:
    """Tool calls a model with native tool calling wrote out as words all the same, like
    {"tool": "open_folder", "args": {"path": "..."}}. [] when it's anything else. They go through the same
    checks as any other call."""
    dec, out, i = json.JSONDecoder(), [], text.find("{")
    while i != -1:
        try:
            obj, end = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            return out
        if isinstance(obj, dict):
            if isinstance(obj.get("function"), dict):
                obj = obj["function"]
            name = next((obj[k] for k in ("tool", "name", "function") if isinstance(obj.get(k), str)), "")
            args = next((obj[k] for k in ("args", "arguments", "parameters") if k in obj), None)
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = None
            if re.fullmatch(r"\w{2,64}", name) and isinstance(args, dict):
                out.append(ToolCall(f"call_{uuid.uuid4().hex[:8]}", name, json.dumps(args)))
        i = text.find("{", end)
    return out
