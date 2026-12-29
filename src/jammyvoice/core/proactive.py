"""Speaking first: JARVIS notices things on this PC and tells you, at a good moment.

Watchers look at what this PC can already see (battery, disk, memory, processor, your Downloads folder, how
long you've been at it, today's weather) and produce notices. Delivery rules:

- only at a quiet moment (`speak` declines during a conversation, a confirm or a game; the notice waits);
- never during quiet hours, except what can't wait (the battery about to run out);
- while you're away from the keyboard, notices wait, and you get them together when you're back
  ("Welcome back, sir. Your download finished.");
- several at once become one short telling, and never more often than `min_gap_s`, unless urgent;
- each kind of notice has its own cool-down, so nothing nags; "no updates for an hour" pauses everything.

Nothing here leaves the PC except the weather lookup the weather tool already makes. File names are spoken
and shown, never logged.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)
EXPIRE_S = 3 * 3600  # a notice still unsaid after this is stale: dropped
PARTIAL = (".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload")


@dataclass
class Notice:
    key: str  # its kind (and subject): two with the same key are the same news
    text: str  # said after the address, e.g. "your download's finished: setup.exe."
    urgent: bool = False  # said even in quiet hours or while away (only the battery about to die)
    at: float = 0.0


@dataclass
class Probes:
    """What the watchers can see. Each is a plain function so tests can hand in fakes."""
    battery: Callable[[], tuple[float, bool] | None]  # (percent, plugged in) or None on a desktop
    disk_free_pct: Callable[[], float]
    mem_pct: Callable[[], float]
    cpu_pct: Callable[[], float]
    top_process: Callable[[str], str | None]  # "memory" or "cpu" -> the app using the most, by name
    idle_s: Callable[[], float]  # seconds since the last key press or mouse move
    downloads: Callable[[], dict[str, tuple[float, int]]]  # finished-looking files: name -> (mtime, size)
    weather_today: Callable[[], Awaitable[dict | None]]  # the weather tool's data for today, or None


# ---------- watchers: each looks, remembers what it already said, and returns new notices
class Battery:
    def __init__(self, low: int, critical: int):
        self.low, self.critical = low, critical
        self.said: set[str] = set()

    def check(self, p: Probes, now: float) -> list[Notice]:
        b = p.battery()
        if b is None:
            return []
        pct, plugged = b
        if plugged:
            self.said.clear()  # charging: warn again next time it runs down
            return []
        if pct <= self.critical and "critical" not in self.said:
            self.said |= {"critical", "low"}
            return [Notice("battery", f"the battery's at {round(pct)} percent. Plug in soon or I'll go dark.", True)]
        if pct <= self.low and "low" not in self.said:
            self.said.add("low")
            return [Notice("battery", f"the battery's down to {round(pct)} percent. Might be time for the charger.")]
        return []


class Disk:
    def __init__(self, low_pct: float, cooldown_s: float = 24 * 3600):
        self.low_pct, self.cooldown_s, self.last = low_pct, cooldown_s, -1e18

    def check(self, p: Probes, now: float) -> list[Notice]:
        free = p.disk_free_pct()
        if free < self.low_pct and now - self.last >= self.cooldown_s:
            self.last = now
            return [Notice("disk", f"your main drive is down to {round(free)} percent free space.")]
        return []


class Busy:
    """Memory or processor pinned near the top for a while: name the app responsible."""

    def __init__(self, kind: str, read: Callable[[Probes], float], limit: float, for_s: float = 120,
                 cooldown_s: float = 3600):
        self.kind, self.read, self.limit, self.for_s, self.cooldown_s = kind, read, limit, for_s, cooldown_s
        self.since: float | None = None
        self.last = -1e18

    def check(self, p: Probes, now: float) -> list[Notice]:
        v = self.read(p)
        if v < self.limit:
            self.since = None
            return []
        self.since = self.since if self.since is not None else now
        if now - self.since < self.for_s or now - self.last < self.cooldown_s:
            return []
        self.last = now
        who = p.top_process(self.kind)
        what = "memory" if self.kind == "memory" else "the processor"
        return [Notice(f"busy-{self.kind}", f"{what} has been at {round(v)} percent for a while"
                       + (f"; {who} is using the most." if who else "."))]


class Downloads:
    """A new file in Downloads that has stopped growing: it's finished."""

    def __init__(self, settle_s: float = 4.0):
        self.settle_s = settle_s
        self.known: dict[str, tuple[float, int]] | None = None  # the first look sets what's old
        self.pending: dict[str, tuple[float, int, float]] = {}  # name -> (mtime, size, seen unchanged since)

    def check(self, p: Probes, now: float) -> list[Notice]:
        files = p.downloads()
        if self.known is None:
            self.known = files
            return []
        out = []
        for name, (mtime, size) in files.items():
            if name in self.known:
                self.known[name] = (mtime, size)  # an old file being edited is not a download
                continue
            seen = self.pending.get(name)
            if seen is None or (seen[0], seen[1]) != (mtime, size):
                self.pending[name] = (mtime, size, now)  # new or still changing: wait for it to settle
            elif now - seen[2] >= self.settle_s and size > 0:
                del self.pending[name]
                self.known[name] = (mtime, size)
                out.append(Notice(f"download:{name}", f"your download's finished: {name}."))
        for gone in set(self.pending) - set(files):
            del self.pending[gone]
        return out


