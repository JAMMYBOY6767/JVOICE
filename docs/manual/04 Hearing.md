# Hearing

Four small jobs, one after the other. All of it happens on your PC, and no sound is ever saved to disk.

| Job | File | Uses |
|---|---|---|
| 1. Take sound from the mic | `audio/capture.py` | Carries on if you unplug the mic |
| 2. Hear "Hey Jarvis" | `wake/oww.py` | openWakeWord, a tiny AI for one phrase |
| 3. Know when you've stopped | `vad/silero.py`, `audio/endpointer.py` | Silero, a tiny AI for "is that speech?" |
| 4. Turn it into text | `stt/whisper.py` or `stt/moonshine.py` | Whisper (now) or Moonshine |

The sound arrives in slices of 32 thousandths of a second. Each slice gets two scores: how much it sounds like his name, and how much it sounds like speech. In `core/orchestrator.py`, search **def on_frame** to see what's done with them.

## Details worth knowing

- He can also be woken by a greeting and his name ("Morning, Jarvis").
- After an answer he listens for about 4 more seconds, so you can carry on without his name.
- `audio/gate.py` stops him hearing himself.
- `stt/guarded.py` cuts silence off the ends. It can also try a second engine if the first hears nothing.
- `stt/factory.py` picks the engine from your settings.

## If you want to change it

- **Wakes by accident, or doesn't wake:** `wake.threshold` in `config.yaml`. Higher means harder to wake.
- **Cuts you off:** raise `vad.silence_ms`. It's how long a pause ends your sentence; 400 is 0.4 seconds.
- **Gets words wrong:** Settings, then Hearing, then the accurate choice. It's slower. For names, add them to `stt.vocabulary`.

Speed on this laptop, measured: Moonshine 0.25 seconds, Whisper tiny 0.8, Whisper base 1.7. A faster PC shrinks all of these.

Next: [[05 The brain]]
