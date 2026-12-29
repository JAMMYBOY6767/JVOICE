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
| Clicking and scrolling by voice | `screen.py`, `platform/controls.py` |
| DJ, games, music taste | `fun.py` |
| Add-on servers | `mcp.py` |

## The three files behind all of them

- `args.py`: which details each tool accepts, with limits.
- `registry.py`: the list of tools, and the check that a request is filled in properly.
- `platform/windows.py`: the code that really talks to Windows. The tools ask it, so they don't need to know how Windows works.

## Web search

`web.py` is how he looks things up. Results are marked as outside text ([[06 Safety]]). What he searched for and the pages he found show in the window's log, and you can click them.

## Clicking and scrolling by voice

This works on the window in front of you:

- "Click search", "press the play button", "double click downloads"
- "Scroll down", "scroll up a bit", "scroll to the bottom"
- "Show numbers" puts a number on everything he can click. Then say "click 7". They go away after 30 seconds, or say "hide numbers".

Windows tells him what the buttons are called, so no picture of your screen is sent anywhere. If two things have the same name, he numbers them and asks which one.

He asks first for buttons such as Send, Delete, Post, Install or OK. He asks about Subscribe, Checkout and Book too, and won't press Pay, Buy or a price at all. He can't see password boxes. He goes by the words on the button, in English, so a button with a misleading name could still fool him.

Some games and apps don't tell Windows what their buttons are. He can't click in those.

Parts of this come from Opensky by Saad Kamal, which is free to reuse as long as its notice stays: `licenses/opensky.txt`. Don't delete that file.

Next: [[08 Voice and personality]]
