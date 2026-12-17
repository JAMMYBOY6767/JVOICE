"""Speaking first: the watchers and the delivery rules, with fake probes and a fake clock."""

from datetime import datetime

import pytest

from jammyvoice.config.schema import ProactiveConfig
from jammyvoice.core.proactive import EXPIRE_S, Downloads, Probes, Proactive


class World:
    """A pretend PC: tests change it between ticks."""

    def __init__(self):
        self.battery = (80.0, False)
        self.disk = 50.0
        self.mem = 40.0
        self.cpu = 10.0
        self.top = "chrome"
        self.idle = 0.0
        self.files: dict[str, tuple[float, int]] = {}
        self.weather = {"place": "Gainsborough", "rain_chance": 10}
        self.weather_calls = 0

    def probes(self) -> Probes:
        async def weather():
            self.weather_calls += 1
            return self.weather

        return Probes(lambda: self.battery, lambda: self.disk, lambda: self.mem, lambda: self.cpu,
                      lambda kind: self.top, lambda: self.idle, lambda: dict(self.files), weather)


def make(world=None, free=True, hour=14, **cfg):
    world = world or World()
    clock = {"t": 100_000.0, "hour": hour}
    said: list[list[str]] = []
    gate = {"free": free}

    async def speak(lines):
        if not gate["free"]:
            return False
        said.append(lines)
        return True

    p = Proactive(ProactiveConfig(**cfg), "sir", world.probes(), speak, now=lambda: clock["t"],
                  local=lambda: datetime(2026, 12, 17, clock["hour"], 0))
    return p, world, said, clock, gate


async def ticks(p, clock, n=1, step=30.0):
    for _ in range(n):
        await p.tick()
        clock["t"] += step


# ---------- watchers
async def test_battery_warns_once_when_low_and_again_when_critical_and_resets_on_charging():
    p, w, said, clock, _ = make(min_gap_s=0)
    w.battery = (19, False)
    await ticks(p, clock, 3)
    assert said == [["Sir, the battery's down to 19 percent. Might be time for the charger."]]
    w.battery = (9, False)
    await ticks(p, clock, 2)
    assert said[-1] == ["Sir, the battery's at 9 percent. Plug in soon or I'll go dark."] and len(said) == 2
    w.battery = (30, True)
    await ticks(p, clock)
    w.battery = (18, False)
    await ticks(p, clock)
    assert len(said) == 3  # warned again after a charge


async def test_no_battery_no_battery_talk():
    p, w, said, clock, _ = make()
    w.battery = None
    await ticks(p, clock, 3)
    assert said == []


async def test_a_busy_pc_is_mentioned_after_two_minutes_with_the_app_and_not_again_for_an_hour():
    p, w, said, clock, _ = make(min_gap_s=0)
    w.mem = 95
    await ticks(p, clock, 4)  # 90 s: not yet
    assert said == []
    await ticks(p, clock, 2)
    assert said == [["Sir, memory has been at 95 percent for a while; chrome is using the most."]]
    await ticks(p, clock, 20)
    assert len(said) == 1
    w.mem = 50  # a dip resets the two minutes
    await ticks(p, clock)
    assert len(said) == 1


async def test_low_disk_once_a_day():
    p, w, said, clock, _ = make(min_gap_s=0)
    w.disk = 6.4
    await ticks(p, clock, 5)
    assert said == [["Sir, your main drive is down to 6 percent free space."]]
    clock["t"] += 24 * 3600
    await ticks(p, clock)
    assert len(said) == 2


async def test_a_new_download_is_announced_once_it_stops_growing_and_old_files_never_are():
    p, w, said, clock, _ = make(min_gap_s=0)
    w.files = {"old.pdf": (1.0, 100)}
    await ticks(p, clock)  # first look: what's there is old
    w.files["setup.exe"] = (2.0, 1000)
    await ticks(p, clock, 1, step=2)
    w.files["setup.exe"] = (3.0, 5000)  # still growing
    await ticks(p, clock, 1, step=2)
    assert said == []
    await ticks(p, clock, 2, step=3)
    assert said == [["Sir, your download's finished: setup.exe."]]
    w.files["old.pdf"] = (9.0, 200)  # editing an old file is not a download
    await ticks(p, clock, 3, step=3)
    assert len(said) == 1


