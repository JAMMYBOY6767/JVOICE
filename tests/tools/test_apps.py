import pytest

from jammyvoice.tools.apps import App, AppIndex

IDX = AppIndex([
    App("Minecraft Launcher", "Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"),
    App("Spotify", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
    App("Uninstall Spotify", "x"),
    App("Visual Studio Code", r"C:\Users\x\AppData\Local\Programs\Microsoft VS Code\Code.exe"),
    App("Discord", "com.squirrel.Discord.Discord"),
    App("Microsoft Edge", "MSEdge"),
    App("Steam", "Valve.Steam.Client"),
])


@pytest.mark.parametrize("spoken,name", [
    ("minecraft", "Minecraft Launcher"),
    ("Minecraft launcher", "Minecraft Launcher"),
    ("spotify", "Spotify"),
    ("spotafy", "Spotify"),  # misheard
    ("visual studio code", "Visual Studio Code"),
    ("visual studio", "Visual Studio Code"),
    ("discord", "Discord"),
    ("edge", "Microsoft Edge"),  # the only app with that word
    ("microsoft edge", "Microsoft Edge"),
    ("my resume", None),
    ("", None),
])
def test_resolve(spoken, name):
    got = IDX.resolve(spoken)
    assert (got.name if got else None) == name


def test_uninstallers_never_listed():
    assert "Uninstall Spotify" not in IDX.names()


def test_contains_for_fast_path():
    assert "minecraft" in IDX and "cats" not in IDX


def test_desktop_launchers_are_found_but_scripts_never(tmp_path):
    from jammyvoice.tools.apps import AppIndex, desktop_apps

    desk = tmp_path / "Desktop"
    (desk / "APPS").mkdir(parents=True)
    (desk / "APPS" / "OderSo Launcher.exe").write_bytes(b"MZ")
    (desk / "APPS" / "DO NOT TOUCH.bat").write_text("x")
    (desk / "Steam (2).lnk").write_bytes(b"L")
    (desk / "Evil.lnk").write_bytes(b"L")
    (desk / "Folder.lnk").write_bytes(b"L")
    targets = {"Steam (2).lnk": r"C:\Steam\steam.exe", "Evil.lnk": r"C:\x\run.ps1", "Folder.lnk": str(tmp_path)}
    apps = desktop_apps([desk], lambda p: targets[p.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]])
    by = {a.name: a for a in apps}
    assert set(by) == {"OderSo Launcher", "Steam"}
    assert by["Steam"].exe == r"C:\Steam\steam.exe" and by["OderSo Launcher"].path.endswith("OderSo Launcher.exe")
    idx = AppIndex(apps)
    assert idx.resolve("oderso").name == "OderSo Launcher" and idx.resolve("oderso.exe").name == "OderSo Launcher"
    assert idx.resolve("do not touch") is None
