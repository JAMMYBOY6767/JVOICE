"""Windows: what is in front, the screen it is on, its browser address, and moving it.
Blocking calls; they run on the platform thread (COM is initialised there)."""

import ctypes
import os
import re
from ctypes import wintypes

_user32 = ctypes.windll.user32
_dwmapi = ctypes.windll.dwmapi

BROWSERS = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe",
                      "vivaldi.exe", "arc.exe", "jbrowser.exe", "chromium.exe", "librewolf.exe", "waterfox.exe",
                      "zen.exe", "floorp.exe", "yandex.exe", "thorium.exe"})
_SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
_URLISH = re.compile(r"^(?:[a-z][a-z0-9+.-]*://\S+|(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:[/?#]\S*)?)$", re.I)


def exe_of(hwnd: int) -> str:
    import psutil
    import win32process

    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return psutil.Process(pid).name().lower()
    except Exception:  # noqa: BLE001 -- gone, or protected
        return ""


def _pid_of(hwnd: int) -> int:
    import win32process

    return win32process.GetWindowThreadProcessId(hwnd)[1]


def foreground() -> dict:
    """The window you are using: hwnd, title, exe. Empty if it's the desktop or ours."""
    import win32gui

    h = _user32.GetForegroundWindow()
    if not h or win32gui.GetClassName(h) in _SHELL or _pid_of(h) == os.getpid():
        return {"hwnd": 0, "title": "", "exe": ""}
    return {"hwnd": int(h), "title": win32gui.GetWindowText(h), "exe": exe_of(h)}


# ---------- keys ----------
_VK_LCONTROL, _VK_V = 0xA2, 0x56


def paste() -> None:
    """Ctrl+V into the window in front. Left Ctrl: right Ctrl is push-to-talk."""
    from jammyvoice.tools.platform.windows import _INPUT, _KEYUP, _key

    events = [_key(vk=_VK_LCONTROL), _key(vk=_VK_V), _key(vk=_VK_V, flags=_KEYUP), _key(vk=_VK_LCONTROL, flags=_KEYUP)]
    arr = (_INPUT * len(events))(*events)
    if _user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT)) != len(events):
        raise OSError("Windows blocked the keystrokes (is an admin window in front?)")


# ---------- the screen in front ----------
def _monitor_rect(hwnd: int, work: bool = False) -> tuple[int, int, int, int]:
    import win32api
    import win32con

    mon = win32api.MonitorFromWindow(hwnd or None, win32con.MONITOR_DEFAULTTOPRIMARY)
    return win32api.GetMonitorInfo(mon)["Work" if work else "Monitor"]


def _grab():
    """The monitor with the window you are using, as a QImage. Never written to disk."""
    import win32con
    import win32gui
    import win32ui
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage

    left, top, right, bottom = _monitor_rect(foreground()["hwnd"])
    w, h = right - left, bottom - top
    desk = win32gui.GetDesktopWindow()
    hdc = win32gui.GetWindowDC(desk)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    try:
        bmp.CreateCompatibleBitmap(src, w, h)
        mem.SelectObject(bmp)
        mem.BitBlt((0, 0), (w, h), src, (left, top), win32con.SRCCOPY)
        img = QImage(bmp.GetBitmapBits(True), w, h, w * 4, QImage.Format.Format_RGB32).copy()
    finally:
        win32gui.DeleteObject(bmp.GetHandle())
        mem.DeleteDC()
        src.DeleteDC()
        win32gui.ReleaseDC(desk, hdc)
    return img


