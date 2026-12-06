import json

from jammyvoice.tools.knowledge import Check, Index, check, norm, verdict
from jammyvoice.tools.visualize import Vault


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def vault_with_notes(tmp_path):
    v = Vault(tmp_path / "Jarvis")
    v.ensure()
    write(v.root, "Projects/JammyOS.md", '---\naliases:\n  - "JamiOS"\n---\n# JammyOS\n\nA browser extension that '
          "turns the new tab page into a desktop: taskbar, terminal, clock, themes.\n\n## Comes up in\n")
    write(v.root, "Chess/Chess.md", "# Chess\n\nJames plays rapid on Chess.com, rated about 500.\n\n## Comes up in\n")
    write(v.root, "Reports/Review Queue.md", "# Review Queue\n\n")
    return v


def test_names_aliases_and_lookalikes(tmp_path):
    v = vault_with_notes(tmp_path)
    ix = Index(v.root)
    assert norm("Build Battles") == norm("build-battle")
    assert ix.named("jamios").name == "JammyOS"            # an alias is the same note
    assert ix.named("Chess").name == "Chess"
    assert ix.named("Review Queue") is None                # reports aren't knowledge
    assert [n.name for n in ix.lookalikes("Cheese")] == ["Chess"]   # a candidate only


def test_a_lookalike_is_never_merged_without_a_judgement(tmp_path):
    v = vault_with_notes(tmp_path)
    plan = {"title": "Cheese Making", "summary": "Curds and whey.", "points": ["Milk sets"],
            "concepts": [{"name": "Cheese", "about": "Food."}, {"name": "JamiOS", "about": "x"}]}
    chk = v.check(plan)
    assert "Cheese" in chk.maybe_ideas and chk.ideas["JamiOS"].name == "JammyOS"
    d = v.draw(plan, "cheese", chk)
    assert (v.root / "Ideas" / "Cheese.md").exists()        # its own note, not merged into Chess
    assert d.concepts == ["Cheese", "JammyOS"]              # the alias resolves to the one note
    assert "[[Cheese Making]]" in (v.root / "Projects" / "JammyOS.md").read_text()
    assert not (v.root / "Ideas" / "JamiOS.md").exists()


def test_the_judgement_only_picks_notes_it_was_shown(tmp_path):
    v = vault_with_notes(tmp_path)
    ix = Index(v.root)
    chk = Check([ix.named("Chess")], {}, {"Cheese": [ix.named("Chess")]})
    got = verdict({"same_as": "Fox Animal", "related": ["chess", "Nope"], "new_points": [0, True, "1"],
                   "contradictions": [{"note": "Nope", "new": "x"}, {"note": "Chess", "existing": "500", "new": "650"}],
                   "same_ideas": {"Cheese": "Chess", "Other": "Chess"}}, chk)
    assert got.same_as is None and [n.name for n in got.related] == ["Chess"] and got.new_points == [0]
    assert got.contradictions == [{"note": "Chess", "existing": "500", "new": "650"}]
    assert list(got.same_ideas) == ["Cheese"]
    assert verdict("garbage", chk).same_as is None


def test_the_same_subject_is_added_to_not_written_twice(tmp_path):
    v = vault_with_notes(tmp_path)
    plan = {"title": "My Chess", "summary": "Rapid chess on Chess.com.",
            "points": ["Plays 10 minute rapid", "Rated about 650 now"],
            "concepts": [{"name": "Tactics", "about": "Short combinations."}]}
    chk = v.check(plan)
    assert "Chess" in [n.name for n in chk.topics]
    judged = verdict({"same_as": "Chess", "new_points": [1],
                      "contradictions": [{"note": "Chess", "existing": "rated about 500", "new": "rated about 650"}]},
                     chk)
    d = v.draw(plan, "how am I doing at chess", chk, judged)
    assert d.merged_into == "Chess" and not (v.root / "Topics" / "My Chess.md").exists()
    text = (v.root / "Chess" / "Chess.md").read_text()
    assert "## Update" in text and "Rated about 650 now" in text and "Plays 10 minute rapid" not in text
    assert text.index("## Update") < text.index("## Comes up in") and "[[Tactics]]" in text
    assert "rated about 500" in text.split("## Update")[0]              # the old figure stays
    queue = (v.root / "Reports" / "Review Queue.md").read_text()
    assert '- [ ] [[Chess]]: it says "rated about 500"' in queue and "650" in queue
    assert d.stats == {"new": 1, "updated": 1, "duplicates": 1, "merged": 1, "contradictions": 1, "review": 1}
    log = (v.root / "Reports" / "Knowledge Log.md").read_text()
    assert "| [[Chess]] | 1 | 1 | 1 | 1 | 1 | 1 |" in log


def test_nothing_new_writes_nothing(tmp_path):
    v = vault_with_notes(tmp_path)
    before = (v.root / "Chess" / "Chess.md").read_text()
    plan = {"title": "Chess", "points": ["Plays rapid"], "concepts": []}
    chk = v.check(plan)
    v.draw(plan, "chess", chk, verdict({"same_as": "Chess", "new_points": []}, chk))
    assert (v.root / "Chess" / "Chess.md").read_text() == before


def test_a_related_note_is_linked(tmp_path):
    v = vault_with_notes(tmp_path)
    plan = {"title": "Browser Extensions", "summary": "Add-ons for the browser like a new tab desktop.",
            "points": ["Change the new tab page"], "concepts": []}
    chk = v.check(plan)
    d = v.draw(plan, "extensions", chk, verdict({"related": ["JammyOS"]}, chk))
    assert d.merged_into is None and "## Related\n[[JammyOS]]" in d.path.read_text()


async def test_visualize_says_when_it_added_to_a_note(tmp_path):
    from tests.core.test_orchestrator import make

    a = make()
    a.vault = vault_with_notes(tmp_path)
    cfg = tmp_path / "obsidian" / "obsidian.json"
    cfg.parent.mkdir()
    cfg.write_text("{}")
    a.obsidian_config = cfg
    plan = {"title": "Chess Progress", "summary": "Rapid chess on Chess.com", "diagram": "flowchart TD\n A-->B",
            "points": ["Rated about 650"], "concepts": []}

    async def ask(system, user, n):
        if "duplicates" in system:
            assert "## Chess" in user
            return json.dumps({"same_as": "Chess", "new_points": [0],
                               "contradictions": [{"note": "Chess", "existing": "500", "new": "650"}]})
        return json.dumps(plan)

    a._ask_fast = ask
    res = await a.registry.get("visualize").run(a.registry.validate("visualize", {"topic": "my chess"}))
    assert res.ok and "added what's new to Chess" in res.say and "Review Queue" in res.say
    assert "Chess/Chess" in a.fake_platform.calls[-1][1]
