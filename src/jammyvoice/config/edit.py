"""Small, careful edits to config.yaml from the settings window. Only the value is
replaced: the user's comments, order and line endings stay as they are."""

import json
import os
import re
from pathlib import Path


def _value(v: str | None) -> str:
    return "null" if v is None else json.dumps(v, ensure_ascii=False)  # a JSON string is valid YAML


def set_audio(path: Path, input_device: str | None, output_device: str | None) -> None:
    """Point audio.input_device / audio.output_device at these names (None = Windows default)."""
    set_values(path, "audio", {"input_device": input_device, "output_device": output_device})


def set_mcp(path: Path, mcp: dict) -> None:
    """Write the whole mcp: section (Settings > Connections). Every other line stays as it is."""
    text = Path(path).read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)

    def j(v) -> str:
        return json.dumps(v, ensure_ascii=False)  # JSON is valid YAML, quotes and all

    block = ["mcp:                        # MCP connections: their tools become Jarvis's tools (Settings > Connections)"]
    for k in ("connect_timeout_s", "call_timeout_s"):
        if k in mcp:
            block.append(f"  {k}: {j(mcp[k])}")
    servers = mcp.get("servers") or {}
    if not servers:
        block.append("  servers: {}")
    else:
        block.append("  servers:")
        for name, sv in servers.items():
            block.append(f"    {j(name)}:")
            for k in ("command", "url", "env", "headers", "enabled", "tools"):
                if k in sv and sv[k] not in (None, "", [], {}):
                    block.append(f"      {k}: {j(sv[k])}")
    try:
        start = next(i for i, ln in enumerate(lines) if re.match(r"mcp:\s*(#.*)?$", ln))
    except StopIteration:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += [""] + block + [""]
    else:
        end = start + 1
        while end < len(lines) and (not lines[end].strip() or lines[end].startswith((" ", "\t"))):
            end += 1
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1  # keep the blank line before the next section
        lines[start:end] = block
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(nl.join(lines).encode("utf-8"))
    os.replace(tmp, path)


def set_tool_class(path: Path, tool: str, klass: str) -> None:
    """safety.tools.<tool>: SAFE / CONFIRM / BLOCKED. The line's comment stays; a new tool gets a line."""
    if klass not in ("SAFE", "CONFIRM", "BLOCKED") or not re.fullmatch(r"[a-z0-9_]{1,64}", tool):
        raise ValueError("bad tool or class")
    text = Path(path).read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    try:
        sec = next(i for i, ln in enumerate(lines) if re.match(r"safety:\s*(#.*)?$", ln))
        start = next(i for i in range(sec + 1, len(lines)) if re.match(r"  tools:\s*(#.*)?$", lines[i]))
    except StopIteration:
        raise ValueError("config.yaml has no safety.tools section") from None
    i, done = start + 1, False
    while i < len(lines) and (not lines[i].strip() or lines[i].startswith("    ") or lines[i].lstrip().startswith("#")):
        m = re.match(r"(    )" + re.escape(tool) + r":(\s*)(SAFE|CONFIRM|BLOCKED)(.*)$", lines[i])
        if m:
            lines[i] = f"{m.group(1)}{tool}:{m.group(2)}{klass}{m.group(4)}"
            done = True
            break
        i += 1
    if not done:
        lines.insert(start + 1, f"    {tool}: {klass}")
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(nl.join(lines).encode("utf-8"))
    os.replace(tmp, path)


def set_env(path: Path, key: str, value: str) -> None:
    """Set KEY=value in a .env file, keeping every other line and the file's line endings; an empty
    value removes the key. The value is never logged or put in an error."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key or "") or any(c in value for c in "\r\n\0"):
        raise ValueError("not a valid .env entry")
    p = Path(path)
    text = p.read_bytes().decode("utf-8") if p.exists() else ""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl) if text else []
    if lines and lines[-1] == "":
        lines.pop()
    mine = re.compile(r"\s*(?:export\s+)?" + re.escape(key) + r"\s*=")
    kept: list[str] = []
    done = False
    for ln in lines:
        if mine.match(ln):
            if value and not done:
                kept.append(f"{key}={value}")
                done = True
            continue
        kept.append(ln)
    if value and not done:
        kept.append(f"{key}={value}")
    tmp = Path(str(p) + ".tmp")
    tmp.write_bytes((nl.join(kept) + nl if kept else "").encode("utf-8"))
    os.replace(tmp, p)


def ensure_section(path: Path, section: str) -> None:
    """Add an empty top-level section at the end of config.yaml if it isn't there."""
    text = Path(path).read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    if re.search(r"(?m)^" + re.escape(section) + r":\s*(#.*)?\r?$", text):
        return
    if text and not text.endswith(nl):
        text += nl
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes((text + section + ":" + nl).encode("utf-8"))
    os.replace(tmp, path)


def set_values(path: Path, section: str, values: dict[str, str | None]) -> None:
    """Set top-level-section keys (section.key: value), keeping everything else as it is."""
    text = Path(path).read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    try:
        start = next(i for i, ln in enumerate(lines) if re.match(re.escape(section) + r":\s*(#.*)?$", ln))
    except StopIteration:
        raise ValueError(f"config.yaml has no {section} section") from None
    want = {k: _value(v) for k, v in values.items()}
    keys = "|".join(re.escape(k) for k in want)
    found = set()
    i = start + 1
    while i < len(lines) and (not lines[i].strip() or lines[i].startswith((" ", "\t", "#"))):
        m = re.match(r'''(\s+)(''' + keys + r'''):(\s*)("(?:[^"\\]|\\.)*"|'[^']*'|[^#]*?)(\s*#.*)?$''', lines[i])
        if m and m.group(2) in want and len(m.group(1)) == 2:  # the section's own keys, not nested ones
            indent, k, _, _, comment = m.groups()
            lines[i] = f"{indent}{k}: {want[k]}{comment or ''}"
            found.add(k)
        i += 1
    for k in want:
        if k not in found:  # missing key: add it at the top of the section
            lines.insert(start + 1, f"  {k}: {want[k]}")
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(nl.join(lines).encode("utf-8"))
    os.replace(tmp, path)