def screen_fingerprint(w: int = 64, h: int = 36) -> bytes:
    """A tiny grey copy of the screen, w*h bytes: only for telling whether it changed. Stays on this PC."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    img = _grab().scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    grey = img.convertToFormat(QImage.Format.Format_Grayscale8)
    row = grey.bytesPerLine()
    raw = bytes(grey.constBits())
    return b"".join(raw[y * row: y * row + w] for y in range(h))


def capture_screen(max_width: int = 1600, quality: int = 72) -> bytes:
    """The monitor with the window you are using, as JPEG bytes. Never written to disk."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt

    img = _grab()
    if img.width() > max_width:
        img = img.scaledToWidth(max_width, Qt.TransformationMode.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if not img.save(buf, "JPEG", quality):
        raise OSError("couldn't encode the screen")
    return bytes(buf.data())


# ---------- the browser's address ----------
_uia = None


def _automation():
    global _uia
    if _uia is None:
        import comtypes.client

        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation

        _uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
    return _uia


def _browser_windows() -> list[int]:
    import win32gui

    fg = _user32.GetForegroundWindow()
    found: list[int] = []

    def visit(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) and exe_of(h) in BROWSERS:
            found.append(h)
        return True

    win32gui.EnumWindows(visit, None)  # top of the stack first
    found.sort(key=lambda h: h != fg)  # the one in front, if it's a browser
    return found


def browser_url() -> str | None:
    """The address in the address bar of the browser you are using (or the last one
    you used). Read with UI Automation: no keys sent, the clipboard untouched."""
    from comtypes.gen.UIAutomationClient import (
        UIA_ControlTypePropertyId,
        UIA_EditControlTypeId,
        UIA_ValueValuePropertyId,
        TreeScope_Descendants,
    )

    uia = _automation()
    cond = uia.CreatePropertyCondition(UIA_ControlTypePropertyId, UIA_EditControlTypeId)
    for h in _browser_windows()[:3]:
        try:
            edits = uia.ElementFromHandle(h).FindAll(TreeScope_Descendants, cond)
        except Exception:  # noqa: BLE001
            continue
        for i in range(min(edits.Length, 8)):
            value = str(edits.GetElement(i).GetCurrentPropertyValue(UIA_ValueValuePropertyId) or "").strip()
            if _URLISH.match(value):
                return value
    return None


# ---------- moving windows ----------
class WindowError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _frame_margins(hwnd: int) -> tuple[int, int, int, int]:
    """The invisible resize border Windows 10/11 adds: without it, snapped windows show gaps."""
    import win32gui

    rect = wintypes.RECT()
    if _dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
        return 0, 0, 0, 0
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    return rect.left - l, rect.top - t, r - rect.right, b - rect.bottom


def _place(hwnd: int, x: int, y: int, w: int, h: int) -> None:
    import win32con

    ml, mt, mr, mb = _frame_margins(hwnd)
    ok = _user32.SetWindowPos(hwnd, 0, x - ml, y - mt, w + ml + mr, h + mt + mb,
                              win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
    if not ok:
        raise WindowError("Windows wouldn't let me move it (is it running as administrator?)")


def _monitors() -> list[tuple[int, int, int, int]]:
    import win32api

    return sorted((win32api.GetMonitorInfo(m[0])["Work"] for m in win32api.EnumDisplayMonitors()),
                  key=lambda r: (r[0], r[1]))


def window_action(hwnd: int, action: str) -> None:
    import win32con
    import win32gui

    if not hwnd or not win32gui.IsWindow(hwnd):
        raise WindowError("there's no window to move")
    if action == "minimize":
        win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        return
    if action == "maximize":
        win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
        return
    if action == "restore":
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        return
    was_max = bool(_user32.IsZoomed(hwnd))
    if was_max or win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)  # or it re-maximises over the new size
    if action in ("left", "right", "top", "bottom"):
        l, t, r, b = _monitor_rect(hwnd, work=True)
        w, h = r - l, b - t
        x, y, ww, hh = {"left": (l, t, w // 2, h), "right": (l + w // 2, t, w - w // 2, h),
                        "top": (l, t, w, h // 2), "bottom": (l, t + h // 2, w, h - h // 2)}[action]
        _place(hwnd, x, y, ww, hh)
    elif action == "next_screen":
        mons = _monitors()
        if len(mons) < 2:
            raise WindowError("there's only one screen")
        cur = _monitor_rect(hwnd, work=True)
        i = mons.index(cur) if cur in mons else 0
        nl, nt, nr, nb = mons[(i + 1) % len(mons)]
        cl, ct, cr, cb = cur
        wl, wt, wr, wb = win32gui.GetWindowRect(hwnd)
        sx, sy = (nr - nl) / max(1, cr - cl), (nb - nt) / max(1, cb - ct)  # same place, scaled
        _place(hwnd, nl + round((wl - cl) * sx), nt + round((wt - ct) * sy),
               max(200, round((wr - wl) * sx)), max(150, round((wb - wt) * sy)))
        if was_max:
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    else:
        raise WindowError(f"I don't know how to {action} a window")


def minimize_all() -> None:
    import win32com.client

    win32com.client.Dispatch("Shell.Application").MinimizeAll()
