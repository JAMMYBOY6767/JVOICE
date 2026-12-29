# The brain

The folder is `src/jammyvoice/brain`.

## Three levels

`router.py` picks the cheapest level that can do the job.

| Level | For | How |
|---|---|---|
| 0 | "volume 40", "open Steam", "what is 90x5" | A list of sentences in `fastpath.py`. No AI, no internet for the deciding. |
| 1 | Things to do on the PC, and chat | The fast NVIDIA model. It's better at really doing things. |
| 2 | Questions | The big NVIDIA model. It knows more. |

The hardest questions (puzzles, "should I...", sums told as a story, or when you say "think harder") also get thinking time on level 2. He says he's thinking, then takes about 5 to 15 seconds.

Sums never go to an AI at all: `tools/maths.py` works them out exactly.

Words like "compare", "plan" and "write" push a question to level 2. You can change that list: `brain.complexity_keywords` in `config.yaml`. The fast model can also pass a question up by itself, with a tool called `escalate`.

## How the AI does things

The AI only writes text. `agent.py` is the loop that lets it act:

```mermaid
flowchart LR
  A["Your words, his rules, the tool list"] --> B["NVIDIA model"]
  B -->|"wants a tool"| C["Safety gate, then the tool"]
  C -->|"result"| B
  B -->|"has the answer"| D["Speak it"]
```

It goes round at most 4 times (`brain.max_tool_rounds`), so it can't loop forever.

## The files

- `client.py`: the phone line to NVIDIA. Words arrive one at a time, so he can start talking before the answer is finished.
- `prompts.py`: **his character and rules, in plain English.** It's the easiest file to read and one of the most powerful.
- `manner.py`: the humour, sarcasm, sophistication and "sir" sliders. See [[08 Voice and personality]].
- `memory.py`: remembers this conversation, dropping the oldest parts when it gets long. It's empty again after a restart. Lasting memories are in [[14 Memory and private files]].
- `spoken.py`: decides what's said out loud and what only goes on screen, like code or long lists.
- `json_actions.py` and `toolcalls.py`: read the AI's tool requests, including when it writes one as ordinary text by mistake.
- `vision.py`: "what's on my screen". It sends one screenshot to NVIDIA, only when you ask, and never saves it.

## Which models

- Fast: `NVIDIA_FAST_MODEL` in `.env`
- Big: `brain.models.ultra.id` in `config.yaml`
- Screen: `brain.vision_model` in `config.yaml`

> [!warning] The most likely thing to break one day
> NVIDIA removes old models from the free service. It has already happened once, in December 2026. The cure is one line: see [[17 Fix it without Claude]].

Next: [[06 Safety]]
