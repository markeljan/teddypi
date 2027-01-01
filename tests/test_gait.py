"""The steerable walk and the shipped moves, on the corrected body in MuJoCo with only what the IMU can tell them."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from teddypi.core.client import LIKE
from teddypi.motion import body_model, gait, grip
from teddypi.teddyd.legs import PARTS, ankle

FILES = {p: json.loads(p.read_text()) for p in sorted((Path(__file__).parents[1] / "data" / "moves").glob("*.json"))}
STANDING = [p for p, m in FILES.items() if "keyframes" in m and not m.get("limits", {}).get("objective")]
NAMES = [f"{side}_{part}" for side in ("left", "right") for part in
         ("ankle_roll", "ankle_pitch", "knee", "hip_pitch", "hip_roll", "elbow", "shoulder_roll", "shoulder_pitch")]


def _path():
    try:
        import mujoco  # noqa: F401

        from teddypi.lab.sim import model_path

        return model_path() if model_path().is_file() else None
    except (ImportError, FileNotFoundError):
        return None


PATH = _path()
needs_model = pytest.mark.skipif(PATH is None, reason="MuJoCo or the PAB47 model is not installed")


class Body:
    """Teddy on a carpet like his, as the lab simulates him (lab/worlds.py: typical in every way), with a perfect balance
    sensor. LX servos: every command is a straight line from where the joint is to the target."""

    model = None

    def __init__(self, pose):
        import mujoco as mj

        self.mj = mj
        if Body.model is None:
            from teddypi.lab import physics, worlds

            Body.model = physics.Physics(PATH, 1).variant(worlds.variant([typical for typical, _ in worlds.FIELDS.values()]))
        m, self.d = Body.model, mj.MjData(Body.model)
        short = [n.replace("left_", "l_").replace("right_", "r_") for n in NAMES]
        self.q = np.array([m.joint(n).qposadr[0] for n in short])
        self.act = np.array([m.actuator(n).id for n in short])
        self.torso = m.body("torso").id
        mj.mj_resetDataKeyframe(m, self.d, m.key("home").id)
        self.d.qpos[self.q] = self.radians(pose)
        mj.mj_kinematics(m, self.d)
        soles = [m.geom(f"{s}_ankle_roll_sole").id for s in "lr"]
        self.d.qpos[2] += 0.0005 - min(self.d.geom_xpos[g, 2] - m.geom_size[g, 2] for g in soles)
        self.max_tilt = 0.0
        self.move(pose, 0.3)
        self.start = self.where()

    @staticmethod
    def radians(pose):
        return np.radians([pose[n] for n in NAMES])

    def move(self, pose, seconds):
        begin, goal, dt = self.d.qpos[self.q].copy(), self.radians(pose), Body.model.opt.timestep
        steps = max(1, round(seconds / dt))
        for k in range(steps):
            self.d.ctrl[self.act] = begin + (goal - begin) * (k + 1) / steps
            self.mj.mj_step(Body.model, self.d)
            self.max_tilt = max(self.max_tilt, self.tilt())

    def tilt(self):
        return math.degrees(math.acos(min(1.0, self.d.xmat[self.torso, 8])))

    def state(self):
        """What teddyd knows: up and gyro in IMU axes (x down, y right, z backward), and the heading."""
        up = self.d.xmat[self.torso].reshape(3, 3)[2]  # torso axes: x left, y back, z up
        spin = np.degrees(self.d.qvel[3:6])
        return {"up": (-up[2], -up[0], up[1]), "gyro": (-spin[2], -spin[0], spin[1]), "heading": self.where()[2]}

    def where(self):
        """Forward, left (mm) and heading (degrees)."""
        r, p = self.d.xmat[self.torso].reshape(3, 3), self.d.subtree_com[self.torso]
        return np.array([-1000 * p[1], 1000 * p[0], math.degrees(math.atan2(r[1, 0], r[0, 0]))])

    def walk(self, walk, seconds, imu=True, during=lambda t: None):
        self.move(walk.start(self.state() if imu else None), 0.3)
        for k in range(round(seconds / gait.FRAME_S)):
            during(k * gait.FRAME_S)
            self.move(walk.step(self.state() if imu else None, gait.FRAME_S), gait.FRAME_S)
            if walk.done:
                break
        return self.where() - self.start


# ---- geometry -------------------------------------------------------------------------------------------------------


@needs_model
@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("forward,out,height", [(-9, 46, 206), (30, 40, 190), (-25, 60, 195)])
def test_the_leg_puts_the_foot_where_it_is_told(side, forward, out, height):
    name = "left" if side == 1 else "right"
    body = Body(gait.stand())
    body.d.qpos[:7], body.d.qpos[7:] = (0, 0, 0, 1, 0, 0, 0), 0  # nothing in him gives way
    body.d.qpos[body.q] = body.radians(gait.stand() | {f"{name}_{k}": v for k, v in
                                                       gait.leg(side, forward, out, height).items()})
    body.mj.mj_kinematics(Body.model, body.d)
    sole = Body.model.geom(f"{name[0]}_ankle_roll_sole").id
    hip = body.d.xanchor[Body.model.joint(f"{name[0]}_hip_roll").id]
    x, y, z = 1000 * body.d.geom_xpos[sole]
    assert (-y, side * x, 1000 * hip[2] - z) == pytest.approx((forward, out, height), abs=0.8)
    assert body.d.geom_xmat[sole].reshape(3, 3)[2, 2] == pytest.approx(1, abs=1e-4)  # flat


def test_every_walk_starts_and_ends_in_the_stand():
    walk = gait.Walk(forward=60, side=10)
    assert walk.start() == pytest.approx(gait.stand())
    for _ in range(40):
        pose = walk.step(None, gait.FRAME_S)
    assert pose != pytest.approx(gait.stand(), abs=1)
    walk.finish()
    for _ in range(50):  # the step he is in, one that puts the feet side by side, and he rocks to a halt
        if not walk.done:
            pose = walk.step(None, gait.FRAME_S)
    assert walk.done and pose == pytest.approx(gait.stand())


def test_he_shifts_his_weight_before_he_lifts_a_foot():
    """On his first walk over the real carpet the right foot came up while his weight was still 5 cm beside the left one."""
    walk = gait.Walk(forward=50)
    poses = [walk.start()] + [walk.step(None, gait.FRAME_S) for _ in range(40)]
    right, left, foot = (np.array([p[k] for p in poses]) for k in ("right_knee", "left_knee", "right_ankle_roll"))
    lifts = int(np.argmax(abs(right) - abs(left) > 10))  # both knees bend while he sways, this one more to come up
    assert 0.6 < lifts * gait.FRAME_S < 1.6
    over_right = foot[:lifts + 1] - foot[0]  # with both feet flat the ankles tell where his body is
    assert over_right.max() > 3 and over_right[-1] < -5  # first over the right foot, then all the way over the left one


def ahead(pose):
    """mm that his left foot is ahead of the right one"""
    left, right = (ankle(side, *(math.radians(pose[f"{name}_{part}"]) for part in PARTS))[0]
                   for name, side in (("left", 1), ("right", -1)))
    return left - right


@pytest.mark.parametrize("speed", [50, -37])
def test_his_arms_swing_against_his_legs(speed):
    walk = gait.Walk(forward=speed)
    poses = [walk.step(None, gait.FRAME_S) for _ in range(120)][50:]
    feet = [ahead(p) for p in poses]
    arms = [p["right_shoulder_pitch"] - p["left_shoulder_pitch"] for p in poses]  # + = the left arm is ahead
    assert min(np.ptp(feet), np.ptp(arms)) > 40 and np.corrcoef(feet, arms)[0, 1] < -0.8


def test_every_pose_is_inside_the_joint_ranges():
    for want in ((90, 40, 0), (-90, -40, 0), (0, 0, 40), (0, 0, -40), (90, 0, -40)):
        walk = gait.Walk(*want)
        for k in range(80):
            pose = walk.step({"up": (-1, 0.3, 0.3 * (-1) ** k), "gyro": (0, 200, -200)}, gait.FRAME_S)
            for name, value in pose.items():
                lo, hi = body_model.range_deg(name.replace("left_", "l_").replace("right_", "r_"))
                assert lo <= value <= hi, name


# ---- walking --------------------------------------------------------------------------------------------------------


@needs_model
@pytest.mark.parametrize("want,least", [((60, 0), (110, 0)), ((-45, 0), (-20, 0)), ((0, 25), (0, 50)),
                                        ((0, -25), (0, -50))])
def test_he_walks_where_he_is_told(want, least):
    """The model's servos are soft; with stiffer ones (docs/MOVES.md) he gets closer to the speed asked for."""
    body = Body(gait.stand())
    moved = body.walk(gait.Walk(*want), 4.5)
    for got, need in zip(moved, least):
        assert got * np.sign(need) >= abs(need)
    assert body.max_tilt < 15 and abs(moved[2]) < 12