def test_an_empty_or_vanished_file_is_not_a_download():
    d, w = Downloads(settle_s=1), World()
    pr = w.probes()
    d.check(pr, 0)
    w.files["empty.txt"] = (1.0, 0)
    w.files["gone.zip"] = (1.0, 10)
    assert d.check(pr, 1) == []
    del w.files["gone.zip"]
    assert d.check(pr, 5) == [] and "gone.zip" not in d.pending


async def test_a_break_is_suggested_after_two_hours_at_the_keyboard_and_a_pause_resets_it():
    p, w, said, clock, _ = make(min_gap_s=0)
    await ticks(p, clock, int(119 * 60 / 30))
    assert said == []
    await ticks(p, clock, 4)
    assert said == [["Sir, you've been at it for two hours. Perhaps a short break?"]]
    w.idle = 700  # stepped away for ten minutes
    await ticks(p, clock)
    w.idle = 0
    await ticks(p, clock, int(60 * 60 / 30))
    assert len(said) == 1  # the clock started again


async def test_rain_is_checked_once_on_a_morning_and_only_said_when_likely():
    p, w, said, clock, _ = make(hour=6)
    w.weather = {"place": "Gainsborough", "rain_chance": 80}
    await ticks(p, clock, 3)
    assert w.weather_calls == 0  # too early
    clock["hour"] = 8
    await ticks(p, clock, 3)
    assert w.weather_calls == 1
    assert said == [["Sir, looks like rain in Gainsborough today, 80 percent chance. Take a coat if you're heading out."]]
    p2, w2, said2, clock2, _ = make(hour=9)
    await ticks(p2, clock2, 2)
    assert w2.weather_calls == 1 and said2 == []  # 10 percent: nothing said


async def test_a_failing_weather_lookup_or_watcher_breaks_nothing():
    p, w, said, clock, _ = make(hour=9, min_gap_s=0)

    async def broken():
        raise OSError("no network")

    p.probes.weather_today = broken

    def bad():
        raise RuntimeError("psutil hiccup")

    p.probes.mem_pct = bad
    w.battery = (15, False)
    await ticks(p, clock, 2)
    assert said == [["Sir, the battery's down to 15 percent. Might be time for the charger."]]


# ---------- delivery rules
async def test_news_waits_while_jarvis_is_busy_and_is_never_lost():
    p, w, said, clock, gate = make(free=False)
    w.battery = (19, False)
    await ticks(p, clock, 3)
    assert said == [] and p.pending
    gate["free"] = True
    await ticks(p, clock)
    assert said == [["Sir, the battery's down to 19 percent. Might be time for the charger."]] and not p.pending


async def test_while_away_news_waits_and_you_get_a_welcome_back():
    p, w, said, clock, _ = make(min_gap_s=0)
    w.idle = 900
    w.battery = (19, False)
    w.disk = 5
    await ticks(p, clock, 3)
    assert said == []
    w.idle = 2
    await ticks(p, clock)
    assert said == [["Welcome back, sir.", "The battery's down to 19 percent. Might be time for the charger.",
                     "Your main drive is down to 5 percent free space."]]


async def test_urgent_battery_is_said_even_when_away_or_in_quiet_hours():
    p, w, said, clock, _ = make(hour=2)
    w.idle = 3000
    w.battery = (8, False)
    await ticks(p, clock)
    assert said == [["Sir, the battery's at 8 percent. Plug in soon or I'll go dark."]]


