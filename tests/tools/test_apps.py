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
