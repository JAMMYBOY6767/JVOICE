"""Windows 11 implementation. Every call here is blocking; the tools run them on
one dedicated thread (COM is initialised once for it)."""

import ctypes
import logging
import os
import shlex
import subprocess
import winreg
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

_VK = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
_KEYUP = 0x0002


def progid_exe(progid: str) -> str | None:
    r"""'JBrowser.URL' -> the exe in its shell\open\command (read-only registry lookup)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{progid}\shell\open\command") as k:
            cmd, _ = winreg.QueryValueEx(k, "")
    except OSError:
        return None
    parts = shlex.split(cmd, posix=False)
    return parts[0].strip('"') if parts else None


# Store-style apps: the alias starts a launcher, but the window belongs to another process
_REAL_EXE = {"calc.exe": "calculatorapp.exe", "wt.exe": "windowsterminal.exe", "ms-settings:": "systemsettings.exe"}
# never touch the desktop or taskbar (WM_CLOSE to Progman opens "Shut down Windows")
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def _exe_name(target: str) -> str:
    if target.lower() in _REAL_EXE:
        return _REAL_EXE[target.lower()]
    exe = progid_exe(target) if target.endswith(".URL") else target
    return Path(exe or target).name.lower()


class WindowsPlatform:
    def __init__(self) -> None:
        self._vol = None

    # COM objects belong to the thread that made them: create lazily on the tool thread
    def _endpoint(self):
        if self._vol is None:
            from pycaw.pycaw import AudioUtilities

            self._vol = AudioUtilities.GetSpeakers().EndpointVolume
        return self._vol

    def now(self) -> datetime:
        return datetime.now().astimezone()

    def volume_get(self) -> int:
        return round(self._endpoint().GetMasterVolumeLevelScalar() * 100)

    def volume_set(self, level: int) -> int:
        level = max(0, min(100, level))
        v = self._endpoint()
        v.SetMasterVolumeLevelScalar(level / 100, None)
        if level > 0 and v.GetMute():
            v.SetMute(0, None)  # "volume 40" while muted should be audible
        return self.volume_get()

    def mute(self, on: bool | None) -> bool:
        v = self._endpoint()
        new = (not v.GetMute()) if on is None else on
        v.SetMute(1 if new else 0, None)
        return bool(v.GetMute())

    def media_key(self, action: str) -> None:
        import win32api

        vk = _VK[action]
        win32api.keybd_event(vk, 0, 0, 0)
        win32api.keybd_event(vk, 0, _KEYUP, 0)

    def launch(self, target: str) -> None:
        """Alias target: an exe, a URI ('ms-settings:'), a path, or a ProgId ('JBrowser.URL')."""
        if target.endswith(".URL"):
            exe = progid_exe(target)
            if not exe:
                raise FileNotFoundError(f"no program registered for {target}")
            subprocess.Popen([exe], close_fds=True)  # argv list, never a shell
            return
        os.startfile(target)  # noqa: S606 - target comes from the user's own alias config

    def focus(self, target: str) -> bool:
        import win32con
        import win32gui

        found = self._windows_of(target)
        if not found:
            return False
        hwnd = found[0]
        try:
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            return True
        except Exception:
            log.info("focus refused by Windows", extra={"target": _exe_name(target)})
            return False

    def system_info(self, fields: list[str]) -> dict:
        import psutil

        out: dict = {}
        if "cpu" in fields:
            out["cpu_percent"] = psutil.cpu_percent(interval=0.2)
        if "ram" in fields:
            vm = psutil.virtual_memory()
            out["ram_percent"], out["ram_total_gb"] = vm.percent, round(vm.total / 2**30, 1)
        if "disk" in fields:
            du = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
            out["disk_percent"], out["disk_free_gb"] = du.percent, round(du.free / 2**30, 1)
        if "battery" in fields:
            b = psutil.sensors_battery()
            if b is None:
                out["battery"] = "not available"
            else:
                out["battery_percent"], out["plugged_in"] = round(b.percent), bool(b.power_plugged)
                if not b.power_plugged and b.secsleft not in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED):
                    out["battery_minutes_left"] = int(b.secsleft // 60)
        if "temps" in fields:
            out["temps"] = self._temps()
        if "gpu" in fields:
            out["gpu"] = "not available on this machine"
        return out

    @staticmethod
    def _temps():
        try:
            import win32com.client

            zones = win32com.client.GetObject(r"winmgmts:root\wmi").InstancesOf("MSAcpi_ThermalZoneTemperature")
            c = [round(z.CurrentTemperature / 10 - 273.15) for z in zones]
            return {"celsius": c} if c else "not available"
        except Exception:
            return "not available"  # needs admin on most machines

    def lock(self) -> None:
        if not ctypes.windll.user32.LockWorkStation():
            raise OSError("LockWorkStation failed")

    def list_apps(self) -> list:
        """Everything in Start > All apps: desktop programs and Store apps alike."""
        import win32com.client

        from jammyvoice.tools.apps import App

        from jammyvoice.tools.apps import desktop_apps, key

        items = win32com.client.Dispatch("Shell.Application").NameSpace("shell:AppsFolder").Items()
        apps = [App(str(i.Name), str(i.Path)) for i in items if i.Name and i.Path]
        # plus launchers that only live on the Desktop (OderSo Launcher.exe in Desktop\APPS)
        shell = win32com.client.Dispatch("WScript.Shell")

        def target(lnk: str) -> str | None:
            try:
                return str(shell.CreateShortcut(lnk).TargetPath) or None
            except Exception:  # noqa: BLE001 -- a broken shortcut is skipped
                return None

        have = {key(a.name) for a in apps}
        desktops = [Path(os.environ.get("USERPROFILE", "")) / "Desktop", Path(os.environ.get("PUBLIC", "")) / "Desktop"]
        try:
            extra = desktop_apps(desktops, target)
        except OSError:
            extra = []
        return apps + [a for a in extra if key(a.name) not in have]

    # ---------- phase 5 ----------
    @staticmethod
    def _windows_of(target: str) -> list[int]:
        """Visible, titled top-level app windows owned by the target's exe. Store apps
        live inside ApplicationFrameHost, so their child windows are checked too."""
        import psutil
        import win32gui
        import win32process

        want = _exe_name(target)
        found: list[int] = []

        def owner(hwnd) -> str:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            try:
                return psutil.Process(pid).name().lower()
            except psutil.Error:
                return ""

        def visit(hwnd, _):
            if (not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd)
                    or win32gui.GetClassName(hwnd) in _SHELL_CLASSES):
                return True
            name = owner(hwnd)
            if name == want:
                found.append(hwnd)
            elif name == "applicationframehost.exe":
                kids: list[int] = []
                win32gui.EnumChildWindows(hwnd, lambda c, _: kids.append(c) or True, None)
                if any(owner(c) == want for c in kids):
                    found.append(hwnd)
            return True

        win32gui.EnumWindows(visit, None)
        return found

    def close(self, target: str) -> int:
        """Ask the app's windows to close (WM_CLOSE): it may prompt to save. Never a kill."""
        import win32con
        import win32gui

        hwnds = self._windows_of(target)
        for h in hwnds:
            win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
        return len(hwnds)

    def screenshot(self, path: Path) -> Path:
        """All monitors, saved as PNG. GDI capture; Qt's QImage does the encoding."""
        import win32con
        import win32gui
        import win32ui
        from PySide6.QtGui import QImage

        left, top = ctypes.windll.user32.GetSystemMetrics(76), ctypes.windll.user32.GetSystemMetrics(77)
        w, h = ctypes.windll.user32.GetSystemMetrics(78), ctypes.windll.user32.GetSystemMetrics(79)
        desk = win32gui.GetDesktopWindow()
        hdc = win32gui.GetWindowDC(desk)
        src = win32ui.CreateDCFromHandle(hdc)
        mem = src.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        try:
            bmp.CreateCompatibleBitmap(src, w, h)
            mem.SelectObject(bmp)
            mem.BitBlt((0, 0), (w, h), src, (left, top), win32con.SRCCOPY)
            bits = bmp.GetBitmapBits(True)
            img = QImage(bits, w, h, w * 4, QImage.Format.Format_RGB32).copy()
        finally:
            win32gui.DeleteObject(bmp.GetHandle())
            mem.DeleteDC()
            src.DeleteDC()
            win32gui.ReleaseDC(desk, hdc)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not img.save(str(path), "PNG"):
            raise OSError("couldn't save the screenshot")
        return path

    @staticmethod
    def _open_clipboard():
        import time as _t

        import win32clipboard

        for _ in range(10):  # another app may hold it for a moment
            try:
                win32clipboard.OpenClipboard()
                return win32clipboard
            except Exception:
                _t.sleep(0.05)
        raise OSError("the clipboard is busy")

    def clipboard_get(self) -> str:
        cb = self._open_clipboard()
        try:
            if not cb.IsClipboardFormatAvailable(cb.CF_UNICODETEXT):
                return ""
            return cb.GetClipboardData(cb.CF_UNICODETEXT) or ""
        finally:
            cb.CloseClipboard()

    def clipboard_set(self, text: str) -> None:
        cb = self._open_clipboard()
        try:
            cb.EmptyClipboard()
            cb.SetClipboardData(cb.CF_UNICODETEXT, text)
        finally:
            cb.CloseClipboard()

    def type_text(self, text: str) -> None:
        """Unicode keystrokes into whatever window has focus (SendInput)."""
        _send_unicode(text)

    # ---------- what's in front, the screen, windows ----------
    def foreground(self) -> dict:
        from jammyvoice.tools.platform import windows_ui

        return windows_ui.foreground()

    def paste(self) -> None:
        from jammyvoice.tools.platform import windows_ui

        windows_ui.paste()

    def capture_screen(self) -> bytes:
        from jammyvoice.tools.platform import windows_ui

        return windows_ui.capture_screen()

    def screen_fingerprint(self) -> bytes:
        from jammyvoice.tools.platform import windows_ui

        return windows_ui.screen_fingerprint()

    def browser_url(self) -> str | None:
        from jammyvoice.tools.platform import windows_ui

        return windows_ui.browser_url()

    def window_action(self, target: str | None, action: str) -> str:
        """Move the window you're using (or the named app's). Returns its title."""
        import win32gui

        from jammyvoice.tools.platform import windows_ui

        if action == "minimize_all":
            windows_ui.minimize_all()
            return ""
        hwnd = (self._windows_of(target) or [0])[0] if target else windows_ui.foreground()["hwnd"]
        windows_ui.window_action(hwnd, action)
        return win32gui.GetWindowText(hwnd)

    def run(self, argv: list[str], timeout: float = 15) -> tuple[int, str]:
        """An argv list, never a shell. Output is the console's OEM code page."""
        p = subprocess.run(  # noqa: S603 -- argv checked by the safety gate
            argv, shell=False, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
            encoding="oem", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")


# ---------- SendInput ----------
class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):  # only here so the union has the right size
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]


