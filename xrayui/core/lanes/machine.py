"""What this machine's network looks like, for the lane planner.

One function: `lanes_input()`. It reads `core.netview` -- the on-link subnets
of the machine's uplink, and the routes other VPNs own -- and hands them to
the planner. Only reads: no command is run here that netview does not already
run.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import netview


@dataclass
class MachineInput:
    """What the planner needs to know about the machine it runs on."""

    lan_subnets: list[str] = field(default_factory=list)
    foreign_routes: list[tuple[str, str]] = field(default_factory=list)


def lanes_input() -> MachineInput:
    """The LAN subnets and the foreign routes, or empty lists.

    Never raises: a machine with no readable network gives empty lists, and
    the lanes then run as if nothing were on the LAN -- which is the safe
    answer, because a lane that asks for a range still gets it.
    """
    try:
        snapshot = netview.snapshot()
    except Exception:  # a wedged command must not stop the connect
        return MachineInput()
    lan = [str(net) for net in netview.lan_networks(snapshot)]
    foreign = [(route.dest, route.iface) for route in snapshot.routes
               if route.owner == "vpn" and not route.blocked]
    return MachineInput(lan_subnets=lan, foreign_routes=foreign)
