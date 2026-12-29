"""Teddy carried from one drawn room into another and back: does he know where he is, keep both maps, and tell again where things
are? His real `room_map` with his real models; nothing of him moves, speaks or films: `playroom.py` beside this is his body
program and his camera. A minute for each room.

On him: cd /home/pi/teddypi && systemd-run --user --pipe --wait -q -p EnvironmentFile=/home/pi/teddypi/.env -p Nice=10 \
    -p MemoryMax=1500M -p WorkingDirectory=/home/pi/teddypi .venv/bin/python THIS_FOLDER/rooms_trial.py [ROOM ...]

ROOM ...: the drawn rooms he is carried into, one after the other, 3 11 3 by default. A number that comes again is a room that he
has been in: he is set down there elsewhere, looking another way. Everything goes to /tmp/rooms_trial, nothing of a home is in it.
"""
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(line_buffering=True)
stops = [int(n) for n in sys.argv[1:]] or [3, 11, 3]
out = Path(os.environ.get("ROOMS_TRIAL_OUT", "/tmp/rooms_trial")).resolve()
shutil.rmtree(out, ignore_errors=True)
os.environ |= {"TEDDYPI_RUN_DIR": str(out / "run"), "TEDDYPI_USER_DIR": str(out / "user")}
for name in ("run", "user"):
    (out / name).mkdir(parents=True)

DRAWN = Path(__file__).resolve().parent
sys.path.insert(0, str(DRAWN))
import playroom  # noqa: E402 - it looks where its run dir is

from teddypi.abilities.__main__ import Host  # noqa: E402
from teddypi.core.client import BodyClient  # noqa: E402
from teddypi.mind import models  # noqa: E402

asked, ask = [], models.ask


def timed(*args, **more):
    start = time.monotonic()
    try:
        return ask(*args, **more)
    finally:
        asked.append(round(time.monotonic() - start, 1))


models.ask = timed  # his abilities take it from there when they are read

CALLED = ("the living room", "the kitchen", "the office", "the bedroom", "the hall", "the cellar")
names = {number: CALLED[i % len(CALLED)] for i, number in enumerate(dict.fromkeys(stops))}
rooms = {number: playroom.Room(number) for number in names}
dice, host, wrong, his = random.Random(1), Host(), [], None
if said := host.load().get("room_map"):  # the same program that has it on him, without a workshop that would mend it
    sys.exit(f"room_map can't be used: {said}")


def do(ability: str, /, **given) -> dict:
    start = time.monotonic()
    asked.clear()
    got = host.do(ability, given, 400)
    print(f"\n{ability}({', '.join(f'{k}={v!r}' for k, v in given.items())}): {time.monotonic() - start:.1f} s"
          + (f"; each question to a model: {sorted(asked)}" if asked else ""))
    if not got["ok"]:
        wrong.append(f"{ability}: {got['why']}")
        print("   IT DID NOT WORK:", got["why"])
        return {}
    return got["says"] if isinstance(got["says"], dict) else {"says": got["says"]}


def carried(number: int, again: bool) -> tuple[float, float, float]:
    """Into that room. Where he stands there now."""
    global his
    room, at = rooms[number], []
    while again and not at:
        x, y, deg = dice.uniform(-0.6, 0.6), dice.uniform(-0.6, 0.6), dice.uniform(-180, 180)
        if math.dist((x, y), room.start[:2]) > 0.35 and abs((deg - room.start[2] + 180) % 360 - 180) > 60 and not any(
                room.blocked(x + dx, y + dy) for dx in (-0.12, 0, 0.12) for dy in (-0.12, 0, 0.12)):
            at = [round(x, 2), round(y, 2), round(deg)]
    if his:
        his.terminate()
        his.wait()
    his = subprocess.Popen([sys.executable, str(DRAWN / "playroom.py"), str(number), *(["--at", *map(str, at)] if at else [])],
                           stdout=subprocess.PIPE, text=True, env=os.environ)
    for line in his.stdout:
        if line.startswith("That is all"):
            break
    else:
        sys.exit("the drawn room did not come up")
    time.sleep(1.5)  # his abilities hear that he was set down
    return tuple(at) or room.start


