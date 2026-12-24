"""Lanes on disk: one JSON file, written 0600, with the secrets in it.

The secrets (a WireGuard private key, an OpenVPN password) live here and
nowhere else, which is why the file goes through fsio.write_private: an in-place
write truncates first, so a crash would leave a half-written file and a lane
with no key. The same .corrupt/.bak recovery core/settings.py uses is here too:
a damaged file is moved aside rather than overwritten by the next save, and the
last good copy comes back.

What is stored is our own parsed profile, not the user's file. A record holds
the parsed config, the username and the password; the original .conf/.ovpn text
is never copied, because the user's file may move or change under us.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ... import paths
from .. import fsio

# A uid is a filename-safe token. One holding "/", ".." or an absolute path
# would escape the data directory when written.
_UID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")

FILENAME = "lanes.json"
CORRUPT_SUFFIX = ".corrupt"
BACKUP_SUFFIX = ".bak"

_KINDS = ("wireguard", "openvpn")
_MODES = ("split", "full")
# The line colours a lane may hold (ui/routes_state.COLORS, repeated here
# because core/ is Qt-free and owns the value). An unknown one is dropped on
# load rather than trusted: a colour is only ever a name the UI can draw.
COLORS = ("purple", "pink", "indigo", "accent", "warn")


def _valid_uid(uid) -> bool:
    return isinstance(uid, str) and bool(_UID_RE.fullmatch(uid))


@dataclass
class LaneRecord:
    """A saved lane.

    `profile` is the parsed config we built from the user's file, validated
    again on load; `username` and `password` are the credentials. The original
    file's text is never stored: the file may move or change, and the parsed
    profile is what the lane actually runs.
    """

    uid: str = field(default_factory=lambda: uuid.uuid4().hex)
    kind: str = ""          # "wireguard" | "openvpn"
    name: str = ""
    file: str = ""
    mode: str = "split"
    priority: int = 0
    allow_lan: bool = False
    wants: list[str] = field(default_factory=list)
    # What the server pushed on the last run, learned because `wants` was
    # empty. The default route is never learned: a split lane asking for it
    # would be refused, and a full lane gets it anyway.
    learned: list[str] = field(default_factory=list)
    server_ip: str = ""
    enabled: bool = True
    profile: dict = field(default_factory=dict)
    username: str = ""
    password: str = field(default="", repr=False)
    # The line colour the Routes page shows this lane with: one of
    # routes_state.COLORS, or "" for none yet. Validated on load, and a
    # record saved before it existed still loads ("" then).
    color: str = ""

    def __repr__(self) -> str:
        # The password and the username stay out: this object ends up in a log
        # line and a traceback sooner or later.
        return (f"LaneRecord(uid={self.uid!r}, kind={self.kind!r}, "
                f"name={self.name!r}, file={self.file!r}, mode={self.mode!r}, "
                f"priority={self.priority}, allow_lan={self.allow_lan}, "
                f"wants={self.wants!r}, server_ip={self.server_ip!r}, "
                f"enabled={self.enabled}, color={self.color!r})")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> LaneRecord | None:
        """None for an entry we cannot use: a wrong type anywhere, or a uid
        that would not survive being written back."""
        if not isinstance(data, dict):
            return None
        if not _valid_uid(data.get("uid", "")):
            return None
        kind = data.get("kind", "")
        if kind not in _KINDS:
            return None
        try:
            record = cls(
                uid=data["uid"],
                kind=kind,
                name=str(data.get("name", "")),
                file=str(data.get("file", "")),
                mode=data.get("mode", "split"),
                priority=int(data.get("priority", 0)),
                allow_lan=bool(data.get("allow_lan", False)),
                wants=[str(w) for w in (data.get("wants") or [])],
                learned=_learned(data.get("learned")),
                server_ip=str(data.get("server_ip", "")),
                enabled=bool(data.get("enabled", True)),
                profile=_profile(data.get("profile")),
                username=str(data.get("username", "")),
                password=str(data.get("password", "")),
                color=_color(data.get("color", "")),
            )
        except (TypeError, ValueError):
            return None
        return record if record.mode in _MODES else None


def _profile(value) -> dict:
    """The stored profile, or {} when it is not a dict. A profile is data, so
    anything else in that field is dropped rather than trusted."""
    return dict(value) if isinstance(value, dict) else {}


def _color(value) -> str:
    """One known line colour, or "". A record saved before colours existed
    has no such key, and an unknown one is dropped rather than trusted."""
    return value if value in COLORS else ""


def _learned(value) -> list[str]:
    """The learned ranges, or [] when there is nothing usable.

    `learned` is ours, not the user's: a field this build did not write yet, a
    bad CIDR or the default route cost the learning, never the record. The
    default test matches plan._is_default (a /0, or one of its /1 and /2
    halves), because a split lane asking for one is refused there anyway.
    """
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for raw in value:
        if not isinstance(raw, str):
            continue
        try:
            net = ipaddress.ip_network(raw.strip(), strict=False)
        except ValueError:
            continue
        if net.prefixlen in (0, 1, 2):
            continue
        text = str(net)
        if text not in out:
            out.append(text)
    return out


class LaneStore:
    """list / get / save / delete over one private JSON file."""

    def __init__(self, directory: Path | str | None = None) -> None:
        self.file = Path(directory) / FILENAME if directory is not None \
            else paths.base_dir() / FILENAME

    def list(self) -> list[LaneRecord]:
        """Every usable lane, in file order.

        A damaged file is moved to `lanes.json.corrupt` and the last good copy
        (`lanes.json.bak`) is put back, so one truncated write does not lose
        every lane. A file that could not be read at all keeps its name: a
        permission error says nothing about its contents. One unreadable entry
        inside a good file costs only that entry.
        """
        raw, unreadable = self._read()
        if raw is not None:
            return [rec for rec in (LaneRecord.from_dict(item) for item in raw)
                    if rec is not None]
        if unreadable:
            return []
        return self._recover()

    def _read(self) -> tuple[list | None, bool]:
        """(the parsed list, unreadable). `unreadable` says the file could not
        be read at all, which is not corruption."""
        try:
            text = self.file.read_text(encoding="utf-8")
        except OSError:
            return None, True
        try:
            data = json.loads(text)
        except ValueError:
            return None, False
        return (data if isinstance(data, list) else None), False

    def _recover(self) -> list[LaneRecord]:
        """Move the damaged file aside and fall back to the backup."""
        try:
            os.replace(self.file, self.file.with_name(self.file.name + CORRUPT_SUFFIX))
        except OSError:
            pass
        backup = self.file.with_name(self.file.name + BACKUP_SUFFIX)
        try:
            data = json.loads(backup.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        # Put it back, or the next list() would find no file and return [].
        try:
            fsio.write_private(self.file, json.dumps(data, indent=2,
                                                     ensure_ascii=False))
        except OSError:
            pass
        return [rec for rec in (LaneRecord.from_dict(item) for item in data)
                if rec is not None]

    def get(self, uid: str) -> LaneRecord | None:
        return next((rec for rec in self.list() if rec.uid == uid), None)

    def save(self, record: LaneRecord) -> LaneRecord:
        """Replace the entry with this uid, or add it. The others are kept:
        they are re-read from the file, so a save never drops a lane this
        process has not seen. An entry we cannot parse is written back as it
        is rather than deleted."""
        record.uid = record.uid if _valid_uid(record.uid) else uuid.uuid4().hex
        items = self._items()
        kept = [item for item in items
                if not (isinstance(item, dict) and item.get("uid") == record.uid)]
        new = [*kept, record.to_dict()]
        # Keep the copy being replaced, so the next truncated write can
        # recover from it. Only when there is something to keep: an empty
        # first write has no previous copy.
        self._backup(items or new)
        self._write(new)
        return record

    def delete(self, uid: str) -> None:
        items = self._items()
        self._backup(items)
        self._write([item for item in items
                     if not (isinstance(item, dict) and item.get("uid") == uid)])

    def _backup(self, items: list) -> None:
        """Keep the copy being replaced, so a truncated write recovers."""
        if not items:
            return
        fsio.write_private(
            self.file.with_name(self.file.name + BACKUP_SUFFIX),
            json.dumps(items, indent=2, ensure_ascii=False))

    def _items(self) -> list:
        """The raw entries, parsed or not. A save must not drop an entry it
        cannot read: the user's file may hold something this build does not
        understand yet, and deleting it would lose their lane.

        A damaged file is moved aside first, so the save writes a good file
        and the corrupt bytes survive under their own name.
        """
        raw, unreadable = self._read()
        if raw is None and not unreadable:
            self._recover()
            raw, _unreadable = self._read()
        if raw is None:
            raw = self._backup_items()
        return raw

    def _backup_items(self) -> list:
        backup = self.file.with_name(self.file.name + BACKUP_SUFFIX)
        try:
            data = json.loads(backup.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return data if isinstance(data, list) else []

    def _write(self, items: list) -> None:
        # The file being replaced is already in .bak (save/delete wrote it);
        # writing it again here would make the backup of a backup.
        fsio.write_private(
            self.file,
            json.dumps(items, indent=2, ensure_ascii=False),
        )
