"""The safety gate. Every tool call from every path (fast path, LLM, API) goes
through check() before anything runs. Pure logic: no I/O, fully tested.

Rules, in order:
  1. BLOCKED (or missing from the policy, or hard-blocked) -> Deny.
  2. run_command on the allowlist counts as SAFE; any other argv is CONFIRM.
  3. CONFIRM -> NeedConfirm with a spoken readback. Whatever the origin.
  4. SAFE in a tainted turn (outside text was read this turn) -> NeedConfirm.
  5. Otherwise Allow.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from jammyvoice.safety.policy import Policy, SafetyClass
from jammyvoice.tools.commands import CommandAllowlist


@dataclass(frozen=True)
class TurnContext:
    origin: Literal["voice", "fast", "api", "followup"]
    tainted: bool = False


@dataclass(frozen=True)
class Allow:
    pass


@dataclass(frozen=True)
class NeedConfirm:
    readback: str


@dataclass(frozen=True)
class Deny:
    reason: str


Decision = Allow | NeedConfirm | Deny
_ASK = "Say yes to proceed, or cancel."


def describe(tool: str, args: BaseModel, a: str) -> str:
    """One spoken sentence saying exactly what would happen."""
    d = args.model_dump()
    if tool == "power":
        return {
            "shutdown": f"Shutting down in 10 seconds, {a}.",
            "restart": f"Restarting in 10 seconds, {a}.",
            "sleep": f"Putting the computer to sleep, {a}.",
        }[d["action"]]
    if tool == "close_app":
        return f"Close {d['alias']}, {a}? Unsaved work may be lost."
    if tool == "type_text":
        return f"Type {len(d['text'])} characters into the active window, {a}?"
    if tool == "run_command":
        return f"Run the command: {' '.join(d['argv'])}, {a}?"
    if tool == "open_url":
        return f"Open {d['url']}, {a}?"
    if tool in ("open_file", "open_folder"):
        return f"Open {d['path']}, {a}?"
    if tool == "clipboard_write":
        return f"Replace your clipboard with {len(d['text'])} characters, {a}?"
    return f"Run {tool.replace('_', ' ')}, {a}?"


def check(tool: str, args: BaseModel, ctx: TurnContext, policy: Policy, allowlist: CommandAllowlist,
          address: str = "sir") -> Decision:
    klass = policy.class_of(tool)
    if klass is SafetyClass.BLOCKED:
        return Deny(f"{tool} is not allowed")
    if tool == "run_command" and klass is SafetyClass.CONFIRM and allowlist.allows(list(args.argv)):
        klass = SafetyClass.SAFE
    if klass is SafetyClass.CONFIRM:
        return NeedConfirm(f"{describe(tool, args, address)} {_ASK}")
    if ctx.tainted:
        return NeedConfirm(f"That came after reading outside text. {describe(tool, args, address)} {_ASK}")
    return Allow()
