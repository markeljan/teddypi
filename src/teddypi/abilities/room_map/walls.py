"""One tall picture for each way he looks, and the walls of the room from the edges he sees in them.

How far away a wall is follows from the edge where it meets the floor, and better from the one where it meets the ceiling: his
eyes are low, so that edge is much steeper above him. How high the ceiling is he finds out where he sees both. The walls of
most rooms stand square to each other, so all of them together say how the room is turned, and each is there only once.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from teddypi.motion import way
from teddypi.motion.around import View, pixels

LEFT, RIGHT, TOP, BOTTOM = 45.0, 36.0, 52.0, -50.0  # degrees around where he looks that a picture shows
PX = 10  # for each of them
CEILING_M, LOWEST_M, HIGHEST_M = 2.5, 2.0, 3.6  # a usual room, and what is no ceiling
BLUR, HIGH_BLUR = math.radians(1.0), 0.12  # so far off is an edge in a picture, and the height of the ceiling in metres
NEAR_PX, CLEAR = 18, 12.0  # an edge is looked for so far from where the model shows it, and has to stand out so much
END_DEG = 1.0  # and so near to the upper end of what he sees it is that end, and not the wall's
SQUARE_DEG = 25.0  # a wall that is no further off is square to the others
SAME_M, SAME = 0.4, 0.25  # two edges on one side of him are one wall when they are no further apart, in metres or of the way there
CORNER_DEG = 35.0  # so far beside what he saw of two walls their corner may be


@dataclass
class Look:
    """What he sees one way, from the floor before him to the ceiling."""

    bgr: np.ndarray
    faces: float  # degrees in the room, + = left, like his place
    eye: tuple[float, float, float]  # where his lens is in the room, metres
    ends: np.ndarray  # degrees above the horizon where his picture ends, for each column

    def sight(self, x: float, y: float) -> tuple[float, float]:
        """In which direction he sees that (0 to 1 from the left and the top): degrees in the room, and above the horizon."""
        return self.faces + LEFT - x * (LEFT + RIGHT), TOP - y * (TOP - BOTTOM)

    def end(self, x: float) -> float:
        return float(self.ends[min(len(self.ends) - 1, int(x * len(self.ends)))])


def look(views: list[View], at: tuple[float, float, float]) -> Look:
    """One picture out of those that he took one way, with his head low and high, standing `at`."""
    import cv2

    first = views[0]
    aside, up = np.meshgrid(np.arange(LEFT, -RIGHT, -1 / PX), np.arange(TOP, BOTTOM, -1 / PX))
    total, weight = np.zeros((*aside.shape, 3), np.float32), np.zeros(aside.shape, np.float32)
    for view in views:
        u, v, seen = pixels(view, first.heading + aside, up)
        w = np.where(seen, np.maximum(1 - np.abs(v / 480 - 0.5) * 1.9, 0.02) ** 4, 0).astype(np.float32)
        total += w[..., None] * cv2.remap(view.bgr, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR)
        weight += w
    ahead, left, high = map(float, way.seen_from(first.up, first.pan, first.tilt))
    c, s = math.cos(math.radians(at[2])), math.sin(math.radians(at[2]))
    seen = weight > 0
    return Look((total / np.maximum(weight, 1e-6)[..., None]).round().astype(np.uint8), at[2] + first.pan,
                (at[0] + c * ahead - s * left, at[1] + s * ahead + c * left, high),
                np.where(seen.any(0), TOP - seen.argmax(0) / PX, BOTTOM))


def _snapped(view: Look, x: float, y: float) -> float:
    """The model shows an edge to about a degree; the clearest one in his picture that is so near is the edge itself."""
    long, wide = view.bgr.shape[:2]
    across, down = round(x * (wide - 1)), round(y * (long - 1))
    part = view.bgr[max(0, down - NEAR_PX - 3):down + NEAR_PX + 4, max(0, across - 4):across + 5].astype(np.float32)
    lines = np.where((part.sum(2) > 0).all(1), part.mean((1, 2)), np.nan)  # black is where he sees nothing
    if len(lines) < 2 * NEAR_PX + 7:
        return y
    step = np.nan_to_num([abs(lines[i:i + 3].mean() - lines[i - 3:i].mean()) for i in range(3, len(lines) - 3)])
    return y if step.max() < CLEAR else (down - NEAR_PX + int(step.argmax()) - 0.5) / (long - 1)


def _seen(view: Look, points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """In which directions he sees these points of an edge. A wall that goes on above his picture has its end nowhere in it, but a
    model shows one there all the same."""
    return [(aside, up) for x, y in points for aside, up in [view.sight(x, _snapped(view, x, y))] if up < view.end(x) - END_DEG]


def _edge(view: Look, points: list[tuple[float, float]], high: float) -> list[tuple[float, np.ndarray, float]]:
    """Where in the room an edge is that runs `high` above the floor: for each point its direction, its place and how far off
    that may be."""
    out, above = [], high - view.eye[2]
    for aside, up in _seen(view, points):
        if up * above <= 0 or abs(up) < 3:
            continue
        far = above / math.tan(math.radians(up))
        off = math.hypot(far * far / abs(above) * BLUR + 0.02, HIGH_BLUR * far / above if above > 0 else 0)
        a = math.radians(aside)
        out.append((aside, np.array(view.eye[:2]) + far * np.array([math.cos(a), math.sin(a)]), off))
    return out


def ceiling(seen: list[tuple[Look, dict]]) -> float:
    """How high it is, by the walls of which he sees both edges."""
    found = []
    for view, wall in seen:
        floor = _edge(view, wall["floor"], 0.0)
        if len(floor) < 2 or max(off for *_, off in floor) > 0.6:
            continue
        (_, p, _), (_, q, _) = floor
        for aside, up in _seen(view, wall["top"]):
            if (far := _along(np.array(view.eye[:2]), aside, p, q)) and up > 3:
                found.append(view.eye[2] + far * math.tan(math.radians(up)))
    found = [h for h in found if LOWEST_M <= h <= HIGHEST_M]
    known = min(len(found), 4) / 2  # and a usual room counts as much as two looks
    return float((known * np.median(found) + CEILING_M) / (known + 1)) if found else CEILING_M


def _along(eye: np.ndarray, aside: float, p: np.ndarray, q: np.ndarray) -> float | None:
    """How far it is from his eye to the line through p and q in that direction. None: it is not there."""
    a, d = math.radians(aside), q - p
    ray, r = np.array([math.cos(a), math.sin(a)]), p - eye
    across = ray[0] * d[1] - ray[1] * d[0]
    if abs(across) < 0.05 * np.linalg.norm(d) or np.linalg.norm(d) < 1e-6:
        return None
    far = (r[0] * d[1] - r[1] * d[0]) / across
    return float(far) if far > 0 else None


def _turn(deg: float) -> float:
    return (deg + 180) % 360 - 180


def room(seen: list[tuple[Look, dict]]) -> tuple[list[dict], float]:
    """The walls, each once, and how high they are. `seen`: in which picture, and its edges {"floor": two points or none, "top":
    the same}. A wall: {"p", "q": its ends, "way": where it is from him, degrees}."""
    high, one = ceiling(seen), []
    if not seen:
        return [], high
    me = np.mean([view.eye[:2] for view, _ in seen], 0)
    for view, wall in seen:
        points = _edge(view, wall["floor"], 0.0) + _edge(view, wall["top"], high)
        sides = [np.array(p[1]) for p in points]
        if len(points) < 2:
            continue
        # the line of the surer edge says how the wall is turned
        edges = [e for e in (_edge(view, wall["top"], high), _edge(view, wall["floor"], 0.0)) if len(e) == 2]
        if not edges:
            continue
        p, q = (e[1] for e in min(edges, key=lambda e: e[0][2] + e[1][2]))
        if (long := float(np.linalg.norm(q - p))) < 0.1:
            continue
        faces = math.degrees(math.atan2(*(q - p)[::-1])) + 90
        if np.dot(np.mean(sides, 0) - me, _unit(faces)) < 0:
            faces += 180
        one.append({"faces": faces, "long": long, "points": points, "view": view})
    if not one:
        return [], high
    turned = np.sum([w["long"] * np.exp(4j * math.radians(w["faces"])) for w in one])
    square = math.degrees(np.angle(turned)) / 4
    walls: list[dict] = []
    for w in sorted(one, key=lambda w: -w["long"]):
        straight = square + 90 * round((w["faces"] - square) / 90)
        askew = abs(w["faces"] - straight) > SQUARE_DEG and any(  # one crooked look is a mistake, two that agree are a wall
            o is not w and o["view"] is not w["view"] and abs(_turn(o["faces"] - w["faces"])) < SQUARE_DEG / 2 for o in one)
        faces = w["faces"] if askew else straight
        n = _unit(faces)
        sums = [(float(np.dot(p - me, n)), 1 / max(0.03, off * abs(math.cos(math.radians(a - faces)))) ** 2) for a, p, off in w["points"]]
        weight = sum(k for _, k in sums)
        far, to = sum(d * k for d, k in sums) / weight, [_turn(a - faces) for a, *_ in w["points"]]
        if far <= 0.05:
            continue
        new = {"faces": faces, "far": far, "weight": weight, "from": max(-85.0, min(to)), "to": min(85.0, max(to))}
        for old in walls:
            over = min(old["to"], new["to"]) - max(old["from"], new["from"])
            if abs(_turn(old["faces"] - faces)) < 5 and (over > 0.4 * min(old["to"] - old["from"], new["to"] - new["from"])
                                                         or abs(old["far"] - far) < max(SAME_M, SAME * old["far"])):
                old["far"] = (old["far"] * old["weight"] + far * weight) / (old["weight"] + weight)
                old |= {"weight": old["weight"] + weight, "from": min(old["from"], new["from"]), "to": max(old["to"], new["to"])}
                break
        else:
            walls.append(new)
    walls.sort(key=lambda w: (w["faces"] + (w["from"] + w["to"]) / 2) % 360)
    for w in walls:
        w["p"], w["q"] = (me + w["far"] / math.cos(math.radians(a)) * _unit(w["faces"] + a) for a in (w["from"], w["to"]))
    for n, w in enumerate(walls):  # to the left of each is the next one, and where both go on they meet
        after = walls[(n + 1) % len(walls)]
        if after is w or abs(math.sin(math.radians(after["faces"] - w["faces"]))) < 0.5:
            continue
        corner = me + np.linalg.solve(np.stack([_unit(w["faces"]), _unit(after["faces"])]), [w["far"], after["far"]])
        to = math.degrees(math.atan2(*(corner - me)[::-1]))
        if abs(_turn(to - w["faces"] - w["to"])) < CORNER_DEG and abs(_turn(to - after["faces"] - after["from"])) < CORNER_DEG:
            w["q"] = after["p"] = corner
    return [{"p": w["p"], "q": w["q"], "way": w["faces"]} for w in walls], high


def _unit(deg: float) -> np.ndarray:
    return np.array([math.cos(math.radians(deg)), math.sin(math.radians(deg))])


def hit(eye: tuple, aside: float, walls: list[dict], spare_m: float = 0.15) -> tuple[float, dict] | None:
    """How far the wall is that he sees in that direction, and which."""
    found = []
    for w in walls:
        d = w["q"] - w["p"]
        if (far := _along(np.array(eye[:2]), aside, w["p"], w["q"])) is not None:
            along = float(np.dot(np.array(eye[:2]) + far * _unit(aside) - w["p"], d) / np.dot(d, d)) * np.linalg.norm(d)
            if -spare_m <= along <= np.linalg.norm(d) + spare_m:
                found.append((far, w))
    return min(found, key=lambda f: f[0], default=None)
