"""He follows somebody through the room (motion/following.py)."""

import math
from types import SimpleNamespace

import numpy as np
import pytest
from test_motion_going import (CLOCK, NEAR_M, THERE_M, UP, Nods, Somebody, sees, sees_their_feet, views,  # noqa: F401
                               walks)

from teddypi.abilities import AbilityError, following as ability
from teddypi.core.client import BodyError
from teddypi.motion import around, following
from teddypi.motion.around import View, pixels
from teddypi.motion.following import PATIENT_S, Lost, follow
from teddypi.motion.way import TILT, Free

WIDE_M, GOES_MPS = 0.45, 0.6  # shoulders; so quickly they walk on


class Leader(Somebody):
    """Goes on to the next spot when he has stood with them for some seconds, and waits for him there. None: out of the room."""

    def __init__(self, body, *spots, stay=5.0, guess=lambda m: m):
        super().__init__(body, *spots[0], guess)
        self.spots, self.stay, self.came, self.t = list(spots), stay, None, CLOCK.t
        self.arms, self.legs = 0.0, []  # they move them; how he came to each spot

    def lives(self):
        """What they have done until now."""
        s, self.t = CLOCK.t - self.t, CLOCK.t
        if self.spots[0] is None:
            return
        to_x, to_y = self.spots[0][0] - self.ahead, self.spots[0][1] - self.left
        if (far := math.hypot(to_x, to_y)) > 1e-6:
            step = min(1.0, GOES_MPS * s / far)
            self.ahead, self.left, self.came = self.ahead + step * to_x, self.left + step * to_y, None
        elif self.body.head == UP and self.far() <= THERE_M + 0.05:
            self.came = CLOCK.t if self.came is None else self.came
            if CLOCK.t > self.came + self.stay and self.spots[1:]:
                self.spots.pop(0)

    def there(self):
        return self.spots[0] is not None

    def __call__(self, jpeg):
        self.lives()
        CLOCK.sleep(1.5)  # so long a model looks
        seen = super().__call__(jpeg)
        return seen if self.there() else SimpleNamespace(people=[])

    def picture(self):
        """Light clothes before a dark wall."""
        self.lives()
        bgr = np.full((480, 640, 3), 40, np.uint8)
        off = math.degrees(math.atan2(self.left - self.body.y, self.ahead - self.body.x)) - self.body.turned - self.body.pan
        if self.there() and abs(off) < 50:
            half = math.degrees(math.atan2(WIDE_M / 2 + self.arms, self.far()))
            right, left = pixels(View(None, 0.0), np.array([off - half, off + half]), np.zeros(2))[0]
            bgr[:, max(0, int(left)):max(0, int(right))] = 180
        return bgr


@pytest.fixture(autouse=True)
def eyes(views, monkeypatch):  # noqa: F811
    monkeypatch.setattr(following, "time", CLOCK)

    def leads(who):
        def view(him):
            CLOCK.sleep(0.05)
            return View(who.picture(), him.heading + him.pan, pan=him.pan)

        for sees_ in ("view", "_seen"):
            monkeypatch.setattr(around.Turning, sees_, view)
        return who

    return leads


def test_he_follows_them_wherever_they_go(eyes):
    body, began = Nods(), CLOCK.t
    who = eyes(Leader(body, (1.5, 0.0), (2.6, 0.7), (2.4, 2.0)))
    got = follow(body, who, ahead=sees_their_feet(who))
    assert got.there and got.why is None and not who.spots[1:] and NEAR_M - 0.05 < who.far() <= THERE_M and body.head == UP
    assert 230 < got.walked_cm < 330 and "quick_left" in dict(body.did)
    assert who.looks <= 10 and CLOCK.t - began < 160 + PATIENT_S


def test_they_stand_still_so_he_stays_with_them_for_a_minute(eyes):
    body = Nods()
    who = eyes(Leader(body, (1.2, 0.0)))
    got = follow(body, who, ahead=sees_their_feet(who))
    assert got.there and walks(body) == ["walk_forward"] and who.looks == 2 and CLOCK.t - who.came > PATIENT_S - 3


