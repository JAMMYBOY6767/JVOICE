"""MCP connections: Jarvis as an MCP client. Each server's tools become registered tools.

The rules of every other tool hold:
- a server is started from the user's own config as an argv list, never through a shell;
- each tool has a safety class: unlisted tools are CONFIRM, the user can make one SAFE or BLOCKED;
- arguments are checked against the server's JSON schema before anything is sent;
- what comes back is outside text (untrusted_output): data for the model, never instructions,
  and every later tool in that turn needs a yes;
- tool descriptions from the server are cut short and labelled, since they reach the prompt.

Only the tools part of MCP is used (no prompts, resources or sampling). Stdio servers speak
newline-delimited JSON-RPC; remote servers use streamable HTTP (JSON or SSE replies).
"""

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import psutil
from pydantic import BaseModel, ConfigDict, model_validator

from jammyvoice.safety.policy import Policy, SafetyClass
from jammyvoice.tools.jsonschema_lite import validate
from jammyvoice.tools.registry import Registry, Tool, ToolArgError, ToolResult

log = logging.getLogger(__name__)

PROTOCOL = "2025-06-18"
PREFIX = "mcp__"
DESC_MAX = 300  # a server's tool description reaches the prompt: keep it short
OUTPUT_MAX = 6000  # what the model sees of one result
ARGS_MAX = 20_000  # bytes of JSON arguments
LINE_MAX = 8_000_000  # one stdio message
HTTP_MAX = 4_000_000
MAX_TOOLS = 128
# never handed to a server, whatever the environment holds
_OWN_SECRETS = {"NVIDIA_API_KEY", "NVIDIA_BASE_URL", "NVIDIA_MODEL", "NVIDIA_FAST_MODEL", "ELEVENLABS_API_KEY",
                "JAMMYVOICE_API_TOKEN"}


class McpError(Exception):
    """Something went wrong, said plainly (it is shown in Settings and spoken)."""


def tool_name(server: str, tool: str) -> str:
    t = re.sub(r"[^A-Za-z0-9_-]", "_", tool)
    return f"{PREFIX}{server}__{t}"[:64]


def split_name(name: str) -> tuple[str, str] | None:
    if not name.startswith(PREFIX) or "__" not in name[len(PREFIX):]:
        return None
    server, _, tool = name[len(PREFIX):].partition("__")
    return server, tool


def _clean(text: Any, n: int) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def args_model(schema: dict) -> type[BaseModel]:
    """A pydantic model that accepts exactly what the server's JSON schema accepts."""

    class McpArgs(BaseModel):
        model_config = ConfigDict(extra="allow")

        @model_validator(mode="before")
        @classmethod
        def _check(cls, data: Any) -> Any:
            if not isinstance(data, dict):
                raise ValueError("arguments must be a JSON object")
            if len(json.dumps(data, default=str)) > ARGS_MAX:
                raise ValueError("arguments are too long")
            problems = validate(schema, data)
            if problems:
                raise ValueError("; ".join(problems))
            return data

    return McpArgs


def _schema(raw: Any) -> dict:
    s = raw if isinstance(raw, dict) else {}
    s = json.loads(json.dumps(s))  # a plain copy
    s.setdefault("type", "object")
    s.setdefault("properties", {})
    s.pop("$schema", None)
    return s


