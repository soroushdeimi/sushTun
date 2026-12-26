"""settings["core"] -> Xray config overlays: TLS fragment, mux, sniffing,
local proxy (socks-in) and a default TLS fingerprint.

Every knob here is opt-in. With every value at its default, every apply_*
function below is a no-op (sniffing's defaults already match the
template's own values), so an untouched install renders exactly what it
always has -- the same rule every other settings-driven overlay in this
app follows.
"""
from __future__ import annotations

import re
import sys

from .metrics import STATS_API_PORT
from .profiles import Profile

# re.ASCII: bare \d also matches Persian and Arabic-Indic digits, which the
# int() checks below then convert happily, so the value reached the config and
# the core refused the whole file ("Invalid integer range"). One typo in an
# optional mask must fall back to its default, not stop the connect.
_PACKETS_RE = re.compile(r"^(tlshello|\d+(-\d+)?)$", re.ASCII)
_RANGE_RE = re.compile(r"^\d+(-\d+)?$", re.ASCII)
_MUX_ELIGIBLE_PROTOCOLS = frozenset({"vmess", "trojan", "shadowsocks"})
XUDP_UDP443_CHOICES = ("reject", "allow", "skip")
_XUDP_UDP443_VALUES = XUDP_UDP443_CHOICES
_DEFAULT_FP_VALUES = frozenset(
    {"chrome", "firefox", "safari", "edge", "ios", "android", "random", "randomized"}
)
DEFAULT_FP_CHOICES = ("chrome", "firefox", "safari", "edge", "ios", "android",
                      "random", "randomized")
DEFAULT_SOCKS_PORT = 10808


def _masque_is_h2(profile: Profile) -> bool:
    # MASQUE h2 rides TCP+TLS; h3 rides QUIC. masque_http_version is the
    # authoritative carrier; alpn may be empty or contradictory on
    # imported/share-created profiles, so it must not decide.
    return (profile.masque_http_version or "h2").strip().lower() == "h2"


# -- TLS fragment -------------------------------------------------------------
def fragment_eligible(profile: Profile) -> bool:
    protocol = (profile.protocol or "").lower()
    if protocol in ("wireguard", "hysteria2"):
        return False
    if protocol == "masque":
        return _masque_is_h2(profile)
    return profile.security in ("tls", "reality")


def invalid_anti_filter(core_cfg: dict) -> str | None:
    """The first typed anti-filter value that would be replaced by its default,
    as "field" or None. Empty fields mean the default and are fine."""
    frag = core_cfg.get("fragment") or {}
    noise = core_cfg.get("udp_noise") or {}
    packets = str(frag.get("packets") or "").strip()
    if packets and not _PACKETS_RE.match(packets):
        return "packets"
    for key in ("length", "interval"):
        value = str(frag.get(key) or "").strip()
        if value and not _RANGE_RE.match(value):
            return key
    for key, low, high in (("length", 1, 1200), ("delay", 0, 1000)):
        value = str(noise.get(key) or "").strip()
        if value and _range(value, low, high) is None:
            return f"noise {key}"
    return None


def build_fragment_mask(cfg: dict) -> dict:
    """The fragment mask object. A bad field falls back to the documented
    default rather than failing the whole thing -- a typo in settings.json
    must not turn into "the app will not connect". Only "length"/"delay"
    (the legacy singular keys) are emitted: confirmed against a real xray
    26.3.27 binary that the plural "lengths"/"delays" arrays alone are NOT
    parsed by this version ('LengthMin can't be 0') even though the fields
    exist in the struct; only the legacy singular strings actually work.
    """
    packets = str(cfg.get("packets") or "").strip()
    if not _PACKETS_RE.match(packets):
        packets = "tlshello"
    length = str(cfg.get("length") or "").strip()
    if not _RANGE_RE.match(length):
        length = "100-200"
    interval = str(cfg.get("interval") or "").strip()
    if not _RANGE_RE.match(interval):
        interval = "10-20"
    max_split = cfg.get("max_split")
    if isinstance(max_split, bool) or not isinstance(max_split, int) or not 0 <= max_split <= 10000:
        max_split = 0
    return {
        "type": "fragment",
        "settings": {
            "packets": packets,
            "length": length,
            "delay": interval,
            "maxSplit": max_split,
        },
    }


def apply_fragment(cfg: dict, core_cfg: dict, profile: Profile) -> None:
    fragment_cfg = core_cfg.get("fragment") or {}
    if not fragment_cfg.get("enabled") or not fragment_eligible(profile):
        return
    mask = build_fragment_mask(fragment_cfg)
    for outbound in cfg.get("outbounds", []):
        stream = outbound.get("streamSettings")
        if not stream or not stream.get("security"):
            continue
        # A dialerProxy chain means this outbound doesn't dial the network
        # itself; fragmenting it wouldn't fragment the actual TLS handshake.
        if (stream.get("sockopt") or {}).get("dialerProxy"):
            continue
        finalmask = stream.setdefault("finalmask", {})
        if finalmask.get("tcp"):
            continue  # something upstream already set one; do not stack
        finalmask["tcp"] = [mask]


