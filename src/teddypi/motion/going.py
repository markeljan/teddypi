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

A model takes some 3 s to read such a picture. He does not stand and wait for it: he walks on as far as he knows the floor
from before, or as far as he cannot see it anyway, right before his toes (`_meanwhile`). Is something there, or do they
stand elsewhere, he stops in the middle of a step.

"Come here, quick!" is quick=True: he turns in big twists and walks fast. "Walk to me with long strides" is walks=
{"walk_forward": "walk_forward_140"}, the steps that he takes instead of his usual ones (`BodyClient.vary` makes them). Where
the way is too short for such steps, or when they have thrown him, he takes his usual ones after all.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future
from contextlib import suppress
from dataclasses import dataclass, replace
from threading import Event, Thread

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.motion.around import THERE_DEG, Ended, Turning, _jpeg, bearing, falls, find, measured
from teddypi.motion.way import BLIND_CM, Free
from teddypi.teddyd.place import HIGH_DEG, LOW_DEG

NEAR_M = 0.7  # in front of somebody: they can shake his hand, and he does not step on their feet
ABOUT_M = 0.03  # that is near enough to it: half a step
SHARE = 0.8  # of the way that is left at once: how far away somebody is he can only guess while he does not see their feet
UNKNOWN_M = 1.2  # so far away is who comes without a guess
ASTRAY_DEG = 15.0  # so far off his way he turns before he goes on
MOST = 5  # steps at once, then he looks
TRIES = 12  # so many looks, turns and walks in a row may bring him no nearer, then he gives up
NEARER_M = 0.05  # that is nearer: one step
CLOSE_CM = 4.5  # about one step
SPOT_CM = 7  # so near to a spot on the floor he is there
AWRY_DEG = 25.0  # so far round he turns back before he walks to his place, and else when he is there: steps turn him, too
BEHIND_CM = 20  # what is no further behind him or beside him he reaches without turning round
FAR_CM = 60  # from further away, which no cable allows, he turns to his place and walks there, and turns again
CABLE_DEG = 110  # so far to each side he may turn on his cables, with a little to spare. Beyond that he goes backwards
SPARE_CM = 8  # he stops so far before what is in his way: he reads that off his picture within some 5 cm
FAST_SPARE_CM = 20  # ... when he walks fast: that takes him a third further or less far than he means to
UNREAD_CM = 16  # so far he goes before somebody has read his picture of the floor: nothing in it is nearer than BLIND_CM
STOPS_CM = 1  # so far he still goes when he stops in the middle of a step
AGAIN_CM = 30  # with so little left of the floor he has seen he looks again, unless he knows what is there
LOOK_S = 3.5  # so long he waits for his own look at the carpet, which takes 2 s more in the dark
SOON = 5  # times 50 ms, until everybody has heard what that has shown
MOVES = 20  # so many of his last moves he goes through for the one that took him where he stands
PLACE = "ahead_cm", "left_cm", "turned_deg"
SAME = 2  # cm or degrees: the same place, in the whole numbers that his legs tell
AHEAD, BACK, LEFT, RIGHT = "walk_forward", "walk_backward", "step_left", "step_right"
WAYS = {AHEAD: "ahead", BACK: "back", LEFT: "left", RIGHT: "right"}  # teddyd/leash.py
FAST = {AHEAD: "walk_fast"}
TURN = "turn_left"  # what `may_go` is asked before a turn, to either side


@dataclass
class Went:
    there: bool = False  # he is where he wanted to be
    walked_cm: float = 0.0
    why: str | None = None  # why he is not
    person: dict | None = None  # what the last look said about them; None = he saw nobody


