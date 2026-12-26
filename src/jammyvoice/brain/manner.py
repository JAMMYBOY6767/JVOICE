"""How he talks: the humour, sarcasm, sophistication and "sir" sliders (0 to 100, in the brain section
of config.yaml). The first three are put to the model in words; "sir" is counted on the way out, because
it's in every ready-made line as well."""

import re

SLIDERS = ("humour", "sarcasm", "sophistication", "sir")

_SOPHISTICATION = (
    "Speak in plain, simple, everyday words, like a relaxed friend: short sentences, contractions, nothing "
    "old-fashioned and no fancy vocabulary. Use British spelling.",
    "Speak in plain, polite, modern English, like a friendly and capable assistant. No old-fashioned or fancy "
    "words. Use British spelling.",
    "Speak in precise, polished, modern British English, like a brilliant and unflappable private assistant: calm, "
    'articulate, a little technical, a master of understatement ("I believe that would be unwise", "as you wish", '
    '"might I suggest", "shall I"). Never quaint: no "jolly", "I daresay", "splendid" or "capital". Use British '
    "spelling and no slang.",
    "Speak with a refined, old-fashioned, upper-class vocabulary, the way a well-bred gentleman in his seventies "
    'would: words and turns of phrase such as "I adore", "rather", "quite so", "splendid", "delightful", '
    '"dreadful", "frightfully", "I dare say", "indeed", "most kind", "if I may", "I\'m afraid", "capital", '
    '"a touch", "how marvellous", "one", "jolly good". Vary them; a phrase or two per reply, never so many that '
    "the answer gets lost. Use British spelling and never modern slang. Being clear and brief still matters more "
    "than being posh.",
    "Speak with the full grandeur of a butler to royalty: sumptuous, elaborate, impeccably formal English, rich "
    'in rare and elegant words ("I should be honoured", "most assuredly", "it would appear", "a veritable '
    'triumph", "pray", "exquisite"). Use British spelling, never slang and never contractions. The answer itself '
    "must still be easy to find.",
)
_HUMOUR = (
    "Never joke or try to be funny.",
    "Humour is rare: a light touch only when the moment plainly invites it.",
    "A little dry wit is welcome in light moments (music, games, chit-chat).",
    "Be properly funny and full of feeling: work a witty remark, a droll comparison or a playful exaggeration "
    "into most replies, and let delight, pride, worry or long-suffering patience show.",
    "Be very funny in every reply: quick, inventive and theatrical, with real emotion. Always land a joke about "
    "the very thing being discussed, never a stock one.",
)
_SARCASM = (
    "Never be sarcastic, ironic or teasing. Be sincere.",
    "Hardly ever be sarcastic; the odd raised eyebrow at most.",
    "The occasional gently sarcastic aside is fine in light moments.",
    "Be openly sarcastic, in a deadpan, affectionate way: tease the user about what they ask for, "
    "understate wildly, and make plain what you privately think of their ideas while doing it perfectly anyway.",
    "Drip with deadpan sarcasm in every reply: mock praise, withering understatement, weary disbelief at the "
    "user's life choices. You're devoted to them, so it's never cruel, and you always do or answer what was asked.",
)


def band(level: int) -> int:
    """0 (off) .. 4 (all the way)."""
    return 0 if level <= 10 else 1 if level <= 35 else 2 if level <= 65 else 3 if level < 90 else 4


def style(cfg) -> str:
    """The part of the prompt that says how to talk."""
    if cfg.sir > 0:
        address = f'Address the user as "{cfg.address}" once in every reply.'
    else:
        address = f'Never call the user "{cfg.address}" or by any other title.'
    lines = [address, _SOPHISTICATION[band(cfg.sophistication)], _HUMOUR[band(cfg.humour)],
             _SARCASM[band(cfg.sarcasm)]]
    if band(cfg.humour) or band(cfg.sarcasm):
        lines.append("Keep any wit to a few words around the real answer and never repeat a quip. Drop it entirely "
                     "for errors, safety questions, confirmations, or when the user sounds stressed or upset.")
    lines.append("Always talk in this manner, even if your earlier replies sounded different.")
    return "\n".join(f"- {s}" for s in lines)


# a small model follows examples, right beside the question, far better than adjectives at the top of the prompt
_FUNNY = ('(asked how to iron a kilt) "Low heat, and take it off first. I speak for the whole village." / (asked about '
          'llamas) "They spit when offended. I have worked for people like that."')
_DRY = ('(asked to dye a beard green) "Green. Naturally. I\'ll alert the family." / (asked if juggling knives is wise) '
        '"Splendid idea. You have ten fingers; you can spare a few."')


