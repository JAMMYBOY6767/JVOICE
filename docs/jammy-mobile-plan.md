# Jammy Mobile: architecture report and integration plan

Status: **backend built (a1eae70); app next.** Written 6 December 2026 after inspecting this repo and researching
the current Expo, SideStore, music-app, Tailscale and iOS audio rules. Nothing here has been built or
tested yet.

---

## Phase 1: what JARVIS is today

| Part | What it is | Where |
|---|---|---|
| Language and runtime | Python 3.12, asyncio, managed with uv. A Windows desktop app (`pythonw -m jammyvoice`) with a QML orb overlay, a tray icon and Settings | `src/jammyvoice/` |
| State machine and turn pipeline | `Assistant`: idle → listening → thinking → speaking → follow-up, plus confirming and countdown | `core/orchestrator.py` |
| Hearing | Microphone → wake word, name check or push-to-talk key → VAD → STT. Whisper `base.en` (faster-whisper, on the CPU), behind a guard that filters hallucinations | `audio/`, `wake/`, `vad/`, `stt/guarded.py` |
| Understanding | Lexicon (learned meanings like "Sean" → CHON) → shortcuts → **router**: tier 0 fast-path grammar (no model), tier 1 Nemotron Lightning (fast), tier 2 Nemotron Ultra | `core/lexicon.py`, `brain/router.py`, `brain/fastpath.py`, `brain/agent.py` |
| Brain connection | NVIDIA API client. The key is in `.env` and is never logged | `brain/client.py` |
| Memory | `data/memory.json` (things to remember), a conversation window, plus `learned.json`, `taste.json` and `shortcuts.json` | `brain/memory.py`, `data/` |
| Personality | System prompts, an address form ("sir"), and stock lines that never repeat back to back | `brain/prompts.py`, `core/lines.py` |
| Speaking (JammyVoice) | Kokoro `bm_george`, run locally on the CPU. Output is 24 kHz, 16-bit mono, produced one sentence at a time and played on the PC's speakers | `tts/kokoro.py`, `audio/playback.py`, `_speak_queue` |
| Safety | Every tool is SAFE, CONFIRM or BLOCKED in `config.yaml`. CONFIRM reads the action back and waits for yes. Deleting, the registry, installing software and sending messages are BLOCKED. The kill phrase and hotkey stop everything | `safety/`, `config.yaml` |
| Music | Spotify **on the PC**, through a Spicetify extension (play, find, now playing, like, queue, shuffle), the DJ engine and the taste profile. Spotify's Web API returned 429 inside this app | `tools/spotify*`, `music/` |
| Research | `web_search`, `ask_web`, `read_webpage`, `news`, `weather`, `lookup`, `define`. Web text is treated as untrusted data | `tools/` |
| PC control | `open_app`, `close_app`, `volume_*`, `media`, `system_info`, `find_files`, `open_file`, `create_file`, `clipboard_*`, `lock_screen`, `power`, `run_command` (allowlist, CONFIRM otherwise) and more | `tools/` |
| **Local API** | Binds to `127.0.0.1:8767` only. HTTP `GET /status` and `/history` need a Bearer token. **WebSocket `/events`**: the first message is `{"type":"hello","token":…}`, then every event (state, transcript, say, show, action, confirm, error, turn_done) streams out. Clients may send `{"type":"command","text":…}` (runs exactly like a typed request: same router, gate and confirms) or `{"type":"stop"}` (the kill switch). Origin headers are refused, the Host header is checked, and frames are capped at 64 KB | `api/server.py` |

### What the phone can reuse directly

- **The brain, memory, personality, tools and safety gate**, all unchanged. A phone request goes
  through `submit_text` or `handle_utterance`, exactly like a typed or spoken one.
- **The WebSocket API** as the channel. It already authenticates, streams events, takes commands
  and has a stop message.
- **Whisper** for the phone's audio, through the same `stt.transcribe` the desktop microphone uses.
- **Kokoro George** for the voice. The same PCM it plays on the PC can be sent to the phone instead.
- **Research and PC-control tools**, as they are.

### What has to be added to the backend (small, desktop untouched)

