"""The map of the room: what stands where, how far away and how big, seen with his own camera and kept until he maps again.

In each picture a model draws a box around whatever stands there and points at the floor under it. How far away that is follows
from how high he holds his eyes (motion/way.py); only where the floor under a thing is hidden the model guesses, and the map
says so. Everything is kept in metres from where his cables were laid out, which is how he always knows where he stands
himself. When somebody sets him down elsewhere that begins anew, and then the map only knows what stands beside what.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from teddypi.abilities import AbilityError, ability, folder, on, page, stopped
from teddypi.abilities.things import LEVEL, _back, _begin, _looks, _same
from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.files import keep, kept
from teddypi.mind.models import NoModel, ask
from teddypi.motion import way
from teddypi.motion.around import UPRIGHT_DEG, Ended, View, _jpeg, sight, wide

FAR_M = 6.0  # further away than this nothing is measured from so low down
COVERED_DEG = 35.0  # so far to each side of a look the old map is replaced by what he sees now
BESIDE_M = 1.2  # what is no further from a thing than this tells where it is
KINDS = ["wall", "door", "window", "furniture", "thing"]

SEES = """This is what Teddy, a robot 35 cm tall who stands on the floor, sees with the camera in his head. He draws a map of the \
room. List what stands, lies or hangs there and stays there: furniture, doors, windows, walls, lamps, plants, boxes and other things \
that somebody might ask for, the 12 most important at most, each once. No people and no animals, no floor, no ceiling, nothing \
you are not sure of. Name each as somebody would who lives there, with its colour where that helps ("the grey sofa")."""
MILLE = "in thousandths of the picture's "
THINGS = {
    "type": "object", "additionalProperties": False, "required": ["things"], "properties": {"things": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["name", "kind", "top", "left", "bottom", "right", "floor_y", "floor_x", "guess_m", "on"],
        "properties": {
            "name": {"type": "string"}, "kind": {"type": "string", "enum": KINDS},
            "top": {"type": "integer", "description": f"upper edge of the box around it, {MILLE}height from the top"},
            "left": {"type": "integer", "description": f"left edge, {MILLE}width from the left"},
            "bottom": {"type": "integer"}, "right": {"type": "integer"},
            "floor_y": {"type": "integer", "description": "the point where it touches the floor, on the side that he sees, as y. -1 "
                                                          "when it does not stand on the floor or that point is hidden"},
            "floor_x": {"type": "integer", "description": "the same point as x, or -1"},
            "guess_m": {"type": "number", "description": "how far from the camera it is, your best guess in metres"},
            "on": {"type": "string", "description": "what it stands on or hangs at, if not the floor: \"the desk\". Else \"\""}}}}}}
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


def placed(one: dict, view: View, at: tuple[float, float, float]) -> dict | None:
    """Where in the room it is and how big, by its box in a picture that he saw standing `at`. None: that box is none."""
    top, left, bottom, right = (_within(one[k]) for k in ("top", "left", "bottom", "right"))
    if right - left < 0.005 or bottom - top < 0.005:
        return None
    middle, body = (left + right) / 2, view.heading - view.pan
    foot = way.place(view, _within(one["floor_x"]), _within(one["floor_y"])) if min(one["floor_x"], one["floor_y"]) >= 0 else None
    measured = foot is not None and foot[0] <= FAR_M
    aside = sight(middle, (top + bottom) / 2, view)[0] + view.heading - body
    far = foot[0] if measured else min(FAR_M, max(0.2, float(one["guess_m"])))
    turned = math.radians(at[2] + aside)
    eyes = way.seen_from(view.up, view.pan, view.tilt)[2]
    high, low = (eyes + far * math.tan(math.radians(min(75.0, sight(middle, y, view)[1]))) for y in (top, bottom))
    across = abs(sight(left, (top + bottom) / 2, view)[0] - sight(right, (top + bottom) / 2, view)[0])
    low = 0.0 if measured else max(0.0, low)
    return {"name": one["name"].strip().rstrip("."), "kind": one["kind"], "on": one["on"].strip(), "measured": measured,
            "x": round(at[0] + far * math.cos(turned), 2), "y": round(at[1] + far * math.sin(turned), 2),
            "wide": round(min(5.0, 2 * far * math.tan(math.radians(min(80.0, across) / 2))), 2), "low": round(low, 2),
            "high": round(min(3.0, max(low + 0.03, high)), 2), "faces": round(math.degrees(turned), 1),
            "far": round(far, 2), "off": abs(middle - 0.5), "seen": time.time()}


def _seen_in(view: View, at: tuple[float, float, float]) -> list[dict]:
    said = ask(SEES, [_jpeg(view)], THINGS, job="look", timeout=45)["things"]
    return [thing for one in said if (thing := placed(one, view, at))]


def _once(found: list[list[dict]]) -> list[dict]:
    """What he saw in several pictures only once: as he saw it best, with the floor under it and in the middle of a picture."""
    things = [thing | {"picture": n} for n, many in enumerate(found) for thing in many]
    lines = "\n".join(f"{i}: {t['name']} ({t['kind']}), picture {t['picture']}, {t['faces'] % 360:.0f} degrees, {t['far']:.1f} m"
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
    return [{k: v for k, v in t.items() if k not in ("picture", "off", "far")} for i, t in enumerate(things) if i not in gone]


def _still(old: list[dict], looks: list[float], at: tuple[float, float, float]) -> list[dict]:
    """What the old map has where he has not looked this time."""
    def off(thing: dict, look: float) -> float:
        return abs((math.degrees(math.atan2(thing["y"] - at[1], thing["x"] - at[0])) - look + 180) % 360 - 180)
    return [t for t in old if all(off(t, look) > COVERED_DEG for look in looks)]


@ability
def map_room() -> dict:
    """Look all around and make (or renew) your map of the room in 3D: what stands where, how far away, how big. When somebody says
    "map the room", "look around and remember where things are", "make your map new". You turn your head and then all of you, one
    to three minutes. Afterwards `where_in_room` answers from it at once and `show_map` shows it."""
    began, eyes = time.time(), _begin()
    eyes.level, level = LEVEL, eyes.level
    pool, views, spots, asked, why = ThreadPoolExecutor(3), [], [], [], ""
    try:
        for view in _looks(eyes):
            if stopped():
                raise AbilityError("I stopped looking around, and my map is as it was")
            if view is not None:
                views.append(view)
                spots.append(tuple(map(float, eyes.body.now().place)))
                asked.append(pool.submit(_seen_in, view, spots[-1]))
    except (BodyError, Ended) as e:
        why = str(e)
    finally:
        eyes.level = level
        pool.shutdown(wait=False, cancel_futures=stopped())
    if not views:
        raise AbilityError(why or "I see nothing right now")
    if not why:
        threading.Thread(target=_back, args=(eyes,), daemon=True).start()
    found = []
    for one in asked:
        try:
            found.append(one.result())
        except NoModel as e:
            why = why or f"I could not make out one of my pictures: {e}"
    if not any(found):
        raise AbilityError(why or "I looked around and could not make out anything for my map")
    if any(e.t > began for e in bus.recent("felt.set_down", n=3)):
        raise AbilityError("somebody moved me while I looked around, so I have to begin again")
    old, at = _map(), spots[-1]
    looks = [spot[2] + view.pan for spot, view in zip(spots, views, strict=True)]
    things = _once(found) + ([] if old.get("moved") else _still(old.get("things", []), looks, at))
    _save({"made": time.time(), "moved": False, "things": things})
    _picture(views)
    _here()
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
            ahead, left = t["x"] - at[0], t["y"] - at[1]
            far = math.hypot(ahead, left)
            one |= {"where": _side(math.degrees(math.atan2(left, ahead)) - at[2]),
                    "how_far": f"about {_metres(far)}{'' if t['measured'] else ', roughly guessed'}"}
        if t["on"]:
            one["on"] = t["on"]
        if all_of_it is not None:
            near = sorted((math.hypot(o["x"] - t["x"], o["y"] - t["y"]), o["name"]) for o in all_of_it if o is not t)
            one |= {"size": f"{_metres(t['wide'])} wide, up to {_metres(t['high'])} above the floor",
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
    "what is behind you?", "what stands next to the shelf?". what: the thing in their words, or "" for all that is on the map.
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
