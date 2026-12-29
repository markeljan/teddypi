"""He finds what somebody names, points at it and walks up to it (abilities/things.py), in the room of tools/model_eval/playroom.py. The
models here see everything right: what they look at is told by how bright the picture is."""

import importlib.util
import math
import sys
import time
from contextlib import suppress
from pathlib import Path

import cv2
import numpy as np
import pytest

from teddypi.abilities import AbilityError, things
from teddypi.core.client import BodyError
from teddypi.motion import around, neck, way
from teddypi.motion.around import View, pixels

spec = importlib.util.spec_from_file_location("playroom", Path(__file__).parents[1] / "tools/model_eval/playroom.py")
playroom = sys.modules["playroom"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(playroom)


class Eyes:
    """No picture is drawn. Its brightness is the number of the place from where he looked."""

    def __init__(self):
        self.seen = []

    def see(self, at, pan=0.0, tilt=0.0, light=1.0, names=True):
        self.seen.append((at, pan, tilt))
        return np.full((480, 640, 3), 70 + 3 * ((len(self.seen) - 1) % 60), np.uint8), None

    def of(self, jpeg):
        level = np.median(cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR))
        n = round((level - 70) / 3)
        return self.seen[max(k for k in range(len(self.seen)) if k % 60 == n)]


class He(playroom.He):
    """And two models that know the room."""

    def __init__(self, *what, start=(0.0, 0.0, 0.0), **more):
        room = playroom.Room(1)
        room.start, room.things = start, [playroom.Thing(name, "", "", x, y, 0.0, half) for name, x, y, half in what]
        super().__init__(room, Eyes(), **more)
        self.asked = {"point": 0, "look": 0}

    def _view(self, jpeg):
        at, pan, tilt = self.eyes.of(jpeg)
        return at, View(np.zeros((480, 640, 3), np.uint8), pan, playroom.UPRIGHT, tilt, pan)

    def points(self, prompt, jpeg):
        self.asked["point"] += 1
        at, view = self._view(jpeg)
        out = {"found": False, "called": "", "y": 0, "x": 0, "floor_y": -1, "floor_x": -1}
        for t in self.room.things:
            if f"is this: {t.name}?" in prompt:
                far, off = self.room.far(t, at)
                u, v, seen = pixels(view, np.array(off), np.array(-math.degrees(math.atan2(0.28, far))))
                if seen:
                    out |= {"found": True, "called": t.name, "x": round(u / 0.64), "y": round(v / 0.48)}
                    near = far - t.half
                    fu, fv, there = way.spot(view, [near * math.cos(math.radians(off))], [near * math.sin(math.radians(off))])
                    if there[0]:
                        out |= {"floor_x": round(fu[0] / 0.64), "floor_y": round(fv[0] / 0.48)}
        return out

    def looks(self, prompt, jpeg):
        self.asked["look"] += 1
        (x, y, heading), _ = self._view(jpeg)
        c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        for cm in range(80):
            for left in (-0.1, -0.05, 0.0, 0.05, 0.1):
                ahead = way.TOES + cm / 100
                px, py = x + ahead * c - left * s, y + ahead * s + left * c
                for t in self.room.things:
                    if math.hypot(px - t.x, py - t.y) < t.half:
                        return {"clear": True, "what": t.name, "free_cm": cm, "somebody": False, "feet_x": -1, "feet_y": -1}
        return {"clear": True, "what": "", "free_cm": 80, "somebody": False, "feet_x": -1, "feet_y": -1}


@pytest.fixture
def he(tmp_path, monkeypatch, narrow):
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(around, "QUIET_S", 0)

    them = []

    def make(*what, **more):
        if them:
            them.pop().close()
        them.append(him := He(*what, **more))
        monkeypatch.setattr(things, "BodyClient", lambda: him)
        monkeypatch.setattr(things, "_ask", him.points)
        monkeypatch.setattr(way, "_ask", him.looks)
        return him
    yield make
    them.pop().close()


