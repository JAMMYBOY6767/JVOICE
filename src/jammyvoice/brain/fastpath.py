"""Tier 0: common commands answered by grammar, with no LLM call (< 1 s).

Every pattern must match the *whole* normalised utterance. Anything extra
("...and email John") falls through to the LLM, which is the safe default.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from jammyvoice.core.palette import NAMED
from jammyvoice.core.phrases import is_kill, strip_wake
from jammyvoice.core.sites import site_url
from jammyvoice.tools.maths import heard_sum


@dataclass(frozen=True)
class FastIntent:
    tool: str
    args: dict = field(default_factory=dict)
    reply_template: str = ""


@dataclass(frozen=True)
class KillIntent:
    pass


_POLITE_START = re.compile(r"^(?:(?:please|can you|could you|would you|will you|jarvis)\s+)+")
_POLITE_END = re.compile(r"(?:\s+(?:please|sir|now|thanks|thank you|jarvis))+$")


def normalise(text: str) -> str:
    t = strip_wake(text).lower()
    t = t.replace("%", " percent").replace("-", " ").replace("’", "'")
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\bur(self)?\b", r"your\1", t)  # typed the way people type
    t = _POLITE_START.sub("", t)
    return _POLITE_END.sub("", t).strip()


_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}


def words_to_int(s: str) -> int | None:
    """'seventy five' -> 75, '40' -> 40, 'a hundred' -> 100. 0..100 only."""
    s = s.strip().lower().replace("-", " ")
    if s.isdigit():
        return int(s)
    w = s.split()
    if w and w[0] in ("a", "one") and w[1:] == ["hundred"]:
        return 100
    if len(w) == 1 and w[0] in _ONES:
        return _ONES[w[0]]
    if len(w) == 1 and w[0] in _TENS:
        return _TENS[w[0]]
    if len(w) == 2 and w[0] in _TENS and w[1] in _ONES and 0 < _ONES[w[1]] < 10:
        return _TENS[w[0]] + _ONES[w[1]]
    return None


_NUM = r"(?P<n>[a-z0-9 ]+?)"
_BATT = r"(?:battery|buttery|battle?ry|batt?ry|battery's)"  # live run: "how's my buttery?"
_RULES: list[tuple[re.Pattern, str, dict]] = [
    (re.compile(r"(?:turn (?:the )?volume up|volume up|turn it up|louder|increase (?:the )?volume)"), "volume_step", {"delta": 10}),
    (re.compile(r"(?:turn (?:the )?volume down|volume down|turn it down|quieter|decrease (?:the )?volume|lower (?:the )?volume)"), "volume_step", {"delta": -10}),
    (re.compile(rf"(?:(?:set|turn|put) )?(?:the )?volume (?:to |at )?{_NUM}(?: percent)?"), "volume_set", {}),
    # him, not the PC: the film keeps its sound
    (re.compile(r"(?:mute|silence) (?:yourself|your voice)(?: for .{2,30})?|(?:go|keep|stay) (?:silent|quiet)|don't (?:talk|speak)"
                r"|stop (?:talking|speaking) for (?:now|a (?:bit|while))"), "mute", {"on": True, "who": "jarvis"}),
    (re.compile(r"unmute (?:yourself|your voice)|you can (?:talk|speak)(?: to me)?(?: again)?"
                r"|(?:start )?(?:talk|talking|speak|speaking)(?: to me)? again|stop being (?:quiet|silent)"),
     "mute", {"on": False, "who": "jarvis"}),
    (re.compile(r"(?:mute|mute (?:the )?(?:sound|audio|volume))"), "mute", {"on": True}),
    (re.compile(r"(?:unmute|unmute (?:the )?(?:sound|audio|volume))"), "mute", {"on": False}),
    (re.compile(r"(?:pause|play|resume)(?: (?:the |my )?(?:music|song|video|track|media|spotify))?"
                r"|(?:stop|unpause) (?:the |my )?(?:music|song|video|track|media|spotify)"), "media", {"action": "play_pause"}),
    (re.compile(r"(?:next|skip)(?: (?:the )?(?:track|song|one))?"), "media", {"action": "next"}),
    (re.compile(r"(?:previous|last|go back)(?: (?:track|song|one))?"), "media", {"action": "previous"}),
    (re.compile(r"(?:what time is it|what's the time|what is the time|tell me the time|the time|time)"), "time_now", {}),
    (re.compile(r"(?:what's the date|what is the date|what's today's date|what day is it|today's date|the date|date)"), "date_today", {}),
    (re.compile(r"(?:lock (?:the |my )?(?:screen|computer|pc|laptop)|lock it)"), "lock_screen", {}),
    (re.compile(rf"(?:(?:how's|how is|what's|what is) (?:my |the )?{_BATT}(?: level)?|{_BATT}(?: level)?)"), "system_info", {"fields": ["battery"]}),
]
_OPEN = re.compile(r"(?:open|launch|start) (?:the |my )?(?P<a>[a-z0-9' ]+)")
_MUTE_HIM = re.compile(r"\s*(?P<un>un)?mute jarvis[.!]*\s*", re.I)  # normalising drops the name
_SHOT = re.compile(r"(?:take (?:a )?)?(?:screenshot|screen shot|screen grab)|capture (?:the|my) screen")
_UNIT = {"second": 1, "seconds": 1, "minute": 60, "minutes": 60, "min": 60, "mins": 60, "hour": 3600, "hours": 3600}
_TIMER = [
    re.compile(r"(?:set |start )?(?:a |the )?timer (?:for )?(?P<n>[a-z0-9 ]+?) (?P<u>seconds?|minutes?|mins?|hours?)"),
    re.compile(r"(?:set |start )?(?:a |an )?(?P<n>[a-z0-9 ]+?) (?P<u>second|minute|min|hour) timer"),
]
_SEARCH = re.compile(r"(?:search (?:the web |the internet |google )?for|google|look up) (?P<q>.+)")
# "send a notification on my phone saying dinner's ready" (from the raw words, to keep the capitals)
_PHONE = r"(?:to|on|through|onto) (?:my |the )?(?:i ?)?phone"
_NOTIFY = re.compile(rf"(?:please )?(?:(?:can|could|would) you )?(?:please )?(?:(?:send|push|show|put)(?: me)?(?: an?| the)? (?:phone )?"
                     rf"(?:notification|alert|message)(?P<a> {_PHONE})?|notify (?P<b>(?:my |the )?(?:i ?)?phone))"
                     rf"[,.:]? (?:saying|that says|which says|to say|that reads|with the (?:words|text|message))[,.:]? (?P<t>\S.*?)(?P<c>,? {_PHONE})?", re.I | re.S)
_REMEMBER_RAW = re.compile(r"(?:remember|don't forget|keep in mind)(?: that|:)?[ ,]+(.+)$", re.I)
# only these open the browser; any other search is answered out loud
_SHOW_SEARCH = re.compile(r"(?:open|show me|show|pull up|bring up) (?:a |the )?(?:google |web |search )*(?:results |search )?"
                          r"(?:for |on )?(?P<q>.+?)(?: in (?:my|the) browser| on google)|(?:google|search for) (?P<q2>.+?)"
                          r" (?:in (?:my|the) browser|on screen)")
_DAY = r"(?: (?P<d>today|tomorrow|right now|now|outside))?"
_WEATHER = [
    # "what's the weather (like) (tomorrow) (in leeds) (tomorrow)", "weather in paris"
    re.compile(r"(?:(?:what's|whats|what is|how's|hows|how is) )?(?:the )?weather(?: going to be| gonna be)?(?: like)?"
               + _DAY.replace("<d>", "<d1>") + r"(?: (?:in|for|at) (?P<p>[a-z' ]{2,40}?))?" + _DAY),
    re.compile(r"(?:is it|will it|is it going to|is it gonna) (?:rain|snow|be cold|be hot|be sunny)" + _DAY),
    re.compile(r"how (?:cold|hot|warm) is it" + _DAY),
]
_NEWS = re.compile(r"(?:(?:what's|whats|what is|tell me|read me|give me|read|what are) )?(?:the )?(?:latest |top )?"
                   r"(?:news|headlines)(?: (?:today|headlines))?(?: (?:about|on|for) (?P<q>[a-z0-9' ]{2,60}))?"
                   r"|what's in the news|whats in the news|what's happening in the world")


_THIS = r"(?:this|it|this window|the window|that|that window)"
_APP = r"(?P<app>[a-z0-9' ]{2,40}?)"
_SIDE = r"(?:the )?(?P<side>left|right|top|bottom)(?: side| half)?(?: of the screen)?"
_MORE: list[tuple[re.Pattern, str, Callable[[dict], dict]]] = [
    # hand control (pinch at the camera to move windows)
    (re.compile(r"(?:turn on|start|enable|switch on|activate|use) (?:the |my )?(?:hand|hands|gesture) "
                r"(?:control|controls|tracking|mode)|(?:hand|gesture) (?:control|tracking|mode) on"),
     "hand_control", lambda g: {"on": True}),
    (re.compile(r"(?:turn off|stop|disable|switch off|end|deactivate) (?:the |my )?(?:hand|hands|gesture) "
                r"(?:control|controls|tracking|mode)|(?:hand|gesture) (?:control|tracking|mode) off"),
     "hand_control", lambda g: {"on": False}),
    # voice shortcuts: list and remove (making one is read from the raw words, see _shortcut)
    (re.compile(r"(?:what|list|show me|show)(?: are)?(?: all)?(?: my| your| the)? (?:voice )?shortcuts"
                r"|what shortcuts (?:do i have|have i made|are there)"),
     "list_shortcuts", lambda g: {}),
    (re.compile(r"(?:delete|remove|forget|get rid of|cancel) (?:the |my |that )?(?:voice )?shortcut(?: for| called)? "
                r"(?P<p>.{2,60})"),
     "remove_shortcut", lambda g: {"phrase": g["p"]}),
    # memory ("remember to ..." is a reminder, so the model takes it)
    (re.compile(r"(?:please )?(?:remember|don't forget|keep in mind)(?: that|:)? (?!to )(?P<t>.{3,200})"),
     "remember", lambda g: {"text": g["t"]}),
    (re.compile(r"what do you (?:know|remember)(?: about me)?|what have i (?:told|asked) you(?: to remember)?"
                r"|what's in your memory|(?:list|show|read)(?: me)?(?: all)?(?: of)? (?:your|my|the) memories"
                r"|what memories (?:do you have|have you got)(?: (?:of|about) me)?"),
     "recall", lambda g: {}),
    # Jammy Mobile (both ask first)
    (re.compile(r"(?:pair|connect|link) (?:my |a |the |an )?(?:i ?phone|phone)(?: (?:to|with) (?:you|jarvis|the pc|this pc))?"),
     "pair_phone", lambda g: {}),
    (re.compile(r"(?:forget|unpair|disconnect) (?:all )?(?:my |the )?(?:i ?phones?|phones?)"),
     "phones_forget", lambda g: {}),
    (re.compile(r"(?:delete|remove|erase|clear|forget|wipe) (?P<all>all (?:of )?(?:your|my|the) memories|your memory|(?:your|my) memories)"
                r"|(?:delete|remove|erase|forget) (?:the |that |your |my )?memory (?:about|of|that|where|saying) (?P<t>.{2,120})"
                r"|(?:delete|remove|erase) (?P<t2>.{2,120}) from (?:your|the) memor(?:y|ies)"),
     "forget", lambda g: {"what": "everything" if g.get("all") else g.get("t") or g["t2"]}),
    (re.compile(r"forget (?P<all>everything|all of it|everything about me|everything i told you)"
                r"|forget (?:that |about |what i said about )?(?P<t>.{2,120})"),
     "forget", lambda g: {"what": "everything" if g.get("all") else g["t"]}),
    # paste (asks first)
    (re.compile(r"paste(?: it| that| (?:what's|what is) on (?:my |the )?clipboard| (?:my |the )?clipboard)?(?: here| in here)?"),
     "paste", lambda g: {}),
    # windows
    (re.compile(rf"(?:minimi[sz]e (?:everything|all(?: windows)?|all the windows)|show (?:me )?(?:the )?desktop|clear (?:my |the )?screen)"),
     "window", lambda g: {"action": "minimize_all"}),
    (re.compile(rf"(?:put|move|snap|send) (?:{_THIS}|{_APP}) (?:to |on |onto )?{_SIDE}"),
     "window", lambda g: {"action": g["side"], "app": g.get("app")}),
    (re.compile(rf"(?:move|put|send|throw) (?:{_THIS}|{_APP}) (?:to |on |onto )?(?:the )?(?:other|next|second) (?:screen|monitor|display)"),
     "window", lambda g: {"action": "next_screen", "app": g.get("app")}),
    (re.compile(rf"(?P<verb>maximi[sz]e|minimi[sz]e|restore)(?: (?:{_THIS}|{_APP}))?"),
     "window", lambda g: {"action": {"maximi": "maximize", "minimi": "minimize"}.get(g["verb"][:6], "restore"),
                          "app": g.get("app")}),
    # the screen
    (re.compile(r"(?:what's|whats|what is) on (?:my |the )?screen|look at (?:my |the )?screen|what am i looking at|"
                r"(?:can you )?see (?:my |the )?screen|read (?:my |the )?screen|describe (?:my |the )?screen"),
     "look_at_screen", lambda g: {"question": "What's on my screen?"}),
    (re.compile(r"(?:what does|what's|whats|what is) this (?P<q>error|message|warning|popup|chart|graph)(?: mean| say| about)?"),
     "look_at_screen", lambda g: {"question": f"What does this {g['q']} on my screen mean?"}),
    # the page in the browser
    (re.compile(r"(?:read|summari[sz]e|what's on|whats on|what is on|what's|whats) (?:this|the|my) (?:web ?page|page|site|website|article|tab)"
                r"(?: for me)?"),
     "current_page", lambda g: {}),
    # Spotify, through the extension (before the lists: "add X to the queue" is not a file)
    (re.compile(r"(?:what's|whats|what is) (?:this|the|that) (?:song|track|tune)(?: called)?|what song is (?:this|playing|on)"
                r"|(?:what's|whats|what is) playing(?: (?:right )?now| on spotify)?|who (?:sings|is singing) this"
                r"(?: song)?|what am i listening to"),
     "spotify_now_playing", lambda g: {}),
    (re.compile(r"(?:un-?like|unheart|unsave) (?:this|the|that) (?:song|track)|remove (?:this|the|that) (?:song |track )?"
                r"from (?:my )?(?:liked songs|likes)"),
     "spotify_like", lambda g: {"on": False}),
    (re.compile(r"(?:like|love|heart|save) (?:this|the|that) (?:song|track|tune)|add (?:this|the|that) (?:song |track )?"
                r"to (?:my )?(?:liked songs|likes)|i (?:like|love) this song"),
     "spotify_like", lambda g: {"on": True}),
    (re.compile(r"(?:add|put|queue(?: up)?) (?P<q>.{2,80}?) (?:to|in|on|next in) (?:the |my )?queue|queue(?: up)? (?P<q2>.{2,80})"
                r"|play (?P<q3>.{2,80}?) next"),
     "spotify_queue", lambda g: {"query": g.get("q") or g.get("q2") or g.get("q3")}),
    (re.compile(r"(?:turn |switch |put )?shuffle (?P<o>on|off)|(?:turn|switch|put) (?P<o2>on|off) shuffle"
                r"|(?P<o3>stop|no more) shuffl(?:e|ing)|shuffle(?: my| the)? (?:music|songs|it|playlist|this)"),
     "spotify_shuffle", lambda g: {"on": not ((g.get("o") or g.get("o2")) == "off" or g.get("o3"))}),
    # notes
    (re.compile(r"(?:take|make|write) (?:a )?note(?: that)?[ :,]+(?P<t>.{2,})|note (?:that|down)[ :,]+(?P<t2>.{2,})"),
     "take_note", lambda g: {"text": g.get("t") or g.get("t2")}),
    (re.compile(r"add (?P<t>.{1,80}?) to (?:my |the )?(?P<f>[a-z0-9' ]{2,40}?)(?P<suf> list| file)?"),
     "append_to_file", lambda g: {"text": g["t"], "name": g["f"] + (" list" if g.get("suf") == " list" else "")}),
    # dictionary / Wikipedia
    (re.compile(r"(?:define|what does (?P<w2>[a-z'-]{2,30}) mean|meaning of|definition of|what's the meaning of)(?: the word)? ?(?P<w>[a-z'-]{2,30})?"),
     "define", lambda g: {"word": g.get("w") or g.get("w2") or ""}),
    (re.compile(r"(?:look up|search) (?P<q>.{2,80}?) on wikipedia|wikipedia (?P<q2>.{2,80})|(?:who is|who was) (?P<q3>[a-z0-9' .-]{2,60})"),
     "lookup", lambda g: {"query": g.get("q") or g.get("q2") or g.get("q3")}),
    # Spotify
    (re.compile(r"play (?:all )?(?:my |the )?(?:liked|saved|favou?rite) (?:songs|music|tracks)(?: on spotify)?"
                r"|play (?:my )?likes"),
     "spotify_play", lambda g: {"query": "liked songs", "kind": "liked"}),
    (re.compile(r"play (?:some )?(?:music|songs|stuff|something) from (?:the |my )?playlist (?:named |called )?(?P<q>.{2,80}?)(?: on spotify)?"),
     "spotify_play", lambda g: {"query": g["q"], "kind": "playlist"}),
    (re.compile(r"play (?:the |my )?(?P<kind>song|track|album|playlist|artist) (?:named |called )?(?P<q>.{2,80}?)(?: on spotify)?"),
     "spotify_play", lambda g: {"query": g["q"], "kind": "track" if g["kind"] == "song" else g["kind"]}),
    (re.compile(r"play (?:my )?(?P<q>.{2,60}?) playlist(?: on spotify)?"),
     "spotify_play", lambda g: {"query": g["q"], "kind": "playlist"}),
    (re.compile(r"play (?:some )?(?:music by |songs by |stuff by )(?P<q>.{2,60}?)(?: on spotify)?"),
     "spotify_play", lambda g: {"query": g["q"], "kind": "artist"}),
    (re.compile(r"play (?P<q>.{2,80}?)(?: on spotify| by (?P<by>.{2,40}))?"),
     "spotify_play", lambda g: {"query": g["q"] + (" " + g["by"] if g.get("by") else ""), "kind": "track"}),
    # voice speed
    (re.compile(r"(?:talk|speak|go) (?P<c>faster|slower|quicker|slower please|normally|at normal speed)"),
     "voice_speed", lambda g: {"change": {"quicker": "faster"}.get(g["c"], "normal" if "normal" in g["c"]
                                                                     else g["c"].split()[0])}),
    (re.compile(r"(?:speed up|slow down) (?:your|the) (?:voice|speech|talking)|(?:speed|slow) (?:up|down) (?:a bit|please)"),
     "voice_speed", lambda g: {"change": "faster" if "up" in g[0] else "slower"}),
]
_NOT_SPOTIFY = {"it", "that", "this", "something", "a song", "some music", "music", "again", "the next one", "on",
                "spotify", "something good", "anything", "a game", "a video"}


def _more(t: str) -> FastIntent | None:
    for rx, tool, build in _MORE:
        mo = rx.fullmatch(t)
        if not mo:
            continue
        g = {k: v for k, v in mo.groupdict().items() if v}
        g[0] = mo.group(0)
        args = build(g)
        if tool in ("spotify_play", "spotify_queue") and (args["query"].strip() in _NOT_SPOTIFY
                                       or args["query"].split()[0] in ("it", "that", "this", "again")):
            return None
        if tool == "window" and args.get("app") in ("everything", "all"):
            args = {"action": "minimize_all"}
        if tool == "forget" and args["what"] in ("it", "that", "this", "about it", "about that", "it then"):
            return None  # "forget it" means never mind
        if tool == "define" and not args["word"]:
            continue
        if tool == "window" and not args.get("app"):
            args.pop("app", None)
        return FastIntent(tool, args)
    return None


_MAKE = (r"(?:make it so (?:that )?|(?:please |can you |could you )?(?:make|create|add|set up|give)(?: me)? (?:a |an )?(?:new )?"
         r"(?:voice )?shortcut,?\s*(?:so that|that|where|so|for|which)?,?\s*)?")
# tutorial mode: "tutorial mode, help me install OBS", "walk me through changing my wallpaper"
_TUTORIAL_RAW = [
    re.compile(r"(?:start |turn on |use )?tutorial mode(?:[,:.]?\s*(?:please\s*)?(?:(?:help me|show me how to|i want to"
               r"|i'd like to|for|to)\s+)?(?P<g>.{2,200}))?", re.I),
    re.compile(r"(?:can you |could you |please )?(?:walk|guide) me through (?P<g>.{2,200})", re.I),
]
_TUTORIAL_STOP = re.compile(r"(?:stop|end|exit|quit|cancel|close|turn off|finish)(?: the| this)? tutorial(?: mode)?"
                            r"|tutorial(?: mode)? off", re.I)


def _tutorial(text: str) -> FastIntent | None:
    raw = strip_wake(text).strip().rstrip(".!?")
    if _TUTORIAL_STOP.fullmatch(raw):
        return FastIntent("tutorial_stop", {})
    for rx in _TUTORIAL_RAW:
        mo = rx.fullmatch(raw)
        if mo:
            return FastIntent("tutorial_start", {"goal": (mo.group("g") or "").strip(" ,.")})
    return None


_SHORTCUT_RAW = [
    # 'make a shortcut that when I say, "Play bedrock", it opens OderSo launcher' (the phrase in quotes)
    re.compile(_MAKE + r"(?:when(?:ever)?|if) i say,?:?\s*[\"“'](?P<p>[^\"”]{2,60}?)[,.]?[\"”']\s*[,;:.]?\s*"
               r"(?P<d>.{2,200})", re.I),
    # "when I say Minecraft Bedrock, open OderSo launcher" (needs the comma or a joining word)
    re.compile(_MAKE + r"(?:when(?:ever)?|if) i say,? (?P<p>.{2,60}?)\s*(?:,|;|:| then\b| - | you should\b"
               r"| i want you to\b| i mean\b| it means\b| that means\b| please\b)+\s*(?P<d>.{2,200})", re.I),
    # said in one breath, no comma: "if I say movie mode (you) open netflix". Last, so a comma always wins
    re.compile(_MAKE + r"(?:when(?:ever)?|if) i say (?P<p>[^,]{2,60}?) (?:(?:can |could )?you (?=(?:open|launch|start|play|"
               r"mute|set|turn|close|show|run)\b)|(?=(?:open|launch|mute) ))(?P<d>.{2,200})", re.I),
    # typed: "Open Minecraft Bedrock = open Oderso launcher.exe"
    re.compile(r"(?P<p>[^=]{2,60}?)\s*(?:=|->|→)\s*(?P<d>.{2,200})", re.I),
    # "make a shortcut called movie night to open Netflix"
    re.compile(r"(?:make|create|add|set up)(?: me)? (?:a |an )?(?:new )?(?:voice )?shortcut(?: called| for| named)? "
               r"(?P<p>.{2,60}?)\s*(?:,| to| that| which| so it| and make it)+\s+(?P<d>.{2,200})", re.I),
]


_THIRD = {"opens": "open", "plays": "play", "launches": "launch", "starts": "start", "runs": "run",
          "loads": "load", "shows": "show", "puts": "put", "turns": "turn", "sets": "set", "searches": "search",
          "mutes": "mute", "unmutes": "unmute", "closes": "close", "pauses": "pause", "stops": "stop", "locks": "lock"}
_LEAD = re.compile(r"^(?:(?:and|then|it|you|to|jarvis|please|i want you to|it should|you should|you'll|you will"
                   r"|it will|it'll|just|go and|go)\b[ ,]*)+", re.I)
_WHERE = re.compile(r"\s+(?:(?:that's|that is|which is|it's)\s+)?(?:located |that's located |found )?"
                    r"(?:in|on|from) (?:my|the) (?:\w+ ){0,2}(?:folder|desktop|directory|drive|pc|computer|laptop)\b(?:(?!\s+(?:and|then)\b|,).)*",
                    re.I)


def clean_does(d: str) -> str:
    """'it opens the app "OderSo Launcher.exe" located in my apps folder' -> 'open OderSo Launcher'."""
    d = re.sub(r"[\"“”]", "", d).strip(" ,.")
    d = _LEAD.sub("", d)
    first, _, rest = d.partition(" ")
    if first.lower() in _THIRD:
        d = f"{_THIRD[first.lower()]} {rest}".strip()
    d = _WHERE.sub("", d)
    d = re.sub(r"^(open|launch|start|run|load) (?:up )?(?:the |my )?(?:app|application|program|game|exe) (?:called |named )?",
               r"\1 ", d, flags=re.I)
    d = re.sub(r"\.exe\b", "", d, flags=re.I)
    # "play songs by the band Chon" -> "play Chon"
    d = re.sub(r"^play (?:some )?(?:songs?|music|tracks?|stuff) (?:by|from) (?:the )?(?:band |group |artist |singer )?",
               "play ", d, flags=re.I)
    d = re.sub(r"^play (?:the )?(?:band|group|artist|singer) ", "play ", d, flags=re.I)
    return " ".join(d.split()).strip(" ,.")


_EDIT_RAW = [
    # "change my shortcut for good music to play Polyphia"
    re.compile(r"(?:change|edit|update|fix) (?:my |the |that )?(?:voice )?shortcut (?:for |called |named )?"
               r"[\"“']?(?P<p>[^\"”]{2,60}?)[\"”']?,?\s+(?:so (?:that )?it(?:'ll| will)?|to|and make it|so it)\s+"
               r"(?P<d>.{2,200})", re.I),
    # "change my good music shortcut to play Polyphia"
    re.compile(r"(?:change|edit|update|fix) (?:my |the |that )?[\"“']?(?P<p>[^\"”]{2,60}?)[\"”']? shortcut,?\s+"
               r"(?:so (?:that )?it(?:'ll| will)?|to|and make it|so it)\s+(?P<d>.{2,200})", re.I),
]


def _shortcut(text: str) -> FastIntent | None:
    raw = strip_wake(text).strip().rstrip(".!?")
    for rx in _EDIT_RAW:
        mo = rx.fullmatch(raw)
        if mo:
            d = clean_does(mo.group("d"))
            if re.search("[a-zA-Z]{2}", d):
                return FastIntent("make_shortcut", {"phrase": mo.group("p").strip(" ,.\"'“”"), "does": d,
                                                    "edit": True})
    for rx in _SHORTCUT_RAW:
        mo = rx.fullmatch(raw)
        if mo:
            p = mo.group("p").strip(" ,.\"'“”")
            d = clean_does(mo.group("d"))
            if re.search(r"\bi say\b", p, re.I):
                continue  # "that when I say" is not the phrase
            if re.search("[a-zA-Z]{2}", p) and re.search("[a-zA-Z]{2}", d):  # words, not "2+2 = 4"
                return FastIntent("make_shortcut", {"phrase": p, "does": d})
    return None


# ---------- After Hours: the DJ, roulette and games ----------
_PRESET = "|".join(re.escape(w) for w in sorted(
    ["late night", "night", "after hours", "midnight", "gaming", "focus", "study", "studying", "work", "working",
     "concentration", "energetic", "workout", "gym", "party", "hype", "upbeat", "chill", "chilled", "calm",
     "mellow", "cinematic", "epic", "movie", "film", "discovery", "random discovery", "minecraft",
     "minecraft building", "building", "coding", "programming", "relaxing", "relax", "sleep", "soothing"],
    key=len, reverse=True))
_GAME = {"trivia": "trivia", "a quiz": "trivia", "quiz": "trivia", "music trivia": "music_trivia",
         "music quiz": "music_trivia", "riddles": "riddles", "a riddle": "riddles", "riddle": "riddles",
         "20 questions": "twenty_questions", "twenty questions": "twenty_questions",
         "would you rather": "would_you_rather", "guess the song": "guess_the_song",
         "name that tune": "guess_the_song", "guess the artist": "guess_the_artist",
         "music roulette": "roulette", "roulette": "roulette", "a random challenge": "random",
         "random challenge": "random", "a random game": "random", "a game": "random", "random game": "random"}
_GAME_RX = "|".join(re.escape(g) for g in sorted(_GAME, key=len, reverse=True))
_FUN = [
    (re.compile(rf"(?:(?P<v>play|put on|start|give me|queue(?: up)?|line up|i want|i need|dj)(?: me)? )?"
                rf"(?:a |an |some |my )?(?P<p>{_PRESET})(?: music| set| mix| session| playlist| vibes?| songs| "
                rf"tunes| tracks| soundtrack)+(?: please)?"), "dj"),
    (re.compile(rf"(?:soundtrack|dj) mode(?: for| on)?(?: (?P<p>.{{2,60}}))?"), "dj"),
    (re.compile(r"(?:be my dj|dj (?:for me|something|me something)|(?:start|play) (?:a )?dj (?:set|session))"
                r"(?: for (?P<p>.{2,60}))?"), "dj"),
    (re.compile(rf"(?:let'?s |can we |shall we |i want to |start |play |begin )?(?:play )?(?:a )?(?:game of |round of )?"
                rf"(?P<g>{_GAME_RX})(?: game| round)?(?:,? (?:on )?(?P<d>easy|medium|hard)(?: mode| difficulty)?)?"
                rf"(?: (?:with |of )?(?P<genre>[a-z &'-]{{2,30}}?)(?: music| songs| tracks)?)?(?: please)?"), "game"),
    (re.compile(r"(?:can you |please |could you )?(?:bring up|show me|open|pull up|take me to|launch)?(?: up)? ?"
                r"(?:the |my )?(?:(?P<u>knowledge universe|universe of (?:my )?(?:knowledge|notes)|knowledge galaxy|"
                r"constellations?(?: view)?)|(?P<h>hologram(?: graph| view| map)?|3d graph))(?: please)?"), "kview"),
    (re.compile(r"(?:can you |please |could you )?(?:visuali[sz]e|draw (?:me )?(?:a diagram|a map|it up|that up)|"
                r"show me (?:that|it|this) visually|map (?:that|it|this) out)(?: (?:that|it|this)(?: for me)?|"
                r" (?:for me))?(?: (?P<topic>(?!that\b|it\b|this\b).{2,120}?))?(?: for me)?(?: please)?"), "visualize"),
    (re.compile(r"(?:play (?:that |it )?again|another (?:game|round)|rematch|same again|one more (?:game|round))"),
     "again"),
    (re.compile(r"(?:why (?:did you (?:pick|choose)|these|those) (?:these |those |that |this |them )?(?:songs?|tracks?|"
                r"ones?|one|set)?|explain (?:your|the|those) (?:picks|choices|songs)|why (?:that|this) (?:song|one|set))"),
     "why"),
    (re.compile(r"(?:rate (?:this|it|this song|this track|the song)|i(?:'d| would) (?:rate|give) (?:this|it)) "
                r"(?P<n>[a-z0-9]+)(?: stars?)?(?: out of (?:five|5))?"), "rate"),
    (re.compile(r"i (?P<f>love|adore|like|hate|dislike|can't stand|cannot stand|loathe) (?:this|this song|this track|"
                r"this one|that song)"), "rate"),
    (re.compile(r"(?:what(?:'s| is) my (?:music )?taste|what do you know about my (?:music|taste)|"
                r"what (?:music|songs) do i like|show my (?:music )?(?:taste|profile))"), "taste"),
]
_FEEL = {"love": 5, "adore": 5, "like": 4, "dislike": 2, "hate": 1, "can't stand": 1, "cannot stand": 1, "loathe": 1}


def _fun(t: str) -> FastIntent | None:
    t = t.strip()
    for rx, kind in _FUN:
        mo = rx.fullmatch(t)
        if not mo:
            continue
        g = {k: v for k, v in mo.groupdict().items() if v}
        if kind == "dj":
            if re.search(r"\bmy\b.*\bplaylist\b", t):
                continue  # "play my chill playlist" is yours, not a DJ set
            p = (g.get("p") or "").strip()
            now = g.get("v") in ("play", "put on") or t.startswith(("play ", "put on "))
            return FastIntent("dj_play", {"mood": p, "start_now": now})
        if kind == "game":
            game = _GAME[g["g"]]
            genre = g.get("genre", "").strip() if game in ("music_trivia", "guess_the_song", "roulette") else ""
            if g.get("genre") and not genre:
                continue  # "trivia about cats": the model can set that up
            return FastIntent("game_start", {"game": game, "difficulty": g.get("d", "medium"), "genre": genre})
        if kind == "again":
            return FastIntent("game_again", {})
        if kind == "why":
            return FastIntent("dj_why", {})
        if kind == "rate":
            n = _FEEL[g["f"]] if g.get("f") else words_to_int(g["n"])
            if n is None or not 1 <= n <= 5:
                return None
            return FastIntent("music_rate", {"stars": n})
        if kind == "taste":
            return FastIntent("taste_show", {})
        if kind == "kview":
            return FastIntent("knowledge_view", {"view": "hologram" if g.get("h") else "universe"})
        if kind == "visualize":
            return FastIntent("visualize", {"topic": (g.get("topic") or "").strip()})
    return None


# ---------- the Holodeck ----------
_HD = r"holo ?deck"
_HOLO_ALWAYS: list[tuple[re.Pattern, dict]] = [
    (re.compile(rf"(?:activate|open|start|launch|enter|bring up|turn on) (?:the )?{_HD}(?: mode)?(?: please)?"
                rf"|{_HD}(?: mode)?(?: on)?(?: please)?"), {"action": "activate"}),
    (re.compile(rf"(?:close|exit|leave|quit|shut down|end|stop|turn off) (?:the )?{_HD}(?: mode)?(?: please)?"
                rf"|{_HD} off"), {"action": "close"}),
    (re.compile(rf"(?:{_HD} )?hybrid mode|(?:put|make|turn) (?:the )?{_HD} (?:in|into) a window"),
     {"action": "hybrid"}),
    (re.compile(rf"full ?screen(?: the)? {_HD}|(?:make |put )?(?:the )?{_HD} (?:back )?(?:to )?full ?screen"),
     {"action": "full"}),
]
_ART = r"(?:(?:an?|the|some) )?"
_SHOW = rf"show me {_ART}(?P<q>.+?)"
_HOLO_SHOW_ALWAYS: list[re.Pattern] = [
    re.compile(rf"{_SHOW} (?:in|on) (?:the )?holo ?deck(?: please)?"),
    re.compile(rf"(?:activate|open|start|launch) (?:the )?holo ?deck and {_SHOW}(?: please)?"),
]
_NEXT_TO = r"(?: (?:next to|beside|alongside|with|by|near) (?:it|that|this|them|the (?:\w+ )?(?:model|one|heart|object)))?"
_HOLO_OPEN: list[tuple[re.Pattern, Callable[[re.Match], dict]]] = [  # only while it's open
    # a second (third...) model on the same stage; these go before "show me" so "next to it" isn't part of the name
    (re.compile(rf"(?:add|bring up|bring in|put|place|pull up|also show|also add|and add|and show)"
                rf" {_ART}(?P<q>(?:(?! to )[a-z0-9' -])+?){_NEXT_TO}(?: please)?"),
     lambda m: {"action": "add", "query": m["q"][:120]}),
    (re.compile(rf"show me {_ART}(?P<q>[a-z0-9' -]+?) (?:next to|beside|alongside|with|by|near) "
                r"(?:it|that|this|them|the (?:\w+ )?(?:model|one|heart|object))(?: please)?"),
     lambda m: {"action": "add", "query": m["q"][:120]}),
    (re.compile(r"(?:remove|take (?:away|off|out)|get rid of) (?:the )?(?P<q>(?!.* (?:file|folder|email)).+?)"
                r"(?: (?:from|off|from) (?:the )?(?:stage|scene|playground|holodeck|screen))?(?: please)?"),
     lambda m: {"action": "remove", "query": m["q"][:120]}),
    (re.compile(r"(?:clear|empty) (?:the )?(?:stage|scene|playground)"), lambda m: {"action": "remove", "query": "all"}),    (re.compile(rf"{_SHOW}(?: please)?"), lambda m: {"action": "show", "query": m["q"][:120]}),
    (re.compile(r"(?:the )?next(?: one| model| result)?(?: please)?"), lambda m: {"action": "next"}),
    (re.compile(r"(?:the )?(?:previous|last|go back)(?: one| model| result)?(?: please)?"),
     lambda m: {"action": "previous"}),
    (re.compile(r"show (?:me )?(?:my )?(?:the )?holo ?deck library|(?:my )?holo ?deck library"),
     lambda m: {"action": "library"}),
]
_holo_open: Callable[[], bool] = lambda: False

# the hand camera view
_HAND_CAM = r"hands?(?: to)?[ -](?:cam(?:era)?|hud|menu|view)(?: view)?"  # "hand cam", and what the mic makes of it
_OPEN_V = r"(?:show|open|start|turn on|activate|bring up|launch|reopen|enable)"
_CLOSE_V = r"(?:close|hide|stop|turn off|exit|end|leave|shut|disable)(?: down)?"
_HUD_ON = re.compile(rf"{_OPEN_V}(?: me)?(?: the)? {_HAND_CAM}(?: again)?(?: please)?|{_HAND_CAM}(?: on)?(?: please)?"
                     rf"|(?:show|open|start)(?: me)?(?: the)? camera view(?: please)?")
_HUD_OFF = re.compile(rf"{_CLOSE_V}(?: the)? {_HAND_CAM}(?: please)?|{_HAND_CAM} off")
_HUD_OFF_OPEN = re.compile(rf"{_CLOSE_V}(?: the)? (?:camera|hud|menu|view|camera view|it)(?: please)?")
_hud_open: Callable[[], bool] = lambda: False


# hand control: modes, and (only while the hand is the mouse) clicks by voice
_HAND_MODE: list[tuple[re.Pattern, dict]] = [
    (re.compile(r"(?:hand|hands|gesture) (?:control )?(?:window|windows) mode|(?:window|windows) (?:grab )?mode"
                r"|(?:hand|hands|gesture) control (?:to )?(?:window|windows) mode"), {"on": True, "mode": "windows"}),
    (re.compile(r"(?:hand|hands|gesture) (?:control )?(?:mouse|pointer|cursor) mode|(?:mouse|pointer|cursor) mode"
                r"|(?:hand|hands|gesture) control (?:to )?(?:mouse|pointer|cursor) mode"),
     {"on": True, "mode": "pointer"}),
]
_HAND_CLICK: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(?:left )?click(?: it| there| here)?(?: please)?"), "click"),
    (re.compile(r"double ?click(?: it| there| here)?|click twice"), "double_click"),
    (re.compile(r"right ?click(?: it| there| here)?|context menu"), "right_click"),
    (re.compile(r"scroll up(?: a bit| please)?"), "scroll_up"),
    (re.compile(r"scroll down(?: a bit| please)?"), "scroll_down"),
]
_hand_pointer: Callable[[], bool] = lambda: False


def set_hand_pointer(fn: Callable[[], bool]) -> None:
    """The assistant says whether hand control is on in mouse mode: only then do click phrases apply."""
    global _hand_pointer
    _hand_pointer = fn


def _hands(t: str) -> FastIntent | None:
    for rx, args in _HAND_MODE:
        if rx.fullmatch(t):
            return FastIntent("hand_control", dict(args))
    if _hand_pointer():
        for rx, action in _HAND_CLICK:
            if rx.fullmatch(t):
                return FastIntent("hand_control", {"on": True, "action": action})
    return None


def set_holodeck_open(fn: Callable[[], bool]) -> None:
    """The assistant says whether the Holodeck is open: its own phrases only apply then."""
    global _holo_open
    _holo_open = fn


def set_hud_open(fn: Callable[[], bool]) -> None:
    """The assistant says whether the hand camera view is open: "close the camera" only means it then."""
    global _hud_open
    _hud_open = fn


def _hud(t: str) -> FastIntent | None:
    if _HUD_OFF.fullmatch(t) or (_hud_open() and _HUD_OFF_OPEN.fullmatch(t)):
        return FastIntent("hand_hud", {"on": False})
    if _HUD_ON.fullmatch(t):
        return FastIntent("hand_hud", {"on": True})
    return None


_CLICK = re.compile(r"(?P<d>double )?(?:click|tap)(?: on)?(?: (?:the )?number)? (?P<n>.{1,80})|(?:press|hit) (?:the )?(?P<b>.{1,70} button)")
_CLICK_NOT = re.compile(r"(?:it|that|this|there|here|twice|on|off|once)(?: .*)?|.* (?:and|then) (?:then )?(?:type|click|tap|scroll|open|play|press|"
                        r"go|tell|close|search|write|say) .*")
_SCROLL = re.compile(r"scroll(?: (?:the )?(?:page|window))? (?:(?P<d>up|down)(?P<m> a (?:bit|little)| a lot)?|(?:back )?(?:(?:up|down) )?to the (?P<e>top|bottom))"
                     r"(?: of (?:the|this) (?:page|window))?")


_numbers_up: Callable[[], bool] = lambda: False
_HEARD = {"to": 2, "too": 2, "for": 4, "won": 1, "ate": 8}  # what the mic makes of a number
_NTH = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}


def set_numbers_up(fn: Callable[[], bool]) -> None:
    """The assistant says whether numbers are on the screen: only then is "two" alone a choice."""
    global _numbers_up
    _numbers_up = fn


def _chosen(t: str) -> int | None:
    mo = re.fullmatch(r"(?:(?:click|press|tap|pick|choose|open)(?: on)? )?(?P<k>the |number )*(?P<n>[a-z0-9 -]+?)(?P<o> one)?(?: please)?", t)
    if not mo:
        return None
    n = mo["n"]
    return words_to_int(n) or _NTH.get(n) or (_HEARD.get(n) if t != n else None)


def _screen(t: str) -> FastIntent | None:
    """Pressing what's on the screen, when it's said plainly."""
    if _numbers_up() and (n := _chosen(t)):
        return FastIntent("screen_control", {"action": "click", "number": n})
    if re.fullmatch(r"(?:show|give) (?:me )?(?:the |some )?numbers|number everything", t):
        return FastIntent("screen_control", {"action": "show_numbers"})
    if re.fullmatch(r"(?:hide|clear|remove|get rid of) (?:the |those )?numbers", t):
        return FastIntent("screen_control", {"action": "hide_numbers"})
    mo = _SCROLL.fullmatch(t)
    if mo:
        return FastIntent("screen_control", {
            "action": "scroll", "direction": mo["d"] or ("up" if mo["e"] == "top" else "down"),
            "amount": "end" if mo["e"] else {" a lot": "lot"}.get(mo["m"], "bit") if mo["m"] else "page"})
    mo = _CLICK.fullmatch(t)
    if not mo or _CLICK_NOT.fullmatch(name := (mo["n"] or mo["b"])):
        return None
    args = {"action": "click"} | ({"double": True} if mo["d"] else {})
    n = words_to_int(name)
    return FastIntent("screen_control", args | ({"number": n} if n else {"name": name}))


def _holodeck(t: str) -> FastIntent | None:
    if _holo_open():
        for rx, make in _HOLO_OPEN:
            mo = rx.fullmatch(t)
            if mo:
                return FastIntent("holodeck", make(mo))
    for rx in _HOLO_SHOW_ALWAYS:
        mo = rx.fullmatch(t)
        if mo:
            return FastIntent("holodeck", {"action": "show", "query": mo["q"][:120]})
    for rx, args in _HOLO_ALWAYS:
        if rx.fullmatch(t):
            return FastIntent("holodeck", dict(args))
    return None


_THEME = {"arc reactor": "arc", "arc": "arc", "original": "arc", "normal": "arc", "default": "arc", "iron man": "iron",
          "iron suit": "iron", "iron": "iron", "emerald": "emerald", "violet": "violet", "sunset": "sunset",
          "rose": "rose", "matrix": "matrix", "mono": "mono", "monochrome": "mono"}
_LOOK = re.compile(r"(?:(?:change|set|switch|turn|make|use|put on|go back|go)(?: to)? )?(?:(?:yourself|your|the|my)(?: main)? ?)?"
                   r"(?:(?:theme|look|colou?rs?|interface|ui) ?)?(?:(?:to|into) )?(?:the |your )?"
                   r"(?P<n>[a-z ]+?)(?: (?:theme|mode|look|colou?rs?))?")
_LOOK_WORD = re.compile(r"\b(?:theme|look|colou?rs?|mode|yourself|interface|ui)\b")
_MORE_LESS = re.compile(r"(?:be|make yourself|act|sound)(?: a (?:bit|little)| much)? (?P<d>more|less) "
                        r"(?P<w>sarcastic|funny|humorous|sophisticated|posh|formal)")
_MANNER = {"sarcastic": "sarcasm", "funny": "humour", "humorous": "humour", "sophisticated": "sophistication",
           "posh": "sophistication", "formal": "sophistication"}


_HEALTH = re.compile(
    r"(?:(?:run|do|start|perform|give me) )?(?:a |an |the |your )?(?:full |quick )?(?:health ?check(?: ?up)?|check ?up|diagnostics?(?: check)?|"
    r"self (?:test|check)|system check|doctor)(?: on yourself)?"
    r"|check (?:nvidia|yourself|your systems|your health|if (?:you're|you are|everything is|everything's|nvidia is|nvidia's) "
    r"(?:working|ok|okay|down|alright))"
    r"|is (?:nvidia|your brain|everything) (?:down|working|up|ok|okay|broken|alright|offline|online)"
    r"|are you (?:broken|working|working properly|ok|okay)|are (?:all )?(?:your )?systems (?:working|operational|ok|okay|online)"
    r"|what's wrong with you")


def _settings(t: str) -> FastIntent | None:
    """His own look and manner, when it's said plainly. Anything looser goes to the model."""
    mo = _MORE_LESS.fullmatch(t)
    if mo:
        return FastIntent("change_settings", {_MANNER[mo["w"]]: mo["d"]})
    if re.fullmatch(r"(?:stop|don't|quit) (?:calling|call) me(?: sir)?", t):  # normalising drops a last "sir"
        return FastIntent("change_settings", {"sir": 0})
    mo = _LOOK.fullmatch(t) if _LOOK_WORD.search(t) else None
    if mo and mo["n"] in _THEME:
        return FastIntent("change_settings", {"theme": _THEME[mo["n"]]})
    if mo and mo["n"] in NAMED and re.match(r"(?:change|set|switch|turn|make)\b", t):
        return FastIntent("change_settings", {"main_colour": mo["n"], "second_colour": mo["n"]})
    return None


