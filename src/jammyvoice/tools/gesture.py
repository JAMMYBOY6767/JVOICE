"""Hand control: grab, move and resize windows by pinching in front of a camera.

The camera is your phone through Camo (it shows up in Windows as a webcam called "Camo") or any
webcam. Hand tracking is MediaPipe, on the CPU. Frames are looked at in memory and dropped: nothing
from the camera is written to disk or logged, only counts (frames per second, hands seen).

Pinch (thumb tip to index tip) over a window to grab it, move your hand to move it, open your
fingers to drop it. Pinch with your other hand too and pull your hands apart or together to resize.
"""

from __future__ import annotations

import ctypes
import logging
import math
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Iterable, Literal, Sequence

log = logging.getLogger(__name__)

WRIST, THUMB_TIP, INDEX_TIP, MIDDLE_MCP = 0, 4, 8, 9
INDEX_MCP, MIDDLE_TIP = 5, 12
PINCH_ON, PINCH_OFF = 0.35, 0.55  # thumb-to-index distance over hand size
PINCH_HOLD = 2  # frames in a row before a pinch counts, so a flicker doesn't grab
LOST_DROP_S = 0.6  # a grabbed window is dropped when the hand is gone this long
MIN_W, MIN_H = 240, 160
MODEL_FILE = "hand_landmarker.task"

# cursor states sent to the on-screen dot
OFF, NO_HAND, OPEN, PINCHED = -2, -1, 0, 1

Point = tuple[float, float]


_sink: Callable[[int, int, int], None] | None = None


def set_cursor_sink(fn: Callable[[int, int, int], None] | None) -> None:
    """The UI's dot that follows your hand (any thread may call it)."""
    global _sink
    _sink = fn


def _to_sink(x: int, y: int, state: int) -> None:
    if _sink is not None:
        _sink(x, y, state)


class GestureError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# ---------- pure parts (tested without a camera) ----------
def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def pinch_ratio(lm: Sequence[Point], aspect: float = 1.0, tip: int = INDEX_TIP) -> float:
    """Thumb tip to index tip, over the hand's size (wrist to middle knuckle), so it reads the same
    near the camera and far from it. aspect = frame width / height: landmarks are 0..1 on both axes."""
    p = [(x * aspect, y) for x, y in (lm[WRIST], lm[THUMB_TIP], lm[tip], lm[MIDDLE_MCP])]
    size = _dist(p[0], p[3])
    return _dist(p[1], p[2]) / size if size > 1e-6 else 9.0


def knuckle_point(lm: Sequence[Point]) -> Point:
    """Between the index and middle knuckles: steady while the fingers pinch, so it steers the cursor."""
    return ((lm[INDEX_MCP][0] + lm[MIDDLE_MCP][0]) / 2, (lm[INDEX_MCP][1] + lm[MIDDLE_MCP][1]) / 2)


def pinch_point(lm: Sequence[Point]) -> Point:
    return ((lm[THUMB_TIP][0] + lm[INDEX_TIP][0]) / 2, (lm[THUMB_TIP][1] + lm[INDEX_TIP][1]) / 2)


class Pinch:
    """On below PINCH_ON for PINCH_HOLD frames, off above PINCH_OFF: the gap stops it chattering."""

    def __init__(self) -> None:
        self.on = False
        self._closing = 0

    def update(self, ratio: float | None) -> bool:
        if ratio is None:
            self._closing = 0
            return self.on  # unchanged while the hand is briefly lost
        if self.on:
            if ratio > PINCH_OFF:
                self.on = False
        elif ratio < PINCH_ON:
            self._closing += 1
            if self._closing >= PINCH_HOLD:
                self.on, self._closing = True, 0
        else:
            self._closing = 0
        return self.on


