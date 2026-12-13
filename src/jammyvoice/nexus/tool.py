"""The voice side of NEXUS: hand a job over, ask how it's going, get the result, cancel, answer, quiet, recall.

Registered only when NEXUS is switched on, so with it off the model is never offered something JARVIS can't do.
Everything that carries NEXUS's words back (jobs, result, recall) is outside text: the model treats it as
data, and any action after it in the same turn needs a yes.
"""

from collections.abc import Callable

from jammyvoice.nexus import NexusError
from jammyvoice.nexus.ledger import Record
from jammyvoice.tools import args as A
from jammyvoice.tools.registry import Registry, Tool, ToolArgError, ToolResult

KIND = {"scout": "research", "atlas": "your notes", "autopilot": "coding", "overwatch": "a desktop plan",
        "mentor": "a learning plan"}
STATE_SAID = {"queued": "waiting to start", "running": "working", "waiting_for_user": "waiting for you",
              "succeeded": "finished", "failed": "failed", "cancelled": "cancelled", "expired": "ran out of time",
              "unknown": "in a state I don't recognise"}


def register_nexus(reg: Registry, service, address: str, packet_for: Callable[[str], dict]) -> None:
    a = address

    def fail(e: NexusError) -> ToolResult:
        return ToolResult(False, {"error": e.message}, f"{e.message}, {a}.")

    def where(r: Record) -> str:
        pct = f", {round(r.progress * 100)} percent" if r.state == "running" and r.progress else ""
        return f"{r.name}: {STATE_SAID.get(r.state, r.state)}{pct}"

    # ---- hand a job over
    async def prepare(x: A.NexusDelegate) -> str:
        if not service.ready:
            raise ToolArgError("nexus_delegate", service.why or "NEXUS isn't connected")
        where_ = f" in {', '.join(x.folders)}" if x.folders else ""
        return f"Hand this to NEXUS as {KIND[x.capability]}{where_}: {x.objective[:120]}?"

    async def delegate(x: A.NexusDelegate) -> ToolResult:
        try:
            r = await service.delegate(x.objective, x.capability, list(x.folders), packet_for(x.objective))
        except NexusError as e:
            return fail(e)
        return ToolResult(True, {"job": r.name, "state": r.state},
                          f"Handed to NEXUS, {a}. I'll tell you when it's done.")

    reg.register(Tool(
        "nexus_delegate",
        "Hand a big, slow job to NEXUS, which works on it in the background and reports back later: research "
        "and write-ups, organising long-term notes, writing or fixing code, planning a desktop automation, a "
        "learning plan. Only when the user asks for NEXUS or for work that takes minutes; quick answers and "
        "single actions stay with you.",
        A.NexusDelegate, delegate, readback=lambda x: f"Hand this to NEXUS: {x.objective[:120]}?", prepare=prepare))

    # ---- how is it going
    async def jobs(_: A.NoArgs) -> ToolResult:
        if not service.ready and not service.ledger.jobs:
            return ToolResult(False, {"error": service.why}, f"{service.why}, {a}.")
        try:
            await service.refresh()
        except NexusError:
            pass  # the list as last known is still worth saying
        open_ = service.ledger.open()
        recent = [r for r in service.ledger.recent(5) if r.final][:3]
        data = {"open": [where(r) for r in open_], "recently_finished": [where(r) for r in recent],
                "connected": service.ready}
        if not open_:
            say = f"Nothing is running with NEXUS, {a}." + (f" Last: {where(recent[0])}." if recent else "")
        elif len(open_) == 1:
            say = f"NEXUS has one job, {a}: {where(open_[0])}."
        else:
            say = f"NEXUS has {len(open_)} jobs, {a}: " + "; ".join(where(r) for r in open_[:4]) + "."
        return ToolResult(True, data, say)

    reg.register(Tool("nexus_jobs", "What NEXUS is working on: open jobs, their progress, recently finished ones.",
                      A.NoArgs, jobs, untrusted_output=True))

    # ---- the result
    async def result(x: A.NexusJob) -> ToolResult:
        r = service.ledger.pick(x.job, lambda r: r.final)
        if r is None:
            return ToolResult(False, {"error": "no finished job"},
                              f"There's no finished NEXUS job{' like that' if x.job else ''}, {a}.")
        if r.state != "succeeded":
            return ToolResult(True, {"job": r.name, "state": r.state, "note": r.note},
                              f"{r.name} {STATE_SAID.get(r.state, r.state)}, {a}"
                              + (f": {r.note}." if r.note and r.state in ("failed", "expired") else "."))
        try:
            res = await service.result(r)
        except NexusError as e:
            return fail(e)
        refs = [f"{c['title']} {c['url']}".strip() for c in res.citations if c.get("title") or c.get("url")]
        show = res.details + ("\n\nSources:\n" + "\n".join(refs) if refs else "")
        return ToolResult(True, {"job": r.name, "summary": res.summary, "details": res.details[:4000],
                                 "artifacts": res.artifacts, "sources": refs[:10]},
                          res.summary or f"{r.name} is finished, {a}.", show=show or None)

    reg.register(Tool("nexus_result", "Read a finished NEXUS job's result (the latest, or the one the user names).",
                      A.NexusJob, result, untrusted_output=True))

    # ---- cancel
    async def cancel(x: A.NexusJob) -> ToolResult:
        r = service.ledger.pick(x.job, lambda r: not r.final)
        if r is None:
            return ToolResult(False, {"error": "nothing running"},
                              f"There's no NEXUS job{' like that' if x.job else ''} running, {a}.")
        try:
            r = await service.cancel(r)
        except NexusError as e:
            return fail(e)
        return ToolResult(True, {"job": r.name, "state": r.state}, f"Cancelled {r.name}, {a}.")

    reg.register(Tool("nexus_cancel", "Stop a NEXUS job (the latest running one, or the one the user names).",
                      A.NexusJob, cancel))

    # ---- answer its question
    async def answer(x: A.NexusAnswer) -> ToolResult:
        r = service.ledger.pick(x.job, lambda r: r.state == "waiting_for_user")
        if r is None:
            return ToolResult(False, {"error": "nothing waiting"}, f"NEXUS isn't waiting for an answer, {a}.")
        try:
            await service.answer(r, x.text)
        except NexusError as e:
            return fail(e)
        return ToolResult(True, {"job": r.name}, f"Passed that on to NEXUS, {a}.")

    reg.register(Tool("nexus_answer", "Give NEXUS the user's answer to the question a job asked.",
                      A.NexusAnswer, answer))

    # ---- quiet
    async def quiet(x: A.NexusQuiet) -> ToolResult:
        service.set_quiet(x.on)
        return ToolResult(True, {"quiet": x.on},
                          f"I'll keep NEXUS news to the screen, {a}." if x.on
                          else f"I'll tell you when NEXUS jobs finish, {a}.")

    reg.register(Tool("nexus_quiet", "Stop (true) or start again (false) announcing finished NEXUS jobs.",
                      A.NexusQuiet, quiet))

    # ---- recall from the long-term notes
    async def recall(x: A.NexusRecall) -> ToolResult:
        try:
            found = await service.recall(x.query)
        except NexusError as e:
            return fail(e)
        if not found:
            return ToolResult(True, {"found": []}, f"Nothing in the long-term notes about that, {a}.")
        return ToolResult(True, {"found": found}, f"Found {len(found)} note{'s' if len(found) != 1 else ''}, {a}.",
                          show="\n\n".join(f"{s['text']}\n({s['source']})" for s in found))

    reg.register(Tool("nexus_recall", "Look something up in the long-term notes NEXUS keeps (ATLAS): past research, "
                      "projects, decisions.", A.NexusRecall, recall, untrusted_output=True))
