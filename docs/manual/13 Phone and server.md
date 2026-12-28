# Phone and server

## How your iPhone reaches him

```mermaid
flowchart LR
  A["Jammy Mobile on your iPhone"] -->|"Tailscale, private"| B["Tailscale on the PC or server"]
  B --> C["api/server.py"]
  C --> D["Jarvis"]
```

- `api/server.py`: the door. It only listens inside the machine itself; Tailscale is what carries your phone to it. Nobody on the open internet can reach it.
- `api/phones.py`: the list of paired phones. A new phone needs a 6-digit code.
- The iPhone app is a separate project and isn't in this folder. The plan for it is in `docs/jammy-mobile-plan.md`.

## The server

On the Debian box, Jarvis runs with no screen, mic or speakers: `core/headless.py`. It's the same code, started with `--server`.

**Works there:** questions, web, weather, news, memory, NEXUS, connections, opening music on the phone.
**Doesn't:** anything that drives a Windows desktop, plus timers and reminders, because there's no speaker to announce them.

Commands to run on the server:

| Want | Command |
|---|---|
| Is he running? | `systemctl --user status jarvis` |
| Restart him | `systemctl --user restart jarvis` |
| See what went wrong | `journalctl --user -u jarvis -n 50` |
| Pair a phone | `cd ~/jvoice && uv run python -m jammyvoice.pair` |
| Get the latest version | `cd ~/jvoice && git pull && uv sync --frozen && systemctl --user restart jarvis` |

The full setup is in `docs/server.md`.

> [!note]
> The PC and the server are two separate Jarvises. Each has its own memories and settings.

Next: [[14 Memory and private files]]