class OneEuro:
    """The 1-euro filter: smooth when the hand is still, quick when it moves."""

    def __init__(self, min_cutoff: float = 1.2, beta: float = 0.02, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self._x: float | None = None
        self._dx = 0.0
        self._t = 0.0

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self) -> None:
        self._x = None

    def __call__(self, x: float, t: float) -> float:
        if self._x is None:
            self._x, self._dx, self._t = x, 0.0, t
            return x
        dt = max(t - self._t, 1e-3)
        dx = (x - self._x) / dt
        self._dx += self._alpha(self.d_cutoff, dt) * (dx - self._dx)
        cutoff = self.min_cutoff + self.beta * abs(self._dx)
        self._x += self._alpha(cutoff, dt) * (x - self._x)
        self._t = t
        return self._x


@dataclass
class ScreenMap:
    """Camera (0..1) to screen pixels. The middle of the picture covers the whole screen (margin on
    each side), so you never have to reach the edge of the camera's view."""
    left: int
    top: int
    width: int
    height: int
    mirror: bool = True
    margin: float = 0.15

    def __post_init__(self) -> None:
        self._fx, self._fy = OneEuro(), OneEuro()

    def reset(self) -> None:
        self._fx.reset()
        self._fy.reset()

    def raw(self, p: Point) -> tuple[float, float]:
        m = min(max(self.margin, 0.0), 0.4)
        x = 1.0 - p[0] if self.mirror else p[0]
        u = min(max((x - m) / (1 - 2 * m), 0.0), 1.0)
        v = min(max((p[1] - m) / (1 - 2 * m), 0.0), 1.0)
        return self.left + u * (self.width - 1), self.top + v * (self.height - 1)

    def __call__(self, p: Point, t: float) -> tuple[int, int]:
        x, y = self.raw(p)
        return round(self._fx(x, t)), round(self._fy(y, t))


Rect = tuple[int, int, int, int]  # x, y, w, h (the visible window, without Windows' invisible border)


class Windows:
    """What the grabber needs from Windows. Swapped for a fake in tests."""

    def at(self, x: int, y: int) -> int | None: ...
    def rect(self, hwnd: int) -> Rect | None: ...
    def lift(self, hwnd: int) -> None: ...
    def place(self, hwnd: int, r: Rect) -> None: ...


class Grabber:
    """One hand pinches a window to grab and move it; a second pinch resizes it."""

    def __init__(self, wins: Windows):
        self.w = wins
        self.hwnd: int | None = None
        self._p0: Point = (0, 0)
        self._r0: Rect = (0, 0, 0, 0)
        self._last: Rect | None = None
        self._two: tuple[float, Point] | None = None  # resizing: hand distance and midpoint at the start

    @property
    def holding(self) -> bool:
        return self.hwnd is not None

    def _put(self, r: Rect) -> None:
        if self._last is not None and all(abs(a - b) < 2 for a, b in zip(r, self._last)):
            return  # under 2 px: not worth a redraw
        try:
            self.w.place(self.hwnd, r)
            self._last = r
        except Exception as e:  # noqa: BLE001 -- the window closed or won't move: let go of it
            log.info("hand control dropped a window: %s", type(e).__name__)
            self.drop()

    def drop(self) -> None:
        self.hwnd, self._two, self._last = None, None, None

    def _rebase(self, p: Point) -> None:
        r = self.w.rect(self.hwnd) if self.hwnd else None
        if r is None:
            self.drop()
            return
        self._p0, self._r0, self._two = p, r, None

    def update(self, a: tuple[Point, bool] | None, b: tuple[Point, bool] | None = None) -> None:
        """a: the main hand's (screen point, pinching); b: the other hand's. None = not seen."""
        if a is None:
            return
        p, pinching = a
        if not self.holding:
            if pinching:
                hwnd = self.w.at(round(p[0]), round(p[1]))
                if hwnd:
                    self.hwnd = hwnd
                    self.w.lift(hwnd)
                    self._rebase(p)
            return
        if not pinching:
            self.drop()
            return
        both = b is not None and b[1]
        if both and self._two is None:
            self._rebase(p)
            self._two = (max(_dist(p, b[0]), 1.0), ((p[0] + b[0][0]) / 2, (p[1] + b[0][1]) / 2))
        elif not both and self._two is not None:
            self._rebase(p)  # back to moving, from where the window is now
        x0, y0, w0, h0 = self._r0
        if self._two is not None:
            d0, m0 = self._two
            mid = ((p[0] + b[0][0]) / 2, (p[1] + b[0][1]) / 2)
            s = min(max(_dist(p, b[0]) / d0, 0.3), 3.0)
            w, h = max(round(w0 * s), MIN_W), max(round(h0 * s), MIN_H)
            cx, cy = x0 + w0 / 2 + mid[0] - m0[0], y0 + h0 / 2 + mid[1] - m0[1]
            self._put((round(cx - w / 2), round(cy - h / 2), w, h))
        else:
            self._put((round(x0 + p[0] - self._p0[0]), round(y0 + p[1] - self._p0[1]), w0, h0))


