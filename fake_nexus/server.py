"""Fake NEXUS: a stand-in that speaks the JARVIS-NEXUS contract (docs/nexus-contract.md) over MCP stdio.

It does no real work. It exists so JARVIS's side of the integration can be built and tested before
NEXUS is ready, and so the real NEXUS can be checked against the same contract later.

Standard library only, and it imports nothing from JammyVoice: the two sides share a contract, not code.

Run:  python -I fake_nexus/server.py      (JARVIS starts it as an MCP server; see fake_nexus/README.md)

How a job behaves, chosen by words in the objective:
  ordinary text       runs, reports progress, succeeds with a made-up summary
  contains "[fail]"   fails halfway through
  contains "[ask]"    stops halfway in waiting_for_user until `answer` is called, then carries on

Time is simulated lazily: nothing runs in the background, a job's progress is worked out from the clock
each time it is asked about. Knobs (environment variables, fake-only, not part of the contract):
  FAKE_NEXUS_DURATION   seconds of work a job takes (default 20)
  FAKE_NEXUS_STATE      a JSON file to keep jobs in, so they survive a restart (default: memory only)
  FAKE_NEXUS_LOG        a file every request is appended to (for tests)
"""

import json
import os
import sys
import time
import uuid

VERSION = "0.2.0"  # contract version (semver)
PROTOCOL = "2025-06-18"
CAPABILITIES = ["scout", "atlas", "autopilot", "overwatch", "mentor"]
FINAL = {"succeeded", "failed", "cancelled", "expired"}
MAX_JOBS = 200
DURATION = float(os.environ.get("FAKE_NEXUS_DURATION") or 20)
STATE = os.environ.get("FAKE_NEXUS_STATE")
LOG = os.environ.get("FAKE_NEXUS_LOG")

_JOB_ID = {"type": "string", "minLength": 1, "maxLength": 64}
TOOLS = [
    {"name": "discover", "description": "What this NEXUS can do and which contract version it speaks.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "submit", "description": "Start a job toward an objective. Returns at once with a job id; the job runs on.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["objective", "capability"],
                     "properties": {
                         "objective": {"type": "string", "minLength": 1, "maxLength": 2000},
                         "capability": {"type": "string", "enum": CAPABILITIES},
                         "context": {"type": "object"},
                         "limits": {"type": "object", "additionalProperties": False, "properties": {
                             "max_seconds": {"type": "number", "minimum": 1, "maximum": 86400},
                             "read_only": {"type": "boolean"},
                             "directories": {"type": "array", "maxItems": 10,
                                             "items": {"type": "string", "maxLength": 300}}}},
                         "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 100}}}},
    {"name": "status", "description": "A job's state and progress.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["job_id"],
                     "properties": {"job_id": _JOB_ID}}},
    {"name": "result", "description": "A finished job's output: a short spoken summary, details, artifacts, citations.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["job_id"],
                     "properties": {"job_id": _JOB_ID}}},
    {"name": "cancel", "description": "Stop a job.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["job_id"],
                     "properties": {"job_id": _JOB_ID}}},
    {"name": "answer", "description": "Reply to a job that is waiting for the user.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["job_id", "text"],
                     "properties": {"job_id": _JOB_ID, "text": {"type": "string", "minLength": 1, "maxLength": 2000}}}},
    {"name": "list", "description": "Every job that hasn't finished, for reconciling after a restart.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "recall", "description": "Look something up in the long-term notes (ATLAS).",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["query"],
                     "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 300},
                                    "limit": {"type": "integer", "minimum": 1, "maximum": 20}}}},
]


class Refused(Exception):
    """A request the contract says no to: returned as an MCP tool error, never a crash."""


def now() -> float:
    return time.time()


