# JammyVoice (JARVIS)

A local "Hey Jarvis" voice assistant for Windows. It listens for the wake word, understands you with
speech recognition running on your own PC, thinks with NVIDIA Nemotron over the internet, and answers in a
British butler voice. It opens apps, controls Spotify, checks the weather and news, looks at your screen,
shows 3D models in a "Holodeck", and can be steered with hand gestures through your webcam.

New to the code? Start with the plain-English guide: [docs/manual](docs/manual/00%20Start%20here.md).
Something broken? Run `uv run python scripts/doctor.py`.

What it can do, and how to ask: [FEATURES.md](FEATURES.md). How it fits together: [docs/architecture.md](docs/architecture.md).

## What you need

| | |
|---|---|
| OS | Windows 10 or 11 |
| Python | 3.12 (uv installs it for you) |
| CPU / RAM | Any modern 6+ core CPU and 16 GB RAM is plenty (for example a Ryzen 5 5700X or 9600X) |
| GPU | Not required. Speech, wake word and voice all run on the CPU, so an AMD card such as the RX 9060 XT works fine (it simply isn't used for the assistant) |
| Microphone | Any. A headset mic gives the best wake-word results |
| Webcam | Optional, only for hand control and the hand camera view |
| NVIDIA API key | **Required** and free: the "thinking" runs on NVIDIA's servers |
| Brave browser | Optional, used for the Holodeck and hand camera windows |
| Sketchfab key, ElevenLabs key, Spotify | Optional extras |

## Install

1. **Install uv and git** (once). In PowerShell:

   ```powershell
   winget install --id astral-sh.uv -e
   winget install --id Git.Git -e
   ```

   Close and reopen PowerShell afterwards.

2. **Download the project:**

   ```powershell
   git clone https://github.com/JAMMYBOY6767/JVOICE.git
   cd JVOICE
   ```

3. **Get a free NVIDIA key** at <https://build.nvidia.com> (profile, then API keys). It starts with `nvapi-`.

4. **Create your settings file:**

   ```powershell
   copy .env.example .env
   notepad .env
   ```

   Paste the key after `NVIDIA_API_KEY=`, save, and close. Never share or commit `.env`.

5. **Set up your audio devices.** Open `config.yaml` and change these two lines near the top to `null`
   (the ones in the file are for the original laptop):

   ```yaml
   input_device: null
   output_device: null
   ```

   `null` means your Windows default mic and speakers. To pick others, run
   `uv run python scripts/list_devices.py` and put any part of the device name in quotes. Also set
   `web.home` to your town (for example `"Gainsborough, Lincolnshire, England"`) so the weather works.

6. **Install:** double-click `install.bat` (or run `.\install.bat`). It downloads the dependencies and adds
   Jarvis to your Start menu and desktop.

7. **Start it:** double-click `start.bat`, or use the Start menu shortcut. The first start downloads the
   speech and voice models (a few hundred MB), so give it a minute or two.

Jarvis is one app. The full window has everything: the orb, what was said, the weather, a launcher for the
Holodeck, hand camera and games, and Settings. Close or minimise it and it folds into a small orb in the
corner; click that to get it back. F11 fills the screen. Right-click the dial by the clock to quit.

Say **"Hey Jarvis"**, or hold **Ctrl** and talk. "Jarvis, stop" or **Ctrl+Alt+Q** stops everything.

## Optional extras

- **Hand control and hand camera:** say "hand control on", or "show the hand camera". Needs a webcam.
- **Holodeck (3D models):** say "show me a heart". For live model search, paste a free Sketchfab API key in
  Settings, then Holodeck.
- **ElevenLabs voice:** put `ELEVENLABS_API_KEY` in `.env` and set `tts.engine: elevenlabs` in `config.yaml`.
  Without it the free local Kokoro voice is used.
- **Spotify:** connect it from the Settings screen.
- **NEXUS (planned companion app):** JARVIS can hand big jobs (research, coding, notes) to NEXUS and tell you
  when they're done. Off until NEXUS exists; a stand-in for trying it is in [fake_nexus/](fake_nexus/README.md).
  NEXUS uses its own NVIDIA key in its own `.env`, never JARVIS's.
- **On a server (Debian, phones only):** JARVIS can run with no screen, mic or speakers and you talk to him
  from Jammy Mobile. Setup: [docs/server.md](docs/server.md).

## Safety

Every tool is marked `SAFE`, `CONFIRM` (it asks first) or `BLOCKED` in `config.yaml`. Deleting files,
registry edits and sending messages or email are always blocked. The microphone audio is never saved, and
camera pictures and screenshots stay in memory. The local API only listens on `127.0.0.1`.

## Updating, tests and troubleshooting

```powershell
git pull
uv sync
uv run pytest -q
```

- **It doesn't hear me:** run `uv run python scripts/mic_check.py`, and check the `input_device` line.
- **It doesn't react to "Hey Jarvis":** lower `wake.threshold` in `config.yaml`, for example to `0.4`.
- **Logs:** the `logs` folder.
- To remove the shortcuts: `uv run python scripts/install.py --uninstall`.
