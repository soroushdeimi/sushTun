"""Portable path resolution for both frozen (PyInstaller) and source runs."""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Both installers -- the .deb and the Windows setup -- drop this marker next
# to the executable they install. Neither /opt nor Program Files is a place to
# write settings, so installed builds keep their data in a system directory
# instead (the app runs elevated; profiles hold credentials).
INSTALLED_MARKER = ".installed"
INSTALLED_DATA_DIR = Path("/var/lib/sushtun")
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def installed() -> bool:
    return _frozen() and (Path(sys.executable).resolve().parent / INSTALLED_MARKER).exists()


def _installed_data_dir() -> Path:
    if IS_WIN:
        # C:\ProgramData\sushTun: machine-wide, like the install itself, and
        # writable by the elevated process. %PROGRAMDATA% is set on every
        # supported Windows, but fall back rather than crash if it is not.
        root = os.environ.get("PROGRAMDATA") or os.environ.get("ALLUSERSPROFILE")
        return Path(root) / "sushTun" if root else Path.home() / "sushTun"
    if IS_MAC:
        # The .app: writing next to the executable would put settings inside
        # the bundle, which breaks its code signature and is not writable in
        # /Applications anyway. Application Support is where this belongs.
        if os.geteuid() == 0:
            return Path("/Library/Application Support/sushTun")
        return Path.home() / "Library" / "Application Support" / "sushTun"
    if os.geteuid() == 0:
        return INSTALLED_DATA_DIR
    # A refused password prompt still opens an unelevated window; give it
    # somewhere it may write instead of crashing on /var/lib.
    xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(xdg) / "sushtun"


def base_dir() -> Path:
    # Writable, persistent location: next to the exe, or the project root in dev.
    if installed():
        return _installed_data_dir()
    if _frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    # Read-only bundled assets: _MEIPASS when frozen, project root otherwise.
    if _frozen():
        return Path(getattr(sys, "_MEIPASS", base_dir()))
    return _source_root()


def _source_root() -> Path:
    # Where this checkout lives. In a source run that is base_dir() itself;
    # pinned here so the resources stay findable whatever base_dir() is.
    return Path(__file__).resolve().parent.parent


def _first_existing(name: str) -> Path:
    for root in (resource_dir(), base_dir()):
        p = root / name
        if p.exists():
            return p
    return base_dir() / name


def font_file(name: str) -> Path:
    """A bundled font face; assets/fonts next to the exe or in the source tree."""
    return _first_existing(str(Path("assets") / "fonts" / name))


def flags_dir() -> Path:
    """Bundled country flags and names; assets/flags."""
    bundled = _first_existing(str(Path("assets") / "flags"))
    if bundled.exists():
        return bundled
    return Path(__file__).resolve().parent.parent / "assets" / "flags"


def xray_exe() -> Path:
    return _first_existing("xray.exe" if sys.platform == "win32" else "xray")


def legacy_xray_exe() -> Path:
    # The old core, kept for servers the new one refuses (plaintext VLESS/Trojan,
    # Shadowsocks method "none"); same resolution order as _first_existing.
    name = "xray.exe" if sys.platform == "win32" else "xray"
    return _first_existing(str(Path("legacy") / name))


def tun2socks_bin() -> Path:
    # macOS only: Xray has no native TUN inbound there, so tun2socks bridges
    # its SOCKS inbound to a real TUN device.
    return _first_existing("tun2socks")


def config_template() -> Path:
    """The Xray config template.

    A copy placed next to the exe wins over the bundled one, so config can be
    changed in the field without a rebuild-and-release cycle. In a source run
    the two directories are the same and this is a no-op.
    """
    override = base_dir() / "config.template.json"
    if override.exists():
        return override
    return _first_existing("config.template.json")


def geo_dir() -> Path:
    """Where geo.update() puts an updated geoip.dat/geosite.dat."""
    return base_dir() / "geo"


def asset_dir() -> Path:
    """Directory holding geoip.dat / geosite.dat (XRAY_LOCATION_ASSET).

    An updated pair in geo_dir() wins over the bundled one -- checked as a
    pair, since XRAY_LOCATION_ASSET is one directory for both files, and a
    partial geo/ (an interrupted update) must not shadow a working bundled
    geosite.dat with a missing geoip.dat or vice versa.
    """
    updated = geo_dir()
    if (updated / "geoip.dat").exists() and (updated / "geosite.dat").exists():
        return updated
    return _first_existing("geoip.dat").parent


def icon_png() -> Path:
    return _first_existing("assets/icon.png")


def icon_ico() -> Path:
    return _first_existing("assets/icon.ico")


def runtime_config() -> Path:
    return base_dir() / "config.runtime.json"


def log_file() -> Path:
    return base_dir() / "xray.log"


def state_dir() -> Path:
    return base_dir() / "state"


def profiles_dir() -> Path:
    return base_dir() / "profiles"


# The one file in state/ an unprivileged process has to read: ui/single_instance.
# running_instance() reads the identity the running copy advertised, from a
# launch that has not elevated yet -- before it is root, and before any window.
_IDENTITY = "state/instance.json"

# Set by _tighten_installed once it has run: an installed copy is tightened
# once per process, not on every connect.
_tightened = False


def ensure_dirs() -> None:
    base = base_dir()
    # An installed POSIX copy runs as root in a directory every local user can
    # reach: 0711, not 0700, so the instance identity below stays reachable.
    # It is the only file left readable; everything else is 0600.
    traverse = installed() and not IS_WIN and os.geteuid() == 0
    _mkdir_private(base / "state", 0o711 if traverse else 0o700)
    _mkdir_private(base / "profiles", 0o700)
    if traverse:
        _tighten_installed(base)
    else:
        # A source or portable run: only the identity is public, and only once
        # the running copy has written one.
        _chmod(base / _IDENTITY, 0o644)


def _mkdir_private(path: Path, mode: int) -> None:
    """mkdir -p `path`, then `mode` on POSIX. The chmod is ignored when the
    directory is not ours to change (it already existed under another owner)."""
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _chmod(path: Path, mode: int) -> None:
    """chmod `path` if it is a real file of ours, skipping a symlink (whose
    own mode says nothing) and never failing the caller."""
    try:
        if os.path.islink(path) or not path.is_file():
            return
        os.chmod(path, mode)
    except OSError:
        pass


def _tighten_installed(base: Path) -> None:
    """Once per process: everything an installed copy keeps gets 0600.

    Credentials live here (profiles/*.json, settings.json) and the copy runs as
    root, so no other local user may read them. The instance identity keeps the
    0644 ensure_dirs() gives it; a symlink is left as it is."""
    global _tightened
    if _tightened:
        return
    _tightened = True
    identity = base / _IDENTITY
    for name in os.listdir(base):
        # ".json" anywhere: settings.json itself, its .bak, and the
        # .corrupt / .bak-before-exits variants this app leaves behind.
        if ".json" in name or name in ("xray.log", "tun2socks.log"):
            _chmod(base / name, 0o600)
    for sub in ("profiles", "state"):
        directory = base / sub
        if not directory.is_dir():
            continue
        for entry in directory.iterdir():
            if sub == "state" and entry == identity:
                continue
            _chmod(entry, 0o600)
