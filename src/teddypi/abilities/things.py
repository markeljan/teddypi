"""Finding things: he looks for what somebody names, looks at it, points at it, or walks up to it.

Google's robotics model (job `point` in mind/models.py) points at the thing in his own picture, and at the place where it
stands on the floor. From how high he holds his eyes follows how far away that is and in which direction, so neither is a
guess. He asks for the next look while his head turns, and what he does with his feet he checks with a new picture after
every few steps. How well each model points: tools/model_eval/run.py, sets `find` and `photo`.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, replace

from teddypi.abilities import AbilityError, ability, page, stopped
from teddypi.core.client import BodyClient, BodyError
from teddypi.mind.models import NoModel, ask
from teddypi.motion import going, neck, way
from teddypi.motion.around import UPRIGHT_DEG, Ended, Turning, View, _jpeg, measured, sight

LEVEL = -12.0  # of his head: like that he sees the floor from 35 cm on, and what stands on a low table
AHEAD, LOW, HIGH = (0.0, 0.5, -0.5, 1.0, -1.0), -35.0, 10.0  # looks, as shares of how far his neck goes to a side
WIDEST = 45.0  # no use in turning his head further than this: his eyes see 37 degrees to each side
STOPS = (100.0, -100.0)  # of his whole body, when it is nowhere in front of him
BESIDE_DEG = 15.0  # so far beside where his neck ends he still has it well in his picture
NEAR_M = 0.27  # from the middle of his soles to where it stands: a good hand's breadth before his toes
ARM_DEG, ASIDE_DEG = 25.0, (60.0, 120.0)  # so far to a side he points ahead, and here straight to the side
LOOKS = 14  # for one walk
EARLY_CM, AROUND_DEG, AROUND_CM = 32, 38.0, 28.0  # so far before something that is in his way he turns aside, and walks past it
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

    def off(self, seen: Seen) -> float:
        """How far to his left it is now, degrees."""
        return (seen.left - self.heading + 180) % 360 - 180


def _begin() -> Eyes:
    him = BodyClient()
    eyes = Eyes(him, lambda: him._may_go(going.TURN))
    if (now := him.now()).tilt > UPRIGHT_DEG or now.sitting or now.kneeling:
        eyes.act("stand")  # from there he sees only half of the room
    return eyes


def seek(eyes: Eyes, what: str) -> Seen | None:
    """First where he looks now, then with his head to all sides, then with all of him. He goes on turning his head while the
    model still looks at the last picture."""
    low, high = neck.limits()["pan"] if eyes.neck_turns else (0.0, 0.0)
    shares = AHEAD if min(high, -low) > 20 else AHEAD[:1] + AHEAD[3:] if eyes.neck_turns else AHEAD[:1]
    pool, asked = ThreadPoolExecutor(3), []

    def found(view: View | None = None) -> Seen | None:
        """What the model has seen by now; without a new picture: in all of them."""
        if view is not None:
            asked.append(pool.submit(spot, what, view))
        for one in list(asked):
            if view is None or one.done():
                asked.remove(one)
                if got := one.result():
                    return got
        return None

    try:
        if got := found(eyes._seen()):
            return got
        for stop in (0.0, *STOPS):
            try:
                if stop:
                    eyes.straighten()
                    eyes.to(stop)
            except BodyError:  # his cables, or no room: perhaps to the other side
                continue
            for share in shares:
                if stopped():
                    raise AbilityError("I stopped looking")
                pan = share * min(WIDEST, high if share > 0 else -low)
                try:
                    view = eyes.glance(pan if eyes.neck_turns else None, LEVEL)
                except BodyError:  # his neck does not get there
                    if share or not stop:
                        continue
                    view = eyes.view()
                if got := found(view):
                    return got
            if got := found():
                return got
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return None


def _find(eyes: Eyes, what: str) -> Seen:
    try:
        seen = seek(eyes, what)
    except Ended as e:
        raise AbilityError(str(e)) from e
    if seen is None:
        with suppress(BodyError, Ended):
            eyes.glance(0.0 if eyes.neck_turns else None, eyes.level)
        raise AbilityError(f"I looked everywhere I can from here, and I don't see {what}")
    _show(seen)
    return seen


def _show(seen: Seen) -> None:
    """What he found, with a ring around it, for his page."""
    import cv2

    picture, (h, w) = seen.view.bgr.copy(), seen.view.bgr.shape[:2]
    at = round(seen.x * w), round(seen.y * h)
    for ink, wide in (((0, 0, 0), 5), ((0, 230, 255), 2)):
        cv2.circle(picture, at, 26, ink, wide, cv2.LINE_AA)
    cv2.imwrite(str(page() / "last_found.jpg"), picture)


def _look_at(eyes: Eyes, seen: Seen, turn: bool = False) -> None:
    """His head turns to it, and with `turn` all of him where his neck does not go so far."""
    low, high = neck.limits()["pan"] if eyes.neck_turns else (0.0, 0.0)
    with suppress(BodyError):
        if turn and not low - BESIDE_DEG < eyes.off(seen) < high + BESIDE_DEG:
            eyes.to(eyes.heading + eyes.off(seen))
    with suppress(BodyError):
        pan = min(high, max(low, eyes.off(seen)))
        eyes.glance(pan if eyes.neck_turns else None, min(HIGH, max(LOW, seen.up)))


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
    head, and all of you if need be, 2 to 40 seconds, and get to know where it is and how far away."""
    eyes = _begin()
    seen = _find(eyes, what)
    try:
        _look_at(eyes, seen, turn=True)
    except Ended as e:
        raise AbilityError(str(e)) from e
    return _says(eyes, seen)


