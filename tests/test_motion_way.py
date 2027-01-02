"""He looks at the floor in front of him before he walks (motion/way.py)."""

import json
import math
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import needs_model

from teddypi.core.client import LIKE, BodyError
from teddypi.motion import gait, neck, way
from teddypi.motion.around import View
from teddypi.motion.way import (ASIDE_DEG, FREE, FREE_NEAR, HANDS, HIMSELF, LINES, NEAR_BLIND_CM, NEAR_LINES, NEAR_TILT, OVER,
                                SET_DOWN, TILT, TOES, Free, ahead, drawn, place, spot, towards)
from teddypi.teddyd.place import seen_from

cv2 = pytest.importorskip("cv2")
PIXELS = np.stack(np.meshgrid(np.arange(640.0), np.arange(480.0)), -1).reshape(-1, 2)
SAID = {"clear": True, "what": "a black cable.", "free_cm": 42, "somebody": False, "drop": False, "feet_x": -1, "feet_y": 0}


def looks(lean=0.0, tilt=TILT, pan=0.0, light=150):
    """What he sees of an even floor, and where on it every pixel is: metres ahead of his toes and to his left."""
    up = (-math.cos(math.radians(lean)), 0.0, math.sin(math.radians(lean)))
    rays, lens = neck.Lens.load().rays(PIXELS) @ (neck.attitude(up) @ neck.axes(pan, tilt)).T, seen_from(up, pan, tilt)
    far = np.where(rays[:, 2] < -0.02, -lens[2] / np.minimum(rays[:, 2], -0.02), np.nan)
    at = np.stack([far * rays[:, 0] + lens[0] - TOES, far * rays[:, 1] + lens[1]], -1).reshape(480, 640, 2)
    return View(np.full((480, 640, 3), light, np.uint8), 30.0 + pan, up, tilt, pan), at


@pytest.mark.parametrize("how", [{}, {"lean": 4.0}, {"lean": -3.0, "tilt": TILT - 3}, {"pan": 9.0}, {"off": 12.0}])
def test_the_strip_lies_on_the_floor_in_front_of_his_feet(how):
    off = how.pop("off", 0.0)
    view, at = looks(**how)
    blue, _, red = np.moveaxis(drawn(view, off=off), 2, 0).astype(int)
    c, s = math.cos(math.radians(off)), math.sin(math.radians(off))
    x, y = np.array([[c, s], [-s, c]]) @ (at[red - blue > 120] + (TOES, 0)).T - [[TOES], [0]]  # yellow on grey
    assert abs(y).min() > way.HALF - 0.005  # nothing in the strip is covered
    edge = abs(y) < way.HALF + 0.005
    assert -0.01 < x[edge].min() < 0.2 and x[edge].max() == pytest.approx(LINES[-1] / 100, abs=0.02)
    off = np.abs(x[~edge & (y > 0)][:, None] - np.array(LINES) / 100)  # the marks to his left, where no numbers are
    assert off.min(1).max() < 0.012 and set(off.argmin(1)) == set(range(len(LINES))) and (y < -way.HALF - way.MARK).any()


@pytest.mark.parametrize("lean", [0.0, 4.0, -3.0])
def test_right_before_his_toes_he_sees_the_strip_from_ten_centimetres_on(lean):
    view, at = looks(lean, neck.GOES * NEAR_TILT)
    blue, _, red = np.moveaxis(drawn(view, lines=NEAR_LINES), 2, 0).astype(int)
    x, y = at[red - blue > 120].T
    edge = abs(abs(y) - way.HALF) < 0.005
    assert 0.03 < x[edge].min() < NEAR_BLIND_CM / 100 and x[edge].max() == pytest.approx(NEAR_LINES[-1] / 100, abs=0.01)


