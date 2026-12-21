from datetime import datetime

import pytest

from jammyvoice.config.schema import AppConfig
from jammyvoice.tools.defs import register_all, say_date, say_info, say_time
from jammyvoice.tools.registry import Registry
from tests.shipped import SHIPPED_CONFIG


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

    def list_apps(self):
        from jammyvoice.tools.apps import App

        return [App("Spotify", "C:/Users/x/AppData/Roaming/Spotify/Spotify.exe"),
                App("Minecraft for Windows", "Microsoft.MinecraftUWP_8wekyb3d8bbwe!Game")]

    def close(self, target):
        self.calls.append(("close", target))
        return 1 if target == "notepad.exe" else 0

    def screenshot(self, path):
        self.calls.append(("screenshot", path))
        return path

    clip = "hello"

    def clipboard_get(self):
        return self.clip

    def clipboard_set(self, text):
        self.clip = text

    def type_text(self, text):
        self.calls.append(("type", text))

    def run(self, argv, timeout=15):
        self.calls.append(("run", argv))
        return (0, "Windows IP Configuration") if argv[0] == "ipconfig" else (1, "nope")

    front = {"hwnd": 101, "title": "Untitled - Notepad", "exe": "notepad.exe"}
    url = "https://www.bbc.co.uk/news"

    def foreground(self):
        return dict(self.front)

    def paste(self):
        self.calls.append(("paste",))

    def capture_screen(self):
        self.calls.append(("capture",))
        return b"JPEG-BYTES"

    def screen_fingerprint(self):
        return bytes(64 * 36)

    def browser_url(self):
        return self.url

    def window_action(self, target, action):
        self.calls.append(("window", target, action))
        return "Untitled - Notepad"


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
    res = await call(env, "open_app", {"alias": "photoshop"})
    assert not res.ok and "photoshop" in res.say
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



# ---------- phase 5 tools ----------
@pytest.fixture
def full(tmp_path):
    from jammyvoice.tools.power import PowerControl
    from jammyvoice.tools.scheduler import Scheduler

    docs = tmp_path / "Docs"
    docs.mkdir()
    (docs / "Resume.pdf").write_text("x")
    (docs / "setup.exe").write_text("x")
    p = FakePlatform()
    r = Registry()
    ran, powered = [], []
    cfg = AppConfig(apps={"notepad": "notepad.exe", "browser": "JBrowser.URL"}, files={"roots": [str(docs)]})
    register_all(r, p, cfg, run=direct, scheduler=Scheduler(tmp_path / "r.json", p.now),
                 power=PowerControl(runner=ran.append, suspend=lambda: None), on_power=powered.append)
    return r, p, docs, ran, powered


async def fcall(full, name, args=None):
    r = full[0]
    return await r.get(name).run(r.validate(name, args or {}))


async def test_close_app(full):
    assert (await fcall(full, "close_app", {"alias": "notepad"})).ok
    assert "isn't open" in (await fcall(full, "close_app", {"alias": "browser"})).say


async def test_web_search_url_encoded(full):
    await fcall(full, "web_search", {"query": "cats & dogs"})
    assert ("launch", "https://www.google.com/search?q=cats+%26+dogs") in full[1].calls


async def test_open_url_rejects_other_schemes(full):
    from jammyvoice.tools.registry import ToolArgError

    with pytest.raises(ToolArgError):
        full[0].validate("open_url", {"url": "file:///C:/Windows/System32/calc.exe"})


async def test_find_then_open(full):
    res = await fcall(full, "find_files", {"query": "resume"})
    assert res.data["files"] and "Resume.pdf" in res.show
    assert (await fcall(full, "open_file", {"path": res.data["files"][0]})).ok


async def test_open_file_refuses_programs_and_outside(full):
    res = await fcall(full, "open_file", {"path": str(full[2] / "setup.exe")})
    assert not res.ok and "program" in res.say
    res = await fcall(full, "open_file", {"path": r"C:\Windows\win.ini"})
    assert not res.ok
    assert not [c for c in full[1].calls if c[0] == "launch"]


async def test_clipboard_roundtrip(full):
    await fcall(full, "clipboard_write", {"text": "secret stuff"})
    res = await fcall(full, "clipboard_read")
    assert res.data["text"] == "secret stuff" and "secret" not in res.say  # spoken line: length only


