"""His maps of the rooms (abilities/room_map): he knows each by what stands there, and where things are from wherever he stands. The
models here see everything right, and nothing is drawn."""

import math
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from teddypi.abilities import AbilityError, room_map
from teddypi.abilities.room_map import rooms, walls

LIVING = {"the sofa": (1.5, 0.4), "the lamp": (0.3, 1.6), "the white door": (-1.8, 0.2), "the shelf": (-0.9, -1.5), "the ball": (0.8, -0.6)}
KITCHEN = {"the stove": (1.2, 1.1), "the table": (0.2, -1.0), "the lamp": (-1.4, 0.3), "the white door": (1.7, -0.8), "the bin": (-0.5, 1.2)}


@pytest.fixture
def he(monkeypatch, tmp_path):
    """Somebody who can be carried: `he.stands(room, x, y, degrees)`, and he looks around as often as `he.looked` says."""
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    he = SimpleNamespace(looked=0, said=[])

    def stands(room, x=0.0, y=0.0, turned=0.0):
        he.room, he.at = room, (x, y, turned)
        room_map._carried()

    def sees():
        he.looked += 1
        a, out = math.radians(-he.at[2]), []
        for name, (x, y) in he.room.items():
            x, y = x - he.at[0], y - he.at[1]
            out.append({"name": name, "kind": "door" if "door" in name else "furniture", "on": "the wall" if "door" in name else "",
                        "measured": True, "x": x * math.cos(a) - y * math.sin(a), "y": x * math.sin(a) + y * math.cos(a), "wide": 0.4,
                        "low": 0.0, "high": 1.0, "more": False, "faces": 0.0, "seen": 1.8e9})
        (folder_of_it() / room_map.LAST).write_bytes(b"picture")
        return out, [], ""

    def ask(prompt, pictures=(), schema=None, **_):
        """Which room is it: the one with most of the things that he sees."""
        now, *known = ([(int(n), name) for n, name in re.findall(r"^(\d+): (.+?)(?:, on .*)?$", part, re.M)]
                       for part in re.split(r"^Room \d+, picture \d+:$", prompt.partition("What he sees now:")[2], flags=re.M))
        same = [[{"now": n, "then": t} for n, a in now for t, b in then if a == b] for then in known]
        best = max(range(len(known)), key=lambda k: len(same[k]))
        return {"room": best + 1 if len(same[best]) > 2 else 0, "same": same[best]}

    folder_of_it = lambda: room_map._seen_as("1").parent.parent
    monkeypatch.setattr(room_map, "BodyClient", lambda: SimpleNamespace(now=lambda: SimpleNamespace(place=(0.0, 0.0, 0.0))))
    monkeypatch.setattr(room_map, "_look_round", sees)
    monkeypatch.setattr(room_map, "say", he.said.append)
    monkeypatch.setattr(room_map, "find_thing", lambda what: {"found": what, "how_far": "about 1.5 m"})
    monkeypatch.setattr(rooms, "ask", ask)
    he.stands = stands
    return he


def where(what, **more):
    return [(t["what"], t["where"]) for t in room_map.where_in_room(what, **more)["on_my_map"]]


def test_he_knows_each_room_again_wherever_he_is_put_down(he):
    he.stands(LIVING)
    for asks in ({"what": "behind you"}, {"room": "the kitchen"}, {"what": "the stove", "room": "the kitchen"}, {}):
        with pytest.raises(AbilityError, match="no map of any room yet"):
            room_map.where_in_room(**asks)
    assert room_map.where_in_room("the sofa")["how_far"] == "about 1.5 m" and not he.looked, "one thing he just looks for"
    assert room_map.name_room("the living room")["room"] == "the living room"  # the first word of all
    assert where("the ball") == [("the ball", "37 degrees to my right")] and he.looked == 1
    he.stands(KITCHEN)
    assert not (got := room_map.which_room())["known_before"] and got["rooms_i_knew"] == ["the living room"]
    assert room_map.name_room("the kitchen") == {"room": "the kitchen"} and he.looked == 2 and len(he.said) == 1
    assert list(room_map.where_in_room("the sofa")["in_other_rooms"]) == ["the living room"]
    he.stands(LIVING, 0.8, 0.4, 90)
    assert where("sofa") == [("the sofa", "90 degrees to my right")] and he.looked == 3 and len(he.said) == 2
    assert room_map.which_room()["room"] == "the living room" and he.looked == 3
    assert [r["i_am_here"] for r in room_map.show_map()["rooms"]] == [True, False]


