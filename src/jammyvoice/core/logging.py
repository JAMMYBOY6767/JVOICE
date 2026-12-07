"""JSON-lines rotating log with secret redaction on every record."""

import json
import logging
import re
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_PATTERNS = [
    (re.compile(r"nvapi-[A-Za-z0-9_\-]+"), "nvapi-***"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-~+/=]+"), r"\1***"),
]
_STD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


def redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s and len(s) >= 4:
            text = text.replace(s, "***")
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    return text


def add_secrets(values: list[str]) -> None:
    """More values to hide from the log from now on (an MCP server's keys, read from .env)."""
    for h in logging.getLogger().handlers:
        fmt = h.formatter
        if getattr(h, "_jammyvoice", False) and isinstance(fmt, _JsonFormatter):
            fmt._secrets.extend(v for v in values if v and len(v) >= 4 and v not in fmt._secrets)


def _redact_any(v: Any, secrets: list[str]) -> Any:
    if isinstance(v, str):
        return redact(v, secrets)
    if isinstance(v, dict):
        return {k: _redact_any(x, secrets) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_redact_any(x, secrets) for x in v]
    return v


class _JsonFormatter(logging.Formatter):
    def __init__(self, secrets: list[str]):
        super().__init__()
        self._secrets = secrets

    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created))
            + f".{int(record.msecs):03d}",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k, v in vars(record).items():
            if k not in _STD_ATTRS and not k.startswith("_"):
                out[k] = v
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(_redact_any(out, self._secrets), default=str, ensure_ascii=False)


def setup_logging(log_dir: Path, secrets: list[str], level: str = "INFO") -> None:
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_jammyvoice", False):
            root.removeHandler(h)
            h.close()
    fh = RotatingFileHandler(
        log_dir / "jammyvoice.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8"
    )
    fh.setFormatter(_JsonFormatter(list(secrets)))
    fh._jammyvoice = True  # type: ignore[attr-defined]
    root.addHandler(fh)
    root.setLevel(level)
    # third-party clients can echo headers at DEBUG; keep them quiet
    for noisy in ("httpx", "httpcore", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
