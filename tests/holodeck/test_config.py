import pytest
from pydantic import ValidationError

from jammyvoice.config.loader import load_config
from jammyvoice.config.schema import AppConfig
from jammyvoice.tools import args as A
from tests.shipped import SHIPPED_CONFIG


def test_defaults():
    h = AppConfig().holodeck
    assert h.port == 8768
    assert (h.max_faces, h.max_download_mb, h.max_unpacked_mb, h.cache_gb) == (500_000, 60, 200, 2.0)
    assert h.calibration is None


def test_show_needs_query():
    with pytest.raises(ValidationError):
        A.Holodeck(action="show")
    with pytest.raises(ValidationError):
        A.Holodeck(action="select")
    with pytest.raises(ValidationError):
        A.Holodeck(action="hands")
    assert A.Holodeck(action="show", query="rtx 5090").query == "rtx 5090"
    assert A.ARG_MODELS["holodeck"] is A.Holodeck


def test_shipped_class():
    assert load_config(SHIPPED_CONFIG).safety.tools["holodeck"] == "SAFE"
