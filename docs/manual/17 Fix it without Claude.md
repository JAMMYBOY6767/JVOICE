# Fix it without Claude

## Do these first, in order

**1. Restart him.** Right-click his icon by the clock, **Quit Jarvis**, then open him from the desktop.

**2. Run the health check.** Say "run a health check", or go to **Settings, Health** and press the button. It works even when NVIDIA is down. If he can't reach NVIDIA, a **Check what's wrong** button also shows under the orb.

If he won't open at all, open PowerShell and run these one at a time:

```powershell
cd "$HOME\Desktop\APPS\jammyvoice"
```

```powershell
uv run python scripts/doctor.py
```

It checks your settings, your key, the AI models, his voice, the mic and the speaker. Each line says OK or PROBLEM, and each problem comes with its fix. It never shows your keys.

**3. Look in the table below.**

## Problems and cures

| What you notice | Likely cause | Cure |
|---|---|---|
| Simple commands work, questions don't | NVIDIA: the model's gone, the key's expired, or it's down | Health check. See the two sections below. |
| He doesn't start | A mistake in `config.yaml` or `.env` | A message names the line. Put back your copy. |
| Doesn't hear "Hey Jarvis" | Wrong mic, or it's too strict | Hold **Ctrl** and talk. If that works, lower `wake.threshold` to `0.4`. If not, check the mic in Settings. |
| Wakes by himself | Too sensitive | Raise `wake.threshold` to `0.6` |
| Cuts you off | Thinks you've finished | Raise `vad.silence_ms` to `700` |
| Robotic voice | Kokoro's files are missing | Copy `models/kokoro` from a backup or your old PC |
| Mishears words | Fast hearing engine | Settings, Hearing, accurate. Or say "I meant ...". |
| Music won't play | Spotify sign-in ran out | Settings, Advanced, then Reconnect |
| Weather is wrong | No town set | Settings, Weather |
| Holodeck finds nothing | Sketchfab key | Settings, Holodeck, save the key again |
| Phone can't connect | Tailscale is off | Turn Tailscale on, on both. Then pair again if needed. |
| "I'm not allowed to do that" | The tool is BLOCKED | The Permissions page |

## When NVIDIA removes a model

The health check says a model "is gone from NVIDIA", then lists the names you can use.

1. Pick one from the list. Names starting `nvidia/nemotron` suit Jarvis best. For quick answers choose a small one (a low number before the `b`, like `30b`). For hard questions choose a bigger one. For looking at the screen it must handle pictures, usually shown by `vl` or `omni` in the name. Skip names with `embed`, `guard`, `safety`, `translate` or `detector`: those do other jobs.
2. Put the name where the health check tells you:
   - quick answers: `NVIDIA_FAST_MODEL=` in `.env`
   - hard questions: `id:` under `ultra:` in `config.yaml`
   - screen: `vision_model:` in `config.yaml`
3. Run the health check again. Some listed models no longer work (NVIDIA still lists the one that was removed), so you may need to try a second one.
4. Restart Jarvis.

## When the key stops working

Get a new free one at <https://build.nvidia.com> (your profile, then API keys). Open `.env` in Notepad, replace what's after `NVIDIA_API_KEY=`, save, restart.

## Reading the log

`logs\jammyvoice.log` is his diary. The newest lines are at the bottom. Each line is one event:

- `"msg": "turn"`: one request. `transcript` is what he heard, `reply` is what he said, `latency_ms` is how long each step took.
- `"msg": "action"`: a tool he used, and whether it worked.
- `"level": "ERROR"`: something broke. The words at the very end of that line usually say what.

This shows the most recent errors:

```powershell
Select-String -Path logs\jammyvoice.log -Pattern '"level": "ERROR"' | Select-Object -Last 5
```

If **transcript is wrong**, it's a hearing problem ([[04 Hearing]]). If the transcript is right but he did the wrong thing, it's the brain ([[05 The brain]]) or a tool ([[07 Tools]]).

Still stuck? [[19 Get help from another AI]]
