"""Before he walks up to somebody he looks down: how far is the floor in front of him free, and where do they stand?

    from teddypi.motion.way import ahead
    free = ahead(Turning(BodyClient()))      # about 6 s, his head stays down; 3 s for the next look
    free.cm, free.what                       # 42.0, "a black cable"
    free.feet                                # (1.31, -4.0): metres to them, degrees to his left; None = not in the picture

The edges of a strip as wide as he is are drawn over his picture, from the tips of his feet on, with a mark every 10 cm, and
a quick model says how far it shows nothing but carpet. It need not guess any distance for that, it reads it off. It also
points at somebody's feet: how far away a point of the floor is follows from how high he holds his eyes, so that is no guess
either. What lies less than 15 cm from his toes he does not see. tools/way_eval.py tries both in drawn rooms.

For something else than walking the strip can be wider: `ahead(turning, "lie down on his front", half=0.36)`. Beside his
toes he sees only 22 cm to his right and 32 to his left, further away more, and never what is behind him.

He need not stand still for it (`passing`): he takes the calmest picture of a whole step. What his joints and his balance said
right then tells how he held his eyes, and in simulated walks that put a line on the floor 80 cm before his toes in the right
place to 2 or 3 cm, to 5 in nine of ten pictures, and to 9 with his longest strides; at 50 cm it is less than half as much, so
he looks again when he is nearer. In dim light one picture is not enough, so there he has to stop.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np

from teddypi.core.client import BodyError
from teddypi.motion.around import Turning, View, _jpeg, arrived, pixels, sight
from teddypi.teddyd.place import BRIGHT, BRIGHTER, DARK, MOST, seen_from

TILT = -32.0  # of his head, degrees: so he sees the floor from 17 cm before his toes to 2.2 m
TOES, HALF, MARK = 0.055, 0.10, 0.025  # metres: the tips of his feet ahead of the middle of his soles; half the strip; a mark
LINES, BLIND_CM = range(20, 90, 10), 18  # cm from the tips of his feet; what lies nearer than that he may not see any more
ASIDE_DEG = 20.0  # so far to one side the strip may lead at most
YELLOW, BLACK = (0, 255, 255), (0, 0, 0)
FLAT_DEG = 4.0  # so little below the horizon the floor is 5 m away: that is nobody's feet
WAIT_S, HOLD_S = 20, 12  # for the model; and he keeps his knees bent so long, to walk as soon as he knows
ASK = """This is what Teddy, a robot 37 cm tall, sees when he looks down at the floor in front of him. He wants to \
{wants} and has to stay on {place}. The two yellow lines were drawn over his picture afterwards. Between them is the strip \
of floor that he needs for that. The marks beside it say how many cm it is from the tips of his feet to that height of the \
picture. Follow the strip from its lower end up: how far does it show nothing but {place}, flat and free? It ends at the \
first thing that lies or stands in it or reaches into it, however flat, a cable too, and where {place} ends."""
FREE = {
    "type": "object", "additionalProperties": False,
    "required": ["clear", "what", "free_cm", "somebody", "feet_x", "feet_y"],
    "properties": {
        "clear": {"type": "boolean", "description": "the floor in the strip can be made out"},
        "what": {"type": "string", "description": "what ends it, in two to five words with the article: \"a black cable\", "
                                                  "\"the end of the carpet\". \"\" when all of the strip is free"},
        "free_cm": {"type": "integer", "description": f"how far it is free, read off the marks: {LINES[-1]} when all of it "
                                                      "is, 0 when not even its lower end is"},
        "somebody": {"type": "boolean", "description": "what ends it is a person or an animal, or a part of one"},
        "feet_x": {"type": "integer", "description": "where the nearest person stands, no matter whether in the strip: the "
                                                     "point of the floor between the tips of their feet. How far that is from "
                                                     "the left edge of the picture, in thousandths of its width. -1 when no "
                                                     "feet are in the picture"},
        "feet_y": {"type": "integer", "description": "the same from the upper edge, in thousandths of the picture's height"}}}


@dataclass
class Free:
    cm: float = math.inf  # so far the floor in front of his toes is free
    what: str = ""  # and what is there; "" = nothing as far as he sees
    somebody: bool = False
    feet: tuple[float, float] | None = None  # of whoever is there: metres from the middle of his soles, degrees to his left
    at: tuple[float, float, float] | None = None  # where he stood when he saw that, as `now().place` counts
    off: float = 0.0  # so many degrees to his left the strip leads


def ahead(turning: Turning, wants: str = "walk straight ahead", half: float = HALF,
          ask: Callable[[str, bytes], dict] | None = None, seen: Callable[[], None] | None = None,
          on: str | None = None, to: tuple[float, float] | None = None, passing: bool = False) -> Free:
    """The floor in front of him, `half` metres to each side, as he sees it when he looks down. BodyError when he cannot:
    his neck is locked, his camera is gone, it is too dark, no model answers. Ended when somebody wants something else of
    him meanwhile. seen: called as soon as he has his picture and only somebody has to read it, so he may move. None: he
    waits for that with his knees bent, to walk at once. on: what he has to stay on; None: the "walking place" of his
    settings. to: the spot he walks to, metres as `now().place` counts: the strip leads there. passing: he walks, with his
    head down already, and does not stop for it."""
    from teddypi.home import settings

    if passing:
        view = turning.passing()
        if not arrived(view.tilt, TILT) or _light(view) < BRIGHT:
            raise BodyError("I can't see the floor clearly while I walk")
    else:
        if seen is None:
            turning.bend(HOLD_S)
        view = turning.view() if arrived(turning.tilt, TILT) else turning.glance(tilt=TILT)
        view = replace(view, bgr=_lit(turning, view))
    if seen:
        seen()
    off = max(-ASIDE_DEG, min(ASIDE_DEG, towards(view.place, to)[1])) if to else 0.0
    said = (ask or _ask)(ASK.format(wants=wants, place=on or settings.place()), _jpeg(replace(view, bgr=drawn(view, half, off))))
    if not said["clear"]:
        raise BodyError("I can't make out the floor in front of me")
    return Free(float(min(LINES[-1], max(0, said["free_cm"]))), said["what"].strip().rstrip("."), said["somebody"],
                place(view, said["feet_x"] / 1000, said["feet_y"] / 1000) if said["feet_x"] >= 0 else None, view.place, off)


def towards(at: tuple[float, float, float], spot: tuple[float, float]) -> tuple[float, float]:
    """From where he stands to this spot, both as `now().place` counts: metres, and degrees to his left."""
    x, y = spot[0] - at[0], spot[1] - at[1]
    return math.hypot(x, y), (math.degrees(math.atan2(y, x)) - at[2] + 180) % 360 - 180


def _ask(prompt: str, jpeg: bytes) -> dict:
    from teddypi.mind.models import NoModel, ask

    try:
        return ask(prompt, [jpeg], FREE, job="look", timeout=WAIT_S)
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


def place(view: View, x: float, y: float) -> tuple[float, float] | None:
    """The other way round: where on the floor is what he sees there (0 to 1 from the left and from the top)? Metres from the
    middle of his soles, degrees to his left. None: nowhere on it."""
    side, up = sight(x, y, view)
    if up > -FLAT_DEG:
        return None
    ahead, left, high = seen_from(view.up, view.pan, view.tilt, view.joints)
    far, side = high / math.tan(math.radians(-up)), math.radians(view.pan + side)
    ahead, left = ahead + far * math.cos(side), left + far * math.sin(side)
    return math.hypot(ahead, left), math.degrees(math.atan2(left, ahead))


def drawn(view: View, half: float = HALF, off: float = 0.0) -> np.ndarray:
    """His picture with the strip on it, which leads so many degrees to his left."""
    import cv2

    out, along = view.bgr.copy(), np.linspace(0, LINES[-1] / 100, 80) + TOES
    lines = [(along, np.full_like(along, side)) for side in (half, -half)]
    lines += [(np.full(2, cm / 100 + TOES), side * np.array([half, half + MARK])) for side in (1, -1) for cm in LINES]
    shown, c, s = [], math.cos(math.radians(off)), math.sin(math.radians(off))
    for ahead, left in lines:
        x, y, seen = spot(view, c * ahead - s * left, s * ahead + c * left)
        shown.append(np.stack([x, y], 1)[seen].round().astype(np.int32))
    for ink, wide, letter in ((BLACK, 3, 4), (YELLOW, 1, 1)):
        for points in shown:
            cv2.polylines(out, [points], False, ink, wide, cv2.LINE_AA)
        for cm, points in zip(LINES, shown[-len(LINES):], strict=True):  # to his right
            if len(points):
                cv2.putText(out, str(cm), (int(points[-1][0]) + 5, int(points[-1][1]) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                            ink, letter, cv2.LINE_AA)
    return out
