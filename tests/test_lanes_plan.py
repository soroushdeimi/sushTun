"""The route plan: longest prefix, one full lane, the loop cut, the LAN,
foreign routes, the bypass, and a seeded property check."""
from __future__ import annotations

import ipaddress
import random

import pytest

from xrayui.core.lanes.plan import FULL_V4, FULL_V6, ForeignRoute, Lane, Plan, plan

LAN = ["192.168.1.0/24", "10.0.0.0/8"]


def prefixes(p: Plan) -> list[str]:
    return [r.prefix for r in p.routes]


def owners(p: Plan) -> dict[str, str]:
    return {r.prefix: r.lane for r in p.routes}


def _problem_keys(p: Plan) -> list[tuple]:
    """Problems as sortable tuples: a Problem has no ordering of its own."""
    return sorted((x.code, x.lane, x.prefix, x.other, x.text)
                  for x in p.problems)


# --- longest prefix wins -----------------------------------------------------
def test_two_prefixes_of_different_lengths_are_both_planned():
    # 10.0.0.0/8 and 10.1.0.0/16 are different prefixes, so each lane keeps
    # its own; longest-prefix match decides at run time which one a packet
    # follows. Neither is dropped for the other. 10.0.0.0/8 is a LAN range
    # here, so both lanes ask for the LAN too.
    p = plan([Lane(uid="a", kind="wireguard", name="A",
                   wants=["10.0.0.0/8", "10.1.0.0/16"], priority=0,
                   allow_lan=True),
              Lane(uid="b", kind="wireguard", name="B",
                   wants=["10.1.0.0/16"], priority=0, allow_lan=True)],
             lan_subnets=LAN)
    assert owners(p)["10.0.0.0/8"] == "a"
    assert owners(p)["10.1.0.0/16"] == "a"  # A wants both, and wins the tie


def test_the_higher_priority_lane_gets_the_prefix_both_want():
    # Only 10.1.0.0/16 is wanted by both, so B (higher priority) gets it and
    # A does not; 10.0.0.0/8 is A's alone. It is a LAN range too, so both
    # lanes ask for the LAN.
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8", "10.1.0.0/16"],
                   priority=1, allow_lan=True),
              Lane(uid="b", name="B", wants=["10.1.0.0/16"], priority=5,
                   allow_lan=True)],
             lan_subnets=LAN)
    assert owners(p)["10.1.0.0/16"] == "b"
    assert owners(p)["10.0.0.0/8"] == "a"
    assert any(x.code == "shared-prefix" for x in p.problems)


def test_the_same_prefix_in_two_lanes_is_a_problem_naming_both():
    p = plan([Lane(uid="a", name="Alpha", wants=["10.0.0.0/8"], priority=0),
              Lane(uid="b", name="Beta", wants=["10.0.0.0/8"], priority=0)])
    assert len(p.problems) == 1
    assert "Alpha" in p.problems[0].text and "Beta" in p.problems[0].text
    assert prefixes(p) == ["10.0.0.0/8"]


def test_the_lower_priority_lane_does_not_get_a_shared_prefix():
    p = plan([Lane(uid="a", name="Winner", wants=["10.0.0.0/8"], priority=5),
              Lane(uid="b", name="Loser", wants=["10.0.0.0/8"], priority=1)])
    assert owners(p) == {"10.0.0.0/8": "a"}
    assert "Loser" in p.problems[0].text
    assert "priority 1" in p.problems[0].text


def test_a_tie_is_broken_by_uid_so_the_output_is_deterministic():
    first = plan([Lane(uid="z", name="Z", wants=["10.0.0.0/8"], priority=0),
                  Lane(uid="a", name="A", wants=["10.0.0.0/8"], priority=0)])
    second = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"], priority=0),
                   Lane(uid="z", name="Z", wants=["10.0.0.0/8"], priority=0)])
    assert owners(first) == owners(second)
    assert list(owners(first)) == ["10.0.0.0/8"]


# --- one full lane -----------------------------------------------------------
def test_a_full_lane_gets_the_two_v4_halves_and_the_two_v6_halves():
    p = plan([Lane(uid="f", kind="wireguard", name="Full", mode="full",
                   wants=["0.0.0.0/0", "::/0"])])
    for prefix in FULL_V4:
        assert prefix in prefixes(p)
    for prefix in FULL_V6:
        assert prefix in prefixes(p)
    assert not p.problems


