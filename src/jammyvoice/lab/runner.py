"""Runs one simulation file in a walled-off Python process: PRISM's sandbox.

Jarvis's model writes the simulations, so their code is treated as untrusted. This file is run as a
script (`python -I runner.py describe|run FILE`, the parameters as JSON on stdin) and imports nothing
from JammyVoice. Before any of the simulation's code runs, four walls go up:

1. The code is read and checked first: imports only from a short list of maths modules, no names or
   attributes that start with an underscore, no exec/eval/open/getattr and the like, and none of
   numpy's file functions.
2. The process puts itself in a Windows job: 1 GB of memory, 60 s of CPU, no child processes.
3. An audit hook (which Python code cannot remove) refuses opening files, sockets, subprocesses,
   ctypes and importing anything not already loaded.
4. The parent kills it if it runs past its time, and starts it with an empty environment.

A simulation file defines PARAMS (the settings shown as sliders) and run(p), which returns charts
and, if it likes, an animated 2D scene. The result is checked, trimmed and sent back as one JSON line.
"""

import ast
import io
import json
import math
import sys
import time

ALLOWED_IMPORTS = frozenset({
    "math", "cmath", "random", "statistics", "fractions", "decimal", "itertools", "functools",
    "collections", "heapq", "bisect", "typing", "copy", "operator", "enum", "string",
    "numpy",
})
BANNED_NAMES = frozenset({
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "globals", "locals",
    "vars", "getattr", "setattr", "delattr", "help", "memoryview", "exit", "quit", "dir",
})
# numpy's ways to reach files or native code (the audit hook refuses them too; this says why sooner)
BANNED_ATTRS = frozenset({
    "savez", "savez_compressed", "fromfile", "tofile", "loadtxt", "savetxt", "genfromtxt", "memmap",
    "ctypeslib", "ctypes", "f2py", "DataSource", "fromregex", "distutils",
    # modules that hold sys, os or builtins as public attributes (typing.sys, enum.sys, copy.builtins...)
    "sys", "os", "modules", "builtins", "subprocess", "importlib", "io", "nt", "posix",
})
# what the audit hook refuses once the simulation's code starts
DENIED_EVENTS = ("open", "os.", "subprocess.", "socket.", "ctypes.", "winreg.", "shutil.", "glob.",
                 "tempfile.", "urllib.", "http.", "ftplib.", "smtplib.", "webbrowser.", "msvcrt.",
                 "_winapi.", "sys.addaudithook", "sys._getframe", "sqlite3.", "pickle.", "marshal.")

MAX_CODE = 60_000
MAX_POINTS = 4000
MAX_SERIES = 12
MAX_FRAMES = 900
MAX_SHAPES = 400
MAX_PARAMS = 16
MAX_LOG = 4000
MEMORY_LIMIT = 1024 * 1024 * 1024
CPU_SECONDS = 60


class Refused(Exception):
    pass


def check(code: str) -> None:
    """Raises Refused with a line number when the code reaches outside what a simulation needs."""
    if len(code) > MAX_CODE:
        raise Refused(f"the file is over {MAX_CODE} characters")
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise Refused(f"line {e.lineno}: {e.msg}") from None
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    raise Refused(f"line {line}: import {a.name} is not allowed (only {', '.join(sorted(ALLOWED_IMPORTS))})")
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                raise Refused(f"line {line}: from {node.module} import is not allowed")
            for a in node.names:
                if a.name == "*" or a.name.startswith("_") or a.name in BANNED_ATTRS:
                    raise Refused(f"line {line}: importing {a.name} is not allowed")
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") or node.id in BANNED_NAMES:
                raise Refused(f"line {line}: {node.id} is not allowed")
        elif isinstance(node, ast.Attribute):
            if (node.attr.startswith("_") and node.attr != "__init__") or node.attr in BANNED_ATTRS:
                raise Refused(f"line {line}: .{node.attr} is not allowed")
        elif isinstance(node, (ast.Global, ast.Nonlocal)) and any(n.startswith("_") for n in node.names):
            raise Refused(f"line {line}: that name is not allowed")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("__"):
            raise Refused(f"line {line}: strings starting with __ are not allowed")


