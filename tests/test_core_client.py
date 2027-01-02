"""The door every brain uses, against the real daemon on the simulated board."""

import asyncio
import contextlib
import fcntl
import inspect
import json
import math
import threading
import time
from unittest.mock import Mock

import numpy as np
import pytest
from conftest import until

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import BodyFeed, Eye, EyeWriter
from teddypi.core.paths import robot_lock, run_dir
from teddypi.home import desk
from teddypi.lab.calibration import Calibration
from teddypi.lab.moves import file_digest, full_pose, move_digest, read_file, standing
from teddypi.mind.models import NoModel
from teddypi.motion import around, gait, going, usual, way
from teddypi.motion.library import REPO_DATA_DIR, Frame
from teddypi.motion.neck import Look
from teddypi.teddyd import server
from teddypi.teddyd.leash import older

ARM_UP = {"name": "arm_up", "description": "raise the left arm", "return_to_start": True, "return_ms": 400,
          "keyframes": [{"ms": 400, "pose": {"left_shoulder_pitch": -40}, "ease": "linear"}]}
STANDING = {sid: Calibration().to_pulse(sid, deg) for sid, deg in standing().items()}


def verify(path, row):
    path.write_text(json.dumps(row))
    path.write_text(json.dumps(row | {"verified": {"digest": file_digest(path)}}))


@pytest.fixture
def client(teddy, monkeypatch):
    """Two own moves in the user's folder: one that was checked, one that was changed afterwards."""
    folder = teddy.body.studio.user_dir / "moves"
    folder.mkdir(parents=True)
    ok = {**ARM_UP, "verified": {"digest": move_digest(ARM_UP), "worlds": 64, "passed": 64}}
    (folder / "arm_up.json").write_text(json.dumps(ok))
    changed = json.loads(json.dumps(ok | {"name": "arm_higher"}))
    changed["keyframes"][0]["pose"]["left_shoulder_pitch"] = -90
    (folder / "arm_higher.json").write_text(json.dumps(changed))
    monkeypatch.setattr(teddy.body, "check_eeprom", lambda max_age_s=0: None)
    teddy.puppet.pos.update(STANDING)
    until(lambda: teddy.body.senses.positions() == STANDING)
    c = BodyClient()
    yield c
    c.close()


def test_a_checked_move_runs_from_where_the_joints_are_and_a_changed_one_does_not(client, teddy):
    job = client.act("arm_up", wait=True)
    assert job["state"] == "done" and job["everyday"]
    moved = [goal for sid, goal, _ in teddy.moves() if sid == 8]
    assert moved[0] == Calibration().to_pulse(8, -40) and moved[-1] == STANDING[8]  # the angle asked for, then back
    with pytest.raises(BodyError, match="arm_higher"):
        client.act("arm_higher")
    until(lambda: teddy.d.record.of("arm_up", teddy.body.book.version("arm_up")))
    rows = {m["name"]: m for m in client.moves()}
    assert rows["arm_up"]["ok"] and rows["arm_up"]["ms"] == 800 and not rows["arm_higher"]["ok"]
    assert rows["arm_up"]["went"] == {"done": 1, "fell": 0} and "went" not in rows["bow"]


def test_the_wave_that_somebody_has_chosen_is_the_next_one(client, teddy):
    """Asked for a wave he does another one from one moment to the next. His body is told which move, and plays just that."""
    row = lambda name: next(m for m in client.moves() if m["name"] == name)  # noqa: E731
    before = row("wave")
    assert before["description"] == row("wave_right")["description"] and "usual" not in before
    usual.change("wave", "wave_both")
    assert client.act("wave")["skill"] == "wave_both"
    assert (row("wave")["description"], row("wave")["usual"]) == (row("wave_both")["description"], "wave_both")
    assert "usual" not in row("wave_both")
    usual.change("wave")
    assert client.act("wave")["skill"] == "wave" and row("wave")["description"] == before["description"]
    client.stop()


def test_a_walk_that_was_not_checked_is_refused_and_nothing_else_plays(client, teddy):
    """Until 2026-12-23 the old factory recording of the same name ran in its place, without a word."""
    walk = read_file(REPO_DATA_DIR / "moves" / "walk_forward.json")
    walk["verified"]["digest"] = "gait.py has changed since"
    (teddy.body.studio.user_dir / "moves" / "walk_forward.json").write_text(json.dumps(walk))
    with pytest.raises(BodyError, match="has changed since it was checked.*teddypi-lab check --write"):
        client.act("walk_forward", 2)
    assert not teddy.moves() and teddy.d.current is None
    assert "teddypi-lab check" in {m["name"]: m for m in client.moves()}["walk_forward"]["why"]


def test_every_brain_can_see_the_whole_room(client, monkeypatch):
    views = [around.View(np.full((480, 640, 3), 90, np.uint8), left) for left in (0.0, 41.0)]
    monkeypatch.setattr(around, "look_around", lambda body: around.Around(views, "my cable is too short"))
    got = client.call_tool("see", {"eye": "around"})
    assert got["ok"] and got["jpeg"][:2] == b"\xff\xd8" and got["why"] == "my cable is too short"
    assert got["shows"] == "the room from 82 degrees to the left to 32 to the right"
    monkeypatch.setattr(around, "look_around", lambda body: around.Around([], "stand was cancelled"))
    assert client.call_tool("see", {"eye": "around"}) == {"ok": False, "why": "stand was cancelled"}


def test_every_brain_can_turn_him_call_him_and_send_him_back(client, monkeypatch):
    somebody = {"facing": True, "x": 0.4, "distance_m": 1.3, "gesture": "beckoning"}
    monkeypatch.setattr(around, "turn_by", lambda body, deg, quick: (deg + (6.0 if quick else 4.0), None))
    monkeypatch.setattr(around, "face", lambda body, look, x, quick: around.Faced(True, 38.4, None, somebody))
    monkeypatch.setattr(going, "come", lambda body, look, x, turn, ahead, quick, walks: going.Went(
        False, 17.6, "my cables", somebody))
    monkeypatch.setattr(going, "go_back", lambda body, quick, walks, ahead: going.Went(True, 13.2 + len(walks)))
    monkeypatch.setattr(going, "go_to", lambda body, ahead, left, look, quick, walks: going.Went(True, 100 * (ahead + left)))
    assert client.turn(-90) == {"turned_deg": -86.0, "why": None}
    assert client.turn(90, quick=True)["turned_deg"] == 96
    assert client.face() == {"found": True, "turned_deg": 38, "why": None, "person": somebody}
    assert client.come() == {"there": False, "walked_cm": 18, "why": "my cables", "person": somebody}
    assert client.go_back() == {"there": True, "walked_cm": 13, "why": None, "person": None}
    assert client.go_back(walks={"walk_backward": "walk_backward_140"})["walked_cm"] == 14
    assert client.go_to(0.3, -0.1) == {"there": True, "walked_cm": 20, "why": None, "person": None}


