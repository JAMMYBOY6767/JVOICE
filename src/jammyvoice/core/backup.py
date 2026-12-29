"""A copy of what GitHub doesn't have: his settings, keys and memories. Encrypted here, kept on your server.

Every night (or the first chance after) the small files in KEEP go into one zip, encrypted by OpenSSL, which comes with
Git, under a recovery code only you have. The server can't read it. The big downloads (voices, models, the
Holodeck's) are left out: he can get those again.

It's an ordinary OpenSSL file, so it opens without Jarvis too:
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -in latest.enc -out backup.zip

Putting one back: python -m jammyvoice.restore (see the manual, page 18)."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import zipfile
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path

from jammyvoice.core import serverdoctor as sd

log = logging.getLogger(__name__)
CODE_ENV = "BACKUP_CODE"
MAX_FILE = 5 * 1024 * 1024
NIGHT_HOUR = 3
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no lookalikes: you'll write it down
_NAME = re.compile(r"\.env|config\.yaml|data/[A-Za-z0-9_.-]{1,80}|data/ssh/(?:jarvis-pc(?:\.pub)?|known_hosts)")
_STATE = "backup-state.json"


class BackupError(sd.DoctorError):
    pass


def new_code() -> str:
    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(5)) for _ in range(5))


def clean_code(code: str) -> str:
    """However it was typed: 'abcde fghjk...' is the same code."""
    c = re.sub(r"[^A-Z0-9]", "", code.upper())
    return "-".join(c[i:i + 5] for i in range(0, len(c), 5))


# ---------- the files (blocking)
def files(root: Path) -> list[tuple[str, Path]]:
    root = Path(root)
    found = [root / ".env", root / "config.yaml"]
    if (root / "data").is_dir():
        found += sorted(p for p in (root / "data").iterdir() if p.is_file())
    found += [root / "data" / "ssh" / n for n in ("jarvis-pc", "jarvis-pc.pub", "known_hosts")]
    out = []
    for p in found:
        name = p.relative_to(root).as_posix()
        if p.is_file() and p.name != _STATE and p.stat().st_size <= MAX_FILE and _NAME.fullmatch(name):
            out.append((name, p))
    return out


def pack(root: Path) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in files(root):
            z.writestr(name, p.read_bytes())
    return b.getvalue()


def _openssl() -> str:
    if found := shutil.which("openssl"):
        return found
    git = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    for up in Path(git).resolve().parents[:4]:
        for sub in ("usr/bin", "ucrt64/bin", "mingw64/bin"):
            if (up / sub / "openssl.exe").is_file():
                return str(up / sub / "openssl.exe")
    raise BackupError("I need Git for Windows for the encryption, and can't find it")


def _crypt(data: bytes, code: str, *way: str) -> bytes:
    argv = [_openssl(), "enc", *way, "-aes-256-cbc", "-pbkdf2", "-iter", "600000", "-pass", "env:JARVIS_BACKUP_CODE"]
    try:
        r = subprocess.run(argv, input=data, capture_output=True, timeout=60, creationflags=sd._HIDE,
                           env=os.environ | {"JARVIS_BACKUP_CODE": clean_code(code)})  # not on the command line
    except (OSError, subprocess.SubprocessError):
        raise BackupError("the encryption didn't work") from None
    if r.returncode != 0:
        raise BackupError("that recovery code doesn't open this backup" if "-d" in way else "the encryption didn't work")
    return r.stdout


def lock(data: bytes, code: str) -> bytes:
    return _crypt(data, code, "-salt")


def unlock(data: bytes, code: str) -> dict[str, bytes]:
    """{name: bytes}, only of names a backup can hold."""
    plain = _crypt(data, code, "-d")
    try:
        with zipfile.ZipFile(io.BytesIO(plain)) as z:
            if z.testzip() is not None:
                raise BackupError("this backup is damaged")
            return {n: z.read(n) for n in z.namelist() if _NAME.fullmatch(n) and ".." not in n}
    except zipfile.BadZipFile:
        raise BackupError("that recovery code doesn't open this backup") from None


def put_back(root: Path, got: dict[str, bytes]) -> Path | None:
    """Write them. What was there first is kept in the folder this returns (None: nothing was)."""
    root = Path(root)
    aside = root / "data" / f"before-restore-{datetime.now():%Y%m%d-%H%M%S}"
    kept = False
    for name, data in got.items():
        p = root / name
        if p.exists() and p.read_bytes() != data:
            (aside / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, aside / name)
            kept = True
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or p.read_bytes() != data:
            p.write_bytes(data)
    key = sd.key_path(root)
    if key.exists():
        sd._lock(key)
    return aside if kept else None


# ---------- to the server, every night
class Backup:
    def __init__(self, root: Path, doctor: sd.Doctor, code: Callable[[], str | None],
                 alert: Callable[[str], None] = lambda text: None, server_up: Callable[[], bool] = lambda: True,
                 now: Callable[[], datetime] = datetime.now):
        self.root, self.doctor, self.code, self.alert, self.server_up, self.now = root, doctor, code, alert, server_up, now
        self._busy = asyncio.Lock()
        self._tried: datetime | None = None
        self._told: datetime | None = None

    def last(self) -> datetime | None:
        try:
            return datetime.fromisoformat(json.loads((self.root / "data" / _STATE).read_text(encoding="utf-8"))["last"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _go(self) -> None:
        code = self.code()
        if not code:
            raise BackupError("there's no recovery code yet. Make one in Settings, under Backups")
        plain = pack(self.root)
        sealed = lock(plain, code)
        if _crypt(sealed, code, "-d") != plain:  # a backup that can't be opened is worse than none
            raise BackupError("the backup didn't open again when I checked it")
        facts = self.doctor.send_backup(sealed)
        if facts.get("sha256") != hashlib.sha256(sealed).hexdigest():
            raise BackupError("the copy on the server isn't the same as mine")
        p = self.root / "data" / _STATE
        p.write_text(json.dumps({"last": self.now().isoformat(timespec="seconds"), "bytes": len(sealed)}), encoding="utf-8")
        log.info("backed up", extra={"bytes": len(sealed)})

    async def run_now(self) -> None:
        """BackupError or DoctorError says why not."""
        async with self._busy:
            self._tried = self.now()
            await asyncio.get_running_loop().run_in_executor(None, self._go)

    def due(self) -> bool:
        now, last = self.now(), self.last()
        night = now.replace(hour=NIGHT_HOUR, minute=0, second=0, microsecond=0)
        if night > now:
            night -= timedelta(days=1)
        if last is not None and last >= night:
            return False
        return self._tried is None or now - self._tried >= timedelta(hours=1)

    async def tick(self) -> None:
        if not self.code() or not self.due() or not self.server_up():  # a server that's down has its own alert
            return
        try:
            await self.run_now()
            self._told = None
        except sd.DoctorError as e:
            now, last = self.now(), self.last()
            log.warning("backup failed", extra={"why": e.message})
            late = last is None or now - last > timedelta(hours=36)
            if late and (self._told is None or now - self._told > timedelta(days=1)):
                self._told = now
                self.alert(f"Last night's backup didn't work: {e.message}.")

    async def run(self, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        await sleep(300)  # let him start, and the network come up
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("backup check failed; carrying on")
            await sleep(600)


def said_when(last: datetime | None, now: datetime | None = None) -> str:
    if last is None:
        return ""
    now = now or datetime.now()
    day = {0: "today", 1: "yesterday"}.get((now.date() - last.date()).days, f"on {last.day} {last:%B}")
    return f"{day} at {last:%H:%M}"