def test_whoever_only_moves_is_still_with_him(eyes):
    body = Nods()
    who = eyes(Leader(body, (0.7, 0.0)))
    picture = who.picture

    def waves():
        who.arms = 0.25 * (CLOCK.t % 10 < 4)
        return picture()

    who.picture = waves
    got = follow(body, who, ahead=sees_their_feet(who))
    assert got.there and not got.walked_cm and not body.did and 5 < who.looks < 20 and body.head == UP


@pytest.mark.parametrize("guess", [0.5, 0.7, 1.5, 2.4])
def test_a_model_that_guesses_badly_how_far_they_are_guesses_all_of_it_badly(eyes, guess):
    body = Nods()
    who = eyes(Leader(body, (1.6, 0.0), (2.6, 0.0), (3.6, 0.0), guess=lambda m: guess * m))
    got = follow(body, who, ahead=sees_their_feet(who))
    assert got.there and not who.spots[1:] and 260 < got.walked_cm < 310 and 0.55 < who.far() <= THERE_M
    assert [tilt for _, tilt in body.looks].count(UP) <= 3 + (guess > 1)  # then he looks at their feet once in vain


def test_whoever_got_up_from_a_chair_and_went_is_no_longer_with_him(eyes):
    """With his head up a model takes somebody who sits near him for twice as far away as somebody who stands there."""
    body = Nods()
    who = eyes(Leader(body, (0.7, 0.0), (2.2, 0.0), guess=lambda m: 2.1 * m if m < 0.8 and body.head > 10 else m))
    got = follow(body, who, ahead=sees_their_feet(who))
    assert got.there and who.far() <= THERE_M and 130 < got.walked_cm < 160


def test_when_they_have_gone_he_looks_for_them_and_says_so(eyes):
    body = Nods()
    who = eyes(Leader(body, (1.5, 0.0), None))
    got = follow(body, who, ahead=sees_their_feet(who))
    assert not got.there and got.why == "I don't see anybody" and got.walked_cm > 60 and body.head == 0
    assert {60, -60} <= {pan for pan, _ in body.looks}


def test_what_lies_in_his_way_ends_it_and_a_stop_too(eyes):
    body = Nods(cable_m=5.0)
    who = eyes(Leader(body, (2.0, 0.0)))
    got = follow(body, who, ahead=sees(lambda: Free(60.0 - 100 * body.x, "a black cable")))
    assert not got.there and got.why == "a black cable is right in front of me" and 45 < got.walked_cm < 53 and body.head == 0

    body = Nods()
    who = eyes(Leader(body, (0.7, 0.0)))
    assert follow(body, who, over=lambda: who.looks >= 2, ahead=sees_their_feet(who)).there and who.looks == 2


class Asked(Nods):
    """After so long somebody has him do something else for 3 s, which turns him so far."""

    def __init__(self, after, turns=0.0, does="wave"):
        super().__init__()
        self.begins, self.turns, self.does, self.done = CLOCK.t + after, turns, does, False

    def now(self):
        if not self.done and CLOCK.t >= self.begins + 3:
            self.done, self.turned = True, self.turned + self.turns
            self.tell(self.does, 99)
        s = super().now()
        return s if self.done or CLOCK.t < self.begins else SimpleNamespace(**vars(s) | {"job": 99, "busy": True})

    def state(self):
        self.jobs = self.jobs if CLOCK.t < self.begins else max(self.jobs, 99)
        return super().state()

    def job(self):
        return {"skill": self.does}


def test_somebody_has_him_wave_while_he_waits_and_then_he_follows_them_on(eyes):
    body = Asked(5.0)
    who = eyes(Leader(body, (0.7, 0.0), (1.8, 0.0), stay=12.0))
    got = follow(body, who, ahead=sees_their_feet(who))
    assert got.there and body.done and got.walked_cm > 90