@needs_model
@pytest.mark.parametrize("heading", [45, -45])
def test_he_turns_to_a_heading_and_stops(heading):
    body = Body(gait.stand())
    walk = gait.Walk(heading=heading)
    moved = body.walk(walk, 22.0)
    body.move(gait.stand(), 0.5)
    assert walk.done and moved[2] == pytest.approx(heading, abs=10)
    assert np.hypot(*moved[:2]) < 120 and body.max_tilt < 15


@needs_model
def test_he_walks_without_an_imu_too():
    body = Body(gait.stand())
    assert body.walk(gait.Walk(60), 3.0, imu=False)[0] > 80 and body.max_tilt < 15


@needs_model
@pytest.mark.parametrize("name", [p.stem for p, m in FILES.items() if "gait" in m])
def test_everyday_walks_by_name(name):
    body = Body(gait.stand())
    walk = gait.made(next(m for p, m in FILES.items() if p.stem == name), 5)
    forward, left, turned = body.walk(walk, 34.0)
    assert walk.done and body.max_tilt < 15 + walk.walking.bent
    if name in ("step_in_place", "brace"):
        assert np.hypot(forward, left) < 60 and abs(turned) < 15
    else:  # backward is slow in this model, its servos are soft
        got = {"walk": forward, "step": left, "turn": turned, "quick": turned}[name.split("_")[0]]
        assert got * (-1 if name.endswith(("backward", "right")) else 1) > 5


