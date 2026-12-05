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
    text = Path(path).read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    try:
        start = next(i for i, ln in enumerate(lines) if re.match(r"audio:\s*(#.*)?$", ln))
    except StopIteration:
        raise ValueError("config.yaml has no audio section") from None
    want = {"input_device": _value(input_device), "output_device": _value(output_device)}
    found = set()
    i = start + 1
    while i < len(lines) and (not lines[i].strip() or lines[i].startswith((" ", "\t", "#"))):
        m = re.match(r'''(\s+)(input_device|output_device):(\s*)("(?:[^"\\]|\\.)*"|'[^']*'|[^#]*?)(\s*#.*)?$''',
                     lines[i])
        if m and m.group(2) in want:
            indent, k, _, _, comment = m.groups()
            lines[i] = f"{indent}{k}: {want[k]}{comment or ''}"
            found.add(k)
        i += 1
    for k in ("input_device", "output_device"):
        if k not in found:  # missing key: add it at the top of the section
            lines.insert(start + 1, f"  {k}: {want[k]}")
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(nl.join(lines).encode("utf-8"))
    os.replace(tmp, path)
