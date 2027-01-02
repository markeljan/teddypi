"""Somebody moves his arms, and he does it after them (motion/taught.py). The hands here move the joints of the simulated body
whose servos have let go; his body program, and what it feels, is the real one."""

import math
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import until

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.lab import moves, robot
from teddypi.lab.calibration import Calibration
from teddypi.lab.joints import ARMS, BY_NAME, JOINTS
from teddypi.motion import flow, gait, taught
from teddypi.motion.around import Ended, Turning
from teddypi.teddyd import touch
from teddypi.teddyd.server import reserved

CAL, STAND = Calibration(), gait.stand()


def strokes(*steps, every=taught.GRID_S):
    """A way from the stand: (seconds, {joint: degrees}) one after the other, each as an arm goes that somebody leads."""
    at, t, rows = {JOINTS[i].name: STAND[JOINTS[i].name] for i in ARMS}, 0.0, []
    for long, pose in steps:
        for k in range(round(long / every)):
            s = k * every / long
            s = s ** 3 * (10 - 15 * s + 6 * s * s)
            rows.append({j: v + (pose.get(j, v) - v) * s for j, v in at.items()})
        t, at = t + long, at | pose
    rows.append(at)
    return taught.Way(np.arange(len(rows)) * every, {j: np.array([row[j] for row in rows]) for j in at
                                                     if max(abs(row[j] - rows[0][j]) for row in rows) > 1})


UP_AND_WAVE = (1.3, {"right_shoulder_pitch": -150.0}), *[(0.6, {"right_elbow": deg}) for deg in (40.0, -30.0) * 3], (
    0.8, {"right_elbow": STAND["right_elbow"]})


def compiled(move):
    out = moves.compile_move(moves.validate(move), CAL, moves.standing())
    assert not out["errors"]
    return out


def test_only_the_bends_are_left_and_his_way_is_theirs():
    way = strokes(*UP_AND_WAVE)
    move = taught.shown(way, "hello")
    assert len(move["keyframes"]) < len(way.t) / 3 and {"right_elbow", "right_shoulder_pitch"} == set(way.joints)
    t, at = 0, {j: [(0, path[0])] for j, path in way.joints.items()}
    for key in move["keyframes"][1:]:
        t += key["ms"]
        for j, deg in key["pose"].items():
            at[j].append((t, deg))
    assert t / 1000 == pytest.approx(way.t[-1], rel=0.02)  # as quick as they were
    for j, path in way.joints.items():
        assert np.abs(np.array(flow.curve(at[j], (way.t * t / way.t[-1]).tolist())) - path).max() < taught.OFF_DEG + 1.5


def test_he_begins_and_ends_as_he_stands():
    frames = compiled(taught.shown(strokes(*UP_AND_WAVE)))["frames_deg"]
    for frame in frames[-1:]:
        assert all(frame["pose"][BY_NAME[j].sid] == pytest.approx(deg, abs=0.6) for j, deg in STAND.items())
    assert min(f["pose"][16] for f in frames) == pytest.approx(-150, abs=2)


def test_what_was_quicker_than_his_motors_takes_longer_and_the_rest_does_not():
    quick = {"left_shoulder_pitch": -160.0}
    way = strokes((0.2, quick), (1.0, {}), (1.5, {"left_shoulder_pitch": STAND["left_shoulder_pitch"]}))
    move = taught.shown(way)
    compiled(move)  # which refuses what a servo can't do
    far = 160 + STAND["left_shoulder_pitch"]
    assert far / taught.QUICKEST < sum(k["ms"] for k in move["keyframes"][1:]) / 1000 - 2.5 < 1.6 * far / taught.QUICKEST


def test_what_a_joint_cannot_do_it_does_as_far_as_it_goes():
    low, high = CAL.limits_deg(8)
    compiled(taught.shown(strokes((1.5, {"left_shoulder_pitch": low - 10}), (1.5, {"left_shoulder_pitch": high + 10}))))


def test_more_than_he_can_keep_is_simplified_or_refused():
    rng = np.random.default_rng(1)
    many = [(0.3, {"left_elbow": rng.uniform(-25, 25), "right_elbow": rng.uniform(-25, 25),
                   "left_shoulder_pitch": rng.uniform(-60, -10)}) for _ in range(55)]
    assert len(compiled(taught.shown(strokes(*many)))["move"]["keyframes"]) <= taught.MOST_BENDS
    with pytest.raises(BodyError, match="too much at once"):
        taught.shown(strokes(*[(0.3, {"left_shoulder_pitch": -165.0 * (k % 2)}) for k in range(60)]))


