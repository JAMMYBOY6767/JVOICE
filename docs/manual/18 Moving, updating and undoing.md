# Moving, updating and undoing

All commands go in PowerShell, in the project folder.

## Moving to the new PC

1. On the old PC, copy these to a USB stick: `.env`, `config.yaml`, and the folders `data` and `models`.
2. On the new PC, follow **Install** in `README.md`, up to and including the `git clone` step.
3. Paste your four things into the new folder, replacing `config.yaml`.
4. In `config.yaml`, set `input_device` and `output_device` to `null`. They name the old laptop's mic and speakers.
5. Double-click `install.bat`, then open Jarvis from the desktop.
6. Run the health check from [[17 Fix it without Claude]].
7. For your phone, install Tailscale and run `tailscale serve --bg http://127.0.0.1:8767`. Put the new PC's Tailscale name in `api.remote_host`, then pair the phone again.

### Or from the server's backup

If the old PC is broken, or you don't have a USB stick, use the copy on the server ([[22 Keep him going and what's next]]). You need your **recovery code**.

1. On the new PC, install Tailscale and sign in.
2. Follow **Install** in `README.md`, up to and including the `git clone` step, then double-click `install.bat`.
3. In PowerShell, in the project folder, fetch the backup. Use your own login name for the server:

```powershell
scp YOURNAME@jserver:jarvis-backups/latest.enc .
```

4. Put it back. It asks for the recovery code, and whether this is a different PC (say yes):

```powershell
uv run python -m jammyvoice.restore latest.enc
```

5. Copy Kokoro's two voice files into `models\kokoro` (step 6 of `docs/server.md` says where they're from), or pick another voice. Backups leave out the big downloads.
6. Open Jarvis and run the health check.

To undo something on **this** PC, quit Jarvis and run `uv run python -m jammyvoice.restore` with nothing after it. It fetches the newest backup itself. Whatever it replaces is kept in `data\before-restore-...`.

Then see if a better hearing setting is fast enough: a stronger PC can use Whisper `small.en`.

## Undoing a change

Git remembers every version. To see what you've changed since the last saved version:

```powershell
git status
```

To put **one** file back to the last saved version (this throws away your edits to it):

```powershell
git restore src/jammyvoice/brain/prompts.py
```

> [!danger] Don't do that to config.yaml
> Your personal settings in it aren't saved in git, so you'd lose them. Go back to your own copy instead.

## Saving a change to GitHub

Name the files you changed. This leaves your private settings out:

```powershell
git add src
```

```powershell
git commit -m "what I changed"
```

```powershell
git push jvoice feat/phase-2-voice-loop:main
```

The project is public, so don't add `config.yaml`. `.env`, `data`, `logs` and `models` are left out automatically.

On a new PC where you used `git clone`, the last command is just `git push`.

## Updating the server

See the table in [[13 Phone and server]].

## Undoing a saved change

`git log --oneline -10` lists the last ten, each with a short code. This makes a new version that reverses one of them:

```powershell
git revert --no-edit CODE
```

Next: [[19 Get help from another AI]]
