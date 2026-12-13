# JARVIS and NEXUS: integration architecture

Status: **design only, nothing implemented.** NEXUS's own architecture is not final, so this document pins down
JARVIS's side and a small, neutral contract in the middle. Everything NEXUS-specific is a proposal to be
checked against NEXUS when it settles.

Written against JammyVoice as of 2026-12-13. Every "exists today" claim below names the file it comes from.

## 1. Shape of the answer

- **JARVIS stays the front door.** Voice, wake word, personality, screen awareness, the safety gate and
  conversation remain here. NEXUS never talks to the user directly.
- **NEXUS is a worker behind a narrow contract.** JARVIS hands it an *objective*, NEXUS reports *progress*,
  JARVIS retrieves a *result*. Nothing else crosses the line.
- **One new, optional package on the JARVIS side (`nexus/`)** holds the whole integration: a client, a job
  ledger and a context builder. With `nexus.enabled: false` (the default) it is never imported, and JARVIS
  behaves exactly as it does today.
- **NEXUS needs nothing from JARVIS's code.** It only needs to speak the contract in section 6.

```
 you ─► JARVIS (voice, persona, gate, screen)
            │  objective + context packet            ▲ progress / result (untrusted data)
            ▼                                        │
        nexus/ adapter (client, job ledger, context builder)      <- the only JARVIS code that knows NEXUS
            │  MCP tools (commands)  +  event channel (progress)
            ▼
        NEXUS (ATLAS, OVERWATCH, SCOUT, AUTOPILOT, MENTOR)        <- separate process, separate repo
```

## 2. JARVIS components that can integrate with NEXUS

| JARVIS today | Where | Role in the integration |
|---|---|---|
| MCP client: each server's tools become registered tools, with a safety class, schema-checked arguments, untrusted output, 30 s connect and 60 s call timeouts | `tools/mcp.py`, `mcp:` in `config.yaml` | The **command channel**. NEXUS can be added as an MCP server today and its tools appear as `mcp__nexus__*`, unlisted ones defaulting to CONFIRM. Only the *tools* part of MCP is used: no notifications, resources or progress. |
| Tool registry (`Tool`, `ToolResult`, `untrusted_output`, `prepare`/`readback`) | `tools/registry.py` | Delegation tools are ordinary tools, so they get validation, read-backs and logging for free. |
| Safety gate and policy: SAFE / CONFIRM / BLOCKED, taint after outside text, hard-blocked and always-confirm sets | `safety/gate.py`, `safety/policy.py` | Stays the **only** authority over what happens on this PC, whoever asked. NEXUS output is outside text. |
| Untrusted-text wrapping | `safety/untrusted.py` | Everything NEXUS returns is wrapped as `untrusted_data` before the model sees it. |
| Event bus (`Event`, `publish_threadsafe`, slow subscribers lose the oldest) | `core/events.py` | **Progress fan-out**: job events are published here, so the overlay, JammyHub, the hand-camera view and logs all see them with no new plumbing. |
| Local API on `127.0.0.1:8767`: token auth, `WS /events`, `command` and `stop` messages, origin checks | `api/server.py` | The **reverse channel** if NEXUS ever needs to ask JARVIS to do something. Should get its own narrow token and origin (section 7), not the hub's. |
| Turn origins `voice, typed, fast, api, followup, phone` | `safety/gate.py` (`TurnContext`) | Gets one more origin, `nexus`, so logs and gate rules can treat delegated requests as what they are. |
| Proactive speech: `_announce()` speaks timer and reminder results, only when idle or in follow-up | `core/orchestrator.py` | The **result delivery path**. Today it silently does nothing when a turn is running (the scheduler simply retries on its next tick, because the item stays due), so job results need their own retry queue. |
| Scheduler (timers and reminders persisted in `data/reminders.json`) | `tools/scheduler.py` | The pattern for a **persistent job ledger**: file-backed, clock injected, nothing here speaks. |
| Long-term facts: up to 200 short facts, secrets refused, handed to the model as notes not instructions | `tools/longmemory.py` | JARVIS's **small personal memory**. Stays; NEXUS's ATLAS is the deep store (section 4). |
| Session memory trimmed to a token budget | `brain/memory.py` | Short-term conversation context. Stays JARVIS-only; a slice of it feeds the context packet. |
| The vault: Obsidian notes with dedupe, alias merging, a contradiction **Review Queue** | `tools/knowledge.py`, `tools/visualize.py`, `visualize.vault` | A ready-made, human-readable **interchange format** and review workflow for ATLAS (section 4). |
| Learning engine, lexicon, taste profile | `core/lexicon.py`, `music/taste.py` | Voice- and music-specific. Stay in JARVIS. Not shared. |
| Escalation (`escalate` tool, tier 1 to tier 2), tiers 0/1/2 | `brain/router.py`, `brain/agent.py` | A natural place for a **"delegate"** decision: tier 0 and 1 stay local; heavy objectives go to NEXUS. |
| Tutorial mode (screen watching, next-step coaching) | `core/tutor.py` | Overlaps MENTOR. JARVIS keeps the live screen-watching; MENTOR owns the curriculum and progress (section 5). |
| Desktop tools: apps, windows, volume, hand control, hand camera, `run_command` | `tools/apps.py`, `tools/gesture.py`, `hud/`, `tools/commands.py` | Overlap OVERWATCH. See section 5. |
| Web, news, weather, search | `tools/web.py` | Overlap SCOUT. See section 5. |
| Tray and Settings: Connections page, safety levels per tool | `ui/`, `hub/` | Where NEXUS shows as a connection, with its tools' safety levels set. |

