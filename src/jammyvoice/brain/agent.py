"""The agent loop: model -> tool calls -> gate -> tools -> model, at most N rounds.

Everything the model asks for goes through registry.validate() (typed, bounded
args) and safety.gate.check() (SAFE / CONFIRM / BLOCKED, taint). Nothing else can
run. Spoken output is yielded sentence by sentence as the model streams it.
"""

import asyncio
import difflib
import hashlib
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel

from jammyvoice.brain.client import BrainError, TextDelta, ToolCallDelta
from jammyvoice.brain.json_actions import JSON_INSTRUCTIONS, FinalText, ParseError, parse_action, written_calls
from jammyvoice.brain.memory import SessionMemory
from jammyvoice.brain.manner import Sirs, reminder, unlabel
from jammyvoice.brain.prompts import request_options, system_prompt
from jammyvoice.brain.router import Route, wants_restyle
from jammyvoice.brain.spoken import SpokenReply
from jammyvoice.brain.toolcalls import ToolCall, assemble
from jammyvoice.config.schema import BrainConfig, ModelConfig
from jammyvoice.core.events import Event
from jammyvoice.safety.gate import ASK, Allow, Deny, NeedConfirm, TurnContext, check
from jammyvoice.safety.policy import Policy
from jammyvoice.safety.untrusted import wrap_untrusted
from jammyvoice.tools.commands import CommandAllowlist
from jammyvoice.tools.registry import Registry, ToolArgError, ToolResult

log = logging.getLogger(__name__)
_APP_TOOLS = {"open_app", "close_app", "focus_app"}
_APP_NOISE = {"the", "app", "up", "my", "a", "exe", "launcher", "application", "program", "for", "windows"}

ERROR_LINES = {
    "network": "I'm afraid I can't reach my brain, {a}. Simple commands still work, mind you.",
    "timeout": "My brain is being frightfully slow, {a}. Simple commands still work, mind you.",
    "rate_limit": "I'm being asked to wait my turn, {a}. One moment, if I may.",
    "auth": "My API key was refused, {a}. Rather awkward. Do check the key in the dot env file.",
    "server": "The language service is having a spot of bother, {a}. Simple commands still work.",
    "bad_request": "I'm afraid the language service turned that one down, {a}.",
}
# Both tiers live on the same host: after a network failure or timeout the other model
# can't answer either, and trying doubles the wait (measured 6.2 s offline). A 5xx can
# be one model's problem, so that one is worth a second try.
_FALLBACK_KINDS = {"server"}
# a first-round sentence that says something was done; with no tool called, nothing was
_CLAIM = re.compile(
    r"\s*(?:(?:ok(?:ay)?|right|very well|certainly|of course|done|there we are|there you go)[,.!]?\s*)*"
    r"(?:(?:i(?:'ve| have)|it's|that's|you're)\s+(?:now\s+)?)?(?:now\s+)?"
    r"(?:playing|opening|opened|launching|launched|starting|started|removed|deleted|created|made|changed|updated|"
    r"edited|turned|queued|added|liked|skipped|paused|closed|muted|saved|set up|shuffling|resumed|stopped|pausing|stopping|resuming|skipping|muting|closing|deleting|removing|creating|changing|setting|turning|queuing|queueing|liking|saving)\b",
    re.I)
# "The model is still rendering": tools finish before they answer, so with no tool called nothing is going on
_PENDING = re.compile(
    r"\b(?:still|now|currently|almost|nearly|just|not quite)\b.{0,60}\b(?:being (?:\w+ly )?(?:made|crafted|generated|"
    r"rendered|created|built|designed|prepared|printed|processed)|rendering|generating|processing|finishing|"
    r"crafting|designing|building it|working on (?:it|that|your))\b"
    r"|\bbeing (?:made|crafted|generated|rendered|created|built|designed)\b.{0,20}\b(?:now|as we speak|right now)\b"
    r"|\b(?:it'?ll|it will|it should|will|should) (?:be ready|appear|be done|be finished)\b.{0,60}"
    r"\b(?:shortly|soon|moments?|minutes?)\b"
    r"|\bi(?:'ll| will| certainly will)\b.{0,30}\b(?:the moment|when|once|as soon as) it(?:'s| is) (?:ready|done|finished)\b",
    re.I)
