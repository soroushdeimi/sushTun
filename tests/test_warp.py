"""WARP behind the user's server: the account, the rendered path, the button."""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import urllib.error

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_siteroutes import DE, MAIN, PLAIN, _core, _render  # noqa: E402
from tests.test_siteroutes import PROFILES as SERVERS  # noqa: E402
from xrayui import i18n, paths  # noqa: E402
from xrayui.core import chains, connection, settings, warp  # noqa: E402
from xrayui.core import serverless as serverless_mod  # noqa: E402

SPKI = base64.b64encode(warp._SPKI_HEAD + b"\x04" + b"\x11" * 64).decode()
SEC1 = base64.b64encode(b"private-key-bytes").decode()
IDENTITY = warp.Identity(SEC1, SPKI, ["172.16.0.2/32", "2606:4700:110::2/128"])
TUNNELS = [f"warp-{n}" for n in range(1, 9)]


def rendered(**kw):
    return _render(warp_identity=IDENTITY, **kw)[0]


def rule_for(cfg, **match):
    return next(r for r in cfg["routing"]["rules"]
                if all(r.get(k) == v for k, v in match.items()))


def balancer(cfg, tag):
    return next(b for b in cfg["routing"]["balancers"] if b["tag"] == tag)


# -- the path --------------------------------------------------------------------
def test_off_is_the_same_config():
    assert settings.DEFAULTS["warp"] == {"enabled": False}
    assert _render(warp_identity=None)[0] == _render()[0]


def test_every_tunnel_is_dialed_by_the_server():
    cfg = rendered()
    outs = {o["tag"]: o for o in cfg["outbounds"]}
    assert "proxy" in outs
    for tag in TUNNELS:
        assert outs[tag]["streamSettings"]["sockopt"] == {"dialerProxy": "proxy"}


def test_nothing_leaves_through_the_bare_server():
    items = [{"profile_uid": "main", "domains": ["a.example"], "enabled": True}]
    before, cfg = _render(items=items)[0], rendered(items=items)
    assert any(r.get("outboundTag") == "proxy" for r in before["routing"]["rules"])
    assert not any(r.get("outboundTag") == "proxy" for r in cfg["routing"]["rules"])
    last = cfg["routing"]["rules"][-1]
    assert last == {"type": "field", "network": "tcp,udp", "balancerTag": "warp"}
    outs = {o["tag"]: o["protocol"] for o in cfg["outbounds"]}
    assert outs[balancer(cfg, "warp")["fallbackTag"]] == "blackhole"


def test_the_load_is_spread_and_dead_tunnels_are_watched():
    cfg = rendered()
    assert balancer(cfg, "warp")["strategy"] == {"type": "roundRobin"}
    assert balancer(cfg, "warp")["selector"] == TUNNELS
    assert cfg["observatory"]["subjectSelector"] == TUNNELS


def test_direct_block_and_another_server_keep_their_target():
    items = [{"profile_uid": "de1", "domains": ["a.example"], "enabled": True, "target": "server"},
             {"profile_uid": "", "domains": ["b.example"], "enabled": True, "target": "direct"},
             {"profile_uid": "", "domains": ["c.example"], "enabled": True, "target": "block"}]
    before, cfg = _render(items=items)[0], rendered(items=items)
    keep = [r for r in before["routing"]["rules"] if r.get("outboundTag") != "proxy"]
    assert [r for r in cfg["routing"]["rules"] if "outboundTag" in r] == keep


def auto(monkeypatch, *candidates, **kw):
    from tests import test_siteroutes as sites
    real = sites._prepare

    def prepare(items):
        routes, warnings = real(items)
        for route in routes:
            route.candidates = list(candidates)
        return routes, warnings
    monkeypatch.setattr(sites, "_prepare", prepare)
    return rendered(items=[{"profile_uid": "", "domains": ["d.example"], "enabled": True,
                            "target": "auto"}], **kw)


def test_the_automatic_line_keeps_the_other_servers_only(monkeypatch):
    cfg = auto(monkeypatch, MAIN, DE)
    line = balancer(cfg, "auto")
    assert len(line["selector"]) == 1 and line["selector"][0] not in ("proxy", *TUNNELS)
    assert line["fallbackTag"] != "proxy"
    assert cfg["observatory"]["subjectSelector"] == [*line["selector"], *TUNNELS]


def test_an_automatic_line_with_only_the_main_server_is_warp(monkeypatch):
    cfg = auto(monkeypatch, MAIN)
    assert [b["tag"] for b in cfg["routing"]["balancers"]] == ["warp"]
    assert not any(r.get("balancerTag") == "auto" for r in cfg["routing"]["rules"])


