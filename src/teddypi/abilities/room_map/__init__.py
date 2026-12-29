"""The map of the room: what stands and hangs where, how far away and how big, seen with his own camera and kept until he maps
again.

Each way he looks low and high, and lays both pictures on top of each other (walls.py). In that one a model draws a box around
whatever is there and points at the floor under it, another one shows the edges of the walls. How far away a thing is follows
from how high he holds his eyes, or from the wall it hangs on; only where neither helps the model guesses, and the map says so.
Everything is kept in metres from where his cables were laid out, which is how he always knows where he stands himself. When
somebody sets him down elsewhere that begins anew, and then the map only knows what is beside what.
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path

from teddypi.abilities import AbilityError, ability, folder, on, page, stopped
from teddypi.abilities.room_map.walls import LEFT, RIGHT, Look, hit, look, room
from teddypi.abilities.things import HIGH, LEVEL, _back, _begin, _looks, _same
from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.files import keep, kept
from teddypi.mind.models import NoModel, ask
from teddypi.motion.around import UPRIGHT_DEG, Ended, View, _jpeg, wide

FAR_M = 6.0  # further away than this nothing is measured from so low down
FLAT_DEG = 3.0  # and nothing on the floor that is so little below the horizon
COVERED_DEG = 35.0  # so far to each side of a look the old map is replaced by what he sees now
BESIDE_M = 1.2  # what is no further from a thing than this tells where it is
CUT_DEG = 1.5  # so near to the upper end of what he sees a thing goes on above it
KINDS = ["door", "window", "furniture", "thing"]

TALL = """This is what Teddy, a robot 35 cm tall who stands on the floor, sees one way, from the floor before him up to the ceiling: \
two pictures of the camera in his head on top of each other, black where he sees nothing. """
SEES = TALL + """He draws a map of the room. List what stands, lies or hangs there and stays there: furniture, doors, windows, lamps, \
plants, boxes, what hangs on the walls (pictures, shelves, clocks, mirrors) and other things that somebody might ask for, the 14 most \
important at most, each once. No people and no animals, no floor, no carpet, no ceiling, no bare wall, nothing you are not sure of. \
He looks up at everything from below: follow legs up to what they carry before you name it, a seat with a back is a chair and no \
table. The box goes around all of the thing, from its lowest to its highest point. Name each as somebody would who lives there, \
with its colour where that helps ("the grey sofa")."""
MILLE = "in thousandths of the picture's "
THINGS = {
    "type": "object", "additionalProperties": False, "required": ["things"], "properties": {"things": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["name", "kind", "top", "left", "bottom", "right", "floor_y", "floor_x", "guess_m", "hangs", "on"],
        "properties": {
            "name": {"type": "string"}, "kind": {"type": "string", "enum": KINDS},
            "top": {"type": "integer", "description": f"upper edge of the box around it, {MILLE}height from the top"},
            "left": {"type": "integer", "description": f"left edge, {MILLE}width from the left"},
            "bottom": {"type": "integer"}, "right": {"type": "integer"},
            "floor_y": {"type": "integer", "description": "the point where it touches the floor, on the side that he sees, as y. -1 "
                                                          "when it does not stand on the floor or that point is hidden"},
            "floor_x": {"type": "integer", "description": "the same point as x, or -1"},
            "guess_m": {"type": "number", "description": "how far from the camera it is, your best guess in metres"},
            "hangs": {"type": "boolean", "description": "it is in the wall or flat on it: a door, a window, a picture, a socket"},
            "on": {"type": "string", "description": "what it stands on, if not the floor: \"the desk\". Else \"\""}}}}}}
EDGES = TALL + """Where are the walls of the room? For each wall in the picture show two points of its lower edge, where the wall itself \
or its skirting board meets the floor, and two of its upper edge, where it meets the ceiling or ends: as far apart as you see that edge, \
the left one first. Walls end in the corners of the room, so on both sides of a corner there are two different walls. The edge \
of a carpet is no wall: the floor goes on behind it up to the skirting board. Nor is the edge of furniture. Where an edge is hidden or \
not in the picture, its list is empty: do not guess."""
POINTS = {"type": "array", "description": "two points of it, or none", "items": {
    "type": "object", "additionalProperties": False, "required": ["y", "x"], "properties": {
        "y": {"type": "integer", "description": f"{MILLE}height from the top"},
        "x": {"type": "integer", "description": f"{MILLE}width from the left"}}}}
WALLS = {"type": "object", "additionalProperties": False, "required": ["walls"], "properties": {"walls": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["lower", "upper"],
    "properties": {"lower": POINTS, "upper": POINTS}}}}}
SAME = """Teddy, a robot, has turned on the spot and listed what he saw in each picture. The pictures overlap, so one thing can be \
in the list several times, under other names too. Which entries are the same thing? They are from different pictures, in nearly \
the same direction, and at a distance that fits (a guessed one may be far off). Two chairs side by side are two things.

