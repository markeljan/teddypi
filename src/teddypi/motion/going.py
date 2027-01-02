"""He goes somewhere with his everyday steps: to somebody, to a spot on the floor, or back to his place.

    from teddypi.motion.going import come, go_back
    come(BodyClient(), look)     # "come here": he turns to whoever is there, walks up and stops in front of them
    go_back(BodyClient())        # "go back to your place": where his cables are laid out, looking the way he did there
    go_to(BodyClient(), 0.3, -0.1)  # 30 cm ahead of that place and 10 cm to the right of it, as `now().place` counts
    BodyClient().act("walk_forward", 20)  # "walk twenty steps": he sees where he goes, too (`along`)

Before he walks he looks at the floor in front of him (motion/way.py), and he goes no further than it is free. In the same
picture he sees their feet, and with those in his eyes he need not raise his head until he is there. Called, he shows at
once that he has heard it: while somebody still looks who is there, his head goes down for the way. What is a little aside
his steps do as he walks.

He does not stop for the next look (`Floor`). What throws him is beginning and stopping, and somebody needs some 4 s to read
such a picture. So he takes the next one in passing, early enough, keeps to the strip of floor that has been read, and turns
to where they are by now step by step. His legs are never told to go further than somebody has seen: should nobody read the
next picture in time, or nobody be there any more to tell them to go on, they stop by themselves. Then he stands and looks.
Where he only reckons, to the side and close to a spot, he takes a few steps at a time. His cable, the stop and his balance
watch over each step, as always. Whoever sends him somewhere else meanwhile ends it.

Back to his place he does not turn round when it is near or when he has just come straight from there (`Backwards`): he goes
backwards in one go and in a curve, so that he stands on it in the end and looks the way he did there. Turning round twice
took him longer than the way itself, and each turn carried him off by a hand's breadth.

Something stands in his way, and the spot or the person is behind it: he stops some way before it, looks for a strip of floor
that leads past it (`way.past`), and goes on from the end of that. Before he goes on he takes a step back and looks at his
toes, because what he has turned beside may lie nearer to them than he can see. Not while he is on his cables, they would
catch on it.

"Then just step over it" is an `ahead` that was asked with over=True (motion/way.py): a cable that lies flat does not end his
way then, where there is room for his feet behind it. He takes his usual steps for that, which a cable throws the least, and
never stops with a foot on it. What he has stepped over he remembers, and he does not go back over it without being told.

Told how many steps to take he takes as many, also where he cannot see the floor. But he looks as well (`Told`), and what he
sees in his way ends his walk before he gets there.

"Come here, quick!" is quick=True: he turns in big twists, and what he need not look at the floor for he walks fast. For the
rest he is quickest with his usual steps: the fast ones take him to the end of what he sees before somebody has read his next
picture, and then he stands there and waits. "Walk to me with long strides" is walks=
{"walk_forward": "walk_forward_140"}, the steps that he takes instead of his usual ones (`BodyClient.vary` makes them). Where
the way is too short for such steps, or when they have thrown him, he takes his usual ones after all.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, wait
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from threading import Event, Thread

from teddypi.core import bus
from teddypi.core.client import BLINDLY, BodyClient, BodyError
from teddypi.core.feed import BodyState
from teddypi.core.files import jot, kept
from teddypi.core.paths import run_dir
from teddypi.motion import usual
from teddypi.motion.around import (THERE_DEG, TICK_S, UNKNOWN_M, Ended, Turning, _jpeg, _now, bearing, beside, falls, find,
                                   measured, remember, spot_from, towards)
from teddypi.motion.way import ASIDE_DEG, BLIND_CM, HALF, LINES, MORE, NEAR_BLIND_CM, TILT, TOES, Free, past
from teddypi.teddyd.place import HIGH_DEG, LOW_DEG

NEAR_M = 0.7  # in front of somebody: they can shake his hand, and he does not step on their feet
ABOUT_M = 0.05  # that is near enough to it: a step
SHARE = 0.8  # of the way that is left at once: how far away somebody is he can only guess while he does not see their feet
ASTRAY_DEG = 15.0  # so far off his way he turns before he goes on, where nobody steers him while he walks
MOST, FAR = 5, 40  # steps at once where he does not see the floor, and where he does
TRIES = 6  # so many turns and walks in a row may bring him no nearer, then he gives up
TRIES_BACK = 3  # ... and so many steps back not far enough from what lies at his toes: on a carpet they are short
NEARER_M = 0.05  # that is nearer: one step
CLOSE_CM = 4.5  # about one step
SPOT_CM = 7  # so near to a spot on the floor he is there
AWRY_DEG = 25.0  # so far round he turns back before he walks to his place, and else when he is there: steps turn him, too
BEHIND_CM = 20  # what is no further behind him or beside him he reaches without turning round
FAR_CM = 60  # from further away, which no cable allows, he turns to his place and walks there, and turns again
CAME_CM = 160  # ... or from further than that, when he has just come straight from there: then nothing stands behind him
BESIDE_CM = 30  # so far beside the line ahead of his place he bends into it on the way, a quarter as far off the straight one
BENDS_CM = 20  # and over some such way he does that, or over half of what is left
CABLE_DEG = 110  # so far to each side he may turn on his cables, with a little to spare. Beyond that he goes backwards
SPARE_CM = 8  # he stops so far before what is in his way: he reads that off his picture within some 5 cm
EDGE_CM = 20  # ... and before the edge of a table or a stair: each walk takes him some cm further than his legs feel
EDGE_MEETS = 0.3  # the cosine of the angle at which he may walk along an edge: 73 degrees off the way straight to it
ROUND_CM, CLOSER_CM = 38, 22  # so far before what he walks round: he has to see past it. Is he nearer than that he steps back
OVER_CM = 22  # so far behind what he steps over the tips of his feet have to be before he may stop. At 15 his heels came onto
# it when he turned round, and that threw him: they go round 12 cm from his middle, and he does not turn quite on the spot
ALONG_CM = 25  # a cable that lies between the lines for longer than that, 45 degrees askew, he would walk along, not over
NEARER_CM = 20  # so much nearer to somebody than NEAR_M he rather stands than that he stays on this side of it
THICK_CM, PAST_CM = 20, 30  # so much further than where it begins lies what he goes round it for; so far on he is past it
PASSES, LEG_CM = 3, 100  # so many times in a row he walks along it, so far at most each time, then he gives up
FAST_SPARE_CM = 20  # ... when he walks fast: that takes him a third further or less far than he means to
UNREAD_CM = 16  # so far he goes before somebody has read his picture of the floor: nothing in it is nearer than BLIND_CM
BLURS_CM = 5  # so far off a look may be: what lies hardly further than BLIND_CM the next one may leave out
STOPS_CM, BACKS_CM = 3, 1  # so far he still goes when he stops in the middle of a step, ahead and back
AGAIN_CM = 30  # with so little left of the floor he has seen he stands and looks, unless he knows what is there
LEAST_CM = 100 * ABOUT_M  # for less than that he does not begin to walk
READ_S, EARLY_S = 4.0, 3.0  # so long until somebody has read a picture; and he takes the next one that much earlier still
STEP_S, SWAYS_S, BENDS_S = 1.0, 0.8, 1.0  # a step of any walk; before the first one he shifts his weight, and bends his knees
FOLLOW_CM = 30  # so far after the last picture he takes the next one, where somebody's feet may be or something lies
MISSED = 2  # so many times in a row he does not see their feet, or nothing at all, before he believes it
STUCK_S = 5.0  # not a step further in so long: his legs get him nowhere, or he does not feel how far they do
AFAR_M = 9.0  # ahead of him is the spot that he goes to when he was told how many steps and not where to
LONGEST_S = 240.0  # no walk takes longer, not with a fall on the way
AFTER = 1.2  # times as far as somebody was when he first saw their feet he goes after them at most, before he looks at them
TELL_S, CARROT_M = 0.5, 0.35  # so often he tells his legs how far and where to: to the strip's middle so far ahead of him
OFF_CM, OFF_DEG = 8.0, 8.0  # so far beside the strip, or so differently, leads his way before nobody has seen the floor there
FELL_DEG = 45.0  # tipped further than that he lies, or will
TURNED_DEG, TURNED_S = 30.0, 2.0  # so far off his way, and no nearer to it for so long: something turns him
LOOK_S = 3.5  # so long he waits for his own look at the carpet, which takes 2 s more in the dark
SOON = 5  # times 50 ms, until everybody has heard what that has shown
MOVES = 20  # so many of his last moves he goes through for the one that took him where he stands
JUST_S = 600  # whoever came there longer ago does not know any more what stands behind him
PLACE = "ahead_cm", "left_cm", "turned_deg"
SAME = 2  # cm or degrees: the same place, in the whole numbers that his legs tell
AHEAD, BACK, LEFT, RIGHT = "walk_forward", "walk_backward", "step_left", "step_right"
WAYS = {AHEAD: "ahead", BACK: "back", LEFT: "left", RIGHT: "right"}  # teddyd/leash.py
# steps to where he does not look: so many degrees to his left, where that is, and how many cm his soles reach further there
ASIDE = {BACK: (180.0, "behind", 0.0), LEFT: (90.0, "beside", 5.0), RIGHT: (-90.0, "beside", 5.0)}
FAST = {AHEAD: "walk_fast"}
TURN = "turn_left"  # what `may_go` is asked before a turn, to either side


@dataclass
class Went:
    there: bool = False  # he is where he wanted to be
    walked_cm: float = 0.0
    why: str | None = None  # why he is not
    person: dict | None = None  # what the last look said about them; None = he saw nobody


class Lost(BodyError):
    """He does not find them, or no longer."""


def _blindly(turning: Turning, seen: Callable[[], None], **how) -> Free:
    """Nobody looks at the floor, and he walks on it all the same."""
    return Free()


def come(body: BodyClient, look: Callable[[bytes], object], x: float | None = None,
         may_turn: Callable[[], None] = lambda: None, ahead: Callable[..., Free] = _blindly,
         quick: bool | None = None, walks: dict[str, str] = {}) -> Went:
    """Walk up to somebody, best to one who looks at him, and stop in front of them. look, x, may_turn and quick: see
    `around.face`. ahead says how far the floor in front of him is free and where their feet are (`way.ahead`): he looks
    before he walks, and again on the way. walks: other steps than his usual ones."""
    turning = Turning(body, may_turn, quick)
    return errand(turning, lambda out: up_to_them(turning, look, x, ahead, walks, out), their_face)


def errand(turning: Turning, does: Callable[[Went], None], up: Callable[[Turning], float] = lambda turning: turning.level) -> Went:
    """`does` takes him somewhere. In the end he looks up again, as high as before, or when he is there as `up` says."""
    out, high = Went(), turning.level
    try:
        turning.takes_over()
        turning.rise()
        does(out)
    except Ended as e:
        out.why, out.walked_cm = str(e), turning.walked_cm  # with the walk that this has cut short
        turning.let_go()
        return out
    except BodyError as e:
        out.why = str(e)
    except Exception:  # a fault of the program
        turning.let_go()
        raise
    with suppress(BodyError, Ended):
        high = up(turning) if out.there else max(high, turning.level)
        turning.still_mine()
        if abs(turning.tilt - high) > THERE_DEG:
            turning.body.look(tilt=high)
    return out


def their_face(turning: Turning) -> float:
    """Where he stands in front of somebody he looks up as far as his neck goes: it is far above him. By then he has seen the
    carpet under him, or he would soon look down for that once more."""
    _where(turning.body)
    return turning.body.teddyd.state()["head"]["range_deg"]["tilt"][1]


def up_to_them(turning: Turning, look: Callable[[bytes], object], x: float | None, ahead: Callable[..., Free],
               walks: dict[str, str], out: Went, where: Sequence[float] | None = None) -> None:
    """`come`, until he is there with his feet. BodyError: it does not work. Ended when somebody ended it. where: see `find`."""
    def down() -> None:
        """While a model looks who is there he looks down for the way. When his head is turned aside, perhaps he has to look
        further that way."""
        if abs(turning.pan) <= THERE_DEG:
            turning.straighten(TILT)

    def seek(x: float | None = None, where: Sequence[float] | None = None) -> tuple[float, float]:
        """How many metres away they are, and how many degrees to his left."""
        nonlocal since, came, spot
        since, came, faced = time.monotonic(), 0.0, find(turning, look, x, where, down)
        out.person = faced.person
        if not faced.found:
            raise Lost(faced.why or "I don't see anybody")
        they = _guess(faced.person or {}, out), turning.goal - turning.heading
        spot = spot_from(_now(turning.body).place, they)
        return they

    since = came = 0.0  # when he looked for them, and how far he has walked since
    spot = 0.0, 0.0  # there they were
    them: tuple[float, float] | None = seek(x, where)  # None = he has to look
    far, sure, free = None, False, None  # sure: he has seen their feet
    try:
        for _ in _nearer(lambda: far):
            if turning.fell(since):  # he looks first where they should be, seen from there
                off = towards(_now(turning.body).place, spot)[1]
                them, sure, free = seek(where=turning.all_round(ahead=turning.heading + off)), False, None
            if them is None:
                turning.straighten()
                view = turning.view()
                says = beside(look, _jpeg(view))
                down()
                if not (people := says.result().people):
                    raise Lost("I don't see them any more")
                out.person = min(people, key=lambda p: abs(bearing(p["x"], view)))  # still the same one
                them = _guess(out.person, out), bearing(out.person["x"], view)
            far, off = them
            ends = free is not None and bool(free.what) and free.cm < spare(free) + LEAST_CM  # at what lies at their feet, say
            if (far <= NEAR_M + ABOUT_M or ends and far <= NEAR_M + THICK_CM / 100
                    or free and free.somebody and free.cm <= 100 * NEAR_M):
                if not came:  # else his steps have turned him to them
                    turning.turn_to(turning.heading + off)
                if turning.fell(since):
                    continue
                out.there = True
                return
            if abs(off) > ASIDE_DEG:  # less than that his steps do on the way
                turning.turn_to(goal := turning.heading + off, TILT)
                if turning.fell(since):
                    continue
                them = far, _wrap(goal - turning.heading)
                free = replace(free, feet=None) if _at_his_toes(free) else None  # it lies there still, too near for his eyes
            else:
                turning.straighten(TILT)
            most = math.inf if sure else max(LEAST_CM, 100 * SHARE * (far - NEAR_M))
            floor = Floor(turning, ahead, spot_from(_now(turning.body).place, them), free, NEAR_M, most, not turning.cables)
            went, spot = floor.walk(walks), floor.to
            came, out.walked_cm = came + went, out.walked_cm + went
            free = floor.here()
            sure = free is not None and free.feet is not None
            them = free.feet if sure else towards(floor.stands, floor.to) if floor.rounded else None if went else them
        raise Lost("I walked and walked, and they are still not near")
    finally:
        if sure:
            out.person = (out.person or {}) | {"distance_m": round(them[0], 2)}
            remember(spot)


def _guess(person: dict, out: Went) -> float:
    return person.get("distance_m") or UNKNOWN_M - out.walked_cm / 100


def go_back(body: BodyClient, may_go: Callable[[str], None] = lambda move: None, quick: bool | None = None,
            walks: dict[str, str] = {}, ahead: Callable[..., Free] = _blindly) -> Went:
    """Back to where his cables were laid out or somebody set him down, looking the way he did there. He knows that from
    the carpet he sees (teddyd/place.py), and comes as near as to any spot; where he does not recognize it only from the
    steps and turns he made, so about. When it is close behind him, or he has just come straight from there, he does not
    turn round (`Backwards`), but for a cable that he has stepped over on his way: that he wants to see. quick, walks and, from
    further away, ahead: see `come`."""
    from_afar, there = None, _to(0.0, 0.0, ahead)

    def step(at: dict, turning: Turning, walk: Callable[..., None]) -> bool:
        nonlocal from_afar
        x, y, home = at["ahead_cm"], at["left_cm"], Backwards(turning, at)
        far, turned = math.hypot(x, y), at["turned_deg"] if at["on"] else _wrap(at["turned_deg"])
        behind = x > 0 and abs(y) <= x or far > BEHIND_CM and abs(home.off) < AWRY_DEG
        if from_afar is None:
            from_afar = not at["on"] and (_cable_behind(at) or far > FAR_CM and not (
                behind and far <= CAME_CM and _came_straight(at)))
        if from_afar and not there(at, turning, walk):
            return False
        from_afar = False
        ahead, left = _from_him(at, 0.0, 0.0)
        if far <= SPOT_CM:
            if abs(turned) < turning.near:
                return True
            turning.to(turning.heading - turned)
        elif behind:
            if abs(home.off) < AWRY_DEG:
                walk(BACK, far, home)
            else:
                turning.to(turning.heading + home.off)
        elif abs(turned) >= AWRY_DEG:
            turning.to(turning.heading - turned)
        elif abs(ahead) > CLOSE_CM:
            walk(AHEAD if ahead > 0 else BACK, ahead)
        else:
            walk(LEFT if left > 0 else RIGHT, left)
        return False

    return _on_his_way(body, step, lambda at: math.hypot(at["ahead_cm"], at["left_cm"]) / 100, may_go, quick, walks)


def go_to(body: BodyClient, ahead_m: float, left_m: float, ahead: Callable[..., Free] = _blindly,
          quick: bool | None = None, walks: dict[str, str] = {}) -> Went:
    """To a spot on the floor, so far ahead of his place and to the left of it, as `now().place` and his maps count. He turns
    to it and walks; what is close beside or behind him, or where his cables let him turn no further, he reaches with side
    steps or backwards. ahead, quick and walks: see `come`."""
    def far(at: dict) -> float:
        return math.hypot(ahead_m - at["ahead_cm"] / 100, left_m - at["left_cm"] / 100)

    return _on_his_way(body, _to(ahead_m, left_m, ahead), far, quick=quick, walks=walks)


def _to(ahead_m: float, left_m: float, ahead: Callable[..., Free]) -> Callable[[dict, Turning, Callable[..., None]], bool]:
    """The `step` of `_on_his_way` that takes him to this spot."""
    free: Free | None = None

    def step(at: dict, turning: Turning, walk: Callable[..., None]) -> bool:
        nonlocal free
        x, y = 100 * ahead_m - at["ahead_cm"], 100 * left_m - at["left_cm"]
        if (far := math.hypot(x, y)) <= SPOT_CM:
            return True
        front, left = _from_him(at, 100 * ahead_m, 100 * left_m)
        if far <= BEHIND_CM and abs(left) > abs(front):
            free = None
            walk(LEFT if left > 0 else RIGHT, left)
            return False
        faces, on = math.degrees(math.atan2(y, x)), at["on"]
        turns = [deg - at["turned_deg"] for deg in (faces, _wrap(faces + 180))]  # until it is in front of him, or behind him
        if not on:  # else his cables are wound up one way, and he has to unwind them
            turns = [_wrap(turn) for turn in turns]
        backwards = on and abs(faces) > CABLE_DEG or far <= BEHIND_CM and abs(turns[1]) < abs(turns[0])
        if abs(turn := turns[backwards]) >= max(turning.near, math.degrees(math.asin(SPOT_CM / far))):
            free = None
            turning.to(turning.heading + turn)
        elif backwards:
            walk(BACK, far)
        else:
            floor = Floor(turning, ahead, (ahead_m, left_m), free, rounds=not on)
            walk(AHEAD, far, floor)
            free = floor.here()
        return False

    return step


def _from_him(at: dict, ahead_cm: float, left_cm: float) -> tuple[float, float]:
    """So many cm ahead of him and to his left is this spot, which is so far ahead of his place and to the left of it."""
    x, y, a = ahead_cm - at["ahead_cm"], left_cm - at["left_cm"], math.radians(at["turned_deg"])
    return x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)


def _wrap(deg: float) -> float:
    return (deg + 180) % 360 - 180


def _clip(x: float, limit: float) -> float:
    return max(-limit, min(limit, x))


def _nearer(far: Callable[[], float | None]) -> Iterator[None]:
    """One turn or walk after the other, as long as they take him nearer. far: how many metres he still has to go."""
    nearest, tries = math.inf, 0
    while tries < TRIES:
        yield
        tries += 1
        if (left := far()) is not None and left < nearest - NEARER_M:
            nearest, tries = left, 0


def _on_his_way(body: BodyClient, step: Callable[[dict, Turning, Callable[..., None]], bool], far: Callable[[dict], float],
                may_go: Callable[[str], None] = lambda move: None, quick: bool | None = None,
                walks: dict[str, str] = {}) -> Went:
    """One turn or walk after the other, each by where he is by then, until `step` says that he is there. far: how many
    metres it still is from where he is."""
    turning = Turning(body, lambda: may_go(TURN), quick)

    def goes(out: Went) -> None:
        def walk(move: str, cm: float, floor: Floor | None = None) -> None:
            may_go(move)
            out.walked_cm += floor.walk(walks) if floor else (
                _walk(turning, move, abs(cm), walks=walks or (FAST if quick else {})))

        if turning.tilt > HIGH_DEG:  # who looks somebody in the face sees no carpet
            with suppress(BodyError):
                turning.glance(tilt=LOW_DEG)
        at: dict = {}
        for _ in _nearer(lambda: far(at)):
            if step(at := _where(body), turning, walk):
                out.there = True
                return
        raise BodyError("I walked and walked, and I am still not there")

    return errand(turning, goes)


def _where(body: BodyClient) -> dict:
    """What he reckons, once he has looked at the carpet after his last step: that takes him half a second by day."""
    until = time.monotonic() + LOOK_S
    while (at := body.teddyd.state()["tether"]).get("looking") and time.monotonic() < until:
        time.sleep(0.05)
    return at


def standing_at(body: BodyClient) -> tuple[float, float, float] | None:
    """Where he stands by the carpet that he sees, once he has looked at it after his last steps: cm ahead of his place, cm to
    the left of it, and degrees to the left. None: he does not recognize it, or somebody has given him another place since."""
    at = _where(body)
    went = [ev.data["job"] for ev in bus.recent("moved", n=MOVES) if _took_him(ev.data)]
    for _ in range(SOON if went else 0):
        seen = bus.recent("placed", n=1)
        if seen and seen[0].data["job"] >= went[-1]:
            there = tuple(seen[0].data[k] for k in PLACE)
            return there if max(abs(at[k] - there[n]) for n, k in enumerate(PLACE)) < SAME else None
        time.sleep(0.05)
    return None


def _came_straight(at: dict) -> bool:
    """He has just come here straight from his place, so nothing stands in between."""
    here = at["ahead_cm"], at["left_cm"]
    (x, y), turned = here, at["turned_deg"]
    for moved in (ev.data for ev in reversed(bus.recent("moved", n=MOVES, max_age_s=JUST_S))):
        if not _took_him(moved):
            continue
        (ahead, left), turn = moved.get("went_cm") or (0.0, 0.0), moved.get("turn_deg") or 0.0
        if moved.get("recoveries") or abs(turn) >= AWRY_DEG and max(abs(ahead), abs(left)) > BEHIND_CM:  # a fall, or a curve
            return False
        turned -= turn  # so he stood before that
        a = math.radians(turned)
        x, y = x - ahead * math.cos(a) + left * math.sin(a), y - ahead * math.sin(a) - left * math.cos(a)
        if math.hypot(x, y) <= BEHIND_CM:
            return True
        if abs(x * here[1] - y * here[0]) > OFF_CM * math.hypot(*here):
            return False
    return False


def _cable_behind(at: dict) -> bool:
    """One that he was to step over lies between him and his place."""
    x, y = at["ahead_cm"] / 100, at["left_cm"] / 100
    last, there = kept(_last(), {}), (x, y, math.degrees(math.atan2(-y, -x)))
    return any(_ends(it, there) < 100 * math.hypot(x, y) for it in last.get("over", ())) and not _elsewhere(last)


def _took_him(moved: dict) -> bool:
    """He stands elsewhere since. After a wave, or when he only bent his knees, he does not look at the carpet again."""
    return bool(moved.get("recoveries")) or abs(moved.get("turn_deg") or 0) >= 2 or max(map(abs, moved.get("went_cm") or [0])) >= 1


class Look:
    """A look at the floor in front of him, `ahead` of `come`. It is made as soon as he has the picture. Until somebody has
    read it, which `free` waits for, he may move. passing: it is made while he walks, and nobody waits for the picture."""

    def __init__(self, ahead: Callable[..., Free], turning: Turning, to: tuple[float, float], passing: bool = False) -> None:
        self.passing, self._to, seen = passing, to, Event()
        self._says: Future[Free] = beside(ahead, turning, seen=seen.set, to=to, passing=passing)
        self._says.add_done_callback(lambda _: seen.set())  # also when he sees nothing
        if not passing:
            seen.wait()
        self.at = _now(turning.body).place

    def wait(self, s: float) -> None:
        """Until somebody has read it, but no longer than so many seconds."""
        wait([self._says], max(0.0, s))

    def done(self) -> bool:
        return self._says.done()

    def free(self) -> Free:
        free = self._says.result()  # whoever has not looked himself does not know where he stood
        return free if free.at else replace(free, at=self.at, off=_clip(towards(self.at, self._to)[1], ASIDE_DEG))


class Floor:
    """What he walks on to a spot: the strip of floor that was read off his last picture. It tells his legs where the strip
    leads and how far, takes the next picture in time, and stops him where nobody has seen yet whether the floor is free.

    to: metres as `now().place` counts. free: what he knows of the floor from where he stands. near_m: somebody stands there,
    he stops so far in front of them, and goes to where he sees their feet. most_cm: no further than that before he does.
    rounds: what stands in his way he walks round."""

    def __init__(self, turning: Turning, ahead: Callable[..., Free], to: tuple[float, float], free: Free | None = None,
                 near_m: float = 0.0, most_cm: float = math.inf, rounds: bool = False) -> None:
        self.turning, self.ahead, self.to, self.near_m, self.most_cm = turning, ahead, to, near_m, most_cm
        self.rounds, self.rounded = rounds, False  # he has walked round something, and stands elsewhere now
        self.move, self.stands = AHEAD, _now(turning.body).place
        self.look: Look | None = None  # one that nobody has read yet
        self.sees = self.fell = False  # their feet; he has tipped over on the way
        self.missed, self.lost, self.told = 0, 0, 0.0  # looks in a row that showed nothing, no feet; when he told his legs
        self.step = math.inf, (math.inf, math.inf)  # when and where he had come a step further
        self.wrong: Exception | None = None  # why he does not see the floor
        off, warned = towards(self.stands, to)[1], False
        known = free if free and (_at_his_toes(free) or abs(off - free.off) <= OFF_DEG) else None
        rounding, backs = bool(turning.past), 0  # turned beside what he walks round he may have it right at his toes now
        if rounds and rounding and not known:
            with suppress(BodyError):
                off = self._back(NEAR_BLIND_CM)
        while not known and (lies := _hidden(self.stands, off)):  # from a step further back he sees whether it is still there
            try:
                if (backs := backs + 1) > TRIES_BACK or (far := NEAR_BLIND_CM + STOPS_CM - lies.cm) > _behind(self.stands):
                    raise BodyError("I can't go back")
                off = self._back(far)
            except BodyError:
                known = lies
        if not known or not known.what and known.cm - max([0.0, *(ends for _, ends, _ in known.over)]) < AGAIN_CM:
            first = not known and (rounding or _first_his_toes(self.stands, off))
            toes = Look(partial(ahead, near=True), turning, to) if first else None
            self.look = Look(ahead, turning, to)
            self.stands = self.look.at
            begins = 0 if rounding else UNREAD_CM  # there he does not walk before he sees
            known = Free(max(begins + SPARE_CM, known.cm if known else 0.0), off=_clip(off, ASIDE_DEG),
                         over=known.over if known else ())
            with suppress(BodyError):  # he can't make it out: then he begins as ever
                known = toes.free() if toes else known
            warned = toes is not None and not known.what and kept(_last(), {}).get("drop", False)
        self.began = self.stands[:2]
        self._knows(replace(known, at=self.stands))
        if warned:  # he has seen an edge there. One look may miss it, so two have to say that there is none
            self._take()

    def _back(self, cm: float) -> float:
        """So far back. Says how many degrees to his left the spot is from there."""
        _walk(self.turning, BACK, cm)
        self.stands = _now(self.turning.body).place
        return towards(self.stands, self.to)[1]

    def walk(self, walks: dict[str, str]) -> float:
        """As far as he may. Says how many cm that was, as his legs tell."""
        body, went, more = self.turning.body, 0.0, further(self.turning.body, AHEAD)
        for self.move in walks.get(AHEAD, AHEAD), AHEAD:  # his usual steps, where there is no room for one of the others
            each = self.turning.per_count.setdefault(self.move, 100 * measured(self.move))
            if more + each <= (left := self._left(self.stands)):
                break
        if self.look:  # he begins so late that somebody has read it before he would have to stop again
            self.look.wait(READ_S - SWAYS_S - (not self.turning.bent) * BENDS_S - STEP_S * (left - STOPS_CM - more) / each)
        if left >= LEAST_CM:
            went = _steps(self.turning, self.move, max(1, min(FAR, math.ceil((left - more) / each))), more, self)
            self.stands = _now(body).place  # as he counted: he has not looked at the carpet yet
        if self.look and self._way(self.stands) >= LEAST_CM:
            self._take()
        if self.rounds and went > ROUND_CM:
            self.turning.past.clear()  # what he walked round lies behind him
        if self._way(self.stands) >= LEAST_CM > self._floor(self.stands) and not self.wrong and not self.fell:
            if self._blocks(self.stands):
                return went + self._round(walks, went)
            if not went:
                self.wrong = BodyError(f"{self.free.what or 'something'} is right in front of me")
        return went

    def _round(self, walks: dict[str, str], came: float) -> float:
        """What is in his way he leaves behind him, on the side where he sees free floor. Then he stands there, turned aside.
        came: so many cm he has walked up to it. Says how far he walked."""
        turning, back, what = self.turning, 0.0, self.free.what
        came = min(came, _behind(self.stands))
        try:
            if len(turning.past) >= PASSES:
                raise BodyError(f"{what} is in my way, and I don't get past it")
            if not turning.past:  # for some 15 s he looks about him and turns aside: whoever waits for him may want to know why
                bus.publish("blocked", {"what": what})
            if (cm := self.free.cm - self._gone(self.stands)[0]) < CLOSER_CM and came >= LEAST_CM:
                back = _walk(turning, BACK, min(came, ROUND_CM - cm))
                cm = self.free.cm - self._gone(_now(turning.body).place)[0]
            free = past(turning, what, cm, self.to, turning.past[-1] if turning.past else 0, "the floor")
            turning.to(turning.heading + free.off)
        except BodyError as e:
            self.wrong = e
            return back
        aside = free.off - towards(free.at, self.to)[1]
        far = min(free.cm - SPARE_CM if free.what else LEG_CM,
                  (cm + 100 * TOES + PAST_CM) / max(0.1, math.cos(math.radians(aside))))
        leg = Floor(turning, partial(self.ahead, half=HALF + MORE), spot_from(free.at, (far / 100, free.off)))  # as wide as that
        went = leg.walk(walks)
        self.rounded, self.stands, side = True, leg.stands, 1 if aside > 0 else -1
        turning.past.append(side if went >= LEAST_CM else -side)  # no way after all: then on the other one
        return back + went

    def here(self) -> Free | None:
        """What he knows of the floor from where he stands now. None after a fall, and when he has walked round something.
        BodyError: he does not see it, or something is right in front of him."""
        if self.wrong:
            raise self.wrong
        if self.fell or self.rounded:
            return None
        gone, aside = self._gone(self.stands)
        return replace(self.free, cm=0.0 if abs(aside) > OFF_CM else self.free.cm - gone, at=None, over=self._over(gone),
                       off=_wrap(self.free.at[2] + self.free.off - self.stands[2]),
                       feet=towards(self.stands, self.to) if self.sees and not self.lost else None)

    def __call__(self, now: BodyState, job: int) -> bool:
        """On the way, all the time: whether he has come as far as he may."""
        self.fell = self.fell or now.tilt > FELL_DEG
        if self.look and self.look.done():
            self._take()
        place, each = now.place, self.turning.per_count[self.move]
        left, (_, aside), t = self._left(place), self._gone(place), time.monotonic()
        if math.dist(place[:2], self.step[1]) > ABOUT_M:
            self.step = t, place[:2]
        if (self.fell or self.wrong or self.lost >= MISSED or left <= STOPS_CM or abs(aside) > OFF_CM
                or t > self.step[0] + STUCK_S or self.near_m and self._leads(place) > ASIDE_DEG):
            return True
        self._looks_again(place)
        if t >= self.told + TELL_S:
            self.told = t
            strip = self.free.at[2] + self.free.off - math.degrees(math.atan2(aside / 100, CARROT_M))
            to, steps = now.heading + _wrap(strip - place[2]), min(FAR, math.ceil(left / each))
            with suppress(BodyError):  # he does not walk yet, or puts his feet down already
                self.turning.body.steer(to, steps, job, looks=False)
        return False

    def _looks_again(self, place: tuple) -> None:
        """In time before he is at the end of what he sees, and nearer to what may move, or what he saw from afar."""
        each, gone = self.turning.per_count[self.move], self._gone(place)[0]
        ends = not self.free.what and self._floor(place) < min((READ_S + EARLY_S) / STEP_S * each, self._way(place))
        nearer = gone > FOLLOW_CM and (self.near_m or self.free.what or self.free.over) and not self._blocks(place)
        # whether there is room for his feet behind what he steps over he wants to know before he is there
        needs = max([0.0, *(ends + OVER_CM + SPARE_CM for _, ends, _ in self.free.over)])
        hidden = not self.free.what and self.free.cm < needs <= gone + LINES[-1]
        if self.look is None and self.missed < MISSED and (ends or nearer or hidden):
            self.look = Look(self.ahead, self.turning, self.to, passing=True)

    def _take(self) -> None:
        """Somebody has read his last picture."""
        look, self.look = self.look, None
        try:
            free = look.free()
        except (BodyError, Ended) as e:
            self.missed += 1
            self.wrong = None if look.passing else e
            return
        if free.cm == math.inf:  # nobody sees how far it is
            free = replace(free, cm=MOST * self.turning.per_count[self.move] + SPARE_CM)
        gone = self._gone(free.at)[0]
        if self.free.what and (cm := self.free.cm - gone) < min(free.cm, BLIND_CM + BLURS_CM):  # there still, near his toes
            free = replace(free, cm=cm, what=self.free.what, somebody=self.free.somebody, drop=self.free.drop)
        crosses, self.missed = self._over(gone), 0
        free = replace(free, over=(*(one for one in crosses if one[0] < BLIND_CM), *free.over))
        if self.near_m and free.feet:
            self.to, self.lost = spot_from(free.at, free.feet), 0
            if not self.sees:
                self.sees, self.most_cm = True, 100 * AFTER * math.dist(self.to, self.began)
        elif self.sees:
            self.lost += 1
        self._knows(free, crosses)
        _keeps(self.free)

    def _knows(self, free: Free, crosses: Sequence[tuple[float, float, str]] = ()) -> None:
        """That is the floor before him. What he may step over ends it all the same when there is no room for his feet behind it,
        or when he does not want to go so far. crosses: what he was to step over until now. Is he too near to stop before it by
        now he goes on, whatever this picture says."""
        self.free, over, at = replace(free, over=()), [], free.at or self.stands
        if not free.over:
            return
        way, room = self._way(at) + NEARER_CM * bool(self.near_m), self._floor(at) if free.what else math.inf
        come = self._gone(_now(self.turning.body).place)[0]
        for begins, ends, what in sorted(free.over):
            if begins >= free.cm:
                break
            along = ends - begins > ALONG_CM
            if over and begins - SPARE_CM < over[-1][1] + OVER_CM:  # nor is there room for them between the two
                first = over.pop()
                begins, ends, what = first[0], max(first[1], ends), first[2]
            late = begins - come < SPARE_CM + CLOSE_CM and any(
                a - SPARE_CM < ends and begins < b + SPARE_CM for a, b, _ in crosses)
            if not late and (along or ends + OVER_CM > min(way, room)):
                self.free = (replace(self.free, cm=begins, what=what, somebody=False, drop=False) if along or way < room else
                             replace(self.free, cm=begins, what=f"{what} with {free.what} behind it", somebody=False))
                break
            over.append((begins, ends, what))
        self.free.over = tuple(over)

    def _over(self, gone: float) -> tuple[tuple[float, float, str], ...]:
        """What he steps over, as it lies before his toes when he has come so many cm along the strip. Not what he has left
        behind him."""
        return tuple((begins - gone, ends - gone, what) for begins, ends, what in self.free.over if ends - gone > -OVER_CM)

    def _gone(self, place: tuple) -> tuple[float, float]:
        """So many cm he has come along the strip since he saw it, and so many he is to the left of its middle."""
        x, y, a = place[0] - self.free.at[0], place[1] - self.free.at[1], math.radians(self.free.at[2] + self.free.off)
        return 100 * (x * math.cos(a) + y * math.sin(a)), 100 * (y * math.cos(a) - x * math.sin(a))

    def _leads(self, place: tuple) -> float:
        """So many degrees off the strip leads the way from there."""
        return abs(_wrap(place[2] + towards(place, self.to)[1] - self.free.at[2] - self.free.off))

    def _way(self, place: tuple) -> float:
        """So many cm it is still to where he wants to be."""
        far = 100 * towards(place, self.to)[0]
        return far - 100 * self.near_m if self.near_m else far * math.cos(math.radians(self._leads(place)))

    def _floor(self, place: tuple, rounds: bool = True) -> float:
        """So many cm the floor is free, with some to spare. rounds: with enough to see the way past what he walks round."""
        near = 100 * (self.near_m - ABOUT_M) if self.near_m and self.free.somebody and not self.free.feet else 0.0
        return self.free.cm - max(spare(self.free), near, ROUND_CM * (rounds and self._blocks(place))) - self._gone(place)[0]

    def _blocks(self, place: tuple) -> bool:
        """Something that he may walk round is between him and where he wants to be. No way leads round an edge."""
        return (self.rounds and bool(self.free.what) and not self.free.drop and not (self.near_m and self.free.somebody)
                and self._way(place) > self.free.cm - self._gone(place)[0] + THICK_CM)

    def _left(self, place: tuple) -> float:
        left = min(self._way(place), self._floor(place), self.most_cm - 100 * math.dist(place[:2], self.began))
        room = self._floor(place, rounds=False)
        for begins, ends, _ in self._over(self._gone(place)[0]):
            if begins > 0 and self.move != AHEAD:  # other steps end before it: on a cable they throw him more often
                left = min(left, begins - SPARE_CM)
            elif begins - SPARE_CM < left < (behind := ends + OVER_CM):  # he does not stop with a foot on it
                left = behind if behind <= room else room if begins < SPARE_CM else begins - SPARE_CM
        return left


class Told(Floor):
    """The same where somebody has told him how many steps to take, straight ahead of where he stands. He takes them also
    where nobody sees whether the floor is free, and only what he has seen in his way stops him. On the way they may send him
    further or in another direction (`BodyClient.steer`), and he looks where he goes now.

    before, heading: he walks already, so many steps until now, and in this direction, in the degrees of `now().heading`."""

    def __init__(self, turning: Turning, ahead: Callable[..., Free], move: str, count: int, before: int = 0,
                 heading: float | None = None) -> None:
        now = _now(turning.body)
        super().__init__(turning, ahead, spot_from(now.place, (AFAR_M, 0.0)), Free(AGAIN_CM))
        if heading is not None:
            self.to = _afar(now, heading)
        self.move, self.goes = move, count * turning.per_count.setdefault(move, 100 * measured(move))
        self.before = before
        self.least, self.off = math.inf, (0.0, 0.0)  # degrees off his way: at best, and when he last came nearer to it
        self.turned = False
        self.known: tuple | None = None  # how many steps, and in which direction, as he was told last
        self.heard = self.tries = 0.0  # when he asked for that; from when on he looks again after he saw nothing

    def __call__(self, now: BodyState, job: int) -> bool:
        if (t := time.monotonic()) >= self.heard + TELL_S:
            self.heard = t
            self._hears(now, self.turning.body.teddyd.call("job", id=job)["job"])
        if self.look and self.look.done():
            self._take()
        self._looks_again(now.place)
        self.turned = self._is_turned(now)
        half = self.turning.per_count[self.move] / 2  # of a step he still takes, whenever he is told to stop
        return self.turned or bool(self.free.what) and self._floor(now.place) <= half

    @property
    def why(self) -> str:
        return "Something at my feet turned me round." if self.turned else f"I stopped in front of {self.free.what}."

    def _is_turned(self, now: BodyState) -> bool:
        """Something at his feet turns him off his way, a cable perhaps, however he steers against it. Turned by a push he
        comes back to it by himself."""
        off, t = abs(towards(now.place, self.to)[1]), time.monotonic()
        self.least = min(self.least, off)
        astray = self.least + TURNED_DEG
        if off <= astray or self.off[1] <= astray or off < self.off[1] - THERE_DEG or now.tilt > FELL_DEG:
            self.off = t, off
        return t > self.off[0] + TURNED_S

    def _hears(self, now: BodyState, job: dict) -> None:
        was, self.known = self.known, (job["count"], (job.get("params") or {}).get("heading"))
        if was is None:
            return  # what he had been told before this walk began, or before he fell
        (count, heading), each = self.known, self.turning.per_count[self.move]
        if count != was[0]:
            self.goes = (count - self.before) * each
        if heading != was[1]:
            self.to, self.least = _afar(now, heading), math.inf
            self.look = self.look if self._leads(now.place) <= OFF_DEG else None

    def _looks_again(self, place: tuple) -> None:
        if self.look is None and self._leads(place) > OFF_DEG:  # in a curve: nobody has seen the floor there
            self.free = Free(AGAIN_CM, at=place, off=_clip(off := towards(place, self.to)[1], ASIDE_DEG))
            if abs(off) > ASIDE_DEG:
                return  # so far aside he does not see: when he has come round
        if time.monotonic() >= self.tries:
            super()._looks_again(place)

    def _take(self) -> None:
        super()._take()
        if self.missed:  # he goes on all the same, and looks again with the next step
            self.missed, self.tries = 0, time.monotonic() + STEP_S

    def _way(self, place: tuple) -> float:
        return self.goes - 100 * math.dist(place[:2], self.began)


class Backwards:
    """Backwards to his place without a stop, as far as his legs say that it is by then. Where it lies nearly straight behind
    him, seen from how he looks there, he goes in a curve that ends like that; else straight, and turns when he is there. He
    does not look where he goes.

    at: where he is now, as the daemon's `tether` has it. off: so many degrees he has to turn for it before he walks."""

    def __init__(self, turning: Turning, at: dict) -> None:
        self.turning, self.move, self.each, self.told = turning, BACK, 0.0, 0.0
        x, y = at["ahead_cm"], at["left_cm"]
        self.ends = 0.0 if abs(y) <= min(x, BESIDE_CM) else math.degrees(math.atan2(y, x))  # so he faces when he is there
        off = self._aim(x, y)[1] - at["turned_deg"]
        self.off = off if at["on"] else _wrap(off)  # his cables are wound up one way
        self.step = math.inf, math.inf  # when he had come a step further, and how many cm were left then

    def walk(self, walks: dict[str, str]) -> float:
        """Until he is there. Says how many cm that was, as his legs tell."""
        place, more = _now(self.turning.body).place, further(self.turning.body, BACK)
        far = 100 * math.hypot(*place[:2])
        for self.move in walks.get(BACK, BACK), BACK:  # his usual steps, where there is no room for one of the others
            self.each = self.turning.per_count.setdefault(self.move, 100 * measured(self.move))
            if more + self.each <= far:
                break
        return _steps(self.turning, self.move, max(1, min(FAR, math.ceil((far - more) / self.each))), more, self)

    def __call__(self, now: BodyState, job: int) -> bool:
        x, y, turned = 100 * now.place[0], 100 * now.place[1], now.place[2]
        (left, aim), t = self._aim(x, y), time.monotonic()
        if left < self.step[1] - 100 * ABOUT_M:
            self.step = t, left
        if now.tilt > FELL_DEG or left <= BACKS_CM or t > self.step[0] + STUCK_S:
            return True
        if t >= self.told + TELL_S:
            self.told = t
            with suppress(BodyError):  # he does not walk yet, or puts his feet down already
                self.turning.body.steer(now.heading + _wrap(aim - turned), min(FAR, math.ceil(math.hypot(x, y) / self.each)),
                                        job, looks=False)
        return False

    def _aim(self, x: float, y: float) -> tuple[float, float]:
        """From there: so many cm it is still along the line that he comes in on, and so many degrees to the left he has to
        face, so that he comes back onto it."""
        a = math.radians(self.ends)
        left, beside = x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)
        return left, self.ends + math.degrees(math.atan2(beside, max(BENDS_CM, left / 2)))