def test_two_full_lanes_leave_one_full_and_the_other_split():
    p = plan([Lane(uid="a", name="A", mode="full", wants=["0.0.0.0/0"]),
              Lane(uid="b", name="B", mode="full", wants=["0.0.0.0/0"])])
    assert any(x.code == "too-many-full" for x in p.problems)
    assert any(x.code == "demote-full" for x in p.problems)
    assert prefixes(p).count("0.0.0.0/1") == 1


def test_the_higher_priority_full_lane_stays_full():
    p = plan([Lane(uid="a", name="Loser", mode="full", priority=1,
                   wants=["0.0.0.0/0"]),
              Lane(uid="b", name="Winner", mode="full", priority=9,
                   wants=["0.0.0.0/0"])])
    full = [r for r in p.routes if r.prefix in FULL_V4]
    assert {r.lane for r in full} == {"b"}


def test_an_unknown_mode_is_a_problem():
    p = plan([Lane(uid="a", name="A", mode="everything", wants=["10.0.0.0/8"])])
    assert any(x.code == "bad-mode" for x in p.problems)
    assert prefixes(p) == []


def test_a_split_lane_takes_no_default():
    p = plan([Lane(uid="a", name="A", mode="split", wants=["10.0.0.0/8"])])
    assert "0.0.0.0/1" not in prefixes(p)
    assert "128.0.0.0/1" not in prefixes(p)


# --- the loop ----------------------------------------------------------------
def test_a_lane_never_routes_to_its_own_server():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             server_ips=["10.0.0.1"])
    assert p.bypass == ["10.0.0.1"]
    assert "10.0.0.1/32" not in prefixes(p)


def test_a_server_address_becomes_a_host_route_and_wins():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"], priority=0)],
             server_ips=["10.0.0.1", "2001:db8::1"])
    assert p.bypass == ["10.0.0.1", "2001:db8::1"]
    # The /8 stays: it is not split to cut the server out.
    assert "10.0.0.0/8" in prefixes(p)


def test_a_lane_that_wants_exactly_its_own_server_loses_it():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.1/32"], server_ip="10.0.0.1")])
    assert prefixes(p) == []
    assert any(x.code == "own-server" for x in p.problems)


def test_a_prefix_that_covers_a_server_stays_with_its_lane():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             server_ips=["10.0.0.1"])
    # The server is not cut out of the /8: it goes to bypass as a /32 and
    # wins by longest prefix, so the lane keeps its whole prefix.
    assert prefixes(p) == ["10.0.0.0/8"]
    assert p.bypass == ["10.0.0.1"]
    assert not p.problems


def test_the_main_connection_server_is_a_bypass_too():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             server_ips=["203.0.113.10"])
    assert p.bypass == ["203.0.113.10"]
    assert "10.0.0.0/8" in prefixes(p)


def test_an_ipv6_server_is_a_v6_host_route():
    p = plan([Lane(uid="a", name="A", wants=["2001:db8::/32"])],
             server_ips=["2001:db8::1"])
    assert p.bypass == ["2001:db8::1"]


# --- the LAN -----------------------------------------------------------------
def test_the_lan_is_not_taken_unless_the_lane_asks():
    p = plan([Lane(uid="a", name="A", wants=LAN)], lan_subnets=LAN)
    assert prefixes(p) == []
    assert sum(x.code == "lan-not-asked" for x in p.problems) == len(LAN)


def test_a_lane_that_asks_for_the_lan_gets_it():
    p = plan([Lane(uid="a", name="A", wants=LAN, allow_lan=True)],
             lan_subnets=LAN)
    assert prefixes(p) == sorted(LAN)
    assert not any(x.code == "lan-not-asked" for x in p.problems)


def test_a_prefix_outside_the_lan_is_taken_either_way():
    plain = plan([Lane(uid="a", name="A", wants=["172.16.0.0/12"])], lan_subnets=LAN)
    asking = plan([Lane(uid="a", name="A", wants=["172.16.0.0/12"],
                        allow_lan=True)], lan_subnets=LAN)
    assert prefixes(plain) == prefixes(asking) == ["172.16.0.0/12"]


def test_the_lan_check_is_per_family():
    p = plan([Lane(uid="a", name="A", wants=["fd00::/8"], allow_lan=True)],
             lan_subnets=["fd00::/8"])
    assert prefixes(p) == ["fd00::/8"]


# --- foreign routes ----------------------------------------------------------
def test_a_foreign_default_does_not_stop_a_split_lane():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    assert prefixes(p) == ["10.0.0.0/8"]
    assert any(x.other == "tun0" for x in p.problems)


