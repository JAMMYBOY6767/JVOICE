"""The voice side of the lab: "simulate a pendulum with air resistance", "add drag to it".

The senior model writes the simulation, the sandbox runs it. When it fails, or runs but plainly doesn't
simulate anything (flat lines, all-zero results, a still picture: see lab.doubts), the model gets the
problem back, up to twice. A run that still looks wrong is kept but said to be wrong. A file that never runs is deleted, so "the last simulation" is always one that works.
Finished experiments open in PRISM, JammyCORE's simulation lab.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable

from jammyvoice.lab import lab as L
from jammyvoice.tools import args as A
from jammyvoice.tools.registry import Registry, Tool, ToolResult

log = logging.getLogger(__name__)


def register_lab(reg: Registry, lab: L.Lab, address: str, ask_senior: Callable[[str, str, int], Awaitable[str]],
                 heard_too: Callable[[str], str], early: Callable[[str], None], blocking) -> None:
    a = address

    async def design(system: str, request: str, fallback_title: str, old) -> ToolResult:
        early(f"Setting up the experiment now, {a}.")
        ask, path, done = request, None, None
        # the best file so far: one that ran; it is kept even if a later try is worse
        best: tuple[str, dict, list[str]] | None = None
        try:
            for attempt in range(L.TRIES):
                try:
                    reply = await ask_senior(system, ask, L.MAX_TOKENS)
                except Exception:  # noqa: BLE001
                    log.warning("simulate: the model didn't answer", exc_info=True)
                    break
                code = L.extract_code(reply)
                if L.cut_off(reply):
                    ask = f"{request}\n\nYour last reply was cut off before the end of the file. Write it again, shorter."
                    continue
                if not code.strip():
                    ask = f"{request}\n\nYour last reply had no code. Reply with one ```python block."
                    continue
                if path is None:
                    path = await blocking(lab.draft, code)  # hidden from PRISM until it's finished
                else:
                    await blocking(lab.rewrite, path, code)
                done = await blocking(lab.run, path)
                if done.get("ok"):
                    wrong = L.doubts(done.get("result") or {})
                    if best is None or len(wrong) <= len(best[2]):
                        best = (code, done, wrong)
                    if not wrong:
                        break
                    problem = "it ran, but the results show it doesn't simulate the thing: " + "; ".join(wrong)
                else:
                    problem = "it failed in the sandbox: " + done.get("error", "it failed")
                log.info("simulate: try rejected", extra={"attempt": attempt + 1, "problem": problem[:300]})
                ask = (f"{request}\n\nYour last file {problem}\nThe file was:\n```python\n{code}\n```\n"
                       "Find the cause (missing forces, wrong starting state, wrong sign, bounds) and reply with the "
                       "whole corrected file.")
        except asyncio.CancelledError:
            if path is not None:
                lab.discard(path)
            raise
        if best is None or done is None:
            if path is not None:
                await blocking(lab.discard, path)
            return ToolResult(False, {"error": (done or {}).get("error", "no answer")[:300]},
                              f"I couldn't get that experiment to run, {a}. Try describing it a little differently.")
        code, done, wrong = best  # a later, worse try never replaces it
        await blocking(lab.rewrite, path, code)
        path = await blocking(lab.publish, path, L.title_of(code, fallback_title))
        try:
            app = await blocking(lab.open, path)
        except OSError:
            log.warning("simulate: couldn't open PRISM", exc_info=True)
            app = None
        result = done.get("result", {})
        said = re.sub(r"\s*\(\d+\)$", "", path.stem).lower()
        head = L.headline(result)
        where = f" It's open in {app}." if app else f" It's saved in {lab.folder.name}."
        line = (f"Done, {a}: the {said} is updated" if old is not None else f"Here's the {said}, {a}") + \
               (f": {head}." if head else ".") + where
        if wrong:
            # honest: it runs, but the checks say it doesn't behave like the real thing
            line = (f"The {said} runs, {a}, but it doesn't look right yet: {wrong[0]}.{where} "
                    "Tell me what's off and I'll fix it.")
        log.info("simulate", extra={"file": path.name, "edit": old is not None, "ms": done.get("ms"),
                                    "doubts": len(wrong)})
        summary = result.get("summary") or {}
        return ToolResult(True, {"title": path.stem, "file": str(path), "summary": summary, "doubts": wrong,
                                 "settings": {k: v["value"] for k, v in (done.get("params") or {}).items()}},
                          line, show="\n".join(f"{k}: {v}" for k, v in summary.items()) or None)

    async def simulate(x: A.Simulate) -> ToolResult:
        return await design(L.SIM_SYSTEM, f"Simulate this: {heard_too(x.description)}",
                            " ".join(x.description.split()[:5]), None)

    async def simulate_edit(x: A.SimulateEdit) -> ToolResult:
        old = await blocking(lab.named, x.experiment) if x.experiment.strip() else await blocking(lab.last)
        if old is None:
            if x.experiment.strip():
                return ToolResult(False, {}, f"I can't find a simulation called {x.experiment}, {a}.")
            return ToolResult(False, {}, f"There's no simulation to change yet, {a}. Ask me to simulate something first.")
        try:
            current = (await blocking(old.read_text, "utf-8"))[:L.MAX_CODE]
        except (OSError, UnicodeDecodeError):
            return ToolResult(False, {}, f"I couldn't read {old.stem}, {a}.")
        request = f"The current file, {old.name}:\n```python\n{current}\n```\n\nThe change: {heard_too(x.change)}"
        return await design(L.EDIT_SYSTEM, request, old.stem, old)

    reg.register(Tool(
        "simulate", "Build and run a simulation or experiment and show it in PRISM, the lab: physics (pendulums, "
        "orbits, projectiles, springs), biology and epidemics, money and growth, traffic, games of chance. It "
        "writes the simulation, runs it walled off from the PC, and opens live charts, an animation and sliders. "
        "Put every value the user gave in the description. Never write simulation code yourself.",
        A.Simulate, simulate))
    reg.register(Tool(
        "simulate_edit", "Change a simulation in the Jarvis Lab folder (Documents/Jarvis Lab): the last one made, or "
        "one the user names ('add air resistance', 'plot the energy too'). Saves it as a new version and shows it in "
        "PRISM. A request that starts 'Change my experiment \"<name>\":' comes from PRISM: pass <name> as "
        "experiment.", A.SimulateEdit, simulate_edit))
