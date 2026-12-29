# Every file

One line on each. All of these are inside `src/jammyvoice` unless it says otherwise. The words at the top of each file, between `"""` marks, say more.

## The top folder

Starting him.

| File | What it does |
|---|---|
| `__main__.py` | Runs first. Reads settings, opens the window, starts the conductor. |
| `pair.py` | Pairs a phone when there's no screen (server). |
| `restore.py` | Puts a backup back. |

## core

Running the show. See [[03 The conductor]].

| File | What it does |
|---|---|
| `orchestrator.py` | The conductor. Runs every request from start to finish. |
| `states.py` | His states (idle, listening, thinking...) and what moves him between them. |
| `events.py` | The noticeboard every part reads. |
| `proactive.py` | Speaking first: battery, downloads, breaks, rain. |
| `serverwatch.py` | Watches your home server and alerts your phone. |
| `serverdoctor.py` | Finds out what's wrong on the server, and restarts Jarvis there. |
| `backup.py` | The encrypted nightly backup to your server. |
| `lexicon.py` | What you mean by what he hears ("Sean" is Chon). |
| `lines.py` | Ready-made jokes and lines. |
| `doctor.py` | The health check itself. |
| `sites.py` | Websites he can open by name, like Netflix. |
| `palette.py` | The list of themes and colour names. |
| `phrases.py` | Spots "stop", removes "Hey Jarvis", ignores his own voice. |
| `greeting.py` | The welcome when he starts. |
| `hotkeys.py` | Keyboard shortcuts. |
| `pttgate.py` | Hold Ctrl to talk, without breaking Ctrl+C. |
| `tutor.py` | Tutorial mode. |
| `headless.py` | Server mode: no screen, mic or speakers. |
| `latency.py` | Times each step. |
| `logging.py` | Writes the log and blanks out keys. |

## audio

Sound in and out. See [[04 Hearing]].

| File | What it does |
|---|---|
| `capture.py` | Takes sound from the mic. |
| `endpointer.py` | Decides when you've started and stopped talking. |
| `gate.py` | Keeps his voice out of the recording. |
| `playback.py` | Plays sound, and can stop at once. |
| `trim.py` | Cuts silence off a recording. |

## wake

Hearing his name.

| File | What it does |
|---|---|
| `base.py` | What any wake word engine must be able to do. |
| `oww.py` | Listens for "Hey Jarvis". |

## vad

Is that speech?.

| File | What it does |
|---|---|
| `base.py` | What any speech detector must be able to do. |
| `silero.py` | Scores each slice of sound for speech. |

## stt

Voice to text.

| File | What it does |
|---|---|
| `base.py` | What any engine must be able to do. |
| `factory.py` | Picks the engine from your settings. |
| `guarded.py` | Trims silence, and tries a second engine if needed. |
| `moonshine.py` | The fast engine. |
| `whisper.py` | The accurate engine. |

## brain

Thinking. See [[05 The brain]].

| File | What it does |
|---|---|
| `router.py` | Picks level 0, 1 or 2. |
| `fastpath.py` | Commands he knows with no AI. |
| `agent.py` | The loop: AI, tool, AI, answer. |
| `client.py` | The connection to NVIDIA. |
| `prompts.py` | His character and rules, in English. |
| `manner.py` | The personality sliders. |
| `memory.py` | Remembers this conversation. |
| `spoken.py` | What's said and what's only shown. |
| `json_actions.py` | Reads tool requests the AI wrote as text. |
| `toolcalls.py` | Joins up tool requests that arrive in pieces. |
| `vision.py` | Looking at your screen. |

## safety

What's allowed. See [[06 Safety]].

| File | What it does |
|---|---|
| `gate.py` | Every tool request is checked here. |
| `policy.py` | The three levels and the locked ones. |
| `untrusted.py` | Labels outside text as information, not orders. |

## tools

What he can do. See [[07 Tools]].

