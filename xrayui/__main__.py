from __future__ import annotations

import sys

# Absolute imports: when frozen, this module is executed as __main__ with no
# package context, so relative imports (from . import ...) would fail.
from xrayui import elevate, paths
from xrayui.core.bootrestore import is_restore_argv


def main() -> int:
    # Before anything touches Qt: an elevated relaunch carries the user's
    # display in these arguments, and a relaunch of our own must not repeat them.
    sys.argv = elevate.apply_session_env(sys.argv)
    elevate.prefer_wayland()
    argv = sys.argv
    if "--self-check" in argv:
        return _self_check()
    if is_restore_argv(argv):
        return _restore_stale_main()
    if "--ai-lock-apply" in argv:
        return _ai_lock_apply_main()
    if "--ai-lock-off" in argv:
        return _ai_lock_off_main()
    autostart = "--autostart" in argv
    # Checked before elevating, so a second launch neither asks for the
    # password again nor starts a copy that would fight over the tunnel.
    from xrayui.ui.single_instance import hand_over
    if hand_over(show=not autostart):
        return 0
    if not elevate.is_admin() and elevate.relaunch_as_admin():
        return 0  # elevated instance takes over
    paths.ensure_dirs()
    if sys.platform == "darwin":
        from xrayui.core import mac_keyboard
        mac_keyboard.adopt_users_layouts()
    from xrayui.ui.app import run
    return run(argv, elevated=elevate.is_admin(), autostart=autostart)


def _self_check() -> int:
    """Headless proof the installed bundle is whole: Qt loads, and both Xray
    cores run. No files written, no network touched."""
    import os
    import subprocess

    from . import __version__

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication
    except Exception as exc:
        # Not only ImportError: a missing shared library raises something
        # else, and the check must report a reason, not a traceback.
        print(f"self-check: PySide6 did not load: {exc}", file=sys.stderr)
        return 1
    # A QApplication already exists in a test process; only create one here.
    if QApplication.instance() is None:
        QApplication([]).quit()
    for name, path in (("xray", paths.xray_exe()),
                       ("legacy xray", paths.legacy_xray_exe())):
        if not path.exists():
            print(f"self-check: {name} not found at {path}", file=sys.stderr)
            return 1
        try:
            result = subprocess.run([str(path), "version"], capture_output=True,
                                    text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"self-check: {name} did not run: {exc}", file=sys.stderr)
            return 1
        if result.returncode != 0:
            print(f"self-check: {name} exited {result.returncode}: "
                  f"{(result.stderr or result.stdout).strip()}", file=sys.stderr)
            return 1
    print(f"sushTun {__version__} OK")
    return 0


def _restore_stale_main() -> int:
    """Headless: undo leftover DNS/routes after a crash or power-off. No UI."""
    if not elevate.is_admin() and elevate.relaunch_as_admin():
        return 0
    paths.ensure_dirs()
    from xrayui.core.connection import recover_stale

    def log(msg: str) -> None:
        try:
            with paths.log_file().open("a", encoding="utf-8") as f:
                f.write(f"[restore-stale] {msg}\n")
        except OSError:
            pass

    recover_stale(on_step=log)
    return 0


def _ai_lock_apply_main() -> int:
    """Headless: re-apply the saved AI lock state at boot. No UI."""
    if not elevate.is_admin() and elevate.relaunch_as_admin():
        return 0
    paths.ensure_dirs()
    from xrayui.core import ai_lock

    def log(msg: str) -> None:
        try:
            with paths.log_file().open("a", encoding="utf-8") as f:
                f.write(f"[ai-lock] {msg}\n")
        except OSError:
            pass

    try:
        ai_lock.apply_saved()
    except Exception as exc:
        log(f"apply failed: {exc}")
    return 0


def _ai_lock_off_main() -> int:
    """Headless: turn the AI lock off (uninstaller). No UI."""
    if not elevate.is_admin() and elevate.relaunch_as_admin():
        return 0
    paths.ensure_dirs()
    from xrayui.core import ai_lock

    def log(msg: str) -> None:
        try:
            with paths.log_file().open("a", encoding="utf-8") as f:
                f.write(f"[ai-lock] {msg}\n")
        except OSError:
            pass

    try:
        warnings = ai_lock.disable()
    except Exception as exc:
        log(f"off failed: {exc}")
        return 0
    for warning in warnings:
        log(f"warning: {warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
