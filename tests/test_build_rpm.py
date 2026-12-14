"""The .rpm file list and spec come from the same staged tree as the .deb."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("build_rpm", ROOT / "scripts" / "build_rpm.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_files_section_owns_the_install_dir_and_lists_loose_files_only(tmp_path):
    rpm = _load()
    (tmp_path / "opt/sushtun/sub dir").mkdir(parents=True)
    (tmp_path / "opt/sushtun/sub dir/Lorem ipsum 100%.txt").write_text("x")
    (tmp_path / "usr/bin").mkdir(parents=True)
    (tmp_path / "usr/bin/sushtun").symlink_to("/opt/sushtun/sushtun")
    lines = rpm.files_section(tmp_path).splitlines()
    assert lines == ['"/opt/sushtun"', '"/usr/bin/sushtun"']


def test_spec_carries_version_and_cleans_the_polkit_rule_only_on_removal(tmp_path):
    rpm = _load()
    (tmp_path / "opt").mkdir()
    text = rpm.spec_text(tmp_path, "1.2.3")
    assert "Version:        1.2.3" in text
    assert "@" not in text.replace("soroushdeimi@", "")
    assert '[ "$1" = 0 ]' in text
    assert '"/opt/sushtun"' in text


def test_spec_turns_the_ai_lock_off_only_on_real_removal(tmp_path):
    """$1 = 0 is the only removal; an upgrade passes $1 = 1 and must not
    touch the AI lock. prerm-equivalent (%preun) runs while the exe still
    exists, so the app can lift its own rules."""
    rpm = _load()
    (tmp_path / "opt").mkdir()
    text = rpm.spec_text(tmp_path, "1.2.3")
    assert "%preun" in text
    preun = text.split("%preun", 1)[1].split("%postun", 1)[0]
    assert '[ -x /opt/sushtun/sushtun ] && /opt/sushtun/sushtun --ai-lock-off || true' in preun
    assert 'if [ "$1" = 0 ]; then' in preun
    # %preun sits before %postun, which sits before the file list: rpm runs
    # preun before deleting the old files.
    assert text.index("%preun") < text.index("%postun")