def match(text: str, aliases: set[str]) -> FastIntent | KillIntent | None:
    t = normalise(text)
    if not t:
        return None
    if is_kill(t):
        return KillIntent()
    holo = _holodeck(t)
    if holo is not None:
        return holo
    hud = _hud(t)
    if hud is not None:
        return hud
    if not _holo_open():  # with the Holodeck open the hands are its, not the mouse's
        hand = _hands(t)
        if hand is not None:
            return hand
    pressed = _screen(t)
    if pressed is not None:
        return pressed
    x = heard_sum(strip_wake(text))
    if x is not None:
        return FastIntent("calculate", {"sum": x})
    if _HEALTH.fullmatch(t):
        return FastIntent("health_check", {})
    if re.fullmatch(r"(?:is|check|check on|how's|how is) (?:my |the )?(?:home )?(?:server|j ?server)(?: is| if it's)?"
                    r"(?: (?:up|down|ok|okay|online|offline|working|running|alive|doing|alright))?|(?:my |the )?server status", t):
        return FastIntent("server_status", {})
    if re.fullmatch(r"(?:find|look for|look into|investigate) (?:the |what the )?(?:issue|problem)(?: is)?(?: (?:with|on) (?:my |the )?(?:j ?)?server)?"
                    r"|(?:what's|what is) (?:wrong|the (?:problem|issue)|going on) with (?:my |the )?(?:home )?(?:j ?)?server"
                    r"|(?:investigate|diagnose|look into) (?:my |the )?(?:home )?(?:j ?)?server", t):
        return FastIntent("server_investigate", {})
    if re.fullmatch(r"restart (?:jarvis|yourself) on (?:my |the )?(?:home )?(?:j ?)?server|restart (?:the )?server(?:'s)? jarvis", t):
        return FastIntent("server_restart", {})
    if re.fullmatch(r"(?:back ?up yourself|back yourself up|(?:make|do|run|start) (?:a |the )?back ?up|back ?up|back ?up your (?:memory|memories|settings|data))(?: now)?", t):
        return FastIntent("backup_now", {})
    mo = _NOTIFY.fullmatch(strip_wake(text).strip())
    if mo and (mo["a"] or mo["b"] or mo["c"] or "notification" in t):
        said = mo["t"].strip(" \"'\u201c\u201d")
        if 0 < len(said) <= 500:
            return FastIntent("phone_notify", {"text": said})
    mine = _settings(t)
    if mine is not None:
        return mine
    named = _MUTE_HIM.fullmatch(text)
    if named:
        return FastIntent("mute", {"on": not named["un"], "who": "jarvis"})
    made = _shortcut(text) or _tutorial(text) or _fun(t) or _fun(" ".join(re.sub(r"[^a-z0-9' ]+", " ", strip_wake(text).lower()).split()))
    if made is not None:
        return made
    for rx, tool, args in _RULES:
        mo = rx.fullmatch(t)
        if not mo:
            continue
        if tool == "volume_set":
            n = words_to_int(mo.group("n"))
            if n is None or not 0 <= n <= 100:
                return None
            return FastIntent(tool, {"level": n})
        return FastIntent(tool, dict(args))
    mo = _OPEN.fullmatch(t)
    if mo and mo.group("a") in aliases:
        return FastIntent("open_app", {"alias": mo.group("a")})
    if mo and (url := site_url(mo.group("a"))):  # no such app, but everyone knows the website
        return FastIntent("open_url", {"url": url})
    if _SHOT.fullmatch(t):
        return FastIntent("screenshot", {})
    for rx in _TIMER:
        mo = rx.fullmatch(t)
        if mo:
            n = words_to_int("one" if mo.group("n") in ("a", "an") else mo.group("n"))
            if n is None or n <= 0:
                return None
            return FastIntent("timer_set", {"seconds": n * _UNIT[mo.group("u")]})
    mo = _SEARCH.fullmatch(t)
    if mo and mo.group("q").endswith(" on wikipedia"):
        return FastIntent("lookup", {"query": mo.group("q")[: -len(" on wikipedia")]})
    mo = _SHOW_SEARCH.fullmatch(t)
    if mo:
        return FastIntent("web_search", {"query": mo.group("q") or mo.group("q2")})
    # any other search is a question: the model searches, reads and answers out loud (ask_web)
    for rx in _WEATHER:
        mo = rx.fullmatch(t)
        if mo:
            g = mo.groupdict()
            day = "tomorrow" if "tomorrow" in (g.get("d"), g.get("d1")) else "today"
            return FastIntent("weather", {"place": g.get("p"), "day": day})
    mo = _NEWS.fullmatch(t)
    if mo:
        return FastIntent("news", {"topic": mo.group("q")})
    made = _save_playlist(text)
    if made is not None:
        return made
    made = _sim(text)
    if made is not None:
        return made
    made = _cad(text, t)
    if made is not None:
        return made
    hit = _more(t)
    if hit is not None and hit.tool == "remember":
        # keep the user's own capitals ("Sam", "PS5"), which normalising dropped
        mo = _REMEMBER_RAW.search(text)
        if mo and mo.group(1).lower().strip(" .!?") == hit.args["text"]:
            hit = FastIntent("remember", {"text": mo.group(1).strip(" .!?")})
    return hit


