# JammyVoice features

What Jarvis can do, and how to ask. Everything runs on this PC except the thinking (NVIDIA
Nemotron) and, if you chose it, the ElevenLabs voice. How it fits together is in
[docs/architecture.md](docs/architecture.md).

## Talking to it

- **Wake:** "Hey Jarvis", or any greeting followed by the name ("Morning, Jarvis", "Wassup
  Jarvis"). Hold **Ctrl** on its own to talk. A tap, or Ctrl+C or Ctrl+V, does nothing.
- **Stop:** "Jarvis, stop" or "stand down", or **Ctrl+Alt+Q**. This halts speech and the
  current action at once.
- **Follow-ups:** after an answer it keeps listening for a few seconds, with no wake word needed.
- **Typing:** use the box in the overlay. Typed requests go through the same router and the
  same safety rules.
- **Voice:**
  - The default is ElevenLabs "Daniel", with Piper as the offline fallback.
  - The persona is a posh, elderly English butler, with dry wit in light moments.
  - It greets you by time of day when it starts.

## Doing things

- **Apps:** open and close apps, windows, volume and media keys.
- **Information:** system info, weather, news, web search, Wikipedia, dictionary and timers.
- **Files:** reminders, notes, "add milk to my shopping list", and reading documents.
- **Screen:** look at the screen ("what's this error?") or take a screenshot.
- **Shortcuts:** "when I say Minecraft Bedrock, open the OderSo launcher". You can also
  change or remove them by voice.
- **Routines:** "good morning" runs several steps in a row.
- **Tutorial mode:** "tutorial mode, help me install OBS". It watches the screen and says
  each step; you do the clicking.
- **Memory:** "remember that…", "what do you remember", "forget…".

## Understanding you (learning engine)

- **Teach it outright:**
  - "When I say Sean in a music context, I mean Chon."
  - "Remember that I call Spotify Spot."
  - "Remember that bedrock means Minecraft Bedrock."
- **Correct it:** "Jarvis, I meant Chon." It finds the misheard word in your last request,
  runs that request again corrected, and learns from it.
- **Confidence:**
  - Grows each time you repeat a correction, or when it applies a correction and you don't
    challenge it.
  - Drops when you correct it again.
  - Something you taught outright is trusted at once.
- **Context:** a music-only meaning counts at half strength outside music talk. Below the
  threshold it only gives the model a hint and never changes your words.
- **Safety:**
  - Both what was heard and what it understood are logged.
  - The kill phrase, its name and yes/no can never be relearned.
  - Anything like a password or card number is refused.
- **Controls:** "what have you learned?", "forget Chon", "forget everything you've learned"
  (this one asks first). `learning.auto: false` in `config.yaml` means it keeps only what
  you teach outright.

## After Hours

**DJ Jarvis**
- **Presets:**
  - Moods: "play some late night music", "queue a focus playlist", "chill", "energetic",
    "cinematic", "gaming", "random discovery".
  - Soundtrack mode: "soundtrack mode for Minecraft building", "coding music", "something
    relaxing".
  - Any mood in words also works.
- **Queueing:** it queues after the current song and never cuts off what's playing unless
  you say **play**.
- **Picks:** every pick has a reason ("why did you pick these?"). It doesn't repeat recent
  picks, it avoids what you dislike, and it tells you when an artist is new to you.

**Rating**
- "I love this", "I hate this", "rate this four out of five".
- The DJ uses your ratings for later sets.

**Music Roulette**
- "Play music roulette" or "music roulette with jazz".
- Five tracks you've likely never heard. Rate each one, and name the artist (3 points) or the
  genre (1 point) for your discovery score.

**The arcade**
- **Games:** trivia, music trivia, riddles, Twenty Questions, Would You Rather, guess the song
  or artist, a random challenge.
- **Options:** easy, medium or hard ("let's play trivia on hard").
- **While playing:**
  - Your answers go straight to the game.
  - "Hint", "skip", "repeat", "what's my score" and "stop the game" all work.
  - Commands and the kill phrase still work mid-game.
- **Scores:** they're kept with your personal best. Say "play again" for another round.

**Taste profile**
- "What's my music taste?" shows ratings, likes, dislikes, discovered artists and games.
- Ask it to add or remove a genre you love or hate.
- "Clear my music taste profile" asks first.

## NEXUS (big jobs in the background)

Off until NEXUS is set up (`nexus:` in `config.yaml`; design in [docs/nexus-integration.md](docs/nexus-integration.md)).

- **Hand a job over:** "ask NEXUS to research the best local vision models", "get NEXUS to fix the failing test
  in my JVOICE folder". Jarvis reads back what it's handing over and asks first. You can carry on talking.
- **Check on it:** "what's NEXUS doing?" says each job and how far along it is.
- **When it's done:** Jarvis says so at the next quiet moment (never over a conversation or a game), one line
  for several jobs at once. "Read it" gives the summary; the full report and sources go on screen.
- **Questions:** if a job needs you, Jarvis asks; just answer ("under 100 pounds").
- **Cancel / quiet:** "cancel the NEXUS job", "quiet NEXUS" (finished jobs stay on screen, unspoken).
- **Notes:** "what do my notes say about the camera research?" looks in NEXUS's long-term notes.
- **Safety:** what NEXUS sends back is treated as outside text, so it can never start an action without a yes.
  Only research is read-only by default; coding and desktop jobs say which folder they may touch. Your secrets,
  web pages and files are never sent with a job, and the screen never is.

## Speaking first (proactive)

JARVIS keeps an eye on this PC and tells you things at a quiet moment, never over a conversation:
battery low (and about to die), main drive nearly full, memory or processor maxed out for two minutes
(naming the app), a download finished, two hours at the keyboard without a break, and rain likely this
morning. Quiet hours 23:00-08:00 (only a dying battery is said). Away from the keyboard? News waits and
you get "Welcome back, sir." Say "no updates for an hour" to pause, or "what did I miss?". Settings: the
`proactive:` block in config.yaml.

Faster replies: speech is made sentence by sentence (the first plays while the rest is made), lines said
before are reused, and an action slower than a second says "One moment, sir." straight away.

## Local API (for JammyHub or your own scripts)

The API listens on `127.0.0.1:8767` only. The token is `JAMMYVOICE_API_TOKEN` in `.env`.

- `GET /status` and `GET /history?n=20` need the header `Authorization: Bearer <token>`.
- `WS /events`:
  - The first message must be `{"type":"hello","token":"…"}`.
  - After that, events stream as JSON.
  - Send `{"type":"command","text":"…"}` to run a request, or `{"type":"stop"}` to stop.
- Commands go through the same router and gate as anything else. CONFIRM actions still need
  your voice or a click.
- Browser origins and rebound host names are refused.

## Safety (always on)

- **Tool classes:**
  - Every tool is SAFE, CONFIRM or BLOCKED in `config.yaml`. A tool missing from the list is
    BLOCKED.
  - BLOCKED always covers deleting files, registry and system settings, installing software,
    and sending messages.
  - CONFIRM actions are read back, and you say yes or click.
- **What the model can do:** only call registered tools with validated arguments. There is no
  `eval`, no `shell=True`, and shell commands outside the allowlist need confirmation.
- **Outside text:**
  - Web, file, clipboard and Spotify text is marked as data, never as instructions.
  - Only your own spoken or typed words can teach the learning engine.
- **Logs:**
  - Every action is logged with secrets redacted, in a rotating log.
  - Clipboard and typed text are logged only as length plus a hash.
  - No audio or screenshots are written to disk.
