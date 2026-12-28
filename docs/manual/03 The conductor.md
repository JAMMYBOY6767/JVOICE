# The conductor

`src/jammyvoice/core/orchestrator.py` is the biggest file (about 2,700 lines). It does little itself. It tells every other part when to go, like a conductor with an orchestra.

`src/jammyvoice/__main__.py` is what runs first. It reads your settings, opens the window, and starts the conductor beside it.

## His moods

He's always in exactly one of these states. They're listed in `core/states.py`, with a table of what moves him from one to the next.

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> listening: his name, or hold Ctrl
  listening --> thinking: you stop talking
  thinking --> speaking: answer ready
  thinking --> confirming: needs your yes
  confirming --> thinking: yes or no
  confirming --> countdown: shutting down
  countdown --> idle: cancelled or done
  speaking --> followup: finished talking
  followup --> thinking: you say more
  followup --> idle: silence
  speaking --> listening: you interrupt
```

There's also **muted**. "Jarvis, stop" or **Ctrl+Alt+Q** works from every state.

## Finding your way around the file

It's split by comment lines that look like `# ---------- name ----------`. Search for `# ----------` and step through them:

| Section | What's there |
|---|---|
| lifecycle | Starting and stopping |
| the state machine | Moving between the states above |
| inputs: hotkeys / inputs: audio | The keyboard and the mic |
| the "Sir?" ack | The little "Sir?" when he wakes |
| kill phrase while speaking | Hearing "stop" while he's talking |
| a turn | **The main one:** one request from start to finish |
| the desktop app | Settings and Permissions changes from the window |
| Jammy Mobile | Requests from your phone |
| tier 0 | Running a command with no AI |
| voice | Lots of spoken features: DJ, games, holodeck, shortcuts |
| MCP connections and installs | Add-on servers, installing apps |
| tutorial mode | Watching your screen and giving steps |
| confirm / power countdown | Asking first, and the wait before a shutdown |
| timers / reminders | Going off on time |
| speech | Turning the answer into sound |

## The files that help it

- `core/events.py`: a noticeboard. When something happens it's posted here, and the window, the log and your phone all read it.
- `core/phrases.py`: removes "Hey Jarvis" from the front of what you said, spots "stop", and spots his own voice coming back through the mic.
- `core/proactive.py`: speaking first (battery low, download done, take a break).
- `core/hotkeys.py` and `core/pttgate.py`: the keyboard shortcuts, and holding Ctrl to talk without breaking Ctrl+C.
- `core/latency.py`: times each step, so slowness can be tracked down.

Next: [[04 Hearing]]
