"""Backups: made, sent to a pretend server (the real server script, in a temporary home), lost, and put back."""

import asyncio
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from jammyvoice import restore
from jammyvoice.brain.fastpath import match
from jammyvoice.core import backup as bk
from jammyvoice.core import serverdoctor as sd
from jammyvoice.core.backup import Backup, BackupError, clean_code, files, lock, new_code, pack, put_back, said_when, unlock
from tests.core.test_orchestrator import make
from tests.core.test_serverwatch import PEERS

REPO = Path(__file__).resolve().parents[2]


def pc(root: Path) -> Path:
    (root / "data" / "holodeck").mkdir(parents=True)
    (root / "data" / "ssh").mkdir()
    for name, text in {".env": "NVIDIA_API_KEY=secret-key\n", "config.yaml": "audio:\n  input_device: \"Old mic\"\n  output_device: \"Old\"\n",
                       "data/memory.json": '["likes chess"]', "data/holodeck/big.glb": "x", "data/ssh/jarvis-pc": "private",
                       "data/ssh/other": "no", "README.md": "no"}.items():
        (root / name).write_text(text)
    return root


def test_it_takes_what_github_doesnt_have_and_nothing_big(tmp_path):
    root = pc(tmp_path)
    (root / "data" / "huge.json").write_bytes(b"0" * (bk.MAX_FILE + 1))
    assert [n for n, _ in files(root)] == [".env", "config.yaml", "data/memory.json", "data/ssh/jarvis-pc"]


def test_only_the_code_opens_it(tmp_path):
    root, code = pc(tmp_path), new_code()
    sealed = lock(pack(root), code)
    assert b"secret-key" not in sealed and b"memory.json" not in sealed and sealed.startswith(b"Salted__")
    assert unlock(sealed, code.lower().replace("-", " "))[".env"].strip() == b"NVIDIA_API_KEY=secret-key"
    for bad in (new_code(), ""):
        with pytest.raises(BackupError):
            unlock(sealed, bad)
    with pytest.raises(BackupError):
        unlock(b"rubbish", code)


def test_the_code_is_easy_to_write_down():
    c = new_code()
    assert re.fullmatch(r"(?:[A-HJ-KMNP-Z2-9]{5}-){4}[A-HJ-KMNP-Z2-9]{5}", c) and clean_code(f" {c.lower()} ") == c
    assert new_code() != c


def test_putting_back_only_touches_its_own_files_and_keeps_the_old_ones(tmp_path, monkeypatch):
    import io
    import zipfile

    monkeypatch.setattr(sd, "_lock", lambda p: None)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in ("../evil", "data/..", "src/x.py", "data/ssh/authorized_keys", "C:/x", "data/memory.json"):
            z.writestr(n, "new")
    got = unlock(lock(b.getvalue(), "A"), "A")
    assert list(got) == ["data/memory.json"]
    root = pc(tmp_path)
    kept = put_back(root, got)
    assert (root / "data/memory.json").read_text() == "new" and "chess" in (kept / "data/memory.json").read_text()
    assert put_back(root, got) is None  # the same again: nothing replaced


def _bash() -> str | None:
    ssl = Path(bk._openssl())
    return next((str(p) for p in (ssl.with_name("bash.exe"), ssl.parents[1] / "bin/bash.exe", ssl.parents[2] / "usr/bin/bash.exe",
                                  Path(r"C:\Program Files\Git\bin\bash.exe")) if p.is_file()), None) or \
        (shutil.which("bash") if not Path(r"C:\Windows").exists() else None)


@pytest.fixture
def server(tmp_path, monkeypatch):
    """The key's one command on the server, run for real by bash; ssh itself is pretend."""
    bash = _bash()
    if bash is None:
        pytest.skip("no bash here")
    home = tmp_path / "server"
    home.mkdir()
    script = (REPO / "deploy/allow-laptop.sh").read_text(encoding="utf-8").split("<<'CHECK'\n")[1].split("\nCHECK\n")[0]
    (home / "check.sh").write_bytes(script.encode())
    real = subprocess.run

    def run(argv, **k):
        if not str(argv[0]).lower().endswith(("ssh", "ssh.exe")):
            return real(argv, **k)
        import os

        return real([bash, str(home / "check.sh")], **k, env=os.environ | {"HOME": home.as_posix(), "SSH_ORIGINAL_COMMAND": argv[-1]})

    monkeypatch.setattr(sd.subprocess, "run", run)
    monkeypatch.setattr(sd, "_lock", lambda p: None)
    return home


def doctor(root):
    return sd.Doctor(root, "jserver", "me", status=lambda: PEERS)


async def test_the_whole_way_there_and_back(tmp_path, server, monkeypatch):
    root, code = pc(tmp_path / "old"), new_code()
    b = Backup(root, doctor(root), lambda: code)
    await b.run_now()
    assert b.last() is not None and not b.due()
    saved = [p for p in (server / "jarvis-backups").glob("jarvis-*.enc")]
    assert len(saved) == 1 and b"secret-key" not in saved[0].read_bytes()

    sealed = doctor(root).latest_backup()  # as "restore" fetches it
    new = tmp_path / "new"
    new.mkdir()
    (new / "config.yaml").write_text("audio:\n  input_device: null\n")
    (tmp_path / "latest.enc").write_bytes(sealed)
    answers, said = iter([code.lower(), "yes", "yes"]), []
    assert restore.main([str(tmp_path / "latest.enc")], new, lambda q: next(answers), said.append) == 0
    assert "secret-key" in (new / ".env").read_text() and "chess" in (new / "data/memory.json").read_text()
    assert "input_device: null" in (new / "config.yaml").read_text()  # the old PC's mic isn't here
    assert "secret-key" not in str(said) and code not in str(said)


