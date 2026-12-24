"""Read a .ovpn from a stranger and build the config we run.

OpenVPN runs as root, so nothing from the file is passed through. Three rules
make that true:

  - the config we run is built from an allowlist of directives, and every value
    is validated again when it is written, not only when it is read (a profile
    can come back from disk);
  - an inline block is written as a block, so a line inside it can never become
    a directive of its own;
  - build_config re-tokenises what it produced and raises if any line outside a
    block is a directive we do not write ourselves.

parse() reads no credentials: `auth-user-pass ../outside` only sets a flag, and
the password comes from the caller of build_config.
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path

# The directives this module handles. Everything else in a file is reported in
# `dropped` with the reason from _DROP_REASON or _SERVER_SIDE.
HANDLED = frozenset({
    # What to dial.
    "remote", "proto", "port", "rport", "resolv-retry", "connect-retry",
    "connect-retry-max", "connect-timeout", "explicit-exit-notify", "nobind",
    # The device and its addressing.
    "dev", "dev-type", "topology", "tun-ipv6", "ifconfig",
    # Routes. They come back as CIDRs for the planner; none is written.
    "route", "route-ipv6", "redirect-gateway",
    # Encryption.
    "cipher", "auth", "data-ciphers", "ncp-ciphers", "comp-lzo",
    "allow-compression", "key-direction", "tls-version-min", "tls-cipher",
    "tls-ciphersuites", "reneg-sec",
    # Certificates and keys: the peer check that says who the server is.
    "ca", "cert", "key", "tls-auth", "tls-crypt", "tls-crypt-v2",
    "remote-cert-tls", "ns-cert-type", "verify-x509-name", "peer-fingerprint",
    # Authentication.
    "auth-user-pass", "auth-nocache", "auth-retry", "static-challenge",
    # Kept across a restart.
    "persist-key", "persist-tun", "keepalive", "ping", "ping-restart",
})

# Directives that run a command or write a file. Never kept, whatever the file
# says, and named in `dropped` so the reason is not "unknown".
_DROP_REASON = frozenset({
    "up", "down", "route-up", "route-pre-down", "route-down", "ipchange",
    "client-connect", "client-disconnect", "client-crresponse",
    "learn-address", "auth-user-pass-verify", "tls-verify", "tls-crypt-verify",
    "connection-enter", "plugin", "management", "log", "log-append", "status",
    "writepid", "daemon", "user", "group", "chroot", "cd", "config", "askpass",
    "iproute", "mud-passive", "script-security", "setenv", "setenv-friendly",
    "environment-restore", "environment-vars", "tmp-dir",
    "ifconfig-pool-persist", "password-save", "psk-file", "secret",
    "http-proxy-user-pass", "auth-gen-token-secret", "dh", "dh-param",
    "pkcs12", "extra-certs", "crl-verify", "ca-path", "capath", "cert-path",
    "key-path", "psk", "psk-cipher", "psk-auth", "verify-hash",
})

# Directives that only mean something on the server. Reported, never run.
_SERVER_SIDE = frozenset({
    "mode", "server", "server-ipv6", "server-bridge", "server-policy",
    "ifconfig-pool", "ifconfig-pool-linear", "ifconfig-ipv6-prefix",
    "ifconfig-ipv6-pool", "server-pool-exclude", "client-to-client",
    "duplicate-cn", "client-gateway-keep", "port-share", "sync-ccd",
    "push-reset", "push-peer-info", "detect-tunnel", "tun-alias",
    "advertise-client-gateway-mac", "add-client-gateway-mac",
    "list-client-gateway-mac", "override-client-gateway-mac",
})

# Inline blocks: <tag> ... </tag>. Only these are read; the text between them
# is stored as a block, never as directives.
_INLINE_TAGS = ("ca", "cert", "key", "tls-auth", "tls-crypt", "tls-crypt-v2",
                "tls-crypt-v2-server", "auth-user-pass", "http-proxy-user-pass",
                "dh", "extra-certs", "pkcs12", "secret")

# The block a certificate file uses, and the header of an encrypted key.
_BEGIN = "-----BEGIN "
_END = "-----END "
_ENCRYPTED_HEADERS = ("Proc-Type:", "DEK-Info:")

# A PEM block is base64 lines between the markers; an OpenVPN static key is
# hex. Anything else in the file (openssl's dump, a comment) is thrown away.
# A short body line is allowed: a test fixture, and a real one-liner.
_BASE64_LINE = re.compile(r"^[A-Za-z0-9+/=]{2,76}$")
_HEX_LINE = re.compile(r"^[0-9a-fA-F]{4,}$")

# Scalar values. Checked when parsed AND again when written. A host is a
# DNS name, an IPv4 literal, or an IPv6 literal, bracketed or not.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_DNS_NAME = _LABEL + r"(?:\." + _LABEL + r")*"
_IPV6 = (r"\[?(?:[A-Fa-f0-9:]+:+[A-Fa-f0-9:]+"
         r"|[A-Fa-f0-9]{1,4}(?::[A-Fa-f0-9]{1,4}){1,7})\]?")
_IPV4 = r"[A-Fa-f0-9.:]+"
_HOST = re.compile(rf"^(?=.{{1,253}}$)(?:{_DNS_NAME}|{_IPV6}|{_IPV4})$")
_CIPHER = re.compile(r"^[A-Za-z0-9:_+-]{1,64}$")
_NAME = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]")

# The protocols a remote may name. `tcp` alone is the client side.
_PROTOS = ("tcp", "tcp-client", "tcp4", "tcp6", "udp", "udp4", "udp6")

# A static-challenge prompt: kept as a note, OpenVPN's own script cannot run.
_MAX_FILE_BYTES = 1024 * 1024

# The strictest script-security level that still lets OpenVPN configure the
# adapter itself. 0 = "Strictly no calling of external programs", 1 = "Only call
# built-in executables such as ifconfig, ip, route, or netsh" (OpenVPN 2.6
# manual, Generic Options). Measured on 2.6.14/Linux with route-nopull +
# route-noexec + both pull-filters: the tunnel address is set and no route
# appears, with 0 as well as 1. We write 1, the value the manual calls the
# default, because 0 refuses the built-ins if anything ever needs them.
SCRIPT_SECURITY = "1"

# The three lines that end a run inside openvpn, so the process ends and only
# our own ladder decides when it comes back.
REMAP_USR1 = "remap-usr1 SIGTERM"
CONNECT_RETRY_MAX = 1
CONNECT_TIMEOUT_S = 20

# The directive names build_config writes, whatever the file said. A line of
# the finished config outside a block must start with one of these: the last
# guard, for a profile that came back from disk.
WRITTEN = frozenset({
    "client", "dev", "dev-type", "route-nopull", "route-noexec", "pull-filter",
    "script-security", "auth-nocache", "allow-compression", "remote-cert-tls",
    "verb", "nobind", "remap-usr1", "connect-retry-max", "connect-timeout",
    "cipher", "data-ciphers",
    "data-ciphers-fallback", "auth", "key-direction", "tls-auth", "tls-crypt",
    "tls-crypt-v2", "tls-version-min", "tls-cipher", "tls-ciphersuites",
    "reneg-sec", "verify-x509-name", "peer-fingerprint", "auth-user-pass",
    "auth-retry", "static-challenge", "keepalive", "ping", "ping-restart",
    "persist-key", "persist-tun", "ca", "cert", "key", "remote", "proto",
    "port", "route", "dev-node",
})


@dataclass
class OvpnRemote:
    host: str = ""
    port: int | None = None
    proto: str = "udp"


@dataclass
class Pushed:
    """What the server pushed, so the UI can offer it. Built from the real
    2.6.14 line, not from an invented format."""

    routes: list[str] = field(default_factory=list)
    dns: list[str] = field(default_factory=list)
    wants_default: bool = False
    address: str = ""


@dataclass
class OvpnProfile:
    name: str = ""
    remotes: list[OvpnRemote] = field(default_factory=list)
    dev: str = "tun"
    dev_type: str = "tun"
    needs_auth: bool = False
    ciphers: list[str] = field(default_factory=list)
    data_ciphers: list[str] = field(default_factory=list)
    auth_digest: str = ""
    key_direction: str = ""
    tls_version_min: str = ""
    tls_ciphers: list[str] = field(default_factory=list)
    tls_ciphersuites: str = ""
    remote_cert_tls: str = ""
    ns_cert_type: str = ""
    verify_x509_name: tuple[str, str] = ()
    peer_fingerprint: str = ""
    tls_auth: str = ""
    tls_crypt: str = ""
    tls_crypt_v2: str = ""
    ca: str = ""
    cert: str = ""
    client_key: str = ""
    routes: list[str] = field(default_factory=list)
    redirect_gateway: str = ""
    tun_mtu: int | None = None
    mssfix: int | None = None
    reneg_sec: int | None = None
    keepalive: tuple[int, int] | None = None
    ping: int | None = None
    ping_restart: int | None = None
    auth_retry: str = ""
    static_challenge: str = ""
    persist_key: bool = False
    persist_tun: bool = False
    problems: list[str] = field(default_factory=list)
    dropped: list[tuple[str, str]] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)

    def __repr__(self) -> str:
        return (f"OvpnProfile(name={self.name!r}, remotes={len(self.remotes)}, "
                f"dev={self.dev!r}/{self.dev_type!r}, "
                f"needs_auth={self.needs_auth}, routes={self.routes!r}, "
                f"redirect_gateway={self.redirect_gateway!r}, "
                f"missing_files={self.missing_files!r})")


def _clean(text: str) -> str:
    """CRLF and a leading BOM are both normal in a file a provider exported."""
    return text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")


def _scalar(value: str) -> str:
    """A value with no control character in it, or "". A file from a stranger
    carries \\x0b, \\x85, \\u2028 and a stray CR often enough to matter."""
    text = value.strip()
    if _CONTROL.search(text):
        return ""
    return text


def _host_ok(value: str) -> bool:
    """A name, an IPv4 address, or an IPv6 literal, bracketed or not."""
    if not value or not _HOST.match(value):
        return False
    body = value.strip("[]")
    if ":" in body:
        try:
            ipaddress.IPv6Address(body)
            return True
        except ValueError:
            return False
    try:
        ipaddress.IPv4Address(body)
        return True
    except ValueError:
        return True  # a name: the regex above already checked its shape


def _int_in(value: str, low: int, high: int) -> int | None:
    try:
        number = int(value)
    except ValueError:
        return None
    return number if low <= number <= high else None


def _port(value: str) -> int | None:
    return _int_in(value, 1, 65535)


def _proto(value: str) -> str | None:
    text = value.strip().lower()
    return text if text in _PROTOS else None


def _pem_block(body: list[str]) -> str:
    """The block itself, and nothing around it.

    A PEM file is everything between -----BEGIN X----- and -----END X-----,
    inclusive, plus the Proc-Type/DEK-Info headers of an encrypted key. An
    OpenVPN static key has no markers at all: its lines are hex under a `#
    OpenVPN Static key V1` comment. Text outside both (openssl's certificate
    dump, a blank line, a stray word) is thrown away.
    """
    lines = [line.rstrip() for line in body if line.strip()]
    start = end = -1
    for index, line in enumerate(lines):
        if line.startswith(_BEGIN):
            start = index
        elif line.startswith(_END):
            end = index
    if start >= 0 and end > start:
        return "\n".join(_pem_lines(lines[start:end + 1]))
    # No PEM markers: a static key is the hex lines, with its comment.
    return "\n".join(line for line in lines
                     if _HEX_LINE.match(line) or line.startswith("#"))


def _pem_lines(lines: list[str]) -> list[str]:
    """Inside the markers: keep the markers, the encrypted-key headers, the
    base64 body, and the comment lines. Drop everything else."""
    out = []
    for line in lines:
        if line.startswith(_BEGIN) or line.startswith(_END):
            out.append(line)
        elif line.startswith(_ENCRYPTED_HEADERS):
            out.append(line)
        elif line.startswith("#"):
            out.append(line)
        elif _BASE64_LINE.match(line) or _HEX_LINE.match(line):
            out.append(line)
    return out


def parse(text: str, base_dir: Path | str | None = None, name: str = "") -> OvpnProfile:
    """Parse a .ovpn.

    Raises ValueError only when the file holds no `remote`: there would be
    nothing to dial. Every other defect is a `problems` entry, and a directive
    this lane does not use is in `dropped` with its reason.

    `base_dir` is the directory the file came from. A file reference (`ca
    foo.crt`) is read only when it is given, only when the RESOLVED path (a
    symlink included) stays inside it, and only up to 1 MB. A path is never
    written into the config; the content becomes a block.
    """
    profile = OvpnProfile(name=name)
    root = Path(base_dir) if base_dir is not None else None
    inline_tag = ""
    inline_body: list[str] = []
    connection: dict[str, str] | None = None

    for raw_line in _clean(text).split("\n"):
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue

        if inline_tag:
            if line.startswith("</"):
                _inline(profile, inline_tag, inline_body)
                inline_tag, inline_body = "", []
            else:
                inline_body.append(line)
            continue

        if line == "<connection>":
            connection = {}
            continue
        if line == "</connection>":
            if connection is not None:
                _close_connection(profile, connection)
            connection = None
            continue

        if line.startswith("<") and line.endswith(">") and line[1:-1] in _INLINE_TAGS:
            inline_tag = line[1:-1]
            inline_body = []
            continue

        # A line with no space at all still has a name: `nobind`, `verb 3`.
        key, sep, value = line.partition(" ")
        key = key.strip().lower()
        value = _scalar(value.strip()) if sep else ""
        if not key:
            profile.dropped.append((line, "no directive name"))
            continue
        if connection is not None and key in ("remote", "proto", "port"):
            # A <connection> block carries its own dial settings; they are
            # applied when the block closes.
            connection[key] = value
            continue
        if key not in HANDLED:
            profile.dropped.append((key, _reason(key)))
            continue
        _directive(profile, key, value, root)

    if inline_tag:
        profile.problems.append(f"<{inline_tag}> is never closed")

    if not profile.remotes:
        raise ValueError("no remote in this .ovpn")
    _server_check(profile)
    return profile


def _reason(key: str) -> str:
    if key in _DROP_REASON:
        return "runs a command or writes a file: never kept"
    if key in _SERVER_SIDE:
        return "server side: not used by a client"
    return "not used by this lane"


def _directive(profile: OvpnProfile, key: str, value: str, root: Path | None) -> None:
    """One directive from HANDLED, stored on the profile. Every value is
    validated here; build_config validates it again."""
    if key == "remote":
        _remote(profile, value)
        return
    if key == "dev":
        _dev_name(profile, value)
        return
    if key == "dev-type":
        _dev_type(profile, value)
        return
    if key in ("port", "rport"):
        _port_directive(profile, value)
        return
    if key == "proto":
        proto = _proto(value)
        if proto is None:
            profile.problems.append(f"proto: {value!r} is not one of "
                                    f"{', '.join(_PROTOS)}")
        else:
            for remote in profile.remotes:
                remote.proto = proto
        return
    if key in ("cipher", "data-ciphers", "ncp-ciphers"):
        _ciphers(profile, key, value)
        return
    if key == "auth":
        # A digest name, and `none` is allowed: "Set alg to none to disable
        # encryption" (OpenVPN 2.6 manual, Protocol options).
        if value == "none" or _CIPHER.match(value):
            profile.auth_digest = value
        else:
            profile.problems.append(f"auth: {value!r} is not a digest name")
        return
    if key == "comp-lzo":
        # Never written: allow-compression no is what we run. A note only.
        profile.problems.append("comp-lzo in the file is ignored; we run "
                                "allow-compression no")
        return
    if key == "allow-compression":
        return
    if key == "key-direction":
        if value in ("0", "1"):
            profile.key_direction = value
        else:
            profile.problems.append(f"key-direction: {value!r} is not 0 or 1")
        return
    if key == "tls-version-min":
        # A version, not a cipher name: 1.0, 1.1 or 1.2.
        if value in ("1.0", "1.1", "1.2"):
            profile.tls_version_min = value
        else:
            profile.problems.append(
                f"tls-version-min: {value!r} is not 1.0, 1.1 or 1.2")
        return
    if key in ("tls-cipher", "tls-ciphersuites"):
        for item in (x for x in value.split(":") if x):
            if _CIPHER.match(item):
                if item not in profile.tls_ciphers:
                    profile.tls_ciphers.append(item)
            else:
                profile.problems.append(f"{key}: {item!r} is not a cipher name")
        if key == "tls-ciphersuites":
            # Written once, colon-joined, like data-ciphers: the raw value
            # could carry anything, the checked items cannot.
            profile.tls_ciphersuites = ":".join(
                x for x in value.split(":") if _CIPHER.match(x))
        return
    if key == "reneg-sec":
        profile.reneg_sec = _int_in(value, 0, 30 * 24 * 3600)
        if profile.reneg_sec is None:
            profile.problems.append(f"reneg-sec: {value!r} is out of range")
        return
    if key == "remote-cert-tls":
        if value in ("server", "client"):
            profile.remote_cert_tls = value
        else:
            profile.problems.append(f"remote-cert-tls: {value!r} is not server or client")
        return
    if key == "ns-cert-type":
        profile.ns_cert_type = value
        return
    if key == "verify-x509-name":
        parts = value.split()
        if len(parts) == 2 and _NAME.match(parts[0]) and parts[1] in (
                "name", "name-prefix", "subject", "subject-alt-name"):
            profile.verify_x509_name = (parts[0], parts[1])
        else:
            profile.problems.append(f"verify-x509-name: {value!r} is not NAME TYPE")
        return
    if key == "peer-fingerprint":
        if _FINGERPRINT.match(value):
            profile.peer_fingerprint = value
        else:
            profile.problems.append(
                f"peer-fingerprint: {value!r} is not 32 hex pairs joined by :")
        return
    if key in ("ca", "cert", "key", "tls-auth", "tls-crypt", "tls-crypt-v2"):
        _file_or_inline(profile, key, value, root)
        return
    if key == "route":
        _route(profile, value, ipv6=False)
        return
    if key == "route-ipv6":
        _route(profile, value, ipv6=True)
        return
    if key == "redirect-gateway":
        profile.redirect_gateway = value
        return
    if key == "auth-user-pass":
        # The path is dropped: parse() reads no credentials. The caller of
        # build_config supplies the file.
        profile.needs_auth = True
        return
    if key == "auth-retry":
        if value in ("none", "nointeract", "interact"):
            profile.auth_retry = value
        else:
            profile.problems.append(f"auth-retry: {value!r} is not none, nointeract or interact")
        return
    if key == "static-challenge":
        # Kept as a note only: the prompt needs a script, and we run
        # script-security 1. Nothing is written, so nothing is checked here.
        profile.static_challenge = value
        profile.problems.append("static-challenge is not supported: the prompt "
                                "needs a script, and we run script-security 1")
        return
    if key in ("keepalive", "ping", "ping-restart"):
        _timing(profile, key, value)
        return
    if key == "persist-key":
        profile.persist_key = True
        return
    if key == "persist-tun":
        profile.persist_tun = True
        return
    if key == "resolv-retry":
        return
    if key == "nobind":
        return
    if key in ("connect-retry", "connect-retry-max", "connect-timeout",
               "explicit-exit-notify", "topology", "tun-ipv6", "ifconfig"):
        return


def _close_connection(profile: OvpnProfile, block: dict[str, str]) -> None:
    """A <connection> block's own remote/port/proto, appended after the ones
    outside it. Its port and proto replace the ones the remote line named."""
    if "remote" not in block:
        return
    before = len(profile.remotes)
    _remote(profile, block["remote"])
    if len(profile.remotes) > before:
        remote = profile.remotes[-1]
        if "port" in block:
            port = _port(block["port"])
            if port is None:
                profile.problems.append(
                    f"the connection port {block['port']!r} is not 1-65535")
            else:
                remote.port = port
        if "proto" in block:
            proto = _proto(block["proto"])
            if proto is None:
                profile.problems.append(
                    f"the connection protocol {block['proto']!r} is not "
                    f"one of {', '.join(_PROTOS)}")
            else:
                remote.proto = proto


def _port_directive(profile: OvpnProfile, value: str) -> None:
    """`port`/`rport` is the default port for a remote that names none."""
    port = _port(value)
    if port is None:
        profile.problems.append(f"port: {value!r} is not 1-65535")
        return
    for remote in profile.remotes:
        if remote.port is None:
            remote.port = port


def _ciphers(profile: OvpnProfile, key: str, value: str) -> None:
    """`cipher AES-256-CBC` is one name; `data-ciphers A:B` is a colon list.
    Several data-ciphers lines: the last one wins, as OpenVPN does."""
    items = [item for item in value.split(":") if item]
    good = [item for item in items if _CIPHER.match(item)]
    for item in (x for x in items if not _CIPHER.match(x)):
        profile.problems.append(f"{key}: {item!r} is not a cipher name")
    if key == "cipher":
        # `cipher` is one name: the last good one wins, and it also becomes
        # the data-ciphers-fallback build_config writes.
        profile.ciphers = good[-1:]
        return
    profile.data_ciphers = good


def _cipher_name(profile: OvpnProfile, key: str, value: str) -> str:
    if not value:
        return ""
    if not _CIPHER.match(value):
        profile.problems.append(f"{key}: {value!r} is not a cipher name")
        return ""
    return value


def _remote(profile: OvpnProfile, value: str) -> None:
    """`remote host [port] [proto]`. A malformed part is a problem, never a
    crash, and never carries a password."""
    parts = [p for p in value.split() if p]
    if not parts:
        profile.problems.append("a remote with no host")
        return
    host = parts[0]
    if not _host_ok(host):
        profile.problems.append(f"remote host {host!r} is not a name or an address")
        return
    port: int | None = None
    if len(parts) > 1:
        port = _port(parts[1])
        if port is None:
            profile.problems.append(f"the remote port {parts[1]!r} is not 1-65535")
    proto = "udp"
    if len(parts) > 2:
        proto = _proto(parts[2]) or "udp"
        if _proto(parts[2]) is None:
            profile.problems.append(f"the remote protocol {parts[2]!r} is not "
                                    f"one of {', '.join(_PROTOS)}")
    profile.remotes.append(OvpnRemote(host=host.strip("[]"), port=port, proto=proto))


def _route(profile: OvpnProfile, value: str, *, ipv6: bool) -> None:
    """`route NET [MASK] [GW ...]` and `route-ipv6 NET/len`. The routes come
    back as CIDRs for the planner; none of them is written to the config, or
    they would bypass it."""
    parts = [p for p in value.split() if p]
    if not parts:
        profile.problems.append("a route with no network")
        return
    net = parts[0]
    if ipv6:
        try:
            profile.routes.append(str(ipaddress.ip_network(net, strict=False)))
        except ValueError:
            profile.problems.append(f"route-ipv6: {net!r} is not a CIDR")
        return
    if len(parts) > 1 and "." in parts[1]:
        try:
            mask = sum(bin(int(o)).count("1") for o in parts[1].split("."))
            profile.routes.append(
                str(ipaddress.ip_network(f"{net}/{mask}", strict=False)))
            return
        except ValueError:
            profile.problems.append(f"route: {parts[1]!r} is not a netmask")
            return
    try:
        profile.routes.append(str(ipaddress.ip_network(net, strict=False)))
    except ValueError:
        profile.problems.append(f"route: {net!r} is not a CIDR")


def _timing(profile: OvpnProfile, key: str, value: str) -> None:
    parts = [p for p in value.split() if p]
    if key == "keepalive":
        if len(parts) != 2:
            profile.problems.append(f"keepalive: {value!r} is not INTERVAL PING")
            return
        low = _int_in(parts[0], 1, 3600)
        high = _int_in(parts[1], 1, 3600)
        if low is None or high is None:
            profile.problems.append(f"keepalive: {value!r} is out of range")
            return
        profile.keepalive = (low, high)
        return
    limit = 3600
    number = _int_in(parts[0] if parts else "", 1, limit)
    if number is None:
        profile.problems.append(f"{key}: {value!r} is out of range")
        return
    if key == "ping":
        profile.ping = number
    else:
        profile.ping_restart = number


def _file_or_inline(profile: OvpnProfile, key: str, value: str,
                    root: Path | None) -> None:
    """An inline block, or a path to a file we may read. The value stored is
    always a block, never the path."""
    target = {"ca": "ca", "cert": "cert", "key": "client_key",
              "tls-auth": "tls_auth", "tls-crypt": "tls_crypt",
              "tls-crypt-v2": "tls_crypt_v2"}[key]
    if root is not None and value:
        path = Path(value)
        if not path.is_absolute():
            path = root / path
        resolved = path.resolve()
        try:
            resolved.relative_to(root.resolve())
        except ValueError:
            profile.problems.append(f"{value!r} is outside the profile directory")
            return
        if not resolved.exists():
            profile.missing_files.append(str(resolved))
            return
        try:
            if resolved.stat().st_size > _MAX_FILE_BYTES:
                profile.problems.append(f"{value!r} is larger than 1 MB")
                return
            text = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError:
            profile.problems.append(f"{value!r} could not be read")
            return
        _set_block(profile, target, _pem_block(text.split("\n")), key)
        return
    if value:
        # No base_dir: the path is all we have, and a path is never written.
        profile.problems.append(f"{key}: {value!r} was not read (no base_dir)")
        return
    profile.problems.append(f"<{key}> is empty")


def _set_block(profile: OvpnProfile, target: str, text: str, key: str) -> None:
    if not text:
        profile.problems.append(f"<{key}> holds no block to keep")
        return
    setattr(profile, target, text)


def _inline(profile: OvpnProfile, tag: str, body: list[str]) -> None:
    """An inline block. Only the ones this lane stores are stored, and only
    their PEM block."""
    target = {"ca": "ca", "cert": "cert", "key": "client_key",
              "tls-auth": "tls_auth", "tls-crypt": "tls_crypt",
              "tls-crypt-v2": "tls_crypt_v2"}.get(tag)
    if target is None:
        profile.dropped.append((tag, "inline block: not used by this lane"))
        return
    text = _pem_block(body)
    if not text:
        profile.problems.append(f"<{tag}> holds no block to keep")
        return
    setattr(profile, target, text)


def _dev_name(profile: OvpnProfile, value: str) -> None:
    """The device name the file asks for. Only "tun" or "tap" is ever kept:
    the name in the file is never needed, and `dev up /tmp/x` used to put a
    whole command on the `dev` line, which is not a second directive but
    breaks the start. A name we do accept keeps its family -- tap7 is a tap --
    and the name itself is dropped."""
    text = _scalar(value)
    if not _DEV_NAME.match(text):
        profile.problems.append(f"dev: {value!r} is not a device name")
        _device_check(profile)
        return
    family = "tap" if text.lower().startswith("tap") else "tun"
    profile.dev = family
    profile.dev_type = family
    _device_check(profile)


def _dev_type(profile: OvpnProfile, value: str) -> None:
    """`dev-type tun` or `dev-type tap`. Anything else is a problem and the
    device stays a tun."""
    text = _scalar(value).lower()
    if text in ("tun", "tap"):
        profile.dev_type = text
        profile.dev = text
        _device_check(profile)
        return
    profile.problems.append(f"dev-type: {value!r} is not tun or tap")
    _device_check(profile)


def _device_check(profile: OvpnProfile) -> None:
    """A tap profile is an L2 bridge: it needs a script to bring the device up,
    and we run script-security 1 with no scripts. Say so rather than fail
    later, silently."""
    if profile.dev_type == "tap" and not any("tap" in p for p in profile.problems):
        profile.problems.append(
            "dev-type tap: an L2 device needs a script we do not run, so the "
            "lane is planned as tun")


def _server_check(profile: OvpnProfile) -> None:
    """Without a check of the peer certificate, a server using a client
    certificate would be accepted. So: keep what the file has, and add
    `remote-cert-tls server` when it has none of the three."""
    if profile.remote_cert_tls or profile.ns_cert_type or profile.verify_x509_name:
        return
    profile.remote_cert_tls = "server"
    profile.problems.append(
        "the file checks nothing about the server certificate; "
        "remote-cert-tls server was added so a client certificate is refused")


def build_config(profile: OvpnProfile, *, auth_file: str = "",
                 dev: str = "", extra_routes: list[str] | None = None,
                 dev_node: str = "") -> str:
    """The config we run, built from `profile` and never from the original
    file.

    `auth_file` comes from the caller: parse() reads no credentials.
    `extra_routes` are CIDRs the planner produced; they are the only routes
    written.
    `dev` overrides the device name; it must be [A-Za-z0-9_-]{1,15} or this
    raises ValueError. Empty means use the profile's.
    `dev_node` is a Windows adapter alias, written as `dev-node "<alias>"`
    next to `dev tun`. It is the same name the outbound binds to, so the two
    cannot use different adapters. A quote inside it would end the string, so
    it is refused. With a node there is no device name to check: `dev tun`
    stays and openvpn takes the adapter from the node.

    Raises ValueError when a line outside a block is not one we write -- the
    last guard, for a profile that came back from disk.
    """
    name = _scalar(dev) if dev else profile.dev
    node = _scalar(dev_node)
    if not node and not _DEV_NAME.match(name):
        # A device node names the adapter instead of the device, so the 15
        # character limit of a kernel interface name does not apply to it.
        raise ValueError(f"a device name is not allowed: {dev!r}")
    if node and '"' in node:
        raise ValueError(f"a device node is not allowed: {dev_node!r}")
    lines: list[str] = ["client"]
    lines.append(f"dev {name}")
    if node:
        lines.append(f'dev-node "{node}"')
    lines.append(f"dev-type {profile.dev_type or 'tun'}")
    lines.extend([
        "route-nopull",
        "route-noexec",
        'pull-filter ignore "redirect-gateway"',
        'pull-filter ignore "dhcp-option"',
        f"script-security {SCRIPT_SECURITY}",
        "allow-compression no",
    ])
    # With a credentials file, openvpn reads it again at every renegotiation
    # (reneg-sec, an hour by default); auth-nocache would leave nothing to read.
    if not auth_file:
        lines.append("auth-nocache")
    for remote in profile.remotes:
        host = _scalar(remote.host)
        if not host or not _host_ok(host):
            continue
        tail = f" {remote.port}" if remote.port else ""
        if remote.proto and remote.proto != "udp":
            tail += f" {remote.proto}"
        lines.append(f"remote {host}{tail}")
    if profile.tls_version_min:
        lines.append(f"tls-version-min {profile.tls_version_min}")
    for item in profile.tls_ciphers:
        lines.append(f"tls-cipher {item}")
    if profile.tls_ciphersuites:
        lines.append(f"tls-ciphersuites {profile.tls_ciphersuites}")
    if profile.data_ciphers:
        # Written once, colon-joined: several lines would mean the last wins.
        lines.append("data-ciphers " + ":".join(profile.data_ciphers))
    for item in profile.ciphers:
        lines.append(f"cipher {item}")
        lines.append(f"data-ciphers-fallback {item}")
    if profile.auth_digest:
        lines.append(f"auth {profile.auth_digest}")
    if profile.key_direction:
        lines.append(f"key-direction {profile.key_direction}")
    _block(lines, "tls-auth", profile.tls_auth)
    _block(lines, "tls-crypt", profile.tls_crypt)
    _block(lines, "tls-crypt-v2", profile.tls_crypt_v2)
    _block(lines, "ca", profile.ca)
    _block(lines, "cert", profile.cert)
    _block(lines, "key", profile.client_key)
    if profile.remote_cert_tls:
        lines.append(f"remote-cert-tls {profile.remote_cert_tls}")
    if profile.verify_x509_name:
        name_text, kind = profile.verify_x509_name
        if _NAME.match(name_text):
            lines.append(f"verify-x509-name {name_text} {kind}")
    if profile.peer_fingerprint:
        lines.append(f"peer-fingerprint {_scalar(profile.peer_fingerprint)}")
    if profile.needs_auth:
        path = _scalar(auth_file)
        lines.append(f"auth-user-pass {path}" if path else "auth-user-pass")
    if profile.auth_retry:
        lines.append(f"auth-retry {profile.auth_retry}")
    # static-challenge is a note, not a setting: its prompt needs a script and
    # we run script-security 1, so the value never reaches the config.
    if profile.reneg_sec is not None:
        lines.append(f"reneg-sec {profile.reneg_sec}")
    if profile.keepalive is not None:
        lines.append(f"keepalive {profile.keepalive[0]} {profile.keepalive[1]}")
    if profile.ping is not None:
        lines.append(f"ping {profile.ping}")
    if profile.ping_restart is not None:
        lines.append(f"ping-restart {profile.ping_restart}")
    if profile.persist_key:
        lines.append("persist-key")
    if profile.persist_tun:
        lines.append("persist-tun")
    lines.append("nobind")
    lines.append(REMAP_USR1)
    lines.append(f"connect-retry-max {CONNECT_RETRY_MAX}")
    lines.append(f"connect-timeout {CONNECT_TIMEOUT_S}")
    lines.append("verb 3")
    # Only the routes the planner produced are written: a route from the file
    # would bypass it. `extra_routes` is what the caller got from plan().
    for route in extra_routes or []:
        if _CIDR.match(route):
            lines.append(f"route {route}")
    lines.append("")
    text = "\n".join(lines)
    _guard(text)
    return text


_CIDR = re.compile(r"^[A-Fa-f0-9:.]+/\d{1,3}$")

# A peer fingerprint: 32 hex pairs joined by ":" -- the SHA-256 of the
# certificate, as `openssl x509 -fingerprint -sha256` prints it.
_FINGERPRINT = re.compile(r"^(?:[0-9A-Fa-f]{2}:){31}[0-9A-Fa-f]{2}$")

# A device name: at most 15 characters of [A-Za-z0-9_-]. OpenVPN's own limit
# is IFNAMSIZ (16 including the NUL), so 15 characters is the longest a name
# can be on every platform we run on.
_DEV_NAME = re.compile(r"^[A-Za-z0-9_-]{1,15}$")


def _block(lines: list[str], tag: str, text: str) -> None:
    """Write one block as `<tag>` … `</tag>`, so no line inside it can become
    a directive of its own. This is what makes a .ovpn from a stranger safe:
    the second line of a <ca> used to be read as a directive."""
    if not text:
        return
    lines.append(f"<{tag}>")
    lines.extend(text.split("\n"))
    lines.append(f"</{tag}>")


def _guard(text: str) -> None:
    """Re-tokenise what we just built. A line outside a block must start with
    a directive we write ourselves; anything else means a value escaped."""
    allowed = {entry.split()[0] for entry in WRITTEN}
    inside = False
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("<"):
            inside = True
            continue
        if stripped.startswith("</"):
            inside = False
            continue
        if inside:
            continue
        head = stripped.split()[0]
        if head not in allowed:
            raise ValueError(f"a line of the config is not ours: {line!r}")


def parse_pushed_routes(log_text: str) -> Pushed:
    """What the server pushed, from the real 2.6.14 log line.

    A long push arrives as several `PUSH_REPLY` messages (`push-continuation`);
    they are merged. The route lines are `route NET MASK [GW ... METRIC]` and
    `route-ipv6 NET/len`; `redirect-gateway` means the server wants the
    default; `dhcp-option DNS` names the resolver; `ifconfig A B` gives the
    tunnel address and its mask.
    """
    out = Pushed()
    seen: set[str] = set()
    for raw_line in log_text.splitlines():
        text = _clean(raw_line)
        marker = "Received control message: '"
        start = text.find(marker)
        if start < 0:
            continue
        body = text[start + len(marker):]
        end = body.rfind("'")
        if end >= 0:
            body = body[:end]
        if not body.startswith("PUSH_REPLY"):
            continue
        for item in _split_push(body[len("PUSH_REPLY"):].lstrip(",")):
            _pushed_item(out, item, seen)
    return out


def _split_push(body: str) -> list[str]:
    """Split a PUSH_REPLY body on commas that are not inside a quoted value."""
    items: list[str] = []
    current: list[str] = []
    quoted = False
    for char in body:
        if char == '"':
            quoted = not quoted
            current.append(char)
        elif char == "," and not quoted:
            items.append("".join(current))
            current = []
        else:
            current.append(char)
    items.append("".join(current))
    return [item.strip() for item in items if item.strip()]


def _pushed_item(out: Pushed, item: str, seen: set[str]) -> None:
    parts = item.split()
    head = parts[0].lower()
    if head == "route" and len(parts) >= 2:
        cidr = _net_and_mask(parts[1:])
        if cidr and cidr not in seen:
            seen.add(cidr)
            out.routes.append(cidr)
    elif head == "route-ipv6" and len(parts) >= 2:
        try:
            cidr = str(ipaddress.ip_network(parts[1], strict=False))
        except ValueError:
            return
        if cidr not in seen:
            seen.add(cidr)
            out.routes.append(cidr)
    elif head == "redirect-gateway":
        out.wants_default = True
    elif head == "dhcp-option" and len(parts) >= 3 and parts[1] == "DNS":
        for address in parts[2:]:
            if address not in out.dns:
                out.dns.append(address)
    elif head == "ifconfig" and len(parts) >= 3:
        mask = _mask_len(parts[2])
        if mask is not None:
            out.address = f"{parts[1]}/{mask}"


def _net_and_mask(parts: list[str]) -> str | None:
    """`NET MASK [GW ...]` to a CIDR. The netmask is the second word; a
    multi-gateway route carries more words after it."""
    net = parts[0]
    if ":" in net:
        try:
            return str(ipaddress.ip_network(net, strict=False))
        except ValueError:
            return None
    mask = _mask_len(parts[1]) if len(parts) > 1 else None
    if mask is None:
        return None
    try:
        return str(ipaddress.ip_network(f"{net}/{mask}", strict=False))
    except ValueError:
        return None


def _mask_len(mask: str) -> int | None:
    """A dotted-quad netmask to a prefix length."""
    try:
        octets = [int(o) for o in mask.split(".")]
    except ValueError:
        return None
    if len(octets) != 4 or any(not 0 <= o <= 255 for o in octets):
        return None
    return sum(bin(o).count("1") for o in octets)
