"""One app, one shortcut: the old JammyVoice entries turn into Jarvis ones; anything else is left alone."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows shortcuts", allow_module_level=True)

from jammyvoice.ui import shortcuts as s


@pytest.fixture
def places(tmp_path, monkeypatch):
    menu, desk = tmp_path / "menu", tmp_path / "desk"
    (menu / "Startup").mkdir(parents=True)
    desk.mkdir()
    monkeypatch.setattr(s, "_programs_dir", lambda: menu)
    monkeypatch.setattr(s, "_desktop_dir", lambda: desk)
    return s.locations(), s.locations(s.OLD_NAME)


def write(path, target, args=""):
    import win32com.client

    lnk = win32com.client.Dispatch("WScript.Shell").CreateShortCut(str(path))
    lnk.TargetPath, lnk.Arguments = str(target), args
    lnk.Save()


def test_old_entries_become_one_app_and_startup_stays_on(places):
    new, old = places
    write(old["start_menu"], s.pythonw(), "-m jammyvoice")
    write(old["startup"], s.pythonw(), "-m jammyvoice --startup")
    assert s.startup_enabled()
    s.tidy()
    assert new["start_menu"].exists() and new["startup"].exists() and not new["desktop"].exists()
    assert not any(p.exists() for p in old.values())
    assert s._points_at(new["startup"])[1] == "-m jammyvoice --startup"
    assert s.startup_enabled() and s.tidy() == []


def test_a_shortcut_that_isnt_ours_is_left_alone(places):
    _, old = places
    write(old["desktop"], r"C:\Windows\notepad.exe")
    assert s.tidy() == [] and old["desktop"].exists()


def test_start_with_windows_off_clears_the_old_one_too(places):
    _, old = places
    write(old["startup"], s.pythonw(), "-m jammyvoice --startup")
    s.set_startup(False)
    assert not s.startup_enabled()
