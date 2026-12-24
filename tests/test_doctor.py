"""The doctor: what each shape of answer means, and that an unmeasured field
is never read as a failure or as a success."""
from __future__ import annotations

import dataclasses

import pytest

from xrayui.core.doctor import (
    CLOCK_TOLERANCE_S,
    FAILURES,
    STEPS,
    Facts,
    Finding,
    diagnose,
    run,
    site_host,
)

# The good value of every field: the answer a healthy machine gives.
_GOOD = {
    "default_route": True,
    "connected": True,
    "guard_holding": False,
    "xray_alive": True,
    "server_reachable": True,
    "direct_internet": True,
    "tunnel_ok": True,
    "dns_ok": True,
    "clock_skew_s": 0.0,
    "sub_expired": False,
    "sub_quota_used_up": False,
    "site": None,
    "site_owner": None,
    "site_ok": None,
}


def _f(**over) -> Facts:
    return Facts(**over)


def test_an_empty_facts_is_cannot_tell():
    """Nothing was measured: no failure and no success is claimed."""
    assert diagnose(_f()) == Finding("CANNOT_TELL", "retry")


@pytest.mark.parametrize("facts, expected", [
    (_f(default_route=False), Finding("NO_NETWORK", "none")),
    (_f(guard_holding=True), Finding("GUARD_HOLDS", "reconnect")),
    (_f(connected=False), Finding("NOT_CONNECTED", "connect")),
    (_f(xray_alive=False), Finding("CORE_DEAD", "reconnect")),
    (_f(sub_expired=True), Finding("SUB_ENDED", "open_subscription")),
    (_f(sub_quota_used_up=True), Finding("SUB_ENDED", "open_subscription")),
    (_f(clock_skew_s=CLOCK_TOLERANCE_S + 1), Finding("CLOCK_WRONG", "none")),
    (_f(clock_skew_s=-(CLOCK_TOLERANCE_S + 1)), Finding("CLOCK_WRONG", "none")),
    (_f(server_reachable=False, direct_internet=True),
     Finding("SERVER_DOWN", "switch_server")),
    (_f(server_reachable=False, direct_internet=False),
     Finding("NO_INTERNET", "none")),
    (_f(server_reachable=False, direct_internet=None),
     Finding("SERVER_OR_INTERNET", "switch_server")),
    (_f(server_reachable=True, tunnel_ok=False),
     Finding("TUNNEL_DEAD", "switch_server")),
    (_f(dns_ok=False), Finding("DNS_BAD", "reconnect")),
    (_f(site="x.example", site_owner="block"), Finding("SITE_BLOCKED", "open_routes")),
    (_f(site="x.example", site_owner="direct", site_ok=False),
     Finding("SITE_DIRECT", "send_through_tunnel")),
    (_f(site="x.example", site_owner="server", site_ok=False,
        tunnel_ok=True, dns_ok=True, server_reachable=True),
     Finding("SITE_REFUSES", "try_other_server")),
    (_f(site="x.example", site_owner="main", site_ok=True),
     Finding("SITE_OK", "none")),
    (_f(site="x.example", site_owner="server", site_ok=True),
     Finding("SITE_OK", "none")),
])
def test_every_branch_gives_its_own_finding(facts, expected):
    assert diagnose(facts) == expected


@pytest.mark.parametrize("name", list(_GOOD))
def test_one_field_at_a_time_never_finds_a_fault(name):
    """Each field's good value alone is a healthy machine's answer: no
    failure code, and the only success available is CANNOT_TELL -- one
    measured field proves nothing else."""
    finding = diagnose(Facts(**{name: _GOOD[name]}))
    assert finding.code not in FAILURES


@pytest.mark.parametrize("name", [n for n in _GOOD if n != "tunnel_ok"])
def test_the_other_fields_undecided_still_cannot_prove_success(name):
    """The same, with every other field left at None: a single good answer
    is never read as "everything is fine". `tunnel_ok` is the exception --
    FIX 1 lets it alone close the check, with dns_ok undecided (not False)."""
    finding = diagnose(Facts(**{name: _GOOD[name]}))
    assert finding == Finding("CANNOT_TELL", "retry")


