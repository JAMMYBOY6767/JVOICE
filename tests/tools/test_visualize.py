import json

import pytest

from jammyvoice.tools.visualize import MAP, Vault, clean_diagram, register, safe_name

PLAN = {"title": "How Black Holes Form", "summary": "A dying giant star collapses.",
        "diagram": '```mermaid\nflowchart TD\n  A["Massive star"] --> B["Supernova"]\n  B --> C["Black hole"]\n```',
        "points": ["Needs a star over 20 suns", "The core collapses"],
        "concepts": [{"name": "Supernova", "about": "A star exploding."},
                     {"name": "Event Horizon", "about": "The point of no return."},
                     {"name": "supernova", "about": "duplicate"}]}


def test_draws_a_linked_topic_note_and_idea_notes(tmp_path):
    v = Vault(tmp_path / "Jarvis")
    d = v.draw(PLAN, "how do black holes form?")
    assert d.new_vault and d.title == "How Black Holes Form" and d.concepts == ["Supernova", "Event Horizon"]
    note = d.path.read_text(encoding="utf-8")
    assert "```mermaid\nflowchart TD" in note and "[[Supernova]] · [[Event Horizon]]" in note
    assert f"[[{MAP}]]" in note and 'asked: "how do black holes form?"' in note
    idea = (v.root / "Ideas" / "Supernova.md").read_text(encoding="utf-8")
    assert "A star exploding." in idea and "- [[How Black Holes Form]]" in idea
    assert "[[How Black Holes Form]]" in (v.root / f"{MAP}.md").read_text(encoding="utf-8")
    appearance = json.loads((v.root / ".obsidian" / "appearance.json").read_text())
    assert appearance["enabledCssSnippets"] == ["jarvis-hologram", "jarvis-hologram-3d"]
    assert (v.root / ".obsidian" / "snippets" / "jarvis-hologram.css").exists()


def test_never_overwrites_and_ideas_grow(tmp_path):
    v = Vault(tmp_path / "Jarvis")
    first = v.draw(PLAN, "q")
    first.path.write_text("my own edits", encoding="utf-8")
    (v.root / ".obsidian" / "appearance.json").write_text("{}")  # you changed the look
    second = v.draw(PLAN, "q again")
    assert first.path.read_text(encoding="utf-8") == "my own edits"
    assert second.title == "How Black Holes Form (2)" and not second.new_vault
    assert (v.root / ".obsidian" / "appearance.json").read_text() == "{}"
    idea = (v.root / "Ideas" / "Supernova.md").read_text(encoding="utf-8")
    assert idea.count("A star exploding.") == 1 and "[[How Black Holes Form (2)]]" in idea


def test_names_cannot_escape_the_vault(tmp_path):
    v = Vault(tmp_path / "Jarvis")
    d = v.draw({"title": "../../evil", "concepts": [{"name": r"..\..\x", "about": ""}], "points": ["p"]}, "q")
    assert v.root.resolve() in d.path.resolve().parents
    assert all(v.root.resolve() in p.resolve().parents for p in (tmp_path / "Jarvis").rglob("*.md"))
    assert not (tmp_path / "evil.md").exists()
    assert safe_name('a/b:c*?"<>|#^[x]') == "a b c x"


@pytest.mark.parametrize("raw,ok", [("flowchart TD\nA-->B", True), ("```mermaid\ngraph LR\nA-->B\n```", True),
                                    ("rm -rf /", False), ('flowchart TD\nclick A "http://x"', True)])
def test_diagram_cleaning(raw, ok):
    d = clean_diagram(raw)
    assert bool(d) == ok and "click" not in d


