"""He follows somebody: up to them, and after them as soon as they go on. The ability is abilities/following.py.

    from teddypi.motion.following import follow
    follow(BodyClient(), look)   # until they have stood still with him for a minute

When he is there he looks up at them and compares his pictures by numbers. Only when much of it has been something else for a
moment a model looks whether they are still with him: how far away it guesses they are he compares with what it guessed when he
had just come to them, because it guesses one like the other. But only as long as it sees their feet: with his head up it took
somebody who sat before him for twice as far away as somebody who stood there, and whoever had got up from a chair and gone
three metres seemed to be with him still. So for that he looks straight ahead. Whoever goes ahead of him shows him their back,
so then he goes after whoever is nearest. How he gets to them: motion/going.py.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from types import SimpleNamespace

import numpy as np

from teddypi.core.client import BodyClient
from teddypi.motion.around import LEVEL_DEG, NEAR_DEG, Ended, Turning, _jpeg, _now, bearing, beside, changes, small
from teddypi.motion.going import (ABOUT_M, FOLLOW_CM, NEAR_M, UNREAD_CM, Lost, Went, _blindly, errand, their_face,
                                  up_to_them)
from teddypi.motion.way import Free

PATIENT_S, GLANCE_S = 60.0, 0.2  # so long he waits for them to go on, and looks so often whether they do
GONE, GONE_S = 0.1, 1.5  # when so much of his picture has been something else for so long, a model looks
MOVES = 0.02  # of his picture, from one glance to the next: there somebody walks
STAND = "stand", "ready", "stand_tall"  # told that by somebody else he stays there
WITH, WITH_DEG = 1.5, 30.0  # who seems so many times as far away as when they stood with him has gone on, or so far aside


def follow(body: BodyClient, look: Callable[[bytes], object], over: Callable[[], bool] = lambda: False,
           again: Callable[[], bool] = lambda: False, may_turn: Callable[[], None] = lambda: None,
           ahead: Callable[..., Free] = _blindly) -> Went:
    """Up to somebody, and after them as soon as they go on. `there`: they have stood still with him for PATIENT_S, or it is
    `over`. again: whether they have called him once more, because he has not seen that they had gone on. look, may_turn and
    ahead: see `going.come`."""
    turning = Turning(body, may_turn)
    return errand(turning, lambda out: _after(Leader(turning, look, over, again), ahead, out), their_face)


def _after(them: Leader, ahead: Callable[..., Free], out: Went) -> None:
    turning, whom, where = them.turning, them.look, None
    while True:
        way = Went()
        try:
            up_to_them(turning, whom, None, ahead, {}, way, where)
        except Lost:
            if way.walked_cm < FOLLOW_CM or them.over():
                raise
        finally:
            out.walked_cm, out.person = out.walked_cm + way.walked_cm, way.person
        where = None
        if way.there:
            if way.walked_cm <= UNREAD_CM:  # they had been there all the time
                them.seem = them.seemed or them.seem
            if not (where := them.go_on(their_face(turning))):
                out.there = True
                return
        whom = them.nearest
        turning.still_mine()
        turning.straighten(LEVEL_DEG)
        turning.anew()


class Leader:
    """Whom he follows, as far as he can tell."""

    def __init__(self, turning: Turning, look: Callable[[bytes], object], over: Callable[[], bool],
                 again: Callable[[], bool]) -> None:
        self.turning, self.look, self.over, self.again = turning, look, over, again
        self.seem = self.seemed = 0.0  # so far away a model guesses they are when they are with him, and when they left

    def nearest(self, jpeg: bytes) -> SimpleNamespace:
        """`look` for whoever is nearest, whether they face him or not, and as far away as they really are."""
        share = NEAR_M / self.seem if self.seem else 1.0
        return SimpleNamespace(people=[p | {"facing": False, "distance_m": share * (p.get("distance_m") or 0.0) or None}
                                       for p in self.look(jpeg).people])

    def go_on(self, face: float) -> tuple[float, ...]:
        """He looks up at them, `face` degrees, until they are no longer with him. Where he looks for them then, one after the
        other (`find`). Nowhere: they have stayed, or it is over."""
        turning, stands, end = self.turning, _now(self.turning.body).place, time.monotonic() + PATIENT_S
        came = asks = True  # he has just come to them; a model has to look whether they are with him
        was = last = None  # his picture of them, and the one before
        side = 1.0  # to the left, 1, or to the right, -1, he has seen somebody walk last
        self.seem = self.seem or NEAR_M
        self.again()  # that was before he came
        while time.monotonic() < end and not self.over():
            if self.again():
                return turning.all_round(side)
            try:
                turning.still_mine()
            except Ended:
                if turning.another() or not self._stays(stands):
                    raise
                turning.anew()
                came = asks = True
            if asks:
                if where := self._gone(side, face, came):
                    return where
                came, was = False, None
            sees, now = small(turning.view()), time.monotonic()
            if was is None or last is None:
                was = last = sees
            if (walks := changes(sees, last)).mean() > MOVES:
                side = math.copysign(side, walks.shape[1] / 2 - np.nonzero(walks)[1].mean())
            if changes(sees, was).mean() < GONE:
                same = now
            asks, last = now >= same + GONE_S, sees
            time.sleep(GLANCE_S)
        return ()

    def _gone(self, side: float, face: float, came: bool) -> tuple[float, ...]:
        """Where he looks for them if they are no longer with him, on this side first. If they are he looks up at them again."""
        turning = self.turning
        turning.straighten(LEVEL_DEG)
        view = turning.view()
        says = beside(self.look, _jpeg(view))
        if came:  # so they are with him, most likely
            turning.straighten(face)
        people = says.result().people
        here = [far for p in people if (far := p.get("distance_m") or self.seem) <= WITH * self.seem and
                abs(bearing(p["x"], view)) <= WITH_DEG]
        if here:
            if came:
                self.seem = min(here)
            turning.straighten(face)
            return ()
        self.seemed = min((far for p in people if (far := p.get("distance_m"))), default=0.0)
        ahead, aside, *others = turning.all_round(side)
        return (ahead, aside, *others) if people else (aside, ahead, *others)

    def _stays(self, stands: tuple[float, float, float]) -> bool:
        """Somebody has him do something else meanwhile. He waits until that is over. Was it a wave, say, or a dance, he stands
        where he stood, and goes on following them. Not if it was to stand."""
        while (s := _now(self.turning.body)).busy:
            time.sleep(GLANCE_S)
        teddyd = self.turning.body.teddyd
        return (teddyd.job()["skill"] not in STAND and teddyd.state()["posture"] == "standing"
                and math.dist(s.place[:2], stands[:2]) < 2 * ABOUT_M
                and abs((s.place[2] - stands[2] + 180) % 360 - 180) < 2 * NEAR_DEG)
