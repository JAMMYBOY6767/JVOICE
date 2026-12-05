from pathlib import Path

import pytest

from jammyvoice.config.loader import ConfigError, load_config, load_secrets

REPO = Path(__file__).resolve().parents[2]


def write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_default_config_loads():
    cfg = load_config(REPO / "config.yaml")
    assert 0 < cfg.wake.threshold < 1
    assert cfg.brain.address == "sir"


def test_bad_type_names_key(tmp_path):
    p = write(tmp_path, "c.yaml", 'wake:\n  threshold: "loud"\n')
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "wake.threshold" in str(e.value)


def test_unknown_key_rejected(tmp_path):
    p = write(tmp_path, "c.yaml", "wake:\n  treshold: 0.5\n")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "wake.treshold" in str(e.value)


def test_cannot_loosen_hard_block(tmp_path):
    p = write(tmp_path, "c.yaml", "safety:\n  tools:\n    delete_file: SAFE\n")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "safety.tools.delete_file" in str(e.value)


def test_hard_block_listed_as_blocked_is_fine(tmp_path):
    p = write(tmp_path, "c.yaml", "safety:\n  tools:\n    delete_file: BLOCKED\n")
    assert load_config(p).safety.tools["delete_file"] == "BLOCKED"


def test_bad_yaml_is_config_error(tmp_path):
    p = write(tmp_path, "c.yaml", "wake: [unclosed\n")
    with pytest.raises(ConfigError):
        load_config(p)


def test_missing_api_key(tmp_path):
    env = write(tmp_path, ".env", "NVIDIA_MODEL=x\nJAMMYVOICE_API_TOKEN=" + "t" * 40 + "\n")
    with pytest.raises(ConfigError) as e:
        load_secrets(env, environ={})
    assert "NVIDIA_API_KEY" in str(e.value)


def test_secret_not_in_repr(tmp_path):
    env = write(
        tmp_path,
        ".env",
        "NVIDIA_API_KEY=nvapi-secret123\nNVIDIA_MODEL=m\nJAMMYVOICE_API_TOKEN=" + "t" * 40 + "\n",
    )
    s = load_secrets(env, environ={})
    assert "nvapi-secret123" not in repr(s)
    assert "nvapi-secret123" not in str(s)
    assert s.nvidia_api_key.get_secret_value() == "nvapi-secret123"


def test_base_url_default(tmp_path):
    env = write(
        tmp_path, ".env", "NVIDIA_API_KEY=k\nNVIDIA_MODEL=m\nJAMMYVOICE_API_TOKEN=" + "t" * 40 + "\n"
    )
    assert load_secrets(env, environ={}).nvidia_base_url == "https://integrate.api.nvidia.com/v1"


def test_api_token_generated(tmp_path):
    env = write(tmp_path, ".env", "NVIDIA_API_KEY=k\nNVIDIA_MODEL=m\n")
    s = load_secrets(env, environ={})
    tok = s.api_token.get_secret_value()
    assert len(tok) >= 32
    assert f"JAMMYVOICE_API_TOKEN={tok}" in env.read_text(encoding="utf-8")
    # second load reuses it, no new token
    assert load_secrets(env, environ={}).api_token.get_secret_value() == tok


def test_reasoning_switch_from_phase1(tmp_path):
    cfg = load_config(REPO / "config.yaml")
    assert cfg.brain.models.fast.reasoning_switch == "kwargs"
    assert cfg.brain.models.ultra.reasoning_switch == "kwargs"
    p = write(tmp_path, "c.yaml", "brain:\n  models:\n    fast:\n      reasoning_switch: magic\n")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "brain.models.fast.reasoning_switch" in str(e.value)
