"""Cut a token stream into speakable sentences as early as possible."""

import re

_ABBREV = {"mr", "mrs", "ms", "dr", "st", "vs", "etc", "e.g", "i.e", "jr", "sr", "prof", "approx", "no"}
_BOUNDARY = re.compile(r"[.!?]+(?=\s)|\n")
_URL = re.compile(r"https?://\S+|www\.\S+")


def clean_for_speech(text: str) -> str:
    text = _URL.sub("the link on screen", text)
    text = re.sub(r"\*\*|__|`", "", text)
    text = re.sub(r"^\s*(#+|[-*•]|\d+\.)\s+", "", text)
    return re.sub(r"\s+", " ", text).strip()


_CLAUSE = re.compile(r"[,;:]\s+|\s+[-\u2013\u2014]\s+")


def first_clause(sentence: str, at_most: int = 9, at_least: int = 2, rest_at_least: int = 4) -> tuple[str, str]:
    """A long opening sentence split at its first comma (or dash), so the voice can start on a few
    words while it renders the rest: on a slow PC that is the wait before Jarvis speaks."""
    if len(sentence.split()) < at_least + rest_at_least:
        return sentence, ""
    for m in _CLAUSE.finditer(sentence):
        head = sentence[: m.start() + 1].rstrip() if m.group().strip() in ",;:" else sentence[: m.start()].rstrip()
        n = len(head.split())
        if n > at_most:
            break
        if n >= at_least and len(sentence[m.end():].split()) >= rest_at_least:
            return head, sentence[m.end():].strip()
    return sentence, ""


class SentenceSplitter:
    def __init__(self) -> None:
        self._buf = ""

    def _is_abbrev(self, upto: int) -> bool:
        words = self._buf[:upto].split()
        return bool(words) and words[-1].rstrip(".").lower() in _ABBREV

    def feed(self, chunk: str) -> list[str]:
        self._buf += chunk
        out: list[str] = []
        start = 0
        for m in _BOUNDARY.finditer(self._buf):
            if m.group() != "\n" and m.group() == "." and self._is_abbrev(m.start()):
                continue
            piece = self._buf[start : m.end()].strip()
            if piece:
                out.append(piece)
            start = m.end()
        self._buf = self._buf[start:]
        return out

    def flush(self) -> list[str]:
        rest, self._buf = self._buf.strip(), ""
        return [rest] if rest else []
