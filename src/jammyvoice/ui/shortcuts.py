"""Windows shortcuts: Start menu, desktop, and (only if you turn it on) start with Windows.

There is one app, "Jarvis". Its shortcuts open Jarvis.exe (launcher/build.ps1) when it has been built,
otherwise the project's own pythonw.exe (no console window) with `-m jammyvoice`, in the project folder.
Until December 2026 there were two entries, "JammyVoice" and "Jarvis": tidy() turns those into one.
"""

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

APP_ID = "Jammy.JarvisApp"  # groups the taskbar/notifications under our icon, not "Python"
NAME, OLD_NAME = "Jarvis", "JammyVoice"
ROOT = Path(__file__).resolve().parents[3]
ICON = ROOT / "assets" / "jarvis.ico"
EXE = ROOT / "Jarvis.exe"


def _programs_dir() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _startup_dir() -> Path:
    return _programs_dir() / "Startup"


def _desktop_dir() -> Path:
    import win32com.client

    return Path(win32com.client.Dispatch("WScript.Shell").SpecialFolders("Desktop"))  # OneDrive-aware


def locations(name: str = NAME) -> dict[str, Path]:
    return {
        "start_menu": _programs_dir() / f"{name}.lnk",
        "desktop": _desktop_dir() / f"{name}.lnk",
        "startup": _startup_dir() / f"{name}.lnk",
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
    if EXE.exists() and not extra_args:
        lnk.TargetPath, lnk.Arguments = str(EXE), ""
    else:
        lnk.TargetPath, lnk.Arguments = str(pythonw()), f"-m jammyvoice {extra_args}".strip()
    lnk.WorkingDirectory = str(ROOT)
    lnk.IconLocation = f"{ICON},0"
    lnk.Description = "Jarvis: your voice assistant"
    lnk.Save()
    _stamp_app_id(path)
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
    return locations()["startup"].exists() or _is_ours(locations(OLD_NAME)["startup"])


def set_startup(on: bool) -> None:
    if on:
        make_shortcut(locations()["startup"], "--startup")
    else:
        remove(locations()["startup"])
    old = locations(OLD_NAME)["startup"]
    if _is_ours(old):
        remove(old)
    log.info("start with windows", extra={"on": on})


def _points_at(path: Path) -> tuple[str, str]:
    """A shortcut's target and arguments."""
    import win32com.client

    lnk = win32com.client.Dispatch("WScript.Shell").CreateShortCut(str(path))
    return str(lnk.TargetPath), str(lnk.Arguments)


def _is_ours(path: Path) -> bool:
    """A shortcut this project made: it runs our module (or our exe) from this folder, nothing else."""
    if not path.exists():
        return False
    target, args = _points_at(path)
    here = Path(target).is_relative_to(ROOT)
    return here and (args.strip().startswith("-m jammyvoice") or Path(target) == EXE)


def tidy() -> list[str]:
    """One app, one shortcut in each place: the old JammyVoice entries become Jarvis ones, and start with
    Windows stays as it was. Only shortcuts this project made are touched."""
    did = []
    new, old = locations(), locations(OLD_NAME)
    for where in ("start_menu", "desktop", "startup"):
        if _is_ours(old[where]):
            if not new[where].exists():
                make_shortcut(new[where], "--startup" if where == "startup" else "")
            remove(old[where])
            did.append(where)
    if _is_ours(new["start_menu"]) and "jammyvoice.hub" in _points_at(new["start_menu"])[1]:
        make_shortcut(new["start_menu"])
        did.append("start_menu")
    if did:
        log.info("tidied shortcuts", extra={"where": did})
    return did