## 3. Architectural changes that will eventually be needed

Each is small, independently useful, and none is needed until NEXUS exists. In rough order:

1. **A generic background-job service in `core/`.** Today a request is one spoken turn that ends in seconds.
   A job outlives the turn: it has an id, a state, progress, a result and a deadline. Build it as a general
   facility (a `Jobs` ledger plus a `JobEvent` type), not NEXUS-specific, so JARVIS's own slow work
   (Visualize, 3D model generation, downloads) can use it too.
2. **A deferral-aware announcer.** `_announce()` drops lines when a turn is in flight. Job completions need a
   small queue with priority and merge ("two jobs finished"), retried when the assistant is idle, never
   talking over a turn, and respecting quiet hours and a "do not announce" setting.
3. **A `nexus` turn origin and a job-aware turn context.** A delegated turn carries the job id so logs, the
   gate and the confirmation flow can say *whose* request this is.
4. **Config block `nexus:`** in `config/schema.py` (enabled, endpoint, token env var name, timeouts,
   what context may be shared). Loader rejects unknown keys the way it already does.
5. **MCP client extensions only if needed.** The job pattern (section 6) works with today's client. If NEXUS
   wants real push, either add MCP notification support to `mcp.py` or use the separate event channel. Do not
   stretch MCP into a streaming transport it was not used for here.
6. **A router decision for delegation.** One more route outcome next to tiers 0, 1 and 2, so "research X and
   write it up" is recognised as a delegation, with the user's confirmation when it costs time or money.
7. **A jobs view** in the overlay and JammyHub (read-only list from the event bus plus a cancel button).
8. **A versioned contract with contract tests** against a fake NEXUS (section 9), so JARVIS can be developed
   and tested with NEXUS absent.

Deliberately **not** changed: the safety gate's rules, the hard-blocked set, wake word, STT and TTS, the
lexicon, the Holodeck, the hand HUD, Spotify. They have no reason to know NEXUS exists.

## 4. Shared context and memory

**Principle: one system of record per kind of fact. Share by reference and by request, never by merging stores.**

| Kind of memory | Owner | Why |
|---|---|---|
| Live conversation, current screen, what was just said | JARVIS | It is the only one that hears and sees it. Ephemeral. |
| Voice and personal quirks: lexicon, shortcuts, taste, the 200 short facts, persona state | JARVIS | Tied to hearing and speaking; useless to NEXUS. |
| Long-term knowledge: notes, projects, research results, decisions, learned topics | **ATLAS** (NEXUS) | The deep store and the thing worth keeping. |
| Learner state: what you know, what to review, progress | **MENTOR** (NEXUS) | Needs history and scheduling. |
| Job state for delegations | JARVIS ledger (its view) and NEXUS (its view), reconciled by job id | Each can restart independently. |

How context moves:

- **JARVIS to NEXUS: a context packet attached to an objective, never a database dump.** It is small, bounded
  and built per job: the objective in the user's words, the last few relevant turns, what is on screen only if
  the user asked for it, a few relevant personal facts, and a `provenance` field saying where each piece came
  from. It is **redacted before it leaves**: the same secret patterns `longmemory.py` already refuses, plus
  anything marked untrusted. The user can see what was sent (logged as length plus hash, the same rule as
  clipboard text).
