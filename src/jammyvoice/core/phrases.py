"""Small text checks on transcripts: wake-word stripping, kill phrases, self-echo.

Pure functions; the router (phase 4) reuses is_kill as part of tier 0.
"""

import difflib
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


# little words every sentence shares: "do you like cheese?" is not an echo of "I do like trees"
_SMALL = {"i", "you", "we", "they", "he", "she", "it", "me", "us", "them", "my", "your", "a", "an", "the", "to", "of",
          "and", "or", "but", "is", "are", "was", "were", "be", "do", "does", "did", "have", "has", "had", "in", "on",
          "at", "for", "with", "what", "how", "why", "can", "could", "would", "will", "that", "this", "so", "like",
          "just", "sir", "there", "about", "it's", "i'm", "you're", "any", "some", "if"}


def is_echo(text: str, last_reply: str, min_words: int = 2, overlap: float = 0.75) -> bool:
    """True when a transcript is mostly words from what we just said (speaker bleed).
    Only the words that carry meaning are compared."""
    w = words(text)
    said = set(words(last_reply))
    if len(w) < min_words or not said:
        return False
    content = [x for x in w if x not in _SMALL]
    if not content:
        return sum(x in said for x in w) / len(w) >= overlap and len(w) >= 3
    return sum(x in said for x in content) / len(content) >= overlap


# what people say before a name: "morning, Jarvis", "good evening Jarvis", "oi Jarvis"
_GREETING = {"hey", "hi", "hiya", "hello", "hallo", "yo", "oi", "ok", "okay", "alright", "right", "morning",
             "evening", "afternoon", "night", "good", "there", "so", "um", "uh", "er", "ah", "oh", "well", "excuse",
             "me", "sup", "wassup", "whatsup", "howdy", "greetings", "cheers", "thanks", "thank", "you", "and", "ay",
             "aye", "hola", "evenin", "mornin", "g'day", "sir", "mr", "mister", "dear", "man", "bro", "dude"}
# one word before the name is a greeting ("Wassup Jarvis") unless it's one of these ("the Jarvis thing")
_NOT_GREETING = {"the", "a", "an", "to", "of", "about", "for", "with", "from", "by", "in", "on", "at", "that",
                 "this", "my", "your", "our", "their", "his", "her", "its", "is", "was", "and", "or", "but", "like"}
_NAME = "jarvis"
_NAME_LIKE = {"jarvis", "travis", "jervis", "javis", "jarvas", "jarvus", "garvis", "charvis", "jarviss", "jarvi"}
_WORD_SPAN = re.compile(r"[A-Za-z0-9']+")


def _is_name(word: str) -> bool:
    w = word.lower().strip("'")
    if w.endswith("'s"):
        return False  # "Jarvis's settings" is about me, not to me
    return w in _NAME_LIKE or difflib.SequenceMatcher(None, w, _NAME).ratio() >= 0.75


def name_position(text: str) -> int | None:
    """Which word (0-based) sounds like my name, for the log. None if none does."""
    return next((i for i, m in enumerate(_WORD_SPAN.finditer(text)) if _is_name(m.group())), None)


def called_by_name(text: str) -> str | None:
    """'Morning Jarvis' -> '' and 'Jarvis, what time is it' -> 'what time is it': you spoke to me.
    None when the name is not said to me ('I told Jarvis yesterday'). Whisper's spellings count
    (Jervis, Javis, Charvis), and any one word may come before it ('Wassup Jarvis')."""
    text = text.strip()
    spans = list(_WORD_SPAN.finditer(text))
    for i, m in enumerate(spans[:5]):
        if not _is_name(m.group()):
            continue
        before = [w.group().lower() for w in spans[:i]]
        if all(w in _GREETING for w in before) or (len(before) == 1 and before[0] not in _NOT_GREETING):
            return text[m.end():].strip(" ,.!?:;-")
        break
    # "What time is it, Jarvis?"
    if len(spans) >= 2 and _is_name(spans[-1].group()) and text[: spans[-1].start()].rstrip().endswith(","):
        return text[: spans[-1].start()].strip(" ,.!?:;-")
    return None
