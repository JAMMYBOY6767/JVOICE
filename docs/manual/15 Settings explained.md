# Settings explained

Most things are easiest in the window's Settings page. Everything else is in `config.yaml`, in the project folder. **Restart Jarvis after editing the file.**

> [!tip] Three rules for editing config.yaml
> 1. Copy the file first, so you can go back.
> 2. Keep the spaces at the start of lines exactly as they are.
> 3. Change the value after the `:`, not the name before it. If you misspell something, he won't start, but he'll tell you which line.

| Section | What it sets | The ones you might change |
|---|---|---|
| `audio` | Mic and speaker | `input_device`, `output_device` (`null` = Windows default) |
| `wake` | Hearing his name | `threshold`: higher = harder to wake |
| `vad` | When you've finished talking | `silence_ms`: raise it if he cuts you off |
| `stt` | Voice to text | `engine`, `size`, `vocabulary` (names to listen for) |
| `tts` | His voice | `kokoro_voice`, `speed`, `speak` |
| `brain` | AI models and personality | `models.ultra.id`, `vision_model`, the four sliders, `address` (what he calls you), `max_spoken_sentences` |
| `hotkeys` | Keyboard shortcuts | all four |
| `apps` | Names for programs | add your own |
| `files` | Folders he may open | `roots` |
| `web` | Search and weather | `home` (your town), `locale` |
| `commands` | Commands that run without asking | leave it |
| `safety` | Safety level of every tool | see [[06 Safety]] |
| `mcp` | Add-on servers | use the Connections page |
| `nexus` | Big background jobs | `enabled`, `server` |
| `proactive` | Speaking first | `enabled`, `quiet_from`, `quiet_until`, `break_after_min` |
| `spotify` | Music | `control` |
| `tutorial` | Watching your screen to help | `look_every_s` |
| `visualize` | The Obsidian vault | `vault` |
| `learning` | Learning from corrections | `auto` |
| `routines` | One phrase, several steps | add your own |
| `ui` | Colours and animations | use Settings, Appearance |
| `api` | The private connection | leave `host` and `port` alone |

Some sections aren't in your file because the built-in values are used: `cad`, `lab`, `hands`, `holodeck` and `hud`. You can add them. Every possible setting, with its built-in value and limits, is in `src/jammyvoice/config/schema.py`.

## The .env file

This holds your keys. Never share it, paste it into a chat or put it online.

| Line | For |
|---|---|
| `NVIDIA_API_KEY` | Thinking. **He won't start without it.** |
| `NVIDIA_FAST_MODEL` | The fast model's name |
| `NVIDIA_MODEL` | The big model, used if `config.yaml` doesn't name one |
| `JAMMYVOICE_API_TOKEN` | His own password between his parts. Made automatically. |
| `SKETCHFAB_API_TOKEN` | Holodeck models |
| `ELEVENLABS_API_KEY` | The paid voice, optional |

Next: [[16 Change things yourself]]
