import pytest

from jammyvoice.holodeck import HoloError
from jammyvoice.holodeck.window import BrowserWindow, TITLE


class FakeProc:
    def __init__(self, args):
        self.args, self.pid = args, 4242


class FakeWins:
    def __init__(self):
        self.windows = {}  # hwnd -> (title, pid)
        self.placed, self.closed = [], []
        self.ran = []

    def find(self, title):
        for h, (t, _) in self.windows.items():
            if t.startswith(title):
                return h
        return None

    def work_area(self):
        return (0, 0, 1920, 1040)

    def place(self, hwnd, x, y, w, h, topmost):
        self.placed.append((hwnd, x, y, w, h, topmost))

    def close(self, hwnd):
        self.closed.append(hwnd)
        self.windows.pop(hwnd, None)

    def alive(self, hwnd):
        return hwnd in self.windows

    def pid(self, hwnd):
        return self.windows[hwnd][1]


def make(tmp_path, edge="C:/Edge/msedge.exe"):
    wins = FakeWins()

    def run(args, **kw):
        wins.ran.append(args)
        wins.windows[77] = (TITLE, 4243)
        return FakeProc(args)

    w = BrowserWindow(tmp_path / "profile", edge=None if edge is None else __import__("pathlib").Path(edge),
                   run=run, wins=wins, wait_s=0.2)
    return w, wins


def test_full_args(tmp_path):
    w, wins = make(tmp_path)
    w.open("http://127.0.0.1:8768/#c", "full")
    args = wins.ran[0]
    assert args[0].endswith("msedge.exe")
    assert "--app=http://127.0.0.1:8768/#c" in args and "--start-fullscreen" in args
    assert f"--user-data-dir={tmp_path / 'profile'}" in args and "--no-first-run" in args
    assert w.is_open() and w.pids() == {4243}


def test_hybrid_sets_topmost_rect(tmp_path):
    w, wins = make(tmp_path)
    w.open("http://127.0.0.1:8768/#c", "hybrid")
    assert "--start-fullscreen" not in wins.ran[0]
    assert wins.placed == [(77, 1056, 0, 864, 1040, True)]  # the right 45% of the work area


def test_no_edge_raises(tmp_path, monkeypatch):
    import jammyvoice.holodeck.window as W

    monkeypatch.setattr(W, "find_browser", lambda: None)
    w, _ = make(tmp_path, edge=None)
    with pytest.raises(HoloError) as e:
        w.open("http://x/", "full")
    assert e.value.message == "I need Edge, Brave or Chrome to open the Holodeck, and none is installed"


def test_close_sends_wm_close(tmp_path):
    w, wins = make(tmp_path)
    w.open("http://127.0.0.1:8768/#c", "full")
    w.close()
    assert wins.closed == [77] and not w.is_open()


def test_browser_from_the_default_handler_command(tmp_path):
    from jammyvoice.holodeck.window import browser_from_command

    brave = tmp_path / "brave.exe"
    brave.write_text("x")
    ff = tmp_path / "firefox.exe"
    ff.write_text("x")
    assert browser_from_command(f'"{brave}" --single-argument %1') == brave
    assert browser_from_command(f'"{ff}" -osint -url "%1"') is None  # not Chromium: no --app mode
    assert browser_from_command('"C:\\nope\\brave.exe" %1') is None  # not there
