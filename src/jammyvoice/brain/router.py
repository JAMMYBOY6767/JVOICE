"""Which brain answers: tier 0 grammar, tier 1 fast model, tier 2 big model.

Questions go to the big model: it knows more and starts just as quickly. Things to do on the computer stay with
the fast one, which is better at really calling the tool (the big one tends to say it has). The hardest
questions also get thinking time, which costs 7 to 16 seconds (measured 2026-12-29).

None = nothing worth answering (empty / noise): no LLM call at all.
"""

import re
from dataclasses import dataclass
from typing import Literal

from jammyvoice.brain.fastpath import FastIntent, KillIntent, match, normalise
from jammyvoice.config.schema import BrainConfig
from jammyvoice.core.palette import NAMED

NOISE = {"uh", "um", "hmm", "mm", "you", "ah", "er", "oh"}
# something is being asked (rather than told): only then can length make it hard
_ASKS = re.compile(r"\?|(?:^|[.!?;]\s+|\b(?:so|okay|ok|now|and|but|then|jarvis),?\s+)"
                   r"(?:(?:can|could|would|will) you|how\b|what\b|which\b|who\b|where\b|when\b|why\b|help me|"
                   r"tell me|should i|give me|create|make|build|write|plan|compare|explain|work out|figure out|"
                   r"summari[sz]e|design|come up with|find)", re.I)
# a question, or a request for words rather than for something to happen (on the normalised text)
_QUESTION = re.compile(
    r"^(?:(?:hey|so|okay|ok|and|but|well|now|then|jar) )*"
    r"(?:what|what's|whats|which|who|who's|whos|whose|where|where's|when|when's|why|how|how's|is|isn't|are|aren't|was|"
    r"were|do|does|did|should|would|could|has|have|had|am|explain|compare|describe|summari[sz]e|suggest|recommend|"
    r"advise|teach|help me|give me (?:some |a few |an? )?(?:ideas?|advice|tips?|examples?|summary)|tell me (?:about|why|how|"
    r"what|who|which|more)|figure out|solve)\b")
# ...unless it's about this computer or what's on it: that needs a tool, so it's the fast model's
_THIS_PC = re.compile(
    r"\b(?:battery|volume|brightness|wi ?fi|disk|cpu|ram|storage|apps?|windows?|tabs?|screen|clipboard|files?|folders?|"
    r"downloads?|desktop|timers?|reminders?|shortcuts?|playlists?|songs?|music|playing|spotify|track|dj|settings?|"
    r"theme|your (?:voice|colou?rs?|memory)|updates?|open|close|running|holodeck|phone|remember|(?:my|this|the) (?:pc|laptop|computer))\b")
# worth stopping to think about, even though it takes a while
_HARD = re.compile(r"\b(?:solve|figure out|work out|prove|riddle|puzzle|brain ?teaser|logic problem|step by step|"
                   r"pros and cons|should i|trade ?offs?)\b")
# "I bought 3 shirts at 12.50, what did I pay": the question comes at the end
_ASKED_LATE = re.compile(r"\b(?:what|how (?:much|many|long|far|old|fast)|which|when (?:do|does|did|will|would))\b")
_COMMAND = re.compile(r"^(?:set|open|close|remind|play|make|create|turn|start|stop|add|write|type|show|put|delete|move)\b")
# his own look or manner...
_HIS = (r"(?:your|ur|yr)\b.{0,30}\b(?:theme|colou?rs?|look|scheme|interface|ui|background|animations?|humou?r|sarcasm|"
        r"sophistication|settings?|appearance|style|outfit)\b"
        # "yourself" alone isn't his look: "mute yourself", "check yourself"
        r"|(?:re)?(?:design|dress|decorate|paint|colou?r|style|theme|skin)(?: up)? (?:yourself|urself|yoself)\b"
        r"|(?:yourself|urself|yoself)\b.{0,30}\b(?:look|like|theme|colou?rs?|makeover|festive|christmassy|spooky|dark|darker|"
        r"light|lighter|bright|brighter|" + "|".join(NAMED) + r")\b"
        r"|(?:the|a|an?other) (?:\w+ )?(?:theme|sarcasm|humou?r|interface|colou?r scheme)\b"
        r"|(?:more|less) (?:sarcastic|funny|posh|formal|sophisticated)\b")
_OWN_SETTINGS = re.compile(rf"\b(?:{_HIS})", re.I)
_REMARK = re.compile(r"^\W*(?:(?:hey|ok|okay|so|and|jar|jarvis|wow|oh)\W+)*(?:what|why|how|who|when|where|which|is|are|do|does|did|"
                     r"was|were|tell|describe|introduce|explain|behave|i (?:like|love|hate|see|think)|that|those|these|this|your|"
                     r"ur|nice|love|cool|great)\b", re.I)
_NUMBER = re.compile(r"\d+(?:[.:,]\d+)*")
# "Visualize this. My routine is..." : the words after it are what to draw, no thinking needed first
_DICTATE = re.compile(r"^\W*(?:(?:please|can you|could you|jarvis)[ ,]+)*visuali[sz]e (?:this|the following|that)"
                      r"\b[\s,.:;!-]*(?P<m>\S.{30,})$", re.I | re.S)


def wants_restyle(text: str) -> bool:
    """...and not a question or a remark about it. "make ur colours festive", "design yourself to look old"."""
    return bool(_OWN_SETTINGS.search(text)) and not _REMARK.match(text)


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
    asks = bool(_QUESTION.match(t)) and not _THIS_PC.search(t)
    sums = (len(w) >= 10 and len(_NUMBER.findall(text)) >= 2 and _ASKED_LATE.search(t) and not _COMMAND.match(t)
            and not _THIS_PC.search(t))
    if sums or (_QUESTION.match(t) and _HARD.search(t)):
        return Route(2, reason="hard question", reasoning=True)  # a decision, a puzzle or a word problem
    kw = [k for k in cfg.complexity_keywords if re.search(rf"\b{re.escape(k)}\b", t)]
    if kw:
        return Route(2, reason=f"keyword: {kw[0]}")
    if asks:
        return Route(2, reason="question")
    if wants_restyle(text):
        return Route(2, reason="his own look")  # it has better taste
    if len(w) > cfg.complex_word_count and _ASKS.search(text):
        return Route(2, reason=f"{len(w)} words")
    # the fast model handles the rest: things to do, chat, and long things you tell me
    return Route(1, reason="told" if len(w) > cfg.complex_word_count else "default")
