"""The context packet sent with a job: small, built per job, redacted before it leaves.

It holds the objective, the last few things said (your words and JARVIS's replies only: never tool results,
web pages or files, which are outside text), and the few remembered facts that match. Anything that looks
like a secret is cut out. The screen is never included. Only the size and a hash are logged.
"""

import hashlib
import json
import re

from jammyvoice.safety.untrusted import _TAG
from jammyvoice.tools.longmemory import _SECRET

TURNS = 6
FACTS = 5
PIECE_MAX = 600


def redact(text: str) -> str:
    return _SECRET.sub("[removed]", text)


def build_packet(objective: str, messages: list[dict], facts: list[str], max_chars: int) -> dict:
    """messages: session memory (OpenAI-style dicts). facts: remembered facts already chosen as relevant."""
    turns: list[dict] = []
    for m in reversed(messages):
        if len(turns) >= TURNS:
            break
        role, content = m.get("role"), m.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
            continue  # tool calls and their results stay here: they can carry outside text
        if _TAG.search(content):
            continue
        turns.append({"role": role, "text": redact(content.strip())[:PIECE_MAX], "from": "conversation"})
    turns.reverse()
    packet = {
        "objective_source": "the user's own words",
        "conversation": turns,
        "facts": [{"text": redact(f)[:PIECE_MAX], "from": "remembered at the user's request"} for f in facts[:FACTS]],
    }
    while len(json.dumps(packet)) > max_chars and (packet["conversation"] or packet["facts"]):
        (packet["conversation"] or packet["facts"]).pop(0)  # oldest first; facts go last
    if len(json.dumps(packet)) > max_chars:
        packet = {}
    return packet


def fingerprint(packet: dict) -> dict:
    """What the log may say about a packet: its size and a short hash, never its contents."""
    raw = json.dumps(packet, sort_keys=True).encode()
    return {"context_chars": len(raw), "context_hash": hashlib.sha256(raw).hexdigest()[:12]}
