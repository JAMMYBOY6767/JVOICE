# Follow one command

You say: **"what time is it"**. Here is the real code it passes through. Open each file in VS Code and use **Ctrl+F** to find the words in bold.

## 1. Spot the command

`src/jammyvoice/brain/fastpath.py`, search **_RULES**. It's a list of sentences he knows without any AI:

```python
(re.compile(r"(?:what time is it|what's the time|...|time)"), "time_now", {}),
```

In English: if you said any of these, use the tool called `time_now`, with no extra details. The `|` means "or".

## 2. Choose the level

`src/jammyvoice/brain/router.py`, search **def route**. It tries the list above first. It matched, so this is level 0 and the internet isn't used at all.

## 3. Check the request makes sense

`src/jammyvoice/tools/args.py`, search **ARG_MODELS**. Every tool lists the details it accepts:

```python
"time_now": NoArgs,
```

`NoArgs` means it takes none. For volume the entry says a number from 0 to 100, so "volume 900" can't get through.

## 4. Is it allowed?

`config.yaml`, search **time_now**:

```yaml
time_now: SAFE
```

`src/jammyvoice/safety/gate.py`, search **def check**, reads that and says go ahead.

## 5. Do it

`src/jammyvoice/tools/defs.py`, search **def time_now**:

```python
async def time_now(_: A.NoArgs) -> ToolResult:
    t = platform.now()
    return ToolResult(True, {"time": t.isoformat(timespec="minutes")}, say_time(t, a))
```

Line by line:
- `async def time_now` starts a piece of code called `time_now`.
- `t = platform.now()` asks Windows for the time and calls it `t`.
- `return ToolResult(...)` hands back three things: it worked (`True`), the facts for the AI, and the sentence to say out loud.

## 6. Tell everyone the tool exists

Same file, search **Tool("time_now"**:

```python
Tool("time_now", "Current local time.", A.NoArgs, time_now),
```

The words in the middle are what the AI reads when it's choosing a tool. If you asked in an unusual way ("is it late?"), the AI would pick this tool by reading that description.

## 7. Say it

The sentence goes back to `src/jammyvoice/core/orchestrator.py`, which hands it to his voice and to the window.

> [!success] That's the whole pattern
> Every one of his tools works this way: a name, the details it takes, a safety level, the code, and a description. Once you can read this one you can read them all. [[16 Change things yourself]] shows you how to add your own.

## Reading Python in one minute

| You see | It means |
|---|---|
| `# words` | A note for people. The computer ignores it. |
| `"""words"""` at the top of a file | What the file is for. **Always read this first.** |
| `def name(...)` | A piece of code with a name, to be used elsewhere |
| `async def` | The same, but it can wait for something without freezing Jarvis |
| `class Name` | A bundle of code and data that belong together |
| `import x` | Use code from another file |
| `if` / `else` | Choose |
| `return x` | Finish and hand back `x` |
| Spaces at the start of a line | They matter. They show what belongs inside what. |
