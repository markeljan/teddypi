"""His legs tell him how far he went (teddyd/legs.py)."""

import contextlib
import itertools
import math
import time

import numpy as np
import pytest
from conftest import needs_model, until
from test_teddyd import simulated

from teddypi.core import bus, settings
from teddypi.core.feed import BodyFeed
from teddypi.core.paths import run_dir
from teddypi.lab.calibration import Calibration
from teddypi.lab.moves import standing
from teddypi.motion.gait import SOLE_BACK, SOLE_DOWN, SOLE_OUT, leg
from teddypi.teddyd.client import TeddydError
from teddypi.teddyd.leash import At
from teddypi.teddyd.legs import PARTS, SERVOS, Legs, ankle, upright

ROUND_S, EACH_S = 0.04, 0.0025  # so long he takes to read all his joints, one after the other
JOINT = dict(zip((5, 4, 3, 2, 13, 12, 11, 10), itertools.product(("left", "right"), PARTS)))
HEIGHT, OUT = 200.0, 48.0


def near(at: At, x: float, y: float, off: float) -> bool:
    return math.hypot(at.x - x, at.y - y) <= off


@pytest.mark.parametrize("side", [1, -1])
def test_where_an_ankle_is_and_which_angles_put_it_there(side):
    for forward, out, height in itertools.product((-30, 0, 25), (40, 60), (180, 205)):
        angles = leg(side, forward, out, height)
        want = forward + SOLE_BACK, side * (out - SOLE_OUT), SOLE_DOWN - height
        assert ankle(side, *(math.radians(angles[part]) for part in PARTS)) == pytest.approx(want, abs=1e-6)


@needs_model
def test_his_ankles_are_where_the_simulator_has_them():
    from teddypi.lab.joints import JOINTS
    from teddypi.lab.physics import SIDS, Physics
    from teddypi.lab.sim import model_path, torso_up

    p, rng = Physics(model_path(), 1), np.random.default_rng(3)
    d = p.mj.MjData(p.model)
    joint = lambda sid: p.model.joint(JOINTS[sid].sim).id  # noqa: E731
    for _ in range(20):
        up = np.array([-1.0, *rng.uniform(-0.3, 0.3, 2)])
        up /= np.linalg.norm(up)
        joints = rng.uniform(-0.5, 0.5, 16)
        p.place(d, joints, torso_up(up))
        p.mj.mj_kinematics(p.model, d)
        for side, hip in ((1, 5), (-1, 13)):
            ahead, left, higher = upright(ankle(side, *(joints[SIDS.index(hip - n)] for n in range(4))), up, 0.0)
            mine = (d.xanchor[joint(5)] + d.xanchor[joint(13)]) * 500 + (left, -ahead, higher)  # he faces -y there
            axis = joint(hip - 4)  # of the joint that rolls his foot
            assert np.linalg.norm(np.cross(mine - 1000 * d.xanchor[axis], d.xaxis[axis])) < 2  # mm


class Walker:
    """Feels what one feels who stands with his right foot a step ahead and then walks at 60 mm a second without a slip,
    each foot in the air half of the time. His joints are read one after the other, and one ankle is `off` degrees."""

    def __init__(self, heading=30.0, off=0.0):
        self.t, self.heading, self.off, self.moving, self.on_round = 0.0, heading, off, False, []
        self.raw, self.raw_t = dict.fromkeys(SERVOS), dict.fromkeys(SERVOS, 0.0)
        self.since, self.silent = None, None  # when he began to walk; a servo that does not answer
        self.legs = Legs(self, lambda raw: {"_".join(JOINT[i]): deg for i, deg in raw.items()})

    def attitude_at(self, t):
        return [-1.0, 0.0, 0.0], self.heading

    def _angle(self, sid: int, t: float) -> float:
        side, part = JOINT[sid]
        steps = 0.0 if self.since is None else 60 * max(0.0, t - self.since) / 40  # so far his hips have gone
        n, share = divmod(steps + (side == "right"), 2)  # 40 mm a step: a foot flies for one of them and stands for one
        flown = min(share, 1.0)
        at = 2 * (n + flown - math.sin(2 * math.pi * flown) / (2 * math.pi)) - (side == "right")
        angles = leg(1 if side == "left" else -1, 40 * (at - steps), OUT, HEIGHT - 10 * math.sin(math.pi * flown))
        return angles[part] + self.off * (sid == 5)

    def rounds(self, seconds: float) -> None:
        for _ in range(round(seconds / ROUND_S)):
            began = self.t
            for n, sid in enumerate(SERVOS):
                t = began + (n + 1) * EACH_S
                if sid != self.silent:
                    self.raw[sid], self.raw_t[sid] = self._angle(sid, t), t
            for fn in self.on_round:
                fn(began)
            self.t += ROUND_S

    def walk(self, seconds: float) -> None:
        self.moving, self.since = True, self.t
        self.rounds(seconds)


