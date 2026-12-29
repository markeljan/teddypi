"""How he stands when there is nothing to do: as somebody's hands have put him (teddyd/stance.py)."""

import contextlib
import fcntl
import itertools
import json
import math
import time

import pytest
from conftest import frames, needs_model, until
from test_teddyd import simulated

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.paths import robot_lock, run_dir
from teddypi.lab.calibration import Calibration
from teddypi.lab.joints import resolve
from teddypi.lab.moves import read_file, standing
from teddypi.motion.library import REPO_DATA_DIR, Frame
from teddypi.teddyd import server, touch
from teddypi.teddyd.movebook import ARMS, COMES_MS, LEAVES_MS
from teddypi.teddyd.stance import MEANT_S, Pose, Shown, Stance

LEGS = (1, 2, 3, 4, 5, 9, 10, 11, 12, 13)
# a relaxed stand, the knees almost straight: found by hand on the real body, rounded
SHOWN = dict(zip(range(1, 17), (510, 460, 330, 485, 505, 600, 780, 730, 500, 570, 625, 505, 490, 400, 210, 280)))
READY = {i: Calibration().to_pulse(i, deg) for i, deg in standing().items()}
LAID = Pose(SHOWN, -2.4, 0.0)


@pytest.fixture
def shown(teddy, monkeypatch):
    """The daemon, with a stance that it was shown before, and in a hurry to go limp."""
    monkeypatch.setattr(server, "IDLE_RELAX_S", 0.15)
    monkeypatch.setattr(server, "LIMP_S", 0.05)
    monkeypatch.setattr(touch, "SETTLE_S", 0.3)
    teddy.puppet.pos.update(READY)
    until(lambda: teddy.body.senses.positions(max_age=0) and teddy.body.posture() == "standing" and teddy.torque() == 0)
    teddy.stance = teddy.body.book.stance
    teddy.stance.take(LAID)
    teddy.told = lambda since=0.0, ids=LEGS: {sid: goal for sid, goal, _ in teddy.moves(since) if sid in ids}  # the last ones
    teddy.at = lambda pose, ids=range(1, 17): all(abs(teddy.puppet.pos[i] - pose[i]) <= 2 for i in ids)
    teddy.act = lambda move, **kw: teddy.c.call("act", move=move, wait=True, timeout=30, **kw)["job"]
    return teddy


def test_after_a_move_he_goes_into_his_stance_and_then_limp(shown):
    seen = bus.subscribe("moving", "moved")
    assert shown.act("bow")["state"] == "done" and shown.at(READY, LEGS)
    until(lambda: shown.at(SHOWN) and shown.torque() == 0)
    assert shown.c.job()["skill"] == "bow" and shown.c.state()["in_stance"]  # nobody hears about it, it is no job
    assert {ev.data["move"] for ev in iter(lambda: seen.get(0.1), None)} <= {"stand", "bow"} and not shown.c.state()["busy"]
    n = len(shown.moves())
    time.sleep(0.5)
    assert len(shown.moves()) == n  # and that was it
    assert shown.act("stand")["state"] == "done" and len(shown.moves()) == n  # he stands like that already


def test_without_one_he_stands_around_in_the_stand_and_tall_only_when_asked(shown):
    """Every move begins and ends where he stands around. `stand_tall` is a move: he stays in it until the next one."""
    assert BodyClient().forget_stance() == {"now": "bent knees"}
    assert shown.act("bow")["state"] == "done"
    until(lambda: shown.torque() == 0)
    assert shown.at(READY)
    pose = read_file(REPO_DATA_DIR / "moves" / "stand_tall.json")["move"]["keyframes"][0]["pose"]
    tall = {(i := resolve(joint).sid): Calibration().to_pulse(i, deg) for joint, deg in pose.items()}
    assert shown.act("stand_tall")["state"] == "done"
    until(lambda: shown.torque() == 0)
    assert shown.at(tall) and shown.c.state()["posture"] == "standing"
    assert READY in [f.pos for f in shown.body.book.resolve("bow")[0].make().frames]  # that is how the next one begins


