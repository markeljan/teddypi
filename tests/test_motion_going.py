"""He comes when he is called, and goes back to his place (motion/going.py)."""

import math
import threading
import time
from concurrent.futures import Future
from contextlib import nullcontext
from dataclasses import replace
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import until

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.files import keep
from teddypi.core.paths import user_dir
from teddypi.motion import around, going, way
from teddypi.motion.around import LEVEL_DEG, NEAR_QUICK, View, pixels
from teddypi.motion.going import (ABOUT_M, AHEAD, BACK, BACKS_CM, CLOSE_CM, EDGE_CM, FAST_SPARE_CM, LEFT, LOW_DEG, MOST, NEAR_M,
                                  OVER_CM, RIGHT, SPARE_CM, SPOT_CM, STOPS_CM, UNREAD_CM, WAYS, Look, come, go_back, go_to)
from teddypi.motion.way import TILT, Free

pytest.importorskip("cv2")
BLANK = np.zeros((480, 640, 3), np.uint8)
WAY = {AHEAD: (0.044, 0), BACK: (-0.03, 0), LEFT: (0, 0.022), RIGHT: (0, -0.022)}
LONG = {AHEAD: "walk_forward_140", BACK: "walk_backward_140"}
WAY |= {long: tuple(1.4 * m for m in WAY[move]) for move, long in LONG.items()} | {"walk_fast": (0.09, 0)}
# So far a count takes him here, metres and degrees, whatever it does by now in the simulator.
COUNTS = {AHEAD: 0.048, "walk_fast": 0.096, BACK: 0.046, LEFT: 0.057, RIGHT: 0.054, "turn_left": 14.7, "turn_right": 14.5,
          "quick_left": 16.4, "quick_right": 16.5}
UP = 32  # so far his head goes up
THERE_M = NEAR_M + ABOUT_M
CABLE = 5.0  # metres: a cable that never holds him, but he goes round nothing with it


class Clock:
    """Time goes on only while he does something or waits for something, so nobody has to wait here."""

    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s

    time = staticmethod(time.time)  # what the events carry


CLOCK = Clock()
COUNT_S, SWAYS_S, BENDS_S = 1.05, 0.6, 1.1  # one count of a walk; before his first step he bends his knees and sways
READS_S = 3.6  # a model reads a picture


class Body:
    """Walks and turns in a room, each step a little shorter than measured. x is ahead of his place, y left of it."""

    here, pan = None, 0.0
    rolls = 40.0  # degrees that a fall turns him

    def __init__(self, x=0.0, y=0.0, turned=0.0, cable_m=9.0, steps=0.9, further={}):
        self.x, self.y, self.turned, self.cable_m, self.steps, self.did = x, y, turned, cable_m, steps, []
        self.jobs, self.events = 6, []
        self.further = further  # cm that each walk takes him further than its steps
        self.teddyd, self.head, self.most = self, 0.0, abs(turned)  # most: so far he was ever turned
        self.walks, self.records, self.pulls, self.falls = None, {}, 0.0, None
        self.bent = 0.0  # until then he keeps his knees bent
        self.wish, self.after = 0, None  # so many looks he was asked for; where his head goes when all is over, after which look
        self.sent = []  # on another errand, and whoever lets him walk has not heard of it yet
        self.posture = "standing"
        Body.here = self

    def now(self):
        Body.here = self
        return SimpleNamespace(heading=300.0 + self.turned, up=(-1.0, 0.0, 0.0), head=(0.0, self.head), mono=0.0,
                               tilt=80.0 if self.posture == "lying" or self.walks and self.walks.fell else 1.0,
                               sitting=self.posture == "sitting", kneeling=self.posture == "kneeling",
                               place=(self.x, self.y, self.turned), job=self.walks.id if self.walks else 0,
                               busy=bool(self.walks))

    def look(self, tilt, after=None):
        if after:
            self.after = tilt, after == self.wish
            return {}
        return self._looks(0.0, tilt)

    def _looks(self, pan, tilt):
        self.pan, self.head, self.wish = pan, tilt, self.wish + 1
        there = {"pan": pan, "tilt": tilt, "wish": self.wish}
        bus.publish("looked", {"ok": True, "why": ""} | there)
        return there

    def state(self):
        head = {"locked": {"pan": "switched off"}, "wish": self.wish, "range_deg": {"pan": [-20, 20], "tilt": [-55, UP]},
                "goal_deg": {"pan": 0.0, "tilt": self.head}}
        return {"tether": {"on": self.cable_m < 9, "ahead_cm": round(100 * self.x), "left_cm": round(100 * self.y),
                           "turned_deg": round(self.turned), "further_cm": self.further}, "head": head,
                "posture": self.posture, "newest_job": self.jobs, "stays_down": False}

    def act(self, move, count, wait=False, hold_s=0.0, looks=True, eyes=None, over=False):
        turned = self.turned + {"turn_left": 12, "turn_right": -12, "quick_left": 15, "quick_right": -15}.get(move, 0) * count
        ahead, left = (d * count * self.steps + ((d > 0) - (d < 0)) * self._more(move) for d in WAY.get(move, (0, 0)))
        a = math.radians(turned)
        x, y = self.x + ahead * math.cos(a) - left * math.sin(a), self.y + ahead * math.sin(a) + left * math.cos(a)
        if self._too_far(x, y):
            raise BodyError("too far for my cables")
        self.jobs, self.posture = self.jobs + 1, "standing"
        self.did.append((move, count))
        if not wait and move in WAY:  # he walks while somebody watches his way
            sways, self.holds = SWAYS_S + BENDS_S * (CLOCK.t > self.bent), hold_s
            self.walks = SimpleNamespace(id=self.jobs, move=move, left=float(count), sways=sways, went=0.0, to=None, fell=False,
                                         told={"id": self.jobs, "count": count, "params": {}})
            return {"id": self.jobs, "state": "running"}
        CLOCK.sleep(COUNT_S * count + 1)
        self.bent = CLOCK.t + hold_s
        self.x, self.y, self.turned = x, y, turned
        self.most = max(self.most, abs(self.turned))
        self.tell(move, self.jobs)
        wish = self._stays(**eyes) if eyes else None
        done = self.records[self.jobs] = {"id": self.jobs, "state": "done", "went_cm": [100 * ahead, 100 * left], "wish": wish}
        if not wait:  # somebody asks on the way whether that is enough, and it is over already
            self.sent.append(self.events[-1][1])
        return done

    def tell(self, move, job):
        self.jobs = max(self.jobs, job)  # somebody else may have asked for it
        self.events.append((CLOCK.t, SimpleNamespace(topic="moved", data={"move": move, "job": job})))

    def is_sent_elsewhere(self):
        self.sent.append(SimpleNamespace(topic="errand", data={"by": "somebody else"}))
        self.events.append((CLOCK.t, self.sent[-1]))

    def _more(self, move):
        return self.further.get(WAYS.get(move), 0) / 100

    def _each(self, move):
        return abs(WAY[move][0]) * (self.steps or 1)

    def _too_far(self, x, y):
        return math.hypot(x, y) > max(self.cable_m, math.hypot(self.x, self.y))

    def steer(self, heading=None, count=None, job=None, turn=0.0, looks=True):
        if not (w := self.walks) or w.sways > 0 or w.left <= 0 or w.fell or job not in (None, w.id):
            raise BodyError("I'm not walking")
        if heading is not None or turn:
            w.to = (w.to or 0.0 if heading is None else heading - 300.0) + turn
            w.told["params"] = {"heading": 300.0 + w.to}
        if count is not None:
            ends = (STOPS_CM if WAY[w.move][0] > 0 else BACKS_CM) / 100  # he puts down the foot that is in the air
            w.told["count"] = round(w.told["count"] - w.left + count)
            w.left = count or ends * bool(self.steps) / self._each(w.move)

    def goes(self, s):
        """So many seconds of his walk. What everybody hears when it is over."""
        if (w := self.walks) is None:
            return None
        if w.sways > 0:
            w.sways -= s
            return None
        if self.falls is not None and w.went >= self.falls:  # he gets up by himself, looks elsewhere and walks on
            self.falls, w.fell, w.until = None, True, CLOCK.t + 5
            self.turned += self.rolls
            self.events.append((CLOCK.t, SimpleNamespace(topic="fell", data={})))
        if w.fell:
            w.fell = CLOCK.t < w.until
            return None
        counts, w.left = min(s / COUNT_S, w.left), w.left - s / COUNT_S
        far = counts * WAY[w.move][0] * self.steps + (s * self._more(w.move) if w.went < abs(self._more(w.move)) * 2 else 0)
        off = 0.0 if w.to is None else (w.to - self.turned + 180) % 360 - 180
        self.turned += max(-8 * s, min(8 * s, off)) + self.pulls * s
        a = math.radians(self.turned)
        x, y = self.x + far * math.cos(a), self.y + far * math.sin(a)
        guard = "cables" if self._too_far(x, y) else None
        self.x, self.y, w.went = x, y, w.went + abs(far)
        if w.left > 0 and not guard:
            return None
        self.walks, done = None, {"id": w.id, "state": "failed" if guard else "done", "went_cm": [100 * w.went, 0.0],
                                  "params": {"guard": guard}}
        self.records[w.id], self.bent = done, CLOCK.t + self.holds
        self.tell(w.move, w.id)
        return self.events[-1][1]

    def call(self, op, id):
        return {op: self.records.get(id) or self.walks.told}


class Nods(Body):
    """His neck turns, too."""

    def __init__(self, **how):
        super().__init__(**how)
        self.looks = []

    def now(self):
        return SimpleNamespace(**vars(super().now()) | {"head": (self.pan, self.head)})

    def look(self, pan=None, tilt=None, after=None):
        if after:
            return super().look(tilt, after)
        self.looks.append((pan, tilt))
        return self._looks(self.pan if pan is None else pan, self.head if tilt is None else tilt)

    def _stays(self, heading, after, tilt_deg=None, then_deg=None):
        """His eyes, on them while his feet turned him, as far as his neck goes (`Neck.along`)."""
        assert after in (None, self.wish)
        high = tilt_deg if then_deg is None else then_deg
        self.looks.append(("nobody" if heading is None else "them", high))
        left = 0.0 if heading is None or then_deg is not None else heading - 300.0 - self.turned
        return self._looks(min(11.5, max(-11.5, left)), self.head if high is None else high)["wish"]

    def state(self):
        head = {"locked": {}, "wish": self.wish, "range_deg": {"pan": [-80, 80], "tilt": [-55, UP]},
                "goal_deg": {"pan": self.pan, "tilt": self.head}}
        return super().state() | {"head": head}


