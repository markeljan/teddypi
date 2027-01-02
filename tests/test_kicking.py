"""He kicks a ball (abilities/kicking.py), in the drawn room of test_things.py."""

import math
from dataclasses import replace

import pytest
from test_things import he, playroom  # noqa: F401

from teddypi.abilities import AbilityError, kicking, things
from teddypi.motion import going


@pytest.fixture
def ball(he, monkeypatch):  # noqa: F811
    """It rolls 45 cm when it lies where a foot hits it, and what he walks or turns against he pushes along. A turn carries him
    off: for a quarter of it 3 cm ahead and 2 to that side."""
    def make(x, y, rolls=0.45, reach=15.0):
        him = he(("the red ball", x, y, 0.033))
        him.can += kicking.KICKS.values()
        him.kicked, does, done, lies = [], him._do, him._done, him.room.things[0]

        def from_him():
            far, off = him.room.far(lies, him.at)
            return 100 * far * math.cos(math.radians(off)), 100 * far * math.sin(math.radians(off))

        def pushes(move):
            (ahead, left), (front, back, side) = from_him(), (9.2, -8.3, 14.3)  # his soles, and half a ball more
            if back < ahead < front and abs(left) < side:
                ahead, left = {going.AHEAD: (front, left), going.BACK: (back, left), going.LEFT: (ahead, side),
                               going.RIGHT: (ahead, -side)}.get(move, (front if ahead > 0 else back, left))
                (x, y, was), a = him.at, math.radians(him.at[2])
                lies.x = x + (ahead * math.cos(a) - left * math.sin(a)) / 100
                lies.y = y + (ahead * math.sin(a) + left * math.cos(a)) / 100

        def ends(move, *how):
            pushes(move)
            return done(move, *how)

        def kicks(move, count, job):
            before = him.at[2]
            if move in kicking.KICKS.values():
                ahead, left = from_him()
                foot = 1 if "left" in move else -1
                him.kicked.append((move, round(ahead, 1), round(left, 1)))
                if 7 < ahead < reach and -0.5 < foot * left < 10:
                    lies.x += rolls * math.cos(a := math.radians(him.at[2]))
                    lies.y += rolls * math.sin(a)
            job, (x, y, was) = does(move, count, job), him.at
            if (turned := was - before) and move in playroom.TURNS:
                a, far, aside = math.radians(before), 0.03 * min(1, abs(turned) / 90), 0.02 * max(-1, min(1, turned / 90))
                him.at = x + far * math.cos(a) - aside * math.sin(a), y + far * math.sin(a) + aside * math.cos(a), was
                pushes(move)
            return job
        monkeypatch.setattr(him, "_do", kicks)
        monkeypatch.setattr(him, "_done", ends)
        monkeypatch.setattr(him.room, "blocked", lambda x, y: None)
        return him
    return make


@pytest.mark.parametrize("x, y, walks", [(0.9, 0.1, 1), (0.6, -0.15, 1), (1.3, 0.5, 1), (0.3, 0.0, 1), (0.11, 0.045, 0),
                                         (0.11, -0.04, 0), (0.09, 0.0, 0), (0.0, 0.2, 0), (0.1, 0.4, 1), (-0.5, 0.3, 1),
                                         (0.0, 0.25, 0), (0.0, -0.3, 0), (0.22, 0.14, 0), (-0.12, 0.0, 0), (-0.2, -0.1, 0)])
def test_he_gets_it_before_a_foot_and_kicks_it(ball, x, y, walks):
    him = ball(x, y)
    got = kicking.kick_ball("the red ball")
    assert got["kicked"] == "the red ball" and got["it_has_rolled"] in ("about 45 cm", "about 50 cm")
    (move, *_), = him.kicked  # with the first kick
    assert move == f"kick_{got['with_my'].split()[0]}_hard"
    did = [m for m, _ in him.did if m in (going.AHEAD, going.BACK, going.LEFT, going.RIGHT)]
    assert sum(m == going.AHEAD for m in did) >= walks and len(did) <= walks + 3


def test_where_it_lies_right_he_kicks_at_once(ball):
    him = ball(0.13, -0.04)
    assert kicking.kick_ball("the red ball")["with_my"] == "right foot"
    assert [m for m, _ in him.did if m != "look"] == ["kick_right_hard"]


@pytest.mark.parametrize("x, y, foot", [(0.095, 0.03, "left"), (0.105, -0.05, "right"), (0.1, 0.0, "right")])
def test_what_lies_at_his_toes_his_chest_hides_and_he_takes_a_step_back(ball, x, y, foot):
    him = ball(x, y)
    assert kicking.kick_ball("the red ball")["with_my"] == f"{foot} foot"
    assert [m for m, _ in him.did if m != "look"] == [going.BACK, going.AHEAD, f"kick_{foot}_hard"]