def come(body: BodyClient, look: Callable[[bytes], object], x: float | None = None,
         may_turn: Callable[[], None] = lambda: None, ahead: Callable[..., Free] = lambda turning, seen: Free(),
         quick: bool | None = None, walks: dict[str, str] = {}) -> Went:
    """Walk up to somebody, best to one who looks at him, and stop in front of them. look, x and may_turn: see
    `around.face`. ahead says how far the floor in front of him is free and where their feet are (`way.ahead`): he looks
    before he walks, and again after every turn. quick: in a hurry, or (False) he turns step by step; None: as he always
    does. walks: other steps than his usual ones."""
    turning, walks = Turning(body, may_turn, quick), walks or (FAST if quick else {})
    faced = find(turning, look, x)
    out, free = Went(person=faced.person, why=faced.why or (None if faced.found else "I don't see anybody")), None
    them = faced.person and (_guess(faced.person, out), 0.0)  # metres away, degrees to his left; None = he has to look
    turned, far = False, None
    try:
        for _ in () if out.why else _nearer(lambda: far):
            went = 0.0
            if them and them[0] <= NEAR_M + ABOUT_M:
                out.there = True
                break
            if free is None or turned or free.feet and not _at_his_toes(free) or not free.what and free.cm < AGAIN_CM:
                was, turned = free if _at_his_toes(free) or not turned else None, False
                floor = Look(ahead, turning)
                if them:
                    much = 100 * (them[0] - NEAR_M) * (1 if was and was.feet else SHARE)
                    out.walked_cm += (went := _meanwhile(turning, floor, much, was, _up_to_them, walks))
                free = floor.free()
                if _at_his_toes(was):  # it lies there still, too near for his eyes
                    free = replace(free, cm=was.cm, what=was.what, somebody=was.somebody)
                free = _on(free, went)
                them = free.feet or (None if went else them)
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
            if far <= NEAR_M + ABOUT_M or free.somebody and free.cm <= 100 * NEAR_M:
                out.there = True
                break
            if went and free.feet:  # he has come nearer while somebody read his picture, and looks again
                continue
            out.walked_cm += (went := _walk(turning, AHEAD, 100 * (far - NEAR_M) * (1 if free.feet else SHARE), free, walks))
            free = _on(free, went)
            them = free.feet
        else:
            out.why = out.why or "I walked and walked, and they are still not near"
    except Ended as e:
        out.why = str(e)
        return out
    except BodyError as e:
        out.why = str(e)
    if free and free.feet:
        out.person = (out.person or {}) | {"distance_m": round(free.feet[0], 2)}
    with suppress(BodyError):
        # There he looks up as far as his neck goes: their face is far above him.
        high = body.teddyd.state()["head"]["range_deg"]["tilt"][1] if out.there else turning.level
        if abs(turning.tilt - high) > THERE_DEG:
            body.look(tilt=high)
    return out


def _guess(person: dict, out: Went) -> float:
    return person.get("distance_m") or UNKNOWN_M - out.walked_cm / 100


def go_back(body: BodyClient, may_go: Callable[[str], None] = lambda move: None, quick: bool | None = None,
            walks: dict[str, str] = {}, ahead: Callable[..., Free] = lambda turning, seen: Free()) -> Went:
    """Back to where his cables were laid out or somebody set him down, looking the way he did there. He knows that from
    the carpet he sees (teddyd/place.py), within a step; where he does not recognize it only from the steps and turns he
    made, so about. quick, walks and, from further away, ahead: see `come`."""
    from_afar, there = None, _to(0.0, 0.0, ahead)

    def step(at: dict, turning: Turning, walk: Callable[..., float]) -> bool:
        nonlocal from_afar
        if from_afar is None:
            from_afar = not at["on"] and math.hypot(at["ahead_cm"], at["left_cm"]) > FAR_CM
        if from_afar and not there(at, turning, walk):
            return False
        from_afar = False
        ahead, left = _from_him(at, 0.0, 0.0)
        if abs(at["turned_deg"]) >= AWRY_DEG or max(abs(ahead), abs(left)) <= CLOSE_CM and (
                abs(at["turned_deg"]) >= turning.near):
            turning.to(turning.heading - at["turned_deg"])
        elif abs(ahead) > CLOSE_CM:
            walk(AHEAD if ahead > 0 else BACK, ahead)
        elif abs(left) > CLOSE_CM:
            walk(LEFT if left > 0 else RIGHT, left)
        else:
            return True
        return False

    return _on_his_way(body, step, lambda at: math.hypot(at["ahead_cm"], at["left_cm"]) / 100, may_go, quick, walks)