class Ends:
    """Whoever waits for the end of his walk lets time go on."""

    def __enter__(self):
        return self

    def __exit__(self, *why):
        pass

    def get(self, timeout):
        CLOCK.sleep(timeout)
        return Body.here.sent.pop() if Body.here.sent else Body.here.goes(timeout)


class Reading(Look):
    """A look at the floor that a model reads for some seconds of that time."""

    def __init__(self, ahead, turning, to, passing=False):
        self.passing, self._to, self._says = passing, to, Future()
        self.until = CLOCK.t + (READS_S if ahead is not going._blindly else 0.0)
        self.at = turning.body.now().place
        try:
            self._says.set_result(ahead(turning, seen=lambda: None, to=to, passing=passing))
        except (BodyError, around.Ended) as e:
            self._says.set_exception(e)
            self.until = CLOCK.t if passing else self.until  # without a good picture no model is asked

    def wait(self, s):
        CLOCK.t += max(0.0, min(s, self.until - CLOCK.t))

    def done(self):
        return CLOCK.t >= self.until

    def free(self):
        CLOCK.t = max(CLOCK.t, self.until)
        return super().free()


class Somebody:
    """Stands in the room, that far ahead of his place and to its left. guess: what a look makes of the distance."""

    def __init__(self, body, ahead, left, guess=lambda m: m):
        self.body, self.ahead, self.left, self.guess, self.looks = body, ahead, left, guess, 0

    def far(self):
        return math.hypot(self.ahead - self.body.x, self.left - self.body.y)

    def __call__(self, jpeg):
        self.looks += 1
        off = math.degrees(math.atan2(self.left - self.body.y, self.ahead - self.body.x)) - self.body.turned - self.body.pan
        off = (off + 180) % 360 - 180
        if abs(off) > 40:
            return SimpleNamespace(people=[])
        x = float(pixels(View(BLANK, 0.0), np.array(off), np.array(0.0))[0]) / 640
        return SimpleNamespace(people=[{"x": x, "facing": True, "distance_m": self.guess(self.far())}])


def sees(free):
    """`ahead` of `come`: that is what the floor looks like."""
    def ahead(turning, seen, to=None, passing=False, near=False):
        if isinstance(got := free(), Exception):
            raise got
        return got

    return ahead


@pytest.fixture(autouse=True)
def views(monkeypatch):
    for sees in ("view", "_seen"):
        monkeypatch.setattr(around.Turning, sees, lambda self: View(BLANK, self.heading + self.pan, pan=self.pan))
    monkeypatch.setattr(around, "AT_ONCE_S", 5.0)  # whoever looks at his pictures here is quick
    measured, subscribe = around.measured, bus.subscribe
    for module in (around, going):
        monkeypatch.setattr(module, "measured", lambda move: COUNTS.get(move) or measured(move))
        monkeypatch.setattr(module, "time", CLOCK)
    monkeypatch.setattr(around, "bus", SimpleNamespace(
        publish=bus.publish, subscribe=lambda *topics: Ends() if "moved" in topics else subscribe(*topics),
        recent=lambda topic, n, max_age_s: [e for t, e in Body.here.events if e.topic == topic and t > CLOCK.t - max_age_s][-n:]))
    monkeypatch.setattr(going, "Look", Reading)
    monkeypatch.setattr(way, "_lit", lambda turning, view: view.bgr)
    monkeypatch.setattr(way, "_read", lambda strips, what, on: [])  # nobody sees a way past anything (`Things`)


def test_who_thinks_about_what_he_saw_while_he_is_sent_elsewhere_does_nothing_more():
    body = Body()
    who = Somebody(body, 2.0, 0.0)

    def thinks(jpeg):
        CLOCK.sleep(1.5)
        body.is_sent_elsewhere()
        return who(jpeg)

    got, looks = come(body, thinks), body.wish
    assert not got.there and got.why == "I was given something else to do" and body.did == [] and got.walked_cm == 0
    assert looks <= 1  # and his head is not his any more either


def test_on_his_way_he_is_sent_elsewhere_and_stops_with_the_next_step():
    class Called(Body):
        def goes(self, s):
            if self.walks and self.walks.went > 0.3 and not self.sent and len(self.events) < 1:
                self.is_sent_elsewhere()
            return super().goes(s)

    body = Called()
    got = come(body, Somebody(body, 2.0, 0.0))
    assert got.why == "I was given something else to do" and len(walks(body)) == 1 and 0.3 < body.x < 0.4


@pytest.mark.parametrize("ahead, left", [(2.0, 0.0), (1.2, 0.8), (0.3, -1.5), (1.0, 0.1)])
@pytest.mark.parametrize("guess", [lambda m: m, lambda m: 0.75 * m, lambda m: 1.3 * m])
def test_he_comes_and_stops_in_front_of_them(ahead, left, guess):
    body = Body()
    who = Somebody(body, ahead, left, guess)
    got = come(body, who)
    assert got.there and got.why is None and got.person["distance_m"] <= THERE_M and body.head == UP  # as far as it goes
    assert NEAR_M / 1.35 - 0.05 < who.far() < THERE_M / 0.75  # as good as his guess
    assert got.walked_cm > 0 and max(n for move, n in body.did if "quick" not in move) <= 5 and who.looks <= 12
    off = math.degrees(math.atan2(who.left - body.y, who.ahead - body.x)) - body.turned
    assert abs(off) < 25  # and he looks at them


def test_he_counts_his_steps_with_what_each_walk_adds():
    body = Body(further={"ahead": 6.0, "back": -1.0}, steps=1.0, cable_m=CABLE)
    assert go_to(body, 0.26, 0.0).there and [move for move, _ in body.did] == [AHEAD] and abs(body.x - 0.26) < 0.02
    assert go_back(body).there and len(body.did) == 2 and abs(body.x) < 0.045
    got = go_to(body, 0.6, 0.0, ahead=sees(lambda: Free(100 * (0.3 - body.x), "a box")))
    assert not got.there and "a box" in got.why and 0.12 < body.x < 0.28  # his last step was longer than there was room for


def test_whoever_is_near_already_only_gets_looked_at():
    body = Body()
    got = come(body, Somebody(body, 0.5, 0.3))
    assert got.there and got.walked_cm == 0 and {move for move, _ in body.did} == {"quick_left"}


def test_he_comes_from_the_other_end_of_the_room_too():
    body = Body()
    got = come(body, who := Somebody(body, 4.0, -2.0))
    assert got.there and got.why is None and NEAR_M - 0.05 < who.far() < THERE_M + 0.05 and got.walked_cm > 350


def test_he_gives_up_when_he_comes_no_nearer():
    body = Body(cable_m=99)
    got = come(body, Somebody(body, 99.0, 0.0, lambda m: 3.0))  # they walk ahead of him
    assert not got.there and "still not near" in got.why and 8 < body.x < 14
    body.steps = 0.0  # and here he marches on the spot
    got = go_to(body, 0.0, 0.0)
    assert not got.there and "still not there" in got.why


def test_nobody_says_how_far_so_he_comes_half_a_metre():
    body = Body()
    got = come(body, Somebody(body, 3.0, 0.0, lambda m: None))
    assert got.there and 0.4 < body.x < 0.6


def test_his_cable_ends_it_as_near_as_he_may():
    body = Body(cable_m=0.5)
    got = come(body, Somebody(body, 2.0, 0.0))
    assert not got.there and "cables" in got.why and 0.44 < body.x < 0.51 and got.person["distance_m"] > 1.4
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

    got = come(body := Body(cable_m=CABLE), Somebody(body, 1.0, 0.6), ahead=sees(lambda: Free(5.0, "a box")))
    assert not got.there and got.why == "a box is right in front of me" and got.walked_cm < UNREAD_CM + STOPS_CM


def test_he_walks_only_where_he_has_seen_free_floor():
    body, looks = Body(cable_m=CABLE), []

    def cable():
        looks.append((body.x, bool(body.walks)))
        return Free(40.0 - 100 * body.x, "a black cable")

    got = come(body, Somebody(body, 2.0, 0.0), ahead=sees(cable))
    assert not got.there and got.why == "a black cable is right in front of me"
    assert [x for x, walks in looks if not walks] == [0.0]  # he does not stand and look: he knows how much is left
    assert 40 - SPARE_CM - 3 < got.walked_cm <= 40 - SPARE_CM + 1 and got.walked_cm == pytest.approx(100 * body.x)


def lies(body, cm, what, drop=False, gone=lambda: False):
    """So far before where his toes are now something lies, or his table ends. His usual look begins 18 cm before his toes, and
    the one before that 10: what is nearer his own chest hides. Beyond an edge he sees the floor below, which is free."""
    def ahead(turning, seen, to=None, passing=False, near=False):
        left = cm - 100 * body.x
        ahead.looks.append("near" if near else "passing" if passing else "usual")
        if gone() or not (way.NEAR_BLIND_CM <= left < 40 if near else way.BLIND_CM <= left < 80):
            return Free(40.0 if near else 80.0)
        return Free(left, what, drop=drop)

    ahead.looks = []
    return ahead


@pytest.mark.parametrize("what, drop, left", [("a black cable", False, SPARE_CM), ("the edge of the table", True, EDGE_CM)])
def test_called_again_he_remembers_what_he_has_stopped_before(monkeypatch, what, drop, left):
    monkeypatch.setattr(going, "past", lambda *_: pytest.fail("no way leads round an edge, and on his cables he looks for none"))
    for goes in (lambda: go_to(body, 2.0, 0.0, ahead=ahead), lambda: come(body, Somebody(body, 2.0, 0.0), ahead=ahead)):
        body, taken = Nods(steps=1.0, cable_m=9.0 if drop else CABLE), []
        ahead = lies(body, 60.0, what, drop, lambda: bool(taken))  # noqa: B023
        got = goes()
        assert got.why == f"{what} is right in front of me" and 60 - left - 5 < got.walked_cm <= 60 - left + 1
        for _ in range(2):  # he comes no nearer bit by bit, as often as he is asked
            ahead.looks.clear()
            again = goes()
            assert not again.there and again.why == got.why and again.walked_cm == 0 and ahead.looks == ["near", "usual"]
        taken.append(what)
        assert goes().there  # he has looked


