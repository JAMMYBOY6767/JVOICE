"""Windows: the buttons, links and boxes of the window in front, and pressing one.

Adapted from Opensky (app/controls/windows-helper.cs), Copyright (c) 2026 Saad Kamal and Opensky contributors,
MIT License: see licenses/opensky.txt. Translated to Python, with text boxes added.

Windows UI Automation says what's there, so no picture leaves this PC. An app that doesn't answer can block a
call for good, so everything runs on a thread of its own that is replaced when it hangs."""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass, field

log = logging.getLogger(__name__)
_user32 = ctypes.windll.user32
_user32.WindowFromPoint.argtypes = [wintypes.POINT]
_user32.WindowFromPoint.restype = wintypes.HWND
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
_user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p

READ_S = 5.0
PRESS_S = 2.0  # an app may only answer a press once the dialog it opened has closed
MAX_CONTROLS = 600


class ControlsError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class Control:
    role: str
    name: str
    x: int
    y: int
    w: int
    h: int
    element: object = field(default=None, repr=False, compare=False)

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2


@dataclass
class View:
    hwnd: int
    exe: str
    title: str
    controls: list[Control]
    rect: tuple[int, int, int, int]  # the part of the window that's on its screen: left, top, right, bottom


class _Worker:
    """One long-lived thread for UI Automation. Given up on, and replaced, when an app never answers."""

    def __init__(self) -> None:
        self._q: queue.Queue | None = None
        self._lock = threading.Lock()

    def _loop(self, q: queue.Queue) -> None:
        import comtypes

        _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels, whatever the display scaling
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        while (job := q.get()) is not None:
            fn, args, box, done = job
            try:
                box.append((True, fn(*args)))
            except Exception as e:  # noqa: BLE001 -- handed to the caller
                box.append((False, e))
            done.set()

    def __call__(self, fn: Callable, *args, timeout: float = READ_S):
        import comtypes  # noqa: F401 -- its first import picks the importing thread's COM mode, so not on the new thread

        with self._lock:
            if self._q is None:
                self._q = queue.Queue()
                threading.Thread(target=self._loop, args=(self._q,), name="jv-controls", daemon=True).start()
            q = self._q
        box, done = [], threading.Event()
        q.put((fn, args, box, done))
        if not done.wait(timeout):
            with self._lock:
                if self._q is q:
                    self._q = None
                    q.put(None)
            raise TimeoutError
        ok, value = box[0]
        if ok:
            return value
        raise value


_work = _Worker()
_uia = _cond = _cache = None


def _setup():
    global _uia, _cond, _cache
    if _uia is not None:
        return
    import comtypes.client

    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U

    u = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
    kinds = None
    for k in _roles(U):
        c = u.CreatePropertyCondition(U.UIA_ControlTypePropertyId, k)
        kinds = c if kinds is None else u.CreateOrCondition(kinds, c)
    cond = kinds
    for prop, want in ((U.UIA_IsEnabledPropertyId, True), (U.UIA_IsOffscreenPropertyId, False),
                       (U.UIA_IsPasswordPropertyId, False)):  # a password box is never even listed
        cond = u.CreateAndCondition(cond, u.CreatePropertyCondition(prop, want))
    cache = u.CreateCacheRequest()
    for prop in (U.UIA_NamePropertyId, U.UIA_ControlTypePropertyId, U.UIA_BoundingRectanglePropertyId,
                 U.UIA_IsInvokePatternAvailablePropertyId, U.UIA_IsSelectionItemPatternAvailablePropertyId):
        cache.AddProperty(prop)
    _cond, _cache, _uia = cond, cache, u


def _roles(U) -> dict[int, str]:  # noqa: N803
    return {U.UIA_ButtonControlTypeId: "button", U.UIA_SplitButtonControlTypeId: "button",
            U.UIA_HyperlinkControlTypeId: "link", U.UIA_CheckBoxControlTypeId: "checkbox",
            U.UIA_TabItemControlTypeId: "tab", U.UIA_RadioButtonControlTypeId: "radio",
            U.UIA_MenuItemControlTypeId: "menu", U.UIA_ListItemControlTypeId: "item",
            U.UIA_TreeItemControlTypeId: "item", U.UIA_DataItemControlTypeId: "item",
            U.UIA_EditControlTypeId: "box", U.UIA_ComboBoxControlTypeId: "box"}