- **NEXUS to JARVIS: on request, by query.** A `recall(query)` tool returns a few short, cited snippets with
  untrusted wrapping. JARVIS does not preload ATLAS into every prompt: it costs tokens and latency on a
  laptop-class voice loop, and most requests do not need it.
- **Writes go through the user's words.** Today only the user's spoken words can teach JARVIS anything; the
  model has no "learn" tool, which is what stops a web page planting a memory. Keep that rule across the
  boundary: NEXUS may *propose* a memory or note, and it lands in the existing **Review Queue** (or a
  "proposed" state in ATLAS) rather than being written silently.
- **The vault is the neutral meeting point.** Plain markdown notes with aliases and a review queue are
  readable by a person, diffable, and independent of either program. If ATLAS adopts the same on-disk format
  (or simply reads and writes the same vault), both can work alone and still share. Decide this when ATLAS's
  storage design settles. Until then treat the vault as the *candidate* shared store, not a commitment.
- **Identity of things.** Entities (people, projects, apps) need stable ids so both sides refer to the same
  one. Start with the vault's note names and aliases; do not invent a second registry.

## 5. Avoiding duplicated functionality

Draw the line by **who owns the decision and who owns the side effect**, not by feature name.

| Area | JARVIS keeps | NEXUS owns | Rule |
|---|---|---|---|
| **ATLAS / memory** | Short facts, session memory, lexicon, taste | Long-term knowledge, retrieval, consolidation | JARVIS does not grow a second knowledge base. The vault code stays as the *writer* of notes for the Visualize feature. |
| **OVERWATCH / desktop** | The actual tools: open/close apps, windows, hand control, `run_command`, all behind the gate | Planning multi-step automations and deciding *which* of JARVIS's tools to use | **NEXUS plans, JARVIS performs.** There is exactly one executor of desktop actions on this PC, so exactly one safety gate. NEXUS does not ship its own app controller. |
| **SCOUT / research** | Quick lookups: weather, headlines, one search, "what is X" | Multi-source research, GitHub investigation, technical analysis, long reports | Threshold: anything the fast model answers in seconds stays local. Anything needing many fetches, reading code or a written report is delegated. |
| **AUTOPILOT / coding** | Nothing (JARVIS does not write software, apart from its OpenSCAD 3D-model tool, which stays) | All of it | JARVIS only starts, watches and cancels. File writes happen in NEXUS under its own sandbox and the user's explicit directory grant. |
| **MENTOR / learning** | Live coaching on screen ("tutorial mode") | Curriculum, spaced review, progress | JARVIS's tutor becomes a *client* of MENTOR when present (MENTOR supplies the plan and records progress), and keeps working alone otherwise. |
| **Voice, persona, wake word, screen awareness, music, arcade, Holodeck** | Everything | Nothing | Never duplicated. |

Mechanics that keep the line from blurring:

- A **capability registry** on the JARVIS side lists what NEXUS advertised at connect time (`discover`). The
  router only offers delegation for capabilities that are actually present, so there is never a dead option.
- When NEXUS is absent, a delegation request gets a plain spoken answer ("NEXUS isn't connected, sir") and
  falls back to the existing local behaviour where one exists.
- Any new capability is added to exactly one side, recorded in this table first.

## 6. Asynchronous task delegation

### The contract (neutral, versioned)

Five commands, all idempotent on a client-supplied key, plus one event stream.

| Command | Does | Returns immediately |
|---|---|---|
| `submit(objective, context, capabilities, limits, idempotency_key)` | Starts a job | `job_id`, initial `state` |
| `status(job_id)` | Current state and latest progress | state, progress 0..1, one-line note, timestamps |
| `result(job_id)` | The finished output | summary (short, speakable), details (long), artifacts (references, not blobs), `citations` |
| `cancel(job_id)` | Stops it | final state |
| `discover()` | What NEXUS can do and the contract version | capabilities, limits, version |

Job states: `queued, running, waiting_for_user, succeeded, failed, cancelled, expired`.
`waiting_for_user` is how NEXUS asks a question or needs an approval: it names *what* it needs, JARVIS asks
the user in voice (through the normal CONFIRM flow where relevant), and replies with `answer(job_id, ...)`.

Event stream (one per connection): `job.updated {job_id, state, progress, note}` and
`job.finished {job_id, state}`. Events are **hints, not truth**: JARVIS always confirms with `status` so a
dropped event can never lose a result.

### Transport: MCP first, events second