def by_sight(move: str) -> bool:
    """Steps ahead for which he looks where he goes: so slow that somebody has read his picture before he is there."""
    path = usual.file(move)
    return path is not None and kept(path, {}).get("gait") == AHEAD


def along(body: BodyClient, begin: Callable[[], dict], move: str, ahead: Callable[..., Free], left: int = 0
          ) -> tuple[dict, Thread]:
    """Somebody has told him to take so many steps ahead, and he looks where he goes. begin: he begins, with his head down
    (`TILT`), and this is the job. A thread watches the floor then, and what he sees in his way ends the job. Answers the
    job and the thread, which is over when the job is. left: he walks already and has so many steps before him. Then his
    head goes down now, and the job also says in which "heading" he goes."""
    events, until = bus.subscribe("moving", "moved"), time.monotonic() + LONGEST_S

    def watch(job: int, floor: Told | None = None) -> None:
        with events, suppress(BodyError):  # his body does not answer any more
            turning = Turning(body)
            if left:
                floor = Told(turning, ahead, move, left, begun["count"] - left, begun["heading"])
            while (now := _now(body)).job <= job and time.monotonic() < until:
                if (ev := events.get(TICK_S)) is None:
                    if floor and floor(now, job):
                        why, floor = floor.why, None
                        with suppress(BodyError):  # he is about to stop as it is
                            body.steer(job=job, why=why)
                elif ev.data.get("job") == job:
                    if ev.topic == "moved":
                        break
                    # his steps, or the way up from the floor, a turn back to where he was going and then the rest of them
                    floor = Told(turning, ahead, move, ev.data["count"]) if ev.data.get("gait") == AHEAD else None

    try:
        begun = begin()
    except BaseException:
        events.close()
        raise
    watcher = Thread(target=watch, args=(begun["id"],), name="floor", daemon=True)
    watcher.start()
    return begun, watcher