def test_half_hidden_it_lies_between_what_he_sees_and_what_his_legs_tell(ball):
    eyes, lies = things.Eyes(him := ball(0.13, 0.045)), things.Seen("the red ball", 0.5, 0.5, 20.0, -60.0, 0.11, None)
    sees = kicking._sees(eyes, "the red ball", kicking.DOWN)
    got = [kicking._looks_down(eyes, "the red ball", replace(lies, far=far)).far for far in (0.11, 0.15, 0.05, None)]
    assert got == pytest.approx([(0.11 + sees.far) / 2, sees.far, sees.far, sees.far], abs=0.002) and not him.kicked
    him.room.things[0].x = 0.1  # and there he sees nothing of it
    assert kicking._looks_down(eyes, "the red ball", lies) == lies
    assert kicking._looks_down(eyes, "the red ball", replace(lies, far=0.05)).far == kicking.TOES_CM / 100


def test_when_his_legs_tell_him_wrong_he_looks_again(ball, monkeypatch):
    """One step has hardly taken him forward, and the ball is still where he sees it."""
    him = ball(0.19, 0.045)
    walks, slipped = him._count, []

    def count(move, *how, **more):
        if move == going.AHEAD and len(slipped) < 2:
            slipped.append(him.at)
            return [0.0, 0.0], ""
        return walks(move, *how, **more)
    monkeypatch.setattr(him, "_count", count)
    assert kicking.kick_ball("the red ball")["with_my"] == "left foot" and len(slipped) == 2
    (_, ahead, _), = him.kicked
    assert kicking.AHEAD_CM[0] < ahead < kicking.AHEAD_CM[1]


def test_has_his_foot_missed_it_he_kicks_once_more_from_nearer(ball):
    him = ball(0.142, 0.045, reach=13.0)
    assert kicking.kick_ball("the red ball")["it_has_rolled"] == "about 45 cm"
    assert [round(ahead) for _, ahead, _ in him.kicked] in ([14, 9], [14, 10], [14, 11], [14, 12])


def test_he_says_when_it_did_not_roll_or_is_out_of_sight(ball, monkeypatch):
    him = ball(0.5, 0.0, rolls=0.01)
    with pytest.raises(AbilityError, match="kicked at the red ball twice"):
        kicking.kick_ball("the red ball")
    assert len(him.kicked) == 2 and (going.BACK, 2) in him.did  # it lay at his toes still, where he does not see it
    him = ball(0.5, 0.0, rolls=9.0)
    assert kicking.kick_ball("the red ball") == {"kicked": "the red ball", "but": "I don't see where it has gone"}


def test_told_that_it_is_enough_he_kicks_nothing(ball, monkeypatch):
    him = ball(1.2, 0.0)
    for module in things, kicking:
        monkeypatch.setattr(module, "stopped", lambda: him.at[0] > 0.4)
    with pytest.raises(AbilityError, match="stopped"):
        kicking.kick_ball("the red ball")
    assert not him.kicked and him.at[0] < 0.6


@pytest.mark.parametrize("ahead, left, least, does", [
    (10.5, 4.5, 3.1, 0), (8.1, -7.4, 3.1, 0), (12.4, 1.6, 9.1, 0), (10.5, 0.0, 3.1, 0),
    (10.5, 12.0, 3.1, (going.LEFT, 7.5)), (10.5, -12.0, 3.1, (going.RIGHT, 7.5)),
    (5.0, 14.0, 3.1, (going.BACK, 6.0)), (14.3, 4.5, 3.1, 0), (15.0, 4.5, 3.1, (going.AHEAD, 5.5)),
    (15.0, 4.5, 9.1, (going.BACK, 5.1)), (20.0, 8.0, 9.1, (going.AHEAD, 9.0)),
    (17.0, 12.0, 3.1, (going.LEFT, 7.5)),
    (10.0, 24.5, 3.1, (going.TURN, 20.0)), (-12.0, 4.5, 3.1, (going.TURN, 0.0))])
def test_which_steps_bring_it_before_his_foot(ahead, left, least, does):
    move, cm = kicking._steps(ahead, left, least)
    assert cm == 0 if does == 0 else (move, round(cm, 1)) == does
    assert kicking._steps(14.3, 4.5, 3.1, kicking.AGAIN_CM) == (going.AHEAD, kicking.LEAST_CM)  # a kick from there has missed it
