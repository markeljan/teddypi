"""Are Teddy's maps of the rooms right? He is carried from one drawn room into another and back (playroom.py), makes his maps
there with his own eyes, models and code (abilities/room_map), and is asked where everything is. What he says is held against
where it stands. Does he know a room again, and that another one is new?

    python tools/model_eval/rooms_trial.py                 # rooms 3, 11 and 3 again: a minute for each, some 13 questions to his models
    python tools/model_eval/rooms_trial.py 5 --perfect     # one room, by a model that sees everything right: is it his code, or his eyes?

A number that comes again is a room that he has been in: he is set down there elsewhere, looking another way. Nothing of the real
one moves, speaks, looks or forgets for it. Everything goes to /tmp/rooms_trial (or ROOMS_TRIAL_OUT), his page of these rooms too.
"""

from __future__ import annotations

import argparse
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

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("ROOMS_TRIAL_OUT", "/tmp/rooms_trial")).resolve()
CALLED = ("the living room", "the kitchen", "the office", "the bedroom", "the hall", "the cellar")
BESIDE_DEG, OFF_M = 20, 0.4  # so wrong may be what he says


class Trial:
    def __init__(self, stops: list[int], perfect: bool) -> None:
        import playroom
        from teddypi.abilities.__main__ import Host
        from teddypi.mind import models

        self.stops, self.wrong, self.asked, self.told, self.sees, ask = stops, [], [], [], None, models.ask
        self.names = {number: CALLED[i % len(CALLED)] for i, number in enumerate(dict.fromkeys(stops))}
        self.rooms = {number: playroom.Room(number) for number in self.names}
        self.dice, self.his = random.Random(1), None
        if perfect:
            from perfect import Perfect

            self.sees = Perfect()
            ask = self.sees.ask

        def timed(*args, **more):
            start = time.monotonic()
            try:
                return ask(*args, **more)
            finally:
                self.asked.append(round(time.monotonic() - start, 1))
        models.ask = timed  # his abilities take it from there when they are read
        self.host = Host()  # the same program that has it on him, without a workshop that would mend it
        if said := self.host.load().get("room_map"):
            sys.exit(f"room_map can't be used: {said}")

    def do(self, ability: str, /, **given) -> dict:
        start = time.monotonic()
        self.asked.clear()
        got = self.host.do(ability, given, 400)
        print(f"\n{ability}({', '.join(f'{k}={v!r}' for k, v in given.items())}): {time.monotonic() - start:.1f} s"
              + (f"; each question to a model: {sorted(self.asked)}" if self.asked else ""))
        if not got["ok"]:
            self.wrong.append(f"{ability}: {got['why']}")
            print("   IT DID NOT WORK:", got["why"])
            return {}
        return got["says"] if isinstance(got["says"], dict) else {"says": got["says"]}

    def carried(self, number: int, again: bool) -> tuple[float, float, float]:
        """Into that room. Where he stands there now."""
        room, at = self.rooms[number], ()
        while again and not at:
            x, y, deg = self.dice.uniform(-0.6, 0.6), self.dice.uniform(-0.6, 0.6), self.dice.uniform(-180, 180)
            if math.dist((x, y), room.start[:2]) > 0.35 and abs((deg - room.start[2] + 180) % 360 - 180) > 60 and not any(
                    room.blocked(x + dx, y + dy) for dx in (-0.12, 0, 0.12) for dy in (-0.12, 0, 0.12)):
                at = round(x, 2), round(y, 2), round(deg)
        self.put_down()
        self.his = subprocess.Popen([sys.executable, str(HERE / "playroom.py"), str(number), *(["--at", *map(str, at)] if at else [])],
                                    stdout=subprocess.PIPE, text=True)
        if not any(line.startswith("That is all") for line in self.his.stdout):
            sys.exit("the drawn room did not come up")
        time.sleep(1.5)  # his abilities hear that he was set down
        if self.sees:
            self.sees.stands(room, at or room.start)
        return at or room.start

    def put_down(self) -> None:
        if self.his:
            self.his.terminate()
            self.his.wait()

    def everything(self, number: int, start: tuple[float, float, float]) -> None:
        """Asks for each thing that is there, and holds what he says against where it is."""
        room, at = self.rooms[number], stands(start)
        print(f"\n   {'what is there':24}{'really':>18}   what he says")
        for name, place, _ in room.all_of_it():
            far, left = room.far(place, at)
            half = next((t.half for t in room.things if t.name == name), 0.0)
            got = self.host.do("where_in_room", {"what": name}, 400)
            says = got["says"] if got["ok"] else {"why": got["why"]}
            told = [t for t in says.get("on_my_map", []) if "where" in t]
            off = [(abs((degrees(t["where"]) - left + 180) % 360 - 180), abs(metres(t["how_far"]) - max(0, far - half)), t) for t in told]
            beside, near, one = min(off, key=lambda o: o[0] + 30 * o[1], default=(999, 9, None))
            self.told.append(good := beside < BESIDE_DEG and near < OFF_M)
            if not good:
                self.wrong.append(f"{name} in {self.names[number]}")
            really = f"{far:.2f} m, {abs(left):.0f} {'left' if left > 0 else 'right'}"
            print(f"   {name:24}{really:>18}   " + (f"{one['what']}: {one['how_far']}, {one['where']}" if one else json.dumps(says)[:160])
                  + ("" if good else "   <-- WRONG"))

    def into(self, number: int, been: list[int]) -> None:
        called, again = self.names[number], number in been
        start = self.carried(number, again)
        print(f"\n\n==== He is carried into {called} (drawn room {number}), "
              f"{'where he has been before, and set down elsewhere' if again else 'which is new to him'}")
        if again:  # nobody tells him where he is
            thing = self.rooms[number].things[0]
            says = self.do("where_in_room", what=thing.name)
            print("   " + json.dumps(says, ensure_ascii=False)[:700])
            right = str(says.get("room", "")).lower().removeprefix("the ") == called.removeprefix("the ")
            far, left = self.rooms[number].far(thing, stands(start))
            print(f"   really: {called}; {far:.2f} m, {abs(left):.0f} degrees to his {'left' if left > 0 else 'right'}")
        else:  # a name may be the first word of all that he hears about rooms; later he is asked where he is
            says = (self.do("which_room") if been else self.do("name_room", name=called)) or self.do("map_room")
            print("   " + json.dumps({k: v for k, v in says.items() if k != "mapped"}, ensure_ascii=False)[:500])
            right = bool(says) and not says.get("known_before") and not any(self.names[n] in str(says.get("room")) for n in been)
            if says.get("room") != called:
                print("   " + json.dumps(self.do("name_room", name=called), ensure_ascii=False))
        print("   THAT IS RIGHT" if right else "   THAT IS WRONG")
        if not right:
            self.wrong.append(f"which room it is, in {called}")
        self.everything(number, start)
        if other := next((n for n in been if n != number), None):
            says = self.do("where_in_room", what=self.rooms[other].things[0].name, room=self.names[other])
            print("   " + json.dumps(says, ensure_ascii=False)[:500])

    def run(self) -> str:
        try:
            for i, number in enumerate(self.stops):
                self.into(number, self.stops[:i])
            says = self.do("show_map")
            print("   " + json.dumps(says, ensure_ascii=False))
            if (keeps := len(says.get("rooms", []))) != len(self.names):
                self.wrong.append(f"he keeps {keeps} rooms, and there are {len(self.names)}")
        finally:
            self.put_down()
        return "\n   ".join([f"\n{sum(self.told)} of {len(self.told)} things are where he says."
                             f"{' WRONG:' if self.wrong else ' Everything is right.'}", *self.wrong])


def stands(start: tuple[float, float, float]) -> tuple[float, float, float]:
    """In the drawn room: from where he was set down, and how far he says he has come since."""
    from teddypi.core.client import BodyClient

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


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("rooms", nargs="*", type=int, default=[3, 11, 3])
    p.add_argument("--perfect", action="store_true", help="ask no model: what they would say if they saw everything right")
    a = p.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    os.environ |= {"TEDDYPI_RUN_DIR": str(OUT / "run"), "TEDDYPI_USER_DIR": str(OUT / "user")}  # before anything of his is read
    for name in ("run", "user"):
        (OUT / name).mkdir(parents=True)
    sys.stdout.reconfigure(line_buffering=True)
    sys.path.insert(0, str(HERE))
    trial = Trial(a.rooms, a.perfect)
    print(trial.run())
    print("\nHis page:", OUT / "user/abilities/room_map/page")
    sys.exit(bool(trial.wrong))


if __name__ == "__main__":
    main()
