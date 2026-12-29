"""Teddy's own map of the room (abilities/room_map), made in a drawn room by his real code and his real models. Nothing of him
moves, speaks or films: `playroom.py` beside this is his body program and his camera, in a folder of its own. Takes 2 to 4 minutes.

On him: cd /home/pi/teddypi && systemd-run --user --pipe --wait -q -p EnvironmentFile=/home/pi/teddypi/.env -p Nice=10 \
    -p MemoryMax=1500M -p WorkingDirectory=/home/pi/teddypi .venv/bin/python THIS_FOLDER/map_trial.py [ROOM] [OUT]

ROOM: a number, 3 by default. OUT: where the map, the page and the pictures go (/tmp/map_trial/ROOM), nothing of a home is in it.
"""
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
number = sys.argv[1] if len(sys.argv) > 1 else "3"
out = Path(sys.argv[2] if len(sys.argv) > 2 else f"/tmp/map_trial/{number}").resolve()
os.environ |= {"TEDDYPI_RUN_DIR": str(out / "run"), "TEDDYPI_USER_DIR": str(out / "user")}
for name in ("run", "user"):
    (out / name).mkdir(parents=True, exist_ok=True)

began = time.time()
room = subprocess.Popen([sys.executable, str(HERE / "playroom.py"), number], stdout=subprocess.PIPE, text=True, env=os.environ)
truth = {}
for line in room.stdout:
    print(line.rstrip())
    if got := re.match(r"  (.+): ([\d.]+) m, (\d+) degrees to his (left|right)", line):
        truth[got[1]] = float(got[2]), int(got[3]) * (1 if got[4] == "left" else -1)
    if "one door" in line:
        break
try:
    from teddypi.abilities import room_map
    from teddypi.core.client import BodyClient
    from teddypi.mind import models

    print(f"the room is there after {time.time() - began:.0f} s")
    asked, real = [], room_map.ask

    def ask(*args, **more):
        start = time.time()
        try:
            return real(*args, **more)
        finally:
            asked.append(round(time.time() - start, 1))
    room_map.ask = ask
    start, him = time.time(), BodyClient()
    at = him.now().place
    got = room_map.map_room()
    print(f"\nmap_room: {time.time() - start:.0f} s; each question to a model: {asked}")
    print(json.dumps(got, indent=1, ensure_ascii=False))
    made = json.loads((out / "user/abilities/room_map/map.json").read_text())["things"]
    print(f"\n{'on the map':34}{'kind':10}{'far':>5}{'left':>6}{'wide':>6}{'low':>6}{'high':>6}  measured, on")
    for t in made:
        x, y = t["x"] - at[0], t["y"] - at[1]
        t["polar"] = math.hypot(x, y), (math.degrees(math.atan2(y, x)) - at[2] + 180) % 360 - 180
        print(f"{t['name'][:33]:34}{t['kind']:10}{t['polar'][0]:5.2f}{t['polar'][1]:6.0f}{t['wide']:6.2f}{t['low']:6.2f}{t['high']:6.2f}"
              f"  {'yes' if t['measured'] else 'no '} {t['on']}")
    print("\nwhat is there, and the nearest on the map with a word of its name:")
    for name, (far, left) in truth.items():
        same = [t for t in made if set(name.split()[1:]) & set(re.findall(r"\w+", t["name"].lower()))]
        near = min(same, key=lambda t: math.dist((far * math.cos(math.radians(left)), far * math.sin(math.radians(left))),
                                                 (t["polar"][0] * math.cos(math.radians(t["polar"][1])), t["polar"][0] * math.sin(math.radians(t["polar"][1])))),
                   default=None)
        off = near and math.dist(*[(f * math.cos(math.radians(a)), f * math.sin(math.radians(a))) for f, a in ((far, left), near["polar"])])
        print(f"  {name:24}{far:5.2f} m {left:5.0f}   " + (f"{near['name']}, {off:.2f} m off" if near else "NOT ON THE MAP"))
    for what in ("", next(iter(truth)), "the door", "the sofa"):
        print(f"\nwhere_in_room({what!r}):", json.dumps(room_map.where_in_room(what), ensure_ascii=False)[:700])
    print("\nshow_map:", room_map.show_map())
    print("rested:", {str(k): v for k, v in getattr(models, "_rests", {}).items()} or "no route")
finally:
    room.terminate()
print(f"\nall of it {time.time() - began:.0f} s; the page is in {out / 'user/abilities/room_map/page'}")
