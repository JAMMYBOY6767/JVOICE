# The window

The folder is `src/jammyvoice/hub`. It's built with **Qt**, a toolkit for making app windows.

## Two halves

- **Python** decides what to show: `hub/state.py`.
- **QML** decides how it looks: the files in `hub/qml`. QML reads a bit like a description of a page: this text, this colour, this big.

The window talks to the rest of Jarvis over a private connection inside your PC (`hub/client.py` to `api/server.py`). So the window can redraw smoothly while he's busy thinking.

## Which file is which part

| On screen | File in `hub/qml` |
|---|---|
| The whole window | `Main.qml` |
| The glowing orb | `HudOrb.qml` |
| The frame around it | `HudFrame.qml` |
| What was said, searches and links | `Transcript.qml`, `LogLink.qml` |
| Buttons for Holodeck, hands and games | `Launcher.qml` |
| Weather, music | `WeatherBlock.qml`, `NowPlaying.qml` |
| Settings, Permissions, Connections, Tasks, Activity | the files ending in `Page.qml` |
| The small orb in the corner | `Compact.qml` |
| The typing box (Ctrl+Alt+K) | `TypeBox.qml` |
| **All colours, fonts and sizes** | `Theme.qml` |

To change his colours you don't need any code: **Settings, then Appearance**. `Theme.qml` holds the original blues, and shifts them all to the colours you pick.

## Other bits

- `hub/windows.py`: switching between the big window and the small orb.
- `hub/vitals.py`: the processor, memory, disk and battery numbers.
- `ui/tray.py`: the icon by the clock. Right-click it to quit.
- `core/palette.py`: the list of themes and colour names.
- `hub/look.py`: applies and saves them (Settings, Appearance).
- `hub/advanced.py`: Settings, Advanced (Spotify sign-in, MCP servers, memory, files).
- `config/edit.py`: saves a setting into `config.yaml` without disturbing the rest of the file.

Next: [[10 Holodeck, hands and simulations]]
