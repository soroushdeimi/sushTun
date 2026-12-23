"""The root helper writes its log where a local user cannot plant a symlink."""
from __future__ import annotations

import os

import pytest

from xrayui.core import macos_helper as h

if not hasattr(os, "O_NOFOLLOW"):
    pytest.skip("O_NOFOLLOW is POSIX only", allow_module_level=True)


class FakeOs:
    """The real os module with only `open` recorded and answerable."""

    def __init__(self, fail_on=()):
        self.calls = []
        self.fail_on = set(fail_on)

    def __getattr__(self, name):
        return getattr(os, name)

    def open(self, path, flags, mode=0o666):
        self.calls.append((path, flags, mode))
        if path in self.fail_on:
            raise OSError(13, "Permission denied")
        return 100 + len(self.calls)

    def close(self, fd):
        self.calls.append(("close", fd, None))


def _spawn(monkeypatch, fake_os):
    monkeypatch.setattr(h, "os", fake_os)
    monkeypatch.setattr(h.subprocess, "Popen",
                        lambda cmd, **kw: h.subprocess.CompletedProcess(cmd, 0))
    h._spawn(["/bin/true"])


def _opened(fake):
    """Every open the spawn made, as (path, flags)."""
    return [(p, f) for p, f, _m in fake.calls if p != "close"]


def _modes(fake):
    return [(p, f, m) for p, f, m in fake.calls if p != "close"]


def test_the_log_is_not_under_tmp(monkeypatch):
    fake = FakeOs()
    _spawn(monkeypatch, fake)
    assert all(not str(p).startswith("/tmp") for p, _f in _opened(fake))


def test_the_log_is_the_helper_log_with_nofollow(monkeypatch):
    fake = FakeOs()
    _spawn(monkeypatch, fake)
    assert (h.HELPER_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW) \
        in _opened(fake)
    assert (h.HELPER_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW,
            0o600) in _modes(fake)


def test_an_unopenable_log_falls_back_to_devnull(monkeypatch):
    fake = FakeOs(fail_on={h.HELPER_LOG})
    _spawn(monkeypatch, fake)
    # The child still starts: a log nobody can open must not stop a launch.
    assert (os.devnull, os.O_WRONLY) in _opened(fake)


def test_a_planted_symlink_is_refused_rather_than_followed(monkeypatch):
    # /var/log/sushtun-helper.log planted by a local user: O_NOFOLLOW refuses
    # it (ELOOP), and the launch still happens with the log thrown away.
    class Planted(FakeOs):
        def open(self, path, flags, mode=0o666):
            if path == h.HELPER_LOG:
                self.calls.append((path, flags, mode))
                raise OSError(40, "Too many levels of symbolic links")
            return super().open(path, flags, mode)

    fake = Planted()
    _spawn(monkeypatch, fake)
    assert (os.devnull, os.O_WRONLY) in _opened(fake)


def test_the_helper_log_lives_outside_tmp():
    assert h.HELPER_LOG == "/var/log/sushtun-helper.log"
    assert not h.HELPER_LOG.startswith("/tmp")
