"""The tools themselves: validated args in, one short spoken line out.

Platform calls block, so they run on one dedicated thread (COM needs a stable
thread for the audio endpoint). Phase 4 registers the first SAFE tools; later
phases add the rest.
"""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from jammyvoice.config.schema import AppConfig
from jammyvoice.tools import args as A
from jammyvoice.tools.platform.base import Platform
from jammyvoice.tools.registry import Registry, Tool, ToolResult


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


def register_all(reg: Registry, platform: Platform, cfg: AppConfig, run: Callable | None = None) -> None:
    a = cfg.brain.address
    run = run or PlatformThread()
    apps = {k.lower(): v for k, v in cfg.apps.items()}
    names = ", ".join(sorted(apps)) or "none configured"

    def target_of(alias: str) -> str | None:
        return apps.get(alias.strip().lower())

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
        on = await run(platform.mute, x.on)
        return ToolResult(True, {"muted": on}, f"Muted, {a}." if on else f"Sound is back on, {a}.")

    async def media(x: A.Media) -> ToolResult:
        await run(platform.media_key, x.action)
        line = {"play_pause": "", "next": "Next track.", "previous": "Previous track.", "stop": ""}[x.action]
        return ToolResult(True, {"action": x.action}, line)  # play/pause speaks nothing: it would talk over the music

    async def open_app(x: A.OpenApp) -> ToolResult:
        t = target_of(x.alias)
        if t is None:
            return ToolResult(False, {"known_apps": sorted(apps)},
                              f"I don't know an app called {x.alias}, {a}. You can add it to the apps list in the config.")
        try:
            await run(platform.launch, t)
        except OSError as e:
            return ToolResult(False, {"error": type(e).__name__}, f"I couldn't open {x.alias}, {a}.")
        return ToolResult(True, {"opened": x.alias}, f"Opening {x.alias}, {a}.")

    async def focus_app(x: A.FocusApp) -> ToolResult:
        t = target_of(x.alias)
        if t is None:
            return ToolResult(False, {"known_apps": sorted(apps)}, f"I don't know an app called {x.alias}, {a}.")
        ok = await run(platform.focus, t)
        return ToolResult(ok, {"focused": ok}, f"Switched to {x.alias}, {a}." if ok else f"{x.alias.capitalize()} isn't open, {a}.")

    async def system_info(x: A.SystemInfo) -> ToolResult:
        d = await run(platform.system_info, list(x.fields))
        return ToolResult(True, d, say_info(d, a))

    async def lock_screen(_: A.NoArgs) -> ToolResult:
        await run(platform.lock)
        return ToolResult(True, {}, f"Locked, {a}.")

    async def escalate(_: A.Escalate) -> ToolResult:  # the agent handles escalate itself
        return ToolResult(True, {}, "")

    for tool in [
        Tool("time_now", "Current local time.", A.NoArgs, time_now),
        Tool("date_today", "Today's date and weekday.", A.NoArgs, date_today),
        Tool("volume_set", "Set the speaker volume to a percent (0-100).", A.VolumeSet, volume_set),
        Tool("volume_step", "Raise or lower the volume by a number of percent (e.g. 10 or -10).", A.VolumeStep, volume_step),
        Tool("mute", "Mute (on=true), unmute (on=false) or toggle (on=null) the sound.", A.Mute, mute),
        Tool("media", "Media keys: play_pause, next, previous, stop.", A.Media, media),
        Tool("open_app", f"Open an app by its alias. Known aliases: {names}.", A.OpenApp, open_app),
        Tool("focus_app", f"Bring an already-open app to the front. Known aliases: {names}.", A.FocusApp, focus_app),
        Tool("system_info", "Read cpu, ram, disk, battery, temps or gpu status.", A.SystemInfo, system_info),
        Tool("lock_screen", "Lock the computer.", A.NoArgs, lock_screen),
        Tool("escalate", "Hand a hard question (long explanation, plan, writing) to the senior model.", A.Escalate, escalate),
    ]:
        reg.register(tool)
