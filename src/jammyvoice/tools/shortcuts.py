"""Your own voice shortcuts: "when I say Minecraft Bedrock, open OderSo launcher".

Kept on this PC (data/shortcuts.json). A shortcut only swaps the words: what it stands for
then runs like anything you say, through the same router, safety rules and confirms.
It never expands twice, so shortcuts can't loop.
"""

import difflib
import json
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from jammyvoice.brain.fastpath import clean_does, normalise
from jammyvoice.core.phrases import is_kill

MAX_SHORTCUTS = 100
_VERBS = ("open", "launch", "start", "play", "load", "run", "activate")

# "open netflix and mute yourself": two steps. A name with "and" in it ("Command and Conquer") is one, so a
# joining word only counts when something to do comes after it.
_JOIN = re.compile(r"\s*,\s*(?:and\s+)?(?:then\s+)?|\s+(?:and\s+then|and|then)\s+", re.I)
_DO = re.compile(r"(?:(?:it|you|also|please) )*(?:(?:mute|unmute|pause)s?$|(?:open|launch|start|run|load|close|play|pause|resume|"
                 r"skip|stop|mute|unmute|silence|set|turn|put|change|switch|make|show|lock|take|remind|minimi[sz]e|maximi[sz]e|"
                 r"shuffle|read|check|tell|say|give|find|search|click|tap|press|hit|scroll|type|keep|stay|go)(?:e?s)? \S)")
_OPENS = re.compile(r"(open|launch|start|run|load)(?:s|es)?(?: up)? (?:the |my )?(.+)", re.I)
# what comes after these is your own words, "and" included
_WORDS = re.compile(r"(?:(?:take|make|write) (?:a )?note|note|remind|remember|type|write|add|search|google|look up|say|tell|"
                    r"visuali[sz]e)\b", re.I)


def split_steps(does: str, known: Callable[[str], bool]) -> list[str]:
    """What a shortcut does, one request at a time. known: is this the name of an app or a website?"""
    def opens(s: str) -> str | None:
        mo = _OPENS.fullmatch(normalise(s))
        return mo[2] if mo and known(mo[2]) else None

    steps, rest = [], does.strip(" ,.")
    while rest:
        cut = None
        if opens(rest) is None and not _WORDS.match(rest):
            verb = _OPENS.fullmatch(rest)
            for mo in _JOIN.finditer(rest):
                left, right = rest[:mo.start()], rest[mo.end():]
                if not left or not right:
                    continue
                if _DO.match(normalise(right)):
                    if cut is None or opens(left):
                        cut = (left, right)
                elif verb and opens(left) and known(normalise(_JOIN.split(right)[0])):  # "open netflix and spotify"
                    cut = (left, f"{verb[1]} {right}")
                if cut is not None and (verb is None or opens(cut[0])):
                    break
        left, rest = cut or (rest, "")
        steps.append(clean_does(left))
    return [s for s in steps if s]