def _afar(now: BodyState, heading: float) -> tuple[float, float]:
    """The spot that he goes to when he is only told in which direction."""
    return spot_from(now.place, (AFAR_M, _wrap(heading - now.heading)))


def _last() -> Path:
    """{"mono": when somebody has last read his picture of the floor; "what" ended the strip on it, "" = nothing; "drop"; "ends":
    [x, y, deg] where that was, as `now().place` counts, and which way the strip led; "over": in the same words where the cables
    lie that he was to step over}."""
    return run_dir() / "floor.json"


def _keeps(free: Free) -> None:
    if not (at := free.at):
        return

    def lies(cm: float, what: str, drop: bool = False) -> dict:
        ends = (*spot_from(at, (cm / 100 + TOES, free.off)), at[2] + free.off)
        return {"what": what, "drop": drop, "ends": [round(x, 3) for x in ends]}

    last = kept(_last(), {})
    over = [it for it in last.get("over", ()) if not _elsewhere(last) and not 0 < _ends(it, at, free.off) < free.cm]
    over += [lies(cm, what) for begins, ends, what in free.over for cm in {round(begins), round(ends)} if cm > 0]
    jot(_last(), {"mono": time.monotonic(), **lies(free.cm, free.what, free.drop), "over": over})


def _remembers() -> list[dict]:
    """What ended the last strip of floor that he has seen, and what he was to step over."""
    last = kept(_last(), {})
    return [last, *last.get("over", ())]


