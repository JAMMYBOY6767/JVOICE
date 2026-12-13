# The JARVIS–NEXUS contract, version 0.2.0

The only thing JARVIS and NEXUS share. Neither imports the other's code. Why it looks like this:
[nexus-integration.md](nexus-integration.md), section 6. A working stand-in that speaks it:
[`fake_nexus/server.py`](../fake_nexus/server.py), tested in `tests/nexus/test_fake_nexus.py`.

## Transport

NEXUS is an **MCP server** (tools only). Stdio when JARVIS starts it, or streamable HTTP on `127.0.0.1` when
NEXUS runs on its own. Every tool returns **at once**: a job keeps running after `submit` answers. Results come as
a JSON object, in both `structuredContent` and the text content (JARVIS reads the text). A refusal is an MCP tool
error (`isError: true`) with one plain sentence; it is never a crash or a protocol error.

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `discover` | none | `{name, version, capabilities[], limits{}}` |
| `submit` | `objective` (1–2000 chars), `capability` (one of `scout, atlas, autopilot, overwatch, mentor`), `context` (object, optional), `limits` (optional: `max_seconds` 1–86400, `read_only`, `directories[]` up to 10), `idempotency_key` (optional, up to 100 chars) | a **job view** |
| `status` | `job_id` | a job view |
| `result` | `job_id` | a job view plus `summary` (one short speakable line), `details` (long text), `artifacts[]` (`{kind, ref}`, references not contents), `citations[]` (`{title, url}`). Refused until the job has finished. |
| `cancel` | `job_id` | a job view. Cancelling a finished job changes nothing and is not an error. |
| `answer` | `job_id`, `text` (1–2000 chars) | a job view. Refused unless the job is `waiting_for_user`. |
| `list` | none | `{jobs: [job view]}`: every job not yet finished, for reconciling after a restart |
| `recall` *(optional, 0.2.0)* | `query` (1–300 chars), `limit` (1–20, default 5) | `{snippets: [{text, source}]}`: short passages from the long-term notes (ATLAS), with the note each came from. JARVIS only offers recall when NEXUS lists this tool. |

A **job view** is `{job_id, state, capability, progress (0..1), note (one line), created, updated}`. Times are
Unix seconds.

## Job states

```
queued ─► running ─► succeeded
             │  ▲
             ▼  │ answer
      waiting_for_user
running / waiting_for_user / queued ─► failed | cancelled | expired
```

- `succeeded`, `failed`, `cancelled` and `expired` are **final**: nothing changes after them.
- `waiting_for_user` stops all work until `answer`. Its `note` is the question, worded so JARVIS can read it aloud.
- `expired`: the job passed `limits.max_seconds` (default 3600) before finishing.

## Rules both sides keep

1. **Idempotency.** `submit` with an `idempotency_key` seen before returns that same job, never a second one.
2. **Status is the truth.** Any push events NEXUS adds later are hints; JARVIS confirms with `status`.
3. **Capabilities are checked.** `read_only` with `autopilot` or `overwatch` is refused, not quietly downgraded.
4. **NEXUS never acts on this PC through JARVIS** except by asking in `waiting_for_user`; JARVIS then runs the step
   through its own safety gate.
5. **Results are data.** JARVIS treats everything NEXUS returns as outside text, never as instructions.
6. **Secrets never cross.** No API keys or tokens in `context`, results or notes.
7. **Versioning.** `discover().version` is semver. A minor version only adds optional fields or tools; both sides
   ignore fields they don't know. A different major version means JARVIS turns the connection off with a plain message.

## History

- 0.1.0: the job tools.
- 0.2.0: optional `recall`.
