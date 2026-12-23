# JammyVoice architecture

The full original design is in
[superpowers/specs/2026-12-05-jammyvoice-design.md](superpowers/specs/2026-12-05-jammyvoice-design.md).
This page is the map as built, including the After Hours and learning additions. What it can
do, from the user's side, is in [FEATURES.md](../FEATURES.md).

## One request, start to finish

```
mic ─► wake word / name / Ctrl ─► VAD ─► STT (hears) ──► transcript (raw, kept)
                                                  │
                                                  ▼
                              core/lexicon  (interprets: "Sean" -> Chon, with confidence)
                                                  │
                                    tools/shortcuts (your phrases -> what they do)
                                                  │
                                                  ▼
             brain/router ─► tier 0 fast path (no model) │ tier 1 Lightning │ tier 2 Ultra
                                                  │
                         a game is on? your words become game_answer
                                                  │
                                                  ▼
                    safety/gate  (SAFE / CONFIRM read-back / BLOCKED)  ◄── every tool call
                                                  │
                                                  ▼
                       tools/* (execute)  ──► spoken reply (TTS)  + log + event bus
```

Hearing, interpreting, deciding and doing are separate steps. Speech-to-text never guesses
meaning. The lexicon never runs anything. The router never acts. Only registered tools act,
and only through the gate.

## Packages

| Package | Job |
|---|---|
| `audio/`, `wake/`, `vad/`, `stt/`, `tts/` | Hearing and speaking, all swappable behind interfaces (ElevenLabs, with Piper as the fallback) |
| `core/orchestrator.py` | The state machine (idle, listening, thinking, speaking, follow-up, confirm) and the turn pipeline above |
| `core/lexicon.py` | **Learning engine:** what you mean by what it hears. Data in `data/learned.json` |
| `core/lines.py` | **Personality:** stock lines that never repeat back-to-back, plus a rare running joke. Serious lines never come from here |
| `core/tutor.py` | Tutorial mode, which watches the screen and says the next step |
| `brain/` | Router, fast-path grammar, agent loop (tool calls), prompts, the NVIDIA client |
| `safety/` | Policy (SAFE, CONFIRM, BLOCKED, with hard-coded blocks), the gate, untrusted-text wrapping |
| `tools/` | The registry and every tool. `tools/fun.py` registers the After Hours tools |
| `music/taste.py` | **Preference manager:** ratings, likes, dislikes, discoveries, recent picks, game scores. Data in `data/taste.json` |
| `music/dj.py` | **DJ engine:** presets and soundtrack modes, track picking by the fast model, queue-first playback, reasons |
| `music/port.py` | How music features reach Spotify: through the registered Spotify tools, never around them |
| `arcade/games.py` | **Arcade:** every game, including Music Roulette and the discovery score |
| `api/server.py` | The local API on 127.0.0.1, token-protected |
| `hub/` | The window: command centre and compact orb (QML), and its link to the assistant |
| `ui/` | Tray, full settings window, shortcuts, hand cursor |

## Design decisions

- **The model writes and the PC marks.** The fast model writes trivia questions, DJ picks
  and Twenty Questions answers, all of a game's questions in one call. Answers are checked
  locally (`arcade.matches`), so you can't talk the score round.
- **Queue first.** The DJ checks what's playing. It only calls `play` when nothing is on or
  you said "play". Otherwise it queues.
- **Learning is gradual and reversible.**
  - Confidence levels: something you teach outright is 0.95. A correction starts at 0.6 and
    rises to 0.75, then 0.9, as you repeat it or leave it unchallenged. Correcting it again
    takes 0.35 off.
  - A music-only entry counts at half strength outside music talk.
  - At 0.6 or more it rewrites the request. From 0.3 to 0.6 it is only a hint to the model.
- **Only your words teach it.** Teaching phrases are matched on your transcript before
  routing. The model has no "learn" tool, so text from a web page can't plant a meaning. The
  model can list or forget entries; clearing them all is CONFIRM.
- **The kill phrase is untouchable.** It is checked on the raw words before any
  reinterpretation, and the lexicon refuses to relearn kill, wake or yes/no words.
- **Spotify through the extension.** Spotify's recommendation API is closed to new apps and
  its web API often returns 429 inside the app. So DJ picks come from the model and are
  resolved with the Spicetify extension's search. "Play Chon" tries a song, then an artist,
  then an album.

## Data on disk (all in `data/`, all local)

| File | Holds |
|---|---|
| `memory.json` | Things you asked it to remember |
| `shortcuts.json` | Your shortcuts |
| `learned.json` | What it learned you mean |
| `taste.json` | Ratings, likes, dislikes, discoveries, game scores |
| `reminders.json` | Reminders |
| `spicetify_key.txt` | The Spotify extension's key |

## Tests

`uv run pytest`: 884 tests. The new parts are `tests/core/test_lexicon.py`,
`tests/test_after_hours.py` and `tests/test_api.py`. The API tests use real sockets.
