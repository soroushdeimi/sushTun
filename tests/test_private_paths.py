"""A crash must not cost the settings, and the directories stay private."""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import settings

KILL_SWITCH = {"killswitch": {"enabled": True}}


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


# -- settings.load(): a truncated file is not the end of the settings --------
def test_a_truncated_file_recovers_from_the_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    good = tmp_path / "settings.json.bak"
    _write(good, json.dumps(KILL_SWITCH))
    _write(tmp_path / "settings.json", '{"killswitch": {"enabled": tru')

    got = settings.load()

    assert got["killswitch"]["enabled"] is True
    assert (tmp_path / "settings.json.corrupt").exists()  # kept, not deleted
    assert not (tmp_path / "settings.json").exists()
    assert settings.load_problem() != ""


def test_both_corrupt_falls_back_to_the_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    _write(tmp_path / "settings.json.bak", "{also truncated")
    _write(tmp_path / "settings.json", '{"ping_target": "9.9.9.9"')

    got = settings.load()

    assert got == settings.DEFAULTS
    assert settings.load_problem() != ""


def test_a_missing_file_is_not_a_problem(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    assert settings.load() == settings.DEFAULTS
    assert settings.load_problem() == ""


def test_a_good_file_is_not_a_problem(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    _write(tmp_path / "settings.json", json.dumps(KILL_SWITCH))
    assert settings.load()["killswitch"]["enabled"] is True
    assert settings.load_problem() == ""


def test_a_json_list_is_corrupt_too(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    _write(tmp_path / "settings.json.bak", json.dumps(KILL_SWITCH))
    _write(tmp_path / "settings.json", "[]")
    assert settings.load()["killswitch"]["enabled"] is True
    assert (tmp_path / "settings.json.corrupt").exists()


def test_a_corrupt_rename_failure_still_falls_back(tmp_path, monkeypatch):
    # The rename can fail (a read-only directory, another process holding it);
    # the backup must still be used and load() must still report it.
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    _write(tmp_path / "settings.json.bak", json.dumps(KILL_SWITCH))
    _write(tmp_path / "settings.json", "{truncated")
    monkeypatch.setattr(os, "replace",
                        lambda *a: (_ for _ in ()).throw(OSError(13, "busy")))
    assert settings.load()["killswitch"]["enabled"] is True
    assert settings.load_problem() != ""


# -- settings.save(): the copy being replaced is kept ------------------------
def test_save_keeps_the_previous_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    settings.save({"ping_target": "1.1.1.1"})
    settings.save({"ping_target": "2.2.2.2"})
    assert json.loads((tmp_path / "settings.json.bak").read_text(encoding="utf-8")) == \
        {"ping_target": "1.1.1.1"}
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == \
        {"ping_target": "2.2.2.2"}


def test_the_first_save_writes_no_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    settings.save({"ping_target": "1.1.1.1"})
    assert not (tmp_path / "settings.json.bak").exists()


def test_a_corrupt_current_file_writes_no_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    _write(tmp_path / "settings.json", "{truncated")
    settings.save({"ping_target": "1.1.1.1"})
    assert not (tmp_path / "settings.json.bak").exists()


def test_saved_files_are_private(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.paths, "base_dir", lambda: tmp_path)
    settings.save({"ping_target": "1.1.1.1"})
    assert stat.S_IMODE((tmp_path / "settings.json").stat().st_mode) == 0o600


# -- paths.ensure_dirs() ------------------------------------------------------
@pytest.fixture
def installed_root(monkeypatch, tmp_path):
    """An installed POSIX copy running as root, the case the mode depends on."""
    monkeypatch.setattr(sys, "executable", str(tmp_path / "exe"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    (tmp_path / ".installed").touch()
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    paths._tightened = False
    yield tmp_path
    paths._tightened = False


def test_the_directories_are_private(installed_root):
    paths.ensure_dirs()
    assert stat.S_IMODE(paths.state_dir().stat().st_mode) == 0o711
    assert stat.S_IMODE(paths.profiles_dir().stat().st_mode) == 0o700


def test_the_instance_identity_stays_readable(installed_root):
    # The non-elevated launcher reads it before anything is elevated, so the
    # tightening pass must leave it alone; nothing else in state/ is readable.
    paths.ensure_dirs()  # creates state/
    identity = installed_root / "state" / "instance.json"
    identity.write_text("{}", encoding="utf-8")
    os.chmod(identity, 0o644)
    other = installed_root / "state" / "connected.flag"
    other.write_text("connected", encoding="utf-8")
    os.chmod(other, 0o644)

    paths._tightened = False
    paths.ensure_dirs()

    assert stat.S_IMODE(identity.stat().st_mode) == 0o644
    assert stat.S_IMODE(other.stat().st_mode) == 0o600


def test_an_existing_file_is_tightened_once(installed_root):
    (installed_root / "settings.json").write_text("{}", encoding="utf-8")
    os.chmod(installed_root / "settings.json", 0o644)
    (installed_root / "chains.json").write_text("[]", encoding="utf-8")
    os.chmod(installed_root / "chains.json", 0o644)
    (installed_root / "profiles").mkdir()
    profile = installed_root / "profiles" / "u.json"
    profile.write_text("{}", encoding="utf-8")
    os.chmod(profile, 0o644)

    # The pass runs once per process, so a later launch needs it re-armed to
    # see the file: that is the guarantee being checked, not an accident.
    paths._tightened = False
    paths.ensure_dirs()

    assert stat.S_IMODE((installed_root / "settings.json").stat().st_mode) == 0o600
    assert stat.S_IMODE((installed_root / "chains.json").stat().st_mode) == 0o600
    assert stat.S_IMODE(profile.stat().st_mode) == 0o600
    # Once per process: a later call leaves a widened file alone rather than
    # fighting whoever widened it.
    os.chmod(installed_root / "settings.json", 0o644)
    paths.ensure_dirs()
    assert stat.S_IMODE((installed_root / "settings.json").stat().st_mode) == 0o644


def test_a_symlink_is_not_chmodded(installed_root):
    (installed_root / "profiles").mkdir()
    link = installed_root / "profiles" / "u.json"
    link.symlink_to(installed_root / "elsewhere.json")
    paths.ensure_dirs()
    assert link.is_symlink()


def test_a_source_run_leaves_the_base_directory_alone(monkeypatch, tmp_path):
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    paths._tightened = False
    paths.ensure_dirs()
    # Not installed: no tightening pass, so a file left at 0644 stays there.
    loose = tmp_path / "settings.json"
    loose.write_text("{}", encoding="utf-8")
    os.chmod(loose, 0o644)
    paths.ensure_dirs()
    assert stat.S_IMODE(loose.stat().st_mode) == 0o644
    assert stat.S_IMODE(paths.state_dir().stat().st_mode) == 0o700