from jammyvoice.tools.pointer import Pointer, PointerHand, RealMouse  # noqa: E402 -- pointer.py imports this module lazily


def choose_camera(names: Sequence[str], want: str) -> int | None:
    """The camera whose name contains `want` (case ignored). An empty want takes the first one."""
    want = want.strip().lower()
    if not want:
        return 0 if names else None
    for i, n in enumerate(names):
        if want in n.lower():
            return i
    return None


def pair_hands(hands: Sequence[Sequence[Point]], last: Point | None) -> tuple[int | None, int | None]:
    """Which seen hand is the main one (the one nearest where the main hand was) and which the other."""
    if not hands:
        return None, None
    if len(hands) == 1:
        return 0, None
    if last is None:
        return 0, 1
    near = min(range(len(hands)), key=lambda i: _dist(pinch_point(hands[i]), last))
    return near, next(i for i in range(len(hands)) if i != near)


# ---------- Windows ----------
def list_cameras() -> list[str]:
    """Camera names in the order OpenCV's Media Foundation backend numbers them."""
    if os.name != "nt":
        return []
    from ctypes import POINTER, WINFUNCTYPE, byref, c_uint32, c_void_p, c_wchar_p
    from ctypes import HRESULT  # type: ignore[attr-defined]

    from comtypes import GUID

    def method(obj, idx, *argtypes, restype=HRESULT):
        return WINFUNCTYPE(restype, c_void_p, *argtypes)(ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents[idx])

    def release(obj) -> None:
        method(obj, 2, restype=c_uint32)(obj)

    ole32, mfplat, mf = ctypes.WinDLL("ole32"), ctypes.WinDLL("mfplat"), ctypes.WinDLL("mf")
    co = ole32.CoInitializeEx(None, 0)
    mfplat.MFStartup(0x00020070, 0)
    names: list[str] = []
    try:
        attrs = c_void_p()
        mfplat.MFCreateAttributes(byref(attrs), 1)
        source_type = GUID("{c60ac5fe-252a-478f-a0ef-bc8fa5f7cad3}")
        video = GUID("{8ac3587a-4ae7-42d8-99e0-0a6013eef90f}")
        friendly = GUID("{60d0e559-52f8-4fa2-bbce-acdb34a8ec01}")
        try:
            method(attrs, 24, POINTER(GUID), POINTER(GUID))(attrs, byref(source_type), byref(video))  # SetGUID
            devs, n = POINTER(c_void_p)(), c_uint32()
            mf.MFEnumDeviceSources(attrs, byref(devs), byref(n))
            for i in range(n.value):
                act, s, ln = c_void_p(devs[i]), c_wchar_p(), c_uint32()
                try:
                    method(act, 13, POINTER(GUID), POINTER(c_wchar_p), POINTER(c_uint32))(  # GetAllocatedString
                        act, byref(friendly), byref(s), byref(ln))
                    names.append(s.value or f"Camera {i + 1}")
                    ole32.CoTaskMemFree(s)
                except OSError:
                    names.append(f"Camera {i + 1}")
                finally:
                    release(act)
            if n.value:
                ole32.CoTaskMemFree(devs)
        finally:
            release(attrs)
    finally:
        mfplat.MFShutdown()
        if co in (0, 1):
            ole32.CoUninitialize()
    return names