def test_register_adds_the_vault_and_keeps_the_others(tmp_path):
    cfg = tmp_path / "obsidian" / "obsidian.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"vaults": {"abc": {"path": r"C:\Music Theory", "ts": 1, "open": True}}, "x": 1}))
    assert register(tmp_path / "Jarvis", cfg) == "added"
    data = json.loads(cfg.read_text())
    assert data["vaults"]["abc"] == {"path": r"C:\Music Theory", "ts": 1, "open": True} and data["x"] == 1
    assert len(data["vaults"]) == 2 and cfg.with_suffix(".json.bak").exists()
    assert register(tmp_path / "Jarvis", cfg) == "known"
    assert register(tmp_path / "Jarvis", tmp_path / "nope" / "obsidian.json") == "no-obsidian"
    cfg.write_text("{broken")
    assert register(tmp_path / "Other", cfg) == "no-obsidian" and cfg.read_text() == "{broken"


# ---------- in the assistant ----------
async def test_visualize_draws_the_last_answer(tmp_path):
    from tests.core.test_orchestrator import make

    a = make()
    a.vault = Vault(tmp_path / "Jarvis")
    cfg = tmp_path / "obsidian" / "obsidian.json"
    cfg.parent.mkdir()
    cfg.write_text("{}")
    a.obsidian_config = cfg
    seen = []

    async def ask(system, user, n):
        seen.append(user)
        return json.dumps(PLAN)

    a._ask_fast = ask
    a.memory.add({"role": "user", "content": "how do black holes form?"})
    a.memory.add({"role": "assistant", "content": "A massive star collapses, sir."})
    a.memory.add({"role": "user", "content": "visualize that"})
    reg = a.registry
    res = await reg.get("visualize").run(reg.validate("visualize", {}))
    assert res.ok and "Drawn up in Obsidian" in res.say and "Supernova" in res.say
    assert "how do black holes form?" in seen[0] and "A massive star collapses" in seen[0]
    assert a.fake_platform.calls[-1][0] == "launch" and "obsidian://open?vault=Jarvis&file=Topics/How%20Black" \
        in a.fake_platform.calls[-1][1]


async def test_visualize_with_nothing_said_yet(tmp_path):
    from tests.core.test_orchestrator import make

    a = make()
    a.vault = Vault(tmp_path / "Jarvis")
    res = await a.registry.get("visualize").run(a.registry.validate("visualize", {}))
    assert not res.ok and "nothing to visualise" in res.say and not (tmp_path / "Jarvis").exists()


def test_visualize_is_safe_and_phrases_route():
    from pathlib import Path

    from jammyvoice.brain.fastpath import match
    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.policy import Policy, SafetyClass

    pol = Policy.from_config(load_config(Path(__file__).parents[2] / "config.yaml").safety)
    assert pol.class_of("visualize") is SafetyClass.SAFE
    assert match("Jarvis, visualize that", set()).args == {"topic": ""}
    assert match("visualise black holes", set()).args == {"topic": "black holes"}


def test_the_3d_graph_plugin_is_given_and_styled_once(tmp_path):
    src = tmp_path / "models" / "new-3d-graph"
    src.mkdir(parents=True)
    (src / "main.js").write_text("// v1")
    (src / "manifest.json").write_text(json.dumps({"id": "new-3d-graph", "version": "1"}))
    (src / "styles.css").write_text(".x{}")
    v = Vault(tmp_path / "Jarvis", plugins=tmp_path / "models")
    ob = v.root / ".obsidian"
    ob.mkdir(parents=True)
    (ob / "community-plugins.json").write_text('["dataview"]')
    (ob / "appearance.json").write_text('{"theme": "moonstone", "enabledCssSnippets": ["jarvis-hologram", "mine"]}')
    v.draw(PLAN, "q")
    dst = ob / "plugins" / "new-3d-graph"
    data = json.loads((dst / "data.json").read_text())
    assert data["backgroundColor"] == "#02090f" and data["useThemeColors"] is False and data["idleRotate"]
    assert json.loads((ob / "community-plugins.json").read_text()) == ["dataview", "new-3d-graph", "jarvis-bridge"]
    app = json.loads((ob / "appearance.json").read_text())
    assert app["theme"] == "moonstone" and app["enabledCssSnippets"] == ["jarvis-hologram", "mine", "jarvis-hologram-3d"]
    (dst / "data.json").write_text('{"backgroundColor": "#ff0000"}')  # you changed it
    (src / "main.js").write_text("// v2")
    (src / "manifest.json").write_text(json.dumps({"id": "new-3d-graph", "version": "2"}))
    v.draw(PLAN, "q2")
    assert (dst / "main.js").read_text() == "// v2"  # newer code ships
    assert json.loads((dst / "data.json").read_text()) == {"backgroundColor": "#ff0000"}  # your settings stay
    assert json.loads((ob / "community-plugins.json").read_text()) == ["dataview", "new-3d-graph", "jarvis-bridge"]


