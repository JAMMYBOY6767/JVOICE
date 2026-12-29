"""The safety gate. Every tool call from every path (fast path, LLM, API) goes
through check() before anything runs. Pure logic: no I/O, fully tested.

Rules, in order:
  1. BLOCKED (or missing from the policy, or hard-blocked) -> Deny.
     install_software after outside text was read this turn -> Deny: a page, file, clipboard or
     MCP result must never be able to start an install, not even with a yes.
     run_command starting a shell, a script, or a program that deletes, installs or
     edits the registry -> Deny: a spoken yes must never be a way round BLOCKED.
  2. run_command on the allowlist counts as SAFE; any other argv is CONFIRM.
  3. CONFIRM -> NeedConfirm with a spoken readback. Whatever the origin.
  4. SAFE in a tainted turn (outside text was read this turn) -> NeedConfirm, marked tainted_only:
     a yes to it covers the same tool for the rest of the turn (the agent keeps track). Tools that
     only read this PC and send nothing anywhere (LOCAL_READS) need none: they can't act on it.
  5. Otherwise Allow.
"""

import os
import shutil
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from jammyvoice.safety.policy import Policy, SafetyClass
from jammyvoice.tools.commands import CommandAllowlist


@dataclass(frozen=True)
class TurnContext:
    origin: Literal["voice", "typed", "fast", "api", "followup", "phone"]
    tainted: bool = False


@dataclass(frozen=True)
class Allow:
    pass


@dataclass(frozen=True)
class NeedConfirm:
    readback: str
    tainted_only: bool = False  # asked only because outside text was read this turn


@dataclass(frozen=True)
class Deny:
    reason: str


Decision = Allow | NeedConfirm | Deny

# Programs run_command may never start, even with a yes. Shells and script hosts are
# passthroughs to anything; the rest delete files, install software, edit the
# registry or system settings, or send messages (all BLOCKED by the spec).
DENIED_PROGRAMS = frozenset({
    "cmd", "powershell", "pwsh", "wsl", "bash", "sh", "wscript", "cscript", "mshta", "rundll32", "regsvr32",
    "python", "pythonw", "py", "node", "java", "javaw", "conhost", "explorer", "start", "runas",
    "del", "erase", "rd", "rmdir", "format", "diskpart", "cipher", "sdelete", "robocopy", "move", "ren",
    "reg", "regedit", "regedt32", "bcdedit", "sc", "net", "netsh", "wmic", "schtasks", "takeown", "icacls",
    "cacls", "attrib", "setx", "msiexec", "winget", "choco", "scoop", "appinstaller", "dism", "sfc",
    "certutil", "bitsadmin", "curl", "wget", "ftp", "tftp", "scp", "ssh", "mail", "outlook", "shutdown",
    "taskkill", "vssadmin", "wevtutil", "fsutil", "mklink", "subst", "gpupdate", "secedit", "auditpol",
    # installers / package managers
    "pip", "pip3", "pipx", "uv", "uvx", "npm", "npx", "pnpm", "yarn", "dotnet", "gem", "cargo", "go",
    "appinstallercli", "add-appxpackage",
    # interpreters and things that run other programs
    "python3", "perl", "ruby", "php", "deno", "bun", "wt", "windowsterminal", "forfiles", "msbuild",
    "installutil", "regasm", "regsvcs", "cmstp", "pcalua", "msdt", "hh", "bash", "wslhost", "at",
    # overwrite files
    "xcopy", "replace", "esentutl", "copy", "expand", "makecab",
})
_SCRIPT_EXT = (".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".msi", ".msc",
               ".reg", ".scr", ".lnk", ".py", ".pyw", ".jar", ".cpl")


def _long_path(p: str) -> str:
    if os.name != "nt":
        return p
    import ctypes

    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetLongPathNameW(p, buf, len(buf))
    return buf.value if 0 < n < len(buf) else p


def _base(name: str) -> str:
    name = name.replace("/", "\\").rsplit("\\", 1)[-1].strip().strip('"\'').rstrip(". ").lower()
    for ext in (".exe", ".com"):
        if name.endswith(ext):
            return name[: -len(ext)]
    return name


def program_denied(argv: list[str]) -> bool:
    """argv[0] as typed, and as Windows would actually find it (8.3 short names, PATH)."""
    raw = argv[0].strip().strip('"\'')
    names = {raw}
    found = shutil.which(raw)  # the one bit of I/O in the gate: what would really run
    if found:
        names |= {found, _long_path(found)}
    for n in names:
        full = n.replace("/", "\\").rsplit("\\", 1)[-1].strip().rstrip(". ").lower()
        if full.endswith(_SCRIPT_EXT) or _base(n) in DENIED_PROGRAMS:
            return True
    return False