def test_he_keeps_his_knees_bent_while_more_is_to_come(shown):
    """Turning to somebody: a turn, a look at the picture, the next turn. No standing up in between."""
    assert BodyClient().act("turn_left", wait=True, hold_s=1.0)["state"] == "done"
    n = len(shown.moves())
    time.sleep(0.7)
    assert len(shown.moves()) == n and shown.torque() > 0
    until(lambda: shown.at(SHOWN) and shown.torque() == 0)


def test_he_waits_as_he_is_for_a_move_that_somebody_tries_in_the_simulator(shown):
    """Out of his stance and out of a gesture by the way he gets ready for it, and after a move he stays ready."""
    stay = lambda s: shown.c.call("stay", seconds=s, timeout=30)["job"]  # noqa: E731
    shown.puppet.pos.update(SHOWN)
    until(lambda: shown.c.state()["in_stance"])
    assert stay(0.8)["state"] == "done" and shown.at(READY)
    with pytest.raises(BodyError, match="busy"):
        BodyClient().aside("talk_beat_both")
    until(lambda: shown.at(SHOWN) and shown.torque() == 0)
    assert BodyClient().aside("talk_beat_both") and stay(0.8)["state"] == "done" and shown.at(READY)

    assert shown.act("bow")["state"] == "done"
    n = len(shown.moves())
    assert stay(0.8) is None
    time.sleep(0.6)
    assert len(shown.moves()) == n and shown.torque() == 16
    until(lambda: shown.at(SHOWN) and shown.torque() == 0)

    shown.c.call("act", move="bow")
    until(lambda: shown.c.state()["busy"])
    assert stay(5) is None and shown.act("bow")["state"] == "done"  # what he is asked for goes on, and he does not stay after it
    until(lambda: shown.at(SHOWN) and shown.torque() == 0, 4)


def test_in_his_stance_some_gestures_move_his_arms_alone_and_for_the_rest_he_bends_his_knees_first(shown):
    legs = lambda: {sid: {goal for s, goal, _ in shown.moves(began) if s == sid} for sid in LEGS}  # noqa: E731
    shown.puppet.pos.update(SHOWN)
    until(lambda: shown.c.state()["in_stance"])
    began = time.monotonic()
    assert shown.act("left_arm_up")["state"] == "done"  # his legs have nothing to say in it
    assert legs() == {sid: {SHOWN[sid]} for sid in LEGS} and len(shown.told(began, ARMS)) == 6
    until(lambda: shown.at(SHOWN) and shown.torque() == 0)
    began = time.monotonic()
    for by_the_way in ("talk_beat_both", "wave_small"):
        time.sleep(shown.c.call("aside", move=by_the_way)["ms"] / 1000)
        until(lambda: shown.at(SHOWN) and shown.torque() == 0)
    assert legs() == {sid: {SHOWN[sid]} for sid in LEGS} and len(shown.told(began, ARMS)) == 6
    began = time.monotonic()
    shown.c.call("act", move="turn_left")
    knees = lambda: [goal for sid, goal, _ in shown.moves(began) if sid == 3]  # noqa: E731
    until(lambda: abs(shown.puppet.pos[3] - READY[3]) < 12)
    assert abs(knees()[0] - SHOWN[3]) < abs(knees()[0] - READY[3])  # gently, not in one go
    shown.c.stop()


def test_out_of_his_stance_he_waves_with_all_of_him_and_ends_in_it(shown):
    shown.puppet.pos.update(SHOWN)
    until(lambda: shown.c.state()["in_stance"])
    began, takes = time.monotonic(), shown.body.book.resolve("wave")[0].duration_ms
    job = shown.act("wave")
    assert job["state"] == "done" and job["seconds"] < takes / 1000 + 0.3 and shown.at(SHOWN)  # at once, and that is all
    knee = [goal for sid, goal, _ in shown.moves(began) if sid == 3]
    assert abs(knee[0] - SHOWN[3]) < 20 and max(abs(b - a) for a, b in zip(knee, knee[1:])) < 40 and max(knee) > READY[3] - 10
    until(lambda: shown.torque() == 0)
    assert shown.at(SHOWN)


