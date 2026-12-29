"""Teddy's own map of the room (abilities/room_map), made in a drawn room by his real code and his real models, and held against what
really stands there. Nothing of him moves, speaks or films: `playroom.py` beside this is his body program and his camera, in a folder
of its own. Half a minute to two minutes.

On him: cd /home/pi/teddypi && systemd-run --user --pipe --wait -q -p EnvironmentFile=/home/pi/teddypi/.env -p Nice=10 \
    -p MemoryMax=1500M -p WorkingDirectory=/home/pi/teddypi .venv/bin/python THIS_FOLDER/map_trial.py [ROOM] [OUT]

ROOM: a number, 3 by default. --turned DEG: so far he has turned to the left since his cables were laid out, 120 are the most;
--free: no cables. OUT: where the map, the page and the pictures go (/tmp/map_trial/ROOM), nothing of a home is in it.
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
how = sys.argv[sys.argv.index("--turned"):][:2] if "--turned" in sys.argv else ["--free"] if "--free" in sys.argv else []
sys.argv = [a for a in sys.argv if a not in how]
number = sys.argv[1] if len(sys.argv) > 1 else "3"
out = Path(sys.argv[2] if len(sys.argv) > 2 else f"/tmp/map_trial/{number}{''.join(how)}").resolve()
os.environ |= {"TEDDYPI_RUN_DIR": str(out / "run"), "TEDDYPI_USER_DIR": str(out / "user")}
if len(sys.argv) < 3:
    shutil.rmtree(out, ignore_errors=True)
for name in ("run", "user"):
    (out / name).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))
import playroom  # noqa: E402 - it looks where its run dir is


def real(room) -> list[dict]:
    """What stands and hangs there: name, x, y, how high its upper edge is. Walls are at +-WALLS."""
    rows = []
    for t in room.things:
        high = max(z + (size[1] if kind == "cylinder" else size[1] + size[0] if kind == "capsule" else size[-1]) for kind, size, (_, _, z), _, _ in t.parts)
        rows.append({"name": t.name, "x": t.x, "y": t.y, "half": t.half, "high": high})
    for side, a in (("n", 0.0), ("e", 90.0), ("s", 180.0), ("w", -90.0)):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        along, high, name = (0.5, 2.0, "the door") if side == room.door else (-0.4, 1.72, "a picture on the wall")
        rows.append({"name": name, "x": playroom.WALLS * c - along * s, "y": playroom.WALLS * s + along * c, "half": 0.0, "high": high})
    return rows


def in_the_room(place) -> tuple[float, float, float]:
    """His places count from where he was set down."""
    (x0, y0, turned), (x, y, heading) = room.start, place
    c, s = math.cos(math.radians(turned)), math.sin(math.radians(turned))
    return x0 + c * x - s * y, y0 + s * x + c * y, turned + heading


def lists(got):
    """Every list of things with a place in it, wherever his files have it."""
    if isinstance(got, list) and got and all(isinstance(t, dict) and {"name", "x", "y"} <= t.keys() for t in got):
        yield got
    elif isinstance(got, (dict, list)):
        for more in got.values() if isinstance(got, dict) else got:
            yield from lists(more)


began, room = time.time(), playroom.Room(int(number))
his = subprocess.Popen([sys.executable, str(HERE / "playroom.py"), number, *how], stdout=subprocess.PIPE, text=True, env=os.environ)
for line in his.stdout:
    print(line.rstrip())
    if "That is all" in line:
        break
try:
    from teddypi.abilities import room_map
    from teddypi.core.client import BodyClient

    asked, ask = [], getattr(room_map, "ask", None)

    def timed(*args, **more):
        start = time.time()
        try:
            return ask(*args, **more)
        finally:
            asked.append(round(time.time() - start, 1))
    if ask:
        room_map.ask = timed
    start, him = time.time(), BodyClient()
    got = room_map.map_room()
    print(f"\nmap_room: {time.time() - start:.0f} s; each question to a model: {asked}")
    print(json.dumps(got, ensure_ascii=False))
    time.sleep(3)  # he turns back meanwhile
    at = in_the_room(him.now().place)
    print("he stands at", [round(v, 2) for v in at], "and began at", [round(v, 2) for v in room.start])
    print("his cables:", him.teddyd.state(fresh=True)["tether"])
    files = [p for p in sorted((out / "user/abilities/room_map").rglob("*.json")) if "page" not in p.parts]
    made = max((t for p in files for t in lists(json.loads(p.read_text()))), key=len, default=[])
    made = [t | dict(zip("xy", in_the_room((t["x"], t["y"], 0))[:2])) for t in made]
    print(f"\n{'on the map':36}{'x':>6}{'y':>6}{'wide':>6}{'low':>6}{'high':>6}")
    for t in sorted(made, key=lambda t: (t.get("kind") == "wall", t["name"])):
        note = ""
        if t.get("kind") == "wall" or "wall" in t["name"].split()[-1]:
            note = f"   a wall: {min(playroom.WALLS - abs(t['x']), playroom.WALLS - abs(t['y']), key=abs):+.2f} m before the real one"
        print(f"{t['name'][:35]:36}" + "".join(f"{t.get(k, math.nan) if isinstance(t.get(k, math.nan), (int, float)) else math.nan:6.2f}"
                                               for k in ("x", "y", "wide", "low", "high")) + note)
    print(f"\n{'what is there':36}{'x':>6}{'y':>6}{'high':>6}   the nearest on the map that is no wall")
    for r in real(room):
        near = min((t for t in made if t.get("kind") != "wall"), key=lambda t: math.hypot(t["x"] - r["x"], t["y"] - r["y"]), default=None)
        off = near and max(0.0, math.hypot(near["x"] - r["x"], near["y"] - r["y"]) - r["half"])
        print(f"{r['name']:36}{r['x']:6.2f}{r['y']:6.2f}{r['high']:6.2f}   "
              + (f"{near['name']}, {off:.2f} m off, high {near.get('high')}" if near and off < 0.6 else "NOTHING THERE"))
    print("walls on the map:", sum(t.get("kind") == "wall" for t in made), "| things on the map:", len(made))
    for what in (room.things[0].name, "the door", "the picture on the wall", "the sofa"):
        try:
            says = room_map.where_in_room(what)
        except Exception as e:  # noqa: BLE001
            says = f"{type(e).__name__}: {e}"
        far, left = room.far(room.things[0], at)
        print(f"\nwhere_in_room({what!r}):", json.dumps(says, ensure_ascii=False)[:600])
        if what == room.things[0].name:
            print(f"   really: {far:.2f} m, {abs(left):.0f} degrees to his {'left' if left > 0 else 'right'}")
    print("\nshow_map:", json.dumps(room_map.show_map(), ensure_ascii=False))
    for p in files:
        print(f"\n{p.relative_to(out)}: {json.dumps(json.loads(p.read_text()), ensure_ascii=False)[:6000]}")
finally:
    his.terminate()
print(f"\nall of it {time.time() - began:.0f} s; the page is in {out / 'user/abilities/room_map/page'}")