class RealWindows(Windows):
    """Top-level windows, front to back. Our own windows (the overlay, the dot) are never grabbed."""

    _SKIP = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}

    def __init__(self, skip: Callable[[], set[int]] = set) -> None:
        self._me = os.getpid()
        self._skip = skip  # more processes whose windows are never grabbed (the Holodeck's browser)
        self._dwm = ctypes.WinDLL("dwmapi")
        self._user32 = ctypes.WinDLL("user32")

    def _cloaked(self, h: int) -> bool:
        v = ctypes.c_int(0)
        self._dwm.DwmGetWindowAttribute(ctypes.c_void_p(h), 14, ctypes.byref(v), ctypes.sizeof(v))
        return bool(v.value)

    def at(self, x: int, y: int) -> int | None:
        import win32gui
        import win32process

        hit: list[int] = []

        def visit(h, _):
            if hit:
                return True
            if not win32gui.IsWindowVisible(h) or win32gui.IsIconic(h) or not win32gui.GetWindowText(h):
                return True
            if win32gui.GetClassName(h) in self._SKIP or self._cloaked(h):
                return True
            pid = win32process.GetWindowThreadProcessId(h)[1]
            if pid == self._me or pid in self._skip():
                return True
            r = self.rect(h)
            if r and r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]:
                hit.append(h)
            return True

        win32gui.EnumWindows(visit, None)
        return hit[0] if hit else None

    def rect(self, hwnd: int) -> Rect | None:
        from ctypes import wintypes

        r = wintypes.RECT()
        if self._dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
            return None
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def lift(self, hwnd: int) -> None:
        import win32con
        import win32gui

        if self._user32.IsZoomed(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)  # a maximised window snaps back if moved
        self._user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,  # HWND_TOP, without taking the keyboard
                                  win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)

    def place(self, hwnd: int, r: Rect) -> None:
        from jammyvoice.tools.platform.windows_ui import _place

        _place(hwnd, *r)


def box_from_points(pts: Sequence[Point], pad: float = 0.05) -> tuple[float, float, float, float] | None:
    """The part of the camera picture the hand covered while calibrating, a little bigger."""
    if len(pts) < 3:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if max(xs) - min(xs) < 0.1 or max(ys) - min(ys) < 0.1:
        return None
    return (max(0.0, min(xs) - pad), max(0.0, min(ys) - pad), min(1.0, max(xs) + pad), min(1.0, max(ys) + pad))


def primary_screen() -> tuple[int, int, int, int]:
    if os.name != "nt":
        return 0, 0, 1920, 1080
    u = ctypes.WinDLL("user32")
    return 0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1)


# ---------- hand tracking ----------
class Tracker:
    """MediaPipe hands: the Tasks API with data/models/hand_landmarker.task, or the older built-in
    Hands solution when the model file isn't there."""

    def __init__(self, model: Path):
        try:
            import mediapipe as mp
        except ImportError:
            raise GestureError("hand tracking isn't installed yet (it needs MediaPipe)") from None
        self._mp = mp
        self._t0 = time.monotonic()
        if model.is_file():
            from mediapipe.tasks.python import BaseOptions, vision

            opts = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=model.read_bytes()),
                running_mode=vision.RunningMode.VIDEO, num_hands=2,
                min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5, min_tracking_confidence=0.5)
            self._tasks = vision.HandLandmarker.create_from_options(opts)
            self._old = None
        elif hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self._tasks = None
            self._old = mp.solutions.hands.Hands(max_num_hands=2, model_complexity=0,
                                                 min_detection_confidence=0.5, min_tracking_confidence=0.5)
        else:
            raise GestureError(f"the hand model file is missing (data/models/{MODEL_FILE})")
        self._last_ms = -1

    def hands(self, rgb) -> list[list[Point]]:
        if self._tasks is not None:
            ms = max(int((time.monotonic() - self._t0) * 1000), self._last_ms + 1)  # must only go up
            self._last_ms = ms
            img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
            res = self._tasks.detect_for_video(img, ms)
            return [[(p.x, p.y) for p in hand] for hand in (res.hand_landmarks or [])]
        res = self._old.process(rgb)
        return [[(p.x, p.y) for p in h.landmark] for h in (res.multi_hand_landmarks or [])]

    def close(self) -> None:
        for t in (self._tasks, self._old):
            if t is not None:
                try:
                    t.close()
                except Exception:  # noqa: BLE001
                    pass


