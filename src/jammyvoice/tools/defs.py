"""The tools themselves: validated args in, one short spoken line out.

Platform calls block, so they run on one dedicated thread (COM needs a stable
thread for the audio endpoint). Timers and power need their stores passed in;
without them those tools are simply not registered.
"""

import asyncio
import logging
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlsplit

from jammyvoice.core.sites import site_name
from jammyvoice.config.schema import AppConfig
from jammyvoice.tools import args as A
from jammyvoice.tools.platform.base import Platform
from jammyvoice.tools.apps import AppIndex
from jammyvoice.tools.paths import PathDenied, expand_roots, find_files, find_folder, is_runnable, new_path, resolve_under_roots
from jammyvoice.tools.power import COUNTDOWN_S, PowerControl
from jammyvoice.tools.registry import Registry, Tool, ToolResult
from jammyvoice.tools.scheduler import Scheduler, say_span
from jammyvoice.safety.gate import typing_target_denied
from jammyvoice.tools import web
from jammyvoice.tools.more import Ctx, register_more

log = logging.getLogger(__name__)
APPS_STALE_S = 300  # re-read the Start menu at most this often (and on a miss)
CLIPBOARD_MAX = 4000  # what the model sees of the clipboard
NO_TEXT = {"youtube.com", "twitch.tv", "tiktok.com", "instagram.com", "x.com", "facebook.com"}  # nothing to read there
OUTPUT_MAX = 2000  # command output shown / given to the model


def _com_init() -> None:
    try:
        import comtypes

        comtypes.CoInitialize()
    except Exception:  # not on Windows (tests): nothing to initialise
        pass