def test_a_foreign_default_is_reported_once_per_device_not_per_prefix():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8", "172.16.0.0/12"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    assert sum(x.other == "tun0" for x in p.problems) == 1


def test_a_foreign_default_refuses_a_full_lane():
    p = plan([Lane(uid="a", name="A", mode="full", wants=["0.0.0.0/0"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    assert any(x.code == "foreign-default" and x.other == "tun0"
               for x in p.problems)
    # A full lane refused the default gets no default routes at all.
    assert prefixes(p) == []


def test_a_foreign_prefix_inside_ours_wins_on_its_own():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             foreign_routes=[ForeignRoute("10.1.0.0/16", "tun0")])
    assert prefixes(p) == ["10.0.0.0/8"]
    assert any(x.code == "foreign-inside" and x.other == "tun0"
               for x in p.problems)


def test_a_lane_prefix_inside_a_foreign_prefix_is_dropped():
    p = plan([Lane(uid="a", name="A", wants=["10.1.0.0/16"])],
             foreign_routes=[ForeignRoute("10.0.0.0/8", "tun0")])
    assert prefixes(p) == []
    assert any(x.code == "foreign-prefix" and x.prefix == "10.1.0.0/16"
             and x.other == "tun0" for x in p.problems)


def test_an_equal_foreign_prefix_is_dropped():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             foreign_routes=[ForeignRoute("10.0.0.0/8", "tun0")])
    assert prefixes(p) == []
    assert any(x.code == "foreign-prefix" and x.other == "tun0"
             for x in p.problems)


def test_a_disjoint_foreign_prefix_changes_nothing():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             foreign_routes=[ForeignRoute("192.168.0.0/16", "tun0")])
    assert prefixes(p) == ["10.0.0.0/8"]
    assert not p.problems


def test_two_foreign_devices_are_each_named():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8", "192.168.0.0/16"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0"),
                             ForeignRoute("0.0.0.0/0", "utun3")])
    assert sum(x.other == "tun0" for x in p.problems) == 1
    assert sum(x.other == "utun3" for x in p.problems) == 1


# --- families, duplicates, determinism ---------------------------------------
def test_v4_and_v6_are_planned_separately():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8", "fd00::/8"],
                   allow_lan=True)],
             lan_subnets=["10.0.0.0/8"])
    assert owners(p) == {"10.0.0.0/8": "a", "fd00::/8": "a"}
    assert {r.family for r in p.routes} == {4, 6}


def test_a_full_lane_gets_both_families_when_it_wants_ipv6():
    # A full lane always gets the IPv4 halves, and the IPv6 halves
    # when it wants any IPv6.
    p = plan([Lane(uid="a", name="A", mode="full", wants=["::/0"])])
    assert set(FULL_V4) <= set(prefixes(p))
    assert set(FULL_V6) <= set(prefixes(p))


def test_no_duplicate_prefixes_ever():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8", "10.0.0.0/8"]),
              Lane(uid="b", name="B", wants=["10.0.0.0/8"])])
    assert len(prefixes(p)) == len(set(prefixes(p)))


def test_the_output_is_sorted_and_stable():
    lanes = [Lane(uid="b", name="B", wants=["172.16.0.0/12"]),
             Lane(uid="a", name="A", wants=["10.0.0.0/8", "192.168.0.0/16"])]
    first = plan(lanes)
    second = plan(list(reversed(lanes)))
    assert prefixes(first) == prefixes(second)
    assert prefixes(first) == sorted(
        prefixes(first), key=lambda x: (ipaddress.ip_network(x).version,
                                        ipaddress.ip_network(x).prefixlen, x))


def test_a_bad_cidr_is_a_problem_not_a_crash():
    p = plan([Lane(uid="a", name="A", wants=["not-a-cidr", "10.0.0.0/8"])])
    assert any(x.code == "bad-cidr" for x in p.problems)
    assert prefixes(p) == ["10.0.0.0/8"]


def test_no_lanes_gives_an_empty_plan():
    p = plan([])
    assert p.routes == [] and p.problems == [] and p.bypass == []


def test_for_lane_finds_one_lanes_routes():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"]),
              Lane(uid="b", name="B", wants=["192.168.0.0/16"])])
    assert [r.prefix for r in p.for_lane("a")] == ["10.0.0.0/8"]
    assert p.for_lane("nobody") == []


def test_a_route_string_is_its_prefix():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])])
    assert str(p.routes[0]) == "10.0.0.0/8"


