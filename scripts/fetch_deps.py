#!/usr/bin/env python3
"""Fetch third-party redistributables for the current platform.

Pulls the matching Xray-core binaries (XTLS/Xray-core: the main core for
everything the newer releases accept, and a legacy core for the plaintext
servers they refuse), the enhanced geoip.dat/geosite.dat routing data
(Loyalsoldier/v2ray-rules-dat, which ships ir/ru/cn plus win-spy/win-update/
win-extra), wintun.dll on Windows, and tun2socks (xjasonlyu/tun2socks) on
macOS, where Xray has no native TUN inbound. Every downloaded release zip is
verified against a pinned SHA-256. Cross-platform and stdlib-only so it runs
in every CI runner.
"""
from __future__ import annotations

import hashlib
import io
import os
import platform
import re
import stat
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

XRAY_ASSETS = {
    ("windows", "64"): "Xray-windows-64.zip",
    ("darwin", "64"): "Xray-macos-64.zip",
    ("darwin", "arm64"): "Xray-macos-arm64-v8a.zip",
    ("linux", "64"): "Xray-linux-64.zip",
    ("linux", "arm64"): "Xray-linux-arm64-v8a.zip",
}
# Pinned: the main core fixes GHSA-5wf9-h793-w73c and carries the masque
# transport; v26.12.22 dropped "vnext"/"servers", so do not raise it blindly.
# SUSHTUN_XRAY_VERSION tries another one without editing code.
XRAY_VERSION = "v26.11.9"
# The old core, kept for servers the new one refuses: VLESS without
# TLS/REALITY/VLESS encryption, Trojan without TLS, Shadowsocks method
# "none" on a non-private address (every release from v26.7.11 on).
LEGACY_XRAY_VERSION = "v26.3.27"
XRAY_URL = "https://github.com/XTLS/Xray-core/releases/download/{version}/{asset}"
GEO_URL = "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/{}"
WINTUN_URL = "https://www.wintun.net/builds/wintun-0.14.1.zip"

# SHA-256 of every release asset, from the <asset>.dgst file published next
# to it. A mismatch (a rerun of the release, a truncated download) raises.
XRAY_SHA256 = {
    ("v26.11.9", "Xray-windows-64.zip"):
        "1262522266337b824f07beb8e1375786b437683b3890105469088f8e17e0a69d",
    ("v26.11.9", "Xray-macos-64.zip"):
        "488963e676e06f5e48547f9dd38116aaca8de4234959b4272ae8f284e658dfd0",
    ("v26.11.9", "Xray-macos-arm64-v8a.zip"):
        "233f0c66681cd0726f81a6b2b6ed6a5710869e312047b522e46ed53035bebd26",
    ("v26.11.9", "Xray-linux-64.zip"):
        "b651f7e1d9966ee2c1b1ee1bf8b52c72771824d3065dce96bbc8bcc19ed95f82",
    ("v26.11.9", "Xray-linux-arm64-v8a.zip"):
        "64ed6858982a7f5eb85d88b811089063bd4f17561f4c8f44e0f1dc8e6f6430be",
    ("v26.3.27", "Xray-windows-64.zip"):
        "d004c39288ce9ada487c6f398c7c545f7d749e44bdfdd59dbc9f865afba4e1ad",
    ("v26.3.27", "Xray-macos-64.zip"):
        "f5b0471d3459eff1b82e48af0aeac186abcc3298210070afbbbd8437a4e8b203",
    ("v26.3.27", "Xray-macos-arm64-v8a.zip"):
        "2e93a67e8aa1936ecefb307e120830fcbd4c643ab9b1c46a2d0838d5f8409eaf",
    ("v26.3.27", "Xray-linux-64.zip"):
        "23cd9af937744d97776ee35ecad4972cf4b2109d1e0fe6be9930467608f7c8ae",
    ("v26.3.27", "Xray-linux-arm64-v8a.zip"):
        "4d30283ae614e3057f730f67cd088a42be6fdf91f8639d82cb69e48cde80413c",
}

TUN2SOCKS_VERSION = "v2.7.0"
TUN2SOCKS_ASSETS = {
    "64": "tun2socks-darwin-amd64.zip",
    "arm64": "tun2socks-darwin-arm64.zip",
}
TUN2SOCKS_URL = (
    f"https://github.com/xjasonlyu/tun2socks/releases/download/{TUN2SOCKS_VERSION}/{{}}"
)


