"""Server mode: JARVIS on a headless Debian box, phones only (core/headless.py, `python -m jammyvoice --server`)."""

import asyncio
import subprocess
import sys
from pathlib import Path

import numpy as np
from pydantic import SecretStr

from jammyvoice.api.phones import Phones
from jammyvoice.api.server import LocalApi
from jammyvoice.config.loader import Secrets, load_config
from jammyvoice.config.schema import AppConfig
from jammyvoice.core.events import EventBus
from jammyvoice.core.headless import (SERVER_TOOLS, NotOnServer, NullMic, NullPlayer, NullWake, ServerPlatform,
                                      server_tool)
from jammyvoice.core.orchestrator import Assistant
from jammyvoice.pair import get_code
from tests.core.test_orchestrator import SHIPPED_CONFIG, FakeClient, FakeSTT, FakeTTS, until
from tests.test_api import TOKEN, free_port

ROOT = Path(__file__).resolve().parents[2]


def server_assistant(root):
    cfg = AppConfig(safety=load_config(SHIPPED_CONFIG).safety.model_dump())
    secrets = Secrets(nvidia_api_key=SecretStr("k"), nvidia_model="m", api_token=SecretStr(TOKEN))
    a = Assistant(cfg, secrets, EventBus(), root, server=True, stt=FakeSTT(), tts=FakeTTS(), client=FakeClient(),
                  platform=ServerPlatform(), mic=NullMic(), player=NullPlayer(), wake=NullWake())
    a._loop = asyncio.get_running_loop()
    a._ack = [np.zeros(160, np.int16)]
    return a


async def test_only_tools_that_work_without_the_desktop_are_there(tmp_path):
    a = server_assistant(tmp_path)
    names = set(a.registry.names())
    assert names and all(server_tool(n) for n in names)
    for want in ("web_search", "weather", "news", "remember", "recall", "pair_phone", "phone_open_music"):
        assert want in names
    for gone in ("open_app", "volume_set", "spotify_play", "look_at_screen", "power", "run_command", "create_file",
                 "hand_control", "holodeck", "timer_set", "updates_pause", "tutorial_start"):
        assert gone not in names
    assert a.spotify is None and a.spotify_link is None and a.vision is None
    assert a.scheduler is None and a.proactive is None


async def test_a_desktop_assistant_is_unchanged(tmp_path):
    from tests.core.test_orchestrator import make

    names = set(make().registry.names())
    assert {"open_app", "volume_set", "look_at_screen"} <= names
    assert not SERVER_TOOLS - names - {"remember", "recall", "forget"}  # memory needs a data folder


def test_the_server_platform_refuses_desktop_actions():
    p = ServerPlatform()
    assert p.list_apps() == [] and p.now()
    try:
        p.volume_set(40)
    except NotOnServer as e:
        assert "volume_set" in str(e)
    else:
        raise AssertionError("expected NotOnServer")


async def test_the_null_player_drains_the_speech_and_says_when_it_started():
    started = []

    async def chunks():
        for _ in range(3):
            yield np.zeros(10, np.int16)

    assert await NullPlayer().play(chunks(), 24000, on_first_audio=lambda: started.append(1))
    assert started == [1] and NullMic().level() == 0.0 and NullWake().score(None) == 0.0


async def test_pairing_without_a_screen_prints_a_code_that_the_phone_can_use(tmp_path):
    a = server_assistant(tmp_path)
    a.phones = Phones(tmp_path / "phones.json")
    a.bus.bind(asyncio.get_running_loop())
    api = LocalApi(a.bus, TOKEN, status=a.status, command=lambda t: a.submit_text(t, origin="api"),
                   stop=lambda: None, port=free_port(), phones=a.phones, answer=a.resolve_confirm)
    await api.start()
    try:
        code = await get_code(api.port, TOKEN, timeout=10)
        assert len(code) == 6 and code.isdigit()
        assert a.phones.redeem(code, "phone") is not None  # the code really is the live one
        await until(lambda: a._turn_id is None, 5)
    finally:
        await api.aclose()


async def test_pairing_says_plainly_when_jarvis_is_not_running():
    from jammyvoice.pair import PairError

    try:
        await get_code(free_port(), TOKEN, timeout=5)
    except PairError as e:
        assert "isn't running" in str(e)
    else:
        raise AssertionError("expected PairError")


LINUX = r'''
import asyncio, ctypes, importlib.abc, sys, tempfile
from pathlib import Path

WINDOWS_ONLY = ("win32api", "win32con", "win32gui", "win32process", "win32clipboard", "win32com", "pywintypes",
                "pythoncom", "pycaw", "comtypes", "winreg", "keyboard", "PySide6", "mediapipe")

class NoWindows(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in WINDOWS_ONLY:
            raise ImportError(f"{name} doesn't exist on Linux")

sys.meta_path.insert(0, NoWindows())
for attr in ("windll", "WinDLL", "oledll", "OleDLL"):
    if hasattr(ctypes, attr):
        delattr(ctypes, attr)

import jammyvoice.__main__, jammyvoice.pair
from tests.core.test_server_mode import server_assistant

async def main():
    with tempfile.TemporaryDirectory() as d:
        a = server_assistant(Path(d))
        await a.start()
        await a.aclose()
        print("TOOLS", len(a.registry.names()))

asyncio.run(main())
'''


def test_server_mode_starts_with_every_windows_only_module_missing():
    """As close to Debian as this PC gets: the Windows-only packages and ctypes' Windows DLL loaders gone."""
    r = subprocess.run([sys.executable, "-c", LINUX], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "TOOLS " in r.stdout
