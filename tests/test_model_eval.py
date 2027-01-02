"""The model test (tools/model_eval): whoever is right there is really right."""

import asyncio
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import needs_model

sys.path.insert(0, str(Path(__file__).parents[1] / "tools/model_eval"))
import jobs
import playroom
import questions
import streaming
from google.genai import types

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.lab.sim import ensure_gl
from teddypi.motion.around import look_around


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
    assert questions.right("alike", {"absent": True}, there).bad


@needs_model
def test_the_ball_before_his_foot_is_where_he_reckons_it():
    ensure_gl()
    shown = []
    for one in questions.toes(4):
        mask = cv2.imdecode(np.frombuffer(one.truth.pop("mask"), np.uint8), 0)
        y, x = (1000 * k.mean() / size for k, size in zip(np.nonzero(mask), mask.shape))
        mark = questions.right("toes", one.truth, {"found": True, "called": "", "x": x, "y": y, "floor_x": -1, "floor_y": -1}, mask)
        assert mark.ok and mark.off < (2.5 if one.truth["ahead"] < 0.13 else 1)  # the nearer, the less he sees of its near side
        shown.append((one.truth["ahead"], (mask > 0).sum()))
    assert shown[0][0] < 0.115 and shown[0][1] < shown[3][1] / 2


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


def test_whoever_builds_him_something_with_eyes_tries_it_in_that_room():
    """workshop/guide.md: his body program and his camera there, for any other program."""
    room = subprocess.Popen([sys.executable, playroom.__file__, "3"], stdout=subprocess.PIPE, text=True)
    try:
        assert "the chair: 1.28 m, 177 degrees to his right, up to 0.90 m" in "".join(iter(room.stdout.readline, "That is all.\n"))
        him = BodyClient()
        views = look_around(him, (0, 100)).views
        assert [round(v.heading / 100) for v in views] == [0, 1] and views[0].bgr.std() > 10 < np.abs(views[0].bgr.astype(int) - views[1].bgr).mean()
        assert him.act("wave", wait=True)["state"] == "done" and bus.recent("felt.set_down", n=1)
        assert "my cables would wind around me" in him.turn(150)["why"]  # as the real one
        him.turn(-him.now().place[2])
        was, went = him.now().place, him.act("walk_forward", 3, wait=True)["went_cm"][0] / 100
        time.sleep(0.1)
        assert abs(was[2]) < 15 and him.now().place[0] - was[0] == pytest.approx(went, abs=0.02)  # as he was set down is ahead
        with pytest.raises(BodyError, match="unknown move fly"):
            him.act("fly")
    finally:
        room.kill()
        room.wait()


def test_on_the_live_line_a_new_picture_follows_everything_that_he_does(monkeypatch):
    says = types.LiveServerMessage(server_content=types.LiveServerContent(
        model_turn=types.Content(parts=[types.Part(text="I am there.")]), turn_complete=True),
        usage_metadata=types.UsageMetadata(prompt_token_count=900, response_token_count=5))
    silent = types.LiveServerMessage(server_content=types.LiveServerContent(turn_complete=True))
    calls = types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
        types.FunctionCall(id="1", name="turn", args={"to": "left"}), types.FunctionCall(id="2", name="fly", args={})]))
    sent, turns, paid, steps = [], [[calls, silent], [None], [says]], [], []

    class Line:
        async def send_client_content(self, turns, turn_complete):
            sent.append(("asks", turns.parts[-1].text))

        async def send_realtime_input(self, video):
            sent.append(("sees", video.data))

        async def send_tool_response(self, function_responses):
            sent.append(("hears", [(r.id, r.response) for r in function_responses]))

        async def receive(self):
            for m in turns.pop(0):
                if m is None:
                    await asyncio.sleep(60)
                yield m

    class Client:
        aio = live = property(lambda self: self)

        @asynccontextmanager
        async def connect(self, model, config):
            assert [f.name for f in config.tools[0].function_declarations] == ["turn"]
            yield Line()

    async def do(name, args):
        if name != "turn":
            raise ValueError("unknown move fly")
        return "turned", []

    async def sees():
        return b"picture %d" % len(sent)

    monkeypatch.setattr(streaming, "EACH_S", 0)
    monkeypatch.setattr(streaming, "SILENT_S", 0.05)
    said = asyncio.run(streaming.errand(Client(), "m", "You are Teddy.", "Turn left.", [("turn", "Turn.", {"type": "object"})], do,
                                        sees, lambda *tokens: paid.append(tokens), steps))
    assert said == "I am there." and steps == ['turn {"to": "left"}', "fly {}"] and paid == [(900, 5)]
    assert sent == [("asks", "Turn left."), ("sees", b"picture 1"), ("sees", b"picture 2"),
                    ("hears", [("1", {"result": "turned"}), ("2", {"error": "unknown move fly"})]),
                    ("asks", streaming.REMINDER), ("asks", streaming.REMINDER)]  # it ended without a word, then it said nothing