_SEARCHES = {"ask_web", "web_search", "lookup"}  # the window shows these while they run
_RAW_RESULT = re.compile(r"""\s*\{\s*["']ok["']\s*:""")  # a tool's answer to the model, read back as if it were a reply
OWN_WORDS = ("(You repeated a tool's raw data. The user must never see that. Answer what they asked, in your own words, "
             "in one to three short sentences.)")
NUDGE = ("You did not call any tool, so nothing happened, and nothing is running in the background. If the user is "
         "waiting for something you said you were making, it was never started: call the tool for it now. If the user asked for an action, call the right tool now; "
         "if none fits, say you can't do that. Never say you did something you did not do.")
# Asked who someone is, or told "no, I mean...": the model's memory is the wrong place to look. The fast one
# would sooner invent an answer than search, so nothing it says is spoken until it has looked.
_LOOK_UP = re.compile(
    r"\b(?:who(?:'s|s| is| was| are| were)|do you know(?: who| of| about)?|(?:have you |ever )heard (?:of|about))\s+"
    r"(?!(?:i|i'm|me|my|mine|you|your|we|us|our|this|that|there|here|who|of|about|how|what|when|where|why|if|the (?:time|date|day))\b)\w"
    r"|^\W*(?:no+|nah|nope|wrong)\b.*\b(?:i mean|i meant|talking about|asking about|as in)\b"
    r"|^\W*(?:i'?m|i am|i was) (?:talking|asking) about\b"
    r"|\bthat(?:'s| is|s) (?:not (?:who|what|him|her|them)|the wrong (?:person|one|guy))\b", re.I)
LOOK_UP = ("(Before answering: if this is about who or what something is, call ask_web now, with a short query made "
           "from the name and what the user has said about it. Do not answer from memory. If they want something "
           "done instead, do that.)")
# "Make yourself look like Iron Man", "make ur colours festive": the model likes to say it has, without doing
# it. Two nets: what was asked (router.wants_restyle)...
# ...and what he says: "I've swapped the scheme for a Christmas jumper", however it was asked
_DID = re.compile(r"\bI(?:'ve|\u2019ve| have) (?:just |already )?(?:silenced|muted|unmuted|opened|launched|closed|paused)\b", re.I)
_SAID_LOOK = re.compile(
    r"\b(?:i(?:'ve|\u2019ve| have)|i(?:'m|\u2019m| am) (?:now )?|consider it|there we are|now)\b.{0,40}\b(?:swapped|set|changed|"
    r"switched|given|gone|turned|painted|recolou?red|redecorated|made|applied|dressed|put|designed|adjusted|updated|tuned|"
    r"wearing|donned|adopted|dialled|toned|sporting)\b.{0,80}\b(?:theme|colou?rs?|scheme|palette|interface|sarcasm|humou?r|look|"
    r"red|green|blue|gold|golden|purple|pink|orange|black|white|silver|butler|livery|attire|outfit)\b", re.I)
SETTINGS = ("(You did not call any tool, so nothing changed. Call change_settings now with every change they asked for. "
            "You may choose the colours yourself: give #RRGGBB codes for main_colour and second_colour. If this isn't "
            "about your own look or manner, call the right tool, or say you can't do it.)")
_SECRET_TEXT_TOOLS = {"type_text", "clipboard_write", "create_file"}  # log length + hash, never the text
# The longest silence a round may have. Tool calls arrive in one piece once the model has written them, so
# a long call (a part described for a 3D model) is a long quiet spell: the senior model, at 550B, needs
# more. Being offline still fails in seconds (the connect timeout).
READ_TIMEOUT_S = {1: 15.0, 2: 45.0}
# Thinking comes out of the same allowance as the answer: with the usual 512 it often used it all and said nothing.
MAX_TOKENS, THINKING_TOKENS = 512, 4096


