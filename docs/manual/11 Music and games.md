# Music and games

## Playing music

`tools/spotify.py` can reach Spotify in three ways, chosen by `spotify.control`:

| Choice | How |
|---|---|
| `web` (now) | Your Spotify account, needs Premium |
| `spicetify` | An add-on inside the Spotify app (`tools/spicetify.py`) |
| `search` | Opens a search and you press play |

## DJ Jarvis

Folder: `src/jammyvoice/music`.

- `dj.py`: you name a mood, the fast AI picks songs from your taste, each one is found on Spotify and queued. It queues after the current song unless you say "play".
- `taste.py`: what you've loved, hated and discovered. Kept in `data/taste.json`.

## The arcade

`src/jammyvoice/arcade/games.py` has them all: trivia, music trivia, riddles, Twenty Questions, Would You Rather, guess the song, music roulette.

The AI writes the questions in one go at the start. Your PC marks the answers, so you can't talk him into a point. While a game is on, what you say goes to the game first, but normal commands and "stop" still work.

What you can say is in `FEATURES.md`, in the project folder.

Next: [[12 NEXUS and connections]]