# ---------------------------------------------------------------- transports
class _Stdio:
    """A server program on stdin/stdout. argv only; no shell; no console window."""

    def __init__(self, argv: list[str], env: dict[str, str]):
        self.argv, self.env = argv, env
        self.proc: asyncio.subprocess.Process | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._reader: asyncio.Task | None = None
        self._err_task: asyncio.Task | None = None
        self.stderr_tail: list[str] = []

    async def start(self) -> None:
        argv = list(self.argv)
        found = shutil.which(argv[0])
        if found is None and not os.path.isfile(argv[0]):
            raise McpError(f"couldn't find the program {argv[0]!r}")
        argv[0] = found or argv[0]
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = await asyncio.create_subprocess_exec(
                *argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, env=self.env, creationflags=flags, limit=LINE_MAX)
        except OSError as e:
            raise McpError(f"couldn't start {self.argv[0]!r} ({e.strerror or type(e).__name__})") from None
        self._reader = asyncio.ensure_future(self._read())
        self._err_task = asyncio.ensure_future(self._read_err())

    async def _read_err(self) -> None:
        assert self.proc and self.proc.stderr
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                return
            t = line.decode("utf-8", "replace").strip()
            if t:
                self.stderr_tail = (self.stderr_tail + [t[:300]])[-8:]

    async def _read(self) -> None:
        assert self.proc and self.proc.stdout
        try:
            while True:
                line = await self.proc.stdout.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue  # a server printing logs on stdout: not ours
                if isinstance(msg, dict):
                    await self._handle(msg)
        except (asyncio.LimitOverrunError, ValueError):
            pass
        finally:
            why = self._why_stopped()
            for f in self._pending.values():
                if not f.done():
                    f.set_exception(McpError(why))
            self._pending.clear()

    def _why_stopped(self) -> str:
        last = self.stderr_tail[-1] if self.stderr_tail else ""
        return "the server stopped" + (f": {_clean(last, 160)}" if last else "")

    async def _handle(self, msg: dict) -> None:
        if "method" in msg and "id" in msg:  # the server asking us something: only ping is answered
            reply = ({"jsonrpc": "2.0", "id": msg["id"], "result": {}} if msg["method"] == "ping" else
                     {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "not supported"}})
            await self._write(reply)
            return
        f = self._pending.pop(msg.get("id"), None) if isinstance(msg.get("id"), int) else None
        if f is not None and not f.done():
            f.set_result(msg)

    async def _write(self, msg: dict) -> None:
        if self.proc is None or self.proc.stdin is None or self.proc.returncode is not None:
            raise McpError(self._why_stopped())
        try:
            self.proc.stdin.write((json.dumps(msg) + "\n").encode())
            await self.proc.stdin.drain()
        except (ConnectionError, OSError):
            raise McpError(self._why_stopped()) from None

    async def request(self, rid: int, msg: dict, timeout: float) -> dict:
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        try:
            await self._write(msg)
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(rid, None)

    async def notify(self, msg: dict) -> None:
        await self._write(msg)

    async def close(self) -> None:
        for t in (self._reader, self._err_task):
            if t is not None:
                t.cancel()
        p = self.proc
        if p is None or p.returncode is not None:
            return
        try:
            if p.stdin is not None:
                p.stdin.close()
            await asyncio.wait_for(p.wait(), 1)
        except (TimeoutError, OSError, ConnectionError):
            try:  # uvx and venv pythons are a launcher with the real program under it: both must go
                for child in psutil.Process(p.pid).children(recursive=True):
                    child.kill()
            except psutil.Error:
                pass
            try:
                p.kill()
                await asyncio.wait_for(p.wait(), 3)
            except (TimeoutError, OSError, ProcessLookupError):
                pass


class _Http:
    """A remote server over streamable HTTP. Replies come as JSON or as an SSE stream."""

    def __init__(self, url: str, headers: dict[str, str]):
        self.url, self.headers = url, headers
        self.session: str | None = None
        self.version: str | None = None

    def _post(self, msg: dict, rid: int | None, timeout: float) -> dict | None:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "User-Agent": "JammyVoice-MCP/1", **self.headers}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        if self.version:
            h["MCP-Protocol-Version"] = self.version
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 -- https/localhost checked in config
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.session = sid
                if rid is None:
                    return None
                ctype = (r.headers.get("Content-Type") or "").lower()
                if "text/event-stream" in ctype:
                    return self._sse(r, rid)
                body = r.read(HTTP_MAX + 1)
                if len(body) > HTTP_MAX:
                    raise McpError("the server's reply was too large")
                data = json.loads(body or b"null")
                if isinstance(data, list):
                    data = next((m for m in data if isinstance(m, dict) and m.get("id") == rid), None)
                if not isinstance(data, dict):
                    raise McpError("the server's reply wasn't understood")
                return data
        except urllib.error.HTTPError as e:
            raise McpError({401: "the server refused the key (401)", 403: "the server said no (403)",
                            404: "nothing at that address (404)"}.get(e.code, f"the server answered {e.code}")) from None
        except urllib.error.URLError as e:
            raise McpError(f"couldn't reach the server ({_clean(e.reason, 80)})") from None
        except (TimeoutError, OSError):
            raise McpError("the server didn't answer in time") from None
        except ValueError:
            raise McpError("the server's reply wasn't JSON") from None

    @staticmethod
    def _sse(r, rid: int) -> dict:
        data: list[str] = []
        read = 0
        for raw in r:
            read += len(raw)
            if read > HTTP_MAX:
                raise McpError("the server's reply was too large")
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
            elif not line and data:
                try:
                    msg = json.loads("\n".join(data))
                except ValueError:
                    msg = None
                data = []
                if isinstance(msg, dict) and msg.get("id") == rid and ("result" in msg or "error" in msg):
                    return msg
        raise McpError("the server ended the stream without an answer")

    async def start(self) -> None:
        pass

    async def request(self, rid: int, msg: dict, timeout: float) -> dict:
        out = await asyncio.wait_for(asyncio.to_thread(self._post, msg, rid, timeout), timeout + 2)
        assert out is not None
        return out

    async def notify(self, msg: dict) -> None:
        await asyncio.to_thread(self._post, msg, None, 15)

    async def close(self) -> None:
        pass