PHONE_ONLY = frozenset({"phone_open_music"})
PHONE_NOTE = ("\nThis request came from the user's iPhone (Jammy Mobile); your reply is spoken there. Music means "
              "their phone's music app: use phone_open_music (kind \"app\" just to open the music app). "
              "Spotify, \"Amazon Music\" or \"YouTube Music\" means the phone's app, never a PC app. PC tools still act on "
              "the PC.")
MCP_NOTE = ("\nConnected apps ({apps}): to do something in one, use its mcp__<app>__ tools, never run_command, "
            "open_app or a script. When one of those tools returns done, it worked: tell the user in one sentence "
            "and stop; never try the same thing another way.")
DESK_MUSIC = frozenset({"spotify_play", "spotify_queue", "spotify_shuffle", "spotify_like", "spotify_now_playing",
                        "dj_play", "dj_why", "media"})


def _claims(sentence: str) -> bool:
    return bool(_CLAIM.match(sentence) or _DID.search(sentence) or _PENDING.search(sentence) or _SAID_LOOK.search(sentence))


@dataclass(frozen=True)
class ModelSlot:
    id: str
    cfg: ModelConfig


def safe_args(tool: str, args: BaseModel) -> dict:
    d = args.model_dump(mode="json")
    if tool in _SECRET_TEXT_TOOLS and "text" in d:
        t = d.pop("text")
        d["text_len"], d["text_sha256"] = len(t), hashlib.sha256(t.encode()).hexdigest()[:12]
    return d


class _RoundFailed(Exception):
    def __init__(self, err: BrainError):
        self.err = err


