import struct

import pytest

pytest.importorskip("PySide6.QtGui")


def test_ico_has_every_size(tmp_path):
    from jammyvoice.ui.icon import ICO_SIZES, write_ico

    data = write_ico(tmp_path / "a.ico").read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind, count) == (0, 1, len(ICO_SIZES))
    first = struct.unpack("<BBBBHHII", data[6:22])
    assert first[0] == 16 and data[first[7]:first[7] + 8] == b"\x89PNG\r\n\x1a\n"