class Break:
    """At the keyboard for hours without a pause: suggest one. A 10-minute pause resets it."""

    def __init__(self, after_s: float, reset_s: float = 600):
        self.after_s, self.reset_s = after_s, reset_s
        self.start: float | None = None

    def check(self, p: Probes, now: float) -> list[Notice]:
        if self.after_s <= 0:
            return []
        if p.idle_s() >= self.reset_s:
            self.start = None
            return []
        self.start = self.start if self.start is not None else now
        if now - self.start >= self.after_s:
            hours = (now - self.start) / 3600
            self.start = now  # next nudge after another stretch
            span = "two hours" if round(hours) == 2 else f"{round(hours, 1):g} hours" if hours >= 1.5 else "a while"
            return [Notice("break", f"you've been at it for {span}. Perhaps a short break?")]
        return []


class Rain:
    """Once a day, in the morning, if rain is likely."""

    def __init__(self, likely: int = 60, from_hour: int = 7, until_hour: int = 12):
        self.likely, self.from_hour, self.until_hour = likely, from_hour, until_hour
        self.done_day: str | None = None

    async def check_async(self, p: Probes, now: float, local: datetime) -> list[Notice]:
        day = local.date().isoformat()
        if self.done_day == day or not (self.from_hour <= local.hour < self.until_hour):
            return []
        self.done_day = day  # one look a day, whatever it finds
        try:
            w = await p.weather_today()
        except Exception:
            log.debug("rain check failed", exc_info=True)
            return []
        chance = (w or {}).get("rain_chance")
        if not isinstance(chance, (int, float)) or chance < self.likely:
            return []
        place = (w or {}).get("place") or "here"
        return [Notice("rain", f"looks like rain in {place} today, {round(chance)} percent chance. "
                               "Take a coat if you're heading out.")]


# ---------- the engine
@dataclass
class Told:
    text: str
    at: float


