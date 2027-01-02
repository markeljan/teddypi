"""What the workshop has built into him since: maps of rooms, looking for things, keeping an eye out. With the words that he reads of
them in the real files, and a pretended room that answers as they do."""
import inspect
import time
from collections.abc import Callable

from pydantic import TypeAdapter
from teddypi.abilities import copying, room_map, teaching, things, watching

FNS = (room_map.map_room, room_map.which_room, room_map.name_room, room_map.where_in_room, room_map.show_map, things.find_thing,
       things.point_at_thing, things.go_to_thing, watching.watch_for, watching.what_i_watch_for, watching.stop_watching,
       teaching.learn_move, teaching.name_move, *([teaching.forget_move] if hasattr(teaching, "forget_move") else []),
       copying.copy_pose)
REAL = {fn.__name__: (inspect.cleandoc(fn.__doc__), TypeAdapter(fn).json_schema()) for fn in FNS}
MOVES = {"map_room", "which_room", "find_thing", "point_at_thing", "go_to_thing", "watch_for", "learn_move", "copy_pose"}
LIVING = [("a low wooden table", 0, 0.9), ("a grey sofa", 48, 1.6), ("a tall white floor lamp", 75, 1.9), ("a white door", -62, 2.4),
          ("a brown bookshelf", 171, 1.3)]
OTHERS = {"the kitchen": [("a round table", 20, 1.1), ("a black fridge", -80, 2.2), ("a window", 5, 2.6)],
          "the bedroom": [("a wide bed", 30, 1.0), ("a wardrobe with a mirror", -95, 1.8)]}
SIGHT = {"ball": ("the red ball", 35, 0.8), "shoe": ("a pair of red shoes", -70, 2.1), "door": ("the white door", -62, 2.4),
         "cup": ("a white cup on the table", 10, 0.7), "blue": ("a small blue box next to the sofa", 40, 1.5),
         "sofa": ("the grey sofa", 48, 1.6), "box": ("a small blue box next to the sofa", 40, 1.5), "lamp": ("the white floor lamp", 75, 1.9)}


def fresh(rooms: tuple[str, ...] = ()) -> dict:
    """What he has seen of the world. With rooms: he knows these, and somebody has just carried him into the last of them."""
    all_of_them = {"the living room": LIVING, **OTHERS}
    return {"rooms": {name: all_of_them[name] for name in rooms}, "here": "", "carried": bool(rooms), "really": rooms[-1] if rooms else "",
            "watches": []}


def _told(row: tuple, close: bool = True) -> dict:
    what, deg, far = row
    where = {"where": room_map._side(deg), "how_far": f"about {room_map._metres(far)}"} if close else {}
    return {"what": what, **where, **({} if not close else {"near_it": ["a low wooden table, 80 cm away"]} if "sofa" in what else {})}


def _called(world: dict, name: str) -> str:
    """The room that he knows by that name: "bedroom" is "the bedroom"."""
    return next((n for n in world["rooms"] if room_map.plain(name) and room_map.plain(n) == room_map.plain(name)), "")


def _keeps(world: dict, what: str, minutes: object, where: str = "") -> dict:
    """The answers of abilities/watching.py, with the places of this pretended room."""
    way = next((row[1] for key, row in SIGHT.items() if key in where.lower()), None)
    others = [w for w in world["watches"] if not watching._the_same(w["what"], what)]
    world["way"] = way if way is not None else world.get("way")
    world["watches"] = [*others, {"what": what, "where": where, "way": world["way"], "for": int(minutes or 60)}]
    gone = [w["where"] or "what I was looking at" for w in others if _unseen(world, w)]
    return {"watching_for": what, "for_the_next_minutes": int(minutes or 60), "goes_on": True} | (
        {"but": f"I can't see {' or '.join(gone)} from here. When {what}, or when the time is over, I turn back there."} if gone else {})


def _unseen(world: dict, w: dict) -> bool:
    return None not in (w["way"], world.get("way")) and abs(w["way"] - world["way"]) > 40


def _watches(world: dict) -> dict:
    return {"watching_for": [f"{w['what']}, for {max(1, w['for'] - 1)} more minutes" + (
        f". Just now I can't see {w['where'] or 'what I was looking at'}, and I turn back there as soon as I can" if _unseen(world, w) else "")
        for w in world["watches"]]} if world["watches"] else {"note": "I am not watching for anything"}