def _first_his_toes(at: tuple, off: float) -> bool:
    """Before he walks that way, so many degrees to his left, he has to look where his usual look does not reach: what he
    stopped before the last time lies there, or somebody has set him down since, perhaps on a table, or he has fallen and got
    up again, perhaps over something that is still there."""
    return _elsewhere(kept(_last(), {})) or any(
        _ends(it, at, off) < (UNREAD_CM + EDGE_CM if it.get("drop") else BLIND_CM + STOPS_CM) for it in _remembers())


def _hidden(at: tuple, off: float) -> Free | None:
    """What he stopped before the last time, when it lies so near on that way now that his own chest hides it."""
    for it in _remembers():
        if -STOPS_CM < (cm := _ends(it, at, off)) < NEAR_BLIND_CM and not _elsewhere(kept(_last(), {})):
            return Free(cm, it["what"], off=off, drop=it["drop"])
    return None


def _behind(at: tuple) -> float:
    """So many cm he may step back: not onto a cable that he has stepped over."""
    return min(_ends(it, at, 180.0) for it in _remembers()) - SPARE_CM


def _elsewhere(last: dict) -> bool:
    """He was set down or has fallen since, and does not know any more where that lies."""
    return bool(bus.recent("felt.set_down", "recovered", n=1, max_age_s=time.monotonic() - last.get("mono", 0.0)))