def test_without_a_model_his_eyes_know_nobody(client, teddy, monkeypatch):
    def nobody_answers(*args, **kwargs):
        raise NoModel("claude: not signed in")

    monkeypatch.setattr("teddypi.companion.sight.ask", nobody_answers)
    monkeypatch.setattr(around.Turning, "view", lambda self: around.View(np.zeros((480, 640, 3), np.uint8), 0.0))
    got = client.face()
    assert not got["found"] and "who is there: claude: not signed in" in got["why"] and not teddy.moves()


class Desk:
    """The desk camera: what it saw a while ago, and what a new look would show. None: nobody has looked."""

    free = {"may_walk": True, "why_not": "", "room": {"forward": "plenty", "left": "little"}, "cables": "free",
            "somebody": "nobody", "reckoned": False}

    def __init__(self, monkeypatch, old, new) -> None:
        self.old, self.new, self.asked = old, new, []
        monkeypatch.setattr(desk, "where", self.where)

    def where(self, wait_s=45, max_age_s=0):
        self.asked.append("new" if not max_age_s else "old" if wait_s else "at once")
        if max_age_s and self.old is not None:
            return self.free | {"age_s": 100.0} | self.old
        if wait_s == 0 or self.new is None:
            raise desk.HomeError("no_picture", "nobody has looked where he stands")
        return self.free | {"age_s": 0.0} | self.new


def test_on_his_cables_he_walks_only_where_somebody_sees_free_floor(client, teddy, monkeypatch):
    eye = Desk(monkeypatch, None, {})
    teddy.d.leash.walked = 40
    client._may_go("walk_forward")
    assert eye.asked == ["old"] and teddy.d.leash.walked == 0  # he has been seen on his place
    with pytest.raises(BodyError, match='walk left.*"little"'):
        client._may_go("step_left")
    with pytest.raises(BodyError, match='walk back.*"unclear"'):
        client._may_go("walk_backward")
    eye.new = {"may_walk": False, "why_not": "he is at the edge of his place"}
    with pytest.raises(BodyError, match="edge of his place"):
        client._may_go("walk_forward")
    eye.new = None
    with pytest.raises(BodyError, match="nobody sees .* nobody has looked"):
        client._may_go("walk_forward")
    assert eye.asked == ["old"] * 5  # none of these looks was an old one
    client.teddyd.call("tether", on=False)
    client._may_go("walk_forward")


def test_he_looks_at_the_floor_himself_and_asks_the_desk_only_when_he_cannot(client, teddy, monkeypatch):
    eye, sees, places = Desk(monkeypatch, None, {}), [way.Free(42.0, "a black cable")], []

    def ahead(turning, seen=None, on=None, to=None, passing=False, near=False, half=way.HALF, over=False):
        places.append(on)
        if isinstance(got := sees[0], str):
            raise BodyError(got)
        return got

    monkeypatch.setattr(way, "ahead", ahead)
    assert client.room_ahead(None) == way.Free(42.0, "a black cable") and not eye.asked
    sees[0] = "it is too dark for me to see the floor"
    assert client.room_ahead(None) == way.Free(35.0) and eye.asked == ["old"]
    eye.new = {"may_walk": False, "why_not": "his feet are not in the picture"}
    with pytest.raises(BodyError, match="too dark .*, and I may not walk forward now: his feet are not in the picture"):
        client.room_ahead(None)
    client.teddyd.call("tether", on=False)
    assert client.room_ahead(None).cm == math.inf  # without cables nobody holds him back
    with pytest.raises(BodyError, match="too dark"):  # but he stops for a better look
        client.room_ahead(None, passing=True)
    sees[0] = way.Free(42.0, "a toy")
    assert client.room_ahead(None).cm == 42 and eye.asked == ["old"] * 2  # but what lies in his way he does not run into
    assert places == [None] * 3 + ["the floor"] * 3  # and his place is no longer all that he may walk on


@pytest.mark.parametrize("over", [False, True])
def test_only_when_he_is_told_so_a_cable_does_not_end_his_way(client, teddy, monkeypatch, over):
    client.teddyd.call("tether", on=False)
    asked = []
    monkeypatch.setattr(way, "ahead", lambda turning, over, **how: asked.append(over) or way.Free(80.0))
    for name in "come", "go_back", "go_to", "along":
        def errand(*given, real=inspect.signature(getattr(going, name)), **how):
            real.bind(*given, **how).arguments["ahead"](None)
            return None if "begin" in real.parameters else going.Went(True, 0.0)

        monkeypatch.setattr(going, name, errand)
    EyeWriter("head", 64, 48).write(np.zeros((48, 64, 3), np.uint8))
    how = {"over": True} if over else {}
    assert client.come(**how)["there"] and client.go_back(**how)["there"] and client.go_to(0.4, 0.0, **how)["there"]
    client.act("walk_forward", 20, **how)
    client.stop()
    assert asked == [over] * 4


def test_an_old_yes_is_enough_to_walk_but_an_old_no_is_worth_a_new_look(client, teddy, monkeypatch):
    eye = Desk(monkeypatch, {"reckoned": True}, {})
    teddy.d.leash.walked = 40
    client._may_go("walk_forward")
    assert eye.asked == ["old"] and teddy.d.leash.walked == 40  # he has gone on since then, so nobody saw him here
    eye.old = {"room": {"forward": "little"}}
    client._may_go("walk_forward")
    assert eye.asked[1:] == ["old", "new"] and teddy.d.leash.walked == 0
    eye.new = None
    with pytest.raises(BodyError, match='walk forward.*"little"'):  # nobody can look now
        client._may_go("walk_forward")


