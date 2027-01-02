"""Practising (lab/practice.py): his body does what it has never done, and what he has only dreamed so far. Here with a
stand-in for the lab; through the whole daemon in test_dream.py."""

import re
import threading
import time
from types import SimpleNamespace

import pytest
from conftest import until

from teddypi.brain import live_dir, store
from teddypi.core import bus
from teddypi.core.client import BodyError
from teddypi.core.files import keep
from teddypi.lab import contest, practice, service
from teddypi.lab.gate import Moved
from teddypi.lab.library import Library
from teddypi.lab.moves import MoveError
from teddypi.lab.practice import Practice, plan
from teddypi.mind.loop import describe
from teddypi.motion.around import sender
from teddypi.motion.way import Free

STANDS = {"busy": False, "job": None, "held": False, "stop_latched": False, "lying": False, "tilt_deg": 2.0,
          "battery_mv": 11_800, "hottest": [6, "left elbow", 40], "tether": {"away_cm": 12}}


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(practice, "LEARNS_S", 0.0)  # there is no twin here


class Lab:
    """What a round needs of the lab. ends: how the next tries of a move go: "ok", "tips", "cancelled", "refused" or
    "moved" (somebody moved him while it was simulated)."""

    def __init__(self, root, **state) -> None:
        self.library, self.ends, self.did, self.now = Library(root), {}, [], STANDS | state
        self.waited = 0  # so often he stayed ready for the next one
        self.can = []  # what his body says about its everyday moves
        self.robot = SimpleNamespace(state=lambda fresh: dict(self.now), act=self.act, stay=self.stay, available=True,
                                     moves=lambda: self.can)

    def stay(self) -> None:
        self.waited += 1

    def act(self, name: str, count: int = 1, label: str = "") -> dict:
        self.did.append(f"{name} {count}" if count > 1 else name)
        self.now["tilt_deg"] = 2.0
        end = self.ends[name].pop(0) if self.ends.get(name) else {}
        if isinstance(end, BodyError):
            raise end
        return {"id": len(self.did), "state": "done", "params": {}, "yaw_deg": 0.0} | end

    def dreamt(self, name: str, tilt: float = 20, balance: str | None = None, travels: bool = False, author: str = "dream",
               done: bool = False) -> None:
        move = {"name": name, "description": f"Do {name}", "author": author, "tags": ["dreamed", name.rsplit("_", 1)[0]],
                "keyframes": [{"ms": 900, "pose": {"left_elbow": 5}}], "limits": {"max_tilt_deg": tilt, "locomotion": travels}}
        self.library.save(move | ({"balance": balance} if balance else {}))
        if done:
            self.run_move(name)
            self.did.clear()

    def run_move(self, name: str) -> dict:
        self.did.append(name)
        end = self.ends[name].pop(0) if self.ends.get(name) else "ok"
        if end == "refused":
            return {"executed": False}
        if end == "moved":
            raise Moved("the body moved since the simulation")
        if end == "tips":
            self.now["tilt_deg"] = 37.0  # he is still falling
        trial = {"ok": end == "ok", "broken_off": end == "cancelled", "job": {"id": len(self.did)}}
        self.library.note_trial(self.library.get(name)["move"], trial)
        return {"executed": True, "body": trial}

    def practise(self, minutes: float = 1) -> tuple[list[dict], dict]:
        """What he tells after every move, and in the end."""
        told, ended = bus.subscribe("practised"), bus.subscribe("practising")
        Practice(self, minutes).run()
        assert ended.get(2).data["state"] == "begins"
        over, rows = ended.get(2).data, []
        while ev := told.get(0.1):
            rows.append(ev.data)
        return rows, over


@pytest.fixture
def lab(tmp_path):
    return Lab(tmp_path)