def _ends(last: dict, at: tuple, off: float = 0.0) -> float:
    """So many cm before his toes lies what he saw last, when he walks so many degrees to his left. inf: nothing does."""
    if not last.get("what"):
        return math.inf
    *spot, led = last["ends"]
    far, side = towards(at, spot)
    if last["drop"]:  # the edge goes on to both sides
        if (meets := math.cos(math.radians(at[2] + off - led))) < EDGE_MEETS:
            return math.inf
        return 100 * (far * math.cos(math.radians(at[2] + side - led)) / meets - TOES)
    aside = math.radians(side - off)
    return 100 * (far * math.cos(aside) - TOES) if math.cos(aside) > 0 and far * abs(math.sin(aside)) < 2 * HALF else math.inf


def mind_the_way(body: BodyClient, move: str, count: int, ahead: Callable[..., Free], over: bool = False) -> None:
    """Somebody has told him to take so many steps, and he remembers that something lies there, or that the floor ends there.
    Ahead he looks once more. BodyError: it is there still, or he has been asked for something else by now, or it lies behind
    or beside him, where he does not look. Before more steps than he takes blindly only what lies too near for his look on the
    way counts. over: only where the floor ends."""
    path, place, last = usual.file(move), _now(body).place, kept(_last(), {})
    edge, gait = last.get("drop", False), path and kept(path, {}).get("gait")
    if gait in ASIDE and not _elsewhere(last):
        off, where, more = ASIDE[gait]
        goes = count * 100 * measured(move) + further(body, gait) + more
        for it in _remembers():
            if (it.get("drop") or not over) and _ends(it, place, off) < goes + (EDGE_CM if it.get("drop") else SPARE_CM):
                raise BodyError(f"{it['what']} is right {where} me")
    if gait not in (AHEAD, *FAST.values()) or not edge and (over or _elsewhere(last)):
        return
    looks = count > BLINDLY and by_sight(move) and not edge
    goes = BLIND_CM if looks else count * 100 * measured(move) + further(body, AHEAD)
    lies = min([math.inf, *(_ends(it, place) for it in _remembers() if it.get("drop") or not over)])
    if lies >= goes + (EDGE_CM if edge else SPARE_CM):
        return
    turning = Turning(body)
    try:
        turning.takes_over()  # what he was doing for somebody until now is over
        floor = Floor(turning, ahead, spot_from(place, (AFAR_M, 0.0)))
        if floor.look and not floor.free.what:
            floor._take()
        turning.still_mine()
    except Ended as e:
        raise BodyError(str(e)) from e
    except BodyError:
        if edge:
            raise
        return  # he can't look, and takes them all the same
    finally:
        turning.let_go()
    if floor.wrong and edge:
        raise floor.wrong
    if floor.free.what and floor._floor(floor.stands) < goes:
        raise BodyError(f"{floor.free.what} is right in front of me")


