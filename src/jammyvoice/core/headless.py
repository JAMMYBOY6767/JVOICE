"""Server mode: JARVIS on a machine with no screen, mic or speakers (a Debian homelab box).

You talk to him from Jammy Mobile: the phone is the mic and the speaker, over Tailscale. Here there's no
wake word, no hotkeys, no JammyHub and nothing that drives a Windows desktop. What's left is what works
anywhere: questions, the web, weather, news, memory, what he's learned, NEXUS and MCP tools.

Started with `python -m jammyvoice --server`. Pair a phone with `python -m jammyvoice.pair`.
"""

from collections.abc import AsyncIterator
from datetime import datetime

import numpy as np

# Tools that work on a server. Everything else (apps, volume, Spotify, the screen, files, power, the
# hand camera, the holodeck...) drives the PC's desktop and is left out, not just refused.
SERVER_TOOLS = frozenset({
    "ask_web", "web_search", "read_webpage", "lookup", "define", "news", "weather", "escalate",
    "time_now", "date_today", "voice_speed", "calculate",
    "remember", "recall", "forget",
    "learned_list", "learned_forget", "learned_clear",
    "phone_open_music", "pair_phone", "phones_forget",
})
SERVER_PREFIXES = ("nexus_", "mcp__")


def server_tool(name: str) -> bool:
    return name in SERVER_TOOLS or name.startswith(SERVER_PREFIXES)


class NotOnServer(RuntimeError):
    pass


class ServerPlatform:
    """Platform for the server: the clock, and no apps. Nothing here drives a desktop."""

    def now(self) -> datetime:
        return datetime.now()

    def list_apps(self) -> list:
        return []

    def __getattr__(self, name: str):
        def refuse(*_a, **_k):
            raise NotOnServer(f"{name} needs the PC's desktop; this is the server")

        return refuse


class NullMic:
    """No microphone on the server: the phone sends its audio over the API instead."""

    def frames(self) -> AsyncIterator[np.ndarray]:
        raise NotOnServer("no microphone on the server")

    def close(self) -> None:
        pass

    def switch(self, device) -> None:
        pass

    def level(self) -> float:
        return 0.0


class NullPlayer:
    """No speakers on the server: a phone's turn plays on the phone (api.phones.RemotePlayer). Anything
    else (a greeting nobody asked for) is made and dropped."""

    async def play(self, chunks: AsyncIterator[np.ndarray], rate: int, on_first_audio=None) -> bool:
        first = True
        async for _ in chunks:
            if first and on_first_audio is not None:
                on_first_audio()
            first = False
        return True

    def stop(self) -> None:
        pass

    def switch(self, device) -> None:
        pass

    def level(self) -> float:
        return 0.0


class NullWake:
    """No wake word without a microphone."""

    def warmup(self) -> None:
        pass

    def reset(self) -> None:
        pass

    def score(self, frame) -> float:
        return 0.0

