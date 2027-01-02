"""Before he walks up to somebody he looks down: how far is the floor in front of him free, and where do they stand?

    from teddypi.motion.way import ahead
    free = ahead(Turning(BodyClient()))      # about 6 s, his head stays down; 3 s for the next look
    free.cm, free.what                       # 42.0, "a black cable"
    free.feet                                # (1.31, -4.0): metres to them, degrees to his left; None = not in the picture

The edges of a strip as wide as he is are drawn over his picture, from the tips of his feet on, with a mark every 10 cm, and
a model says how far it shows nothing but carpet. It need not guess any distance for that, it reads it off. It also
points at somebody's feet: how far away a point of the floor is follows from how high he holds his eyes, so that is no guess
either. tools/way_eval.py tries both in drawn rooms.

What lies less than 15 cm from his toes he does not see. `ahead(turning, near=True)` is a look right before them, from
NEAR_BLIND_CM to 40 cm: when he has to know that before his first step (motion/going.py, `_first_his_toes`). Nearer than that he
sees nothing, however low his head: his own chest is before his eyes then. To his sides his shoulders are before the strips of
`past`, up to 25 to 55 cm from his toes. All that is reckoned with the lab's model of him (tools/way_eval.py, `begins`).

Somebody may set him down on a table. There, and at the top of a stair, the strip ends at the edge (`drop`). He may miss it
where it looks the same below, as a stair with one even carpet does, and always when it is nearer to his toes than 18 cm, with
`near` than 8.

For something else than walking the strip can be wider: `ahead(turning, "lie down on his front", half=0.36)`. Beside his
toes he sees only 22 cm to his right and 32 to his left, further away more, and never what is behind him.

He need not stand still for it (`passing`): he takes the calmest picture of a whole step. What his joints and his balance said
right then tells how he held his eyes, and in simulated walks that put a line on the floor 80 cm before his toes in the right
place to 2 or 3 cm, to 5 in nine of ten pictures, and to 9 with his longest strides; at 50 cm it is less than half as much, so
he looks again when he is nearer. In dim light one picture is not enough, so there he has to stop.

Has somebody told him to step over what is in his way, he asks with over=True: then a cable that lies flat does not end the strip,
and `over` says where it crosses it. One that is thicker than THICK_MM ends it all the same: the marks are his ruler. For that
there is a question of its own, so that it changes nothing about the usual one.

    past(turning, "a red box", 38, (1.6, 0.0)).off   # -30.0: so far to his right he gets past the box, 38 cm before his toes

For that he looks at three strips of floor to each side of it, and a model reads the ones while he looks at the others.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from teddypi.core.client import BodyError
from teddypi.motion import neck
from teddypi.motion.around import Turning, View, _jpeg, _now, arrived, beside, pixels, sight, towards
from teddypi.teddyd.place import BRIGHT, BRIGHTER, DARK, MOST, seen_from

TILT = -32.0  # of his head, degrees, as his neck is told: so he sees the floor from 17 cm before his toes to 2.2 m
NEAR_TILT, NEAR_BLIND_CM = -45.0, 10  # ... and so as near to them as he can, from 8 cm on. With his head lower his own chest is
# before his eyes: at -55 it is 12
TOES, HALF, MARK = 0.055, 0.12, 0.025  # metres: the tips of his feet ahead of the middle of his soles; half the strip (his
# arms are 19 cm apart, and he sways); a mark
LINES, BLIND_CM = range(20, 90, 10), 18  # cm from the tips of his feet; what lies nearer than that he may not see any more
NEAR_LINES = range(10, 50, 10)  # ... in a look right before his toes
ASIDE_DEG = 20.0  # so far to one side the strip may lead at most
YELLOW, BLACK, WIDE_PX = (0, 255, 255), (0, 0, 0), 26  # so wide a number is, with some room
FLAT_DEG = 4.0  # so little below the horizon the floor is 5 m away: that is nobody's feet
WAIT_S, HOLD_S = 20, 12  # for the model; and he keeps his knees bent so long, to walk as soon as he knows
ABOVE = """What does not touch the floor in the strip, the bar between the legs of a chair, the front of a couch, a cable in the \
air, is nearer to him than the mark beside it says: read off the floor right below it, where its legs stand."""  # a bar 14 cm
# above the floor and 36 before his toes he sees beside the mark for 63, and that was the answer
ASK = """This is what Teddy, a robot 37 cm tall, sees when he looks down at the floor in front of him. He wants to \
{wants} and has to stay on {place}. The two yellow lines were drawn over his picture afterwards. Between them is the strip \
of floor that he needs for that. The marks beside it say how many cm it is from the tips of his feet to that height of the \
picture. Follow the strip from its lower end up: how far does it show nothing but {place}, flat and free? It ends at the \
first thing that lies or stands in it or reaches into it, however flat, a cable too, where {place} ends, and where it goes \
down, at the edge of a table or a step of a stair, also when it looks just the same below. """ + ABOVE
HIMSELF = """At the bottom of a picture he may see himself, his own chest or shoulder: smooth, of one color, sometimes a third \
of the picture and right across the strip. That is not in his way: begin where the floor begins behind it."""
SET_DOWN = """Somebody may have set him down on a table. Then he has to stay on its top: it comes right behind his own body, \
from one side of the picture to the other, now and then only as a narrow band. The strip begins on it and ends at its edge, \
which his lens shows bent."""
HANDS = """He walks with his hands held out in front of him, so his own arm or hand may reach into the picture from its edge: \
that is not in his way. Go by the floor beside it and behind it."""
OVER = """This time he has been told to step over cables. So a cable or a cord that lies flat on the floor does not end the \
strip after all: say under "over" where it crosses it and how thick it is, and follow the strip on behind it. One that lies in a \
heap still ends it, and so does one that hangs in the air: you know it by its shadow, a second, darker line that runs beside it."""
THICK_MM = 7  # what is thicker ends it as well: a cable of 8 throws him in 115 worlds of 192 (docs/MOVES.md)
LIFTED_DEG = -50.0  # of his shoulder: with an arm lifted further ahead than that his hand may be in his picture
READS = "how far it is free, read off the marks: {} when all of it is, 0 when not even its lower end is"
FREE: dict[str, Any] = {
    "type": "object", "additionalProperties": False,
    "required": ["clear", "what", "free_cm", "somebody", "drop", "feet_x", "feet_y"],
    "properties": {
        "clear": {"type": "boolean", "description": "the floor in the strip can be made out"},
        "what": {"type": "string", "description": "what ends it, in two to five words with the article: \"a black cable\", "
                                                  "\"the end of the carpet\". \"\" when all of the strip is free"},
        "free_cm": {"type": "integer", "description": READS.format(LINES[-1])},
        "somebody": {"type": "boolean", "description": "what ends it is a person or an animal, or a part of one"},
        "drop": {"type": "boolean", "description": "it goes down where it ends: at the edge of a table, at a step of a stair"},
        "feet_x": {"type": "integer", "description": "where the nearest person stands, no matter whether in the strip: the "
                                                     "point of the floor between the tips of their feet. How far that is from "
                                                     "the left edge of the picture, in thousandths of its width. -1 when no "
                                                     "feet are in the picture"},
        "feet_y": {"type": "integer", "description": "the same from the upper edge, in thousandths of the picture's height"}}}

GROUND = {"stands_on": {"type": "string", "description": (
    "what he stands on, in two to five words: \"a carpet\", \"the top of a wooden table\". Not his own body at the bottom of the "
    "picture, but what comes right behind it, from one side to the other")}}  # whoever has to say that first does not take the
# table under him for a thing in his way
CABLES = {"over": {
    "type": "array", "description": "the cables and cords that he steps over before the strip ends, the nearest first. Empty "
                                    "when there are none",
    "items": {"type": "object", "additionalProperties": False, "required": ["what", "from_cm", "to_cm", "thick_mm"], "properties": {
        "what": {"type": "string", "description": "in two to five words with the article: \"a black cable\""},
        "from_cm": {"type": "integer", "description": "where it is nearest to him between the two lines, read off the marks"},
        "to_cm": {"type": "integer", "description": "and where it is furthest from him between them"},
        "thick_mm": {"type": "integer", "description": f"how thick it is. Each mark beside the strip is {1000 * MARK:.0f} mm "
                                                       "long on the floor: compare it with the nearest one"}}}}}


def _first(more: dict, lines: Sequence[int]) -> dict:
    """The same answer, but he says this before all else, and sees so far."""
    return FREE | {"required": [*more, *FREE["required"]], "properties": more | FREE["properties"] | {
        "free_cm": {"type": "integer", "description": READS.format(lines[-1])}}}


FREE_NEAR = _first(GROUND, NEAR_LINES)
WAYS = """The {many} pictures show what Teddy, a robot 37 cm tall, sees when he looks down at the floor around him. This is in his \
way: {what}. He wants to walk past it and has to stay on {place}. The two yellow lines were drawn over each picture afterwards. \
Between them is a strip of floor that he could walk on. The marks on the lines say how many cm of the strip it is from the tips \
of his feet to there. Follow the strip in each picture from its lower end up: how far does it show nothing but {place}, flat and \
free? It ends at the first thing that lies or stands in it or reaches into it, however flat, a cable too, where {place} ends, \
and where it goes down, at the edge of a table or a step of a stair, also when it looks just the same below. """ + ABOVE + """ \
""" + HIMSELF + """ \
Answer for each of the {many} pictures, in their order."""
STRIPS = {
    "type": "object", "additionalProperties": False, "required": ["strips"],
    "properties": {"strips": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": (parts := ["clear", "what", "free_cm"]),
        "properties": {part: FREE["properties"][part] for part in parts}}}}}
SIDE_DEG = 30.0, 55.0, 80.0  # so far to each side he looks for a way past something
SEEN_DEG = -18.0, 30.0  # a strip that leads from here to there beside where his head points is all in his picture (his lens
# sees 33 degrees to the right and 43 to the left), with the numbers beside it
SHORT_DEG = 10.0  # when his neck turns no more than this too little for that, he still sees most of it
WAY_CM, MORE = 50, 0.02  # a shorter strip leads past nothing. Each is so many metres wider than he needs, to each side


@dataclass
class Free:
    cm: float = math.inf  # so far the floor in front of his toes is free
    what: str = ""  # and what is there; "" = nothing as far as he sees
    somebody: bool = False
    feet: tuple[float, float] | None = None  # of whoever is there: metres from the middle of his soles, degrees to his left
    at: tuple[float, float, float] | None = None  # where he stood when he saw that, as `now().place` counts
    off: float = 0.0  # so many degrees to his left the strip leads
    drop: bool = False  # there it goes down: he stands on a table, or at the top of a stair
    over: tuple[tuple[float, float, str], ...] = ()  # what he steps over before that: from so many cm to so many, and what it is


def ahead(turning: Turning, wants: str = "walk straight ahead", half: float = HALF,
          ask: Callable[..., dict] | None = None, seen: Callable[[], None] | None = None,
          on: str | None = None, to: tuple[float, float] | None = None, passing: bool = False, near: bool = False,
          over: bool = False) -> Free:
    """The floor in front of him, `half` metres to each side, as he sees it when he looks down. BodyError when he cannot:
    his neck is locked, his camera is gone, it is too dark, no model answers. Ended when somebody wants something else of
    him meanwhile. seen: called as soon as he has his picture and only somebody has to read it, so he may move. None: he
    waits for that with his knees bent, to walk at once. on: what he has to stay on; None: the "walking place" of his
    settings. to: the spot he walks to, metres as `now().place` counts: the strip leads there. passing: he walks, with his
    head down already, and does not stop for it. near: the strip begins NEAR_BLIND_CM before his toes, and ends after 40.
    over: a cable that lies flat does not end it, he has been told to step over that (`Free.over`)."""
    from teddypi.home import settings

    tilt, lines = (NEAR_TILT, NEAR_LINES) if near else (TILT, LINES)
    if passing:
        view = turning.passing(TILT)
        if _light(view) < BRIGHT:
            raise BodyError("I can't see the floor clearly while I walk")
    else:
        if seen is None:
            turning.bend(HOLD_S)
        view = turning.view() if arrived(turning.tilt, tilt) else turning.glance(tilt=tilt)
        if not _shows(view.pan, _leads(view, to)):  # his head is still turned to the side
            view = turning.looks(0.0, tilt)
        view = replace(view, bgr=_lit(turning, view))
    if not _shows(view.pan, off := _leads(view, to)):
        raise BodyError("I can't see the floor in front of me, my head is turned to the side")
    if seen:
        seen()
    asks, how = ASK.format(wants=wants, place=on or settings.place()), {}
    if any((view.joints or {}).get(f"{side}_shoulder_pitch", 0.0) < LIFTED_DEG for side in ("left", "right")):
        asks = f"{asks} {HANDS}"
    if near:
        asks, how = f"{asks} {HIMSELF} {SET_DOWN}", {"schema": FREE_NEAR}
    if over:
        asks, how = f"{asks} {OVER}", {"schema": _first((GROUND if near else {}) | CABLES, lines)}
    said = (ask or _ask)(asks, _jpeg(replace(view, bgr=drawn(view, half, off, lines))), **how)
    if not said["clear"]:
        raise BodyError("I can't make out the floor in front of me")
    free = Free(float(min(lines[-1], max(0, said["free_cm"]))), said["what"].strip().rstrip("."), said["somebody"],
                place(view, said["feet_x"] / 1000, said["feet_y"] / 1000) if said["feet_x"] >= 0 else None, view.place, off,
                bool(said["what"]) and said.get("drop", False))
    for one in sorted(said.get("over", ()), key=lambda one: one["from_cm"]):
        begins, ends, what = float(one["from_cm"]), float(max(one["from_cm"], one["to_cm"])), one["what"].strip().rstrip(".")
        if begins >= free.cm:
            break
        if one["thick_mm"] > THICK_MM:
            thick = what if "thick" in what else "a thick " + re.sub(r"^(?:an?|the) ", "", what)
            return replace(free, cm=begins, what=thick, somebody=False, drop=False)
        free.over += (begins, ends, what),
    return free


def _leads(view: View, to: tuple[float, float] | None) -> float:
    """So many degrees to his left the strip leads to that spot, no further aside than his steps can bring him."""
    return max(-ASIDE_DEG, min(ASIDE_DEG, towards(view.place, to)[1])) if to else 0.0


def _shows(pan: float, off: float) -> bool:
    """Is a strip that leads so far to his left in the picture, or hardly out of it, while his head points there?"""
    return SEEN_DEG[0] - SHORT_DEG <= off - pan <= SEEN_DEG[1] + SHORT_DEG


def past(turning: Turning, what: str, cm: float, to: tuple[float, float], side: int = 0, on: str | None = None) -> Free:
    """The strip of floor that leads him past what is in his way, so many cm before his toes, and takes him the least out of
    it. to: the spot he walks to, as `ahead` wants it. side: rather to this one, 1 left, -1 right. BodyError: he sees none. His
    head points straight ahead again when he knows."""
    off = towards(_now(turning.body).place, to)[1]  # none of his walks ends exactly the way he wants to go
    # so near to it even the narrowest thing reaches into a strip that leads him only a little aside
    degs = [deg for deg in SIDE_DEG if math.sin(math.radians(deg)) * (cm / 100 + TOES) >= HALF + MORE] or SIDE_DEG[-1:]
    turning.bend(1.5 * HOLD_S)
    reads, free, why = [], [], None
    for goes in (side or 1, -(side or 1)):  # a model reads the one side while he looks at the other
        leads = [off + goes * deg for deg in degs]
        low, high = max(leads) - SEEN_DEG[1], min(leads) - SEEN_DEG[0]  # his head points between these, no further than it has to
        pan = min(max(turning.pan, low), high) if low < high else (low + high) / 2
        told = max(turning.goes[0], min(turning.goes[1], pan / neck.GOES))
        pan = neck.GOES * told  # his neck may not turn so far. Then he still sees most of what is a little outside of that
        leads = [lead for lead in leads if _shows(pan, lead)]
        if not leads:
            continue
        try:
            view = turning.looks(told, TILT)
        except BodyError:  # or it does not get there
            continue
        view = replace(view, bgr=_lit(turning, view))
        reads.append(beside(_read, [(view, lead) for lead in leads], what, on))
    turning.straighten(TILT)  # while they are read
    for read in reads:
        try:
            free += [strip for strip in read.result() if strip.cm >= WAY_CM]
        except BodyError as e:
            why = e
        if any(strip.cm == LINES[-1] and (abs(strip.off - off) < SIDE_DEG[1] or (strip.off - off) * side > 0) for strip in free):
            break  # there is no better one on the other side
    if not free:
        raise why or BodyError(f"{what} is in my way, and I see no way past it")
    return min(free, key=lambda strip: ((strip.off - off) * side < 0, strip.cm < LINES[-1], abs(strip.off - off), -strip.cm))


def _read(strips: list[tuple[View, float]], what: str, on: str | None) -> list[Free]:
    """How far each of them is free: a picture of his, and so many degrees to his left."""
    from teddypi.home import settings

    said = _ask(WAYS.format(many=len(strips), what=what, place=on or settings.place()),
                *(_jpeg(replace(view, bgr=drawn(view, HALF + MORE, off))) for view, off in strips), schema=STRIPS)["strips"]
    if len(said) != len(strips):
        raise BodyError("I can't make out the floor around me: the answer has mixed up my pictures")
    return [Free(float(min(LINES[-1], one["free_cm"])), one["what"].strip().rstrip("."), at=view.place, off=off)
            for (view, off), one in zip(strips, said) if one["clear"]]


def _ask(prompt: str, *jpegs: bytes, schema: dict = FREE) -> dict:
    from teddypi.mind.models import NoModel, ask

    try:
        return ask(prompt, jpegs, schema, job="floor", timeout=WAIT_S)
    except NoModel as e:
        raise BodyError(f"I can't make out the floor in front of me: {e}") from e


def _light(view: View) -> float:
    """How bright the floor is, of 255."""
    return float(view.bgr[len(view.bgr) // 2:].mean())


def _lit(turning: Turning, view: View) -> np.ndarray:
    """In the dark one picture is mostly noise, so he lays several on top of each other, like teddyd (`place.Exposure`)."""
    light = _light(view)
    if light < DARK:
        raise BodyError("it is too dark for me to see the floor")
    if light >= BRIGHT:
        return view.bgr
    total, n = view.bgr.astype(np.float32), min(MOST, math.ceil((BRIGHT / light) ** 2))
    for _ in range(n - 1):
        total += turning._seen().bgr
    return np.clip(total * (min(BRIGHTER, 2 * BRIGHT / light) / n), 0, 255).astype(np.uint8)


def spot(view: View, ahead_m, left_m) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Where in his picture he sees these places on the floor, metres ahead of the middle of his soles and to the left of
    it: x, y, and whether he sees them at all."""
    x, y, z = seen_from(view.up, view.pan, view.tilt, view.joints)
    far, side = np.asarray(ahead_m, float) - x, np.asarray(left_m, float) - y
    below = np.degrees(np.arctan2(z, np.hypot(far, side)))
    return pixels(view, view.heading - view.pan + np.degrees(np.arctan2(side, far)), -below)