def _read(front: dict) -> View:
    _setup()
    from comtypes.gen import UIAutomationClient as U

    roles, bounds = _roles(U), wintypes.RECT()
    hwnd = front["hwnd"]
    _user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(bounds))
    found = _uia.ElementFromHandle(hwnd).FindAllBuildCache(U.TreeScope_Descendants, _cond, _cache)
    out = []
    for i in range(min(found.Length, MAX_CONTROLS)):
        try:
            e = found.GetElement(i)
            role, name, r = roles[e.CachedControlType], " ".join((e.CachedName or "").split()), e.CachedBoundingRectangle
            # a bullet point on a web page is a list item too, but there's nothing to choose
            if role == "item" and not (e.GetCachedPropertyValue(U.UIA_IsSelectionItemPatternAvailablePropertyId)
                                       or e.GetCachedPropertyValue(U.UIA_IsInvokePatternAvailablePropertyId)):
                continue
        except Exception:  # noqa: BLE001 -- apps change while they're being read: one that has gone mustn't hide the rest
            continue
        w, h = r.right - r.left, r.bottom - r.top
        cx, cy = r.left + w // 2, r.top + h // 2
        if w >= 3 and h >= 3 and bounds.left <= cx < bounds.right and bounds.top <= cy < bounds.bottom:
            out.append(Control(role, name[:200], r.left, r.top, w, h, e))
    from jammyvoice.tools.platform.windows_ui import _monitor_rect

    m = _monitor_rect(hwnd)
    return View(hwnd, front["exe"], front["title"], out, (max(bounds.left, m[0]), max(bounds.top, m[1]),
                                                          min(bounds.right, m[2]), min(bounds.bottom, m[3])))


def _reachable(hwnd: int, c: Control) -> bool:
    """Is it really what's at its own middle, or is something in front of it?"""
    x, y = c.center
    top = _user32.WindowFromPoint(wintypes.POINT(x, y))
    if not top or _user32.GetAncestor(top, 2) != hwnd:  # 2 = GA_ROOT
        return False
    e, walker = _uia.ElementFromPoint(_point(x, y)), _uia.ControlViewWalker
    for _ in range(8):  # a button's caption or icon can be the deepest thing at its middle
        if not e:
            return False
        if _uia.CompareElements(e, c.element):
            return True
        e = walker.GetParentElement(e)
    return False


def _point(x: int, y: int):
    from comtypes.gen import UIAutomationClient as U

    return U.tagPOINT(x, y)


def _filter(hwnd: int, controls: list[Control], limit: int) -> list[Control]:
    out, end = [], time.monotonic() + READ_S - 2
    for c in controls:
        if len(out) >= limit or time.monotonic() > end:
            break
        try:
            if _reachable(hwnd, c):
                out.append(c)
        except Exception:  # noqa: BLE001 -- it has just gone
            continue
    return out


def _same(c: Control) -> bool:
    e = c.element
    r = e.CurrentBoundingRectangle
    return (" ".join((e.CurrentName or "").split())[:200] == c.name and bool(e.CurrentIsEnabled)
            and not e.CurrentIsPassword and (r.left, r.top, r.right - r.left, r.bottom - r.top) == (c.x, c.y, c.w, c.h))


def _press(hwnd: int, c: Control, double: bool, pressing: threading.Event) -> None:
    from comtypes.gen import UIAutomationClient as U

    if _user32.GetForegroundWindow() != hwnd:
        raise ControlsError("the window changed")
    if not _same(c) or not _reachable(hwnd, c):
        raise ControlsError("it moved or changed")
    if not double:
        order = {"checkbox": [(U.UIA_TogglePatternId, U.IUIAutomationTogglePattern, "Toggle")],
                 "radio": [(U.UIA_SelectionItemPatternId, U.IUIAutomationSelectionItemPattern, "Select")],
                 "tab": [(U.UIA_SelectionItemPatternId, U.IUIAutomationSelectionItemPattern, "Select")],
                 "box": []}.get(c.role, [(U.UIA_InvokePatternId, U.IUIAutomationInvokePattern, "Invoke")])
        for pattern, kind, how in order:
            p = c.element.GetCurrentPattern(pattern)
            if p:  # without touching your mouse
                pressing.set()
                getattr(p.QueryInterface(kind), how)()
                return
    pressing.set()
    _mouse(*c.center, clicks=2 if double else 1)