@pytest.mark.parametrize("taken, free_behind", [(False, True), (True, True), (False, False)])
def test_what_he_has_stopped_before_he_sees_from_a_step_further_back(monkeypatch, taken, free_behind):
    """It lies 8 cm before his toes, and his own chest hides it."""
    body, back = Nods(steps=1.0, cable_m=CABLE), []
    goes = body.act

    def act(move, *how, **more):
        if move == BACK:
            back.append(body.x)
            if not free_behind:
                raise BodyError("my cables are behind me")
        return goes(move, *how, **more)
    monkeypatch.setattr(body, "act", act)
    here = Free(8.0, "a black cable", at=(0.0, 0.0, 0.0))
    going._keeps(here)
    ahead = lies(body, 8.0, "a black cable", gone=lambda: taken)
    got = go_to(body, 0.6, 0.0, ahead=ahead)
    assert back == [0.0] and got.there == taken and (taken or got.why == "a black cable is right in front of me")
    assert ahead.looks[:2] == (["near", "usual"] if free_behind else []) and (taken or -0.09 < body.x <= 0)
    if free_behind and not taken:  # from there he sees it, and need not go back any more
        assert not go_to(body, 0.6, 0.0, ahead=ahead).there and len(back) == 1


def test_set_down_by_somebody_or_fallen_he_looks_at_his_toes_before_his_first_step():
    for since, near in ((None, False), ("felt.set_down", True), ("recovered", True)):
        body = Nods(steps=1.0)
        ahead = lies(body, 12.0, "the edge of the table", drop=True, gone=lambda: not near)  # noqa: B023
        assert since or go_to(body, 0.3, 0.0, ahead=ahead).there
        if since:
            bus.publish(since, {"text": "here I am"})
        got = go_to(body, 0.6, 0.0, ahead=ahead)
        assert ("near" in ahead.looks) == near and got.there != near and body.x < (0.01 if near else 1)
        going._last().unlink()


TABLE, CORD = "the edge of the table", "a black cable"


@pytest.mark.parametrize("what, cm, move, count, looks", [
    (TABLE, 50.0, AHEAD, 3, 0), (TABLE, 30.0, AHEAD, 3, 2), (TABLE, 45.0, "walk_fast", 3, 1), (TABLE, 30.0, BACK, 3, 0),
    (TABLE, 30.0, "wave_right", 1, 0), (CORD, 23.0, AHEAD, 3, 0), (CORD, 22.0, AHEAD, 3, 1), (CORD, 12.0, AHEAD, 1, 2),
    (CORD, 35.0, "walk_penguin", 5, 1), (CORD, 35.0, "walk_fast", 3, 1), (CORD, 20.0, BACK, 3, 0),
    (CORD, 27.0, AHEAD, 20, 0), (CORD, 20.0, AHEAD, 20, 2)])  # before so many he looks anyway, and on the way
def test_told_to_walk_to_something_that_he_remembers_he_looks_first(what, cm, move, count, looks):
    body, taken = Nods(steps=1.0), []
    ahead = lies(body, cm, what, what == TABLE, lambda: bool(taken))
    going._keeps(Free(cm, what, at=(0.0, 0.0, 0.0), drop=what == TABLE))
    walks = partial(going.mind_the_way, body, move, count, ahead)
    if looks:
        with pytest.raises(BodyError, match=f"{what} is right in front of me"):
            walks()
        assert len(ahead.looks) == looks
        taken.append(what)
    for _ in range(2):  # he has seen that it is gone, and need not look any more
        walks()
    assert len(ahead.looks) == 2 * looks and not body.did


@pytest.mark.parametrize("what, cm, turned, move, count, where", [
    (CORD, 24.0, 180, BACK, 5, "behind"), (CORD, 24.0, 180, BACK, 3, None), (CORD, 24.0, 0, BACK, 5, None),
    (TABLE, 40.0, 180, BACK, 5, "behind"), (TABLE, 50.0, 180, BACK, 5, None), (TABLE, 24.0, 0, BACK, 5, None),
    (CORD, 20.0, -90, LEFT, 3, "beside"), (CORD, 20.0, 90, LEFT, 3, None), (TABLE, 35.0, 90, RIGHT, 3, "beside")])
def test_told_to_step_where_he_does_not_look_he_minds_what_he_remembers(what, cm, turned, move, count, where):
    """Behind his heels lies the cable that he has just walked across, or the edge that he has turned away from."""
    body = Nods(turned=turned, steps=1.0)
    for over in False, True:  # they insist: that counts for a cable
        going._keeps(Free(cm, what, at=(0.0, 0.0, 0.0), drop=what == TABLE))
        stays = where and not (over and what == CORD)
        with pytest.raises(BodyError, match=f"{what} is right {where} me") if stays else nullcontext():
            going.mind_the_way(body, move, count, None, over=over)
    CLOCK.sleep(1.0)
    bus.publish("felt.set_down", {})  # and now he stands elsewhere
    going.mind_the_way(body, move, count, None)


def test_what_is_right_at_his_toes_he_sees_from_a_step_further_back_and_then_his_head_comes_up():
    body = Nods(steps=1.0)
    cord = lies(body, 8.0, CORD)
    going._keeps(Free(8.0, CORD, at=(0.0, 0.0, 0.0)))

    def ahead(turning, **how):
        turning.looks(0.0, TILT)
        return cord(turning, None, near=how.get("near", False))

    with pytest.raises(BodyError, match="a black cable is right in front of me"):
        going.mind_the_way(body, AHEAD, 2, ahead)
    assert body.did == [(BACK, 1)] and body.after == (LEVEL_DEG, True)


def test_when_they_insist_he_walks_over_a_cable_but_not_over_an_edge():
    for what in CORD, TABLE:
        body = Nods(steps=1.0)
        ahead = lies(body, 20.0, what, what == TABLE)
        going._keeps(Free(20.0, what, at=(0.0, 0.0, 0.0), drop=what == TABLE))
        with pytest.raises(BodyError) if what == TABLE else nullcontext():
            going.mind_the_way(body, AHEAD, 3, ahead, over=True)
        assert bool(ahead.looks) == (what == TABLE)


def test_while_he_looks_whether_it_is_there_still_a_newer_wish_wins():
    body = Nods(steps=1.0)
    going._keeps(Free(20.0, CORD, at=(0.0, 0.0, 0.0)))
    gone = lies(body, 20.0, CORD, gone=lambda: body.tell("wave", 9) or True)
    with pytest.raises(BodyError, match="something else to do"):
        going.mind_the_way(body, AHEAD, 3, gone)


def test_where_he_cannot_look_he_takes_the_steps_but_not_to_an_edge():
    def blind(*a, **k):
        raise BodyError("the camera in my head gives no picture")

    for what in CORD, TABLE:
        going._keeps(Free(20.0, what, at=(0.0, 0.0, 0.0), drop=what == TABLE))
        with pytest.raises(BodyError, match="no picture") if what == TABLE else nullcontext():
            going.mind_the_way(Nods(steps=1.0), AHEAD, 3, blind)


def test_only_what_he_remembers_makes_him_look_before_a_few_steps(monkeypatch):
    client, asked = BodyClient(), []
    monkeypatch.setattr(client.teddyd, "call", lambda op, **how: {"job": {"id": 1}})
    monkeypatch.setattr(going, "mind_the_way", lambda body, move, count, ahead, over: asked.append((move, count, over)))
    client.act(AHEAD, 3)
    for what, drop in (("", False), (CORD, False), (TABLE, True)):
        going._keeps(Free(20.0, what, at=(0.0, 0.0, 0.0), drop=drop))
        for how in ({}, {"over": True}, {"looks": False}):
            client.act(AHEAD, 3, **how)
    assert asked == [(AHEAD, 3, False), (AHEAD, 3, False), (AHEAD, 3, True)]


def test_told_how_many_steps_to_take_he_keeps_away_from_an_edge_too():
    what, _ = told(body := Body(), lambda: Free(60.0 - 100 * body.x, "the edge of the table", drop=True))
    assert what == "the edge of the table" and 60 - EDGE_CM - 5 < 100 * body.x < 60 - EDGE_CM + 1


def test_what_ended_his_way_ends_it_from_another_side_as_well():
    going._keeps(Free(20.0, "a black cable", at=(0.5, 0.0, 0.0)))  # its near end lies 75.5 cm before his place
    last = going.kept(going._last())
    ends = lambda *at, off=0.0: going._ends(last, at, off)  # noqa: E731
    assert ends(0.6, 0.0, 0.0) == pytest.approx(10) and ends(0.6, 0.0, 180.0) == ends(0.9, 0.0, 0.0) == math.inf
    assert ends(0.755, -0.2, 90.0) == pytest.approx(14.5) and ends(0.6, 0.3, 0.0) == math.inf == ends(0.6, 0.0, 0.0, off=180)
    going._keeps(Free(20.0, "the top of a stair", at=(0.5, 0.0, 0.0), drop=True))
    last = going.kept(going._last())
    assert ends(0.6, 0.9, 0.0) == pytest.approx(10) and ends(0.6, 0.0, 60.0) == pytest.approx(25.5)  # it goes on to both sides
    assert ends(0.6, 0.0, 90.0) == math.inf