def test_tunnel_ok_alone_closes_the_check():
    """FIX 1's own wording: ALL_OK when tunnel_ok is True and dns_ok is not
    False -- so dns_ok None counts as "not bad"."""
    assert diagnose(Facts(tunnel_ok=True)) == Finding("ALL_OK", "speed_test")
    assert diagnose(Facts(tunnel_ok=True, dns_ok=None)) \
        == Finding("ALL_OK", "speed_test")
    assert diagnose(Facts(tunnel_ok=True, dns_ok=False)) \
        == Finding("DNS_BAD", "reconnect")


def test_every_field_good_is_all_ok():
    assert diagnose(Facts(**_GOOD)) == Finding("ALL_OK", "speed_test")


def test_the_good_values_cover_every_field():
    assert set(_GOOD) == {f.name for f in dataclasses.fields(Facts)}


def test_two_failures_at_once_give_the_earlier_finding():
    # No route beats a held guard, which beats a dead core.
    assert diagnose(_f(default_route=False, guard_holding=True,
                       xray_alive=False)) == Finding("NO_NETWORK", "none")
    assert diagnose(_f(guard_holding=True, xray_alive=False)) \
        == Finding("GUARD_HOLDS", "reconnect")


def test_a_none_never_counts_as_a_failure():
    # Unmeasured everywhere: nothing is called dead, and nothing is called
    # fine either -- there is no measurement to answer with.
    assert diagnose(Facts(server_reachable=None, tunnel_ok=None, dns_ok=None)) \
        == Finding("CANNOT_TELL", "retry")
    # A server the protocol cannot be probed for is not "unreachable".
    assert diagnose(_f(server_reachable=None, direct_internet=True)) \
        == Finding("CANNOT_TELL", "retry")
    # The tunnel's own answer is unknown: no TUNNEL_DEAD.
    assert diagnose(_f(server_reachable=True, tunnel_ok=None)) \
        == Finding("CANNOT_TELL", "retry")


def test_a_clock_inside_the_tolerance_is_not_a_finding():
    facts = _f(clock_skew_s=CLOCK_TOLERANCE_S, tunnel_ok=False)
    assert diagnose(facts) == Finding("CANNOT_TELL", "retry")


def test_a_wrong_clock_with_a_working_tunnel_is_not_a_finding():
    facts = _f(clock_skew_s=CLOCK_TOLERANCE_S + 1, tunnel_ok=True,
               dns_ok=True, server_reachable=True)
    assert diagnose(facts) == Finding("ALL_OK", "speed_test")


def test_a_site_with_no_owner_is_never_a_site_finding():
    # A site whose owner could not be read: only the rest of the checks speak.
    assert diagnose(_f(site="x.example", site_owner=None, site_ok=False,
                       dns_ok=False)) == Finding("DNS_BAD", "reconnect")


def test_an_unmeasured_site_answer_is_not_a_refusal():
    # The site's own probe did not answer: nothing is refused, nothing is
    # called fine, and the rest of the checks still speak.
    assert diagnose(_f(site="x.example", site_owner="server", site_ok=None,
                       dns_ok=False)) == Finding("DNS_BAD", "reconnect")
    assert diagnose(_f(site="x.example", site_owner="server", site_ok=None)) \
        == Finding("CANNOT_TELL", "retry")


def test_bad_dns_beats_a_site_finding_but_not_a_blocked_site():
    # A site refused by the user's own rule is the answer whatever DNS says.
    assert diagnose(_f(site="x.example", site_owner="block", dns_ok=False)) \
        == Finding("SITE_BLOCKED", "open_routes")
    # A site on a direct rule is not the answer when DNS is the one broken.
    assert diagnose(_f(site="x.example", site_owner="direct", site_ok=False,
                       dns_ok=False)) == Finding("DNS_BAD", "reconnect")
    assert diagnose(_f(site="x.example", site_owner="server", site_ok=False,
                       dns_ok=False, tunnel_ok=True, server_reachable=True)) \
        == Finding("DNS_BAD", "reconnect")