def _jail_process() -> None:
    """Windows: put this process in a job with a memory cap, a CPU cap and no child processes."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes as w

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = w.HANDLE
    k32.GetCurrentProcess.restype = w.HANDLE
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise OSError("could not create the sandbox job")
    info = Extended()
    info.Basic.LimitFlags = 0x2 | 0x8 | 0x100 | 0x2000  # cpu time, process count, memory, kill on close
    info.Basic.PerProcessUserTimeLimit = CPU_SECONDS * 10_000_000
    info.Basic.ActiveProcessLimit = 1
    info.ProcessMemoryLimit = MEMORY_LIMIT
    if not k32.SetInformationJobObject(w.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError("could not limit the sandbox job")
    if not k32.AssignProcessToJobObject(w.HANDLE(job), w.HANDLE(k32.GetCurrentProcess())):
        raise OSError("could not enter the sandbox job")
    # the handle stays open for the life of the process: closing it would end the job


_armed = False


def _hook(event: str, args) -> None:
    global _armed
    if event == "exec":
        if _armed:  # the runner's own exec of the simulation is the one allowed
            raise PermissionError("the sandbox does not allow running new code")
        _armed = True
        return
    if event == "compile" and _armed:
        raise PermissionError("the sandbox does not allow running new code")
    if event.startswith(DENIED_EVENTS):
        raise PermissionError(f"the sandbox does not allow {event}")
    if event == "import":
        # a module already loaded costs nothing; loading a new one would read files
        name = str(args[0] or "")
        if name not in sys.modules:
            raise PermissionError(f"the sandbox does not allow importing {name}")


def _number(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return float(f"{f:.6g}")


def _values(v, name: str) -> list:
    try:
        seq = list(v.tolist() if hasattr(v, "tolist") else v)
    except TypeError:
        raise ValueError(f"{name} must be a list of numbers") from None
    if len(seq) > MAX_POINTS:
        step = math.ceil(len(seq) / MAX_POINTS)
        seq = seq[::step]
    return [_number(x) for x in seq]


def _text(v, n: int = 60) -> str:
    return str(v)[:n]


def _shape(s) -> dict | None:
    if not isinstance(s, dict):
        return None
    kind = s.get("type")
    num = _number
    out: dict = {"type": kind, "color": int(num(s.get("color", 0)) or 0) % 6}
    if s.get("fill"):
        out["fill"] = True
    if kind == "circle":
        out.update(x=num(s.get("x")), y=num(s.get("y")), r=num(s.get("r", 1)))
    elif kind == "line":
        out.update(x1=num(s.get("x1")), y1=num(s.get("y1")), x2=num(s.get("x2")), y2=num(s.get("y2")))
    elif kind == "rect":
        out.update(x=num(s.get("x")), y=num(s.get("y")), w=num(s.get("w")), h=num(s.get("h")))
    elif kind == "path":
        pts = s.get("points") or []
        out["points"] = [[num(p[0]), num(p[1])] for p in list(pts)[:MAX_POINTS] if len(p) >= 2]
    elif kind == "text":
        out.update(x=num(s.get("x")), y=num(s.get("y")), text=_text(s.get("text", ""), 40))
    else:
        return None
    return out


def clean(result) -> dict:
    """The simulation's answer, checked and trimmed to what PRISM draws."""
    if not isinstance(result, dict):
        raise ValueError("run(p) must return a dict with 'x' and 'series'")
    x = result.get("x") or {}
    series = result.get("series") or []
    if not isinstance(x, dict) or not isinstance(series, list) or not series:
        raise ValueError("run(p) must return 'x' (a dict) and 'series' (a list of dicts)")
    xs = _values(x.get("values", []), "x values")
    out = {"x": {"label": _text(x.get("label", "x")), "unit": _text(x.get("unit", ""), 20), "values": xs},
           "series": []}
    for s in series[:MAX_SERIES]:
        if not isinstance(s, dict):
            raise ValueError("each series must be a dict with 'label' and 'values'")
        vals = _values(s.get("values", []), f"series {s.get('label', '')}")
        out["series"].append({"label": _text(s.get("label", "")), "unit": _text(s.get("unit", ""), 20),
                              "values": vals[: len(xs)]})
    summary = result.get("summary") or {}
    if isinstance(summary, dict):
        out["summary"] = {_text(k, 40): (_number(v) if isinstance(v, (int, float)) or hasattr(v, "item")
                                         else _text(v, 40)) for k, v in list(summary.items())[:10]}
    scene = result.get("scene")
    if isinstance(scene, dict) and scene.get("frames"):
        frames = list(scene["frames"])
        if len(frames) > MAX_FRAMES:
            step = math.ceil(len(frames) / MAX_FRAMES)
            frames = frames[::step]
        b = list(scene.get("bounds") or [])
        out["scene"] = {
            "bounds": [_number(v) for v in b[:4]] if len(b) >= 4 else None,
            "fps": max(1, min(60, int(_number(scene.get("fps", 30)) or 30))),
            "frames": [[sh for sh in (_shape(s) for s in list(f)[:MAX_SHAPES]) if sh] for f in frames],
        }
    return out