def place(view: View, x: float, y: float, high: float = 0.0) -> tuple[float, float] | None:
    """The other way round: where on the floor is what he sees there (0 to 1 from the left and from the top)? Metres from the
    middle of his soles, degrees to his left. None: nowhere on it. high: so many metres above the floor it is."""
    side, up = sight(x, y, view)
    if up > -FLAT_DEG:
        return None
    ahead, left, eye = seen_from(view.up, view.pan, view.tilt, view.joints)
    far, side = (eye - high) / math.tan(math.radians(-up)), math.radians(view.pan + side)
    ahead, left = ahead + far * math.cos(side), left + far * math.sin(side)
    return math.hypot(ahead, left), math.degrees(math.atan2(left, ahead))


def drawn(view: View, half: float = HALF, off: float = 0.0, lines: Sequence[int] = LINES) -> np.ndarray:
    """His picture with the strip on it, which leads so many degrees to his left. The marks stand beside it, their numbers to
    his right. A line that his picture cuts off has marks and numbers in the strip instead: a model takes the lowest mark that
    it sees for the first one."""
    import cv2

    c, s, picture = math.cos(math.radians(off)), math.sin(math.radians(off)), view.bgr.copy()

    def seen(ahead, left) -> np.ndarray:
        x, y, shows = spot(view, c * ahead - s * left, s * ahead + c * left)
        return np.stack([x, y], 1)[shows].round().astype(np.int32)

    def marks(side: int, out: int = 1) -> list[tuple[int, np.ndarray, tuple[int, int]]]:
        """Those that he sees whole, each with the place of its number."""
        found = []
        for cm in lines:
            p = seen(np.full(2, cm / 100 + TOES), side * np.array([half, half + out * MARK]))
            if len(p) == 2 and 0 < (x := int(p[1][0]) + (-WIDE_PX if side * out > 0 else 5)) < picture.shape[1] - WIDE_PX + 5:
                found.append((cm, p, (x, int(p[1][1]) + 5)))
        return found

    along = np.linspace(0, lines[-1] / 100, 80) + TOES
    shown, numbers, whole = [seen(along, np.full_like(along, side * half)) for side in (-1, 1)], [], 0
    for side in -1, 1:  # the line to his right, the one to his left
        if cut := len(there := marks(side)) < len(lines):
            there = marks(side, -1)
        shown += [p for _, p, _ in there]
        numbers += there if cut or not whole else []
        whole += not cut
    for ink, wide, letter in ((BLACK, 3, 4), (YELLOW, 1, 1)):
        for points in shown:
            cv2.polylines(picture, [points], False, ink, wide, cv2.LINE_AA)
        for cm, _, at in numbers:
            cv2.putText(picture, str(cm), at, cv2.FONT_HERSHEY_SIMPLEX, 0.5, ink, letter, cv2.LINE_AA)
    return picture
