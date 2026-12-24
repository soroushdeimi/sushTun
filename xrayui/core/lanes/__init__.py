"""Tunnels that run beside the main V2Ray connection: their configs, their
route plan and their saved settings.

Pure, like the rest of core/: no process is started and nothing here touches
the system. `wgconf` reads a WireGuard .conf, `ovpn` reads a .ovpn and builds
the config we run, `plan` decides which route belongs to which lane, `xraywg`
turns a lane of either kind into an outbound and a rule for Xray, and `store`
keeps the lanes on disk.
"""
