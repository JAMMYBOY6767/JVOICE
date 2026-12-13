# Fake NEXUS

A pretend NEXUS that speaks [the contract](../docs/nexus-contract.md) but does no real work. It lets JARVIS's
side of the integration be built and tested before the real NEXUS exists, and later checks the real one
against the same rules. Standard library only; it shares no code with JammyVoice.

## Try it with JARVIS

Not switched on by default. To try it, add this under `mcp: servers:` in `config.yaml` (or add it in
Settings, Connections), then restart Jarvis:

```yaml
    "nexus":
      command: ["uv", "run", "python", "-I", "fake_nexus/server.py"]
      enabled: true
      tools: {discover: SAFE, status: SAFE, result: SAFE, list: SAFE}
```

`submit`, `cancel` and `answer` stay CONFIRM, so Jarvis asks before each. Then try:
"ask NEXUS to research local vision models", "what's the NEXUS job doing?", "get the NEXUS result".

This is the spike in step 3 of the build order: it shows how the job pattern feels by voice before any JARVIS
code is written for NEXUS. Remove the block (or set `enabled: false`) to turn it off.

## Making a job behave a certain way

| Put in the objective | What happens |
|---|---|
| nothing special | runs, reports progress, succeeds with a made-up summary |
| `[fail]` | fails halfway |
| `[ask]` | stops halfway in `waiting_for_user` until it gets an `answer` |

Environment variables (fake-only): `FAKE_NEXUS_DURATION` (seconds of work, default 20), `FAKE_NEXUS_STATE`
(a JSON file so jobs survive a restart), `FAKE_NEXUS_LOG` (logs every request).

## Tests

`uv run pytest tests/nexus` runs it through JARVIS's real MCP client: the job lifecycle, idempotency, asking the
user, failure, cancel, expiry, restart recovery, refusals, and JARVIS's safety rules for its tools.
