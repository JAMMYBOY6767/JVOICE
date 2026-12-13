"""The Holodeck's window: the default Chromium browser (Edge, Brave, Chrome...) in app mode with its own profile (never the user's browsing profile).

Full screen, or Hybrid: a floating, always-on-top window over the right 45% of the screen.
"""

import ctypes
import logging
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from jammyvoice.holodeck import HoloError

log = logging.getLogger(__name__)

TITLE = "JARVIS Holodeck"  # the page's <title>; the window is found by it
HYBRID_SHARE = 0.45


BROWSERS = [  # Chromium browsers: all take --app, --user-data-dir and --start-fullscreen
    ("msedge.exe", [("ProgramFiles(x86)", r"Microsoft\Edge\Application"), ("ProgramFiles", r"Microsoft\Edge\Application")]),
    ("brave.exe", [("LOCALAPPDATA", r"BraveSoftware\Brave-Browser\Application"),
                   ("ProgramFiles", r"BraveSoftware\Brave-Browser\Application")]),
    ("chrome.exe", [("ProgramFiles", r"Google\Chrome\Application"), ("ProgramFiles(x86)", r"Google\Chrome\Application"),
                    ("LOCALAPPDATA", r"Google\Chrome\Application")]),
    ("vivaldi.exe", [("LOCALAPPDATA", r"Vivaldi\Application"), ("ProgramFiles", r"Vivaldi\Application")]),
]


def _app_path(exe: str) -> Path | None:
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                p = Path(winreg.QueryValue(k, None).strip('"'))
                if p.is_file():
                    return p
        except OSError:
            pass
    return None


def default_browser() -> Path | None:
    """The program Windows opens web links with, when it is a Chromium browser (the only kind that does --app)."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"SOFTWARE\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as k:
            prog = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog}\shell\open\command") as k:
            cmd = winreg.QueryValue(k, None)
    except (ImportError, OSError):
        return None
    return browser_from_command(cmd)


def browser_from_command(cmd: str) -> Path | None:
    """'"C:\\...\\brave.exe" --single-argument %1' -> that exe, if it is one of the Chromium browsers we know."""
    cmd = cmd.strip()
    exe = cmd[1:cmd.index('"', 1)] if cmd.startswith('"') and '"' in cmd[1:] else cmd.split(" ")[0]
    p = Path(exe)
    if p.name.lower() in {b[0] for b in BROWSERS} and p.is_file():
        return p
    return None


def find_browser() -> Path | None:
    """The user's own default browser if it is a Chromium one, else the first of Edge, Brave, Chrome, Vivaldi installed."""
    d = default_browser()
    if d is not None:
        return d
    for exe, places in BROWSERS:
        p = _app_path(exe)
        if p is not None:
            return p
        for env, sub in places:
            base = os.environ.get(env)
            if base and (Path(base) / sub / exe).is_file():
                return Path(base) / sub / exe
    return None


class Win32:
    """The few window calls the Holodeck needs."""

    def __init__(self) -> None:
        self.u = ctypes.WinDLL("user32")

    def find(self, title: str) -> int | None:
        import win32gui

        found: list[int] = []

        def each(h, _):
            if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h).startswith(title):
                found.append(h)
            return True

        win32gui.EnumWindows(each, None)
        return found[0] if found else None

    def work_area(self) -> tuple[int, int, int, int]:
        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]

        r = RECT()
        self.u.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA
        return r.l, r.t, r.r - r.l, r.b - r.t

    def place(self, hwnd: int, x: int, y: int, w: int, h: int, topmost: bool) -> None:
        self.u.ShowWindow(ctypes.c_void_p(hwnd), 9)  # SW_RESTORE
        after = ctypes.c_void_p(-1 if topmost else -2)  # HWND_TOPMOST / HWND_NOTOPMOST
        self.u.SetWindowPos(ctypes.c_void_p(hwnd), after, x, y, w, h, 0x0040)  # SWP_SHOWWINDOW

    def close(self, hwnd: int) -> None:
        self.u.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)  # WM_CLOSE

    def alive(self, hwnd: int) -> bool:
        return bool(self.u.IsWindow(ctypes.c_void_p(hwnd)))

    def pid(self, hwnd: int) -> int:
        out = ctypes.c_ulong(0)
        self.u.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(out))
        return out.value


class BrowserWindow:
    def __init__(self, profile_dir: Path, edge: Path | None = None, run: Callable = subprocess.Popen,
                 wins=None, wait_s: float = 8.0, title: str = TITLE):
        self.profile = Path(profile_dir)
        self.title = title  # the page's <title>; the window is found by it
        self.edge = edge
        self._run, self._wins, self._wait = run, wins, wait_s
        self.hwnd: int | None = None
        self.mode: Literal["full", "hybrid"] = "full"

    @property
    def wins(self):
        if self._wins is None:
            self._wins = Win32()
        return self._wins

    def open(self, url: str, mode: Literal["full", "hybrid"]) -> None:
        """Blocking (waits up to wait_s for the window)."""
        edge = self.edge or find_browser()
        if edge is None:
            raise HoloError("I need Edge, Brave or Chrome to open the Holodeck, and none is installed")
        if self.is_open():
            self.close()
            time.sleep(0.5)
        self.profile.mkdir(parents=True, exist_ok=True)
        args = [str(edge), f"--app={url}", f"--user-data-dir={self.profile}", "--no-first-run",
                "--no-default-browser-check", "--disable-features=Translate"]
        if mode == "full":
            args.append("--start-fullscreen")
        self._run(args, cwd=str(self.profile))  # noqa: S603 -- Edge, fixed arguments
        self.mode = mode
        deadline = time.monotonic() + self._wait
        while time.monotonic() < deadline:
            self.hwnd = self.wins.find(self.title)
            if self.hwnd is not None:
                break
            time.sleep(0.1)
        if self.hwnd is None:
            log.warning("holodeck window didn't appear")
            return
        if mode == "hybrid":
            x, y, w, h = self.wins.work_area()
            ww = round(w * HYBRID_SHARE)
            self.wins.place(self.hwnd, x + w - ww, y, ww, h, True)

    def close(self) -> None:
        if self.hwnd is not None and self.wins.alive(self.hwnd):
            self.wins.close(self.hwnd)
        self.hwnd = None

    def is_open(self) -> bool:
        if self.hwnd is not None and not self.wins.alive(self.hwnd):
            self.hwnd = None
        return self.hwnd is not None

    def pids(self) -> set[int]:
        return {self.wins.pid(self.hwnd)} if self.is_open() else set()