_INPUT_KEYBOARD, _KEYEVENTF_UNICODE, _VK_RETURN, _VK_LSHIFT = 1, 0x0004, 0x0D, 0xA0


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    return _INPUT(_INPUT_KEYBOARD, _INPUTUNION(ki=_KEYBDINPUT(vk, scan, flags, 0, 0)))


def _send_unicode(text: str) -> None:
    events: list[_INPUT] = []
    for ch in text.replace("\r\n", "\n"):
        if ch == "\n":
            # Shift+Enter: a new line, without sending a chat message
            events += [_key(vk=_VK_LSHIFT), _key(vk=_VK_RETURN), _key(vk=_VK_RETURN, flags=_KEYUP),
                       _key(vk=_VK_LSHIFT, flags=_KEYUP)]
            continue
        data = ch.encode("utf-16-le")
        for i in range(0, len(data), 2):  # surrogate pairs: two units
            unit = int.from_bytes(data[i:i + 2], "little")
            events += [_key(scan=unit, flags=_KEYEVENTF_UNICODE), _key(scan=unit, flags=_KEYEVENTF_UNICODE | _KEYUP)]
    arr = (_INPUT * len(events))(*events)
    sent = ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))
    if sent != len(events):
        raise OSError("Windows blocked the keystrokes (is an admin window in front?)")