class Things:
    """A room with round things on the floor: how many metres ahead of his place and to its left they stand, how far they reach
    around that, and what they are."""

    def __init__(self, monkeypatch, body, *things):
        self.body, self.things, self.nearest, self.read = body, things, math.inf, []
        goes = body.goes

        def watched(s):
            got = goes(s)
            self.nearest = min([self.nearest] + [math.hypot(body.x - x, body.y - y) - r for x, y, r, _ in self.things])
            return got

        body.goes = watched
        for sees in ("view", "_seen"):
            monkeypatch.setattr(around.Turning, sees, lambda him: View(BLANK, him.heading + him.pan, pan=him.pan, place=self.at()))
        monkeypatch.setattr(way, "_read", self.reads)

    def at(self):
        return self.body.x, self.body.y, self.body.turned

    def free(self, at, off, half, near=False, **more):
        """A strip so wide to each side. What lies before its beginning he does not see."""
        begins, cm = (way.NEAR_BLIND_CM, 40.0) if near else (way.BLIND_CM, 80.0)
        a, ends = math.radians(at[2] + off), [(cm, "")]
        for x, y, r, what in self.things:
            x, y = x - at[0], y - at[1]
            along, aside = x * math.cos(a) + y * math.sin(a), max(0.0, abs(y * math.cos(a) - x * math.sin(a)) - half)
            reach = math.sqrt(max(0.0, r * r - aside * aside))
            if reach and 100 * (along + reach - way.TOES) > begins:
                ends.append((max(begins, 100 * (along - reach - way.TOES)), what))
        return Free(*min(ends), at=at, off=off, **more)

    def ahead(self, turning, seen, to=None, passing=False, near=False, half=way.HALF):
        return self.free(self.at(), going._clip(way.towards(self.at(), to)[1], way.ASIDE_DEG), half, near)

    def reads(self, strips, what, on):
        self.read.append([(view.pan, off) for view, off in strips])
        CLOCK.sleep(READS_S)
        return [self.free(view.place, off, way.HALF + way.MORE) for view, off in strips]


def row(x, frm, to):
    return [(x, y, 0.1, "a sofa") for y in np.arange(frm, to + 0.01, 0.15)]


BOTTLE, BOX = (0.8, 0.02, 0.04, "a red bottle"), (0.8, 0.0, 0.25, "a big box")


@pytest.mark.parametrize("things, rounds", [
    ([BOTTLE], 1), ([BOX], 1), ([(0.3, 0.0, 0.04, "a cup")], 1), ([BOTTLE, (1.1, 0.35, 0.1, "a shoe")], 1),
    (row(0.8, -0.3, 0.9), 2), (row(0.8, -1.2, 1.0), 3)])
def test_what_stands_between_him_and_the_spot_he_walks_round(monkeypatch, things, rounds):
    body = Nods(steps=1.0)
    room = Things(monkeypatch, body, *things)
    got = go_to(body, 1.8, 0.0, ahead=room.ahead)
    assert got.there and got.why is None and math.dist((body.x, body.y), (1.8, 0.0)) < 0.09, (got, room.read)
    assert len(room.read) <= 2 * rounds and room.nearest > 0.11, (room.read, room.nearest)  # he is so wide, to each side
    assert [e.data["what"] for e in bus.recent("blocked")] == [things[0][3]]  # said once, however often he has to turn aside


@pytest.mark.parametrize("ahead, left, slants", [(0.4, 0.0, 0), (0.5, -0.15, 20), (0.55, 0.0, 20), (0.45, 0.15, 30)])
def test_he_does_not_walk_over_the_cable_that_he_goes_round(monkeypatch, ahead, left, slants):
    """Turned back at the end of his way along it he has it right before his toes, where his usual look shows nothing."""
    c, s = math.cos(math.radians(slants)), math.sin(math.radians(slants))
    body = Nods(steps=1.0)
    cable = [(ahead + k * s, left + k * c, 0.005, "a black cable") for k in np.arange(-0.9, 0.91, 0.02)]
    room = Things(monkeypatch, body, *cable)
    got = go_to(body, 1.8, 0.0, ahead=room.ahead)
    assert room.nearest > 0.11 and (got.there or "a black cable is in my way" in got.why), (got, room.nearest)


@pytest.mark.parametrize("things, neck, why", [
    (row(0.8, -5, 5), Nods, "a sofa is in my way, and I don't get past it"),
    ([*row(0.8, -0.4, 0.4), *[(x, y, 0.1, "a wall") for x in (0.2, 0.4, 0.6) for y in (-0.5, 0.5)]], Nods,
     "a sofa is in my way, and I see no way past it"),
    ([BOX], Body, "a big box is in my way, and I see no way past it"), ([BOTTLE], Body, None)])
def test_where_he_sees_no_way_past_it_he_says_so(monkeypatch, things, neck, why):
    body = neck(steps=1.0)
    room = Things(monkeypatch, body, *things)
    got = go_to(body, 1.8, 0.0, ahead=room.ahead)
    assert got.there == (not why) and got.why == why and room.nearest > 0.11
    assert not why or body.x < 0.6 and body.head == 0  # he has stopped some way before it


def test_he_comes_round_a_box_to_somebody(monkeypatch):
    body = Nods(steps=1.0)
    room = Things(monkeypatch, body, BOX)
    got = come(body, who := Somebody(body, 2.2, 0.2), ahead=room.ahead)
    assert got.there and NEAR_M - 0.05 < who.far() < THERE_M + 0.05 and room.nearest > 0.11

    body = Nods(steps=1.0)
    room = Things(monkeypatch, body, (1.8, 0.2, 0.1, "their bag"))  # no nearer to them than he wants to be himself
    assert come(body, who := Somebody(body, 2.2, 0.2), ahead=room.ahead).there and not room.read and room.nearest > 0.11


class Cables(Things):
    """The same room with cables that lie flat across it: so many metres ahead of his place they cross the line that he walks on,
    so many degrees askew. on: with which steps he trod on one. stood: how often he stopped with a foot on it. who: somebody whose
    feet are in his pictures."""

    def __init__(self, monkeypatch, body, *cables, things=(), what="a black cable", who=None):
        super().__init__(monkeypatch, body, *things)
        self.what, self.who, self.on, self.stood, self.looks = what, who, set(), 0, []
        self.points = [[(far + k * math.sin(math.radians(slants)), k * math.cos(math.radians(slants)))
                        for k in np.arange(-0.9, 0.91, 0.01)] for far, slants in cables]
        goes = body.goes

        def treads(s):
            walk, got = body.walks, goes(s)
            if walk and any(-0.05 < x < way.TOES and abs(y) < 0.11 for line in self.points for x, y in self.from_(self.at(), line)):
                self.on.add(walk.move)
                self.stood += got is not None
            return got

        body.goes = treads

    @staticmethod
    def from_(at, points):
        c, s = math.cos(math.radians(at[2])), math.sin(math.radians(at[2]))
        return [((x - at[0]) * c + (y - at[1]) * s, (y - at[1]) * c - (x - at[0]) * s) for x, y in points]

    def free(self, at, off, half, near=False, over=False):
        """over: as somebody sees it who has been told that he may step over them."""
        free, begins, lie = super().free(at, off, half, near), way.NEAR_BLIND_CM if near else way.BLIND_CM, []
        for line in self.points:
            far = [100 * (x - way.TOES) for x, y in self.from_((*at[:2], at[2] + off), line) if abs(y) < half]
            if seen := [cm for cm in far if begins <= cm < free.cm]:
                lie.append((min(seen), max(seen), self.what))
        free = replace(free, feet=way.towards(at, (self.who.ahead, self.who.left)) if self.who and self.who.far() < 1.8 else None)
        if over or not lie:
            return replace(free, over=tuple(lie))
        return replace(free, cm=min(lie)[0], what=self.what)

    def ahead(self, turning, seen, to=None, passing=False, near=False, half=way.HALF, over=False):
        self.looks.append("near" if near else "passing" if passing else "usual")
        return self.free(self.at(), going._clip(way.towards(self.at(), to)[1], way.ASIDE_DEG), half, near, over)

    @property
    def told(self):
        return partial(self.ahead, over=True)


@pytest.mark.parametrize("ahead, slants", [(0.4, -25), (0.5, 25), (1.0, -25), (1.0, 25), (1.3, -25), (1.3, 25)])
def test_carried_on_by_his_turn_he_does_not_tread_on_it_either(monkeypatch, ahead, slants):
    """A quick turn takes him some cm further. What he walks round may lie nearer to his toes then than he can see."""
    body = Nods(steps=1.0)
    act = body.act

    def carried(move, count, *a, **k):
        job = act(move, count, *a, **k)
        if move.startswith("quick"):
            body.x, body.y = around.spot_from((body.x, body.y, body.turned), (0.04, 0.0))
        return job

    body.act = carried
    room = Cables(monkeypatch, body, (ahead, slants))
    got = go_to(body, 1.8, 0.0, ahead=room.ahead)
    assert not room.on and (got.there or "I don't get past it" in got.why), (got, body.did)


@pytest.mark.parametrize("neck, cable_m", [(Nods, 9.0), (Body, CABLE)])  # without his cables, and with them
@pytest.mark.parametrize("cables", [[(0.25, 0)], [(0.45, 20)], [(0.9, -20)], [(1.2, 0)], [(0.5, 0), (0.9, 10)], [(0.5, 0), (0.6, 0)]])
def test_told_to_step_over_a_cable_he_does(monkeypatch, cables, neck, cable_m):
    for does, there in ((lambda: go_to(body, 1.7, 0.0, ahead=room.told), 1.7),
                        (lambda: come(body, who, ahead=room.told), 2.4 - NEAR_M)):
        body = neck(steps=1.0, cable_m=cable_m)
        room = Cables(monkeypatch, body, *cables, who=(who := Somebody(body, 2.4, 0.0)))
        got = does()
        assert got.there and abs(body.x - there) < 0.09 and abs(body.y) < 0.08, (got, body.x, body.y, body.did)
        assert room.on == {AHEAD} and not room.stood and not room.read, (room.on, room.stood, body.did)
        assert room.looks.count("usual") == 1 and not bus.recent("blocked")  # he walks on without stopping before it


def test_without_being_told_he_never_steps_over_it(monkeypatch):
    for neck, cable_m in ((Nods, 9.0), (Body, CABLE)):
        body = neck(steps=1.0, cable_m=cable_m)
        room = Cables(monkeypatch, body, (0.5, 0))
        got = go_to(body, 1.7, 0.0, ahead=room.ahead)
        assert not room.on and got.there == (neck is Nods), got  # round its end, or not at all


def test_he_has_stopped_before_it_and_is_told_then(monkeypatch):
    """It lies at his toes, where his own chest hides it: he sees it from a step further back."""
    body = Nods(steps=1.0, cable_m=CABLE)
    room = Cables(monkeypatch, body, (0.5, 10))
    got = go_to(body, 1.4, 0.0, ahead=room.ahead)
    assert got.why == "a black cable is right in front of me" and not room.on
    room.looks.clear()
    got = go_to(body, 1.4, 0.0, ahead=room.told)
    assert got.there and room.on == {AHEAD} and not room.stood and room.looks[:2] == ["near", "usual"]
    assert [move for move, _ in body.did].count(BACK) == 1