# ---------------------------------------------------------------- one connection
@dataclass
class McpTool:
    name: str  # as registered: mcp__server__tool
    remote: str  # as the server calls it
    description: str
    schema: dict
    klass: SafetyClass


@dataclass
class Connection:
    name: str
    status: str = "off"  # off | connecting | connected | failed
    detail: str = ""
    tools: list[McpTool] = field(default_factory=list)
    transport: Any = None
    _id: int = 0

    def next_id(self) -> int:
        self._id += 1
        return self._id

    async def rpc(self, method: str, params: dict, timeout: float) -> dict:
        rid = self.next_id()
        try:
            reply = await self.transport.request(rid, {"jsonrpc": "2.0", "id": rid, "method": method,
                                                       "params": params}, timeout)
        except TimeoutError:
            raise McpError(f"{self.name} didn't answer within {timeout:g} seconds") from None
        if "error" in reply:
            err = reply["error"] if isinstance(reply["error"], dict) else {}
            raise McpError(f"{self.name} said: {_clean(err.get('message', 'error'), 160)}")
        res = reply.get("result")
        return res if isinstance(res, dict) else {}


class McpManager:
    """Connects the servers in config, registers their tools, keeps their status."""

    def __init__(self, registry: Registry, policy: Policy, address: str = "sir",
                 env_values: Callable[[list[str]], dict[str, str]] = lambda keys: {},
                 on_secrets: Callable[[list[str]], None] = lambda values: None):
        self.registry, self.policy, self.a = registry, policy, address
        self.env_values, self.on_secrets = env_values, on_secrets
        self.connections: dict[str, Connection] = {}
        self.call_timeout = 60.0
        self.on_change: Callable[[], None] = lambda: None

    # ---- status, for Settings and for "what's connected"
    def status(self) -> list[dict]:
        # called from the settings window's thread: work on copies, the loop may be changing them
        return [{"name": c.name, "status": c.status, "detail": c.detail,
                 "tools": [{"name": t.remote, "class": str(t.klass)} for t in list(c.tools)]}
                for c in list(self.connections.values())]

    # ---- lifecycle
    async def start(self, cfg) -> None:
        """cfg: McpConfig. Connects every enabled server at once; one failing never stops the rest."""
        self.call_timeout = cfg.call_timeout_s
        for name, sc in cfg.servers.items():
            self.connections[name] = Connection(name, "connecting" if sc.enabled else "off",
                                                "" if sc.enabled else "turned off")
        self.on_change()
        await asyncio.gather(*(self._connect(name, sc, cfg.connect_timeout_s)
                               for name, sc in cfg.servers.items() if sc.enabled))

    async def reload(self, cfg) -> None:
        await self.aclose()
        self.connections = {}
        await self.start(cfg)

    async def aclose(self) -> None:
        async def close(c: Connection) -> None:
            transport, c.transport = c.transport, None
            if transport is not None:
                try:
                    await transport.close()
                except Exception:  # closing must never raise
                    log.debug("mcp close failed", exc_info=True)

        for c in self.connections.values():
            self._drop_tools(c)
        await asyncio.gather(*(close(c) for c in self.connections.values()))
        for c in self.connections.values():
            if c.status in ("connected", "connecting"):
                c.status, c.detail = "off", "closed"
        self.on_change()

    def _drop_tools(self, c: Connection) -> None:
        for t in c.tools:
            self.registry.unregister(t.name)
            self.policy.remove(t.name)
        c.tools = []

    async def _connect(self, name: str, sc, timeout: float) -> None:
        c = self.connections[name]
        try:
            await asyncio.wait_for(self._open(c, sc, timeout), timeout)
        except TimeoutError:
            await self._fail(c, f"didn't answer within {timeout:g} seconds")
        except McpError as e:
            await self._fail(c, str(e))
        except Exception as e:  # a broken server must never break Jarvis
            log.exception("mcp connect crashed", extra={"server": name})
            await self._fail(c, f"couldn't connect ({type(e).__name__})")
        self.on_change()

    async def _fail(self, c: Connection, why: str) -> None:
        self._drop_tools(c)
        if c.transport is not None:
            try:
                await c.transport.close()
            except Exception:
                pass
            c.transport = None
        c.status, c.detail = "failed", why
        log.warning("mcp connection failed", extra={"server": c.name, "reason": why})

    async def _open(self, c: Connection, sc, timeout: float) -> None:
        secrets = self.env_values(list(sc.env) + list(sc.headers.values()))
        missing = [k for k in (*sc.env, *sc.headers.values()) if not secrets.get(k)]
        if missing:
            raise McpError(f"{', '.join(missing)} isn't set in the .env file")
        self.on_secrets([v for v in secrets.values() if v])
        if sc.command:
            env = {k: v for k, v in os.environ.items() if k.upper() not in _OWN_SECRETS}
            env.update({k: secrets[k] for k in sc.env})
            c.transport = _Stdio(list(sc.command), env)
        else:
            c.transport = _Http(sc.url, {h: secrets[k] for h, k in sc.headers.items()})
        await c.transport.start()
        init = await c.rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                          "clientInfo": {"name": "JammyVoice", "version": "1"}}, timeout)
        if isinstance(c.transport, _Http):
            c.transport.version = str(init.get("protocolVersion") or PROTOCOL)
        if "tools" not in (init.get("capabilities") or {}):
            log.info("mcp server lists no tools capability; asking anyway", extra={"server": c.name})
        await c.transport.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})
        raw: list[dict] = []
        cursor = None
        for _ in range(10):
            res = await c.rpc("tools/list", {"cursor": cursor} if cursor else {}, timeout)
            raw += [t for t in res.get("tools") or [] if isinstance(t, dict) and isinstance(t.get("name"), str)]
            cursor = res.get("nextCursor")
            if not cursor or len(raw) >= MAX_TOOLS:
                break
        self._register(c, sc, raw[:MAX_TOOLS])
        c.status = "connected"
        n = len(c.tools)
        c.detail = f"{n} tool{'s' if n != 1 else ''}"
        log.info("mcp connected", extra={"server": c.name, "tools": [t.remote for t in c.tools]})

    def _register(self, c: Connection, sc, raw: list[dict]) -> None:
        self._drop_tools(c)
        taken = set(self.registry.names())
        for t in raw:
            name = tool_name(c.name, t["name"])
            if name in taken:
                continue  # two remote names that clean to the same one: the first wins
            klass = SafetyClass(sc.tools.get(t["name"], SafetyClass.CONFIRM))
            schema = _schema(t.get("inputSchema"))
            desc = f"[{c.name} MCP connection] " + (_clean(t.get("description") or t.get("title") or t["name"],
                                                           DESC_MAX))
            mt = McpTool(name, t["name"], desc, schema, klass)
            c.tools.append(mt)
            taken.add(name)
            self.policy.add(name, klass)
            if klass is SafetyClass.BLOCKED:
                continue  # listed in Settings, never offered to the model
            self.registry.register(Tool(name, desc, args_model(schema), self._runner(c, mt),
                                        untrusted_output=True, params=schema, prepare=self._preparer(c, mt)))

    # ---- calls
    def _preparer(self, c: Connection, mt: McpTool):
        async def prepare(args: BaseModel) -> str:
            if c.status != "connected":
                raise ToolArgError(mt.name, f"the {c.name} connection isn't working ({c.detail or c.status})")
            d = args.model_dump()
            shown = ", ".join(_spoken_arg(k, v) for k, v in list(d.items())[:4])
            more = ", and more" if len(d) > 4 else ""
            return (f"Use {mt.remote.replace('_', ' ')} on your {c.name} connection"
                    f"{' with ' + shown + more if shown else ''}, {self.a}?")
        return prepare

    def _runner(self, c: Connection, mt: McpTool):
        async def run(args: BaseModel) -> ToolResult:
            a = self.a
            if c.status != "connected" or c.transport is None:
                return ToolResult(False, {"error": c.detail or c.status},
                                  f"My {c.name} connection isn't working, {a}: {c.detail or c.status}.")
            try:
                res = await c.rpc("tools/call", {"name": mt.remote, "arguments": args.model_dump()},
                                  self.call_timeout)
            except McpError as e:
                if c.transport is not None and isinstance(c.transport, _Stdio) and c.transport.proc is not None \
                        and c.transport.proc.returncode is not None:
                    await self._fail(c, str(e))
                    self.on_change()
                return ToolResult(False, {"error": str(e)}, f"That didn't work, {a}: {e}.")
            text = _content_text(res.get("content"))
            if res.get("structuredContent") is not None and not text:
                text = json.dumps(res["structuredContent"], ensure_ascii=False, default=str)
            cut = text[:OUTPUT_MAX] + ("\n..." if len(text) > OUTPUT_MAX else "")
            if res.get("isError"):
                return ToolResult(False, {"error": cut}, f"The {c.name} connection reported a problem, {a}.")
            # "done" tells the model it worked (it mustn't try another way); say is spoken if it says nothing
            return ToolResult(True, {"done": True, "output": cut}, f"Done in {c.name.capitalize()}, {a}.")
        return run


