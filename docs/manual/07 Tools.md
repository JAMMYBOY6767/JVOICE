# Tools

A tool is one thing Jarvis can do. The folder is `src/jammyvoice/tools`. There are nearly a hundred, all listed with their safety level in `config.yaml` under `safety: tools:`. That list is the quickest way to see everything he can do.

[[02 Follow one command]] shows how one works from top to bottom.

## Where they are

| You want | File |
|---|---|
| Volume, time, apps, files, screenshots, clipboard, timers | `defs.py` |
| Notes, documents, Wikipedia, dictionary, screen, moving windows | `more.py` |
| The list of your installed apps | `apps.py` |
| Web pages, web search, news, weather | `web.py` |
| Spotify | `spotify.py`, `spicetify.py` |
| Timers and reminders | `scheduler.py` |
| Shut down, restart, sleep | `power.py` |
| Installing apps (always asks) | `install.py` |
| "When I say X, do Y and Z" | `shortcuts.py` |
| "Remember that..." | `longmemory.py` |
| "Visualize this" notes in Obsidian | `visualize.py`, `knowledge.py` |
| 3D models to print | `cad.py` |
| Hand control | `gesture.py`, `pointer.py` |
| DJ, games, music taste | `fun.py` |
| Add-on servers | `mcp.py` |

## The three files behind all of them

- `args.py`: which details each tool accepts, with limits.
- `registry.py`: the list of tools, and the check that a request is filled in properly.
- `platform/windows.py`: the code that really talks to Windows. The tools ask it, so they don't need to know how Windows works.

## Web search

`web.py` is how he looks things up. Results are marked as outside text ([[06 Safety]]). What he searched for and the pages he found show in the window's log, and you can click them.

Next: [[08 Voice and personality]]