def test_gentle_things_first_and_only_beyond_what_his_body_has_done(lab):
    for cm in (2, 3, 4, 5, 10):
        lab.dreamt(f"crouch_{cm}cm", done=cm == 2)
    lab.dreamt("lean_forward_10deg", tilt=45)
    lab.dreamt("left_foot_up_2cm", balance="right")
    lab.dreamt("turn_left_20deg", travels=True)  # his steered turns do that better
    lab.dreamt("hello", author="claude")  # a brain made it
    assert plan(lab) == [("crouch_4cm", "crouch"), ("lean_forward_10deg", "lean_forward"),
                                 ("left_foot_up_2cm", "left_foot_up"), ("crouch_10cm", "crouch")]
    rows, over = lab.practise()
    assert lab.did == ["crouch_4cm", "lean_forward_10deg", "left_foot_up_2cm", "crouch_10cm"]
    assert all(r["worked"] and not r["gone"] for r in rows) and rows[0]["says"] == "Do crouch_4cm"
    assert (over["worked"], over["tried"], over["why"]) == (4, 4, "I have tried them all") and lab.waited == 3
    assert plan(lab) == []  # nothing is left beyond the farthest that worked


def test_first_what_his_body_has_never_done_the_surest_first(lab):
    went = {"step_right": (1, 0), "turn_left": (3, 0), "turn_right": (1, 1), "bow": (0, 1), "shrug": (0, 2),
            "salute_left": (4, 0)}
    new = ("step_left", "quick_left", "step_in_place", "walk_fast", "wave_right", "kick_left", "kneel", "lie_down",
           "get_up_back", "wave", "pick_up")
    lab.can = [{"name": n, "ok": True, "source": "basic moves"} for n in new] + [
        {"name": n, "ok": True, "source": "basic moves", "went": {"done": d, "fell": f}} for n, (d, f) in went.items()] + [
        {"name": "quick_right", "ok": False, "source": "basic moves"}, {"name": "nod", "ok": True, "source": "head"},
        {"name": "talk_open_left", "ok": True, "source": "basic moves", "aside": True},
        {"name": "crouch_4cm", "ok": True, "source": "self-made"}]
    lab.dreamt("crouch_4cm")
    names = [name for name, kind in plan(lab) if kind == practice.FIRST]
    # to both sides, so that he comes back. Lying down and what he holds wait for somebody who wants them
    assert names[:2] == ["step_left", "step_right"] and set(names[2:4]) == {"step_in_place", "wave_right"}
    assert names[4:] == ["kick_left", "kneel", "walk_fast", "bow"] and plan(lab)[-1] == ("crouch_4cm", "crouch")


def test_after_an_update_he_offers_to_try_them():
    row = {"ok": True, "source": "basic moves"}
    assert practice.offer([row | {"name": "bow"}, row | {"name": "wave_right"}]).startswith(" There are 2 moves that my body")
    assert practice.offer([row | {"name": "bow", "went": {"done": 1, "fell": 0}}]) == ""


def test_he_tells_how_each_went_for_the_first_time(lab):
    lab.can = [{"name": n, "ok": True, "source": "basic moves"} for n in ("wave_right", "salute_left", "bow", "shrug")]
    first, second, third, fourth = [name for name, _ in plan(lab)]
    lab.ends = {second: [{"params": {"recoveries": 1}}], third: [{"state": "failed", "params": {"guard": "hot"}}],
                fourth: [{"params": {"recoveries": 1, "pushed": True}}]}
    rows, over = lab.practise()
    assert [(r["name"], r["worked"], r["why"], r["first"], r["gone"]) for r in rows] == [
        (first, True, None, True, False), (second, False, "it tipped me over", True, False)]  # and he was held up twice
    assert (over["worked"], over["tried"], over["left"]) == (1, 2, 2) and lab.did == [first, second, third, fourth]
    assert describe("practised", rows[1]) == f"Did a move for the first time: {second.replace('_', ' ')}: it tipped me over"


def test_he_says_how_many_he_has_not_come_to(lab):
    lab.can = [{"name": n, "ok": True, "source": "basic moves"} for n in ("wave_right", "salute_left", "bow", "shrug")]
    act = lab.robot.act
    lab.robot.act = lambda *a, **k: lab.now.update(battery_mv=11_000) or act(*a, **k)
    _, over = lab.practise()
    assert (over["tried"], over["left"]) == (1, 3)
    assert describe("practising", over) == ("Practised with my body: 1 of 1 new moves worked. It is over because: My "
                                            "battery is low. 3 more are left to try")


