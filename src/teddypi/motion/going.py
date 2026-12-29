"""He goes somewhere with his everyday steps: to somebody, to a spot on the floor, or back to his place.

    from teddypi.motion.going import come, go_back
    come(BodyClient(), look)     # "come here": he turns to whoever is there, walks up and stops in front of them
    go_back(BodyClient())        # "go back to your place": where his cables are laid out, looking the way he did there
    go_to(BodyClient(), 0.3, -0.1)  # 30 cm ahead of that place and 10 cm to the right of it, as `now().place` counts

After every few steps he looks again, or reckons where he is by now: people move, and steps come out a little different
every time. How long they are on this floor his legs tell him, and that is how he counts the next ones. Before he walks up
to somebody he looks at the floor between them (motion/way.py), and he goes no further than it is free. In the same picture
he sees their feet, and with those in his eyes he need not raise his head until he is there. His cable, the stop and his
balance watch over each step, as always. Whoever sends him somewhere else meanwhile ends it.

"Walk to me with long strides": walks={"walk_forward": "walk_forward_140"} are the steps that he takes instead of his usual
ones (`BodyClient.vary` makes them). Where the way is too short for one of them he takes his usual ones after all.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.motion.around import NEAR_DEG, THERE_DEG, Ended, Turning, _jpeg, bearing, find, measured
from teddypi.motion.way import BLIND_CM, Free
from teddypi.teddyd.place import HIGH_DEG, LOW_DEG

NEAR_M = 0.7  # in front of somebody: they can shake his hand, and he does not step on their feet
SHARE = 0.8  # of the way that is left at once: how far away somebody is he can only guess while he does not see their feet
UNKNOWN_M = 1.2  # so far away is who comes without a guess
ASTRAY_DEG = 15.0  # so far off his way he turns before he goes on
MOST = 5  # steps at once, then he looks
LOOKS, ROUNDS = 12, 12
CLOSE_CM = 3.5  # about one step
SPOT_CM = 7  # so near to a spot on the floor he is there: he turns to it within some 8 degrees
BEHIND_CM = 20  # what is no further behind him he reaches backwards, without turning round
CABLE_DEG = 110  # so far to each side he may turn on his cables, with a little to spare. Beyond that he goes backwards
SPARE_CM = 8  # he stops so far before what is in his way: he reads that off his picture within some 5 cm
AGAIN_CM = 30  # with so little left of the floor he has seen he looks again, unless he knows what is there
LOOK_S = 3.5  # so long he waits for his own look at the carpet, which takes 2 s more in the dark
SOON = 5  # times 50 ms, until everybody has heard what that has shown
AHEAD, BACK, LEFT, RIGHT = "walk_forward", "walk_backward", "step_left", "step_right"
TURN = "turn_left"  # what `may_go` is asked before a turn, to either side


@dataclass
class Went:
    there: bool = False  # he is where he wanted to be
    walked_cm: float = 0.0
    why: str | None = None  # why he is not
    person: dict | None = None  # what the last look said about them; None = he saw nobody


def come(body: BodyClient, look: Callable[[bytes], object], x: float | None = None,
         may_turn: Callable[[], None] = lambda: None, ahead: Callable[[Turning], Free] = lambda turning: Free(),
         quick: bool | None = None, walks: dict[str, str] = {}) -> Went:
    """Walk up to somebody, best to one who looks at him, and stop in front of them. look, x and may_turn: see
    `around.face`. ahead says how far the floor in front of him is free and where their feet are (`way.ahead`), before he
    walks and again after every turn. quick: how he turns, see `around.Turning`. walks: other steps than his usual ones."""
    turning = Turning(body, may_turn, quick)
    faced = find(turning, look, x)
    out, free = Went(person=faced.person, why=faced.why or (None if faced.found else "I don't see anybody")), None
    turned = False
    them = faced.person and (_guess(faced.person, out), 0.0)  # metres away, degrees to his left; None = he has to look
    try:
        for _ in range(0 if out.why else LOOKS):
            if them and them[0] <= NEAR_M:
                out.there = True
                break
            if free is None or turned or free.feet or not free.what and free.cm < AGAIN_CM:
                was, free, turned = free, ahead(turning), False
                if was and was.what and was.cm < BLIND_CM:  # it lies there still, too near for his eyes
                    free.cm, free.what, free.somebody = was.cm, was.what, was.somebody
                if free.feet:
                    them, out.person = free.feet, (out.person or {}) | {"distance_m": round(free.feet[0], 2)}
            if them is None:
                turning.straighten()
                view = turning.view()
                if not (people := look(_jpeg(view)).people):
                    raise BodyError("I don't see them any more")
                out.person = min(people, key=lambda p: abs(bearing(p["x"], view)))  # still the same one
                them = _guess(out.person, out), bearing(out.person["x"], view)
            far, off = them
            if abs(off) > ASTRAY_DEG:
                turning.to(turning.heading + off)
                them, turned = (far, 0.0), True
                continue
            if far <= NEAR_M or free.somebody and free.cm <= 100 * NEAR_M:
                out.there = True
                break
            went = _walk(turning, AHEAD, 100 * (far - NEAR_M) * (1 if free.feet else SHARE), free, walks)
            out.walked_cm, free.cm, them = out.walked_cm + went, free.cm - went, None
        else:
            out.why = out.why or "I walked and walked, and they are still not near"
    except Ended as e:
        out.why = str(e)
        return out
    except BodyError as e:
        out.why = str(e)
    with suppress(BodyError):
        # There he looks up as far as his neck goes: their face is far above him.
        high = body.teddyd.state()["head"]["range_deg"]["tilt"][1] if out.there else turning.level
        if abs(turning.tilt - high) > THERE_DEG:
            body.look(tilt=high)
    return out


def _guess(person: dict, out: Went) -> float:
    return person.get("distance_m") or UNKNOWN_M - out.walked_cm / 100


def go_back(body: BodyClient, may_go: Callable[[str], None] = lambda move: None, quick: bool | None = None,
            walks: dict[str, str] = {}) -> Went:
    """Back to where his cables were laid out or somebody set him down, looking the way he did there. He knows that from
    the carpet he sees (teddyd/place.py), within a step; where he does not recognize it only from the steps and turns he
    made, so about. quick and walks: see `come`."""
    def step(at: dict, turning: Turning, walk: Callable[..., float]) -> bool:
        ahead, left = at["ahead_cm"], at["left_cm"]
        if abs(at["turned_deg"]) >= NEAR_DEG:
            turning.to(turning.heading - at["turned_deg"])
        elif abs(ahead) > CLOSE_CM:
            walk(BACK if ahead > 0 else AHEAD, ahead)
        elif abs(left) > CLOSE_CM:
            walk(RIGHT if left > 0 else LEFT, left)
        else:
            return True
        return False

    return _on_his_way(body, step, may_go, quick, walks)


def go_to(body: BodyClient, ahead_m: float, left_m: float, ahead: Callable[[Turning], Free] = lambda turning: Free(),
          quick: bool | None = None, walks: dict[str, str] = {}) -> Went:
    """To a spot on the floor, so far ahead of his place and to the left of it, as `now().place` and his maps count. He turns to
    it and walks; what is close behind him, or where his cables let him turn no further, he reaches backwards. ahead, quick
    and walks: see `come`."""
    free: Free | None = None

    def step(at: dict, turning: Turning, walk: Callable[..., float]) -> bool:
        nonlocal free
        x, y = 100 * ahead_m - at["ahead_cm"], 100 * left_m - at["left_cm"]
        if (far := math.hypot(x, y)) <= SPOT_CM:
            return True
        faces, on = math.degrees(math.atan2(y, x)), at["on"]
        turns = [deg - at["turned_deg"] for deg in (faces, _wrap(faces + 180))]  # until it is in front of him, or behind him
        if not on:  # else his cables are wound up one way, and he has to unwind them
            turns = [_wrap(turn) for turn in turns]
        backwards = on and abs(faces) > CABLE_DEG or far <= BEHIND_CM and abs(turns[1]) < abs(turns[0])
        if abs(turn := turns[backwards]) >= NEAR_DEG:
            free = None
            turning.to(turning.heading + turn)
        elif backwards:
            walk(BACK, far)
        else:
            if free is None or not free.what and free.cm < AGAIN_CM:
                free = ahead(turning)
            free.cm -= walk(AHEAD, far, free)
        return False

    return _on_his_way(body, step, quick=quick, walks=walks)


def _wrap(deg: float) -> float:
    return (deg + 180) % 360 - 180


def _on_his_way(body: BodyClient, step: Callable[[dict, Turning, Callable[..., float]], bool],
                may_go: Callable[[str], None] = lambda move: None, quick: bool | None = None,
                walks: dict[str, str] = {}) -> Went:
    """One turn or walk after the other, each by where he is by then, until `step` says that he is there."""
    out, turning = Went(), Turning(body, lambda: may_go(TURN), quick)
    up = high if (high := turning.tilt) > HIGH_DEG else None  # who looks somebody in the face sees no carpet

    def walk(move: str, cm: float, free: Free | None = None) -> float:
        may_go(move)
        out.walked_cm += (went := _walk(turning, move, abs(cm), free, walks))
        return went

    try:
        if up is not None:
            with suppress(BodyError):
                turning.glance(tilt=LOW_DEG)
        for _ in range(ROUNDS):
            if step(_where(body), turning, walk):
                out.there = True
                break
        else:
            out.why = "I walked and walked, and I am still not there"
    except Ended as e:
        out.why = str(e)
        return out
    except BodyError as e:
        out.why = str(e)
    if up is not None:
        with suppress(BodyError):
            body.look(tilt=up)
    return out


def _where(body: BodyClient) -> dict:
    """What he reckons, once he has looked at the carpet after his last step: that takes him half a second by day."""
    until = time.monotonic() + LOOK_S
    while (at := body.teddyd.state()["tether"]).get("looking") and time.monotonic() < until:
        time.sleep(0.05)
    return at


def standing_at(body: BodyClient) -> tuple[float, float, float] | None:
    """Where he stands by the carpet that he sees, once he has looked at it after his last move: cm ahead of his place, cm to
    the left of it, and degrees to the left. None: he does not recognize it."""
    _where(body)
    last = bus.recent("moved", n=1)
    for _ in range(SOON):
        seen = bus.recent("placed", n=1)
        if last and seen and seen[0].data["job"] == last[0].data["job"]:
            return tuple(seen[0].data[k] for k in ("ahead_cm", "left_cm", "turned_deg"))
        time.sleep(0.05)
    return None


def _walk(turning: Turning, move: str, cm: float, free: Free | None = None, walks: dict[str, str] = {}) -> float:
    """So far at once, or as far as the floor is free and his cable lets him. Says how far that was, as his legs tell."""
    for move in (walks.get(move, move), move):  # his usual steps, where there is no room for one of the others
        each = turning.per_count.setdefault(move, 100 * measured(move))
        if each <= min(cm, free.cm - SPARE_CM if free else cm):
            break
    count = max(1, min(MOST, round(cm / each)))
    if free and free.cm < math.inf and (count := min(count, int((free.cm - SPARE_CM) / each))) < 1:
        raise BodyError(f"{free.what or 'something'} is right in front of me")
    while True:
        try:
            went = math.hypot(*turning.act(move, count)["went_cm"])
            if went / count > 1:
                turning.per_count[move] = went / count
            return went
        except BodyError:
            if count == 1:
                raise
            count -= 1