def test_diagnose_is_pure():
    facts = _f(server_reachable=False, direct_internet=True)
    first = diagnose(facts)
    assert diagnose(facts) == first
    assert facts == _f(server_reachable=False, direct_internet=True)


# -- run() --------------------------------------------------------------------
class _Cancel:
    """Stand-in for threading.Event.

    `when` is either a bool (set from the start or not at all) or a
    zero-argument callable asked on every is_set(): once it answers True the
    event stays set, exactly like Event.set().
    """

    def __init__(self, when=False):
        self._set = when is True
        self._when = when if callable(when) else None

    def is_set(self):
        if self._when is not None and self._when():
            self._set = True
        return self._set


_HEALTHY = {
    # The healthy answer of every STEPS field. Two of them are not a plain
    # True: a guard holding is False, and a clock skew is 0 seconds.
    "default_route": True,
    "connected": True,
    "guard_holding": False,
    "xray_alive": True,
    "sub_expired": False,
    "clock_skew_s": 0.0,
    "server_reachable": True,
    "direct_internet": True,
    "tunnel_ok": True,
    "dns_ok": True,
}
assert set(_HEALTHY) == {name for name, _label in STEPS}


def _probes(**answers):
    """Probe callables returning exactly the given answers.

    A field the caller did not name gets no probe at all, so its answer stays
    None -- which is what an unmeasured field must be.
    """
    def make(value):
        def probe():
            return value
        return probe
    return {name: make(value) for name, value in answers.items()}


def test_run_reports_a_step_before_and_after_each_probe():
    seen: list[tuple[str, str]] = []
    facts, finding = run(_probes(**_HEALTHY), None,
                         on_step=lambda label, mark: seen.append((label, mark)))
    assert [name for name, _label in STEPS] == [
        "default_route", "connected", "guard_holding", "xray_alive",
        "sub_expired", "clock_skew_s", "server_reachable", "direct_internet",
        "tunnel_ok", "dns_ok"]
    assert seen[:2] == [("Your network", "running"), ("Your network", "ok")]
    # The run stopped at the last field that could still close the check
    # (tunnel_ok True with nothing bad before it): dns_ok had already been
    # read by diagnose() on the way, so it was never probed.
    assert facts.tunnel_ok is True
    assert finding == Finding("ALL_OK", "speed_test")
    # The mark of each step is what its answer means: a False reads "bad" and
    # a True reads "ok"; a 0 s skew is neither, so that step is "unknown".
    marks = dict(seen)
    assert marks["The kill switch"] == "bad"   # guard_holding False
    assert marks["Your clock"] == "unknown"    # a 0 s skew is neither
    assert seen[-1] == ("The tunnel", "ok")


def test_a_probe_that_raises_is_unknown_and_never_stops_the_run():
    calls: list[str] = []

    def boom():
        calls.append("server_reachable")
        raise OSError("no route to host")

    probes = _probes(default_route=True, connected=True, xray_alive=True,
                     sub_expired=False, guard_holding=False, clock_skew_s=0.0,
                     server_reachable=False, direct_internet=False,
                     tunnel_ok=True, dns_ok=True)
    probes["server_reachable"] = boom
    facts, finding = run(probes, None)
    assert calls == ["server_reachable"]
    assert facts.server_reachable is None
    # The raising probe left its field None, so nothing was measured about
    # the server. The run kept going and the rest answered, which is what
    # ALL_OK means here: no failure was found, and none was invented either.
    assert facts.direct_internet is False and facts.tunnel_ok is True
    assert finding == Finding("ALL_OK", "speed_test")


def test_run_stops_at_the_first_certain_finding():
    seen: list[str] = []
    probes = _probes(default_route=False, connected=True, xray_alive=True,
                     sub_expired=False, tunnel_ok=True, dns_ok=True)
    facts, finding = run(probes, None,
                         on_step=lambda label, mark: seen.append(label))
    assert finding == Finding("NO_NETWORK", "none")
    assert facts.default_route is False
    # Everything after the first certain finding is never asked.
    assert "connected" not in seen


