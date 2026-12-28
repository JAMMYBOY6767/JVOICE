# Voice and personality

## His voice

The folder is `src/jammyvoice/tts` ("text to speech").

| Voice | File | Notes |
|---|---|---|
| Kokoro (now) | `kokoro.py` | Free, on your PC, sounds natural |
| Piper | `piper.py` | Free, on your PC, robotic. The backup. |
| ElevenLabs | `eleven.py` | Online, needs a key, uses paid credits |

`split.py` cuts the answer into sentences, so the first plays while the rest is being made. `audio/playback.py` plays it in tiny slices, which is why "stop" works at once.

Kokoro leaves one processor thread free, so your PC stays usable while he talks.

**Change the voice:** `tts.kokoro_voice` in `config.yaml`. The British men are `bm_george`, `bm_daniel`, `bm_fable` and `bm_lewis`.

## His manner

There are three places his personality comes from:

1. `brain/prompts.py`: who he is, in plain English.
2. `brain/manner.py`: your four sliders from Settings. Humour, sarcasm and sophistication are turned into a short instruction added to each question. "Sir" is different: the code counts them and removes the extras as he speaks.
3. `core/lines.py`: ready-made lines for games, music and small jobs. **Easy to add your own.** Lines starting with `~` are the teasing ones, and are left out when sarcasm is low. `{a}` becomes "sir".

`core/greeting.py` has the welcome when he starts.

Errors and safety questions are never joked about, on purpose.

> [!note]
> With the sliders at 100 the AI has more to juggle, and can now and then slip on a detail. If he gets things wrong, try them a bit lower.

Next: [[09 The window]]
