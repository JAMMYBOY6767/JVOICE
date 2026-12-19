"""The sandbox runner, run for real in its own process, as PRISM and Jarvis run it."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from jammyvoice.lab import runner as R

RUNNER = Path(R.__file__)

PENDULUM = '''# title: Pendulum
import math
import numpy as np

PARAMS = {
    "length": {"value": 1.0, "min": 0.2, "max": 3, "step": 0.1, "unit": "m", "label": "Length"},
    "angle": {"value": 30, "min": 1, "max": 80, "unit": "deg", "label": "Start angle"},
}

def run(p):
    g, L = 9.81, p["length"]
    t = np.linspace(0, 10, 501)
    th = math.radians(p["angle"]) * np.cos(math.sqrt(g / L) * t)
    frames = [[{"type": "line", "x1": 0, "y1": 0, "x2": L * math.sin(a), "y2": -L * math.cos(a)},
               {"type": "circle", "x": L * math.sin(a), "y": -L * math.cos(a), "r": 0.08, "fill": True, "color": 1}]
              for a in th[::5]]
    print("ran", len(t))
    return {"x": {"label": "Time", "unit": "s", "values": t},
            "series": [{"label": "Angle", "unit": "rad", "values": th}, {"label": "Broken", "values": [float("nan")] * 501}],
            "summary": {"Period (s)": 2 * math.pi * math.sqrt(L / g), "Note": "small-angle"},
            "scene": {"bounds": [-3, -3.2, 3, 0.4], "fps": 30, "frames": frames}}
'''


def run(tmp_path: Path, code: str, mode: str = "run", params: dict | None = None) -> dict:
    f = tmp_path / "sim.py"
    f.write_text(code, encoding="utf-8")
    p = subprocess.run([sys.executable, "-I", str(RUNNER), mode, str(f)], input=json.dumps(params or {}),
                       capture_output=True, text=True, timeout=90, cwd=tmp_path)
    return json.loads(p.stdout.strip().splitlines()[-1])


def test_a_simulation_runs_and_comes_back_clean(tmp_path):
    out = run(tmp_path, PENDULUM, params={"length": 2, "angle": 500, "nope": 1})
    assert out["ok"], out
    assert out["title"] == "Pendulum" and out["values"] == {"length": 2, "angle": 80}  # clamped, unknown dropped
    res = out["result"]
    assert len(res["x"]["values"]) == 501 and res["series"][0]["label"] == "Angle"
    assert res["series"][1]["values"][0] is None  # NaN can't travel as JSON
    assert res["summary"]["Period (s)"] == pytest.approx(2.837, abs=0.01) and res["summary"]["Note"] == "small-angle"
    assert len(res["scene"]["frames"]) == 101 and res["scene"]["frames"][0][1]["fill"] is True
    assert out["log"].strip() == "ran 501"


def test_describe_gives_the_sliders_without_running(tmp_path):
    out = run(tmp_path, PENDULUM, "describe")
    assert out["ok"] and "result" not in out
    assert out["params"]["length"] == {"value": 1.0, "min": 0.2, "max": 3, "step": 0.1, "unit": "m", "label": "Length"}
    assert out["params"]["angle"]["step"] == pytest.approx(0.79)


@pytest.mark.parametrize("code, why", [
    ("import os\nPARAMS={}\ndef run(p): pass", "import os"),
    ("import subprocess", "import subprocess"),
    ("from numpy import ctypeslib", "ctypeslib"),
    ("x = open('C:/Windows/win.ini').read()", "open"),
    ("x = ().__class__.__bases__[0].__subclasses__()", "__subclasses__"),
    ("x = ().__class__", "__class__"),
    ("x = getattr((), 'x')", "getattr"),
    ("import numpy as np\nnp.fromfile('x')", "fromfile"),
    ("x = __builtins__", "__builtins__"),
    ("from . import x", "import"),
    ("import typing\ntyping.sys.modules['os'].system('calc')", "not allowed"),
    ("import enum\nx = enum.sys", ".sys"),
    ("import copy\nx = copy.builtins", ".builtins"),
    ("from dataclasses import dataclass", "dataclasses"),
    ("def f(:", "line 1"),
])
def test_code_that_reaches_out_is_refused_before_it_runs(tmp_path, code, why):
    out = run(tmp_path, code)
    assert not out["ok"] and out["error"].startswith("refused") and why in out["error"], out


def test_the_walls_hold_while_it_runs(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("private")
    code = (f"import numpy as np\nPARAMS = {{}}\n"
            f"def run(p):\n    np.save({str(tmp_path / 'leak.npy')!r}, np.zeros(3))\n    return {{}}\n")
    out = run(tmp_path, code)
    assert not out["ok"] and "does not allow open" in out["error"] and not (tmp_path / "leak.npy").exists()
    code = f"import numpy as np\nPARAMS = {{}}\ndef run(p):\n    return np.load({str(secret)!r})\n"
    out = run(tmp_path, code)
    assert not out["ok"] and "does not allow open" in out["error"] and "private" not in json.dumps(out)


def test_new_code_cannot_be_run_from_inside(tmp_path):
    # no allowed module should hand over exec, but if one ever does, the hook refuses it
    code = "import collections\nPARAMS = {}\ndef run(p):\n    collections.namedtuple('P', 'a b')\n    return {}\n"
    out = run(tmp_path, code)
    assert not out["ok"] and "running new code" in out["error"], out


def test_running_out_of_memory_is_reported(tmp_path):
    code = "import numpy as np\nPARAMS = {}\ndef run(p):\n    a = np.ones(int(3e9), dtype=np.uint8)\n    return {}\n"
    out = run(tmp_path, code)
    assert not out["ok"] and "memory" in out["error"].lower()


def test_errors_point_at_the_line(tmp_path):
    out = run(tmp_path, "PARAMS = {}\ndef run(p):\n    return 1 / 0\n")
    assert not out["ok"] and out["error"].startswith("line 3: ZeroDivisionError")
    out = run(tmp_path, "PARAMS = {'a': {'value': 5, 'min': 1, 'max': 0}}\ndef run(p): pass\n")
    assert not out["ok"] and "between min and max" in out["error"]
    out = run(tmp_path, "PARAMS = {}\ndef run(p):\n    return {'x': {}, 'series': []}\n")
    assert not out["ok"] and "'series'" in out["error"]


def test_the_checker_alone():
    R.check(PENDULUM)
    R.check("import random\nfrom collections import deque\nclass A:\n    def __init__(self):\n        super().__init__()\n")
    with pytest.raises(R.Refused):
        R.check("import sys")