def test_a_walk_may_have_numbers_of_its_own():
    """So he can try another way to walk, and keep it, without a new line of code."""
    own = gait.made({"gait": "turn_left", "numbers": {"lift": 25, "period": 1.1}}, 2)
    assert (own.spinning.lift, own.spinning.period, own.heading) == (25, 1.1, 30)
    assert own.spinning.tuned(lift=gait.SPIN.lift, period=gait.SPIN.period) == gait.SPIN and own.walking == gait.WALK
    longer = {name: gait.made({"gait": name, "numbers": {"stride": 1.4}}, 2).want for name in ("walk_forward", "step_right")}
    assert longer == {"walk_forward": pytest.approx([70, 0, 0]), "step_right": pytest.approx([0, -29.4, 0])}
    slow = gait.made({"gait": "walk_forward", "numbers": {"period": 1.3}}, 4)
    assert slow.seconds == pytest.approx(4 * 1.3) and slow.spinning == gait.SPIN  # as many steps as before, slower ones
    for name in gait.MOVES:
        assert vars(gait.made({"gait": name}, 3)) == vars(gait.MOVES[name](3))
    for wrong in ({"lfit": 25}, {"lift": "high"}, {"lift": True}, {"tuned": 1.0}):
        with pytest.raises(ValueError, match=f"no {next(iter(wrong))}"):
            gait.made({"gait": "turn_left", "numbers": wrong})
    with pytest.raises(ValueError, match="no such walk: moonwalk"):
        gait.made({"gait": "moonwalk"})


def test_he_holds_his_arms_as_the_file_says():
    """Both out ahead while he walks, and down again with the last step."""
    row = {"gait": "walk_forward", "numbers": {"arms": 0, "arms_out": 0}, "arms": {"left_shoulder_pitch": -80, "left_elbow": 12}}
    walk, usual, high = gait.made(row, 2), gait.stand(), []
    assert walk.start() == pytest.approx(usual)
    while not walk.done:
        pose = walk.step(None, gait.FRAME_S)
        high.append(pose["left_shoulder_pitch"])
        assert {j: v for j, v in pose.items() if "shoulder" in j or "elbow" in j} == pytest.approx(
            {j: v for j, v in usual.items() if "shoulder" in j or "elbow" in j} | {
                "left_shoulder_pitch": high[-1], "left_elbow": 12 + 20 * (high[-1] + 80) / -84}), high[-1]
    assert min(high) == pytest.approx(-80) and max(abs(a - b) for a, b in zip(high, high[1:])) / gait.FRAME_S < 250
    assert pose == pytest.approx(usual)
    for wrong, why in (({"tail": 3}, "no tail"), ({"left_knee": 3}, "no left_knee"), ({"left_elbow": "up"}, "no left_elbow")):
        with pytest.raises(ValueError, match=why):
            gait.made({"gait": "walk_forward", "arms": wrong})
    with pytest.raises(ValueError, match="needs his arms"):
        gait.made({"gait": "quick_left", "arms": {"left_elbow": 12}})


def test_he_leans_over_the_foot_that_carries_him_and_keeps_his_soles_flat():
    """Like a penguin, and with a minus like a model. His torso leans, and his feet stay where they were to be."""
    plain, waddles = (gait.made({"gait": "walk_forward", "numbers": {"waddle": w, "hip_out": 0}}, 3) for w in (0, 8))
    plain.start(), waddles.start()
    leans = []
    while not plain.done:
        a, b = plain.step(None, gait.FRAME_S), waddles.step(None, gait.FRAME_S)
        lean = a["left_hip_roll"] - b["left_hip_roll"]
        assert a["right_hip_roll"] - b["right_hip_roll"] == pytest.approx(lean, abs=1.2)
        assert [a[j] - b[j] for j in ("left_ankle_roll", "right_ankle_roll")] == pytest.approx([0, 0], abs=1.2)
        down = [sum(x[f"{side}_{j}"] for j in ("ankle_pitch", "knee", "hip_pitch")) for x in (a, b) for side in ("left", "right")]
        assert down == pytest.approx([down[0]] * 4, abs=0.1)
        leans.append((lean, math.sin(2 * math.pi * waddles.phase)))
    assert max(x for x, _ in leans) == pytest.approx(8, abs=1) and min(x for x, _ in leans) == pytest.approx(-8, abs=1)
    assert all(x * over > 0 for x, over in leans if abs(x) > 4)  # to the left while the left foot carries him


@needs_model
def test_bent_on_purpose_he_does_not_hold_against_it():
    body = Body(gait.stand())
    walk, lean = gait.made({"gait": "walk_forward", "numbers": {"bent": 9, "ahead": 10}}, 4), []
    forward, _, _ = body.walk(walk, 20, during=lambda t: lean.append((walk.size, math.degrees(math.asin(body.state()["up"][2])))))
    assert walk.done and forward > 60
    assert np.mean([deg for size, deg in lean if size > 0.99]) == pytest.approx(9, abs=3) and abs(lean[0][1]) < 3


@pytest.mark.parametrize("name, side", [("turn_left", 1), ("turn_right", -1)])
def test_he_stops_turning_when_his_feet_take_him_the_other_way(name, side):
    """His lifted foot scraped over the carpet and dragged him 36 degrees back, and he went on for 8 s (2026-12-28)."""
    walk, state, turned = gait.MOVES[name](1), {"up": (-1, 0, 0), "gyro": (0, 0, 0)}, 0.0
    walk.start(state | {"heading": 0.0})
    while not walk.done and walk.time < 20:
        turned -= side * 4.5 * walk.steps * gait.FRAME_S
        walk.step(state | {"heading": turned}, gait.FRAME_S)
    assert walk.done and not walk._arrived and gait.WRONG_DEG < abs(turned) < 2 * gait.WRONG_DEG


