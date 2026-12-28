# The big picture

Everything Jarvis does is this one journey.

```mermaid
flowchart TD
  A["You: Hey Jarvis, volume 40"] --> B["Mic listens for his name"]
  B --> C["Records until you pause"]
  C --> D["Speech becomes text"]
  D --> E["Swaps words you've taught him"]
  E --> F{"How hard is it?"}
  F -->|"Simple command"| G["Level 0: no AI"]
  F -->|"Normal question"| H["Level 1: fast AI"]
  F -->|"Hard question"| I["Level 2: big AI"]
  G --> J{"Safety gate"}
  H --> J
  I --> J
  J -->|"SAFE"| K["The tool runs"]
  J -->|"CONFIRM"| L["He asks you first"]
  J -->|"BLOCKED"| M["He refuses"]
  L -->|"You say yes"| K
  K --> N["He speaks, and the window shows it"]
```

If a question needs no tool ("why is the sky blue"), the AI's answer goes straight to his voice.

## The steps, and where each one lives

All code is inside `src/jammyvoice`.

| Step | Folder or file | More |
|---|---|---|
| Listen to the mic | `audio/capture.py` | [[04 Hearing]] |
| Notice "Hey Jarvis" | `wake/oww.py` | [[04 Hearing]] |
| Notice when you stop talking | `vad/silero.py`, `audio/endpointer.py` | [[04 Hearing]] |
| Voice to text | `stt/` | [[04 Hearing]] |
| Words you've taught him | `core/lexicon.py` | [[14 Memory and private files]] |
| Pick the level | `brain/router.py` | [[05 The brain]] |
| Commands with no AI | `brain/fastpath.py` | [[05 The brain]] |
| Talk to the AI | `brain/agent.py`, `brain/client.py` | [[05 The brain]] |
| Is this allowed? | `safety/gate.py` | [[06 Safety]] |
| Do it | `tools/` | [[07 Tools]] |
| Speak | `tts/`, `audio/playback.py` | [[08 Voice and personality]] |
| Show it | `hub/` | [[09 The window]] |
| Run all of the above in order | `core/orchestrator.py` | [[03 The conductor]] |

## Two ideas that explain most of the design

**The AI can't touch your PC.** It can only ask for a tool by name, like "volume_set, 40". The code checks the request and then does it, or doesn't. See [[06 Safety]].

**Every part does one job.** The part that hears never guesses what you meant. The part that decides never does anything. So when something goes wrong you can usually tell which folder to look in.

Next: [[02 Follow one command]]
