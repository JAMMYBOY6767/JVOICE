"""Add Jarvis to the Start menu and desktop (or take it off).

    uv run python scripts/install.py              add shortcuts
    uv run python scripts/install.py --uninstall  remove them (and start-with-Windows)
"""

import sys

from jammyvoice.ui.icon import write_ico
from jammyvoice.ui.shortcuts import ICON, locations, make_shortcut, remove


def main() -> int:
    where = locations()
    if "--uninstall" in sys.argv:
        for key, path in where.items():
            print(f"{'removed' if remove(path) else 'not there'}: {path}")
        return 0
    write_ico(ICON)
    for key in ("start_menu", "desktop"):
        print(f"added: {make_shortcut(where[key])}")
    print("\nDone. Open Jarvis from the Start menu or your desktop.")
    print('To start it when you sign in, right-click the dial by the clock and tick "Start with Windows".')
    return 0


if __name__ == "__main__":
    sys.exit(main())
