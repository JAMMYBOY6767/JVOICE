import pytest

from jammyvoice.config.edit import set_tool_class

YAML = ("api:\r\n  port: 8767\r\nsafety:\r\n  tools:\r\n    time_now: SAFE\r\n"
        "    close_app: CONFIRM   # may ask to save\r\n    paste: CONFIRM\r\nui:\r\n  reduced_motion: null\r\n")


def test_changes_one_line_and_keeps_its_comment(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_bytes(YAML.encode())
    set_tool_class(p, "close_app", "SAFE")
    out = p.read_bytes().decode()
    assert "    close_app: SAFE   # may ask to save\r\n" in out
    assert out.replace("close_app: SAFE", "close_app: CONFIRM") == YAML


def test_a_tool_without_a_line_gets_one(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_bytes(YAML.encode())
    set_tool_class(p, "hand_control", "BLOCKED")
    assert "  tools:\r\n    hand_control: BLOCKED\r\n" in p.read_bytes().decode()


def test_refuses_odd_names(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_bytes(YAML.encode())
    with pytest.raises(ValueError):
        set_tool_class(p, "x: SAFE\n    y", "SAFE")
    with pytest.raises(ValueError):
        set_tool_class(p, "paste", "sure")
