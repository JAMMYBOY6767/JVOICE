import httpx2
import openai

from jammyvoice.brain.client import BrainError, map_error

REQ = httpx2.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions")


def resp(code: int, headers: dict | None = None) -> httpx2.Response:
    return httpx2.Response(code, headers=headers or {}, request=REQ)


def test_error_mapping_network():
    e = map_error(openai.APIConnectionError(request=REQ))
    assert e.kind == "network"


def test_timeout():
    assert map_error(openai.APITimeoutError(request=REQ)).kind == "timeout"


def test_rate_limit_reads_retry_after():
    e = map_error(openai.RateLimitError("slow down", response=resp(429, {"retry-after": "3"}), body=None))
    assert e.kind == "rate_limit" and e.retry_after == 3.0


def test_rate_limit_without_header():
    e = map_error(openai.RateLimitError("slow down", response=resp(429), body=None))
    assert e.kind == "rate_limit" and e.retry_after is None


def test_auth_401_and_403():
    assert map_error(openai.AuthenticationError("no", response=resp(401), body=None)).kind == "auth"
    assert map_error(openai.PermissionDeniedError("no", response=resp(403), body=None)).kind == "auth"


def test_server_5xx():
    e = map_error(openai.InternalServerError("boom", response=resp(503), body=None))
    assert e.kind == "server"


def test_bad_request():
    assert map_error(openai.BadRequestError("bad", response=resp(400), body=None)).kind == "bad_request"


def test_unknown_is_server_and_keeps_cause():
    e = map_error(RuntimeError("weird"))
    assert isinstance(e, BrainError) and e.kind == "server"
    assert e.__cause__ is not None


def test_brain_error_message_has_no_secrets():
    e = map_error(openai.AuthenticationError("Invalid key nvapi-abcdef123", response=resp(401), body=None))
    assert "nvapi-abcdef123" not in str(e)