def missing_parts(model: Path) -> list[str]:
    """What still has to be installed, in words for the user."""
    need = []
    try:
        import cv2  # noqa: F401
    except ImportError:
        need.append("OpenCV")
    try:
        import mediapipe as mp
        if not model.is_file() and not (hasattr(mp, "solutions") and hasattr(mp.solutions, "hands")):
            need.append("the hand model file")
    except ImportError:
        need.append("MediaPipe")
    return need


# ---------- the running loop ----------
def small_jpeg(frame, width: int = 960, quality: int = 78) -> bytes | None:
    """The camera picture, at most 960 across, for the hand camera view's page."""
    import cv2

    h, w = frame.shape[:2]
    small = cv2.resize(frame, (width, max(1, round(h * width / w)))) if w > width else frame
    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else None


class NewestFrame:
    """Reads the camera on its own thread and keeps only the newest picture.

    Cameras (Camo especially) queue pictures; when tracking is slower than the camera, reading them
    in turn falls further and further behind (seconds). This always hands over the latest one.
    The picture is only ever held in memory.
    """

    def __init__(self, cap, dead_after: int = 60):
        self.cap, self.dead_after = cap, dead_after
        self.dead = False
        self._frame = None
        self._seq = 0
        self._taken = 0
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="camera-reader", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        bad = 0
        while not self._stop.is_set():
            try:
                ok, frame = self.cap.read()
            except Exception:  # noqa: BLE001 -- the driver went away
                ok, frame = False, None
            if not ok or frame is None:
                bad += 1
                if bad > self.dead_after:
                    with self._cond:
                        self.dead = True
                        self._cond.notify_all()
                    return
                time.sleep(0.05)
                continue
            bad = 0
            with self._cond:
                self._frame, self._seq = frame, self._seq + 1
                self._cond.notify_all()

    def read(self, timeout: float = 0.5):
        """(True, the newest picture not handed over yet), or (False, None) on timeout or a dead camera."""
        with self._cond:
            self._cond.wait_for(lambda: self._seq > self._taken or self.dead or self._stop.is_set(), timeout)
            if self._seq > self._taken:
                self._taken = self._seq
                frame, self._frame = self._frame, None
                return True, frame
            return False, None

    def stop(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        t = self._thread
        if t is not None:
            t.join(2)


class HandControl:
    """Started and stopped by voice. Runs on its own thread; frames never leave this loop."""

    def __init__(self, model: Path, camera: str = "camo", mirror: bool = True, margin: float = 0.15,
                 cursor: Callable[[int, int, int], None] | None = None,
                 cameras: Callable[[], list[str]] = list_cameras, windows: Windows | None = None,
                 mouse=None, mode: str = "pointer"):
        self.model, self.camera, self.mirror, self.margin = model, camera, mirror, margin
        self.cursor = cursor or _to_sink
        self._cameras = cameras
        self._windows = windows
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.problem = ""  # why the loop stopped by itself, for "is hand control on?"
        self.camera_name = ""
        # what the hands do: "pointer" is the mouse, "desktop" grabs windows (window mode), "holodeck" is the
        # Holodeck's. desk_route is the one on the desktop, which the Holodeck hands back to.
        self.desk_route: Literal["pointer", "desktop"] = "pointer" if mode != "windows" else "desktop"
        self.route: Literal["pointer", "desktop", "holodeck", "hud"] = self.desk_route
        self._mouse = mouse
        self._pointer = None
        self.holo_sink: Callable[[dict], None] | None = None
        # the hand camera view: (frame with the hands' points and events, a small JPEG of the camera or None)
        self.hud_sink: Callable[[dict, bytes | None], None] | None = None
        self.holo_box: tuple[float, float, float, float] | None = None
        self.skip_pids: set[int] = set()
        self.capture = (640, 480)  # what the camera is asked for; the hand camera view asks for more
        self._recording: list[Point] | None = None

    @property
    def paused(self) -> bool:
        return self._pointer is not None and self._pointer.paused

    def set_mode(self, mode: str) -> None:
        """"pointer" (the hand is the mouse) or "windows" (pinch to grab and move windows)."""
        self.desk_route = "pointer" if mode == "pointer" else "desktop"
        if self.route != "holodeck":  # the Holodeck has the hands now: it hands back to this one
            self.route = self.desk_route

    def act(self, action: str) -> None:
        """A click or a scroll at the cursor, by voice (hand control's pointer mode only)."""
        if self._pointer is None:
            raise GestureError("hand control isn't on")
        if self.route != "pointer":
            raise GestureError("that needs mouse mode: say \"hand control mouse mode\"")
        self._pointer.act(action)

    def record(self, seconds: float = 3.0) -> list[Point]:
        """Where the main hand's pinch point went over the next few seconds (for calibration)."""
        self._recording = []
        try:
            time.sleep(seconds)
            return list(self._recording)
        finally:
            self._recording = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def pick(self) -> tuple[int, str]:
        names = self._cameras()
        i = choose_camera(names, self.camera)
        if i is None:
            if self.camera.strip().lower() == "camo":
                raise GestureError("I can't see the Camo camera. Open Camo Studio on the PC and the Camo app on "
                                   "your phone, then try again")
            seen = ", ".join(names) or "none"
            raise GestureError(f"I can't find a camera called {self.camera} (cameras: {seen})")
        return i, names[i]

    def start(self) -> str:
        """Checks everything that can fail fast, then starts the loop. Returns the camera's name."""
        if self.running:
            return self.camera_name
        need = missing_parts(self.model)
        if need:
            raise GestureError(f"hand control needs {' and '.join(need)} installed first")
        index, name = self.pick()
        import cv2

        cap = cv2.VideoCapture(index, cv2.CAP_MSMF)
        if not cap.isOpened():
            cap.release()
            raise GestureError(f"{name} wouldn't open. Is another app using it?")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.capture[0])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.capture[1])
        tracker = Tracker(self.model)
        self.camera_name, self.problem = name, ""
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, args=(cap, tracker), name="hand-control", daemon=True)
        self._thread.start()
        log.info("hand control on", extra={"camera": name})
        return name

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(3)
        self._thread = None

    def _new_state(self, wins: Windows, screen: tuple[int, int, int, int] | None = None) -> SimpleNamespace:
        scr = screen or primary_screen()
        return SimpleNamespace(
            screen=ScreenMap(*scr, mirror=self.mirror, margin=self.margin),
            other=ScreenMap(*scr, mirror=self.mirror, margin=self.margin),
            grab=Grabber(wins), pa=Pinch(), pb=Pinch(), pr=Pinch(), last_main=None, last_seen=time.monotonic(),
            pointer=Pointer(self._mouse or RealMouse()),
            holo=None, holo_box=None, hands_seen=0, hud=None, jpeg=None)

    def _process(self, st: SimpleNamespace, found, w: int, h: int, now: float) -> None:
        """One camera picture's worth of hands."""
        if self.route != "pointer":
            st.pointer.release()  # the mouse button never stays down when the hands go elsewhere
        if self.route == "holodeck" and self.holo_sink is not None:
            self._to_holodeck(st, found, w / h, now)
            return
        if self.route == "hud" and self.hud_sink is not None:
            self._to_hud(st, found, w / h, now)
            return
        if self.route == "pointer":
            self._pointer_step(st, found, w / h, now)
            return
        st.holo = None
        ia, ib = pair_hands(found, st.last_main)
        if ia is None:
            st.pa.update(None)
            st.pb.update(None)
            if st.grab.holding and now - st.last_seen > LOST_DROP_S:
                st.grab.drop()
            if now - st.last_seen > LOST_DROP_S:
                st.screen.reset()
                self.cursor(0, 0, NO_HAND)
            return
        st.hands_seen += 1
        st.last_seen = now
        lm = found[ia]
        st.last_main = pinch_point(lm)
        if self._recording is not None:
            self._recording.append(st.last_main)
        on_a = st.pa.update(pinch_ratio(lm, w / h))
        pt = st.screen(st.last_main, now)
        b = None
        if ib is not None:
            on_b = st.pb.update(pinch_ratio(found[ib], w / h))
            b = (st.other(pinch_point(found[ib]), now), on_b)
        else:
            st.pb.update(None)
            st.other.reset()
        st.grab.update((pt, on_a), b)
        self.cursor(pt[0], pt[1], PINCHED if on_a else OPEN)

    def _pointer_step(self, st: SimpleNamespace, found, aspect: float, now: float) -> None:
        from jammyvoice.holodeck.gestures import is_fist

        if st.grab.holding:
            st.grab.drop()
        ia, ib = pair_hands(found, st.last_main)
        if ia is None:
            st.pa.update(None)
            st.pb.update(None)
            st.pr.update(None)
            st.pointer.update(None, None, now)
            if now - st.last_seen > LOST_DROP_S:
                st.screen.reset()
                st.other.reset()
                self.cursor(0, 0, NO_HAND)
            return
        st.hands_seen += 1
        st.last_seen = now
        lm = found[ia]
        st.last_main = pinch_point(lm)
        fist = is_fist(lm)  # a closed hand reads as a pinch: it isn't one
        ri = 9.0 if fist else pinch_ratio(lm, aspect)
        rm = 9.0 if fist else pinch_ratio(lm, aspect, MIDDLE_TIP)
        if rm < ri:  # the thumb is nearer the middle finger: that's the right-click pinch
            ri = 9.0
        else:
            rm = 9.0
        left, right = st.pa.update(ri), st.pr.update(rm)
        pos = st.screen(knuckle_point(lm), now)
        other = None
        if ib is not None:
            lb = found[ib]
            on_b = st.pb.update(pinch_ratio(lb, aspect))
            other = PointerHand(st.other(pinch_point(lb), now), on_b, False, False)
        else:
            st.pb.update(None)
            st.other.reset()
        st.pointer.update(PointerHand(pos, left, right, fist), other, now)
        self.cursor(pos[0], pos[1], PINCHED if left else OPEN)

    def _to_hud(self, st: SimpleNamespace, found, aspect: float, now: float) -> None:
        from jammyvoice.hud.gestures import HudGestures

        if st.grab.holding:
            st.grab.drop()
        if st.hud is None:
            st.hud = HudGestures()
            self.cursor(0, 0, NO_HAND)  # the desktop dot hides while the camera view has the hands
        if found:
            st.hands_seen += 1
            st.last_seen = now
        try:
            frame = st.hud.update(found, aspect, now)
            frame["mirror"] = self.mirror
            self.hud_sink(frame, st.jpeg)
        except Exception:  # noqa: BLE001 -- a sink problem mustn't stop the camera
            log.exception("hand camera frame failed")
        st.jpeg = None

    def _to_holodeck(self, st: SimpleNamespace, found, aspect: float, now: float) -> None:
        from jammyvoice.holodeck.gestures import HoloGestures

        if st.grab.holding:
            st.grab.drop()
        box = self.holo_box or (self.margin, self.margin, 1 - self.margin, 1 - self.margin)
        if st.holo is None or st.holo_box != box:
            st.holo, st.holo_box = HoloGestures(mirror=self.mirror, box=box, now=lambda: st.now), box
            self.cursor(0, 0, NO_HAND)  # the desktop dot hides while the hands are in the Holodeck
        st.now = now
        if found:
            st.hands_seen += 1
            st.last_seen = now
            st.last_main = pinch_point(found[0])
            if self._recording is not None:
                self._recording.append(st.last_main)
        try:
            self.holo_sink(st.holo.update(found, aspect))
        except Exception:  # noqa: BLE001 -- a sink problem mustn't stop the camera
            log.exception("holodeck hand frame failed")

    def _loop(self, cap, tracker: Tracker) -> None:
        import cv2

        wins = self._windows or RealWindows(skip=lambda: self.skip_pids)
        st = self._new_state(wins)
        self._pointer = st.pointer
        frames, t_report = 0, time.monotonic()
        read_s = track_s = 0.0  # where the time goes: waiting for the camera, or finding hands
        cam = NewestFrame(cap)  # about 3 s with no picture: Camo or the phone went away
        cam.start()
        self.cursor(0, 0, NO_HAND)
        try:
            while not self._stop.is_set():
                t0 = time.monotonic()
                ok, frame = cam.read(timeout=0.5)
                read_s += time.monotonic() - t0
                if not ok:
                    if cam.dead:
                        self.problem = f"{self.camera_name} stopped sending pictures"
                        break
                    continue
                if self.route == "hud" and self.hud_sink is not None:
                    st.jpeg = small_jpeg(frame)  # the full picture, for the camera view only: held in memory, sent to the local page, never saved
                h, w = frame.shape[:2]
                if w > 640:
                    frame = cv2.resize(frame, (640, round(h * 640 / w)))  # hand tracking works on a smaller one
                    h, w = frame.shape[:2]
                t0 = time.monotonic()
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                del frame
                found = tracker.hands(rgb)
                del rgb
                now = time.monotonic()
                track_s += now - t0
                frames += 1
                self._process(st, found, w, h, now)
                if now - t_report > 30:
                    log.info("hand control", extra={"fps": round(frames / (now - t_report), 1),
                                                    "hands_seen": st.hands_seen, "route": self.route,
                                                    "read_ms": round(read_s * 1000 / max(frames, 1)),
                                                    "track_ms": round(track_s * 1000 / max(frames, 1))})
                    frames, st.hands_seen, t_report = 0, 0, now
                    read_s = track_s = 0.0
        except Exception as e:  # noqa: BLE001
            log.exception("hand control crashed")
            self.problem = f"hand control hit a problem ({type(e).__name__})"
        finally:
            st.pointer.release()  # first: a held mouse button must never outlive the loop
            self._pointer = None
            st.grab.drop()
            cam.stop()
            cap.release()
            tracker.close()
            self.cursor(0, 0, OFF)
            log.info("hand control off", extra={"reason": self.problem or "asked"})


