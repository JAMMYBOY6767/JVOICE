"""Windows shortcuts: Start menu, desktop, and (only if you turn it on) start with Windows.

Every shortcut starts the project's own pythonw.exe (no console window) with
`-m jammyvoice`, in the project folder, with the dial icon.
"""

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

APP_ID = "Jammy.JammyVoice"  # groups the taskbar/notifications under our icon, not "Python"
NAME = "JammyVoice"
ROOT = Path(__file__).resolve().parents[3]
ICON = ROOT / "assets" / "jammyvoice.ico"


def _programs_dir() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _startup_dir() -> Path:
    return _programs_dir() / "Startup"


def _desktop_dir() -> Path:
    import win32com.client

    return Path(win32com.client.Dispatch("WScript.Shell").SpecialFolders("Desktop"))  # OneDrive-aware


def locations() -> dict[str, Path]:
    return {
        "start_menu": _programs_dir() / f"{NAME}.lnk",
        "desktop": _desktop_dir() / f"{NAME}.lnk",
        "startup": _startup_dir() / f"{NAME}.lnk",
    }


def pythonw() -> Path:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return w if w.exists() else exe


def set_process_app_id() -> None:
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:  # cosmetic only
        log.debug("couldn't set app id", exc_info=True)


def make_shortcut(path: Path, extra_args: str = "") -> Path:
    import win32com.client

    if not ICON.exists():
        from jammyvoice.ui.icon import write_ico

        write_ico(ICON)
    path.parent.mkdir(parents=True, exist_ok=True)
    lnk = win32com.client.Dispatch("WScript.Shell").CreateShortCut(str(path))
    lnk.TargetPath = str(pythonw())
    lnk.Arguments = f"-m jammyvoice {extra_args}".strip()
    lnk.WorkingDirectory = str(ROOT)
    lnk.IconLocation = f"{ICON},0"
    lnk.Description = "JammyVoice: your voice assistant"
    lnk.Save()
    _stamp_app_id(path)
    return path


HUB_ICON = ROOT / "assets" / "jarvis-app.ico"
HUB_APP_ID = "Jammy.JarvisApp"


def make_hub_shortcut(path: Path | None = None) -> Path:
    """The desktop app's own Start menu entry, "Jarvis", with the cyan dial."""
    import win32com.client

    path = path or _programs_dir() / "Jarvis.lnk"
    if not HUB_ICON.exists():
        from jammyvoice.ui.icon import write_ico

        write_ico(HUB_ICON, accent="#4FD8FF")
    path.parent.mkdir(parents=True, exist_ok=True)
    lnk = win32com.client.Dispatch("WScript.Shell").CreateShortCut(str(path))
    exe = ROOT / "Jarvis.exe"  # launcheruild.ps1: starts Jarvis too if it isn't running
    if exe.exists():
        lnk.TargetPath, lnk.Arguments = str(exe), ""
    else:
        lnk.TargetPath, lnk.Arguments = str(pythonw()), "-m jammyvoice.hub"
    lnk.WorkingDirectory = str(ROOT)
    lnk.IconLocation = f"{HUB_ICON},0"
    lnk.Description = "Jarvis: the desktop app for your voice assistant"
    lnk.Save()
    _stamp_app_id(path, HUB_APP_ID)
    return path


def _stamp_app_id(path: Path, app_id: str = APP_ID) -> None:
    """Give the shortcut our AppUserModelID so Windows ties the running app to it."""
    try:
        import pythoncom
        from win32com.propsys import propsys, pscon

        store = propsys.SHGetPropertyStoreFromParsingName(str(path), None, 2, propsys.IID_IPropertyStore)  # 2 = READWRITE
        store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(app_id, pythoncom.VT_LPWSTR))
        store.Commit()
    except Exception:  # cosmetic only: the shortcut still works
        log.debug("couldn't stamp app id on shortcut", exc_info=True)


def remove(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


def startup_enabled() -> bool:
    return locations()["startup"].exists()


def set_startup(on: bool) -> None:
    if on:
        make_shortcut(locations()["startup"], "--startup")
    else:
        remove(locations()["startup"])
    log.info("start with windows", extra={"on": on})
