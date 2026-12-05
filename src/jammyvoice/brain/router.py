"""Which brain answers: tier 0 grammar, tier 1 fast model, tier 2 big model.

None = nothing worth answering (empty / noise): no LLM call at all.
"""

import re
from dataclasses import dataclass
from typing import Literal

from jammyvoice.brain.fastpath import FastIntent, KillIntent, match, normalise
from jammyvoice.config.schema import BrainConfig

NOISE = {"uh", "um", "hmm", "mm", "you", "ah", "er", "oh"}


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
    intent = match(text, aliases)
    if intent is not None:
        return Route(0, intent, "kill" if isinstance(intent, KillIntent) else "fast path")
    if any(p in t for p in cfg.think_harder_phrases):
        return Route(2, reason="think harder", reasoning=True)
    kw = [k for k in cfg.complexity_keywords if re.search(rf"\b{re.escape(k)}\b", t)]
    if kw:
        return Route(2, reason=f"keyword: {kw[0]}")
    if len(w) > cfg.complex_word_count:
        return Route(2, reason=f"{len(w)} words")
    return Route(1, reason="default")