def _params(spec) -> dict:
    """PARAMS, checked: {name: {value, min, max, step, unit, label}}."""
    if not isinstance(spec, dict):
        raise ValueError("PARAMS must be a dict")
    out = {}
    for name, p in list(spec.items())[:MAX_PARAMS]:
        if not isinstance(p, dict):
            raise ValueError(f"PARAMS[{name!r}] must be a dict")
        lo, hi, v = _number(p.get("min", 0)), _number(p.get("max", 1)), _number(p.get("value"))
        if lo is None or hi is None or v is None or not lo < hi:
            raise ValueError(f"PARAMS[{name!r}] needs a value between min and max")
        step = _number(p.get("step")) or (hi - lo) / 100
        out[_text(name, 40)] = {"value": min(max(v, lo), hi), "min": lo, "max": hi, "step": step,
                                "unit": _text(p.get("unit", ""), 16), "label": _text(p.get("label", name), 40)}
    return out


def _title(code: str, fallback: str) -> str:
    for line in code.splitlines()[:5]:
        s = line.strip()
        if s.lower().startswith("# title:"):
            return s.split(":", 1)[1].strip()[:60] or fallback
    return fallback


def main(argv: list[str]) -> int:
    real_out = sys.stdout
    t0 = time.perf_counter()

    def answer(obj: dict) -> int:
        obj["ms"] = round((time.perf_counter() - t0) * 1000)
        real_out.write(json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n")
        real_out.flush()
        return 0 if obj.get("ok") else 1

    if len(argv) != 3 or argv[1] not in ("describe", "run"):
        return answer({"ok": False, "error": "usage: runner.py describe|run FILE"})
    mode, path = argv[1], argv[2]
    try:
        with open(path, encoding="utf-8") as f:
            code = f.read()
        given = json.loads(sys.stdin.read() or "{}") if mode == "run" else {}
        if not isinstance(given, dict):
            given = {}
        check(code)
        compiled = compile(code, "simulation.py", "exec")
        import numpy  # noqa: F401  everything a simulation may import is loaded before the walls go up
        import numpy.fft  # noqa: F401
        import numpy.linalg  # noqa: F401
        import numpy.polynomial  # noqa: F401
        import numpy.random  # noqa: F401
        for m in ALLOWED_IMPORTS:
            __import__(m)
        _jail_process()
    except Refused as e:
        return answer({"ok": False, "error": f"refused: {e}"})
    except Exception as e:  # noqa: BLE001
        return answer({"ok": False, "error": f"{type(e).__name__}: {e}"})

    log = io.StringIO()
    sys.stdout = sys.stderr = log
    sys.addaudithook(_hook)
    scope: dict = {"__name__": "simulation"}
    try:
        exec(compiled, scope)  # noqa: S102 - checked above, and walled in
        params = _params(scope.get("PARAMS", {}))
        title = _title(code, "Simulation")
        if mode == "describe":
            return answer({"ok": True, "title": title, "params": params})
        run = scope.get("run")
        if not callable(run):
            raise ValueError("the file must define run(p)")
        values = {k: p["value"] for k, p in params.items()}
        for k, v in given.items():
            if k in params and _number(v) is not None:
                values[k] = min(max(_number(v), params[k]["min"]), params[k]["max"])
        result = clean(run(dict(values)))
        return answer({"ok": True, "title": title, "params": params, "values": values, "result": result,
                       "log": log.getvalue()[-MAX_LOG:]})
    except MemoryError:
        return answer({"ok": False, "error": "it ran out of memory (the sandbox allows 1 GB)"})
    except RecursionError:
        return answer({"ok": False, "error": "it recursed too deeply"})
    except BaseException as e:  # noqa: BLE001 - every failure goes back as text
        tb = e.__traceback__
        line = None
        while tb is not None:
            if tb.tb_frame.f_code.co_filename == "simulation.py":
                line = tb.tb_lineno
            tb = tb.tb_next
        where = f"line {line}: " if line else ""
        return answer({"ok": False, "error": f"{where}{type(e).__name__}: {e}"[:600],
                       "log": log.getvalue()[-MAX_LOG:]})


if __name__ == "__main__":
    sys.exit(main(sys.argv))
