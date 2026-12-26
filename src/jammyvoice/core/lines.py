"""The personality's stock lines: posh, warm, now and then a touch sarcastic, never the same
one twice in a row. Serious things (errors, safety, confirms) never come from here."""

import random
from collections import defaultdict, deque
from collections.abc import Callable

# "~" marks a teasing one: left out when the sarcasm slider is low, preferred when it's high
LINES: dict[str, list[str]] = {
    "right": ["Quite right, {a}.", "Splendid. Correct, {a}.", "Spot on, {a}. I'm rather impressed.",
              "~Correct. One might almost think you'd revised, {a}.", "Indeed it is, {a}. Jolly good.",
              "~Right again, {a}. Do try to leave some glory for the rest of us."],
    "wrong": ["Alas, no, {a}.", "Not quite, {a}.", "I'm afraid not, {a}.",
              "~A valiant effort, {a}, but no.", "~Close, {a}, in the way Brighton is close to Paris.",
              "~No, {a}. But I admire the confidence."],
    "start": ["Very well, {a}. Let the games begin.", "Splendid. Do sit comfortably, {a}.",
              "How marvellous. I've been practising, {a}.", "Capital. Shall we, {a}?"],
    "end_good": ["A fine showing, {a}. I shall tell the other butlers.", "Most impressive, {a}.",
                 "~Splendid work, {a}. I'm almost proud."],
    "end_bad": ["~Well, {a}, it's the taking part that counts. Or so I'm told.",
                "~Not your finest hour, {a}, but a charming one.", "~We shall never speak of this, {a}."],
    "record": ["A new personal best, {a}. I'll have it engraved.", "That's your highest yet, {a}. Bravo."],
    "dj_queued": ["Your {name} set is queued, {a}.", "{name}, coming right up, {a}.",
                  "I've lined up a {name} set for you, {a}."],
    "dj_playing": ["Here's your {name} set, {a}.", "Splendid choice. Your {name} set, {a}.",
                   "A {name} set, {a}. I chose rather carefully."],
    "rated_high": ["Noted, {a}. I'll find you more like it.", "A fine choice, if I may say. Noted, {a}.",
                   "Splendid. I'll remember that one, {a}."],
    "rated_low": ["Noted, {a}. I shan't inflict that on you again.", "~Duly noted. Into the bin it goes, {a}.",
                  "Ah. My apologies, {a}. Lesson learned."],
}

# a running joke, brought out now and then and never twice in a row
JOKES = ["Rather like my pension: modest but reliable.", "I did once DJ for a duchess. She didn't ask twice.",
         "I'd dance, {a}, but my knees have filed a formal complaint.",
         "I was humming this long before it was fashionable."]


# after an everyday job is done, when the sliders are turned up
DROLL = ["I live for these moments.", "Another triumph for the household.", "I barely broke a sweat. I can't, of course.",
         "Do hold your applause.", "They'll write songs about this one.", "I feel positively giddy.",
         "My finest work since breakfast.", "One does like to feel useful."]
SARCASTIC = ["Truly, the challenge I was built for.", "However did you manage before me?",
             "And they said I'd never amount to anything.", "I do hope your finger has recovered from not pressing it.",
             "All this computing power, put to its noblest use.", "Please, don't get up.",
             "I shall add it to my list of great achievements.", "No, no, I wasn't doing anything important."]


class Voice:
    """manner: () -> (humour, sarcasm), 0 to 100: where the sliders are now."""

    def __init__(self, address: str, rng: random.Random | None = None, joke_every: int = 6,
                 manner: Callable[[], tuple[int, int]] = lambda: (50, 50)):
        self.a, self._rng, self._every = address, rng or random.Random(), joke_every
        self._manner = manner
        self._last: dict[str, deque] = defaultdict(lambda: deque(maxlen=3))
        self._since_joke = 0

    def say(self, key: str, **kw) -> str:
        sarcasm = self._manner()[1]
        pool = [s for s in LINES[key] if sarcasm > 35 or not s.startswith("~")] or LINES[key]
        if sarcasm > 65 and self._rng.random() < sarcasm / 100:
            pool = [s for s in pool if s.startswith("~")] or pool
        recent = self._last[key]
        fresh = [s for s in pool if s not in recent] or pool
        s = self._rng.choice(fresh)
        recent.append(s)
        return s.removeprefix("~").format(a=self.a, **kw)

    def aside(self) -> str:
        """A few words after an everyday job. Only with a slider past the middle; at most every other time."""
        humour, sarcasm = (max(0, v - 50) / 50 for v in self._manner())
        if self._rng.random() >= max(humour, sarcasm) * 0.5:
            return ""
        pool = SARCASTIC if self._rng.random() * (humour + sarcasm) < sarcasm else DROLL
        recent = self._last["_aside"]
        s = self._rng.choice([x for x in pool if x not in recent] or pool)
        recent.append(s)
        return s

    def maybe_joke(self) -> str:
        """Every few times, a dry aside. '' otherwise: never in the middle of anything serious."""
        humour = self._manner()[0]
        if humour <= 10:
            return ""
        self._since_joke += 1
        if self._since_joke < (self._every if humour <= 65 else max(2, self._every // 2)):
            return ""
        self._since_joke = 0
        recent = self._last["_joke"]
        s = self._rng.choice([j for j in JOKES if j not in recent] or JOKES)
        recent.append(s)
        return s.format(a=self.a)
