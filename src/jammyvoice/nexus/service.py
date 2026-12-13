"""Follows the jobs handed to NEXUS and decides what to say about them.

- Connects, checks the contract version, then reconciles the ledger with NEXUS (jobs from before a restart).
- Polls open jobs (fast while things change, slower while they don't). Status is the truth.
- Says when a job finishes, fails or needs you, through `speak`, which declines while JARVIS is busy:
  then the news waits for the next round, so it is never said over a conversation or a game, and never lost.
- Several pieces of news at once become one line. "Quiet" mutes finished and failed; a job that needs you is
  still shown on screen.
"""

import asyncio
import hashlib
import logging
import time
from collections.abc import Awaitable, Callable

from jammyvoice.nexus import NexusError
from jammyvoice.nexus.context import fingerprint
from jammyvoice.nexus.ledger import Ledger, Record
from jammyvoice.nexus.port import Capabilities, DelegationPort, JobResult

log = logging.getLogger(__name__)
LOST_S = 600.0  # NEXUS silent this long while jobs are open: they are given up as lost
WRITES = ("autopilot", "overwatch")  # the capabilities that may change things; everything else is read-only


class NexusService:
    def __init__(self, port: DelegationPort, ledger: Ledger, cfg, address: str,
                 emit: Callable[..., None], speak: Callable[[list[str]], Awaitable[bool]],
                 now: Callable[[], float] = time.time, sleep=asyncio.sleep):
        self.port, self.ledger, self.cfg, self.a = port, ledger, cfg, address
        self.emit, self.speak, self.now, self._sleep = emit, speak, now, sleep
        self.caps: Capabilities | None = None
        self.why = "NEXUS is still connecting"
        self._down_since: float | None = None
        self._wake = asyncio.Event()
        self.reopen: Callable[[], Awaitable[None]] | None = None  # set up the connection again, if it dropped

    @property
    def ready(self) -> bool:
        return self.caps is not None

    # ---------- connection
    async def connect(self) -> bool:
        try:
            self.caps = await self.port.discover()
        except NexusError as e:
            self.caps, self.why = None, e.message
            log.warning("nexus not ready", extra={"reason": e.message})
            self._publish()
            if self.reopen is not None:
                try:
                    await self.reopen()  # ready for the next try
                except Exception:
                    log.debug("nexus reopen failed", exc_info=True)
            return False
        self.why = ""
        log.info("nexus ready", extra={"nexus": self.caps.name, "version": self.caps.version,
                                       "capabilities": sorted(self.caps.capabilities)})
        await self.poll_once()  # reconcile: jobs from before a restart are brought up to date
        self._publish()
        return True

    async def run(self) -> None:
        """The background loop. Never raises: NEXUS failing must not affect anything else."""
        interval = self.cfg.poll_s
        while True:
            try:
                if not self.ready:
                    await self.connect()
                    changed = False
                else:
                    changed = await self.poll_once()
                await self.deliver()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("nexus loop failed; carrying on")
                changed = False
            if not self.ready or not self.ledger.open():
                interval = self.cfg.poll_max_s
            else:
                interval = self.cfg.poll_s if changed else min(self.cfg.poll_max_s, interval * 1.5)
            if self.ledger.untold():
                interval = min(interval, 2.0)  # news is waiting for a quiet moment: look again soon
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), interval)
            except TimeoutError:
                pass

    # ---------- following jobs
    async def poll_once(self) -> bool:
        changed = False
        for r in self.ledger.open():
            try:
                view = await self.port.status(r.job_id)
            except NexusError as e:
                if "no such job" in e.message.lower():
                    self.ledger.end(r.job_id, "failed", "NEXUS lost track of it")
                    changed = True
                    continue
                self._down_since = self._down_since or self.now()
                if self.now() - self._down_since >= LOST_S:
                    for o in self.ledger.open():
                        self.ledger.end(o.job_id, "failed", "I lost contact with NEXUS")
                    self.caps, self.why = None, f"NEXUS stopped answering ({e.message})"
                    self._down_since = None
                    changed = True
                break  # it isn't answering: don't hammer it with the rest this round
            self._down_since = None
            res = self.ledger.update(view)
            if res is not None and res[1]:
                changed = True
        if changed:
            self._publish()
        return changed

    async def deliver(self) -> None:
        news = self.ledger.untold()
        if not news:
            return
        a = self.a.capitalize()
        needs = [r for r in news if r.state == "waiting_for_user"]
        done = [r for r in news if r.state == "succeeded"]
        failed = [r for r in news if r.state in ("failed", "expired")]
        if self.ledger.quiet or not self.cfg.announce:
            for r in done + failed:
                self.ledger.mark_told(r.job_id)  # muted: kept in the list, not said
            done, failed = [], []
            if self.ledger.quiet:
                for r in needs:  # still on screen, not spoken
                    self.emit("nexus_needs", job=r.name, question=r.note)
                    self.ledger.mark_told(r.job_id)
                needs = []
        lines = [f"{a}, NEXUS needs you about {r.name}: {r.note or 'it has a question'}" for r in needs]
        if len(done) == 1:
            lines.append(f"{a}, NEXUS has finished {done[0].name}. Shall I read it?")
        elif done:
            lines.append(f"{a}, {len(done)} NEXUS jobs have finished. Ask me for the results.")
        if len(failed) == 1:
            r = failed[0]
            lines.append(f"{a}, NEXUS couldn't finish {r.name}: {r.note or r.state}.")
        elif failed:
            lines.append(f"{a}, {len(failed)} NEXUS jobs didn't finish.")
        if not lines:
            return
        if await self.speak(lines):
            for r in needs + done + failed:
                self.ledger.mark_told(r.job_id)
            self._publish()

    # ---------- what the tools ask for
    def _need_ready(self) -> Capabilities:
        if self.caps is None:
            raise NexusError(self.why or "NEXUS isn't connected")
        return self.caps

    async def delegate(self, objective: str, capability: str, folders: list[str], packet: dict) -> Record:
        caps = self._need_ready()
        if capability not in caps.capabilities:
            raise NexusError(f"NEXUS can't do {capability} work yet")
        limits: dict = {"max_seconds": self.cfg.job_minutes * 60, "read_only": capability not in WRITES}
        if folders:
            if capability not in WRITES:
                raise NexusError("folders are only for coding or desktop jobs")
            limits["directories"] = list(folders)
        # the same request again within the minute (a repeat, a retry) is the same job
        key = hashlib.sha256(f"{capability}|{objective.strip().lower()}|{int(self.now() // 60)}".encode()).hexdigest()[:24]
        view = await self.port.submit(objective, capability, packet, limits, key)
        r = self.ledger.add(view, objective)
        log.info("nexus job handed over", extra={"job": r.job_id, "capability": capability,
                                                 "objective_chars": len(objective), **fingerprint(packet)})
        self._publish()
        self._wake.set()  # start following it now
        return r

    async def refresh(self) -> None:
        if self.ready:
            await self.poll_once()

    async def result(self, r: Record) -> JobResult:
        self._need_ready()
        res = await self.port.result(r.job_id)
        self.ledger.update(res.view)
        self.ledger.mark_told(r.job_id)  # asked for it: no need to announce it
        self._publish()
        return res

    async def cancel(self, r: Record) -> Record:
        self._need_ready()
        view = await self.port.cancel(r.job_id)
        self.ledger.update(view)
        self.ledger.mark_told(r.job_id)
        self._publish()
        return self.ledger.jobs[r.job_id]

    async def answer(self, r: Record, text: str) -> Record:
        self._need_ready()
        view = await self.port.answer(r.job_id, text)
        self.ledger.update(view)
        self._publish()
        self._wake.set()
        return self.ledger.jobs[r.job_id]

    async def recall(self, query: str, limit: int = 5) -> list[dict]:
        caps = self._need_ready()
        if not caps.can_recall:
            raise NexusError("NEXUS has no long-term notes to search yet")
        return await self.port.recall(query, limit)

    def set_quiet(self, on: bool) -> None:
        self.ledger.set_quiet(on)
        self._publish()

    def _publish(self) -> None:
        self.emit("nexus", ready=self.ready, why=self.why, quiet=self.ledger.quiet,
                  jobs=[{"job": r.name, "capability": r.capability, "state": r.state,
                         "progress": r.progress, "note": r.note} for r in self.ledger.recent(10)])
