"""A small JSON Schema checker for MCP tool arguments (no dependency).

Covers what MCP servers put in inputSchema: type (incl. lists of types), properties,
required, additionalProperties, enum, const, items, min/max length, minimum/maximum,
exclusive bounds, minItems/maxItems, pattern, anyOf/oneOf/allOf. Unknown keywords are
ignored, so a schema this doesn't understand only checks less, never crashes.
"""

import re
from typing import Any

MAX_DEPTH = 20

_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool)
    or (isinstance(v, float) and v.is_integer()),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def validate(schema: Any, value: Any) -> list[str]:
    """Problems with value against schema, as 'path: what' lines. Empty = fine."""
    out: list[str] = []
    _check(schema, value, "args", out, 0)
    return out[:8]


def _check(s: Any, v: Any, path: str, out: list[str], depth: int) -> None:
    if depth > MAX_DEPTH:
        out.append(f"{path}: nested too deeply")
        return
    if s is False:
        out.append(f"{path}: not allowed")
        return
    if not isinstance(s, dict):
        return
    t = s.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_TYPES.get(x, lambda _v: True)(v) for x in types):
            out.append(f"{path}: should be {' or '.join(map(str, types))}")
            return
    if "enum" in s and isinstance(s["enum"], list) and v not in s["enum"]:
        out.append(f"{path}: must be one of {', '.join(map(repr, s['enum'][:10]))}")
    if "const" in s and v != s["const"]:
        out.append(f"{path}: must be {s['const']!r}")
    if isinstance(v, str):
        if isinstance(s.get("minLength"), int) and len(v) < s["minLength"]:
            out.append(f"{path}: shorter than {s['minLength']} characters")
        if isinstance(s.get("maxLength"), int) and len(v) > s["maxLength"]:
            out.append(f"{path}: longer than {s['maxLength']} characters")
        if isinstance(s.get("pattern"), str):
            try:
                if not re.search(s["pattern"], v):
                    out.append(f"{path}: doesn't match the expected pattern")
            except re.error:
                pass
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        for key, bad, word in (("minimum", lambda b: v < b, "at least"), ("maximum", lambda b: v > b, "at most"),
                               ("exclusiveMinimum", lambda b: v <= b, "more than"),
                               ("exclusiveMaximum", lambda b: v >= b, "less than")):
            b = s.get(key)
            if isinstance(b, (int, float)) and not isinstance(b, bool) and bad(b):
                out.append(f"{path}: must be {word} {b}")
    if isinstance(v, list):
        if isinstance(s.get("minItems"), int) and len(v) < s["minItems"]:
            out.append(f"{path}: needs at least {s['minItems']} items")
        if isinstance(s.get("maxItems"), int) and len(v) > s["maxItems"]:
            out.append(f"{path}: at most {s['maxItems']} items")
        if isinstance(s.get("items"), dict):
            for i, x in enumerate(v[:200]):
                _check(s["items"], x, f"{path}[{i}]", out, depth + 1)
    if isinstance(v, dict):
        props = s.get("properties") if isinstance(s.get("properties"), dict) else {}
        for r in s.get("required") or []:
            if isinstance(r, str) and r not in v:
                out.append(f"{path}.{r}: required")
        extra = s.get("additionalProperties", True)
        for k, x in v.items():
            if k in props:
                _check(props[k], x, f"{path}.{k}", out, depth + 1)
            elif extra is False:
                out.append(f"{path}.{k}: not an argument of this tool")
            elif isinstance(extra, dict):
                _check(extra, x, f"{path}.{k}", out, depth + 1)
    for key in ("allOf",):
        for sub in s.get(key) or []:
            _check(sub, v, path, out, depth + 1)
    for key in ("anyOf", "oneOf"):
        subs = s.get(key)
        if isinstance(subs, list) and subs:
            if not any(not _quiet(sub, v, depth + 1) for sub in subs):
                out.append(f"{path}: doesn't match any allowed form")


def _quiet(s: Any, v: Any, depth: int) -> list[str]:
    o: list[str] = []
    _check(s, v, "", o, depth)
    return o