1. **Reaching the API from the phone.** The API keeps binding to 127.0.0.1. Tailscale Serve, on
   the laptop, forwards `https://<laptop>.<tailnet>.ts.net` to it. That needs one config setting so
   the API accepts that hostname in the Host check.
   - **The Origin check.** React Native's iOS WebSocket (SocketRocket) sends an Origin header
     derived from the URL, and today's server refuses every handshake that has one. The fix is
     to accept exactly one Origin, `https://<laptop>.<tailnet>.ts.net`, and keep refusing every
     other. To be confirmed with a test client before relying on it.
   - **Frame size.** Today's 64 KB cap and JSON-only frames can't carry audio. Push-to-talk audio
     goes up, and Kokoro audio comes down, as **binary frames of 32 KB or less**, each with a small
     header (turn ID and sequence number). The cap stays 64 KB, so no frame is ever large.
2. **Phone pairing.** Say "pair my phone" on the PC (it asks first): a 6-digit code shows for 5
   minutes. Typed into the app once, it gets the phone its own revocable token (only a hash is kept
   on the PC). "Forget my phones" revokes them all. The desktop token is never put on the phone.
3. **Audio in.** A push-to-talk recording sent as chunks followed by an "end" message, about
   30 s at most. The phone records **16 kHz mono 16-bit linear PCM** (raw, no file) in its
   native audio module, so the PC needs no decoder. It goes through the same STT and turn as the
   desktop microphone, with origin `phone`.
4. **Audio out.** For a phone turn, each Kokoro sentence is sent to the phone as audio frames
   instead of playing on the laptop's speakers.
5. **Phone turns stay on the phone.** A confirm raised by a phone turn is answered **only** from
   the phone, with a `{"type":"answer","yes":true|false}` message or by saying yes into it. The
   laptop mic doesn't listen for that "yes", so nobody in the room can approve something you never
   saw. A phone turn also never opens the desktop's follow-up window, which would otherwise
   transcribe an empty room. BLOCKED actions stay blocked.
6. **Phone tools, and routing that knows where a turn came from.** "Play CHON" from the phone must
   not play on the laptop, so for `origin=phone` the fast path and the DJ's MusicPort map music to
   a phone tool (`phone_open_music`) that JARVIS can call. They are carried out **on the phone**: the backend
   sends an action and waits for the phone to report success or failure. They never report
   success on their own.
7. **Showing it on the laptop.** The orb and logs mark actions that came from the phone.

---

## Phase 2: integration plan

### How it fits together

```
iPhone (Jammy Mobile)                      Windows laptop (JARVIS, unchanged at the core)
─────────────────────                      ──────────────────────────────────────────────
orb UI · push-to-talk                      api/server.py  (127.0.0.1:8767)
AVAudioSession (native module)                  ▲
records 16 kHz mono ──── WSS over ────►  tailscale serve (HTTPS, tailnet only)
plays Kokoro PCM    ◄─── Tailscale ────      │
opens YT Music / Amazon Music links   ▼
  ▲  runs phone_* actions              orchestrator: Whisper → lexicon → router →
  └─────────────── asks ───────────────  Lightning/Ultra → gate → tools → Kokoro
```

### Connectivity: Tailscale (recommended)

- **Why:** it works at home and away, with no ports opened on your router and nothing exposed to
  the public internet. Traffic is encrypted end to end with WireGuard, and Serve adds real HTTPS
  certificates. It's free for personal use. No home server: the laptop is the endpoint.
- **Setup:** install Tailscale on the laptop and the iPhone and sign in to both with the same
  account. Run `tailscale serve --bg http://127.0.0.1:8767` once. The phone then connects to
  `wss://<laptop>.<tailnet>.ts.net/events`.
- **Layers of protection:** only your tailnet can reach the URL, the phone needs its pairing token,
  and the gate still applies to every tool.
- **Limits:** the laptop must be on, awake and running JARVIS. The phone shows "Laptop offline"
  when it can't connect. It never shows a fake "connected".

### Building and installing without a Mac or a paid Apple account

**EAS Build is the wrong tool here.** Expo's cloud builds for real devices need credentials that a
paid Apple Developer team generates. A free Apple ID can't produce them, and simulator builds
don't install on a phone. The workable free route:

