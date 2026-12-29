"""Watching the home server from this PC, and telling your phone when it goes down (or comes back).

Every minute this PC knocks on the server's Tailscale address, the same door your phone uses. Three misses in
a row make an alert, so a blip doesn't. Before calling the server down it checks that this PC itself is online:
otherwise it's us, not them.

The phone alert goes through ntfy.sh (docs.ntfy.sh). Their servers can read it, so it is one short line about the
server and nothing else. There's no sign-up: the topic is the password, so it's long, random, kept in .env and
sent in the body, never in an address or the log.

An alert can carry one button ("Find the issue", "Restart Jarvis"). Pressing it posts to a second topic made for
that one button; this PC looks there, acts once, and forgets it. On an iPhone the button is only inside the ntfy app,
not on the notification (github.com/binwiederhier/ntfy/issues/1546), so the alert says to tap it."""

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
def push(topic: str, title: str, text: str, priority: int = HIGH, button: tuple[str, str] | None = None) -> bool:
    """button: (what it says, the one-time topic it posts to)."""
    msg: dict = {"topic": topic, "title": title, "message": text, "priority": priority}
    if button:
        msg["actions"] = [{"action": "http", "label": button[0], "url": f"https://{NTFY}/", "method": "POST",
                           "body": json.dumps({"topic": button[1], "message": "yes"}), "clear": True}]
    body = json.dumps(msg).encode()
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


def pressed(reply: str) -> bool:
    """Has that button been pressed?"""
    c = http.client.HTTPSConnection(NTFY, 443, timeout=15)
    try:
        c.request("GET", f"/{reply}/json?poll=1&since=all")
        r = c.getresponse()
        return r.status == 200 and any(json.loads(ln).get("message") == "yes" for ln in r.read(65536).splitlines() if ln.strip())
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        c.close()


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
    send: Callable[..., bool] = push
    pressed: Callable[[str], bool] = pressed
    doctor: object | None = None  # serverdoctor.Doctor: then alerts offer to find the issue
    show: Callable[[str], None] = lambda text: None  # the server's last log lines, on this PC's screen only
    now: Callable[[], float] = time.time

    def __post_init__(self) -> None:
        if self.online is None:
            from jammyvoice.core.doctor import online

            self.online = online
        self.name = self.host.split(".")[0]
        self.state = UP  # what you were last told; nothing said = fine
        self._seen, self._count, self._first, self._last = UP, 0, 0.0, 0.0
        self._since = 0.0
        self._unsent: tuple[str, int, float, tuple[str, str] | None] | None = None
        self._button: asyncio.Task | None = None
        self._warned: dict[str, float] = {}
        self._checked = 0.0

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
        if s == UP:
            await self._health(now)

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
        offer = self.doctor is not None and s in (DOWN, STOPPED)
        self.alert(text + (" Want me to find the issue? Tap this for the button." if offer else ""), LOW if s == UP or self.quiet() else HIGH,
                   ("Find the issue", self._find) if offer else None)
        self.tell(text + (' Say "find the issue" and I\'ll look into it.' if offer else ""))

    def alert(self, text: str, priority: int = HIGH, button: tuple[str, Callable[[], Awaitable[None]]] | None = None) -> None:
        """To the phone. A new alert's button replaces the last one's: only the newest works."""
        if self._button is not None and self._button is not asyncio.current_task():
            self._button.cancel()
        self._button, b = None, None
        if button is not None:
            b = (button[0], new_topic())
            self._button = asyncio.ensure_future(self._wait(b[1], button[1]))
        self._unsent = (text, priority, self.now(), b)

    async def _wait(self, reply: str, then: Callable[[], Awaitable[None]], sleep=asyncio.sleep) -> None:
        """Look for the press: often at first, then once a minute, for six hours."""
        start = self.now()
        while (age := self.now() - start) < 6 * 3600:
            await sleep(8 if age < 900 else 60)
            if await asyncio.get_running_loop().run_in_executor(None, self.pressed, reply):
                log.info("phone button pressed")
                await then()
                return

    async def _find(self) -> None:
        f = await asyncio.get_running_loop().run_in_executor(None, self.doctor.investigate)
        if f.log:
            self.show("\n".join(f.log))
        self.alert(f.text + (" Want me to restart him? Tap this for the button." if f.restart else ""), HIGH,
                   ("Restart Jarvis", self._restart) if f.restart else None)
        await self._flush(self.now())

    async def _restart(self) -> None:
        _, text = await asyncio.get_running_loop().run_in_executor(None, self.doctor.restart)
        self.alert(text)
        await self._flush(self.now())

    async def _health(self, now: float) -> None:
        """Every ten minutes while it's up: warn before the disk, the memory or the heat takes it down. Once a day each."""
        if self.doctor is None or not self.doctor.login or self.state != UP or now - self._checked < 600:
            return
        from jammyvoice.core.serverdoctor import DoctorError, warnings

        self._checked = now
        try:
            facts = await asyncio.get_running_loop().run_in_executor(None, self.doctor.facts)
        except DoctorError:
            return
        for which, text in warnings(facts):
            if now - self._warned.get(which, -1e18) >= 24 * 3600:
                self._warned[which] = now
                said = f"Something to look at on {self.name}. {text}"
                if self._unsent is None:
                    self.alert(said, LOW if self.quiet() else 3)
                    await self._flush(now)
                self.tell(said)

    def stop(self) -> None:
        if self._button is not None:
            self._button.cancel()

    async def _flush(self, now: float) -> None:
        """Kept until it goes: only the newest news, and not a day late."""
        if self._unsent is None:
            return
        unsent = self._unsent
        text, priority, at, button = unsent
        topic = self.topic()
        if not topic or now - at > RETRY_MAX_S or await asyncio.get_running_loop().run_in_executor(
                None, self.send, topic, "Jarvis", text, priority, button):
            if self._unsent is unsent:  # nothing newer came while it was going
                self._unsent = None

    async def run(self, sleep=asyncio.sleep) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 -- one bad look mustn't end the watch
                log.exception("server watch failed; carrying on")
            await sleep(self.every_s)
