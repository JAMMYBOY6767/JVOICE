"""Control the Spotify app through a small Spicetify extension.

JammyVoice listens on 127.0.0.1 only. The extension inside Spotify connects, sends a
key that only it and JammyVoice know (kept in data/, separate from any other key),
and then runs a short fixed list of commands: play, now playing, like, queue, shuffle.
Nothing it sends back is treated as an instruction: song titles are data.
"""

import asyncio
import hmac
import itertools
import json
import logging
import os
import secrets
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

EXT_NAME = "jammyvoice.js"
# Spotify's own pages are served from this origin. A web page elsewhere can't fake it.
ORIGINS = ["https://xpui.app.spotify.com"]
COMMANDS = {"play", "find", "now_playing", "like", "queue", "shuffle"}


class SpicetifyError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def load_token(path: Path) -> str:
    """The extension's key: made once, kept in data/, never logged."""
    try:
        tok = path.read_text(encoding="utf-8").strip()
        if len(tok) >= 32:
            return tok
    except OSError:
        pass
    tok = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(tok, encoding="utf-8")
    return tok


def spicetify_exe() -> Path | None:
    found = shutil.which("spicetify")
    if found:
        return Path(found)
    p = Path(os.environ.get("LOCALAPPDATA", "")) / "spicetify" / "spicetify.exe"
    return p if p.is_file() else None


def extensions_dir() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "spicetify" / "Extensions"


def config_path() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "spicetify" / "config-xpui.ini"


def _listed(ini: Path) -> bool:
    """Is our extension in Spicetify's `extensions = a.js|b.js` line?"""
    try:
        text = ini.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "extensions":
            return EXT_NAME in [v.strip() for v in value.split("|")]
    return False


def is_installed() -> bool:
    """The file is there and Spicetify has it switched on."""
    return (extensions_dir() / EXT_NAME).is_file() and _listed(config_path())


class SpicetifyLink:
    """The WebSocket the extension connects to. Lives on the core's event loop."""

    def __init__(self, token: str, port: int = 8766, host: str = "127.0.0.1"):
        if host != "127.0.0.1":
            raise ValueError("the Spotify link only listens on 127.0.0.1")
        self.token, self.port, self.host = token, port, host
        self._server = None
        self._ws = None
        self._pending: dict[str, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self._ready = asyncio.Event()
        self.installed = is_installed  # replaceable in tests

    @property
    def connected(self) -> bool:
        return self._ws is not None

    async def start(self) -> None:
        from websockets.asyncio.server import serve

        self._server = await serve(self._handle, self.host, self.port, origins=ORIGINS, max_size=256 * 1024,
                                   process_request=self._check_request)
        log.info("spotify link listening", extra={"port": self.port})

    def _check_request(self, conn, request):
        origin = request.headers.get("Origin")
        if origin not in ORIGINS:
            log.warning("spotify link refused a connection", extra={"origin": (origin or "none")[:60]})
        return None  # websockets itself refuses the wrong origin

    async def _handle(self, ws) -> None:
        try:
            hello = json.loads(await asyncio.wait_for(ws.recv(), 5))
            ok = isinstance(hello, dict) and hello.get("type") == "hello" and isinstance(hello.get("token"), str)
            if not ok or not hmac.compare_digest(hello["token"].encode(), self.token.encode()):
                log.warning("spotify link: wrong key")
                await ws.close(4401, "bad key")
                return
        except (TimeoutError, ValueError, Exception):  # noqa: BLE001 -- anything odd: drop it
            await ws.close(4400, "no hello")
            return
        old, self._ws = self._ws, ws
        if old is not None:
            await old.close(4000, "replaced")
        self._ready.set()
        log.info("spotify connected", extra={"spotify": str(hello.get("version", ""))[:20]})
        try:
            async for raw in ws:
                self._reply(raw)
        except Exception:  # noqa: BLE001 -- connection dropped
            pass
        finally:
            if self._ws is ws:
                self._ws = None
                self._ready.clear()
                for f in self._pending.values():
                    if not f.done():
                        f.set_exception(SpicetifyError("Spotify closed"))
                self._pending.clear()
                log.info("spotify disconnected")

    def _reply(self, raw) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        f = self._pending.pop(str(msg.get("id")), None)
        if f is None or f.done():
            return
        if msg.get("ok"):
            f.set_result(msg.get("data") if isinstance(msg.get("data"), dict) else {})
        else:
            f.set_exception(SpicetifyError(str(msg.get("error") or "Spotify said no")[:200]))

    async def wait_connected(self, timeout: float) -> bool:
        if self.connected:
            return True
        try:
            await asyncio.wait_for(self._ready.wait(), timeout)
        except TimeoutError:
            return False
        return self.connected

    async def call(self, cmd: str, timeout: float = 8.0, **args) -> dict:
        if cmd not in COMMANDS:
            raise ValueError(cmd)
        ws = self._ws
        if ws is None:
            raise SpicetifyError("Spotify isn't connected")
        mid = str(next(self._ids))
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        try:
            await ws.send(json.dumps({"id": mid, "cmd": cmd, "args": args}))
            return await asyncio.wait_for(fut, timeout)
        except TimeoutError:
            raise SpicetifyError("Spotify didn't answer") from None
        except SpicetifyError:
            raise
        except Exception:  # noqa: BLE001
            raise SpicetifyError("Spotify closed") from None
        finally:
            self._pending.pop(mid, None)

    async def aclose(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()


# ---------- installing the extension ----------
def extension_js(token: str, port: int) -> str:
    template = (Path(__file__).parent / "spicetify_ext.js").read_text(encoding="utf-8")
    return template.replace("__PORT__", str(int(port))).replace("__TOKEN__", json.dumps(token)[1:-1])


def write_extension(token: str, port: int) -> Path:
    d = extensions_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / EXT_NAME
    tmp = p.with_suffix(".tmp")
    tmp.write_text(extension_js(token, port), encoding="utf-8", newline="\n")
    os.replace(tmp, p)
    return p


def enable_in_spotify(run=subprocess.run) -> str:
    """Turn the extension on and re-apply Spicetify. This restarts Spotify.
    Other extensions stay on: `config extensions X` adds to the list."""
    exe = spicetify_exe()
    if exe is None:
        raise SpicetifyError("Spicetify isn't installed")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    steps = [[str(exe), "apply"]]
    if not _listed(config_path()):  # asking again for one already listed could switch it off
        steps.insert(0, [str(exe), "config", "extensions", EXT_NAME])
    for argv in steps:
        r = run(argv, capture_output=True, text=True, timeout=120, creationflags=flags, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            last = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["failed"]
            raise SpicetifyError(f"spicetify {argv[1]}: {last[0][:150]}")
    return "on"
