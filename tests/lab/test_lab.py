"""Simulations in the assistant: written by a (fake) model, run for real in the sandbox."""

from pathlib import Path

import pytest

from jammyvoice.lab import lab as L
from tests.lab.test_runner import PENDULUM
from tests.shipped import SHIPPED_CONFIG

BROKEN = "# title: Pendulum\nPARAMS = {}\ndef run(p):\n    return 1 / 0\n"


class Opened:
    def __init__(self):
        self.argv: list[list[str]] = []

    def __call__(self, argv):
        self.argv.append(argv)


def _assistant(tmp_path, replies: list[str], prism: Path | None = Path("C:/jc/release/PRISM.exe")):
    from tests.core.test_orchestrator import make

    a = make()
    opened = Opened()
    a.lab = L.Lab(tmp_path / "Jarvis Lab", opener=opened, prism_finder=lambda _o: prism)
    asked = []

    async def senior(system, user, n=3000):
        asked.append((system, user))
        return replies.pop(0)

    a._ask_senior = senior
    # the tools hold the Lab they were registered with: register again with this one
    for name in ("simulate", "simulate_edit"):
        a.registry.unregister(name)
    a._register_lab_with(a.lab)
    return a, asked, opened


async def _call(a, tool, args):
    return await a.registry.get(tool).run(a.registry.validate(tool, args))


async def test_simulate_writes_runs_and_opens_in_prism(tmp_path):
    a, asked, opened = _assistant(tmp_path, [f"```python\n{PENDULUM}```"])
    a._last_heard = "simulate a pendulum 1.5 m long"
    res = await _call(a, "simulate", {"description": "a pendulum"})
    assert res.ok, res.say
    assert res.say == "Here's the pendulum, sir: period 2.01 s. It's open in PRISM."
    assert (tmp_path / "Jarvis Lab" / "Pendulum.py").read_text() == PENDULUM
    assert asked[0][0] == L.SIM_SYSTEM and "1.5 m" in asked[0][1]
    assert opened.argv == [["C:\\jc\\release\\PRISM.exe", str((tmp_path / "Jarvis Lab" / "Pendulum.py").resolve())]]
    assert res.data["settings"] == {"length": 1.0, "angle": 30}


async def test_a_failing_simulation_goes_back_once_then_is_dropped(tmp_path):
    a, asked, opened = _assistant(tmp_path, [f"```python\n{BROKEN}```", f"```python\n{PENDULUM}```"])
    res = await _call(a, "simulate", {"description": "a pendulum"})
    assert res.ok and len(asked) == 2 and "ZeroDivisionError" in asked[1][1]
    a, asked, opened = _assistant(tmp_path / "b", [f"```python\n{BROKEN}```", "```python\nimport os\n```"])
    res = await _call(a, "simulate", {"description": "a pendulum"})
    assert not res.ok and "couldn't get that experiment to run" in res.say
    assert opened.argv == [] and not any((tmp_path / "b" / "Jarvis Lab").iterdir())


STILL = ("# title: Pendulum\nimport numpy as np\nPARAMS = {}\ndef run(p):\n    t = np.linspace(0, 1, 50)\n"
         "    return {'x': {'values': t}, 'series': [{'label': 'a', 'values': 0 * t}], 'summary': {'Period (s)': 0}}\n")


def test_doubts_catch_the_newtons_cradle_that_never_moved(tmp_path):
    """The real file Jarvis once made: the lifted ball flew away from the others and nothing collided."""
    lab = L.Lab(tmp_path)
    p = lab.save("Cradle", (Path(__file__).with_name("broken_cradle.py")).read_text(encoding="utf-8"))
    out = lab.run(p)
    assert out["ok"]
    wrong = L.doubts(out["result"])
    assert any("every summary result is 0" in w for w in wrong)
    assert any("outside bounds" in w for w in wrong)
    good = lab.run(lab.save("Pendulum", PENDULUM))
    assert L.doubts(good["result"]) == []


def test_doubts_on_their_own():
    flat = {"series": [{"values": [1, 1, 1]}], "summary": {"a": 0.0, "b": 0}}
    assert L.doubts(flat) == ["every line on the chart is flat: nothing changes over time", "every summary result is 0"]
    still = {"series": [{"values": [0, 1]}], "scene": {"frames": [[{"type": "circle", "x": 0, "y": 0}]] * 5}}
    assert L.doubts(still) == ["the animation never moves: the first, middle and last frames are identical"]
    assert L.doubts({}) == []


async def test_a_run_that_simulates_nothing_goes_back_and_the_fix_is_kept(tmp_path):
    a, asked, _ = _assistant(tmp_path, [f"```python\n{STILL}```", f"```python\n{PENDULUM}```"])
    res = await _call(a, "simulate", {"description": "a pendulum"})
    assert res.ok and res.say.startswith("Here's the pendulum, sir: period 2.01 s.")
    assert "every line on the chart is flat" in asked[1][1] and res.data["doubts"] == []
    assert (tmp_path / "Jarvis Lab" / "Pendulum.py").read_text() == PENDULUM


