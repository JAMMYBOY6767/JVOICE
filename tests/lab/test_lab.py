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
