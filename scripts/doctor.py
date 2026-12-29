"""Is everything Jarvis needs working? Checks each part and says how to fix what isn't.

    uv run python scripts/doctor.py

The same check as Settings > Health, for when he won't open at all. Never prints your keys, and changes nothing.
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


async def main() -> int:
    from jammyvoice.config.loader import load_secrets
    from jammyvoice.core.doctor import check, listed_models, summary

    found = await check(ROOT)
    area = ""
    for f in found:
        if f.area != area:
            area = f.area
            print(area)
        print(f"  OK      {f.what}" if f.ok else f"  PROBLEM {f.what}\n          Fix: {f.fix}")
    if any(f.gone for f in found):
        try:
            print("\n  Models NVIDIA lists for your key (not all of them answer):")
            for i in await listed_models(load_secrets(ROOT / ".env")):
                print("    ", i)
        except Exception as e:  # noqa: BLE001
            print(f"  (couldn't list them: {type(e).__name__})")
    print(f"\n{summary(found)}")
    return 0 if all(f.ok for f in found) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