def register_hand_control(reg, ctl: HandControl, address: str) -> None:
    import asyncio

    from jammyvoice.tools import args as A
    from jammyvoice.tools.registry import Tool, ToolResult

    a = address

    def fail(e: GestureError) -> ToolResult:
        return ToolResult(False, {"error": e.message}, f"{e.message[0].upper()}{e.message[1:]}, {a}.")

    async def hand_control(x: A.HandControl) -> ToolResult:
        loop = asyncio.get_running_loop()
        if not x.on:
            if not ctl.running:
                return ToolResult(True, {"on": False}, f"Hand control is already off, {a}.")
            await loop.run_in_executor(None, ctl.stop)
            return ToolResult(True, {"on": False}, f"Hand control off, {a}.")
        if x.action:
            try:
                await loop.run_in_executor(None, ctl.act, x.action)
            except GestureError as e:
                return fail(e)
            return ToolResult(True, {"action": x.action}, f"{x.action.replace('_', ' ').capitalize()}, {a}.")
        if x.mode:
            ctl.set_mode(x.mode)
        if ctl.running:
            if x.mode:
                return ToolResult(True, {"on": True, "mode": x.mode}, f"{'Mouse' if x.mode == 'pointer' else 'Window'} mode, {a}.")
            return ToolResult(True, {"on": True}, f"Hand control is already on, {a}.")
        try:
            name = await loop.run_in_executor(None, ctl.start)
        except GestureError as e:
            return fail(e)
        if ctl.desk_route == "pointer":
            how = ("Point to move the cursor, pinch to click, hold the pinch to drag, pinch with your middle finger "
                   "to right-click, pinch with your other hand and move it to scroll, and hold a fist to pause.")
        else:
            how = "Pinch over a window to grab it, open your fingers to drop it, and pinch with both hands to resize."
        return ToolResult(True, {"on": True, "camera": name, "mode": x.mode or ""},
                          f"Hand control on with {name}, {a}. {how}")

    reg.register(Tool("hand_control", "Turn hand control on or off: the user moves and resizes windows by "
                      "pinching in front of their camera (their phone through Camo).", A.HandControl, hand_control))