async def test_nothing_shows_in_prism_until_it_is_finished(tmp_path):
    """PRISM once showed a half-made file's error while Jarvis was still fixing it."""
    a, asked, _ = _assistant(tmp_path, [f"```python\n{BROKEN}```"])
    seen = []
    senior = a._ask_senior

    async def watching(system, user, n=3000):
        seen.append(([p.name for p in (tmp_path / "Jarvis Lab").glob("*.py") if not p.name.startswith(".")]
                     if (tmp_path / "Jarvis Lab").is_dir() else [], a.lab.last()))
        if len(seen) == 1:
            return await senior(system, user, n)
        return f"```python\n{PENDULUM}```"

    a._ask_senior = watching
    a.registry.unregister("simulate")
    a.registry.unregister("simulate_edit")
    a._register_lab_with(a.lab)
    res = await _call(a, "simulate", {"description": "a pendulum"})
    assert res.ok and seen[1] == ([], None)  # mid-fix: nothing for PRISM, no "last simulation"
    assert [p.name for p in (tmp_path / "Jarvis Lab").iterdir() if p.is_file()] == ["Pendulum.py"]


async def test_a_run_that_stays_wrong_is_kept_and_said_to_be_wrong(tmp_path):
    a, asked, opened = _assistant(tmp_path, [f"```python\n{STILL}```"] * 2 + ["```python\nimport os\n```"])
    res = await _call(a, "simulate", {"description": "a pendulum"})
    assert res.ok and len(asked) == 3 and opened.argv
    assert "runs, sir, but it doesn't look right yet: every line on the chart is flat" in res.say
    # the third try didn't even run: the better file stays
    assert (tmp_path / "Jarvis Lab" / "Pendulum.py").read_text() == STILL


async def test_edit_changes_the_named_experiment_as_a_new_file(tmp_path):
    longer = PENDULUM.replace('"value": 1.0', '"value": 2.0')
    a, asked, _ = _assistant(tmp_path, [f"```python\n{longer}```"])
    first = a.lab.save("Pendulum", PENDULUM)
    res = await _call(a, "simulate_edit", {"change": "make it 2 m long", "experiment": "Pendulum"})
    assert res.ok and res.say.startswith("Done, sir: the pendulum is updated: period 2.84 s.")
    assert first.read_text() == PENDULUM and (tmp_path / "Jarvis Lab" / "Pendulum (2).py").read_text() == longer
    assert asked[0][0] == L.EDIT_SYSTEM and PENDULUM.strip() in asked[0][1]
    res = await _call(a, "simulate_edit", {"change": "faster", "experiment": "rocket"})
    assert not res.ok and "can't find a simulation called rocket" in res.say


async def test_without_prism_it_is_saved(tmp_path):
    a, _, opened = _assistant(tmp_path, [f"```python\n{PENDULUM}```"], prism=None)
    res = await _call(a, "simulate", {"description": "a pendulum"})
    assert res.ok and res.say.endswith("It's saved in Jarvis Lab.") and opened.argv == []


def test_finds_prism_or_not(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "nowhere"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert L.find_prism("") is None and L.find_prism("off") is None
    built = tmp_path / "home" / "Desktop" / "APPS" / "jammycore" / "release" / "PRISM.exe"
    built.parent.mkdir(parents=True)
    built.write_text("")
    assert L.find_prism("") == built


def test_headline_reads_the_first_result():
    assert L.headline({"summary": {"Period (s)": 2.0064, "x": 1}}) == "period 2.01 s"
    assert L.headline({"summary": {"Peak infected": 1234567.8}}) == "peak infected 1,234,568"
    assert L.headline({}) == ""


def test_tools_are_safe_and_phrases_route():
    from jammyvoice.brain.fastpath import match
    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.policy import Policy, SafetyClass

    pol = Policy.from_config(load_config(SHIPPED_CONFIG).safety)
    assert pol.class_of("simulate") is SafetyClass.SAFE and pol.class_of("simulate_edit") is SafetyClass.SAFE
    hit = match("Hey Jarvis, simulate a pendulum 1.5 m long", set())
    assert hit.tool == "simulate" and "1.5 m" in hit.args["description"]
    assert match("run a simulation of a rumour spreading", set()).tool == "simulate"
    assert match("Make a simulation: two planets orbiting", set()).tool == "simulate"
    hit = match('Change my experiment "Pendulum (2)": add air resistance', set())
    assert hit.tool == "simulate_edit" and hit.args == {"change": "add air resistance", "experiment": "Pendulum (2)"}


@pytest.mark.parametrize("name", ["Pendulum", "pendulum.py", "the pendulum simulation"])
def test_named(tmp_path, name):
    lab = L.Lab(tmp_path)
    lab.save("Pendulum", PENDULUM)
    lab.save("Orbit", PENDULUM)
    assert lab.named(name).name == "Pendulum.py"
