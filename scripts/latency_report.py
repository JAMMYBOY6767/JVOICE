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
