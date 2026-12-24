"""The doctor: what each shape of answer means, and that an unmeasured field
is never read as a failure."""
from __future__ import annotations

import pytest

from xrayui.core.doctor import CLOCK_TOLERANCE_S, Facts, Finding, diagnose


def _f(**over) -> Facts:
    return Facts(**over)


def test_an_empty_facts_is_the_all_ok_case():
    """Nothing was measured: no failure is claimed, and there is no site."""
    assert diagnose(_f()) == Finding("ALL_OK", "speed_test")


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


def test_two_failures_at_once_give_the_earlier_finding():
    # No route beats a held guard, which beats a dead core.
    assert diagnose(_f(default_route=False, guard_holding=True,
                       xray_alive=False)) == Finding("NO_NETWORK", "none")
    assert diagnose(_f(guard_holding=True, xray_alive=False)) \
        == Finding("GUARD_HOLDS", "reconnect")


def test_a_none_never_counts_as_a_failure():
    # Unmeasured everywhere: nothing is called dead.
    assert diagnose(Facts(server_reachable=None, tunnel_ok=None, dns_ok=None)) \
        == Finding("ALL_OK", "speed_test")
    # A server the protocol cannot be probed for is not "unreachable".
    assert diagnose(_f(server_reachable=None, direct_internet=True)) \
        == Finding("ALL_OK", "speed_test")
    # The tunnel's own answer is unknown: no TUNNEL_DEAD.
    assert diagnose(_f(server_reachable=True, tunnel_ok=None)) \
        == Finding("ALL_OK", "speed_test")


def test_a_clock_inside_the_tolerance_is_not_a_finding():
    facts = _f(clock_skew_s=CLOCK_TOLERANCE_S, tunnel_ok=False)
    assert diagnose(facts) == Finding("ALL_OK", "speed_test")


def test_a_wrong_clock_with_a_working_tunnel_is_not_a_finding():
    facts = _f(clock_skew_s=CLOCK_TOLERANCE_S + 1, tunnel_ok=True)
    assert diagnose(facts) == Finding("ALL_OK", "speed_test")


def test_a_site_with_no_owner_is_never_a_site_finding():
    # A site whose owner could not be read: only the rest of the checks speak.
    assert diagnose(_f(site="x.example", site_owner=None, site_ok=False,
                       dns_ok=False)) == Finding("DNS_BAD", "reconnect")


def test_an_unmeasured_site_answer_is_not_a_refusal():
    # The site's own probe failed to answer: nothing else is proven either.
    assert diagnose(_f(site="x.example", site_owner="server", site_ok=None)) \
        == Finding("SITE_OK", "none")


def test_a_blocked_site_beats_its_other_answers():
    facts = _f(site="x.example", site_owner="block", site_ok=True, dns_ok=False)
    assert diagnose(facts) == Finding("SITE_BLOCKED", "open_routes")


def test_diagnose_is_pure():
    facts = _f(server_reachable=False, direct_internet=True)
    first = diagnose(facts)
    assert diagnose(facts) == first
    assert facts == _f(server_reachable=False, direct_internet=True)
