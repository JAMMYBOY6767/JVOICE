"""Settings > Advanced: MCP servers, Spotify, the extension and memory. The jobs behind it are fakes."""

from pathlib import Path

import yaml

from jammyvoice.config.edit import set_mcp
from jammyvoice.config.loader import load_config

ROOT = Path(__file__).parents[2]


def make(app, servers=None, status=None, **kw):
    from jammyvoice.hub.advanced import Advanced

    calls = []
    info = {"mcp_servers": servers or {}, "memory_count": 3, "spotify_connected": False}
    a = Advanced(read=lambda: dict(info), mcp_status=lambda: status or [],
                 on_mcp=lambda s, done: calls.append(("mcp", s, done)),
                 on_spotify=lambda cid, done: calls.append(("spotify", cid, done)),
                 on_install=lambda done: calls.append(("install", done)),
                 on_forget_all=lambda: calls.append(("forget",)), **kw)
    a.refresh()
    return a, calls, info


def test_parse_target():
    from jammyvoice.hub.advanced import parse_target

    assert parse_target('npx -y "@scope/server" C:\\Users\\me', "") == {
        "command": ["npx", "-y", "@scope/server", "C:\\Users\\me"]}
    assert parse_target("node server.js", "API_KEY, OTHER") == {"command": ["node", "server.js"],
                                                                "env": ["API_KEY", "OTHER"]}
    assert parse_target("https://x.example/mcp", "TOKEN") == {"url": "https://x.example/mcp",
                                                              "headers": {"Authorization": "TOKEN"}}
    assert isinstance(parse_target("  ", ""), str)