@needs_model
@pytest.mark.parametrize("heading", [90, -90])
def test_a_quick_turn_is_twice_as_quick(heading):
    """Twelve seconds for a quarter turn were too slow."""
    took = []
    for walk in (gait.Walk(heading=heading), gait.Pivot(heading)):
        body = Body(gait.stand())
        moved = body.walk(walk, 40.0)
        took.append(walk.time)
        body.move(gait.stand(), 0.5)
        assert walk.done and moved[2] == pytest.approx(heading, abs=12) and body.max_tilt < 18
    assert took[1] < took[0] / 2


def _twisting(walk, share, leans=lambda time: 0.0, told=lambda turned: None):
    """A quick turn on a carpet that gives him this share of what his feet do. `leans`: how far forward, by the time. `told`
    is called all the way, with how far he has turned."""
    foot = lambda pose: math.sin(math.radians(pose["left_hip_pitch"] - pose["right_hip_pitch"]))  # noqa: E731

    def state(turned):
        lean = math.radians(leans(walk.time))
        return {"up": (-math.cos(lean), 0, math.sin(lean)), "gyro": (0, 0, 0), "heading": turned}
    turned, pose = 0.0, walk.start(state(0.0))
    while not walk.done and walk.time < 60:
        last, down = foot(pose), not walk.steps
        told(turned)
        pose = walk.step(state(turned), gait.FRAME_S)
        turned -= share * 60 * (foot(pose) - last) * (down and not walk.steps)
    return turned


def test_a_quick_turn_goes_by_what_he_feels():
    well, badly = gait.Pivot(90), gait.Pivot(90)
    far, short = _twisting(well, 0.8), _twisting(badly, 0.4)
    assert well.done and badly.done and far == pytest.approx(90, abs=15) and far > short > 45
    assert well.rounds < badly.rounds <= math.ceil(90 / 2 / gait.TWISTS.most) + gait.MORE_ROUNDS
    assert well.pose() == pytest.approx(gait.stand(), abs=0.5)


@pytest.mark.parametrize("tips", [-5, 0, 5])
def test_a_quick_turn_stays_on_the_spot(tips):
    """Each step of it carries him. To whichever side he tips a little, or thinks that he does, they come by turns: on his real
    carpet a quarter turn had taken him 12 cm away. Tipping far he steps to that side, so that the step catches him."""
    walk, falls = gait.Pivot(150), gait.Pivot(60)
    _twisting(walk, 0.8, lambda time: tips), _twisting(falls, 0.8, lambda time: 2.4 * tips)
    assert len(walk.ways) > 3 and walk.ways == [(-1) ** (n + 1) for n in range(len(walk.ways))]
    assert not tips or len(falls.ways) > 1 and set(falls.ways) == {math.copysign(1, tips)}


def test_a_quick_turn_begins_gently():
    """Out of the stand he sinks into his knees, and that tips him back. So his feet go less far apart in the first twist, and his
    ankles put right only half of what he leans by his own feeling: no more of it is true."""
    def first(deg, lean):
        walk, ankle = gait.Pivot(deg), []
        _twisting(walk, 0.8, lambda time: lean, lambda turned: ankle.append((walk.clock, walk.pose()["left_ankle_pitch"])))
        return walk, [angle for t, angle in ankle if t < 0.3][-1]

    for deg, rounds in ((30, 2), (45, 2), (60, 3), (90, 3), (180, 6)):
        (walk, upright), (_, leans) = first(deg, gait.TWISTS.level), first(deg, gait.TWISTS.level + 6)
        assert len(walk.ways) == rounds and walk.apart[0] < 9 and 2.5 < leans - upright < 4.5, (deg, walk.ways, walk.apart)
        assert deg < 90 or max(walk.apart) > 1.9 * walk.apart[0]


def test_a_quick_turn_balances_until_he_stands():
    """He stopped that as he came up, and tipped over backward in the last half second."""
    walk, answers = gait.Pivot(-60), []

    def told(turned):
        calm, walk.dpitch = walk.pose(), -40.0  # so quickly he tips back
        tips, walk.dpitch = walk.pose(), 0.0
        answers.append((walk.clock - walk._begins(1), tips["right_ankle_pitch"] - calm["right_ankle_pitch"]))

    _twisting(walk, 0.8, told=told)
    stands = answers[-1][0] + gait.FRAME_S
    assert walk.done and walk.pose() == pytest.approx(gait.stand(), abs=0.5) and abs(answers[-1][1]) < 0.3
    whole = [answer for t, answer in answers if 0 < t < stands - gait.HOLDS_S - gait.FRAME_S]
    assert len(whole) > 20 and min(whole) == pytest.approx(max(whole)) and max(whole) < -1


def test_a_quick_turn_ends_early():
    """When his feet take him the other way, and when the cables say so. His feet are side by side then."""
    wrong, told = gait.Pivot(150), gait.Pivot(150)
    assert _twisting(wrong, -0.5) < 0 and wrong.done and wrong.rounds == 2  # the first twist is too small to tell
    told.start(None)
    for _ in range(round((told.twists.first_s + told.twists.shift_s) / gait.FRAME_S)):
        told.step(None, gait.FRAME_S)
    told.finish()
    while not told.done:
        told.step(None, gait.FRAME_S)
    assert told.rounds == 1 and told.time < 4 and told.pose() == pytest.approx(gait.stand(), abs=0.5)


