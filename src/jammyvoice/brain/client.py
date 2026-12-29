"""Streaming chat client for the NVIDIA (OpenAI-compatible) API.

Errors become one BrainError with a `kind` the agent can act on. No retries here:
the agent decides (it may switch tier or tell the user out loud).
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

import openai

from jammyvoice.config.loader import Secrets

log = logging.getLogger(__name__)

Kind = Literal["auth", "rate_limit", "timeout", "network", "server", "bad_request"]


class BrainError(Exception):
    def __init__(self, kind: Kind, retry_after: float | None = None, detail: str = ""):
        self.kind, self.retry_after = kind, retry_after
        super().__init__(f"brain error: {kind}" + (f" ({detail})" if detail else ""))


def _retry_after(e: openai.APIStatusError) -> float | None:
    try:
        v = e.response.headers.get("retry-after")
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def map_error(exc: Exception) -> BrainError:
    if isinstance(exc, openai.APITimeoutError):
        err = BrainError("timeout")
    elif isinstance(exc, openai.APIConnectionError):
        err = BrainError("network")
    elif isinstance(exc, openai.RateLimitError):
        err = BrainError("rate_limit", _retry_after(exc))
    elif isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
        err = BrainError("auth", detail=f"HTTP {exc.status_code}")
    elif isinstance(exc, openai.BadRequestError):
        err = BrainError("bad_request", detail="HTTP 400")
    elif isinstance(exc, openai.APIStatusError):
        err = BrainError("server", detail=f"HTTP {exc.status_code}")
    else:
        err = BrainError("server", detail=type(exc).__name__)
    err.__cause__ = exc
    return err


@dataclass(frozen=True, slots=True)
class TextDelta:
    text: str


@dataclass(frozen=True, slots=True)
class ToolCallDelta:
    index: int
    id: str | None
    name: str | None
    args_fragment: str


@dataclass(frozen=True, slots=True)
class Done:
    finish_reason: str | None


Delta = TextDelta | ToolCallDelta | Done


class LLMClient:
    def __init__(self, secrets: Secrets, connect_timeout: float = 3.0, read_timeout: float = 8.0):
        self._connect_timeout = connect_timeout  # offline still fails fast, whatever a stream may wait
        self._client = openai.AsyncOpenAI(
            base_url=secrets.nvidia_base_url,
            api_key=secrets.nvidia_api_key.get_secret_value(),
            timeout=openai.Timeout(read_timeout, connect=connect_timeout),
            max_retries=0,
        )

    async def stream_chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        extra_body: dict[str, Any] | None = None,
        max_tokens: int = 512,
        read_timeout: float | None = None,
        must_call: str | None = None,
    ) -> AsyncIterator[Delta]:
        """read_timeout: the longest silence allowed in this stream (default: the client's). Tool calls arrive
        in one piece when the model has finished them, so a long call is a long silence."""
        kw: dict[str, Any] = dict(model=model, messages=messages, stream=True, max_tokens=max_tokens, temperature=0.4)
        if read_timeout is not None:
            kw["timeout"] = openai.Timeout(read_timeout, connect=self._connect_timeout)
        if tools:
            kw["tools"] = tools
            if must_call:  # this answer has to be a call of this tool
                kw["tool_choice"] = {"type": "function", "function": {"name": must_call}}
        if extra_body:
            kw["extra_body"] = extra_body
        try:
            stream = await self._client.chat.completions.create(**kw)
            async for chunk in stream:
                if not chunk.choices:
                    continue
                ch = chunk.choices[0]
                d = ch.delta
                if d.content:
                    yield TextDelta(d.content)
                for tc in d.tool_calls or []:
                    fn = tc.function
                    yield ToolCallDelta(tc.index, tc.id, fn.name if fn else None, (fn.arguments or "") if fn else "")
                if ch.finish_reason:
                    yield Done(ch.finish_reason)
        except openai.OpenAIError as e:
            raise map_error(e) from e

    async def aclose(self) -> None:
        await self._client.close()