def test_no_plugin_copy_means_no_plugin(tmp_path):
    v = Vault(tmp_path / "Jarvis")
    v.draw(PLAN, "q")
    assert not (v.root / ".obsidian" / "plugins").exists()


def test_the_universe_and_the_bridge_come_too(tmp_path):
    for pid in ("new-3d-graph", "constellation-three-d"):
        src = tmp_path / "models" / pid
        src.mkdir(parents=True)
        (src / "main.js").write_text("//")
        (src / "manifest.json").write_text(json.dumps({"id": pid, "version": "1"}))
    v = Vault(tmp_path / "Jarvis", plugins=tmp_path / "models")
    v.ensure()
    ob = v.root / ".obsidian"
    assert json.loads((ob / "community-plugins.json").read_text()) == [
        "new-3d-graph", "constellation-three-d", "jarvis-bridge"]
    uni = json.loads((ob / "plugins" / "constellation-three-d" / "data.json").read_text())
    assert uni["motion"]["animationEnabled"] is True
    bridge = (ob / "plugins" / "jarvis-bridge" / "main.js").read_text()
    assert "constellation-three-d:open-console" in bridge and "new-3d-graph:open-3d-graph-view" in bridge
    assert not (ob / "plugins" / "jarvis-bridge" / "data.json").exists()
    assert v.has("constellation-three-d") and v.view_uri("universe") == "obsidian://jarvis?vault=Jarvis&view=universe"


def test_asking_for_the_universe_is_understood():
    from jammyvoice.brain.fastpath import match
    for said, view in [("bring up the knowledge universe", "universe"), ("show me my knowledge universe", "universe"),
                       ("open the hologram", "hologram"), ("bring up the 3d graph", "hologram")]:
        got = match(said, set())
        assert got is not None and got.tool == "knowledge_view" and got.args == {"view": view}, said
    assert match("visualize black holes", set()).tool == "visualize"


async def test_the_knowledge_button_opens_it(tmp_path):
    from tests.core.test_orchestrator import make

    src = tmp_path / "models" / "constellation-three-d"
    src.mkdir(parents=True)
    (src / "main.js").write_text("//")
    (src / "manifest.json").write_text(json.dumps({"id": "constellation-three-d", "version": "1"}))
    a = make()
    a.vault = Vault(tmp_path / "Jarvis", plugins=tmp_path / "models")
    a.obsidian_config = tmp_path / "obsidian.json"
    a.obsidian_config.write_text("{}")
    res = await a.registry.get("knowledge_view").run(a.registry.validate("knowledge_view", {"view": "universe"}))
    assert res.ok and "knowledge universe" in res.say
    assert a.fake_platform.calls[-1] == ("launch", "obsidian://jarvis?vault=Jarvis&view=universe")


def test_the_code_manual_is_left_alone(tmp_path):
    from jammyvoice.tools.knowledge import MANUAL, Index

    v = Vault(tmp_path / "Jarvis")
    v.ensure()
    page = v.root / MANUAL / "Supernova.md"
    page.parent.mkdir()
    page.write_text("the guide", encoding="utf-8")
    v.draw(PLAN, "q")
    assert page.read_text(encoding="utf-8") == "the guide"  # an idea with the same name goes in Ideas
    assert (v.root / "Ideas" / "Supernova.md").exists()
    assert all(n.path != page for n in Index(v.root).notes)
