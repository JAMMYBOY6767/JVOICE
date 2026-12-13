# Fake NEXUS

A pretend NEXUS that speaks [the contract](../docs/nexus-contract.md) but does no real work. It lets JARVIS's
side of the integration be built and tested before the real NEXUS exists, and later checks the real one
against the same rules. Standard library only; it shares no code with JammyVoice.

## Try it with JARVIS

Not switched on by default. To try it, set the `nexus:` block in `config.yaml` like this, then restart Jarvis:

```yaml
nexus:
  enabled: true
  server: {command: ["uv", "run", "python", "-I", "fake_nexus/server.py"]}
```

Then try: "ask NEXUS to research local vision models" (Jarvis asks first), "what's NEXUS doing?", and about
20 seconds later Jarvis says it has finished: "read it", "cancel the NEXUS job", "quiet NEXUS". Set
`enabled: false` to turn it off. The answers are made up: it's a stand-in until the real NEXUS exists.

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