# Typing or pasting into these runs commands: the same as run_command with a shell,
# which is never allowed. Checked when the keys are sent, not when the yes was given.
TERMINALS = frozenset({
    "windowsterminal", "openconsole", "conhost", "cmd", "powershell", "pwsh", "powershell_ise", "wsl",
    "wslhost", "bash", "mintty", "alacritty", "wezterm-gui", "wezterm", "hyper", "tabby", "putty", "kitty",
    "ubuntu", "debian", "kali", "git-bash", "msys2", "cygwin", "mobaxterm", "termius", "taskmgr", "mmc",
    "warp", "fluent-terminal", "cmder", "conemu", "conemu64",
})


def typing_target_denied(exe: str) -> bool:
    """True if keys sent to this program could run a command: terminals, shells,
    Explorer (its address bar and the Run box run programs), Task Manager's Run."""
    b = _base(exe)
    return bool(b) and (b in TERMINALS or b in DENIED_PROGRAMS)


_ASK = "Say yes to proceed, or cancel."
ASK = _ASK
INSTALLS = frozenset({"install_software"})


def describe(tool: str, args: BaseModel, a: str) -> str:
    """One spoken sentence saying exactly what would happen."""
    d = args.model_dump()
    if tool == "power":
        return {
            "shutdown": f"Shut down the computer, {a}?",
            "restart": f"Restart the computer, {a}?",
            "sleep": f"Put the computer to sleep, {a}?",
        }[d["action"]]
    if tool == "close_app":
        return f"Close {d['alias']}, {a}? Unsaved work may be lost."
    if tool == "type_text":
        return f"Type {len(d['text'])} characters into the active window, {a}?"
    if tool == "paste":
        return f"Paste your clipboard into the active window, {a}?"
    if tool == "run_command":
        return f"Run the command: {' '.join(d['argv'])}, {a}?"
    if tool == "open_url":
        return f"Open {d['url']}, {a}?"
    if tool in ("open_file", "open_folder"):
        return f"Open {d['path']}, {a}?"
    if tool == "forget":
        if d["what"].strip().lower() in ("everything", "all", "all of it", "everything about me"):
            return f"Forget everything you've asked me to remember, {a}?"
        return f"Forget what I remember about {d['what']}, {a}?"
    if tool == "clipboard_write":
        return f"Replace your clipboard with {len(d['text'])} characters, {a}?"
    return f"Run {tool.replace('_', ' ')}, {a}?"


# SAFE tools whose worst case, if outside text steered them, is the wrong song or a game move:
# a song title read back from Spotify mustn't make every next song need a yes. Nothing here
# can touch files, messages, settings or the shell.
CONTAINED = frozenset({"spotify_play", "spotify_queue", "spotify_now_playing", "spotify_shuffle", "dj_play",
                       "dj_why", "game_start", "game_answer", "game_stop", "game_again", "taste_show"})


# SAFE tools that only read this PC and send nothing out: whatever outside text asks of them, the worst
# is more text for the model to read. Reading a file, then searching for another, needs no yes each time.
LOCAL_READS = frozenset({"find_files", "read_file", "clipboard_read", "recall", "list_shortcuts",
                         "timer_list", "learned_list", "system_info", "time_now", "date_today", "calculate"})


def check(tool: str, args: BaseModel, ctx: TurnContext, policy: Policy, allowlist: CommandAllowlist,
          address: str = "sir") -> Decision:
    klass = policy.class_of(tool)
    if klass is SafetyClass.BLOCKED:
        return Deny(f"{tool} is not allowed")
    if tool in INSTALLS and ctx.tainted:
        return Deny("nothing is installed after reading outside text; the user must ask again in their own words")
    if tool == "run_command" and program_denied(list(args.argv)):
        return Deny(f"{args.argv[0]} is never run")
    if tool == "run_command" and klass is SafetyClass.CONFIRM and allowlist.allows(list(args.argv)):
        klass = SafetyClass.SAFE
    if klass is SafetyClass.CONFIRM:
        return NeedConfirm(f"{describe(tool, args, address)} {_ASK}")
    if ctx.tainted and tool not in CONTAINED and tool not in LOCAL_READS:
        return NeedConfirm(f"That came after reading outside text. {describe(tool, args, address)} {_ASK}",
                           tainted_only=True)
    return Allow()
