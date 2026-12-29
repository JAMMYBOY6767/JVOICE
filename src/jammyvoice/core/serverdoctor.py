"""Finding out what's wrong on the home server, and restarting Jarvis there after a yes.

This PC has a key of its own (data/ssh/) that the server lets do a few things only: run a fixed check, restart
Jarvis, or keep and hand back his encrypted backups (core/backup.py; deploy/allow-laptop.sh). What comes back is facts. The sentences are all written here, so nothing from the
server's log is ever spoken, sent to the phone or shown to the model; the last lines are only put on this screen."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from jammyvoice.core import serverwatch as sw

log = logging.getLogger(__name__)
LOGIN = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
SETUP = "cd ~/jvoice && git fetch -q && git show origin/main:deploy/allow-laptop.sh | bash -s -- {key}"
DISK_FULL, DISK_HIGH, HOT, MEM_LOW = 97, 90, 85, 5
_HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class DoctorError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Finding:
    text: str
    restart: bool = False  # restarting Jarvis there could fix it
    log: tuple[str, ...] = field(default=(), repr=False)


# ---------- this PC's key (blocking)
def key_path(root: Path) -> Path:
    return Path(root) / "data" / "ssh" / "jarvis-pc"


def _tool(name: str) -> str:
    return shutil.which(name) or rf"C:\Windows\System32\OpenSSH\{name}.exe"


def setup_command(root: Path) -> str:
    """What to paste on the server, or "" before there's a key. Only the public half is in it."""
    try:
        kind, body = key_path(root).with_suffix(".pub").read_text(encoding="utf-8").split()[:2]
    except (OSError, ValueError):
        return ""
    return SETUP.format(key=f"{kind} {body}")


def _lock(p: Path) -> None:
    """Only you may open the private key. ssh ignores one that other accounts can read, and a new file here can
    inherit such permissions from the folder."""
    if os.name != "nt":
        p.chmod(0o600)
        return
    me = f"{os.environ.get('USERDOMAIN', '.')}\\{os.environ.get('USERNAME', '')}"
    try:
        subprocess.run([r"C:\Windows\System32\icacls.exe", str(p), "/inheritance:r", "/grant:r", f"{me}:F"], check=True,
                       capture_output=True, timeout=15, creationflags=_HIDE)
    except (OSError, subprocess.SubprocessError):
        raise DoctorError("I couldn't make my key private on this PC") from None


def make_key(root: Path) -> None:
    p = key_path(root)
    if p.exists():
        _lock(p)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run([_tool("ssh-keygen"), "-q", "-t", "ed25519", "-N", "", "-C", "jarvis-pc", "-f", str(p)],
                       check=True, capture_output=True, timeout=30, stdin=subprocess.DEVNULL, creationflags=_HIDE)
    except (OSError, subprocess.SubprocessError):
        raise DoctorError("I couldn't make a key on this PC") from None
    _lock(p)


def run(root: Path, host: str, login: str, what: str, data: bytes | None = None, timeout: float = 75) -> bytes:
    """One of the four things the key may do there. data: what a backup sends."""
    if not LOGIN.fullmatch(login) or not sw.NAME.fullmatch(host) or what not in ("check", "restart", "backup", "latest"):
        raise DoctorError("that login name doesn't look right")
    p = key_path(root)
    if not p.exists():
        raise DoctorError("I haven't got a key yet. Press Make the key in Settings")
    _lock(p)
    argv = [_tool("ssh"), "-F", "none", "-i", str(p), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=10", "-o", "StrictHostKeyChecking=accept-new",
            "-o", f'UserKnownHostsFile="{p.parent / "known_hosts"}"', "-T", f"{login}@{host}", what]
    try:
        r = subprocess.run(argv, capture_output=True, timeout=timeout, creationflags=_HIDE,
                           **({"input": data} if data is not None else {"stdin": subprocess.DEVNULL}))
    except (OSError, subprocess.SubprocessError):
        raise DoctorError("it didn't answer in time") from None
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode == 255:
        if "bad permissions" in err or "UNPROTECTED" in err:
            raise DoctorError("Windows wouldn't let me use my own key")
        if "Permission denied" in err:
            raise DoctorError("it won't let me log in. Run the setup command on it again, and check the login name")
        if "HOST IDENTIFICATION HAS CHANGED" in err:
            raise DoctorError("it isn't the same machine as before, so I didn't log in")
        raise DoctorError("I couldn't log in to it")
    if r.stdout.strip() == b"refused":
        raise DoctorError("the server needs the newest setup command. Copy it from Settings, under Server alerts, and run it there again")
    return r.stdout


