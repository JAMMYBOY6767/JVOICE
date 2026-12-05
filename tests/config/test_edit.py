import yaml

from jammyvoice.config.edit import set_audio

SRC = (
    "# top\r\n"
    "audio:\r\n"
    '  input_device: "Microphone Array"  # your mic\r\n'
    "                                    # more words\r\n"
    "  output_device: null\r\n"
    "  sample_rate: 16000\r\n"
    "\r\n"
    "wake:\r\n"
    "  input_device: keep\r\n"
)


def test_set_audio_keeps_comments_and_crlf(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_bytes(SRC.encode())
    set_audio(p, "Speaker/HP (Realtek \"HD\")", None)
    out = p.read_bytes().decode()
    assert "# your mic" in out and "# more words" in out
    assert "\r\n" in out and "\n" not in out.replace("\r\n", "")
    data = yaml.safe_load(out)
    assert data["audio"]["input_device"] == 'Speaker/HP (Realtek "HD")'
    assert data["audio"]["output_device"] is None
    assert data["wake"]["input_device"] == "keep"  # other sections untouched


def test_set_audio_back_to_default_and_output(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_bytes(SRC.encode())
    set_audio(p, None, "Speakers (Realtek)")
    data = yaml.safe_load(p.read_text())
    assert data["audio"]["input_device"] is None
    assert data["audio"]["output_device"] == "Speakers (Realtek)"
    assert data["audio"]["sample_rate"] == 16000


def test_set_web_home_in_the_real_config(tmp_path):
    from pathlib import Path

    from jammyvoice.config.edit import set_values
    from jammyvoice.config.loader import load_config

    real = Path(__file__).parents[2] / "config.yaml"
    p = tmp_path / "config.yaml"
    p.write_bytes(real.read_bytes())
    set_values(p, "web", {"home": "Manchester"})
    cfg = load_config(p)
    assert cfg.web.home == "Manchester" and cfg.web.search_url.startswith("https://www.google.com")
    before, after = real.read_bytes().split(b"\r\n"), p.read_bytes().split(b"\r\n")
    assert len(before) == len(after) and sum(a != b for a, b in zip(before, after)) == 1