- **Commands as MCP tools.** NEXUS exposes the five commands as an MCP server. JARVIS's existing client
  handles them with no code change, and the 60 s call timeout is irrelevant because each call returns at once
  (the job runs on). The gate then treats them like any other tool.
- **Progress without new protocol work:** start with **polling** `status` on a slow timer while a job is open
  (every 5 to 15 s, backing off). It needs nothing but the MCP tools above and is robust to restarts.
- **Push later, only if polling proves too coarse:** a small HTTP server-sent-events or WebSocket channel on
  NEXUS (localhost only), or MCP notifications once the client supports them. The adapter hides which is used.
- **Why not a bespoke REST API instead?** It would duplicate what MCP already gives (discovery, schemas,
  auth plumbing, the Connections settings page) and add a second client to maintain. Keep a plain HTTP form
  of the same contract as a fallback only if NEXUS is not an MCP server.

### The JARVIS side of one delegation

1. You say "Jarvis, research the best local vision models and write it up".
2. The router decides this is a delegation (not a quick answer). The model calls `delegate(objective)`.
3. The tool builds the context packet, shows a **read-back** ("Hand this to NEXUS: research ... ?") when it is
   long-running, costs money or touches files, and runs `submit`.
4. JARVIS records the job in its ledger (`data/delegations.json`, like `reminders.json`) and answers at once:
   "Handed to NEXUS, sir. I'll tell you when it's done." The turn ends. You can keep talking.
5. Progress arrives (poll or push), becomes `job.*` events on the bus, and shows in the overlay and the hub.
   It is **not** spoken, except when `waiting_for_user`.
6. On `succeeded`, the announcer queues one short line from `summary`; the full text goes to the screen and
   the vault. "NEXUS has finished the vision-model report, sir. Shall I read it?"
7. "What did NEXUS find?" calls `result` and answers from it, wrapped as untrusted.
8. "Cancel that" calls `cancel`. "What's NEXUS doing?" lists open jobs from the ledger.

### Failure handling

| Situation | Behaviour |
|---|---|
| NEXUS not running at `submit` | Plain spoken refusal, nothing queued, no hidden retry. |
| NEXUS dies mid-job | `status` fails; job goes to `unknown`, JARVIS says so once and retries on the next heartbeat for a bounded time, then marks `failed`. |
| JARVIS restarts mid-job | The ledger is reloaded; each open job is reconciled with `status` by id. Completed ones are announced late, once. |
| Duplicate submit (user repeats, retry) | The `idempotency_key` returns the same job. |
| Result arrives while you are mid-conversation | Queued, spoken when idle, never over a turn. |
| Job exceeds its deadline | `expired`, cancelled on the NEXUS side, reported once. |
| Contract version mismatch | The adapter disables itself with a clear message in Settings. JARVIS carries on. |

## 7. Safety across the boundary

The rule is simple: **the boundary adds no new way to do things on this PC.**

- **Everything NEXUS returns is outside text.** Wrapped as `untrusted_data`, and the turn becomes tainted, so
  any later tool call needs a yes (existing behaviour of `untrusted_output=True`). A research report can
  never trigger an install or a command.
- **NEXUS cannot call JARVIS's tools directly.** If OVERWATCH planning needs a desktop action, NEXUS submits
  it back as a `waiting_for_user` request or through the reverse channel; JARVIS runs it through the same
  gate as a voice command, with its CONFIRM read-back. HARD_BLOCKED (`delete_file`, `registry_edit`,
  `send_message`, `send_email`) and ALWAYS_CONFIRM (`install_software`, `run_command`, `power`,
  `pair_phone`) hold regardless of who asks.
- **Safety classes for the new tools.** `submit` for read-only research can be SAFE. `submit` with write
  capabilities (AUTOPILOT, OVERWATCH) is CONFIRM, every time, naming the directory or app involved.
  `cancel`, `status`, `result`, `discover` are SAFE (`result` is untrusted). Defaults follow the existing
  rule: unlisted means CONFIRM.
- **Capabilities are scoped per job**, in the `submit` call: read-only, allowed directories, allowed
  domains, time and money limits. NEXUS enforces them; JARVIS records what it granted.
- **Credentials.** Own token per direction, in `.env`, never logged, never put in a context packet. The
  existing `_OWN_SECRETS` list in `mcp.py` already keeps JARVIS's keys out of child processes; NEXUS's
  token joins it. Both services bind to `127.0.0.1`; any remote access goes through the same Tailscale-style
  route as the phone, never a new open port.