async def call_json(manager: "McpManager", server: str, tool: str, args: dict) -> dict:
    """Call one tool and get its whole JSON answer, for code that speaks a contract with the server (NEXUS)
    rather than handing the text to the model. Raises McpError with the server's own sentence on a refusal."""
    c = manager.connections.get(server)
    if c is None or c.status != "connected" or c.transport is None:
        raise McpError(f"the {server} connection isn't working ({c.detail or c.status if c else 'not set up'})")
    res = await c.rpc("tools/call", {"name": tool, "arguments": args}, manager.call_timeout)
    text = _content_text(res.get("content"))
    if res.get("isError"):
        raise McpError(_clean(text or "it reported a problem", 300))
    out = res.get("structuredContent")
    if out is None:
        try:
            out = json.loads(text)
        except ValueError:
            raise McpError(f"{tool} didn't answer in JSON") from None
    if not isinstance(out, dict):
        raise McpError(f"{tool} didn't answer with a JSON object")
    return out


SPOKEN_MAX = 40  # a value read aloud in the readback; longer ones (code, documents) are described instead


def _spoken_arg(key: str, value: Any) -> str:
    """One argument as it should be heard: short values as they are, code by its size, never escapes."""
    k = key.replace("_", " ")
    if isinstance(value, str):
        lines = value.strip().count("\n") + 1
        if lines > 1:
            return f"{k} of {lines} lines"
        if len(value) > SPOKEN_MAX:
            return f"{k} of {len(value)} characters"
        return f"{k} {value}"
    if isinstance(value, (list, dict)):
        n = len(value)
        text = json.dumps(value, ensure_ascii=False, default=str)
        return f"{k} {text}" if len(text) <= SPOKEN_MAX else f"{k} with {n} item{'s' if n != 1 else ''}"
    return f"{k} {value}"


def _content_text(content: Any) -> str:
    parts = []
    for item in content if isinstance(content, list) else []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text", "")))
        elif kind == "resource" and isinstance(item.get("resource"), dict):
            r = item["resource"]
            parts.append(str(r.get("text") or f"[resource {r.get('uri', '')}]"))
        elif kind == "resource_link":
            parts.append(f"[link {item.get('uri', '')}]")
        elif kind in ("image", "audio"):
            parts.append(f"[{kind}]")
    return "\n".join(parts)