_PL_LINK = re.compile(r"(?:https?://)?open\.spotify\.com/\S+|spotify:playlist:\S+", re.I)
_PL_SAVE = re.compile(r"(?:save|remember|add|store)(?: this| that)?(?: as)?(?: my| the)?(?: spotify)? playlists?"
                      r"(?: (?:named|called))?\s*(?P<n>.*)", re.I)


def _save_playlist(text: str) -> FastIntent | None:
    """'save my playlist best music ever as <link>' -> spotify_save_playlist. Uses the raw text: the link's
    capitals matter, and normalising would lowercase them."""
    raw = " ".join(strip_wake(text).split())
    mo = _PL_LINK.search(raw)
    if not mo:
        return None
    mo2 = _PL_SAVE.fullmatch(raw[: mo.start()].strip())
    if not mo2:
        return None
    name = re.sub(r"\b(?:as|is|at|link)$", "", mo2.group("n").strip(" ,:.!?"), flags=re.I).strip(" ,:.!?")
    if not 2 <= len(name) <= 60:
        return None
    return FastIntent("spotify_save_playlist", {"name": name, "link": mo.group(0).rstrip(".,!?)")})


# 3D models. Only with a size ("40 mm") or a 3D word, so "make it louder" or "make a note" never land here.
_CAD_UNIT = re.compile(r"\d ?(?:mm|cm)\b|\b(?:mm|cm|millimet(?:er|re)s?|centimet(?:er|re)s?|inch(?:es)?)\b")
_CAD_3D = re.compile(r"\b(?:3d|three d|openscad|open scad|printable|stl)\b")
_CAD_SHAPE = re.compile(r"\b(?:taller|shorter|wider|narrower|thicker|thinner|longer|bigger|smaller|deeper|"
                        r"shallower|rounder|hole|holes|slot|wall|walls|edges?|long|tall|wide|thick|high|deep|"
                        r"across|diameter|radius)\b")
