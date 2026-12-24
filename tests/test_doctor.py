"""The doctor: what each shape of answer means, and that an unmeasured field
is never read as a failure or as a success."""
from __future__ import annotations

import dataclasses

import pytest

from xrayui.core.doctor import CLOCK_TOLERANCE_S, FAILURES, Facts, Finding, diagnose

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