- **Reverse channel (NEXUS to JARVIS).** If wanted, a separate, narrower token and the `nexus` origin: it may
  submit a spoken notification or a command, but only through the gate, and never `stop` or pairing.
- **Privacy.** The context packet is minimal by construction, logged by size and hash, and the screen is
  attached only when the user asked for it. Nothing is sent for jobs the user did not start.

## 8. Preserving JARVIS's features and independence

- **Off by default and absent by default.** `nexus.enabled: false`. The package is imported lazily, so a
  missing or broken NEXUS install cannot affect start-up.
- **Null object.** With NEXUS disabled or unreachable, `delegate` is simply not offered to the model (the
  registry only exposes registered tools), so the model never promises something it cannot do.
- **No NEXUS types in core.** `core/`, `brain/` and `safety/` depend on a tiny `DelegationPort` interface
  (`submit/status/result/cancel/discover`) and a `JobEvent`, not on NEXUS. The adapter implements the port.
  A fake port is used in tests, so the full existing suite runs unchanged.
- **Existing features keep their paths.** A request that works today routes exactly as before; delegation is
  *added* as an option for requests that are too big, never substituted for ones that already work.
- **NEXUS keeps its independence too.** The contract needs only MCP tools (plus optional events), so NEXUS
  can serve any other client, a CLI or a web UI, and never depends on JARVIS being there. No shared
  database, no shared process, no shared Python environment (important: the two will not share a venv).
- **Versioning.** `discover().version` follows semver. Additive changes (new optional fields, capabilities)
  never break the other side; JARVIS ignores unknown fields and NEXUS ignores unknown context.
- **Kill switches.** The existing "stop" and Ctrl+Alt+Q also cancel delegated jobs started by the current
  turn, and Settings gets one switch to disconnect NEXUS completely.

## 9. Build status (2026-12-13)

JARVIS's side is built, tested and off by default (`nexus.enabled: false`).

| Step | Status |
|---|---|
| 1. The contract | Done: [nexus-contract.md](nexus-contract.md), now 0.2.0 (adds optional `recall`). |
| 2. A fake NEXUS | Done: [`fake_nexus/`](../fake_nexus/README.md). |
| 3. Spike by voice | Ready: set `nexus.enabled: true` with the fake's command and try it. |
| 4. Job ledger and quiet-moment announcer | Done: `nexus/ledger.py` (`data/delegations.json`) and `_announce_if_free` in the orchestrator. |
| 5. Delegation tools and config | Done: `nexus/tool.py` (`nexus_delegate`, `nexus_jobs`, `nexus_result`, `nexus_cancel`, `nexus_answer`, `nexus_quiet`, `nexus_recall`), `nexus:` in config, safety levels in `safety.tools`. |
| 6. Context packet and recall | Done: `nexus/context.py`; `recall` is offered only when NEXUS lists it. |
| 7. Jobs view and push events | Partly: every change is published as a `nexus` event on the bus (the hub and overlay can show it), but no hub card is drawn yet. Polling is used; push isn't needed yet. |
| 8. Moving overlapping behaviour | Waits for the real NEXUS. |

