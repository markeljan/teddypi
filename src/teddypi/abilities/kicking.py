"""Kicking a ball: he walks up to it as to any thing (things.py), but so that it ends before one of his feet, kicks, and looks
where it has rolled.

Each foot hits a ball that lies 7 to 14 cm before the middle of his soles and up to 10 cm to its side of it (docs/MOVES.md has
how that was measured). There his own chest hides most of it, however he holds his head. So he stops a bit further away, where he
sees all of it when he looks down, and the last steps he takes by what his legs tell him.
"""

from __future__ import annotations

import math
from contextlib import suppress
from dataclasses import replace

from teddypi.abilities import ability, stopped, things
from teddypi.core.client import BodyError
from teddypi.motion import going, way
from teddypi.motion.around import Ended, _now, arrived, measured, spot_from

KICKS = {1: "kick_left_hard", -1: "kick_right_hard"}  # 1 is left
AHEAD_CM, ASIDE_CM = (7.5, 14.5), 8.5  # from the middle of his soles to the ball's: there a foot hits it,
AIM_CM, BESIDE_CM = 11.0, 4.5  # and there best, for what lies nearer than 9 his toes may push away on the last step
EARLY_CM = 7  # so far before that he stops when he comes from afar: from there he sees all of it when he looks down
NEAR_CM = AIM_CM + going.UNREAD_CM  # from there on he goes by this one look: it shows him the floor up to the ball, too
HIDDEN_CM, TOES_CM = 15, 9  # nearer than that his chest is before it, and nearer than this it can't be: his toes push it along
WRONG_CM = 6  # so much further away it may look there, because he sees only the far side of it
LEAST_CM = going.LEAST_CM + 0.5  # so far he walks ahead at least: for less he would not begin
SIDE_CM = 11  # so far he steps to one side for it, and where it is further he turns
DOWN = things.LOW  # of his head: so he sees the floor from 14 to 95 cm before the middle of his soles
MIDDLE_M = 0.035  # so high above the floor the middle of a ball is, about
AGAIN_CM = 12.5  # has his foot missed it, it may lie no further away for the next kick
LOOKS = 10  # so many until it lies right
MISSED_CM = 5  # it has rolled no further than that: his foot has gone past it


@ability
def kick_ball(what: str = "the ball") -> dict:
    """Kick a ball that lies somewhere on the floor: "kick the ball", "shoot the red ball", "let's play football". what: the
    ball in their words. You look for it, walk up to it, step to where your foot hits it, kick it and look how far it has
    rolled. Up to two minutes. Also for a crumpled piece of paper or an empty can; never for what breaks, for a person or for
    an animal. (A kick into the air is one of your moves.)"""
    with things.looking() as eyes:
        ball = _lies(things._find(eyes, what, close=True))
        for most in AHEAD_CM[1], AGAIN_CM:
            ball, foot = _before_his_foot(eyes, what, ball, most)
            lay, called = _spot(eyes, ball), ball.called
            eyes.act(KICKS[foot])
            ball = _sees(eyes, what, DOWN) or _sees(eyes, what, things.LEVEL) or _steps_back(eyes, what)
            if ball is None or ball.far is None:
                return {"kicked": called, "but": "I don't see where it has gone"}
            if (cm := 100 * math.dist(lay, _spot(eyes, ball))) > MISSED_CM:
                things._look_at(eyes, ball)
                return {"kicked": ball.called, "with_my": "left foot" if foot > 0 else "right foot",
                        "it_has_rolled": f"about {5 * round(cm / 5)} cm"}
        raise Ended(f"I have kicked at {what} twice, and it still lies there")


