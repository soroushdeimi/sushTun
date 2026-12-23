"""The suite-wide fixture: data paths follow a patched base_dir(), resources do not."""
from __future__ import annotations

from pathlib import Path

from xrayui import paths
from xrayui.core import settings

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_a_patched_base_dir_moves_the_data_paths(tmp_path, monkeypatch):
    # What a test patching base_dir() itself relies on: every data path it
    # then writes follows its own directory, never the repo's.
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    assert paths.profiles_dir() == tmp_path / "profiles"
    assert paths.state_dir() == tmp_path / "state"
    assert paths.runtime_config() == tmp_path / "config.runtime.json"
    assert paths.log_file() == tmp_path / "xray.log"


def test_the_repo_resources_are_still_found(tmp_path, monkeypatch):
    # ...while the resources still come from the checkout: the fixture never
    # redirects resource_dir(), so the override lookup inside config_template()
    # falls through to the bundled file in the repo.
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    assert paths.resource_dir() == REPO_ROOT
    assert paths.config_template() == REPO_ROOT / "config.template.json"
    assert paths.flags_dir().is_dir()


def test_settings_goes_to_the_tmp_dir_too(tmp_path, monkeypatch):
    # settings._path is what the fixture patches, so a load/save in any test
    # cannot touch the repo's own settings.json.
    assert settings._path() == tmp_path / "settings.json"
    settings.save({"tour_seen": True})
    assert (tmp_path / "settings.json").exists()
    assert not (REPO_ROOT / "settings.json").exists()


def test_an_untouched_base_dir_goes_to_the_tmp_dir_too(tmp_path):
    # The case the old fixture got wrong: a test that patches nothing would
    # have written into the repo. Nothing here patches base_dir(), so every
    # data path must be this test's own tmp dir.
    assert paths.base_dir() == REPO_ROOT
    assert paths.profiles_dir() == tmp_path / "profiles"
    assert paths.state_dir() == tmp_path / "state"
    assert paths.runtime_config() == tmp_path / "config.runtime.json"
    assert paths.log_file() == tmp_path / "xray.log"
    assert settings._path() == tmp_path / "settings.json"
