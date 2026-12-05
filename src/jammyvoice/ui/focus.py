"""Keyboard focus for the text box. The overlay never takes focus (it would steal it
from the app you are using), so typing happens in a separate small window, and the
app you were in gets focus back before your request runs: "type hello" must land
there, not in JammyVoice."""

import ctypes

_user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None
_kernel32 = ctypes.windll.kernel32 if hasattr(ctypes, "windll") else None


def foreground() -> int:
    return int(_user32.GetForegroundWindow() or 0) if _user32 else 0


def take_focus(hwnd: int) -> None:
    """Bring our window to the front. A hotkey goes to the keyboard hook, not to us, so
    Windows would refuse a plain SetForegroundWindow; joining the foreground thread's
    input for a moment is the accepted way round that."""
    if not _user32 or not hwnd:
        return
    fg = _user32.GetForegroundWindow()
    fg_thread = _user32.GetWindowThreadProcessId(fg, None) if fg else 0
    me = _kernel32.GetCurrentThreadId()
    attached = bool(fg_thread and fg_thread != me and _user32.AttachThreadInput(me, fg_thread, True))
    try:
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            _user32.AttachThreadInput(me, fg_thread, False)


def give_back(hwnd: int) -> None:
    """Return focus to the app that had it (we are in front, so Windows allows this)."""
    if _user32 and hwnd and _user32.IsWindow(hwnd):
        _user32.SetForegroundWindow(hwnd)
