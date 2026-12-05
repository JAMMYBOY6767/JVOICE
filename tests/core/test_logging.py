import json
import logging

from jammyvoice.core.logging import redact, setup_logging


def test_redacts_nvapi_token_pattern():
    assert redact("key nvapi-AbC123xyz_-9 end", []) == "key nvapi-*** end"


def test_redacts_bearer_header():
    out = redact("Authorization: Bearer abc.def-123", [])
    assert "Bearer ***" in out
    assert "abc.def" not in out


def test_redacts_exact_secret_anywhere():
    assert redact("tok=s3cr3tvalue!", ["s3cr3tvalue"]) == "tok=***!"


def test_short_secrets_ignored():
    # an empty or 1-char "secret" must not blank the whole log
    assert redact("hello", ["", "l"]) == "hello"


def test_log_file_is_redacted_json(tmp_path):
    secret = "my-super-secret-token-123"
    setup_logging(tmp_path, [secret])
    log = logging.getLogger("jammyvoice.test")
    log.info("k=%s", secret, extra={"turn_id": "t1", "tool_args": {"key": secret}})
    for h in logging.getLogger().handlers:
        h.flush()
    text = (tmp_path / "jammyvoice.log").read_text(encoding="utf-8")
    assert secret not in text
    rec = json.loads(text.strip().splitlines()[-1])
    assert rec["msg"] == "k=***"
    assert rec["turn_id"] == "t1"
    assert rec["tool_args"] == {"key": "***"}
    assert rec["level"] == "INFO"
