"""Teddy's body in MuJoCo: the pinned PAB47 model plus the corrections that make it do what the real Teddy did.

Every simulator of Teddy should load the model here, so a move that passes in one passes in all of them:

    model = body_model.load_model(repository() / "model" / "scene.xml")

The pinned model is the CAD of a TonyPi Pro. What does not fit Teddy was found by replaying Hiwonder's own moves and
recordings of the real Teddy: getting up from the back (four times, and once with an arm that got stuck), getting up from
the front, and leaning sideways until he fell (docs/MOVES.md). Which servo count is which angle belongs to
lab/calibration.py; that was the largest error of all.

1. Joint ranges. The pinned model stops the hip at -62 degrees, but Hiwonder's moves drive it as far as -85. `RANGE_DEG`
   is the pinned range widened to what their files command. A commanded angle is not a measured one: once the joints
   have been read at these angles on the real body, those numbers belong here, as they do for the ankles.
2. Floor contact. The pinned collision shapes are shrunk so neighbouring parts don't touch each other, which leaves the
   torso 30 mm too thin when Teddy lies down. The CAD outline of every part above the ankle is added as a shape that
   touches the floor and nothing else.
3. Feet. The servo that rolls the ankle is screwed to the foot plate and rolls with it. In the pinned model it hangs
   from the shank, where it pushed a tilted foot off the floor. `SOLE` is the plate as measured on photos of Teddy. It
   touches the floor with a pad at each corner and two beside its middle. A plate alone touches with its corners only,
   and on a soft floor MuJoCo loses the raised ones; a carpet carries the whole of it (`Variant.soft` in
   lab/physics.py). A foot that carries him stays where it is (`STAYS`): MuJoCo makes friction as soft as the floor, so
   on a carpet he crept a millimetre a second while he only stood. But it twists in the pile and springs back when the
   other foot comes up. In his turns of 2026-12-24 the real one went 17 degrees forth and 7 back with every step, and at
   the beginning of his walk 15 degrees to the side. So the pads hang on a body of their own, with a spring between it
   and the foot.
4. Hands. Teddy has fixed hands, no servos 17 and 18, and they end 11 mm earlier.
5. Weight. The battery sits in the middle; in the pinned model it is 15 mm to the left. And his whole weight is
   `FRONT_MM` further in front than in the CAD. That is not the weight of a part but what he does: on his carpet he
   stood leaning 3 degrees forward with his joints at 1, and of six turns to the left five ended on his face
   (2026-12-23). In here he does the same with 15 to 25 mm and not with less than 10. Hiwonder's own moves say it more
   exactly. They were made on a real robot, and with 15 mm they hold in 96 of 100 tries, with none in 79, with 27 in 80.
6. Servos. All sixteen are the same. In the pinned model those that roll the ankles and the hips hold five times as
   firmly as the others, because that kept the feet apart in its own walk; Teddy's do not. And his servos rub inside
   (`RUBS`): in his recordings of 2026-12-24 a joint is where it was told to be 0.05 s before and 0.8 degrees short of
   that, on the side it comes from, at any speed. At rest it stays short for good, his arms by a degree, his knees by
   1.2 when they lift him and not at all when they let him down.
7. What bends beside his servos: brackets, horns, foot plates (`GIVES`). No sensor of a joint sees it. When only his arms
   move his weight forward he leans 0.12 degrees further for every mm, five times as far as a stiff body would, and he
   swings on it. Which joints it is and how firm came out of his two tries on one leg: with these numbers a simulated
   Teddy whose joints go where the real ones went leans as he did, to within a degree to the side and two forward.
   Points 6 and 7 were found by playing all recordings of 2026-12-24 again, with the carpet that goes with them
   (docs/MOVES.md).
"""

from __future__ import annotations

import math
from pathlib import Path

