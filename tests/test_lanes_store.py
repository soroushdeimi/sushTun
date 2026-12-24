"""The lane store: 0600, atomic, and a damaged file costs one lane not all."""
from __future__ import annotations

import json
import os
import stat

import pytest

from xrayui.core.lanes import store


@pytest.fixture
def dirpath(tmp_path):
    return tmp_path / "lanes"


def record(**kw):
    kw.setdefault("kind", "wireguard")
    kw.setdefault("name", "Lane")
    kw.setdefault("file", "/tmp/lane.conf")
    return store.LaneRecord(**kw)


def test_save_then_list_round_trips(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record())
    assert lane.get(saved.uid) == saved
    assert lane.list() == [saved]


def test_the_file_is_private(dirpath):
    lane = store.LaneStore(dirpath)
    lane.save(record())
    mode = stat.S_IMODE(os.stat(lane.file).st_mode)
    assert mode == 0o600


def test_the_default_file_is_under_the_data_dir(tmp_path, monkeypatch):
    from xrayui import paths

    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    lane = store.LaneStore()
    assert lane.file == tmp_path / "lanes.json"


def test_several_lanes_are_kept_in_order(dirpath):
    lane = store.LaneStore(dirpath)
    lane.save(record(name="One"))
    second = lane.save(record(name="Two"))
    assert [r.name for r in lane.list()] == ["One", "Two"]
    assert lane.get(second.uid) == second


def test_saving_the_same_uid_replaces_it(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(name="One"))
    saved.name = "Renamed"
    lane.save(saved)
    assert [r.name for r in lane.list()] == ["Renamed"]
    assert lane.get(saved.uid).name == "Renamed"


def test_a_save_keeps_lanes_this_process_has_not_seen(dirpath):
    # Another process wrote a lane; saving ours must not drop it.
    lane = store.LaneStore(dirpath)
    other = record(name="Theirs", uid="other")
    lane.save(other)
    mine = lane.save(record(name="Mine"))
    assert {r.name for r in lane.list()} == {"Theirs", "Mine"}
    assert lane.get(mine.uid) == mine


def test_delete_removes_only_that_lane(dirpath):
    lane = store.LaneStore(dirpath)
    keep = lane.save(record(name="Keep"))
    gone = lane.save(record(name="Gone"))
    lane.delete(gone.uid)
    assert [r.name for r in lane.list()] == ["Keep"]
    assert lane.get(keep.uid) == keep


def test_deleting_an_unknown_uid_changes_nothing(dirpath):
    lane = store.LaneStore(dirpath)
    lane.save(record())
    lane.delete("nobody")
    assert len(lane.list()) == 1


def test_an_empty_directory_reads_as_no_lanes(tmp_path):
    assert store.LaneStore(tmp_path / "nothing").list() == []