_CAD_NEW = re.compile(r"(?:a|an) (?!bit|little|touch|tad|few|couple|lot)")  # "make this a cable clip": a new part
_CAD_NOT = re.compile(r"(?:a |an |the |my |some )?(?:shortcut|note|reminder|timer|list|folder|file|playlist|"
                      r"call|copy|backup|cup|screenshot|document|song|mix|set)\b")
_CAD_MAKE = re.compile(r"(?:make|design|model|create|build|3d print)(?: me| us)?(?: this| these)? (?P<d>.{3,300})")
_CAD_EDIT = re.compile(r"(?:make|change|edit|adjust|modify|update|resize) (?P<s>it|that|this|the (?:last )?(?:3d )?"
                       r"(?:model|part|design|print))(?: so(?: that)?| to be)? (?P<c>.{2,300})")
# What MACHINA (JammyCORE's parts workshop) sends for the part on its screen: 'Change my 3D model "Cable Clip": ...'
_CAD_NAMED = re.compile(r"(?:change|edit) my 3d model [\"“](?P<m>[^\"”]{1,80})[\"”]\s*:\s*(?P<c>.{2,600})", re.I)


# Simulations. What PRISM (JammyCORE's lab) sends for the experiment on its screen comes first.
_SIM_NAMED = re.compile(r"(?:change|edit) my experiment [\"“](?P<m>[^\"”]{1,80})[\"”]\s*:\s*(?P<c>.{2,600})", re.I)
_SIM_MAKE = re.compile(r"(?:please )?(?:simulate|run (?:me )?a simulation of|make (?:me )?a simulation(?: of)?:?)"
                       r"\s+(?P<d>.{3,600})", re.I)


