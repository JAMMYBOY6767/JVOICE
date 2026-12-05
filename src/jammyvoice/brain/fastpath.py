"""Tier 0: common commands answered by grammar, with no LLM call (< 1 s).

Every pattern must match the *whole* normalised utterance. Anything extra
("...and email John") falls through to the LLM, which is the safe default.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from jammyvoice.core.phrases import is_kill, strip_wake


@dataclass(frozen=True)
class FastIntent:
    tool: str
    args: dict = field(default_factory=dict)
    reply_template: str = ""


@dataclass(frozen=True)
class KillIntent:
    pass


_POLITE_START = re.compile(r"^(?:(?:please|can you|could you|would you|will you|jarvis)\s+)+")
_POLITE_END = re.compile(r"(?:\s+(?:please|sir|now|thanks|thank you|jarvis))+$")


def normalise(text: str) -> str:
    t = strip_wake(text).lower()
    t = t.replace("%", " percent").replace("-", " ").replace("’", "'")
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = _POLITE_START.sub("", t)
    return _POLITE_END.sub("", t).strip()


_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}


def words_to_int(s: str) -> int | None:
    """'seventy five' -> 75, '40' -> 40, 'a hundred' -> 100. 0..100 only."""
    s = s.strip().lower().replace("-", " ")
    if s.isdigit():
        return int(s)
    w = s.split()
    if w and w[0] in ("a", "one") and w[1:] == ["hundred"]:
        return 100
    if len(w) == 1 and w[0] in _ONES:
        return _ONES[w[0]]
    if len(w) == 1 and w[0] in _TENS:
        return _TENS[w[0]]
    if len(w) == 2 and w[0] in _TENS and w[1] in _ONES and 0 < _ONES[w[1]] < 10:
        return _TENS[w[0]] + _ONES[w[1]]
    return None


_NUM = r"(?P<n>[a-z0-9 ]+?)"
_BATT = r"(?:battery|buttery|battle?ry|batt?ry|battery's)"  # live run: "how's my buttery?"
_RULES: list[tuple[re.Pattern, str, dict]] = [
    (re.compile(r"(?:turn (?:the )?volume up|volume up|turn it up|louder|increase (?:the )?volume)"), "volume_step", {"delta": 10}),
    (re.compile(r"(?:turn (?:the )?volume down|volume down|turn it down|quieter|decrease (?:the )?volume|lower (?:the )?volume)"), "volume_step", {"delta": -10}),
    (re.compile(rf"(?:(?:set|turn|put) )?(?:the )?volume (?:to |at )?{_NUM}(?: percent)?"), "volume_set", {}),
    (re.compile(r"(?:mute|mute (?:the )?(?:sound|audio|volume))"), "mute", {"on": True}),
    (re.compile(r"(?:unmute|unmute (?:the )?(?:sound|audio|volume))"), "mute", {"on": False}),
    (re.compile(r"(?:pause|play|resume)(?: (?:the )?(?:music|song|video|track|media))?"), "media", {"action": "play_pause"}),
    (re.compile(r"(?:next|skip)(?: (?:the )?(?:track|song|one))?"), "media", {"action": "next"}),
    (re.compile(r"(?:previous|last|go back)(?: (?:track|song|one))?"), "media", {"action": "previous"}),
    (re.compile(r"(?:what time is it|what's the time|what is the time|tell me the time|the time|time)"), "time_now", {}),
    (re.compile(r"(?:what's the date|what is the date|what's today's date|what day is it|today's date|the date|date)"), "date_today", {}),
    (re.compile(r"(?:lock (?:the |my )?(?:screen|computer|pc|laptop)|lock it)"), "lock_screen", {}),
    (re.compile(rf"(?:(?:how's|how is|what's|what is) (?:my |the )?{_BATT}(?: level)?|{_BATT}(?: level)?)"), "system_info", {"fields": ["battery"]}),
]
_OPEN = re.compile(r"(?:open|launch|start) (?:the |my )?(?P<a>[a-z0-9' ]+)")
_SHOT = re.compile(r"(?:take (?:a )?)?(?:screenshot|screen shot|screen grab)|capture (?:the|my) screen")
_UNIT = {"second": 1, "seconds": 1, "minute": 60, "minutes": 60, "min": 60, "mins": 60, "hour": 3600, "hours": 3600}
_TIMER = [
    re.compile(r"(?:set |start )?(?:a |the )?timer (?:for )?(?P<n>[a-z0-9 ]+?) (?P<u>seconds?|minutes?|mins?|hours?)"),
    re.compile(r"(?:set |start )?(?:a |an )?(?P<n>[a-z0-9 ]+?) (?P<u>second|minute|min|hour) timer"),
]
_SEARCH = re.compile(r"(?:search (?:the web |the internet |google )?for|google|look up) (?P<q>.+)")
_DAY = r"(?: (?P<d>today|tomorrow|right now|now|outside))?"
_WEATHER = [
    # "what's the weather (like) (tomorrow) (in leeds) (tomorrow)", "weather in paris"
    re.compile(r"(?:(?:what's|whats|what is|how's|hows|how is) )?(?:the )?weather(?: going to be| gonna be)?(?: like)?"
               + _DAY.replace("<d>", "<d1>") + r"(?: (?:in|for|at) (?P<p>[a-z' ]{2,40}?))?" + _DAY),
    re.compile(r"(?:is it|will it|is it going to|is it gonna) (?:rain|snow|be cold|be hot|be sunny)" + _DAY),
    re.compile(r"how (?:cold|hot|warm) is it" + _DAY),
]
_NEWS = re.compile(r"(?:(?:what's|whats|what is|tell me|read me|give me|read|what are) )?(?:the )?(?:latest |top )?"
                   r"(?:news|headlines)(?: (?:today|headlines))?(?: (?:about|on|for) (?P<q>[a-z0-9' ]{2,60}))?"
                   r"|what's in the news|whats in the news|what's happening in the world")


def match(text: str, aliases: set[str]) -> FastIntent | KillIntent | None:
    t = normalise(text)
    if not t:
        return None
    if is_kill(t):
        return KillIntent()
    for rx, tool, args in _RULES:
        mo = rx.fullmatch(t)
        if not mo:
            continue
        if tool == "volume_set":
            n = words_to_int(mo.group("n"))
            if n is None or not 0 <= n <= 100:
                return None
            return FastIntent(tool, {"level": n})
        return FastIntent(tool, dict(args))
    mo = _OPEN.fullmatch(t)
    if mo and mo.group("a") in aliases:
        return FastIntent("open_app", {"alias": mo.group("a")})
    if _SHOT.fullmatch(t):
        return FastIntent("screenshot", {})
    for rx in _TIMER:
        mo = rx.fullmatch(t)
        if mo:
            n = words_to_int("one" if mo.group("n") in ("a", "an") else mo.group("n"))
            if n is None or n <= 0:
                return None
            return FastIntent("timer_set", {"seconds": n * _UNIT[mo.group("u")]})
    mo = _SEARCH.fullmatch(t)
    if mo and len(mo.group("q").split()) <= 12:
        return FastIntent("web_search", {"query": mo.group("q")})
    for rx in _WEATHER:
        mo = rx.fullmatch(t)
        if mo:
            g = mo.groupdict()
            day = "tomorrow" if "tomorrow" in (g.get("d"), g.get("d1")) else "today"
            return FastIntent("weather", {"place": g.get("p"), "day": day})
    mo = _NEWS.fullmatch(t)
    if mo:
        return FastIntent("news", {"topic": mo.group("q")})
    return None


_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "proceed", "affirmative",
        "do it", "go ahead", "go for it", "yes please", "please do", "correct", "that's right"}
_NO = {"no", "nope", "nah", "cancel", "stop", "don't", "do not", "never mind", "abort", "no thanks",
       "negative", "forget it", "don't do it"}


def classify_confirm(text: str) -> Literal["yes", "no", "unclear"]:
    t = normalise(text)
    if not t:
        return "unclear"
    w = t.split()
    grams = set(w) | {" ".join(w[i:i + 2]) for i in range(len(w) - 1)} | {" ".join(w[i:i + 3]) for i in range(len(w) - 2)}
    yes, no = bool(grams & _YES), bool(grams & _NO)
    if yes == no:
        return "unclear"  # neither, or both ("yes, but don't")
    covered = sum(1 for x in w if x in _YES | _NO | {"do", "it", "please", "go", "ahead", "thanks", "mind", "never",
                                                     "not", "for", "forget", "that's", "right", "sir"})
    if covered < len(w):
        return "unclear"  # extra words we don't understand: don't guess on a risky action
    return "yes" if yes else "no"
