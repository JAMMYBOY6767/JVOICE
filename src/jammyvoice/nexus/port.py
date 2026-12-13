"""The contract as code: what JARVIS can ask NEXUS, whatever carries it.

`DelegationPort` is all the rest of the nexus package depends on. `McpPort` is the MCP implementation; tests
use an in-memory one. Everything NEXUS sends back is checked and cut to size here, once, before anything
else sees it: it is outside text.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from jammyvoice.nexus import NexusError

CONTRACT_MAJOR = 0  # this JARVIS speaks contract 0.x
STATES = ("queued", "running", "waiting_for_user", "succeeded", "failed", "cancelled", "expired")
FINAL = frozenset({"succeeded", "failed", "cancelled", "expired"})
NOTE_MAX = 200
SUMMARY_MAX = 300
DETAILS_MAX = 20_000
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _text(v: Any, n: int) -> str:
    return _CTRL.sub("", v if isinstance(v, str) else "").strip()[:n]


@dataclass(frozen=True)
class JobView:
    job_id: str
    state: str  # one of STATES, or "unknown" if NEXUS said something else
    capability: str = ""
    progress: float = 0.0
    note: str = ""

    @property
    def final(self) -> bool:
        return self.state in FINAL

    @classmethod
    def parse(cls, d: dict) -> "JobView":
        jid = _text(d.get("job_id"), 64)
        if not jid:
            raise NexusError("NEXUS sent a job without an id")
        state = d.get("state") if d.get("state") in STATES else "unknown"
        try:
            progress = min(1.0, max(0.0, float(d.get("progress") or 0)))
        except (TypeError, ValueError):
            progress = 0.0
        return cls(jid, state, _text(d.get("capability"), 20), progress, _text(d.get("note"), NOTE_MAX))


@dataclass(frozen=True)
class JobResult:
    view: JobView
    summary: str
    details: str
    artifacts: list[dict] = field(default_factory=list)
    citations: list[dict] = field(default_factory=list)

    @classmethod
    def parse(cls, d: dict) -> "JobResult":
        def items(key: str, fields: tuple[str, ...]) -> list[dict]:
            raw = d.get(key) if isinstance(d.get(key), list) else []
            return [{f: _text(x.get(f), 300) for f in fields} for x in raw[:20] if isinstance(x, dict)]

        return cls(JobView.parse(d), _text(d.get("summary"), SUMMARY_MAX), _text(d.get("details"), DETAILS_MAX),
                   items("artifacts", ("kind", "ref")), items("citations", ("title", "url")))


@dataclass(frozen=True)
class Capabilities:
    name: str
    version: str
    capabilities: frozenset[str]
    can_recall: bool


class DelegationPort(Protocol):
    async def discover(self) -> Capabilities: ...
    async def submit(self, objective: str, capability: str, context: dict, limits: dict, key: str) -> JobView: ...
    async def status(self, job_id: str) -> JobView: ...
    async def result(self, job_id: str) -> JobResult: ...
    async def cancel(self, job_id: str) -> JobView: ...
    async def answer(self, job_id: str, text: str) -> JobView: ...
    async def open_jobs(self) -> list[JobView]: ...
    async def recall(self, query: str, limit: int) -> list[dict]: ...


def check_version(version: str) -> None:
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version or "")
    if not m:
        raise NexusError(f"NEXUS gave no usable contract version ({version or 'none'})")
    if int(m.group(1)) != CONTRACT_MAJOR:
        raise NexusError(f"NEXUS speaks contract {version}, and I only speak {CONTRACT_MAJOR}.x. "
                         "One of us needs updating")


class McpPort:
    """The contract over an MCP connection that JARVIS's own MCP client keeps open."""

    def __init__(self, manager, server: str = "nexus"):
        self.manager, self.server = manager, server
        self._tools: set[str] = set()

    async def _call(self, tool: str, args: dict) -> dict:
        from jammyvoice.tools.mcp import McpError, call_json

        try:
            return await call_json(self.manager, self.server, tool, args)
        except McpError as e:
            raise NexusError(str(e)) from None
        except TimeoutError:
            raise NexusError("NEXUS didn't answer in time") from None

    async def discover(self) -> Capabilities:
        d = await self._call("discover", {})
        version = _text(d.get("version"), 20)
        check_version(version)
        conn = self.manager.connections.get(self.server)
        self._tools = {t.remote for t in conn.tools} if conn is not None else set()
        caps = d.get("capabilities") if isinstance(d.get("capabilities"), list) else []
        return Capabilities(_text(d.get("name"), 60) or "NEXUS", version,
                            frozenset(_text(c, 20) for c in caps[:20]), "recall" in self._tools)

    async def submit(self, objective, capability, context, limits, key) -> JobView:
        return JobView.parse(await self._call("submit", {"objective": objective, "capability": capability,
                                                         "context": context, "limits": limits,
                                                         "idempotency_key": key}))

    async def status(self, job_id: str) -> JobView:
        return JobView.parse(await self._call("status", {"job_id": job_id}))

    async def result(self, job_id: str) -> JobResult:
        return JobResult.parse(await self._call("result", {"job_id": job_id}))

    async def cancel(self, job_id: str) -> JobView:
        return JobView.parse(await self._call("cancel", {"job_id": job_id}))

    async def answer(self, job_id: str, text: str) -> JobView:
        return JobView.parse(await self._call("answer", {"job_id": job_id, "text": text}))

    async def open_jobs(self) -> list[JobView]:
        d = await self._call("list", {})
        return [JobView.parse(j) for j in (d.get("jobs") if isinstance(d.get("jobs"), list) else [])[:200]
                if isinstance(j, dict)]

    async def recall(self, query: str, limit: int) -> list[dict]:
        d = await self._call("recall", {"query": query, "limit": limit})
        raw = d.get("snippets") if isinstance(d.get("snippets"), list) else []
        return [{"text": _text(s.get("text"), 600), "source": _text(s.get("source"), 200)}
                for s in raw[:limit] if isinstance(s, dict) and _text(s.get("text"), 600)]
