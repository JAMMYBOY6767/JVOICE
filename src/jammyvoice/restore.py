"""Put a backup back: on a new PC, or after something went wrong here. Quit Jarvis first.

  uv run python -m jammyvoice.restore              gets the newest one from the server (only if this PC has the key)
  uv run python -m jammyvoice.restore latest.enc   uses a file you copied from it

It asks for your recovery code. Anything it replaces is kept in data/before-restore-..."""

import sys
from pathlib import Path

from jammyvoice.core.backup import BackupError, put_back, unlock
from jammyvoice.core.serverdoctor import Doctor, DoctorError

ROOT = Path(__file__).resolve().parents[2]


def _fetch(root: Path) -> bytes:
    from jammyvoice.config.loader import load_config

    w = load_config(root / "config.yaml").server_watch
    if not (w.host and w.login):
        raise BackupError("this PC can't log in to your server. Copy latest.enc from it first (manual, page 18)")
    return Doctor(root, w.host, w.login).latest_backup()


def main(argv: list[str], root: Path = ROOT, ask=input, say=print) -> int:
    try:
        sealed = Path(argv[0]).read_bytes() if argv else _fetch(root)
        got = unlock(sealed, ask("Recovery code: "))
        say(f"This backup has {len(got)} files, with his settings, keys and memories.")
        if ask("Put them back now? Is Jarvis closed? (yes/no) ").strip().lower() not in ("y", "yes"):
            say("Nothing was changed.")
            return 1
        kept = put_back(root, got)
        if ask("Is this a different PC from the one that made the backup? (yes/no) ").strip().lower() in ("y", "yes"):
            from jammyvoice.config.edit import set_audio

            set_audio(root / "config.yaml", None, None)  # they name the old PC's mic and speakers
    except (DoctorError, OSError) as e:
        say(f"That didn't work: {getattr(e, 'message', None) or e}.")
        return 1
    say("Done. Start Jarvis." + (f" The old files are in {kept}." if kept else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
