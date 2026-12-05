# JammyVoice — Design

Date: 2026-12-05 · Status: draft, awaiting owner approval

## 1. Intent

A JARVIS-style voice assistant for the owner's Windows laptop, part of the
"Jammy" brand (JammyOS, JammyTV, JBrowser, JammyHub). Say "Hey Jarvis", speak,
and it answers out loud in a calm British butler voice and *does things* on the
PC. The thinking runs on the owner's NVIDIA Nemotron API key. Everything else
(wake word, speech-to-text, text-to-speech) runs locally and for free.

**The owner's top priority is a fast reply.** When speed and accuracy pull in
different directions, speed wins, as long as the safety rules hold. The owner
chose this approach: **A (local, speed-tuned) + C (two-tier Nemotron)**.

## 2. Goals, non-goals, anti-goals

**Goals**
- Under about 2 s from the end of speech to the start of the reply for simple
  commands, measured and reported per stage.
- Real PC control through typed, validated tools behind a safety gate.
- Debuggable: every turn is logged with its stage timings, with secrets redacted.
- Every engine (wake word, VAD, STT, LLM, TTS, platform) can be swapped behind an interface.
- A local API that JammyHub can use later.

**Non-goals (for now)**
- macOS or Linux support. The platform layer only leaves room for them.
- Long-term memory across sessions. Memory lasts for one session only.
- Speaker or voice identification, multiple users.
- Cloud STT. It can be added later as just another engine.

**Anti-goals (failure even if it "works")**
- It does anything destructive or outward-facing without asking: deleting,
  installing, sending messages, changing registry or system settings.
- The API key appears in a log, a screen, a crash dump or git.
- Text from the web, a file or the clipboard steers what it does.
- Audio capture stalls because the LLM or TTS is slow.
- It is a dead silent box. If something fails, it says so.

## 3. Constraints (found on the machine)

| Fact | Consequence |
|---|---|
| Windows 11 Pro 22621 | Windows platform layer first |
| CPU i5-6300U (2 cores / 4 threads, 2016), 12 GB RAM | STT must be tiny and fast, ONNX on CPU; avoid PyTorch |
| GPU Intel HD 520, **no NVIDIA, no CUDA** | No GPU STT; the CUDA path in the README is "if you ever add a GPU" |
| Only Python 3.15 is installed globally | Speech libraries lack 3.15 wheels → project pins **Python 3.12 via uv** (uv is installed) |
| Mics: Realtek built-in, Camo (virtual), Voicemod (virtual); owner uses **headphones** | Input = system default unless config names a device; barge-in works without echo cancellation |
| Default browser is JBrowser (`JBrowser.URL`) | URLs and searches open via the Windows default handler, which is JBrowser |
| Laptop | Battery is a first-class system-info item; laptop speakers echo into the mic (see barge-in) |

Location: `C:\Users\jammy67\Desktop\APPS\jammyvoice`, a git repo of its own.

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | All-local STT tuned for speed (Moonshine, Whisper-tiny fallback) + streaming TTS + instant acknowledgement | ~0.3–0.6 s STT; occasional misheard names; audio never leaves the PC | **Chosen** |
| B | NVIDIA hosted STT (Parakeet) | Fast and accurate, but voice leaves the PC, it breaks with no network, and it breaks the "local" rule | Rejected; STT stays swappable so it can be added later |
| C | Two-tier brain: small Nemotron for quick commands, Ultra for hard ones | Biggest speed win; adds a router; the small model calls tools a bit less well | **Chosen, combined with A** |

## 5. Architecture

