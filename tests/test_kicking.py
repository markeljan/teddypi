"""He kicks a ball (abilities/kicking.py), in the drawn room of test_things.py."""

import math

import pytest
from test_things import he, playroom  # noqa: F401

from teddypi.abilities import AbilityError, kicking, things
from teddypi.motion import going


@pytest.fixture
def ball(he, monkeypatch):  # noqa: F811
    """It rolls 45 cm when it lies where a foot hits it, and he does not stumble over it. A turn carries him as the quick one
    does: for a quarter of it 9 cm ahead and 7 to that side."""
    def make(x, y, rolls=0.45):
        him = he(("the red ball", x, y, 0.033))
        him.can += kicking.KICKS.values()
        him.kicked, does, lies = [], him._do, him.room.things[0]

        def kicks(move, count, job):
            before = him.at[2]
            if move in kicking.KICKS.values():
                far, off = him.room.far(lies, him.at)
                ahead, left = 100 * far * math.cos(math.radians(off)), 100 * far * math.sin(math.radians(off))
                foot = 1 if "left" in move else -1
                him.kicked.append((move, round(ahead, 1), round(left, 1)))
                if 7 < ahead < 14 and -0.5 < foot * left < 10:
                    lies.x += rolls * math.cos(a := math.radians(him.at[2]))
                    lies.y += rolls * math.sin(a)
            done, (x, y, was) = does(move, count, job), him.at
            if (turned := was - before) and move in playroom.TURNS:
                a, far, aside = math.radians(before), 0.09 * min(1, abs(turned) / 90), 0.07 * max(-1, min(1, turned / 90))
                him.at = x + far * math.cos(a) - aside * math.sin(a), y + far * math.sin(a) + aside * math.cos(a), was
            return done
        monkeypatch.setattr(him, "_do", kicks)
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
    him = ball(0.11, -0.04)
    assert kicking.kick_ball("the red ball")["with_my"] == "right foot"
    assert [m for m, _ in him.did if m != "look"] == ["kick_right_hard"]


def test_he_says_when_it_did_not_roll_or_is_out_of_sight(ball, monkeypatch):
    him = ball(0.5, 0.0, rolls=0.02)
    with pytest.raises(AbilityError, match="kicked at the red ball twice"):
        kicking.kick_ball("the red ball")
    assert len(him.kicked) == kicking.KICKED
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
    (5.0, 14.0, 3.1, (going.BACK, 6.0)), (13.5, 4.5, 3.1, 0), (14.5, 4.5, 3.1, (going.AHEAD, 5.5)),
    (15.0, 4.5, 9.1, (going.BACK, 5.1)), (20.0, 8.0, 9.1, (going.AHEAD, 9.0)),
    (17.0, 12.0, 3.1, (going.LEFT, 7.5)),
    (10.0, 24.5, 3.1, (going.TURN, 20.0)), (-12.0, 4.5, 3.1, (going.TURN, 0.0))])
def test_which_steps_bring_it_before_his_foot(ahead, left, least, does):
    move, cm = kicking._steps(ahead, left, least)
    assert cm == 0 if does == 0 else (move, round(cm, 1)) == does