# Degrees in the model's joint frame. "l"/"r" where a joint is mirrored.
RANGE_DEG: dict[str, tuple[float, float] | dict[str, tuple[float, float]]] = {
    "ankle_roll": {"l": (-28.5, 125.0), "r": (-125.0, 28.5)},  # outward: where the real ankles stop
    "ankle_pitch": (-106.0, 112.8),
    "knee": (-120.0, 158.0),
    "hip_pitch": (-85.0, 114.0),
    "hip_roll": {"l": (-125.0, 58.0), "r": (-58.0, 125.0)},
    "elbow": {"l": (-115.0, 125.0), "r": (-125.0, 115.0)},
    "shoulder_roll": {"l": (-101.0, 180.0), "r": (-180.0, 101.0)},
    "shoulder_pitch": (-174.0, 63.0),
}
# The foot plate in mm from the axis of the ankle.
SOLE = {"out": 60.0, "in": 27.0, "back": 50.0, "front": 59.0}
FRONT_MM = 15.0  # his weight is so much further in front than the CAD says
INSIDE = ("battery", "raspberry_pi5", "expansion_board", "fasteners", "structure")  # in the torso: 0.39 of his 1.69 kg
HAND_SHORTER, FINGERTIP = 0.011, 0.005  # m: how much shorter than the CAD, and the radius of what touches the floor
FLOOR_ONLY = 2  # contact bit shared by the floor and what only touches the floor: the outlines and the pads
NOT_THE_FLOOR = 4  # ... and by all parts of the body, so that a foot plate still bumps into the other leg
PAD, PAD_KG = 0.003, 0.0005  # m, radius of the pads; and a weight, because MuJoCo moves nothing that has none
TWIST_BOARD = 15.0  # N m/rad between his foot and a board: the rubber of the sole. A carpet: `TWIST` in lab/physics.py
TWIST_DAMPED, TWIST_RUBS = 0.11, 0.012  # N m s/rad, N m
STAYS = 100.0  # MuJoCo's impratio: so much firmer is friction than the floor is soft
SIDE = 0.6  # the two pads beside the middle of a sole sit so far out, as a share of half its width
OUTLINE_FRICTION = (0.7, 0.005, 0.0001)  # painted aluminium and plastic, less grip than the rubber soles
RUBS = 0.4  # N m inside a servo. Nothing else slows it down but the speed limit of its motor
HOLDS = 12.0  # N m/rad, before a world makes all of them firmer (lab/worlds.py)
GIVES = {"hip_pitch": 9.0, "hip_roll": 22.0, "ankle_roll": 25.0}  # N m/rad on each side, beside that servo
GIVES_DAMPED = 0.02  # N m s/rad


def range_deg(joint: str) -> tuple[float, float] | None:
    """Allowed angles of a model joint such as "l_hip_pitch"; None for the head and the grippers."""
    side, _, part = joint.partition("_")
    got = RANGE_DEG.get(part) if side in ("l", "r") else None
    return got[side] if isinstance(got, dict) else got


def _foot(spec, side: str, sign: int) -> None:
    """The plate as measured, with the servo that rolls it on top and the pads it stands on."""
    import mujoco as mj

    foot, servo = spec.body(f"{side}_ankle_roll"), spec.geom(f"{side}_ankle_roll_servo")
    moved = foot.add_geom()
    moved.name, moved.type, moved.size, moved.quat = f"{side}_foot_servo", servo.type, servo.size, servo.quat
    moved.pos = [a - b for a, b in zip(servo.pos, foot.pos)]
    moved.mass, moved.contype, moved.conaffinity, moved.group = servo.mass, 0, 0, servo.group
    spec.delete(servo)
    out, inner, back, front = (SOLE[k] / 1000 for k in ("out", "in", "back", "front"))
    for plate in (spec.geom(f"{side}_ankle_roll_sole"), spec.site(f"{side}_ankle_roll_site")):
        plate.pos = [sign * (out - inner) / 2, (back - front) / 2, plate.pos[2]]
        plate.size = [(out + inner) / 2, (back + front) / 2, plate.size[2]]
    plate = spec.geom(f"{side}_ankle_roll_sole")
    pile = foot.add_body()  # the carpet under this foot: it holds on to the floor, and the foot twists on it
    pile.name, twist = f"{side}_pile", pile.add_joint()
    twist.name, twist.axis, twist.pos = f"{side}_twist", (0, 0, 1), [*plate.pos[:2], 0]
    twist.stiffness, twist.damping = [TWIST_BOARD, 0, 0], [TWIST_DAMPED, 0, 0]
    twist.frictionloss, twist.armature = TWIST_RUBS, 2e-4
    plate.mass -= 6 * PAD_KG
    for n, (x, y) in enumerate(((SIDE, 0), (-SIDE, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))):
        pad = pile.add_geom()
        pad.name, pad.type, pad.size = f"{side}_sole_pad{n}", mj.mjtGeom.mjGEOM_SPHERE, [PAD, 0, 0]
        pad.pos = [at + share * half for at, share, half in zip(plate.pos, (x, y, -1), plate.size)]
        pad.pos[2] += PAD
        pad.contype, pad.conaffinity, pad.condim = FLOOR_ONLY, 0, plate.condim
        pad.friction, pad.group, pad.mass = plate.friction, 5, PAD_KG
        pad.priority = spec.geom("floor").priority + 1  # the pads' numbers count, not a mean of theirs and the floor's