def test_a_gesture_out_of_his_stance_is_the_checked_one_as_soon_as_he_is_in_it(shown):
    book = shown.body.book
    moves = {p.stem: read_file(p).get("move") or {} for p in sorted((REPO_DATA_DIR / "moves").glob("*.json"))}
    flowing = [name for name, m in moves.items() if m.get("flow") and not m.get("balance")]  # to balance he stands ready first
    played = {}
    for pose in (READY, SHOWN):
        shown.puppet.pos.update(pose)
        until(lambda: shown.body.senses.positions(max_age=0) == {**shown.puppet.pos})
        played[pose[3]] = {name: book.resolve(name)[0].make().frames for name in flowing}
    assert len(flowing) > 40  # and nowhere has a joint to be quicker than 270 degrees a second
    for name in flowing:
        checked, frames = (played[pose[3]][name] for pose in (READY, SHOWN))
        ends = list(itertools.accumulate(f.ms for f in checked))
        assert [f.ms for f in frames] == [f.ms for f in checked], name
        for at, f, g in zip(ends, checked, frames):
            if LEAVES_MS <= at <= ends[-1] - COMES_MS:
                assert all(abs(f.pos[i] - g.pos[i]) <= 1 for i in f.pos), (name, at)
        assert all(abs(frames[-1].pos[i] - SHOWN[i]) <= 1 for i in SHOWN), name
        for f, g in zip([Frame(1, SHOWN), *frames], frames):
            assert max(abs(g.pos[i] - f.pos[i]) for i in g.pos) * server.DEG_PER_COUNT < 0.27 * max(g.ms, 60), name


@pytest.mark.parametrize("why", ["stop", "held", "somebody works with him", "his own frames", "asleep", "nobody showed him"])
def test_he_does_not_go_there(shown, why):
    if why == "nobody showed him":
        shown.stance.drop("test")
    with contextlib.ExitStack() as after:
        if why == "somebody works with him":
            lock = after.enter_context(open(robot_lock(), "a"))
            fcntl.flock(lock, fcntl.LOCK_EX)
        if why == "his own frames":  # a learning brain: teddyd only switches his motors off
            assert shown.c.play([{"ms": 100, "pos": {str(i): v for i, v in READY.items()}}])["state"] == "done"
        elif why == "stop":
            shown.c.call("act", move="wave")
            until(lambda: shown.torque() == 16)
            shown.c.stop(latch=True)
        else:
            assert shown.act("bow")["state"] == "done"
            shown.d.touch.held, shown.body.asleep = why == "held", why == "asleep"
        until(lambda: shown.torque() == 0)
        time.sleep(0.3)
        assert shown.torque() == 0 and not shown.at(SHOWN, LEGS)


def test_stand_like_this(shown):
    """His hands and knees are read as they are. It works after a stop, and nothing moves."""
    body, mine = BodyClient(), {**SHOWN, 3: 360, 11: 600}
    shown.c.stop(latch=True)
    shown.puppet.pos.update(mine)
    until(lambda: shown.body.senses.positions(max_age=0)[3] == 360)
    n, t = len(shown.moves()), time.monotonic()
    got = body.keep_stance()
    assert time.monotonic() - t < 0.6 and len(shown.moves()) == n and shown.stance.raw == mine
    assert got["changed"] == {"joint": "left knee", "deg": 7} and abs(got["since"] - time.time()) < 2 and got["tilt_deg"] < 3
    assert body.forget_stance() == {"now": "the one before"} and shown.stance.raw == SHOWN
    assert body.forget_stance() == {"now": "bent knees"} and shown.stance.raw is None
    with pytest.raises(BodyError, match="nothing to forget"):
        body.forget_stance()
    rows = json.loads(shown.stance.path.read_text())
    assert len(rows) == 2 and all(row["off"] for row in rows)  # what somebody's hands have found stays on the disk