BALL = ("the red ball", 0.9, 0.3, 0.045)


def test_he_says_where_it_is_and_looks_at_it(he, monkeypatch, tmp_path):
    _neck(monkeypatch, 80)
    him = he(BALL)
    got = things.find_thing("the red ball")
    _, off = him.room.far(him.room.things[0], him.at)
    assert got == {"found": "the red ball", "where": "18 degrees to my left", "how_far": "about 90 cm"}
    assert abs(him.head["pan"] - off) < 2 and -21 < him.head["tilt"] < -15
    assert {m for m, _ in him.did} == {"look"}
    assert (tmp_path / "user/abilities/things/page/last_found.jpg").exists()


@pytest.mark.parametrize("x, y", [(-0.8, 0.5), (-0.7, -0.6), (0.1, 0.9), (0.6, 0.55)])
def test_what_is_beside_or_behind_him_he_finds_by_turning(he, x, y):
    him = he(("the plant", x, y, 0.1))
    got = things.find_thing("the plant")
    _, off = him.room.far(him.room.things[0], him.at)
    assert got["found"] == "the plant" and abs(him.head["pan"] - off) < 16  # and then he looks at it
    assert any(m.startswith("turn_") for m, _ in him.did)


def _neck(monkeypatch, deg):
    monkeypatch.setitem(neck.RANGE, "pan", (-deg, deg))
    monkeypatch.setattr(things.Eyes, "neck_turns", property(lambda self: deg > 0, lambda self, value: None), raising=False)


@pytest.mark.parametrize("neck_deg", [0, 20, 40, 80])
@pytest.mark.parametrize("off", range(-165, 181, 30))
def test_wherever_it_is_around_him_he_finds_it(he, monkeypatch, neck_deg, off):
    _neck(monkeypatch, neck_deg)
    him = he(("the plant", math.cos(math.radians(off)), math.sin(math.radians(off)), 0.1))
    assert things.find_thing("the plant")["found"] == "the plant" and him.asked["point"] < 12
    if neck_deg == 80 and abs(off) <= 90:
        assert not any(m.startswith("turn_") for m, _ in him.did)  # for that he needs no feet


@pytest.mark.parametrize("neck_deg, goes, off, finds", [(0, 1.0, 140, True), (0, 1.0, -130, True), (0, 1.0, 180, False),
                                                        *((80, goes, off, True) for goes in (1.0, 0.89, 0.85) for off in (180, 150, -150))])
def test_on_his_cables_he_looks_as_far_as_they_let_him(he, monkeypatch, neck_deg, goes, off, finds):
    """They let him turn 120 degrees to each side. His head goes a bit less far than it is told."""
    _neck(monkeypatch, neck_deg)
    him = he(("the plant", math.cos(math.radians(off)), math.sin(math.radians(off)), 0.1))
    does = him._do

    def on_a_cable(move, count, job):
        if abs(him.at[2] + {"turn_left": 15, "turn_right": -15}.get(move, 0) * count) > max(120, abs(him.at[2])):
            raise BodyError("my cables would wind around me")
        return does(move, count, job)
    monkeypatch.setattr(him, "_do", on_a_cable)
    him.goes = goes
    if finds:
        assert things.find_thing("the plant")["found"] == "the plant"
    else:
        with pytest.raises(AbilityError, match="everywhere I can"):
            things.find_thing("the plant")
        assert {m for m, _ in him.did if m.startswith("turn")} == {"turn_left", "turn_right"} and him.asked["point"] < 9
        _until(lambda: abs(him.at[2]) < 10)