def go_to(body: BodyClient, ahead_m: float, left_m: float, ahead: Callable[..., Free] = lambda turning, seen: Free(),
          quick: bool | None = None, walks: dict[str, str] = {}) -> Went:
    """To a spot on the floor, so far ahead of his place and to the left of it, as `now().place` and his maps count. He turns
    to it and walks; what is close beside or behind him, or where his cables let him turn no further, he reaches with side
    steps or backwards. ahead, quick and walks: see `come`."""
    def far(at: dict) -> float:
        return math.hypot(ahead_m - at["ahead_cm"] / 100, left_m - at["left_cm"] / 100)

    return _on_his_way(body, _to(ahead_m, left_m, ahead), far, quick=quick, walks=walks)


def _to(ahead_m: float, left_m: float, ahead: Callable[..., Free]) -> Callable[[dict, Turning, Callable[..., float]], bool]:
    """The `step` of `_on_his_way` that takes him to this spot."""
    free: Free | None = None

    def step(at: dict, turning: Turning, walk: Callable[..., float]) -> bool:
        nonlocal free
        x, y = 100 * ahead_m - at["ahead_cm"], 100 * left_m - at["left_cm"]
        if (far := math.hypot(x, y)) <= SPOT_CM:
            return True
        front, left = _from_him(at, 100 * ahead_m, 100 * left_m)
        if far <= BEHIND_CM and abs(left) > abs(front):
            walk(LEFT if left > 0 else RIGHT, left)
            free = None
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
            if free is None or not free.what and free.cm < AGAIN_CM:
                floor = Look(ahead, turning)
                went = walk(AHEAD, far, free, floor)
                free = _on(floor.free(), went)
                if went:
                    return False
            free = _on(free, walk(AHEAD, far, free))
        return False

    return step


def _from_him(at: dict, ahead_cm: float, left_cm: float) -> tuple[float, float]:
    """So many cm ahead of him and to his left is this spot, which is so far ahead of his place and to the left of it."""
    x, y, a = ahead_cm - at["ahead_cm"], left_cm - at["left_cm"], math.radians(at["turned_deg"])
    return x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)


def _wrap(deg: float) -> float:
    return (deg + 180) % 360 - 180


def _nearer(far: Callable[[], float | None]) -> Iterator[None]:
    """One turn or walk after the other, as long as they take him nearer. far: how many metres he still has to go."""
    nearest, tries = math.inf, 0
    while tries < TRIES:
        yield
        tries += 1
        if (left := far()) is not None and left < nearest - NEARER_M:
            nearest, tries = left, 0


def _on_his_way(body: BodyClient, step: Callable[[dict, Turning, Callable[..., float]], bool], far: Callable[[dict], float],
                may_go: Callable[[str], None] = lambda move: None, quick: bool | None = None,
                walks: dict[str, str] = {}) -> Went:
    """One turn or walk after the other, each by where he is by then, until `step` says that he is there. far: how many
    metres it still is from where he is."""
    out, turning, walks = Went(), Turning(body, lambda: may_go(TURN), quick), walks or (FAST if quick else {})
    up = high if (high := turning.tilt) > HIGH_DEG else None  # who looks somebody in the face sees no carpet

    def walk(move: str, cm: float, free: Free | None = None, floor: Look | None = None) -> float:
        may_go(move)
        went = _meanwhile(turning, floor, cm, free, walks=walks) if floor else _walk(turning, move, abs(cm), free, walks)
        out.walked_cm += went
        return went

    try:
        if up is not None:
            with suppress(BodyError):
                turning.glance(tilt=LOW_DEG)
        at: dict = {}
        for _ in _nearer(lambda: far(at)):
            if step(at := _where(body), turning, walk):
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


def _took_him(moved: dict) -> bool:
    """He stands elsewhere since. After a wave, or when he only bent his knees, he does not look at the carpet again."""
    return bool(moved.get("recoveries")) or abs(moved.get("turn_deg") or 0) >= 2 or max(map(abs, moved.get("went_cm") or [0])) >= 1


class Look:
    """A look at the floor in front of him, `ahead` of `come`. It is made as soon as he has the picture. Until somebody has
    read it, which `free` waits for, he may move."""

    def __init__(self, ahead: Callable[..., Free], turning: Turning) -> None:
        self._seen, self._says = Event(), Future()
        Thread(target=self._read, args=(ahead, turning), name="floor", daemon=True).start()
        self._seen.wait()

    def _read(self, ahead: Callable[..., Free], turning: Turning) -> None:
        try:
            self._says.set_result(ahead(turning, seen=self._seen.set))
        except Exception as e:  # for whoever asks what he sees
            self._says.set_exception(e)
        finally:
            self._seen.set()

    def done(self) -> bool:
        return self._says.done()

    def free(self) -> Free:
        return self._says.result()

    def lets(self, how: Callable[[Free], float]) -> float:
        """How far he may go by it, cm, as `how` reckons."""
        return 0.0 if self._says.exception() else how(self.free())