def _stops(world: dict, what: str) -> tuple[dict | None, str]:
    those, named = world["watches"], watching._words(what) - {"in", "on", "at", "for"}
    share = [len(named & watching._words(f"{w['what']} {w['where']}")) for w in those]
    if len(those) > 1 and named and not any(share):
        return None, f"I am not watching for that, only for this: {'; '.join(w['what'] for w in those)}"
    over = [w for w, n in zip(those, share, strict=True) if len(those) == 1 or n == max(share)]
    world["watches"] = left = [w for w in those if w not in over]
    out = {"no_longer_watching_for": [w["what"] for w in over]} if over else {"note": "I was not watching for anything"}
    if left:
        now = all(_unseen(world, w) for w in left)
        out["still_watching_for"] = [w["what"] + (f". Just now I can't see {w['where'] or 'what I was looking at'}, and I turn back there "
                                                  + ("at once" if now and w is left[-1] else "as soon as I can") if _unseen(world, w) else "")
                                     for w in left]
        world["way"] = left[-1]["way"] if now else world.get("way")
    return out, ""


def do(world: dict, name: str, given: dict, words: Callable[[], str]) -> tuple[float, dict | None, str]:
    """How long that takes, what comes of it, and why nothing does."""
    what = str(given.get("what") or "").lower()
    if name == "copy_pose":
        return 7.0, "That was your pose, as far as my arms go.", ""
    if name == "learn_move":
        so_far, called = world.setdefault("shown", []), teaching._spelled(str(given.get("name") or ""))
        if nameless := not called or bool(teaching.ANY_ONE.fullmatch(called)):
            called = f"{'wave' if 'wave' in called else 'shown'}_{len(so_far) + (2 if 'wave' in called else 1)}"
        if given.get("again") and so_far and (last := so_far.pop()) and nameless:  # it was wrong, and this one takes its place
            called, nameless = last, world.get("nameless", False)
        so_far.append(called)
        world["nameless"] = nameless
        came = {"learned": called, "seen": teaching.SEEN} | ({"but": teaching.ASKS} if nameless else {})
        world["lesson"] = time.monotonic() + 13.0, came
        return 13.0, came, ""
    if name == "name_move" and not given.get("move") and (now := world.get("lesson", (0, {})))[0] > time.monotonic():
        new = teaching._spelled(str(given.get("name") or ""))  # while they still show it to him, or he does it after them
        if teaching.ANY_ONE.fullmatch(new):
            return 0.0, "", ""
        now[1]["learned"] = world["shown"][-1] = new
        now[1].pop("but", None)
        return 0.1, f"It will be called {new}.", ""
    if name == "name_move":
        new, old = teaching._spelled(str(given.get("name") or "")), teaching._spelled(str(given.get("move") or "")) or (
            world.get("shown") or [""])[-1]
        if not new or not old:
            return 0.0, None, "I can't spell that name" if not new else "nobody has shown me a move yet"
        world["renamed"] = old, new
        world["shown"] = [new if n == old else n for n in world.get("shown", [])]
        world["nameless"] = world.get("nameless") and old != (world["shown"] or [""])[-1] and new != (world["shown"] or [""])[-1]
        return 0.1, f"It is called {new} now.", ""
    if name == "forget_move":
        spelled, shown = teaching._spelled(str(given.get("move") or "")), world.get("shown") or []
        its = shown[-1] if shown and (not spelled or teaching.ANY_ONE.fullmatch(spelled)) else spelled
        if not shown:
            return 0.0, None, "nobody has shown me a move yet"
        if its not in shown:
            return 0.0, None, f"there is no move called {its}, or it came with me"
        world["shown"] = [n for n in shown if n != its]
        world["forgotten"] = its
        return 0.1, f"{its} is gone.", ""
    if name == "watch_for":
        took = 4.0 if str(given.get("where") or "").strip() else 0.0  # he looks for it, and turns to it
        return took, _keeps(world, str(given.get("what") or "").rstrip(".!?"), given.get("minutes"), str(given.get("where") or "")), ""
    if name == "what_i_watch_for":
        return 0.0, _watches(world), ""
    if name == "stop_watching":
        return 0.0, *_stops(world, str(given.get("what") or ""))
    if name in ("find_thing", "point_at_thing", "go_to_thing"):
        seen = next((row for key, row in SIGHT.items() if key in what), None)
        if not seen:
            return 7.0, None, f"I looked everywhere I can from here, and I don't see {what}"
        if name == "go_to_thing":
            return 8.0, {"right_in_front_of_me_now": seen[0], "walked_cm": round(100 * seen[2] - 35)}, ""
        return 4.0, {"found": seen[0], "where": room_map._side(seen[1]), "how_far": f"about {room_map._metres(seen[2])}"} | (
            {"pointed": True} if name == "point_at_thing" else {}), ""
    if name == "where_in_room" and not world["rooms"] and what.strip() and not (
            given.get("room") or room_map.NO_THING.search(what)):
        return do(world, "find_thing", given, words)
    if name != "map_room" and not world["rooms"] and name != "name_room":
        return 0.0, None, "I have no map of any room yet. Tell me to map the room, and I look all around"
    if name == "map_room" or name == "name_room" and not world["here"]:  # his first one, or he was carried
        called = str(given.get("name") or "").strip()
        known, called = bool(world["here"]), _called(world, called) or called
        world["here"] = called or world["here"] or world["really"] or "?"
        world["rooms"].setdefault(world["here"], LIVING)
        world["carried"] = False
        return 12.0, {"room": room_map.NAMELESS if world["here"] == "?" else world["here"], "known_before": known,
                      "mapped": [_told(r) for r in world["rooms"][world["here"]]], "map": "on my page, under Room map"}, ""
    if name == "which_room":
        took, others = 12.0 if world["carried"] or given.get("look") else 0.0, [r for r in world["rooms"] if r != "?"]
        if world["carried"]:
            world["carried"], world["here"] = False, world["really"]
            return took, {"room": world["here"], "known_before": True, "mapped": [_told(r) for r in world["rooms"][world["here"]]],
                          "map": "on my page, under Room map", "rooms_i_knew": others}, ""
        return took, {"room": room_map.NAMELESS if world["here"] == "?" else world["here"], "rooms_i_know": others}, ""
    if name == "name_room":
        called, was = str(given.get("name") or "").strip(), world["here"]
        if not called:
            return 0.0, None, "I did not get the name of the room"
        if (known := _called(world, called)) == was:
            return 0.0, {"room": called, "note": "I had it under that name already"}, ""
        things, new = world["rooms"][was], known or given.get("mistaken") in (True, "true", "True")
        world["rooms"][known or called] = things
        if was == "?" or not new:  # else that room keeps its map: he has only taken this one for it
            del world["rooms"][was]
        world["here"] = known or called
        return 0.0, {"room": called} | ({"things_on_its_map": len(things)} if new else {}), ""
    if name == "show_map":
        return 0.1, {"map": "on my page, under What I built, Room map",
                     "rooms": [{"name": "without a name" if n == "?" else n, "things_on_it": len(r), "i_am_here": n == world["here"],
                                "made": time.strftime("%A %d %B, %H:%M")} for n, r in world["rooms"].items()]}, ""
    asked = str(given.get("room") or "").lower().removeprefix("the ").strip()
    one = next((n for n in world["rooms"] if asked and asked == n.removeprefix("the ")), "")
    if asked and not one:
        names = ", ".join(n for n in world["rooms"] if n != "?")
        return 0.0, None, f"I know no room called {given.get('room')}. " + (f"I know: {names}" if names else "None of my rooms has a name yet")
    took = 0.0
    if not one and world["carried"]:
        took, world["carried"], world["here"] = 12.0, False, world["really"]
    one, near = one or world["here"], not asked or one == world["here"]
    out = {"room": room_map.NAMELESS if one == "?" else one}
    key = [w for w in what.split() if w not in ("the", "a", "my", "your", "is", "on", "of")]
    if hits := [r for r in world["rooms"][one] if any(w.rstrip("s") in r[0] for w in key)]:
        out["on_my_map"] = [_told(r, near) for r in hits]
    else:
        out["all_on_my_map"] = [_told(r, near) for r in world["rooms"][one]]
        if what:
            out["note"] = f"nothing on this map is called {what}; perhaps one of these is meant, otherwise look with find_thing"
            if others := {n: [_told(r, False) for r in rows if any(w.rstrip("s") in r[0] for w in key)] for n, rows in world["rooms"].items()
                          if n != one and any(w.rstrip("s") in r[0] for w in key for r in rows)}:
                out["in_other_rooms"] = others
    return took, out if near else out | {"but": room_map.ELSEWHERE}, ""