def test_a_chain_ends_in_warp():
    plan = chains.resolve(chains.Chain(name="c", hops=["main", "de1"]), SERVERS)
    cfg = rendered(profile=plan)
    assert not any(r.get("outboundTag") == "proxy" for r in cfg["routing"]["rules"])
    outs = {o["tag"]: o for o in cfg["outbounds"]}
    assert outs["proxy"]["streamSettings"]["sockopt"]["dialerProxy"] == "chain-1"


def test_what_warp_cannot_run_with_is_refused():
    core = _core()
    core["mux"]["enabled"] = True
    with pytest.raises(ValueError, match="Multiplexing"):
        rendered(core=core)
    with pytest.raises(ValueError, match="no encryption"):
        rendered(profile=PLAIN)
    with pytest.raises(ValueError, match="needs a server"):
        rendered(profile=serverless_mod.only_profile())


@pytest.mark.parametrize("kind", ["one server", "chain", "auto"])
def test_xray_accepts_the_config(monkeypatch, tmp_path, kind):
    if not paths.xray_exe().exists():
        pytest.skip("no xray binary")
    private, public = warp._p256()
    monkeypatch.setattr(sys.modules[__name__], "IDENTITY",
                        warp.Identity(private, public, IDENTITY.address))
    if kind == "auto":
        cfg = auto(monkeypatch, MAIN, DE, include_tun=False)
    else:
        plan = chains.resolve(chains.Chain(name="c", hops=["main", "de1"]), SERVERS)
        cfg = rendered(profile=plan if kind == "chain" else MAIN, include_tun=False)
    file = tmp_path / "c.json"
    file.write_text(json.dumps(cfg))
    env = {**os.environ, "XRAY_LOCATION_ASSET": str(paths.asset_dir())}
    done = subprocess.run([str(paths.xray_exe()), "run", "-test", "-c", str(file)],
                          capture_output=True, text=True, timeout=60, env=env)
    assert done.returncode == 0, (done.stdout + done.stderr)[-600:]


