"""Is everything Jarvis needs working? Each part checked, and how to fix what isn't.

Used by Settings > Health, by "run a health check", and by scripts/doctor.py. It needs nothing that's
already running, so it still works when the assistant has crashed. It reads the settings afresh, asks each
NVIDIA model for one word, changes nothing, and never shows a key."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

ELSEWHERE = ("www.cloudflare.com", "www.google.com")  # is it the internet, or only NVIDIA?


@dataclass(frozen=True)
class Finding:
    area: str
    ok: bool
    what: str
    fix: str = ""
    gone: bool = False  # NVIDIA has removed this model


async def online(timeout: float = 4.0) -> bool:
    async def reach(host: str) -> bool:
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(host, 443), timeout)
            w.close()
            return True
        except (OSError, TimeoutError):
            return False

    return any(await asyncio.gather(*(reach(h) for h in ELSEWHERE)))


async def ask_model(client, model: str) -> str | None:
    """None = it answered. Otherwise what kind of trouble."""
    from jammyvoice.brain.client import BrainError, TextDelta

    try:
        async for d in client.stream_chat(model, [{"role": "user", "content": "Say yes."}], max_tokens=20,
                                          extra_body={"chat_template_kwargs": {"enable_thinking": False}}):
            if isinstance(d, TextDelta) and d.text.strip():
                return None
        return "empty"
    except BrainError as e:
        return "gone" if "404" in str(e) or "410" in str(e) else e.kind


async def brain(cfg, secrets, client=None, is_online: Callable[[], Awaitable[bool]] = online) -> list[Finding]:
    from jammyvoice.brain.client import LLMClient

    area = "Thinking"
    jobs = [("Quick commands", cfg.brain.models.fast.id or secrets.nvidia_fast_model or secrets.nvidia_model,
             "NVIDIA_FAST_MODEL in the .env file" if not cfg.brain.models.fast.id else "brain.models.fast.id in config.yaml"),
            ("Questions", cfg.brain.models.ultra.id or secrets.nvidia_model,
             "brain.models.ultra.id in config.yaml" if cfg.brain.models.ultra.id else "NVIDIA_MODEL in the .env file"),
            ("Looking at the screen", cfg.brain.vision_model, "brain.vision_model in config.yaml")]
    names = list(dict.fromkeys(n for _, n, _ in jobs))
    mine = client is None
    client = client or LLMClient(secrets, connect_timeout=6.0, read_timeout=15.0)
    try:
        why = dict(zip(names, await asyncio.gather(*(ask_model(client, n) for n in names)), strict=True))
    finally:
        if mine:
            await client.aclose()
    kinds = set(why.values())
    if "auth" in kinds:
        return [Finding(area, False, "NVIDIA refused your key",
                        "It's wrong or has expired. Make a new one at build.nvidia.com and put it after "
                        "NVIDIA_API_KEY= in the .env file, then restart Jarvis.")]
    if kinds & {"network", "timeout", "server"} and not await is_online():
        return [Finding(area, False, "This PC can't reach the internet",
                        "Check your Wi-Fi or router. Simple commands still work without it.")]
    if kinds <= {"network", "timeout", "server", "rate_limit"}:
        if kinds == {"rate_limit"}:
            return [Finding(area, False, "NVIDIA says you've asked too much too quickly",
                            "Wait a minute or two, then try again.")]
        return [Finding(area, False, "NVIDIA is down",
                        "Nothing is wrong on your PC, and your internet works. Try again in a while. "
                        "Simple commands still work until it's back.")]
    out = []
    for job, name, where in jobs:
        k, short = why[name], name.rsplit("/", 1)[-1]
        if k is None:
            out.append(Finding(area, True, f"{job}: {short}"))
        elif k == "gone":
            out.append(Finding(area, False, f"{job}: NVIDIA has removed {short}",
                               f"Put another model's name in {where}, then restart Jarvis.", gone=True))
        elif k == "rate_limit":
            out.append(Finding(area, False, f"{job}: {short} is busy", "Wait a minute or two, then try again."))
        else:
            out.append(Finding(area, False, f"{job}: {short} isn't answering",
                               "NVIDIA is having trouble with this one model. Try again in a while."))
    return out


def voice_and_hearing(cfg, root: Path) -> list[Finding]:
    """Blocking: it asks Windows about the sound devices."""
    from jammyvoice.tts import kokoro

    area, out = "Voice and hearing", []
    if cfg.tts.engine != "kokoro" or kokoro.available(root / "models"):
        out.append(Finding(area, True, f"Voice: {cfg.tts.engine}"))
    else:
        out.append(Finding(area, False, "His voice files are missing, so he uses the robotic voice",
                           f"Put {kokoro.MODEL} and {kokoro.VOICES} in models/kokoro."))
    try:
        import sounddevice as sd

        for label, want, key in (("Microphone", cfg.audio.input_device, "max_input_channels"),
                                 ("Speaker", cfg.audio.output_device, "max_output_channels")):
            names = [d["name"] for d in sd.query_devices() if d[key] > 0]
            if not names:
                out.append(Finding(area, False, f"{label}: Windows can't find one",
                                   "Plug one in, or check Windows sound settings."))
            elif want is None or any(want.lower() in n.lower() or n.lower() in want.lower() for n in names):
                out.append(Finding(area, True, f"{label}: {want or 'Windows default'}"))
            else:
                out.append(Finding(area, False, f"{label}: {want} isn't there",
                                   "Plug it in, or pick another in Settings, General."))
    except Exception as e:  # noqa: BLE001
        out.append(Finding(area, False, f"Sound: {type(e).__name__}", "Restart the PC and try again."))
    return out


async def check(root: Path) -> list[Finding]:
    """Everything, in 1 to 20 seconds."""
    from jammyvoice.config.loader import ConfigError, load_config, load_secrets

    area, out = "Settings", []
    try:
        cfg = load_config(root / "config.yaml")
        out.append(Finding(area, True, "config.yaml"))
        secrets = load_secrets(root / ".env")
        out.append(Finding(area, True, ".env"))
    except ConfigError as e:
        return [*out, Finding(area, False, str(e), "Correct that line. Nothing else can be checked until then.")]
    thinking, sound = await asyncio.gather(brain(cfg, secrets), asyncio.to_thread(voice_and_hearing, cfg, root))
    return [*out, *thinking, *sound]


def summary(found: list[Finding]) -> str:
    n = sum(not f.ok for f in found)
    return "Everything is working." if n == 0 else "1 problem found." if n == 1 else f"{n} problems found."


async def listed_models(secrets) -> list[str]:
    """The names NVIDIA lists for this key. Not all of them answer."""
    from jammyvoice.brain.client import LLMClient

    client = LLMClient(secrets, connect_timeout=6.0, read_timeout=15.0)
    try:
        return sorted([m.id async for m in client._client.models.list()])
    finally:
        await client.aclose()
