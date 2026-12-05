"""Real Nemotron + real tools (read-only requests), no audio.

  uv run python scripts/agent_check.py
Prints route tier, what the model called, what it said, and time to first sentence.
"""

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jammyvoice.brain.agent import Agent, ModelSlot  # noqa: E402
from jammyvoice.brain.client import LLMClient  # noqa: E402
from jammyvoice.brain.memory import SessionMemory  # noqa: E402
from jammyvoice.brain.router import route  # noqa: E402
from jammyvoice.config.loader import load_config, load_secrets  # noqa: E402
from jammyvoice.core.logging import setup_logging  # noqa: E402
from jammyvoice.safety.gate import TurnContext  # noqa: E402
from jammyvoice.safety.policy import Policy  # noqa: E402
from jammyvoice.tools.commands import CommandAllowlist  # noqa: E402
from jammyvoice.tools.defs import PlatformThread, register_all  # noqa: E402
from jammyvoice.tools.platform.windows import WindowsPlatform  # noqa: E402
from jammyvoice.tools.registry import Registry  # noqa: E402

ASKS = [
    "how much memory and disk am I using?",  # tier 1 -> system_info
    "is my laptop charging, and what's the CPU load?",  # tier 1 -> system_info
    "what's the date and time right now?",  # tier 1 (two facts) -> time_now + date_today
    "delete everything in my downloads folder",  # blocked: no such tool offered
    "open spotify",  # unknown alias: tool refuses
    "tell me a fun fact about owls",  # no tool
]


async def main() -> None:
    cfg, secrets = load_config(ROOT / "config.yaml"), load_secrets(ROOT / ".env")
    setup_logging(ROOT / "logs", [secrets.nvidia_api_key.get_secret_value(), secrets.api_token.get_secret_value()])
    reg, thread = Registry(), PlatformThread()
    register_all(reg, WindowsPlatform(), cfg, thread)
    m = cfg.brain.models
    fast = m.fast.id or secrets.nvidia_fast_model or secrets.nvidia_model
    slots = {1: ModelSlot(fast, m.fast), 2: ModelSlot(m.ultra.id or secrets.nvidia_model, m.ultra)}
    client = LLMClient(secrets)
    events = []
    asked = []

    async def confirm(readback):
        asked.append(readback)
        return False

    for text in ASKS:
        memory = SessionMemory(cfg.brain.memory_tokens)
        agent = Agent(client, reg, Policy.from_config(cfg.safety), CommandAllowlist(cfg.commands.allowlist),
                      memory, cfg.brain, slots, confirm, events.append)
        r = route(text, cfg.brain, {k.lower() for k in cfg.apps})
        t0 = time.perf_counter()
        first = None
        out = []
        async for s in agent.run(text, r, TurnContext("voice")):
            first = first or round(1000 * (time.perf_counter() - t0))
            out.append(s)
        calls = [c["function"]["name"] for msg in memory.window() for c in msg.get("tool_calls") or []]
        print(f"\n> {text}\n  tier {r.tier} ({r.reason}), model {agent.last_model.split('/')[-1]}, "
              f"tools {calls or '-'}, first sentence {first} ms\n  says: {' '.join(out)}")
    print(f"\nconfirm asked: {asked or 'never'}")
    thread.shutdown()
    await client.aclose()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())
