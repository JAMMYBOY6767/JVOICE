"""Closing every app: each window gets a polite close (WM_CLOSE), so unsaved work still asks to save.
Never a kill. Jarvis itself, the hand camera's own window, the desktop shell and a keep list stay."""

import ctypes
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)

SHELL_CLASSES = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "windows.ui.core.corewindow",
                 "xamlexplorerhostislandwindow", "tooltips_class32", "nvcontainerwindowclass"}


@dataclass(frozen=True)
class AppWindow:
    hwnd: int
    title: str
    exe: str  # "notepad.exe"
    pid: int
    cls: str
    own: bool = False  # part of Jarvis itself


def choose(wins: list[AppWindow], keep: set[str], keep_pids: set[int]) -> list[AppWindow]:
    keep = {k.lower() for k in keep}
    out = []
    for x in wins:
        if (x.own or x.pid in keep_pids or x.pid == os.getpid() or x.exe.lower() in keep
                or x.cls.lower() in SHELL_CLASSES or not x.title.strip()):
            continue
        out.append(x)
    return out


def list_windows() -> list[AppWindow]:
    """Every real top-level app window that's showing (or minimised): visible, owner-less, titled, not hidden
    by Windows (other virtual desktops and suspended store apps are 'cloaked')."""
    import psutil
    import win32con
    import win32gui
    import win32process

    dwm = ctypes.WinDLL("dwmapi")
    found: list[AppWindow] = []
    cache: dict[int, tuple[str, bool]] = {}

    def who(pid: int) -> tuple[str, bool]:
        if pid not in cache:
            try:
                p = psutil.Process(pid)
                cmd = " ".join(p.cmdline()).lower()
                cache[pid] = (p.name(), "jammyvoice" in cmd or "jarvis" in p.name().lower())
            except (psutil.Error, OSError):
                cache[pid] = ("", True)  # can't tell what it is: leave it alone
        return cache[pid]

    def each(h, _):
        if not win32gui.IsWindowVisible(h) or win32gui.GetWindow(h, win32con.GW_OWNER):
            return True
        title = win32gui.GetWindowText(h)
        ex = win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE)
        if ex & win32con.WS_EX_TOOLWINDOW and not ex & win32con.WS_EX_APPWINDOW:
            return True
        cloaked = ctypes.c_int(0)
        dwm.DwmGetWindowAttribute(ctypes.c_void_p(h), 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
        if cloaked.value:
            return True
        pid = win32process.GetWindowThreadProcessId(h)[1]
        exe, own = who(pid)
        found.append(AppWindow(h, title, exe, pid, win32gui.GetClassName(h), own))
        return True

    win32gui.EnumWindows(each, None)
    return found


def post_close(hwnd: int) -> None:
    import win32con
    import win32gui

    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)


def close_all(keep: set[str], keep_pids: set[int], lister: Callable[[], list[AppWindow]] = list_windows,
              closer: Callable[[int], None] = post_close) -> list[str]:
    """Asks every chosen window to close. Returns the apps' names, each once, in the order found."""
    names: list[str] = []
    for x in choose(lister(), keep, keep_pids):
        try:
            closer(x.hwnd)
        except Exception:  # noqa: BLE001 -- one stubborn window mustn't stop the rest
            log.warning("couldn't ask a window to close", extra={"app": x.exe})
            continue
        name = x.exe.lower().removesuffix(".exe") or "an app"
        if name not in names:
            names.append(name)
    log.info("closed apps", extra={"count": len(names)})
    return names
