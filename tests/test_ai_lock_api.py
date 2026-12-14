"""AI lock public API tests: enable/disable, the tunnel hooks, and refresh.

Everything the API touches (backend, hosts file, state dir, DNS flush, the
refresh thread) is faked; nothing reaches the real system.
"""
from __future__ import annotations

import json
import subprocess
import threading

import pytest

from xrayui.core import ai_lock


class FakeBackend:
    """Records apply/remove calls; never touches the system."""

    def __init__(self):
        self.applies: list[tuple[list[str], str | None]] = []
        self.remove_error: Exception | None = None
        self.active = False

    def supported(self):
        return True

    def is_active(self):
        return self.active

    def apply(self, ips, tun):
        self.applies.append((list(ips), tun))

    def remove(self):
        if self.remove_error:
            raise self.remove_error
        return []


class FakeThread:
    """Stands in for threading.Thread so no real thread is started."""

    instances: list[FakeThread] = []

    def __init__(self, target=None, daemon=None, **kwargs):
        self.target = target
        self.daemon = daemon
        self.started = False
        FakeThread.instances.append(self)

    def start(self):
        self.started = True


class _FakeThreadModule:
    """A stand-in for the threading module: only Thread is replaced.

    ai_lock.threading is the real global threading module, so patching its
    Thread attribute would break the test's own threads as well.
    """

    Thread = FakeThread
    Event = threading.Event