How it is put together: `nexus/port.py` (the contract as code; `McpPort` over a **private** MCP connection whose
raw tools never reach the model), `nexus/service.py` (connect, reconcile, poll, announce), `nexus/ledger.py`,
`nexus/context.py`, `nexus/tool.py`; wired in `Assistant._register_nexus` and `_nexus_start`. Tests:
`tests/nexus/` (the service against an in-memory NEXUS, the tools, the real fake through the real MCP client,
and the assistant's own start-up).

Choices made while building (each easy to change):

- **No `nexus` turn origin yet.** It only matters for the reverse channel (NEXUS asking JARVIS to act), which
  isn't built: NEXUS asks for things through `waiting_for_user`, which JARVIS turns into an ordinary question.
- **No separate router outcome for delegation.** The model chooses `nexus_delegate` from its description, and
  the read-back before every hand-over catches a wrong choice. Cost if wrong: a big request gets a quick answer
  instead of being handed over; say "ask NEXUS" to be explicit.
- **"Quiet moment" means** no turn, no confirm, not listening, and no game. Music playing does not hold news back,
  the same as timers. Cost if wrong: news spoken over a song; "quiet NEXUS" mutes it.
- **A NEXUS that stops answering** for 10 minutes has its open jobs marked failed ("I lost contact"), said once.
- **Reconnecting:** if the connection drops, it is set up again on the next try; a NEXUS that answers but refuses
  (another major contract version) is not restarted over and over.

## 10. Decisions and open questions

**Decided (2026-12-13):**

1. **Transport: MCP.** Your call was "I don't know", so this is the recommendation taken as the default:
   JARVIS already is an MCP client, and NEXUS then also works with any other MCP client. NEXUS exposes the five
   commands of section 6 as an MCP server (stdio is simplest when JARVIS starts it, or a localhost HTTP
   endpoint if NEXUS runs on its own). A plain HTTP version of the same contract stays a fallback only. Cheap
   to reverse, since the adapter hides the transport.
2. **Same PC, always.** So no remote access is needed: both services bind to `127.0.0.1`, the reverse channel
   needs no Tailscale route, and a single machine's clock and filesystem can be assumed. If NEXUS ever moves to
   another machine, only the endpoint and token handling change.

3. **Separate NVIDIA keys.** NEXUS gets its own NVIDIA key and rate limit, so a long research job never makes
   the voice assistant wait. JARVIS keeps `NVIDIA_API_KEY`; NEXUS keeps its own in its own `.env`. JARVIS never
   holds NEXUS's key, and `NVIDIA_API_KEY` is already on the list of secrets never passed to an MCP server's
   process, so NEXUS cannot inherit it by accident.

4. **ATLAS uses the vault.** ATLAS reads and writes the same Obsidian vault JARVIS already keeps
   (`visualize.vault`, default `Documents/Jarvis`), in the same plain-markdown format with aliases. So section 4
   becomes concrete:
   - The vault is the **shared store**. Neither program needs the other to read it, and you can open and edit it
     in Obsidian whenever you like.
   - The vault's rules are the common rules: **one note per thing**, exact-name and alias matches merge,
     look-alikes are only candidates, and contradictions are never auto-resolved but go to `Reports/Review Queue`
     for you. ATLAS must follow them, or reuse the same dedupe code (`tools/knowledge.py`) rather than copy it.
   - **Two writers on one folder** is the new risk. Rules: write whole notes atomically (temp file then rename),
     never touch a note whose file changed since it was read (re-read and merge instead), keep each program's
     machine-written parts in clearly marked sections or in its own subfolder (JARVIS keeps `Reports/`; ATLAS
     gets e.g. `ATLAS/`), and add a `source: jarvis | nexus` field to each note's front matter so provenance and
     review are possible.
   - **Proposals still go through you.** ATLAS may write new notes and add to ones it created, but changes to
     notes you or JARVIS wrote, and anything contradicting them, land in the Review Queue.
   - **No hidden state in the vault's own files.** ATLAS's indexes (search, embeddings) live in NEXUS's own data
     folder and are rebuilt from the vault, so deleting them loses nothing and Obsidian never sees them.
   - Both programs read the vault path from their own config, defaulting to the same folder.

5. **AUTOPILOT's limits** (chosen by Claude on your instruction "do what is best"):
   - **Free to work, without asking,** only inside its own workspace folder (proposed: `Documents/NEXUS/workspace`)
     and inside a project folder you name for that job ("work on JVOICE" grants that repo, for that job only).
   - **Always on its own git branch** (`nexus/<job>`). It commits there freely, but never merges, never pushes,
     never force-pushes and never touches `main`. You review and merge, which makes every change undoable.
   - **May run** the project's own tests, linters and build, and install packages into the *project's* virtual
     environment. It never installs anything system-wide: that goes through JARVIS's `install_software`, which
     always asks.
   - **Never:** delete outside its workspace, read or write `.env` or other secret files, change system
     settings, or send messages and email (the same hard blocks as JARVIS).
   - **Network:** package registries and reading GitHub and documentation. Publishing anything asks first.
   - **Spending limits per job:** a time limit and a model-call budget, after which it stops in
     `waiting_for_user`.
6. **Spoken updates** (chosen the same way):
   - **Spoken:** finished (one short line, with "shall I read it?"), failed (one line saying why), and
     needs-you (always, because the job is stuck until you answer).
   - **Silent, on screen only:** queued, started and progress.
   - Never spoken over a conversation, a game or music you are actively using: queued until idle. Several at once
     are merged into one line ("Two NEXUS jobs have finished").
   - "Jarvis, quiet NEXUS" mutes finished and failed until you ask again; needs-you still shows on screen.

All questions are now answered. The design can move to the build order in section 9 when NEXUS has a first
working slice.