def test_a_stand_of_his_own_or_the_plain_one(shown):
    """A setting like any other: off, and he stands around as his moves begin and end; on, and it is the pose he was shown last."""
    body, mine = BodyClient(), {**SHOWN, 3: 360, 11: 600}
    shown.stance.take(Pose(mine, 1.0, 2.0))
    assert body.own_stance(False) == {"now": "bent knees"} and shown.stance.raw is None  # nor the one before it
    body.act("bow", wait=True)
    until(lambda: shown.torque() == 0)
    assert shown.body.book.in_stand() and not shown.c.state()["in_stance"]
    assert body.own_stance(False) == {"now": "bent knees"}
    assert body.own_stance(True) == {"now": "as somebody has shown me"} and shown.stance.raw == mine
    until(lambda: shown.c.state()["in_stance"])  # at once, without a move
    assert body.own_stance(True)["now"] and len(json.loads(shown.stance.path.read_text())) == 2
    shown.stance.path.unlink()
    with pytest.raises(BodyError, match="nobody has shown me"):
        body.own_stance(True)


def test_stand_like_this_means_the_pose_before_his_own_gestures(shown):
    """2026-12-23: "Okay, that's good. Save those servo positions now", and while he answered he talked with his hands."""
    mine = {**SHOWN, 3: 400, 11: 560}  # neither his stance nor the stand
    shown.puppet.pos.update(mine)
    until(lambda: shown.d.touch.held)
    until(lambda: not shown.d.touch.held)
    shown.c.call("aside", move="talk_beat_both")
    until(lambda: shown.at(SHOWN) and shown.torque() == 0, 8)
    time.sleep(0.2)
    BodyClient().keep_stance()
    assert shown.stance.raw == mine
    until(lambda: shown.at(mine) and shown.torque() == 0)  # and he goes back to it
    shown.c.call("aside", move="talk_beat_both")
    until(shown.torque)
    until(lambda: shown.at(mine) and shown.torque() == 0, 8)
    time.sleep(0.2)
    shown.puppet.pos.update({3: 380})  # hands again, too gently to be felt
    until(lambda: shown.c.joints()["raw"]["3"] == 380)
    BodyClient().keep_stance()
    assert shown.stance.raw == {**mine, 3: 380}


def test_not_like_this(shown):
    shown.c.play(frames(600, ms=1000), wait=False)
    until(lambda: shown.c.state()["busy"])
    with pytest.raises(BodyError, match="still moving"):
        BodyClient().keep_stance()
    shown.c.stop()
    until(lambda: not shown.c.state()["busy"])
    shown.puppet.tip(80, 0.3)
    until(lambda: shown.c.state()["lying"])
    with pytest.raises(BodyError, match="I'm lying"):
        BodyClient().keep_stance()
    shown.puppet.tip(0, 0.05)
    until(lambda: shown.c.state()["posture"] == "standing", 8)
    until(lambda: shown.body.senses.still_for() > 0.5, 8)
    read = shown.body.senses.positions
    now = itertools.count(700, 5)
    shown.body.senses.positions = lambda *a, **kw: {**read(), 8: next(now)}
    with pytest.raises(BodyError, match="somebody is moving me"):
        BodyClient().keep_stance()
    shown.body.senses.positions = lambda *a, **kw: {**read(), 8: None}
    with pytest.raises(BodyError, match="not all of my joints answer"):
        BodyClient().keep_stance()
    assert shown.stance.raw == SHOWN


def test_what_does_not_carry_him_is_put_aside(shown):
    """He falls out of it twice, all by himself."""
    warned = bus.subscribe("warn")
    fall = lambda: shown.d._tipped()  # noqa: E731
    fall()
    assert shown.stance.raw == SHOWN and warned.get(0.2) is None
    shown.d.tipped_t -= server.TIPPED_AGAIN_S  # a week ago
    fall()
    assert shown.stance.raw == SHOWN
    fall()
    assert shown.stance.raw is None and warned.get(1).data["kind"] == "stance"
    assert json.loads(shown.stance.path.read_text())[-1]["off"] == "he fell over twice"