class ShortcutRefused(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class Shortcut:
    phrase: str  # as you said it
    does: str  # what runs instead, as you said it


def _key(text: str) -> str:
    return normalise(text)


class Shortcuts:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._by: dict[str, Shortcut] = {}
        try:
            for s in json.loads(path.read_text(encoding="utf-8")):
                if isinstance(s, dict) and s.get("phrase") and s.get("does") and _key(s["phrase"]):
                    self._by[_key(s["phrase"])] = Shortcut(str(s["phrase"])[:60], str(s["does"])[:200])
        except (OSError, ValueError, TypeError):
            pass

    def __len__(self) -> int:
        return len(self._by)

    @property
    def all(self) -> list[Shortcut]:
        return list(self._by.values())

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([s.__dict__ for s in self._by.values()], indent=1, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, self.path)

    def find(self, phrase: str) -> str | None:
        """The key of the shortcut these words most likely name ('bedrock' -> 'play bedrock')."""
        k = _key(phrase)
        if not k:
            return None
        if k in self._by:
            return k
        hit = next((p for p in self._by if k in p or p in k), None)
        if hit is None:
            near = difflib.get_close_matches(k, list(self._by), n=1, cutoff=0.75)
            hit = near[0] if near else None
        return hit

    def add(self, phrase: str, does: str, edit: bool = False) -> tuple[Shortcut, Shortcut | None]:
        """edit: changing one you have, so 'bedrock' finds 'Play bedrock' and keeps its words."""
        phrase = " ".join(phrase.split()).strip(" .,!?\"'“”")
        does = clean_does(" ".join(does.split()).strip(" .!?\"'“”"))
        k = _key(phrase)
        if not k or len(k) < 2 or len(phrase) > 60:
            raise ShortcutRefused("that phrase is too short or too long")
        if not _key(does) or len(does) > 200:
            raise ShortcutRefused("I didn't catch what it should do")
        if "i say" in k or '"' in phrase:
            raise ShortcutRefused("I couldn't tell which words are the shortcut")
        if k == _key(does):
            raise ShortcutRefused("that shortcut would just run itself")
        if is_kill(k):
            raise ShortcutRefused("that phrase is how you stop me, so it can't be a shortcut")
        with self._lock:
            if edit and k not in self._by:
                was = self.find(phrase)
                if was is None:
                    raise ShortcutRefused(f"you don't have a shortcut called {phrase}")
                k, phrase = was, self._by[was].phrase
            if k not in self._by and len(self._by) >= MAX_SHORTCUTS:
                raise ShortcutRefused(f"you have {MAX_SHORTCUTS} shortcuts already; remove one first")
            old = self._by.get(k)
            new = Shortcut(phrase, does)
            self._by[k] = new
            self._save()
        return new, old

    def remove(self, phrase: str) -> Shortcut | None:
        with self._lock:
            hit = self.find(phrase)
            if hit is None:
                return None
            gone = self._by.pop(hit)
            self._save()
        return gone

    def expand(self, text: str) -> Shortcut | None:
        """The shortcut this request is, if it is exactly one (said alone, give or take 'please')."""
        k = _key(text)
        if not k:
            return None
        if k in self._by:
            return self._by[k]
        # "Minecraft Bedrock" also answers to "open Minecraft Bedrock", and the other way round
        verb, _, rest = k.partition(" ")
        if verb in _VERBS and rest in self._by:
            return self._by[rest]
        return next((self._by[f"{v} {k}"] for v in _VERBS if f"{v} {k}" in self._by), None)


def register_shortcuts(reg, sc: Shortcuts, a: str, check=None) -> None:
    """check(does) -> None or why it won't work ("I can't find an app called ...")."""
    from jammyvoice.tools import args as A
    from jammyvoice.tools.registry import Tool, ToolResult

    async def make_shortcut(x: A.MakeShortcut) -> ToolResult:
        if check is not None:
            why = await check(x.does)
            if why:
                return ToolResult(False, {"error": why}, f"I didn't make it: {why}, {a}.")
        try:
            new, old = sc.add(x.phrase, x.does, edit=x.edit)
        except ShortcutRefused as e:
            return ToolResult(False, {"error": e.message}, f"I didn't make it: {e.message}, {a}.")
        does = re.sub(r"\byourself\b", "myself", new.does[:1].lower() + new.does[1:])
        say = f"Done. When you say {new.phrase}, I'll {does}."
        if old is not None:
            say = f"Changed. When you say {new.phrase}, I'll now {does}."
        return ToolResult(True, {"phrase": new.phrase, "does": new.does}, say, show=f"{new.phrase} = {new.does}")

    async def list_shortcuts(_: A.NoArgs) -> ToolResult:
        items = sc.all
        if not items:
            return ToolResult(True, {"shortcuts": []}, f"You haven't made any shortcuts yet, {a}.")
        lines = [f"{s.phrase} = {s.does}" for s in items]
        if len(items) <= 2:
            say = "; ".join(f"{s.phrase} means {s.does}" for s in items) + "."
        else:
            say = f"You have {len(items)} shortcuts. They're on screen, {a}."
        return ToolResult(True, {"shortcuts": lines}, say, show="\n".join(lines))

    async def remove_shortcut(x: A.RemoveShortcut) -> ToolResult:
        gone = sc.remove(x.phrase)
        if gone is None:
            return ToolResult(False, {}, f"I don't have a shortcut called {x.phrase}, {a}.")
        return ToolResult(True, {"removed": gone.phrase}, f"Removed the {gone.phrase} shortcut, {a}.")

    for tool in [
        Tool("make_shortcut", "Make a voice shortcut: when the user says `phrase`, run `does` instead, as if they "
             "had said it (e.g. phrase 'Minecraft Bedrock', does 'open OderSo launcher'). Several steps are fine, joined "
             "with 'and': 'open netflix and mute yourself'. Keep their words. Only when they ask. "
             "To change one they have, set edit true. If they didn't say both the words and what to do, ask.",
             A.MakeShortcut, make_shortcut),
        Tool("list_shortcuts", "List the user's voice shortcuts.", A.NoArgs, list_shortcuts),
        Tool("remove_shortcut", "Remove one of the user's voice shortcuts by its phrase.", A.RemoveShortcut,
             remove_shortcut),
    ]:
        reg.register(tool)
