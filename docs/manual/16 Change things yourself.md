# Change things yourself

From easy to brave. Before any of these, copy the file you're about to edit. After, restart Jarvis: right-click his icon by the clock, choose **Quit Jarvis**, then open him from the desktop.

## Easy: just say it

- "When I say Minecraft Bedrock, open the OderSo launcher."
- "If I say activate movie mode, open Netflix and mute yourself." Join as many steps as you like with "and". Say "unmute yourself" to get his voice back, "list my shortcuts" to see them, and "delete the shortcut activate movie mode" to remove one.
- "When I say Sean in a music context, I mean Chon."
- "Remember that my exam is on Friday."

## Easy: name an app

In `config.yaml`, under `apps:`

```yaml
  paint: mspaint.exe
```

Most installed apps already work by name without this.

## Easy: a routine

In `config.yaml`, under `routines:`. Copy the spacing exactly. You only need this for things like his own spoken lines; most routines can just be said, as above.

```yaml
  bedtime:
    phrases: [bedtime, time for bed]
    steps:
      - tool: volume_set
        args: {level: 10}
      - tool: weather
      - say: "Sleep well, {a}."
```

`{a}` becomes "sir". Any tool name from the `safety` list works.

## Medium: his character

Open `src/jammyvoice/brain/prompts.py`. It's instructions in English between quote marks. Change the wording, keep the quotes. Add jokes and lines in `src/jammyvoice/core/lines.py`.

## Easy: colours

Just ask him: "change your theme to Iron Man", "make your colours green", "be less sarcastic". Or use **Settings, then Appearance.** Pick a theme, slide to your own colours, or paste colour codes like `#5CC8FF` into the boxes.

To add a theme of your own, open `src/jammyvoice/core/palette.py`, find `THEMES` and copy one of the entries: a short id, the name, the main colour and the second colour. Colours look like `"#5CC8FF"`. Search the web for "colour picker" to get a code.

## Brave: a new tool

This adds "flip a coin". It's been tried on a copy of this code and works. There are five small additions; [[02 Follow one command]] explains what each is for.

**1.** `src/jammyvoice/tools/args.py`: find `"time_now": NoArgs,` and add below it:

```python
    "flip_coin": NoArgs,
```

**2.** `src/jammyvoice/tools/defs.py`: find `async def date_today` and add above it, lined up with it:

```python
    async def flip_coin(_: A.NoArgs) -> ToolResult:
        import random

        return ToolResult(True, {}, random.choice(["Heads.", "Tails."]))
```

**3.** Same file: find `Tool("time_now"` and add below that line:

```python
        Tool("flip_coin", "Flip a coin: heads or tails.", A.NoArgs, flip_coin),
```

**4.** `config.yaml`: find `time_now: SAFE` and add below it:

```yaml
    flip_coin: SAFE
```

**5.** `src/jammyvoice/brain/fastpath.py`: find `_RULES: list` and add below that line:

```python
    (re.compile(r"(?:flip a coin|heads or tails)"), "flip_coin", {}),
```

Step 5 makes it instant. Without it, the AI can still choose the tool.

## Always: run the tests

There are over 1,400 automatic checks. In PowerShell, in the project folder:

```powershell
uv run pytest -q
```

It takes a few minutes. You want the last line to say `passed` with no `failed`. If something fails right after your change, your change caused it: undo it ([[18 Moving, updating and undoing]]).

Next: [[17 Fix it without Claude]]