@pytest.mark.parametrize("share", [0.05, 0.5, 0.85])
def test_told_that_it_is_enough_he_turns_no_further_than_this_twist(share):
    """After it he only brings his feet together again. That had taken him up to 18 degrees further."""
    walk, had = gait.Pivot(180), []
    t = walk.twists

    def told(turned):
        n, since = walk._round()
        if not had and n == 1 and since > t.round_s + share * t.twist_s:
            had.append(turned)
            walk.finish()

    further = _twisting(walk, 0.8, told=told) - had[0]
    assert walk.done and walk.pose() == pytest.approx(gait.stand(), abs=0.5) and further < (1 - share) * 2 * t.most + 5


def test_a_quick_turn_goes_on_for_as_long_as_somebody_says():
    """Whoever leads him says a few times a second how much further. No joint of his jumps for that."""
    def jumps(walk, told=lambda turned: None):
        poses = []
        far = _twisting(walk, 0.8, told=lambda turned: (told(turned), poses.append(walk.pose())))
        assert walk.done and walk.pose() == pytest.approx(gait.stand(), abs=0.5)
        return far, max(abs(b[j] - a[j]) for a, b in zip(poses, poses[1:]) for j in a)

    usual, led = jumps(gait.Pivot(90)), gait.Pivot(15)
    far, most = jumps(led, lambda turned: led.steer(heading=turned + 45) if led.time < 6 else led.finish())
    assert far > 120 and most < 1.2 * usual[1]
    for deg, to in ((-150, -40), (150, 40), (60, -60)):  # less far, and the other way round he only ends
        other = gait.Pivot(deg)
        far, most = jumps(other, lambda turned: other.steer(heading=to) if 1.0 < other.time < 1.1 else None)
        assert 15 < math.copysign(1, deg) * far < 75 and most < 1.2 * usual[1], (deg, to, far, most)


def test_in_the_last_twist_of_a_quick_turn_it_is_too_late():
    walk, ends = gait.Pivot(30), []

    def told(turned):
        if walk.ending:
            ends.append(walk.rounds)
            walk.steer(heading=180)
    assert _twisting(walk, 0.8, told=told) < 60 and set(ends) == {2}


def test_he_lifts_no_foot_while_he_rocks():
    still, rocks = gait.Pivot(45), gait.Pivot(45)
    _twisting(still, 0.8), _twisting(rocks, 0.8, lambda t: 15 if 0.3 < t < 0.7 else 0)
    assert 0.1 < rocks.time - rocks.clock < 2 * gait.WAIT_S + 0.1 and still.time == pytest.approx(still.clock)


@needs_model
def test_walking_fast_is_twice_as_quick():
    speeds = []
    for name in ("walk_forward", "walk_fast"):
        body, walk = Body(gait.stand()), gait.MOVES[name](5)
        speeds.append(body.walk(walk, 32.0)[0] / walk.time)
        assert abs(body.where()[2]) < 15
    assert speeds[1] > 1.6 * speeds[0]


@pytest.mark.parametrize("starts, stops, rises", [(1, 1, 0), (5, 4, 2)])
def test_he_speeds_up_and_slows_down_over_so_many_steps(starts, stops, rises):
    """The faster a walk is, the more often it throws him to be at full speed within one step, or to stop within one."""
    walk = gait.made({"gait": "walk_fast", "numbers": {"starts": starts, "stops": stops, "rises": rises, "rock": 1}}, 4)
    walk.start()
    speeds, most = [], walk.want[0]
    while not walk.done:
        walk.step(None, gait.FRAME_S)
        speeds.append((walk.phase, walk.now[0]))
    full = [phase for phase, speed in speeds if speed > 0.99 * most]
    slowed = next(phase for phase, speed in speeds if phase > full[-1] and speed < 0.01 * most)
    assert full[0] == pytest.approx(starts / 2, abs=0.15) and slowed - full[-1] == pytest.approx(stops / 2, abs=0.25)
    assert walk.last % 0.5 == 0 and slowed < walk.last + 0.2  # his feet are side by side when he stands
    assert walk.phase - walk.last == pytest.approx(rises or 1, abs=0.1) and walk.pose() == pytest.approx(gait.stand())


def test_he_steps_into_a_firm_stance_and_back():
    """One foot well ahead of the other, both further apart and his knees bent, and never a jerk on the way there."""
    walk, steady = gait.Firm(seconds=4.0), {"up": (-1, 0, 0), "gyro": (0, 0, 0), "heading": 0.0}
    poses, parts = [walk.start(steady)], ["out"]
    while not walk.done:
        poses.append(walk.step(steady, gait.FRAME_S))
        parts.append(walk.part)
    firm = poses[parts.index("stand") + round(2.0 / gait.FRAME_S)]
    assert parts == sorted(parts, key=["out", "stand", "back"].index) and parts.count("stand") == round(4.0 / gait.FRAME_S)
    assert ahead(firm) == pytest.approx(-80, abs=1) and poses[-1] == pytest.approx(gait.stand())
    for name, side in (("left", 1), ("right", -1)):
        x, out, down = ankle(side, *(math.radians(firm[f"{name}_{part}"]) for part in PARTS))
        stood = ankle(side, *(math.radians(gait.stand()[f"{name}_{part}"]) for part in PARTS))
        assert abs(out) - abs(stood[1]) == pytest.approx(22, abs=1) and abs(stood[2]) - abs(down) == pytest.approx(45, abs=1)
    assert max(abs(b[k] - a[k]) for a, b in zip(poses, poses[1:]) for k in a) < 360 * gait.FRAME_S