def test_other_steps_than_his_usual_ones_end_before_it(monkeypatch):
    """On a cable a zombie falls three times as often."""
    strides()
    body = Nods(steps=1.0)
    room = Cables(monkeypatch, body, (0.6, 0))
    got = come(body, Somebody(body, 2.2, 0.0), ahead=room.told, walks=LONG)
    assert got.there and room.on == {AHEAD} and not room.stood and walks(body)[:2] == [LONG[AHEAD], AHEAD], body.did


@pytest.mark.parametrize("things, goes, why", [
    ([(0.75, 0.0, 0.05, "a red box")], 1.7, "a black cable with a red box behind it is right in front of me"),
    ([], 0.55, "a black cable is right in front of me")])  # he would stand on it
def test_where_there_is_no_room_for_his_feet_behind_it_he_stops_before_it(monkeypatch, things, goes, why):
    body = Nods(steps=1.0, cable_m=CABLE)
    room = Cables(monkeypatch, body, (0.55, 0), things=things)
    got = go_to(body, goes, 0.0, ahead=room.told)
    assert not got.there and got.why == why and not room.on and 0.55 - way.TOES - body.x > SPARE_CM / 100 - 0.02


def test_somebody_stands_right_behind_it(monkeypatch):
    body = Nods(steps=1.0)
    room = Cables(monkeypatch, body, (0.5, 0))
    got = come(body, who := Somebody(body, 1.1, 0.0), ahead=room.told)
    assert got.there and not room.on and who.far() < NEAR_M + 0.1, (who.far(), body.did)


@pytest.mark.parametrize("cable", [0.4, 0.5, 0.6, 0.7])
@pytest.mark.parametrize("beyond", [0.8, 0.9, 1.0])
def test_he_sees_in_time_that_there_is_room_for_his_feet_behind_it(monkeypatch, cable, beyond):
    """His first picture ends less than that behind it. In a rehearsal the next one was read when he had stopped before it."""
    body = Nods(steps=1.0)
    room = Cables(monkeypatch, body, (cable, 10), who=(who := Somebody(body, cable + beyond, 0.0)))
    got = come(body, who, ahead=room.told)
    assert got.there and room.on == {AHEAD} and not room.stood and who.far() > 0.48, (got, who.far(), body.did)
    assert body.x - cable > 0.14 and len(body.did) == 1, body.did  # his heels go round 12 cm from his middle when he turns


@pytest.mark.parametrize("reads", [-4, 4])  # so many cm off somebody reads the second picture
@pytest.mark.parametrize("somebody", np.arange(1.25, 1.52, 0.03).round(2))
def test_in_the_middle_of_it_he_does_not_change_his_mind(monkeypatch, somebody, reads):
    """Whether there is room for him behind it he reads off again on the way, some cm beside the truth. Nearer to it than a step
    he goes on. In the first rehearsal he stopped with his toes on it, somebody stood 80 cm behind it."""
    body = Nods(steps=1.0)
    room, off = Cables(monkeypatch, body, (0.6, 10), who=(who := Somebody(body, somebody, 0.0))), iter((0, reads))
    sees = room.free

    def free(at, *strip):
        seen, cm = sees(at, *strip), next(off, 0)
        return replace(seen, over=tuple((a + cm, b + cm, what) for a, b, what in seen.over))

    room.free = free
    got = come(body, who, ahead=room.told)
    assert not room.stood and (got.there or got.why == "a black cable is right in front of me"), (got, body.x, body.did)
    assert 0.45 < who.far() < 0.95 and (body.x > 0.7 if room.on else body.x < 0.55), (who.far(), body.x, body.did)


def test_a_cable_along_his_way_is_none_that_he_steps_over(monkeypatch):
    body = Nods(steps=1.0, cable_m=CABLE)
    room = Cables(monkeypatch, body, (0.9, 80))
    got = go_to(body, 1.7, 0.0, ahead=room.told)
    assert not got.there and got.why == "a black cable is right in front of me" and not room.on


@pytest.mark.parametrize("over", [False, True])
@pytest.mark.parametrize("somebody, toes", [(2.2, False), (1.45, True)])  # right behind it he stands when they are so near
def test_back_over_it_he_goes_only_when_he_is_told_again(monkeypatch, somebody, toes, over):
    body = Nods(steps=1.0)
    room = Cables(monkeypatch, body, (0.55, 0))
    assert come(body, Somebody(body, somebody, 0.0), ahead=room.told).there and room.on == {AHEAD}
    room.on.clear(), room.looks.clear()
    got = go_back(body, ahead=room.told if over else room.ahead)
    assert room.on == ({AHEAD} if over else set()) and not room.stood and got.there >= over, (got, body.did)
    assert (room.looks[0] == "near") == toes and bool(bus.recent("blocked")) != over  # else he looks for a way round it


def test_back_from_it_he_steps_until_he_sees_it(monkeypatch):
    """On a carpet his steps back are half as long as he thinks. One was not enough to see what lay at his toes, so he took it
    for gone and walked over it."""
    body = Nods(steps=0.5)
    room = Cables(monkeypatch, body, (0.55, 0))
    going.jot(going._last(), {"mono": 0.0, "what": "a black cable", "drop": False, "ends": [0.55, 0.0, 0.0]})
    body.x = 0.55 - way.TOES - 0.06
    got = go_to(body, 1.4, 0.0, ahead=room.ahead)
    assert not room.on and [move for move, _ in body.did][:2] == [BACK, BACK], (got, body.did)


def test_what_he_has_stepped_over_is_forgotten_when_he_sees_that_it_is_gone(monkeypatch):
    body = Nods(steps=1.0)
    room = Cables(monkeypatch, body, (0.55, 0))
    assert come(body, Somebody(body, 1.45, 0.0), ahead=room.told).there and len(going._remembers()) == 2
    room.points.clear()
    assert go_back(body, ahead=room.ahead).there and "near" in room.looks and len(going._remembers()) == 1


def walks(body):
    return [move for move, _ in body.did if move in WAY]


def test_from_the_other_end_of_the_room_he_walks_through_and_looks_on_the_way():
    body, looks, began = Body(), [], CLOCK.t
    who = Somebody(body, 3.5, 0.0)
    feet = sees_their_feet(who)

    def ahead(turning, seen, to, passing):
        looks.append((100 * body.x, passing))
        return feet(turning, seen)

    assert come(body, who, ahead=ahead).there and NEAR_M - 0.03 < who.far() <= THERE_M
    assert looks[0] == (0.0, False) and all(passing for _, passing in looks[1:]) and len(looks) < 12
    assert max(b - a for (a, _), (b, _) in zip(looks, looks[1:])) < 80 - SPARE_CM  # he never walks where nobody has looked
    assert walks(body) == [AHEAD] and CLOCK.t - began < 80  # 2.8 m at 4 cm/s, and he has not stopped once


def test_what_he_sees_on_the_way_stops_him_before_it():
    body = Body(cable_m=CABLE)

    def shoe():
        left = 100 * (1.1 - body.x)
        return Free(left, "a shoe") if left < 80 else Free(80.0)

    got = come(body, Somebody(body, 3.0, 0.0), ahead=sees(shoe))
    assert not got.there and got.why == "a shoe is right in front of me" and walks(body) == [AHEAD]
    assert -3 < 100 * (1.1 - body.x) - SPARE_CM < 3
    body = Body(cable_m=CABLE)  # what he sees at once, while he walks on already
    got = come(body, Somebody(body, 2.0, 0.0), ahead=sees(lambda: Free(20.0 - 100 * body.x, "a shoe")))
    assert not got.there and "a shoe" in got.why and walks(body) == [AHEAD] and 9 < got.walked_cm <= 20 - SPARE_CM + 1


@pytest.mark.parametrize("why", [BodyError("it is too dark for me to see the floor"), around.Ended("I was told to stop")])
def test_when_he_does_not_see_the_floor_he_does_not_go_on(why):
    body = Body()
    got = come(body, Somebody(body, 2.0, 0.0), ahead=sees(lambda: why))
    assert not got.there and got.why == str(why) and 0 < got.walked_cm < UNREAD_CM + STOPS_CM


def test_where_he_sees_nothing_clearly_while_he_walks_he_stops_and_looks():
    body, stood = Body(), []
    who = Somebody(body, 2.6, 0.0)

    def dim(turning, seen, to, passing):
        if passing:
            raise BodyError("I can't see the floor clearly while I walk")
        stood.append(100 * body.x)
        return Free(80.0)

    assert come(body, who, ahead=dim).there and len(walks(body)) >= 3
    assert all(b - a <= 80 - SPARE_CM + 1 for a, b in zip(stood, stood[1:])) and len(stood) >= 3


def test_nobody_reads_it_in_time_so_he_waits():
    body, looks = Body(), []

    def ahead(turning, seen, to, passing):
        looks.append((100 * body.x, passing))
        return Free(80.0)

    class Slowly(Reading):
        def __init__(self, *how, **more):
            super().__init__(*how, **more)
            self.until += 9.0

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(going, "Look", Slowly)
        assert go_to(body, 1.5, 0.0, ahead).there
    assert len(walks(body)) >= 3 and [passing for _, passing in looks].count(False) <= 2


def test_when_nobody_watches_his_way_any_more_he_stops():
    turning = around.Turning(body := Body())

    def gone(now, job):
        if now.place[0] > 0.1:
            raise KeyboardInterrupt
        return False

    with pytest.raises(KeyboardInterrupt):
        turning.act(AHEAD, 20, enough=gone)
    assert body.walks.left < 1 and body.x < 0.11
    job = around.Turning(body := Body()).act(AHEAD, 20, enough=lambda now, job: True)  # he has to begin before he can stop
    assert job["cut"] and job["state"] == "done" and body.x < 0.01 + STOPS_CM / 100


def test_when_his_legs_get_him_nowhere_he_does_not_walk_for_ever():
    body, began = Body(steps=0.0), CLOCK.t
    got = go_to(body, 0.6, 0.0, sees(lambda: Free(80.0)))
    assert not got.there and "still not there" in got.why and CLOCK.t - began < 80
    who, began = Somebody(body, 2.0, 0.0), CLOCK.t
    assert "still not near" in come(body, who, ahead=sees_their_feet(who)).why and CLOCK.t - began < 80