def ask(root: Path, host: str, login: str, what: str, data: bytes | None = None, timeout: float = 75) -> dict:
    """What it answers, as {"log": [...], name: value}."""
    facts: dict = {"log": []}
    for line in run(root, host, login, what, data, timeout).decode("utf-8", "replace").splitlines():
        k, eq, v = line.partition("=")
        if eq and k == "log":
            facts["log"].append("".join(c for c in v if c.isprintable())[:300])
        elif eq and re.fullmatch(r"\w{1,30}", k):
            facts[k] = v.strip()[:64]
    if len(facts) == 1:
        raise DoctorError("it let me in, but the check didn't run. Run the setup command on it again")
    return facts


# ---------- what it means
def _num(facts: dict, key: str) -> int | None:
    v = str(facts.get(key, ""))
    return int(v) if re.fullmatch(r"-?\d{1,12}", v) else None


def warnings(facts: dict) -> list[tuple[str, str]]:
    """(which, said) for what will be trouble soon."""
    out = []
    disk, mem, temp = _num(facts, "disk_pct"), _num(facts, "mem_free_pct"), _num(facts, "temp_c")
    if disk is not None and disk >= DISK_HIGH:
        out.append(("disk", f"Its disk is {disk} percent full."))
    if mem is not None and mem < MEM_LOW:
        out.append(("memory", f"It has almost no memory left ({mem} percent)."))
    if temp is not None and temp >= HOT:
        out.append(("heat", f"It's very hot, {temp} degrees Celsius."))
    return out


_CAUSES = [  # the last lines of his log -> a cause, and whether a restart could help
    (r"No space left on device", "the disk is full", False),
    (r"ModuleNotFoundError|ImportError|No module named", "a part he needs is missing, probably after an update. "
     "Run the update command from the manual", False),
    (r"ValidationError|yaml\.\w+|ParserError|ScannerError|ConfigError", "there's a mistake in his settings file, config.yaml", False),
    (r"[Aa]ddress already in use", "another copy of him is already using his place", True),
    (r"MemoryError|Cannot allocate memory", "it ran out of memory", True),
    (r"PermissionError|Permission denied", "he isn't allowed to open one of his own files", False),
]


def diagnose(name: str, facts: dict, seen: str) -> Finding:
    """facts: from ask(). seen: what knocking on the door says (serverwatch)."""
    lines = tuple(facts.get("log", ()))
    active, sub = facts.get("ActiveState", ""), facts.get("SubState", "")
    extra = "".join(" " + t for _, t in warnings(facts))
    up = _num(facts, "uptime_s")
    if up is not None and up < 1800:
        extra += f" {name} itself restarted {sw._span(up)} ago."
    if facts.get("LoadState") == "not-found":
        return Finding(f"Jarvis isn't set up as a service on {name}.{extra}", log=lines)
    disk = _num(facts, "disk_pct")
    looping = (_num(facts, "NRestarts") or 0) >= 3 and active != "active"
    if active != "active" or looping:
        why, can = "", True
        if disk is not None and disk >= DISK_FULL:
            why, can = "the disk is full", False
        elif facts.get("Result") == "oom-kill":
            why = "it ran out of memory"
        else:
            tail = "\n".join(lines)
            for pattern, said, fixable in _CAUSES:
                if re.search(pattern, tail):
                    why, can = said, fixable
                    break
        if active == "inactive" and facts.get("Result") == "success" and not why:
            return Finding(f"Jarvis was switched off on {name}. He didn't crash.{extra}", True, lines)
        did = "keeps crashing" if looping else "has crashed"
        because = f", because {why}." if why else ". I don't know why yet; the last lines of his log are on your PC."
        return Finding(f"Jarvis {did} on {name}{because}{extra}", can, lines)
    if facts.get("listening") != "yes":
        return Finding(f"Jarvis is running on {name} but he's stuck, or still starting.{extra}", True, lines)
    if seen == sw.STOPPED:
        return Finding(f"Jarvis is fine on {name}, but Tailscale isn't passing calls to him. On the server, run: "
                       f"tailscale serve --bg http://127.0.0.1:8767.{extra}", log=lines)
    if extra:
        return Finding(f"Jarvis is working on {name}, but there's something to look at.{extra}", log=lines)
    return Finding(f"I can't find anything wrong. {name} is up and Jarvis is working there.", log=lines)


