"""Phase 1 smoke test for the NVIDIA API.

For each model: time-to-first-token, native tool calling (streamed and not),
and which reasoning on/off switch works. Writes docs/phase1-findings.md.
The API key is never printed.

    uv run python scripts/smoke_nvidia.py                 # NVIDIA_MODEL (+ NVIDIA_FAST_MODEL)
    uv run python scripts/smoke_nvidia.py --auto-fast     #  also every small chat nemotron
    uv run python scripts/smoke_nvidia.py --fast nvidia/some-model other/model
"""

from __future__ import annotations

import argparse
import difflib
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import openai
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jammyvoice.config.loader import ConfigError, load_secrets  # noqa: E402

TOOL = {
    "type": "function",
    "function": {
        "name": "get_time",
        "description": "Get the current local time.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}
# (label, system prompt, extra_body) per switch style
SWITCHES = [
    ("detailed thinking on/off", ("detailed thinking on", None), ("detailed thinking off", None)),
    ("/think vs /no_think", ("/think", None), ("/no_think", None)),
    (
        "chat_template_kwargs.enable_thinking",
        ("", {"chat_template_kwargs": {"enable_thinking": True}}),
        ("", {"chat_template_kwargs": {"enable_thinking": False}}),
    ),
]
FAST_HINTS = ("nano", "super", "mini", "bolt", "lightning")
SKIP_HINTS = ("embed", "safety", "guard", "-vl-", "omni", "rerank")
NO_THINK = {"chat_template_kwargs": {"enable_thinking": False}}  # how we will run it
REASON_Q = "What is 17 times 23? Reply with just the number."


@dataclass
class Result:
    model: str
    ttft_ms: list[float] = field(default_factory=list)
    total_ms: list[float] = field(default_factory=list)
    tool_plain: str = "-"
    tool_stream: str = "-"
    switches: dict[str, str] = field(default_factory=dict)
    error: str = ""


def explain(e: Exception) -> str:
    if isinstance(e, openai.AuthenticationError):
        return "key rejected (401): check NVIDIA_API_KEY in .env"
    if isinstance(e, openai.PermissionDeniedError):
        return "forbidden (403): key invalid, or not allowed to use this model"
    if isinstance(e, openai.NotFoundError):
        return "model not found (404)"
    if isinstance(e, openai.RateLimitError):
        return "rate limited (429)"
    if isinstance(e, openai.APITimeoutError):
        return "timed out"
    if isinstance(e, openai.APIConnectionError):
        return "network error: can't reach the API"
    if isinstance(e, openai.BadRequestError):
        return f"bad request (400): {str(e)[:120]}"
    if isinstance(e, openai.APIStatusError):
        if e.status_code == 410:
            return "model retired (410): pick a current id from the list above"
        return f"server error ({e.status_code})"
    return f"{type(e).__name__}: {str(e)[:120]}"


def call(fn, *a, **kw):
    """One retry on 429 (honours Retry-After, max 10 s)."""
    try:
        return fn(*a, **kw)
    except openai.RateLimitError as e:
        wait = min(float(e.response.headers.get("retry-after", 3) or 3), 10)
        print(f"    rate limited, waiting {wait:.0f}s")
        time.sleep(wait)
        return fn(*a, **kw)


def stream_once(client, model, messages, tools=None, extra_body=None):
    """Return (ttft_ms, total_ms, text, reasoning_text, tool_names)."""
    t0 = time.perf_counter()
    ttft = None
    text, reasoning, tools_seen = [], [], {}
    kw = dict(model=model, messages=messages, stream=True, max_tokens=256, temperature=0)
    if tools:
        kw["tools"] = tools
    if extra_body:
        kw["extra_body"] = extra_body
    for chunk in call(client.chat.completions.create, **kw):
        if not chunk.choices:
            continue
        d = chunk.choices[0].delta
        # first *answer* token: hidden reasoning doesn't count, it can't be spoken
        if ttft is None and (d.content or d.tool_calls):
            ttft = (time.perf_counter() - t0) * 1000
        if d.content:
            text.append(d.content)
        if getattr(d, "reasoning_content", None):
            reasoning.append(d.reasoning_content)
        for tc in d.tool_calls or []:
            if tc.function and tc.function.name:
                tools_seen[tc.index] = tc.function.name
    total = (time.perf_counter() - t0) * 1000
    return ttft or total, total, "".join(text), "".join(reasoning), list(tools_seen.values())


def test_model(client, model: str, runs: int) -> Result:
    r = Result(model)
    print(f"\n== {model}")
    msgs = [{"role": "user", "content": "Say hi in five words."}]
    for i in range(runs):
        try:
            ttft, total, *_ = stream_once(client, model, msgs, extra_body=NO_THINK)
            r.ttft_ms.append(ttft)
            r.total_ms.append(total)
            print(f"  run {i + 1}: first token {ttft:.0f} ms, total {total:.0f} ms")
        except Exception as e:  # noqa: BLE001 - report and move on
            r.error = explain(e)
            print(f"  FAILED: {r.error}")
            return r

    tool_msgs = [{"role": "user", "content": "What time is it? Use the tool."}]
    try:
        resp = call(
            client.chat.completions.create, model=model, messages=tool_msgs, tools=[TOOL], max_tokens=256, temperature=0
        )
        calls = resp.choices[0].message.tool_calls or []
        r.tool_plain = "PASS" if any(c.function.name == "get_time" for c in calls) else "FAIL (no call)"
    except Exception as e:  # noqa: BLE001
        r.tool_plain = f"FAIL ({explain(e)})"
    try:
        *_, names = stream_once(client, model, tool_msgs, tools=[TOOL])
        r.tool_stream = "PASS" if "get_time" in names else "FAIL (no call)"
    except Exception as e:  # noqa: BLE001
        r.tool_stream = f"FAIL ({explain(e)})"
    print(f"  tool calling: plain {r.tool_plain}, streamed {r.tool_stream}")

    for label, (on_sys, on_body), (off_sys, off_body) in SWITCHES:
        out = []
        try:
            for mode, sysmsg, body in (("on", on_sys, on_body), ("off", off_sys, off_body)):
                m = ([{"role": "system", "content": sysmsg}] if sysmsg else []) + [
                    {"role": "user", "content": REASON_Q}
                ]
                ttft, total, text, reasoning, _ = stream_once(client, model, m, extra_body=body)
                thought = bool(reasoning.strip()) or "<think>" in text
                out.append((mode, thought, ttft, total))
            (_, t_on, _, tot_on), (_, t_off, _, tot_off) = out
            works = t_on and not t_off
            verdict = "WORKS" if works else ("always thinks" if t_on and t_off else "no effect")
            r.switches[label] = f"{verdict} (on {tot_on:.0f} ms / off {tot_off:.0f} ms)"
        except Exception as e:  # noqa: BLE001
            r.switches[label] = f"error: {explain(e)}"
        print(f"  reasoning [{label}]: {r.switches[label]}")
    return r


def to_markdown(results: list[Result], nemotron_ids: list[str]) -> str:
    lines = [
        "# Phase 1 findings: NVIDIA API",
        "",
        f"Run: {time.strftime('%Y-%m-%d %H:%M')}. Generated by `scripts/smoke_nvidia.py`.",
        "",
        "## Models (p50 over runs)",
        "",
        "| Model | First answer token ms (thinking off) | Total ms | Tools (plain) | Tools (stream) | Error |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        ft = f"{statistics.median(r.ttft_ms):.0f}" if r.ttft_ms else "-"
        tt = f"{statistics.median(r.total_ms):.0f}" if r.total_ms else "-"
        lines.append(f"| `{r.model}` | {ft} | {tt} | {r.tool_plain} | {r.tool_stream} | {r.error} |")
    lines += ["", "## Reasoning switches", ""]
    for r in results:
        if r.switches:
            lines.append(f"**`{r.model}`**")
            lines += [f"- {k}: {v}" for k, v in r.switches.items()]
            lines.append("")
    lines += ["## Nemotron models visible to this key", ""] + [f"- `{m}`" for m in nemotron_ids]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", nargs="*", default=[], help="extra model ids to test")
    ap.add_argument("--auto-fast", action="store_true", help="also test every small chat nemotron")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--out", default=str(ROOT / "docs" / "phase1-findings.md"))
    a = ap.parse_args()

    try:
        s = load_secrets(ROOT / ".env")
    except ConfigError as e:
        print(f"Setup problem: {e}")
        return 2
    client = OpenAI(
        base_url=s.nvidia_base_url,
        api_key=s.nvidia_api_key.get_secret_value(),
        timeout=openai.Timeout(60, connect=5),
        max_retries=0,
    )
    print(f"API: {s.nvidia_base_url}")
    try:
        all_ids = sorted(m.id for m in client.models.list())
    except Exception as e:  # noqa: BLE001
        print(f"Can't list models: {explain(e)}")
        return 1
    nemo = [m for m in all_ids if "nemotron" in m.lower()]
    print(f"{len(all_ids)} models, {len(nemo)} nemotron:")
    for m in nemo:
        print(f"  {m}")

    targets = [s.nvidia_model] + ([s.nvidia_fast_model] if s.nvidia_fast_model else []) + a.fast
    if a.auto_fast:
        targets += [m for m in nemo if any(k in m.lower() for k in FAST_HINTS)
                    and not any(k in m.lower() for k in SKIP_HINTS)]
    targets = list(dict.fromkeys(targets))
    for t in targets:
        if t not in all_ids:
            near = difflib.get_close_matches(t, all_ids, n=3, cutoff=0.4)
            print(f"\nWARNING: '{t}' is not in the model list. Close: {near}")

    results = [test_model(client, m, a.runs) for m in targets]
    md = to_markdown(results, nemo)
    Path(a.out).write_text(md, encoding="utf-8")
    print(f"\nWrote {a.out}")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
