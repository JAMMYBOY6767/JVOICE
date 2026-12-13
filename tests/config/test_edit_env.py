import pytest

from jammyvoice.config.edit import set_env


def test_set_env_adds_a_missing_key_and_keeps_everything_else(tmp_path):
    p = tmp_path / ".env"
    p.write_bytes(b"NVIDIA_API_KEY=abc\r\n# a comment\r\nOTHER=1\r\n")
    set_env(p, "SKETCHFAB_API_TOKEN", "0123456789abcdef0123456789abcdef")
    assert p.read_bytes() == (b"NVIDIA_API_KEY=abc\r\n# a comment\r\nOTHER=1\r\n"
                              b"SKETCHFAB_API_TOKEN=0123456789abcdef0123456789abcdef\r\n")


def test_set_env_replaces_in_place_and_keeps_line_endings(tmp_path):
    p = tmp_path / ".env"
    p.write_bytes(b"A=1\nSKETCHFAB_API_TOKEN=old\nB=2\n")
    set_env(p, "SKETCHFAB_API_TOKEN", "new")
    assert p.read_bytes() == b"A=1\nSKETCHFAB_API_TOKEN=new\nB=2\n"


def test_set_env_creates_the_file_and_can_clear_a_key(tmp_path):
    p = tmp_path / ".env"
    set_env(p, "SKETCHFAB_API_TOKEN", "abc")
    assert p.read_text() == "SKETCHFAB_API_TOKEN=abc\n"
    set_env(p, "SKETCHFAB_API_TOKEN", "")
    assert p.read_text() == ""


@pytest.mark.parametrize("key,value", [("bad key", "x"), ("K", "two\nlines"), ("K", "a\rb"), ("=K", "x"), ("", "x")])
def test_set_env_refuses_anything_that_could_add_a_line(tmp_path, key, value):
    p = tmp_path / ".env"
    p.write_text("A=1\n")
    with pytest.raises(ValueError):
        set_env(p, key, value)
    assert p.read_text() == "A=1\n"