def test_after_somebody_who_goes_away_he_does_not_walk_for_ever():
    who = Somebody(body := Body(cable_m=99), 2.0, 0.0)
    feet = sees_their_feet(who)

    def ahead(turning, seen, to, passing):
        who.ahead = max(who.ahead, body.x + 1.5)
        return feet(turning, seen)

    got = come(body, who, ahead=ahead)
    assert not got.there and "still not near" in got.why and 5 < body.x < 20 and len(walks(body)) <= 8


def test_after_a_fall_he_looks_again_before_he_goes_on():
    body, looks = Body(), []
    body.falls = 0.5  # he falls so far on the way, and gets up looking elsewhere

    def floor():
        looks.append((100 * body.x, round(body.turned), bool(body.walks)))
        return Free(80.0)

    assert go_to(body, 1.6, 0.0, sees(floor)).there and len(walks(body)) == 2
    after = [look for look in looks if look[0] > 49]
    assert after and not after[0][2] and abs(after[0][1]) < 15  # he has turned back to his way, stands and looks


@pytest.mark.parametrize("rolls", [0.0, 70.0, 170.0])
def test_and_on_his_way_to_somebody_he_looks_for_them_all_around(rolls):
    """Until 2027 he looked straight ahead only, and told them that he does not see them any more."""
    body = Nods()
    body.falls, body.rolls = 0.5, rolls
    got = come(body, who := Somebody(body, 2.0, 0.3))
    assert got.there and got.why is None and who.far() < THERE_M / 0.75
    off = math.degrees(math.atan2(who.left - body.y, who.ahead - body.x)) - body.turned
    assert abs((off + 180) % 360 - 180) < 25


def told(body, floor, count=20, meanwhile=lambda: None):
    """Told to take so many steps he looks at the floor on the way: what stops him, and where he has looked."""
    looks = []

    def ahead(turning, seen, to, passing):
        looks.append(100 * body.x)
        assert passing and abs(around.Turning(body).pan) < 1 and going.towards((body.x, body.y, body.turned), to)[0] > 5
        if isinstance(got := floor(), Exception):
            raise got
        return got

    watch, job = going.Told(around.Turning(body), ahead, AHEAD, count), body.act(AHEAD, count)["id"]
    while body.walks:
        CLOCK.sleep(around.TICK_S)
        body.goes(around.TICK_S)
        meanwhile()
        if body.walks and watch(body.now(), job):
            return watch.free.what, looks
    return None, looks


@pytest.mark.parametrize("pulls, shoved, stops", [(18, 0, True), (-18, 0, True), (6, 0, False), (0, 70, False), (0, -150, False)])
def test_something_at_his_feet_that_turns_him_round_ends_the_steps_he_was_told(pulls, shoved, stops):
    """A cable between them, perhaps his own. Pushed round he comes back to his way by himself, 8 degrees a second here."""
    body, shoves = Body(), iter([shoved])
    body.pulls = pulls

    def holds():
        body.walks.to = 0.0
        if body.x > 0.2:
            body.turned += next(shoves, 0)

    what, _ = told(body, lambda: Free(80.0), 30, lambda: body.walks and holds())
    assert what == ("" if stops else None) and abs(body.turned) < (60 if stops else 10)


def test_told_how_many_steps_to_take_he_stops_before_what_he_sees():
    last = 100 * around.measured(AHEAD) / 2  # half a step, which he takes however soon he is to stop
    left = lambda: 60.0 - 100 * body.x - last  # noqa: E731
    what, looks = told(body := Body(), lambda: Free(left() + last, "a black cable"))
    assert what == "a black cable" and SPARE_CM - 1 < left() < SPARE_CM + 1 and looks[0] < 1 and len(looks) == 2
    # so far away he did not see it at first, and then he takes a second look at it
    left = lambda: 120.0 - 100 * body.x - last  # noqa: E731
    what, looks = told(body := Body(), lambda: Free(left() + last, "a box") if left() < 80 else Free(80.0), 40)
    assert what == "a box" and SPARE_CM - 1 < left() < SPARE_CM + 1 and 3 <= len(looks) <= 5
    # and a picture or two that show nothing do not leave him blind for the rest of the way
    seen = iter([BodyError("I see nothing clearly while I walk")] * 2)
    what, looks = told(body := Body(), lambda: next(seen, None) or Free(left() + last, "a box"), 40)
    assert what == "a box" and SPARE_CM - 1 < left() < SPARE_CM + 1 and len(looks) == 6
    # and what was only a shadow does not stop him
    what, looks = told(body := Body(), lambda: Free(75.0, "a black cable") if body.x < 0.1 else Free(80.0))
    assert what is None and body.x == pytest.approx(20 * 0.9 * WAY[AHEAD][0], abs=0.02)


@pytest.mark.parametrize("floor, fewest, most", [(Free(80.0), 2, 3),
                                                 (BodyError("I can't see the floor clearly while I walk"), 15, 24)])
def test_told_how_many_steps_to_take_he_takes_them_also_where_he_sees_nothing(floor, fewest, most):
    what, where = told(body := Body(), lambda: floor)
    assert what is None and body.x == pytest.approx(20 * 0.9 * WAY[AHEAD][0], abs=0.02) and fewest <= len(where) <= most


def test_up_again_after_a_fall_he_looks_at_the_floor_when_he_walks_on(monkeypatch):
    """And not while he still turns back to where he was going."""
    watched = []
    monkeypatch.setattr(going, "Told", lambda turning, ahead, move, count: watched.append(count) or (lambda now, job: False))
    _, watcher = going.along(Body(), lambda: {"id": 7}, AHEAD, None)
    for part in {"gait": AHEAD, "count": 20}, {"frames": []}, {"gait": "quick_left", "count": 5}, {"gait": AHEAD, "count": 12}:
        bus.publish("moving", {"job": 7} | part)
    bus.publish("moved", {"job": 7})
    watcher.join(5)
    assert not watcher.is_alive() and watched == [20, 12]


@pytest.mark.parametrize("turn", [5.0, 20.0, -60.0])
def test_sent_another_way_while_he_walks_he_looks_there(turn):
    """"A bit to the left." The box that he has seen is not in his way any more, and what lies there he sees in time."""
    body, seen, sent = Body(), [], []

    def says():
        if not sent and body.x > 0.25:
            sent.append((body.x, body.y))
            body.steer(turn=turn)

    def floor():
        """A box 70 cm ahead of his place, and in the direction that he is sent to a cable, half a metre further."""
        seen.append((body.x, body.turned))
        if not sent or abs(turn) <= going.OFF_DEG:  # that is his way still
            return Free(70.0 - 100 * body.x, "a box")
        return Free(50.0 - 100 * math.dist(sent[0], (body.x, body.y)), "a black cable")

    what, _ = told(body, floor, 40, says)
    gone, after = 100 * math.dist(sent[0], (body.x, body.y)), [deg for x, deg in seen if x > 0.25]
    assert 1 <= len(after) <= 2 and abs(turn - after[0]) <= going.ASIDE_DEG + going.OFF_DEG  # when he sees that far aside
    if abs(turn) <= going.OFF_DEG:
        assert what == "a box" and 40 - SPARE_CM < gone < 45
    else:
        assert what == "a black cable" and 45 - SPARE_CM < gone < 50


def test_sent_further_while_he_walks_he_looks_all_the_way():
    body, sent = Body(), []

    def says():
        if not sent and body.x > 0.3:
            sent.append(body.steer(count=20))

    what, looks = told(body, lambda: Free(80.0), 10, says)
    assert what is None and body.x == pytest.approx(0.3 + 20 * 0.9 * WAY[AHEAD][0], abs=0.04) and looks[-1] > 60


@pytest.mark.parametrize("turn, fewer", [(0.0, 0), (45.0, 0), (0.0, 12)])
def test_sent_further_in_the_middle_of_a_few_blind_steps_he_looks_from_then_on(turn, fewer):
    body, looks = Body(), []
    job = body.act(AHEAD, 5)["id"]
    while body.x < 0.12:
        CLOCK.sleep(around.TICK_S)
        body.goes(around.TICK_S)
    body.steer(count=20, turn=turn)
    began, goes = (body.x, body.y), body.walks.told

    def ahead(turning, seen, to, passing):
        gone = 100 * math.dist(began, (body.x, body.y))
        looks.append((gone, going.towards((body.x, body.y, body.turned), to)[1]))
        return Free(70.0 - gone, "a box") if not fewer else Free(80.0)

    watch = going.Told(around.Turning(body), ahead, AHEAD, 20, goes["count"] - 20, goes["params"].get("heading", 300.0))
    while body.walks and not watch(body.now(), job):
        CLOCK.sleep(around.TICK_S)
        body.goes(around.TICK_S)
        if fewer and watch.known and body.walks and body.walks.told["count"] > 20:
            body.steer(count=fewer)  # and then not so far after all
    gone, (first, off) = 100 * math.dist(began, (body.x, body.y)), looks[0]
    if fewer:
        assert not body.walks and len(looks) == 1
        assert watch.goes == pytest.approx(fewer * watch.turning.per_count[AHEAD], rel=0.05)
    else:
        assert 70 - SPARE_CM - 5 < gone < 70 - SPARE_CM + 1 and body.turned == pytest.approx(turn, abs=1)
        assert first < 1 if turn == 0 else abs(off) <= going.ASIDE_DEG + going.OFF_DEG  # as soon as he sees that far aside


def test_pushed_aside_he_steers_back_to_his_way():
    body = Body()
    body.pulls = 5.0  # his right foot slips: he turns to the left all the time, 5 degrees a second
    assert go_to(body, 2.0, 0.3, sees(lambda: Free(80.0))).there
    assert walks(body) == [AHEAD] and math.dist((body.x, body.y), (2.0, 0.3)) < 0.06


def test_their_feet_say_better_than_a_guess_how_near_they_are():
    body = Body()
    got = come(body, Somebody(body, 0.65, 0.0, lambda m: 2 * m), ahead=sees(lambda: Free(60.0, "a foot", True)))
    assert got.there and got.why is None and got.walked_cm < UNREAD_CM + STOPS_CM