@dataclass
class Proactive:
    cfg: object  # ProactiveConfig
    address: str
    probes: Probes
    speak: Callable[[list[str]], Awaitable[bool]]  # False: not a good moment, try again later
    emit: Callable[..., None] = lambda *a, **k: None
    now: Callable[[], float] = time.time
    local: Callable[[], datetime] = datetime.now
    pending: list[Notice] = field(default_factory=list)
    told: list[Told] = field(default_factory=list)
    paused_until: float = 0.0
    muted: Callable[[], bool] = lambda: False  # "mute yourself"
    _last_told: float = -1e18
    _was_away: bool = False

    def __post_init__(self) -> None:
        c = self.cfg
        self.watchers = [w for on, w in (
            (c.battery_low > 0, Battery(c.battery_low, c.battery_critical)),
            (c.disk_low_pct > 0, Disk(c.disk_low_pct)),
            (c.busy_pct > 0, Busy("memory", lambda p: p.mem_pct(), c.busy_pct)),
            (c.busy_pct > 0, Busy("cpu", lambda p: p.cpu_pct(), c.busy_pct)),
            (c.downloads, Downloads()),
            (c.break_after_min > 0, Break(c.break_after_min * 60)),
        ) if on]
        self.rain = Rain(c.rain_likely) if c.rain_likely > 0 else None

    def quiet_hours(self) -> bool:
        h = self.local().hour
        a, b = self.cfg.quiet_from, self.cfg.quiet_until
        return a != b and (a <= h or h < b if a > b else a <= h < b)

    def pause(self, minutes: int) -> None:
        self.paused_until = self.now() + minutes * 60 if minutes > 0 else 0.0

    def _look(self, now: float) -> list[Notice]:
        found = []
        for w in self.watchers:
            try:
                found += w.check(self.probes, now)
            except Exception:
                log.debug("watcher failed", extra={"watcher": type(w).__name__}, exc_info=True)
        return found

    async def tick(self) -> None:
        now = self.now()
        # the looking (process lists, the disk) runs off the event loop: it must never hold up the voice
        for n in await asyncio.get_running_loop().run_in_executor(None, self._look, now):
            self._add(n, now)
        if self.rain is not None and not self.quiet_hours():
            for n in await self.rain.check_async(self.probes, now, self.local()):
                self._add(n, now)
        await self.deliver()

    def _add(self, n: Notice, now: float) -> None:
        n.at = now
        self.pending = [p for p in self.pending if p.key != n.key] + [n]  # the newest news of a kind wins
        log.info("notice", extra={"kind": n.key.split(":")[0], "urgent": n.urgent})
        self.emit("notice", text=n.text, urgent=n.urgent)

    async def deliver(self) -> None:
        now = self.now()
        self.pending = [n for n in self.pending if now - n.at < EXPIRE_S]
        if not self.pending:
            return
        away = self.probes.idle_s() >= self.cfg.away_after_s
        if away:
            self._was_away = True
        hushed = self.quiet_hours() or now < self.paused_until or self.muted()
        if hushed:
            self.pending = [n for n in self.pending if n.urgent]  # stale by morning: dropped, still on screen
        urgent = [n for n in self.pending if n.urgent]
        if (away or now - self._last_told < self.cfg.min_gap_s) and not urgent:
            return
        batch = self.pending if not (away or hushed) else urgent
        if not batch:
            return
        a = self.address
        lines = []
        if self._was_away and not away:
            lines.append(f"Welcome back, {a}.")
        first = batch[0].text
        lines.append(f"{a.capitalize()}, {first}" if not lines else first[0].upper() + first[1:])
        for n in batch[1:3]:
            lines.append(n.text[0].upper() + n.text[1:])
        if len(batch) > 3:
            lines.append(f"And {len(batch) - 3} more on screen.")
        if not await self.speak(lines):
            return  # not a good moment: everything stays pending
        self._last_told = now
        if not away:
            self._was_away = False
        said = {id(n) for n in batch}
        self.told = (self.told + [Told(n.text, now) for n in batch])[-20:]
        self.pending = [n for n in self.pending if id(n) not in said]

    async def run(self, every_s: float = 20.0, sleep=asyncio.sleep) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("proactive tick failed; carrying on")
            await sleep(every_s)


# ---------- the real probes
def real_probes(downloads_dir: Path, weather_today: Callable[[], Awaitable[dict | None]]) -> Probes:
    import ctypes

    import psutil

    def battery():
        b = psutil.sensors_battery()
        return None if b is None else (float(b.percent), bool(b.power_plugged))

    def disk_free_pct():
        u = psutil.disk_usage(str(Path.home().anchor or "C:\\"))
        return 100.0 * u.free / u.total if u.total else 100.0

    def top_process(kind: str) -> str | None:
        me = psutil.Process()
        mine = {me.pid} | {pr.pid for pr in me.parents()[:1]}  # not JARVIS itself (venv launcher + interpreter)
        procs = [pr for pr in psutil.process_iter(["name", "memory_info"]) if pr.pid not in mine]
        if kind == "cpu":  # a processor reading needs two looks a moment apart
            for pr in procs:
                try:
                    pr.cpu_percent(None)
                except psutil.Error:
                    pass
            time.sleep(0.5)
        best, name = -1.0, None
        for pr in procs:
            try:
                v = pr.info["memory_info"].rss if kind == "memory" else pr.cpu_percent(None)
            except (psutil.Error, TypeError, AttributeError):
                continue
            n = pr.info.get("name") or ""
            if v > best and n and n.lower() not in ("system idle process", "system", "memory compression"):
                best, name = v, n
        return name[:-4] if name and name.lower().endswith(".exe") else name

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    def idle_s() -> float:
        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(li)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
            return 0.0
        return max(0.0, (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0)

    def downloads() -> dict[str, tuple[float, int]]:
        out = {}
        try:
            for e in downloads_dir.iterdir():
                if e.is_file() and not e.name.lower().endswith(PARTIAL) and not e.name.startswith((".", "~$")):
                    st = e.stat()
                    out[e.name] = (st.st_mtime, st.st_size)
        except OSError:
            pass
        return out

    return Probes(battery, disk_free_pct, lambda: float(psutil.virtual_memory().percent),
                  lambda: float(psutil.cpu_percent(interval=None)), top_process, idle_s, downloads, weather_today)
