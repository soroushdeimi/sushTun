"""Stream-settings building shared by stream-based outbounds (vless, vmess,
trojan, shadowsocks).
"""
from __future__ import annotations

import json

from ..profiles import Profile, normalize_pcs, valid_pcs, valid_pqv

_PLACEHOLDER = "__IFACE__"


def _parse_extra(text: str) -> dict:
    """xhttp_extra is free-form JSON text a user pastes in; never let a typo
    there break the render -- drop it silently like a bad routing rule."""
    text = (text or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


# The new core renamed the xhttp session keys; a config carrying only one
# spelling works on one core and silently loses the session on the other.
_SESSION_TWIN = {"sessionPlacement": "sessionIDPlacement",
                 "sessionKey": "sessionIDKey",
                 "sessionIDPlacement": "sessionPlacement",
                 "sessionIDKey": "sessionKey"}

# The most connections the editor's spin box offers, so a hand-edited profile
# can never write more than the UI itself could.
_XHTTP_CONNECTIONS_MAX = 128


def _xhttp_connections(p: Profile) -> int:
    """p.xhttp_connections as a number of connections, or 0 for automatic:
    anything that is not an int in 1..128 (a bool, a float, a string, out of
    range) is not a choice the core can be given, so it renders as if unset.
    """
    value = getattr(p, "xhttp_connections", 0)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if 1 <= value <= _XHTTP_CONNECTIONS_MAX else 0


def _apply_xhttp_connections(extra: dict, connections: int) -> None:
    """Write the user's number into this extra's own xmux. The core refuses the
    whole config when maxConnections and maxConcurrency are both present, so
    the pasted maxConcurrency goes -- in whatever case it is spelled -- and the
    other keys of that same xmux stay. An extra with no xmux, or one that is
    not an object, gets one rather than crashing the render."""
    xmux = extra.get("xmux")
    if not isinstance(xmux, dict):
        xmux = {}
        extra["xmux"] = xmux
    for key in [k for k in list(xmux) if str(k).lower() == "maxconcurrency"]:
        del xmux[key]
    xmux["maxConnections"] = connections


def _mirror_session_keys(extra: dict) -> dict:
    """Write the twin of every session key the extra carries (case-
    insensitive), so both cores read the same session. The stored profile
    is never touched: the copy is only for rendering."""
    if not isinstance(extra, dict):
        return extra
    lower = {str(key).lower(): key for key in extra}
    for old, new in _SESSION_TWIN.items():
        if old.lower() in lower and new.lower() not in lower:
            extra[new] = extra[lower[old.lower()]]
    return extra


def has_download_settings(p: Profile) -> bool:
    """True when the profile's xhttp_extra declares a separate download path.

    v26.3.27 splithttp/dialer.go:403-438 dials downloadSettings directly on
    the host NIC, bypassing any outer dialerProxy.
    """
    return isinstance(_parse_extra(getattr(p, "xhttp_extra", "")).get("downloadSettings"), dict)


def stream_settings(p: Profile) -> dict:
    stream: dict = {"network": p.network, "security": p.security,
                    "sockopt": {"interface": _PLACEHOLDER}}
    if p.security == "tls":
        tls: dict = {}
        if p.sni:
            tls["serverName"] = p.sni
        if p.fp:
            tls["fingerprint"] = p.fp
        if p.alpn:
            tls["alpn"] = [a.strip() for a in p.alpn.split(",") if a.strip()]
        if p.ech:
            tls["echConfigList"] = p.ech
        if p.pcs:
            pcs = normalize_pcs(p.pcs)
            if valid_pcs(pcs):
                tls["pinnedPeerCertSha256"] = pcs
                # A pinned cert must be verified against a name: without one
                # the core either refuses the pin or accepts any certificate
                # that matches it. The server address is the honest name.
                tls.setdefault("serverName", p.address)
        if p.vcn:
            tls["verifyPeerCertByName"] = p.vcn
        # allow_insecure is intentionally never rendered here: the bundled
        # Xray 26.3.27 binary hard-refuses "allowInsecure" outright (its own
        # error: 'will be removed automatically after 2026-06-01, please use
        # "pinnedPeerCertSha256"(pcs) and "verifyPeerCertByName"(vcn)
        # instead') -- emitting it would make Xray refuse to start, which
        # the app must never do for a value the UI itself offered. The field
        # and checkbox survive for round-tripping an imported link/config
        # that set it, but pcs/vcn are what actually works now.
        stream["tlsSettings"] = tls
    elif p.security == "reality":
        reality: dict = {}
        for key, val in (("serverName", p.sni), ("fingerprint", p.fp),
                         ("publicKey", p.pbk), ("shortId", p.sid), ("spiderX", p.spx)):
            if val:
                reality[key] = val
        if valid_pqv(p.pqv):
            reality["mldsa65Verify"] = p.pqv.strip()
        stream["realitySettings"] = reality

    if p.network == "ws":
        ws: dict = {}
        if p.path:
            ws["path"] = p.path
        if p.host:
            ws["headers"] = {"Host": p.host}
        stream["wsSettings"] = ws
    elif p.network == "grpc":
        stream["grpcSettings"] = {"serviceName": p.service_name}
    elif p.network in ("h2", "http"):
        h2: dict = {}
        if p.path:
            h2["path"] = p.path
        if p.host:
            h2["host"] = [h.strip() for h in p.host.split(",") if h.strip()]
        stream["httpSettings"] = h2
    elif p.network == "xhttp":
        xhttp: dict = {}
        if p.path:
            xhttp["path"] = p.path
        if p.host:
            xhttp["host"] = p.host
        if p.xhttp_mode:
            xhttp["mode"] = p.xhttp_mode
        extra = _parse_extra(p.xhttp_extra)
        connections = _xhttp_connections(p)
        if connections:
            _apply_xhttp_connections(extra, connections)
        download = extra.get("downloadSettings")
        if isinstance(download, dict):
            # Xray dials the download half with its own sockopt only
            # (splithttp/dialer.go, 26.3.27); unbound, it would route into
            # our own TUN and loop.
            sockopt = download.get("sockopt")
            if not isinstance(sockopt, dict):
                sockopt = download["sockopt"] = {}
            sockopt.setdefault("interface", _PLACEHOLDER)
            download_xhttp = download.get("xhttpSettings")
            if isinstance(download_xhttp, dict):
                download_extra = download_xhttp.get("extra")
                if isinstance(download_extra, dict):
                    download_xhttp["extra"] = _mirror_session_keys(download_extra)
                # The download path can carry the session keys directly on
                # its own xhttpSettings, not only inside extra.
                _mirror_session_keys(download_xhttp)
                # Downloads run through that path, so the number must reach
                # the xmux Xray reads there too. With an extra present Xray
                # reads only that (all but path/host/mode), so the number goes
                # inside it; with none, an empty extra would hide everything
                # else this path carries, so the number goes on the settings
                # themselves instead.
                if connections:
                    download_extra = download_xhttp.get("extra")
                    if isinstance(download_extra, dict):
                        _apply_xhttp_connections(download_extra, connections)
                    elif download_extra is None:
                        _apply_xhttp_connections(download_xhttp, connections)
        if extra:
            xhttp["extra"] = _mirror_session_keys(extra)
        stream["xhttpSettings"] = xhttp
    elif p.network == "httpupgrade":
        hu: dict = {}
        if p.path:
            hu["path"] = p.path
        if p.host:
            hu["host"] = p.host
        stream["httpupgradeSettings"] = hu
    elif p.network == "tcp" and p.header_type == "http":
        request: dict = {"path": [p.path or "/"]}
        hosts = [h.strip() for h in p.host.split(",") if h.strip()]
        if hosts:
            request["headers"] = {"Host": hosts}
        stream["tcpSettings"] = {"header": {"type": "http", "request": request}}
    return stream
