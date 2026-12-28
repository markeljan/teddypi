"""The tunes he dances to (motion/tunes.py) and the moves that go with them."""

import json

import numpy as np
import pytest

from tonypi.motion.library import REPO_DATA_DIR
from tonypi.motion.tunes import BEATS, RATE, TUNES, tune


def poses(name):
    """Seconds at which he has arrived in each pose, and when he stands again. Does he flow?"""
    move, now, there = json.loads((REPO_DATA_DIR / "moves" / f"{name}.json").read_text()), 0.0, []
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
