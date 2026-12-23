> **Replaced on 2026-12-23** by the single HUD app: [the new design](superpowers/specs/2026-12-23-one-app-hud-design.md).

# UI direction: the butler's chronometer

JammyVoice speaks like a calm British butler, so the overlay reads as a fine instrument,
not a sci-fi reactor. One memorable element (the tick bezel); everything else is quiet.

## Tokens

| Name | Hex | Role |
|---|---|---|
| Night glass | `#0E1626` | panel, 94% opacity |
| Rule | `#26344D` | hairlines, unlit ticks |
| Brass | `#E8B65A` | the only accent: lit ticks, sweep, active state word |
| Paper | `#F1EEE6` | main text |
| Mist | `#8D9BB0` | secondary text, times, hints |
| Signal | `#F0544F` | Stop, failures, mic lost |

Type: **Bahnschrift** (Windows' DIN face) for state words, numbers, times.
**Segoe UI Variable Text** for captions and the action log. Sizes 12 / 14 / 15 / 22.

Radii: panel 18, button 10. No drop shadows inside the panel; one soft outer edge only.

## Layout

```
collapsed (idle, 104 px)        expanded (380 px wide)
          ( dial )              +----------------------------------+
                                | Canberra, sir. It was chosen...  |  reply
                                |----------------------------------|
                                | 14:28  Volume at 30, sir.        |  recent actions
                                | 14:27  Opening browser, sir.     |
                                |----------------------------------|
                                | Speaking               ( dial )  |
                                | "what's the capital..."  ( 88 )  |
                                | [ Stop  Ctrl+Alt+Q ]             |
                                +----------------------------------+
```
The dial never moves: the panel unfolds up and to the left from it, so the instrument
stays where your eye left it. Left aligned text, reads upward toward the dial.
Anchored bottom-right; drag to move; click the dial to open or close; folds back to the
dial 6 s after a turn (not while hovered).

## The bezel (60 ticks, majors every 5)

- idle: ticks dim, inner core breathes (4 s). Reduced motion: still.
- listening: ticks light clockwise from 12 o'clock with mic level.
- thinking: a 9-tick brass sweep turns once per 1.2 s. Reduced motion: still sweep.
- speaking: ticks light with the voice output level; core swells with it.
- follow-up: listening meter at half brightness ("still listening").
- muted / mic lost: ticks in Signal, no meter.

Motion that answers state changes (expand/collapse 180 ms ease-out) is allowed;
looping motion is off when Windows "Show animations" is off or `ui.reduced_motion: true`.