@pytest.mark.parametrize("works", [0, 1, 2])
def test_when_his_neck_gives_up_he_goes_on_with_his_feet(he, monkeypatch, works):
    """In the dark, say, where the camera can't watch it: after so many looks to the side."""
    _neck(monkeypatch, 80)
    him = he(("the plant", -0.7, 0.7, 0.1))
    looks, done = things.Eyes.glance, []

    def glance(self, pan=None, tilt=None):
        if pan:
            done.append(pan)
            if len(done) > works:
                raise BodyError("I see too little to watch my neck, so I keep it still")
        return looks(self, pan, tilt)
    monkeypatch.setattr(things.Eyes, "glance", glance)
    assert things.find_thing("the plant")["found"] == "the plant"
    assert len(done) <= works + 4 and any(m == "turn_left" for m, _ in him.did)


def test_his_neck_comes_back_by_itself(he, monkeypatch):
    """It does not stay turned far for longer than 8 s. That is not somebody who wants him to look elsewhere."""
    _neck(monkeypatch, 80)
    him = he(("the plant", 0.1, 0.9, 0.1), ("the red ball", -0.8, 0.1, 0.05))
    slow = him.points

    def comes_back(tilt=None):
        for head in (him.head, him.goal):
            head |= {"pan": 0.0} if tilt is None else {"pan": 0.0, "tilt": tilt}
        him._picture = him.sees()

    def points(prompt, jpeg):  # the model takes long
        if abs(him.head["pan"]) > neck.FAR_DEG:
            comes_back()
        return slow(prompt, jpeg)
    monkeypatch.setattr(things, "_ask", points)
    assert things.find_thing("the plant")["found"] == "the plant"
    assert things.go_to_thing("the red ball")["right_in_front_of_me_now"] == "the red ball"
    comes_back(things.LEVEL)
    eyes = things._begin()
    eyes.level = things.LEVEL
    looks = things._looks(eyes)
    assert [round(next(looks).pan) for _ in range(2)] == [0, 60]
    state = him.teddyd.state

    def just_then():
        was = state()
        comes_back()
        return was
    monkeypatch.setattr(him.teddyd, "state", just_then)  # in the very moment in which he wants to know where it is
    assert eyes.glance(-60.0).pan == -60 * neck.GOES
    monkeypatch.setattr(him.teddyd, "state", state)
    comes_back(things.LEVEL + 5)  # but this is
    with pytest.raises(around.Ended, match="somewhere else"):
        next(looks)


def test_a_look_that_ends_a_bit_beside_will_do(he, monkeypatch):
    """The camera measures the wide turns of his neck a few degrees off, and then `glance` says that it is not there."""
    _neck(monkeypatch, 80)
    him = he(("the plant", 0.2, 0.9, 0.1))
    him.goes = 0.82
    assert things.find_thing("the plant")["found"] == "the plant" and not any(m.startswith("turn_") for m, _ in him.did)


def _until(so):
    until = time.monotonic() + 20
    while not so():
        assert time.monotonic() < until
        time.sleep(0.05)


def test_what_is_not_there_he_does_not_find(he):
    him = he(("the blue ball", 0.8, 0.0, 0.045))
    with pytest.raises(AbilityError, match="don't see the red ball"):
        things.find_thing("the red ball")
    assert 5 <= him.asked["point"] <= 12 and him.at[2] > 200  # once around
    _until(lambda: abs(him.at[2] - 360) <= 10 and him.head == {"pan": 0.0, "tilt": 0.0})  # to look at whoever has asked him


def test_he_points_with_the_arm_that_is_nearer(he, monkeypatch):
    him = he(BALL)
    assert things.point_at_thing("the red ball")["pointed"] and him.did[-1] == ("point_forward_left", 1)
    _neck(monkeypatch, 80)
    him = he(("the door", 0.1, -1.2, 0.1))
    things.point_at_thing("the door")
    assert him.did[-1] == ("point_right", 1) and not any(m.startswith("turn_") for m, _ in him.did)
    him = he(("the door", 1.0, -0.9, 0.1))
    things.point_at_thing("the door")
    assert him.did[-1][0].startswith("point_forward_") and ("turn_right", 3) in him.did


