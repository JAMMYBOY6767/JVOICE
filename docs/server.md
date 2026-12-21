# JARVIS on a server (Debian, phones only)

Server mode runs JARVIS with no screen, mic or speakers: the user talks to him from Jammy Mobile
(iPhone) over Tailscale. Code: `src/jammyvoice/core/headless.py`. Start: `python -m jammyvoice --server`.

What works there: questions, web search, weather, news, memory, learned words, NEXUS and MCP tools,
music opened on the phone. Left out (they drive the PC's desktop): apps, volume, Spotify, the screen,
files, power, hand camera, holodeck, tutorials. Timers, reminders and proactive notices are off: they
speak out loud and the server has no speaker (phone notifications would be needed).

## Setup (for the Claude on the server)

Ask the user before each download or install, naming what and from where.

1. `sudo apt install git libportaudio2` (`sounddevice` needs PortAudio even with no audio device).
2. uv: `curl -LsSf https://astral.sh/uv/install.sh | sh` (uv fetches Python 3.12 itself).
3. `git clone https://github.com/JAMMYBOY6767/JVOICE.git ~/jvoice && cd ~/jvoice && uv sync --frozen`
4. `.env`: copy `.env.example`. The user pastes their own `NVIDIA_API_KEY` (never ask for it in chat,
   never print `.env`). Set `NVIDIA_MODEL` / `NVIDIA_FAST_MODEL` as in `.env.example`.
   `JAMMYVOICE_API_TOKEN` is generated on first run.
5. Tailscale: install, `sudo tailscale up`, then `tailscale serve --bg http://127.0.0.1:8767`.
   Never `funnel`. Put the server's name (`tailscale status --json | jq -r .Self.DNSName`, without the
   trailing dot) in `config.yaml` as `api.remote_host`.
   Also set `web.home` (the user's town) and `web.locale` (e.g. `en-GB`; it picks Celsius or
   Fahrenheit, and otherwise comes from the server's `LANG`).
6. Voice: Kokoro's two files (`kokoro-v1.0.int8.onnx`, `voices-v1.0.bin`, from the kokoro-onnx v1.0
   release) go in `models/kokoro/`, or Piper is used (it downloads itself on first run).
7. Service: `mkdir -p ~/.config/systemd/user && cp deploy/jarvis.service ~/.config/systemd/user/`,
   `systemctl --user enable --now jarvis`, `sudo loginctl enable-linger $USER` (runs without a login).
   Logs: `logs/jammyvoice.log` and `journalctl --user -u jarvis`. Look for `"mode": "server"`.
8. Pair: on Jammy's pairing screen the user enters the server's `.ts.net` name. On the server run
   `uv run python -m jammyvoice.pair`; the user types the 6-digit code it prints into the phone.

## Rules

- The API listens on 127.0.0.1 only; Tailscale serve is the only way in.
- Never commit `.env`, `data/` or a changed `config.yaml` back (the server's copy is local).
- Update: `git pull && uv sync --frozen && systemctl --user restart jarvis`.