| File | What it does |
|---|---|
| `registry.py` | The list of tools, and the check on each request. |
| `args.py` | The details each tool accepts. |
| `defs.py` | The main tools: time, volume, apps, files, timers. |
| `more.py` | Notes, documents, Wikipedia, screen, windows. |
| `jsonschema_lite.py` | Checks requests for add-on tools. |
| `apps.py` | Your installed apps, by name. |
| `commands.py` | The list of commands that may run without asking. |
| `paths.py` | Keeps him inside the folders you allow. |
| `textfiles.py` | Reads documents, adds lines to text files. |
| `web.py` | Web pages, search, news, weather. |
| `spotify.py` | Spotify through your account. |
| `spicetify.py` | Spotify through an add-on in the app. |
| `scheduler.py` | Timers and reminders. |
| `power.py` | Sleep, shut down, restart. |
| `install.py` | Installing apps, always asking. |
| `shortcuts.py` | "When I say X, do Y and Z". Splits it into steps. |
| `maths.py` | Sums, worked out exactly. |
| `longmemory.py` | "Remember that...". |
| `visualize.py` | Writes notes into the Obsidian vault. |
| `knowledge.py` | Stops the vault filling with duplicate notes. |
| `cad.py` | 3D models to print. |
| `gesture.py` | Hand control: finds your hands and moves windows. |
| `pointer.py` | Your hand as the mouse. |
| `screen.py` | Clicking and scrolling by voice, and "show numbers". |
| `fun.py` | Makes the DJ, games and taste into tools. |
| `mcp.py` | Add-on servers. |

## tools/platform

Talking to Windows.

| File | What it does |
|---|---|
| `base.py` | What the tools need from any computer. |
| `windows.py` | Volume, windows, clipboard, keys on Windows. |
| `windows_ui.py` | What's in front, and moving it. |
| `controls.py` | The buttons in the window in front, and pressing one. |

## tts

His voice. See [[08 Voice and personality]].

| File | What it does |
|---|---|
| `base.py` | What any voice must be able to do. |
| `kokoro.py` | The voice he uses now. |
| `piper.py` | The backup voice. |
| `eleven.py` | The paid online voice. |
| `split.py` | Cuts answers into sentences. |
| `voices.py` | Downloads Piper's voices. |

## hub

The window. See [[09 The window]].

| File | What it does |
|---|---|
| `__main__.py` | Old shortcuts still land in the one app. |
| `state.py` | Decides what the window shows. |
| `client.py` | The window's connection to Jarvis. |
| `windows.py` | Big window, small orb, typing box. |
| `health.py` | Settings, Health. |
| `look.py` | Applies and saves the theme and colours. |
| `advanced.py` | Settings, Advanced: Spotify sign-in, MCP servers, memory. |
| `vitals.py` | Processor, memory, disk, battery. |

## ui

Tray icon and other Windows bits.

| File | What it does |
|---|---|
| `tray.py` | The icon by the clock. |
| `bridge.py` | Passes messages from Jarvis to the window safely. |
| `focus.py` | Gives the keyboard back to the app you were in. |
| `handcursor.py` | The dot that follows your hand. |
| `numbers.py` | The numbers for "show numbers". |
| `icon.py` | Draws the icon. |
| `motion.py` | Follows Windows' animation setting. |
| `shortcuts.py` | Desktop and Start menu shortcuts. |

## config

Settings. See [[15 Settings explained]].

| File | What it does |
|---|---|
| `schema.py` | Every setting, its built-in value and its limits. |
| `loader.py` | Reads config.yaml and .env. |
| `edit.py` | Saves one setting without disturbing the rest. |

## holodeck

3D models. See [[10 Holodeck, hands and simulations]].

| File | What it does |
|---|---|
| `controller.py` | Links voice, hands and the page. |
| `source.py` | Searches Sketchfab. |
| `cache.py` | Keeps downloaded models. |
| `server.py` | The private page's little server. |
| `window.py` | Opens it in your browser. |
| `gestures.py` | Hand positions to grabs and turns. |
| `tool.py` | The Holodeck as a tool. |

## hud

Hand camera view.

| File | What it does |
|---|---|
| `controller.py` | Opens it and does what the ring menu asks. |
| `gestures.py` | Pinch, fist and clap. |
| `apps.py` | Closes apps politely. |
| `tool.py` | The hand camera as a tool. |

## lab

Simulations.

| File | What it does |
|---|---|
| `lab.py` | Asks the AI to write the simulation. |
| `runner.py` | Runs it in a sealed box. |
| `tool.py` | Simulations as a tool. |

## music

DJ. See [[11 Music and games]].

| File | What it does |
|---|---|
| `dj.py` | Picks and queues sets. |
| `taste.py` | What you like. |
| `port.py` | How the DJ reaches Spotify. |

## arcade

Games.

| File | What it does |
|---|---|
| `games.py` | All the games. |

## nexus

Big jobs. See [[12 NEXUS and connections]].

