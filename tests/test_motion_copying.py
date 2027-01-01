"""He copies the arms of somebody in front of him (motion/copying.py). Nobody is drawn here: where their shoulders, elbows and
wrists would be in his picture is reckoned through his lens, and the model is one that sees that rightly."""

import math
import time
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest

from teddypi.core.client import BodyError
from teddypi.motion import copying, gait, neck
from teddypi.motion.around import Ended, Turning, View
from teddypi.teddyd.place import seen_from

UPRIGHT = (-1.0, 0.0, 0.0)
SIDE, UP, DOWN, AHEAD = (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0)  # to him, outward, up
SLANT = (0.0, math.sqrt(0.5), math.sqrt(0.5))
POSES = {  # upper arm and forearm of both arms
    "T": (SIDE, SIDE), "goalpost": (SIDE, UP), "arms ahead": (AHEAD, AHEAD), "Y": (SLANT, SLANT), "hanging": (DOWN, DOWN),
    "one forearm up": (DOWN, UP)}


def word(way):
    towards = math.degrees(math.asin(way[0]))
    return min(copying.POINTS, key=lambda k: abs(copying.POINTS[k] - towards))


def view(bgr=None):
    return View(np.zeros((480, 640, 3), np.uint8) if bgr is None else bgr, 0.0, UPRIGHT, copying.LOOKS_UP, 0.0)


def seen(pose, far=1.6, aside=0.1):
    """What a model that sees rightly says about somebody of 1.70 m in this pose."""
    eye = np.array(seen_from(UPRIGHT, 0.0, copying.LOOKS_UP))
    turned, said = neck.attitude(UPRIGHT) @ neck.axes(0.0, copying.LOOKS_UP), {"person": True}
    for name, side in (("arm_on_the_left", 1), ("arm_on_the_right", -1)):
        at, spots = np.array([far, aside + side * 0.19, 1.38]), []
        for way, long in zip((None, *pose), (0.0, 0.29, 0.25)):
            if way is not None:
                at = at + long * np.array([-way[0], side * way[1], way[2]])
            spots.append(at)
        pixels, _ = neck.Lens.load().pixels((np.array(spots) - eye) @ turned)
        parts = zip(("shoulder", "elbow", "wrist"), pixels)
        said[name] = {part: [round(y / 0.48), round(x / 0.64)] for part, (x, y) in parts}
        said[name] |= {"upper_arm_points": word(pose[0]), "forearm_points": word(pose[1])}
    return said


def between(a, b):
    return math.degrees(math.acos(np.clip(np.dot(a, b), -1, 1)))


@pytest.mark.parametrize("name", POSES)
def test_he_reads_off_his_picture_how_they_hold_their_arms(name):
    arms = copying.read(seen(POSES[name]), view())
    for side, outward in (("left", 1), ("right", -1)):
        for got, want in zip(arms[side], POSES[name]):
            assert between(got * (1, outward, 1), want) < 15, (name, side)


def test_nobody_is_there_or_shows_him_their_side():
    assert copying.read({"person": False}, view()) is None
    narrow = seen(POSES["T"])
    narrow["arm_on_the_right"]["shoulder"] = narrow["arm_on_the_left"]["shoulder"]
    assert copying.read(narrow, view()) is None


@pytest.mark.parametrize("angles", [(0, 90, 0), (90, 10, 0), (-20, 60, -80), (150, 20, 30), (10, 95, 110)])
def test_what_his_arm_can_do_it_does(angles):
    upper, fore = copying.points(*angles)
    for got, want in zip(copying.points(*copying.like(upper, fore)), (upper, fore)):
        assert between(got, want) < 4


def test_what_it_cannot_do_it_comes_close_to():
    """A forearm that points ahead from a hanging upper arm: his elbow does not turn that way. But his hand can be there."""
    ahead, aside, bend = copying.like(np.array(DOWN), np.array(AHEAD))
    upper, fore = copying.points(ahead, aside, bend)
    hand = copying.UPPER_MM * upper + copying.FORE_MM * fore
    theirs = copying.THEIR_UPPER * np.array(DOWN) + (1 - copying.THEIR_UPPER) * np.array(AHEAD)
    assert between(hand / np.linalg.norm(hand), theirs / np.linalg.norm(theirs)) < 10


def test_right_and_left_are_like_in_a_mirror():
    said = seen(POSES["T"]) | {"arm_on_the_right": seen(POSES["hanging"])["arm_on_the_right"]}
    pose = copying.joints(copying.read(said, view()))
    assert pose["left_shoulder_roll"] == pytest.approx(90, abs=12)
    assert pose["right_shoulder_roll"] == pytest.approx(-5, abs=12)


