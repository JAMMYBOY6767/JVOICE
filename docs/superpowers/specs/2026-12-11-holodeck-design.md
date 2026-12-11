# Holodeck: design

Status: draft for approval, 2026-12-11.

## Intent

The user wants JARVIS to feel like "a real futuristic interactive computer": say "Jarvis, activate
Holodeck", get a full-screen Iron Man style 3D space, summon real 3D objects by voice ("show me the
RTX 5090"), turn and move them with their hands at the camera, pull them apart, select a part and
ask "what does this do?". It should be genuinely functional, not a demo with fake parts: when
something isn't real (a model with no separate parts, an unverified spec), it says so.

## Decided with the user

- **Objects come from live search** (not a hand-picked library): Jarvis searches Sketchfab when
  asked and downloads the model. Quality and accuracy vary by model; that's accepted.
- **Renderer: a Three.js page served by Jarvis, shown in Edge** (approach B below).
- **Reuse the existing hand control** (`tools/gesture.py`): no second camera loop.
- **Three modes**, switched by voice: Desktop (today's JARVIS), Holodeck (full screen), Hybrid
  (a floating Holodeck window over the normal desktop).
- **Structured commands only** between Jarvis and the Holodeck. The AI never sends code to the page.
- Specs and part explanations come from a **web lookup** (the existing `lookup`/`ask_web` tools),
  shown with their source, never from the model's memory alone.
- Every model shows its **author and licence** (most Sketchfab licences require credit).

## Goals

1. "Activate Holodeck" opens the full-screen 3D space within ~3 s; "close Holodeck" returns to the
   desktop with hand control back on windows exactly as before.
2. "Show me X" finds a downloadable Sketchfab model, downloads it, shows it with name, author,
   licence and a specs panel. "Next one" / "previous one" cycles to other search results.
3. Hands: rotate, move, scale, select, release, pause, swipe between objects (mapping below),
   smooth enough to feel direct at the ~15 camera frames a second this laptop manages.
4. Exploded view of models that really have separate parts; select a part, highlight it, ask what
   it is; reassemble.
5. Hybrid mode: the Holodeck in a floating always-on-top window.
6. Extras in this first build: X-ray, component highlight, part labels, zoom/camera reset,
   two objects side by side, a library of models already downloaded, reset the scene.

## Non-goals (this build)

- Physics (Rapier etc.), object snapping, saved sessions, duplicate. Later, if wanted.
- Other model sources (NASA, NIH 3D, Smithsonian). The search goes through one `ModelSource`
  interface so they can be added; only Sketchfab ships now.
- Generating models with Blender/AI. Not offered as a stand-in for a real object.
- Running on the phone or over Tailscale. The Holodeck is this PC only.

## Anti-goals (failure even if it "works")

- Presenting invented internals or invented specs as real. A part with a meaningless name
  ("Object_12") is called "part 12", and "explain this" says Jarvis can't tell what it is from the
  model, offering to explain the object as a whole instead.
- Breaking or slowing Desktop mode, hand control on windows, or the voice loop.
- Opening a way in from outside the PC: the page, its files and its connection are 127.0.0.1 only.
- Leaking the Sketchfab key or the API token into URLs, logs, the page, or the AI.

## Constraints

- **Laptop**: i5-6300U (2 cores), Intel HD 520, 12 GB RAM. MediaPipe already takes ~40 ms a
  frame. The page must cap pixel ratio at 1, keep post-effects cheap (emissive glow and additive
  sprites, not full-screen bloom by default), and skip models over a face budget
  (start at 500k faces; the search filter uses Sketchfab's face count) or over 60 MB download.
- **Standing rules** (unchanged): camera frames stay in memory, never saved; the API binds
  127.0.0.1; no eval / shell=True; the Sketchfab key lives in `.env` like the other secrets and is
  never printed or sent to the AI; every new tool gets a SAFE/CONFIRM/BLOCKED class in config.yaml.
- **Downloads by the product at runtime** (models) happen only in response to the user's own
  words, only from Sketchfab's own download URLs (host-checked), only glTF/GLB, size-capped.
  Model files are data: nothing in them is executed. Model names and descriptions from Sketchfab
  are untrusted text and are wrapped as such before reaching the AI.
- **Third-party code in the page**: Three.js and its loaders (GLTFLoader, DRACOLoader + decoder,
  KTX2Loader + Basis transcoder, Meshopt decoder) are downloaded once by the builder, pinned to one
  version, kept in the repo under `src/jammyvoice/holodeck/web/vendor/` with their licence files.
  The page loads nothing from the internet except model files Jarvis has already downloaded and
  Sketchfab thumbnails (`media.sketchfab.com` only, via a content security policy).

## Approaches considered

- **A. Qt Quick 3D inside the Jarvis app.** Same look and language as the app, no browser. Needs
  PySide6-Addons (~150 MB). Its runtime glTF loader handles compressed meshes/textures poorly, and
  per-part explode is awkward. Weak for live search, where models arrive in every format.
- **B. Three.js page in Edge (chosen).** Best glTF coverage, well-trodden exploded views, outlines,
  X-ray; ~1–2 MB of vendored files; Edge is already installed. Cost: a second technology next to
  Qt, and Edge window management for Hybrid mode.
- **C. Blender via the existing MCP connection as the renderer.** Far too slow for hand control.
  Dropped.

## Architecture

```
voice ──> fastpath / AI tool call ──> holodeck tool (structured actions)
                                          │
                       HolodeckController (core, Python, loop thread)
             ┌───────────────┬────────────┼──────────────┬───────────────┐
        ModelSource      ModelCache    EdgeWindow      HoloLink        Explainer
       (Sketchfab API)  data/holodeck  (open/close,   (WebSocket to   (lookup/ask_web,
                         /models       full/hybrid,    the page:       untrusted-wrapped)
                                       topmost)        scene commands,
                                                        hand frames,
                                                        page events)
HandControl (existing thread) ──hand frames──> route: Desktop → Grabber (today)
                                                       Holodeck → HoloGestures → HoloLink
page (Three.js): scene, loading, picking, explode, X-ray, panels; reports selection back
```

New package `src/jammyvoice/holodeck/`: `controller.py`, `source.py` (ModelSource + Sketchfab),
`cache.py`, `gestures.py` (classifier), `window.py` (Edge), `web/` (index.html, holodeck.js,
style, vendor/). Tool registration in the same pattern as `register_hand_control`.

### Serving and connecting the page

*(Builder check, my call)* The Holodeck gets **its own small server on its own port**
(`holodeck.port`, default 8768, bound to 127.0.0.1), not the existing LocalApi port. Reasons:
Tailscale Serve forwards phone traffic to the LocalApi port, so on that port "came over loopback"
proves nothing; and LocalApi's HTTP replies are whole in-memory responses, unfit for 60 MB models.
The new port is never added to Tailscale Serve (the builder checks `tailscale serve status` and
the docs say so).

- The holodeck server (aiohttp-free: stdlib `asyncio` streams or `http.server` on a thread,
  builder's choice; streaming with Range support for models) serves the page and static files from
  `web/` (fixed allow-list, no path traversal) and model files from the cache.
- Auth: when Jarvis opens the window it mints a **one-time launch code** (random, 60 s, single
  use) and opens `http://127.0.0.1:8768/#<code>`. The page posts the code once; the server answers
  with a **session cookie** (HttpOnly, SameSite=Strict, random, lives until the Holodeck closes)
  that every later request (static, models, WebSocket) must carry. Host must be
  `127.0.0.1:8768`. Reloading the page keeps working while the cookie lives.
- The page talks to Jarvis over a WebSocket on that same port, authenticated by the cookie. It
  can send only holodeck page events (below); it cannot send commands, answers or settings like
  the hub can.

### Edge window

- `msedge --app=<url> --user-data-dir=<repo>/data/holodeck-edge` (its own profile: never touches
  the user's browsing profile), plus `--start-fullscreen` in Holodeck mode. Hybrid: same window,
  not full screen, sized to ~45% of the screen at the right, made topmost with `SetWindowPos`
  (the window is found by process id, the same way `RealWindows` finds windows). Switching
  modes moves/resizes the existing window rather than reopening it when possible.
- Closing the window by hand (Alt+F4) counts as "close Holodeck": hands go back to the desktop.

### Hands

The existing `HandControl` loop gains a **route**: `desktop` (today: the Grabber moves windows and
the cursor) or `holodeck` (landmarks of up to two hands go to `HoloGestures`). Activating the
Holodeck starts hand control if it's off and sets the route; closing it restores the previous
route and on/off state. Desktop behaviour is untouched.

`HoloGestures` (pure Python, unit-tested on synthetic landmark sequences) turns landmarks into
hand frames for the page at camera rate: per hand a filtered pointer position (index tip, OneEuro
as today), pinch state (existing `Pinch` hysteresis), wrist roll angle, and these gestures:

| Gesture (adapted) | Action |
|---|---|
| Point and hover | highlight what's under the pointer |
| Quick pinch (tap) while hovering | select that object/part (a tap, not a hover, so nothing is selected by accident) |
| Pinch and drag (one hand) | turn the object (left/right = spin, up/down = tilt) |
| Wrist roll while pinching | roll the object |
| Two-hand pinch, move together | move the object |
| Two-hand pinch, hands apart/together | scale; in exploded view, spread/close the parts instead |
| Open palm held 0.5 s | release / deselect |
| Fist held 0.7 s | pause hands (badge shows "Hands paused"); fist again resumes |
| Fast swipe, no pinch | next / previous object on screen |

The user's own list used one-hand pinch-drag for *move*; it's mapped to *turn* here because
turning is what you do most with an object in front of you, and two hands move it. The builder may
revise thresholds after trying it. "Recalibrate hands" runs a 3 s capture: the user sweeps a
comfortable area and the mapping box (today's `margin`) fits it; stored in config.

*(Builder check, my call)* **Hybrid mode starts with the hands on the Holodeck**, the pointer
mapped to the floating window's area rather than the whole screen; "hands on the desktop" hands
them back to window control, "hands on the Holodeck" returns them. In the desktop route the
Grabber skips the Holodeck's Edge window (by process id), so it can't be grabbed by accident.

The page interpolates between hand frames so motion looks smooth at 60 fps on screen.
Visual feedback: a glowing cursor per hand, a ring that fills during hold gestures, a label for
the recognised gesture.

### Finding and loading models

- *(Builder check, my call)* **Formats**: accept both a single GLB and Sketchfab's zipped glTF
  (a .gltf with separate .bin and texture files): skipping the zips would lose many results.
  Each model gets a folder `data/holodeck/models/<uid>/`. Unzipping is defensive: only names
  without absolute paths, drive letters or `..`; only `.gltf .glb .bin .png .jpg .jpeg .webp .ktx2`
  files; total unpacked size capped (200 MB); the zip itself deleted after.
- `ModelSource.search(query)` → up to 12 candidates: uid, name, author, licence, face count,
  download size, thumbnail, page URL. Sketchfab Data API v3 search with `downloadable=true`,
  filtered by the face and size caps. Exact endpoints and fields to be checked against Sketchfab's
  current docs before coding.
- Ranking: Sketchfab's relevance order, then drop anything whose name shares no word with the
  query. The first is shown; "next one"/"previous one" walk the rest.
- Download needs the user's Sketchfab API token (`SKETCHFAB_API_TOKEN` in `.env`, entered in the
  app's Settings page, saved by Jarvis, never shown back). Without it, "show me X" says how to add
  it. The download endpoint returns a short-lived GLB URL; host-checked, streamed into
  that model's folder with the size cap.
- **Library**: `data/holodeck/library.json` keeps name, query, author, licence, URL, size, last
  used. Already-downloaded models open instantly; "show my Holodeck library" lists them in a
  panel. Oldest unused models are pruned past 2 GB.

### The scene (page)

- Dark space, faint grid floor, cyan rim light, the object on a slowly turning plinth when idle.
  Floating panels: object (name, author, licence), specs (from lookup, with source), selection
  (part name, explanation). Fonts: Segoe UI Variable / Bahnschrift (installed, no web fonts).
- On load: centre and scale to fit, compute parts = mesh nodes (with their own names).
- **Exploded view**: each part moves outward from the object's centre along the line from the
  centre to the part's own centre, scaled by an explode amount (0–1) animated over 0.6 s; two
  hands spread it further. With fewer than 3 parts: "This model is one piece, so it can't come
  apart. I can show it in X-ray or cut it open instead," and a clipping-plane cross-section is
  offered.
- Select part → outline + label; "isolate" fades the rest; "reassemble" animates back.
- X-ray: materials switch to translucent with edge lines. Side by side: a second object
  ("compare it with the RX 9070") placed left/right at matched scale.

### Voice

*(Builder check, my call)* **The Holodeck phrases only apply while it is open.** "Show me X",
"next one", "previous one" keep their meaning today (the AI / media keys) while it is closed, so
a casual "show me the weather" never starts a download. While it is open, they go to the Holodeck
first. To summon straight from the desktop: "activate Holodeck and show me X" or "show me X in
the Holodeck" opens it and loads X.

One tool, `holodeck`, with an `action` enum and validated arguments (pydantic, like every tool):
`activate`, `close`, `hybrid`, `full`, `show{query}`, `next`, `previous`, `explode`, `assemble`,
`select{part}`, `explain`, `xray{on}`, `compare{query}`, `library`, `reset`, `recalibrate`,
`hands{target: holodeck|desktop}`. Fast-path rules cover the common phrasings ("activate
Holodeck", "show me …", "exploded view", "put it back together", "explain this") so they don't
wait for the AI. Safety class: SAFE in config.yaml (downloads only follow the user's own words;
the gate already blocks tool chains that start from untrusted content).

"Explain this" knows the current object and selected part from the page's last selection event and
runs a lookup for "<object> <part>", then speaks a short answer and shows the longer one in the
selection panel with its source.

*(Builder check, my call)* **Confirmations while full screen**: Jarvis's own windows sit behind
full-screen Edge, so the page shows the confirm question as a panel (display only: the page can't
answer it) and the user answers by voice, "yes" or "no", as they already can. The page link
still can't approve anything.

### Messages (structured)

Jarvis → page: `scene.show{id, url, meta}`, `scene.compare{...}`, `scene.explode{amount}`,
`scene.select{part}`, `scene.xray{on}`, `scene.reset`, `panel.specs{rows, source}`,
`panel.explain{title, text, source}`, `hands{frames}`, `mode{full|hybrid}`, `notice{text}`, `confirm{text|null}`.
Page → Jarvis: `ready`, `loaded{id, parts:[names]}`, `selected{part|null}`, `failed{why}`.
All validated on both ends; unknown types ignored.

## Phases

1. (done) Inspect the project.
2. Page + serving + Edge window + activate/close/hybrid by voice, with a built-in test object.
3. Sketchfab search/download/cache/library and "show me X".
4. Hand route + HoloGestures + feedback in the page.
5. Fast-path and tool wiring for the full command set; specs panel via lookup.
6. Exploded view, selection, explain, X-ray, compare.
7. Hybrid polish, performance pass on this laptop, reset/library panels.

After each phase: tests (unit tests for Python parts; the page checked in a real browser), the full
suite at idle priority, JARVIS restarted, and a short report of what works and what doesn't yet.

## Left to the builder

- Exact gesture thresholds, smoothing constants, panel layout details and animation timings.
- Three.js version (current stable at build time) and the precise vendored file list.
- How the specs lookup result is turned into rows.
- Whether Hybrid uses the existing window or reopens it, if moving it proves unreliable.
- Test strategy for the page (the built-in browser against 127.0.0.1 is available).