@pytest.mark.parametrize("off", [0.0, 1.5])
def test_he_knows_how_far_he_walked(off):
    him = Walker(off=off)
    him.rounds(0.4)
    start = him.legs.at
    him.walk(5.0)
    assert near(him.legs.at.since(start), 0.3, 0.0, 0.015)  # ahead of where he stood, whichever way he faces
    assert near(him.legs.at, 0.3 * math.cos(math.radians(30)), 0.3 * math.sin(math.radians(30)), 0.02)


def test_a_quick_twist_on_both_feet_leaves_him_where_he_is():
    him = Walker(heading=0.0)
    him.rounds(0.4)
    start, him.moving = him.legs.at, True
    for _ in range(12):  # 60 degrees within half a second
        him.heading += 5.0
        him.rounds(ROUND_S)
    assert near(him.legs.at, start.x, start.y, 0.002) and him.legs.at.turned == 60.0


def test_lying_down_or_getting_up_takes_him_nowhere_and_then_he_goes_on():
    him = Walker(heading=0.0)
    him.rounds(0.4)
    him.legs.rising = lambda: True
    him.walk(2.0)
    assert near(him.legs.at, 0.0, 0.0, 0.001) and him.legs.lost_t == 0.0
    him.legs.rising = lambda: False
    him.rounds(2.0)
    assert near(him.legs.at, 0.12, 0.0, 0.015)


@pytest.mark.parametrize("seconds", [2.0 + 0.16 * n for n in range(9)])
def test_cut_off_in_the_middle_of_a_step_he_does_not_take_one_foot_for_the_other(seconds):
    him = Walker(heading=0.0)
    him.rounds(0.4)
    him.walk(seconds)
    him.moving = False  # a newer wish: for a moment nothing plays
    him.rounds(ROUND_S)
    start, him.moving = him.legs.at, True
    him.rounds(2.67)  # two steps with each foot
    assert near(him.legs.at.since(start), 0.16, 0.0, 0.02), him.legs.at.since(start)


def test_turned_round_in_a_fall_he_goes_on_from_the_way_he_faces_now():
    him = Walker(heading=0.0)
    him.rounds(0.4)
    him.legs.rising = lambda: True
    him.heading = 135.0
    him.rounds(1.0)
    him.legs.rising = lambda: False
    start = him.legs.at  # the next move begins as soon as he is up, before his joints have been read once more
    him.walk(2.67)
    assert near(him.legs.at.since(start), 0.16, 0.0, 0.02), him.legs.at.since(start)


def test_when_a_joint_is_silent_he_says_that_he_does_not_know():
    him = Walker()
    him.rounds(0.4)
    assert him.legs.lost_t == 0.0
    him.walk(0.4)
    him.silent = 4
    him.rounds(0.4)
    assert him.legs.lost_t == 0.0
    him.rounds(0.4)
    assert him.legs.lost_t > 1.3


