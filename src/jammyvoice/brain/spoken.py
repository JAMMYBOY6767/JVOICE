"""Decide what of a streamed reply is spoken and what goes on screen.

The model is told to put long detail after a line '---'. Anything after it is screen-only.
If it rambles without one, we speak `max_sentences` and quietly show the whole reply on screen.
A line about putting things on screen is never spoken: you can see the screen yourself.
"""

import re

from jammyvoice.safety.untrusted import _TAG
from jammyvoice.tts.split import SentenceSplitter

_SCREEN_LINE = re.compile(r"\b(?:put|shown|showing|show|displayed|displaying|listed|written)\b.{0,40}\bscreen\b", re.I)
_SEP = re.compile(r"(?:^|\n)-{3,}[ \t]*(?:\n|$)")


class SpokenReply:
    def __init__(self, max_sentences: int, address: str):
        self._max = max_sentences
        self._split = SentenceSplitter()
        self._hold = ""
        self._full = ""
        self._screen: str | None = None
        self._spoken = 0
        self._capped = False
        self._raw = ""  # a possible "<untrusted_data ...>" still arriving

    @property
    def full_text(self) -> str:
        return self._full

    @property
    def screen_text(self) -> str | None:
        if self._screen is not None:
            return self._screen.strip()
        return self._full.strip() if self._capped else None

    def _gate(self, sentences: list[str]) -> list[str]:
        out = []
        for s in sentences:
            if _SCREEN_LINE.search(s):
                continue
            if self._spoken < self._max:
                out.append(s)
                self._spoken += 1
            else:
                self._capped = True
        return out

    def feed(self, chunk: str) -> list[str]:
        """The model sometimes copies the data markers it was shown; they are never said or shown."""
        self._raw += chunk
        cut = self._raw.rfind("<")
        if cut != -1 and ">" not in self._raw[cut:] and len(self._raw) - cut < 80:
            safe, self._raw = self._raw[:cut], self._raw[cut:]
        else:
            safe, self._raw = self._raw, ""
        safe = _TAG.sub("", safe)
        return self._feed(safe) if safe else []

    def _feed(self, chunk: str) -> list[str]:
        self._full += chunk
        if self._screen is not None:
            self._screen += chunk
            return []
        self._hold += chunk
        m = _SEP.search(self._hold)
        if m and (m.group().endswith("\n") or m.end() < len(self._hold)):
            before, self._screen, self._hold = self._hold[: m.start()], self._hold[m.end() :], ""
            return self._gate(self._split.feed(before) + self._split.flush())
        # hold back a trailing partial line that could still become '---'
        last_nl = self._hold.rfind("\n")
        tail = self._hold[last_nl + 1 :]
        if tail and not tail.strip("-") and len(tail) <= 3:
            safe, self._hold = self._hold[: last_nl + 1], tail
        else:
            safe, self._hold = self._hold, ""
        return self._gate(self._split.feed(safe))

    def flush(self) -> list[str]:
        rest, self._raw = _TAG.sub("", self._raw), ""
        out = self._feed(rest) if rest else []
        return out + self._flush()

    def _flush(self) -> list[str]:
        if self._screen is not None:
            return []
        rest, self._hold = self._hold, ""
        if rest.strip() and not rest.strip().strip("-") and len(rest.strip()) >= 3:
            self._screen = ""
            return self._gate(self._split.flush())
        return self._gate(self._split.feed(rest) + self._split.flush())