def stands(start: tuple[float, float, float]) -> tuple[float, float, float]:
    """In the drawn room: from where he was set down, and how far he says he has come since."""
    x, y, turned = BodyClient().now().place
    a = math.radians(start[2])
    return start[0] + x * math.cos(a) - y * math.sin(a), start[1] + x * math.sin(a) + y * math.cos(a), start[2] + turned


def degrees(words: str) -> float:
    """To his left, from "46 degrees to my right"."""
    if number := re.search(r"(\d+) degrees to my (left|right)", words):
        return float(number[1]) * (1 if number[2] == "left" else -1)
    return 180.0 if "behind" in words else 0.0


def metres(words: str) -> float:
    number = re.search(r"([\d.]+) (m|cm)\b", words)
    return float(number[1]) / (100 if number[2] == "cm" else 1)


def everything(number: int, start: tuple[float, float, float]) -> None:
    """Asks for each thing that is there, and holds what he says against where it is."""
    room, at = rooms[number], stands(start)
    print(f"\n   {'what is there':24}{'really':>18}   what he says")
    for name, place, _ in room.all_of_it():
        far, left = room.far(place, at)
        half = next((t.half for t in room.things if t.name == name), 0.0)
        got = host.do("where_in_room", {"what": name}, 400)
        says = got["says"] if got["ok"] else {"why": got["why"]}
        told = [t for t in says.get("on_my_map", []) if "where" in t]
        off = [(abs((degrees(t["where"]) - left + 180) % 360 - 180), abs(metres(t["how_far"]) - max(0, far - half)), t) for t in told]
        beside, near, one = min(off, key=lambda o: o[0] + 30 * o[1], default=(999, 9, None))
        good = beside < 20 and near < 0.4
        if not good:
            wrong.append(f"{name} in {names[number]}")
        really = f"{far:.2f} m, {abs(left):.0f} {'left' if left > 0 else 'right'}"
        print(f"   {name:24}{really:>18}   " + (f"{one['what']}: {one['how_far']}, {one['where']}" if one else json.dumps(says)[:160])
              + ("" if good else "   <-- WRONG"))


try:
    been: dict[int, str] = {}
    for number in stops:
        again = number in been
        start = carried(number, again)
        print(f"\n\n==== He is carried into {names[number]} (drawn room {number}), "
              f"{'where he has been before, and set down elsewhere' if again else 'which is new to him'}")
        if again:
            thing = rooms[number].things[0]
            says = do("where_in_room", what=thing.name)  # nobody tells him where he is
            print("   " + json.dumps(says, ensure_ascii=False)[:700])
            at, right = stands(start), str(says.get("room", "")).lower().removeprefix("the ") == names[number].removeprefix("the ")
            far, left = rooms[number].far(thing, at)
            print(f"   really: {names[number]}; {far:.2f} m, {abs(left):.0f} degrees to his {'left' if left > 0 else 'right'}")
        else:
            # "this is the living room" are the first words that he has proposed himself; later he is asked where he is
            says = (do("which_room") if been else do("name_room", name=names[number])) or do("map_room")
            print("   " + json.dumps({k: v for k, v in says.items() if k != "mapped"}, ensure_ascii=False)[:500])
            right = bool(says) and not says.get("known_before") and not any(name in str(says.get("room")) for name in been.values())
            if says.get("room") != names[number]:
                print("   " + json.dumps(do("name_room", name=names[number]), ensure_ascii=False))
        print("   THAT IS RIGHT" if right else "   THAT IS WRONG")
        if not right:
            wrong.append(f"which room it is, in {names[number]}")
        been[number] = names[number]
        everything(number, start)
        for other in [n for n in been if n != number][:1]:
            says = do("where_in_room", what=rooms[other].things[0].name, room=names[other])
            print("   " + json.dumps(says, ensure_ascii=False)[:500])
    print("\n\nshow_map:", json.dumps(do("show_map"), ensure_ascii=False))
    kept = {p.name: json.loads(p.read_text()) for p in (out / "user/abilities/room_map").glob("*.json")}
    print("rooms he keeps:", {name: len(r.get("things", [])) for book in kept.values() if isinstance(book.get("rooms"), dict)
                              for name, r in ((r["name"], r) for r in book["rooms"].values())}, "| there are", len(names))
finally:
    if his:
        his.terminate()
print("\nWRONG:" if wrong else "\nEverything is right.", *wrong, sep="\n   ")
print("\nHis page:", out / "user/abilities/room_map/page")