def spare(free: Free) -> int:
    """So many cm he keeps away from what ends the floor there."""
    return EDGE_CM if free.drop else SPARE_CM


def _at_his_toes(free: Free | None) -> bool:
    """Something lies so near before him that he does not see it any more."""
    return free is not None and bool(free.what) and free.cm < BLIND_CM


def further(body: BodyClient, move: str) -> float:
    """So many cm each walk that way takes him further than its steps, or less far: his carpet has taught him that."""
    return body.teddyd.state().get("tether", {}).get("further_cm", {}).get(WAYS[move], 0.0)


def _walk(turning: Turning, move: str, cm: float, free: Free | None = None, walks: dict[str, str] = {}) -> float:
    """So far at once, or as far as the floor is free and his cable lets him. Says how far that was, as his legs tell."""
    usual, more = move, further(turning.body, move)
    for move in (walks.get(usual, usual), usual):  # his usual steps, where there is no room for one of the others
        each = turning.per_count.setdefault(move, 100 * measured(move))
        room = free.cm - max(spare(free), FAST_SPARE_CM * (move in FAST.values())) if free else math.inf
        if more + each <= min(cm, room):
            break
    count = max(1, min(MOST, round((cm - more) / each)))
    if room < math.inf and (count := min(count, int((room - more) / each))) < 1:
        raise BodyError(f"{free.what or 'something'} is right in front of me")
    return _steps(turning, move, count, more)


def _steps(turning: Turning, move: str, count: int, more: float,
           enough: Callable[[BodyState, int], bool] | None = None) -> float:
    """So many of them, or as many as his cable lets him. more: see `further`. enough: see `Turning.act`."""
    while True:
        try:
            went = math.hypot(*(job := turning.act(move, count, enough=enough))["went_cm"])
            if enough is None and (each := (went - more) / count) > 1:
                turning.per_count[move] = each
            if move not in (AHEAD, BACK, LEFT, RIGHT) and falls(job):
                turning.per_count[move] = math.inf  # the rest of the way as always
            return went
        except BodyError:
            if count == 1:
                raise
            count -= 1