def test_set_mcp_keeps_the_rest_of_the_file_and_its_line_endings(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_bytes((ROOT / "config.yaml").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    before = load_config(p)
    set_mcp(p, {"connect_timeout_s": 20.0, "servers": {
        "memory": {"command": ["npx", "-y", "@modelcontextprotocol/server-memory"], "enabled": True,
                   "tools": {"read_graph": "SAFE"}, "env": [], "url": ""},
        "remote": {"url": "https://x.example/mcp", "headers": {"Authorization": "X_TOKEN"}}}})
    raw = p.read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    after = load_config(p)
    assert after.mcp.servers["memory"].tools == {"read_graph": "SAFE"}
    assert after.mcp.servers["remote"].headers == {"Authorization": "X_TOKEN"}
    assert after.mcp.connect_timeout_s == 20.0
    assert after.model_dump(exclude={"mcp"}) == before.model_dump(exclude={"mcp"})
    set_mcp(p, {"servers": {}})
    assert load_config(p).mcp.servers == {}
    assert load_config(p).model_dump(exclude={"mcp"}) == before.model_dump(exclude={"mcp"})


def test_servers_are_added_classified_removed_and_only_then_saved(app):
    a, calls, info = make(app, {"blender": {"command": ["uvx", "b"]}},
                          [{"name": "blender", "status": "connected", "tools": [{"name": "look"}, {"name": "draw"}]}])
    assert [t["class"] for t in a.servers[0]["tools"]] == ["CONFIRM", "CONFIRM"]  # asks first by default
    a.setToolClass("blender", "look", "SAFE")
    a.setToolClass("blender", "draw", "ANYTHING")  # not a level: ignored
    assert a.addServer("Notes", "npx -y notes", "NOTES_KEY") is True
    assert a.dirty and calls == []
    a.refresh()  # the every-second look at what's saved doesn't lose your edits
    assert [s["name"] for s in a.servers] == ["blender", "notes"]
    a.saveServers()
    kind, sent, done = calls.pop()
    assert sent == {"blender": {"command": ["uvx", "b"], "tools": {"look": "SAFE"}},
                    "notes": {"command": ["npx", "-y", "notes"], "env": ["NOTES_KEY"]}}
    a.removeServer("blender")  # nothing changes while it saves
    assert len(a.servers) == 2
    done("the name is taken")
    assert a.dirty and a.notes["mcp"] == {"text": "Not saved: the name is taken", "bad": True}
    a.saveServers()
    info["mcp_servers"] = calls[-1][1]
    calls.pop()[2](None)
    assert not a.dirty and len(a.servers) == 2 and not a.notes["mcp"]["bad"]
    a.removeServer("notes")
    a.undoServers()
    assert not a.dirty and len(a.servers) == 2


def test_bad_servers_are_refused(app):
    a, _, _ = make(app, {"one": {"url": "https://x.y"}}, [{"name": "one", "status": "failed", "detail": "no answer"}])
    assert a.servers[0]["bad"] and a.servers[0]["status"] == "Couldn't connect: no answer"
    for name, target in (("no spaces", "x"), ("one", "x"), ("two", "")):
        assert a.addServer(name, target, "") is False and a.notes["mcp"]["bad"]
    assert not a.dirty and len(a.servers) == 1


def test_spotify_and_the_extension_report_back(app):
    a, calls, info = make(app)
    a.connectSpotify("  ")
    assert calls == [] and a.notes["spotify"]["bad"]
    a.connectSpotify(" abc ")
    assert calls[0][1] == "abc" and a.busy == "spotify"
    a.installExtension()  # one job at a time
    assert len(calls) == 1
    calls.pop()[2]("it was cancelled")
    assert a.busy == "" and a.notes["spotify"] == {"text": "Spotify wasn't connected: it was cancelled.", "bad": True}
    a.installExtension()
    calls.pop()[1]("Couldn't install it: no Spicetify")
    assert a.notes["install"]["bad"] and a.busy == ""


def test_forget_all(app):
    a, calls, _ = make(app)
    assert a.info["memory_count"] == 3
    a.forgetAll()
    assert calls == [("forget",)] and a.info["memory_count"] == 0


def test_the_look_is_saved_once_and_survives_a_restart(app, tmp_path):
    from jammyvoice.config.edit import set_values
    from jammyvoice.config.schema import UiConfig
    from jammyvoice.hub.look import Look

    cfg = tmp_path / "config.yaml"
    cfg.write_bytes(b"ui:\r\n  reduced_motion: null      # null = follow Windows\r\n  position: bottom-right\r\n")
    saves, moved = [], []
    look = Look(UiConfig(), lambda v: (saves.append(v), set_values(cfg, "ui", v)), lambda: True, moved.append)
    look.flush()
    assert saves == [] and look.theme == "arc" and look.motion == "windows"  # nothing changed, nothing written
    look.setTheme("iron")
    look.setAccent("#00ff00")
    look.setAccent("red; import x")  # not a colour
    look.setBackdrop("black")
    look.setMotion("off")
    look.setMotion("windows")
    look.setMotion("on")
    assert look.theme == "" and moved == [True, True, False]
    look.flush()
    look.flush()
    assert len(saves) == 1 and b"# null = follow Windows" in cfg.read_bytes()
    again = Look(UiConfig(**yaml.safe_load(cfg.read_text())["ui"]), saves.append)
    assert (again.accent, again.frame, again.backdrop, again.motion) == ("#00FF00", "#FF3B30", "black", "on")
    again.reset()
    again.flush()
    assert saves[-1] == {"accent": None, "frame": None, "backdrop": "tinted", "reduced_motion": False}


def test_colour_codes_as_people_paste_them():
    from jammyvoice.core.palette import parse_color

    for text in ("#5CC8FF", "5cc8ff", " #5cc8ff ", "rgb(92, 200, 255)", "92, 200, 255", "RGB(92 200 255)"):
        assert parse_color(text) == "#5CC8FF", text
    assert parse_color("#0af") == "#00AAFF"
    for text in ("", "#12", "#5CC8F", "blue", "rgb(300, 0, 0)", "#5CC8FG", "1, 2"):
        assert parse_color(text) is None, text


def test_the_look_changes_when_jarvis_is_asked(app):
    from jammyvoice.config.schema import UiConfig
    from jammyvoice.hub.look import Look

    look = Look(UiConfig(), lambda v: None)
    look.apply({"theme": "iron", "background": "black", "animations": "off"})
    assert look.now() == {"theme": "iron", "main_colour": "#FFC44D", "second_colour": "#FF3B30",
                          "background": "black", "animations": "off"}
    look.apply({"main_colour": "#E07A5F"})
    assert look.now()["theme"] == "custom" and look.accent == "#E07A5F"