@pytest.fixture(autouse=True)
def _no_boot_persistence(monkeypatch):
    # Boot persistence touches /etc and /Library; the boot tests cover it.
    monkeypatch.setattr(ai_lock._ai_lock_boot, "install", lambda: None)
    monkeypatch.setattr(ai_lock._ai_lock_boot, "uninstall", lambda: None)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A fake backend, a tmp hosts file and state dir, and no real threads."""
    FakeThread.instances.clear()
    # Patch only the module's reference; ai_lock.threading IS the global
    # threading module, so patching the attribute there would break the
    # test's own threads too.
    monkeypatch.setattr(ai_lock, "threading", _FakeThreadModule())

    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(ai_lock.proc, "run", fake_run)
    (tmp_path / "appdata").mkdir()
    monkeypatch.setattr(ai_lock.paths, "base_dir", lambda: tmp_path / "appdata")
    monkeypatch.setattr(ai_lock.paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(ai_lock, "HOSTS_PATH", tmp_path / "hosts")
    (tmp_path / "hosts").write_text("127.0.0.1 localhost\n", encoding="utf-8")

    # Reset the module state so nothing leaks between tests.
    monkeypatch.setattr(ai_lock, "_backend", FakeBackend())
    monkeypatch.setattr(ai_lock, "_stop", threading.Event())
    monkeypatch.setattr(ai_lock, "_tun", None)
    monkeypatch.setattr(ai_lock, "_server_ips", [])
    monkeypatch.setattr(ai_lock, "_thread", None)

    return SimpleEnv(
        backend=ai_lock._backend,
        hosts_path=tmp_path / "hosts",
        proc_calls=calls,
    )


class SimpleEnv:
    def __init__(self, backend, hosts_path, proc_calls):
        self.backend = backend
        self.hosts_path = hosts_path
        self.proc_calls = proc_calls

    def block_present(self) -> bool:
        return ai_lock.HOSTS_BLOCK_START in self.hosts_path.read_text(encoding="utf-8")

    def save_ips(self, ips):
        path = ai_lock._state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"ips": ips}), encoding="utf-8")

    def set_enabled(self, value: bool):
        cfg = ai_lock.settings.load()
        cfg.setdefault("firewall", {})["ai_lock"] = value
        ai_lock.settings.save(cfg)


def test_supported_and_is_active_follow_backend(env):
    assert ai_lock.supported() is True
    assert ai_lock.is_active() is False
    env.backend.active = True
    assert ai_lock.is_active() is True
    monkey = ai_lock._backend
    ai_lock._backend = None
    assert ai_lock.supported() is False
    assert ai_lock.is_active() is False
    ai_lock._backend = monkey


def test_enable_applies_down_state(env):
    env.save_ips(["1.1.1.1", "2.2.2.2"])

    ai_lock.enable()

    # Setting persisted.
    assert ai_lock.is_enabled() is True
    # Down state applied: hosts block written, saved IPs applied with no tun.
    assert env.block_present()
    assert env.backend.applies == [(["1.1.1.1", "2.2.2.2"], None)]
    # The DNS cache was flushed (one of the platform flush commands ran).
    flushed = [c for c in env.proc_calls
               if "flushdns" in c or "flush-caches" in c or "dscacheutil" in c]
    assert flushed


def test_enable_failure_leaves_setting_false_and_no_hosts_block(env):
    class Broken(FakeBackend):
        def apply(self, ips, tun):
            raise ai_lock.AiLockError("boom")

    broken = Broken()
    ai_lock._backend = broken

    with pytest.raises(ai_lock.AiLockError):
        ai_lock.enable()

    assert ai_lock.is_enabled() is False
    assert not env.block_present()


def test_tunnel_up_then_down_order(env):
    env.set_enabled(True)
    ai_lock.tunnel_up("utun0", ["203.0.113.7"])

    # Up: hosts block removed, rules applied with the tunnel interface.
    assert not env.block_present()
    assert env.backend.applies[-1][1] == "utun0"
    # A refresh thread was created and started.
    assert len(FakeThread.instances) == 1
    assert FakeThread.instances[0].started is True

    ai_lock.tunnel_down()

    # Down: hosts block written again, rules applied with no tunnel.
    assert env.block_present()
    assert env.backend.applies[-1][1] is None
    # The refresh loop is stopped.
    assert ai_lock._stop.is_set()


def test_refresh_after_tunnel_down_does_not_reapply(env):
    env.set_enabled(True)
    ai_lock.tunnel_up("utun0", ["203.0.113.7"])
    ai_lock.tunnel_down()
    env.backend.applies.clear()

    # A refresh that resolves while the tunnel is down must not re-apply.
    monkey_learn = ai_lock.learn_ips
    ai_lock.learn_ips = lambda server_ips: ["4.4.4.4"]
    try:
        count = ai_lock.refresh()
    finally:
        ai_lock.learn_ips = monkey_learn

    assert count == 0
    assert env.backend.applies == []


def test_refresh_stopped_mid_flight_does_not_apply(env, monkeypatch):
    """A refresh that passed the _tun check but is stopped must not re-apply.

    The race the _stop guard exists for: refresh() passes the first _tun
    check, then tunnel_down() runs (setting _stop and clearing _tun), then
    the refresh re-acquires _lock. Without the _stop guard it would re-apply
    the up state over the down state.
    """
    env.set_enabled(True)
    ai_lock.tunnel_up("utun0", ["203.0.113.7"])
    env.backend.applies.clear()

    # A refresh already past the first _tun check, blocked on _lock.
    # learn_ips runs outside _lock; tunnel_down can complete while we wait.
    passed_check = threading.Event()
    release = threading.Event()

    def slow_learn(server_ips):
        # Signal that the first _tun check passed and we are about to
        # resolve (outside _lock). Then block until the test releases us.
        passed_check.set()
        release.wait(timeout=5)
        return ["4.4.4.4"]

    monkeypatch.setattr(ai_lock, "learn_ips", slow_learn)

    result: list[int] = []

    def background_refresh():
        result.append(ai_lock.refresh())

    t = threading.Thread(target=background_refresh, daemon=True)
    t.start()
    assert passed_check.wait(timeout=5)

    # The tunnel goes down while the refresh is mid-flight (past the first
    # _tun check, before re-acquiring _lock).
    ai_lock.tunnel_down()
    release.set()
    t.join(timeout=5)

    assert result == [0]
    # Only the tunnel_down apply (tun=None) happened; no up-state re-apply.
    assert env.backend.applies == [([], None)]


def test_refresh_applies_learned_ips_while_up(env, monkeypatch):
    env.set_enabled(True)
    ai_lock.tunnel_up("utun0", ["203.0.113.7"])
    monkeypatch.setattr(ai_lock, "learn_ips", lambda server_ips: ["4.4.4.4", "5.5.5.5"])
    env.backend.applies.clear()

    count = ai_lock.refresh()

    assert count == 2
    assert env.backend.applies == [(["4.4.4.4", "5.5.5.5"], "utun0")]


def test_disable_continues_after_remove_raises(env):
    env.set_enabled(True)
    env.backend.remove_error = RuntimeError("rules stuck")

    warnings = ai_lock.disable()

    # The hosts block was removed and the setting cleared despite the failure.
    assert not env.block_present()
    assert ai_lock.is_enabled() is False
    assert any("rules stuck" in w for w in warnings)


def test_tunnel_hooks_are_noops_when_disabled(env):
    ai_lock.tunnel_up("utun0", ["203.0.113.7"])
    ai_lock.tunnel_down()
    assert env.backend.applies == []
    assert FakeThread.instances == []
    assert not env.block_present()  # hosts file untouched


def test_apply_saved_noops_when_disabled(env):
    ai_lock.apply_saved()
    assert env.backend.applies == []
    assert not env.block_present()


def test_tunnel_hooks_record_state_even_when_disabled(env):
    """tunnel_up/tunnel_down record state even when lock is off."""
    # Tunnel up while lock is disabled: state recorded, no apply/thread.
    ai_lock.tunnel_up("utun5", ["10.0.0.1"])
    assert ai_lock._tun == "utun5"
    assert ai_lock._server_ips == ["10.0.0.1"]
    assert env.backend.applies == []  # no apply when disabled
    assert FakeThread.instances == []  # no thread when disabled
    assert not env.block_present()  # hosts untouched

    # Tunnel down while lock is disabled: _tun cleared, no apply.
    ai_lock.tunnel_down()
    assert ai_lock._tun is None
    assert env.backend.applies == []  # still no apply
    assert not ai_lock._stop.is_set()  # stop event untouched


def test_enable_applies_up_state_when_tunnel_already_connected(env, monkeypatch):
    """enable() applies the up state and starts refresh when tunnel is up."""
    env.save_ips(["8.8.8.8", "8.8.4.4"])
    ai_lock._tun = "utun2"
    ai_lock._server_ips = ["9.9.9.9"]
    env.backend.applies.clear()
    flushes = []
    monkeypatch.setattr(ai_lock, "_flush_dns", lambda: flushes.append(1))

    ai_lock.enable()

    # Setting persisted.
    assert ai_lock.is_enabled() is True
    # Up state applied (not down): hosts block removed, rules applied with tun.
    assert not env.block_present()
    assert env.backend.applies == [(["8.8.4.4", "8.8.8.8"], "utun2")]
    # DNS flushed.
    assert flushes
    # Refresh thread started.
    assert len(FakeThread.instances) == 1
    assert FakeThread.instances[0].started is True


def test_apply_saved_reinstalls_when_enabled(env):
    env.set_enabled(True)
    env.save_ips(["9.9.9.9"])

    ai_lock.apply_saved()

    assert env.backend.applies == [(["9.9.9.9"], None)]
    assert env.block_present()


def test_flush_dns_runs_the_platform_command(env, monkeypatch):
    monkeypatch.setattr(ai_lock.sys, "platform", "win32")
    ai_lock._flush_dns()
    assert ["ipconfig", "/flushdns"] in env.proc_calls


def test_flush_dns_macos_runs_both_commands(env, monkeypatch):
    monkeypatch.setattr(ai_lock.sys, "platform", "darwin")
    ai_lock._flush_dns()
    assert ["dscacheutil", "-flushcache"] in env.proc_calls
    assert ["killall", "-HUP", "mDNSResponder"] in env.proc_calls


def test_flush_dns_linux_runs_resolvectl(env, monkeypatch):
    monkeypatch.setattr(ai_lock.sys, "platform", "linux")
    ai_lock._flush_dns()
    assert ["resolvectl", "flush-caches"] in env.proc_calls


def test_flush_dns_ignores_failures(env, monkeypatch):
    def boom(argv, **kwargs):
        raise OSError("no flush tool")

    monkeypatch.setattr(ai_lock.proc, "run", boom)
    monkeypatch.setattr(ai_lock.sys, "platform", "win32")
    ai_lock._flush_dns()  # must not raise


def test_refresh_loop_refreshes_immediately(env, monkeypatch):
    """_refresh_loop calls refresh() right away, then waits."""
    env.set_enabled(True)
    ai_lock.tunnel_up("utun0", ["203.0.113.7"])
    env.backend.applies.clear()
    monkeypatch.setattr(ai_lock, "learn_ips", lambda server_ips: ["7.7.7.7"])

    # _stop.wait will return True immediately, so the loop exits after one refresh.
    wait_calls: list[float] = []

    def fake_wait(timeout):
        wait_calls.append(timeout)
        return True  # stop immediately after first wait

    monkeypatch.setattr(ai_lock._stop, "wait", fake_wait)

    ai_lock._refresh_loop()

    # Refresh ran once (first iteration, before the wait).
    assert env.backend.applies == [(["7.7.7.7"], "utun0")]
    # Wait was called once, with 120.
    assert wait_calls == [120]


def test_write_hosts_leaves_an_unchanged_file_alone(env):
    before = ai_lock.HOSTS_PATH.stat().st_ino
    ai_lock.write_hosts(False)  # no block to remove
    assert ai_lock.HOSTS_PATH.stat().st_ino == before