# --- property style, seeded --------------------------------------------------
_CIDRS = ["10.0.0.0/8", "10.1.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
          "192.168.1.0/24", "100.64.0.0/10", "203.0.113.0/24",
          "fd00::/8", "fd00:1::/32", "2001:db8::/32"]
_SERVERS = ["10.0.0.1", "192.168.1.5", "2001:db8::9"]


def _random_lanes(rng: random.Random, count: int) -> list[Lane]:
    lanes = []
    for n in range(count):
        wants = rng.sample(_CIDRS, rng.randint(1, 4))
        lanes.append(Lane(uid=f"lane{n}", kind="wireguard", name=f"L{n}",
                          wants=wants,
                          mode="full" if rng.random() < 0.15 else "split",
                          priority=rng.randint(0, 3),
                          allow_lan=rng.random() < 0.3))
    return lanes


@pytest.mark.parametrize("seed", range(25))
def test_every_address_goes_to_exactly_one_lane(seed):
    rng = random.Random(seed)
    lanes = _random_lanes(rng, rng.randint(1, 6))
    p = plan(lanes, lan_subnets=LAN, server_ips=_SERVERS)
    # No prefix twice, and no prefix owned by two lanes.
    assert len({(r.family, r.prefix) for r in p.routes}) == len(p.routes)
    assert len({r.prefix for r in p.routes}) == len(p.routes)


def _longest(routes: list, addr) -> str | None:
    """Which route the kernel would pick for `addr`: the longest prefix that
    contains it, bypass winning a tie because it is the more specific form."""
    best, best_len = None, -1
    for route in routes:
        net = ipaddress.ip_network(route, strict=False)
        if net.version != addr.version or addr not in net:
            continue
        if net.prefixlen > best_len:
            best, best_len = route, net.prefixlen
    return best


@pytest.mark.parametrize("seed", range(25))
def test_no_server_ip_sits_inside_a_lane_route(seed):
    """By longest-prefix match over routes + bypass, every server address
    resolves to its bypass entry, never to a lane's broader prefix."""
    rng = random.Random(seed)
    lanes = _random_lanes(rng, rng.randint(1, 6))
    p = plan(lanes, lan_subnets=LAN, server_ips=_SERVERS)
    for addr_text in _SERVERS:
        addr = ipaddress.ip_address(addr_text)
        assert addr_text in p.bypass
        chosen = _longest([r.prefix for r in p.routes] + p.bypass, addr)
        assert chosen == addr_text, \
            f"{addr_text} resolved to {chosen}, not to its own bypass entry"


@pytest.mark.parametrize("seed", range(25))
def test_the_plan_is_deterministic_for_the_same_seed(seed):
    rng = random.Random(seed)
    lanes = _random_lanes(rng, 4)
    first = plan(list(lanes), lan_subnets=LAN, server_ips=_SERVERS)
    second = plan(list(lanes), lan_subnets=LAN, server_ips=_SERVERS)
    assert prefixes(first) == prefixes(second)
    assert owners(first) == owners(second)
    assert _problem_keys(first) == _problem_keys(second)


@pytest.mark.parametrize("seed", range(25))
def test_every_planned_prefix_is_a_real_cidr(seed):
    rng = random.Random(seed)
    lanes = _random_lanes(rng, 5)
    p = plan(lanes, lan_subnets=LAN, server_ips=_SERVERS)
    for route in p.routes:
        net = ipaddress.ip_network(route.prefix, strict=False)
        assert net.version == route.family


# --- A full lane always gets the IPv4 halves --------------------
def test_a_full_lane_with_no_wants_still_gets_the_default():
    p = plan([Lane(uid="f", name="F", mode="full", wants=[])])
    assert prefixes(p) == list(FULL_V4)
    assert not p.problems


def test_a_full_lane_with_only_v4_wants_gets_the_v4_halves():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["10.0.0.0/8"])])
    assert set(FULL_V4) <= set(prefixes(p))
    assert "10.0.0.0/8" in prefixes(p)


def test_a_full_lane_that_wants_ipv6_gets_both_families():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["10.0.0.0/8", "::/0"])])
    assert list(FULL_V4) in [prefixes(p)[:2]] or set(FULL_V4) <= set(prefixes(p))
    assert set(FULL_V6) <= set(prefixes(p))


def test_a_full_lanes_own_default_does_not_also_appear_as_a_route():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["0.0.0.0/0"])])
    assert "0.0.0.0/0" not in prefixes(p)
    assert "0.0.0.0/1" in prefixes(p)