@pytest.mark.parametrize("foot, first, back", [(-1, "right", "left"), (1, "left", "right")])
def test_his_first_step_goes_ahead_on_the_way_into_a_firm_stance_and_out_of_it(foot, first, back):
    walk, steady, lifted = gait.Firm(foot=foot), {"up": (-1, 0, 0), "gyro": (0, 0, 0), "heading": 0.0}, {}
    walk.start(steady)
    while not walk.done:
        was = {side: x for side, (x, _) in walk.placed.items()}
        walk.step(steady, gait.FRAME_S)
        for side, (x, _) in walk.placed.items():
            if x != was[side]:
                lifted.setdefault(walk.part, ({1: "left", -1: "right"}[side], x > was[side]))
    assert lifted == {"out": (first, True), "back": (back, True)}


def test_he_faces_the_same_way_after_a_firm_stance():
    """His feet turn him to the left when they come together: he turns back before he stands."""
    walk, state, turned = gait.Firm(seconds=3.0), {"up": (-1, 0, 0), "gyro": (0, 0, 0)}, 0.0
    walk.start(state | {"heading": 0.0})
    while not walk.done and walk.time < 30:
        if walk.part == "back" and walk.steps:
            turned += (20.0 * any(map(any, walk.placed.values())) + 1.5 * walk.now[2]) * gait.FRAME_S
        pose = walk.step(state | {"heading": turned}, gait.FRAME_S)
    assert walk.done and abs(turned) < gait.TURN_AGAIN and pose == pytest.approx(gait.stand())


def test_he_comes_out_of_a_firm_stance_without_his_sensor_too():
    walk = gait.Firm(seconds=1.0)
    walk.start()
    while not walk.done and walk.time < 30:
        pose = walk.step(None, gait.FRAME_S)
    assert walk.done and walk.part == "back" and pose == pytest.approx(gait.stand())


def test_a_foot_comes_down_further_ahead_when_he_tips_forward():
    def lands(lean):
        walk = gait.Walk(forward=60, seconds=9, gait=gait.QUICK)
        state = {"up": (-math.cos(math.radians(lean)), 0, math.sin(math.radians(lean))), "gyro": (0, 0, 0), "heading": 0.0}
        walk.start(state | {"up": (-1, 0, 0)})
        for _ in range(60):
            walk.step(state, gait.FRAME_S)
        return walk.caught[1]
    assert lands(6) > lands(1) + 2 and lands(-6) < lands(1) - 2


@needs_model
@pytest.mark.parametrize("slope", [4, -4])
@pytest.mark.parametrize("want", [(-45, 0), (0, 25), (60, 0)])
def test_he_levels_himself_on_a_sloping_floor(want, slope):
    """Degrees, + = the floor rises in front of him, so he hangs back."""
    body = Body(gait.stand())
    g = 9.81 * np.array([0, math.sin(math.radians(slope)), -math.cos(math.radians(slope))])
    Body.model.opt.gravity[:] = g
    try:
        body.move(gait.stand(), 0.5)
        up = -g / 9.81
        body.state = lambda r=Body.state, b=body: r(b) | {"up": tuple(
            np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]]) @ (b.d.xmat[b.torso].reshape(3, 3).T @ up))}
        walk = gait.Walk(*want, seconds=4)
        body.walk(walk, 9.0)
        assert walk.done and body.max_tilt < 15
        assert walk.off_level * slope < 0  # rising floor: toes up, that is, the ankles lean him forward
    finally:
        Body.model.opt.gravity[:] = (0, 0, -9.81)


@pytest.mark.parametrize("lean", [2.0, -2.0, 30.0])
def test_he_moves_over_when_he_leans_to_one_side(lean):
    """Degrees to the left, all the time. A foot that carries too much never comes free of a carpet."""
    walk, up = gait.Walk(turn=15), (-math.cos(math.radians(lean)), math.sin(math.radians(lean)), 0.0)

    def after(seconds, up):
        for _ in range(round(seconds / gait.FRAME_S)):
            walk.step({"up": up, "gyro": (0, 0, 0)}, gait.FRAME_S)
        return walk.off_side

    over = pytest.approx(gait._clip(gait.SPIN.side_level * lean, gait.SIDE_MAX), abs=0.2)
    assert after(1, up) == over
    assert after(20, up) == over  # it does not add up: what looks like a lean may be a sensor that sits crooked
    assert after(10, (-1, 0, 0)) == pytest.approx(0, abs=0.2)


def test_the_ankles_forget_a_slope_that_he_has_turned_away_from():
    """Before the first step he stood on a slope. A quarter of a turn later it no longer tips him forward."""
    walk = gait.Walk(turn=15)

    def after(seconds, forward_deg):
        up = (-math.cos(math.radians(forward_deg)), 0.0, math.sin(math.radians(forward_deg)))
        for _ in range(round(seconds / gait.FRAME_S)):
            walk.step({"up": up, "gyro": (0, 0, 0)}, gait.FRAME_S)
        return walk.off_level

    assert after(gait.STILL_S + gait.FRAME_S, -3) == pytest.approx(-3 - gait.SPIN.level, abs=0.5)
    assert after(4, gait.SPIN.level_at + 4) > -1  # he leans further forward than he does in a turn


