# Memory and private files

> [!danger] These are NOT on GitHub
> If the laptop dies, they're gone, unless you've turned on **Backups** in Settings ([[22 Keep him going and what's next]]). Otherwise, **copy them to a USB stick or a private cloud folder:**
> - `.env` (your keys)
> - `config.yaml` (GitHub has a version, but not your latest personal settings)
> - the `data` folder (everything he's learned about you)
>
> Never put `.env` or `data` anywhere public.

## What's in the data folder

| File | Holds | Written by |
|---|---|---|
| `memory.json` | Things you asked him to remember | `tools/longmemory.py` |
| `learned.json` | "When I say Sean I mean Chon" | `core/lexicon.py` |
| `shortcuts.json` | Your voice shortcuts | `tools/shortcuts.py` |
| `taste.json` | Music likes, dislikes, game scores | `music/taste.py` |
| `reminders.json` | Timers and reminders | `tools/scheduler.py` |
| `phones.json` | Paired phones | `api/phones.py` |
| `delegations.json` | Jobs given to NEXUS | `nexus/ledger.py` |
| `spotify.json`, `spotify_playlists.json`, `spicetify_key.txt` | Spotify sign-in and links | `tools/spotify.py`, `tools/spicetify.py` |

They're ordinary text. You can open them in Notepad, but quit Jarvis before changing one.

## See and remove his memories

Open Settings > **Memories**. It lists everything he remembers and every word he's learned. Press **Remove** next to one, then **Click again**.

By voice: "show me your memories", "forget about chess", or "delete all your memories".

If you removed one by mistake, last night's backup still has it ([[18 Moving, updating and undoing]]).

## How he learns words

`core/lexicon.py` keeps a confidence for each swap. Telling him outright starts it at 95%. A correction ("I meant Chon") starts at 60% and climbs. Below 60% it's only a hint to the AI. Only your own words can teach him, never a web page.

## The other folders not on GitHub

- `models`: his voice and other downloads. Copying it to a new PC saves downloading again, and Kokoro's two files **don't** download themselves.
- `logs`: what he's been doing. See [[17 Fix it without Claude]].

## What leaves your PC

- The words of your questions, and tool results, go to NVIDIA.
- One screenshot goes to NVIDIA when you ask about your screen. Tutorial mode sends them regularly while it's on.
- Searches go to the websites being searched.
- Your voice recordings never leave, unless you're talking to him from your phone, when they travel privately to your own PC or server.

Next: [[15 Settings explained]]
