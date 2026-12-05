import os
import subprocess

import pytest

from jammyvoice.tools.paths import PathDenied, find_files, is_runnable, resolve_under_roots


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "Documents"
    (root / "work").mkdir(parents=True)
    (root / "work" / "Resume 2026.pdf").write_text("x")
    (root / "notes.txt").write_text("x")
    outside = tmp_path / "secret"
    outside.mkdir()
    (outside / "keys.txt").write_text("x")
    return root.resolve(), outside.resolve()


def test_inside_root_allowed(tree):
    root, _ = tree
    assert resolve_under_roots(str(root / "notes.txt"), [root]) == root / "notes.txt"


def test_relative_to_root(tree):
    root, _ = tree
    assert resolve_under_roots("work/Resume 2026.pdf", [root]).name == "Resume 2026.pdf"


def test_dotdot_escape_denied(tree):
    root, _ = tree
    with pytest.raises(PathDenied):
        resolve_under_roots(str(root / ".." / "secret" / "keys.txt"), [root])
    with pytest.raises(PathDenied):
        resolve_under_roots("../secret/keys.txt", [root])


def test_other_drive_denied(tree):
    root, _ = tree
    with pytest.raises(PathDenied):
        resolve_under_roots(r"C:\Windows\System32\drivers\etc\hosts", [root])


def test_case_different_root_allowed(tree):
    root, _ = tree
    assert resolve_under_roots(str(root / "NOTES.TXT").upper(), [root]).name.lower() == "notes.txt"


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows")
def test_junction_out_of_root_denied(tree):
    root, outside = tree
    link = root / "sneaky"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
    with pytest.raises(PathDenied):
        resolve_under_roots(str(link / "keys.txt"), [root])


def test_missing_file(tree):
    root, _ = tree
    with pytest.raises(PathDenied):
        resolve_under_roots("nope.txt", [root])


def test_no_roots():
    with pytest.raises(PathDenied):
        resolve_under_roots("x", [])


def test_runnable():
    from pathlib import Path

    assert is_runnable(Path("a.EXE")) and is_runnable(Path("x.lnk")) and not is_runnable(Path("a.pdf"))


def test_find_files(tree):
    root, _ = tree
    hits = find_files("resume", [root])
    assert [h.name for h in hits] == ["Resume 2026.pdf"]
    assert find_files("resume 2026", [root]) and not find_files("resume 1999", [root])
    assert not find_files("keys", [root])  # outside the root