def _mouse(x: int, y: int, clicks: int = 0, wheel: int = 0) -> None:
    """Click or turn the wheel there, then put the pointer back."""
    from jammyvoice.tools.platform.windows import _INPUT, _INPUTUNION, _MOUSEINPUT

    was = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(was))
    _user32.SetCursorPos(x, y)
    time.sleep(0.03)
    flags = [(0x0002, 0), (0x0004, 0)] * clicks + ([(0x0800, wheel)] if wheel else [])
    arr = (_INPUT * len(flags))(*(_INPUT(0, _INPUTUNION(mi=_MOUSEINPUT(0, 0, d & 0xFFFFFFFF, f, 0, 0))) for f, d in flags))
    sent = _user32.SendInput(len(flags), arr, ctypes.sizeof(_INPUT))
    time.sleep(0.06)  # the wheel goes to whatever is under the pointer when it arrives
    _user32.SetCursorPos(was.x, was.y)
    if sent != len(flags):
        raise ControlsError("Windows blocked it")


# ---------- any thread ----------
def read() -> View | None:
    """The window in front and what can be pressed in it. None: it's the desktop, or Jarvis himself."""
    from jammyvoice.tools.platform.windows_ui import foreground

    front = foreground()
    return _work(_read, front) if front["hwnd"] else None


def reachable(view: View, controls: list[Control], limit: int = 99) -> list[Control]:
    return _work(_filter, view.hwnd, controls, limit)


def press(view: View, c: Control, double: bool = False) -> None:
    """ControlsError if it isn't exactly what it was when it was read."""
    pressing = threading.Event()
    try:
        _work(_press, view.hwnd, c, double, pressing, timeout=PRESS_S)
    except TimeoutError:
        if not pressing.is_set():
            raise ControlsError("the app isn't answering") from None


def scroll(notches: int) -> bool:
    """Down is negative. False: no window to scroll."""
    from jammyvoice.tools.platform.windows_ui import foreground

    hwnd = foreground()["hwnd"]
    if not hwnd:
        return False

    at = _work(_scroll_point, hwnd)
    _work(lambda: _mouse(*at, wheel=notches * 120))
    return True


def _scroll_point(hwnd: int) -> tuple[int, int]:
    """The middle of the biggest thing in the window that can scroll up and down; else your pointer, or the window's middle."""
    _setup()
    from comtypes.gen import UIAutomationClient as U

    r = wintypes.RECT()
    _user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    best, spot = 0, ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
    mouse = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(mouse))
    over = _user32.WindowFromPoint(mouse)
    if over and _user32.GetAncestor(over, 2) == hwnd:  # some apps don't say what scrolls: where you're pointing, then
        spot = (mouse.x, mouse.y)
    try:
        found = _uia.ElementFromHandle(hwnd).FindAllBuildCache(
            U.TreeScope_Subtree, _uia.CreatePropertyCondition(U.UIA_ScrollVerticallyScrollablePropertyId, True), _cache)
        for i in range(min(found.Length, 50)):
            b = found.GetElement(i).CachedBoundingRectangle
            left, top, right, bottom = max(b.left, r.left), max(b.top, r.top), min(b.right, r.right), min(b.bottom, r.bottom)
            if right > left and bottom > top and (right - left) * (bottom - top) > best:
                best, spot = (right - left) * (bottom - top), ((left + right) // 2, (top + bottom) // 2)
    except Exception:  # noqa: BLE001 -- then the middle of the window will do
        log.debug("no scrollable part found", exc_info=True)
    return spot


def bring_up_next() -> bool:
    """Jarvis has just got out of the way: put the window behind him in front."""
    import win32gui

    from jammyvoice.tools.platform.windows_ui import _SHELL, _pid_of, foreground

    if foreground()["hwnd"]:
        return True
    import os

    found = []

    def visit(h, _):
        if (win32gui.IsWindowVisible(h) and not win32gui.IsIconic(h) and win32gui.GetWindowText(h)
                and win32gui.GetClassName(h) not in _SHELL and _pid_of(h) != os.getpid()
                and not win32gui.GetWindowLong(h, -20) & 0x80):  # not a tool window
            cloaked = ctypes.c_int(0)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(h), 14, ctypes.byref(cloaked), 4)
            if not cloaked.value:
                found.append(h)

    win32gui.EnumWindows(visit, None)
    if not found:
        return False
    try:
        win32gui.SetForegroundWindow(found[0])
    except Exception:  # noqa: BLE001 -- Windows may refuse
        return False
    time.sleep(0.1)
    return bool(foreground()["hwnd"])