async def test_quiet_hours_drop_ordinary_news():
    p, w, said, clock, _ = make(hour=23, min_gap_s=0)
    w.disk = 5
    await ticks(p, clock, 3)
    assert said == [] and p.pending == []
    p2, *_ = make(quiet_from=0, quiet_until=0)
    assert not p2.quiet_hours()  # equal hours: no quiet hours at all
    p3, *_ = make(hour=10, quiet_from=9, quiet_until=17)
    assert p3.quiet_hours()


async def test_a_pause_hushes_everything_but_an_urgent_battery_until_it_ends():
    p, w, said, clock, _ = make(min_gap_s=0, break_after_min=0)  # the clock jumps a day
    p.pause(60)
    w.disk = 5
    await ticks(p, clock, 3)
    assert said == []
    p.pause(0)
    w.disk = 4  # a new reading after the pause
    clock["t"] += 24 * 3600
    await ticks(p, clock)
    assert said == [["Sir, your main drive is down to 4 percent free space."]]


async def test_tellings_are_spaced_out_and_several_become_one():
    p, w, said, clock, _ = make(min_gap_s=120)
    w.battery = (19, False)
    await ticks(p, clock)
    w.disk = 5
    await ticks(p, clock, 2)  # 60 s later: too soon to talk again
    assert len(said) == 1
    await ticks(p, clock, 3)
    assert said[-1] == ["Sir, your main drive is down to 5 percent free space."]


async def test_more_than_three_at_once_says_the_rest_are_on_screen():
    p, w, said, clock, _ = make(min_gap_s=0)
    w.idle = 900
    for i in range(5):
        w.files[f"f{i}.zip"] = (1.0, 10)
    p.watchers[4].known = {}  # the Downloads watcher has already had its first look
    await ticks(p, clock, 3, step=5)
    w.idle = 0
    await ticks(p, clock)
    assert said[-1][0] == "Welcome back, sir." and said[-1][-1] == "And 2 more on screen." and len(said[-1]) == 5


async def test_stale_news_is_dropped():
    p, w, said, clock, gate = make(free=False)
    w.disk = 5
    await ticks(p, clock)
    clock["t"] += EXPIRE_S + 1
    await p.deliver()
    assert p.pending == []


def test_config_guards():
    with pytest.raises(ValueError, match="battery_critical"):
        ProactiveConfig(battery_low=10, battery_critical=20)
    assert ProactiveConfig(battery_low=0, battery_critical=10)  # battery off: no check


# ---------- the voice tools, wired into the assistant
async def test_pause_and_what_did_i_miss_by_voice():
    from jammyvoice.tools import args as A
    from tests.core.test_orchestrator import make as make_assistant

    a = make_assistant()
    assert a.proactive is not None
    res = await a.registry.get("updates_pause").run(A.UpdatesPause(minutes=60))
    assert res.say == "I'll keep things to myself for 60 minutes, sir." and a.proactive.paused_until > 0
    res = await a.registry.get("updates_pause").run(A.UpdatesPause(minutes=180))
    assert res.say == "I'll keep things to myself for 3 hours, sir."
    assert (await a.registry.get("updates_pause").run(A.UpdatesPause(minutes=0))).say == \
        "I'll let you know about things again, sir."
    assert (await a.registry.get("updates_recent").run(A.NoArgs())).say == "Nothing to report, sir."
    from jammyvoice.core.proactive import Told

    a.proactive.told.append(Told("your download's finished: setup.exe.", 1.0))
    assert (await a.registry.get("updates_recent").run(A.NoArgs())).say == "Your download's finished: setup.exe."


async def test_switched_off_there_is_no_watching_and_the_tools_say_so():
    from jammyvoice.tools import args as A
    from tests.core.test_orchestrator import make as make_assistant

    a = make_assistant(proactive={"enabled": False})
    assert a.proactive is None
    res = await a.registry.get("updates_pause").run(A.UpdatesPause(minutes=60))
    assert not res.ok and "unprompted" in res.say