def _at_his_toes(free: Free | None) -> bool:
    """Something lies so near before him that he does not see it any more."""
    return free is not None and bool(free.what) and free.cm < BLIND_CM


def _on(free: Free, went: float) -> Free:
    """The same floor, so many cm further on."""
    if free.feet:
        far, off = free.feet[0], math.radians(free.feet[1])
        x, y = far * math.cos(off) - went / 100, far * math.sin(off)
        free = replace(free, feet=(math.hypot(x, y), math.degrees(math.atan2(y, x))))
    return replace(free, cm=free.cm - went)


def _up_to_them(free: Free) -> float:
    """So many cm he may go by what he sees there: not into anything, and hardly nearer to them than NEAR_M."""
    if free.feet and abs(free.feet[1]) > ASTRAY_DEG:
        return 0.0
    them = free.feet[0] if free.feet else free.cm / 100 if free.somebody else math.inf
    return min(free.cm - SPARE_CM, 100 * (them - NEAR_M + ABOUT_M))


def _meanwhile(turning: Turning, floor: Look, cm: float, was: Free | None = None,
               how: Callable[[Free], float] = lambda free: free.cm - SPARE_CM, walks: dict[str, str] = {}) -> float:
    """Somebody still reads his picture of the floor. He walks on, up to so many cm: as far as he knows the floor already
    (`was`), and once it is read as far as it lets him. Says how far that was."""
    known = 0.0 if _at_his_toes(was) else UNREAD_CM if was is None else max(UNREAD_CM, was.cm - SPARE_CM)
    moves, more = [walks.get(AHEAD, AHEAD), AHEAD], further(turning.body, AHEAD)
    each = [turning.per_count.setdefault(move, 100 * measured(move)) for move in moves]
    few = 3 * each[0] > known  # with a fast walk he would be there before it is read: first a few of his usual steps
    count = min(MOST, round((cm - more) / each[few]), int((known - more) / each[few]) if few and moves[0] != AHEAD else MOST)
    if floor.done() or more + each[few] > known or count < 1:
        return 0.0
    return _steps(turning, moves[few], count, more,
                  lambda gone: gone >= (floor.lets(how) if floor.done() else known) - STOPS_CM)


def further(body: BodyClient, move: str) -> float:
    """So many cm each walk that way takes him further than its steps, or less far: his carpet has taught him that."""
    return body.teddyd.state().get("tether", {}).get("further_cm", {}).get(WAYS[move], 0.0)


def _walk(turning: Turning, move: str, cm: float, free: Free | None = None, walks: dict[str, str] = {}) -> float:
    """So far at once, or as far as the floor is free and his cable lets him. Says how far that was, as his legs tell."""
    usual, more = move, further(turning.body, move)
    for move in (walks.get(usual, usual), usual):  # his usual steps, where there is no room for one of the others
        each = turning.per_count.setdefault(move, 100 * measured(move))
        room = free.cm - (FAST_SPARE_CM if move in FAST.values() else SPARE_CM) if free else math.inf
        if more + each <= min(cm, room):
            break
    count = max(1, min(MOST, round((cm - more) / each)))
    if room < math.inf and (count := min(count, int((room - more) / each))) < 1:
        raise BodyError(f"{free.what or 'something'} is right in front of me")
    return _steps(turning, move, count, more)


def _steps(turning: Turning, move: str, count: int, more: float, enough: Callable[[float], bool] | None = None) -> float:
    """So many of them, or as many as his cable lets him. more: see `further`. enough: see `Turning.act`."""
    while True:
        try:
            went = math.hypot(*(job := turning.act(move, count, enough=enough))["went_cm"])
            if (each := (went - more) / count) > 1 and not job.get("cut"):
                turning.per_count[move] = each
            if move not in (AHEAD, BACK, LEFT, RIGHT) and falls(job):
                turning.per_count[move] = math.inf  # the rest of the way as always
            return went
        except BodyError:
            if count == 1:
                raise
            count -= 1