def test_a_turn_to_the_left_is_the_mirror_image_of_one_to_the_right():
    """He begins with the foot on the side he turns to. Begun with the other one, turning carried him back."""
    def turning(heading):
        walk, state = gait.Walk(heading=heading), {"up": (-1, 0, 0), "gyro": (0, 0, 0), "heading": 0.0}
        return [walk.start(state)] + [walk.step(state, gait.FRAME_S) for _ in range(round(15 / gait.FRAME_S))]

    def mirrored(pose):
        other = {"left": "right", "right": "left"}
        return {f"{other[side]}_{joint}": deg if joint.endswith("pitch") or joint == "knee" else -deg
                for name, deg in pose.items() for side, joint in [name.split("_", 1)]}

    to_the_left, to_the_right = turning(30), turning(-30)
    assert min(p["left_hip_pitch"] for p in to_the_left) < to_the_left[0]["left_hip_pitch"] - 10  # he does step
    for left, right in zip(to_the_left, to_the_right, strict=True):  # corrections at the end included
        assert mirrored(left) == pytest.approx(right)


def turn(walk, faces, seconds=30):
    """The walk, told that he faces `faces(time)`, until it is done."""
    while not walk.done and walk.time < seconds:
        walk.step({"heading": faces(walk.time)}, gait.FRAME_S)
    return walk


def test_a_turn_that_does_not_get_on_ends_soon():
    """On a slippery floor he once turned for 27 s and only slid downhill."""
    stuck = turn(gait.Walk(heading=60), lambda t: 0.0)
    assert stuck.done and gait.STUCK_S < stuck.time < gait.STUCK_S + 3
    swings = turn(gait.Walk(heading=60), lambda t: 6 * np.sin(8 * t))  # his feet twist in the pile and spring back
    assert swings.done and swings.time < gait.STUCK_S + 5
    slow = turn(gait.Walk(heading=60), lambda t: 3 * t)  # a slow carpet: he gets on, so he goes on
    assert slow.done and slow.turned == pytest.approx(60, abs=gait.TURN_AGAIN)


def test_he_turns_before_his_weight_moves_over():
    """A foot that carries weight only twists in the pile, and springs back as soon as the other one comes up. So his feet
    slide past each other when one has just come down, and are done with it when that one has to carry him."""
    walk = gait.Walk(turn=10)
    for _ in range(80):
        walk.step(None, gait.FRAME_S)
    g = walk.gait
    both, lands = 0.5 - g.swing, 0.25 - (1 - g.swing) / 2  # the phase in which the left foot comes down

    def apart(share):
        """The same after this share of the time on both feet"""
        walk.phase = 9 + lands + share * both
        return ahead(walk.pose())

    assert g.turn_by < 0.6 and apart(0.01) < apart(g.turn_by) - 10  # to the left: this foot goes forward
    assert apart(g.turn_by) == pytest.approx(apart(0.99), abs=0.5)


def test_his_feet_slide_further_while_he_does_not_get_on():
    grips = turn(gait.Walk(heading=90), lambda t: 0.0, seconds=gait.STUCK_S)
    assert grips.further == gait.FURTHER
    slides = turn(gait.Walk(heading=90), lambda t: 2 * gait.ENOUGH * gait.SPIN.max_turn * t, seconds=3)
    assert slides.further == 1.0 and slides.steps


def test_he_holds_his_direction_with_the_soles_that_carry_him():
    """Ahead and back he tips them to one side, and goes on as fast as before. To the side his feet slide, and he slows."""
    def off_course(deg, **how):
        """After 5 s, off by so much, and the joints of the leg in the middle of its step, beside those of who is not."""
        walks = [gait.Walk(**how, seconds=9) for _ in range(2)]
        for walk, faces in zip(walks, (deg, 0.0)):
            turn(walk, lambda t: faces * min(1.0, t), seconds=5)
            walk.phase = 9.25  # the left one stands
        off, straight = walks
        assert off.phase == straight.phase
        poses = off.pose(), straight.pose()
        return off, straight, {k: round(v - poses[1][k], 1) for k, v in poses[0].items() if abs(v - poses[1][k]) > 0.05}

    most = gait.WALK.edge
    off, straight, tips = off_course(-40.0, forward=50)  # he faces 40 degrees to the right
    assert tips == {"left_ankle_roll": -most} and off.edge == most and straight.edge == 0
    assert off.now == straight.now == [pytest.approx(50 - gait.WALK.creep), 0, 0]
    assert off_course(40.0, forward=50)[2] == {"left_ankle_roll": most} == off_course(-40.0, forward=-37)[2]
    off, straight, tips = off_course(-40.0, side=21)
    assert off.edge == 0 and off.now[2] == pytest.approx(gait.STRAIGHT_DPS) and straight.now[1] == pytest.approx(21)
    assert off.now[1] == pytest.approx(21 * (1 - gait.STRAIGHT_SLOWS))


