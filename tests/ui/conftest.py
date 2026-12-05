import os

import pytest


@pytest.fixture(scope="session")
def app():
    """One QApplication for every UI test: a QCoreApplication made first would leave
    widget tests nothing to draw with."""
    pytest.importorskip("PySide6.QtWidgets")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])