def test_before_a_turn_nobody_is_waited_for(client, teddy, monkeypatch):
    tight = {"may_walk": False, "why_not": "his cables are tight", "cables": "tight"}
    eye = Desk(monkeypatch, None, tight)
    client._may_go("turn_left")
    eye.old = {"may_walk": False, "why_not": "he is at the edge of his place", "room": {"right": "cable"}}
    client._may_go("turn_left")
    assert eye.asked == ["at once"] * 2
    eye.old = tight
    with pytest.raises(BodyError, match="may not turn now: his cables are tight"):
        client._may_go("turn_left")
    eye.new = {}  # somebody has laid them out again
    client._may_go("turn_left")
    assert eye.asked[2:] == ["at once", "new"] * 2


def test_the_head_can_be_asked_for_by_both_names_of_the_request(client, teddy, monkeypatch):
    for ask in ({"op": "act", "move": "look_up"}, {"op": "execute", "skill": "look_up"}):
        assert teddy.c.call(**ask)["job"]["state"] == "running"
    monkeypatch.setattr(teddy.d.head.neck, "aim", lambda *a, **k: Look(why="something holds it"))
    job = client.act("look_down", wait=True)
    assert (job["state"], job["error"]) == ("failed", "something holds it")  # as for every other move


def test_on_a_full_card_he_moves_and_says_how_it_went(client, full_card):
    """What he could not count kept the end of each move from everybody who waited for it (2027-01-01)."""
    with bus.subscribe("moved") as told:
        assert client.act("arm_up", wait=True)["state"] == "done"
        assert told.get(2).data["result"] == "done"