1. **Build in the cloud on GitHub Actions.** Use a free macOS runner, so no Mac is needed: run
   `npx expo prebuild`, then `xcodebuild archive` with signing off, then zip `Payload/` into an
   **unsigned .ipa**.
   - This needs a GitHub account and the app in a GitHub repo. This PC has neither the GitHub
     CLI nor a remote set up yet.
   - **Public repo:** GitHub-hosted runners are free, macOS included.
   - **Private repo:** limited free minutes, with macOS minutes counting extra. Check the current
     allowance on GitHub's billing page before choosing.
   - No secrets are ever in the repo either way.
2. **Sign and install on the phone with SideStore**, using a free Apple ID:
   - SideStore signs the .ipa on the phone. It's installed once from Windows with iLoader.
   - A free signature lasts **7 days**. SideStore refreshes it over Wi-Fi using LocalDevVPN, before
     it expires.
   - A free account allows 3 sideloaded apps at once, and SideStore itself counts as one.
   - A secondary Apple ID is recommended.
   - **iOS allows only one VPN at a time.** Tailscale and SideStore's LocalDevVPN both use that
     slot, so the weekly refresh means turning Tailscale off for a minute. The install guide covers
     this.
3. **Two kinds of build.**
   - **Development build**, for iterating: it loads its JavaScript from Metro running on your
     Windows PC, so changes show up instantly. It only works while Metro is reachable.
   - **Release build**, for every day: the JavaScript is bundled into the app, so it works
     anywhere with no PC dev server.
   - Either needs a rebuild only when native code changes.
4. **Updating keeps your settings.** Installing a new .ipa over the old one with the same bundle ID
   keeps app data and Keychain items, so pairing survives. Signing in again is
   only needed if you delete the app.

**What a free account can't sign:** push notifications, App Groups, iCloud and Siri entitlements.
The plan uses none of them. Background audio and the microphone are Info.plist settings, not
paid entitlements.

### Voice and Bluetooth: what iOS allows (to be confirmed on your iPhone)

- **The microphone requires the app to be open.** iOS doesn't let an app start the microphone
  from the background, so push-to-talk is an on-screen button, and an always-listening wake word
  isn't possible. Possible later: the iPhone 16e's **Action Button**, which could open Jammy
  straight into listening.
- **Headphone mic versus music quality.** To use the mic on Bluetooth headphones, iOS switches them
  from A2DP (stereo, high quality) to HFP (mono, call quality). This is a Bluetooth limitation,
  not something an app can avoid.
  - **"Headphone mic" (default):** while you hold the button, the music drops to call quality.
    It returns to normal when you let go.
  - **"Phone mic":** records with the iPhone's microphone, so the music stays in full quality.
  - It will be a setting. Which one sounds better with your Sony CH520 can only be decided by
    trying it.
- **Keeping your music playing.** Without a mixing option, activating Jammy's audio session would
  **pause** your music. The recording session is `playAndRecord` with `mixWithOthers` (or
  `duckOthers`), so pressing the button doesn't stop the music.
- **Ducking.** While JARVIS speaks, the app uses the `playback` category with `duckOthers`, so
  the music gets quieter. When it finishes, the app deactivates its audio session with
  `notifyOthersOnDeactivation`, which restores the volume.
- **Interrupting.** Pressing the button while JARVIS talks stops the audio on the phone, sends
  `stop` (the same as the kill switch) and starts listening.
- **Route changes.** If the headphones disconnect, playback stops and the orb shows it. Bluetooth,
  the speaker and wired headphones are each followed through AVAudioSession route-change
  notifications.
- **Native module.** A small Swift module (Expo Modules API, `modules/jammy-audio`) owns the audio
  session, records push-to-talk with AVAudioEngine and plays the reply with AVAudioPlayerNode.
  expo-audio isn't used.

### Music on the iPhone: YouTube Music and Amazon Music

**Decided 6 Dec 2026:** you don't use Spotify on the phone; you use **YouTube Music** or **Amazon
Music**. Neither offers a public API or SDK that lets another app play, pause, skip or read what's
playing, and iOS doesn't let one app control another's playback. So Jammy **opens** music; it
doesn't **control** it.

