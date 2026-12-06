"""Which brain answers: tier 0 grammar, tier 1 fast model, tier 2 big model.

None = nothing worth answering (empty / noise): no LLM call at all.
"""

import re
from dataclasses import dataclass
from typing import Literal

from jammyvoice.brain.fastpath import FastIntent, KillIntent, match, normalise
from jammyvoice.config.schema import BrainConfig

NOISE = {"uh", "um", "hmm", "mm", "you", "ah", "er", "oh"}
# something is being asked (rather than told): only then can length make it hard
_ASKS = re.compile(r"\?|(?:^|[.!?;]\s+|\b(?:so|okay|ok|now|and|but|then|jarvis),?\s+)"
                   r"(?:(?:can|could|would|will) you|how\b|what\b|which\b|who\b|where\b|when\b|why\b|help me|"
                   r"tell me|should i|give me|create|make|build|write|plan|compare|explain|work out|figure out|"
                   r"summari[sz]e|design|come up with|find)", re.I)
# "Visualize this. My routine is..." : the words after it are what to draw, no thinking needed first
_DICTATE = re.compile(r"^\W*(?:(?:please|can you|could you|jarvis)[ ,]+)*visuali[sz]e (?:this|the following|that)"
                      r"\b[\s,.:;!-]*(?P<m>\S.{30,})$", re.I | re.S)


@dataclass(frozen=True)
class Route:
    tier: Literal[0, 1, 2] | None
    intent: FastIntent | KillIntent | None = None
    reason: str = ""
    reasoning: bool = False
    preface: str = ""  # said before the answer ("Ah, Chon.")


def route(text: str, cfg: BrainConfig, aliases: set[str], routines: dict[str, str] | None = None) -> Route:
    """routines: spoken phrase (normalised) -> routine name."""
    t = normalise(text)
    w = t.split()
    if not w or (len(w) == 1 and w[0] in NOISE):
        return Route(None, reason="empty")
    if routines and t in routines:
        return Route(0, FastIntent("routine", {"name": routines[t]}), "routine")
    d = _DICTATE.match(text.strip())
    if d:
        return Route(0, FastIntent("visualize", {"material": d.group("m").strip()[:4000]}), "dictation")
    intent = match(text, aliases)
    if intent is not None:
        return Route(0, intent, "kill" if isinstance(intent, KillIntent) else "fast path")
    if any(p in t for p in cfg.think_harder_phrases):
        return Route(2, reason="think harder", reasoning=True)
    kw = [k for k in cfg.complexity_keywords if re.search(rf"\b{re.escape(k)}\b", t)]
    heavy = [k for k in kw if k not in cfg.light_keywords]
    if heavy:
        return Route(2, reason=f"keyword: {heavy[0]}")
    if kw and len(w) > cfg.light_word_count:
        return Route(2, reason=f"keyword: {kw[0]}, {len(w)} words")
    if len(w) > cfg.complex_word_count and _ASKS.search(text):
        return Route(2, reason=f"{len(w)} words")
    # the fast model handles the rest: short questions, chat, and long things you tell me
    return Route(1, reason=f"keyword: {kw[0]}, short" if kw else ("told" if len(w) > cfg.complex_word_count
                                                                   else "default"))
