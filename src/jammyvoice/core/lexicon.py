"""What you mean by what I hear: "Sean" is the band Chon when we're talking music.

Kept apart from speech-to-text (which only hears), the router (which only decides) and the
tools (which only do). It learns two ways:
- you say it outright ("when I say Sean in a music context I mean Chon", "remember that I call
  Spotify Spot"): trusted at once;
- you correct me ("I meant Chon"): trusted a little, more each time it happens again or goes
  unchallenged, less when you correct it again.

A low-confidence entry is only passed to the model as a hint; it never rewrites what you said.
What was actually heard is always kept and logged next to what I took it to mean. Only your own
words teach it: never web pages, files, the clipboard or the model. Kept in data/learned.json.
"""

import difflib
import json
import os
import re
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from jammyvoice.tools.longmemory import _SECRET

MAX_ENTRIES = 300
APPLY_AT = 0.6  # rewrite the request from here
HINT_AT = 0.3  # below APPLY_AT: tell the model it might mean this
EXPLICIT = 0.95
_IMPLICIT = (0.6, 0.75, 0.9)  # 1st, 2nd, 3rd+ time the same correction is made or goes unchallenged

MUSIC_CUES = {"play", "queue", "song", "songs", "track", "tracks", "album", "albums", "artist", "band", "music",
              "spotify", "listen", "playlist", "tune", "tunes", "shuffle", "skip", "dj"}
# never relearn these: the kill phrase, my name and yes/no must always mean what they say
_PROTECTED = {"stop", "stand", "down", "halt", "jarvis", "yes", "no", "yeah", "yep", "nope", "cancel", "abort",
              "wait", "ok", "okay", "sure", "confirm", "quiet", "shut", "up", "never", "mind"}
# words around a misheard name, not the name itself
_FILLER = {"play", "queue", "put", "on", "open", "launch", "start", "some", "the", "a", "an", "by", "me", "my",
           "please", "can", "could", "you", "would", "jarvis", "song", "songs", "music", "spotify", "album",
           "artist", "band", "track", "listen", "to", "hey", "up", "and", "for", "of", "in", "with", "i", "want",
           "something", "turn", "go", "search", "find", "look"}
_WORD = re.compile(r"[A-Za-z0-9']+")


@dataclass
class Entry:
    heard: str  # lower case, as speech-to-text writes it
    meant: str  # as you said it ("Chon")
    category: str  # "music" or "general"
    confidence: float
    confirmations: int
    last_seen: str
    explicit: bool


@dataclass
class Applied:
    entry: Entry
    confidence: float  # after the context was weighed