def test_a_full_lanes_own_half_does_not_also_appear_as_a_route():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["0.0.0.0/1"])])
    assert prefixes(p).count("0.0.0.0/1") == 1


def test_a_full_lanes_v6_default_does_not_also_appear():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["::/0"])])
    assert "::/0" not in prefixes(p)
    assert "::/1" in prefixes(p)


# --- A foreign default refuses a full lane ----------------------
def test_a_full_lane_is_refused_while_another_vpn_holds_the_default():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["0.0.0.0/0"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    assert prefixes(p) == []
    assert any(x.other == "tun0" for x in p.problems)


def test_a_foreign_default_halves_also_refuse_a_full_lane():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["0.0.0.0/0"])],
             foreign_routes=[ForeignRoute("0.0.0.0/1", "tun0")])
    assert prefixes(p) == []


def test_a_split_lane_still_runs_beside_a_foreign_default():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    assert prefixes(p) == ["10.0.0.0/8"]


# --- A split lane asking for the default -----------------------
def test_a_split_lane_asking_for_the_default_is_a_problem():
    p = plan([Lane(uid="a", name="A", wants=["0.0.0.0/0"])])
    assert prefixes(p) == []
    assert any(x.code == "split-wants-default" for x in p.problems)


def test_a_split_lane_asking_for_a_half_of_the_default_is_a_problem():
    p = plan([Lane(uid="a", name="A", wants=["128.0.0.0/1"])])
    assert prefixes(p) == []
    assert any(x.code == "split-wants-default" for x in p.problems)


def test_a_full_lane_asking_for_the_default_is_fine():
    p = plan([Lane(uid="f", name="F", mode="full", wants=["0.0.0.0/0"])])
    assert not any(x.code == "split-wants-default" for x in p.problems)


# --- Another lane's server is dropped --------------------------
def test_a_lane_asking_for_another_lanes_server_is_dropped():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"], server_ip="10.0.0.1"),
              Lane(uid="b", name="B", wants=["10.0.0.1/32"])])
    assert owners(p).get("10.0.0.1/32") is None
    assert any(x.code in ("own-server", "other-server", "server-in-bypass")
             for x in p.problems)


def test_a_lane_asking_for_an_address_in_server_ips_is_dropped():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.1/32"])],
             server_ips=["10.0.0.1"])
    assert prefixes(p) == []
    assert any(x.code in ("own-server", "other-server", "server-in-bypass")
             for x in p.problems)


def test_an_ipv6_server_address_is_dropped_too():
    p = plan([Lane(uid="a", name="A", wants=["2001:db8::9/128"])],
             server_ips=["2001:db8::9"])
    assert prefixes(p) == []


# --- Problems as data ------------------------------------------
def test_a_problem_carries_its_code_and_lane():
    p = plan([Lane(uid="a", name="A", wants=["0.0.0.0/0"])])
    assert len(p.problems) == 1
    problem = p.problems[0]
    assert problem.code == "split-wants-default"
    assert problem.lane == "a"
    assert problem.text


def test_a_shared_prefix_problem_names_both_lanes():
    p = plan([Lane(uid="a", name="Alpha", wants=["10.0.0.0/8"], priority=5),
              Lane(uid="b", name="Beta", wants=["10.0.0.0/8"], priority=1)])
    problem = p.problems[0]
    assert problem.code == "shared-prefix"
    assert problem.lane == "b"
    assert problem.prefix == "10.0.0.0/8"
    assert problem.other == "a"
    assert "Alpha" in problem.text and "Beta" in problem.text


def test_a_full_lane_problem_names_the_lanes():
    p = plan([Lane(uid="a", name="A", mode="full", wants=[]),
              Lane(uid="b", name="B", mode="full", wants=[])])
    codes = {x.code for x in p.problems}
    assert "too-many-full" in codes