@ability
def point_at_thing(what: str) -> dict:
    """Point with your arm at something that somebody names: "point at the door", "show me where the plant is". what: the thing
    in their words. You look for it first."""
    eyes = _begin()
    seen = _find(eyes, what)
    try:
        off = eyes.off(seen)
        if ARM_DEG < abs(off) and not ASIDE_DEG[0] < abs(off) < ASIDE_DEG[1]:
            with suppress(BodyError):  # his cables do not let him: then as well as he can from here
                eyes.to(eyes.heading + off)
        _look_at(eyes, seen)
        off = eyes.off(seen)
        side = "left" if off > 0 else "right"
        eyes.act(f"point_{side}" if abs(off) > 45 else f"point_forward_{side}")
    except Ended as e:
        raise AbilityError(str(e)) from e
    return _says(eyes, seen) | {"pointed": True}


@ability
def go_to_thing(what: str) -> dict:
    """Walk up to something that somebody names and stop in front of it: "go to the red ball", "walk over to the box". what: the
    thing in their words. You look for it first, look at the floor on the way, and go around what is in between. Up to two
    minutes. (To a person: `go`, "come here".)"""
    eyes = _begin()
    seen = _find(eyes, what)
    try:
        seen, cm = walk_to(eyes, what, seen)
        _look_at(eyes, seen)
    except Ended as e:
        raise AbilityError(str(e)) from e
    return {"there": seen.called, "walked_cm": round(cm)}


