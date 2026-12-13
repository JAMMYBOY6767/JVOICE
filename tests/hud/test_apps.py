from jammyvoice.hud.apps import AppWindow, choose, close_all


def w(hwnd, exe, title="Window", pid=None, cls="Chrome_WidgetWin_1", own=False):
    return AppWindow(hwnd, title, exe, pid or hwnd * 10, cls, own)


KEEP = {"explorer.exe", "claude.exe"}


def test_ordinary_apps_are_chosen_and_the_shell_and_keep_list_are_not():
    wins = [w(1, "notepad.exe"), w(2, "chrome.exe"), w(3, "explorer.exe", cls="CabinetWClass"),
            w(4, "explorer.exe", "", cls="Shell_TrayWnd"), w(5, "Claude.exe"), w(6, "winword.exe")]
    got = choose(wins, KEEP, set())
    assert [x.hwnd for x in got] == [1, 2, 6]  # the keep list matches whatever the capital letters


def test_jarvis_the_hud_and_our_own_process_are_never_chosen():
    wins = [w(1, "pythonw.exe", own=True), w(2, "brave.exe", pid=777), w(3, "brave.exe", pid=778), w(4, "notepad.exe")]
    got = choose(wins, KEEP, {777})
    assert [x.hwnd for x in got] == [3, 4]


def test_desktop_and_taskbar_classes_and_untitled_windows_are_skipped():
    wins = [w(1, "explorer.exe", cls="Progman"), w(2, "explorer.exe", cls="WorkerW"), w(3, "foo.exe", "", cls="X"),
            w(4, "foo.exe", "Foo", cls="X")]
    assert [x.hwnd for x in choose(wins, set(), set())] == [4]


def test_close_all_asks_politely_and_names_each_app_once():
    asked = []
    wins = [w(1, "notepad.exe"), w(2, "chrome.exe"), w(3, "chrome.exe"), w(4, "claude.exe")]
    names = close_all(KEEP, set(), lister=lambda: wins, closer=asked.append)
    assert asked == [1, 2, 3]  # every window of the apps, claude stays
    assert names == ["notepad", "chrome"]


def test_nothing_to_close_is_an_empty_list():
    assert close_all(KEEP, set(), lister=lambda: [w(1, "explorer.exe", cls="Progman")], closer=lambda h: 1 / 0) == []