@pytest.mark.parametrize("seconds, pushed", [(0.3, True), (1.4, False)])
def test_a_push_says_nothing_against_his_stance(shown, seconds, pushed):
    """Only when he falls out of it by himself, which begins slowly, it does not carry him. He knows which it was."""
    fell = bus.subscribe("fell")
    assert shown.act("stand")["state"] == "done"
    time.sleep(2.2)
    shown.puppet.hit = 2.5
    shown.puppet.tip(88, seconds)
    told = fell.get(8).data
    shown.c.stop()
    assert told["text"] == ("Someone pushed me over, backward." if pushed else "I lost my balance and fell backward.")
    assert (shown.d.tipped_t > 0) != pushed


def test_a_file_that_says_nothing_is_no_stance(tmp_path):
    stance = Stance(tmp_path / "stance.json")
    assert stance.raw is None and not stance.drop("x")
    for text in ("", "{}", "[1]", '[{"raw": {"1": 500}}]', json.dumps([{"raw": dict.fromkeys(range(1, 17), 1001)}])):
        stance.path.write_text(text)
        assert stance.raw is None, text
    stance.take(LAID)
    assert stance.raw == SHOWN == Stance(stance.path).raw
    with pytest.raises(ValueError, match="16 servos"):
        stance.take(Pose({3: 500}, 0.0, 0.0))


def test_which_pose_is_meant():
    a, b, c = (Pose({**SHOWN, 3: v}, 0.0, t) for v, t in ((300, 0.0), (400, 5.0), (404, 9.0)))
    shown = Shown()
    assert shown.meant(b) is b
    shown.begins(a)  # a gesture
    assert shown.meant(b) is a
    shown.begins(b)  # and one more
    shown.rests(b.raw)
    assert shown.meant(c) is a  # a limp joint may sink a little
    assert shown.meant(Pose({**SHOWN, 3: 420}, 0.0, 9.0)).raw[3] == 420  # that were hands
    assert shown.meant(Pose(b.raw, 0.0, MEANT_S + 1)).raw == b.raw
    shown.begins(None)  # something he was asked for
    assert shown.meant(c) is c


@needs_model
def test_with_a_body_and_weight_he_stands_in_it_and_everything_else_goes_on_from_there():
    (run_dir() / "user").mkdir(parents=True)
    Stance(run_dir() / "user/stance.json").take(LAID)
    with simulated("--world", "soft=0.9") as (_, c):
        until(lambda: c.state()["posture"] == "standing")
        assert c.call("act", move="stand", wait=True, timeout=30)["job"]["state"] == "done" and c.state()["in_stance"]
        until(lambda: not c.state(fresh=True)["torque_on"], 6)
        for move in ("wave", "bow", "turn_left"):
            job = c.call("act", move=move, wait=True, timeout=30)["job"]
            assert job["state"] == "done" and not job["params"]["recoveries"], job
            assert c.state(fresh=True)["in_stance"] == (move != "turn_left")  # the other two flow, there and back
            until(lambda: not c.state(fresh=True)["torque_on"] and not c.state()["busy"], 8)
            assert c.state()["in_stance"] and c.state()["tilt_deg"] < 10
        with bus.subscribe("sim.truth") as truth:
            was = truth.get(2).data["forward_m"]
            bus.publish("sim.push", {"n": 9, "deg": 180})
            until(lambda: c.state()["lying"], 5)
            until(lambda: c.state()["in_stance"] and not c.state(fresh=True)["torque_on"], 30)
            assert c.job()["skill"] == "get_up" and c.job()["state"] == "done"
            while (now := truth.get(2)).t < time.time() - 0.4:
                pass
        really, thinks = now.data, c.state()["tether"]
        assert really["forward_m"] < was - 0.1  # that took him further back than lying down, and he knows it
        assert math.dist((100 * really["forward_m"], 100 * really["left_m"]), (thinks["ahead_cm"], thinks["left_cm"])) < 9
