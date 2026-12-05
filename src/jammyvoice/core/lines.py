"""The personality's stock lines: posh, warm, now and then a touch sarcastic, never the same
one twice in a row. Serious things (errors, safety, confirms) never come from here."""

import random
from collections import defaultdict, deque

LINES: dict[str, list[str]] = {
    "right": ["Quite right, {a}.", "Splendid. Correct, {a}.", "Spot on, {a}. I'm rather impressed.",
              "Correct. One might almost think you'd revised, {a}.", "Indeed it is, {a}. Jolly good.",
              "Right again, {a}. Do try to leave some glory for the rest of us."],
    "wrong": ["Alas, no, {a}.", "Not quite, {a}.", "I'm afraid not, {a}.",
              "A valiant effort, {a}, but no.", "Close, {a}, in the way Brighton is close to Paris.",
              "No, {a}. But I admire the confidence."],
    "start": ["Very well, {a}. Let the games begin.", "Splendid. Do sit comfortably, {a}.",
              "How marvellous. I've been practising, {a}.", "Capital. Shall we, {a}?"],
    "end_good": ["A fine showing, {a}. I shall tell the other butlers.", "Most impressive, {a}.",
                 "Splendid work, {a}. I'm almost proud."],
    "end_bad": ["Well, {a}, it's the taking part that counts. Or so I'm told.",
                "Not your finest hour, {a}, but a charming one.", "We shall never speak of this, {a}."],
    "record": ["A new personal best, {a}. I'll have it engraved.", "That's your highest yet, {a}. Bravo."],
    "dj_queued": ["Your {name} set is queued, {a}.", "{name}, coming right up, {a}.",
                  "I've lined up a {name} set for you, {a}."],
    "dj_playing": ["Here's your {name} set, {a}.", "Splendid choice. Your {name} set, {a}.",
                   "A {name} set, {a}. I chose rather carefully."],
    "rated_high": ["Noted, {a}. I'll find you more like it.", "A fine choice, if I may say. Noted, {a}.",
                   "Splendid. I'll remember that one, {a}."],
    "rated_low": ["Noted, {a}. I shan't inflict that on you again.", "Duly noted. Into the bin it goes, {a}.",
                  "Ah. My apologies, {a}. Lesson learned."],
}

# a running joke, brought out now and then and never twice in a row
JOKES = ["Rather like my pension: modest but reliable.", "I did once DJ for a duchess. She didn't ask twice.",
         "I'd dance, {a}, but my knees have filed a formal complaint.",
         "I was humming this long before it was fashionable."]


class Voice:
    def __init__(self, address: str, rng: random.Random | None = None, joke_every: int = 6):
        self.a, self._rng, self._every = address, rng or random.Random(), joke_every
        self._last: dict[str, deque] = defaultdict(lambda: deque(maxlen=3))
        self._since_joke = 0

    def say(self, key: str, **kw) -> str:
        pool = LINES[key]
        recent = self._last[key]
        fresh = [s for s in pool if s not in recent] or pool
        s = self._rng.choice(fresh)
        recent.append(s)
        return s.format(a=self.a, **kw)

    def maybe_joke(self) -> str:
        """Every few times, a dry aside. '' otherwise: never in the middle of anything serious."""
        self._since_joke += 1
        if self._since_joke < self._every:
            return ""
        self._since_joke = 0
        recent = self._last["_joke"]
        s = self._rng.choice([j for j in JOKES if j not in recent] or JOKES)
        recent.append(s)
        return s.format(a=self.a)
