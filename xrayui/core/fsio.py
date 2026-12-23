"""Private, atomic writes for the files this app keeps on disk.

Two problems every write here used to share: an in-place write truncates the
old file first, so a crash or a full disk leaves a half-written file behind
(the loader then falls back to defaults and the protection that was on turns
off), and a plain write lands 0644 in a 0755 directory, which on macOS lets
every local user read the server credentials. Both are fixed the same way:
mkstemp in the destination directory (already 0600), write, fsync, chmod, then
os.replace -- so the destination is either the old bytes or the new ones, never
neither, and never at a wider mode than asked for.
"""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

# A rename can fail on Windows while another process still holds the old file
# open for a moment; wait a bounded time and try again.
_RETRIES = 5
_RETRY_DELAY = 0.05


def write_private(path: Path | str, data: str | bytes, *, mode: int = 0o600) -> None:
    """Write `data` (text as UTF-8, or bytes as they are) to `path`, mode
    `mode`, atomically.

    Bytes are accepted so a caller holding bytes -- a backup member, say --
    cannot fail on a decode halfway through."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent))
    binary = isinstance(data, bytes)
    try:
        mode_str = "wb" if binary else "w"
        kwargs = {} if binary else {"encoding": "utf-8"}
        with os.fdopen(fd, mode_str, **kwargs) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass  # Windows has no usable chmod on a just-created file
        _replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _replace(tmp: str, dest: str) -> None:
    """os.replace with a bounded retry: Windows holds the old file open."""
    for attempt in range(_RETRIES):
        try:
            os.replace(tmp, dest)
            return
        except PermissionError:
            if attempt == _RETRIES - 1:
                raise
            time.sleep(_RETRY_DELAY)


def make_private_dir(path: Path | str) -> None:
    """mkdir -p `path`, then 0700 on POSIX: nobody else may look inside.

    An OSError on the chmod is ignored when the directory is not ours to
    change (it already existed under another owner)."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