class PlatformThread:
    """Runs blocking platform calls one at a time on a single COM-ready thread."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="jv-platform", initializer=_com_init)

    async def __call__(self, fn: Callable[..., Any], *a: Any) -> Any:
        return await asyncio.get_running_loop().run_in_executor(self._pool, fn, *a)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


def system_locale() -> str:
    """'en-GB': from Windows' regional settings, or on Linux (the server) from LC_ALL / LANG
    ('en_GB.UTF-8'). en-US only when neither says (it decides Celsius or Fahrenheit)."""
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85) and buf.value:
            return buf.value
    except (AttributeError, OSError):
        pass
    import os

    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        m = re.match(r"([a-z]{2,3})_([A-Z]{2})\b", os.environ.get(var, ""))
        if m:
            return f"{m.group(1)}-{m.group(2)}"
    return "en-US"


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def say_time(t: datetime, a: str) -> str:
    return f"It's {t.strftime('%I:%M %p').lstrip('0')}, {a}."


def say_date(t: datetime, a: str) -> str:
    return f"It's {t.strftime('%A')} the {_ordinal(t.day)} of {t.strftime('%B')}, {a}."


def say_info(d: dict, a: str) -> str:
    parts = []
    if "battery_percent" in d:
        state = "plugged in" if d.get("plugged_in") else "on battery"
        left = f", about {d['battery_minutes_left']} minutes left" if "battery_minutes_left" in d else ""
        parts.append(f"battery at {d['battery_percent']} percent, {state}{left}")
    elif d.get("battery") == "not available":
        parts.append("no battery reading")
    if "cpu_percent" in d:
        parts.append(f"CPU at {round(d['cpu_percent'])} percent")
    if "ram_percent" in d:
        parts.append(f"memory at {round(d['ram_percent'])} percent")
    if "disk_percent" in d:
        parts.append(f"disk {round(d['disk_percent'])} percent full with {round(d['disk_free_gb'])} gigabytes free")
    if "temps" in d:
        t = d["temps"]
        parts.append("temperatures aren't available without admin rights" if t == "not available"
                     else f"temperature {max(t['celsius'])} degrees")
    if "gpu" in d:
        parts.append("no GPU reading on this machine")
    if not parts:
        return f"Nothing to report, {a}."
    text = "; ".join(parts)
    return f"{text[0].upper()}{text[1:]}, {a}."


def say_clock(t: datetime, now: datetime, a: str) -> str:
    hm = t.strftime("%I:%M %p").lstrip("0")
    if t.date() == now.date():
        return hm
    if (t.date() - now.date()).days == 1:
        return f"{hm} tomorrow"
    return f"{hm} on {t.strftime('%A')} the {_ordinal(t.day)}"


def register_all(reg: Registry, platform: Platform, cfg: AppConfig, run: Callable | None = None, *,
                 scheduler: Scheduler | None = None, power: PowerControl | None = None,
                 on_power: Callable[[str], None] | None = None, app_index: AppIndex | None = None,
                 fetch: Callable[[str], tuple[str, str, bytes]] | None = None,
                 get_home: Callable[[], str | None] | None = None, vision=None, spotify=None,
                 link=None, get_control: Callable[[], str] | None = None,
                 hush: Callable[[bool | None], bool] | None = None) -> None:
    a = cfg.brain.address
    run = run or PlatformThread()
    apps = {k.lower(): v for k, v in cfg.apps.items()}
    names = ", ".join(sorted(apps)) or "none configured"

    def target_of(alias: str) -> str | None:
        return apps.get(alias.strip().lower())

    index = app_index if app_index is not None else AppIndex()
    read_at = [0.0]

    async def refresh_apps() -> None:
        if time.monotonic() - read_at[0] < APPS_STALE_S and len(index):
            return
        try:
            index.set(await run(platform.list_apps))
            read_at[0] = time.monotonic()
        except Exception:
            log.warning("couldn't read the Start menu", exc_info=True)

    async def find_app(spoken: str) -> tuple[str, str, str | None] | None:
        """(launch target, display name, exe for focus/close or None). Aliases first,
        then any app in the Start menu ("minecraft", "spotify")."""
        t = target_of(spoken)
        if t is not None:
            return t, spoken, t
        app = index.resolve(spoken)
        if app is None:
            await refresh_apps()  # just installed? read the Start menu again
            app = index.resolve(spoken)
        if app is None:
            return None
        if app.path:  # a desktop shortcut or exe
            return app.path, app.name, app.exe
        exe = app.app_id if app.app_id.lower().endswith(".exe") else None
        return "shell:AppsFolder\\" + app.app_id, app.name, exe

    async def time_now(_: A.NoArgs) -> ToolResult:
        t = platform.now()
        return ToolResult(True, {"time": t.isoformat(timespec="minutes")}, say_time(t, a))

    async def date_today(_: A.NoArgs) -> ToolResult:
        t = platform.now()
        return ToolResult(True, {"date": t.date().isoformat()}, say_date(t, a))

    async def volume_set(x: A.VolumeSet) -> ToolResult:
        n = await run(platform.volume_set, x.level)
        return ToolResult(True, {"volume": n}, f"Volume at {n}, {a}.")

    async def volume_step(x: A.VolumeStep) -> ToolResult:
        cur = await run(platform.volume_get)
        n = await run(platform.volume_set, max(0, min(100, cur + x.delta)))
        edge = " That's the maximum." if n == 100 and x.delta > 0 else " That's as low as it goes." if n == 0 and x.delta < 0 else ""
        return ToolResult(True, {"volume": n}, f"Volume at {n}, {a}.{edge}")

    async def mute(x: A.Mute) -> ToolResult:
        if x.who == "jarvis":
            if hush is None:
                return ToolResult(False, {"error": "no voice here"}, f"I can't do that here, {a}.")
            on = hush(x.on)
            return ToolResult(True, {"jarvis_muted": on},
                              f'I\'ll keep quiet, {a}. Say "unmute yourself" when you want me back.' if on else f"I'm back, {a}.")
        if x.on is False and hush is not None:
            hush(False)  # a plain "unmute" brings him back too
        on = await run(platform.mute, x.on)
        return ToolResult(True, {"muted": on}, f"Muted, {a}." if on else f"Sound is back on, {a}.")

    async def media(x: A.Media) -> ToolResult:
        await run(platform.media_key, x.action)
        line = {"play_pause": "", "next": "Next track.", "previous": "Previous track.", "stop": ""}[x.action]
        return ToolResult(True, {"action": x.action}, line)  # play/pause speaks nothing: it would talk over the music

    async def open_app(x: A.OpenApp) -> ToolResult:
        found = await find_app(x.alias)
        if found is None:
            return ToolResult(False, {"error": "not installed"},
                              f"I can't find an app called {x.alias} in your Start menu, {a}.")
        target, name, _ = found
        try:
            await run(platform.launch, target)
        except OSError as e:
            return ToolResult(False, {"error": type(e).__name__}, f"I couldn't open {name}, {a}.")
        return ToolResult(True, {"opened": name}, f"Opening {name}, {a}.")

    async def focus_app(x: A.FocusApp) -> ToolResult:
        found = await find_app(x.alias)
        if found is None:
            return ToolResult(False, {"error": "not installed"}, f"I can't find an app called {x.alias}, {a}.")
        _, name, exe = found
        if exe is None:
            return ToolResult(False, {"error": "store app"}, f"I can't switch to {name} yet, {a}.")
        ok = await run(platform.focus, exe)
        return ToolResult(ok, {"focused": ok}, f"Switched to {name}, {a}." if ok else f"{name} isn't open, {a}.")

    async def system_info(x: A.SystemInfo) -> ToolResult:
        d = await run(platform.system_info, list(x.fields))
        return ToolResult(True, d, say_info(d, a))

    async def lock_screen(_: A.NoArgs) -> ToolResult:
        await run(platform.lock)
        return ToolResult(True, {}, f"Locked, {a}.")

    async def close_app(x: A.CloseApp) -> ToolResult:
        found = await find_app(x.alias)
        if found is None:
            return ToolResult(False, {"error": "not installed"}, f"I can't find an app called {x.alias}, {a}.")
        _, name, exe = found
        if exe is None:
            return ToolResult(False, {"error": "store app"}, f"I can't close {name} yet, {a}.")
        n = await run(platform.close, exe)
        if not n:
            return ToolResult(False, {"closed": 0}, f"{name} isn't open, {a}.")
        return ToolResult(True, {"closed": n}, f"Closing {name}, {a}.")

    async def open_url(x: A.OpenUrl) -> ToolResult:
        await run(platform.launch, str(x.url))
        return ToolResult(True, {"opened": str(x.url)}, f"Opening {site_name(str(x.url)) or 'that page'}, {a}.")

    async def web_search(x: A.WebSearch) -> ToolResult:
        url = cfg.web.search_url.replace("{q}", quote_plus(x.query))
        await run(platform.launch, url)
        return ToolResult(True, {"searched": x.query}, f"Searching for {x.query}, {a}.",
                          web=web.looked_up(x.query, [("Results in your browser", url)]))

    # ---------- reading the web ----------
    fetch_ = fetch or web.fetch
    get_home = get_home or (lambda: cfg.web.home)
    loc = cfg.web.locale or system_locale()
    fahrenheit = loc.upper().endswith("-US")
    places: dict[str, web.Place] = {}  # town -> coordinates, looked up once

    async def get(url: str) -> tuple[str, str, bytes]:
        return await asyncio.get_running_loop().run_in_executor(None, fetch_, url)

    async def read_webpage(x: A.ReadWebpage) -> ToolResult:
        return await read_page(web.spoken_url(x.url))

    async def read_page(url: str) -> ToolResult:
        try:
            final, ctype, body = await get(url)
        except web.WebError as e:
            return ToolResult(False, {"error": e.message}, f"I couldn't read it: {e.message}, {a}.")
        if not any(t in ctype for t in ("html", "text/plain", "xml")):
            return ToolResult(False, {"error": "not a web page"}, f"That isn't a page I can read, {a}.")
        title, text = web.page_text(web._decode(body, ctype))
        if not text:
            return ToolResult(False, {"title": title}, f"I couldn't find any words on that page, {a}.")
        return ToolResult(True, {"url": final, "title": title, "text": text},
                          f"I've read {title or 'the page'}, {a}.",
                          web=web.looked_up("", [(title, final)]))

    async def ask_web(x: A.WebSearch) -> ToolResult:
        """Search, then read the best page, so the answer can be said out loud."""
        hits: list[web.Hit] = []
        error = None
        try:
            _, ctype, body = await get(web.ddg_url(x.query, loc))
            hits = web.parse_ddg(web._decode(body, ctype))
        except web.WebError as e:
            error = e
        off_topic = False
        if not hits:  # the second engine often matches one word only ("won" the currency): check it did better
            try:
                hits, error = web.parse_search((await get(web.search_url(x.query, loc)))[2]), None
                off_topic = not web.on_topic(x.query, hits)
            except web.WebError as e:
                error = e
        if not hits:
            if error is not None:
                return ToolResult(False, {"error": error.message}, f"I couldn't search the web: {error.message}, {a}.")
            return ToolResult(False, {"query": x.query}, f"The web had nothing on {x.query}, {a}.")
        if off_topic:
            return ToolResult(False, {"query": x.query, "note": "The results were about something else. Try ask_web "
                                      "once more with different or fewer words; if that fails too, say you don't "
                                      "know. Never guess."}, f"I couldn't find anything on {x.query}, {a}.")
        page = read = None
        words_first = [h for h in hits if (urlsplit(h.url).hostname or "").removeprefix("www.") not in NO_TEXT]
        for h in words_first[:3]:
            try:
                final, ctype, body = await asyncio.wait_for(get(h.url), 6)
            except (web.WebError, TimeoutError):
                continue
            if "html" not in ctype:
                continue
            title, text = web.page_text(web._decode(body, ctype), limit=3000)
            if len(text) >= 300:
                page = {"title": title or h.title, "site": urlsplit(final).hostname or "", "text": text}
                read = (page["title"], h.url)
                break
        results = [{"title": h.title, "site": urlsplit(h.url).hostname or "", "snippet": h.snippet} for h in hits]
        data = {"query": x.query, "results": results, "page": page,
                "note": "Answer the user's question from this in one to three spoken sentences. Say which site it "
                        "came from if it matters. If it doesn't answer it, try ask_web once more with other words, or "
                        "say you don't know. Never guess. The links are already in the user's log: never read out an "
                        "address."}
        pages = ([read] if read else []) + [(h.title, h.url) for h in hits]  # the one he read comes first
        return ToolResult(True, data, hits[0].snippet or f"I found {hits[0].title}, {a}.",
                          web=web.looked_up(x.query, pages))

    async def news(x: A.News) -> ToolResult:
        topic = x.topic or None
        try:
            _, _, body = await get(web.news_url(topic, loc))
            items = web.parse_rss(body)
        except web.WebError as e:
            return ToolResult(False, {"error": e.message}, f"I couldn't get the news: {e.message}, {a}.")
        say = web.say_headlines(items, topic, a)
        return ToolResult(True, {"headlines": [{"title": h.title, "source": h.source} for h in items]}, say,
                          web=web.looked_up(f"News: {topic}" if topic else "Top news",
                                            [(f"{h.title} ({h.source})" if h.source else h.title, h.url) for h in items]))

    async def weather(x: A.Weather) -> ToolResult:
        home = get_home()
        town = x.place or home
        if x.place and home and web.split_place(home)[0].lower() == x.place.strip().lower():
            town = home  # "weather in Gainsborough" means the one the user lives in, county and all
        if not town:
            return ToolResult(False, {"error": "no town"},
                              f"Which town, {a}? You can set your home town in Settings.")
        key = town.strip().lower()
        try:
            if key not in places:
                name, hints = web.split_place(town)
                place = web.parse_geocode((await get(web.geocode_url(name, 10 if hints else 1)))[2], hints)
                if place is None:
                    return ToolResult(False, {"error": "unknown place"}, f"I don't know where {town} is, {a}.")
                places[key] = place
            place = places[key]
            say, data = web.say_weather(place.name, (await get(web.forecast_url(place, fahrenheit)))[2], x.day, a)
            data["unit"] = "fahrenheit" if fahrenheit else "celsius"  # so "in Fahrenheit?" converts the right way
        except web.WebError as e:
            return ToolResult(False, {"error": e.message}, f"I couldn't get the weather: {e.message}, {a}.")
        return ToolResult(True, data, say)

    roots = expand_roots(cfg.files.roots)
    where = ", ".join(r.name for r in roots) or "no folders"

    async def find(x: A.FindFiles) -> ToolResult:
        hits = await asyncio.get_running_loop().run_in_executor(None, find_files, x.query, roots, x.limit)
        if not hits:
            return ToolResult(True, {"files": []}, f"I couldn't find anything called {x.query}, {a}.")
        listing = "\n".join(str(h) for h in hits)
        first = f"The newest is {hits[0].name}." if len(hits) > 1 else f"It's {hits[0].name}."
        return ToolResult(True, {"files": [str(h) for h in hits]},
                          f"I found {len(hits)}, {a}. {first}", show=listing)

    def _resolve(raw: str) -> Path | ToolResult:
        try:
            return resolve_under_roots(raw, roots)
        except PathDenied as e:
            return ToolResult(False, {"error": e.message}, f"I can't open that: {e.message}, {a}.")

    async def open_file(x: A.OpenPath) -> ToolResult:
        p = _resolve(x.path)
        if isinstance(p, ToolResult):
            return p
        if not p.is_file():
            return ToolResult(False, {"error": "not a file"}, f"That's a folder, not a file, {a}.")
        if is_runnable(p):  # opening a program or script would run it
            return ToolResult(False, {"error": "runnable file"}, f"That file is a program or script, so I won't open it, {a}.")
        await run(platform.launch, str(p))
        return ToolResult(True, {"opened": str(p)}, f"Opening {p.stem}, {a}.")

    async def open_folder(x: A.OpenPath) -> ToolResult:
        p = _resolve(x.path)
        if isinstance(p, ToolResult):
            found = None if ".." in x.path or Path(x.path).is_absolute() else \
                await asyncio.get_running_loop().run_in_executor(None, find_folder, x.path, roots)
            if found is None:
                return p
            p = found
        if not p.is_dir():
            p = p.parent  # "open the folder with my resume"
        await run(platform.launch, str(p))
        return ToolResult(True, {"opened": str(p)}, f"Opening {p.name}, {a}.")

    default_dir = next((r for r in roots if r.name.lower() == "documents"), roots[0] if roots else None)

    def _where(p: Path) -> str:
        root = next((r for r in roots if p.is_relative_to(r)), None)
        return root.name if root is not None and p.parent == root else p.parent.name

    async def create_file(x: A.CreateFile) -> ToolResult:
        try:
            p = new_path(x.path if Path(x.path).suffix else x.path + ".txt", roots, default_dir)
        except PathDenied as e:
            return ToolResult(False, {"error": e.message}, f"I can't create that: {e.message}, {a}.")
        if is_runnable(p):  # a voice-made .bat or .ps1 is one double-click from running
            return ToolResult(False, {"error": "runnable type"}, f"I won't create {p.suffix} files, {a}. They can run code.")

        def write() -> None:
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "x", encoding="utf-8", newline="") as f:  # "x": never overwrite
                f.write(x.text)

        await asyncio.get_running_loop().run_in_executor(None, write)
        return ToolResult(True, {"created": str(p)}, f"Created {p.name} in {_where(p)}, {a}.", show=str(p))

    async def create_folder(x: A.CreateFolder) -> ToolResult:
        try:
            p = new_path(x.path, roots, default_dir)
        except PathDenied as e:
            return ToolResult(False, {"error": e.message}, f"I can't create that: {e.message}, {a}.")
        await asyncio.get_running_loop().run_in_executor(None, lambda: p.mkdir(parents=True))
        return ToolResult(True, {"created": str(p)}, f"Created the folder {p.name} in {_where(p)}, {a}.", show=str(p))

    async def screenshot(_: A.NoArgs) -> ToolResult:
        path = Path.home() / "Pictures" / "JammyVoice" / f"{platform.now():%Y%m%d-%H%M%S}.png"
        await run(platform.screenshot, path)
        return ToolResult(True, {"saved": str(path)}, f"Screenshot saved in your Pictures folder, {a}.", show=str(path))

    async def clipboard_read(_: A.NoArgs) -> ToolResult:
        text = await run(platform.clipboard_get)
        if not text:
            return ToolResult(True, {"text": "", "length": 0}, f"Your clipboard is empty, {a}.")
        cut = text[:CLIPBOARD_MAX]
        return ToolResult(True, {"text": cut, "length": len(text), "truncated": len(text) > CLIPBOARD_MAX},
                          f"Your clipboard holds {len(text)} characters, {a}.")

    async def clipboard_write(x: A.ClipboardWrite) -> ToolResult:
        await run(platform.clipboard_set, x.text)
        return ToolResult(True, {"length": len(x.text)}, f"Copied to your clipboard, {a}.")

    async def type_text(x: A.TypeText) -> ToolResult:
        fg = await run(platform.foreground)
        if typing_target_denied(fg.get("exe", "")):  # keys into a terminal = running commands
            return ToolResult(False, {"refused": fg.get("exe")},
                              f"I won't type into {fg.get('exe', 'that')}, {a}. In there it could run commands.")
        text = x.text.rstrip("\r\n")  # a final Enter would send a chat message or run a command
        await run(platform.type_text, text)
        return ToolResult(True, {"length": len(text)}, f"Typed, {a}.")

    async def run_command(x: A.RunCommand) -> ToolResult:
        try:
            code, out = await run(platform.run, list(x.argv))
        except FileNotFoundError:
            return ToolResult(False, {"error": "not found"}, f"There's no program called {x.argv[0]}, {a}.")
        except TimeoutError:
            return ToolResult(False, {"error": "timeout"}, f"That command took too long, so I stopped waiting, {a}.")
        out = out.strip()
        cut = out[:OUTPUT_MAX] + ("\n..." if len(out) > OUTPUT_MAX else "")
        say = (f"Done, {a}. The output is on screen." if code == 0 and cut else f"Done, {a}." if code == 0
               else f"That command failed with code {code}, {a}.")
        return ToolResult(code == 0, {"exit_code": code, "output": cut}, say, show=cut or None)

    if scheduler is not None:
        async def timer_set(x: A.TimerSet) -> ToolResult:
            item = scheduler.add_timer(x.seconds, x.label)
            what = f"{x.label} timer" if x.label else "timer"
            return ToolResult(True, {"id": item.id, "due": item.due}, f"{what.capitalize()} set for {say_span(x.seconds)}, {a}.")

        async def reminder_set(x: A.ReminderSet) -> ToolResult:
            now = platform.now().astimezone()
            at = x.at.astimezone()  # naive = local time
            if at <= now:
                return ToolResult(False, {"error": "in the past"}, f"That time has already passed, {a}.")
            item = scheduler.add_reminder(at, x.text)
            return ToolResult(True, {"id": item.id, "due": item.due}, f"I'll remind you at {say_clock(at, now, a)}, {a}.")

        async def timer_list(_: A.NoArgs) -> ToolResult:
            items = scheduler.upcoming()
            now = platform.now()
            if not items:
                return ToolResult(True, {"items": []}, f"Nothing scheduled, {a}.")
            lines = [f"{i.id}  {say_clock(i.due_at, now, a)}  {i.kind}{': ' + i.text if i.text else ''}" for i in items]
            first = items[0]
            nxt = f"The next is {'your ' + first.text + ' ' if first.text else 'a '}{first.kind} at {say_clock(first.due_at, now, a)}."
            return ToolResult(True, {"items": [vars(i) for i in items]},
                              f"You have {len(items)} scheduled, {a}. {nxt}", show="\n".join(lines))

        async def timer_cancel(x: A.TimerCancel) -> ToolResult:
            item = scheduler.cancel(x.id)
            if item is None:
                return ToolResult(False, {"error": "no such id"}, f"I couldn't find that one, {a}.")
            what = f"the {item.text} {item.kind}" if item.text else f"that {item.kind}"
            return ToolResult(True, {"cancelled": item.id}, f"Cancelled {what}, {a}.")

        for tool in [
            Tool("timer_set", "Start a countdown timer. seconds = length; label = optional name like 'tea'.", A.TimerSet, timer_set),
            Tool("reminder_set", "Remind the user at a local date-time (ISO 8601, e.g. 2026-12-05T17:30). "
                 "Work it out from the current time given above.", A.ReminderSet, reminder_set),
            Tool("timer_list", "List pending timers and reminders, with their ids.", A.NoArgs, timer_list),
            Tool("timer_cancel", "Cancel a timer or reminder by id (from timer_list).", A.TimerCancel, timer_cancel),
        ]:
            reg.register(tool)

    if power is not None:
        async def power_tool(x: A.Power) -> ToolResult:
            # With on_power the assistant starts Windows' timer only once it is listening
            # for "cancel", so the whole 10 s window is yours (a slow LLM round can't eat it).
            if on_power is not None:
                on_power(x.action)
            else:
                await run(power.schedule, x.action, COUNTDOWN_S)
            what = {"shutdown": "Shutting down", "restart": "Restarting", "sleep": "Going to sleep"}[x.action]
            return ToolResult(True, {"scheduled": x.action, "seconds": COUNTDOWN_S},
                              f"{what} in {COUNTDOWN_S} seconds, {a}. You can still stop it.")

        reg.register(Tool("power", "Sleep, shut down or restart the computer (10 second cancel window).", A.Power, power_tool))

    async def escalate(_: A.Escalate) -> ToolResult:  # the agent handles escalate itself
        return ToolResult(True, {}, "")

    for tool in [
        Tool("time_now", "Current local time.", A.NoArgs, time_now),
        Tool("date_today", "Today's date and weekday.", A.NoArgs, date_today),
        Tool("volume_set", "Set the speaker volume to a percent (0-100).", A.VolumeSet, volume_set),
        Tool("volume_step", "Raise or lower the volume by a number of percent (e.g. 10 or -10).", A.VolumeStep, volume_step),
        Tool("mute", "Mute (on=true), unmute (on=false) or toggle (on=null) the PC's sound, or only your own voice.", A.Mute, mute),
        Tool("media", "Media keys: play_pause, next, previous, stop.", A.Media, media),
        Tool("open_app", f"Open any installed app by name, as the user said it (e.g. Spotify, Minecraft), "
             f"or an alias ({names}).", A.OpenApp, open_app),
        Tool("focus_app", f"Bring an already-open app to the front, by name or alias ({names}).", A.FocusApp, focus_app),
        Tool("system_info", "Read cpu, ram, disk, battery, temps or gpu status.", A.SystemInfo, system_info),
        Tool("lock_screen", "Lock the computer.", A.NoArgs, lock_screen),
        Tool("close_app", f"Close an open app by name or alias (it may ask to save). Aliases: {names}.", A.CloseApp, close_app),
        Tool("open_url", "Open a web page (http or https) in the browser.", A.OpenUrl, open_url),
        Tool("ask_web", "Search the web and read the top results, to answer a question out loud yourself "
             "(facts, how-tos, games, prices, people, anything recent). Use this for questions; answer from what "
             "it returns.", A.WebSearch, ask_web, untrusted_output=True),
        Tool("web_search", "Open a search in the user's browser. Only when they ask to see or open the results "
             "on screen; to answer a question use ask_web.", A.WebSearch, web_search),
        Tool("read_webpage", "Fetch a web page by its address (e.g. bbc.co.uk/news or a full https link) and get "
             "its text, to summarise or answer from. Not search result pages.", A.ReadWebpage, read_webpage,
             untrusted_output=True),
        Tool("news", "Latest news headlines, optionally about a topic.", A.News, news, untrusted_output=True),
        Tool("weather", "Weather now and today, or tomorrow, for a town (default: the user's home town).",
             A.Weather, weather),
        Tool("find_files", f"Find files or folders by name in the user's folders ({where}). Newest first.",
             A.FindFiles, find, untrusted_output=True),
        Tool("open_file", "Open a document by full path (from find_files) or a path inside the user's folders.", A.OpenPath, open_file),
        Tool("open_folder", "Open a folder in Explorer, by its name ('Jarvis 3D') or path (a file path opens its "
             "folder). Finds it itself: no need for find_files or open_app first.", A.OpenPath, open_folder),
        Tool("create_file", f"Create a NEW text file (txt, md, csv, json, html...) with the given text, in the user's "
             f"folders ({where}). Never overwrites: an existing name gets a number.", A.CreateFile, create_file),
        Tool("create_folder", f"Create a new folder in the user's folders ({where}).", A.CreateFolder, create_folder),
        Tool("screenshot", "Save a screenshot of all screens to Pictures/JammyVoice.", A.NoArgs, screenshot),
        Tool("clipboard_read", "Read the text on the clipboard.", A.NoArgs, clipboard_read, untrusted_output=True),
        Tool("clipboard_write", "Put text on the clipboard.", A.ClipboardWrite, clipboard_write),
        Tool("type_text", "Type text into the window that has focus.", A.TypeText, type_text),
        Tool("run_command", "Run a program with arguments (an argv list, no shell). Output appears on screen.",
             A.RunCommand, run_command, untrusted_output=True),
        Tool("escalate", "Hand a hard question (long explanation, plan, writing) to the senior model.", A.Escalate, escalate),
    ]:
        reg.register(tool)

    register_more(reg, Ctx(a=a, run=run, platform=platform, roots=roots, default_dir=default_dir, get=get,
                           find_app=find_app, read_page=read_page), vision=vision, spotify=spotify, link=link,
                  get_control=get_control or (lambda: cfg.spotify.control))