def sees_their_feet(who, free=80.0):
    """What he sees of the floor when he looks down: all free, and there they stand."""
    def ahead(turning, seen, to=None, passing=False):
        who.floors += 1
        off = math.degrees(math.atan2(who.left - who.body.y, who.ahead - who.body.x)) - who.body.turned
        there = abs(off) < 40 and who.far() < 2.2 and not who.lifted
        return Free(free, feet=(who.far(), off) if there else None)

    who.floors, who.lifted = 0, False
    return ahead


@pytest.mark.parametrize("guess", [lambda m: 0.7 * m, lambda m: 2 * m, lambda m: None])
def test_their_feet_lead_him_up_to_them_whatever_he_had_guessed(guess):
    body = Body()
    who = Somebody(body, 1.8, 0.1, guess)
    got = come(body, who, ahead=sees_their_feet(who))
    assert got.there and got.why is None and NEAR_M - 0.03 < who.far() <= THERE_M and who.looks == 1
    assert got.person["distance_m"] == pytest.approx(who.far(), abs=0.02) and got.person["facing"]
    assert who.floors <= 5 and walks(body) == [AHEAD]


def test_he_goes_after_their_feet_without_stopping():
    body = Body()
    who = Somebody(body, 2.4, 0.0)
    feet = sees_their_feet(who)

    def ahead(turning, seen, to, passing):
        who.left += 0.06 * passing  # with every look they stand 6 cm further to his left
        return feet(turning, seen)

    assert come(body, who, ahead=ahead).there and walks(body) == [AHEAD] and "quick_left" not in dict(body.did)
    assert who.left > 0.2 and NEAR_M - 0.05 < who.far() <= THERE_M and body.turned > 5


def test_he_turns_to_their_feet_and_looks_up_when_he_loses_them():
    body = Body()
    who = Somebody(body, 2.4, 0.0)
    feet = sees_their_feet(who)

    def ahead(turning, seen, to, passing):
        if who.floors == 1:
            who.left = 1.2  # a long way to his left
        who.lifted = who.floors in (4, 5)  # onto the sofa, and down again
        return feet(turning, seen)

    got = come(body, who, ahead=ahead)
    assert got.there and "quick_left" in dict(body.did)
    assert 2 <= who.looks <= 3 and NEAR_M - 0.05 < who.far() <= THERE_M


def test_what_lies_right_before_his_toes_he_does_not_forget():
    body = Body(cable_m=CABLE)
    who = Somebody(body, 1.8, 0.0)
    feet = sees_their_feet(who)

    def cable(turning, seen, to, passing):
        free, left = feet(turning, seen), 100 * (0.45 - body.x)
        return Free(left, "a black cable", feet=free.feet) if left > 15 else free  # nearer than that he does not see it

    got = come(body, who, ahead=cable)
    assert not got.there and got.why == "a black cable is right in front of me" and 0.45 - SPARE_CM / 100 - 0.05 < body.x < 0.385
    body, looks = Body(cable_m=CABLE), []

    def cable(turning, seen, to, passing):  # and the one he sees by then stands aside
        looks.append(100 * body.x)
        return Free(23.0, "a black cable")

    got = come(body, lambda jpeg: SimpleNamespace(people=[{"x": 0.9 if looks else 0.5, "distance_m": 2.0}]), ahead=cable)
    assert not got.there and got.why == "a black cable is right in front of me" and looks == [0.0]  # he remembers it
    assert [move for move, _ in body.did] == [AHEAD, "quick_right"]


@pytest.mark.parametrize("crosses", np.arange(0.5, 1.3, 0.05))
def test_what_his_next_look_leaves_out_at_its_beginning_is_there_still(crosses):
    """His looks begin 18 cm before his toes, and nobody reads them to the cm."""
    body = Body(cable_m=CABLE)
    who = Somebody(body, 2.4, 0.0)
    feet = sees_their_feet(who)

    def cable(turning, seen, to, passing):
        free, left = feet(turning, seen), 100 * (crosses - body.x - way.TOES)
        return Free(left, CORD, feet=free.feet) if left > way.BLIND_CM + 4 else free

    got = come(body, who, ahead=cable)
    assert got.why == "a black cable is right in front of me" and body.x + way.TOES < crosses - 0.04, (got, body.x)


def test_he_may_walk_as_soon_as_he_has_his_picture():
    turning, read, pictured = SimpleNamespace(body=Body(0.1)), threading.Event(), threading.Event()

    def ahead(turning, seen, to, passing):
        if passing:
            pictured.wait(5)
        seen()
        read.wait(5)
        if to[0] > 1:
            raise BodyError("no floor there")
        return Free(30.0)

    look = Look(ahead, turning, (0.5, 0.0))  # he has his picture, and nobody has read it yet
    look.wait(0.01)
    late = Look(ahead, turning, (1.5, 0.0), passing=True)  # while he walks he does not even wait for the picture
    assert not look.done() and not late.done() and late.passing
    read.set(), pictured.set()
    assert look.free() == Free(30.0, at=(0.1, 0.0, 0.0)) and look.done()
    with pytest.raises(BodyError, match="no floor there"):
        late.free()


def test_whoever_sends_him_elsewhere_ends_his_walk():
    body = Body()
    who = Somebody(body, 2.0, 0.0)
    goes = body.goes

    def waves(s):
        """After 5 s somebody else makes him wave."""
        if body.walks and body.walks.went > 0.2:
            body.records[body.walks.id] = {"id": body.walks.id, "state": "cancelled", "went_cm": [20.0, 0.0],
                                           "error": "motion cancelled; no recovery"}
            job, body.walks = body.walks.id, None
            return SimpleNamespace(data={"job": job})
        return goes(s)

    body.goes = waves
    got = come(body, who, ahead=sees(lambda: Free(80.0)))
    assert not got.there and got.why == "I was given something else to do" and walks(body) == [AHEAD]
    assert got.walked_cm == 20  # that walk counts as well


def test_told_where_they_are_he_looks_down_at_once():
    for left, x, does in ((0.4, 0.3, []), (0.6, 0.2, ["quick_left"])):  # a little aside, and further than he sees the floor
        body = Body()
        who = Somebody(body, 1.2, left)
        got = come(body, who, x=x, ahead=sees_their_feet(who))
        assert got.there and who.looks == 0 and got.person == {"distance_m": pytest.approx(who.far(), abs=0.01)}
        assert [move for move, _ in body.did] == [*does, AHEAD] and NEAR_M - 0.05 < who.far() <= THERE_M


@pytest.mark.parametrize("ahead, left", [(2.0, 0.1), (1.7, 0.55), (2.0, -0.6)])
def test_while_somebody_looks_who_is_there_his_head_goes_down_already_and_then_he_walks(ahead, left):
    body, heads, begins, began = Body(), [], [], CLOCK.t
    who, act = Somebody(body, ahead, left), body.act

    def look(jpeg):
        until(lambda: body.head == TILT)
        heads.append(body.head)
        return who(jpeg)

    body.act = lambda *do, **how: begins.append(CLOCK.t - began) or act(*do, **how)
    got = come(body, look, ahead=sees_their_feet(who))
    assert got.there and heads == [TILT] and [move for move, _ in body.did] == [AHEAD]  # his steps turn him to them
    assert begins[0] < 0.2 and NEAR_M - 0.05 < who.far() <= THERE_M
    assert abs(math.degrees(math.atan2(who.left - body.y, who.ahead - body.x)) - body.turned) < 12


def test_when_nobody_is_ahead_he_looks_up_and_aside_and_then_down_again():
    body = Nods()
    who = Somebody(body, 0.5, 1.7)
    got = come(body, who, ahead=sees_their_feet(who))
    assert got.there and who.looks == 2 and body.did[-1][0] == AHEAD and {move for move, _ in body.did[:-1]} == {"quick_left"}
    looks = [*dict.fromkeys(body.looks)]  # his eyes stay on them until he looks down, whatever pieces he turns in
    assert looks == [(None, TILT), (60, LEVEL_DEG), ("them", TILT), (None, UP)]
    around._somebody().unlink()
    body = Nods()
    got = come(body, lambda jpeg: SimpleNamespace(people=[]))
    assert got.why == "I don't see anybody" and body.looks[:4] == [(None, TILT), (60, LEVEL_DEG), (-60, None), ("nobody", None)]
    assert body.did and all("quick" in move for move, _ in body.did)  # behind him, too, and then he looks ahead again
    assert abs(body.turned) < NEAR_QUICK and body.looks[-1] == ("nobody", None)


def test_something_else_to_do_ends_it():
    body = Body()

    def look(jpeg):
        until(lambda: body.head == TILT)
        CLOCK.sleep(1)
        body.tell("wave", 99)
        return SimpleNamespace(people=[{"x": 0.5, "distance_m": 2.0}])

    body.head = 30.0  # they talk with him
    got = come(body, look)
    assert not got.there and "something else" in got.why and not body.did
    assert body.head == TILT and body.after == (30.0, True)  # for his daemon: up again after the wave


@pytest.mark.parametrize("pan, tilt, up", [(40.0, None, True), (40.0, -20.0, False), (None, 10.0, False)])
def test_told_to_look_aside_meanwhile_he_does_and_looks_up_all_the_same(pan, tilt, up):
    """He had looked at the floor for them, and nobody had said that he should go on with that."""
    body = Nods()

    def look(jpeg):
        until(lambda: body.head == TILT)
        body.look(pan, tilt)  # somebody else says so
        return SimpleNamespace(people=[{"x": 0.5, "distance_m": 2.0}])

    got = come(body, look)
    assert not got.there and "look somewhere else" in got.why and not body.did
    assert body.after == (LEVEL_DEG, up)  # for his daemon, which leaves it alone when that was not the newest look


def test_a_fault_of_the_program_does_not_leave_his_head_down():
    def ahead(turning, *args, **how):
        turning.glance(tilt=TILT)
        raise KeyError("free_cm")

    body = Nods()
    with pytest.raises(KeyError):
        go_to(body, 0.5, 0.0, ahead)
    assert body.after == (LEVEL_DEG, True)