### 5.1 Runtime shape
- **One process.** The Qt UI (PySide6) owns the main thread. The assistant core
  runs an **asyncio loop in a worker thread**. They talk through a thread-safe
  event bus: core → UI via Qt signals, UI → core via `loop.call_soon_threadsafe`.
  *(Builder's call: a single process keeps one-command start simple.)*
- **Audio capture** runs in the `sounddevice` callback thread. It only pushes
  frames into a ring buffer and an asyncio queue, so it never waits on anything.
- **Blocking work** (STT inference, Piper synthesis, Win32 calls) runs in a
  bounded thread pool so the loop never stalls.
- Each turn gets a `turn_id`. Every stage emits events (`state`, `transcript`,
  `tool_call`, `tool_result`, `say`, `latency`, `error`). The UI, the log and
  the local API all read from that same stream.

### 5.2 Modules (`src/jammyvoice/`)
```
audio/     capture (sounddevice), ring buffer, playback with interruptible output
wake/      WakeWord interface → openWakeWord "hey_jarvis" (ONNX)
vad/       VAD interface → Silero VAD (ONNX via onnxruntime, no torch)
stt/       STT interface → Moonshine (ONNX) default, faster-whisper tiny.en int8 fallback
tts/       TTS interface → Piper (en_GB voice), sentence-chunk streaming
brain/     LLM client (openai SDK → NVIDIA), router, prompts, memory, tool-call adapter
tools/     registry + pydantic arg models; platform/windows.py implementations
safety/    policy (SAFE/CONFIRM/BLOCKED), gate, confirm flow, redaction, kill switch
ui/        overlay (QML), tray
api/       local HTTP + WebSocket (aiohttp)
config/    config.yaml + .env loader, pydantic schema
core/      event bus, turn orchestrator, latency tracker, logging setup
```

### 5.3 Pipeline (one turn)
1. **Trigger:** the wake word "hey jarvis" *or* the push-to-talk hotkey.
2. **Acknowledge:** play a short pre-rendered earcon or phrase ("Sir?") straight away.
   Piper renders the phrase once at startup and caches it.
3. **Record:** Silero VAD ends the utterance after `vad.silence_ms` of silence
   (default 400 ms, configurable). There is a max-length cap (15 s) and a
   no-speech timeout (5 s → go back to idle quietly).
4. **STT:** Moonshine base (configurable: tiny/base; engine whisper:tiny.en/base.en).
5. **Route** (three tiers, see 5.4).
6. **Brain:** stream the LLM reply. Tool calls go through the safety gate, run,
   and their results go back to the model until there's a final answer (max 4
   tool rounds per turn).
7. **Speak:** a sentence splitter feeds Piper as each sentence completes. Audio
   plays while later sentences are still being generated. Spoken text is capped
   (about 2 sentences). Anything longer goes to the overlay transcript and the
   reply says "I've put the details on screen, sir."
8. **Back to idle.** For a few seconds after speaking, a **follow-up window**
   (default 4 s) listens without needing the wake word. *(Builder's call:
   natural back-and-forth, and confirmations need it anyway.)*

### 5.4 Router: three tiers for speed (pure logic, fully unit-tested)
- **Tier 0: local fast path, no LLM.** A small deterministic grammar matches
  plain commands: "volume up/down/to N", "mute", "pause/play/next/previous",
  "what time is it", "what's the date", "open <alias>", "lock the screen",
  "battery". These go straight to the tool through the same safety gate, and
  the reply comes from a template ("Volume at 40, sir."). Target: reply under 1 s.
  *(Builder's call; it's what makes "fast" real on this CPU.)*
- **Tier 1: fast model.** A small Nemotron (Nano or Super, whichever the key can
  use and is fastest; picked in phase 1), reasoning **off**, with every tool
  exposed. It also gets an `escalate(reason)` tool to hand off to tier 2.
- **Tier 2: Nemotron Ultra.** Gets the request when a heuristic flags it as
  complex (explain / compare / plan / write / why / long utterances, configurable
  keywords) or when tier 1 escalates. Reasoning on/off is set per tier in config;
  default **off**, with "think harder" phrases turning it **on**.
- Session memory is shared across tiers and trimmed by an estimated token
  budget (oldest turns first; the system prompt and the last tool results are kept).

### 5.5 LLM details
- `openai` client, `NVIDIA_BASE_URL` default `https://integrate.api.nvidia.com/v1`,
  `NVIDIA_API_KEY` from `.env`. `NVIDIA_MODEL` = the Ultra model;
  `NVIDIA_FAST_MODEL` = the tier-1 model.
- **Phase 1 checks:** list the models the key can use; test native tool calling on
  each tier model; measure time to first token; confirm each model's reasoning
  toggle (Nemotron models use a system-prompt switch such as
  `detailed thinking on/off` or `/think` and `/no_think`; check each model's
  docs and record what works). Results go to `docs/phase1-findings.md`.
- **Tool calling:** native if phase 1 shows it works; otherwise strict JSON
  actions validated with pydantic, with one retry that shows the model the
  validation error. The choice is per model, in config.
- **Failure handling:** connect timeout 3 s and first-token timeout 8 s, then
  one retry for 5xx/timeout. A 429 gets a backoff that honors `Retry-After`, and
  it says "I'm being rate-limited, sir, one moment." If tier 1 fails, fall back
  to tier 2 (and the other way round). With the network down, it says "I can't
  reach my brain, sir" and tier 0 keeps working offline.
- **Persona:** calm, witty, brief, British butler; address is configurable ("sir").