class Refused(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def sound_key(word: str) -> str:
    """A rough sound-alike key: Sean and Chon, Jon and John come out the same."""
    w = re.sub(r"[^a-z]", "", word.lower())
    for a, b in (("sch", "x"), ("sh", "x"), ("ch", "x"), ("ph", "f"), ("ck", "k"), ("gh", ""), ("ce", "se"),
                 ("ci", "si"), ("c", "k"), ("q", "k"), ("z", "s"), ("dg", "j")):
        w = w.replace(a, b)
    if not w:
        return ""
    head = {"s": "S", "x": "S", "j": "S", "k": "K", "g": "K"}.get(w[0], w[0].upper() if w[0] not in "aeiouy" else "A")
    tail = re.sub(r"[aeiouyhw]", "", w[1:])
    tail = re.sub(r"(.)\1+", r"\1", tail)
    return head + tail


def likeness(a: str, b: str) -> float:
    a, b = a.lower(), b.lower()
    plain = difflib.SequenceMatcher(None, a, b).ratio()
    ka = "".join(sound_key(w) for w in a.split())
    kb = "".join(sound_key(w) for w in b.split())
    sound = 0.9 if ka and ka == kb else difflib.SequenceMatcher(None, ka, kb).ratio() * 0.8
    return max(plain, sound)


def is_music(text: str) -> bool:
    return bool(set(w.lower() for w in _WORD.findall(text)) & MUSIC_CUES)


def closest_span(text: str, meant: str) -> str | None:
    """The words in what I heard that you most likely meant to be `meant`: 'play Sean' + 'Chon' -> 'Sean'."""
    toks = _WORD.findall(text)
    want = len(meant.split())
    cands = []
    for n in range(1, 4):
        for i in range(len(toks) - n + 1):
            span = toks[i:i + n]
            if span[0].lower() in _FILLER or span[-1].lower() in _FILLER:
                continue
            s = " ".join(span)
            if s.lower() == meant.lower():
                return None  # it was heard right; nothing to learn
            cands.append((likeness(s, meant) + (0.05 if n == want else 0), s))
    if not cands:
        return None
    cands.sort(reverse=True)
    score, best = cands[0]
    floor = 0.3 if len({c[1].lower() for c in cands if len(c[1].split()) == 1}) <= 1 else 0.55
    return best if score >= floor else None


class Lexicon:
    def __init__(self, path: Path | None, auto: bool = True, today=lambda: datetime.now().date().isoformat()):
        self.path, self.auto, self._today = path, auto, today
        self._lock = threading.Lock()
        self._entries: list[Entry] = []
        if path is not None:
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                self._entries = [Entry(**{k: e[k] for k in Entry.__dataclass_fields__}) for e in raw
                                 if isinstance(e, dict)][:MAX_ENTRIES]
            except (OSError, ValueError, TypeError, KeyError):
                pass

    @property
    def entries(self) -> list[Entry]:
        return list(self._entries)

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(e) for e in self._entries], indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def _find(self, heard: str) -> Entry | None:
        h = heard.lower()
        return next((e for e in self._entries if e.heard == h), None)

    @staticmethod
    def _check(heard: str, meant: str) -> tuple[str, str]:
        heard = " ".join(_WORD.findall(heard)).lower()
        meant = " ".join(meant.split()).strip(" .,!?\"'")
        if not heard or not meant or len(heard) > 40 or len(meant) > 40 or len(meant.split()) > 5:
            raise Refused("That's a bit long for me to learn")
        if _SECRET.search(heard) or _SECRET.search(meant):
            raise Refused("I don't keep anything that looks like a password or a number like that")
        if set(heard.split()) & _PROTECTED or len(heard) < 2:
            raise Refused(f"I can't change what \"{heard}\" means; I need it as it is")
        if heard == meant.lower():
            raise Refused("Those are the same word")
        return heard, meant

    def teach(self, heard: str, meant: str, category: str = "general") -> Entry:
        """You said it outright. Trusted at once."""
        heard, meant = self._check(heard, meant)
        with self._lock:
            e = self._find(heard)
            if e is None:
                e = Entry(heard, meant, category, EXPLICIT, 1, self._today(), True)
                self._entries.append(e)
            else:
                e.meant, e.category, e.confidence, e.explicit, e.last_seen = meant, category, EXPLICIT, True, self._today()
                e.confirmations += 1
            self._entries = self._entries[-MAX_ENTRIES:]
            self._save()
        return e

    def correct(self, heard: str, meant: str, category: str = "general") -> Entry | None:
        """You corrected me. None when auto-learning is off (the correction still runs once)."""
        heard, meant = self._check(heard, meant)
        if not self.auto:
            return None
        with self._lock:
            e = self._find(heard)
            if e is not None and e.meant.lower() == meant.lower():
                e.confirmations += 1
                if not e.explicit:
                    e.confidence = max(e.confidence, _IMPLICIT[min(e.confirmations, 3) - 1])
                e.last_seen = self._today()
            else:
                if e is not None:
                    self._entries.remove(e)
                e = Entry(heard, meant, category, _IMPLICIT[0], 1, self._today(), False)
                self._entries.append(e)
            self._entries = self._entries[-MAX_ENTRIES:]
            self._save()
        return e

    def confirm(self, heard: str) -> None:
        """A correction I made went unchallenged: a little more sure next time."""
        with self._lock:
            e = self._find(heard)
            if e is None or e.explicit or not self.auto:
                return
            e.confirmations += 1
            e.confidence = max(e.confidence, _IMPLICIT[min(e.confirmations, 3) - 1])
            e.last_seen = self._today()
            self._save()

    def doubt(self, heard: str) -> None:
        """You corrected a correction: much less sure, and gone if it was only a guess."""
        with self._lock:
            e = self._find(heard)
            if e is None:
                return
            e.confidence = round(e.confidence - 0.35, 2)
            if e.confidence < HINT_AT:
                self._entries.remove(e)
            self._save()

    def forget(self, heard_or_meant: str) -> list[Entry]:
        w = heard_or_meant.lower().strip(" .,!?\"'")
        with self._lock:
            gone = [e for e in self._entries if w in (e.heard, e.meant.lower())]
            if not gone:
                close = difflib.get_close_matches(w, [e.heard for e in self._entries] +
                                                  [e.meant.lower() for e in self._entries], 1, 0.75)
                gone = [e for e in self._entries if close and close[0] in (e.heard, e.meant.lower())]
            self._entries = [e for e in self._entries if e not in gone]
            if gone:
                self._save()
        return gone

    def remove(self, heard: str) -> bool:
        """Exactly this one (the Remove button)."""
        with self._lock:
            left = [e for e in self._entries if e.heard != heard]
            if len(left) == len(self._entries):
                return False
            self._entries = left
            self._save()
        return True

    def clear(self) -> int:
        with self._lock:
            n = len(self._entries)
            self._entries = []
            self._save()
        return n

    def apply(self, text: str) -> tuple[str, list[Applied], list[Applied]]:
        """(the request as I take it, corrections made, hints for the model). The words you said
        are never changed when what you meant is already in them."""
        music = is_music(text)
        made, hints = [], []
        for e in sorted(self._entries, key=lambda e: -len(e.heard)):
            pat = re.compile(rf"(?<![A-Za-z0-9']){re.escape(e.heard)}(?![A-Za-z0-9'])", re.I)
            if not pat.search(text) or re.search(rf"\b{re.escape(e.meant)}\b", text, re.I):
                continue
            conf = e.confidence if (e.category != "music" or music) else e.confidence * 0.5
            if conf >= APPLY_AT:
                text = pat.sub(e.meant, text)
                made.append(Applied(e, round(conf, 2)))
            elif conf >= HINT_AT:
                hints.append(Applied(e, round(conf, 2)))
        if made:
            with self._lock:
                for m in made:
                    m.entry.last_seen = self._today()
                self._save()
        return text, made, hints

    def words(self) -> list[str]:
        """What speech-to-text should be primed with."""
        return [e.meant for e in sorted(self._entries, key=lambda e: -e.confidence) if e.confidence >= APPLY_AT]