def test_a_look_down_that_has_only_begun_is_taken_back_as_well(monkeypatch):
    body = Body()

    def cut_short(pan, tilt):  # somebody sends him for a walk in this moment
        body.wish += 1
        bus.publish("looked", {"ok": False, "why": "stopped", "pan": pan, "tilt": body.head, "wish": body.wish})
        return {"wish": body.wish}

    monkeypatch.setattr(body, "_looks", cut_short)
    got = come(body, Somebody(body, 0.5, 1.5))
    assert not got.there and "stop" in got.why and body.head == 0.0 and body.after == (0.0, True)


@pytest.mark.parametrize("ahead, left, turned", [(0.4, 0.0, 0), (0.2, -0.2, 60), (-0.15, 0.1, -100), (0.0, 0.0, 20)])
def test_he_finds_his_way_back(ahead, left, turned):
    body = Body(ahead, left, turned)
    got = go_back(body)
    assert got.there and got.why is None and abs(body.turned) < 12
    assert 100 * math.hypot(body.x, body.y) <= SPOT_CM + 1


@pytest.mark.parametrize("ahead, left, turned, turns", [
    (0.47, 0.04, 8, None), (0.3, -0.09, -20, None), (0.55, 0.2, 24, None), (0.12, 0.0, -14, None),
    (0.2, 0.4, 60, "quick_right"), (-0.3, -0.35, -140, "quick_left"), (-0.5, 0.0, 185, "quick_left")])
def test_the_way_he_has_come_he_goes_backwards_without_a_stop(ahead, left, turned, turns):
    for steps in 1.1, 0.7:  # longer or shorter than he thinks: he goes as far as his legs say by then
        got = go_back(body := Body(ahead, left, turned, steps=steps))
        assert got.there and got.walked_cm < 100 * math.hypot(ahead, left) + 5
        (first, _), *then = body.did  # from further aside he turns when he is there
        assert first == BACK and {move for move, _ in then} == ({turns} if turns else set())
        assert abs(100 * body.x) <= CLOSE_CM and abs(100 * body.y) <= CLOSE_CM and abs((body.turned + 180) % 360 - 180) < 12


def test_from_a_metre_away_he_goes_backwards_where_he_has_just_come_from(monkeypatch):
    heard = []
    monkeypatch.setattr(going, "bus", SimpleNamespace(
        recent=lambda *topics, **how: heard if topics == ("moved",) else [], publish=bus.publish))

    def stands(*moves):
        heard[:] = [SimpleNamespace(data={"move": move, "went_cm": went, "turn_deg": turn} | dict(more))
                    for move, went, turn, *more in moves]
        body = Body(1.0, 0.2, 12)
        assert go_back(body).there and abs(100 * body.y) <= CLOSE_CM and abs((body.turned + 180) % 360 - 180) < 12
        return {*walks(body)}

    came, wave, turned = (AHEAD, [101.0, 10.0], 6.0), ("wave", [0.0, 0.2], 0.3), ("quick_right", [2.0, 1.0], -40.0)
    assert stands(came) == stands(("quick_left", [3.0, 1.0], 8.0), came, wave) == {BACK}
    assert stands((AHEAD, [50.0, 3.0], 2.0), (AHEAD, [49.0, 1.0], 1.0)) == {BACK}  # in two walks
    assert AHEAD in stands((AHEAD, [100.0, 9.0], 46.0), turned)  # he has come in a curve
    assert AHEAD in stands() and AHEAD in stands((AHEAD, [40.0, 2.0], 1.0))  # where from, nobody knows
    assert AHEAD in stands((AHEAD, [60.0, 2.0], 0.0), (LEFT, [0.0, 25.0], 0.0), (AHEAD, [40.0, -5.0], 12.0))  # round something
    assert AHEAD in stands((*came, ("recoveries", 1)))


@pytest.mark.parametrize("ahead, left, turned", [(3.0, -1.5, 120), (-0.4, 2.5, 0), (3.5, 0.0, -10)])
def test_from_afar_he_turns_to_his_place_and_walks_there(ahead, left, turned):
    looks, body = [], Body(ahead, left, turned)

    def floor(turning, seen, to, passing):
        looks.append(body.turned)
        return Free(80.0)

    got = go_back(body, ahead=floor)
    assert got.there and got.why is None and abs(body.turned) < 12 and looks
    assert 100 * math.hypot(body.x, body.y) <= SPOT_CM + 1
    assert sum(n for move, n in body.did if move in (BACK, LEFT, RIGHT)) <= 8 and walks(body).count(AHEAD) <= 3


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

    def ahead(turning, seen, to, passing):  # each time he sees 60 cm of it
        looks.append((100 * body.x, to))
        return Free(60.0)

    assert go_to(body, 1.0, 0.2, ahead).there and len(looks) > 1 and {to for _, to in looks} == {(1.0, 0.2)}
    assert max(b - a for (a, _), (b, _) in zip(looks, looks[1:])) < 60 - SPARE_CM
    got = go_to(body := Body(cable_m=CABLE), 0.4, 0.0, sees(lambda: Free(20 - 100 * body.x, "a shoe")))
    assert not got.there and "a shoe is right in front of me" in got.why and 100 * body.x < 20 - SPARE_CM + 1


@pytest.mark.parametrize("quick, turn", [(None, "quick_"), (True, "quick_"), (False, "turn_")])
def test_on_his_way_he_turns_step_by_step_only_when_somebody_wants_it_slowly(quick, turn):
    there, back = Body(), Body(0.4, 0.1, 100)
    assert come(there, Somebody(there, 0.6, -1.2), quick=quick).there and go_back(back, quick=quick).there
    turns = [move for move, _ in there.did + back.did if move not in WAY]
    assert turns and all(move.startswith(turn) for move in turns)


def test_in_a_hurry_he_walks_fast_where_he_need_not_look_at_the_floor():
    body, act = Body(-0.5), Body.act
    assert go_back(body, quick=True).there and body.did[0][0] == "walk_fast"
    assert go_back(body := Body(-0.5)).there and {*walks(body)} == {AHEAD}
    who = Somebody(body := Body(), 2.0, 0.0)
    assert come(body, who, ahead=sees_their_feet(who), quick=True).there and {*walks(body)} == {AHEAD}
    body = Body(-0.5)  # this time it throws him
    body.act = lambda move, *more, **how: act(body, move, *more, **how) | {"params": {"recoveries": int(move == "walk_fast")}}
    assert go_back(body, quick=True).there and walks(body)[:2] == ["walk_fast", AHEAD] and walks(body).count("walk_fast") == 1


def test_he_does_not_turn_to_and_fro_for_what_nobody_sees():
    assert go_back(body := Body(0.3, 0.0, 15)).there and {move for move, _ in body.did} == {BACK}  # on the way he turns, too
    assert go_back(body := Body(0.03, 0.0, 15)).there and [move for move, _ in body.did] == ["quick_right"]
    assert go_to(body := Body(0.0, 0.0, 16), 0.2, 0.0).there and {move for move, _ in body.did} <= {AHEAD, RIGHT}
    assert go_to(body := Body(), 0.02, -0.15).there and {move for move, _ in body.did} == {RIGHT}


def test_who_looks_somebody_in_the_face_sees_no_carpet_so_he_lowers_his_head_for_the_way():
    body, looks = Body(0.2), []
    body.head, look = 27.0, body.look
    body.look = lambda tilt: looks.append((tilt, len(body.did))) or look(tilt)
    assert go_back(body).there and looks == [(LOW_DEG, 0), (27.0, len(body.did))]  # and up again when he is there


@pytest.mark.parametrize("posture", ["lying", "sitting", "kneeling"])
def test_from_the_floor_he_gets_up_before_he_looks_where_to_go(posture):
    """Until 2027 he looked at the floor first, on his back: four seconds for nothing."""
    looks = []

    def ahead(turning, seen, to=None, passing=False):
        looks.append(turning.body.posture)
        return Free(80.0)

    for errand in (lambda body: go_to(body, 0.5, 0.0, ahead), lambda body: go_back(body, ahead=ahead),
                   lambda body: come(body, Somebody(body, 2.0, 0.0), ahead=ahead)):
        body = Body(1.1, 0.4)
        body.posture, body.head, look = posture, 27.0, body.look
        body.look = lambda tilt, look=look, **how: looks.append(body.posture) or look(tilt, **how)
        assert errand(body).there and body.did[0] == ("get_up", 1)
    assert set(looks) == {"standing"}


def strides():
    """He has found longer steps of his own."""
    for move, long in LONG.items():
        travel = {"forward_m": 3 * WAY[long][0], "left_m": 0.0, "turn_deg": 0.0, "steps": 3}
        keep(user_dir() / "moves" / f"{long}.json", {"gait": move, "verified": {"travel": travel}})


def test_with_long_strides_but_the_last_bit_as_always():
    strides()
    there, back, spot = Body(), Body(0.3, 0.06), Body()
    who = Somebody(there, 2.0, 0.0)
    assert come(there, who, ahead=sees_their_feet(who), walks=LONG).there and walks(there) == [LONG[AHEAD]]
    assert go_back(back, walks=LONG).there
    assert walks(back) == [LONG[BACK]]
    assert go_to(spot, 0.13, 0.0, walks=LONG).there and walks(spot) == [LONG[AHEAD]]
    going.Floor(around.Turning(near := Body()), sees(lambda: Free()), (0.4, 0.0), Free(13.5, "a shoe")).walk(LONG)
    assert walks(near) == [AHEAD] and near.x < 0.06  # there is room for one of his usual steps only


def test_on_a_floor_that_eats_half_of_every_step_he_takes_more_of_them():
    for errand, body in (go_back, Body(0.25, steps=0.5)), (lambda body: go_to(body, 0.0, -0.13), Body(steps=0.5)):
        got = errand(body)
        assert got.there and abs(body.x) < 0.035 and abs(body.y) < 0.14
    (_, few), (_, more) = body.did  # to the side he takes so many, and looks where he is then; backwards he sees it at once
    assert more >= few


def test_on_his_place_he_stays_and_without_room_he_says_so():
    body = Body(0.02, -0.03, 5)
    assert go_back(body).there and not body.did

    def cable(move):
        if move == BACK:
            raise BodyError("a cable lies behind me")

    got = go_back(body := Body(0.3, 0.2, 0), may_go=cable)
    assert not got.there and "behind" in got.why and RIGHT not in dict(body.did)