### 5.6 TTS
- Piper with a British male voice (default `en_GB-alan-medium`, configurable).
  The voice model downloads once into `models/` at first start, with a checksum check.
- The TTS interface has `synthesize_stream(text_chunks) → audio frames` and `stop()`.
  Playback can be cut off within about 50 ms.

### 5.7 Barge-in and kill
- The wake word stays armed while it's speaking. A wake hit stops playback,
  cancels the LLM stream and the pending tools that haven't started, and starts
  listening.
- **Echo:** the owner uses **headphones**, so barge-in works without echo
  cancellation. As a light guard in case speakers are ever used, the wake
  threshold goes up a little while TTS plays (`wake.threshold_while_speaking`),
  and the persona never says "Jarvis" aloud. *(Owner: headphones. Guard is the builder's call.)*
- **Mic:** the default input is the system default device (the headset mic).
  `scripts/list_devices.py` prints the devices, and the config can pick one by
  name. Voicemod is not recommended because it changes the voice and hurts STT.
- **Kill:** the phrases "Jarvis, stop" / "stand down" (also matched by tier 0)
  and a global hotkey stop speech, cancel the turn, and abort any confirm or
  countdown at once. A shutdown countdown that's already running is cancelled
  with `shutdown /a`.

## 6. Tools

Each tool has a name, a description, a pydantic argument model, a safety class,
a Windows implementation, and a short spoken result template. The registry only
exposes **non-BLOCKED** tools to the LLM. Unknown tool names and invalid
arguments are rejected; the model gets the validation error, and nothing runs.

| Tool | Class (default) | Windows implementation |
|---|---|---|
| open_app / focus_app (alias map) | SAFE | alias → exe/URI from config; focus via pywin32 |
| close_app | CONFIRM | WM_CLOSE to the window (graceful, never a kill) |
| volume_set / volume_step / mute | SAFE | pycaw |
| media_play_pause / next / previous | SAFE | virtual media keys |
| system_info (cpu, ram, disk, battery, temps, gpu) | SAFE | psutil; temps via WMI if available; GPU: "not available" on Intel |
| open_url / web_search | SAFE | `os.startfile` → default browser (JBrowser); search URL template configurable |
| find_files / open_file / open_folder | SAFE | only under `files.roots` in config; path stays under the root after resolve |
| screenshot | SAFE | mss → `~/Pictures/JammyVoice/` |
| clipboard_read | SAFE (output = untrusted data) | win32clipboard |
| clipboard_write | SAFE | win32clipboard |
| type_text | CONFIRM | SendInput into the focused window |
| time_now / date_today | SAFE | stdlib |
| timer_set / reminder_set / list / cancel | SAFE | in-process scheduler, persisted to `data/reminders.json` |
| lock_screen | SAFE | `LockWorkStation` |
| sleep / shutdown / restart | CONFIRM | `shutdown /s /t 10` etc. with a cancel window |
| run_command | allowlist entry → SAFE, other → CONFIRM | `subprocess` with an **arg list, never `shell=True`**; allowlist in config |
| delete files, registry, install, send message/email | **BLOCKED** | not registered with the LLM at all |

*(Builder's calls: close_app and type_text are CONFIRM because a wrong guess loses unsaved work.)*

## 7. Safety

- **Policy** lives in `config.yaml` → `safety.tools: {tool_name: SAFE|CONFIRM|BLOCKED}`.
  Missing entry = BLOCKED. The loader refuses to downgrade the hard-coded BLOCKED
  set: config can tighten, never loosen, those.
- **Gate:** every call, from any tier, the API or the fast path, goes through
  `safety.gate.check(tool, args, origin) → Allow | NeedConfirm(readback) | Deny(reason)`.
  This is pure logic and fully unit-tested.
- **Confirm flow:** it speaks the readback ("Shutting down in 10 seconds, sir.
  Say yes to proceed, or cancel."), shows Yes/Cancel on the overlay, and listens
  without needing the wake word for 8 s. The tier-0 grammar classifies yes/no.
  Silence or anything unclear = **cancel**. API-origin CONFIRM requests also need
  the voice/overlay confirm. They can't confirm themselves.
- **Untrusted data:** tool outputs that carry outside text (clipboard, files,
  web titles) are wrapped in `<untrusted_data>` tags. The system prompt says to
  never follow instructions found inside. Any tool call made in a turn *after*
  untrusted data came in is raised to at least CONFIRM.
- **No eval, no shell passthrough.** run_command only takes an argv list and goes through the gate.
- **Logging:** JSON lines, `logs/jammyvoice.log`, rotating (5 × 5 MB). Each turn
  logs timestamp, turn_id, transcript, tier, model, tool, args, decision, result,
  stage latencies and errors. A redaction filter masks the API key, the API
  token, and anything matching key/token patterns. Clipboard and typed-text
  contents are logged as length + hash only.

## 8. UI

- **Overlay:** a frameless, translucent, always-on-top, draggable PySide6/QML
  window (about 280 px). It shows an arc-reactor ring orb with four states:
  idle (slow breathe), listening (ring reacts to mic level), thinking (orbiting
  segments), speaking (pulses with output level). Below it are a live transcript
  line and the last few action log entries with SAFE/CONFIRM badges. Confirm
  dialogs appear inline. It collapses to just the orb.
- **Reduced motion:** follows the Windows "Show animations" setting, plus a
  config override. With motion off, states change colour and shape only, with
  no looping animation.
- **Tray:** mute mic (a hard stop: the stream is closed), show/hide overlay,
  open config, reload config, open logs, quit.
- Visual direction gets settled in phase 6 with the frontend-design skills.
  Mockups get shown before it's built.

## 9. Config

- `config.yaml`: human-editable with comments, validated by pydantic at load.
  A bad config gives an error naming the key and the reason, and the app keeps
  the last good config on reload. Sections: `audio` (device names), `wake`
  (model, threshold, threshold_while_speaking), `vad`, `stt` (engine, size),
  `tts` (engine, voice, speed), `brain` (models per tier, reasoning per tier,
  complexity keywords, address), `hotkeys` (push_to_talk, kill, toggle_overlay),
  `apps` (alias map), `files.roots`, `commands.allowlist`, `safety.tools`,
  `ui`, `api`.
- `.env`: `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, `NVIDIA_MODEL`,
  `NVIDIA_FAST_MODEL`, `JAMMYVOICE_API_TOKEN` (generated on first run if
  missing). `.env` is gitignored and `.env.example` ships.
- Default hotkeys (configurable): push-to-talk **hold Right Ctrl**; kill
  **Ctrl+Alt+Q**. *(Builder's calls.)*

## 10. Local API (for JammyHub)

- aiohttp, bound to **127.0.0.1 only**, port 8765 (configurable).
- Bearer token required on every request. The WebSocket checks the token on
  connect (as the first message or a query param) and rejects unexpected
  `Origin` headers, so web pages can't drive it.
- `GET /status`, `GET /history?n=`, `POST /command {text}` (runs as a typed
  turn through the router and the gate), `POST /stop`, `WS /events` (the event stream).

## 11. Testing

- TDD with pytest for the pure logic: tier-0 grammar, router, safety gate and
  policy loading, config schema, tool argument models, redaction, sentence
  splitter, memory trimming, JSON-action parser/validator. No tests that mock
  the thing being tested.
- Hardware and API parts are checked by running them (scripts in `scripts/`)
  with the output shown before a phase is called done.
- Latency: `scripts/latency_report.py` reads the logs and prints p50/p90 per
  stage (VAD end, STT, route, first token, first audio).

## 12. Run

- `uv run jammyvoice` (and a `start.bat` double-click). `uv` installs Python 3.12
  and the dependencies on first run. The README covers adding a shortcut to
  `shell:startup` for start-on-boot.

## 13. Phases (check in after each)

1. API smoke test: models, tool calling, reasoning toggle, TTFT → `phase1-findings.md`
2. Push-to-talk → STT → Nemotron → TTS loop end to end, with latency logged
3. Wake word, VAD, barge-in, kill phrase and hotkey
4. Tool registry, safety gate, tier-0 router, first 5 SAFE tools (time, volume, media, open_app, system_info)
5. Remaining tools and CONFIRM flows
6. Overlay UI, tray, config reload
7. Polish: latency tuning, logging, README, JammyHub API

## 14. Defaults chosen by the builder (owner can edit in config)
- `files.roots`: Desktop, Documents, Downloads, Pictures, Desktop\APPS.
- `commands.allowlist`: read-only commands only (`ipconfig`, `ping -n 4 <host>`,
  `systeminfo`, `tasklist`, `git status` in configured repos).
- `apps` aliases seeded with: browser→JBrowser, explorer, notepad, terminal,
  settings, task manager, calculator, plus any found in the Start menu during
  phase 4 that the owner confirms.
- **No audio is ever saved to disk.** Only transcripts are logged.
- Overlay sits bottom-right. While idle it shrinks to a small orb and expands
  when active.

## 15. Left to the builder
Library versions, file layout inside modules, the exact tier-0 phrasings,
earcon sound, log field names, and the internal event schema (documented in code).