@needs_model
def test_on_a_slippery_floor_he_goes_further_than_usual_and_knows_it():
    went = []
    with simulated("--world", "friction=0.35", "ahead=5") as (_, c), bus.subscribe("sim.truth") as truth:
        c.call("tether", on=False)
        for move in ("walk_forward", "walk_backward"):
            truth.get(1), (was := truth.get(2).data)
            job = c.call("act", move=move, count=5, wait=True, timeout=40)["job"]
            while (now := truth.get(2)).t < job["t_end"] + 0.5:
                pass
            way = math.radians(was["yaw_deg"])
            x, y = (now.data[k] - was[k] for k in ("forward_m", "left_m"))
            really = x * math.cos(way) + y * math.sin(way), y * math.cos(way) - x * math.sin(way)
            assert job["state"] == "done"
            assert math.dist(really, [cm / 100 for cm in job["went_cm"]]) < 0.03, (really, job["went_cm"])
            went.append(really)
    assert went[0][0] > 0.25  # five of his usual steps are 24 cm


@needs_model
@pytest.mark.parametrize("move, most_cm", [("walk_forward", 18), ("walk_fast", 21)])
def test_where_his_cables_end_he_stops_on_both_feet(move, most_cm):
    """Before a move begins he can only guess how far it takes him. His legs count on while he walks."""
    with simulated() as (_, c):
        until(lambda: c.state()["posture"] == "standing")  # he feels his legs
        feed, walk = BodyFeed(), c.call("act", move=move, count=3)["job"]["id"]
        until(lambda: feed.latest().place[0] > 0.05, 10)
        c.call("tether", on=True, max_steps=1)  # laid out where he began this walk, and good for one step
        until(lambda: c.call("job", id=walk)["job"]["state"] != "running", 10)
        job = c.call("job", id=walk)["job"]
        assert job["state"] == "failed" and job["params"]["guard"] == "cables" and "cables" in job["error"], job
        assert 10 < job["went_cm"][0] < most_cm and job["max_tilt_deg"] < 20 and job["params"]["recoveries"] == 0, job
        with pytest.raises(TeddydError, match="too far"):
            c.call("act", move="walk_forward")
        assert c.call("act", move="walk_backward", wait=True, timeout=20)["job"]["state"] == "done"  # home he may


@needs_model
def test_led_round_and_round_he_ends_before_his_cables_wind_around_him():
    """Whoever leads him with a stick (lab/lead.py) sends him on and on. Until 2026-12-31 only how far he went was watched in
    the middle of a move, not how far he had turned."""
    with simulated() as (_, c):
        until(lambda: c.state()["posture"] == "standing")
        c.call("tether", on=True, reset=True)
        turn = c.call("act", move="quick_left")["job"]["id"]
        while (job := c.call("job", id=turn)["job"])["state"] in ("queued", "running"):
            with contextlib.suppress(TeddydError):  # he has not begun yet, or is about to stop
                c.call("steer", count=3, job=turn)
            time.sleep(0.1)
        assert job["state"] == "done" and 90 < job["yaw_deg"] < 140 and job["params"]["recoveries"] == 0, job
        with pytest.raises(TeddydError, match="wind around me. I can turn the other way"):
            c.call("act", move="quick_left", count=2)


@needs_model
@pytest.mark.parametrize("move", ["walk_forward", "quick_left"])
def test_where_his_battery_ends_a_walk_he_stops_on_both_feet(move, monkeypatch):
    """It showed 10.90 V in the middle of a step, and he went limp with one foot in the air (2026-12-29)."""
    with simulated() as (_, c):
        until(lambda: c.state()["posture"] == "standing")
        monkeypatch.setenv("TEDDYPI_USER_DIR", str(run_dir() / "user"))
        walk = c.call("act", move=move, count=5)["job"]["id"]
        time.sleep(1.5)
        assert settings.change("battery limit", 12.0)["ok"]  # the simulated one shows 11.8
        job = until(lambda: (job := c.call("job", id=walk)["job"])["state"] != "running" and job, 5)
        assert job["state"] == "failed" and job["params"]["guard"] == "low_battery" and "battery" in job["error"], job
        assert job["max_tilt_deg"] < 20 and job["params"]["recoveries"] == 0 and c.state(fresh=True)["posture"] == "standing"
        now = c.joints()["raw"]
        stand = {str(i): Calibration().to_pulse(i, deg) for i, deg in standing().items()}
        assert max(abs(now[i] - stand[i]) for i in stand) < 40, now  # his feet side by side, as after any walk
        assert "don't move" in c.call("act", move=move, wait=True)["job"]["error"]