def test_he_tips_his_soles_no_longer_than_he_has_to():
    walk = gait.Walk(forward=50, seconds=30)
    faces = 0.0
    for _ in range(500):  # something turns him to the right all the time, and his soles turn him by 2.5 for every degree
        walk.step({"heading": faces}, gait.FRAME_S)
        faces += (2.5 * walk.edge * (walk.size == 1) - 4.0) * gait.FRAME_S
    assert abs(faces) < 1 and walk.edge == pytest.approx(4.0 / 2.5, abs=0.1)
    walk.steer(forward=0.0)
    walk.step({"heading": faces}, gait.FRAME_S)
    assert walk.edge == 0


def test_a_new_heading_gives_him_new_time():
    walk = gait.Walk(heading=20)
    turn(walk, lambda t: 0.0, seconds=gait.STUCK_S - 0.5)
    walk.steer(heading=-90)
    turn(walk, lambda t: 0.0, seconds=2 * gait.STUCK_S - 1)
    assert not walk.ending
    assert turn(walk, lambda t: 0.0).done


@pytest.mark.parametrize("off, again", [(gait.TURN_AGAIN - 1, False), (gait.TURN_AGAIN + 1, True)])
def test_he_corrects_only_what_is_worth_it(off, again):
    """He gets there, and while he puts his feet together the pile turns him back by `off` degrees."""
    walk = gait.Walk(heading=45)
    turn(walk, lambda t: min(45.0, 12 * t) - off * walk.ending)
    assert walk.done and walk._arrived and (walk._tries < gait.TURN_TRIES) == again


def test_heading_wraps_around():
    walk = gait.Walk(heading=20)
    for heading in (175, -178, -170):  # 15 degrees to the left through 180
        walk.step({"heading": heading}, gait.FRAME_S)
    assert walk.turned == pytest.approx(15)


def test_steering_and_time():
    walk = gait.Walk(forward=500, seconds=1.0)
    assert walk.want[0] == gait.WALK.max_forward
    walk.steer(turn=-8)
    assert walk.heading is None and walk.want == [gait.WALK.max_forward, 0, -8]
    for _ in range(90):  # a second of steps, one more to end, and swaying before and after them
        walk.step(None, gait.FRAME_S)
    assert walk.done


# ---- moves ----------------------------------------------------------------------------------------------------------


def test_every_walk_has_its_file():
    assert {m["gait"] for m in FILES.values() if "gait" in m} == set(gait.MOVES)
    assert {m["hands"] for m in FILES.values() if "hands" in m} == set(grip.MOVES)
    like = {p.stem for p, m in FILES.items() if m.get("gait") == "walk_forward" and p.stem != "walk_forward"}
    says = [m["description"] for p, m in FILES.items() if p.stem in LIKE]
    assert like == {*LIKE} and all("like" in text or "as if" in text for text in says)
    assert all(p.stem in (m.get("gait"), m.get("hands"), m.get("name"), *LIKE) and m["description"] for p, m in FILES.items())


@pytest.mark.parametrize("name", ["get_up_front", "get_up_back"])
def test_he_can_get_up_with_his_arms_anywhere(name):
    """He may fall while he waves: the first step then waits until every joint can be there."""
    from teddypi.lab import calibration, moves

    move, cal = next(m for p, m in FILES.items() if p.stem == name), calibration.Calibration()
    up = gait.stand() | {"left_shoulder_pitch": -158, "right_shoulder_pitch": -158,
                         "left_elbow": 100, "right_elbow": -100}
    slow, usual = (moves.compile_move(move, cal, dict(zip(range(1, 17), (pose[n] for n in NAMES))))
                   for pose in (up, gait.stand()))
    assert not slow["errors"] and not usual["errors"]
    first, second = (sum(f["ms"] for f in c["frames_deg"]) for c in (slow, usual))
    assert 100 < first - second < 900 and usual["frames_deg"][0]["ms"] <= move["keyframes"][0]["ms"]


def moved(keyframe, move):
    """The joints a keyframe sets."""
    names = list(keyframe["pose"])
    return names + [n.replace("left_", "right_") for n in names] if move.get("symmetric") else names


@pytest.mark.parametrize("path", STANDING, ids=lambda p: p.stem)
def test_shipped_moves_are_safe(path):
    from teddypi.lab import calibration, moves

    move = FILES[path]
    start = dict(zip(range(1, 17), (gait.stand()[n] for n in NAMES)))
    compiled = moves.compile_move(move, calibration.Calibration(), start)
    assert not compiled["errors"]
    if path.stem not in ("rest", "stand_tall"):  # what follows starts straight: a lean must not grow from move to move
        end = dict(zip(NAMES, (compiled["frames_deg"][-1]["pose"][s] for s in range(1, 17))))
        assert end == pytest.approx(gait.stand(), abs=0.1)
        # one that stops at every pose begins with straight legs, one that flows ends with them
        named = moved(move["keyframes"][-1 if move.get("flow") else 0], move)
        assert {n for n in NAMES if "hip" in n or "knee" in n or "ankle" in n} <= set(named)
    if PATH is None:
        return
    body = Body(gait.stand())
    alone, balanced = moves.steering(compiled)
    for frame in compiled["frames_deg"][:alone]:
        body.move(dict(zip(NAMES, (frame["pose"][s] for s in range(1, 17)))), frame["ms"] / 1000)
    if balanced:
        body.walk(balanced, 60)
    assert body.max_tilt < compiled["move"]["limits"]["max_tilt_deg"] and body.tilt() < 8
    # and he stands where he stood, but a hard kick pushes him back
    assert np.hypot(*(body.where() - body.start)[:2]) < (20 if path.stem.endswith("_hard") else 15)
