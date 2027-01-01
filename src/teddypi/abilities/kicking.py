"""Kicking a ball: he walks up to it as to any thing (things.py), but so that it ends before one of his feet, kicks, and looks
where it has rolled.

Each foot hits a ball that lies 7 to 14 cm before the middle of his soles and up to 10 cm to its side of it (docs/MOVES.md has
how that was measured). He sees it there when he looks down as far as his neck goes. So that is what he does when he has come,
and where it does not lie right he takes a step or two and looks again.
"""

from __future__ import annotations

import math
from dataclasses import replace

from teddypi.abilities import AbilityError, ability, stopped, things
from teddypi.motion import going, way
from teddypi.motion.around import Ended, _now, arrived, measured, spot_from

KICKS = {1: "kick_left_hard", -1: "kick_right_hard"}  # 1 is left
AHEAD_CM, ASIDE_CM = (7.5, 14.0), 8.5  # from the middle of his soles to the ball's: there a foot hits it,
AIM_CM, BESIDE_CM = 11.0, 4.5  # and there best, for what lies nearer than 9 his toes may push away on the last step
EARLY_CM = 4  # so far before that he stops when he comes from afar: where it lies he saw on the way, some cm off
NEAR_CM = AIM_CM + going.UNREAD_CM  # from there on he goes by this one look: it shows him the floor up to the ball, too
LEAST_CM = going.LEAST_CM + 0.5  # so far he walks ahead at least: for less he would not begin
SIDE_CM = 11  # so far he steps to one side for it, and where it is further he turns
DOWN = -55.0  # of his head: so he sees the floor from 8 to 65 cm before the middle of his soles
MIDDLE_M = 0.035  # so high above the floor the middle of a ball is, about
LOOKS, KICKED = 10, 2  # so many until it lies right, and kicks that may miss
MISSED_CM = 5  # it has rolled no further than that: his foot has gone past it


@ability
def kick_ball(what: str = "the ball") -> dict:
    """Kick a ball that lies somewhere on the floor: "kick the ball", "shoot the red ball", "let's play football". what: the
    ball in their words. You look for it, walk up to it, step to where your foot hits it, kick it and look how far it has
    rolled. Up to two minutes. Also for a crumpled piece of paper or an empty can; never for what breaks, for a person or for
    an animal. (A kick into the air is one of your moves.)"""
    eyes = things._begin()
    ball = _lies(things._find(eyes, what))
    try:
        for _ in range(KICKED):
            ball, foot = _before_his_foot(eyes, what, ball)
            eyes.act(KICKS[foot])
            lay, ball = ball, _sees(eyes, what)
            if ball is None or ball.far is None:
                return {"kicked": lay.called, "but": "I don't see where it has gone"}
            if (cm := _apart(lay, ball)) > MISSED_CM:
                things._look_at(eyes, ball)
                return {"kicked": ball.called, "with_my": "left foot" if foot > 0 else "right foot",
                        "it_has_rolled": f"about {5 * round(cm / 5)} cm"}
    except Ended as e:
        raise AbilityError(str(e)) from e
    raise AbilityError(f"I have kicked at {what} twice, and it still lies there")


def _before_his_foot(eyes: things.Eyes, what: str, ball: things.Seen) -> tuple[things.Seen, int]:
    """He goes to where one of his feet hits it. How he sees it from there, and which foot: 1 left, -1 right."""
    low = arrived(ball.view.tilt, things.LOW)  # he has looked down from where he stands
    for _ in range(LOOKS):
        if stopped():
            raise AbilityError("I stopped before I had kicked it")
        far, off = 100 * (ball.far or things.UNKNOWN_M), eyes.off(ball)
        ahead, left, foot = far * math.cos(math.radians(off)), far * math.sin(math.radians(off)), 1 if off > 0 else -1
        move, cm = _steps(ahead, left, 100 * measured(going.AHEAD) / 2 + going.further(eyes.body, going.AHEAD))
        if far > NEAR_CM or move == going.TURN:
            ball, _ = things.walk_to(eyes, what, ball, (AIM_CM + EARLY_CM) / 100, foot * BESIDE_CM / 100, NEAR_CM / 100)
        elif low and not cm:
            return ball, foot
        elif low and move == going.AHEAD:  # so that it lies beside his way in the end, before this foot
            _ahead(eyes, cm, off - math.degrees(math.asin(foot * BESIDE_CM / far)))
        elif low:
            going._walk(eyes, move, cm)
        ball, low = _looks_down(eyes, what, ball), True
    raise AbilityError(f"I don't get {what} before my foot")


def _looks_down(eyes: things.Eyes, what: str, ball: things.Seen) -> things.Seen:
    """Where it is by now. He sees it nowhere, and it was near: so it lies right at his toes, and he takes a step back."""
    if now := _sees(eyes, what):
        return now
    if ball.far and 100 * ball.far < NEAR_CM:
        going._walk(eyes, going.BACK, AIM_CM)
        now = _sees(eyes, what)
    return now or _lies(things._find(eyes, what))


def _steps(ahead: float, left: float, least: float) -> tuple[str, float]:
    """What brings a ball that lies there, in cm, before one of his feet: which steps and how many cm, or that he has to turn.
    0: it lies there. least: so far the shortest walk ahead takes him."""
    aside = abs(left) - BESIDE_CM
    if ahead < 0 or aside > SIDE_CM:
        return going.TURN, aside
    if ahead < AHEAD_CM[0]:
        return going.BACK, AIM_CM - ahead
    if abs(left) > ASIDE_CM:  # first, or he would push it away with the side of his foot
        return going.LEFT if left > 0 else going.RIGHT, aside
    if ahead <= AHEAD_CM[1]:
        return going.AHEAD, 0.0
    if ahead - least < AHEAD_CM[0]:  # one step would take him too near: he takes it from further back
        return going.BACK, AIM_CM + least - ahead
    return going.AHEAD, max(LEAST_CM, ahead - AIM_CM)


def _ahead(eyes: things.Eyes, cm: float, off: float) -> None:
    """So far, and so many degrees to the left. He steers on the way, and his legs know how far he has come."""
    to = spot_from(_now(eyes.body).place, (cm / 100, off))
    going.Floor(eyes, way.ahead, to, way.Free(100.0, off=off)).walk({})


def _sees(eyes: things.Eyes, what: str) -> things.Seen | None:
    """Where the ball is now: before his feet, or else further away."""
    for tilt in DOWN, things.LEVEL:
        if ball := things.spot(what, eyes.ahead(tilt)):
            return _lies(ball)
    return None


def _lies(ball: things.Seen) -> things.Seen:
    """Where its middle is, and not its near edge."""
    at = way.place(ball.view, ball.x, ball.y, MIDDLE_M)
    return replace(ball, far=at[0], left=ball.view.heading - ball.view.pan + at[1]) if at else ball


def _apart(one: things.Seen, two: things.Seen) -> float:
    """How many cm it has moved between these two looks from the same place."""
    return 100 * math.sqrt(one.far ** 2 + two.far ** 2 - 2 * one.far * two.far * math.cos(math.radians(two.left - one.left)))