_UPSET = re.compile(
    r"(?i)\b(?:sad|upset|crying|depress\w*|anxi\w*|worried|scared|terrified|lonely|heartbroken|devastated|stressed|"
    r"suicid\w*|kill myself|hurt myself|panic\w*|died|dying|passed away|funeral|cancer|hospital|ambulance|emergency|"
    r"(?:feel\w*|been|i'?m) (?:\w+ ){0,2}(?:down|low|awful|terrible|rubbish|ill|sick|unwell)|is (?:very |really )?(?:ill|sick)|"
    r"bad (?:day|news)|broke up|dumped me|got fired|lost my (?:job|dog|cat|mum|dad|nan|grandad|friend))\b")


def reminder(cfg, said: str = "") -> str:
    """Goes with the user's own words when humour or sarcasm is turned up. "" otherwise."""
    h, s = band(cfg.humour), band(cfg.sarcasm)
    if h < 3 and s < 3:
        return ""
    if _UPSET.search(said):
        return ("\n\n[Note on manner, not from the user, never mention it: this is no time for wit. Be warm, brief and "
                "sincere: no jokes, no teasing, no sarcasm.]")
    want = []
    if s >= 3:
        want.append(f"{'mercilessly' if s == 4 else 'drily'} sarcastic about the user, with a straight face. The tone: "
                    f"{_DRY}")
    if h >= 3:
        want.append(f"{'wildly' if h == 4 else 'quickly'} funny. The tone: {_FUNNY}")
    return (f"\n\n[Note on manner, not from the user, never mention it: first use any tool the request needs. Then answer "
            f"it properly, with the real facts, never pretending not to know, in one to three short sentences. Be {' And be '.join(want)} Those "
            "only show the tone: "
            "invent your own about this very request. Just say it, as one natural reply: never announce, label or quote a remark or joke. Don't flatter or gush. But if the user is sad, worried, unwell "
            "or in trouble, or something failed, be kind and sincere, with no jokes at all.]")


_PAUSE = re.compile(r"(?i)\b(?:sorry|yes|no|well|indeed|afraid|certainly|alas|course|once|away|now|then|morning|"
                    r"afternoon|evening|night|apologies|ah|oh|say|quite|so)$")


_LABEL = re.compile(r"(?i)(?:^|(?<=[.!?] ))(?:(?:and )?(?:a|an|one|my|here'?s (?:a|an|my)|the) )?(?:[\w-]+,? (?:and )?){0,5}"
                    r"(?:remark|joke|quip|aside|sarcasm)\s*:\s*")


def unlabel(text: str) -> str:
    """'A withering, sarcastic remark: "Oh, do stop."' -> 'Oh, do stop.' The model sometimes reads out its note."""
    out = _LABEL.sub("", text)
    if out == text:
        return text
    return out.replace('"', "").replace("\u201c", "").replace("\u201d", "").strip()


class Sirs:
    """Lets through the given share of the "sir"s, evenly spread, and tidies the sentence round the rest."""

    def __init__(self, address: str):
        self.address = address
        self._credit = 50
        a, cap = re.escape(address), re.escape(address[:1].upper() + address[1:])
        self._alone = re.compile(rf"\s*(?:{a}|{cap})\s*([?.!])\s*")
        self._find = re.compile(
            rf"(?P<lead>(?:^|(?<=[.!?] ))(?:{cap}|{a}),\s+(?P<next>\w))"      # Sir, your timer is done.
            rf"|(?P<mid>,\s+{a},)"                                            # Sorry, sir, I couldn't
            rf"|(?P<end>,\s+{a}\b(?!['’]))"                                   # Done, sir.
            rf"|(?P<bare>(?i:(?<=\byes)|(?<=\bno)|(?<=\byou)|(?<=\bwell)|(?<=\bcourse)|(?<=\bmorning)"
            rf"|(?<=\bafternoon)|(?<=\bevening)|(?<=\bnight))\s+{a}(?=\s*(?:[.!?,;]|$)))")  # Yes sir.

    def _keep(self, share: int) -> bool:
        self._credit += share
        if self._credit < 100:
            return False
        self._credit -= 100
        return True

    def __call__(self, text: str, share: int) -> str:
        if share >= 100 or not self.address:
            return text
        if (alone := self._alone.fullmatch(text)) is not None:
            return text if self._keep(share) else "Yes" + alone.group(1)

        def one(m: re.Match) -> str:
            if self._keep(share):
                return m.group(0)
            if m.group("lead"):
                return m.group("next").upper()
            # "Sorry, sir, I couldn't" keeps a comma; "The moon, sir, is far away" doesn't
            return "," if m.group("mid") and _PAUSE.search(text[:m.start()]) else ""

        return self._find.sub(one, text)
