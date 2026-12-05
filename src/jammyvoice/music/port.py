"""How the DJ and the music games reach Spotify: through the same registered, validated tools
the model uses (the extension inside Spotify), never around them."""

from jammyvoice.tools.registry import Registry, ToolResult


class MusicPort:
    def __init__(self, registry: Registry):
        self.reg = registry

    async def _run(self, name: str, args: dict) -> ToolResult:
        if name not in self.reg.names():
            return ToolResult(False, {}, "Spotify isn't set up.")
        return await self.reg.get(name).run(self.reg.validate(name, args))

    async def now(self) -> dict | None:
        """What's on: {"title", "artist", "playing"...}, or None if nothing / Spotify can't say."""
        res = await self._run("spotify_now_playing", {})
        return res.data if res.ok and res.data.get("title") else None

    async def play(self, query: str, kind: str = "track") -> ToolResult:
        return await self._run("spotify_play", {"query": query[:120], "kind": kind})

    async def queue(self, query: str) -> ToolResult:
        return await self._run("spotify_queue", {"query": query[:120]})
