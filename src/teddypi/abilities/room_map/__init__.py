"""The maps of his rooms: what stands and hangs where, how far away and how big, seen with his own camera and kept until he maps
again.

Each way he looks low and high, and lays both pictures on top of each other (walls.py). In that one a model draws a box around
whatever is there and points at the floor under it, another one shows the edges of the walls. How far away a thing is follows
from how high he holds his eyes, or from the wall it hangs on; only where neither helps the model guesses, and the map says so.
Everything is kept in metres from where his cables were laid out, which is how he always knows where he stands himself. When
somebody sets him down elsewhere that begins anew: then he looks around, knows by what is there which of his rooms it is
(rooms.py), and turns its map to where he stands now. A room that he does not know gets a map of its own.

Are they right? tools/model_eval/rooms_trial.py carries him through drawn rooms and holds what he says against what stands there.
"""

from __future__ import annotations

import math
import re
import shutil
import threading
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path

from teddypi.abilities import AbilityError, ability, folder, on, page, say, stopped
from teddypi.abilities.room_map.rooms import MOST, plain, shifted, which
from teddypi.abilities.room_map.walls import LEFT, RIGHT, Look, hit, look, room
from teddypi.abilities.things import HIGH, LEVEL, _back, _looks, _same, find_thing, looking
from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.files import keep, kept
from teddypi.mind.models import NoModel, ask
from teddypi.motion.around import Ended, View, _jpeg, wide

