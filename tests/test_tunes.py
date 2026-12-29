"""The tunes he dances to (motion/tunes.py) and the moves that go with them."""

import json

import numpy as np
import pytest

from teddypi.lab.library import BASIC, Library
from teddypi.lab.moves import read_file
from teddypi.lab.vary import Changes, vary
from teddypi.motion.tunes import BEATS, RATE, TUNES, Tunes, tune


def poses(name):
    """Seconds at which he has arrived in each pose, and when he stands again. Does he flow?"""
    move, now, there = json.loads((BASIC / f"{name}.json").read_text()), 0.0, []
    for k in move["keyframes"]:
        there.append(now + k["ms"] / 1000)
        now = there[-1] + k.get("hold_ms", 0) / 1000
    return np.array(there), move.get("flow", False)


@pytest.mark.parametrize("name", TUNES)
def test_he_dances_in_time(name):
    pcm, (there, flows) = tune(name), poses(name)
    assert pcm.dtype == np.int16 and 8_000 < np.abs(pcm).max() < 20_000
    assert abs(len(pcm) / RATE - there[-1]) < 0.1
    beats = there[:-1] / BEATS[name]  # the last one is the way back to his stand
    on = np.unique(np.round(beats[np.isclose(beats, np.round(beats))]))
    if flows:  # his hands and knees also do something in between, but he lets hardly a beat go by
        assert len(on) > 0.85 * on[-1]
    else:
        assert len(on) == len(beats)
    loud = lambda t: np.sqrt(np.mean(pcm[round(t * RATE):][:RATE // 20].astype(float) ** 2))  # noqa: E731
    hits = [loud(t) > 1.5 * loud(t - 0.05) for t in on * BEATS[name]]
    assert np.mean(hits) > 0.9  # something is struck in the moment he gets there


def test_other_moves_have_no_tune():
    assert tune("wave") is None


def test_a_dance_that_somebody_wants_slower_keeps_its_tune(tmp_path):
    lab, tunes = Library(tmp_path), Tunes(tmp_path / "moves")
    beat = lambda n, deg, hold=0: {"ms": 480 * n, "hold_ms": 480 * hold, "pose": {"left_shoulder_pitch": deg}}  # noqa: E731
    his = {"name": "dance_1", "author": "dream",
           "keyframes": [*(beat(1, 100 * (n % 2 - 1)) for n in range(8)), beat(2, 0), beat(2, -120, 2), beat(1, 0)]}
    lab.save(his)
    macarena, chicken, bow = (read_file(BASIC / f"{name}.json")["move"] for name in ("macarena", "chicken_dance", "bow"))
    for name, move, how in (("dance_1_2", his, Changes(tempo=0.75)), ("macarena_2", macarena, Changes(tempo=0.8, size=0.9)),
                            ("chicken_dance_2", chicken, Changes(swings=5)), ("bow_2", bow, Changes(size=0.8))):
        lab.save(vary(move, name, how))
    tunes.write()
    longer = lambda name, than: pytest.approx(len(tunes.get(name)) / len(tunes.get(than)), 0.001)  # noqa: E731
    assert 1 / 0.75 == longer("dance_1_2", "dance_1") and 1 / 0.8 == longer("macarena_2", "macarena")
    assert tunes.get("chicken_dance_2") is None and tunes.get("bow_2") is None
    lab.save(his | {"keyframes": his["keyframes"][2:]})  # a livelier one has taken its name
    assert tunes.get("dance_1_2") is None and tunes.get("dance_1") is None