What it does, using only ordinary web links:
- **Open the music app where you asked.** "Play CHON" sends the phone an `open_music` action
  (query, and whether it's an artist, song, album, playlist or a search). The phone builds a link
  for your chosen app:
  - YouTube Music: `https://music.youtube.com/search?q=<query>`
  - Amazon Music: `https://music.amazon.co.uk/search/<query>` (your region's site)
- **Honest about what happened.** Neither service documents that these links open its app, so the
  phone opens them with iOS's `universalLinksOnly` option, which says **yes only if the app itself
  took the link**. If it didn't, the phone opens the same page in Safari and reports that instead,
  and JARVIS says "I've opened that on the YouTube Music website", not that the app opened. If
  nothing opens, JARVIS says it couldn't. It never says the music started: you tap play.
  **Untested until tried on your iPhone.**
- **Choosing the app:** a setting in Jammy Mobile (YouTube Music or Amazon Music). "Play it on
  Amazon Music" could be added later.
- **Find music.** "Find more music like this" and "find me some good CHON songs" go to JARVIS,
  which answers with the model and web search, the same way the DJ picks now. Each suggestion is a
  link that opens in your music app.
- **Pause, skip and volume** stay on your headphone buttons and the lock-screen controls, which
  already work with both apps. Asked from the phone, JARVIS says so instead of pretending.
- **Coexisting with music still applies:** your music keeps playing while you talk, and gets
  quieter while JARVIS answers.
- **Phone-only.** Music asked for from the phone only ever opens on the phone (the
  `phone_open_music` tool, built). It never starts Spotify on the laptop; laptop music is unchanged.

### Research and PC control

- **Research:** "Find me CHON songs" and "latest Minecraft news" run through the existing
  `web_search`, `news` and `ask_web`. Answers are spoken in George's voice, and links appear in
  the conversation view so you can tap them.
- **PC control:** uses the existing tools and gate.
  - Anything CONFIRM is read back and asked on the phone: say yes, or tap Yes or Cancel.
  - BLOCKED stays blocked.
  - Every PC action shows "on your laptop" on the phone and "from your phone" on the PC.

### The app

- **Stack:**
  - Expo SDK (current), a development build, TypeScript and Expo Router.
  - `expo-secure-store` (Keychain) and `react-native-safe-area-context`.
  - The one native module described above. No other dependencies unless one is needed.
- **Screens:**
  - **Orb (home):** the same small 2D orb as the desktop, expanding to show text. Its states are
    idle, listening, processing, speaking, music, disconnected and error. A compact player bar at
    the bottom, and one push-to-talk button.
  - **Conversation:** swipe up for what you said, what JARVIS said, actions and links.
  - **Settings:** laptop pairing and connection status, and the mic choice.
- **Reliability:**
  - Reconnects with backoff and shows the real connection status.
  - A request sent while disconnected is never queued and replayed later. The app says it
    didn't go.
  - Every turn has an ID, so a repeated tap can't send it twice.
  - Errors from the laptop are shown in plain words.

### Build order (each step tested before the next)

1. **Backend:** pairing tokens, phone audio in and out, confirm answers, and the Host setting for
   Tailscale. Tested with a Python client sending a real recording over a real socket (real
   Whisper, Lightning/Ultra and Kokoro), and the desktop test suite kept green.
2. **Tailscale Serve** on the laptop, then a check from outside the home network: the iPhone on
   mobile data.
3. **App shell, pairing and connection** (orb, status, reconnect), then **the GitHub Actions
   build**, then **SideStore install**. This is the first time it's on your phone.
4. **Push-to-talk, the spoken reply, the Bluetooth mic and output**, with interrupting. These need
   **you to test on the iPhone**, because I can't run a physical iPhone from here.
5. Music: YouTube Music / Amazon Music links, the phone music tool (backend done) and ducking.
6. Research links, then PC-control confirms on the phone.
7. The installation guide (`jammy-mobile/INSTALL.md`), every step from zero.

### What I can and can't verify

- **I can test:** the backend end to end with real sockets, real STT and real models, the app's
  logic in unit tests, and that the iOS build compiles in CI.
- **I can't test:** anything on the physical iPhone, meaning Bluetooth routing, ducking, sound
  quality and SideStore signing. Those stay marked **untested** until you've tried them and told me
  the result.

### Accounts and costs (all free)

| What | Why | Cost |
|---|---|---|
| GitHub account | Cloud macOS builds (no Mac) | Free |
| Apple ID (secondary recommended) | SideStore signing | Free (7-day refresh) |
| Tailscale | Secure access away from home | Free personal plan |
| YouTube Music or Amazon Music | Opened by link only (your existing app and plan) | No change |