def test_restore_changes_nothing_on_a_wrong_code_or_a_no(tmp_path):
    root, code = pc(tmp_path), new_code()
    f = tmp_path / "x.enc"
    f.write_bytes(lock(pack(root), code))
    (root / "data/memory.json").write_text("later")
    for replies in ([new_code()], [code, "no"]):
        it = iter(replies)
        assert restore.main([str(f)], root, lambda q: next(it), lambda s: None) == 1
        assert (root / "data/memory.json").read_text() == "later"
    assert restore.main([str(tmp_path / "nothing.enc")], root, input, lambda s: None) == 1


def test_the_server_keeps_thirty(server, tmp_path):
    d = server / "jarvis-backups"
    d.mkdir()
    for i in range(40):
        (d / f"jarvis-202001{i:02d}-000000.enc").write_text("old")
    root = pc(tmp_path / "pc")
    assert doctor(root).send_backup(b"y" * 100)["saved"] == "yes"
    left = sorted(p.name for p in d.glob("jarvis-*.enc"))
    assert len(left) == 30 and left[-1] > "jarvis-2026" and doctor(root).latest_backup() == b"y" * 100


async def test_a_server_with_the_old_command_is_explained(tmp_path, monkeypatch):
    root = pc(tmp_path)
    monkeypatch.setattr(sd, "_lock", lambda p: None)
    monkeypatch.setattr(sd.subprocess, "run", lambda *a, **k: NS(returncode=1, stdout=b"refused\n", stderr=b""))
    with pytest.raises(sd.DoctorError) as e:
        doctor(root).send_backup(b"x")
    assert "newest setup command" in e.value.message


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 30, 2, 0)

    def __call__(self):
        return self.t


async def test_every_night_and_it_tells_you_once_a_day_when_it_cant(tmp_path, monkeypatch):
    monkeypatch.setattr(bk, "_crypt", lambda data, code, *way: data)  # slow on purpose, and tested above
    root, clock, told, sent = pc(tmp_path), Clock(), [], []
    works = {"ok": True}

    def send(data):
        import hashlib

        if not works["ok"]:
            raise sd.DoctorError("it didn't answer in time")
        sent.append(clock.t)
        return {"sha256": hashlib.sha256(data).hexdigest()}

    b = Backup(root, NS(send_backup=send, name="jserver"), lambda: "CODE", told.append, now=clock)
    await b.tick()
    for _ in range(12):  # through 3 in the morning: once more, not every hour
        clock.t += timedelta(hours=1)
        await b.tick()
    assert len(sent) == 2 and not told
    works["ok"] = False
    for _ in range(24 * 3):
        clock.t += timedelta(hours=1)
        await b.tick()
    assert 1 <= len(told) <= 3 and "didn't answer" in told[0]


async def test_no_attempt_while_the_server_is_down_or_before_theres_a_code(tmp_path):
    def send(data):
        raise AssertionError

    for up, code in ((False, "C"), (True, None)):
        await Backup(pc(tmp_path / str(up)), NS(send_backup=send), lambda: code, server_up=lambda: up).tick()


async def test_a_copy_that_arrived_wrong_is_not_called_a_backup(tmp_path):
    b = Backup(pc(tmp_path), NS(send_backup=lambda d: {"sha256": "0"}), lambda: "C")
    with pytest.raises(BackupError):
        await b.run_now()
    assert b.last() is None


async def test_from_settings_and_by_voice(tmp_path, monkeypatch, caplog):
    a = make()
    a.root, a._loop = tmp_path, asyncio.get_running_loop()
    (tmp_path / ".env").write_text("NVIDIA_API_KEY=x\n")
    assert "server first" in a.change_setting("backup_now", True)
    assert not (await a.registry.get("backup_now").run(None)).ok
    ran = []

    async def run_now():
        ran.append(1)

    a.backup = NS(run_now=run_now, last=lambda: None, doctor=NS(name="jserver"))
    assert a.change_setting("backup_now", True) is None
    await a._backup_now
    code = a.backup_code()
    assert ran and len(code) == 29 and a.settings()["backup_code"] == code and code not in caplog.text
    r = await a.registry.get("backup_now").run(None)
    assert r.ok and "jserver" in r.say and a.backup_code() == code
    for said in ("back yourself up", "make a backup", "back up now"):
        assert match(said, set()).tool == "backup_now"


def test_when_it_was_said_plainly():
    now = datetime(2026, 12, 30, 9, 0)
    assert said_when(datetime(2026, 12, 30, 3, 5), now) == "today at 03:05"
    assert said_when(datetime(2026, 12, 29, 3, 5), now) == "yesterday at 03:05"
    assert said_when(datetime(2026, 12, 2, 3, 5), now) == "on 2 December at 03:05" and said_when(None) == ""