| File | What it does |
|---|---|
| `port.py` | What Jarvis can ask NEXUS. |
| `service.py` | Follows running jobs. |
| `ledger.py` | His record of the jobs. |
| `context.py` | The background sent with a job. |
| `tool.py` | NEXUS by voice. |

## api

The door for the window and phone. See [[13 Phone and server]].

| File | What it does |
|---|---|
| `server.py` | The private connection. |
| `phones.py` | Paired phones. |

## hub/qml

How each part of the window looks.

| File | What it is |
|---|---|
| `Main.qml` | The whole window |
| `HudOrb.qml` | The orb |
| `HudFrame.qml` | The frame round the edge |
| `Launcher.qml` | The fan of buttons |
| `Transcript.qml` | The log of what was said |
| `LogLink.qml` | A web page in the log |
| `NowPlaying.qml` | What Spotify is playing |
| `WeatherBlock.qml` | The weather |
| `Compact.qml` | The small corner orb |
| `TypeBox.qml` | The typing box |
| `SettingsPage.qml` | Settings |
| `PermissionsPage.qml` | Permissions |
| `ConnectionsPage.qml` | Connections |
| `TasksPage.qml` | Running jobs and timers |
| `ActivityPage.qml` | Activity |
| `FeedView.qml` | The list inside Activity |
| `Theme.qml` | Colours, fonts and sizes |
| `Gauge.qml` | One reading, like Memory |
| `LevelRuler.qml` | The sound level scales |
| `Glass.qml` | A panel's background |
| `HudButton.qml` | A round button |
| `PillButton.qml` | An ordinary button |
| `Segmented.qml` | A row of choices |
| `Toggle.qml` | An on/off switch |
| `DarkCombo.qml` | A drop-down list |
| `AppearanceTab.qml` | Settings, Appearance |
| `AdvancedTab.qml` | Settings, Advanced |
| `HealthTab.qml` | Settings, Health |
| `HueSlider.qml` | The rainbow colour slider |
| `ColourCode.qml` | The box for a colour's code |
| `FormSection.qml`, `FormHint.qml`, `FormLabel.qml`, `FormButton.qml`, `FormField.qml` | The headings, help text, labels, buttons and boxes in Settings |

## The web pages (JavaScript)

| File | What it does |
|---|---|
| `holodeck/web/holodeck.js` | Starts the Holodeck page and listens to Jarvis |
| `holodeck/web/scene.js` | Draws the 3D |
| `holodeck/web/hands.js` | Grabbing and turning by hand |
| `holodeck/web/panels.js` | The text round the model |
| `hud/web/hud.js` | Camera view, hand skeleton, ring menu |
| `tools/spicetify_ext.js` | The add-on inside Spotify |

`holodeck/web/vendor` is other people's code (the 3D engine). Leave it alone.

## Outside src

| File or folder | What it is |
|---|---|
| `config.yaml` | Your settings |
| `.env` | Your keys. Private. |
| `start.bat` | Starts him with a text window, useful for seeing errors |
| `install.bat` | Sets him up on a PC |
| `Jarvis.exe` | Opens him like a normal app (made by `launcher`) |
| `FEATURES.md` | What you can say to him |
| `README.md` | Installing on a new PC |
| `docs` | Designs and this guide |
| `tests` | The automatic checks |
| `scripts` | Small helpers |
| `deploy` | The server's startup file |
| `fake_nexus` | The pretend NEXUS |
| `data` | His memories. Private. |
| `models` | Voices and downloads |
| `logs` | His diary |
| `pyproject.toml` | The list of other people's code he uses |
| `uv.lock` | The exact versions of it |

## scripts

Run one with `uv run python scripts/NAME`.

| File | What it does |
|---|---|
| `doctor.py` | **The health check.** See [[17 Fix it without Claude]]. |
| `mic_check.py` | Records 3 seconds and plays it back |
| `list_devices.py` | Lists your mics and speakers |
| `latency_report.py` | How long each step takes |
| `install.py` | Adds or removes the shortcuts |
| `smoke_nvidia.py` | Tests AI models in depth. It rewrites `docs/phase1-findings.md`. |
| `tts_check.py` | Speaks a test line |
| `stt_bench.py` | Compares the hearing engines |
| `wake_check.py` | Scores "Hey Jarvis" |
| `agent_check.py` | Tries the AI with real tools |
| `tools_check.py` | Tries the tools on this PC |
| `loop_check.py` | One full request from a recording |
| `wake_loop_check.py` | The full pipeline with a pretend mic |
| `ui_preview.py` | Takes pictures of the window |

Next: [[21 Word list]]
