"""Watching the home server from this PC, and telling your phone when it goes down (or comes back).

Every minute this PC knocks on the server's Tailscale address, the same door your phone uses. Three misses in
a row make an alert, so a blip doesn't. Before calling the server down it checks that this PC itself is online:
otherwise it's us, not them.

The phone alert goes through ntfy.sh (docs.ntfy.sh). Their servers can read it, so it is one short line about the
server and nothing else. There's no sign-up: the topic is the password, so it's long, random, kept in .env and
sent in the body, never in an address or the log."""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import re
import secrets
import shutil
import ssl
import subprocess
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)
NTFY = "ntfy.sh"
TOPIC_ENV = "NTFY_TOPIC"
NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})(?:\.[A-Za-z0-9-]{1,63}){0,8}")
LOW, HIGH = 2, 4  # ntfy priorities: low makes no sound (for the night)
RETRY_MAX_S = 24 * 3600

UP, STOPPED, DOWN, OFFLINE, NO_TAILSCALE, UNKNOWN = "up", "stopped", "down", "offline", "no tailscale", "unknown"
SAID = {  # what each one means, after the server's name
    UP: "{n} is up, and Jarvis is answering there.",
    STOPPED: "{n} is on, but Jarvis isn't answering there.",
    DOWN: "{n} is down. I can't reach it at all.",
    OFFLINE: "I can't check {n}: this PC is offline.",
    NO_TAILSCALE: "I can't check {n}: Tailscale isn't connected on this PC.",
    UNKNOWN: "I can't find {n} in your Tailscale network. Check its name in Settings.",
}


def new_topic() -> str:
    """Easy to type on a phone, with no lookalike letters; about 80 bits."""
    return "jarvis-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(16))


# ---------- looking (blocking: run in a thread)
def _tailscale() -> dict | None:
    exe = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    try:
        r = subprocess.run([exe, "status", "--json"], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        d = json.loads(r.stdout.decode("utf-8", "replace"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def full_name(host: str, status: dict | None) -> tuple[str | None, str]:
    """(its full Tailscale name, "") or (None, why not)."""
    if not status or status.get("BackendState") != "Running":
        return None, NO_TAILSCALE
    want = host.lower().rstrip(".")
    for p in (status.get("Peer") or {}).values():
        dns = str(p.get("DNSName") or "").lower().rstrip(".")
        if dns and want in (dns, dns.split(".")[0], str(p.get("HostName") or "").lower()):
            return dns, ""
    return None, UNKNOWN


def knock(host: str, timeout: float = 8.0) -> str:
    """UP: something answered for Jarvis. STOPPED: the machine is there, he isn't. DOWN: nothing at all."""
    c = http.client.HTTPSConnection(host, 443, timeout=timeout)
    try:
        c.request("GET", "/")
        # Tailscale answers 502 by itself when nothing is listening behind it
        return STOPPED if c.getresponse().status in (502, 503, 504) else UP
    except (ConnectionRefusedError, ssl.SSLError, http.client.HTTPException):
        return STOPPED  # a refusal is an answer: the machine is on
    except OSError:
        return DOWN
    finally:
        c.close()


def look(host: str, status: Callable[[], dict | None] = _tailscale, at: Callable[[str], str] = knock) -> str:
    name, why = full_name(host, status())
    return at(name) if name else why


# ---------- telling the phone
def push(topic: str, title: str, text: str, priority: int = HIGH) -> bool:
    body = json.dumps({"topic": topic, "title": title, "message": text, "priority": priority}).encode()
    c = http.client.HTTPSConnection(NTFY, 443, timeout=15)
    try:
        c.request("POST", "/", body, {"Content-Type": "application/json"})
        ok = c.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        ok = False
    finally:
        c.close()
    if not ok:
        log.warning("the phone alert didn't go")
    return ok


def _span(s: float) -> str:
    m = max(1, round(s / 60))
    if m < 60:
        return f"{m} minute{'s' if m != 1 else ''}"
    h = round(m / 60)
    return f"{h} hour{'s' if h != 1 else ''}"


@dataclass
class ServerWatch:
    host: str
    topic: Callable[[], str | None]
    tell: Callable[[str], None]  # said on this PC too, at a good moment
    quiet: Callable[[], bool] = lambda: False  # at night the phone gets it without a sound
    every_s: float = 60.0
    fails: int = 3
    looking: Callable[[str], str] = look
    online: Callable[[], Awaitable[bool]] | None = None
    send: Callable[[str, str, str, int], bool] = push
    now: Callable[[], float] = time.time

    def __post_init__(self) -> None:
        if self.online is None:
            from jammyvoice.core.doctor import online

            self.online = online
        self.name = self.host.split(".")[0]
        self.state = UP  # what you were last told; nothing said = fine
        self._seen, self._count, self._first, self._last = UP, 0, 0.0, 0.0
        self._since = 0.0
        self._unsent: tuple[str, int, float] | None = None

    async def check(self) -> str:
        s = await asyncio.get_running_loop().run_in_executor(None, self.looking, self.host)
        return OFFLINE if s == DOWN and not await self.online() else s

    async def tick(self) -> None:
        s, now = await self.check(), self.now()
        if now - self._last > 3 * self.every_s:  # this PC slept: what it saw before doesn't count
            self._count = 0
        self._last = now
        if s != self._seen or not self._count:
            self._seen, self._count, self._first = s, 0, now
        self._count += 1
        # being offline ourselves says nothing about the server, and couldn't be sent anyway
        if s != OFFLINE and s != self.state and self._count >= (1 if s == UP else self.fails):
            self._changed(s, now)
        await self._flush(now)

    def _changed(self, s: str, now: float) -> None:
        was, self.state = self.state, s
        if s == UP:
            text = (f"{self.name} is back. It was out for about {_span(now - self._since)}." if was in (DOWN, STOPPED)
                    else f"I can check {self.name} again, and it's up.")
        else:
            text = SAID[s].format(n=self.name)
            if s in (DOWN, STOPPED) and was not in (DOWN, STOPPED):
                self._since = self._first
        log.info("server watch", extra={"was": was, "is_now": s})
        self._unsent = (text, LOW if s == UP or self.quiet() else HIGH, now)
        self.tell(text)

    async def _flush(self, now: float) -> None:
        """Kept until it goes: only the newest news, and not a day late."""
        if self._unsent is None:
            return
        text, priority, at = self._unsent
        topic = self.topic()
        if not topic or now - at > RETRY_MAX_S or await asyncio.get_running_loop().run_in_executor(
                None, self.send, topic, "Jarvis", text, priority):
            self._unsent = None

    async def run(self, sleep=asyncio.sleep) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 -- one bad look mustn't end the watch
                log.exception("server watch failed; carrying on")
            await sleep(self.every_s)
