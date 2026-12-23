# One app, and a HUD instead of a chat page

Asked for on 2026-12-23: a whole redesign of the PC app, inspired by a full-screen sci-fi HUD, with the
Holodeck and the other features part of it; and one app, not an orb app plus a command centre.

## One app

- `python -m jammyvoice` is everything: the assistant on its own thread, and one of two windows on the Qt
  thread. The **command centre** (`hub/qml/Main.qml`) and the **compact orb** (`Compact.qml`) are never up
  together. Closing or minimising the first folds it into the second; the tray can hide both. A question
  that needs a yes brings the orb back even then.
- One tray icon, one taskbar and Start entry ("Jarvis"), one process. Quit ends it all. Old "JammyVoice"
  shortcuts turn into Jarvis ones at the next start (`ui/shortcuts.py: tidy`).
- The window follows the assistant over the local API, as a phone does (`hub/client.py`, `hub/state.py`).
  Only what can't wait for that link (a crash, the hotkeys) crosses through `ui/bridge.py`.

## The screen

Laid out for 1366 x 768 and scaled. Blue on near-black, thin lines, Bahnschrift for readings.

| Where | What |
|---|---|
| Centre | The orb: a 24-hour ring (your timers and reminders sit on it), a voice ring, two thinking arcs, the core |
| Edges | Two level scales: your voice reaching the microphone, and Jarvis's |
| Upper left | The weather at home, in your own unit |
| Lower left | The launcher: Holodeck, hand camera, hand mouse, headlines, knowledge, a game, round the mic switch |
| Right | What was said, and what's playing |
| Bottom | The console: type to him; processor, memory, disk, battery |
| Lower right | Activity, tasks, connections, permissions, settings, compact orb. A page takes the orb's place |

Rules: nothing on it is decoration posing as data. No temperature dial (Windows gives no reading), no
figure, no film branding. Launcher blades *say* their line to Jarvis, so the safety gate still applies;
`tests/ui/test_windows.py` checks each one is done at once, without the AI.

## The Holodeck and hand camera

They need 3D graphics in a browser engine, so they stay full-screen rooms that open over the HUD, in the same
frame and colours, with a way back ("Back to Jarvis"). Putting them inside the window itself would need
Qt's own browser engine (`pyside6-webengine` and `pyside6-addons`, about 170 MB): not done.

## Cost

It shares a small laptop with the speech models. The frame is drawn once; at rest the orb steps ten times a
second and only while the window is in front; nothing blurs. Readings stop when the window is hidden.