# ---------- jobs
def load() -> dict:
    if not STATE:
        return {}
    try:
        with open(STATE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(jobs: dict) -> None:
    if not STATE:
        return
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(jobs, f)
    os.replace(tmp, STATE)  # whole file or nothing


def advance(j: dict) -> None:
    """Bring a job up to the present: add the work done since it was last looked at, then apply its script."""
    t = now()
    if j["state"] in ("queued", "running"):
        j["work"] += t - j["seen"]
        j["state"] = "running"
    j["seen"] = t
    if j["state"] in FINAL:
        return
    if t - j["created"] > j["max_seconds"]:
        j.update(state="expired", note="ran out of time", updated=t)
        return
    half = DURATION / 2
    obj = j["objective"].lower()
    if j["state"] == "running" and j["work"] >= half:
        if "[fail]" in obj:
            j["work"] = half
            j.update(state="failed", note="the fake was told to fail", updated=t)
            return
        if "[ask]" in obj and not j.get("answer"):
            j["work"] = half
            j.update(state="waiting_for_user", note="Which one should I focus on?", updated=t)
            return
    if j["state"] == "running" and j["work"] >= DURATION:
        j["work"] = DURATION
        j.update(state="succeeded", note="done", updated=t)
        return
    if j["state"] == "running":
        j["note"] = "working" if j["work"] < half else "nearly there"
        j["updated"] = t


def view(j: dict) -> dict:
    return {"job_id": j["id"], "state": j["state"], "capability": j["capability"],
            "progress": round(min(1.0, j["work"] / DURATION), 2) if DURATION else 1.0,
            "note": j["note"], "created": j["created"], "updated": j["updated"]}


def job(jobs: dict, args: dict) -> dict:
    j = jobs.get(args.get("job_id"))
    if j is None:
        raise Refused("no such job")
    advance(j)
    return j


def call(jobs: dict, name: str, args: dict) -> dict:
    if name == "discover":
        return {"name": "fake-nexus", "version": VERSION, "capabilities": CAPABILITIES,
                "limits": {"max_objective_chars": 2000, "max_jobs": MAX_JOBS}}
    if name == "submit":
        key = args.get("idempotency_key")
        if key:
            for j in jobs.values():
                if j.get("key") == key:
                    advance(j)
                    return view(j)  # the same request twice is the same job
        if len([j for j in jobs.values() if j["state"] not in FINAL]) >= MAX_JOBS:
            raise Refused("too many jobs running")
        limits = args.get("limits") or {}
        if limits.get("read_only") and args["capability"] in ("autopilot", "overwatch"):
            raise Refused(f"{args['capability']} can't do anything read-only")
        t = now()
        j = {"id": uuid.uuid4().hex[:12], "key": key, "objective": args["objective"],
             "capability": args["capability"], "limits": limits,
             "context_chars": len(json.dumps(args.get("context") or {})),
             "max_seconds": float(limits.get("max_seconds") or 3600),
             "state": "queued", "note": "queued", "work": 0.0, "seen": t, "created": t, "updated": t}
        jobs[j["id"]] = j
        return view(j)
    if name == "status":
        return view(job(jobs, args))
    if name == "result":
        j = job(jobs, args)
        if j["state"] not in FINAL:
            raise Refused(f"the job isn't finished ({j['state']})")
        out = view(j)
        if j["state"] == "succeeded":
            topic = j["objective"].replace("[ask]", "").strip()
            out.update(summary=f"Finished: {topic[:120]}.",
                       details=f"(fake) A full {j['capability']} report on: {topic}"
                               + (f"\nYou asked me to focus on: {j['answer']}" if j.get("answer") else ""),
                       artifacts=[{"kind": "note", "ref": f"ATLAS/fake-{j['id']}.md"}],
                       citations=[{"title": "Example source", "url": "https://example.com/"}])
        else:
            out.update(summary=f"The job {j['state']}: {j['note']}.", details="", artifacts=[], citations=[])
        return out
    if name == "cancel":
        j = job(jobs, args)
        if j["state"] not in FINAL:
            j.update(state="cancelled", note="cancelled", updated=now())
        return view(j)
    if name == "answer":
        j = job(jobs, args)
        if j["state"] != "waiting_for_user":
            raise Refused(f"the job isn't waiting for an answer ({j['state']})")
        j["answer"] = args["text"][:2000]
        j.update(state="running", note="carrying on", updated=now(), seen=now())
        return view(j)
    if name == "recall":
        # the fake's "long-term notes" are the jobs it finished: a note per job, found by shared words
        want = {w for w in args["query"].lower().split() if len(w) > 2}
        hits = []
        for j in jobs.values():
            advance(j)
            words = set(j["objective"].lower().split())
            if j["state"] == "succeeded" and want & words:
                hits.append((len(want & words), j))
        hits.sort(key=lambda h: -h[0])
        return {"snippets": [{"text": f"(fake) Notes on {j['objective'][:200]}", "source": f"ATLAS/fake-{j['id']}.md"}
                             for _, j in hits[:int(args.get("limit") or 5)]]}
    if name == "list":
        for j in jobs.values():
            advance(j)
        return {"jobs": [view(j) for j in jobs.values() if j["state"] not in FINAL]}
    raise Refused(f"no tool called {name}")


# ---------- MCP over stdio (newline-delimited JSON-RPC)
def send(msg: dict) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def handle(jobs: dict, msg: dict) -> dict | None:
    if not isinstance(msg, dict) or "id" not in msg:
        return None  # a notification: nothing to answer
    m, rid = msg.get("method"), msg["id"]
    if m == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
            "serverInfo": {"name": "fake-nexus", "version": VERSION}}}
    if m == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if m == "tools/call":
        p = msg.get("params") or {}
        try:
            out = call(jobs, p.get("name"), p.get("arguments") or {})
            save(jobs)
            res = {"content": [{"type": "text", "text": json.dumps(out)}], "structuredContent": out}
        except Refused as e:
            res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except (KeyError, TypeError, ValueError) as e:  # bad arguments: refuse, never crash
            res = {"content": [{"type": "text", "text": f"bad arguments ({type(e).__name__})"}], "isError": True}
        return {"jsonrpc": "2.0", "id": rid, "result": res}
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "no such method"}}


def main() -> None:
    jobs = load()
    print(f"fake NEXUS {VERSION} ready ({len(jobs)} saved jobs)", file=sys.stderr, flush=True)
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}})
            continue
        if LOG:
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"method": msg.get("method") if isinstance(msg, dict) else None,
                                    "params": msg.get("params") if isinstance(msg, dict) else None}) + "\n")
        reply = handle(jobs, msg)
        if reply is not None:
            send(reply)


if __name__ == "__main__":
    main()