def unreachable(name: str, status: dict | None) -> Finding:
    """Nothing answers, so nobody can log in: what Tailscale last knew is all there is."""
    peer = next((p for p in ((status or {}).get("Peer") or {}).values()
                 if name.lower() in (str(p.get("HostName") or "").lower(), str(p.get("DNSName") or "").lower().split(".")[0])), {})
    if peer.get("Online"):
        return Finding(f"{name} is still connected to Tailscale but doesn't answer me. It may be frozen or very busy. "
                       "If it stays like this, restart it by hand.")
    return Finding(f"{name} has dropped off your network, so I can't log in to it. It's switched off, frozen, or has lost "
                   "its connection. Check its power and network cable, then turn it on.")


class Doctor:
    """The whole job: look, log in, say what's wrong. Blocking: run in a thread."""

    def __init__(self, root: Path, host: str, login: str | None, ask: Callable[..., dict] = ask,
                 status: Callable[[], dict | None] = sw._tailscale, knock: Callable[[str], str] = sw.knock):
        self.root, self.host, self.login = root, host, login
        self.name = host.split(".")[0]
        self._ask, self._status, self._knock = ask, status, knock

    def _where(self) -> str:
        full, why = sw.full_name(self.host, self._status())
        if full is None:
            raise DoctorError(sw.SAID[why].format(n=self.name))
        return full

    def facts(self) -> dict:
        if not self.login:
            raise DoctorError("I can't log in to it yet. Set that up in Settings, under Server alerts")
        return self._ask(self.root, self._where(), self.login, "check")

    def _login(self) -> str:
        if not self.login:
            raise DoctorError("I can't log in to it yet. Set that up in Settings, under Server alerts")
        return self.login

    def send_backup(self, data: bytes) -> dict:
        return self._ask(self.root, self._where(), self._login(), "backup", data)

    def latest_backup(self) -> bytes:
        data = run(self.root, self._where(), self._login(), "latest")
        if not data:
            raise DoctorError("there's no backup on it yet")
        return data

    def investigate(self) -> Finding:
        try:
            full = self._where()
            seen = self._knock(full)
            try:
                return diagnose(self.name, self.facts(), seen)
            except DoctorError as e:
                if seen == sw.DOWN:
                    return unreachable(self.name, self._status())
                return Finding(f"{sw.SAID[seen].format(n=self.name)} I couldn't look closer: {e.message}.")
        except DoctorError as e:
            return Finding(e.message)

    def restart(self) -> tuple[bool, str]:
        try:
            if not self.login:
                raise DoctorError("I can't log in to it yet. Set that up in Settings, under Server alerts")
            ok = self._ask(self.root, self._where(), self.login, "restart").get("restarted") == "yes"
        except DoctorError as e:
            return False, f"I couldn't restart him: {e.message}."
        return ok, (f"Done. Jarvis is running again on {self.name}." if ok else
                    f"I restarted him on {self.name}, but he didn't come back up.")
