import pytest
from pydantic import ValidationError

from jammyvoice.tools.args import ARG_MODELS, OpenUrl, Power, RunCommand, VolumeSet
from jammyvoice.tools.registry import Registry, Tool, ToolArgError, ToolResult


async def _ok(args):
    return ToolResult(True, {}, "Done, sir.")


def reg() -> Registry:
    r = Registry()
    r.register(Tool("volume_set", "Set the speaker volume (0-100).", VolumeSet, _ok))
    return r


def test_unknown_tool():
    with pytest.raises(ToolArgError) as e:
        reg().validate("format_disk", {})
    assert e.value.name == "format_disk" and "unknown tool" in e.value.message


def test_out_of_range_rejected():
    with pytest.raises(ToolArgError) as e:
        reg().validate("volume_set", {"level": 150})
    assert "level" in e.value.message


def test_raw_json_string_parsed():
    assert reg().validate("volume_set", '{"level": 40}') == VolumeSet(level=40)


def test_bad_json_string_rejected():
    with pytest.raises(ToolArgError, match="not valid JSON"):
        reg().validate("volume_set", '{"level": 40')


def test_extra_field_rejected():
    with pytest.raises(ToolArgError):
        reg().validate("volume_set", {"level": 40, "force": True})


def test_openai_schema_shape():
    [s] = reg().openai_schemas(["volume_set"])
    assert s["type"] == "function"
    f = s["function"]
    assert f["name"] == "volume_set" and f["description"].startswith("Set the speaker")
    assert f["parameters"]["properties"]["level"]["maximum"] == 100
    assert f["parameters"]["additionalProperties"] is False


def test_openai_schemas_skip_unregistered_names():
    assert reg().openai_schemas(["volume_set", "delete_file"]) == reg().openai_schemas(["volume_set"])


def test_duplicate_registration_refused():
    r = reg()
    with pytest.raises(ValueError):
        r.register(Tool("volume_set", "again", VolumeSet, _ok))


def test_blocked_names_have_no_arg_models():
    from jammyvoice.safety.policy import HARD_BLOCKED

    assert not (HARD_BLOCKED & set(ARG_MODELS))


def test_every_policy_tool_has_an_arg_model():
    from pathlib import Path

    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.policy import SafetyClass

    from jammyvoice.safety.policy import ALWAYS_CONFIRM

    cfg = load_config(Path(__file__).parents[2] / "config.yaml")
    allowed = {n for n, c in cfg.safety.tools.items() if c != SafetyClass.BLOCKED}
    # installs have their own model (tools/install.py) and are kept out of ARG_MODELS on purpose:
    # a routine or shortcut must never be able to name one
    assert allowed - ALWAYS_CONFIRM <= set(ARG_MODELS), allowed - set(ARG_MODELS)


def test_a_routine_can_never_install():
    from jammyvoice.config.schema import RoutineStep

    with pytest.raises(ValueError):
        RoutineStep(tool="install_software", args={"app": "x", "winget_id": "A.B"})


def test_url_must_be_web():
    OpenUrl(url="https://example.com")
    for bad in ("file:///C:/Windows/system32", "javascript:alert(1)", "ms-settings:"):
        with pytest.raises(ValidationError):
            OpenUrl(url=bad)


def test_power_and_command_limits():
    with pytest.raises(ValidationError):
        Power(action="format")
    with pytest.raises(ValidationError):
        RunCommand(argv=[])
    with pytest.raises(ValidationError):
        RunCommand(argv=["x"] * 21)
