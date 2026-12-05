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


def _exe_name(target: str) -> str:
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
        import psutil
        import win32con
        import win32gui
        import win32process

        want = _exe_name(target)
        found: list[int] = []

        def visit(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
                return True
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            try:
                if psutil.Process(pid).name().lower() == want:
                    found.append(hwnd)
                    return False
            except psutil.Error:
                pass
            return True

        try:
            win32gui.EnumWindows(visit, None)
        except Exception:  # EnumWindows raises when the callback stops early
            pass
        if not found:
            return False
        hwnd = found[0]
        try:
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            return True
        except Exception:
            log.info("focus refused by Windows", extra={"target": want})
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
