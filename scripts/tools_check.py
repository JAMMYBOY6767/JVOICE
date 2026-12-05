"""Call each phase-4 tool directly on this PC and print what it says.

  uv run python scripts/tools_check.py            safe checks; volume is restored after
  uv run python scripts/tools_check.py --open     also opens the browser alias (JBrowser)
  uv run python scripts/tools_check.py --media    also sends play/pause twice
  uv run python scripts/tools_check.py --lock     also locks the screen
"""

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jammyvoice.config.loader import load_config  # noqa: E402
from jammyvoice.safety.gate import TurnContext, check  # noqa: E402
from jammyvoice.safety.policy import Policy  # noqa: E402
from jammyvoice.tools.commands import CommandAllowlist  # noqa: E402
from jammyvoice.tools.defs import PlatformThread, register_all  # noqa: E402
from jammyvoice.tools.platform.windows import WindowsPlatform  # noqa: E402
from jammyvoice.tools.registry import Registry  # noqa: E402


async def main() -> int:
    cfg = load_config(ROOT / "config.yaml")
    reg, thread = Registry(), PlatformThread()
    register_all(reg, WindowsPlatform(), cfg, thread)
    policy, allow = Policy.from_config(cfg.safety), CommandAllowlist(cfg.commands.allowlist)
    flags = set(sys.argv[1:])
    failures = 0

    async def run(name, args=None):
        nonlocal failures
        a = reg.validate(name, args or {})
        decision = check(name, a, TurnContext("voice"), policy, allow)
        t = time.perf_counter()
        try:
            res = await reg.get(name).run(a)
            ms = round(1000 * (time.perf_counter() - t))
            print(f"  {name:12s} {str(args or ''):32s} [{type(decision).__name__}] {ms:4d} ms  ok={res.ok}  -> {res.say!r}")
            return res
        except Exception as e:
            failures += 1
            print(f"  {name:12s} {str(args or ''):32s} FAILED {type(e).__name__}: {e}")

    print("read-only:")
    await run("time_now")
    await run("date_today")
    await run("system_info", {"fields": ["battery"]})
    await run("system_info", {"fields": ["cpu", "ram", "disk", "temps", "gpu"]})
    await run("focus_app", {"alias": "notepad"})
    await run("open_app", {"alias": "spotify"})  # unknown alias: must refuse, run nothing

    print("volume (restored afterwards):")
    before = (await run("volume_step", {"delta": 0})).data["volume"]
    await run("volume_set", {"level": 30})
    await run("volume_step", {"delta": 10})
    await run("mute", {"on": True})
    await run("mute", {"on": False})
    await run("volume_set", {"level": before})

    if "--media" in flags:
        print("media:")
        await run("media", {"action": "play_pause"})
        await asyncio.sleep(1)
        await run("media", {"action": "play_pause"})
    if "--open" in flags:
        print("open:")
        await run("open_app", {"alias": "browser"})
    if "--lock" in flags:
        print("lock:")
        await run("lock_screen")
    thread.shutdown()
    print("ALL OK" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
