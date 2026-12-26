"""macOS: give the elevated app the user's keyboard languages.

The app runs as root, and macOS offers each process the layouts of the account
it runs as. Root's list is its own (often English only), so inside the window
the language could not be switched, whatever the menu bar showed. Measured with
a small root window: stuck on root's first layout; with the user's list in
root's preferences it follows every switch. HOME makes no difference.

Must run before QApplication: a process reads the list once, when it starts.
"""
from __future__ import annotations

import logging
import os
import plistlib
import pwd
import stat
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from . import proc

logger = logging.getLogger(__name__)

DOMAIN = "com.apple.HIToolbox"
_KEYS = ("AppleEnabledInputSources", "AppleSelectedInputSources")
_MAX_BYTES = 1_000_000
_MAX_LAYOUTS = 50


def _layouts(value) -> list[tuple[str, int]]:
    """(name, id) of the plain keyboard layouts in one list of the user's file.

    Only layouts: they are data. An input method is a program, and the user's
    file must not name one for root."""
    found = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict) or item.get("InputSourceKind") != "Keyboard Layout":
            continue
        name, number = item.get("KeyboardLayout Name"), item.get("KeyboardLayout ID")
        if isinstance(name, str) and 0 < len(name) <= 100 and type(number) is int:
            found.append((name, number))
    return found[:_MAX_LAYOUTS]


def _read(path: Path) -> dict:
    # The path belongs to the user and this is root: no symlink, no pipe.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a regular file")
        data = plistlib.loads(f.read(_MAX_BYTES))
    return data if isinstance(data, dict) else {}


def _xml(name: str, number: int) -> str:
    return ("<dict><key>InputSourceKind</key><string>Keyboard Layout</string>"
            f"<key>KeyboardLayout ID</key><integer>{number}</integer>"
            f"<key>KeyboardLayout Name</key><string>{escape(name)}</string></dict>")


def adopt_users_layouts() -> bool:
    """Copy the user's layouts into root's preferences. True when written.
    Never raises: without them the app still works, in root's languages."""
    if sys.platform != "darwin" or os.geteuid() != 0:
        return False
    uid = os.environ.get("SUDO_UID", "")
    if not uid.isdigit() or int(uid) == 0:
        return False
    try:
        home = Path(pwd.getpwuid(int(uid)).pw_dir)
        prefs = _read(home / f"Library/Preferences/{DOMAIN}.plist")
        lists = {key: _layouts(prefs.get(key)) for key in _KEYS}
        if not lists[_KEYS[0]]:
            return False
        # HOME is the user's here; root must not write into their preferences.
        env = {"HOME": pwd.getpwuid(0).pw_dir}
        for key, layouts in lists.items():
            if layouts:
                done = proc.run(["/usr/bin/defaults", "write", DOMAIN, key, "-array",
                                 *(_xml(*layout) for layout in layouts)], env=env, timeout=5)
                if done.returncode != 0:
                    raise OSError("defaults refused the list")
        return True
    except Exception as exc:
        logger.warning("keyboard: the user's layouts could not be used: %s", exc)
        return False