# -- Mux ------------------------------------------------------------------
def mux_eligible(profile: Profile) -> bool:
    protocol = (profile.protocol or "").lower()
    if protocol == "masque":
        return False  # the MASQUE outbound does not support Mux
    if profile.network == "xhttp":
        return False  # xhttp already carries many streams itself; Mux broke them
    if protocol in _MUX_ELIGIBLE_PROTOCOLS:
        return True
    # vless is mux-eligible only without a flow: XTLS Vision (the only flow
    # this app offers) multiplexes its own stream and breaks under mux.
    return protocol == "vless" and not profile.flow


def build_mux(cfg: dict) -> dict:
    concurrency = cfg.get("concurrency")
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or not 1 <= concurrency <= 1024:
        concurrency = 8
    xudp_concurrency = cfg.get("xudp_concurrency")
    if (isinstance(xudp_concurrency, bool) or not isinstance(xudp_concurrency, int)
            or not 1 <= xudp_concurrency <= 1024):
        xudp_concurrency = 16
    xudp_udp443 = str(cfg.get("xudp_proxy_udp443") or "").strip()
    if xudp_udp443 not in _XUDP_UDP443_VALUES:
        xudp_udp443 = "reject"
    return {
        "enabled": True,
        "concurrency": concurrency,
        "xudpConcurrency": xudp_concurrency,
        "xudpProxyUDP443": xudp_udp443,
    }


def apply_mux(cfg: dict, core_cfg: dict, profile: Profile) -> None:
    mux_cfg = core_cfg.get("mux") or {}
    if not mux_cfg.get("enabled") or not mux_eligible(profile):
        return
    proxy = next((o for o in cfg.get("outbounds", []) if o.get("tag") == "proxy"), None)
    if proxy is None:
        return
    proxy["mux"] = build_mux(mux_cfg)


# -- UDP noise ----------------------------------------------------------------
def _range(text: str, low: int, high: int) -> str | None:
    """"a" or "a-b" with low <= a <= b <= high, or None."""
    if not _RANGE_RE.match(text):
        return None
    lo, _, hi = text.partition("-")
    lo_n, hi_n = int(lo), int(hi or lo)
    return text if low <= lo_n <= hi_n <= high else None


def build_udp_noise_mask(cfg: dict) -> dict:
    """The noise mask object. A bad field falls back to its default, like
    the fragment mask: a typo must not stop the app from connecting."""
    # Xray sends an empty packet for a zero length; keep junk under the MTU.
    length = _range(str(cfg.get("length") or "").strip(), 1, 1200) or "10-20"
    delay = _range(str(cfg.get("delay") or "").strip(), 0, 1000) or "10-16"
    return {"type": "noise", "settings": {"noise": [{"rand": length, "delay": delay}]}}


def apply_udp_noise(cfg: dict, core_cfg: dict, profile: Profile) -> None:
    noise_cfg = core_cfg.get("udp_noise") or {}
    # Hysteria2 only: Xray 26.3.27's WireGuard client never applies UDP
    # masks (proxy/wireguard/client.go), so noise there would do nothing.
    if not noise_cfg.get("enabled") or (profile.protocol or "").lower() != "hysteria2":
        return
    mask = build_udp_noise_mask(noise_cfg)
    for outbound in cfg.get("outbounds", []):
        stream = outbound.get("streamSettings") or {}
        if stream.get("network") != "hysteria":
            continue
        # First in the list sits next to the socket, so the junk goes out raw
        # and salamander (if any) still obfuscates the real packets.
        udp = stream.setdefault("finalmask", {}).setdefault("udp", [])
        udp.insert(0, mask)


# -- TCP socket options -----------------------------------------------------
_CONGESTION_FILE = "/proc/sys/net/ipv4/tcp_available_congestion_control"


def available_tcp_congestion() -> list[str]:
    """Congestion algorithms this kernel can use right now. Xray fails the
    dial when setsockopt(TCP_CONGESTION) is refused, so an algorithm the
    kernel lacks (bbr is often not loaded) would break every connection.
    Empty off Linux, where Xray ignores the option."""
    if not sys.platform.startswith("linux"):
        return []
    try:
        with open(_CONGESTION_FILE, encoding="ascii") as f:
            return f.read().split()
    except OSError:
        return []


def sockopt_eligible(profile: Profile) -> bool:
    # TCP options mean nothing to the UDP-based protocols.
    protocol = (profile.protocol or "").lower()
    if protocol in ("hysteria2", "wireguard"):
        return False
    if protocol == "masque":
        return _masque_is_h2(profile)  # h3 is QUIC, not TCP
    return True