def test_a_foreign_default_problem_names_the_device():
    p = plan([Lane(uid="f", name="F", mode="full", wants=[])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    problem = next(x for x in p.problems if x.code == "foreign-default")
    assert problem.other == "tun0"
    assert "tun0" in problem.text


def test_a_lan_problem_names_the_lane_and_the_prefix():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             lan_subnets=["10.0.0.0/8"])
    problem = next(x for x in p.problems if x.code == "lan-not-asked")
    assert problem.lane == "a"
    assert problem.prefix == "10.0.0.0/8"


def test_every_problem_has_a_code_and_text():
    rng = random.Random(7)
    lanes = _random_lanes(rng, 6)
    p = plan(lanes, lan_subnets=LAN, server_ips=_SERVERS,
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    for problem in p.problems:
        assert problem.code
        assert problem.text
        assert isinstance(problem.lane, str)


def test_problems_are_stable_across_two_runs():
    rng = random.Random(11)
    lanes = _random_lanes(rng, 5)
    first = plan(list(lanes), lan_subnets=LAN, server_ips=_SERVERS)
    second = plan(list(lanes), lan_subnets=LAN, server_ips=_SERVERS)
    assert [x.code for x in first.problems] == [x.code for x in second.problems]
    assert [x.text for x in first.problems] == [x.text for x in second.problems]


def test_a_bad_mode_is_a_problem_with_a_code():
    p = plan([Lane(uid="a", name="A", mode="everything", wants=["10.0.0.0/8"])])
    assert any(x.code == "bad-mode" for x in p.problems)


def test_a_bad_cidr_is_a_problem_with_a_code():
    p = plan([Lane(uid="a", name="A", wants=["not-a-cidr"])])
    assert any(x.code == "bad-cidr" for x in p.problems)


def test_a_foreign_prefix_problem_names_the_prefix():
    p = plan([Lane(uid="a", name="A", wants=["10.1.0.0/16"])],
             foreign_routes=[ForeignRoute("10.0.0.0/8", "tun0")])
    problem = next(x for x in p.problems if x.code == "foreign-prefix")
    assert problem.prefix == "10.1.0.0/16"
    assert problem.other == "tun0"


def test_a_server_address_problem_names_the_prefix():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.1/32"], server_ip="10.0.0.1")])
    problem = next(x for x in p.problems if x.code == "own-server")
    assert problem.prefix == "10.0.0.1/32"
    assert problem.lane == "a"


# --- One problem per lane and cause -----------------------------
def test_a_full_lane_wanting_the_default_is_reported_once():
    p = plan([Lane(uid="a", name="A", mode="full", wants=["0.0.0.0/0"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    defaults = [x for x in p.problems if x.code == "foreign-default"]
    assert len(defaults) == 1


def test_a_split_lane_is_not_reported_for_the_foreign_default_twice():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8", "172.16.0.0/12"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    defaults = [x for x in p.problems if x.code == "foreign-default"]
    assert len(defaults) == 1


def test_two_full_lanes_are_each_reported_once():
    # Two full lanes: one is demoted to split before the foreign default is
    # considered, so only the lane that stays full is refused it -- once.
    p = plan([Lane(uid="a", name="A", mode="full", wants=["0.0.0.0/0"]),
              Lane(uid="b", name="B", mode="full", wants=["0.0.0.0/0"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    defaults = [x for x in p.problems if x.code == "foreign-default"]
    assert len(defaults) == 1
    assert defaults[0].lane == "a"
    assert any(x.code == "demote-full" for x in p.problems)


def test_two_foreign_devices_are_each_reported_once():
    p = plan([Lane(uid="a", name="A", mode="full", wants=["0.0.0.0/0"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0"),
                             ForeignRoute("0.0.0.0/0", "utun3")])
    defaults = [x for x in p.problems if x.code == "foreign-default"]
    assert len(defaults) == 1
    assert defaults[0].other == "tun0, utun3"


def test_a_foreign_half_default_is_reported_once():
    p = plan([Lane(uid="a", name="A", mode="full", wants=["0.0.0.0/0"])],
             foreign_routes=[ForeignRoute("0.0.0.0/1", "tun0")])
    defaults = [x for x in p.problems if x.code == "foreign-default"]
    assert len(defaults) == 1


def test_a_foreign_default_and_a_foreign_prefix_are_different_causes():
    p = plan([Lane(uid="a", name="A", wants=["10.0.0.0/8"])],
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0"),
                             ForeignRoute("10.1.0.0/16", "tun0")])
    assert sum(x.code == "foreign-default" for x in p.problems) == 1
    assert sum(x.code == "foreign-inside" for x in p.problems) == 1


def test_every_problem_code_appears_once_per_lane_and_cause():
    rng = random.Random(3)
    lanes = _random_lanes(rng, 5)
    p = plan(lanes, lan_subnets=LAN, server_ips=_SERVERS,
             foreign_routes=[ForeignRoute("0.0.0.0/0", "tun0")])
    seen: set[tuple] = set()
    for problem in p.problems:
        key = (problem.code, problem.lane, problem.prefix, problem.other)
        assert key not in seen, f"duplicate problem: {problem}"
        seen.add(key)
