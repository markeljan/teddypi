"""He finds what somebody names, points at it and walks up to it (abilities/things.py), in the room of tools/model_eval/playroom.py. The
models here see everything right: what they look at is told by how bright the picture is."""

import importlib.util
import math
import sys
import threading
import time
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from teddypi.abilities import AbilityError, things
from teddypi.core import bus
from teddypi.core.client import BodyError
from teddypi.motion import around, going, neck, way
from teddypi.motion.around import View, arrived, pixels

spec = importlib.util.spec_from_file_location("playroom", Path(__file__).parents[1] / "tools/model_eval/playroom.py")
playroom = sys.modules["playroom"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(playroom)


HIGH = 0.035  # so high above the floor is the middle of a thing
HIDES = {False: (74, 73, 72, 71, 68, 65, 59, 48, 30, 25, 20, 18), True: (57, 56, 56, 54, 53, 52, 52, 55, 40, 37, 36, 34)}
# so many degrees below the horizon his own chest, shoulders and arms begin, 0, 10 ... 110 degrees to his side, when his head points
# straight ahead and when it is turned to that side (reckoned with the lab's model of him as he stands)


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
        self.strips, self.count_s = threading.local(), 0.04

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
                if (at := self._sees(view, far, off, HIGH)) is not None:
                    out |= {"found": True, "called": t.name, "x": at[0], "y": at[1]}
                    if (at := self._sees(view, far - t.half, off, 0.0)) is not None:
                        out |= {"floor_x": at[0], "floor_y": at[1]}
        return out

    def _sees(self, view, far, off, high):
        """Where in the picture, in thousandths, he sees what is there, so high above the floor. None: nowhere."""
        ahead, left, eye = way.seen_from(view.up, view.pan, view.tilt, None)
        dx, dy = far * math.cos(math.radians(off)) - ahead, far * math.sin(math.radians(off)) - left
        aside, up = np.degrees(np.arctan2(dy, dx)), np.degrees(np.arctan2(high - eye, math.hypot(dx, dy)))
        u, v, seen = pixels(view, aside, up)
        free = -up < np.interp(abs(aside), range(0, 111, 10), HIDES[abs(view.pan) > 30])
        return (round(u / 0.64), round(v / 0.48)) if seen and free else None

    def draws(self, view, half=0.0, off=0.0, lines=way.LINES):
        """Whoever asks right after that for what is in this picture means the strip that leads so far to his left."""
        self.strips.off = [*getattr(self.strips, "off", []), off]
        return view.bgr

    def looks(self, prompt, *jpegs, schema=way.FREE):
        self.asked["look"] += 1
        offs, self.strips.off = self.strips.off, []
        said = [self._strip(self._view(jpeg)[0], off) for jpeg, off in zip(jpegs, offs, strict=True)]
        return {"strips": said} if "strips" in schema["required"] else said[0]

    def _strip(self, at, off):
        x, y, heading = at[0], at[1], at[2] + off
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
    monkeypatch.setattr(around, "TICK_S", 0.005)  # he walks 25 times as quickly
    monkeypatch.setattr(going, "TELL_S", 0.02)

    them = []

    def make(*what, **more):
        if them:
            them.pop().close()
        them.append(him := He(*what, **more))
        monkeypatch.setattr(things, "BodyClient", lambda: him)
        monkeypatch.setattr(things, "_ask", him.points)
        monkeypatch.setattr(way, "_ask", him.looks)
        monkeypatch.setattr(way, "drawn", him.draws)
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


@pytest.mark.parametrize("cm", [15, 20, 30])  # nearer than 13 his own chest hides it
@pytest.mark.parametrize("off", range(-120, 181, 60))
def test_what_lies_right_at_his_feet_he_finds_too(he, monkeypatch, cm, off):
    _neck(monkeypatch, 80)
    him = he(("the red ball", cm / 100 * math.cos(math.radians(off)), cm / 100 * math.sin(math.radians(off)), 0.033))
    assert things.find_thing("the red ball")["how_far"] in {f"about {5 * round(cm / 5 + k)} cm" for k in (-1, 0, 1)}


def test_his_head_does_not_come_up_in_the_middle_of_the_next_search(he, monkeypatch):
    """It looks at what he has found for 20 s. Asked for something else meanwhile he may be looking down again just then."""
    him = he(("the red ball", 0.16, 0.0, 0.033), ("the plant", 0.3, 0.6, 0.045))
    timers, more, thinks = [], [], him.points
    monkeypatch.setattr(things.threading, "Timer", lambda s, does, args=(): timers.append((does, args)) or SimpleNamespace(start=int))
    assert things.find_thing("the red ball")["found"] and him.head["tilt"] < things.LEVEL
    looked = him.wish

    def asks(prompt, jpeg):
        if timers and (before := him.wish) > looked and arrived(him.head["tilt"], things.LOW):  # down again, for the plant
            does, args = timers.pop()
            does(*args)
            more.append(him.wish - before)
        return thinks(prompt, jpeg)
    monkeypatch.setattr(things, "_ask", asks)
    assert things.find_thing("the plant")["found"] == "the plant"
    assert more == [0] and len(timers) == 1  # the second one's own


def test_he_does_not_look_elsewhere_while_a_model_still_thinks(he, monkeypatch):
    """It lay before his feet, but half a second before he knew that his head turned aside. And back, that took him seven."""
    _neck(monkeypatch, 80)
    him = he(("the red ball", 0.2, 0.0, 0.033))
    glance, pans = things.Eyes.glance, []

    def looks(eyes, pan=None, tilt=None, **how):
        pans.append(pan or 0)
        return glance(eyes, pan, tilt, **how)
    monkeypatch.setattr(things.Eyes, "glance", looks)
    monkeypatch.setattr(things, "_ask", lambda *what: (time.sleep(things.SOON_S / 2), him.points(*what))[1])
    assert things.find_thing("the red ball")["found"] and max(map(abs, pans)) < 5


def _neck(monkeypatch, deg):
    monkeypatch.setitem(neck.RANGE, "pan", (-deg, deg))
    monkeypatch.setattr(things.Eyes, "neck_turns", property(lambda self: deg > 0, lambda self, value: None), raising=False)


@pytest.mark.parametrize("neck_deg", [0, 20, 40, 80])
@pytest.mark.parametrize("off", range(-165, 181, 30))
def test_wherever_it_is_around_him_he_finds_it(he, monkeypatch, neck_deg, off):
    _neck(monkeypatch, neck_deg)
    him = he(("the plant", math.cos(math.radians(off)), math.sin(math.radians(off)), 0.1))
    assert things.find_thing("the plant")["found"] == "the plant" and him.asked["point"] < 19  # two to a look
    if neck_deg == 80 and abs(off) <= 90:
        assert not any(m.startswith("turn_") for m, _ in him.did)  # for that he needs no feet


@pytest.mark.parametrize("wound, on", [(0, -1), (150, -1), (-20, 1)])
def test_behind_him_his_feet_turn_him_on_and_he_looks_straight_ahead(he, monkeypatch, wound, on):
    """It lay behind him on his right, and he turned all around to the left first, with his head aside at every stop: 67 s
    (2027-01-01). A cable may hang on him also where nobody limits him, so he turns to the side where it has more room."""
    _neck(monkeypatch, 80)
    him = he(("the plant", math.cos(math.radians(110)), on * math.sin(math.radians(110)), 0.1))
    state, does, points, turns, looks = him._state, him._do, him.points, [], []
    monkeypatch.setattr(him, "_state", lambda: state() | {"tether": {"on": False, "turned_deg": wound + him.at[2]}})
    monkeypatch.setattr(him, "_do", lambda move, *how: turns.append((move.split("_")[1], him.head["tilt"])) or does(move, *how))
    monkeypatch.setattr(things, "_ask", lambda prompt, jpeg: looks.append(him.eyes.of(jpeg)) or points(prompt, jpeg))
    assert things.find_thing("the plant")["found"] == "the plant"
    assert {*turns} == {("right" if on < 0 else "left", things.LEVEL)} and len(turns) < 5
    assert {round(pan) for at, pan, _ in looks if abs(at[2]) > 30} == {0}


@pytest.mark.parametrize("beside", [0, 20])
def test_a_model_looks_while_his_neck_still_makes_sure_where_his_head_is(he, monkeypatch, beside):
    """So he knows a second sooner what lies to his side. Was his head elsewhere after all, it looks once more."""
    _neck(monkeypatch, 80)
    him, glance, asked = he(("the plant", 0.5, 0.85, 0.1)), things.Eyes.glance, []
    points = him.points

    def looks(eyes, pan=None, tilt=None, soon=None, **how):
        view, n = glance(eyes, pan, tilt, **how), len(asked)
        if soon and soon(replace(view, heading=view.heading + beside)):
            _until(lambda: len(asked) > n)
        return view
    monkeypatch.setattr(things.Eyes, "glance", looks)
    monkeypatch.setattr(things, "_ask", lambda prompt, jpeg: asked.append(him.eyes.of(jpeg)[1:]) or points(prompt, jpeg))
    left = int(things.find_thing("the plant")["where"].removesuffix(" degrees to my left"))
    assert abs(left - 60) < 3 and sum(pan > 30 and tilt == things.LEVEL for pan, tilt in asked) == (2 if beside else 1)


def test_found_already_his_head_need_not_go_down(he, monkeypatch):
    him, glance = he(BALL), things.Eyes.glance

    def looks(eyes, pan=None, tilt=None, **how):
        if tilt == things.LOW:
            _until(how["unless"])
            raise around.NoNeed
        return glance(eyes, pan, tilt, **how)
    monkeypatch.setattr(things.Eyes, "glance", looks)
    assert things.find_thing("the red ball")["found"] == "the red ball"
    assert min(tilt for _, _, tilt in him.eyes.seen) > things.LOW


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
        assert {m for m, _ in him.did if m.startswith("turn")} == {"turn_left", "turn_right"} and him.asked["point"] < 15
        _until(lambda: abs(him.at[2]) < 10)


@pytest.mark.parametrize("works", [0, 1, 2])
def test_when_his_neck_gives_up_he_goes_on_with_his_feet(he, monkeypatch, works):
    """In the dark, say, where the camera can't watch it: after so many looks to the side."""
    _neck(monkeypatch, 80)
    him = he(("the plant", -0.7, 0.7, 0.1))
    looks, done = things.Eyes.glance, []

    def glance(self, pan=None, tilt=None, **how):
        if pan:
            done.append(pan)
            if len(done) > works:
                raise BodyError("I see too little to watch my neck, so I keep it still")
        return looks(self, pan, tilt, **how)
    monkeypatch.setattr(things.Eyes, "glance", glance)
    assert things.find_thing("the plant")["found"] == "the plant"
    assert len(done) <= works + 4 and any(m == "turn_right" for m, _ in him.did)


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
    with things.looking() as eyes:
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
        him.wish += 1  # but this is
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
    assert 5 <= him.asked["point"] <= 15 and him.at[2] < -200  # once around: seven ways at most, and two to a look
    # the way he has come, because a cable may hang on him, and then he looks at whoever has asked him
    _until(lambda: abs(him.at[2]) <= 10 and him.head == {"pan": 0.0, "tilt": 0.0})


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
    far, off = him.room.far(him.room.things[0], him.at)  # a count more or less, so quickly he walks here
    assert got["right_in_front_of_me_now"] == "the red ball" and 0.17 < far < 0.42 and abs(off) < 25 and not him.bumps
    assert got["walked_cm"] > 0 and sum(m == "walk_forward" for m, _ in him.did) <= 2  # in one go, once he knows the floor


def test_what_lies_right_before_his_feet_he_sees_at_once(he):
    him = he(("the keys", 0.2, 0.03, 0.03))
    assert things.find_thing("the keys")["how_far"] == "about 15 cm"
    assert {m for m, _ in him.did} == {"look"} and him.asked["point"] <= 3


def test_it_goes_on_while_he_walks_and_he_goes_after_it(he, monkeypatch):
    """A ball that somebody has kicked, say."""
    him = he(("the red ball", 1.0, 0.0, 0.045))
    count, ball = him._count, him.room.things[0]

    def rolls(*args, **how):
        if 0.3 < him.at[0] < 0.4:
            ball.x, ball.y = 1.2, 0.3
        return count(*args, **how)
    monkeypatch.setattr(him, "_count", rolls)
    assert things.go_to_thing("the red ball")["right_in_front_of_me_now"]
    far, off = him.room.far(ball, him.at)
    assert far < 0.42 and abs(off) < 25 and sum(m == "walk_forward" for m, _ in him.did) <= 2


def test_it_is_gone_before_he_is_there(he, monkeypatch):
    him = he(("the red ball", 1.3, 0.0, 0.045))
    count = him._count

    def goes(*args, **how):
        if him.at[0] > 0.3:
            him.room.things.clear()
        return count(*args, **how)
    monkeypatch.setattr(him, "_count", goes)
    with pytest.raises(AbilityError, match="don't see the red ball any more"):
        things.go_to_thing("the red ball")
    assert him.at[0] < 1.0


def test_told_that_it_is_enough_he_stops_with_the_next_step(he, monkeypatch):
    him = he(("the red ball", 1.5, 0.0, 0.045))
    monkeypatch.setattr(things, "stopped", lambda: him.at[0] > 0.4)
    with pytest.raises(AbilityError, match="stopped on the way"):
        things.go_to_thing("the red ball")
    assert 0.4 < him.at[0] < 0.6


def test_thrown_over_on_the_way_he_looks_for_it_again(he, monkeypatch):
    """He is up again, turned aside and a bit further on."""
    him, fell = he(("the red ball", 1.5, 0.0, 0.045)), []
    count = him._count

    def falls(*args, **how):
        did = count(*args, **how)
        if him.at[0] > 0.5 and not fell:
            fell.append(him.at)
            him.at = him.at[0], him.at[1] + 0.3, him.at[2] + 100
            bus.publish("fell", {"how": "front"})
        return did
    monkeypatch.setattr(him, "_count", falls)
    assert things.go_to_thing("the red ball")["right_in_front_of_me_now"] == "the red ball"
    far, off = him.room.far(him.room.things[0], him.at)
    assert fell and far < 0.42 and abs(off) < 25 and any(m == "turn_right" for m, _ in him.did)


@pytest.mark.parametrize("box_m", [0.6, 0.95, 1.1])
def test_he_goes_around_what_stands_in_between(he, box_m):
    """Also when it is right before the ball, where he wants to stand himself."""
    him = he(("the red ball", 1.3, 0.0, 0.045), ("the box", box_m, 0.02, 0.08))
    got = things.go_to_thing("the red ball")
    far, _ = him.room.far(him.room.things[0], him.at)
    assert got["right_in_front_of_me_now"] and far < 0.42 and not him.bumps and any(m.startswith("turn_") for m, _ in him.did)


@pytest.mark.parametrize("called, sooner, there", [
    ("a black book", 25, True), ("a green book", 45, False), ("something flat", 45, False)])
def test_a_long_thing_is_not_in_its_own_way(he, monkeypatch, called, sooner, there):
    """The free floor ends at its near end, and the place that a model points at is a good bit further away."""
    him = he(("the black book", 0.8, 0.0, 0.045))
    monkeypatch.setattr(way, "_ask", lambda prompt, *jpegs, **how: (said := him.looks(prompt, *jpegs, **how)) | (
        {"free_cm": max(0, said["free_cm"] - sooner), "what": called} if said.get("what") else {}))
    if there:
        assert things.go_to_thing("the black book")["right_in_front_of_me_now"] and not any(m.startswith("turn_") for m, _ in him.did)
    else:
        with suppress(AbilityError, BodyError):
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
    with pytest.raises(BodyError, match="something that holds me is in my way"):
        things.go_to_thing("the red ball")
    assert sum(m == "walk_forward" for m, _ in him.did) < 8


def test_what_nobody_can_pass_ends_it(he, monkeypatch):
    him = he(BALL)
    cable = {"clear": True, "free_cm": 24, "what": "a black cable"}
    monkeypatch.setattr(way, "_ask", lambda prompt, *jpegs, schema=way.FREE: (
        him.looks(prompt, *jpegs) | cable if schema is way.FREE else {"strips": [cable] * len(jpegs)}))
    with pytest.raises(BodyError, match="a black cable is in my way"):
        things.go_to_thing("the red ball")
    assert sum(n for m, n in him.did if m == "walk_forward") <= 3  # 8 cm before it, then a bit back: he looks for a way past it


@pytest.mark.parametrize("ability", [things.find_thing, things.point_at_thing, things.go_to_thing])
def test_told_something_else_while_he_still_gets_ready(he, monkeypatch, ability):
    def rises(eyes):
        raise around.Ended("I was given something else to do")
    he(BALL)
    monkeypatch.setattr(things.Eyes, "rise", rises)
    with pytest.raises(AbilityError, match="given something else"):
        ability("the red ball")


@pytest.mark.parametrize("how, why", [("stop", "told to stop"), ("enough", "stopped looking"), ("found", None),
                                      ("broken", "a fault")])
def test_his_head_comes_up_again(he, monkeypatch, how, why):
    """It had stayed down after every search that somebody ended, and before the thing that he had found (2027-01-01)."""
    him, low = he(("the red ball", 0.4, 0.0, 0.045)), []
    points = him.points

    def asked(prompt, jpeg):
        if him.head["tilt"] < things.LEVEL - 5 and not low:
            low.append(him.head["tilt"])
            if how == "stop":
                bus.publish("stopped", {"latched": False})
            elif how == "broken":
                raise ValueError("a fault of the program")
        nothing = {"found": False, "called": "", "x": 0, "y": 0, "floor_x": -1, "floor_y": -1}
        return points(prompt, jpeg) if how == "found" else nothing
    monkeypatch.setattr(things, "_ask", asked)
    monkeypatch.setattr(things, "stopped", lambda: how == "enough" and bool(low))
    monkeypatch.setattr(things, "LOOKS_S", 0.3)
    if why:
        with pytest.raises(ValueError if how == "broken" else AbilityError, match=why):
            things.find_thing("the red ball")
    else:
        assert things.find_thing("the red ball")["found"] == "the red ball" and him.head["tilt"] < -20
        time.sleep(0.6)
    assert him.head["tilt"] > -5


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
