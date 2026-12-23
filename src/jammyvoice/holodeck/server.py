"""The Holodeck's own server: 127.0.0.1 only, on its own port (never forwarded to phones).

It serves the page, its files and the downloaded models, and one WebSocket (/link) that carries
structured messages between Jarvis and the page. Getting in: Jarvis opens the page with a one-time
launch code in the URL fragment (which never reaches a server or a log); the page trades it for a
session cookie at /auth, and every other request needs that cookie. The page can only report what
happened in the scene: it can't send Jarvis commands.
"""

import asyncio
import json
import logging
import secrets
import time
from collections.abc import Callable
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

log = logging.getLogger(__name__)

CODE_TTL_S = 60.0
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript",
         ".css": "text/css; charset=utf-8", ".wasm": "application/wasm", ".json": "application/json",
         ".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".bin": "application/octet-stream",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".ktx2": "image/ktx2", ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8"}
PAGE_EVENTS = {"ready", "loaded", "selected", "failed", "closing", "step", "exit"}


def csp(port: int) -> str:
    return ("default-src 'self'; img-src 'self' blob: data: https://media.sketchfab.com; "
            f"connect-src 'self' blob: data: ws://127.0.0.1:{port}; script-src 'self' 'wasm-unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; worker-src 'self' blob:")


def clean_event(msg) -> dict | None:
    """Only what the page may say, in the shapes it may say it."""
    if not isinstance(msg, dict) or msg.get("type") not in PAGE_EVENTS:
        return None
    kind = msg["type"]
    if kind == "loaded":
        parts = msg.get("parts")
        if not isinstance(msg.get("id"), str) or not isinstance(parts, list):
            return None
        return {"type": kind, "id": msg["id"][:80], "parts": [str(p)[:80] for p in parts[:2000]]}
    if kind == "selected":
        part = msg.get("part")
        return {"type": kind, "part": part[:80] if isinstance(part, str) else None}
    if kind == "failed":
        return {"type": kind, "why": str(msg.get("why") or "")[:200]}
    if kind == "step":
        return {"type": kind, "delta": 1 if msg.get("delta") == 1 else -1}
    return {"type": kind}


def inside(base: Path, rel: str) -> Path | None:
    """rel resolved under base, or None when it would leave it (.., drive letters, backslashes)."""
    rel = unquote(rel)
    if not rel or "\\" in rel or ":" in rel or rel.startswith("/"):
        return None
    base = base.resolve()
    p = (base / rel).resolve()
    if base not in p.parents or not p.is_file():
        return None
    return p


class HoloServer:
    def __init__(self, web_dir: Path, models_dir: Path, port: int, on_event: Callable[[dict], None],
                 now: Callable[[], float] = time.monotonic,
                 clean: Callable[[object], dict | None] | None = None):
        self.web, self.models, self.port = Path(web_dir), Path(models_dir), port
        self.on_event, self._now = on_event, now
        self._clean = clean or clean_event  # what this page may say (the hand camera page says other things)
        self._codes: dict[str, float] = {}
        self._session: str | None = None
        self._server = None
        self._link = None
        self.host = f"127.0.0.1:{port}"

    # ---------- getting in ----------
    def new_launch_code(self) -> str:
        code = secrets.token_urlsafe(24)
        now = self._now()
        self._codes = {c: t for c, t in self._codes.items() if now - t < CODE_TTL_S}
        self._codes[code] = now
        return code

    def end_session(self) -> None:
        self._session = None
        self._codes.clear()

    def _cookie_ok(self, headers) -> bool:
        if self._session is None:
            return False
        jar = SimpleCookie()
        try:
            jar.load(headers.get("Cookie", ""))
        except Exception:  # noqa: BLE001
            return False
        got = jar.get("holo")
        return got is not None and secrets.compare_digest(got.value, self._session)

    # ---------- running ----------
    @property
    def connected(self) -> bool:
        return self._link is not None

    async def start(self) -> None:
        from websockets.asyncio.server import serve

        self._server = await serve(self._ws, "127.0.0.1", self.port, process_request=self._http,
                                   origins=[f"http://{self.host}"], max_size=256 * 1024)
        log.info("holodeck server listening", extra={"port": self.port})

    async def aclose(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def send(self, msg: dict) -> bool:
        link = self._link
        if link is None:
            return False
        try:
            await link.send(json.dumps(msg))
            return True
        except Exception:  # noqa: BLE001 -- the page went away
            return False

    async def send_bytes(self, data: bytes) -> bool:
        link = self._link
        if link is None:
            return False
        try:
            await link.send(data)
            return True
        except Exception:  # noqa: BLE001 -- the page went away
            return False

    # ---------- HTTP ----------
    def _respond(self, status: int, reason: str, body: bytes = b"", ctype: str = "text/plain; charset=utf-8",
                 extra: list[tuple[str, str]] | None = None):
        from websockets.datastructures import Headers
        from websockets.http11 import Response

        h = [("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
             ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")]
        return Response(status, reason, Headers(h + (extra or [])), body)

    async def _file(self, path: Path, extra=None):
        body = await asyncio.get_running_loop().run_in_executor(None, path.read_bytes)
        return self._respond(200, "OK", body, TYPES.get(path.suffix.lower(), "application/octet-stream"), extra)

    async def _http(self, conn, request):
        hosts = request.headers.get_all("Host")
        if len(hosts) != 1 or hosts[0] != self.host:
            return self._respond(421, "Misdirected Request", b"wrong host\n")
        url = urlsplit(request.path)
        path = url.path
        if path == "/link":
            return None if self._cookie_ok(request.headers) else self._respond(401, "Unauthorized", b"sign in\n")
        if path in ("/", "/index.html"):
            page = inside(self.web, "index.html")
            if page is None:
                return self._respond(404, "Not Found", b"not found\n")
            return await self._file(page, [("Content-Security-Policy", csp(self.port))])
        if path == "/auth":
            code = (parse_qs(url.query).get("code") or [""])[0]
            born = self._codes.pop(code, None)
            if born is None or self._now() - born >= CODE_TTL_S:
                return self._respond(403, "Forbidden", b"that code is used or out of date\n")
            self._session = secrets.token_urlsafe(32)
            return self._respond(204, "No Content", extra=[
                ("Set-Cookie", f"holo={self._session}; HttpOnly; SameSite=Strict; Path=/")])
        for prefix, base in (("/static/", self.web), ("/models/", self.models)):
            if path.startswith(prefix):
                # the page's own code loads before it signs in (it holds nothing private); models need the cookie
                if prefix == "/models/" and not self._cookie_ok(request.headers):
                    return self._respond(401, "Unauthorized", b"sign in\n")
                f = inside(base, path[len(prefix):])
                if f is None or f.suffix.lower() not in TYPES:
                    return self._respond(404, "Not Found", b"not found\n")
                return await self._file(f)
        return self._respond(404, "Not Found", b"not found\n")

    # ---------- the page's link ----------
    async def _ws(self, conn) -> None:
        old, self._link = self._link, conn
        if old is not None:
            await old.close(4000, "replaced")
        log.info("holodeck page connected")
        try:
            async for raw in conn:
                try:
                    ev = self._clean(json.loads(raw))
                except ValueError:
                    continue
                if ev is not None:
                    try:
                        self.on_event(ev)
                    except Exception:  # noqa: BLE001
                        log.exception("holodeck event failed")
        except Exception:  # noqa: BLE001 -- the page went away
            pass
        finally:
            if self._link is conn:
                self._link = None
                log.info("holodeck page disconnected")
