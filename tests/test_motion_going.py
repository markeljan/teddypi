"""He comes when he is called, and goes back to his place (motion/going.py)."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

from teddypi.core import bus
from teddypi.core.client import BodyError
from teddypi.core.files import keep
from teddypi.core.paths import user_dir
from teddypi.motion import around
from teddypi.motion.around import LEVEL_DEG, View, pixels
from teddypi.motion.going import AHEAD, BACK, CLOSE_CM, LEFT, LOW_DEG, NEAR_M, RIGHT, SPARE_CM, SPOT_CM, come, go_back, go_to
from teddypi.motion.way import Free

pytest.importorskip("cv2")
BLANK = np.zeros((480, 640, 3), np.uint8)
WAY = {AHEAD: (0.044, 0), BACK: (-0.03, 0), LEFT: (0, 0.022), RIGHT: (0, -0.022)}
LONG = {AHEAD: "walk_forward_140", BACK: "walk_backward_140"}
WAY |= {long: tuple(1.4 * m for m in WAY[move]) for move, long in LONG.items()} | {"walk_fast": (0.09, 0)}
UP = 32  # so far his head goes up


class Body:
    """Walks and turns in a room, each step a little shorter than measured. x is ahead of his place, y left of it."""

    def __init__(self, x=0.0, y=0.0, turned=0.0, cable_m=9.0, steps=0.9):
        self.x, self.y, self.turned, self.cable_m, self.steps, self.did, self.jobs = x, y, turned, cable_m, steps, [], 6
        self.teddyd, self.head, self.most = self, 0.0, abs(turned)  # most: so far he was ever turned

    def now(self):
        return SimpleNamespace(heading=300.0 + self.turned, up=(-1.0, 0.0, 0.0), tilt=1.0, head=(0.0, self.head), job=0)

    def look(self, tilt):
        self.head = tilt
        bus.publish("looked", {"ok": True, "pan": 0.0, "tilt": tilt, "why": ""})
        return {"pan": 0.0, "tilt": tilt}

    def state(self):
        head = {"locked": {"pan": "switched off"}, "goal_deg": {"pan": 0.0, "tilt": self.head},
                "range_deg": {"pan": [-20, 20], "tilt": [-55, UP]}}
        return {"tether": {"on": self.cable_m < 9, "ahead_cm": round(100 * self.x), "left_cm": round(100 * self.y),
                           "turned_deg": round(self.turned)}, "head": head}

    def act(self, move, count, wait, hold_s):
        turned = self.turned + {"turn_left": 12, "turn_right": -12, "quick_left": 15, "quick_right": -15}.get(move, 0) * count
        ahead, left = (d * count * self.steps for d in WAY.get(move, (0, 0)))
        a = math.radians(turned)
        x, y = self.x + ahead * math.cos(a) - left * math.sin(a), self.y + ahead * math.sin(a) + left * math.cos(a)
        if math.hypot(x, y) > max(self.cable_m, math.hypot(self.x, self.y)):
            raise BodyError("too far for my cables")
        self.x, self.y, self.turned = x, y, turned
        self.most = max(self.most, abs(turned))
        self.jobs += 1
        self.did.append((move, count))
        bus.publish("moved", {"move": move, "job": self.jobs})
        return {"id": self.jobs, "state": "done", "went_cm": [100 * ahead, 100 * left]}


class Somebody:
    """Stands in the room, that far ahead of his place and to its left. guess: what a look makes of the distance."""

    def __init__(self, body, ahead, left, guess=lambda m: m):
        self.body, self.ahead, self.left, self.guess, self.looks = body, ahead, left, guess, 0

    def far(self):
        return math.hypot(self.ahead - self.body.x, self.left - self.body.y)

    def __call__(self, jpeg):
        self.looks += 1
        off = math.degrees(math.atan2(self.left - self.body.y, self.ahead - self.body.x)) - self.body.turned
        if abs(off) > 40:
            return SimpleNamespace(people=[])
        x = float(pixels(View(BLANK, 0.0), np.array(off), np.array(0.0))[0]) / 640
        return SimpleNamespace(people=[{"x": x, "facing": True, "distance_m": self.guess(self.far())}])


@pytest.fixture(autouse=True)
def views(monkeypatch):
    for sees in ("view", "_seen"):
        monkeypatch.setattr(around.Turning, sees, lambda self: View(BLANK, self.heading))


@pytest.mark.parametrize("ahead, left", [(2.0, 0.0), (1.2, 0.8), (0.3, -1.5), (1.0, 0.1)])
@pytest.mark.parametrize("guess", [lambda m: m, lambda m: 0.75 * m, lambda m: 1.3 * m])
def test_he_comes_and_stops_in_front_of_them(ahead, left, guess):
    body = Body()
    who = Somebody(body, ahead, left, guess)
    got = come(body, who)
    assert got.there and got.why is None and got.person["distance_m"] <= NEAR_M and body.head == UP  # as far as it goes
    assert NEAR_M / 1.35 - 0.05 < who.far() < NEAR_M / 0.75 + 0.01  # as good as his guess
    assert got.walked_cm > 0 and max(n for move, n in body.did if "quick" not in move) <= 5 and who.looks <= 12
    off = math.degrees(math.atan2(who.left - body.y, who.ahead - body.x)) - body.turned
    assert abs(off) < 25  # and he looks at them


def test_whoever_is_near_already_only_gets_looked_at():
    body = Body()
    got = come(body, Somebody(body, 0.5, 0.3))
    assert got.there and got.walked_cm == 0 and {move for move, _ in body.did} == {"quick_left"}


def test_nobody_says_how_far_so_he_comes_half_a_metre():
    body = Body()
    got = come(body, Somebody(body, 3.0, 0.0, lambda m: None))
    assert got.there and 0.4 < body.x < 0.6


def test_his_cable_ends_it_as_near_as_he_may():
    body = Body(cable_m=0.5)
    got = come(body, Somebody(body, 2.0, 0.0))
    assert not got.there and "cables" in got.why and 0.44 < body.x <= 0.5 and got.person["distance_m"] > 1.4
    assert body.head == LEVEL_DEG  # with his head straight he would only see their feet


def test_nobody_there_or_nobody_left_and_no_room():
    body = Body()
    got = come(body, lambda jpeg: SimpleNamespace(people=[]))
    assert not got.there and got.why == "I don't see anybody" and not got.walked_cm and abs(body.turned) < 9
    body, seen = Body(), []

    def gone(jpeg):
        seen.append(jpeg)
        return SimpleNamespace(people=[{"x": 0.5, "distance_m": 2.0}] if len(seen) == 1 else [])

    got = come(body, gone)
    assert not got.there and "any more" in got.why and got.walked_cm > 0

    got = come(body := Body(), Somebody(body, 1.0, 0.6), ahead=lambda turning: Free(5.0, "a box"))
    assert not got.there and got.why == "a box is right in front of me"
    assert {move for move, _ in body.did} == {"quick_left"}


def test_he_walks_only_where_he_has_seen_free_floor():
    body, looks = Body(), []

    def ahead(turning):
        looks.append(body.x)
        return Free(40.0, "a black cable")

    got = come(body, Somebody(body, 2.0, 0.0), ahead=ahead)
    assert not got.there and "black cable" in got.why and looks == [0.0]  # he knows how much of it is left
    assert 40 - SPARE_CM - 5 < got.walked_cm <= 40 - SPARE_CM and got.walked_cm == pytest.approx(100 * body.x)


def test_he_looks_again_where_he_has_not_seen_the_end_of_the_floor_and_after_a_turn():
    body, looks = Body(), []

    def ahead(turning):
        looks.append((round(100 * body.x), round(body.turned)))
        return Free(80.0)

    assert come(body, Somebody(body, 2.0, 0.0), ahead=ahead).there and 1.2 < body.x < 1.4
    assert looks[0] == (0, 0) and 2 <= len(looks) <= 3 and all(50 <= b[0] - a[0] <= 72 for a, b in zip(looks, looks[1:]))
    body, looks = Body(), []
    who = Somebody(body, 1.6, 0.0)

    def goes(jpeg):
        if who.looks == 1:
            who.left = 0.9  # they go to his left
        return who(jpeg)

    assert come(body, goes, ahead=ahead).there and looks[0] == (0, 0) and looks[1][0] < 25 and looks[1][1] > 20


def test_their_feet_say_better_than_a_guess_how_near_they_are():
    body = Body()
    got = come(body, Somebody(body, 0.65, 0.0, lambda m: 2 * m), ahead=lambda turning: Free(60.0, "a foot", True))
    assert got.there and got.why is None and not body.did


def sees_their_feet(who, free=80.0):
    """What he sees of the floor when he looks down: all free, and there they stand."""
    def ahead(turning):
        who.floors += 1
        off = math.degrees(math.atan2(who.left - who.body.y, who.ahead - who.body.x)) - who.body.turned
        return Free(free, feet=(who.far(), off) if abs(off) < 40 and not who.lifted else None)

    who.floors, who.lifted = 0, False
    return ahead


@pytest.mark.parametrize("guess", [lambda m: 0.7 * m, lambda m: 2 * m, lambda m: None])
def test_their_feet_lead_him_up_to_them_whatever_he_had_guessed(guess):
    body = Body()
    who = Somebody(body, 1.8, 0.1, guess)
    got = come(body, who, ahead=sees_their_feet(who))
    assert got.there and got.why is None and NEAR_M - 0.05 < who.far() <= NEAR_M and who.looks == 1
    assert got.person["distance_m"] == pytest.approx(who.far(), abs=0.01) and got.person["facing"]
    assert who.floors <= 7 and max(n for _, n in body.did) == 5


def test_he_goes_after_their_feet_and_looks_up_when_he_loses_them():
    body = Body()
    who = Somebody(body, 1.8, 0.0)
    ahead = sees_their_feet(who)

    def goes(turning):
        if who.floors == 1:
            who.left = 0.8  # to his left
        who.lifted = who.floors == 3  # onto the sofa, and down again
        return ahead(turning)

    got = come(body, who, ahead=goes)
    assert got.there and "quick_left" in dict(body.did)
    assert 2 <= who.looks <= 4 and NEAR_M - 0.1 < who.far() < NEAR_M + 0.05


def test_what_lies_right_before_his_toes_he_does_not_forget():
    body = Body()
    who = Somebody(body, 1.8, 0.0)
    ahead = sees_their_feet(who)

    def cable(turning):
        free, left = ahead(turning), 100 * (0.45 - body.x)
        return Free(left, "a black cable", feet=free.feet) if left > 15 else free  # nearer than that he does not see it

    got = come(body, who, ahead=cable)
    assert not got.there and got.why == "a black cable is right in front of me" and 0.45 - SPARE_CM / 100 - 0.05 < body.x < 0.38


def test_told_where_they_are_he_looks_down_at_once():
    body = Body()
    who = Somebody(body, 1.2, 0.4)
    got = come(body, who, x=0.3, ahead=sees_their_feet(who))
    assert got.there and who.looks == 0 and got.person == {"distance_m": pytest.approx(who.far(), abs=0.01)}
    assert body.did[0][0] == "quick_left" and NEAR_M - 0.05 < who.far() <= NEAR_M


def test_something_else_to_do_ends_it():
    body = Body()

    def look(jpeg):
        body.jobs += 1
        bus.publish("moved", {"move": "wave", "job": body.jobs})
        return SimpleNamespace(people=[{"x": 0.5, "distance_m": 2.0}])

    got = come(body, look)
    assert not got.there and "something else" in got.why and not body.did


@pytest.mark.parametrize("ahead, left, turned", [(0.4, 0.0, 0), (0.2, -0.2, 60), (-0.15, 0.1, -100), (0.0, 0.0, 20)])
def test_he_finds_his_way_back(ahead, left, turned):
    body = Body(ahead, left, turned)
    got = go_back(body)
    assert got.there and got.why is None and abs(body.turned) < 12
    assert abs(100 * body.x) <= CLOSE_CM + 1 and abs(100 * body.y) <= CLOSE_CM + 1


@pytest.mark.parametrize("on_cables", [True, False])
@pytest.mark.parametrize("spot", [(0.35, 0.0), (0.1, 0.3), (0.0, -0.35), (-0.3, 0.15), (-0.12, 0.0)])
@pytest.mark.parametrize("start", [(0.0, 0.0, 0), (0.1, -0.05, 104), (-0.2, 0.1, -90)])
def test_he_walks_to_a_spot_on_the_floor(start, spot, on_cables):
    body = Body(*start, cable_m=0.5 if on_cables else 9.0)
    got = go_to(body, *spot)
    assert got.there and got.why is None and 100 * math.dist((body.x, body.y), spot) <= SPOT_CM + 1
    assert body.most <= 120 or not on_cables  # his cables would wind around him


def test_what_is_close_behind_him_he_reaches_backwards():
    body = Body(0.2, 0.0, 0)
    assert go_to(body, 0.05, 0.0).there and {move for move, _ in body.did} == {BACK}


def test_on_the_way_to_a_spot_he_looks_at_the_floor():
    looks, body = [], Body()

    def ahead(turning):  # each time he sees 40 cm of it
        looks.append(round(body.x, 2))
        return Free(40)

    assert go_to(body, 0.8, 0.0, ahead).there and len(looks) > 1 and max(b - a for a, b in zip(looks, looks[1:])) < 0.4
    got = go_to(body := Body(), 0.4, 0.0, lambda turning: Free(20, "a shoe"))
    assert not got.there and "a shoe is right in front of me" in got.why and 100 * body.x < 20 - SPARE_CM + 1


@pytest.mark.parametrize("quick, turn", [(None, "quick_"), (True, "quick_"), (False, "turn_")])
def test_on_his_way_he_turns_step_by_step_only_when_somebody_wants_it_slowly(quick, turn):
    there, back = Body(), Body(0.4, 0.1, 100)
    assert come(there, Somebody(there, 0.6, -1.2), quick=quick).there and go_back(back, quick=quick).there
    turns = [move for move, _ in there.did + back.did if move not in WAY]
    assert turns and all(move.startswith(turn) for move in turns)
    assert ("walk_fast" in dict(there.did)) == (quick is True)


def test_in_a_hurry_he_walks_fast_as_long_as_that_works():
    body, act = Body(), Body.act
    body.act = lambda move, *more, **how: act(body, move, *more, **how) | {"params": {"recoveries": int(move == "walk_fast")}}
    assert come(body, Somebody(body, 2.0, 0.0), quick=True).there
    assert [move for move, _ in body.did][:2] == ["walk_fast", AHEAD] and [*dict(body.did)] == ["walk_fast", AHEAD]
    got = go_to(body := Body(), 0.4, 0.0, lambda turning: Free(36, "a shoe"), quick=True)
    assert "a shoe" in got.why and body.did[0] == ("walk_fast", 1) and body.did[1][0] == AHEAD  # not too near to it


def test_he_does_not_turn_to_and_fro_for_what_nobody_sees():
    assert go_back(body := Body(0.3, 0.0, 15)).there and [move for move, _ in body.did][-1] == "quick_right"
    assert [move[:4] for move, _ in body.did].count("quic") == 1  # when he is there, because walking turns him, too
    assert go_to(body := Body(0.0, 0.0, 16), 0.2, 0.0).there and {move for move, _ in body.did} <= {AHEAD, RIGHT}
    assert go_to(body := Body(), 0.02, -0.15).there and {move for move, _ in body.did} == {RIGHT}


def test_who_looks_somebody_in_the_face_sees_no_carpet_so_he_lowers_his_head_for_the_way():
    body, looks = Body(0.2), []
    body.head, look = 27.0, body.look
    body.look = lambda tilt: looks.append((tilt, len(body.did))) or look(tilt)
    assert go_back(body).there and looks == [(LOW_DEG, 0), (27.0, len(body.did))]  # and up again when he is there


def test_with_long_strides_but_the_last_bit_as_always():
    for move, long in LONG.items():
        travel = {"forward_m": 3 * WAY[long][0], "left_m": 0.0, "turn_deg": 0.0, "steps": 3}
        keep(user_dir() / "moves" / f"{long}.json", {"gait": move, "verified": {"travel": travel}})
    there, back, spot = Body(), Body(0.3, 0.1), Body()
    assert come(there, Somebody(there, 2.0, 0.0), walks=LONG).there
    *way, (last, count) = there.did
    assert {move for move, _ in way} == {LONG[AHEAD]} and (last, count) == (AHEAD, 1)
    assert go_back(back, walks=LONG).there
    assert back.did[0] == (LONG[BACK], 5) and {move for move, _ in back.did[1:]} <= {LONG[BACK], BACK, RIGHT}
    assert go_to(spot, 0.3, 0.0, lambda turning: Free(100 * (0.23 - spot.x), "a shoe"), walks=LONG).why  # he comes close to it
    assert [move for move, _ in spot.did] == [LONG[AHEAD]] and 0.23 - spot.x < 0.17


def test_on_a_floor_that_eats_half_of_every_step_he_takes_more_of_them():
    body = Body(0.13, steps=0.5)
    got = go_back(body)
    (_, few), (_, more) = body.did
    assert got.there and more >= few and got.walked_cm == pytest.approx(100 * (0.13 - body.x)) and abs(body.x) < 0.035


def test_on_his_place_he_stays_and_without_room_he_says_so():
    body = Body(0.02, -0.03, 5)
    assert go_back(body).there and not body.did

    def cable(move):
        if move == BACK:
            raise BodyError("a cable lies behind me")

    got = go_back(body := Body(0.3, 0.2, 0), may_go=cable)
    assert not got.there and "behind" in got.why and RIGHT not in dict(body.did)
