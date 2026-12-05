from datetime import datetime

import pytest

from jammyvoice.config.schema import AppConfig
from jammyvoice.tools.defs import register_all, say_date, say_info, say_time
from jammyvoice.tools.registry import Registry


class FakePlatform:
    def __init__(self):
        self.calls, self.vol, self.muted = [], 50, False

    def now(self):
        return datetime(2026, 12, 5, 15, 42)

    def volume_get(self):
        return self.vol

    def volume_set(self, level):
        self.calls.append(("volume_set", level))
        self.vol = level
        return level

    def mute(self, on):
        self.muted = (not self.muted) if on is None else on
        return self.muted

    def media_key(self, action):
        self.calls.append(("media", action))

    def launch(self, target):
        self.calls.append(("launch", target))

    def focus(self, target):
        return target == "notepad.exe"

    def system_info(self, fields):
        return {"battery_percent": 81, "plugged_in": False, "battery_minutes_left": 140}

    def lock(self):
        self.calls.append(("lock",))


async def direct(fn, *a):
    return fn(*a)


@pytest.fixture
def env():
    p = FakePlatform()
    r = Registry()
    register_all(r, p, AppConfig(apps={"browser": "JBrowser.URL", "Notepad": "notepad.exe"}), run=direct)
    return r, p


async def call(env, name, args=None):
    r, _ = env
    return await r.get(name).run(r.validate(name, args or {}))


async def test_volume_set(env):
    res = await call(env, "volume_set", {"level": 30})
    assert res.say == "Volume at 30, sir." and env[1].vol == 30


async def test_volume_step_clamps(env):
    env[1].vol = 95
    res = await call(env, "volume_step", {"delta": 10})
    assert env[1].vol == 100 and "maximum" in res.say


async def test_open_known_alias_case_insensitive(env):
    res = await call(env, "open_app", {"alias": "notepad"})
    assert res.ok and ("launch", "notepad.exe") in env[1].calls


async def test_open_unknown_alias_runs_nothing(env):
    res = await call(env, "open_app", {"alias": "spotify"})
    assert not res.ok and "spotify" in res.say
    assert not [c for c in env[1].calls if c[0] == "launch"]


async def test_focus(env):
    assert (await call(env, "focus_app", {"alias": "notepad"})).ok
    assert "isn't open" in (await call(env, "focus_app", {"alias": "browser"})).say


async def test_media_play_pause_is_silent(env):
    res = await call(env, "media", {"action": "play_pause"})
    assert res.say == "" and ("media", "play_pause") in env[1].calls


async def test_open_app_description_lists_aliases(env):
    [s] = env[0].openai_schemas(["open_app"])
    assert "browser" in s["function"]["description"] and "notepad" in s["function"]["description"]


def test_spoken_time_and_date():
    t = datetime(2026, 12, 5, 9, 5)
    assert say_time(t, "sir") == "It's 9:05 AM, sir."
    assert say_date(t, "sir") == "It's Saturday the 5th of December, sir."
    assert say_date(datetime(2026, 12, 22), "sir").startswith("It's Tuesday the 22nd")
    assert "11th" in say_date(datetime(2026, 12, 11), "sir")


def test_spoken_battery():
    s = say_info({"battery_percent": 81, "plugged_in": False, "battery_minutes_left": 140}, "sir")
    assert s == "Battery at 81 percent, on battery, about 140 minutes left, sir."


def test_temps_unavailable_said_plainly():
    assert "admin" in say_info({"temps": "not available"}, "sir")