def walk_to(eyes: Eyes, what: str, seen: Seen) -> tuple[Seen, float]:
    """Up to it: how he saw it last, and how many cm he walked. AbilityError or BodyError: why he is not there."""
    walked, detours = 0.0, 0
    cm, sure = None, False  # his last walk, and whether he saw before it how far it was
    pool = ThreadPoolExecutor(1)
    try:
        for _ in range(LOOKS):
            if stopped():
                raise AbilityError("I stopped on the way")
            if abs(off := eyes.off(seen)) > going.ASTRAY_DEG:
                eyes.to(eyes.heading + off)
            asked: list[Future] = []

            def both(prompt: str, jpeg: bytes, asked=asked) -> dict:
                """In one picture: how far the floor is free, and where the thing stands."""
                asked.append(pool.submit(spot, what, eyes.last))
                return way._ask(prompt, jpeg)

            free = way.ahead(eyes, f"walk up to {what}", ask=both)
            now = asked[0].result()
            if now is None or now.far is None:  # too far away for a look at the floor, or right before his feet
                if seen.far is not None and seen.far <= NEAR_M + 0.1:
                    return seen, walked
                now = spot(what, eyes.glance(0.0 if eyes.neck_turns else None, LEVEL))
                if now is None:
                    raise AbilityError(f"I don't see {what} any more")
            each = eyes.per_count.setdefault(going.AHEAD, 100 * measured(going.AHEAD))
            held = cm is not None and (cm < each / 2 or sure and now.far is not None and 100 * (now.far - seen.far) > max(8, 0.6 * cm))
            sure, cm, seen = now.far is not None, None, now if now.far is not None else replace(now, far=UNKNOWN_M)
            left_cm = 100 * (seen.far - NEAR_M)
            if left_cm < each / 2:
                return seen, walked
            if held:  # he has walked and is no nearer: he pushes against something that his eyes don't see
                if (detours := detours + 1) > 3:
                    raise AbilityError(f"something holds me, and I don't get any nearer to {what}")
                walked += (cm := _around(eyes, "what holds me"))
                seen = _nearer(eyes, seen, cm)
                continue
            if abs(eyes.off(seen)) > going.ASTRAY_DEG:
                continue
            itself = 100 * (seen.far - way.TOES) <= free.cm + (NAMED_CM if _same(free.what, f"{what} {seen.called}") else ITSELF_CM)
            room = free.cm - (going.SPARE_CM if itself else EARLY_CM)
            if room >= each:
                cm = going._walk(eyes, going.AHEAD, min(left_cm, room), free)
            elif itself:
                return seen, walked
            elif (detours := detours + 1) > 3:
                raise AbilityError(f"{free.what or 'something'} is in my way, and I don't get around it")
            else:
                cm = _around(eyes, free.what or "something")
            walked += cm
            seen = _nearer(eyes, seen, cm)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    raise AbilityError(f"I walked and walked, and I am still not at {what}")


def _same(one: str, other: str) -> bool:
    """"a black book" is the black book and a chair leg belongs to the chair, but a green book is another one."""
    a, b = (set(re.findall(r"[a-z]+", words.lower())) for words in (one, other))
    return bool(a & b - SMALL_WORDS) and (bool(a & b & INKS) or not a & INKS or not b & INKS)


def _around(eyes: Eyes, obstacle: str) -> float:
    """Past what is in his way, on the side where there is more floor. How far he walked, cm."""
    began, best = eyes.heading, (0.0, 0.0, way.Free(0.0))
    for side in (AROUND_DEG, -AROUND_DEG):
        with suppress(BodyError):
            eyes.to(began + side)
            free = way.ahead(eyes, f"walk past {obstacle}")
            if free.cm > best[0]:
                best = free.cm, began + side, free
            if free.cm >= AROUND_CM + EARLY_CM:
                break
    if best[0] < AROUND_CM / 2 + going.SPARE_CM:
        raise AbilityError(f"{obstacle} is in my way, and I don't get around it")
    eyes.to(best[1])
    return going._walk(eyes, going.AHEAD, AROUND_CM, best[2])


def _nearer(eyes: Eyes, seen: Seen, cm: float) -> Seen:
    """Where it is after he has walked so far the way he faces."""
    off = math.radians(eyes.off(seen))
    ahead, left = seen.far * math.cos(off) - cm / 100, seen.far * math.sin(off)
    return replace(seen, far=math.hypot(ahead, left), left=eyes.heading + math.degrees(math.atan2(left, ahead)))
