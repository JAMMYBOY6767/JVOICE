"""Pair a phone with JARVIS when he has no screen to show the code on (server mode).

Run it on the same machine while JARVIS is running:  python -m jammyvoice.pair
It asks the running JARVIS for a code over the local API (127.0.0.1, the token in .env) and prints it
here. The code works once, for 5 minutes: type it into Jammy Mobile.

Pairing is a CONFIRM action. Running this command is your yes to it, so it answers yes to that one
question ("Run pair phone, sir?") and no to any other question JARVIS asks meanwhile.
"""

import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_CODE = re.compile(r"pairing code: (\d{6})")


class PairError(RuntimeError):
    pass


async def get_code(port: int, token: str, timeout: float = 30.0) -> str:
    from websockets.asyncio.client import connect

    try:
        async with asyncio.timeout(timeout), connect(f"ws://127.0.0.1:{port}/events") as ws:
            await ws.send(json.dumps({"type": "hello", "token": token}))
            sent = False
            async for raw in ws:
                msg = json.loads(raw) if isinstance(raw, str) else {}
                if msg.get("type") == "ready" and not sent:
                    await ws.send(json.dumps({"type": "command", "text": "pair my phone"}))
                    sent = True
                elif msg.get("type") == "event" and msg.get("event") == "confirm":
                    readback = str((msg.get("data") or {}).get("readback", "")).lower()
                    await ws.send(json.dumps({"type": "answer", "yes": readback.startswith("run pair phone")}))
                elif msg.get("type") == "event" and msg.get("event") == "show":
                    m = _CODE.search(str((msg.get("data") or {}).get("text", "")))
                    if m:
                        return m.group(1)
            raise PairError("JARVIS closed the connection")
    except TimeoutError:
        raise PairError("JARVIS didn't give a code in time") from None
    except OSError:
        raise PairError(f"JARVIS isn't running (nothing on 127.0.0.1:{port})") from None


def main() -> int:
    from jammyvoice.config.loader import ConfigError, load_config, load_secrets

    try:
        cfg = load_config(ROOT / "config.yaml")
        secrets = load_secrets(ROOT / ".env")
    except ConfigError as e:
        print(f"Can't read the settings: {e}")
        return 2
    try:
        code = asyncio.run(get_code(cfg.api.port, secrets.api_token.get_secret_value()))
    except PairError as e:
        print(f"No code: {e}.")
        return 1
    print(f"Pairing code: {code}  (type it into Jammy Mobile within 5 minutes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