def test_a_line_that_his_picture_cuts_off_has_its_numbers_in_the_strip(monkeypatch):
    """Without them a model took the lowest mark that it saw there, 30, for the first one, 20 (31 December)."""
    numbers = []
    monkeypatch.setattr(cv2, "putText", lambda bgr, text, at, *_: numbers.append((text, at[0])))
    drawn(looks(pan=-61.0)[0], way.HALF + way.MORE, -30.0)
    by_ink = numbers[:len(numbers) // 2]
    assert sorted(text for text, x in by_ink if x < 60) == [str(cm) for cm in LINES[1:]]  # to his left it begins after 25 cm
    assert sorted(text for text, x in by_ink if x > 60) == [str(cm) for cm in LINES]


class Looks:
    """His neck and his eyes, over an even floor."""

    goes, pan, bend = (-76.0, 76.0), 0.0, staticmethod(lambda hold_s: None)
    body = SimpleNamespace(now=lambda: SimpleNamespace(place=(0.0, 0.0, 0.0)))

    def __init__(self):
        self.did = []

    def looks(self, pan, tilt):
        self.pan = way.neck.GOES * pan
        self.did.append(self.pan)
        return looks(pan=self.pan, tilt=tilt)[0]

    def straighten(self, tilt):
        self.did.append(0.0)


@pytest.mark.parametrize("off", [0.0, 14.0, -14.0])  # so far beside where he faces is the spot he walks to
def test_the_strips_past_something_are_whole_in_his_pictures(off, monkeypatch):
    asked, numbers = [], []
    monkeypatch.setattr(way, "_read", lambda strips, what, on: asked.extend(strips) or [])
    monkeypatch.setattr(cv2, "putText", lambda bgr, text, at, *_: numbers.append((text, *at)))
    with pytest.raises(BodyError, match="a box is in my way, and I see no way past it"):
        way.past(Looks(), "a box", 38, (math.cos(math.radians(off)), math.sin(math.radians(off))))
    assert sorted(round(lead - off) for _, lead in asked) == [-80, -55, -30, 30, 55, 80]
    assert max(abs(view.pan) for view, _ in asked) < 70  # his neck may get stuck where it ends
    for view, lead in asked:
        numbers.clear()
        drawn(view, way.HALF + way.MORE, lead)
        assert {text for text, _, _ in numbers} == {str(cm) for cm in LINES} and all(0 <= x < 618 for _, x, _ in numbers)
        c, s = math.cos(math.radians(lead)), math.sin(math.radians(lead))
        for side in (way.HALF + way.MORE, -way.HALF - way.MORE):
            ahead, short = np.linspace(0.25, 0.8, 12) + TOES, max(0.0, abs(lead - view.pan) - 30)  # his neck ends there
            assert spot(view, c * ahead - s * side, s * ahead + c * side)[2].all() or 0 < short < way.SHORT_DEG or lead < -90


@pytest.mark.parametrize("free, side, goes", [
    ({30: 80, -30: 80}, 0, 30), ({30: 20, 55: 80, -30: 80}, 0, -30), ({30: 20, 55: 80, -30: 80}, 1, 55), ({80: 80, -55: 80}, 0, -55),
    ({55: 60, -80: 80}, 0, -80), ({55: 60, -80: 80}, 1, 55), ({30: None, -80: 55}, 0, -80), ({30: 49}, 0, None), ({30: None}, 0, None)])
def test_he_takes_the_way_past_it_that_leads_him_the_least_aside(free, side, goes, monkeypatch):
    """free: so many cm of the strip to that side. None: nobody can say anything about that side."""
    waits, he = Event(), Looks()

    def reads(strips, what, on):
        if min(lead for _, lead in strips) < 0 and goes in (30, 55) and free[goes] == 80:
            waits.wait(5)  # what is on that side he need not know any more
        if None in (said := [free.get(round(lead), 0) for _, lead in strips]):
            raise BodyError("no model answers")
        return [Free(cm, off=lead) for cm, (_, lead) in zip(said, strips)]

    monkeypatch.setattr(way, "_read", reads)
    if goes is None:
        with pytest.raises(BodyError, match="no model answers" if None in free.values() else "I see no way past it"):
            way.past(he, "a box", 38, (1.0, 0.0), side)
    else:
        assert way.past(he, "a box", 38, (1.0, 0.0), side).off == goes and not waits.is_set()
        assert he.did[0] > 0 > he.did[1] and he.did[2:] == [0]  # to both sides, and straight ahead while they are read
    waits.set()


def test_each_strip_has_an_answer_of_its_own(monkeypatch):
    said = [{"clear": True, "what": "a cup.", "free_cm": 61}, {"clear": False, "what": "", "free_cm": 0}]
    monkeypatch.setattr(way, "_ask", lambda prompt, *jpegs, schema: {"strips": said})
    strips = [(looks()[0], 30.0), (looks()[0], -30.0)]
    assert [(free.cm, free.what, free.off) for free in way._read(strips, "a box", "the carpet")] == [(61.0, "a cup", 30.0)]
    said.pop()  # which of them has it left out?
    with pytest.raises(BodyError, match="mixed up my pictures"):
        way._read(strips, "a box", "the carpet")


@pytest.mark.parametrize("how", [{}, {"lean": 4.0}, {"lean": -3.0, "tilt": TILT - 3}, {"pan": 9.0}])
def test_a_point_in_his_picture_is_a_place_on_the_floor(how):
    view, _ = looks(**how)
    for ahead_m, left_m in ((0.3, 0.0), (0.7, 0.2), (1.25, -0.3), *[(1.7, 0.3)] * (not how)):
        x, y, seen = (float(k) for k in spot(view, ahead_m, left_m))
        assert seen and place(view, x / 640, y / 480) == pytest.approx(
            (math.hypot(ahead_m, left_m), math.degrees(math.atan2(left_m, ahead_m))), abs=0.02)
    assert place(looks(tilt=0.0)[0], 0.5, 0.05) is None  # the wall


class Him:
    """A Turning whose neck and legs do what they are told."""

    def __init__(self, light=150, noise=0.0, stuck=False):
        self.light, self.noise, self.stuck, self.did, self.dice = light, noise, stuck, [], np.random.default_rng(0)
        self.tilt = self.pan = 0.0

    def bend(self, hold_s):
        self.did.append("bends")

    def glance(self, tilt):
        if self.stuck:
            raise BodyError("my neck is locked")
        self.did.append(tilt)
        self.tilt = tilt
        return self._seen()

    def view(self):
        self.did.append("looks")
        return self._seen()

    def _seen(self):
        view, _ = looks(light=self.light, pan=self.pan)
        grain = self.dice.normal(0, self.noise, view.bgr.shape) if self.noise else 0
        return replace(view, bgr=np.clip(view.bgr + grain, 0, 255).astype(np.uint8))


def test_he_looks_down_and_says_how_far_the_floor_is_free():
    him, asked = Him(), []

    def ask(prompt, jpeg):
        asked.append((prompt, cv2.imdecode(np.frombuffer(jpeg, np.uint8), 1)))
        return SAID

    assert ahead(him, ask=ask) == Free(42.0, "a black cable", at=(0.0, 0.0, 0.0)) and him.did == ["bends", TILT]
    (prompt, picture), = asked
    assert "on the carpet" in prompt and picture.shape == (480, 640, 3)
    assert np.abs(picture.astype(int) - drawn(looks()[0])).mean() < 3  # the strip is on it
    far = ahead(him, ask=lambda *_: SAID | {"free_cm": 900, "what": ""})
    assert (far.cm, far.what) == (LINES[-1], "")  # no further than he has seen
    edge = ahead(him, ask=lambda *_: SAID | {"what": "the edge of the table", "drop": True})
    assert edge.drop and not ahead(him, ask=lambda *_: SAID | {"free_cm": 80, "what": "", "drop": True}).drop  # down where?
    assert set(SAID) == set(FREE["required"]) == set(FREE["properties"])
    ahead(him, "lie down on his front", 0.36, ask)
    assert "He wants to lie down on his front and" in asked[-1][0]
    wide, narrow = (np.abs(asked[-1][1].astype(int) - drawn(looks()[0], half)).mean() for half in (0.36, 0.1))
    assert wide < 3 < narrow
    ahead(him := Him(), ask=ask, seen=lambda: him.did.append("may walk"))  # and his first step bends his knees anyway
    assert him.did == [TILT, "may walk"]


def test_he_looks_right_before_his_toes_when_he_has_to():
    him, asked = Him(), []

    def ask(prompt, jpeg, schema):
        asked.append((schema, cv2.imdecode(np.frombuffer(jpeg, np.uint8), 1)))
        assert prompt.endswith(f"{HIMSELF} {SET_DOWN}")  # a part of him may be in that picture, and a table under him
        assert next(iter(schema["properties"])) == "stands_on"
        return SAID | {"free_cm": 15}

    him._seen = lambda: looks(tilt=him.tilt)[0]
    assert ahead(him, ask=ask, near=True) == Free(15.0, "a black cable", at=(0.0, 0.0, 0.0)) and him.did == ["bends", NEAR_TILT]
    (schema, picture), = asked
    assert np.abs(picture.astype(int) - drawn(him._seen(), lines=NEAR_LINES)).mean() < 3
    assert schema is FREE_NEAR and "40 when all of it is" in str(schema) and "80 when" not in str(schema)
    assert ahead(him, ask=lambda *_, schema: SAID | {"free_cm": 80, "what": ""}, near=True).cm == NEAR_LINES[-1]


@pytest.mark.parametrize("near", [False, True])
def test_told_to_step_over_cables_he_asks_where_they_lie_and_what_is_behind_them(near):
    him, asked = Him(), []

    def ask(prompt, jpeg, schema=FREE):
        asked.append((prompt, schema))
        return SAID | {"over": [{"what": "a white cord.", "from_cm": 21, "to_cm": 30, "thick_mm": 5},
                                {"what": "a wire", "from_cm": 35, "to_cm": 33, "thick_mm": 2}]}

    assert ahead(him, ask=ask, near=near, over=True).over == ((21.0, 30.0, "a white cord"), (35.0, 35.0, "a wire"))
    assert not ahead(him, ask=lambda *_, schema=FREE: asked.append((_[0], schema)) or SAID, near=near).over
    for what, called in ("an orange cord", "a thick orange cord"), ("a thick black hose", "a thick black hose"):  # that one throws him
        over = [{"what": what, "from_cm": 30, "to_cm": 33, "thick_mm": 9}, {"what": "a wire", "from_cm": 22, "to_cm": 24, "thick_mm": 4}]
        got = ahead(him, ask=lambda *_, schema: SAID | {"over": over}, near=near, over=True)
        assert (got.cm, got.what, got.over) == (30.0, called, ((22.0, 24.0, "a wire"),))
    (told, with_them), (usual, without) = asked
    assert told == f"{usual} {OVER}" and without is (FREE_NEAR if near else FREE)  # nothing of it in the usual question
    assert list(with_them["properties"]) == with_them["required"] == [*["stands_on"] * near, "over", *FREE["required"]]
    assert f"{(NEAR_LINES if near else LINES)[-1]} when all of it is" in str(with_them)


@pytest.mark.parametrize("walk", ["walk_forward", *LIKE])
def test_with_his_hands_in_front_of_him_he_says_that_they_may_be_his(walk):
    move, him, asked = json.loads(Path(f"data/moves/{walk}.json").read_text()), Him(), []
    for swing in -1, 0, 1:  # one arm ahead, the other one back
        arms = gait.stand() | move.get("arms", {})
        for side, to in ("left", swing), ("right", -swing):
            arms[f"{side}_shoulder_pitch"] += to * move["numbers"].get("arms", 0.0) if "arms" in move else 0.0
        him.passing = lambda tilt, arms=arms: replace(him._seen(), tilt=tilt, joints=arms)
        ahead(him, ask=lambda prompt, _: asked.append(prompt) or SAID, passing=True)
    assert [HANDS in prompt for prompt in asked] == [walk in ("walk_sneak", "walk_zombie")] * 3


def test_the_strip_leads_to_where_he_wants_to_go():
    asked, ask = [], lambda prompt, jpeg: asked.append(cv2.imdecode(np.frombuffer(jpeg, np.uint8), 1)) or SAID
    assert towards((1.0, 0.0, 90.0), (1.0, 2.0)) == (2.0, 0.0) and towards((0.0, 0.0, 170.0), (-1.0, -1.0))[1] == pytest.approx(55)
    for to, off in (((1.0, 0.2), 11.3), ((1.0, -0.2), -11.3), ((0.0, 1.0), ASIDE_DEG)):  # no further aside than he sees it
        free = ahead(Him(), ask=ask, to=to)
        assert free.off == pytest.approx(off, abs=0.05) and free.at == (0.0, 0.0, 0.0)
        there, straight = (np.abs(asked[-1].astype(int) - drawn(looks()[0], off=deg)).mean() for deg in (free.off, 0.0))
        assert there < 3 < straight


def test_in_passing_he_neither_stops_nor_moves_his_head():
    def walks(light=150):
        him = Him(light)
        him.passing = lambda tilt: him.did.append("walks on") or replace(him._seen(), tilt=tilt, place=(0.4, 0.1, 5.0))
        return him

    free = ahead(him := walks(), ask=lambda *_: SAID, passing=True)
    assert him.did == ["walks on"] and (free.cm, free.what, free.at) == (42, "a black cable", (0.4, 0.1, 5.0))
    with pytest.raises(BodyError, match="clearly while I walk"):  # one picture is not enough
        ahead(walks(light=25), ask=lambda *_: SAID, passing=True)


def test_he_goes_only_by_floor_that_is_in_his_picture():
    """His neck did not turn back over a plain carpet, and he walked on by a picture of what was beside him (31 December)."""
    him, asked = Him(), []

    def ask(prompt, jpeg):
        asked.append(prompt)
        return SAID

    def looks(pan, tilt):
        him.pan = pan
        return him._seen()

    him.pan, him.looks, him.passing = 50.0, looks, lambda tilt: him._seen()
    with pytest.raises(BodyError, match="turned to the side"):
        ahead(him, ask=ask, passing=True)
    assert not asked and ahead(him, ask=ask).cm == 42 and him.pan == 0 and len(asked) == 1
    him.pan = 25.0  # so little aside he still sees where he goes
    assert ahead(him, ask=ask, to=(1.0, 0.3)).cm == 42 and him.pan == 25


def test_he_knows_how_far_away_somebodys_feet_are_and_keeps_his_head_down():
    him, (x, y, _) = Him(), spot(looks()[0], 1.2, -0.3)
    said = SAID | {"what": "", "free_cm": 80, "feet_x": round(1000 * float(x) / 640), "feet_y": round(1000 * float(y) / 480)}
    for _ in range(2):
        free = ahead(him, ask=lambda *_: said)
        assert free.cm == 80 and not free.somebody and free.feet == pytest.approx((1.24, -14.0), abs=0.15)
    assert him.did == ["bends", TILT, "bends", "looks"]
    assert 1.7 < ahead(him, ask=lambda *_: said | {"feet_y": 0}).feet[0] < 2.2  # as far as he sees the floor


def test_in_the_dark_he_lays_pictures_on_top_of_each_other_or_says_that_it_is_too_dark():
    seen = []
    ahead(Him(light=25, noise=12), ask=lambda prompt, jpeg: seen.append(cv2.imdecode(np.frombuffer(jpeg, np.uint8), 1)) or SAID)
    plain = seen[0][-20:, :100]  # beside the strip
    assert 100 < plain.mean() < 140 and plain.std() < 0.6 * 12 * 120 / 25
    with pytest.raises(BodyError, match="too dark"):
        ahead(Him(light=5), ask=lambda *_: SAID)


def test_he_says_why_he_does_not_know():
    with pytest.raises(BodyError, match="can't make out the floor"):
        ahead(Him(), ask=lambda *_: SAID | {"clear": False})
    with pytest.raises(BodyError, match="locked"):
        ahead(Him(stuck=True), ask=lambda *_: SAID)


def test_without_a_model_he_says_so(monkeypatch):
    from teddypi.mind import models

    def nobody_answers(*args, job, **kwargs):
        assert job == "floor"  # the best eyes, not the quickest
        raise models.NoModel("claude: not signed in")

    monkeypatch.setattr(models, "ask", nobody_answers)
    with pytest.raises(BodyError, match="not signed in"):
        ahead(Him())


def test_the_tool_that_tries_it_draws_the_same_floor(monkeypatch):
    monkeypatch.syspath_prepend("tools")
    from way_eval import Above, Cable, free

    room = SimpleNamespace(edge=(0.5, 1.0, 1.0), askew=0.0, things=[], cables=[], heap=(), above=())
    assert free(room) == (45, "edge")  # half a metre from the middle of his soles, so 45 cm from his toes
    room.askew = 0.5  # nearer to his right: there the strip reaches it first
    assert free(room) == (39, "edge")
    for seed, what, kind in (0, "cable", ""), (2, "heap", ""), (3, "hose", ""), (0, " up", "air"):  # he may step over the first
        room = Cable(seed, kind=kind)
        room.edge, room.things = (2.0, 1.0, 1.0), []
        cm, ends = free(room, over=True)
        assert room.crosses()[0] - free(room)[0] in (0, 1)
        assert (cm, ends) == (120, "") if what == "cable" else what in ends and cm < 60
    for seed, what in enumerate(("bar", "couch", "shelf")):  # he is too tall to walk below it
        room = Above(seed)
        cm, ends = free(room)
        assert what in ends and cm == math.ceil(100 * (room.above[0][0] - room.above[0][2] - way.TOES))


@needs_model
def test_he_sees_no_nearer_than_that_past_his_own_chest(monkeypatch):
    monkeypatch.syspath_prepend("tools")
    from way_eval import begins

    sees = {told: begins(neck.GOES * told) for told in (TILT, -40.0, NEAR_TILT, -50.0, -55.0)}
    assert min(sees, key=sees.get) == NEAR_TILT and sees[NEAR_TILT] <= NEAR_BLIND_CM < sees[-55.0]
    assert sees[TILT] < way.BLIND_CM and begins(neck.GOES * TILT, 49.0, 80.0) > 40  # to his side his shoulder is before it