def test_what_stands_elsewhere_now_is_there_once_and_what_is_gone_goes(he):
    he.stands(LIVING)
    room_map.map_room("the living room")
    he.stands(LIVING | {"the ball": (-0.5, 1.2)}, 0.2, 0.1, -40)
    assert len(where("the ball")) == 1
    without = {name: at for name, at in LIVING.items() if name != "the ball"}
    he.stands(without)
    assert len(where("the ball")) == 1, "once he may have overlooked it"
    he.stands(without)
    room_map.which_room()
    assert "on_my_map" not in room_map.where_in_room("the ball")


def test_he_took_it_for_another_room(he):
    he.stands(LIVING)
    room_map.name_room("the living room")
    he.stands(LIVING, 0.5, 0.5, 30)
    assert room_map.which_room()["room"] == "the living room"
    room_map.name_room("the bedroom", mistaken=True)
    assert [r["name"] for r in room_map.show_map()["rooms"]] == ["the living room", "the bedroom"]


@pytest.mark.parametrize("what, are", [
    ("the door", ["the white door"]), ("the wall", ["the wall with the white door"]), ("the wall with the door", ["the wall with the white door"]),
    ("the picture on the wall", ["the red picture"]), ("what hangs on the wall?", ["the white door", "the red picture"]),
    ("pictures", ["the red picture"]), ("the book on the shelf", ["the blue book"]), ("what stands next to the shelf", ["the shelf"]),
    ("on the shelf", ["the blue book"]), ("the red book", []), ("behind you", []), ("", [])])
def test_what_they_mean(what, are):
    things = [{"name": name, "kind": kind, "on": on} for name, kind, on in (
        ("the white door", "door", "the wall"), ("the wall with the white door", "wall", ""), ("the red picture", "thing", "the wall"),
        ("the shelf", "furniture", ""), ("the blue book", "thing", "the shelf"), ("the green book", "thing", ""))]
    assert [t["name"] for t in room_map._meant(what, things)] == are


def test_he_maps_a_drawn_room_with_his_own_eyes_and_everything_is_where_he_says(tmp_path):
    """From the first word to where each thing is, through his lens and his neck; only the models are none."""
    trial = [sys.executable, Path(__file__).parents[1] / "tools/model_eval/rooms_trial.py", "3", "--perfect"]
    got = subprocess.run(trial, env=os.environ | {"ROOMS_TRIAL_OUT": str(tmp_path / "out")}, text=True, timeout=150,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert not got.returncode, got.stdout[-3000:]
    assert "10 of 10 things are where he says. Everything is right." in got.stdout


def test_a_wall_that_goes_on_above_his_picture_does_not_end_there():
    """He sees up to 49 degrees, and the wall ahead of him ends at 50. A model that says it ends where his picture does would have
    him think that it is nearer."""
    sees = walls.Look(np.zeros((1020, 810, 3), np.uint8), 0.0, (0.0, 0.0, 0.35), np.full(810, 49.0))

    def at(aside, up):
        return (walls.LEFT - aside) / (walls.LEFT + walls.RIGHT), (walls.TOP - up) / (walls.TOP - walls.BOTTOM)
    floor = [at(a, -math.degrees(math.atan2(0.35 * math.cos(math.radians(a)), 1.8))) for a in (20, -20)]
    one, = walls.room([(sees, {"floor": floor, "top": [at(20, 52), at(-20, 52)]})])[0]
    assert one["p"][0] == pytest.approx(1.8, abs=0.02) and one["q"][0] == pytest.approx(1.8, abs=0.02)