def test_untrusted_tools_flagged(full):
    r = full[0]
    assert all(r.get(n).untrusted_output for n in ("clipboard_read", "find_files", "run_command"))


async def test_run_command_output_on_screen(full):
    res = await fcall(full, "run_command", {"argv": ["ipconfig"]})
    assert res.ok and "Windows IP" in res.show
    assert not (await fcall(full, "run_command", {"argv": ["badcmd"]})).ok


async def test_timer_and_list_and_cancel(full):
    res = await fcall(full, "timer_set", {"seconds": 300, "label": "tea"})
    assert res.say == "Tea timer set for 5 minutes, sir."
    listed = await fcall(full, "timer_list")
    assert "tea" in listed.say
    assert (await fcall(full, "timer_cancel", {"id": res.data["id"]})).ok
    assert "Nothing" in (await fcall(full, "timer_list")).say


async def test_reminder_in_past_refused(full):
    res = await fcall(full, "reminder_set", {"at": "2020-01-01T10:00", "text": "x"})
    assert not res.ok


async def test_power_schedules_and_reports(full):
    res = await fcall(full, "power", {"action": "shutdown"})
    # the assistant starts the timer when it starts listening for "cancel", not now
    assert full[3] == [] and full[4] == ["shutdown"]
    assert "10 seconds" in res.say


async def test_open_installed_app_by_name(full):
    res = await fcall(full, "open_app", {"alias": "minecraft"})
    assert res.ok and res.say == "Opening Minecraft for Windows, sir."
    assert ("launch", r"shell:AppsFolder\Microsoft.MinecraftUWP_8wekyb3d8bbwe!Game") in full[1].calls


async def test_alias_wins_over_start_menu(full):
    await fcall(full, "open_app", {"alias": "notepad"})
    assert ("launch", "notepad.exe") in full[1].calls


async def test_unknown_app(full):
    res = await fcall(full, "open_app", {"alias": "photoshop"})
    assert not res.ok and "Start menu" in res.say


async def test_close_desktop_app_by_exe(full):
    await fcall(full, "close_app", {"alias": "spotify"})
    assert ("close", "C:/Users/x/AppData/Roaming/Spotify/Spotify.exe") in full[1].calls


async def test_create_file_in_default_folder(full):
    res = await fcall(full, "create_file", {"path": "shopping list", "text": "eggs\nmilk"})
    p = full[2] / "shopping list.txt"
    assert res.ok and p.read_text(encoding="utf-8") == "eggs\nmilk"
    again = await fcall(full, "create_file", {"path": "shopping list.txt", "text": "new"})
    assert again.data["created"].endswith("shopping list (2).txt")
    assert p.read_text(encoding="utf-8") == "eggs\nmilk"  # never overwritten


async def test_create_file_refuses_outside_and_scripts(full):
    assert not (await fcall(full, "create_file", {"path": "../evil.txt"})).ok
    assert not (await fcall(full, "create_file", {"path": "C:/Windows/evil.txt"})).ok
    res = await fcall(full, "create_file", {"path": "run.bat", "text": "del *"})
    assert not res.ok and not (full[2] / "run.bat").exists()


async def test_create_folder(full):
    res = await fcall(full, "create_folder", {"path": "Projects/2026"})
    assert res.ok and (full[2] / "Projects" / "2026").is_dir()


# ---------- reading the web ----------
def web_env(home=None, pages=None, locale="en-GB"):
    from tests.tools.test_web import FORECAST, GEO, RSS

    from jammyvoice.tools.web import WebError

    calls = []
    pages = pages if pages is not None else {}

    def fetch(url):
        calls.append(url)
        if "geocoding" in url:
            return url, "application/json", GEO
        if "forecast" in url:
            return url, "application/json", FORECAST
        if "news.google.com" in url:
            return url, "application/xml", RSS
        if url in pages:
            return url, "text/html", pages[url]
        raise WebError("that page didn't load")

    r = Registry()
    cfg = AppConfig(web={"home": home, "locale": locale})
    register_all(r, FakePlatform(), cfg, run=direct, fetch=fetch)
    return (r, None), calls