def test_an_arm_that_goes_through_his_hip_goes_further_aside_and_else_he_is_slower():
    move = taught.shown(strokes(*UP_AND_WAVE))
    aside = taught.gentler(move, [{"check": "no self-collision", "value": ["r_gripper x r_hip_pitch"]}])
    assert aside["keyframes"][0]["pose"]["right_shoulder_roll"] == move["keyframes"][0]["pose"]["right_shoulder_roll"] - 8
    assert aside["keyframes"][0]["pose"]["left_shoulder_roll"] == move["keyframes"][0]["pose"]["left_shoulder_roll"]
    slow = taught.gentler(move, [{"check": "peak torso tilt", "value": 22}])
    assert [k["ms"] for k in slow["keyframes"]] == [round(1.3 * k["ms"]) for k in move["keyframes"]]


# ---- hands on him ---------------------------------------------------------------------------------------------------


@pytest.fixture
def him(teddy, monkeypatch):
    """He stands there and nobody touches him."""
    monkeypatch.setenv("TEDDYPI_ROBOT_LOCK", robot.ROBOT_LOCK)
    monkeypatch.setattr(touch, "SETTLE_S", 0.3)
    monkeypatch.setattr(taught, "LETS_GO_S", 0.6)
    monkeypatch.setattr(taught, "WAITS_S", 3.0)
    him = Turning(BodyClient())
    teddy.puppet.pos.update({i: CAL.to_pulse(i, STAND[j.name]) for i, j in JOINTS.items()})
    until(lambda: all(abs(teddy.body.senses.raw[i] - at) < 2 for i, at in teddy.puppet.pos.items()))
    teddy.d.touch.__init__()
    until(lambda: teddy.d.touch._rest)
    him.takes_over()
    return him


def lead(teddy, way, hold=lambda: None):
    """Hands that lead his arms so, as soon as his motors have let go."""
    def go():
        until(lambda: not any(teddy.puppet.servos.on[i] for i in ARMS), 10)
        began = time.monotonic()
        while (t := time.monotonic() - began) <= way.t[-1]:
            for j, path in way.joints.items():
                teddy.puppet.pos[BY_NAME[j].sid] = CAL.to_pulse(BY_NAME[j].sid, float(np.interp(t, way.t, path)))
            time.sleep(0.01)
        hold()
    hands = threading.Thread(target=go, daemon=True)
    hands.start()
    return hands


def test_he_feels_where_his_arms_are_moved(teddy, him):
    shows, told = strokes(*UP_AND_WAVE), []
    with bus.subscribe("felt", "moving") as felt:
        way = taught.felt(him, ready=lambda: (told.append(reserved()), lead(teddy, shows)))
        assert felt.get(0.1) is None  # he has asked for these hands, and does not gesticulate with them
    assert told == [True] and not reserved()  # nobody else has him do anything meanwhile
    assert set(way.joints) == {"right_elbow", "right_shoulder_pitch"}
    late = min(np.arange(-0.2, 0.6, 0.02), key=lambda d: np.abs(
        np.interp(way.t - d, shows.t, shows.joints["right_elbow"]) - way.joints["right_elbow"]).max())
    for j, path in way.joints.items():
        assert np.abs(np.interp(way.t - late, shows.t, shows.joints[j]) - path).max() < 8  # a wave of 350 degrees a second


def test_he_feels_them_as_often_as_his_own_moves(teddy, him):
    ages = []
    hands = lead(teddy, strokes(*UP_AND_WAVE))
    while hands.is_alive():
        ages.append((time.monotonic(), him.body.now().joint_age[15]))
        time.sleep(0.01)
    assert np.median([age for t, age in ages if t > ages[0][0] + 1]) < 0.07  # 0.12 while nobody does: five times a second


def test_his_motors_do_not_come_on_in_their_hands(teddy, him, monkeypatch):
    """"No, wrong. Let me start over.", and they still have his arm up there."""
    lead(teddy, strokes((0.5, {"right_shoulder_pitch": -60.0}))).join()
    until(lambda: him.body.now().held)
    acts = []
    monkeypatch.setattr(him, "act", lambda move, **how: acts.append(move))
    taught._loose(him)
    assert not acts
    until(lambda: not him.body.now().held)
    taught._loose(him)
    assert acts == ["stand"]