def apply_sockopt(cfg: dict, core_cfg: dict, profile: Profile) -> None:
    tuning = core_cfg.get("sockopt") or {}
    if not sockopt_eligible(profile):
        return
    options: dict = {}
    if tuning.get("tcp_fast_open") is True:
        options["tcpFastOpen"] = True
    if tuning.get("tcp_mptcp") is True:
        options["tcpMptcp"] = True
    congestion = str(tuning.get("tcp_congestion") or "").strip()
    if congestion and congestion in available_tcp_congestion():
        options["tcpCongestion"] = congestion
    if not options:
        return
    proxy = next((o for o in cfg.get("outbounds", []) if o.get("tag") == "proxy"), None)
    if proxy is None:
        return
    sockopt = proxy.setdefault("streamSettings", {}).setdefault("sockopt", {})
    # A chained outbound doesn't open the socket itself.
    if sockopt.get("dialerProxy"):
        return
    sockopt.update(options)


# -- Sniffing ---------------------------------------------------------------
def apply_sniffing(cfg: dict, core_cfg: dict) -> None:
    sniffing_cfg = core_cfg.get("sniffing") or {}
    enabled = sniffing_cfg.get("enabled", True)
    route_only = bool(sniffing_cfg.get("route_only"))
    for inbound in cfg.get("inbounds", []):
        if inbound.get("tag") not in ("tun-in", "socks-in"):
            continue
        if not enabled:
            inbound.pop("sniffing", None)
            continue
        if route_only:
            inbound.setdefault("sniffing", {})["routeOnly"] = True


# -- Local proxy (socks-in) --------------------------------------------------
def valid_socks_port(port) -> int:
    if isinstance(port, bool) or not isinstance(port, int):
        return DEFAULT_SOCKS_PORT
    if port == STATS_API_PORT or not 1024 <= port <= 65535:
        return DEFAULT_SOCKS_PORT
    return port


def apply_local_proxy(cfg: dict, core_cfg: dict) -> int:
    """Overlay socks_port/allow_lan/auth onto socks-in. Returns the
    effective port so a caller (connection.py's macOS tun2socks bridge)
    uses the exact same validated value without redoing the validation."""
    port = valid_socks_port(core_cfg.get("socks_port"))
    socks_in = next((i for i in cfg.get("inbounds", []) if i.get("tag") == "socks-in"), None)
    if socks_in is None:
        return port
    socks_in["port"] = port
    if core_cfg.get("allow_lan"):
        socks_in["listen"] = "0.0.0.0"
        user = str(core_cfg.get("lan_user") or "").strip()
        pw = str(core_cfg.get("lan_pass") or "").strip()
        if user and pw:
            settings = socks_in.setdefault("settings", {})
            settings["auth"] = "password"
            settings["accounts"] = [{"user": user, "pass": pw}]
    return port


# -- Default TLS fingerprint --------------------------------------------------
def apply_default_fp(cfg: dict, core_cfg: dict, profile: Profile) -> None:
    if profile.fp:
        return  # the profile's own fingerprint always wins
    # uTLS fingerprints are a TCP+TLS handshake thing. Hysteria2 is QUIC
    # (its streamSettings.security is unconditionally "tls" for unrelated
    # reasons -- see outbounds/hysteria2.py) and WireGuard has no TLS at
    # all, so a fingerprint written into either would be meaningless at
    # runtime even though xray -test has no way to catch that.
    if (profile.protocol or "").lower() in ("hysteria2", "wireguard"):
        return
    fp = str(core_cfg.get("default_fp") or "").strip()
    if fp not in _DEFAULT_FP_VALUES:
        return
    proxy = next((o for o in cfg.get("outbounds", []) if o.get("tag") == "proxy"), None)
    if proxy is None:
        return
    stream = proxy.get("streamSettings") or {}
    security = stream.get("security")
    if security == "tls":
        stream.setdefault("tlsSettings", {}).setdefault("fingerprint", fp)
    elif security == "reality":
        stream.setdefault("realitySettings", {}).setdefault("fingerprint", fp)


def apply_all(cfg: dict, core_cfg: dict, profile: Profile) -> None:
    """Everything render.build_text needs, in the order that keeps each
    step consistent with the ones after it (sniffing/local-proxy touch
    inbounds; fingerprint/fragment/mux touch the proxy outbound, in an
    order where mux never sees -- and so never misinterprets -- a fragment
    mask, and fragment never wraps a fingerprint it should be independent
    of)."""
    apply_sniffing(cfg, core_cfg)
    apply_local_proxy(cfg, core_cfg)
    apply_default_fp(cfg, core_cfg, profile)
    apply_fragment(cfg, core_cfg, profile)
    apply_mux(cfg, core_cfg, profile)
    apply_sockopt(cfg, core_cfg, profile)
    apply_udp_noise(cfg, core_cfg, profile)