def test_a_gesture_by_the_way_is_in_nobodys_way(client, teddy, monkeypatch):
    """While he talks: it is no event and no job, everything else comes first, and after a stop there is none."""
    assert "talk_open_left" in client.asides() and not any(m["name"].startswith("talk") for m in client.moves())
    arm = lambda: [goal for sid, goal, _ in teddy.moves() if sid == 8]  # noqa: E731
    monkeypatch.setattr(teddy.d.touch, "feed", lambda *a: [])  # the fixture has just put his joints where they are ...
    teddy.d.touch.held = False  # ... and that felt like hands
    with bus.subscribe("moving", "moved") as told:
        assert 1.5 < client.aside("talk_open_left") < 2.5
        until(arm)
        assert not BodyFeed().latest().busy and not teddy.c.state()["busy"] and teddy.d.current
        with pytest.raises(BodyError, match="busy"):
            client.aside("talk_beat_left")
        job = client.act("arm_up")  # what he is asked for takes over at once
        with pytest.raises(BodyError, match="busy"):
            client.aside("talk_open_left")
        events = [told.get(2)]
        while events[-1].topic != "moved":
            events.append(told.get(2))
        assert {ev.data["job"] for ev in events} == {job["id"]}  # not a word about the gesture
    assert teddy.c.job()["id"] == job["id"]
    client.aside("talk_open_left")
    until(lambda: arm()[-1] < STANDING[8] - 100)
    assert client.aside("stand") > 1  # somebody interrupts him: the arm comes down
    until(lambda: teddy.d.current is None)
    assert arm()[-1] == STANDING[8] and client.aside("stand") == 0
    with open(robot_lock(), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        with pytest.raises(BodyError, match="somebody works"):
            client.aside("talk_open_left")
    client.stop()
    with pytest.raises(BodyError, match="told to stop"):
        client.aside("talk_open_left")


def test_a_gesture_of_the_arms_is_a_move_and_goes_by_the_way_too(client, teddy, monkeypatch):
    names = {m["name"] for m in client.moves()}
    assert {"wave_right", "shrug", "hand_on_heart_left"} <= names - set(client.asides())  # he can be asked for them
    monkeypatch.setattr(teddy.d.touch, "feed", lambda *a: [])
    teddy.d.touch.held = False
    for name in ("bow", "walk_forward", "lie_down", "nothing"):
        with pytest.raises(BodyError, match="not a gesture"):
            client.aside(name)
    assert 3 < client.aside("wave_right") < 5
    until(lambda: teddy.d.current)
    assert not teddy.c.state()["busy"]
    client.aside("stand")


def test_out_of_the_low_squat_he_stands_up_first(client, teddy):
    """A punch names every joint, so it may begin wherever he is. Right after `rest` that threw him over."""
    book, cal = teddy.body.book, Calibration()
    names = ("punch_left", "sway", "bow", "talk_offer_left", "stand", "rest", "get_up_back")
    before = {name: book.takes_ms(name) for name in names}
    low = full_pose(read_file(REPO_DATA_DIR / "moves" / "rest.json")["move"], -1)
    teddy.puppet.pos.update({sid: cal.to_pulse(sid, deg) for sid, deg in low.items()})
    until(lambda: teddy.body.senses.positions() == teddy.puppet.pos)
    longer = {name: book.takes_ms(name) - ms for name, ms in before.items()}
    assert {name for name in names if longer[name] > 0} == {"punch_left", "sway", "bow", "talk_offer_left"}
    assert book.takes_ms("rest") == 0 and not book.resolve("rest")[0].make().frames, "he is down there already"
    assert all(1000 < ms < 2500 for ms in longer.values() if ms > 0)  # the way up, which a voice has to know
    played = book.resolve("punch_left")[0].make().frames
    up = next(i for i, f in enumerate(played) if f.pos == STANDING)
    assert sum(f.ms for f in played[:up + 1]) == longer["punch_left"] and len(played) > up + 1


def test_arms_that_are_far_away_come_home_first(teddy):
    """A gesture that was cut short leaves them anywhere. A punch gives them 0.35 s for its first pose."""
    book, cal = teddy.body.book, Calibration()
    far = standing() | {8: cal.to_deg(8, 500) - 90, 14: -90.0}
    teddy.puppet.pos.update({sid: cal.to_pulse(sid, deg) for sid, deg in far.items()})
    until(lambda: teddy.body.senses.positions() == teddy.puppet.pos)
    for name in ("punch_right", "kung_fu", "stand"):
        played = book.resolve(name)[0].make().frames
        home = next(i for i, f in enumerate(played) if f.pos == STANDING)
        assert 500 < sum(f.ms for f in played[:home + 1]) < 3000 and (name == "stand" or len(played) > home + 1)


def test_ten_push_ups_are_ten_in_one_go(teddy):
    """Once into the plank, down and up as often as he was asked to, and once out of it. That takes him no further."""
    book = teddy.body.book
    one, three, ten = (book.resolve("push_ups", n) for n in (1, 3, 10))
    assert len(one) == len(ten) == 1 and one[0].duration_ms < 13_000
    each = (three[0].duration_ms - one[0].duration_ms) / 2
    assert 1000 < each < 2000 and ten[0].duration_ms == one[0].duration_ms + 9 * each
    with pytest.raises(ValueError, match="from 1 to 10"):
        book.resolve("push_ups", 11)
    with pytest.raises(ValueError, match="from 1 to 5"):
        book.resolve("squat", 6)
    assert book.most("quick_left") == book.most("turn_right") == 12  # half a turn
    assert book.most("walk_forward") == 40 and book.most("step_left") == 5  # what throws him is beginning and stopping
    leash = teddy.d.leash
    leash.x = -0.35  # one push-up takes his feet back by 12 cm, and so do ten
    leash.check(older("push_ups"), 10)
    leash.moved(older("push_ups"), 10, 26.0, True, 0.0)
    assert leash.x == pytest.approx(-0.47)


def test_a_model_can_use_the_body(client, teddy):
    for style, key in (("openai", "parameters"), ("gemini", "parameters_json_schema"), ("anthropic", "input_schema")):
        tools = {t["name"]: t for t in client.tool_schemas(style)}
        assert set(tools) == {"act", "stop", "look", "see", "feel"}
        moves = tools["act"][key]["properties"]["move"]["enum"]
        assert "arm_up" in moves and "nod" in moves and "arm_higher" not in moves
    got = client.call_tool("act", {"move": "arm_up"})
    assert got["ok"] and got["doing"] == "arm_up" and got["takes_about_s"] == 0.8
    until(lambda: client.now().busy)
    assert "doing arm_up" in client.context()
    assert client.call_tool("stop") == {"ok": True, "stopped": True}
    until(lambda: not client.now().busy)
    assert "told to stop" in client.context()
    refused = client.call_tool("act", {"move": "arm_up"})
    assert not refused["ok"] and "stop latch" in refused["why"]
    client.unlatch()
    assert client.call_tool("act", {"move": "arm_up"})["ok"]


def test_a_request_goes_straight_to_the_body(client, monkeypatch):
    """Not by way of the list of all his moves: teddyd and the lab take 40 ms and more for that."""
    monkeypatch.setattr(client, "moves", None)
    assert client.call_tool("act", {"move": "arm_up"})["ok"] and client.call_tool("stop")["ok"]


def test_he_knows_how_long_a_walk_will_take(teddy):
    """He sways before the first step and after the last, once, however many there are: five steps take no 10 s."""
    for name, n, sim in (("walk_forward", 1, 4.0), ("walk_forward", 3, 6.1), ("walk_forward", 5, 8.2), ("turn_left", 4, 9.6)):
        told = sum(m.duration_ms for m in teddy.body.book.resolve(name, n)) / 1000
        assert told == pytest.approx(sim, abs=0.7), (name, n)


def test_what_his_hands_do_he_does_once_however_often_he_is_asked(teddy):
    """And he knows about how long it takes: a brain has to wait for him."""
    stand, picks = teddy.body.book.resolve("pick_up", 3)
    assert (stand.name, picks.name) == ("stand", "pick_up") and 8000 < picks.duration_ms < 25_000
    move = picks.make()
    assert move.plan == {"hands": "pick_up"} and move.tells() is None  # nothing has come of it yet


def test_a_servo_that_does_not_answer_does_not_keep_his_hands_waiting(teddy):
    """They go by his joints in the loop that balances him, twenty times a second."""
    move = teddy.body.book.resolve("take")[1].make()
    teddy.board.mute.update((6, 15))
    until(lambda: {i for i, p in teddy.body.senses.lately(0.1).items() if p is None} == {6, 15})
    began = time.monotonic()
    assert all(move.step(teddy.body.senses, gait.FRAME_S) for _ in range(20))
    assert time.monotonic() - began < 0.1  # asking them took 0.15 s each, every time


def test_his_voice_knows_when_none_of_his_joints_answers(teddy, client):
    assert "joints answers" not in client.context()
    teddy.board.mute.update(range(1, 17))
    until(lambda: "None of your joints answers" in client.context(), 6)


def test_mistakes_of_a_model_come_back_as_words(client):
    for name, args in (("fly", {}), ("act", {}), ("act", {"move": "arm_up", "count": 9}), ("look", {"to": "left"}),
                       ("act", {"move": "arm_up", "speed": 3}), ("see", {"eye": "head"})):
        got = client.call_tool(name, args)
        assert got["ok"] is False and got["why"]


def test_looking_takes_the_newest_frame_from_memory(client):
    eye = EyeWriter("desk", 64, 48)
    eye.write(np.full((48, 64, 3), 200, np.uint8), t=time.time() - 3)
    got = client.call_tool("see", {"eye": "desk"})
    assert got["ok"] and got["jpeg"][:2] == b"\xff\xd8" and 2.9 < got["age_s"] < 3.5
    eye.write(np.full((48, 64, 3), 200, np.uint8), t=time.time() - 12)
    assert client.picture("desk") is None  # too old for "now"
    eye.write(np.full((48, 64, 3), 200, np.uint8))
    assert client.picture("desk", max_side=32)[:2] == b"\xff\xd8"


def test_a_picture_of_a_camera_that_had_to_be_opened_has_its_real_age(client, monkeypatch):
    from teddypi.home import desk

    monkeypatch.setattr(desk, "get", lambda what, **query: desk.Answer(b"\xff\xd8", {"x-age-s": "4.2"}))
    assert client.call_tool("see", {"eye": "desk"}) == {"ok": True, "eye": "desk", "age_s": 4.2, "jpeg": b"\xff\xd8"}


def test_the_body_in_words(client, teddy):
    text = client.context()
    assert "standing" in text and "11.5 V (good)" in text and "35 C" in text
    bus.publish("felt.lifted", {"text": "Someone picked me up."})
    until(lambda: "picked me up" in client.context())
    assert client.teddyd.state()["battery_left_min"] is None and "nothing charges" not in text
    teddy.d.pulse.ends = time.monotonic() + 25 * 60
    until(lambda: "11.5 V (good, nothing charges you, and you can walk for about 25 minutes more)" in client.context())
    teddy.d.pulse.ends = time.monotonic()
    assert "nothing charges you, and it is too low to walk)" in client.context()
    teddy.d.close()
    until(lambda: client.now() is None)
    assert "does not answer" in client.context()


def test_a_new_move_is_known_as_soon_as_it_was_saved(client, monkeypatch, teddy):
    assert "wiggle" not in {m["name"] for m in client.moves()}
    row = ARM_UP | {"name": "wiggle"}
    (teddy.body.studio.user_dir / "moves" / "wiggle.json").write_text(json.dumps(row | {"verified": {"digest": move_digest(row)}}))
    bus.publish("skill_saved", {"move": "wiggle"})
    assert {m["name"]: m["ok"] for m in client.moves()}["wiggle"]


def test_his_body_looks_at_a_move_again_only_when_it_has_changed(client, teddy, monkeypatch):
    """To look at all of them took 0.1 s on a quick computer, whenever somebody asked which ones he has (2027-01-01)."""
    book, looked = teddy.body.book, []
    checked = book._checked
    monkeypatch.setattr(book, "_checked", lambda path: looked.append(path.stem) or checked(path))
    rows = book.list()
    assert len(looked) >= len(rows) > 100 and not looked.clear()
    assert book.list() == rows and set(looked) == {"stand", "rest"}  # how long these take depends on how he stands
    path = teddy.body.studio.user_dir / "moves" / "arm_up.json"
    path.write_text(path.read_text().replace("-40", "-50"))
    assert [m["name"] for m, old in zip(book.list(), rows) if m["ok"] != old["ok"]] == ["arm_up"]
    path.unlink()
    assert [m["name"] for m in rows if m not in book.list()] == ["arm_up"]


def test_in_an_event_loop_nobody_waits_for_the_list(client, teddy, monkeypatch):
    """His voice heard and said nothing for 0.15 to 0.35 s at the first wish after each move, on a quick computer, until it
    had the list (2027-01-01)."""
    async def ask():
        t = time.monotonic()
        return client.moves(), time.monotonic() - t

    monkeypatch.setenv("TEDDYPI_USER_DIR", str(teddy.body.studio.user_dir))
    before, call = client.moves(), client.teddyd.call
    monkeypatch.setattr(client.teddyd, "call", lambda op, **kw: time.sleep(0.3 * (op == "moves")) or call(op, **kw))
    assert client.act("arm_up", wait=True)["state"] == "done"
    rows, took = asyncio.run(ask())
    assert rows == before and took < 0.1
    until(lambda: "went" in next(m for m in asyncio.run(ask())[0] if m["name"] == "arm_up"))
    verify(teddy.body.studio.user_dir / "moves" / "wiggle.json", ARM_UP | {"name": "wiggle"})
    bus.publish("skill_saved", {"move": "wiggle"})
    assert "wiggle" in {m["name"] for m in asyncio.run(ask())[0]}  # a new one somebody may ask for with the next sentence
    monkeypatch.setattr(client.teddyd, "call", Mock(side_effect=BodyError("teddyd not reachable")))
    bus.publish("moved", {"move": "wiggle"})
    assert asyncio.run(ask())[0]
    until(lambda: not client._moves[2])
    with pytest.raises(BodyError):  # and whoever asks next hears that his body is gone
        asyncio.run(ask())


def test_he_can_have_a_way_to_step_of_his_own(client, teddy):
    """A walk with other numbers is a move like any other: checked with them, and the lab hears which they are."""
    path, numbers = teddy.body.studio.user_dir / "moves" / "march.json", {"lift": 24.0, "period": 0.9}
    arms = {"left_shoulder_pitch": -80.0}
    verify(path, {"description": "march", "gait": "step_in_place", "numbers": numbers, "arms": arms})
    assert client.act("march", wait=True)["state"] == "done"
    until(lambda: any("gait" in ev.data for ev in bus.recent("moving")))
    told = next(ev.data for ev in bus.recent("moving") if "gait" in ev.data)
    assert (told["gait"], told["numbers"], told["arms"], told["count"]) == ("step_in_place", numbers, arms, 1)
    row = read_file(path)
    for since in {"numbers": numbers | {"lift": 30.0}}, {"arms": arms | {"left_elbow": -60.0}}:
        path.write_text(json.dumps(row | since))
        with pytest.raises(BodyError, match="has changed since it was checked"):
            client.act("march")
    verify(path, row | {"numbers": {"lfit": 30.0}})
    with pytest.raises(BodyError, match="no lfit"):
        client.act("march")


def test_a_walk_is_steered_and_goes_on_as_long_as_somebody_says(client, teddy):
    """He need not stop for another direction, nor to be told that there is more floor before him."""
    folder, legs = teddy.body.studio.user_dir / "moves", []
    client.teddyd.call("tether", on=False)
    for name, steps in (("stroll", "walk_forward"), ("sidle", "step_left")):
        verify(folder / f"{name}.json", {"description": name, "gait": steps})
    follow, steers = teddy.body.book._follow, lambda: teddy.body._guard and teddy.body._guard.steer
    teddy.body.book._follow = lambda walk: legs.append(walk) or follow(walk)
    with pytest.raises(BodyError, match="not walking"):
        client.steer(90)
    with bus.subscribe("moved") as told:
        job = client.act("stroll", 2)["id"]
        until(lambda: steers() and legs[0].phase > 1)
        assert legs[0].edge == 0 and legs[0].left < gait.WALK.period
        client.steer(client.now().heading + 60, 20, job)
        until(lambda: legs[0].edge == gait.WALK.edge)  # as far to the left as he may
        record = lambda: client.teddyd.call("job", id=job)["job"]  # noqa: E731
        assert 18 < legs[0].left / gait.WALK.period <= 20 and record()["count"] in (21, 22)
        goes = record()["params"]["heading"]
        assert goes == pytest.approx(client.now().heading + 60, abs=8)
        client.steer(turn=-20)  # "a bit to the right", and again: from where he was to go, not from where he looks by now
        client.steer(turn=-20)
        assert record()["params"]["heading"] == pytest.approx(goes - 40, abs=1) and record()["count"] in (21, 22)
        for wrong, why in (({"heading": 0, "job": job + 1}, "not walking"), ({"count": 41}, "from 0 to 40"),
                           ({"heading": math.inf}, "no direction"), ({"turn": math.nan}, "no direction")):
            with pytest.raises(BodyError, match=why):
                client.steer(**wrong)
        client.steer(count=0)
        until(lambda: legs[0].ending)
        with pytest.raises(BodyError, match="about to stop"):
            client.steer(count=5)
        end = told.get(5).data
        assert (end["job"], end["result"], end["steered"]) == (job, "done", True)
        client.act("stroll", 40)
        until(lambda: steers() and legs[-1].phase > 1)
        teddy.body.hottest, cool = lambda *ids: (3, "left knee", 70), teddy.body.hottest  # he would begin no walk any more
        end = told.get(5).data
        assert end["result"] == "failed" and "left knee is getting too warm" in end["error"] and legs[-1].ending
        teddy.body.hottest = cool
    n = len(legs)
    client.act("sidle")
    until(lambda: len(legs) > n and teddy.body._guard and teddy.body._guard.walks)
    with pytest.raises(BodyError, match="not walking"):
        client.steer(90)
    client.stop()


@pytest.mark.parametrize("steps", ["turn_right", "quick_right"])
def test_a_turn_goes_on_until_somebody_says_that_is_enough(client, teddy, steps):
    """And his cables let nobody send him further round than he may turn."""
    verify(teddy.body.studio.user_dir / "moves" / "round.json", {"description": "round", "gait": steps})
    follow, legs, steers = teddy.body.book._follow, [], lambda: teddy.body._guard and teddy.body._guard.steer
    teddy.body.book._follow = lambda walk: legs.append(walk) or follow(walk)
    client.teddyd.call("tether", on=True, reset=True)
    with bus.subscribe("moved") as told:
        job = client.act("round")["id"]
        until(lambda: steers() and legs[0].turned is not None)
        assert legs[0].heading == -15
        client.steer(count=3, job=job)
        now, record = legs[0].turned, client.teddyd.call("job", id=job)["job"]
        assert legs[0].heading == pytest.approx(now - 45, abs=1) and record["count"] == 3 and record["state"] == "running"
        client.steer(turn=-30, job=job)
        assert legs[0].heading == pytest.approx(now - 75, abs=1)
        client.steer(turn=-300, job=job)
        assert legs[0].heading == pytest.approx(-120, abs=2)
        client.steer(count=0, job=job)
        assert told.get(6).data["result"] == "done" and legs[0].done and len(legs) == 1


def test_the_next_errand_ends_a_turn_with_the_next_twist_and_one_that_has_not_begun_at_once(client, teddy):
    """Cut off in the middle of a twist he would fall in the turn after it."""
    follow, legs = teddy.body.book._follow, []
    teddy.body.book._follow = lambda walk: hasattr(walk, "rounds") and legs.append(walk) or follow(walk)
    client.teddyd.call("tether", on=False)
    teddy.puppet.pos[3] -= 100  # a knee has given way, so he goes into the stand before he turns
    until(lambda: teddy.body.senses.positions()[3] == teddy.puppet.pos[3])
    with bus.subscribe("moved") as told:
        ended = lambda: ((end := told.get(6).data)["move"], end["result"])  # noqa: E731
        client.act("quick_left", 12)
        around.Turning(client).takes_over()
        assert [ended(), ended()] == [("quick_left", "cancelled"), ("stand", "done")] and not legs
        client.act("quick_left", 12)
        until(lambda: legs and legs[0].clock > 0.5)
        rounds = legs[0].rounds
        around.Turning(client).takes_over()
        assert ended() == ("quick_left", "done") and legs[0].done and legs[0].rounds < rounds


def test_what_he_is_asked_for_while_an_errand_ends_the_turn_before_it_is_newer_than_the_errand(client, teddy):
    """12-31: a simulated visitor said "turn left", "come here" and "walk" within two seconds, and he never walked."""
    follow, legs = teddy.body.book._follow, []
    teddy.body.book._follow = lambda walk: hasattr(walk, "rounds") and legs.append(walk) or follow(walk)
    client.teddyd.call("tether", on=False)
    client.act("quick_left", 12)
    until(lambda: legs and legs[0].clock > 0.5)
    errand, newer = around.Turning(client), threading.Timer(0.2, client.act, ["bow"])
    newer.start()
    with pytest.raises(around.Ended, match="something else"):
        errand.takes_over()
    newer.join()
    until(lambda: client.teddyd.state()["busy"] and client.now().move == "bow")

    client.act("quick_left", 12)
    until(lambda: len(legs) > 1 and legs[1].clock > 0.5)
    client.act("bow")  # waits for his next twist
    errand = around.Turning(client)
    errand.takes_over()
    assert errand.act("ready")["state"] == "done"  # of these two the errand is the newer one
    client.act("bow")
    with pytest.raises(around.Ended, match="something else"):
        errand.act("ready")


@pytest.mark.parametrize("down", ["lie_down", "push_ups", "sit_down", "kneel"])
def test_lie_down_no_come_here(client, down):
    """He lay down first, and then he said that he had fallen over (2027-01-01). To look around he may lie."""
    with bus.subscribe("moving") as begun:
        number = client.act(down)["id"]
        assert begun.get(3).data["move"] == down
    around.Turning(client).takes_over()
    errand = around.Turning(client)
    assert errand.lies() and client.teddyd.state()["job"]["id"] == number
    errand.takes_over()
    errand.rise()
    assert client.teddyd.job(number)["state"] == "cancelled" and not errand.lies()
    assert client.teddyd.state()["posture"] == "standing"
    client.act("bow")
    assert not around.Turning(client).lies()


def test_told_to_walk_far_he_looks_where_he_goes_and_stops_before_a_cable(client, teddy, monkeypatch):
    client.teddyd.call("tether", on=False)
    head, looks = teddy.d.head, []

    def sees(turning, seen, to, passing=False, near=False):
        looks.append((head.goal["tilt"], head.busy, passing, teddy.body._guard is not None))
        return way.Free(8.0, "a black cable", at=client.now().place)

    monkeypatch.setattr(client, "room_ahead", sees)
    monkeypatch.setattr(server, "LOOKS_FIRST_S", 5.0)  # without a camera his neck feels its way
    eye = EyeWriter("head", 64, 48)

    def walks(count, **how):
        eye.write(np.zeros((48, 64, 3), np.uint8))
        return client.act("walk_forward", count, **how)

    client.look(tilt=10)
    until(lambda: not head.busy)
    assert walks(5, wait=True)["state"] == "done" and not looks and head.goal["tilt"] == 10  # over too soon
    with bus.subscribe("moved") as told:
        job = walks(20)["id"]
        end = next(ev.data for ev in iter(lambda: told.get(20), None) if ev.data["job"] == job)
        assert looks == [(way.TILT, False, True, True)]  # his head was down before he took the first step
        assert (end["result"], end["guard"]) == ("failed", "in_the_way")
        assert end["error"] == "I stopped in front of a black cable." and not teddy.body.lying()
    until(lambda: head.goal["tilt"] == 10)  # and up again
    for count in 20, 3:  # it lies there still, and he remembers it
        with pytest.raises(BodyError, match="a black cable is right in front of me"):
            walks(count)
    (run_dir() / "floor.json").unlink()
    done = walks(20, wait=True)
    assert done["state"] == "failed" and "a black cable" in done["error"] and done["count"] < 20
    looks.clear()
    walks(20, looks=False)
    until(lambda: teddy.body._guard and teddy.body._guard.steer)
    assert head.goal["tilt"] == way.TILT  # he had no time to look up
    client.stop(latch=True)
    time.sleep(0.5)
    assert not looks and head.goal["tilt"] == way.TILT  # whoever is stopped keeps his head still, too
    client.unlatch()
    until(lambda: head.goal["tilt"] == 10)
    monkeypatch.setattr(Eye, "latest", lambda self, max_age=2.0: None)  # his camera has dropped off
    (run_dir() / "floor.json").unlink()
    walks(20)
    until(lambda: teddy.body._guard and teddy.body._guard.steer)
    client.stop()  # his head was still on its way up
    until(lambda: head.goal["tilt"] == 10)
    assert not looks


def test_sent_further_in_the_middle_of_a_few_blind_steps_he_begins_to_look(client, teddy, monkeypatch):
    client.teddyd.call("tether", on=False)
    head, looks, eye = teddy.d.head, [], EyeWriter("head", 64, 48)

    def sees(turning, seen, to, passing=False, near=False):
        looks.append((head.goal["tilt"], passing, client.now().job))
        return way.Free(8.0, "a black cable", at=client.now().place)

    def walks():
        eye.write(np.zeros((48, 64, 3), np.uint8))
        job = client.act("walk_forward", 5)["id"]
        until(lambda: client.now().job == job and teddy.body._guard and teddy.body._guard.steer)
        until(lambda: goes_on(3))  # he sways before his first step, and then somebody may send him elsewhere
        return job

    def goes_on(count):
        with contextlib.suppress(BodyError):
            return client.steer(count=count)

    monkeypatch.setattr(client, "room_ahead", sees)
    client.look(tilt=10)
    until(lambda: not head.busy)
    with bus.subscribe("moved") as told:
        job = walks()
        assert head.goal["tilt"] == 10 and client.steer(count=5)["looks"] is False and head.goal["tilt"] == 10
        goes = client.steer(count=20)
        assert goes["looks"] and goes["job"] == job and goes["count"] >= 20 and head.goal["tilt"] == way.TILT
        assert client.steer(count=15)["looks"] and [t.name for t in threading.enumerate()].count("floor") == 1
        end = told.get(20).data
        assert looks == [(way.TILT, True, job)] and (end["job"], end["guard"]) == (job, "in_the_way")
        assert end["error"] == "I stopped in front of a black cable."
        until(lambda: head.goal["tilt"] == 10 and not head.busy)  # and up again
        for keeps_him, ends in (lambda: head.neck.command.update(pan=30.0), lambda: head.neck.command.update(pan=0.0)), (
                lambda: monkeypatch.setattr(Eye, "latest", lambda self, max_age=2.0: None), lambda: None):
            (run_dir() / "floor.json").unlink(missing_ok=True)  # somebody has taken it away
            looks.clear()
            walks()
            keeps_him()
            goes = client.steer(count=20)  # he goes on all the same
            assert goes["count"] >= 20 and not goes["looks"] and head.goal["tilt"] == 10
            client.stop()
            ends()
            assert told.get(5).data["result"] == "cancelled" and not looks


def test_sent_to_somebody_in_the_middle_of_a_walk_he_stops_with_the_next_step(client, teddy):
    client.teddyd.call("tether", on=False)
    job = client.act("walk_forward", 20, looks=False)["id"]
    until(lambda: client.now().job == job)  # he bends his knees first, and cannot stop yet
    got = around.face(client, None, x=0.5)
    did = client.teddyd.job(job)
    assert (did["state"], got.found, got.why) == ("done", True, None) and did["count"] < 5 and not client.now().busy


def test_after_a_fall_he_does_only_what_is_left_and_turns_back_first(client, teddy, monkeypatch):
    """Thirty steps: up again after twenty of them he has ten before him, and not thirty. Who falls on his side gets up facing
    the other way round, and there he had come from."""
    verify(teddy.body.studio.user_dir / "moves" / "stroll.json", {"description": "stroll", "gait": "walk_forward"})
    book, legs, left = teddy.body.book, [], [170.0]  # so far to his left is where he was going
    follow = book._follow
    monkeypatch.setattr(book, "_follow", lambda walk: legs.append(walk) or follow(walk))
    off, does = lambda: left[0], lambda steps: (steps.plan["gait"], steps.plan["count"], legs[-1].heading)

    walk = book.resolve("stroll", 30)[1]
    steps = walk.make()
    assert does(steps) == ("walk_forward", 30, 0) and walk.heading() == 0
    steps.steer(40.0, None, 0.0, lambda off: off)
    assert walk.heading() == 40
    for _ in range(round(20 * gait.WALK.period / gait.FRAME_S)):
        assert steps.step(teddy.body.senses, gait.FRAME_S)
    back, rest = book.again(walk, off)
    turn = back.make()
    assert does(turn) == ("quick_left", 11, 170) and turn.twists and turn.steer is None
    left[0] = -4.0  # not quite there
    steps = rest.make()
    assert does(steps)[::2] == ("walk_forward", -4) and 10 <= steps.plan["count"] <= 12 and steps.steer
    assert not book.again(walk, off)[0].make().frames  # a few degrees he puts right as he walks
    for sways in 0.5, 2.5:
        steps = walk.make()
        for _ in range(round(sways / gait.FRAME_S)):
            steps.step(teddy.body.senses, gait.FRAME_S)
        steps.steer(None, 0, 0.0, lambda off: off)
        steps.step(teddy.body.senses, gait.FRAME_S)
        assert not book.again(walk, off)[1].make().frames  # he was told "enough", and fell before or with his last step

    turn = book.resolve("quick_left", 12)[1]
    turn.make()
    assert turn.heading() == 180
    left[0] = -80.0
    rest, = book.again(turn, off)
    assert does(steps := rest.make()) == ("quick_right", 5, -80) and steps.steer(None, 2, 0.0, lambda off: off)[1] == -30
    left[0] = 11.0
    assert not rest.make().frames  # near enough
    turn = book.resolve("turn_left", 12)[1]
    steps = turn.make()
    legs[-1].turned = 50.0
    steps.finish()
    assert turn.heading() == 50  # "enough" holds after the fall, too

    bow = book.resolve("bow")[0]
    left[0] = -90.0
    back, same = book.again(bow, off)
    assert same is bow and does(back.make()) == ("quick_right", 6, -90)
    monkeypatch.setattr(around, "turns_quickly", lambda: False)
    assert does(back.make()) == ("turn_right", 6, -90)
    monkeypatch.setattr(book, "_checked", lambda path: False)
    assert not back.make().frames  # better no turn than one that nobody has checked


def test_a_sequence_repeats_only_its_starred_part(client, teddy, monkeypatch):
    folder = teddy.body.studio.user_dir / "moves"
    verify(folder / "up_twice.json", {"description": "up and up", "sequence": ["arm_up", "*arm_up"]})
    segments = teddy.body.book.resolve("up_twice", 3)
    assert [m.name for m in segments] == ["arm_up"] * 4
    assert all(isinstance(f, Frame) for m in segments for f in m.make().frames)
    (folder / "arm_up.json").write_text((folder / "arm_higher.json").read_text())  # a part changed since the check
    with pytest.raises(ValueError):
        teddy.body.book.resolve("up_twice", 3)


def test_a_move_begins_standing_whatever_came_before(client, teddy):
    """Standing is what it was checked from. After a get-up, or a move that ends somewhere else, he takes that pose first."""
    segment = teddy.body.book.resolve("arm_up")[0]
    assert segment.make().frames[0].pos != STANDING  # he is there already
    verify(teddy.body.studio.user_dir / "moves" / "arm_down.json",
           {"name": "arm_down", "keyframes": [{"ms": 600, "pose": {"left_shoulder_pitch": -60}}]})
    client.act("arm_down", wait=True)
    until(lambda: abs(teddy.body.senses.positions()[8] - STANDING[8]) > 100)
    frames = segment.make().frames
    there = next(i for i, f in enumerate(frames) if f.pos == STANDING)
    assert sum(f.ms for f in frames[:there + 1]) > 300 and frames[-1].pos == STANDING


@pytest.mark.parametrize("name", ["get_up_back", "get_up_front"])
def test_a_get_up_is_played_as_it_is_until_his_feet_carry_him_and_then_steered(client, teddy, name):
    row = json.loads((REPO_DATA_DIR / "moves" / f"{name}.json").read_text())
    ms, k = [key["ms"] + key.get("hold_ms", 0) for key in row["keyframes"]], row["balance_from"]
    floor, rest = teddy.body.book.resolve(name)
    before, steered = floor.make().frames, rest.make()
    assert [f.ms for f in before] == ms[:k]
    first = steered.step(teddy.body.senses, 0.005)
    assert first == pytest.approx(before[-1].pos, abs=15)  # it goes on from there, wherever the joints are by then
    plan = steered.plan  # what the twin hears
    assert plan["balance"] == "both" and sum(t for t, _ in plan["frames"]) == sum(ms[k:])
    assert plan["frames"][-1][1] == pytest.approx(STANDING, abs=1)
    assert next(m["ms"] for m in client.moves() if m["name"] == name) == sum(ms)
    assert [m.name for m in teddy.body.book.resolve("pose_crane")] == ["stand", "pose_crane"]  # on his feet: from there


class Sway:
    """A gait as motion/gait.py makes them: the left arm goes down step by step, from where the body leans."""

    def __init__(self, count):
        self.left, self.done = 2 * count, False

    def start(self, state):
        assert state.up is not None

    def step(self, state, dt):
        self.left -= 1
        self.done = self.left == 0
        return {"left_shoulder_pitch": -20 - 4 * self.left + state.tilt}

    def finish(self):
        self.left = 1


def test_a_gait_is_steered_from_the_senses_while_it_runs(client, teddy, monkeypatch):
    monkeypatch.setitem(gait.MOVES, "sway", lambda n, g=gait.WALK: Sway(n))
    verify(teddy.body.studio.user_dir / "moves" / "sway.json", {"description": "sway", "gait": "sway"})
    job = client.act("sway", count=2, wait=True)
    frames = [(goal, ms) for sid, goal, ms in teddy.moves() if sid == 8][-4:]  # what came before is the stand
    assert job["state"] == "done" and all(ms == 50 for _, ms in frames)
    assert [Calibration().to_deg(8, goal) for goal, _ in frames] == pytest.approx([-32, -28, -24, -20], abs=2)