{lines}"""
GROUPS = {"type": "object", "additionalProperties": False, "required": ["same"], "properties": {"same": {
    "type": "array", "description": "a list of numbers for each thing that is there more than once",
    "items": {"type": "array", "items": {"type": "integer"}}}}}


# ---- to make it ------------------------------------------------------------------------------------------------------


def _within(value: float) -> float:
    return min(1.0, max(0.0, value / 1000))


def placed(one: dict, view: Look, walls: list[dict]) -> dict | None:
    """Where in the room it is and how big, by its box in a picture. None: that box is none."""
    top, left, bottom, right = (_within(one[k]) for k in ("top", "left", "bottom", "right"))
    if right - left < 0.005 or bottom - top < 0.005:
        return None
    middle, eye = (left + right) / 2, view.eye
    (aside, over), (_, under) = view.sight(middle, top), view.sight(middle, bottom)
    (first, _), (last, _) = view.sight(left, top), view.sight(right, top)
    foot = view.sight(_within(one["floor_x"]), _within(one["floor_y"])) if min(one["floor_x"], one["floor_y"]) >= 0 else None
    far = eye[2] / math.tan(math.radians(-foot[1])) if foot and foot[1] < -FLAT_DEG else math.inf
    behind, faces = hit(eye, aside, walls), aside
    flat, measured = bool(behind) and (one["hangs"] or one["kind"] in ("door", "window")), far <= FAR_M
    if flat:
        (far, wall), measured = behind, True
        faces = wall["way"]
        ends = [min(FAR_M, there[0]) if (there := hit(eye, a, [wall])) else far for a in (first, last)]
    else:
        far = far if measured else min(FAR_M, max(0.2, float(one["guess_m"])))
        far = min(far, behind[0]) if behind else far  # nothing is behind the wall
        ends = [far, far]
    a, b = ((d * math.cos(math.radians(to)), d * math.sin(math.radians(to))) for d, to in zip(ends, (first, last), strict=True))
    high, low = (eye[2] + far * math.tan(math.radians(up)) for up in (over, under))
    low = 0.0 if measured and not flat or one["kind"] == "door" else max(0.0, low)
    turned = math.radians(aside)
    return {"name": one["name"].strip().rstrip("."), "kind": one["kind"], "on": "the wall" if flat else one["on"].strip(),
            "measured": measured, "x": round(eye[0] + far * math.cos(turned), 2), "y": round(eye[1] + far * math.sin(turned), 2),
            "wide": round(min(5.0, math.dist(a, b)), 2), "low": round(low, 2), "high": round(max(low + 0.03, high), 2),
            "more": over > view.end(middle) - CUT_DEG, "faces": round(faces, 1), "way": round(aside, 1), "far": round(far, 2),
            "off": abs(middle - LEFT / (LEFT + RIGHT)) + (left < 0.02 or right > 0.98), "seen": time.time()}


def _things_in(view: Look) -> list[dict]:
    return ask(SEES, [_jpeg(view)], THINGS, job="look", timeout=60)["things"]


def _edges_in(view: Look) -> list[dict]:
    def two(points: list[dict]) -> list[tuple[float, float]]:
        points = sorted((_within(p["x"]), _within(p["y"])) for p in points)
        return [points[0], points[-1]] if len(points) > 1 else []
    return [{"floor": two(w["lower"]), "top": two(w["upper"])}
            for w in ask(EDGES, [_jpeg(view)], WALLS, job="look", timeout=60)["walls"]]


def _as_things(walls: list[dict], high: float, things: list[dict]) -> list[dict]:
    """The walls as the map has them, each called by the door or window in it."""
    out = []
    for w in walls:
        (x, y), long = (w["p"] + w["q"]) / 2, math.dist(w["p"], w["q"])
        one = {"kind": "wall", "on": "", "measured": True, "x": round(float(x), 2), "y": round(float(y), 2), "wide": round(long, 2),
               "low": 0.0, "high": round(high, 2), "more": False, "faces": round(w["way"], 1), "seen": time.time()}
        within = [t["name"] for t in things if t["kind"] in ("door", "window") and t["on"] == "the wall"
                  and t["faces"] == one["faces"] and math.dist(_nearest(one, t["x"], t["y"]), (t["x"], t["y"])) < 0.2]
        out.append({"name": f"the wall with {' and '.join(dict.fromkeys(within))}" if within else "the wall"} | one)
    return out


def _nearest(thing: dict, x: float, y: float) -> tuple[float, float]:
    """The place of it that is nearest to there: of a wall any, of all else its middle."""
    if thing["kind"] != "wall":
        return thing["x"], thing["y"]
    a = math.radians(thing["faces"] + 90)
    along = (x - thing["x"]) * math.cos(a) + (y - thing["y"]) * math.sin(a)
    along = max(-thing["wide"] / 2, min(thing["wide"] / 2, along))
    return thing["x"] + along * math.cos(a), thing["y"] + along * math.sin(a)


def _once(found: list[list[dict]]) -> list[dict]:
    """What he saw in several pictures only once: as he saw it best, with the floor under it and in the middle of a picture."""
    things = [thing | {"picture": n} for n, many in enumerate(found) for thing in many]
    lines = "\n".join(f"{i}: {t['name']} ({t['kind']}), picture {t['picture']}, {t['way'] % 360:.0f} degrees, {t['far']:.1f} m"
                      f"{'' if t['measured'] else ' guessed'}" for i, t in enumerate(things))
    try:
        groups = ask(SAME.format(lines=lines), schema=GROUPS, job="look", timeout=40)["same"] if len(found) > 1 else []
    except NoModel:
        groups = []
    gone: set[int] = set()
    for group in groups:
        group = [i for i in dict.fromkeys(group) if 0 <= i < len(things) and i not in gone]
        if len(group) < 2:
            continue
        best = min(group, key=lambda i: (not things[i]["measured"], things[i]["off"]))
        things[best]["wide"] = max(things[i]["wide"] for i in group if things[i]["measured"] == things[best]["measured"])
        gone |= set(group) - {best}
    return [{k: v for k, v in t.items() if k not in ("picture", "off", "far", "way")} for i, t in enumerate(things) if i not in gone]


def _still(old: list[dict], looks: list[float], at: tuple[float, float, float]) -> list[dict]:
    """What the old map has where he has not looked this time."""
    def off(thing: dict, look: float) -> float:
        return abs((math.degrees(math.atan2(thing["y"] - at[1], thing["x"] - at[0])) - look + 180) % 360 - 180)
    return [t for t in old if all(off(t, look) > COVERED_DEG for look in looks)]


@ability
def map_room() -> dict:
    """Look all around and make (or renew) your map of the room in 3D: what stands where, how far away, how big. When somebody says
    "map the room", "look around and remember where things are", "make your map new". You turn your head, up too, and then all of you, one
    to three minutes. Afterwards `where_in_room` answers from it at once and `show_map` shows it."""
    began, eyes = time.time(), _begin()
    eyes.level, level = LEVEL, eyes.level
    pool, views, looks, asked, why = ThreadPoolExecutor(6), [], [], [], ""
    ended = False
    try:
        with suppress(BodyError):
            eyes.glance(None, LEVEL)
        for view in _looks(eyes):
            if stopped():
                raise AbilityError("I stopped looking around, and my map is as it was")
            if view is not None:
                both, at = [view], tuple(map(float, eyes.body.now().place))
                with suppress(BodyError):  # a neck that does not go up: then only what is low
                    both.append(eyes.glance(None, HIGH))
                    eyes.glance(None, LEVEL)
                views.append(view)
                looks.append(look(both, at))
                asked.append((pool.submit(_things_in, looks[-1]), pool.submit(_edges_in, looks[-1])))
    except (BodyError, Ended) as e:
        why, ended = str(e), isinstance(e, Ended)
    finally:
        eyes.level = level
        pool.shutdown(wait=False, cancel_futures=stopped())
    if not looks:
        raise AbilityError(why or "I see nothing right now")
    if not ended:  # nobody wants something else of him
        _back(eyes)  # while the models still look at the pictures
    boxes, edges = [], []
    for view, both in zip(looks, asked, strict=True):
        for one, into in zip(both, (boxes, edges), strict=True):
            try:
                into.append((view, one.result()))
            except NoModel as e:
                why = why or f"I could not make out one of my pictures: {e}"
    walls, high = room([(view, wall) for view, many in edges for wall in many])
    found = [[thing for one in many if (thing := placed(one, view, walls))] for view, many in boxes]
    if not any(found):
        raise AbilityError(why or "I looked around and could not make out anything for my map")
    if any(e.t > began for e in bus.recent("felt.set_down", n=3)):
        raise AbilityError("somebody moved me while I looked around, so I have to begin again")
    old, things = _map(), _once(found)
    things += _as_things(walls, high, things)
    if not old.get("moved"):
        things += _still(old.get("things", []), [view.faces for view in looks], looks[-1].eye)
    _save({"made": time.time(), "moved": False, "things": things})
    _picture(views)
    _here()
    at = _known()[1]  # he has turned back since his last look
    return {"mapped": _told(things, at), "map": "on my page, under Room map"} | ({"not_everything": why} if why else {})


def _picture(views: Iterable[View]) -> None:
    import cv2

    cv2.imwrite(str(page() / "around.jpg"), wide(list(views)), [cv2.IMWRITE_JPEG_QUALITY, 85])


# ---- to keep it and to use it ----------------------------------------------------------------------------------------


def _map() -> dict:
    return kept(folder() / "map.json", {})


def _save(made: dict) -> None:
    keep(folder() / "map.json", made)
    keep(page() / "map.json", made)
    (page() / "index.html").write_text((Path(__file__).parent / "map.html").read_text())


@on("moved", "placed", "felt.slid")
def _here(event=None) -> None:
    """Where he stands, for the page."""
    if _map() and (now := BodyClient().now()):
        keep(page() / "him.json", {"at": [round(float(v), 2) for v in now.place]})


@on("felt.set_down")
def _carried(event) -> None:
    """Set on his feet by hand he reckons from there: the directions of the map are no longer his."""
    if (made := _map()) and not made["moved"] and (now := BodyClient().now()) and now.tilt < UPRIGHT_DEG:
        _save(made | {"moved": True})


def _metres(far: float) -> str:
    return f"{far:.1f} m" if far >= 1 else f"{5 * round(20 * far)} cm"


def _side(deg: float) -> str:
    """In words, from degrees to his left."""
    deg = (deg + 180) % 360 - 180
    if abs(deg) < 12:
        return "straight ahead of me"
    if abs(deg) > 165:
        return "behind me"
    return f"{abs(deg):.0f} degrees to my {'left' if deg > 0 else 'right'}{', behind me' if abs(deg) > 110 else ''}"


def _told(things: list[dict], at: tuple[float, float, float] | None, all_of_it: list[dict] | None = None) -> list[dict]:
    """The things in words, the nearest first. at: where he stands now, None when he does not know that in this map."""
    out = []
    for t in things:
        one, far = {"what": t["name"]}, 0.0
        if at:
            x, y = _nearest(t, *at[:2])
            ahead, left = x - at[0], y - at[1]
            far = math.hypot(ahead, left)
            one |= {"where": _side(math.degrees(math.atan2(left, ahead)) - at[2]),
                    "how_far": f"about {_metres(far)}{'' if t['measured'] else ', roughly guessed'}"}
        if t["on"]:
            one["on"] = t["on"]
        if all_of_it is not None:
            near = sorted((math.dist(_nearest(o, t["x"], t["y"]), _nearest(t, o["x"], o["y"])), o["name"]) for o in all_of_it if o is not t)
            one |= {"size": f"{_metres(t['wide'])} wide, up to {'at least ' if t.get('more') else ''}{_metres(t['high'])} "
                            "above the floor",
                    "near_it": [f"{name}, {_metres(d)} away" for d, name in near[:3] if d < BESIDE_M],
                    "seen": time.strftime("%A %d %B, %H:%M", time.localtime(t["seen"]))}
        out.append((far, one))
    return [one for _, one in sorted(out, key=lambda pair: pair[0])]


def _known() -> tuple[dict, tuple[float, float, float] | None]:
    if not (made := _map()):
        raise AbilityError("I have no map of the room yet. Tell me to map the room, and I look all around")
    now = BodyClient().now()
    return made, None if made["moved"] or now is None else tuple(map(float, now.place))


CARRIED = ("somebody has put me down somewhere else since I made the map, so I only know what stands beside what; "
           "when I map the room again I know directions too")


@ability
def where_in_room(what: str = "") -> dict:
    """Where something is, from your map of the room, at once and without looking: "where is the sofa?", "how far is the door?",
    "what is behind you?", "what stands next to the shelf?", "what hangs on the wall?". what: the thing in their words, or "" for all that is on the map.
    For furniture, doors and whatever stays in its place ask this first; for something small that moves about, or when it is not
    on the map, look with `find_thing`."""
    made, at = _known()
    things = [t for t in made["things"] if _same(what, t["name"])] if what.strip() else []
    if things:
        out = {"on_my_map": _told(things, at, made["things"])}
    else:
        out = {"all_on_my_map": _told(made["things"], at)}
        if what.strip():
            out["note"] = f"nothing on the map is called {what}; perhaps one of these is meant, otherwise look with find_thing"
    return out if at else out | {"but": CARRIED}


@ability
def show_map() -> dict:
    """Show your map of the room: "show me the map", "what does your map look like?". It is a page with the room in 3D that they can
    turn with a finger, you in it, and a list of everything. Tell them where it is."""
    made, at = _known()
    _save(made)
    _here()
    return {"map": "on my page, under What I built, Room map", "things_on_it": len(made["things"]),
            "made": time.strftime("%A %d %B, %H:%M", time.localtime(made["made"]))} | ({} if at else {"but": CARRIED})