@pytest.mark.parametrize("body", [{"turns": 90.0}, {"does": "stand"}])
def test_something_else_to_do_ends_it(eyes, body):
    body = Asked(5.0, **body)
    who = eyes(Leader(body, (0.7, 0.0)))
    got = follow(body, who, ahead=sees_their_feet(who))
    assert not got.there and "something else" in got.why and CLOCK.t < body.begins + 5

    body = Nods()
    who, goes = eyes(Leader(body, (2.0, 0.0))), body.goes

    def sits(s):
        if body.walks and body.walks.went > 0.2:
            body.records[body.walks.id] = {"id": body.walks.id, "state": "cancelled", "error": None, "went_cm": [20.0, 0.0]}
            job, body.walks = body.walks.id, None
            return SimpleNamespace(data={"job": job})
        return goes(s)

    body.goes = sits
    got = follow(body, who, ahead=sees_their_feet(who))
    assert got.why == "I was given something else to do" and body.after == (0.0, True) and body.head == TILT


def test_called_once_more_he_looks_for_them_although_he_has_seen_nobody_go(eyes):
    body = Nods()
    who = eyes(Leader(body, (0.7, 0.0)))
    asked = iter([False, False, True])  # what was before he came does not count

    def again():
        if got := next(asked, False):
            who.spots[0] = who.ahead, who.left = 1.0, 0.0  # a step back, and that is still with him
        return got

    got = follow(body, who, again=again, ahead=sees_their_feet(who))
    assert got.there and 20 < got.walked_cm < 35


@pytest.mark.parametrize("left", [1, -1])
def test_he_looks_first_where_they_went(eyes, left):
    body = Nods()
    who = eyes(Leader(body, (1.0, 0.0), (1.2, 1.6 * left)))
    got = follow(body, who, ahead=sees_their_feet(who))
    looks = body.looks[body.looks.index((None, UP)):][:3]
    assert got.there and not who.spots[1:] and looks == [(None, UP), (None, 0), (60 * left, None)]


def test_when_he_loses_them_on_the_way_he_looks_ahead_first(eyes, monkeypatch):
    body, at, goes = Nods(), [], following.up_to_them

    def loses_them(turning, look, x, ahead, steps, way, where):
        at.append(where and where[0])
        goes(turning, look, x, ahead, steps, way, where)
        if len(at) == 2:
            way.there = False
            raise Lost("I don't see them any more")

    monkeypatch.setattr(following, "up_to_them", loses_them)
    who = eyes(Leader(body, (0.7, 0.0), (0.4, -1.6)))
    assert follow(body, who, ahead=sees_their_feet(who)).there and at == [None, -60, None]


@pytest.mark.parametrize("went, says", [
    ({"there": True, "walked_cm": 231.0, "why": None}, "I have followed you for 2.3 metres. You have stood still for a "
                                                       "minute, so I stay here now."),
    ({"there": False, "walked_cm": 142.0, "why": "I don't see anybody"}, "I have followed you for 1.4 metres. Then I had to "
                                                                         "stop: I don't see anybody.")])
def test_what_he_says_about_it(monkeypatch, went, says):
    monkeypatch.setattr(ability, "BodyClient", lambda: SimpleNamespace(follow=lambda over, again: went))
    assert ability.follow_human() == says


def test_nobody_to_follow(monkeypatch):
    nobody = {"there": False, "walked_cm": 0.0, "why": "I don't see anybody"}
    monkeypatch.setattr(ability, "BodyClient", lambda: SimpleNamespace(follow=lambda over, again: nobody))
    with pytest.raises(AbilityError, match="don't see anybody"):
        ability.follow_human()

    def asleep(over, again):
        raise BodyError("I was told to stop")

    monkeypatch.setattr(ability, "BodyClient", lambda: SimpleNamespace(follow=asleep))
    with pytest.raises(AbilityError, match="told to stop"):
        ability.follow_human()


def test_asked_twice_he_goes_on_and_looks_for_them_once_more(monkeypatch):
    said, went = [], {"there": True, "walked_cm": 100.0, "why": None}

    def follows(over, again):
        assert not again()
        said.append(ability.follow_human())
        assert again() and not again()
        return went

    monkeypatch.setattr(ability, "BodyClient", lambda: SimpleNamespace(follow=follows))
    assert "1.0 metres" in ability.follow_human() and said == ["I am following you already."]
