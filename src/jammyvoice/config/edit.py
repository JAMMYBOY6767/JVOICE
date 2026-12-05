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
