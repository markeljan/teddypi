"""His own files, and a Teddy who was switched off while he wrote them."""

import json
import os
import resource
import stat

import pytest
from conftest import until

from teddypi.core import files
from teddypi.core.client import BodyClient
from teddypi.lab.calibration import Calibration
from teddypi.lab.dream import moves_he_knows
from teddypi.lab.library import Library
from teddypi.lab.moves import standing
from teddypi.lab.server import lab_keys
from teddypi.teddyd import server


def test_a_new_file_is_on_the_disk_before_it_has_its_name(tmp_path, monkeypatch):
    path, seen = tmp_path / "lab" / "one.json", []
    monkeypatch.setattr(files.os, "fsync", lambda fd: seen.append((path.exists(), os.fstat(fd).st_size)))
    files.keep(path, {"a": 1}, mode=0o600)
    assert seen == [(False, len(path.read_text()))] and files.kept(path) == {"a": 1}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    files.keep(path, {"a": 2})  # ext4 takes care of one that replaces another, and nobody waits
    files.keep(path.with_name("key"), "as it is")
    assert files.kept(path) == {"a": 2} and len(seen) == 2 and path.with_name("key").read_text() == "as it is"
    assert sorted(p.name for p in path.parent.iterdir()) == ["key", "one.json"]


def test_a_damaged_file_counts_as_none_and_the_log_says_so_once(tmp_path, caplog):
    path = tmp_path / "one.json"
    assert files.kept(path, {}) == {} and not caplog.messages
    for damaged in (b"", b'{"a": [1, 2', bytes(30), b"\xff\xfe"):
        path.write_bytes(damaged)
        assert files.kept(path) is None and files.kept(path, {}) == {}
    assert len(caplog.messages) == 1 and str(path) in caplog.messages[0]


def test_without_room_on_his_card_he_goes_on_and_the_log_says_so_once(tmp_path, caplog):
    path = tmp_path / "one.json"
    files.keep(path, {"a": 1})
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (4, hard))  # the file breaks off there, as on a full card
    try:
        files.jot(path, {"a": 2})
        files.jot(path, {"a": 3})
        with pytest.raises(OSError):
            files.keep(path, {"a": 4})  # whoever asked for it hears why not
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
    assert files.kept(path) == {"a": 1} and [p.name for p in tmp_path.iterdir()] == ["one.json"]
    assert len(caplog.messages) == 1 and str(path) in caplog.messages[0]


def test_a_log_that_was_cut_off_loses_no_line_that_comes_after(tmp_path, monkeypatch):
    path = tmp_path / "logs" / "jobs.jsonl"
    files.add(path, {"id": 1})
    for cut_off in (bytes(101), b'{"id": 5, "sk'):  # as on 2026-12-28, and half a line
        with open(path, "ab") as f:
            f.write(cut_off)
        files.add(path, {"id": 2})
        files.add(path, {"id": 3})
        assert [line for line in path.read_text().splitlines()][-2:] == ['{"id":2}', '{"id":3}']
    monkeypatch.setattr(server, "JOBS_LOG", path)
    assert server.Teddyd._last_logged_id() == 3
    path.write_bytes(b'{"id": 6}\n' + bytes(50) + b'{"id": 7}\n')  # as it was written before
    assert server.Teddyd._last_logged_id() == 7


def test_he_starts_and_moves_although_everything_he_kept_is_damaged(tmp_path, request, monkeypatch):
    """Until 2026-12-23 one such file was enough and his body program did not start, or refused every move."""
    user = tmp_path / "user"
    for name in ("calibration.json", "skills.json", "neck.json", "tether.json", "accelerometer.json", "motions/lift.json",
                 "moves/stand.json", "moves/mine.json", "lab/calibration.json", "lab/poses.json", "lab/trials.jsonl",
                 "lab/moves/crouch_2cm.json", "lab/reports/0a1b.json"):
        (user / name).parent.mkdir(parents=True, exist_ok=True)
        (user / name).write_text('{"half of')
    teddy = request.getfixturevalue("teddy")
    monkeypatch.setattr(teddy.body, "check_eeprom", lambda max_age_s=0: None)
    pose = {sid: Calibration().to_pulse(sid, deg) for sid, deg in standing().items()}
    teddy.puppet.pos.update(pose)
    until(lambda: teddy.body.senses.positions() == pose)
    body = BodyClient()
    assert body.act("stand", wait=True)["state"] == "done"  # the one that every Teddy has, not his own damaged one
    rows = {m["name"]: m for m in body.moves()}
    assert rows["stand"]["ok"] and "mine" not in rows and "crouch_2cm" not in rows
    assert teddy.c.state()["tether"]["max_steps"] == 10 and "lift" not in {m["name"] for m in teddy.c.call("motions")["motions"]}
    body.close()

    library = Library(user / "lab")
    assert library.own() == library.trials() == library.recent_reports() == [] and "stand" in library.poses()
    library.save({"name": "crouch_2cm", "keyframes": [{"ms": 700, "pose": {"left_knee": 60}}]})  # he finds it once more
    assert [r["name"] for r in library.own()] == ["crouch_2cm"] and json.loads((user / "lab/moves/crouch_2cm.json").read_text())
    assert len(moves_he_knows(library, user / "moves")) > 60


def test_a_damaged_key_is_made_anew_and_lets_nobody_in(tmp_path):
    """An empty one meant until 2026-12-23 that his page asked nobody in the house for a key."""
    own, code = keys = lab_keys(tmp_path)
    assert len(own) == len(code) == 24 and own != code and lab_keys(tmp_path) == keys
    for name, key in (("own_key", own), ("token", code)):
        assert stat.S_IMODE((tmp_path / name).stat().st_mode) == 0o600
        for damaged in ("", key[:9], "\0" * 24):
            (tmp_path / name).write_text(damaged)
            assert len(new := lab_keys(tmp_path)) == 2 and key not in new and {own, code} & {*new} and lab_keys(tmp_path) == new
        own, code = new


def test_on_a_full_card_his_page_has_its_keys_all_the_same(full_card, tmp_path):
    own, code = lab_keys(tmp_path)
    assert len(own) == len(code) == 24 and own != code and not any(tmp_path.iterdir())
