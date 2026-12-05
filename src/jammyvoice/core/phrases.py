"""Small text checks on transcripts: wake-word stripping, kill phrases, self-echo.

Pure functions; the router (phase 4) reuses is_kill as part of tier 0.
"""

import re

_WORD = re.compile(r"[a-z0-9']+")
# STT often hears the wake word as one of these
_WAKE_NAMES = r"(?:jarvis|travis|jervis|javis|jarvas)"
_LEADING_WAKE = re.compile(rf"^\s*(?:(?:hey|hi|okay|ok)\W+)?{_WAKE_NAMES}\b[\s,.!?:;-]*", re.IGNORECASE)

# while speaking: any of these in a short phrase that we are not saying ourselves
_CUES = {"stop", "quiet", "enough", "silence"}
_DOWN = {"stand", "stan", "shut", "sit", "stamp", "standing", "done", "sand"}  # STT hears "stand down" many ways
_KILL = {"stop", "stand down", "stop talking", "be quiet", "stop it", "shut up", "quiet", "enough", "stop stop"}
_MAX_KILL_WORDS = 4
# "shut down the computer" is a power request, not "stand down"
_MACHINE = {"computer", "pc", "laptop", "machine", "system", "windows", "device"}


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def strip_wake(text: str) -> str:
    """Drop a leading 'hey jarvis' (and near-misses) that leaked into the recording."""
    return _LEADING_WAKE.sub("", text, count=1).strip()


def is_kill(text: str, strict: bool = False, said: str = "") -> bool:
    """A request to stop now.

    strict=True is used while the assistant is talking, with `said` = what it is
    saying. Its own voice reaches the mic, so a short phrase with a stop cue counts
    only if those words are not mostly our own (live run: "jarvis, stand down" was
    heard as "Jonas, shut down.", so the cue match is deliberately loose).
    """
    w = words(text)
    if not w or len(w) > _MAX_KILL_WORDS or _MACHINE & set(w):
        return False
    if strict:
        down = any(a in _DOWN and b == "down" for a, b in zip(w, w[1:]))
        cue = down or any(x in _CUES for x in w) or "shut up" in " ".join(w)
        if not cue:
            return False
        ours = set(words(said))
        return sum(x in ours for x in w) / len(w) < 0.5
    if any(a in _DOWN and b == "down" for a, b in zip(w, w[1:])):
        return True  # "stand down", heard live as "done down" / "shut down"
    named = any(re.fullmatch(_WAKE_NAMES, x) for x in w)
    if named and "stop" in w:
        return True
    rest = " ".join(x for x in w if not re.fullmatch(_WAKE_NAMES, x) and x != "hey")
    return rest in _KILL


def is_echo(text: str, last_reply: str, min_words: int = 2, overlap: float = 0.75) -> bool:
    """True when a transcript is mostly words from what we just said (speaker bleed)."""
    w = words(text)
    said = set(words(last_reply))
    if len(w) < min_words or not said:
        return False
    return sum(x in said for x in w) / len(w) >= overlap


# what people say before a name: "morning, Jarvis", "good evening Jarvis", "oi Jarvis"
_GREETING = (r"(?:hey|hi|hiya|hello|hallo|yo|oi|ok|okay|alright|right|morning|evening|afternoon|night|good|there|"
             r"so|um|uh|er|ah|oh|well|excuse me|sup|howdy|greetings|cheers|thanks|thank you|and)")
_CALLED_FIRST = re.compile(rf"^\W*(?:{_GREETING}\W+){{0,3}}{_WAKE_NAMES}\b[\s,.!?:;-]*(?P<rest>.*)$", re.I)
_CALLED_LAST = re.compile(rf"^(?P<rest>.+?)\s*,\s*{_WAKE_NAMES}[\s.!?]*$", re.I)


def called_by_name(text: str) -> str | None:
    """'Morning Jarvis' -> '' and 'Jarvis, what time is it' -> 'what time is it': you spoke to me.
    None when the name is not said to me ('I told Jarvis yesterday')."""
    for rx in (_CALLED_FIRST, _CALLED_LAST):
        mo = rx.match(text.strip())
        if mo:
            return mo.group("rest").strip(" ,.!?")
    return None
