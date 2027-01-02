"""Finding things: he looks for what somebody names, looks at it, points at it, or walks up to it.

Google's robotics model (job `point` in mind/models.py) points at the thing in his own picture, and at the place where it
stands on the floor. From how high he holds his eyes follows how far away that is and in which direction, so neither is a
guess. He asks for the next look while his head turns. Up to a thing he walks without a stop (`Walk`, motion/going.py): of each
picture that he takes on the way one model says where the thing stands, and another how far the floor is free. How well each
model points: tools/model_eval/run.py, sets `find` and `photo`.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from itertools import chain

from teddypi.abilities import AbilityError, ability, page, stopped
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import BodyState
from teddypi.mind.models import NoModel, ask
from teddypi.motion import going, neck, way
from teddypi.motion.around import (
    LEVEL_DEG, THERE_DEG, Ended, NoNeed, Turning, View, _jpeg, _now, arrived, beside, sight, spot_from, towards)

LEVEL = -16.0  # of his head: like that he sees the floor from 35 cm on, and what stands on a low table
LOW, HIGH = -45.0, 30.0  # and so far down and up he looks at a thing. Lower than that his own chest is before his eyes
STRAIGHT_DEG = 25.0  # further to a side than that his own shoulder hides what he would see when he looks down
BACK_CM = 8  # what lies right at his toes he sees when he has stepped back so far,
CLOSE_DEG = 62.0  # and what lies close beside his feet when he has turned so far
SEES_DEG, ON_DEG = 73.0, 68.0  # so wide is what he sees at once, and the next look is at most so far to the side of the last one
NEW_DEG = 25.0  # less than this to the side of it he sees too little that is new
ABOUT_DEG = 10.0  # so near to where it should look his head need not move for it
SAME_DEG = 5.0  # no further apart are two looks to the same side: after a wide swing his neck goes back by 4, to see it move
BESIDE_DEG = 15.0  # so far beside where his neck ends he still has it well in his picture
NEAR_M = 0.27  # from the middle of his soles to where it stands: a good hand's breadth before his toes
ARM_DEG, ASIDE_DEG = 25.0, (60.0, 120.0)  # so far to a side he points ahead, and here straight to the side
SOON_S = 2.0  # so long his head waits for what a model says about what he has seen, and then it turns elsewhere
LOOKS_S = 20.0  # so long he looks at what he has found
HOLDS, HELD, BLURS_CM = "something that holds me", 0.6, 5  # when after some steps it is still as far away, but for so much of
# them, and for so many cm more, times the square of how many metres away it is: so well he sees that while he walks
ITSELF_CM = 12  # when the free floor ends no more than this before it, it is the thing itself that ends it,
NAMED_CM = 40  # and also this far before it when what ends the floor is called the same: it lies there, and it is long
INKS = set("red blue green yellow orange white black purple brown grey gray pink".split())
SMALL_WORDS = INKS | set("a an the of on in at with and or my your his her its some small big large little other end edge side".split())
UNKNOWN_M = 1.0  # so far away is what he sees without the floor under it
WAIT_S = 10  # for one model, and then the next one is asked

WHERE = """This is what Teddy, a robot 37 cm tall, sees with the camera in his head. Where in the picture is this: {what}? \
Point at it. If there are several, take the one that is nearest to him. Look closely: what is only alike does not count, a blue \
ball is not "the red ball" and a bottle is not "the cup". If it is not in the picture, or you are not sure, then `found` is \
false: he goes on looking elsewhere."""
SEEN = {
    "type": "object", "additionalProperties": False, "required": ["found", "called", "y", "x", "floor_y", "floor_x"],
    "properties": {
        "found": {"type": "boolean", "description": "it is in the picture, at least a part of it"},
        "called": {"type": "string", "description": "what you point at, in two to five words with the article: \"the red ball\". "
                                                    "\"\" when it is not there"},
        "y": {"type": "integer", "description": "a point on it, near the middle of what can be seen of it: how far from the upper "
                                                "edge of the picture, in thousandths of its height. 0 when it is not there"},
        "x": {"type": "integer", "description": "the same point from the left edge, in thousandths of the picture's width"},
        "floor_y": {"type": "integer", "description": "where it stands: the point of the floor right under it, on the side that he "
                                                      "sees, as y. When it is on a table, the floor in front of that table. -1 "
                                                      "when that is not in the picture"},
        "floor_x": {"type": "integer", "description": "the same point as x, or -1"}}}


@dataclass
class Seen:
    called: str
    x: float  # in his picture, from 0, left, to 1
    y: float  # from 0, top, to 1
    left: float  # degrees to the left of where he faced at the beginning
    up: float  # degrees above the horizon
    far: float | None  # metres from the middle of his soles to where it stands; None: he does not see that
    view: View


def spot(what: str, view: View, asker: Callable[[str, bytes], dict] | None = None) -> Seen | None:
    """Where in this picture of his is it? None: it is not there. BodyError when nobody can tell."""
    said = (asker or _ask)(WHERE.format(what=what.strip().rstrip("?.!")), _jpeg(view))
    if not said["found"]:
        return None
    x, y = (min(1.0, max(0.0, said[k] / 1000)) for k in "xy")
    (aside, up), at = sight(x, y, view), None
    if said["floor_y"] >= 0 and said["floor_x"] >= 0:
        at = way.place(view, min(1.0, said["floor_x"] / 1000), min(1.0, said["floor_y"] / 1000))
    if at is None and (behind := way.place(view, x, y)) and behind[0] < UNKNOWN_M:  # he looks down on it, so it stands nearer
        at = behind
    left = view.heading + aside if at is None else view.heading - view.pan + at[1]
    return Seen(said["called"].strip().rstrip(".") or what, x, y, left, up, at and at[0], view)


def _ask(prompt: str, jpeg: bytes) -> dict:
    try:
        try:
            return ask(prompt, [jpeg], SEEN, job="point", timeout=WAIT_S)
        except NoModel:  # the one that kept him waiting rests now
            return ask(prompt, [jpeg], SEEN, job="point", timeout=WAIT_S)
    except NoModel as e:
        raise BodyError(f"I can't tell what I see right now: {e}") from e


class Eyes(Turning):
    """Turns and looks, and remembers the last picture."""

    last: View | None = None

    def _seen(self) -> View:
        self.last = super()._seen()
        return self.last

    def passing(self, tilt: float) -> View:
        self.last = super().passing(tilt)
        return self.last

    def ahead(self, tilt: float) -> View:
        """What he sees before him, with his head so high. A look may fail once: a picture came late, or somebody walked past."""
        with suppress(BodyError):
            return self.looks(0.0, tilt)
        return self.looks(0.0, tilt)

    def to(self, goal: float) -> None:
        if abs(self.pan) > THERE_DEG:  # on the way his neck would not stay like that anyway
            with suppress(BodyError):
                self.glance(0.0)
        super().to(goal)

    def sends(self, pan: float | None, tilt: float) -> None:
        """His head goes there, and nobody waits until it has got there."""
        self.still_mine()
        self._my_eyes()
        self._wish, self._aimed, self._astray = self.body.look(pan=pan, tilt=tilt)["wish"], tilt, True

    @property
    def wound(self) -> float:
        """So far he has turned to the left since his cables were laid out, degrees. One may hang on him also where nobody says
        so."""
        return self.body.teddyd.state()["tether"].get("turned_deg", 0.0)

    def off(self, seen: Seen) -> float:
        """How far to his left it is now, degrees."""
        return (seen.left - self.heading + 180) % 360 - 180


@contextmanager
def looking(stays: bool = False) -> Generator[Eyes]:
    """With his head, and with his feet where that does not go far enough. His head comes up again whatever ends it, and when he
    has found it some time later: looking down he would not see who comes to him. stays: he goes on looking there."""
    him = BodyClient()
    eyes = Eyes(him, lambda: him._may_go(going.TURN))
    try:
        eyes.takes_over()
        eyes.rise()
        yield eyes
    except AbilityError:  # he does not see it, and turns back already
        raise
    except Exception as e:
        eyes.let_go()
        if isinstance(e, Ended):
            raise AbilityError(str(e)) from e
        raise
    if not stays:
        up = threading.Timer(LOOKS_S, eyes.let_go, [time.monotonic()])
        up.daemon = True
        up.start()


def _looks(eyes: Eyes, soon: Callable[[View], bool] | None = None) -> Iterator[View | None]:
    """All that he can see from here, picture by picture: ahead, with his head to both sides, and then his feet turn him on to
    the side where his head points already. From there on he looks straight ahead: to the side and back his head takes longer
    than they do. On his cables he turns only as far as his head needs, and where they hold him the other way for the rest.
    Close beside his feet his own shoulder hides from his head what lies there: on his way round he stops there and looks down.
    None: he is about to turn with his feet, so what was in the pictures so far should be known first. soon: see
    `Turning.glance`."""
    yield (view := eyes._seen())
    if max(abs(view.pan), abs(view.tilt - eyes.level)) > THERE_DEG:
        eyes.straighten()
        yield eyes._seen()
    on, by_head, goal = 1 if eyes.wound < 0 else -1, True, None  # on: he turns on to this side, 1 is left
    ends, feet = {-on: 0.0, on: 0.0}, [on, -on]  # so far to each side he has looked, and where his feet may still take him

    def look(side: int, pan: float) -> View | None:
        """With his head so far to that side. None: it does not turn, also not the second time (somebody may have walked past)."""
        for _ in range(2):
            try:
                if abs(neck.GOES * pan - eyes.pan) <= ABOUT_DEG and arrived(eyes.tilt, eyes.level):
                    eyes._my_eyes()
                    view = eyes.view()
                else:
                    view = eyes.looks(pan, eyes.level, soon=soon)
            except BodyError:  # it did not get there. A few degrees beside that will do
                view = eyes.view()
            if side * (view.heading - ends[side]) > NEW_DEG / 2:
                return view
        return None

    low, high = eyes.goes  # as his neck is told: his head goes neck.GOES of that
    while (unseen := 360 - ends[1] + ends[-1]) > SEES_DEG:
        new, further = False, unseen / math.ceil(unseen / ON_DEG)
        for side in ends:
            pan = min(high, max(low, (ends[side] + side * further - eyes.heading) / neck.GOES)) if by_head else 0.0
            if side * (eyes.heading + neck.GOES * pan - ends[side]) < NEW_DEG:
                continue
            if (view := look(side, pan)) is None:
                low = high = 0.0  # from now on with his feet alone
                break
            ends[side], new = view.heading, True
            yield view
        if new:
            continue
        if not feet:
            return
        yield None
        side, was = feet[0], goal
        goal = ends[side] + side * further - (neck.GOES * (high if side > 0 else low) if eyes.cables else 0.0)
        if goal == was:  # and that has shown him nothing new
            feet.pop(0)
            continue
        try:
            if abs(eyes.heading) < BESIDE_DEG and abs(goal) > CLOSE_DEG + NEW_DEG:
                eyes.turn_on(side * CLOSE_DEG)
                yield eyes.ahead(LOW)
                yield None
            eyes.turn_on(goal)
            by_head = eyes.cables
        except BodyError:  # his cables, or no room: perhaps it goes for half of that, and else the other way
            by_head = True
            try:
                eyes.to((eyes.heading + goal) / 2)
            except BodyError:
                feet.pop(0)
    if (other := round(eyes.heading / 360) * 360) and abs(eyes.heading) < abs(other) - CLOSE_DEG:
        yield None
        with suppress(BodyError):
            eyes.turn_on(other - math.copysign(CLOSE_DEG, other))
            yield eyes.ahead(LOW)


def seek(eyes: Eyes, what: str, close: bool = False) -> Seen | None:
    """Where it is, or None when he can't see it from here. Wherever he stands he also looks down: it may lie before his feet.
    While a model looks at that picture his head comes up again. Then he waits a moment for what they say: to look elsewhere,
    and back, takes him longer. As soon as one of them has found it his head need not go on. close: where he does not see it
    ahead of him it most likely lies right at his toes, and his chest hides it. So he takes a step back and looks down again."""
    pool, asked, level = ThreadPoolExecutor(3), [], eyes.level
    eyes.level, early = LEVEL, None  # until he has found it

    def asks(view: View) -> None:
        asked.append(pool.submit(spot, what, view))

    def soon(view: View) -> bool:
        """His head is there, and his neck makes sure of that for a second. Meanwhile a model looks already."""
        nonlocal early
        if early:  # the first time it did not get there
            asked.pop()
        early = view
        asks(view)
        return True

    def known(wait_s: float | None) -> Seen | None:
        with suppress(TimeoutError):
            for one in as_completed(list(asked), wait_s):
                asked.remove(one)
                if got := one.result():
                    return got
        return None

    def found() -> bool:
        return any(one.done() and not one.exception() and one.result() for one in asked)

    def nods(tilt: float) -> View:
        return eyes.glance(eyes.pan / neck.GOES if eyes.neck_turns else None, tilt, unless=found)

    try:
        for view in chain(_looks(eyes, soon), [None]):
            if stopped():
                raise Ended("I stopped looking")
            if early and (view is None or abs(view.heading - early.heading) > SAME_DEG):  # no, his head was elsewhere
                asked.pop()
                early = None
            if view and not early:
                asks(view)
            early = None
            if got := known(0 if view else None):
                return got
            if view and arrived(view.tilt, LEVEL):
                if straight := abs(view.pan) < STRAIGHT_DEG:
                    with suppress(BodyError, NoNeed):  # his neck may not go down
                        asks(nods(LOW))
                        if not close:
                            nods(LEVEL)
                if got := known(SOON_S):
                    return got
                if straight and close:
                    close = False
                    with suppress(BodyError):  # his cables are behind him
                        going._walk(eyes, going.BACK, BACK_CM)
                        asks(eyes.ahead(LOW))
                    if got := known(None):
                        return got
    finally:
        eyes.level = level
        pool.shutdown(wait=False, cancel_futures=True)
    return None


def _find(eyes: Eyes, what: str, close: bool = False) -> Seen:
    if (seen := seek(eyes, what, close)) is None:
        threading.Thread(target=_back, args=(eyes,), daemon=True).start()
        raise AbilityError(f"I looked everywhere I can from here, and I don't see {what}")
    _show(seen)
    return seen


def _back(eyes: Eyes) -> None:
    """He turns back to whoever has asked him while he tells them already."""
    with suppress(BodyError, Ended):
        eyes.to(-360.0 * round((eyes.wound - eyes.heading) / 360))  # round to where no cable winds around him
        eyes.glance(0.0 if eyes.neck_turns else None, eyes.level)


def _show(seen: Seen) -> None:
    """What he found, with a ring around it, for his page."""
    import cv2

    picture, (h, w) = seen.view.bgr.copy(), seen.view.bgr.shape[:2]
    at = round(seen.x * w), round(seen.y * h)
    for ink, wide in (((0, 0, 0), 5), ((0, 230, 255), 2)):
        cv2.circle(picture, at, 26, ink, wide, cv2.LINE_AA)
    cv2.imwrite(str(page() / "last_found.jpg"), picture)


def _look_at(eyes: Eyes, seen: Seen, waits: bool = True) -> None:
    """His head turns to it. waits: until it has got there."""
    low, high = eyes.goes
    pan, tilt = min(high, max(low, eyes.off(seen) / neck.GOES)), min(HIGH, max(LOW, seen.up + LEVEL_DEG))
    with suppress(BodyError):
        (eyes.glance if waits else eyes.sends)(pan if eyes.neck_turns else None, tilt)


def _says(eyes: Eyes, seen: Seen) -> dict:
    off = eyes.off(seen)
    side = "straight ahead of me" if abs(off) < 12 else f"{abs(off):.0f} degrees to my {'left' if off > 0 else 'right'}"
    out = {"found": seen.called, "where": side}
    if seen.far is not None:
        out["how_far"] = f"about {seen.far:.1f} m" if seen.far >= 1 else f"about {5 * round(20 * seen.far)} cm"
    return out


@ability
def find_thing(what: str) -> dict:
    """Look for something that somebody names and look at it: "where is the red ball?", "do you see my cup?", "find my keys".
    what: the thing in their words, with everything they said about it ("the small blue box next to the sofa"). You turn your
    head, and then all of you if need be, and get to know where it is and how far away. In front of you that takes some seconds,
    behind you half a minute or more."""
    with looking() as eyes:
        seen, (low, high) = _find(eyes, what), eyes.goes
        if not neck.GOES * low - BESIDE_DEG < eyes.off(seen) < neck.GOES * high + BESIDE_DEG:
            with suppress(BodyError):
                eyes.to(eyes.heading + eyes.off(seen))
        _look_at(eyes, seen, waits=False)  # he tells them while his head turns to it
        return _says(eyes, seen)


@ability
def point_at_thing(what: str) -> dict:
    """Point with your arm at something that somebody names: "point at the door", "show me where the plant is". what: the thing
    in their words. You look for it first."""
    with looking() as eyes:
        seen = _find(eyes, what)
        off = eyes.off(seen)
        if ARM_DEG < abs(off) and not ASIDE_DEG[0] < abs(off) < ASIDE_DEG[1]:
            with suppress(BodyError):  # his cables do not let him: then as well as he can from here
                eyes.to(eyes.heading + off)
        _look_at(eyes, seen)
        off = eyes.off(seen)
        side = "left" if off > 0 else "right"
        eyes.act(f"point_{side}" if abs(off) > 45 else f"point_forward_{side}")
        return _says(eyes, seen) | {"pointed": True}


@ability
def go_to_thing(what: str) -> dict:
    """Walk up to something that somebody names and stop in front of it: "go to the red ball", "walk over to the box". what: the
    thing in their words. You look for it first, look at the floor on the way, and go around what is in between. Up to two
    minutes. (Not for a person: "come here" is one of your moves.)"""
    with looking() as eyes:
        seen, cm = walk_to(eyes, what, _find(eyes, what))
        _look_at(eyes, seen)
        return {"right_in_front_of_me_now": seen.called, "walked_cm": round(cm)}


def walk_to(eyes: Eyes, what: str, seen: Seen, near_m: float = NEAR_M, beside_m: float = 0.0,
            there_m: float | None = None) -> tuple[Seen, float]:
    """Up to it in one go, past what is in between: where it is from there, and how many cm he walked. AbilityError, BodyError
    or Ended: why he is not there. near_m, beside_m: see `Walk`. there_m: no further away than that is near enough, and after a
    walk he does not turn to it any more. None: he stands right before it in the end."""
    walked, free, since, there = 0.0, None, time.monotonic(), there_m or near_m + going.ABOUT_M
    for _ in going._nearer(lambda: seen.far):
        if stopped():
            raise Ended("I stopped on the way")
        if eyes.fell(since):  # he is up again, but elsewhere: he looks first where it should be
            since, free = time.monotonic(), None
            eyes.to(eyes.heading + eyes.off(seen))
            seen = _find(eyes, what)
        if there_m and walked and seen.far and seen.far <= there:
            return seen, walked
        if abs(off := eyes.off(seen)) > way.ASIDE_DEG:  # less than that his steps do on the way
            it = spot_from(_now(eyes.body).place, (seen.far or UNKNOWN_M, off))
            eyes.turn_to(eyes.heading + off, way.TILT)
            free = None
            if eyes.fell(since):
                continue
            seen = _from(eyes, seen, it, _now(eyes.body).place)  # a turn carries him up to a hand's breadth, too
        ends = free and free.somebody and free.cm < going.SPARE_CM + going.LEAST_CM  # its near end is at his toes
        if seen.far and seen.far <= there or ends:
            return seen, walked
        walk = Walk(eyes, what, seen, free, near_m, beside_m)
        walked += walk.walk({})
        if eyes.fell(since):
            seen = walk.from_here()
            continue
        free, seen = walk.here(), walk.from_here()
        if walk.misses and not walk.rounded:  # it is too far away for a look at the floor, or is gone
            if (now := spot(what, eyes.ahead(LEVEL))) is None:
                raise AbilityError(f"I don't see {what} any more")
            seen, free = replace(now, far=now.far or seen.far), None
    raise AbilityError(f"I walked and walked, and I am still not at {what}")


class Walk(going.Floor):
    """Without a stop up to a thing, to where he sees it by then. free: what he knows of the floor from where he stands. near_m:
    so far before it he stops. Less than NEAR_M: to get at it with his foot. beside_m: so far to his left it lies then."""

    def __init__(self, eyes: Eyes, what: str, seen: Seen, free: way.Free | None = None, near_m: float = NEAR_M,
                 beside_m: float = 0.0) -> None:
        self.eyes, self.what, self.seen, self.beside_m = eyes, what, seen, beside_m
        self.first: tuple | None = None  # where he stood when he saw it first on this walk, and where he saw it
        self.misses = False  # he did not see it in his last picture
        at, far = _now(eyes.body).place, seen.far or UNKNOWN_M
        self.it = spot_from(at, (far, eyes.off(seen)))
        most = math.inf if seen.far else 100 * going.SHARE * (far - near_m)
        super().__init__(eyes, self._ahead, spot_from(at, self._goes(far, eyes.off(seen))), free, near_m, most, not eyes.cables)

    def __call__(self, now: BodyState, job: int) -> bool:
        return stopped() or super().__call__(now, job)

    def _goes(self, far: float, off: float) -> tuple[float, float]:
        """Where he walks to when it lies there: straight to it, or just beside it."""
        aside = max(-far, min(far, self.beside_m))
        return math.sqrt(far ** 2 - aside ** 2), off - math.degrees(math.asin(aside / far))

    def _ahead(self, eyes: Turning, **how) -> way.Free:
        """One picture, and two models look at it: how far the floor is free, and where the thing stands. Then that is `feet`,
        and `somebody` says that it is the thing itself that ends the floor."""
        asked = []

        def both(prompt: str, jpeg: bytes, **schema) -> dict:
            asked.append(beside(spot, self.what, self.eyes.last))
            return way._ask(prompt, jpeg, **schema)

        free = way.ahead(eyes, f"walk up to {self.what}", ask=both, **how)
        if (now := asked[0].result()) and now.far:
            off = now.left - now.view.heading + now.view.pan
        elif (known := towards(free.at, self.it))[0] < way.TOES + way.BLIND_CM / 100:  # too near for his eyes
            now, off = replace(self.seen, far=known[0]), known[1]
        elif _same(free.what, self.what) and not (how.get("near") and free.cm >= way.NEAR_LINES[-1]):
            # only the other model has made it out, and not beyond the end of a look at his toes: that says no distance
            now, off = replace(self.seen, far=way.TOES + free.cm / 100), free.off
        else:
            self.misses = True
            return replace(free, somebody=False, feet=None)
        self.misses, self.seen, self.it, feet = False, now, spot_from(free.at, (now.far, off)), self._goes(now.far, off)
        self.first = self.first or (free.at[:2], self.it)
        if self._held(free.at, now.far):
            self.first = None
            return replace(free, cm=going.CLOSER_CM, what=HOLDS, somebody=False, feet=feet)
        toes = 100 * (now.far - way.TOES)
        itself = toes <= free.cm + (NAMED_CM if _same(free.what, f"{self.what} {now.called}") else ITSELF_CM)
        if itself and self.near_m < NEAR_M:
            free = replace(free, cm=max(free.cm, toes + going.SPARE_CM))
        return replace(free, somebody=itself, feet=feet)

    def _blocks(self, place: tuple) -> bool:
        """Also what stands right before the thing, when he has come up to it and it keeps him from where he wants to stand: then
        he comes from another side."""
        free = self.free.cm - self._gone(place)[0] - going.SPARE_CM
        return super()._blocks(place) or (self.rounds and bool(self.free.what) and not self.free.somebody
                                          and free < going.LEAST_CM <= self._way(place))

    def _held(self, at: tuple[float, float, float], far: float) -> bool:
        """He has taken some steps, and it is hardly any nearer: he pushes against something that his eyes don't see."""
        was, first = self.first
        far_then = math.dist(was, first)
        ux, uy = (first[0] - was[0]) / far_then, (first[1] - was[1]) / far_then
        went, further = ((x - a) * ux + (y - b) * uy for (x, y), (a, b) in ((at[:2], was), (self.it, first)))
        return 100 * further > max(going.SPARE_CM, 100 * HELD * went + BLURS_CM * far ** 2)

    def from_here(self) -> Seen:
        """Where it is from where he stands now."""
        return _from(self.eyes, self.seen, self.it, self.stands)


def _from(eyes: Eyes, seen: Seen, it: tuple[float, float], stands: tuple[float, float, float]) -> Seen:
    """Where it is from where he stands now, when it lies there. Both as `now().place` counts."""
    far, off = towards(stands, it)
    up = math.degrees(math.atan2((seen.far or UNKNOWN_M) * math.tan(math.radians(seen.up)), far))
    return replace(seen, far=seen.far and far, left=eyes.heading + off, up=up)


def _same(one: str, other: str) -> bool:
    """"a black book" is the black book and a chair leg belongs to the chair, but a green book is another one."""
    a, b = (set(re.findall(r"[a-z]+", words.lower())) for words in (one, other))
    return bool(a & b - SMALL_WORDS) and (bool(a & b & INKS) or not a & INKS or not b & INKS)
