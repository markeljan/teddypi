"""A model that sees everything right in a drawn room (playroom.py), for rooms_trial.py --perfect. What is wrong on his maps with it is
wrong in his own code, and not in what his real models see; and it answers where nobody can reach those."""

from __future__ import annotations

import math
import re

import playroom
from teddypi.motion import around

HALF = {"the door": 0.42, "a picture on the wall": 0.3}  # metres to each side of their middle
HANGS_M = 0.44  # so high is a picture on the wall
PART_DEG = 8  # a wall of which he sees less is none


def _turn(deg: float) -> float:
    return (deg + 180) % 360 - 180


def _up(high: float, far: float) -> float:
    return math.degrees(math.atan2(high, far))


class Perfect:
    """`stands` tells it where he is, and `ask` answers what his maps ask a model (abilities/room_map)."""

    def __init__(self) -> None:
        self.room, self.at, self.views, real = None, (0.0, 0.0, 0.0), {}, around._jpeg

        def jpeg(view, *args, **more):
            got = real(view, *args, **more)
            self.views[got] = view
            return got
        around._jpeg = jpeg  # his abilities take it from there when they are read

    def stands(self, room: playroom.Room, at: tuple[float, float, float]) -> None:
        self.room, self.at = room, at

    def ask(self, prompt: str, images=(), schema=None, **_) -> dict:
        match schema and next(iter(schema["properties"])):
            case "things":
                return {"things": self._things(self.views[images[0]])}
            case "walls":
                return {"walls": self._walls(self.views[images[0]])}
            case "same":
                return {"same": _same(prompt)}
            case "room":
                return _which(prompt)
        raise ValueError(f"nobody has taught it to answer that: {prompt[:200]}")

    def _from(self, view) -> tuple[float, float, float]:
        """Where his eye is in the drawn room, and which way the picture faces there."""
        (x, y, deg), (ahead, left, _) = self.at, view.eye
        a = math.radians(deg)
        return x + ahead * math.cos(a) - left * math.sin(a), y + ahead * math.sin(a) + left * math.cos(a), view.faces + deg

    def _things(self, view) -> list[dict]:
        eye, high, (left, top), (right, bottom) = self._from(view), view.eye[2], *_ends(view)
        out, standing = [], {t.name: t for t in self.room.things}
        for name, place, upper in self.room.all_of_it():
            far, aside = self.room.far(place, eye)
            if not right + 4 < aside < left - 4:
                continue
            thing, hangs = standing.get(name), name not in standing
            half = thing.half if thing else HALF[name]
            near, beside = max(0.05, far - half) if thing else far, _up(half, far)
            low = upper - HANGS_M if hangs and name != "the door" else 0.0
            x1, y1 = _at(view, min(left, aside + beside), min(top, _up(upper - high, far)))
            x2, y2 = _at(view, max(right, aside - beside), max(bottom, _up(low - high, near)))
            x, y = (-1, -1) if hangs or (up := _up(-high, near)) < bottom + 1 else _at(view, aside, up)
            kind = "door" if name == "the door" else "furniture" if thing and thing.kind in playroom.BIG else "thing"
            out.append({"name": name, "kind": kind, "top": y1, "left": x1, "bottom": y2, "right": x2, "floor_y": y, "floor_x": x,
                        "guess_m": round(near, 2), "hangs": hangs, "on": ""})
        return out

    def _walls(self, view) -> list[dict]:
        x, y, faces = self._from(view)
        (left, _), (right, bottom), out, wall = *_ends(view), [], playroom.WALLS
        for a in playroom.SIDES.values():
            c, s = math.cos(a), math.sin(a)
            to, end = (self.room.far((wall * c - along * s, wall * s + along * c), (x, y, faces))[1] for along in (wall, -wall))
            for shift in (-360, 0, 360):  # from its right end to its left one, also behind him
                first, last = min(end + shift + (to - end) % 360, left - 2) - 1, max(end + shift, right + 2) + 1
                if first - last < PART_DEG - 2:
                    continue
                edges = []
                for high in (0.0, 2.5):
                    points = []
                    for aside in (first, last):
                        far = (wall - x * c - y * s) / math.cos(math.radians(aside + faces) - a)
                        px, py = _at(view, aside, up := _up(high - view.eye[2], far))
                        if bottom + 1 < up < view.end(px / 1000) - 1:
                            points.append({"x": px, "y": py})
                    edges.append(points if len(points) == 2 else [])
                out.append({"lower": edges[0], "upper": edges[1]})
        return out


def _ends(view) -> tuple[tuple[float, float], tuple[float, float]]:
    """Degrees to the left of where it faces, and above the horizon: of its upper left corner, and of its lower right one."""
    return tuple((aside - view.faces, up) for aside, up in (view.sight(0, 0), view.sight(1, 1)))


def _at(view, aside: float, up: float) -> tuple[int, int]:
    """In thousandths of the picture from the left and the top, as he asks for it."""
    (left, top), (right, bottom) = _ends(view)
    return round(1000 * (left - aside) / (left - right)), round(1000 * (top - up) / (top - bottom))


def _same(prompt: str) -> list[list[int]]:
    """What has the same name in nearly the same direction."""
    groups: list[list[tuple[int, str, float]]] = []
    for n, name, deg in re.findall(r"^(\d+): (.*?) \(\w+\), picture \d+, (-?\d+) degrees", prompt, re.M):
        one = int(n), name, float(deg)
        known = next((g for g in groups if g[0][1] == name and abs(_turn(g[0][2] - one[2])) < 25), None)
        if known is None:
            groups.append(known := [])
        known.append(one)
    return [[n for n, *_ in g] for g in groups if len(g) > 1]


def _which(prompt: str) -> dict:
    """The room that has most of the names, if it has nearly all of them."""
    def listed(text: str) -> dict[str, int]:
        names = [(name.partition(", on ")[0], int(n)) for n, name in re.findall(r"^(\d+): (.+)$", text, re.M)]
        return {name: n for name, n in names if [other for other, _ in names].count(name) == 1}
    now, *known = map(listed, re.split(r"^Room \d+, picture \d+:$", prompt.partition("What he sees now:")[2], flags=re.M))
    alike = [len(now.keys() & then.keys()) / max(1, len(now.keys() | then.keys())) for then in known]
    if not alike or max(alike) < 0.6:
        return {"room": 0, "same": []}
    n = alike.index(max(alike))
    return {"room": n + 1, "same": [{"now": now[name], "then": known[n][name]} for name in now.keys() & known[n].keys()]}