# -- the account -----------------------------------------------------------------
class Api:
    """Cloudflare's two answers, and what was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, request, timeout):
        self.asked.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


PEM = f"-----BEGIN PUBLIC KEY-----\n{SPKI[:64]}\n{SPKI[64:]}\n-----END PUBLIC KEY-----\n"
CREATED = {"id": "device-1", "token": "secret-token"}
CONFIG = {"config": {"peers": [{"public_key": PEM}],
                     "interface": {"addresses": {"v4": "172.16.0.2", "v6": "2606:4700:110::2"}}}}


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(warp, "_x25519_public", lambda: "throwaway")
    monkeypatch.setattr(warp, "_p256", lambda: (SEC1, "our-public"))


def test_register(keys):
    api = Api(CREATED, CONFIG)
    assert warp.register(api) == IDENTITY
    post, patch = api.asked
    assert (post.method, patch.method) == ("POST", "PATCH")
    assert patch.full_url.endswith("/reg/device-1")
    assert post.get_header("Content-type") == "application/json"
    assert json.loads(patch.data)["key"] == "our-public"


@pytest.mark.parametrize("answers, error", [
    ([urllib.error.HTTPError("u", 429, "x", {}, None)], warp.Refused),
    ([urllib.error.URLError("down")], warp.NoNetwork),
    ([TimeoutError()], warp.NoNetwork),
    ([b"<html>"], warp.BadAnswer),
    ([[]], warp.BadAnswer),
    ([{"id": "../x", "token": "t"}], warp.BadAnswer),
    ([CREATED, {}], warp.BadAnswer),
    ([CREATED, {"config": {**CONFIG["config"], "interface": {}}}], warp.BadAnswer),
])
def test_a_failed_registration_says_why_and_no_secret(keys, answers, error):
    with pytest.raises(error) as caught:
        warp.register(Api(*answers))
    assert "secret-token" not in str(caught.value) and SEC1 not in str(caught.value)
    assert SEC1 not in repr(IDENTITY)


def test_real_keys_are_a_pair_cloudflare_and_xray_can_read():
    if not paths.xray_exe().exists():
        pytest.skip("no xray binary")
    private, public = (base64.b64decode(k) for k in warp._p256())
    assert public.startswith(warp._SPKI_HEAD) and len(public) == 91
    assert private.endswith(public[-65:])
    assert len(base64.b64decode(warp._x25519_public() + "==")) >= 32


def test_the_account_is_kept_private(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    assert warp.load() is None
    warp.save(IDENTITY)
    assert warp.load() == IDENTITY
    if os.name == "posix":
        assert (tmp_path / "warp.json").stat().st_mode & 0o777 == 0o600
    for broken in ("", "[]", '{"private_key": "a"}',
                   json.dumps({"private_key": "a", "public_key": "", "address": ["x"]})):
        (tmp_path / "warp.json").write_text(broken)
        assert warp.load() is None


# -- connecting ------------------------------------------------------------------
def test_connecting_never_goes_on_without_the_account(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    conn = connection.Connection(on_step=lambda _m: None)
    failed = []

    def fail(_ip, why):
        failed.append(why)
        raise connection.ConnectError(why)
    monkeypatch.setattr(conn, "_fail_connect", fail)
    assert conn._warp({"warp": {"enabled": False}}, "192.0.2.1") is None
    with pytest.raises(connection.ConnectError, match="account is missing"):
        conn._warp({"warp": {"enabled": True}}, "192.0.2.1")
    warp.save(IDENTITY)
    assert conn._warp({"warp": {"enabled": True}}, "192.0.2.1") == IDENTITY

    def build(*_a):
        raise ValueError("why not")
    with pytest.raises(connection.ConnectError, match="why not"):
        conn._built(build, "192.0.2.1")
    assert failed[-1] == "why not"


# -- the button ------------------------------------------------------------------
@pytest.fixture(params=["en", "fa"])
def win(request, tmp_path, monkeypatch, flush_widgets):
    from PySide6.QtWidgets import QApplication

    from xrayui.ui import main_window as mw
    app = QApplication.instance() or QApplication([])
    for name, folder in (("base_dir", ""), ("state_dir", "state"), ("profiles_dir", "profiles")):
        monkeypatch.setattr(paths, name, lambda f=folder: tmp_path / f)
    paths.ensure_dirs()
    i18n.set_language(request.param)
    flush_widgets()
    window = mw.MainWindow(elevated=True)
    window.show()
    app.processEvents()
    yield window
    window.close()
    i18n.set_language("en")


@pytest.fixture
def desk(win, monkeypatch):
    """The window with its question answered yes and its worker run at once."""
    from xrayui.ui import main_window as mw

    class Desk:
        answer, error, warned, asked, notices = True, None, [], 0, []

        def ask(self, _parent):
            self.asked += 1
            return self.answer

        def register(self):
            if self.error:
                raise self.error
            return IDENTITY
    d = Desk()
    d.warned, d.notices = [], []

    def run(fn, done):
        try:
            result = fn()
        except Exception as exc:
            return done(error=exc)
        return done(result=result)
    monkeypatch.setattr(mw, "_ask_warp", d.ask)
    monkeypatch.setattr(mw.warp, "register", d.register)
    monkeypatch.setattr(mw.QMessageBox, "warning", lambda *a: d.warned.append(a[-1]))
    monkeypatch.setattr(win, "_run_async", run)
    monkeypatch.setattr(win, "_needs_reconnect", d.notices.append)
    return d


def saved():
    return settings.load()["warp"]["enabled"]


def test_the_first_click_asks_makes_the_account_and_turns_on(win, desk):
    button = win.status_card.btn_warp
    button.click()
    assert desk.asked == 1 and saved() and button.isChecked() and button.isEnabled()
    assert warp.load() == IDENTITY and desk.notices == [i18n.tr("WARP turned on")]
    button.click()
    assert not saved() and not button.isChecked()
    button.click()  # the account is there: no second question
    assert saved() and desk.asked == 1


def test_no_and_a_failure_leave_it_off(win, desk):
    button = win.status_card.btn_warp
    desk.answer = False
    button.click()
    assert not button.isChecked() and not saved() and warp.load() is None
    desk.answer, desk.error = True, warp.NoNetwork("no way there")
    button.click()
    assert not button.isChecked() and button.isEnabled() and not saved()
    assert "no way there" in desk.warned[0] and not desk.notices


def test_a_dead_warp_is_said_only_after_a_fair_wait(win):
    card = win.status_card
    said = i18n.tr("WARP is not answering. Turn it off and reconnect.")
    dead = {t: (False, 0, 0, 1) for t in TUNNELS}
    win._watch_warp({}, 0)
    win._watch_warp(dead, 0)
    win._watch_warp(dead, 20)
    assert card.notice() == ""
    win._watch_warp(dead, 36)
    assert card.notice() == said
    win._watch_warp({**dead, "warp-3": (True, 90, 1, 1)}, 40)
    assert card.notice() == ""


def test_the_dead_warp_notice_leaves_a_newer_one_alone(win):
    dead = {t: (False, 0, 0, 1) for t in TUNNELS}
    win._watch_warp(dead, 0)
    win._watch_warp(dead, 36)
    win.status_card.show_reconnect("WARP turned off")
    win._watch_warp(dead, 40)
    win._watch_warp({"warp-1": (True, 90, 1, 1)}, 42)
    assert win.status_card.notice() == "WARP turned off"


def test_a_saved_warp_shows_on_the_button(win):
    assert not win.status_card.btn_warp.isChecked()
    seen = []
    win.status_card.warpToggled.connect(seen.append)
    win.status_card.set_warp(True)
    assert win.status_card.btn_warp.isChecked() and not seen

