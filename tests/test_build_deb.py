"""build_deb.py: the glibc floor comes from the bundle, not the build machine."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("build_deb_under_test",
                                                  ROOT / "scripts" / "build_deb.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fake_elf(root: Path, name: str, versions: list[str]) -> Path:
    """A file that looks like an ELF: the magic bytes plus GLIBC_2.NN strings."""
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x7fELF" + b"\0".join(v.encode() for v in versions) + b"\0")
    return path


def test_glibc_floor_takes_the_highest_version_in_the_bundle(tmp_path):
    deb = _load()
    _fake_elf(tmp_path, "libQt6Core.so", ["GLIBC_2.2.5", "GLIBC_2.3.4", "GLIBC_2.4"])
    _fake_elf(tmp_path, "sushtun", ["GLIBC_2.2.5", "GLIBC_2.35", "GLIBC_2.38"])
    assert deb.glibc_floor(tmp_path) == "2.38"


def test_glibc_floor_compares_as_numbers_not_strings(tmp_path):
    deb = _load()
    # 2.4 < 2.35 as numbers; a string compare would pick "2.4".
    _fake_elf(tmp_path, "libfoo.so", ["GLIBC_2.4", "GLIBC_2.35"])
    assert deb.glibc_floor(tmp_path) == "2.35"


def test_glibc_floor_is_floored_at_2_31(tmp_path):
    deb = _load()
    _fake_elf(tmp_path, "libfoo.so", ["GLIBC_2.2.5", "GLIBC_2.17"])
    assert deb.glibc_floor(tmp_path) == "2.31"


def test_glibc_floor_ignores_non_elf_files(tmp_path):
    deb = _load()
    (tmp_path / "notes.txt").write_bytes(b"GLIBC_2.99 with no ELF magic")
    _fake_elf(tmp_path, "libfoo.so", ["GLIBC_2.30"])
    assert deb.glibc_floor(tmp_path) == "2.31"


def test_glibc_floor_of_an_empty_bundle_is_the_floor(tmp_path):
    deb = _load()
    assert deb.glibc_floor(tmp_path) == "2.31"


def test_glibc_floor_skips_symlinks(tmp_path):
    deb = _load()
    _fake_elf(tmp_path, "real.so", ["GLIBC_2.36"])
    (tmp_path / "link.so").symlink_to(tmp_path / "real.so")
    assert deb.glibc_floor(tmp_path) == "2.36"


def test_control_carries_the_bundle_floor(tmp_path):
    deb = _load()
    bundle = tmp_path / "bundle"
    _fake_elf(bundle / "sushtun", "sushtun", ["GLIBC_2.34"])
    control = deb._control("1.2.3", "amd64", 42, bundle)
    assert "Depends: libc6 (>= 2.34)" in control
    assert "Architecture: amd64" in control
    assert "Version: 1.2.3" in control