def test_he_moves_no_quicker_than_his_servos_like():
    pose = copying.joints(copying.read(seen(POSES["Y"]), view()))
    there = copying.move(pose)["keyframes"][0]
    far = max(abs(pose[j] - gait.stand()[j]) for j in pose)
    assert far / there["ms"] * 1000 <= copying.QUICKEST + 1
    assert copying.move(pose, pose)["keyframes"][0]["ms"] == copying.SOONEST_MS


class He:
    """His eyes and his body: they stand there in one pose after the other, and take the next one when he has got it."""

    def __init__(self, *poses, refuses=0):
        self.poses, self.k, self.refuses, self.tried, self.did, self.asked = poses, 0, refuses, [], [], 0
        self.fell = False
        self.lab = SimpleNamespace(try_move=self._try)
        self.teddyd = SimpleNamespace(call=lambda op, **given: self.did.append(op) or {"job": None},
                                      state=lambda: {"newest_job": 0})

    def _try(self, move, run):
        self.tried.append(move)
        if len(self.tried) <= self.refuses:
            why = {"check": "no self-collision", "value": ["r_gripper x r_hip_pitch"]}
            return {"executed": False, "simulation": {"failed_checks": [why], "verdict": "FAIL: his hand"}}
        self.did.append(move["name"])
        self.k += 1
        return {"executed": True, "body": {"ok": True, "job": {"id": len(self.did), "state": "done"}}}

    def _seen(self):
        bgr = np.zeros((480, 640, 3), np.uint8)
        bgr[:, 100 * min(self.k, len(self.poses) - 1):][:, :100] = 200
        return view(bgr)

    def act(self, move):
        self.did.append(move)


@pytest.fixture
def he(monkeypatch):
    def make(*poses, **more):
        body = He(*poses, **more)

        def ask(prompt, images, schema, **how):
            body.asked += 1
            pose = body.poses[min(body.k, len(body.poses) - 1)]
            return {"person": False} if pose is None else seen(POSES[pose])

        him = SimpleNamespace(body=body, act=body.act, _seen=body._seen, glance=lambda tilt: body._seen(),
                              takes_over=lambda: None, still_mine=lambda: None, fell=lambda since: body.fell, _job=0)
        him.tries = partial(Turning.tries, him)
        monkeypatch.setattr(copying, "Turning", lambda _: him)
        monkeypatch.setattr(copying, "ask", ask)
        monkeypatch.setattr(copying, "ready", lambda job: None)
        monkeypatch.setattr(copying, "HOLD_S", 0.0)
        monkeypatch.setattr(copying, "TICK_S", 0.01)
        monkeypatch.setattr(copying, "PATIENT_S", 0.3)
        return body
    return make


def test_one_pose_and_back_into_the_stand(he):
    body = he("T", "Y")
    assert copying.mirror(body) == 1
    assert body.did == ["copied_pose", "stay", "stand"] and body.asked == 1


def test_a_game_goes_on_until_they_stop(he):
    body = he("T", "Y", "goalpost")
    assert copying.mirror(body, 20) == 3
    assert body.did[-1] == "stand" and body.asked == 3
    second = body.tried[1]["keyframes"][0]
    assert second["ms"] < copying.move(second["pose"])["keyframes"][0]["ms"] + 1  # from the pose before, not from the stand


def test_thrown_over_he_begins_anew_from_the_stand(he):
    body = he("T", "Y")
    body.fell = True
    assert copying.mirror(body, 20) == 2
    second = body.tried[1]["keyframes"][0]
    assert second["ms"] == copying.move(second["pose"])["keyframes"][0]["ms"]  # his arms hang again


def test_it_ends_when_they_go_away_or_say_stop(he):
    assert copying.mirror(he("T", None), 20) == 1
    body, began = he("T", "Y"), time.monotonic()
    assert copying.mirror(body, 20, over=lambda: body.k > 0) == 1 and time.monotonic() - began < 0.3
    with pytest.raises(copying.Nobody):
        copying.mirror(he(None), 20)


def test_a_hand_that_would_go_through_his_hip_goes_beside_it(he):
    body = he("hanging", refuses=2)
    assert copying.mirror(body) == 1
    rolls = [m["keyframes"][0]["pose"]["right_shoulder_roll"] for m in body.tried]
    assert [round(b - a) for a, b in zip(rolls, rolls[1:])] == [-copying.OUTWARD_DEG] * 2
    assert len({m["keyframes"][0]["pose"]["left_shoulder_roll"] for m in body.tried}) == 1
    body = he("hanging", refuses=9)
    with pytest.raises(BodyError, match="can't hold my arms"):
        copying.mirror(body)
    assert len(body.tried) == copying.TRIES and body.did == ["stand"]


def test_somebody_wants_something_else_of_him(he):
    body = he("T")
    body.lab.try_move = lambda move, run: {"executed": True, "body": {"ok": False, "job": {"id": 1, "state": "cancelled"}}}
    with pytest.raises(Ended, match="given something else to do"):
        copying.mirror(body)
    assert "stand" not in body.did
