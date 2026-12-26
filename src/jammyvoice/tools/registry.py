"""Registered tools. The only door from the LLM to the computer.

validate() turns raw model output (dict or JSON string) into a typed, bounded
argument object, or raises ToolArgError with a message the model can read and fix.
"""

import json
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError


@dataclass
class ToolResult:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    say: str = ""  # one short spoken line
    show: str | None = None  # longer text for the screen
    # what was looked up, for the log in the window: {"query": ..., "links": [{"title": ..., "url": ...}]}.
    # Never given to the model.
    web: dict[str, Any] | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    run: Callable[[BaseModel], Awaitable[ToolResult]]
    readback: Callable[[BaseModel], str] | None = None  # spoken before a CONFIRM action
    untrusted_output: bool = False  # output carries outside text (clipboard, files, web)
    params: dict | None = None  # the JSON schema the model sees, when it isn't args' own (MCP tools)
    # Before a CONFIRM: look things up and return the exact spoken readback (an installer's publisher,
    # an MCP server's name). Raising ToolArgError stops the call with that message; nothing runs.
    prepare: Callable[[BaseModel], Awaitable[str]] | None = None


class ToolArgError(Exception):
    def __init__(self, name: str, message: str):
        super().__init__(f"{name}: {message}")
        self.name, self.message = name, message


class Registry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name!r} registered twice")
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def names(self) -> list[str]:
        return list(self._tools)

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolArgError(name, f"unknown tool. Available: {', '.join(sorted(self._tools))}") from None

    def validate(self, name: str, raw: dict | str | None) -> BaseModel:
        tool = self.get(name)
        if isinstance(raw, str):
            try:
                raw = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError as e:
                raise ToolArgError(name, f"arguments are not valid JSON ({e.msg})") from None
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ToolArgError(name, "arguments must be a JSON object")
        try:
            return tool.args.model_validate(raw)
        except ValidationError as e:
            problems = "; ".join(f"{'.'.join(map(str, x['loc'])) or 'args'}: {x['msg']}" for x in e.errors())
            raise ToolArgError(name, f"invalid arguments: {problems}") from None

    def openai_schemas(self, names: Iterable[str]) -> list[dict]:
        out = []
        for n in names:
            t = self._tools.get(n)
            if t is None:
                continue  # blocked / unknown names never reach the model
            params = dict(t.params) if t.params is not None else t.args.model_json_schema()
            params.pop("title", None)
            out.append({"type": "function", "function": {"name": t.name, "description": t.description, "parameters": params}})
        return out