async def test_weather_uses_home_town_and_remembers_where_it_is():
    env, calls = web_env(home="Manchester")
    res = await call(env, "weather")
    assert res.ok and res.say.startswith("It's 10 degrees and overcast in Manchester")
    await call(env, "weather", {"day": "tomorrow"})
    assert sum("geocoding" in c for c in calls) == 1  # looked up once
    assert all("Manchester" not in c for c in calls if "forecast" in c)  # only coordinates go out


async def test_weather_says_its_unit_so_conversions_come_out_right():
    env, calls = web_env(home="Manchester")
    res = await call(env, "weather")
    assert res.data["unit"] == "celsius" and not any("fahrenheit" in c for c in calls)
    env, calls = web_env(home="Manchester", locale="en-US")
    res = await call(env, "weather")
    assert res.data["unit"] == "fahrenheit" and any("temperature_unit=fahrenheit" in c for c in calls)


def test_the_locale_comes_from_linux_language_settings_too(monkeypatch):
    import ctypes

    from jammyvoice.tools.defs import system_locale

    if hasattr(ctypes, "windll"):  # as on Linux: no Windows API
        monkeypatch.delattr(ctypes, "windll")
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "en_GB.UTF-8")
    assert system_locale() == "en-GB"
    monkeypatch.setenv("LC_ALL", "en_IE.UTF-8")  # LC_ALL wins
    assert system_locale() == "en-IE"
    monkeypatch.setenv("LC_ALL", "C.UTF-8")  # no country: skipped
    assert system_locale() == "en-GB"
    monkeypatch.delenv("LC_ALL")
    monkeypatch.delenv("LANG")
    assert system_locale() == "en-US"  # nothing to go on


async def test_weather_without_a_town_asks():
    env, calls = web_env()
    res = await call(env, "weather")
    assert not res.ok and "Settings" in res.say and calls == []


async def test_news_reads_headlines_and_is_untrusted():
    env, _ = web_env()
    res = await call(env, "news")
    assert res.ok and "MI6 chief warns of sabotage, from BBC." in res.say
    assert env[0].get("news").untrusted_output and env[0].get("read_webpage").untrusted_output
    assert not env[0].get("weather").untrusted_output


async def test_read_webpage_returns_text_for_the_model():
    from tests.tools.test_web import HTML

    env, _ = web_env(pages={"https://bbc.co.uk/news": HTML.encode()})
    res = await call(env, "read_webpage", {"url": "bbc dot co dot uk slash news"})
    assert res.ok and "council met on Monday" in res.data["text"] and res.data["title"] == "Big story | News"


async def test_read_webpage_failure_is_said():
    env, _ = web_env()
    res = await call(env, "read_webpage", {"url": "https://nowhere.example"})
    assert not res.ok and "didn't load" in res.say


def test_web_tools_are_safe_in_shipped_policy():
    from pathlib import Path

    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.policy import Policy, SafetyClass

    pol = Policy.from_config(load_config(SHIPPED_CONFIG).safety)
    for t in ("read_webpage", "news", "weather"):
        assert pol.class_of(t) is SafetyClass.SAFE


async def test_weather_for_a_home_with_county_and_country_finds_the_right_town():
    """The geocoder only knows the town's name: the county and country choose which Gainsborough."""
    from tests.tools.test_web import FORECAST, GAINS

    from jammyvoice.tools.web import WebError

    calls = []

    def fetch(url):
        calls.append(url)
        if "geocoding" in url:
            return url, "application/json", GAINS
        if "forecast" in url:
            return url, "application/json", FORECAST
        raise WebError("no")

    r = Registry()
    register_all(r, FakePlatform(), AppConfig(web={"home": "Gainsborough, Lincolnshire, England", "locale": "en-GB"}),
                 run=direct, fetch=fetch)
    res = await call((r, None), "weather")
    assert res.ok and "Gainsborough" in res.say
    geo = [c for c in calls if "geocoding" in c][0]
    assert "name=Gainsborough&" in geo and "Lincolnshire" not in geo  # only the town's name goes to the geocoder
    assert any("latitude=53.4" in c and "longitude=-0.77" in c for c in calls if "forecast" in c)
    await call((r, None), "weather", {"place": "gainsborough", "day": "tomorrow"})  # just the name: still the home one
    assert sum("geocoding" in c for c in calls) == 1
