"""What he did stays as he felt it (lab/recorder.py): the last moves, and every fall."""

import time

import numpy as np
import pytest
from conftest import until

from teddypi.core.feed import BodyFeed
from teddypi.lab import recorder
from teddypi.lab.recorder import Recorder, read


@pytest.fixture
def kept(teddy, tmp_path, monkeypatch):
    monkeypatch.setattr(recorder, "AFTER_S", 0.4)
    rec = Recorder(BodyFeed(), tmp_path / "recordings")
    yield lambda: sorted(p.name.split("-", 1)[1] for p in rec.folder.glob("*.npz"))
    rec.close()


def test_a_move_from_just_before_it_until_he_has_stood_still_after_it(teddy, kept, tmp_path):
    time.sleep(0.6)
    job = teddy.c.call("act", move="wave", wait=True, timeout=30)["job"]
    until(lambda: kept() == ["wave.npz"])
    rows, about = read(next((tmp_path / "recordings").glob("*.npz")))
    assert about["job"] == job["id"] and not about["fell"]
    assert [e["topic"] for e in about["told"]] == ["moving"] * (len(about["told"]) - 1) + ["moved"]
    began, ended = about["told"][0]["mono"], about["told"][-1]["mono"]
    assert 0.4 < began - rows["mono"][0] < 0.6 and 0.3 < rows["mono"][-1] - ended < 1.0
    assert (np.diff(rows["mono"]) > 0).all() and 80 < len(rows) / np.ptp(rows["mono"]) < 120  # each sample, and once
    assert about["told"][-2]["frames"] and np.ptp(rows["joints"][:, 7]) > 50  # his left shoulder swung


def test_the_next_move_ends_a_recording_and_a_gesture_by_the_way_makes_none(teddy, kept):
    for move in ("wave", "bow"):
        teddy.c.call("act", move=move, wait=True, timeout=30)
    until(lambda: kept() == ["bow.npz", "wave.npz"])
    until(lambda: teddy.torque() == 0)
    teddy.c.call("aside", move="talk_beat_both")
    until(teddy.torque)
    until(lambda: teddy.torque() == 0, 8)
    assert kept() == ["bow.npz", "wave.npz"]


def test_falls_stay_longer_than_the_rest(teddy, kept, monkeypatch, tmp_path):
    monkeypatch.setattr(recorder, "LAST", 2)
    teddy.c.stop()  # so that he stays down
    teddy.puppet.hit = 2.5
    teddy.puppet.tip(88, 0.4)
    until(lambda: kept() == ["idle-fell.npz"], 8)
    fall = next((tmp_path / "recordings").glob("*fell.npz"))
    rows, about = read(fall)
    assert about["job"] is None and about["fell"] and rows["tilt"][0] < 10 < 60 < rows["tilt"].max()  # how it came to it
    teddy.puppet.tip(0, 0.1)
    until(lambda: teddy.c.state()["posture"] == "standing")
    for _ in range(3):
        teddy.c.call("act", move="wave", wait=True, timeout=30)
    until(lambda: kept().count("wave.npz") == 2)
    time.sleep(0.6)
    assert kept() == ["idle-fell.npz", "wave.npz", "wave.npz"] and fall.exists()
