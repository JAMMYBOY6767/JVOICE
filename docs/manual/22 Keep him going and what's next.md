# Keep him going, and what's next

Jarvis doesn't use Claude, so he keeps working after the subscription ends on 4 January 2027. He does still need NVIDIA's free service.

## Before 4 January

- [ ] **Back him up** (below). Do this first.
- [ ] **Use him loads.** Talk the way you normally do. Write down anything he gets wrong, in your exact words, and what he did instead.
- [ ] **Ask Claude for the two helpers** at the bottom of this page, if you want them.
- [ ] **Check GitHub has the latest version.** `git status` shouldn't list anything in `src`.

## Back him up

GitHub has his code. It doesn't have your keys, settings, memories or voice files. If the laptop dies, those are gone.

### On the server, every night

Turn it on in Settings > Backups. He sends an encrypted copy of his settings, keys and memories to the server every night, or as soon as he can after. He keeps the newest 30, in `jarvis-backups` there. If it hasn't worked for a day and a half, he tells you and your phone. You can also say "back yourself up".

> [!danger] Write the recovery code down
> It's in Settings > Backups. Keep it somewhere that isn't this PC, like on paper or in your phone's password app. Without it, nobody can open the backups, not even you.

Not in the backup: voice files and 3D models (he can download those again), and your own notes and models in Documents.

To put one back, see [[18 Moving, updating and undoing]].

### On a USB stick

This copies everything, including the big downloads.

1. Quit Jarvis from his icon by the clock.
2. Plug in a USB stick and see which letter it gets in File Explorer. These commands use `E:`, so change it if yours is different.
3. Run these one at a time in PowerShell:

```powershell
cd "$HOME\Desktop\APPS\jammyvoice"
```

```powershell
New-Item -ItemType Directory -Force E:\JarvisBackup
```

```powershell
Copy-Item .env, config.yaml, data, models -Destination E:\JarvisBackup -Recurse -Force
```

4. Open the stick and check all four are there.

> [!danger] Keep that stick private
> `.env` has your keys in it. Never upload it anywhere public or paste it into an AI chat.

Do it again every month or so, and after changing a lot of settings. To put it all on a new PC, see [[18 Moving, updating and undoing]].

## If NVIDIA removes a model

This is the most likely thing to break. It already happened in December 2026. Simple commands carry on, but questions may stop working. The steps are in [[17 Fix it without Claude]], under "When NVIDIA removes a model".

## If an update breaks him

See "Undoing a saved change" in [[18 Moving, updating and undoing]].

## What a stronger PC gives you

| Better | Why |
|---|---|
| Faster hearing and speaking | Both run on your own PC. The laptop's processor is the limit. |
| Fewer misheard words | It can run a bigger hearing model, like Whisper `small.en` |
| Smoother Holodeck and hand control | They need graphics power |
| An AI that runs at home | Needs a good graphics card. The more video memory (VRAM), the bigger the model it can hold. |

**It won't make his answers smarter by itself.** That thinking happens on NVIDIA's computers, whatever PC you have. A model at home will probably be smaller than the one he uses now, so think of it as a backup for when NVIDIA is down.

## Ideas for the new PC

- The Holodeck inside his window, instead of the browser
- Lights through SignalRGB
- A backup AI on the PC itself

None of these is built yet. [[19 Get help from another AI]] has a message to start from. Ask for one at a time.

## Helpers that aren't built yet

- **Automatic backup model:** he finds a working model himself when NVIDIA removes one, and tells you.