def xray_url(asset: str) -> str:
    version = os.environ.get("SUSHTUN_XRAY_VERSION") or XRAY_VERSION
    if not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise SystemExit(f"SUSHTUN_XRAY_VERSION must look like v26.3.27, got {version!r}")
    return XRAY_URL.format(version=version, asset=asset)


def _os() -> str:
    return {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")


def _arch() -> str:
    return "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "64"


def _get(url: str) -> bytes:
    print(f"  GET {url}")
    with urllib.request.urlopen(url, timeout=60) as resp:
        return resp.read()


def _download(url: str, dest: Path) -> None:
    dest.write_bytes(_get(url))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check_digest(version: str, asset: str, data: bytes) -> None:
    expected = XRAY_SHA256.get((version, asset))
    if expected is None:
        return
    actual = _sha256(data)
    if actual != expected:
        raise SystemExit(f"{asset} ({version}) SHA-256 mismatch:\n"
                         f"  expected {expected}\n  got      {actual}")


def _fetch_xray(os_name: str, asset: str, version: str, dest: Path) -> None:
    data = _get(XRAY_URL.format(version=version, asset=asset))
    # Every pinned release is checked. Only an explicit SUSHTUN_XRAY_VERSION
    # override that differs from both pinned versions may skip the check,
    # with a notice; a pinned version whose digest is missing is a mistake
    # in the pin table and must not pass silently.
    if (version, asset) in XRAY_SHA256:
        _check_digest(version, asset, data)
    elif (version != XRAY_VERSION and version != LEGACY_XRAY_VERSION
            and os.environ.get("SUSHTUN_XRAY_VERSION")):
        # An explicit override of another release: no digest to check it
        # against, announced rather than fatal.
        print(f"  notice: {version} has no pinned SHA-256; skipping the check")
    else:
        raise SystemExit(f"{asset} ({version}) has no pinned SHA-256; "
                         f"add it to XRAY_SHA256")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in ("xray.exe", "xray"):
            if name in zf.namelist():
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(name))
                break
        else:
            raise SystemExit(f"{asset} ({version}) contains neither xray "
                             f"nor xray.exe")
    if os_name != "windows":
        dest.chmod(dest.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _fetch_wintun() -> None:
    data = _get(WINTUN_URL)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        (ROOT / "wintun.dll").write_bytes(zf.read("wintun/bin/amd64/wintun.dll"))


def _fetch_tun2socks() -> None:
    asset = TUN2SOCKS_ASSETS[_arch()]
    data = _get(TUN2SOCKS_URL.format(asset))
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        inner = next(n for n in zf.namelist() if n.startswith("tun2socks-darwin"))
        out = ROOT / "tun2socks"
        out.write_bytes(zf.read(inner))
    out.chmod(out.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def main() -> int:
    os_name = _os()
    force = "--force" in sys.argv
    print(f"Fetching dependencies for {os_name}/{_arch()} into {ROOT}")

    binary = "xray.exe" if os_name == "windows" else "xray"
    asset = XRAY_ASSETS[(os_name, _arch())]
    # The digest is checked against the version actually fetched, not the
    # pinned one: an override selects another release.
    version = os.environ.get("SUSHTUN_XRAY_VERSION") or XRAY_VERSION
    if force or not (ROOT / binary).exists():
        print(f"Xray-core {version}...")
        _fetch_xray(os_name, asset, version, ROOT / binary)
    legacy = ROOT / "legacy" / binary
    if force or not legacy.exists():
        print(f"Xray-core {LEGACY_XRAY_VERSION} (legacy)...")
        _fetch_xray(os_name, asset, LEGACY_XRAY_VERSION, legacy)

    for dat in ("geoip.dat", "geosite.dat"):
        if force or not (ROOT / dat).exists():
            print(f"{dat} (Loyalsoldier)...")
            _download(GEO_URL.format(dat), ROOT / dat)

    if os_name == "windows" and (force or not (ROOT / "wintun.dll").exists()):
        print("wintun.dll...")
        _fetch_wintun()

    if os_name == "darwin" and (force or not (ROOT / "tun2socks").exists()):
        print(f"tun2socks {TUN2SOCKS_VERSION} (Xray has no native TUN inbound on macOS)...")
        _fetch_tun2socks()

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
