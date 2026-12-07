"""Settings > Connections: add, classify, remove and save MCP servers; statuses shown plainly.
And the config.yaml writer behind it."""

from pathlib import Path

import pytest

from jammyvoice.config.edit import set_mcp
from jammyvoice.config.loader import load_config

pytest.importorskip("PySide6.QtWidgets")

ROOT = Path(__file__).parents[2]


def make(app, servers=None, status=None):
    from jammyvoice.ui.connections import ConnectionsWindow

    saved = []

    def on_save(s, done):
        saved.append(s)
        done(None)

    w = ConnectionsWindow(servers=servers or {}, status=lambda: status or [], on_save=on_save)
    return w, saved


def test_parse_target():
    from jammyvoice.ui.connections import parse_target

    assert parse_target('npx -y "@scope/server" C:\\Users\\me', "") == {
        "command": ["npx", "-y", "@scope/server", "C:\\Users\\me"]}
    assert parse_target("node server.js", "API_KEY, OTHER") == {"command": ["node", "server.js"],
                                                                "env": ["API_KEY", "OTHER"]}
    assert parse_target("https://x.example/mcp", "TOKEN") == {"url": "https://x.example/mcp",
                                                              "headers": {"Authorization": "TOKEN"}}
    assert isinstance(parse_target("  ", ""), str)


def test_add_classify_remove_and_save(app):
    w, saved = make(app)
    w.new_name.setText("memory")
    w.new_target.setText("npx -y @modelcontextprotocol/server-memory")
    w._add()
    assert w.server.currentData() == "memory" and "Not connected yet" in w.state.text()
    w.new_name.setText("memory")
    w.new_target.setText("x")
    w._add()
    assert "already" in w.status.text()
    w.new_name.clear()
    w.new_target.clear()
    w._set_class("read_graph", "SAFE")
    w._set_class("delete_all", "BLOCKED")
    w._set_class("read_graph", "CONFIRM")  # back to the default: not written down
    w._save()
    assert saved == [{"memory": {"command": ["npx", "-y", "@modelcontextprotocol/server-memory"],
                                 "tools": {"delete_all": "BLOCKED"}}}]
    assert w.status.text().startswith("Saved")
    w._remove()
    assert "Click again" in w.remove_btn.text() and w._servers
    w._remove()
    assert w._servers == {}


def test_status_and_failures_are_shown_plainly(app):
    st = [{"name": "files", "status": "failed", "detail": "couldn't find the program 'npx'", "tools": []},
          {"name": "notes", "status": "connected", "detail": "2 tools",
           "tools": [{"name": "search", "class": "CONFIRM"}, {"name": "write", "class": "SAFE"}]}]
    w, _ = make(app, {"files": {"command": ["npx"]}, "notes": {"url": "https://n.example/mcp",
                                                               "tools": {"write": "SAFE"}}}, st)
    assert w.state.text() == "Couldn't connect: couldn't find the program 'npx'"
    w.server.setCurrentIndex(w.server.findData("notes"))
    assert w.state.text() == "Connected · 2 tools"
    from PySide6.QtWidgets import QComboBox

    boxes = w.tools_box.findChildren(QComboBox)
    assert [b.currentData() for b in boxes] == ["CONFIRM", "SAFE"]


def test_bad_name_is_refused(app):
    w, _ = make(app)
    w.new_name.setText("My Server!")
    w.new_target.setText("node s.js")
    w._add()
    assert w._servers == {} and "lower-case" in w.status.text()


def test_settings_shows_how_many_are_connected(app):
    from tests.ui.test_settings import make as make_settings

    s, _ = make_settings(app, mcp_servers={"a": {}, "b": {}},
                         mcp_status=lambda: [{"name": "a", "status": "connected"},
                                             {"name": "b", "status": "failed"}], on_mcp=lambda s, d: d(None))
    assert s.mcp_hint.text() == "1 of 2 connected · 1 couldn't connect" and s.mcp_btn.isEnabled()
    s2, _ = make_settings(app)
    assert "No MCP servers yet" in s2.mcp_hint.text() and not s2.mcp_btn.isEnabled()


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


def test_save_takes_a_connection_typed_in_but_not_added(app):
    w, saved = make(app)
    w.new_name.setText("blender")
    w.new_target.setText("uvx blender-mcp")
    w._save()  # no Add click first
    assert saved == [{"blender": {"command": ["uvx", "blender-mcp"]}}]
    assert "Starting" in w.status.text()


def test_saving_nothing_says_so(app):
    w, saved = make(app)
    w._save()
    assert saved == [{}] and "no connections" in w.status.text()
