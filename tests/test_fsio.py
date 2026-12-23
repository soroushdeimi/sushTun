"""core.fsio: one atomic write, one mode, no leftovers."""
from __future__ import annotations

import os
import stat

import pytest

from xrayui.core import fsio


def test_write_private_replaces_an_existing_file(tmp_path):
    target = tmp_path / "data.json"
    target.write_text("old", encoding="utf-8")
    fsio.write_private(target, "new")
    assert target.read_text(encoding="utf-8") == "new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data.json"]


def test_a_failed_replace_keeps_the_old_file_and_no_temp(tmp_path, monkeypatch):
    target = tmp_path / "data.json"
    target.write_text("old", encoding="utf-8")

    def deny(_src, _dst):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(fsio.os, "replace", deny)
    monkeypatch.setattr(fsio.time, "sleep", lambda _s: None)
    with pytest.raises(PermissionError):
        fsio.write_private(target, "new")

    assert target.read_text(encoding="utf-8") == "old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data.json"]


def test_the_mode_is_the_requested_one_even_with_umask_zero(tmp_path):
    old = os.umask(0)
    try:
        target = tmp_path / "secret.json"
        fsio.write_private(target, "{}")
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
        fsio.write_private(target, "{}", mode=0o640)
        assert stat.S_IMODE(target.stat().st_mode) == 0o640
    finally:
        os.umask(old)


def test_a_symlink_at_the_target_is_replaced_not_followed(tmp_path):
    real = tmp_path / "real.json"
    real.write_text("old", encoding="utf-8")
    link = tmp_path / "link.json"
    link.symlink_to(real)

    fsio.write_private(link, "new")

    # rename(2) replaces the link itself: the old target is untouched and the
    # new file is a regular one, not a write through the link.
    assert link.read_text(encoding="utf-8") == "new"
    assert real.read_text(encoding="utf-8") == "old"
    assert link.is_symlink() is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["link.json", "real.json"]


def test_windows_retries_a_rename_that_is_refused(tmp_path, monkeypatch):
    target = tmp_path / "data.json"
    real_replace = os.replace
    sleeps = []
    calls = []

    def refuse_twice(src, dst):
        calls.append((src, dst))
        if len(calls) < 3:
            raise PermissionError(13, "another process has it open")
        real_replace(src, dst)

    monkeypatch.setattr(fsio.os, "replace", refuse_twice)
    monkeypatch.setattr(fsio.time, "sleep", lambda s: sleeps.append(s))

    fsio.write_private(target, "new")

    assert target.read_text(encoding="utf-8") == "new"
    assert len(calls) == 3
    assert sleeps == [fsio._RETRY_DELAY, fsio._RETRY_DELAY]


def test_the_retry_gives_up_after_five_attempts(tmp_path, monkeypatch):
    target = tmp_path / "data.json"
    calls = []

    def always_refuse(src, dst):
        calls.append(src)
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(fsio.os, "replace", always_refuse)
    monkeypatch.setattr(fsio.time, "sleep", lambda _s: None)
    with pytest.raises(PermissionError):
        fsio.write_private(target, "new")

    assert len(calls) == 5
    assert sorted(p.name for p in tmp_path.iterdir()) == []


def test_make_private_dir_is_0700(tmp_path):
    nested = tmp_path / "a" / "b" / "state"
    fsio.make_private_dir(nested)
    assert stat.S_IMODE(nested.stat().st_mode) == 0o700
    # Only the directory asked for: the parents it created on the way are
    # whatever mkdir -p made them (umask), never rewritten underneath.
    assert stat.S_IMODE((tmp_path / "a").stat().st_mode) == 0o755


def test_make_private_dir_survives_a_directory_it_does_not_own(tmp_path, monkeypatch):
    nested = tmp_path / "state"
    nested.mkdir()

    def deny(_path, _mode):
        raise PermissionError(13, "not ours")

    monkeypatch.setattr(fsio.os, "chmod", deny)
    fsio.make_private_dir(nested)  # must not raise
    assert nested.is_dir()


def test_write_private_creates_a_missing_parent(tmp_path):
    target = tmp_path / "state" / "profile.json"
    fsio.write_private(target, "{}")
    assert target.read_text(encoding="utf-8") == "{}"


def test_write_private_takes_bytes(tmp_path):
    # A backup member is bytes: a non-UTF-8 payload must survive the write.
    target = tmp_path / "member.bin"
    payload = b"\xff\xfe\x00binary"
    fsio.write_private(target, payload)
    assert target.read_bytes() == payload
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_bytes_and_text_write_the_same_file(tmp_path):
    for value in (b"same", "same"):
        target = tmp_path / f"same-{type(value).__name__}.txt"
        fsio.write_private(target, value)
        assert target.read_bytes() == b"same"


def test_write_private_leaves_the_content_byte_identical(tmp_path):
    target = tmp_path / "config.json"
    text = '{"a": 1, "fa": "فارسی"}\n'
    fsio.write_private(target, text)
    assert target.read_bytes() == text.encode("utf-8")
