"""scripts/fetch_deps.py pins the Xray release that the tests and the
shipped builds are verified against, instead of following `latest`."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "fetch_deps.py"


@pytest.fixture
def deps():
    spec = importlib.util.spec_from_file_location("fetch_deps_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_xray_is_pinned_not_latest(deps, monkeypatch):
    monkeypatch.delenv("SUSHTUN_XRAY_VERSION", raising=False)
    url = deps.xray_url("Xray-linux-64.zip")
    assert "/latest/" not in url
    assert url == (f"https://github.com/XTLS/Xray-core/releases/download/"
                   f"{deps.XRAY_VERSION}/Xray-linux-64.zip")
    assert deps.XRAY_VERSION.startswith("v")


def test_version_can_be_overridden_to_try_a_newer_core(deps, monkeypatch):
    monkeypatch.setenv("SUSHTUN_XRAY_VERSION", "v99.1.2")
    assert deps.xray_url("a.zip").endswith("/download/v99.1.2/a.zip")


@pytest.mark.parametrize("bad", ["latest", "26.3.27", "v1.2", "v1.2.3/../x", "v1.2.3 ", ""])
def test_a_malformed_override_is_refused(deps, monkeypatch, bad):
    monkeypatch.setenv("SUSHTUN_XRAY_VERSION", bad)
    if bad == "":
        assert deps.xray_url("a.zip").endswith(f"/{deps.XRAY_VERSION}/a.zip")  # empty = unset
    else:
        with pytest.raises(SystemExit):
            deps.xray_url("a.zip")


def test_a_legacy_version_is_pinned_and_digest_pinned(deps):
    assert deps.LEGACY_XRAY_VERSION.startswith("v")
    for asset in deps.XRAY_ASSETS.values():
        assert (deps.LEGACY_XRAY_VERSION, asset) in deps.XRAY_SHA256
        assert (deps.XRAY_VERSION, asset) in deps.XRAY_SHA256


def test_a_digest_mismatch_raises_system_exit(deps, monkeypatch):
    # The real download path checks the zip bytes against the pinned SHA-256.
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xray", b"binary")
    monkeypatch.setattr(deps, "_get", lambda url: buf.getvalue())
    with pytest.raises(SystemExit) as excinfo:
        deps._fetch_xray("linux", "Xray-linux-64.zip", deps.XRAY_VERSION,
                         _tmp_target(monkeypatch))
    assert "SHA-256 mismatch" in str(excinfo.value)


def _tmp_target(monkeypatch):
    import tempfile
    from pathlib import Path
    target = Path(tempfile.mkdtemp(prefix="fetch-deps-")) / "xray"
    return target


def test_an_override_version_without_a_digest_is_skipped_with_a_notice(
        deps, monkeypatch, capsys):
    monkeypatch.setenv("SUSHTUN_XRAY_VERSION", "v99.1.2")
    target = _tmp_target(monkeypatch)
    # A fake zip: the digest check is skipped, extraction must still work.
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xray", b"binary")
    monkeypatch.setattr(deps, "_get", lambda url: buf.getvalue())
    deps._fetch_xray("linux", "Xray-linux-64.zip", "v99.1.2", target)
    assert target.read_bytes() == b"binary"
    assert "no pinned SHA-256" in capsys.readouterr().out


def test_a_pinned_version_without_a_digest_raises(deps, monkeypatch):
    # Someone bumps XRAY_VERSION and forgets the hash: the pin table must
    # not pass silently.
    monkeypatch.delenv("SUSHTUN_XRAY_VERSION", raising=False)
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xray", b"binary")
    monkeypatch.setattr(deps, "_get", lambda url: buf.getvalue())
    with pytest.raises(SystemExit) as excinfo:
        deps._fetch_xray("linux", "Xray-linux-64.zip", "v99.0.0",
                         _tmp_target(monkeypatch))
    assert "no pinned SHA-256" in str(excinfo.value)


def test_a_zip_without_a_binary_raises(deps, monkeypatch):
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", b"not a binary")
    # An override version: no digest check stands in the way of the
    # extraction failure this test is about.
    monkeypatch.setenv("SUSHTUN_XRAY_VERSION", "v99.1.2")
    monkeypatch.setattr(deps, "_get", lambda url: buf.getvalue())
    with pytest.raises(SystemExit) as excinfo:
        deps._fetch_xray("linux", "Xray-linux-64.zip", "v99.1.2",
                         _tmp_target(monkeypatch))
    assert "neither xray nor xray.exe" in str(excinfo.value)


def test_fetching_into_a_missing_directory_creates_it(deps, monkeypatch, tmp_path):
    # A clean checkout has no legacy/ directory: the fetcher must create it.
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xray", b"binary")
    tun = io.BytesIO()
    with zipfile.ZipFile(tun, "w") as zf:
        zf.writestr("tun2socks-darwin-arm64", b"tun")
    monkeypatch.setattr(deps, "ROOT", tmp_path)
    monkeypatch.delenv("SUSHTUN_XRAY_VERSION", raising=False)

    def fake_get(url):
        if "tun2socks" in url:
            return tun.getvalue()
        return buf.getvalue()

    monkeypatch.setattr(deps, "_get", fake_get)
    # Both pinned versions get their fake zip regardless of the digest:
    # stub the check out so the test is about the directory.
    monkeypatch.setattr(deps, "_check_digest", lambda version, asset, data: None)
    assert deps.main() == 0
    assert (tmp_path / "xray").read_bytes() == b"binary"
    assert (tmp_path / "legacy" / "xray").read_bytes() == b"binary"