def test_run_keeps_going_while_the_answer_is_not_certain():
    # A None leaves the finding undecided, so the run asks the rest.
    seen: list[str] = []
    probes = _probes(default_route=True, connected=True, xray_alive=True,
                     sub_expired=False, guard_holding=False, clock_skew_s=0.0,
                     server_reachable=False, direct_internet=False,
                     tunnel_ok=True, dns_ok=True)
    probes["server_reachable"] = lambda: None
    facts, finding = run(probes, None,
                         on_step=lambda label, mark: seen.append(label))
    assert facts.server_reachable is None
    # The run did not stop at the unknown: it went on to the next probe.
    assert "Your internet" in seen
    assert facts.direct_internet is False
    assert finding == Finding("ALL_OK", "speed_test")


def test_a_cancelled_run_stops_before_the_next_probe():
    seen: list[str] = []

    def on_step(label, mark):
        seen.append(label)

    # Cancelled from the start: not one probe runs.
    facts, _finding = run(_probes(default_route=True, connected=True), None,
                          on_step=on_step, cancel=_Cancel(when=True))
    assert seen == []
    assert facts.default_route is None and facts.connected is None

    # Cancelled part-way: the probes before it ran and were stored, and the
    # probe after it never ran at all.
    seen.clear()
    cancel = _Cancel(when=lambda: "Your server" in seen)
    probes = _probes(default_route=True, connected=True, xray_alive=True,
                     sub_expired=False, guard_holding=False, clock_skew_s=0.0,
                     server_reachable=True, direct_internet=True)
    facts, _finding = run(probes, None, on_step=on_step, cancel=cancel)
    assert facts.server_reachable is True
    assert facts.direct_internet is None
    assert "Your server" in seen and "Your internet" not in seen


def test_a_site_is_measured_after_the_rest_and_read_against_them():
    seen: list[str] = []
    probes = _probes(default_route=True, connected=True, xray_alive=True,
                     sub_expired=False, tunnel_ok=True, dns_ok=True,
                     server_reachable=True, direct_internet=True,
                     site_owner="direct", site_ok=False)
    facts, finding = run(probes, "example.com",
                         on_step=lambda label, mark: seen.append((label, mark)))
    assert facts.site == "example.com"
    assert facts.site_owner == "direct" and facts.site_ok is False
    assert ("That site", "running") in seen and ("That site", "bad") in seen
    # site_owner is a word, not an answer, so its step carries no mark.
    assert ("Who owns that site", "running") in seen
    assert ("Who owns that site", "ok") not in seen
    assert finding == Finding("SITE_DIRECT", "send_through_tunnel")


def test_run_without_a_site_probes_no_site():
    seen: list[str] = []
    probes = _probes(default_route=True, connected=True, xray_alive=True,
                     sub_expired=False, tunnel_ok=True, dns_ok=True,
                     server_reachable=True, direct_internet=True,
                     site_owner="direct", site_ok=False)
    facts, finding = run(probes, None,
                         on_step=lambda label, mark: seen.append(label))
    assert facts.site is None and facts.site_owner is None
    assert "That site" not in seen and "Who owns that site" not in seen
    assert finding == Finding("ALL_OK", "speed_test")


def test_site_host_keeps_only_the_host_of_a_pasted_url():
    assert site_host("https://news.example.com/a/b?c=1") == "news.example.com"
    assert site_host("example.com") == "example.com"
    assert site_host("  https://user:pw@example.com:8443/x  ") == "example.com"
    assert site_host("") == ""
    assert site_host("   ") == ""
    assert site_host("https://") == ""


def test_site_host_refuses_a_line_the_routing_page_would_drop():
    # A whitespace typo is dropped by the routing page, so the doctor must
    # not probe it as if it were a site.
    assert site_host("exa mple.com") == ""
    assert site_host("# a comment") == ""