# ---------- what you say to teach me ----------
_LEAD = r"^(?:(?:hey |ok |okay )?jarvis[,.]?\s+)?(?:no[,.!]?\s+)?(?:sorry[,.]?\s+)?"
_MEANT = re.compile(_LEAD + r"i meant(?: to say)?\s+(?!that\b|it\b|to\b)(.{1,40}?)[.!?]*$", re.I)
_WHEN = re.compile(
    _LEAD + r"(?:remember (?:that )?)?(?:when(?:ever)?|if) i say\s+[\"']?(.{1,40}?)[\"']?,?\s+"
    r"(?:(?:in an? |when talking about |for |about )?(music|songs?|spotify)(?: context)?,?\s+)?"
    r"i (?:mean|want|am talking about|'m talking about)\s+[\"']?(.{1,40}?)[\"']?[.!?]*$", re.I)
_CALL = re.compile(_LEAD + r"remember (?:that )?i (?:call|refer to)\s+(.{1,40}?)\s+(?:as\s+)?[\"']?([^\s\"']{1,20})[\"']?[.!?]*$",
                   re.I)
_MEANS = re.compile(_LEAD + r"remember (?:that )?[\"']?(.{1,40}?)[\"']? means\s+[\"']?(.{1,40}?)[\"']?[.!?]*$", re.I)


_NOT_A_NAME = {"i", "i'm", "im", "you", "it", "it's", "that", "this", "we", "they", "he", "she", "no", "yes"}


@dataclass(frozen=True)
class Teaching:
    kind: str  # "meant" (correct my last request) or "teach" (you said it outright)
    meant: str
    heard: str = ""
    category: str = "general"


def parse(text: str) -> Teaching | None:
    t = " ".join(text.split())
    m = _WHEN.match(t)
    if m:
        heard = m.group(1)
        if heard.split()[0].lower() in _NOT_A_NAME or len(heard.split()) > 3:
            return None  # "when I say I'm fine I mean I'm not" is a feeling, not a word I mishear
        return Teaching("teach", m.group(3), heard, "music" if m.group(2) else "general")
    m = _CALL.match(t)
    if m:  # "I call Spotify Spot": Spot is what you'll say, Spotify what you mean
        return Teaching("teach", m.group(1), m.group(2), "general")
    m = _MEANS.match(t)
    if m:
        return Teaching("teach", m.group(2), m.group(1), "general")
    m = _MEANT.match(t)
    if m:
        return Teaching("meant", m.group(1))
    return None
