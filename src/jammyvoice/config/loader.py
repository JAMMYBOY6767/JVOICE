"""Load config.yaml and .env. Errors name the exact key; secrets never print."""

import os
import secrets as _secrets
from collections.abc import Mapping
from pathlib import Path

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from jammyvoice.config.schema import AppConfig

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"


class ConfigError(Exception):
    def __init__(self, key: str, reason: str):
        self.key, self.reason = key, reason
        super().__init__(f"config error at {key}: {reason}")


class Secrets(BaseModel):
    model_config = ConfigDict(frozen=True)
    nvidia_api_key: SecretStr
    nvidia_base_url: str = DEFAULT_BASE_URL
    nvidia_model: str
    nvidia_fast_model: str | None = None
    api_token: SecretStr
    elevenlabs_api_key: SecretStr | None = None


def _first_error(e: ValidationError) -> ConfigError:
    err = e.errors()[0]
    key = ".".join(str(p) for p in err["loc"])
    msg = err["msg"]
    marker = "__key__:"
    if marker in msg:  # validator-supplied sub-key, e.g. safety.tools.<name>
        sub, _, reason = msg.split(marker, 1)[1].partition(":")
        return ConfigError(f"{key}.{sub}", reason)
    return ConfigError(key or "<root>", msg)


def load_config(path: Path) -> AppConfig:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raise ConfigError(str(path), "file not found") from None
    except yaml.YAMLError as e:
        raise ConfigError(str(path), f"invalid YAML: {e}") from None
    if not isinstance(raw, dict):
        raise ConfigError("<root>", "top level must be a mapping")
    try:
        return AppConfig.model_validate(raw)
    except ValidationError as e:
        raise _first_error(e) from None


def load_secrets(env_path: Path, environ: Mapping[str, str] | None = None) -> Secrets:
    """Read .env (process env wins). Generates and saves an API token if missing."""
    env_path = Path(env_path)
    file_vals = {k: v for k, v in dotenv_values(env_path).items() if v} if env_path.exists() else {}
    proc = os.environ if environ is None else environ
    vals = {**file_vals, **{k: v for k, v in proc.items() if v}}

    if not vals.get("NVIDIA_API_KEY"):
        raise ConfigError("NVIDIA_API_KEY", f"missing; add it to {env_path.name} (see .env.example)")
    if not vals.get("NVIDIA_MODEL"):
        raise ConfigError("NVIDIA_MODEL", f"missing; add it to {env_path.name}")

    token = vals.get("JAMMYVOICE_API_TOKEN")
    if not token:
        token = _secrets.token_urlsafe(32)
        with env_path.open("a", encoding="utf-8") as f:
            f.write(f"\nJAMMYVOICE_API_TOKEN={token}\n")

    return Secrets(
        nvidia_api_key=SecretStr(vals["NVIDIA_API_KEY"]),
        nvidia_base_url=vals.get("NVIDIA_BASE_URL") or DEFAULT_BASE_URL,
        nvidia_model=vals["NVIDIA_MODEL"],
        nvidia_fast_model=vals.get("NVIDIA_FAST_MODEL") or None,
        api_token=SecretStr(token),
        elevenlabs_api_key=SecretStr(vals["ELEVENLABS_API_KEY"]) if vals.get("ELEVENLABS_API_KEY") else None,
    )
