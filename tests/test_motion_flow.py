"""Moves that flow (motion/flow.py): what they are for, the everyday gestures, is in docs/MOVES.md."""

import random

import pytest

from teddypi.lab.calibration import Calibration
from teddypi.lab.joints import JOINTS
from teddypi.lab.moves import SMOOTH_STEP_MS, MoveError, compile_move, mirror_move, move_digest, standing, validate
from teddypi.motion import flow

PITCH, ELBOW, KNEE = 16, 14, 11  # of the right arm and the right leg
NOD = {"name": "nod", "flow": True, "keyframes": [
    {"ms": 400, "pose": {"right_shoulder_pitch": -60}},
    {"ms": 400, "pose": {"right_shoulder_pitch": -90, "right_elbow": -60}},
    {"ms": 400, "pose": {"right_elbow": -20}, "hold_ms": 200},
    {"ms": 400, "pose": {"right_shoulder_pitch": -30, "right_elbow": -40}}]}


def ways(move: dict, start: dict | None = None) -> tuple[list[int], dict[int, list[float]]]:
    """When each frame ends, and every joint at these times, the start included."""
    c = compile_move(move, Calibration(), start or standing())
    assert not c["errors"], c["errors"]
    ms, way = [0], {s: [v] for s, v in (start or standing()).items()}
    for f in c["frames_deg"]:
        ms.append(ms[-1] + f["ms"])
        for s, v in f["pose"].items():
            way[s].append(v)
    return ms, way


def test_the_way_goes_through_every_knot_and_never_beyond():
    rng = random.Random(4)
    for _ in range(50):
        knots, t = [], 0.0
        for _ in range(rng.randint(2, 7)):
            knots.append((t, rng.uniform(-90, 90)))
            t += rng.uniform(0.1, 1.5)
        assert flow.curve(knots, [t for t, _ in knots]) == pytest.approx([v for _, v in knots])
        for (a, u), (b, v) in zip(knots, knots[1:]):
            between = flow.curve(knots, [a + (b - a) * i / 40 for i in range(41)])
            up = 1 if v > u else -1
            assert all((y - x) * up >= -1e-9 for x, y in zip(between, between[1:]))


def test_it_begins_and_ends_at_rest_and_stops_only_where_it_turns_back():
    knots, h = [(0, 0), (1, 30), (2, 50), (3, 20), (4, 20), (5, 0)], 1e-4
    before, there = (flow.curve(knots, [t - early for t, _ in knots[1:]]) for early in (h, 0))
    speed = [(b - a) / h for a, b in zip(before, there)]
    assert flow.curve(knots, [h])[0] / h < 0.02 and abs(speed[-1]) < 0.02
    assert speed[0] > 20  # on the way through 30
    assert [abs(v) < 0.02 for v in speed] == [False, True, True, True, True]  # the turn at 50, the rest at 20, the end


def test_a_joint_that_is_not_named_is_on_its_way_and_after_its_last_time_it_stays():
    ms, way = ways(NOD)
    at = lambda s, t: way[s][ms.index(t)]  # noqa: E731
    assert at(PITCH, 400) == -60 and at(PITCH, 800) == -90
    assert at(ELBOW, 800) == -60 and standing()[ELBOW] > at(ELBOW, 400) > -60  # it began at once, though not named
    assert at(ELBOW, 1200) == at(ELBOW, 1400) == -20 and at(ELBOW, 1800) == -40  # held, for it was named
    assert -90 < at(PITCH, 1200) < at(PITCH, 1400) < at(PITCH, 1800) == -30  # this one goes on through the pause
    assert way[KNEE] == pytest.approx([standing()[KNEE]] * len(ms), abs=0.01) and ms[-1] == 1800
    assert max(b - a for a, b in zip(ms, ms[1:])) < 1.5 * SMOOTH_STEP_MS

    last = {"ms": 400, "pose": {"right_elbow": -40}}
    ms, way = ways({**NOD, "keyframes": [*NOD["keyframes"][:3], last], "return_to_start": True, "return_ms": 600})
    assert {at(PITCH, 800), at(PITCH, 1200), at(PITCH, 1800)} == {-90}  # the way home begins after all of it
    assert ms[-1] == 2400
    assert {s: v[-1] for s, v in way.items()} == pytest.approx(standing(), abs=0.01)


def test_the_ends_of_its_keyframes_are_marked_and_the_mirror_flows_too():
    c = compile_move(NOD, Calibration(), standing())
    done, ends = 0, []
    for f in c["frames_deg"]:
        done += f["ms"]
        ends += [done] if f["key"] else []
    assert ends == [400, 800, 1200, 1400, 1800] and c["duration_ms"] == 1800
    left = mirror_move(NOD, "nod_left")
    here, there = ways(NOD)[1], ways(left)[1]
    assert left["flow"] and there[8] == here[PITCH] and there[6] == pytest.approx([-v for v in here[ELBOW]])


def test_too_fast_says_which_joint_on_the_way_to_which_keyframe():
    hasty = [NOD["keyframes"][0], {"ms": 200, "pose": {"right_elbow": -20}},
             {"ms": 200, "pose": {"right_shoulder_pitch": -160}}]
    (error,) = compile_move({**NOD, "keyframes": hasty}, Calibration(), standing())["errors"]
    assert "keyframe 2" in error and JOINTS[PITCH].name in error and "give it more time" in error
    home = {**NOD, "keyframes": NOD["keyframes"][:2], "return_to_start": True, "return_ms": 200}
    errors = compile_move(home, Calibration(), standing())["errors"]
    assert any("return_ms" in e and JOINTS[PITCH].name in e for e in errors)


def test_what_cannot_flow_says_so():
    with pytest.raises(MoveError, match="get-up"):
        validate({**NOD, "limits": {"objective": "recover"}})
    with pytest.raises(MoveError, match="linear"):
        validate({**NOD, "keyframes": [{"ms": 400, "pose": {"right_elbow": -20}, "ease": "linear"}]})
    assert "flow" not in validate({**NOD, "flow": False})


def test_a_check_is_for_the_way_it_flows(monkeypatch, tmp_path):
    before = move_digest(NOD)
    assert before != move_digest({**NOD, "flow": False})
    (other := tmp_path / "flow.py").write_text("another curve")
    monkeypatch.setattr(flow, "__file__", str(other))
    assert move_digest(NOD) != before
    assert move_digest({**NOD, "flow": False}) == move_digest({k: v for k, v in NOD.items() if k != "flow"})