def test_a_damaged_file_reads_as_no_lanes_not_an_error(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    (directory / "lanes.json").write_text("{not json", encoding="utf-8")
    assert store.LaneStore(directory).list() == []


def test_a_file_that_is_not_a_list_reads_as_no_lanes(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    (directory / "lanes.json").write_text('{"a": 1}', encoding="utf-8")
    assert store.LaneStore(directory).list() == []


def test_one_bad_entry_does_not_lose_the_others(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    good = record(name="Good", uid="good")
    (directory / "lanes.json").write_text(json.dumps([
        good.to_dict(),
        "not a dict",
        {"kind": "wireguard"},                  # no uid
        {"uid": "x", "kind": "haproxy"},        # unknown kind
        {"uid": "y", "kind": "wireguard", "priority": "high"},
        {"uid": "z", "kind": "wireguard", "mode": "everything"},
    ]), encoding="utf-8")
    found = store.LaneStore(directory).list()
    assert [r.uid for r in found] == ["good"]


def test_a_bad_uid_is_replaced_on_save(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(uid="../escape"))
    assert saved.uid != "../escape"
    assert lane.get(saved.uid) == saved
    assert len(lane.list()) == 1


def test_an_empty_uid_is_replaced_on_save(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(uid=""))
    assert saved.uid
    assert lane.get(saved.uid) == saved


def test_the_saved_shape_is_the_dataclass(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record())
    data = json.loads(lane.file.read_text(encoding="utf-8"))[0]
    assert data == saved.to_dict()
    for field_name in ("uid", "kind", "name", "file", "mode", "priority",
                       "allow_lan", "wants", "server_ip", "enabled"):
        assert field_name in data


def test_a_write_is_atomic_so_a_half_file_never_appears(dirpath, monkeypatch):
    # write_private mkstemp's into the directory and renames, so the
    # destination is either the old bytes or the new ones.
    lane = store.LaneStore(dirpath)
    first = lane.save(record(name="First"))
    seen = []
    real_replace = os.replace

    def spy(src, dst):
        seen.append((src, dst))
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    lane.save(record(uid=first.uid, name="Second"))
    assert seen and seen[-1][1] == str(lane.file)
    assert lane.get(first.uid).name == "Second"
    # Only the file and its backup: no temporary file left beside them.
    assert sorted(p.name for p in dirpath.iterdir()) == ["lanes.json",
                                                         "lanes.json.bak"]


def test_a_second_store_on_the_same_file_sees_the_first(dirpath):
    first = store.LaneStore(dirpath)
    saved = first.save(record(name="Shared"))
    second = store.LaneStore(dirpath)
    assert second.get(saved.uid) == saved


def test_an_unreadable_file_reads_as_no_lanes(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    path = directory / "lanes.json"
    path.write_text("[]", encoding="utf-8")
    path.chmod(0o000)
    try:
        assert store.LaneStore(directory).list() == []
    finally:
        path.chmod(0o600)


def test_a_wants_list_is_kept(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(wants=["10.0.0.0/8", "fd00::/8"], allow_lan=True,
                              priority=3, server_ip="10.0.0.1", mode="full"))
    found = lane.get(saved.uid)
    assert found.wants == ["10.0.0.0/8", "fd00::/8"]
    assert found.allow_lan is True
    assert found.priority == 3
    assert found.server_ip == "10.0.0.1"
    assert found.mode == "full"


def test_a_unicode_name_survives(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(name="تونلِ کارت"))
    assert lane.get(saved.uid).name == "تونلِ کارت"


# --- A damaged file is kept, and a bad entry survives ----------
def test_a_damaged_file_is_moved_to_corrupt(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    (directory / "lanes.json").write_text("{ truncated", encoding="utf-8")
    lane = store.LaneStore(directory)
    assert lane.list() == []
    assert (directory / "lanes.json.corrupt").exists()
    assert not (directory / "lanes.json").exists()


def test_the_corrupt_file_is_not_overwritten_by_the_next_save(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    (directory / "lanes.json").write_text("{ truncated", encoding="utf-8")
    lane = store.LaneStore(directory)
    lane.save(record(name="New"))
    assert (directory / "lanes.json.corrupt").read_text(encoding="utf-8") \
        == "{ truncated"
    assert lane.get(lane.list()[0].uid).name == "New"


def test_the_backup_comes_back_when_the_file_is_damaged(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    good = record(name="Good", uid="good")
    lane = store.LaneStore(directory)
    lane.save(good)                      # writes lanes.json and .bak
    (directory / "lanes.json").write_text("{ truncated", encoding="utf-8")
    assert [r.name for r in lane.list()] == ["Good"]


def test_an_unreadable_file_keeps_its_name(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    path = directory / "lanes.json"
    path.write_text("[]", encoding="utf-8")
    path.chmod(0o000)
    try:
        assert store.LaneStore(directory).list() == []
        assert path.exists()            # not moved aside: it is unreadable
        assert not (directory / "lanes.json.corrupt").exists()
    finally:
        path.chmod(0o600)


def test_an_unreadable_entry_is_kept_when_saving(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    good = record(name="Good", uid="good")
    (directory / "lanes.json").write_text(json.dumps([
        good.to_dict(),
        {"uid": "bad", "kind": "wireguard", "priority": "high"},
    ]), encoding="utf-8")
    lane = store.LaneStore(directory)
    assert [r.uid for r in lane.list()] == ["good"]
    mine = record(name="Mine", uid="mine")
    lane.save(mine)
    raw = json.loads((directory / "lanes.json").read_text(encoding="utf-8"))
    assert {item["uid"] for item in raw} == {"good", "mine", "bad"}


# --- The parsed profile is stored, secrets hidden ---------------
def test_a_record_stores_its_profile_and_secrets(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(kind="wireguard", username="u", password="p"))
    assert saved.username == "u"
    assert saved.password == "p"
    assert lane.get(saved.uid).password == "p"


def test_repr_hides_the_secrets(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(name="L", username="user", password="hunter2"))
    text = repr(saved)
    assert "hunter2" not in text
    assert "user" not in text
    assert "LaneRecord(" in text


def test_the_password_survives_a_reload(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(username="u", password="s3cr3t"))
    other = store.LaneStore(dirpath)
    assert other.get(saved.uid).password == "s3cr3t"


def test_an_empty_password_is_not_written_as_null(dirpath):
    lane = store.LaneStore(dirpath)
    lane.save(record(password=""))
    data = json.loads(lane.file.read_text(encoding="utf-8"))[0]
    assert data["password"] == ""


def test_a_profile_is_validated_again_on_load(tmp_path):
    directory = tmp_path / "lanes"
    directory.mkdir()
    good = record(name="Good", uid="good")
    (directory / "lanes.json").write_text(json.dumps([
        good.to_dict(),
        {"uid": "x", "kind": "wireguard", "profile": {"peers": "not a list"}},
    ]), encoding="utf-8")
    found = store.LaneStore(directory).list()
    assert [r.uid for r in found] == ["good", "x"]


# --- the ranges the server pushed, learned on the record --------------------
def test_learned_round_trips(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(learned=["10.77.0.0/16", "192.168.9.0/24"]))
    assert lane.get(saved.uid).learned == ["10.77.0.0/16", "192.168.9.0/24"]


def test_a_record_without_learned_still_loads(dirpath):
    # Every file written before this field existed has no "learned" key.
    lane = store.LaneStore(dirpath)
    lane.save(record())
    raw = json.loads(lane.file.read_text(encoding="utf-8"))
    del raw[0]["learned"]
    lane.file.write_text(json.dumps(raw), encoding="utf-8")
    found = lane.list()
    assert [r.uid for r in found] == [found[0].uid]
    assert found[0].learned == []


def test_a_learned_default_route_is_never_learned(dirpath):
    # A /0, and the /1 and /2 halves a default is split into: plan() refuses
    # all of them for a split lane, so learning one would only store noise.
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(learned=["0.0.0.0/0", "0.0.0.0/1", "128.0.0.0/1",
                                      "::/1", "10.4.0.0/14"]))
    assert lane.get(saved.uid).learned == ["10.4.0.0/14"]


def test_a_learned_field_of_the_wrong_shape_is_dropped(dirpath):
    lane = store.LaneStore(dirpath)
    lane.save(record())
    lane.file.write_text(json.dumps([
        {"uid": "a", "kind": "wireguard", "learned": "10.0.0.0/8"},
        {"uid": "b", "kind": "wireguard", "learned": [10, None, "not a CIDR",
                                                      "10.0.0.0/8"]},
    ]), encoding="utf-8")
    found = {r.uid: r for r in lane.list()}
    assert found["a"].learned == []
    assert found["b"].learned == ["10.0.0.0/8"]


def test_learned_is_normalised_on_the_way_in(dirpath):
    # 10.4.5.6/14 is inside 10.4.0.0/14: both become the same network, and
    # the duplicate is written once.
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(learned=["10.4.5.6/14", "10.4.0.0/14"]))
    assert lane.get(saved.uid).learned == ["10.4.0.0/14"]


def test_the_saved_shape_carries_learned(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(learned=["10.77.0.0/16"]))
    data = json.loads(lane.file.read_text(encoding="utf-8"))[0]
    assert data["learned"] == ["10.77.0.0/16"]
    assert data == saved.to_dict()


def test_learned_is_out_of_the_repr(dirpath):
    lane = store.LaneStore(dirpath)
    saved = lane.save(record(name="Long", learned=["10.77.0.0/16"]))
    # The repr is what a log line carries; a long learned list does not.
    assert "10.77.0.0/16" not in repr(saved)