def _hand(spec, side: str) -> None:
    for n in (1, 2, 3):
        tip = spec.geom(f"{side}_gripper_pad{n}")
        tip.pos, tip.size = [tip.pos[0], tip.pos[1], tip.pos[2] + HAND_SHORTER], [FINGERTIP, 0, 0]
    hand = spec.geom(f"{side}_gripper_col")
    hand.fromto = [*hand.fromto[:2], hand.fromto[2] + HAND_SHORTER, *hand.fromto[3:]]


def _servos(spec) -> None:
    for actuator in spec.actuators:
        side, _, part = actuator.name.partition("_")
        if side not in ("l", "r") or part not in RANGE_DEG:
            continue
        actuator.gainprm[0], actuator.biasprm[1], actuator.biasprm[2] = HOLDS, -HOLDS, 0.0
        joint = spec.joint(actuator.name)
        joint.frictionloss = RUBS
        joint.solimp_friction[:2] = 0.999  # by default a loaded joint creeps through its friction


def _frame(spec) -> None:
    """What bends beside his servos: next to the joint of the servo a hinge about the same axis, that nobody moves and
    nobody reads."""
    for part, firm in GIVES.items():
        for side in "lr":
            servo = spec.joint(f"{side}_{part}")
            hinge = servo.parent.add_joint()
            hinge.name, hinge.axis, hinge.pos = f"{side}_{part}_gives", servo.axis, servo.pos
            hinge.stiffness, hinge.damping = [firm, 0, 0], [GIVES_DAMPED, 0, 0]
            hinge.armature, hinge.limited = 4e-4, 0  # a foot plate alone is so light that it would blow up at 4 ms


def load_spec(path: Path | str):
    """The corrected model as an editable MjSpec."""
    import mujoco as mj

    spec = mj.MjSpec.from_file(str(path))
    ranges = {}
    for joint in spec.joints:
        limits = range_deg(joint.name)
        if limits:
            ranges[joint.name] = joint.range = [math.radians(v) for v in limits]
    for actuator in spec.actuators:
        if actuator.name in ranges:
            actuator.ctrlrange = ranges[actuator.name]
    _servos(spec)
    battery, inside = spec.geom("torso_battery"), [spec.geom(f"torso_{part}") for part in INSIDE]
    battery.pos = [0.0, *battery.pos[1:]]
    further = FRONT_MM / 1000 * sum(spec.compile().body_mass) / sum(g.mass for g in inside)
    for g in inside:
        g.pos = [g.pos[0], g.pos[1] - further, g.pos[2]]  # he faces -y
    for side, sign in (("l", 1), ("r", -1)):
        if (servo := spec.geom(f"{side}_gripper_servo")) is not None:
            servo.mass = 1e-4
        _foot(spec, side, sign)
        _hand(spec, side)
    _frame(spec)
    new = [i for i, joint in enumerate(spec.joints) if joint.name.endswith(("_twist", "_gives"))]
    for key in spec.keys:  # the model's own poses, now with these joints
        pose = list(key.qpos)
        for i in new:
            pose.insert(i + 6, 0.0)  # the first joint, his way through the world, has seven numbers
        key.qpos = pose
    for geom in list(spec.geoms):
        if geom.type != mj.mjtGeom.mjGEOM_MESH or not geom.name.endswith("_vis") or "_ankle_" in geom.name:
            continue
        outline = geom.parent.add_geom()
        outline.name = geom.name.removesuffix("_vis") + "_outline"
        outline.type, outline.meshname = mj.mjtGeom.mjGEOM_MESH, geom.meshname
        outline.pos, outline.quat = geom.pos, geom.quat
        outline.contype, outline.conaffinity, outline.condim = FLOOR_ONLY, 0, 3
        outline.friction, outline.priority = OUTLINE_FRICTION, 1
        outline.group, outline.density, outline.mass = 5, 0, 0
    floor = spec.geom("floor")
    floor.conaffinity |= FLOOR_ONLY
    spec.option.impratio = STAYS
    for geom in spec.geoms:
        if geom.name != floor.name and geom.contype & 1:
            geom.contype, geom.conaffinity = geom.contype | NOT_THE_FLOOR, geom.conaffinity | NOT_THE_FLOOR
        if geom.name.endswith(("_ankle_roll_sole", "_ankle_pitch_col")):  # the pads stand on it, below both
            geom.contype = geom.conaffinity = NOT_THE_FLOOR
    return spec


def load_model(path: Path | str):
    return load_spec(path).compile()
