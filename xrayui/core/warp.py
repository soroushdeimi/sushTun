"""Cloudflare WARP behind the user's own server: this computer -> server -> WARP.

register() makes a device identity, apply() reroutes a rendered config through
it. Keys come from the bundled Xray, so there is no crypto dependency.

Measured with Xray 26.11.9: WARP's WireGuard needs UDP, which many servers do
not carry, so this is WARP's MASQUE over TCP. Its server name is filtered on
some paths, hence the split handshake. One tunnel is one TCP connection, and a
path that caps each connection caps it too (3 Mbit/s with one, 25 with eight).
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from .. import paths
from ..i18n import tr
from . import fsio, proc, xraycore

API = "https://api.cloudflareclient.com"
TIMEOUT_S = 20
SERVER_TAG = "proxy"
BALANCER_TAG = "warp"
PREFIX = "warp-"
TUNNELS = 8
PROBE_URL = "https://www.gstatic.com/generate_204"
# Often another edge answers a new tunnel and it fails; a failed one waits for
# the next probe, so probes are closer together than the Automatic line's.
PROBE_INTERVAL = "15s"

# SEQUENCE { AlgorithmIdentifier(ecPublicKey, prime256v1), BIT STRING } header.
_SPKI_HEAD = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")


class WarpError(Exception):
    """Registration or identity failure. Never carries keys or tokens."""


class NoNetwork(WarpError):
    pass


class Refused(WarpError):
    def __init__(self, status: int) -> None:
        super().__init__(tr("Cloudflare refused the request (HTTP {status}).", status=status))
        self.status = status


class BadAnswer(WarpError):
    def __init__(self) -> None:
        super().__init__(tr("Cloudflare sent an answer sushTun did not expect."))


@dataclass
class Identity:
    private_key: str = field(repr=False)
    public_key: str = field(repr=False)
    address: list[str]


# -- keys ----------------------------------------------------------------------
def _xray(*args: str) -> str:
    try:
        done = proc.run([str(paths.xray_exe()), *args], timeout=TIMEOUT_S)
        if done.returncode == 0:
            return done.stdout
    except Exception:
        pass
    raise WarpError(tr("Xray could not make the keys."))


def _x25519_public() -> str:
    found = re.search(r"PublicKey\)?:\s*(\S+)", _xray("wg"))
    if not found:
        raise WarpError(tr("Xray could not make the keys."))
    return found.group(1)


def _p256() -> tuple[str, str]:
    """(SEC1 private key, SPKI public key), both base64 DER."""
    try:
        lines = json.loads(_xray("tls", "cert"))["key"]
        # PKCS8, whatever the PEM label says.
        der = base64.b64decode("".join(x for x in lines if not x.startswith("-")))
        start = der.index(bytes.fromhex("0201010420")) + 5
        secret = der[start:start + 32]
        point = der[der.index(bytes.fromhex("034200"), start) + 3:][:65]
    except (ValueError, KeyError, TypeError):
        raise WarpError(tr("Xray could not make the keys.")) from None
    if len(secret) != 32 or len(point) != 65 or point[0] != 4:
        raise WarpError(tr("Xray could not make the keys."))
    sec1 = (bytes.fromhex("30770201010420") + secret
            + bytes.fromhex("a00a06082a8648ce3d030107a144034200") + point)
    return base64.b64encode(sec1).decode(), base64.b64encode(_SPKI_HEAD + point).decode()


# -- registration --------------------------------------------------------------
def _call(opener, method: str, path: str, headers: dict, body: dict) -> dict:
    # Imported here: they are heavy, and the window loads this module at launch.
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        API + path, data=json.dumps(body).encode(), method=method,
        headers={"Content-Type": "application/json", **headers})
    try:
        with opener(request, timeout=TIMEOUT_S) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise Refused(exc.code) from None
    except (OSError, urllib.error.URLError):
        raise NoNetwork(tr("Cloudflare could not be reached. Connect to your server "
                           "first, then press WARP again.")) from None
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise BadAnswer() from None
    if not isinstance(data, dict):
        raise BadAnswer()
    return data


def _https(request, timeout):
    import urllib.request

    from . import tls

    return urllib.request.urlopen(request, timeout=timeout, context=tls.https_context())


def _identity(config: object, private_key: str) -> Identity:
    try:
        pem = config["peers"][0]["public_key"]
        body = "".join(x for x in pem.splitlines() if not x.startswith("-----"))
        base64.b64decode(body, validate=True)
        addresses = config["interface"]["addresses"]
        v4, v6 = addresses["v4"], addresses["v6"]
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise BadAnswer() from None
    if not body or not all(isinstance(a, str) and a for a in (v4, v6)):
        raise BadAnswer()
    return Identity(private_key, body, [f"{v4}/32", f"{v6}/128"])


def register(opener=None, now=None) -> Identity:
    """Enroll a new device. Nothing is written; the caller saves the result."""
    opener = opener or _https
    now = now or datetime.now(UTC)
    throwaway = _x25519_public()
    private_key, public_key = _p256()

    created = _call(opener, "POST", "/v0a2158/reg",
                    {"User-Agent": "okhttp/3.12.1", "CF-Client-Version": "a-6.10-2158"},
                    {"key": throwaway, "install_id": "", "fcm_token": "",
                     "tos": now.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                     "type": "Android", "model": "PC", "locale": "en_US"})
    device, token = created.get("id"), created.get("token")
    if not (isinstance(device, str) and re.fullmatch(r"[A-Za-z0-9._-]+", device)
            and isinstance(token, str) and re.fullmatch(r"[!-~]+", token)):
        raise BadAnswer()
    updated = _call(opener, "PATCH", f"/v0a4471/reg/{device}",
                    {"Authorization": f"Bearer {token}", "User-Agent": "WARP for Android",
                     "CF-Client-Version": "a-6.35-4471"},
                    {"key": public_key, "key_type": "secp256r1", "tunnel_type": "masque"})
    return _identity(updated.get("config"), private_key)


# -- storage -------------------------------------------------------------------
def _file():
    return paths.base_dir() / "warp.json"


def load() -> Identity | None:
    """The saved identity, or None when there is none or it is unusable."""
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        identity = Identity(data["private_key"], data["public_key"], data["address"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    keys = (identity.private_key, identity.public_key)
    if not (all(isinstance(k, str) and k for k in keys)
            and isinstance(identity.address, list) and identity.address
            and all(isinstance(a, str) and a for a in identity.address)):
        return None
    return identity


def save(identity: Identity) -> None:
    fsio.write_private(_file(), json.dumps(asdict(identity), indent=2))


def forget() -> None:
    _file().unlink(missing_ok=True)


# -- config --------------------------------------------------------------------
def _tunnel(identity: Identity, tag: str) -> dict:
    return {
        "tag": tag,
        "protocol": "masque",
        "settings": {"address": "162.159.198.2", "port": 443, "remoteDNS": ["1.1.1.1"]},
        "streamSettings": {
            "network": "masque",
            "security": "tls",
            "masqueSettings": {
                "host": "cloudflareaccess.com",
                "warp": {"privateKey": identity.private_key,
                         "publicKey": identity.public_key,
                         "address": list(identity.address)},
            },
            "tlsSettings": {"serverName": "consumer-masque.cloudflareclient.com",
                            "alpn": ["h2"]},
            "sockopt": {"dialerProxy": SERVER_TAG},
            "finalmask": {"tcp": [{"type": "fragment", "settings": {
                "packets": "tlshello", "length": "40-100", "delay": "5", "maxSplit": "0"}}]},
        },
    }


def problem(cfg: dict, serverless_only: bool = False) -> str | None:
    """Why WARP cannot run on this rendered config, in one plain sentence."""
    outs = cfg.get("outbounds", [])
    tags = [str(o.get("tag", "")) for o in outs]
    if serverless_only or SERVER_TAG not in tags:
        return tr("WARP needs a server to go through. Pick a server, or turn WARP off.")
    if any(tag.startswith(PREFIX) for tag in tags):
        return tr("The config template already uses a tag that starts with warp-.")
    if any((o.get("mux") or {}).get("enabled") for o in outs
           if o["tag"] == SERVER_TAG or str(o["tag"]).startswith("chain-")):
        return tr("WARP does not work with Multiplexing. Turn one of them off.")
    if xraycore.needs_legacy(cfg):
        return tr("WARP does not work with this server, because it has no encryption "
                  "of its own. Pick another server, or turn WARP off.")
    return None


def apply(cfg: dict, identity: Identity, tunnels: int = TUNNELS) -> None:
    """Send everything that left through the server through WARP tunnels that
    the server dials. Edits *cfg* in place; call it after every rule is in.

    The server keeps its tag, so its counters go on working; only the tunnels
    use it now.
    """
    outs = cfg["outbounds"]
    tags = [f"{PREFIX}{n}" for n in range(1, tunnels + 1)]
    outs.extend(_tunnel(identity, tag) for tag in tags)
    # With no healthy tunnel traffic stops; it never shows the server's address.
    block = next((o["tag"] for o in outs if o.get("protocol") == "blackhole"), None)
    if block is None:
        block = "no-warp"
        outs.append({"tag": block, "protocol": "blackhole"})

    routing = cfg.setdefault("routing", {})
    balancers = routing.setdefault("balancers", [])
    observatory = cfg.setdefault("observatory", {"probeURL": PROBE_URL})
    moved = {("outboundTag", SERVER_TAG)}
    for balancer in list(balancers):  # the Automatic line's
        if balancer.get("fallbackTag") == SERVER_TAG:
            balancer["fallbackTag"] = block
        balancer["selector"] = [t for t in balancer["selector"] if t != SERVER_TAG]
        if not balancer["selector"]:
            # The main server was its only candidate, and that is WARP now.
            balancers.remove(balancer)
            moved.add(("balancerTag", balancer["tag"]))

    rules = routing.setdefault("rules", [])
    for rule in rules:
        if any(rule.get(key) == tag for key, tag in moved):
            rule.pop("outboundTag", None)
            rule["balancerTag"] = BALANCER_TAG
    # Unmatched traffic would fall to the first outbound, the bare server.
    rules.append({"type": "field", "network": "tcp,udp", "balancerTag": BALANCER_TAG})

    # Round robin, not leastPing: that one would put everything in one tunnel.
    # It skips the tunnels the observatory calls dead because it has a fallback.
    balancers.append({"tag": BALANCER_TAG, "selector": tags,
                      "strategy": {"type": "roundRobin"}, "fallbackTag": block})
    watched = [t for t in observatory.get("subjectSelector", []) if t != SERVER_TAG]
    observatory.update(subjectSelector=[*watched, *tags],
                       probeInterval=PROBE_INTERVAL, enableConcurrency=True)