@pytest.mark.parametrize("x, y", [(0.9, 0.3), (1.4, -0.8), (-0.6, 0.7), (0.45, 0.0)])
def test_he_walks_up_to_it_and_stops_before_it(he, x, y):
    him = he(("the red ball", x, y, 0.045))
    got = things.go_to_thing("the red ball")
    far, off = him.room.far(him.room.things[0], him.at)
    assert got["right_in_front_of_me_now"] == "the red ball" and 0.2 < far < 0.42 and abs(off) < 25 and not him.bumps
    assert got["walked_cm"] > 0 and max(n for m, n in him.did if m == "walk_forward") <= 5


def test_he_goes_around_what_stands_in_between(he):
    him = he(("the red ball", 1.3, 0.0, 0.045), ("the box", 0.6, 0.02, 0.08))
    got = things.go_to_thing("the red ball")
    far, _ = him.room.far(him.room.things[0], him.at)
    assert got["right_in_front_of_me_now"] and far < 0.42 and not him.bumps and any(m.startswith("turn_") for m, _ in him.did)


@pytest.mark.parametrize("called, there", [("a black book", True), ("a green book", False), ("something flat", False)])
def test_a_long_thing_is_not_in_its_own_way(he, monkeypatch, called, there):
    """The free floor ends at its near end, and the place that a model points at is a good bit further away."""
    him = he(("the black book", 0.8, 0.0, 0.045))
    monkeypatch.setattr(way, "_ask", lambda prompt, jpeg: (said := him.looks(prompt, jpeg)) | (
        {"free_cm": max(0, said["free_cm"] - 25), "what": called} if said["what"] else {}))
    if there:
        assert things.go_to_thing("the black book")["right_in_front_of_me_now"] and not any(m.startswith("turn_") for m, _ in him.did)
    else:
        with suppress(AbilityError):
            things.go_to_thing("the black book")
        assert any(m.startswith("turn_") for m, _ in him.did)  # around what lies before it


def test_he_notices_that_something_holds_him(he, monkeypatch):
    """His shoulder is at a chair, where his eyes don't see it."""
    him = he(("the red ball", 1.2, 0.0, 0.045))
    real = him.room.blocked
    monkeypatch.setattr(him.room, "blocked", lambda x, y: real(x, y) or ("the chair" if x > 0.2 and abs(him.at[2]) < 20 else None))
    assert things.go_to_thing("the red ball")["right_in_front_of_me_now"]
    far, _ = him.room.far(him.room.things[0], him.at)
    assert far < 0.42 and any(m.startswith("turn_") for m, _ in him.did) and len(him.bumps) < 4
    him = he(("the red ball", 1.2, 0.0, 0.045))
    monkeypatch.setattr(him.room, "blocked", lambda x, y: "the chair" if (x, y) != him.at[:2] else None)
    with pytest.raises(AbilityError, match="something holds me"):
        things.go_to_thing("the red ball")
    assert sum(m == "walk_forward" for m, _ in him.did) < 8


def test_what_nobody_can_pass_ends_it(he, monkeypatch):
    him = he(BALL)
    monkeypatch.setattr(way, "_ask", lambda prompt, jpeg: him.looks(prompt, jpeg) | {"free_cm": 12, "what": "a black cable"})
    with pytest.raises(AbilityError, match="a black cable is in my way"):
        things.go_to_thing("the red ball")
    assert not any(m == "walk_forward" for m, _ in him.did)


def test_nobody_can_tell_and_somebody_says_stop(he, monkeypatch):
    he(BALL)

    def nobody(prompt, jpeg):
        raise BodyError("I can't tell what I see right now: no model")
    monkeypatch.setattr(things, "_ask", nobody)
    with pytest.raises(BodyError, match="can't tell"):
        things.find_thing("the red ball")
    he(("the blue ball", 0.8, 0.0, 0.045))
    monkeypatch.setattr(things, "stopped", lambda: True)
    with pytest.raises(AbilityError, match="stopped"):
        things.find_thing("the red ball")