def _before_his_foot(eyes: things.Eyes, what: str, ball: things.Seen, most: float) -> tuple[things.Seen, int]:
    """He goes to where one of his feet hits it, no more than so many cm before it. How he sees it from there, and which foot:
    1 left, -1 right."""
    low = arrived(ball.view.tilt, DOWN)  # he has looked down from where he stands
    for _ in range(LOOKS):
        if stopped():
            raise Ended("I stopped before I had kicked it")
        far, off = 100 * (ball.far or things.UNKNOWN_M), eyes.off(ball)
        ahead, left, foot = far * math.cos(math.radians(off)), far * math.sin(math.radians(off)), 1 if off > 0 else -1
        least = 100 * measured(going.AHEAD) / 2 + going.further(eyes.body, going.AHEAD)
        move, cm = _steps(ahead, left, least, most)
        if far > NEAR_CM or move == going.TURN:
            near = AIM_CM + max(EARLY_CM, least)
            ball, _ = things.walk_to(eyes, what, ball, near / 100, foot * BESIDE_CM / 100, NEAR_CM / 100)
        elif low and not cm:
            return ball, foot
        elif low:
            it = _spot(eyes, ball)
            if move == going.AHEAD:  # so that it lies beside his way in the end, before this foot
                _ahead(eyes, cm, off - math.degrees(math.asin(foot * BESIDE_CM / far)))
            else:
                going._walk(eyes, move, cm)
            ball = things._from(eyes, ball, it, _now(eyes.body).place)
        ball, low = _looks_down(eyes, what, ball), True
    raise Ended(f"I don't get {what} before my foot")


def _looks_down(eyes: things.Eyes, what: str, ball: things.Seen) -> things.Seen:
    """Where it is by now. ball: where it should be, as his legs tell. Is that at his toes, his chest hides its near side, and
    what he sees of it looks further away: then it lies in between. When he sees nothing of it, it is there. Should it only be
    near, he takes a step back."""
    far = ball.far or math.inf
    hidden = 100 * far < HIDDEN_CM
    if now := _sees(eyes, what, DOWN):
        between = hidden and now.far and 0 < 100 * (now.far - far) < WRONG_CM
        return replace(now, far=(now.far + far) / 2) if between else now
    if hidden:
        return replace(ball, far=max(far, TOES_CM / 100))
    if (now := _sees(eyes, what, things.LEVEL)) is None and 100 * far < NEAR_CM:
        now = _steps_back(eyes, what)
    return now or _lies(things._find(eyes, what, close=True))


def _steps_back(eyes: things.Eyes, what: str) -> things.Seen | None:
    """Where it is, when he sees it from a bit further back. Right at his toes his chest hides it."""
    with suppress(BodyError):  # his cables are behind him
        going._walk(eyes, going.BACK, things.BACK_CM)
    return _sees(eyes, what, DOWN)


def _steps(ahead: float, left: float, least: float, most: float = AHEAD_CM[1]) -> tuple[str, float]:
    """What brings a ball that lies there, in cm, before one of his feet: which steps and how many cm, or that he has to turn.
    0: it lies there, no more than `most` away. least: so far the shortest walk ahead takes him."""
    aside = abs(left) - BESIDE_CM
    if ahead < 0 or aside > SIDE_CM:
        return going.TURN, aside
    if ahead < AHEAD_CM[0]:
        return going.BACK, AIM_CM - ahead
    if abs(left) > ASIDE_CM:  # first, or he would push it away with the side of his foot
        return going.LEFT if left > 0 else going.RIGHT, aside
    if ahead <= most:
        return going.AHEAD, 0.0
    if ahead - least < AHEAD_CM[0]:  # one step would take him too near: he takes it from further back
        return going.BACK, AIM_CM + least - ahead
    return going.AHEAD, max(LEAST_CM, ahead - AIM_CM)


def _ahead(eyes: things.Eyes, cm: float, off: float) -> None:
    """So far, and so many degrees to the left. He steers on the way, and his legs know how far he has come."""
    to = spot_from(_now(eyes.body).place, (cm / 100, off))
    going.Floor(eyes, way.ahead, to, way.Free(100.0, off=off)).walk({})


def _sees(eyes: things.Eyes, what: str, tilt: float) -> things.Seen | None:
    """Where the ball is now, when he sees it before him with his head so high."""
    return _lies(ball) if (ball := things.spot(what, eyes.ahead(tilt))) else None


def _lies(ball: things.Seen) -> things.Seen:
    """Where its middle is, and not its near edge."""
    at = way.place(ball.view, ball.x, ball.y, MIDDLE_M)
    return replace(ball, far=at[0], left=ball.view.heading - ball.view.pan + at[1]) if at else ball


def _spot(eyes: things.Eyes, ball: things.Seen) -> tuple[float, float]:
    """Where it lies, as `now().place` counts, when it lies so from where he stands."""
    return spot_from(_now(eyes.body).place, (ball.far or things.UNKNOWN_M, eyes.off(ball)))