def _sim(text: str) -> FastIntent | None:
    """'simulate a pendulum 2 m long' -> simulate; PRISM's 'Change my experiment "X": ...' -> simulate_edit."""
    raw = " ".join(strip_wake(text).split()).strip(" .!?")
    mo = _SIM_NAMED.fullmatch(raw)
    if mo:
        return FastIntent("simulate_edit", {"change": mo.group("c").strip(), "experiment": mo.group("m").strip()})
    mo = _SIM_MAKE.fullmatch(raw)
    if mo:
        return FastIntent("simulate", {"description": raw[:600]})
    return None


def _cad(text: str, t: str) -> FastIntent | None:
    """'make this: a 40 mm cable clip' -> model_3d; 'make it 10 mm taller' -> model_3d_edit. The user's own
    words go to the tool (normalising would turn 6.5 mm into 6 5 mm)."""
    raw = " ".join(strip_wake(text).split()).strip(" .!?")
    mo = _CAD_NAMED.fullmatch(raw)
    if mo:
        return FastIntent("model_3d_edit", {"change": mo.group("c").strip(), "model": mo.group("m").strip()})
    mo = _CAD_EDIT.fullmatch(t)
    if mo and not _CAD_NEW.match(mo.group("c")):
        c, pronoun = mo.group("c"), mo.group("s") in ("it", "that", "this")
        sized, shaped = _CAD_UNIT.search(c), _CAD_SHAPE.search(c)
        if (sized and shaped) if pronoun else (sized or shaped):
            return FastIntent("model_3d_edit", {"change": raw[:600]})
    mo = _CAD_MAKE.fullmatch(t)
    if mo and not _CAD_NOT.match(mo.group("d")) and not mo.group("d").startswith(("it ", "that ")):
        if _CAD_UNIT.search(mo.group("d")) or _CAD_3D.search(t) or re.match(r"(?:a|an) (?:\w+ ){0,3}model of ", mo.group("d")):
            return FastIntent("model_3d", {"description": raw[:600]})
    return None


_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "proceed", "affirmative",
        "do it", "go ahead", "go for it", "yes please", "please do", "correct", "that's right"}
_NO = {"no", "nope", "nah", "cancel", "stop", "don't", "do not", "never mind", "abort", "no thanks",
       "negative", "forget it", "don't do it"}


def classify_confirm(text: str) -> Literal["yes", "no", "unclear"]:
    t = normalise(text)
    if not t:
        return "unclear"
    w = t.split()
    grams = set(w) | {" ".join(w[i:i + 2]) for i in range(len(w) - 1)} | {" ".join(w[i:i + 3]) for i in range(len(w) - 2)}
    yes, no = bool(grams & _YES), bool(grams & _NO)
    if yes == no:
        return "unclear"  # neither, or both ("yes, but don't")
    covered = sum(1 for x in w if x in _YES | _NO | {"do", "it", "please", "go", "ahead", "thanks", "mind", "never",
                                                     "not", "for", "forget", "that's", "right", "sir"})
    if covered < len(w):
        return "unclear"  # extra words we don't understand: don't guess on a risky action
    return "yes" if yes else "no"
