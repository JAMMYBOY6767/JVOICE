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

## Send yourself a notification

Say "send a notification on my phone saying dinner's ready". It uses the same ntfy app as the server alerts, so set those up first (below). It only goes to your phone. It passes through ntfy.sh, so don't put passwords in it.

## Reminders on your phone

When a reminder is due ("remind me to call Sam at 5"), he says it on the PC and sends it to your phone, through the same ntfy app. It goes on time even if he's muted. Timers stay on the PC.

This PC has to be awake and online at that moment. If it's asleep, the reminder comes when it wakes, and says when it was for.

## Alerts when the server goes down

This PC checks the server every minute. After three misses in a row, your phone gets an alert, and Jarvis says it too. You get another when it's back. At night the phone gets it without a sound.

To set it up:

1. On this PC, make sure Tailscale is open and connected.
2. In Jarvis, go to Settings > Server alerts. Type the server's name in Tailscale, like `jserver`, and save it.
3. On your phone, install the free app **ntfy**. Tap **+** and type the code Jarvis shows you as the topic.
4. Back in Settings, press **Send a test**.

You can also ask "is my server up?".

| He says | It means |
|---|---|
| "jserver is down" | Nothing answers. It's off, frozen, or has no internet. |
| "jserver is on, but Jarvis isn't answering there" | The machine is fine. Restart Jarvis with the command above. |
| "Tailscale isn't connected on this PC" | Open Tailscale here. He can't check until you do. |

It only works while this PC is awake and online. The alerts go through ntfy.sh, which can read them, so the ones he sends himself only ever say things like "jserver is down". The code works like a password: it's in the `.env` file, so don't share it.

The code is in `core/serverwatch.py`.

## Finding out what's wrong, and restarting him

Once this PC can log in to the server, alerts come with a button: **Find the issue**. He looks, and sends what he found. If a restart could fix it, there's a second button: **Restart Jarvis**. Nothing is restarted unless you press it. On an iPhone, tap the alert to open ntfy: the button is inside the app, not on the notification. Nothing changes on screen when you press it, but his answer comes within about half a minute. Only the newest alert's button works, for six hours.

By voice: "find the issue", "what's wrong with my server" or "restart Jarvis on the server".

He also looks every ten minutes, and warns you if the server's disk is over 90 percent full, its memory is nearly gone, or it's too hot.

To set it up:

1. In Settings > Server alerts, press **Make the key**.
2. Copy the command it shows, and run it in a terminal on the server.
3. It prints a login name. Type that in Settings and press **Connect**.

The key can only do a few things: run one fixed check, restart Jarvis there, and store his encrypted backups. It can't open a terminal or change files, and it only works over Tailscale. To take it away, delete the line ending `jarvis-pc` from `~/.ssh/authorized_keys` on the server.

If the server is switched off or frozen, he can't log in. He'll tell you to go and look at it.

The last lines of the server's log only ever show on this PC. They're never sent to your phone. The code is in `core/serverdoctor.py`, and the server's half is `deploy/allow-laptop.sh`.

> [!note]
> The PC and the server are two separate Jarvises. Each has its own memories and settings.

Next: [[14 Memory and private files]]
