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
