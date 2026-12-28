"""Is everything Jarvis needs working? Checks each part and says how to fix what isn't.

    uv run python scripts/doctor.py

Asks each NVIDIA model for one word. Never prints your keys, and changes nothing.
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

bad = 0


def good(what: str) -> None:
    print(f"  OK      {what}")


def problem(what: str, fix: str) -> None:
    global bad
    bad += 1
    print(f"  PROBLEM {what}\n          Fix: {fix}")


async def models(cfg, secrets) -> None:
    from jammyvoice.brain.client import BrainError, LLMClient, TextDelta

    client = LLMClient(secrets, connect_timeout=8.0, read_timeout=30.0)

    async def ask(model: str) -> str | None:
        """None = it answered; otherwise why not."""
        try:
            async for d in client.stream_chat(model, [{"role": "user", "content": "Say yes."}], max_tokens=20,
                                              extra_body={"chat_template_kwargs": {"enable_thinking": False}}):
                if isinstance(d, TextDelta) and d.text.strip():
                    return None
            return "it sent an empty answer"
        except BrainError as e:
            return str(e)

    fast = cfg.brain.models.fast.id or secrets.nvidia_fast_model or secrets.nvidia_model
    uses = {"quick answers (fast)": (fast, "NVIDIA_FAST_MODEL in .env, or brain.models.fast.id in config.yaml"),
            "hard questions (ultra)": (cfg.brain.models.ultra.id or secrets.nvidia_model,
                                       "brain.models.ultra.id in config.yaml"),
            "looking at the screen": (cfg.brain.vision_model, "brain.vision_model in config.yaml")}
    try:
        names = {name for name, _ in uses.values()}
        why = dict(zip(names, await asyncio.gather(*(ask(n) for n in names)), strict=True))
        for job, (name, where) in uses.items():
            if why[name] is None:
                good(f"{job}: {name}")
            elif "404" in why[name]:
                problem(f"{job}: {name} is gone from NVIDIA", f"put another model's name in {where}")
            else:
                problem(f"{job}: {name}: {why[name]}",
                        "401 or 403 = the key in .env is wrong or expired; timeout or offline = try again later")
        if any(why.values()):
            try:
                ids = sorted([m.id async for m in client._client.models.list()])
                print("\n  Models NVIDIA lists for your key (not all of them answer):")
                for i in ids:
                    print("    ", i)
            except Exception as e:  # noqa: BLE001
                print(f"  (couldn't list the models: {type(e).__name__})")
    finally:
        await client.aclose()


def main() -> int:
    from jammyvoice.config.loader import ConfigError, load_config, load_secrets

    print("Settings")
    try:
        cfg = load_config(ROOT / "config.yaml")
        good("config.yaml")
        secrets = load_secrets(ROOT / ".env")
        good(".env")
    except ConfigError as e:
        problem(str(e), "correct that line; nothing else can be checked until then")
        return 1

    print("Thinking (NVIDIA)")
    asyncio.run(models(cfg, secrets))

    print("Voice and hearing")
    from jammyvoice.tts import kokoro

    if cfg.tts.engine != "kokoro" or kokoro.available(ROOT / "models"):
        good(f"voice: {cfg.tts.engine}")
    else:
        problem("Kokoro's voice files are missing, so he uses the robotic voice",
                f"put {kokoro.MODEL} and {kokoro.VOICES} in models/kokoro (copy them from your old PC)")
    try:
        import sounddevice as sd

        for label, want, key in (("microphone", cfg.audio.input_device, "max_input_channels"),
                                 ("speaker", cfg.audio.output_device, "max_output_channels")):
            names = [d["name"] for d in sd.query_devices() if d[key] > 0]
            if not names:
                problem(f"Windows has no {label}", "plug one in, or check Windows sound settings")
            elif want is None or any(want.lower() in n.lower() or n.lower() in want.lower() for n in names):
                good(f"{label}: {want or 'Windows default'}")
            else:
                problem(f"the {label} \"{want}\" isn't there", "pick another in Settings > Sound")
    except Exception as e:  # noqa: BLE001
        problem(f"sound: {type(e).__name__}", "restart the PC and try again")

    print("\nAll good." if not bad else f"\n{bad} problem(s). Start with the first one.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
