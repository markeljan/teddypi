"""The rooms he knows, each with its map, and which of them it is that he sees around him.

A model holds what he sees now against the pictures and lists of the rooms he knows, and says which one it is and which things
are the same. It counts only when those things also stand to each other as they do on that map: that is what keeps him from taking
one room for another, and it says how the old map has to be turned and shifted to fit where he stands now.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

import numpy as np

from teddypi.mind.models import ask

OFF_M = 0.35  # so far a thing may be from its place on the old map, and is still in the same place ...
OFF = 0.12  # ... and so much more for each metre that he saw it from
APART_M = 0.6  # two things nearer to each other than this don't tell how the room is turned
SURE = 3  # so many things have to be in their places, and half of those that the model took for the same
MOST = 8  # rooms that he compares with, those he has seen last

WHICH = """Teddy, a small robot, has been carried and has looked all around. The first picture is what he sees now, each other one is \
what he once saw in a room he knows, perhaps from another place in it and in other light. Pictures begin anywhere, so compare what \
is there and what is beside what, not where it is in the picture. Small things may have been moved, come or gone since; doors, windows, \
furniture and what hangs on the walls hardly. Rooms can be alike and have some things of the same kind: it is the same room only when the \
very same things are there. Which one is it?

What he sees now:
{now}

{rooms}"""
ANSWER = {
    "type": "object", "additionalProperties": False, "required": ["room", "same"], "properties": {
        "room": {"type": "integer", "description": "the number of the room, or 0 when it is none of them"},
        "same": {"type": "array", "description": "each thing of now that is also on the list of that room, under whatever name", "items": {
            "type": "object", "additionalProperties": False, "required": ["now", "then"],
            "properties": {"now": {"type": "integer"}, "then": {"type": "integer"}}}}}}


def plain(name: str) -> str:
    """A room's name as it is compared: "The Kitchen." is the kitchen."""
    words = name.lower().strip(" .!?").split()
    return " ".join(words[1:] if len(words) > 1 and words[0] in ("the", "my", "our", "your") else words)


def which(things: list[dict], picture: Path, rooms: list[tuple[dict, Path]]) -> tuple[int | None, tuple | None, set[int]]:
    """Which of the rooms (a map and its picture each) he is in, how its map has to be turned (degrees) and shifted (metres), and
    which things of that map he sees again. None for the second: it looks like that one, but the things do not stand like there."""
    def listed(many: list[dict]) -> str:
        return "\n".join(f"{i}: {t['name']}{f', on {on}' if (on := t['on']) else ''}" for i, t in enumerate(many) if t["kind"] != "wall")

    rooms = [r for r in rooms if r[1].exists()]
    if not rooms:
        return None, None, set()
    lists = "\n\n".join(f"Room {n}, picture {n + 1}:\n{listed(one['things'])}" for n, (one, _) in enumerate(rooms, 1))
    says = ask(WHICH.format(now=listed(things), rooms=lists), [p.read_bytes() for p in (picture, *(p for _, p in rooms))], ANSWER,
               job="look", timeout=60)
    if not 1 <= says["room"] <= len(rooms):
        return None, None, set()
    then = rooms[says["room"] - 1][0]["things"]
    pairs = {p["now"]: p["then"] for p in says["same"] if 0 <= p["now"] < len(things) and 0 <= p["then"] < len(then)}
    pairs = {t: n for n, t in pairs.items() if "wall" not in (things[n]["kind"], then[t]["kind"])}  # each thing once
    return says["room"] - 1, fitted([(then[t], things[n]) for t, n in pairs.items()]), set(pairs)


def fitted(pairs: list[tuple[dict, dict]]) -> tuple[float, float, float] | None:
    """How the map with the first of each pair is turned and shifted to have them where the second ones are. None: it does not fit."""
    if len(pairs) < SURE:
        return None
    a, b = (np.array([complex(p[i]["x"], p[i]["y"]) for p in pairs]) for i in (0, 1))
    may = OFF_M + OFF * np.abs(b - b.mean())
    best, most = None, (0, 0.0)
    for i, j in itertools.combinations(range(len(pairs)), 2):
        if min(abs(a[i] - a[j]), abs(b[i] - b[j])) < APART_M:
            continue
        turn = (b[j] - b[i]) / (a[j] - a[i])
        turn /= abs(turn)
        off = np.abs(a * turn + (b[i] + b[j] - (a[i] + a[j]) * turn) / 2 - b)
        if (score := (int((off < may).sum()), -float(np.minimum(off, may).sum()))) > most or best is None:
            best, most = off < may, score
    if best is None or most[0] < max(SURE, len(pairs) / 2):
        return None
    a, b = a[best], b[best]
    turn = np.sum((b - b.mean()) * np.conj(a - a.mean()))
    turn /= abs(turn)
    shift = b.mean() - a.mean() * turn
    return math.degrees(np.angle(turn)), float(shift.real), float(shift.imag)


def shifted(things: list[dict], by: tuple[float, float, float]) -> list[dict]:
    turn, x, y = by
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    return [t | {"x": round(x + c * t["x"] - s * t["y"], 2), "y": round(y + s * t["x"] + c * t["y"], 2),
                 "faces": round((t["faces"] + turn + 180) % 360 - 180, 1)} for t in things]
