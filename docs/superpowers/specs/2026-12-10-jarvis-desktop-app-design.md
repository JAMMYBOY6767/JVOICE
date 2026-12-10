# Jarvis desktop app (JammyHub): design

Part 1 of the desktop, voice, integration and permissions upgrade. The voice pipeline, deeper app integrations and the editable permissions manager come after this, in that order.

## What it is

A standalone Windows app that is the home for Jarvis: a large animated orb, an ambient clock when idle, a conversation that fills in as Jarvis speaks, a live activity feed, and views for integrations, tasks and permissions. It can shrink to a small floating orb and lives in the tray.

## Architecture

- **A separate process** (`python -m jammyvoice.hub`, or `pythonw` for no console). It talks to the assistant only through the existing local API: a WebSocket at `127.0.0.1:<api.port>/events`, authenticated with `JAMMYVOICE_API_TOKEN` from `.env`. The app reads the token itself; it is never logged or shown.
- **Closing the app never stops Jarvis.** Quitting the app only closes the window and tray icon. If Jarvis isn't running, the app says so and offers to start it.
- **Portable by design.** Because the app only speaks the API, the assistant can later run on the new desktop PC and this app (or the phone) connects to it, without rebuilding either side.
- **One orb at a time.** While the app is connected, the assistant's own corner dial hides itself; when the app closes, the dial comes back, so Jarvis always has a visible face.

## API additions (core side)

Desktop clients (token, not phones) may now also send:

- `answer {yes}`: yes or cancel to a confirm prompt, like the overlay's buttons.
- `overview`: returns integrations, tasks and permissions in one message.
- `history {n}`: the last events, so the app shows recent activity when it opens.
- `open_settings`: opens the existing Settings window (until its parts move into the app).

`hello` may carry `client: "hub"` (to hide the corner dial while connected) and `levels: true`. With levels, the server sends `levels {mic, out}` about 20 times a second, only while listening or speaking, so the orb can react to sound.

## Visual direction

Dark, minimal, cyan and blue, with glass panels. The orb is the one bold element; everything else stays quiet.

- Colours: abyss `#060A12` (background), deep `#0D1524` (panels), glass `rgba(22,36,58,0.55)` with a `rgba(120,200,255,0.12)` edge, cyan `#4FD8FF` (accent, live state), azure `#2E7BFF` (secondary), frost `#E6F1FF` (text), haze `#7C8BA6` (secondary text), ember `#FF6B5E` (errors, muted, camera on).
- Type: Bahnschrift Light for the clock and numbers; Segoe UI Variable for everything else.
- Layout: a slim navigation rail on the left (Home, Activity, Integrations, Tasks, Permissions); Home has the orb with the clock or the current line under it, the conversation, and the text box with a Stop button. On wide windows the activity feed sits in a right column.
- Motion: only the orb moves on its own (idle breath, thinking sweep, voice-driven listening and speaking). Other motion answers an action. Windows' "show animations" setting turns looping motion off.
- Native dark title bar (DWM), so the window keeps Windows' snapping and shadows.

## Out of scope for part 1

Editing trust levels (part 4), streaming speech recognition and other voice changes (part 2), new app integrations (part 3).