FAR_M = 6.0  # further away than this nothing is measured from so low down
FLAT_DEG = 3.0  # and nothing on the floor that is so little below the horizon
COVERED_DEG = 35.0  # so far to each side of a look the old map is replaced by what he sees now
BESIDE_M, TOUCHES_M = 1.2, 0.03  # what is no further from a thing than this tells where it is, and so near only what hangs on a wall is
AGAIN_M = 0.5  # a thing of the same name so near to where it was is the same one
CUT_DEG = 1.5  # so near to the upper end of what he sees a thing goes on above it
KINDS = ["door", "window", "furniture", "thing"]
NO_THING = re.compile(r"\b(?:you|me|us|here|there|everything|all|room)\b", re.I)  # "what is behind you?"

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
    return {"name": one["name"].strip().rstrip(".").removesuffix(" on the wall"), "kind": one["kind"],
            "on": "the wall" if flat else one["on"].strip(), "measured": measured,
            "x": round(eye[0] + far * math.cos(turned), 2), "y": round(eye[1] + far * math.sin(turned), 2),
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
    """The walls as the map has them, each called by the door or window in it, or by what hangs there."""
    out = []
    for w in walls:
        (x, y), long = (w["p"] + w["q"]) / 2, math.dist(w["p"], w["q"])
        one = {"kind": "wall", "on": "", "measured": True, "x": round(float(x), 2), "y": round(float(y), 2), "wide": round(long, 2),
               "low": 0.0, "high": round(high, 2), "more": False, "faces": round(w["way"], 1), "seen": time.time()}
        within = [t["name"] for t in sorted(things, key=lambda t: t["kind"] not in ("door", "window")) if t["on"] == "the wall"
                  and t["faces"] == one["faces"] and math.dist(_nearest(one, t["x"], t["y"]), (t["x"], t["y"])) < 0.2]
        out.append({"name": f"the wall with {' and '.join(list(dict.fromkeys(within))[:2])}" if within else "the wall"} | one)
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


def _look_round() -> tuple[list[dict], list[Look], str]:
    """All that he sees around him, as things of a map, and why it is not everything. LAST gets the picture of it."""
    began, pool, views, looks, asked = time.time(), ThreadPoolExecutor(6), [], [], []
    why, ended = "", False
    with looking() as eyes:
        eyes.level, level = LEVEL, eyes.level
        try:
            with suppress(BodyError):
                eyes.glance(None, LEVEL)
            for view in _looks(eyes):
                if stopped():
                    break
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
        if stopped():
            raise Ended("I stopped looking around, and my map is as it was")
        if not looks:
            raise AbilityError(why or "I see nothing right now")
        if ended:  # somebody wants something else of him
            eyes.let_go()
        else:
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
    things = _once(found)
    _picture(views)
    return things + _as_things(walls, high, things), looks, why


def _picture(views: Iterable[View]) -> None:
    import cv2

    cv2.imwrite(str(folder() / LAST), wide(list(views)), [cv2.IMWRITE_JPEG_QUALITY, 85])


@ability
def map_room(name: str = "") -> dict:
    """Look all around and make your map of the room, or make it new: "map the room", "remember where things are", "this is a new room".
    You turn as a whole, a minute or two. name: what they call this room, if they said so ("map the kitchen"). You keep a map of each
    room and know them again. Then `where_in_room` answers from it at once, and `show_map` shows it in 3D."""
    things, looks, why = _look_round()
    book = _book()
    here, called = _here_in(book), _called(book, name)
    if here and (not name.strip() or called == here or not called and not book["rooms"][here]["name"]):
        old = _still(book["rooms"][here]["things"], [view.faces for view in looks], looks[-1].eye)
        _put(book, here, things + old, name)
        return _tell(why) | {"known_before": True}
    return _tell(*_recognize(book, things, name, why))


def _recognize(book: dict, things: list[dict], name: str = "", why: str = "") -> tuple[str, str]:
    """Which of his rooms is this? Its map then lies as he stands now, and has what he has just seen. A room that he does not know
    is a new one: rather that than a map which is lost. What is not all right, and the room that it could be."""
    called = _called(book, name)
    known = [i for i, r in book["rooms"].items() if (i == called if called else not name.strip() or not r["name"])]
    known = sorted(known, key=lambda i: -book["rooms"][i]["made"])[:MOST]
    known = [i for i in known if _seen_as(i).exists()]
    try:
        n, by, again = which(things, folder() / LAST, [(book["rooms"][i], _seen_as(i)) for i in known])
    except NoModel as e:
        n, by, again, why = None, None, set(), why or f"I could not compare this room with those I know: {e}"
    one = called or (known[n] if n is not None and by else None)
    if one is None:
        _put(book, str(max(map(int, book["rooms"]), default=0) + 1), things, name)
        return why, book["rooms"][known[n]]["name"] or "a room without a name" if n is not None else ""
    before = book["rooms"][one]
    old = [t | {"missed": True} for i, t in enumerate(shifted(before["things"], by)) if t["kind"] != "wall" and i not in again
           and not t.get("missed") and not any(_same(t["name"], o["name"]) and math.dist((t["x"], t["y"]), (o["x"], o["y"])) < AGAIN_M
                                               for o in things)] if by else []  # once he may have overlooked it
    _put(book, one, things + old, name, {"id": one, "room": before, "things": things})
    return why, ""


def _tell_them(text: str) -> None:
    """Aloud, while he begins already: they have asked him something, and he turns away from them."""
    def aloud() -> None:
        with suppress(OSError, RuntimeError):  # without a voice he does it all the same
            say(text)
    threading.Thread(target=aloud, daemon=True).start()


def _tell(why: str = "", perhaps: str = "") -> dict:
    """The room around him in words."""
    book, at = _known()
    one = book["rooms"][book["here"]]
    out = {"room": one["name"] or NAMELESS, "known_before": bool(book["was"]), "mapped": _told(one["things"], at),
           "map": "on my page, under Room map"}
    if perhaps:
        out["perhaps"] = (f"this could be {perhaps}, but things do not stand as on that map, so I made a new one. "
                          "Ask them, and call name_room")
    return out | ({"not_everything": why} if why else {})


# ---- to keep them and to use them ------------------------------------------------------------------------------------

LAST = "around.jpg"  # what he saw when he last looked around
NAMELESS = "it has no name yet: ask what they call it, and then name_room"


def _seen_as(room: str) -> Path:
    return page() / f"around-{room}.jpg"


def _started() -> str:
    """Another one each time he is switched on: nobody knows where he was carried in between."""
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def _book() -> dict:
    """All rooms. here: the one he is in, so far as he knows, and then its map is in metres from where his cables were laid out.
    was: the room that he has recognized last, as it was before, and what he saw: for when he was mistaken."""
    if book := kept(folder() / "rooms.json", {}):
        return book
    book = {"here": None, "on": "", "was": None, "rooms": {}}
    if one := kept(folder() / "map.json", {}):  # from when he knew one room only
        book |= {"here": None if one["moved"] else "1", "on": _started()}
        book["rooms"]["1"] = {"name": "", "made": one["made"], "things": one["things"]}
        if (page() / LAST).exists():
            shutil.copy(page() / LAST, _seen_as("1"))
    return book


def _here_in(book: dict) -> str | None:
    return book["here"] if book["on"] == _started() else None


def _called(book: dict, name: str) -> str | None:
    return next((i for i, r in book["rooms"].items() if r["name"] and plain(r["name"]) == plain(name)), None)


def _put(book: dict, room: str, things: list[dict], name: str = "", was: dict | None = None) -> None:
    """He is in this room, and this is there."""
    old = book["rooms"].get(room, {"name": ""})
    book["rooms"][room] = {"name": name.strip() or old["name"], "made": time.time(), "things": things}
    book |= {"here": room, "on": _started(), "was": was}
    if not was or not _seen_as(room).exists():
        shutil.copy(folder() / LAST, _seen_as(room))
    _save(book)
    _here()


def _save(book: dict) -> None:
    keep(folder() / "rooms.json", book)
    keep(page() / "rooms.json", {"here": _here_in(book), "rooms": [{"id": i} | r for i, r in book["rooms"].items()]})
    (page() / "index.html").write_text((Path(__file__).parent / "map.html").read_text())


@on("moved", "placed", "felt.slid")
def _here(event=None) -> None:
    """Where he stands, for the page."""
    if _here_in(_book()) and (now := BodyClient().now()):
        keep(page() / "him.json", {"at": [round(float(v), 2) for v in now.place]})


@on("felt.set_down")
def _carried(event=None) -> None:
    """Somebody has put him down: the directions of the map are no longer his, and it may be another room."""
    if (book := _book())["here"]:
        _save(book | {"here": None})


def _metres(far: float) -> str:
    return f"{far:.1f} m" if far >= 0.975 else f"{5 * round(20 * far)} cm"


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
            near = sorted((math.dist(_nearest(o, t["x"], t["y"]), _nearest(t, o["x"], o["y"])), o["name"]) for o in all_of_it
                          if o is not t and not (o["kind"] == "wall" and (t["kind"] == "wall" or t["on"] == "the wall")))
            one |= {"size": f"{_metres(t['wide'])} wide, up to {'at least ' if t.get('more') else ''}{_metres(t['high'])} "
                            "above the floor",
                    "near_it": [f"{name}, {'on it' if d < TOUCHES_M else f'{_metres(d)} away'}" for d, name in near[:3] if d < BESIDE_M],
                    "seen": time.strftime("%A %d %B, %H:%M", time.localtime(t["seen"]))}
        out.append((far, one))
    return [one for _, one in sorted(out, key=lambda pair: pair[0])]


def _meant(what: str, things: list[dict]) -> list[dict]:
    """Those that they ask for. "the door" is not the wall with the door in it, "on the wall" is all that hangs there, and "next to
    the sofa" is the sofa, which knows what is near it."""
    def named(words: str) -> list[dict]:
        one = re.sub(r"(\w\w)s\b", r"\1", words)  # "the pictures"
        fit = [t for t in things if _same(words, t["name"]) or _same(one, t["name"])]
        return [t for t in fit if t["kind"] != "wall" or re.search(r"\bwall$", one)]

    what = what.lower().strip(" ?.!")
    if not (m := re.search(r"(?:^|\s)(on|in|at|with|by|under|behind|beside|next to|near)\s+(.+)$", what)):
        return named(what) or [t for t in things if _same(what, t["on"])]
    how, where, found = m[1], m[2], named(what[:m.start()])
    there = [t for t in found or things if how in ("on", "in", "at") and _same(where, t["on"]) or how == "with" and _same(where, t["name"])]
    return there or found or named(where)


def _known() -> tuple[dict, tuple[float, float, float] | None]:
    """His rooms, and where he stands in the one that he is in. None: he does not know which that is."""
    if not (book := _book())["rooms"]:
        raise AbilityError("I have no map of any room yet. Tell me to map the room, and I look all around")
    now = BodyClient().now()
    return book, None if not _here_in(book) or now is None else tuple(map(float, now.place))


@ability
def which_room(look: bool = False) -> dict:
    """Which room you are in, and which ones you know: "which room is this?", "do you know where you are?". Once somebody has carried
    you, you look all around to find out, a minute or two. look: True when they want you to look around for it in any case."""
    book, at = _known()
    others = [r["name"] or "one without a name" for r in book["rooms"].values()]
    if look or not at:
        if not look:
            _tell_them("I have to look around first, to see which room this is. That takes a minute or two.")
        things, _, why = _look_round()
        return _tell(*_recognize(book, things, why=why)) | {"rooms_i_knew": others}
    return {"room": book["rooms"][book["here"]]["name"] or NAMELESS, "rooms_i_know": others}


@ability
def name_room(name: str, mistaken: bool = False) -> dict:
    """What the room you are in is called: "this is the kitchen", "call this room the office". name: their word for it. mistaken: True
    when you have just taken it for another room and they say no ("no, this is the bedroom"). A room that you have not seen yet you
    look at first, a minute or two."""
    if not plain(name):
        raise AbilityError("I did not get the name of the room")
    if not (here := _here_in(book := _book())):  # his first room, or he was carried and has seen nothing since
        return map_room(name)
    called, was = _called(book, name), book["was"]
    if called == here:
        return {"room": name, "note": "I had it under that name already"}
    if mistaken and was and was["id"] == here:  # the other one gets its map back
        things = was["things"]
        book["rooms"][here] = was["room"]
    elif called:  # a room he knows and did not recognize: what he has just seen is that one
        things = book["rooms"][here]["things"]
        if not book["rooms"][here]["name"]:
            del book["rooms"][here]
            _seen_as(here).unlink(missing_ok=True)
    else:
        book["rooms"][here]["name"] = name.strip()
        _save(book)
        return {"room": name}
    if called:  # they say so, so its picture is the new one, too
        _put(book, called, things, name)
    else:
        _put(book, str(max(map(int, book["rooms"]), default=0) + 1), things, name)
    return {"room": name, "things_on_its_map": len(things)}


@ability
def where_in_room(what: str = "", room: str = "") -> dict:
    """Where something is, from your map, at once: "where is the sofa?", "how far is the door?", "what is behind you?", "what is in the
    kitchen?". what: the thing in their words, or "" for all of it. room: only when they name one. Once somebody has carried you, you
    look around first, a minute or two. For furniture, doors and whatever stays in its place; what is small and moves about, or is not
    on the map, you look for with `find_thing`."""
    if what.strip() and not (room.strip() or NO_THING.search(what) or _book()["rooms"]):
        return find_thing(what)  # "how far is the door?" He need not have a map for that (2027-01-01)
    book, at = _known()
    one, found = _called(book, room), {}
    if room.strip() and not one:
        names = ", ".join(r["name"] for r in book["rooms"].values() if r["name"])
        raise AbilityError(f"I know no room called {room}. " + (f"I know: {names}" if names else "None of my rooms has a name yet"))
    if not one and not at:
        found = {k: v for k, v in which_room().items() if k in ("known_before", "perhaps", "not_everything")}
        book, at = _known()
    one = one or book["here"]
    here = at if one == _here_in(book) else None
    out = {"room": book["rooms"][one]["name"] or NAMELESS} | found
    all_of_it = book["rooms"][one]["things"]
    if things := _meant(what, all_of_it):
        out["on_my_map"] = _told(things, here, all_of_it)
    else:
        out["all_on_my_map"] = _told(all_of_it, here)
        if what.strip():
            out["note"] = f"nothing on this map is called {what}; perhaps one of these is meant, otherwise look with find_thing"
            if not room.strip() and (others := {r["name"] or "a room without a name": _told(many, None, r["things"])
                                                for i, r in book["rooms"].items() if i != one
                                                and (many := _meant(what, r["things"]))}):
                out["in_other_rooms"] = others
    return out if here else out | {"but": ELSEWHERE}


ELSEWHERE = "I am not in that room, or don't know where in it I am, so I only know what stands beside what there"


@ability
def show_map() -> dict:
    """Show your maps of the rooms: "show me the map", "what does your map look like?". It is a page with each room in 3D that they can
    turn with a finger, you in it, and a list of everything. Tell them where it is."""
    book, at = _known()
    _save(book)
    _here()
    return {"map": "on my page, under What I built, Room map",
            "rooms": [{"name": r["name"] or "without a name", "things_on_it": len(r["things"]), "i_am_here": bool(at) and i == book["here"],
                       "made": time.strftime("%A %d %B, %H:%M", time.localtime(r["made"]))} for i, r in book["rooms"].items()]}