def test_what_his_cables_forbid_he_leaves_out(lab, monkeypatch):
    monkeypatch.setattr(practice, "BodyClient", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(practice, "looks_down", lambda body: None)
    monkeypatch.setattr(practice, "standing_at", lambda body: None)
    lab.can = [{"name": n, "ok": True, "source": "basic moves"} for n in ("turn_left", "turn_right", "wave_right")]
    lab.ends = {"turn_left": [BodyError("my cables would wind around me")], "turn_right": [{"yaw_deg": -28}]}
    rows, over = lab.practise()
    assert [r["name"] for r in rows if r["worked"]] == ["turn_right", "wave_right"] and over["left"] == 1
    assert over["why"] == "I could not try turn left here and now: my cables would wind around me"
    lab.ends = {"wave_right": [BodyError("not every servo answers")]}  # then no other move will work either
    rows, over = lab.practise()
    assert (len(rows), over["why"], over["left"]) == (2, "not every servo answers", 1)


@pytest.mark.parametrize("move, seen, turned, why", [
    ("step_left", (0, 9, 0), 0, None), ("step_left", (0, 2, 9), 0, "it took me 2 centimetres to the side instead of 1[12]"),
    ("step_right", (1, -8, 0), 0, None), ("step_right", (0, 3, 0), 0, "it took me 0 centimetres to the side instead of 1[12]"),
    ("step_left", None, 0, None), ("turn_left", None, 27, None), ("walk_penguin", (14, 1, 4), 4, None),
    ("walk_penguin", (6, 1, 4), 4, "it took me 6 centimetres ahead instead of (18|19)"),
    ("turn_left", None, 8, "it turned me 8 degrees instead of (29|30)"),
    ("turn_right", None, 12, "it turned me 12 degrees the other way instead of (29|30)")])
def test_steps_have_to_take_him_somewhere(lab, monkeypatch, move, seen, turned, why):
    """His first steps to the side moved his legs and hardly him, and only the carpet told (2026-12-29)."""
    at = iter([(5, 5, 0) if seen else None, seen and tuple(a + b for a, b in zip((5, 5, 0), seen))])
    monkeypatch.setattr(practice, "BodyClient", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(practice, "looks_down", lambda body: None)
    monkeypatch.setattr(practice, "standing_at", lambda body: next(at))
    monkeypatch.setattr(practice, "home", lambda body: None)
    lab.ends[move], told = [{"yaw_deg": turned}], bus.subscribe("practised")
    round_ = Practice(lab, 1)
    monkeypatch.setattr(round_, "_may_walk", lambda *a: None)
    round_._does(move, 1)
    said = told.get(1).data["why"]
    assert lab.did == [f"{move} {3 if 'walk' in move else 2}"] and round_.worked == int(why is None)
    assert said is None if why is None else re.fullmatch(why, said), said


class Walks:
    """His body when he walks from his place and back. free: cm of floor in front of it. there: whether he gets back."""

    def __init__(self, lab, monkeypatch, free: float, there: bool = True) -> None:
        self.lab, self.free, self.there = lab, free, there
        self.teddyd = SimpleNamespace(state=lambda: {"tether": {"further_cm": {"ahead": 6.0}}})
        monkeypatch.setattr(practice, "BodyClient", lambda: self)
        monkeypatch.setattr(practice, "standing_at", lambda body: None)
        monkeypatch.setattr(contest, "looks_down", lambda body: None)
        monkeypatch.setattr(practice, "looks_down", lambda body: None)
        lab.can = [{"name": n, "ok": True, "source": "basic moves"} for n in ("walk_penguin", "walk_fast", "walk_zombie", "shrug")]

    def go_back(self) -> dict:
        self.lab.did.append("back")
        return {"there": self.there, "why": None if self.there else "a chair is in my way"}

    def room_ahead(self) -> Free:
        self.lab.did.append("looks")
        return Free(self.free, "a cable")

    def close(self) -> None:
        pass


def test_he_walks_from_his_place_and_back(lab, monkeypatch):
    Walks(lab, monkeypatch, free=80)
    rows, over = lab.practise()
    first, *walks = [r["name"] for r in rows]
    assert first == "shrug" and set(walks) == {"walk_penguin", "walk_fast", "walk_zombie"} and over["worked"] == 4
    a, b, c = (f"{name} 3" for name in walks)  # he looks at the floor once
    assert lab.did == ["shrug", "back", "looks", a, "back", "back", b, "back", "back", c, "back"]


def test_walks_for_which_the_floor_is_too_short_he_leaves_out(lab, monkeypatch):
    Walks(lab, monkeypatch, free=40)
    rows, over = lab.practise()
    assert {r["name"] for r in rows} == {"shrug", "walk_penguin", "walk_zombie"} and over["left"] == 1
    assert over["why"] == ("I could not try walk fast here and now: I need 54 cm in front of me for that, and 40 are free, then "
                           "there is a cable")


def test_who_does_not_get_back_to_his_place_walks_no_further(lab, monkeypatch):
    Walks(lab, monkeypatch, free=80, there=False)
    rows, over = lab.practise()
    assert lab.did == ["shrug", "back"] and [r["name"] for r in rows] == ["shrug"]
    assert over["left"] == 3 and over["why"].endswith("here and now: a chair is in my way")


def test_asked_for_something_else_on_a_walk_he_does_not_go_back_first(lab, monkeypatch):
    Walks(lab, monkeypatch, free=80)
    act, sent, heard = lab.robot.act, Practice._sent, threading.Event()

    def hears(practice: Practice, ev) -> None:
        sent(practice, ev)
        if ev.data["by"] == "somebody":
            heard.set()

    def asked(name: str, *a, **k) -> dict:
        if "walk" in name:
            bus.publish("errand", {"by": "somebody"})
            assert heard.wait(5)  # he hears of it in the middle of the walk, however busy the computer is
        return act(name, *a, **k)

    monkeypatch.setattr(Practice, "_sent", hears)

    lab.robot.act = asked
    _, over = lab.practise()
    assert lab.did[-2] == "looks" and lab.did[-1].startswith("walk_") and over["why"] == "I am asked for something else"


@pytest.fixture
def legs(monkeypatch):
    """Better steps to walk and to turn wait for the carpet. What he walked, and what to do after a leg: `legs.then`."""
    class Contest:
        def __init__(self, about: str) -> None:
            self.about, self.won, self.job = about, None, None

        def leg(self) -> int:
            if self.about == "turn":
                raise BodyError("my cables are too short for that")
            walked.append(self.about)
            walked.then()
            self.won = True if len(walked) == 3 else None
            return int(len(walked) == 2)

        def close(self) -> None:
            walked.closed.append(self.about)

    walked = type("Legs", (list,), {"closed": [], "then": lambda self: None})()
    monkeypatch.setattr(practice, "waiting", lambda: ["walk", "turn"])
    monkeypatch.setattr(practice, "Contest", Contest)
    return walked


def test_better_steps_come_first(lab, legs):
    lab.dreamt("crouch_2cm")
    rows, over = lab.practise()
    assert legs == ["walk"] * 3 and legs.closed == ["walk", "turn"]  # where he can't turn he goes on with the next
    assert lab.did == ["crouch_2cm"] == [r["name"] for r in rows]
    assert (over["tried"], over["worked"]) == (2, 2)
    assert over["why"] == "I could not try my new way to turn here and now: my cables are too short for that"


def test_who_wants_his_body_gets_it_between_two_legs(lab, legs):
    lab.dreamt("crouch_2cm")
    legs.then = lambda: lab.now.update(stop_latched=True)
    _, over = lab.practise()
    assert legs == ["walk"] == legs.closed and not lab.did and over["tried"] == 0


def test_what_tips_him_over_twice_is_no_move_of_his(lab):
    lab.dreamt("crouch_4cm"), lab.dreamt("crouch_6cm"), lab.dreamt("lean_back_10deg")
    lab.ends["crouch_4cm"] = ["tips", "tips"]
    rows, over = lab.practise()
    assert lab.did == ["crouch_4cm", "ready", "lean_back_10deg"]  # the farther one would not work either
    assert [(r["worked"], r["gone"], r["why"]) for r in rows] == [(False, False, "it tipped me over"), (True, False, None)]
    assert lab.library.get("crouch_4cm")["trials"] == {"ok": 0, "failed": 1} and over["worked"] == 1
    lab.dreamt("lean_back_20deg")
    rows, _ = lab.practise()  # next time that comes last
    assert [(r["name"], r["gone"]) for r in rows] == [("lean_back_20deg", False), ("crouch_4cm", True)]
    with pytest.raises(MoveError):
        lab.library.get("crouch_4cm")


def test_he_gives_up_what_does_not_work_in_his_head_any_more(lab):
    lab.dreamt("crouch_4cm"), lab.dreamt("lean_back_10deg")
    lab.ends |= {"crouch_4cm": ["refused", "ok"], "lean_back_10deg": ["refused", "refused"]}
    rows, _ = lab.practise()  # the first time it may be only because of the way he stands
    assert lab.did == ["crouch_4cm", "ready", "crouch_4cm", "lean_back_10deg", "ready", "lean_back_10deg"]
    assert [(r["worked"], r["gone"]) for r in rows] == [(True, False), (False, True)]


@pytest.mark.parametrize("how", ["cancelled", "moved"])
def test_an_interrupted_move_has_not_failed(lab, how):
    lab.dreamt("crouch_4cm"), lab.dreamt("lean_back_10deg"), lab.dreamt("lean_left_10deg")
    lab.ends |= {"crouch_4cm": [how], "lean_back_10deg": [how]}
    rows, over = lab.practise()
    assert rows == [] and over["why"] == "Something keeps interrupting me" and lab.did[-1] == "lean_back_10deg"
    assert lab.library.get("crouch_4cm")["trials"] == {"ok": 0, "failed": 0}


@pytest.mark.parametrize("state, why", [
    ({"stop_latched": True}, "told to stop"), ({"held": True}, "holding me"), ({"battery_mv": 11_000}, "battery"),
    ({"busy": True, "job": {"id": 8}}, "something else"), ({"lying": True}, "cannot get up")])
def test_what_ends_a_round(lab, state, why):
    lab.dreamt("crouch_4cm")
    round_, told = Practice(lab, 1), bus.subscribe("practising")
    lab.now |= state
    round_.run()
    assert [told.get(2).data["state"], (over := told.get(2).data)["state"]] == ["begins", "over"]
    assert why in over["why"] and over["tried"] == 0 and "crouch_4cm" not in lab.did


def test_what_he_is_doing_he_finishes_first(lab):
    """Asked while he still bowed he had refused, because he was asked for something else (2027-01-01)."""
    lab.dreamt("crouch_4cm")
    lab.now |= {"busy": True, "job": {"id": 7, "label": "voice"}}
    round_, sent = Practice(lab, 1), bus.subscribe("errand")
    assert round_.against() is None
    round_.start()
    assert sent.get(2).data["by"] == round_.me  # who sent him somewhere before gives way
    time.sleep(0.5)
    assert round_.is_alive() and lab.did == []
    lab.now |= {"busy": False, "job": None}
    round_.join(5)
    assert lab.did == ["crouch_4cm"] and round_.worked == 1


def test_stopped_and_asked_once_more_he_begins_anew(lab, monkeypatch):
    """The round that was stopped went on for ten seconds, until the twin might have learned from a move that nobody had
    finished, and so long "practise" was refused, because he was practising already (2027-01-01)."""
    monkeypatch.setattr(practice, "LEARNS_S", 10.0)
    lab.can = [{"name": n, "ok": True, "source": "basic moves"} for n in ("bow", "shrug")]
    lab.practice, lab._practice_lock, act, began = None, threading.Lock(), lab.act, time.monotonic()

    def stopped(name, *args, **how):
        lab.robot.act = act
        bus.publish("stopped", {"latched": True})
        time.sleep(0.2)
        return act(name, *args, **how) | {"state": "cancelled"}
    lab.robot.act = stopped
    service.Lab.practise(lab, 1)
    until(lambda: lab.did)
    monkeypatch.setattr(practice, "LEARNS_S", 0.0)
    first = lab.practice
    assert service.Lab.practise(lab, 1)["moves"] == ["shrug", "bow"] and lab.practice is not first and not first.is_alive()
    lab.practice.join(5)
    assert lab.did == ["shrug", "shrug", "bow"] and lab.practice.worked == 2 and time.monotonic() - began < 3


def test_he_rests_when_he_is_warm(lab, monkeypatch):
    lab.dreamt("crouch_4cm")
    lab.now["hottest"], told = [6, "left elbow", 64], bus.subscribe("practising")
    round_ = Practice(lab, 1)
    monkeypatch.setattr(round_.wanted, "wait", lambda s: lab.now.update(hottest=[6, "left elbow", 55]))
    round_.run()
    assert [told.get(2).data["state"] for _ in range(3)] == ["begins", "rests", "over"] and round_.worked == 1


def test_who_wants_his_body_gets_it_after_the_move_that_is_running(lab):
    lab.dreamt("crouch_4cm"), lab.dreamt("lean_back_10deg")
    begun, go, run_move = threading.Event(), threading.Event(), lab.run_move
    lab.run_move = lambda name: begun.set() or go.wait(5) and run_move(name)
    round_ = Practice(lab, 1)
    round_.start()
    assert begun.wait(5)
    threading.Timer(0.1, go.set).start()
    round_.give_way()
    assert not round_.is_alive() and lab.did == ["crouch_4cm"]


@pytest.mark.parametrize("by, did", [("somebody", 1), ("himself", 2)])
def test_sent_somewhere_he_leaves_off_also_while_he_only_looks_where_that_is(lab, by, did):
    """He had gone on with his next move, and "find the bottle" was lost (2027-01-01)."""
    lab.dreamt("crouch_4cm"), lab.dreamt("lean_back_10deg")
    run_move, sent = lab.run_move, bus.subscribe("errand")

    def meanwhile(name):
        bus.publish("errand", {"by": sender() if by == "himself" else "somebody"})
        assert sent.get(2)
        return run_move(name)
    lab.run_move = meanwhile
    _, over = lab.practise()
    assert len(lab.did) == did and over["why"] == ("I am asked for something else" if did == 1 else "I have tried them all")


@pytest.fixture
def keeps_on(lab, monkeypatch):
    """"Keep trying new things until I stop you", in hundredths of a second."""
    monkeypatch.setattr(practice, "EVERY_S", 0.1)
    monkeypatch.setattr(practice, "QUIET_S", 0.1)
    monkeypatch.setattr(practice, "LOOKS_S", 0.0)
    monkeypatch.setattr(practice, "voice_busy", lambda: lab.now.get("talks"))
    told, on = bus.subscribe("practising"), Practice(lab, keep_on=True)
    on.told = lambda state: next(ev.data for ev in iter(lambda: told.get(5), None) if ev.data["state"] == state)
    yield on
    on.told_to_stop = True
    on.join(5)


def test_until_he_is_stopped_he_tries_what_he_dreams_meanwhile(lab, keeps_on):
    lab.dreamt("crouch_4cm")
    keeps_on.todo = plan(lab)
    keeps_on.start()
    assert keeps_on.told("waits") == {"state": "waits", "worked": 1, "tried": 1, "why": "I have tried them all"}
    lab.dreamt("crouch_6cm"), lab.dreamt("lean_back_10deg")
    assert keeps_on.told("begins")["moves"] == 2 and keeps_on.told("waits")["worked"] == 2
    assert lab.did == ["crouch_4cm", "crouch_6cm", "lean_back_10deg"]
    bus.publish("stopped", {"latched": False})  # somebody shouted
    time.sleep(0.1)
    assert keeps_on.is_alive()
    bus.publish("stopped", {"latched": True})
    assert keeps_on.told("over") == {"state": "over", "worked": 3, "tried": 3, "why": "I was told to stop"}


@pytest.mark.parametrize("now, then", [({"talks": "someone needs him"}, {"talks": None}), ({"held": True}, {"held": False}),
                                       ({"busy": True, "job": {"id": 8, "label": "voice"}}, {"busy": False}),
                                       ({"battery_mv": 11_000}, {"battery_mv": 11_800})])
def test_he_goes_on_only_when_nobody_needs_him(lab, keeps_on, now, then):
    keeps_on.start()
    keeps_on.told("waits")  # there was nothing to try yet
    lab.now |= now
    lab.dreamt("crouch_4cm")
    time.sleep(0.4)
    assert lab.did == [] and keeps_on.is_alive()
    lab.now |= then
    assert keeps_on.told("waits")["worked"] == 1


def test_asked_again_he_begins_at_once(lab, keeps_on):
    practice.EVERY_S = 1000
    lab.now["talks"] = "someone needs him"
    keeps_on.start()
    keeps_on.told("waits")
    lab.dreamt("crouch_4cm")
    keeps_on.again(Practice(lab, 5))
    assert keeps_on.told("waits")["worked"] == 1 and keeps_on.minutes > 5


def test_who_wants_his_body_gets_it_and_he_goes_on_later(lab, keeps_on):
    lab.dreamt("crouch_4cm"), lab.dreamt("lean_back_10deg")
    keeps_on.todo, begun, go, run_move = plan(lab), threading.Event(), threading.Event(), lab.run_move
    lab.run_move = lambda name: begun.set() or go.wait(5) and run_move(name)
    keeps_on.start()
    assert begun.wait(5)
    threading.Timer(0.1, go.set).start()
    keeps_on.give_way()
    assert lab.did == ["crouch_4cm"] and keeps_on.told("waits")["why"] == "I am asked for something else"
    assert keeps_on.told("waits")["tried"] == 1 and lab.did == ["crouch_4cm", "lean_back_10deg"]


@pytest.mark.parametrize("why", ["sleep", "stop dreaming", "falls", "far", "time"])
def test_what_ends_it_for_good(lab, keeps_on, why):
    keeps_on.start()
    keeps_on.told("waits")
    if why == "sleep":
        keep(live_dir() / "asleep.json", {"since": time.time()})
    elif why == "stop dreaming":
        store.set_autonomy(dream_mode="until-stop", stop_at=time.time())  # "keep dreaming" is no stop
        time.sleep(0.1)
        assert keeps_on.is_alive()
        store.set_autonomy(dream_mode="off", stop_at=time.time())
    elif why == "falls":
        for deg in (10, 20, 30, 40, 50, 60):
            kind = ("lean_back", "lean_left", "lean_right")[deg // 10 % 3]
            lab.dreamt(name := f"{kind}_{deg}deg")
            lab.ends[name] = ["tips", "tips"]
    elif why == "far":
        lab.now["tether"] = {"away_cm": 45}
    else:
        keeps_on.until = time.monotonic()
    said = {"sleep": "sent to sleep", "stop dreaming": "told to stop", "falls": "fallen too often", "far": "away from my place",
            "time": "time is up"}[why]
    assert said in keeps_on.told("over")["why"]


@pytest.mark.parametrize("clock, asked, minutes", [("14:30", None, 450), ("10:00", None, 480), ("21:30", None, 60), ("23:10", None, 60),
                                                   ("14:30", 90, 90), ("20:00", 600, 120)])
def test_he_keeps_on_until_ten_in_the_evening(lab, monkeypatch, clock, asked, minutes):
    monkeypatch.setattr(practice.time, "localtime", lambda: time.strptime(clock, "%H:%M"))
    assert Practice(lab, asked, keep_on=True).minutes == minutes
    assert Practice(lab, asked).minutes == min(asked or 5, 30)