class Agent:
    def __init__(
        self,
        client,
        registry: Registry,
        policy: Policy,
        allowlist: CommandAllowlist,
        memory: SessionMemory,
        cfg: BrainConfig,
        models: dict[int, ModelSlot],
        confirm: Callable[[str], Awaitable[bool]],
        emit: Callable[[Event], None],
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.client, self.registry, self.policy, self.allowlist = client, registry, policy, allowlist
        self.memory, self.cfg, self.models = memory, cfg, models
        self.confirm, self.emit, self.sleep = confirm, emit, sleep
        self.last_extra_body: dict | None = None
        self.last_model = ""
        self.notes: Callable[[], str] | None = None  # what the user asked to be remembered
        self._last_say = ""
        self._down = False  # the last question got no answer from any model

    # ---------- public ----------
    async def run(self, text: str, route: Route, ctx: TurnContext, turn_id: str | None = None,
                  on_first_text: Callable[[], None] | None = None, said: str | None = None) -> AsyncIterator[str]:
        """said: the user's own words, when text is something else (a shortcut's stored action)."""
        a = self.cfg.address
        self._on_first_text = on_first_text
        self._tid, self._text = turn_id, text
        self._said = text if said is None else said
        self._tainted = ctx.tainted
        self._approved: set[str] = set()  # said yes to after outside text: not asked again this turn
        self._origin = ctx.origin
        tier = 2 if route.tier == 2 else 1
        reasoning = route.reasoning
        reply = SpokenReply(self.cfg.max_spoken_sentences, a)
        self.memory.add({"role": "user", "content": text})
        last_tool_say = ""
        tried_other = rate_waited = json_retry = raw_retry = False
        rounds = 0
        held: list[str] = []  # first-round sentences that claim an action, kept until we know one ran
        nudged = False
        # the user's own words only: a shortcut's stored action is never a question about somebody
        look_up = bool(_LOOK_UP.search(self._said)) and "ask_web" in self._offered(tier)
        can_change = "change_settings" in self._offered(tier)
        must_act = (can_change and not look_up and wants_restyle(self._said))
        self._nudge = LOOK_UP if look_up else None
        while True:
            if rounds >= self.cfg.max_tool_rounds:
                line = f"I seem to be going in circles, {a}."
                self.memory.add({"role": "assistant", "content": line})
                for s in reply.flush():
                    yield s
                yield line
                return
            slot = self.models[tier]
            self.last_model = slot.id
            try:
                if slot.cfg.tool_mode == "json":
                    text_out, calls, parse_err = await self._json_round(slot, tier, reasoning)
                    if parse_err is not None:
                        if not json_retry:
                            json_retry = True
                            self._json_feedback = parse_err
                            continue
                        yield f"Sorry, {a}, I got muddled. Please try again."
                        return
                    self._json_feedback = None
                    for s in reply.feed(text_out):
                        if rounds == 0 and (look_up or must_act or held or _claims(s)):
                            held.append(s)
                        else:
                            yield s
                else:
                    text_out, calls = "", []
                    braces = ""  # from the first "{" on: perhaps a tool call written out as words
                    async for kind, value in self._native_round(slot, tier, reasoning):
                        if kind == "text":
                            if braces or "{" in value:
                                before, brace, after = ("", "", value) if braces else value.partition("{")
                                braces += brace + after
                                value = before
                            text_out += value
                            for s in reply.feed(value):
                                if rounds == 0 and (look_up or must_act or held or _claims(s)):
                                    held.append(s)
                                else:
                                    yield s
                        else:
                            calls = value
                    if braces and not calls:
                        calls = written_calls(braces)
                        if calls:
                            log.info("tool call written as text; running it", extra={
                                "turn_id": self._tid, "tools": [c.name for c in calls]})
                        elif _RAW_RESULT.match(braces):
                            log.info("read back a tool's raw answer; asking again", extra={"turn_id": self._tid})
                            if not raw_retry:
                                raw_retry = True
                                reply = SpokenReply(self.cfg.max_spoken_sentences, a)
                                self._nudge = OWN_WORDS
                                continue
                        else:  # just an answer with a brace in it
                            text_out += braces
                            for s in reply.feed(braces):
                                if rounds == 0 and (look_up or must_act or held or _claims(s)):
                                    held.append(s)
                                else:
                                    yield s
            except _RoundFailed as rf:
                e = rf.err
                log.warning("brain error", extra={"turn_id": self._tid, "kind": e.kind, "model": slot.id})
                if e.kind == "rate_limit" and not rate_waited:
                    rate_waited = True
                    yield ERROR_LINES["rate_limit"].format(a=a)
                    await self.sleep(e.retry_after or 1.0)
                    continue
                if e.kind in _FALLBACK_KINDS and not tried_other and not reply.full_text:
                    tried_other = True
                    tier = 1 if tier == 2 else 2
                    continue
                if e.kind != "rate_limit":
                    self._brain(False)
                if not reply.full_text:
                    yield ERROR_LINES[e.kind].format(a=a)
                return

            self._nudge = None
            self._brain(True)
            if reasoning and not calls and not text_out.strip() and not reply.full_text:
                log.info("thought until it ran out of room; answering without", extra={"turn_id": self._tid})
                reasoning = False
                continue
            reasoning = reasoning and not calls  # it has thought; using what a tool found is quick
            if look_up:  # whatever it said first was from memory
                look_up, held = False, []
                if not calls:
                    log.info("answered without looking it up; asking again", extra={"turn_id": self._tid})
                    reply = SpokenReply(self.cfg.max_spoken_sentences, a)
                    self._nudge = LOOK_UP
                    continue
                reply = SpokenReply(self.cfg.max_spoken_sentences, a)
            if not calls:
                tail = reply.flush()
                if rounds == 0 and (held or any(_claims(s) for s in tail)):
                    if not nudged:
                        nudged = True
                        wanted = held + tail
                        log.info("claimed an action without a tool; asking again", extra={"turn_id": self._tid})
                        held = []
                        reply = SpokenReply(self.cfg.max_spoken_sentences, a)
                        said_look = any(_SAID_LOOK.search(s) for s in wanted)
                        self._nudge = SETTINGS if can_change and (must_act or said_look) else NUDGE
                        continue
                    held, tail = [], []
                    yield f"Sorry, {a}, I couldn't do that."
                for s in held + tail:
                    yield s
                if not reply.full_text and last_tool_say:
                    yield last_tool_say  # model said nothing after acting: use the tool's line
                if reply.full_text:
                    self.memory.add({"role": "assistant", "content": unlabel(reply.full_text)})
                if reply.screen_text:
                    self.emit(Event("show", self._tid, {"text": Sirs(a)(unlabel(reply.screen_text), 0 if self.cfg.sir == 0 else 100)}))
                return

            for s in held:
                yield s
            held = []
            rounds += 1
            self._remember_calls(slot, text_out, calls)
            escalated = False
            answered: set[str] = set()
            try:
                for c in calls:
                    await self._answer_call(c, tier, slot, answered)
                    if c.name == "escalate" and tier == 1:
                        tier, escalated = 2, True
                    if c.id in answered and self._last_say:
                        last_tool_say = self._last_say
            except asyncio.CancelledError:
                # barge-in/kill mid-tool: pair every saved call with a result, then stop
                for c in calls:
                    if c.id not in answered:
                        self._remember_result(slot, c, "error: cancelled by the user")
                raise
            if escalated:
                log.info("escalate", extra={"turn_id": self._tid})

    def _brain(self, ok: bool) -> None:
        """Tell the window when he can't think, and when he can again: it offers a health check meanwhile."""
        if not ok or self._down:
            self._down = not ok
            self.emit(Event("brain", self._tid, {"ok": ok}))

    async def _answer_call(self, c: ToolCall, tier: int, slot: ModelSlot, answered: set[str]) -> None:
        self._last_say = ""
        if c.name == "escalate":
            content = ("Escalated to the senior model. Answer the user's request now." if tier == 1
                       else "error: you are already the senior model; answer directly.")
        else:
            content, res = await self._do_call(c)
            if res is not None and res.ok and res.say:
                self._last_say = res.say
            if res is not None and res.show:
                self.emit(Event("show", self._tid, {"text": res.show}))
        self._remember_result(slot, c, content)
        answered.add(c.id)

    # ---------- one model request ----------
    def _prepare(self, slot: ModelSlot, tier: int, reasoning: bool, json_mode: bool) -> tuple[list[dict], dict | None]:
        opts = request_options(slot.cfg, reasoning)
        prompt = system_prompt(self.cfg, tier, reasoning, opts.get("system_prefix", ""), has_tools=True)
        if self.notes is not None:
            prompt += self.notes()
        prompt += f"\nCurrent local time: {datetime.now().astimezone():%A %Y-%m-%d %H:%M (UTC%z)}."
        if self._origin == "phone":
            prompt += PHONE_NOTE
        apps = sorted({n.split("__")[1] for n in self._offered(tier) if n.startswith("mcp__")})
        if apps:
            prompt += MCP_NOTE.format(apps=", ".join(apps))
        if json_mode:
            schemas = self.registry.openai_schemas(self._offered(tier))
            catalogue = "\n".join(
                f"- {s['function']['name']}: {s['function']['description']} args schema: "
                f"{json.dumps(s['function']['parameters'].get('properties', {}))}" for s in schemas
            )
            prompt += f"\n\n{JSON_INSTRUCTIONS}\nTools:\n{catalogue}"
        self.memory.set_system({"role": "system", "content": prompt})
        self.last_extra_body = opts.get("extra_body")
        messages = self.memory.window()
        if manner := reminder(self.cfg, self._text):  # on a copy: it's never kept in memory
            i = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"), None)
            if i is not None:
                messages = [*messages[:i], {**messages[i], "content": f"{messages[i]['content']}{manner}"}, *messages[i + 1:]]
        if self._nudge:
            messages = messages + [{"role": "user", "content": self._nudge}]
        return messages, self.last_extra_body

    def _offered(self, tier: int) -> list[str]:
        names = [n for n in self.policy.allowed_names() if n in self.registry.names()]
        phone = getattr(self, "_origin", None) == "phone"
        # from the phone, music means the phone's own music app; from the PC, the PC's Spotify
        hide = DESK_MUSIC if phone else PHONE_ONLY
        return [n for n in names if not (n == "escalate" and tier == 2) and n not in hide]

    async def _native_round(self, slot: ModelSlot, tier: int, reasoning: bool):
        messages, extra = self._prepare(slot, tier, reasoning, json_mode=False)
        tools = self.registry.openai_schemas(self._offered(tier))
        must = {"must_call": "change_settings"} if self._nudge is SETTINGS else {}
        deltas: list[ToolCallDelta] = []
        try:
            async for d in self.client.stream_chat(slot.id, messages, tools=tools, extra_body=extra, **must,
                                                   max_tokens=THINKING_TOKENS if reasoning else MAX_TOKENS,
                                                   read_timeout=READ_TIMEOUT_S[tier]):
                if isinstance(d, TextDelta):
                    if self._on_first_text is not None:
                        self._on_first_text()  # latency: first token from the model
                        self._on_first_text = None
                    yield "text", d.text
                elif isinstance(d, ToolCallDelta):
                    deltas.append(d)
        except BrainError as e:
            raise _RoundFailed(e) from e
        yield "calls", assemble(deltas) if deltas else []

    _json_feedback: str | None = None
    _nudge: str | None = None
    _text: str = ""  # what the user said this turn

    async def _json_round(self, slot: ModelSlot, tier: int, reasoning: bool):
        messages, extra = self._prepare(slot, tier, reasoning, json_mode=True)
        if self._json_feedback:
            messages = messages + [{"role": "user", "content":
                                    f"Your last reply could not be used: {self._json_feedback}. {JSON_INSTRUCTIONS}"}]
        raw = ""
        try:
            async for d in self.client.stream_chat(slot.id, messages, extra_body=extra,
                                                   max_tokens=THINKING_TOKENS if reasoning else MAX_TOKENS,
                                                   read_timeout=READ_TIMEOUT_S[tier]):
                if isinstance(d, TextDelta):
                    if self._on_first_text is not None:
                        self._on_first_text()
                        self._on_first_text = None
                    raw += d.text
        except BrainError as e:
            raise _RoundFailed(e) from e
        parsed = parse_action(raw)
        if isinstance(parsed, ParseError):
            return "", [], parsed.reason
        if isinstance(parsed, FinalText):
            return parsed.text, [], None
        return "", [parsed], None

    # ---------- memory ----------
    def _remember_calls(self, slot: ModelSlot, text: str, calls: list[ToolCall]) -> None:
        if slot.cfg.tool_mode == "json":
            c = calls[0]
            self.memory.add({"role": "assistant", "content": json.dumps(
                {"action": "tool", "name": c.name, "args": json.loads(c.args_json or "{}")})})
            return
        self.memory.add({
            "role": "assistant",
            "content": text or None,
            "tool_calls": [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.args_json}}
                           for c in calls],
        })

    def _remember_result(self, slot: ModelSlot, c: ToolCall, content: str) -> None:
        if slot.cfg.tool_mode == "json":
            self.memory.add({"role": "user", "content": f"[result of {c.name}] {content}"})
        else:
            self.memory.add({"role": "tool", "tool_call_id": c.id, "content": content})

    # ---------- one tool call ----------
    async def _do_call(self, c: ToolCall) -> tuple[str, ToolResult | None]:
        """Returns (content for the model, result or None if nothing ran)."""
        try:
            args = self.registry.validate(c.name, c.args_json)
        except ToolArgError as e:
            self._log_action(c.name, None, "rejected", e.message)
            return f"error: {e.message}", None
        if c.name in (DESK_MUSIC if self._origin == "phone" else PHONE_ONLY):
            self._log_action(c.name, args, "rejected", "not available from this device")
            return ("error: that tool isn't available here. From the phone, use phone_open_music for music; "
                    "you can't control the phone's playback."), None
        if c.name in _APP_TOOLS and not self._asked_for(args.alias):
            self._log_action(c.name, args, "rejected", "not what the user asked for")
            return (f"error: the user did not ask for {args.alias}. Never open or close a different app than the "
                    "one they named; if you can't find theirs, say so."), None
        ctx = TurnContext(self._origin, self._tainted)
        decision = check(c.name, args, ctx, self.policy, self.allowlist, self.cfg.address)
        if isinstance(decision, Deny):
            self._log_action(c.name, args, "denied", decision.reason)
            return f"error: not allowed ({decision.reason}). Tell the user you can't do that.", None
        if c.name == "install_software":
            from jammyvoice.tools.install import install_source_problem

            why = install_source_problem(args, self._said)  # the user's own words this turn, nothing else
            if why is not None:
                self._log_action(c.name, args, "rejected", "source not named by the user")
                return f"error: {why}", None
        if isinstance(decision, NeedConfirm) and not (decision.tainted_only and c.name in self._approved):
            readback = decision.readback
            prepare = self.registry.get(c.name).prepare
            if prepare is not None:  # the exact readback: an installer's publisher, an MCP server's name
                try:
                    said = await prepare(args)
                except ToolArgError as e:
                    self._log_action(c.name, args, "rejected", e.message)
                    return f"error: {e.message}", None
                lead = "That came after reading outside text. " if decision.tainted_only else ""
                readback = f"{lead}{said} {ASK}"
            self.emit(Event("tool", self._tid, {"name": c.name, "status": "confirm"}))
            if not await self.confirm(readback):
                self._log_action(c.name, args, "declined", "")
                return "error: the user declined. Do not retry; acknowledge briefly.", None
            if decision.tainted_only:  # one yes per tool per turn; CONFIRM tools still ask every time
                self._approved.add(c.name)
        assert isinstance(decision, (Allow, NeedConfirm))
        tool = self.registry.get(c.name)
        self.emit(Event("tool", self._tid, {"name": c.name, "status": "running",
                                            **({"query": args.query} if c.name in _SEARCHES else {})}))
        try:
            res = await tool.run(args)
        except Exception as e:  # a broken tool must not break the turn
            log.exception("tool crashed", extra={"tool": c.name})
            self._log_action(c.name, args, "failed", type(e).__name__)
            return f"error: the {c.name} tool failed ({type(e).__name__}).", None
        self._log_action(c.name, args, "ok" if res.ok else "failed", res.say, web=res.web)
        payload = json.dumps({"ok": res.ok, "say": res.say, **res.data}, default=str)
        if tool.untrusted_output:
            self._tainted = True  # every later call this turn needs a confirm
            return wrap_untrusted(c.name, payload), res
        return payload, res

    def _asked_for(self, alias: str) -> bool:
        """Did the user name this app, in this request or the last few? ('oderso' must not become notepad.)"""
        said = [self._text] + [m.get("content") or "" for m in self.memory.window()[-8:] if m.get("role") == "user"]
        heard = set(re.findall(r"[a-z0-9]+", " ".join(said).lower()))
        want = [w for w in re.findall(r"[a-z0-9]+", alias.lower()) if w not in _APP_NOISE]
        if not want:
            return True
        return any(w in heard or difflib.get_close_matches(w, heard, n=1, cutoff=0.75) for w in want)

    def _log_action(self, tool: str, args: BaseModel | None, result: str, detail: str,
                    web: dict | None = None) -> None:
        log_action(self._tid, self._text, tool, args, result, detail, self._tainted, self._origin)
        self.emit(Event("action", self._tid, {"tool": tool, "result": result, "detail": detail,
                                              **({"web": web} if web else {})}))


def log_action(tid, transcript, tool: str, args: BaseModel | None, result: str, detail: str,
               tainted: bool, origin: str) -> None:
    """Every tool decision, from any path, lands here (spec: timestamp, transcript, tool, args, result)."""
    log.info("action", extra={
        "turn_id": tid, "transcript": transcript, "tool": tool,
        "tool_args": safe_args(tool, args) if args is not None else None,
        "result": result, "detail": detail, "tainted": tainted, "origin": origin,
    })
