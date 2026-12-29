"""The model test (tools/model_eval): whoever is right there is really right."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "tools/model_eval"))
import jobs
import playroom
import questions


def test_things_are_named_in_whatever_words():
    said = ("There are a yellow cube, a green cube, a plant in a reddish-brown pot, a gray wastebasket, a red and a blue cup, and what look "
            "like two slippers, one yellow and one black.")
    for colour, kind in (("yellow", "cube"), ("green", "cube"), ("", "plant"), ("", "bin"), ("red", "cup"), ("blue", "cup"),
                         ("yellow", "slipper"), ("black", "slipper")):
        assert jobs.spoken_of(said, colour, kind), (colour, kind)
    for colour, kind in (("red", "cube"), ("yellow", "cup"), ("green", "slipper"), ("", "chair")):
        assert not jobs.spoken_of(said, colour, kind), (colour, kind)
    assert not jobs.spoken_of("a red ball and a blue cup", "blue", "ball")


def test_a_point_counts_when_it_is_on_the_thing():
    mask = np.zeros((480, 640), np.uint8)
    mask[200:240, 300:340] = 1
    there = {"found": True, "x": 500, "y": 458, "floor_x": 500, "floor_y": 500}
    assert questions.right("photo", {}, there, mask).ok == 1
    assert questions.right("native", {}, '```json\n[{"point": [458, 500], "label": "it"}]\n```', mask).ok == 1  # y comes first
    beside = questions.right("photo", {}, there | {"x": 700}, mask)
    assert beside.ok == 0 and beside.bad
    assert questions.right("photo", {"absent": True}, {"found": False}).ok == 1
    assert questions.right("native", {"absent": True}, "[]").ok == 1
    assert questions.right("photo", {"absent": True}, there).bad


@pytest.mark.parametrize("kind, truth, right, wrong", [
    ("watch", {"yes": True}, {"happened": 0.95}, {"happened": 0.4}),
    ("whom", {"yes": True}, "90", {"for_him": 0.1}),
    ("people", {"kind": "away"}, {"people": [{"facing": False}]}, {"people": [{"facing": True}]}),
    ("move", {"yes": False, "fell": True}, {"did_it": "no", "fell": True}, {"did_it": {"yes": 0.8, "partly": 0.1, "no": 0.1}, "fell": 0.1}),
    ("search", {"answer": "brewers"}, "The Milwaukee Brewers.", "The Dodgers."),
])
def test_right_and_wrong(kind, truth, right, wrong):
    assert questions.right(kind, truth, right).ok == 1
    assert questions.right(kind, truth, wrong).ok == 0


def test_a_room_is_the_same_each_time_and_he_can_walk_up_to_what_is_in_it():
    room = playroom.Room(210)
    assert [(t.name, t.x) for t in room.things] == [(t.name, t.x) for t in playroom.Room(210).things]
    assert not {t.name for t in room.things} & set(room.absent)

    class He:
        did, bumps, at = [], 0, room.start

    he, first = He(), room.things[0]
    he.room = room
    assert not jobs.came(he, "")[0]
    way = np.array([room.start[0] - first.x, room.start[1] - first.y])
    x, y = np.array([first.x, first.y]) + way / np.hypot(*way) * (first.half + 0.3)
    he.at = (x, y, float(np.degrees(np.arctan2(first.y - y, first.x - x))))
    assert jobs.came(he, "")[0] and jobs.faced(he, "")[0]
