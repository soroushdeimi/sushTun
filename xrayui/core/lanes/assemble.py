"""One planner call for every lane of both kinds.

`plan.plan()` decides which prefix belongs to which lane, and it can only do
that when it sees all of them at once: a range two lanes want is a tie, the LAN
is only taken when a lane asks for it, and a full lane is demoted by priority.
Calling it per lane, as this did before, gave every lane a table of one and so
never saw a tie at all.

This module is that one call. It builds the wants of every enabled record,
plans them together with the LAN, the foreign routes and every server address,
then hands each kind's `prepare` only its own planned routes. Neither prepare
plans anything any more.

A broken record never stops the others: each one is built on its own, a problem
of one is a line in `warnings`, and the rest run.

An OpenVPN record with no wants and nothing learned yet is not broken: it is
prepared with no routes at all, because its first connect is what learns what
the server pushes. A record that asked for ranges and got none is dropped with
its warning.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from . import machine as machine_mod
from . import ovpnrun, xraywg
from . import plan as plan_mod
from . import store as store_mod

Resolve = Callable[[str], str]

# The type one lane of either kind has: what the connection and the render
# pass about.
Lane = xraywg.Lane


@dataclass
class Assembled:
    """What one call produced: the lanes of each kind, and the warnings."""

    wg: list[xraywg.WgLane] = field(default_factory=list)
    ovpn: list[ovpnrun.OvpnLane] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def assemble(records: list[store_mod.LaneRecord],
             machine: machine_mod.MachineInput,
             server_ips: list[str],
             resolve: Resolve | None = None) -> Assembled:
    """Every enabled record planned together, then prepared.

    `machine` carries the LAN subnets and the routes another VPN owns;
    `server_ips` are the addresses that stay on the physical uplink. Never
    raises: a record that will not build drops its own lane and says why.
    """
    out = Assembled()
    wanted: list[plan_mod.Lane] = []
    # uid -> the record behind its plan, so the plan can be handed back.
    by_uid: dict[str, store_mod.LaneRecord] = {}
    for record in records:
        if not record.enabled:
            continue
        wants = _wants_of(record)
        wanted.append(plan_mod.Lane(
            uid=record.uid, kind=record.kind, name=record.name,
            wants=wants, mode=record.mode, priority=record.priority,
            allow_lan=record.allow_lan, server_ip=record.server_ip))
        by_uid[record.uid] = record

    result = plan_mod.plan(wanted, lan_subnets=machine.lan_subnets,
                           foreign_routes=[plan_mod.ForeignRoute(prefix=prefix,
                                                                 device=device)
                                           for prefix, device
                                           in machine.foreign_routes],
                           # Each lane's own server is already in `wanted`;
                           # these are the ones that stay out of every lane.
                           server_ips=[*server_ips,
                                       *(record.server_ip
                                         for record in records)])

    for uid, record in by_uid.items():
        mine = [str(route.prefix) for route in result.for_lane(uid)]
        # Every problem of this record, whatever the plan put in `lane`: a
        # foreign route is reported without one, and it still concerns this
        # lane.
        problems = [p for p in result.problems
                    if p.lane == uid or not p.lane]
        if not mine and _is_silent(record):
            # Nothing planned for it, and nothing it asked for: an OpenVPN
            # record with no wants and nothing learned yet. It is prepared
            # with no route at all -- it has to connect once to learn what
            # the server pushes, so its server addresses reach the firewall
            # lists like any other lane's. It gets no outbound and no rule.
            lane, why, notes = _prepare(record, [], problems,
                                        server_ips, resolve)
            if lane is None:
                out.warnings.append(why or f"{record.name}: the plan gave it no route")
                continue
            lane.notes = notes
            out.ovpn.append(lane)
            continue
        if not mine:
            # Nothing planned for it: a warning in one line, and no lane.
            out.warnings.append(_why(record, problems))
            continue
        lane, why, notes = _prepare(record, mine, problems,
                                    server_ips, resolve)
        if lane is None:
            out.warnings.append(why or f"{record.name}: the plan gave it no route")
            continue
        if record.kind == "wireguard":
            lane.notes = notes
            out.wg.append(lane)
        else:
            out.ovpn.append(lane)
    return out


def _is_silent(record: store_mod.LaneRecord) -> bool:
    """True when the planner had nothing to give this record: it asked for no
    range and, for an OpenVPN one, has nothing learned either. Such a record
    still gets a lane with no routes -- its first connect is what learns what
    the server pushes. A record that asked for ranges and got none stays
    dropped with its warning.
    """
    return record.kind == "openvpn" and not _wants_of(record)


def _wants_of(record: store_mod.LaneRecord) -> list[str]:
    """What this record wants: its own ranges, or for WireGuard the AllowedIPs
    of its profile, or for OpenVPN what the server pushed last time."""
    if record.kind == "wireguard":
        return xraywg.wants_of(record)
    return list(record.wants) or list(record.learned)


def _prepare(record, routes, problems, server_ips, resolve):
    """One record into a lane of its own kind, with the routes already planned
    for it. Never raises."""
    try:
        if record.kind == "wireguard":
            lane, why, notes = xraywg.prepare(record, routes, problems,
                                              server_ips, resolve)
        else:
            lane, why, notes = ovpnrun.prepare(record, routes, server_ips,
                                               problems)
    except Exception as exc:  # a broken record of one kind stops no other
        return None, f"{record.name}: {exc}", []
    return lane, why, notes


def _why(record: store_mod.LaneRecord, problems: list[plan_mod.Problem]) -> str:
    """One line, "<name>: <reason>", for the record it is about.

    A problem the planner raised for this very lane, or for no lane at all,
    keeps its sentence: it already names the lane or the prefix. A problem
    about another lane says nothing about this one and is left out.
    """
    for problem in problems:
        if problem.text and problem.lane in ("", record.uid):
            return problem.text
    return f"{record.name}: the plan gave it no route"