def test_said_that_it_is_enough_he_does_not_wait_until_they_let_go(teddy, him, monkeypatch):
    monkeypatch.setattr(taught, "LETS_GO_S", 30)
    done = threading.Event()
    lead(teddy, strokes((0.8, {"left_shoulder_pitch": -90.0})), done.set)
    assert taught.felt(him, over=done.is_set).joints["left_shoulder_pitch"][-1] == pytest.approx(-90, abs=3)


def test_nobody_moves_his_arms(teddy, him, monkeypatch):
    monkeypatch.setattr(taught, "WAITS_S", 0.5)
    with pytest.raises(taught.Alone):
        taught.felt(him)
    lead(teddy, strokes((0.1, {"left_elbow": STAND["left_elbow"] + 6})))  # somebody has only brushed against him
    with pytest.raises(taught.Alone):
        taught.felt(him)
    assert not reserved()


def test_a_stop_or_another_wish_ends_it(teddy, him):
    threading.Timer(0.5, teddy.c.stop).start()
    with pytest.raises(Ended, match="told to stop"):
        taught.felt(him)
    teddy.c.call("unlatch")
    him = Turning(BodyClient())
    him.takes_over()
    wish = threading.Timer(0.5, teddy.c.act, ["wave"])
    wish.start()
    with pytest.raises(Ended, match="something else"):
        taught.felt(him)
    wish.join()


def test_he_does_it_when_they_have_let_go(teddy, him, monkeypatch):
    tried, can = [], [False, True]
    why = {"check": "no self-collision", "value": ["r_gripper x r_hip_pitch"]}

    def try_move(move, run):
        tried.append((move, him.body.now().held))
        if can[min(len(tried), 2) - 1]:
            return {"executed": True, "body": {"ok": True, "job": teddy.c.play([{"ms": 20, "pos": {16: 500}}], wait=True)}}
        teddy.c.call("execute", skill="stand", label="lab", wait=True)  # from his stand it does not work either
        return {"executed": False, "simulation": {"failed_checks": [why], "verdict": "FAIL"}}

    monkeypatch.setattr(him.body, "lab", SimpleNamespace(try_move=try_move))
    hands = lead(teddy, strokes((1.0, {"right_shoulder_pitch": -60.0})))
    hands.join()
    until(lambda: him.body.now().held)
    move = taught.does(him, taught.shown(strokes(*UP_AND_WAVE)))
    assert [held for _, held in tried] == [False, False] and move is tried[1][0] is not tried[0][0]
    him.still_mine()
    teddy.c.call("execute", skill="bow", label="lab", wait=False)
    with pytest.raises(Ended, match="something else"):  # somebody has asked for that on his page
        taught.does(him, move)


def test_a_newer_wish_is_why_the_simulator_gets_no_turn(teddy, him, monkeypatch):
    def busy(move, run):
        meanwhile.pop(0)()
        raise BodyError("teddyd is running another job")

    meanwhile = [lambda: None, lambda: teddy.c.act("wave")]
    monkeypatch.setattr(him.body, "lab", SimpleNamespace(try_move=busy))
    with pytest.raises(BodyError, match="another job"):
        him.tries({})
    with pytest.raises(Ended, match="something else"):
        him.tries({})


def test_hands_that_have_only_moved_his_arm_have_not_carried_him_off(teddy, monkeypatch):
    monkeypatch.setattr(touch, "SETTLE_S", 0.3)
    time.sleep(0.4)
    with bus.subscribe("felt") as felt:
        teddy.puppet.pos[8] += 60
        assert felt.get(2).topic == "felt.limb_moved"
        until(lambda: not BodyClient().now().held)
        assert felt.get(0.3) is None
        teddy.puppet.pos[8] += 60
        teddy.puppet.pos[3] += 60  # when his legs dangle somebody has lifted him
        assert [felt.get(2).topic for _ in range(2)] == ["felt.limb_moved", "felt.set_down"]


def test_while_somebody_works_with_him_moved_arms_are_no_news(teddy, him):
    with robot.robot_lock(), bus.subscribe("felt") as felt:
        teddy.puppet.pos[8] += 60
        until(lambda: BodyClient().now().held)
        assert felt.get(0.2) is None


def test_degrees_are_those_of_the_stand(him):
    _, deg = taught._reader(him.body)(him.body.now())
    assert np.abs(deg - [STAND[JOINTS[i].name] for i in ARMS]).max() < 0.5 and math.isfinite(deg.sum())
