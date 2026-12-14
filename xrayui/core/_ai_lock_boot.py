"""Boot persistence for the AI lock: re-apply the rules after a reboot.

enable() installs this, disable() removes it. macOS gets a LaunchDaemon and
Linux a systemd oneshot unit; both run the app with --ai-lock-apply. Windows
needs nothing: its advfirewall rules persist across reboots.
"""
from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path

from . import bootrestore, proc

UNIT_PATH = Path("/etc/systemd/system/sushtun-ai-lock.service")
PLIST_PATH = Path("/Library/LaunchDaemons/com.soroushdeimi.sushtun.ailock.plist")


def _argv() -> list[str]:
    # The app's own boot program, but with the AI lock apply flag.
    argv = bootrestore._mac_program()
    return [*argv[:-1], "--ai-lock-apply"]


def _write(path: Path, data: bytes) -> None:
    if path.is_symlink():
        raise RuntimeError(f"refusing to write through a symlink at {path}")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.chmod(0o644)  # systemd and launchd ignore a unit others can write
    os.replace(tmp, path)


def install() -> None:
    if sys.platform == "win32":
        return  # advfirewall rules already persist
    if sys.platform == "darwin":
        _write(PLIST_PATH, plistlib.dumps({
            "Label": "com.soroushdeimi.sushtun.ailock",
            "ProgramArguments": _argv(),
            "RunAtLoad": True,
        }))
        return
    argv = " ".join(f'"{item}"' for item in _argv())
    _write(UNIT_PATH, f"""[Unit]
Description=sushTun AI lock
Before=network-pre.target
Wants=network-pre.target

[Service]
Type=oneshot
ExecStart={argv}

[Install]
WantedBy=multi-user.target
""".encode())
    result = proc.run(["systemctl", "enable", UNIT_PATH.name], timeout=10)
    if result.returncode != 0:
        raise RuntimeError(f"systemctl enable failed: {result.stderr.strip()}")


def uninstall() -> None:
    if sys.platform == "win32":
        return
    if sys.platform == "darwin":
        PLIST_PATH.unlink(missing_ok=True)
        return
    if UNIT_PATH.exists():
        proc.run(["systemctl", "disable", UNIT_PATH.name], timeout=10)
        UNIT_PATH.unlink()
