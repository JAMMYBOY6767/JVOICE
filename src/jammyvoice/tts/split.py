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


FIRST_MAX = 60  # a first sentence longer than this is cut at its first comma


def split_for_speech(text: str) -> list[str]:
    """A whole reply, in the pieces it is voiced in: sentence by sentence, and a long first sentence cut at its
    first comma. The voice is made one piece at a time, so the first piece plays while the rest is made."""
    sp = SentenceSplitter()
    pieces = sp.feed(text + " ") + sp.flush()
    if pieces and len(pieces[0]) > FIRST_MAX:
        cut = pieces[0].find(", ", 12)
        if cut != -1 and cut < len(pieces[0]) - 12:
            pieces[:1] = [pieces[0][:cut + 1], pieces[0][cut + 2:]]
    return pieces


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
