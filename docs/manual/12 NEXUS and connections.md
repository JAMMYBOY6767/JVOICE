# NEXUS and connections

## NEXUS

NEXUS is meant to be a separate helper for big jobs like research or coding, working in the background while you do other things. Jarvis's side is finished: `src/jammyvoice/nexus`.

> [!warning] What's connected now is a stand-in
> `config.yaml` points at `fake_nexus/server.py`. It pretends to do jobs so that Jarvis's side can be tested. **Its answers aren't real.** For real results, a real NEXUS has to be connected under `nexus.server`. To turn the pretend one off, set `nexus.enabled` to `false`.

- `port.py`: the agreed list of things Jarvis can ask NEXUS.
- `service.py`: checks on running jobs and tells you when one's done.
- `ledger.py`: his list of jobs, in `data/delegations.json`.
- `context.py`: the small amount of background sent with a job, with secrets removed.
- `tool.py`: the voice side ("ask NEXUS to...").

The full agreement between the two is in `docs/nexus-contract.md`.

## Connections (MCP)

MCP is a standard plug for giving an AI new tools. Any MCP server you connect adds its tools to Jarvis. You have two set up: Blender, and one called sen.

- Add or remove them in the full settings window, under Connections.
- The code is `tools/mcp.py`.
- New tools from a server ask before running, until you say otherwise.
- What they send back counts as outside text ([[06 Safety]]).

Next: [[13 Phone and server]]
