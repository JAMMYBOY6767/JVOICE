"""The config.yaml as committed: the shipped permission levels. The working copy is the user's
own (they can change permissions in the app), so safety tests must not read it."""

import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).parents[1]


def _shipped() -> Path:
    try:
        text = subprocess.run(["git", "show", "HEAD:config.yaml"], cwd=REPO, capture_output=True,
                              check=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return REPO / "config.yaml"  # no git: the working copy is all there is
    path = Path(tempfile.mkdtemp(prefix="jv-shipped-")) / "config.yaml"
    path.write_bytes(text)
    return path


SHIPPED_CONFIG = _shipped()
