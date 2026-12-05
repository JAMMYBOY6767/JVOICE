"""p50/p90 per stage from logs/jammyvoice.log ("turn" records)."""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

LOG = Path(__file__).resolve().parents[1] / "logs" / "jammyvoice.log"
n = int(sys.argv[1]) if len(sys.argv) > 1 else 20

turns = []
for line in LOG.read_text(encoding="utf-8").splitlines():
    try:
        r = json.loads(line)
    except json.JSONDecodeError:
        continue
    if r.get("msg") == "turn" and r.get("status") == "ok":
        turns.append(r)
turns = turns[-n:]
if not turns:
    sys.exit("no completed turns in the log yet")

stages = defaultdict(list)
for t in turns:
    for k, v in t.get("latency_ms", {}).items():
        stages[k].append(v)


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p * (len(xs) - 1)))]


print(f"last {len(turns)} turns (ms)      p50     p90")
for k in ("ack", "stt", "route", "llm_ttft", "tts_first", "total"):
    if stages[k]:
        print(f"  {k:12s}          {statistics.median(stages[k]):6.0f}  {pct(stages[k], 0.9):6.0f}")

# ---- phase 3: wake, barge-in, kill phrase, follow-up ----
recs = []
for line in LOG.read_text(encoding="utf-8").splitlines():
    try:
        recs.append(json.loads(line))
    except json.JSONDecodeError:
        pass
start = max((i for i, r in enumerate(recs) if r.get("msg") == "models ready"), default=0)
run = recs[start:]  # this run only
wakes = [r for r in run if r.get("msg") == "wake"]
barge = [r for r in run if r.get("msg") == "barge_in"]
kills = [r for r in run if r.get("msg") == "kill_phrase"]
heard = [r for r in run if r.get("msg") == "kill listen"]
turns_run = [r for r in run if r.get("msg") == "turn"]
print(f"\nthis run: {len(wakes)} wakes (scores {[r.get('score') for r in wakes]})")
for r in barge:
    print(f"  barge-in from {r.get('from')}: stop {r.get('stop_ms')} ms + mic backlog {r.get('backlog_ms')} ms")
for r in kills:
    print(f"  kill phrase {r.get('heard')!r}: silent {r.get('ms_after_speech')} ms after you stopped talking")
for r in [r for r in run if r.get("msg") == "trigger" and r.get("trigger") == "kill"]:
    print(f"  kill from {r.get('source')} ({r.get('from')} -> idle)")
by_status = defaultdict(int)
for r in turns_run:
    by_status[f"{r.get('origin')}/{r.get('status')}"] += 1
print(f"  turns by origin/status: {dict(by_status)}")
print(f"  kill listener heard {len(heard)} segments while speaking, false kills: "
      f"{sum(1 for r in heard if r.get('kill')) - len(kills)}")

by_tier = defaultdict(list)
for r in turns_run:
    if r.get("status") == "ok" and "total" in r.get("latency_ms", {}):
        by_tier[r.get("tier")].append(r["latency_ms"]["total"])
for tier, xs in sorted(by_tier.items(), key=lambda kv: str(kv[0])):
    print(f"  tier {tier}: {len(xs)} turns, total p50 {statistics.median(xs):.0f} ms, max {max(xs)} ms")
