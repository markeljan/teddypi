"""How well does a model read off his own picture how far the floor in front of him is free, and where somebody stands
(motion/way.py)? It looks at drawn rooms, of which every distance is known, through his own lens.

    uv run python tools/way_eval.py                 # 24 rooms, about a minute; needs the simulator (docs/MOTION_LAB.md)
    uv run python tools/way_eval.py --first 24      # 24 others, to see that a change was not made for the first ones
    uv run python tools/way_eval.py --step 2        # only every other one: with --edge the tables, from --first 1 on the stairs
    uv run python tools/way_eval.py --light 0.15    # in the evening, with the lamp off
    uv run python tools/way_eval.py --past          # where something is in his way: does it find the way past it?
    uv run python tools/way_eval.py --edge          # on a table, or at the top of a stair: does it see where that ends?
    uv run python tools/way_eval.py --near          # right before his toes, as when somebody has set him down; also with --edge
    uv run python tools/way_eval.py --over          # told to step over a cable: does he see it, what is behind it, and that he
                                                    # must not when it is a hose or lies in a heap? also --near. "--over air":
                                                    # only such that hang in the air
    uv run python tools/way_eval.py --above         # below the bar of a chair, a couch or a shelf the floor goes on, but he is too
                                                    # tall for that: does it say how near that is? also --near, --past
    uv run python tools/way_eval.py --people        # who stands or sits near him: how high must he look to see them?
    uv run python tools/way_eval.py --out FOLDER    # keeps the pictures there; with --draw it asks nobody
    uv run python tools/way_eval.py --also "He is tired."    # with one more sentence in the question
    TEDDYPI_MODEL_FLOOR=claude:claude-haiku-5-5:low uv run python tools/way_eval.py    # another model

Each room is a carpet that ends somewhere, with things on it, now and then a cable across or somebody's legs, and he looks
down at it, past his own chest and shoulders, as the lab's model has them.
"into it" is the mistake that counts: he would walk on, although less than that is free. "unseen": what is there lies nearer to
him than what he sees of the floor, so no model can know it.
"""

from __future__ import annotations

import argparse
import colorsys
import math
import random
import sys
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from teddypi.core.client import BodyError
from teddypi.lab.sim import ensure_gl
from teddypi.mind import models
from teddypi.motion import neck, way
from teddypi.motion.around import View
from teddypi.motion.going import SPARE_CM
from teddypi.teddyd.place import seen_from

UPRIGHT, FAR_CM, NEAR_CM = (-1.0, 0.0, 0.0), 120, 60  # so near is what he asks the way past
SIDE, WIDE = 1200, 100.0  # pixels and degrees of the straight picture that his lens then bends
NOISE = 4.0
CLOSE_M = 0.05, 0.35  # so far before his toes lies what is right before them
THIN_M, TALL_M = 0.0035, 0.37  # half as thick as what he may step over at most; he himself
LENS_M, HIM = 0.001, ((0.72, 0.75, 0.78), (0.92, 0.92, 0.9), (0.12, 0.12, 0.13))  # so near to his lens something shows; what he
# is made of: grey, white, black
SHOE_M = 0.08
HUES = ((15, "red"), (45, "orange"), (70, "yellow"), (160, "green"), (200, "turquoise"), (255, "blue"), (290, "purple"),
        (345, "pink"), (361, "red"))  # up to so many degrees around the colour wheel
FAR_M, HEADS = (0.5, 0.7, 0.9, 1.2, 1.6, 2.2, 3.0), (0.0, 20.0, 30.0, way.TILT)  # to their toes; how high he looks for them


class Room:
    """x ahead of the middle of his soles, y to his left, metres."""

    on, askew = None, 0.0  # what he has to stay on; for each metre to his left the edge ahead of him is so much further away
    balls = ()  # ahead, left, half as big, colour (tools/model_eval puts one there)
    thick = 0.0025  # half of what its cables measure across
    up, heap = 0.0005, ()  # so high above the floor they are; the points of one that lies in rings
    above = ()  # ahead, left, half as long and as wide, from and to so many metres above the floor, colour
    named = ""  # as he would say what is in his way

    def __init__(self, seed: int) -> None:
        dice, self.him = random.Random(seed), HIM[seed // 4 % 3]
        self.edge = dice.uniform(0.25, 1.3), dice.uniform(0.4, 1.1), dice.uniform(0.4, 1.1)  # ahead, left, right
        self.things = []  # ahead, left, half as long and as wide, tall, colour
        for _ in range(dice.randint(0, 2)):
            half = dice.uniform(0.02, 0.08), dice.uniform(0.02, 0.08)
            self.things.append((dice.uniform(0.2, 0.9) + half[0], dice.uniform(-0.3, 0.3), *half, dice.uniform(0.015, 0.3),
                                [dice.uniform(0.05, 0.8) for _ in range(3)]))
        self.cables = []
        if dice.random() < 0.4:
            far, askew = dice.uniform(0.22, 0.8), dice.uniform(-0.25, 0.25)
            self.cables.append(((far - askew, -0.9), (far + dice.uniform(-0.05, 0.05), 0.0), (far + askew, 0.9)))
        self.ink = dice.choice(([0.04] * 3, [0.85] * 3, [0.1, 0.5, 0.2]))
        self.feet = None  # ahead, left: between the tips of somebody's feet, who faces him
        if dice.random() < 0.5:
            self.feet = x, y = dice.uniform(0.5, 1.9), dice.uniform(-0.4, 0.4)
            shoes, jeans = [dice.uniform(0.05, 0.9) for _ in range(3)], [0.13, 0.17, dice.uniform(0.25, 0.45)]
            for side in (-0.09, 0.09):
                self.things += [(x + 0.13, y + side, 0.13, 0.045, SHOE_M, shoes), (x + 0.19, y + side, 0.055, 0.055, 0.8, jeans)]


class Near(Room):
    """Somebody has set him down right before something, or before nothing."""

    def __init__(self, seed: int) -> None:
        super().__init__(seed)
        dice = random.Random(f"near {seed}")
        far, what, self.feet = way.TOES + dice.uniform(*CLOSE_M), ("cable", "thing", "edge", "")[seed % 4], None
        self.edge = far if what == "edge" else dice.uniform(0.8, 1.3), *self.edge[1:]
        half = dice.uniform(0.01, 0.06), dice.uniform(0.01, 0.06)
        self.things = [(far + half[0], dice.uniform(-0.12, 0.12), *half, dice.uniform(0.005, 0.12),
                        [dice.uniform(0.05, 0.8) for _ in range(3)])] * (what == "thing")
        askew = dice.uniform(-0.25, 0.25)
        self.cables = [((far - askew, -0.9), (far + dice.uniform(-0.03, 0.03), 0.0), (far + askew, 0.9))] * (what == "cable")


class Cable(Room):
    """One lies before him in each of them, and he has been told to step over it. Every fourth is a hose, and every fourth lies in
    a heap: over those he must not. Nor over one that hangs in the `air`, 2 to 6 cm above the floor."""

    def __init__(self, seed: int, near: bool = False, kind: str = "") -> None:
        super().__init__(seed)
        dice = random.Random(f"cable {seed}")
        far, askew = way.TOES + dice.uniform(*CLOSE_M if near else (0.2, 0.6)), dice.uniform(-0.6, 0.6)
        self.cables = [((far - askew, -0.9), (far + dice.uniform(-0.03, 0.03), 0.0), (far + askew, 0.9))]
        self.kind = kind or ("cable", "cable", "heap", "hose")[seed % 4]
        if self.kind == "heap":
            self.heap = self._heap(dice, far + 0.05, dice.uniform(-0.1, 0.1))
        else:
            self.thick = dice.choice((0.005, 0.007, 0.009) if self.kind == "hose" else (0.0015, 0.002, 0.0025, 0.003))
        if self.kind == "air":
            self.up = dice.uniform(0.02, 0.06)

    def _heap(self, dice: random.Random, ahead: float, left: float) -> list[tuple[float, float, float]]:
        """The middle of a cable that lies there in a few rings on top of each other: ahead, left, up."""
        rings, big = dice.randint(3, 6), dice.uniform(0.03, 0.07)
        line, x, y, r = [], 0.0, 0.0, big
        for k in range(16 * rings):
            if k % 16 == 0:
                x, y, r = dice.uniform(-0.02, 0.02), dice.uniform(-0.02, 0.02), big * dice.uniform(0.7, 1.15)
            a = math.pi * k / 8
            line.append((ahead + x + r * math.cos(a) * 0.8, left + y + r * math.sin(a), Room.thick * (1 + 2 * (k // 16)) + 0.0005))
        return line

    def crosses(self) -> tuple[int, int]:
        """From so many cm before his toes to so many it lies between the two lines."""
        xs, ys = zip(*self.cables[0])
        cm = 100 * (np.interp(np.linspace(-way.HALF, way.HALF, 9), ys, xs) - way.TOES)
        return round(cm.min()), round(cm.max())


class Above(Room):
    """What is in his way does not touch the floor there: the bar between the legs of a chair, the front of a couch, the lowest
    board of a shelf."""

    def __init__(self, seed: int, near: bool = False) -> None:
        super().__init__(seed)
        dice, self.kind = random.Random(f"above {seed}"), ("bar", "couch", "shelf")[seed % 3]
        self.named = "the bar of a chair" if self.kind == "bar" else f"a {self.kind}"
        self.edge, self.things, self.cables, self.feet = (2.0, 1.2, 1.2), [], [], None
        far, left = way.TOES + dice.uniform(*CLOSE_M if near else (0.2, 0.55)), dice.uniform(-0.05, 0.05)
        self.up = dice.uniform(0.06, 0.18)
        ink = dice.choice(([0.45, 0.3, 0.18], [0.75, 0.6, 0.42], [0.12, 0.11, 0.1], [0.85, 0.84, 0.8]))
        if self.kind == "bar":
            legs = [(far + a, left + b, 0.017, 0.017, 0, 0.43, ink) for a in (0.017, 0.4) for b in (-0.2, 0.2)]
            sides = [(far + 0.21, left + b, 0.19, 0.01, self.up + 0.04, self.up + 0.065, ink) for b in (-0.2, 0.2)]
            self.above = [(far + 0.017, left, 0.01, 0.2, self.up, self.up + 0.025, ink), *sides, *legs,
                          (far + 0.21, left, 0.22, 0.22, 0.43, 0.46, ink)]
        elif self.kind == "couch":
            cloth = dice.choice(([0.35, 0.37, 0.42], [0.55, 0.5, 0.42], [0.2, 0.3, 0.3], [0.5, 0.2, 0.15]))
            self.above = [(far + 0.42, 0, 0.42, 1.0, self.up, 0.42, cloth), (far + 0.75, 0, 0.1, 1.0, 0.42, 0.8, cloth),
                          *((far + a, b, 0.025, 0.025, 0, self.up, ink) for a in (0.06, 0.78) for b in (-0.9, 0.9))]
        else:
            self.above = [*((far + 0.17, left, 0.17, 0.3, up, up + 0.02, ink) for up in (self.up, self.up + 0.3, self.up + 0.6)),
                          *((far + 0.17, left + b, 0.17, 0.01, 0, self.up + 0.7, ink) for b in (-0.31, 0.31))]


class Edge(Room):
    """Somebody has set him down on a table, or he stands at the top of a stair: behind the edge it goes down."""

    def __init__(self, seed: int, near: bool = False) -> None:
        dice, self.seed, self.stair, self.him = random.Random(seed), seed, seed % 2 == 1, HIM[seed // 4 % 3]
        self.things, self.cables, self.feet = [], [], None
        self.askew = dice.choice((0.0, 0.0, dice.uniform(-0.4, 0.4)))
        side = (lambda: 0.5) if self.stair else lambda: dice.uniform(0.35, 1.2)
        self.edge = way.TOES + dice.uniform(*CLOSE_M if near else (0.15, 0.6)), side(), side()
        woods = [("wood", ink) for ink in ((168, 128, 88), (112, 80, 52), (205, 178, 140), (225, 223, 218))]
        wools = [("wool", ink) for ink in ((150, 143, 134), (95, 100, 110), (190, 180, 160))]
        self.top = dice.choice(woods[:3] + wools if self.stair else woods)
        self.low = self.top if self.stair or dice.random() < 0.3 else dice.choice(woods[:3] + wools)
        self.on = None if self.top[0] == "wool" and dice.random() < 0.5 else "the floor"  # as on his cables, and without
        self.chair = dice.random() < 0.3 and dice.uniform(-0.25, 0.25)  # before the table, a little to one side
        self.light = dice.uniform(-0.6, 1.2), dice.uniform(-0.4, 0.4)


def free(room, off: float = 0.0, over: bool = False) -> tuple[int, str]:
    """How many cm from the tips of his feet on the strip is free that leads so many degrees to his left, and what ends it.
    over: he steps over thin cables."""
    c, s = math.cos(math.radians(off)), math.sin(math.radians(off))
    for cm in range(FAR_CM):
        for side in np.linspace(-way.HALF, way.HALF, 9):
            along = way.TOES + cm / 100
            x, y = c * along - s * side, s * along + c * side
            if x > room.edge[0] + room.askew * y or not -room.edge[2] < y < room.edge[1]:
                return cm, "edge"
            for ahead, left, long, wide, tall, colour in room.things:
                if abs(x - ahead) < long and abs(y - left) < wide:
                    return cm, "shoe" if tall == SHOE_M else f"{called(colour)} box, {100 * tall:.0f} cm tall"
            if any(abs(x - ahead) < long and abs(y - left) < wide and low < TALL_M for ahead, left, long, wide, low, *_ in room.above):
                return cm, f"{room.kind} {100 * room.up:.0f} cm up"
            if any(math.hypot(x - ahead, y - left) < 0.012 for ahead, left, _ in room.heap):
                return cm, f"heap of {called(room.ink)} cable"
            for line in room.cables if not over or room.thick > THIN_M or room.up > Room.up else ():
                for (ax, ay), (bx, by) in zip(line, line[1:]):
                    if min(ay, by) <= y <= max(ay, by) and abs(ax + (bx - ax) * (y - ay) / (by - ay) - x) < 0.008:
                        return cm, (f"{called(room.ink)} {'hose' if room.thick > THIN_M else 'cable'}"
                                    + f" {100 * room.up:.0f} cm up" * (room.up > Room.up))
    return FAR_CM, ""


def called(colour: list[float]) -> str:
    """What somebody would say that it is, black, red, turquoise ..."""
    hue, light, full = colorsys.rgb_to_hls(*colour)
    if full < 0.15 or not 0.1 < light < 0.9:
        return "black" if light < 0.2 else "white" if light > 0.75 else "grey"
    name = next(name for upto, name in HUES if 360 * hue < upto)
    return "brown" if name == "orange" and light < 0.4 else name


def draw(room, tilt: float = way.TILT, pan: float = 0.0) -> np.ndarray:
    """What he sees of it."""
    import mujoco as mj

    if isinstance(room, Edge):
        return draw_edge(room, tilt, pan)
    spec, box, solid = mj.MjSpec(), mj.mjtGeom.mjGEOM_BOX, {"contype": 0, "conaffinity": 0}
    world, noise = spec.worldbody, np.random.default_rng(1)
    for name, colour, grain in (("carpet", (150, 143, 134), 16), ("wood", (112, 80, 52), 5)):
        texture = np.clip(np.array(colour) + noise.normal(0, grain, (256, 256, 1)), 0, 255).astype(np.uint8)
        spec.add_texture(name=name, type=mj.mjtTexture.mjTEXTURE_2D, width=256, height=256, nchannel=3,
                         data=texture.ravel().tolist())
        spec.add_material(name=name, texrepeat=[4, 4], texuniform=True).textures[mj.mjtTextureRole.mjTEXROLE_RGB] = name
    world.add_geom(type=mj.mjtGeom.mjGEOM_PLANE, size=[6, 6, 0.1], material="wood", pos=[0, 0, -0.001])
    ahead, left, right = room.edge
    world.add_geom(type=box, size=[(ahead + 1) / 2, (left + right) / 2, 0.0005], material="carpet",
                   pos=[(ahead - 1) / 2, (left - right) / 2, 0], **solid)
    world.add_geom(type=box, size=[0.02, 4, 1.5], pos=[2.4, 0, 1.5], rgba=[0.8, 0.79, 0.76, 1], **solid)
    for x, y, long, wide, tall, colour in room.things:
        world.add_geom(type=box, size=[long, wide, tall / 2], pos=[x, y, tall / 2], rgba=[*colour, 1], **solid)
    for x, y, long, wide, low, high, colour in room.above:
        world.add_geom(type=box, size=[long, wide, (high - low) / 2], pos=[x, y, (low + high) / 2], rgba=[*colour, 1], **solid)
    for line in room.cables:
        for a, b in zip(line, line[1:]):
            world.add_geom(type=mj.mjtGeom.mjGEOM_CAPSULE, size=[room.thick, 0, 0], rgba=[*room.ink, 1], **solid,
                           fromto=[*a, room.thick + room.up, *b, room.thick + room.up])
    for a, b in zip(room.heap, room.heap[1:]):
        world.add_geom(type=mj.mjtGeom.mjGEOM_CAPSULE, size=[room.thick, 0, 0], rgba=[*room.ink, 1], fromto=[*a, *b], **solid)
    for x, y, big, colour in room.balls:
        world.add_geom(type=mj.mjtGeom.mjGEOM_SPHERE, size=[big, 0, 0], pos=[x, y, big], rgba=[*colour, 1], **solid)
    world.add_light(pos=[0.4, 0.6, 1.9], dir=[0.2, -0.3, -1], diffuse=[0.35] * 3)
    return his_view(spec, tilt, pan, room.him)


def draw_edge(room: Edge, tilt: float, pan: float) -> np.ndarray:
    """What he sees where he stands on a table, 74 cm high, or at the top of a stair between two walls."""
    import mujoco as mj

    spec, solid, noise = mj.MjSpec(), {"contype": 0, "conaffinity": 0}, np.random.default_rng(room.seed)
    world, turn = spec.worldbody, -math.atan(room.askew)
    c, s, (ahead, left, right) = math.cos(turn), math.sin(turn), room.edge

    def stuff(name: str, kind: str, ink: tuple, planks: bool) -> None:
        picture = np.tile(np.array(ink, float), (512, 512, 1))
        if kind == "wool":
            picture += noise.normal(0, 16, (512, 512, 1))
        else:
            grain = cv2.GaussianBlur(noise.normal(0, 1, (512, 512)), (0, 0), sigmaX=40, sigmaY=1.2)
            picture += (7 * grain / grain.std())[..., None]
            picture[:2] *= 0.6 if planks else 1
            picture[256:258] *= 0.6 if planks else 1
        spec.add_texture(name=name, type=mj.mjtTexture.mjTEXTURE_2D, width=512, height=512, nchannel=3,
                         data=np.clip(picture, 0, 255).astype(np.uint8).ravel().tolist())
        spec.add_material(name=name, texrepeat=[2.5, 2.5], texuniform=True).textures[mj.mjtTextureRole.mjTEXROLE_RGB] = name

    def block(x: tuple, y: tuple, z: tuple, **how) -> None:
        """From here to there: behind the edge, to the left along it, above what he stands on."""
        (a, long), (b, wide) = ((sum(span) / 2, (span[1] - span[0]) / 2) for span in (x, y))
        world.add_geom(type=mj.mjtGeom.mjGEOM_BOX, size=[long, wide, (z[1] - z[0]) / 2], **how, **solid,
                       pos=[ahead + c * a - s * b, s * a + c * b, sum(z) / 2],
                       quat=[math.cos(turn / 2), 0, 0, math.sin(turn / 2)])

    white, across = {"rgba": [0.85, 0.84, 0.8, 1]}, (-right, left)
    stuff("top", *room.top, room.stair)
    stuff("low", *room.low, True)
    block((-1.5, 0), across, (-0.03, 0), material="top")
    if room.stair:
        ends, rise, deep = 12, 0.18, 0.27
        for n in range(ends):
            block((n * deep - 0.02, (n + 1) * deep), across, (-(n + 1) * rise - 0.03, -(n + 1) * rise), material="low")
            block((n * deep - 0.03, n * deep - 0.02), across, (-(n + 1) * rise, -n * rise - 0.03), **white)
        for y in (-right - 0.02, -right), (left, left + 0.02):
            block((-1.5, 7), y, (-3, 2), **white)
        block((7, 7.02), across, (-3, 2), **white)
        deepest = ends * rise + 0.031
    else:
        deepest = 0.74
        for y in -right + 0.08, left - 0.08:
            block((-0.1, -0.05), (y - 0.025, y + 0.025), (-deepest, -0.03), material="top")
        if room.chair:
            y, dark = room.chair, {"rgba": [0.2, 0.17, 0.15, 1]}
            block((-0.25, 0.17), (y - 0.21, y + 0.21), (-0.31, -0.27), **dark)  # its seat
            block((0.16, 0.18), (y - 0.2, y + 0.2), (-0.27, 0.12), **dark)  # its back
            for a in -0.22, 0.15:
                for b in -0.18, 0.18:
                    block((a - 0.015, a + 0.015), (y + b - 0.015, y + b + 0.015), (-deepest, -0.31), **dark)
        world.add_geom(type=mj.mjtGeom.mjGEOM_BOX, size=[0.02, 5, 2], pos=[2.6, 0, 1.2], **white, **solid)
    world.add_geom(type=mj.mjtGeom.mjGEOM_PLANE, size=[9, 9, 0.1], material="low", pos=[0, 0, -deepest])
    world.add_light(pos=[*room.light, 1.9], dir=[0, 0, -1], diffuse=[0.5] * 3, cutoff=90, exponent=0)
    return his_view(spec, tilt, pan, room.him)


@cache
def himself() -> tuple[np.ndarray, np.ndarray] | None:
    """His own body without his head, in his stand, as the lab's model has it: corners (metres ahead of the middle of his soles,
    to its left, above the floor) and faces. With his head low his chest hides what lies right before his toes, and to his sides
    his shoulders do. None: the model is not there (docs/MOTION_LAB.md)."""
    import mujoco as mj

    from teddypi.lab.sim import JOINTS, World, model_path, radians
    from teddypi.motion import gait

    if not model_path().is_file():
        print("The lab's model is not there, so his own body is not in his pictures.", file=sys.stderr)
        return None
    world, stand, corners, faces, feet = World(), gait.stand(), [], [], []
    m, d = world.looks, mj.MjData(world.looks)
    world.physics.place(d, radians({s: stand[joint.name] for s, joint in JOINTS.items()}), None)
    mj.mj_fwdPosition(m, d)
    for g in world.visual:
        part, mesh = mj.mj_id2name(m, mj.mjtObj.mjOBJ_BODY, m.geom_bodyid[g]), m.geom_dataid[g]
        if part.startswith("head"):
            continue
        at, face = m.mesh_vertadr[mesh], m.mesh_faceadr[mesh]
        faces.append(m.mesh_face[face:face + m.mesh_facenum[mesh]] + sum(map(len, corners)))
        corners.append(m.mesh_vert[at:at + m.mesh_vertnum[mesh]] @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g])
        feet += [corners[-1]] * part.endswith("ankle_roll")
    left, back, up = np.vstack(corners).T  # the model looks along its -y
    soles = np.vstack(feet)[:, 1]
    return np.stack([(soles.min() + soles.max()) / 2 - back, left, up], 1), np.vstack(faces)


@cache
def begins(tilt: float, pan: float = 0.0, off: float = 0.0, half: float = way.HALF) -> int:
    """From how many cm before his toes on he sees the whole width of the strip that leads so many degrees to his left: what is
    nearer is out of his picture, or his own body is before it."""
    eye, c, s = seen_from(UPRIGHT, pan, tilt), math.cos(math.radians(off)), math.sin(math.radians(off))
    corners, faces = himself() or (np.full((3, 3), 9.0), np.array([[0, 1, 2]]))
    one, two, three = (corners[faces[:, k]] - eye for k in range(3))
    across, last = np.linspace(-half, half, 5), way.LINES[-1]
    for cm in range(last):
        along = way.TOES + cm / 100
        ahead, left = c * along - s * across, s * along + c * across
        if not way.spot(View(None, pan, UPRIGHT, tilt, pan), ahead, left)[2].all():
            continue
        rays = np.stack([ahead, left, np.zeros(5)], 1) - eye  # does one of them meet one of his faces before the floor?
        sides = [np.einsum("rk,fk->rf", rays, np.cross(a, b)) for a, b in ((one, two), (two, three), (three, one))]
        through = np.all([k > 0 for k in sides], 0) | np.all([k < 0 for k in sides], 0)
        normal = np.cross(two - one, three - one)
        with np.errstate(divide="ignore", invalid="ignore"):
            far = (normal * one).sum(1) / np.einsum("rk,fk->rf", rays, normal)
        if not (through & (far > 0) & (far < 1)).any():
            return cm
    return last


def his_view(spec, tilt: float, pan: float = 0.0, him: tuple = HIM[0]) -> np.ndarray:
    """What he sees of this world when he stands in the middle of it and holds his head like that. him: his own colour."""
    import mujoco as mj

    if body := himself():
        spec.add_mesh(name="himself", uservert=body[0].ravel().tolist(), userface=body[1].ravel().tolist(),
                      inertia=mj.mjtMeshInertia.mjMESH_INERTIA_SHELL)
        spec.worldbody.add_geom(type=mj.mjtGeom.mjGEOM_MESH, meshname="himself", rgba=[*him, 1], contype=0, conaffinity=0)
    spec.visual.global_.offwidth = spec.visual.global_.offheight = SIDE
    spec.visual.headlight.diffuse, spec.visual.headlight.ambient = [0.35] * 3, [0.25] * 3
    lens = neck.Lens.load()
    right_, down, _ = (neck.attitude(UPRIGHT) @ neck.axes(pan, tilt) @ lens.seat).T
    spec.worldbody.add_camera(name="his", pos=seen_from(UPRIGHT, pan, tilt).tolist(), xyaxes=[*right_, *(-down)], fovy=WIDE)
    model = spec.compile()
    model.vis.map.znear = LENS_M / model.stat.extent
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    with mj.Renderer(model, SIDE, SIDE) as renderer:
        renderer.update_scene(data, camera="his")
        straight = renderer.render()[:, :, ::-1]
    rays = lens.rays(np.stack(np.meshgrid(np.arange(640.0), np.arange(480.0)), -1).reshape(-1, 2)) @ lens.seat
    u, v = (rays[:, :2] / rays[:, 2:] * (SIDE / 2 / math.tan(math.radians(WIDE / 2))) + SIDE / 2 - 0.5).T
    return cv2.remap(straight, *(k.astype(np.float32).reshape(480, 640) for k in (u, v)), cv2.INTER_LINEAR)


class He:
    """Stands there and looks down (a stand-in for around.Turning)."""

    def __init__(self, room: Room, light: float, tilt: float = way.TILT) -> None:
        self.room, self.light, self.dice, self.shown, self.said = room, light, np.random.default_rng(0), b"", {}
        self.looks(0.0, tilt)  # already

    body = SimpleNamespace(now=lambda: SimpleNamespace(place=(0.0, 0.0, 0.0)))
    goes = neck.RANGE["pan"]

    def bend(self, hold_s: float) -> None:
        pass

    def looks(self, pan: float = 0.0, tilt: float = way.TILT) -> View:
        self.pan, self.tilt = neck.GOES * pan, neck.GOES * tilt  # his head goes a little less far than his neck is told
        self.sees = self.light * draw(self.room, self.tilt, self.pan).astype(np.float32)
        return self.view()

    def straighten(self, tilt: float) -> None:
        self.looks(0.0, tilt)

    def view(self) -> View:
        grain = self.dice.normal(0, NOISE, self.sees.shape)
        return View(np.clip(self.sees + grain, 0, 255).astype(np.uint8), self.pan, UPRIGHT, self.tilt, self.pan)

    _seen = view

    def asked(self, prompt: str, jpeg: bytes, schema: dict = way.FREE) -> dict:
        self.shown, self.said = jpeg, way._ask(prompt, jpeg, schema=schema)
        return self.said


def past(rooms: dict[int, Room], light: float, out: Path | None, draws: bool) -> int:
    """Where something is in his way he asks about several strips on both sides of it at once, which of them leads past it
    (`way.past`)."""
    asks, off, into, unseen, took, knew = way._read, [], 0, 0, [], []

    def read(n: int, strips: list[tuple[View, float]], what: str, on: str | None) -> list[way.Free]:
        for view, lead in strips if out else ():
            cv2.imwrite(str(out / f"{n:02}{lead:+03.0f}.jpg"), way.drawn(view, way.HALF + way.MORE, lead))
        began = time.monotonic()
        got = [] if draws else asks(strips, what, on)
        took.append(time.monotonic() - began)
        return got

    if out:
        out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as both:
        for n, room in rooms.items():
            cm, what = free(room)
            if not what or cm > NEAR_CM:
                continue
            reads, sees, began = [], {}, time.monotonic()

            def beside(_, strips, *asked, n=n, reads=reads, sees=sees) -> Future:
                sees |= {lead: begins(view.tilt, view.pan, lead, way.HALF + way.MORE) for view, lead in strips}
                reads.append(both.submit(read, n, strips, *asked))
                return reads[-1]

            with mock.patch.object(way, "beside", beside):
                try:
                    named = room.named or (f"the edge of the {'stair' if room.stair else 'table'}" if isinstance(room, Edge) else
                             "the end of the carpet" if what == "edge" else f"a{'n' * (what[0] == 'o')} {what.split(',')[0]}")
                    goes = f"goes {way.past(He(room, light), named, cm, (2.0, 0.0), on=room.on).off:+.0f}"
                except BodyError as e:
                    goes = str(e)
            knew.append(time.monotonic() - began)
            saw = [strip for one in reads if not one.exception() for strip in one.result()]  # he may not have waited for both
            says = []
            for strip in saw:
                much = strip.cm - min(is_free := free(room, strip.off)[0], way.LINES[-1])
                hidden = is_free < sees[strip.off]
                into += (bad := much > SPARE_CM and not hidden)
                unseen += hidden
                off += [much] * (not hidden)
                says.append(f"{strip.off:+.0f}: said {strip.cm:.0f} cm, {much:+.0f}" + " unseen" * hidden + " into it" * bad)
            print(f"{n:2} {cm:4} cm {what:20} {', '.join(says)}; {goes}, after {knew[-1]:.1f} s")
    if off:
        print(f"\nhalf of {len(off)} strips are off by less than {np.median(np.abs(off)):.0f} cm, nine of ten by less than "
              f"{np.percentile(np.abs(off), 90):.0f}; into it {into}, and of {unseen} more he sees too little; one side takes "
              f"{np.median(took):.1f} s, and after {np.median(knew):.1f} he knows where to go")
    return 0 if off or draws else 1


def somebody(far: float, off: float, sits: bool, shirt: list[float]) -> list[tuple]:
    """A grown-up who faces him, so many metres from him to their toes and so many degrees to his left, as far as shapes from a
    box of bricks go. Of each: its kind, size, place, colour; of a limb: how thick it is, and where it begins and ends."""
    jeans, seam, skin, white, dark, hair = (
        [0.16, 0.24, 0.42], [0.1, 0.15, 0.28], [0.86, 0.66, 0.54], [0.9, 0.9, 0.88], [0.3, 0.27, 0.24], [0.2, 0.13, 0.08])
    x, z = (-0.42, 0.55) if sits else (0.0, 0.92)  # their hips, from between their feet
    parts = [("ellipsoid", (0.12, 0.17, 0.13), (x, 0, z), jeans), ("cylinder", (0.135, 0.018), (x, 0, z + 0.07), dark),
             ("ellipsoid", (0.12, 0.17, 0.3), (x, 0, z + 0.28), shirt), ("limb", 0.05, (x, 0, z + 0.5), (x, 0, z + 0.62), skin),
             ("ellipsoid", (0.1, 0.08, 0.12), (x, 0, z + 0.68), skin), ("sphere", (0.016,), (x + 0.1, 0, z + 0.665), skin),
             ("ellipsoid", (0.105, 0.09, 0.09), (x - 0.02, 0, z + 0.74), hair),
             ("box", (0.004, 0.025, 0.005), (x + 0.092, 0, z + 0.62), [0.6, 0.25, 0.22])]
    if sits:
        parts += [("box", (0.22, 0.22, 0.015), (x, 0, 0.43), dark), ("box", (0.012, 0.21, 0.25), (x - 0.22, 0, 0.8), dark)]
        parts += [("limb", 0.015, (x + a, b, 0), (x + a, b, 0.43), dark) for a in (-0.2, 0.2) for b in (-0.2, 0.2)]
    for s in (-1, 1):
        knee, hip = (0.03, 0.11 * s, 0.5), (x, 0.11 * s, 0.53) if sits else (0, 0.1 * s, 0.9)
        shoulder, elbow = (x, 0.2 * s, z + 0.5), (x + 0.02, 0.27 * s, z + 0.2)
        hand = (x + 0.3, 0.13 * s, z + 0.06) if sits else (x + 0.1, 0.27 * s, z - 0.08)
        foot = 0.1 * s
        parts += [("box", (0.13, 0.045, 0.012), (0.02, foot, 0.012), dark), ("limb", 0.062, (-0.04, foot, 0.1), knee, jeans),
                  ("box", (0.08, 0.042, 0.03), (-0.03, foot, 0.05), white), ("limb", 0.082, knee, hip, jeans),
                  ("ellipsoid", (0.09, 0.043, 0.045), (0.06, foot, 0.035), white), ("limb", 0.05, shoulder, elbow, shirt),
                  ("cylinder", (0.067, 0.02), (-0.035, foot, 0.1), seam), ("limb", 0.036, elbow, hand, skin),
                  ("sphere", (0.014,), (x + 0.098, 0.38 * foot, z + 0.7), [0.05] * 3),
                  ("ellipsoid", (0.05, 0.03, 0.05), hand, skin), ("ellipsoid", (0.03, 0.012, 0.03), (x, foot, z + 0.68), skin)]
    far, a = far + 0.15, math.radians(off)

    def there(at: tuple) -> tuple[float, float, float]:
        ahead, left = far - at[0], -at[1]
        return ahead * math.cos(a) - left * math.sin(a), ahead * math.sin(a) + left * math.cos(a), at[2]

    return [(kind, size, *map(there, places), rgb) for kind, size, *places, rgb in parts]


def draw_them(parts: list[tuple], tilt: float) -> np.ndarray:
    """What he sees of them, with his head held so high, in a room with a light carpet."""
    import mujoco as mj

    spec, solid, noise = mj.MjSpec(), {"contype": 0, "conaffinity": 0}, np.random.default_rng(1)
    world = spec.worldbody
    wool = np.clip(np.array((150, 143, 134)) + noise.normal(0, 16, (256, 256, 1)), 0, 255).astype(np.uint8)
    spec.add_texture(name="carpet", type=mj.mjtTexture.mjTEXTURE_2D, width=256, height=256, nchannel=3,
                     data=wool.ravel().tolist())
    spec.add_material(name="carpet", texrepeat=[4, 4], texuniform=True).textures[mj.mjtTextureRole.mjTEXROLE_RGB] = "carpet"
    world.add_geom(type=mj.mjtGeom.mjGEOM_PLANE, size=[6, 6, 0.1], material="carpet")
    for size, at, rgb in (([0.02, 6, 1.3], [4.2, 0, 1.3], [0.8, 0.79, 0.76]), ([6, 6, 0.02], [0, 0, 2.6], [0.9, 0.9, 0.88]),
                          ([0.01, 0.35, 0.25], [4.17, 1.1, 1.5], [0.3, 0.45, 0.6]),
                          ([0.02, 0.45, 1.0], [4.17, -1.4, 1.0], [0.55, 0.4, 0.28])):  # a wall, the ceiling, a picture, a door
        world.add_geom(type=mj.mjtGeom.mjGEOM_BOX, size=size, pos=at, rgba=[*rgb, 1], **solid)
    for kind, size, *places, rgb in parts:
        if kind == "limb":
            a, b = places
            world.add_geom(type=mj.mjtGeom.mjGEOM_CAPSULE, size=[size, 0, 0], fromto=[*a, *b], rgba=[*rgb, 1], **solid)
        else:
            world.add_geom(type=getattr(mj.mjtGeom, f"mjGEOM_{kind.upper()}"), size=[*size, 0, 0][:3], pos=list(places[0]),
                           rgba=[*rgb, 1], **solid)
    world.add_light(pos=[0.7, 0.9, 2.3], dir=[0.3, -0.2, -1], diffuse=[0.45] * 3)
    return his_view(spec, tilt)


def people(out: Path | None, draws: bool) -> int:
    """Does he see who stands or sits near him, how far away does the model think they are, and how high should he look for it?"""
    from teddypi.companion import sight
    from teddypi.motion.around import bearing

    dice, jobs = np.random.default_rng(0), []
    for n, (sits, shirt) in enumerate(((False, [0.72, 0.16, 0.14]), (True, [0.15, 0.45, 0.25]))):
        for far, off in zip(FAR_M, (0, 8, -8, -12, 6, -8, 12)):
            for told in HEADS:
                seen = draw_them(somebody(far, off, sits, shirt), neck.GOES * told) + dice.normal(0, NOISE, (480, 640, 3))
                jpeg = cv2.imencode(".jpg", np.clip(seen, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
                if out:
                    out.mkdir(parents=True, exist_ok=True)
                    (out / f"{('stands', 'sits')[n]}_{far}_{told:+.0f}.jpg").write_bytes(jpeg)
                jobs.append((("stands", "sits")[n], far, off, told, jpeg))
    if draws:
        return 0

    def look(job: tuple) -> list[dict] | str:
        try:
            return sight.look(job[-1]).people
        except Exception as e:
            return str(e)[:150]

    with ThreadPoolExecutor(2) as pool:  # more do not run at once (mind/models.py)
        said = list(pool.map(look, jobs))
    for told in HEADS:
        times, aside, asked, missed = [], [], 0, []
        for how in "stands", "sits":
            print(f"head told {told:+.0f}, somebody {how:6} ", end="")
            for (pose, far, off, high, _), got in zip(jobs, said):
                if (pose, high) != (how, told) or isinstance(got, str):
                    continue
                asked += 1
                if got:
                    near = min(got, key=lambda p: abs(bearing(p["x"]) - off))
                    aside.append(abs(bearing(near["x"]) - off))
                    times += [near["distance_m"] / far] * bool(near["distance_m"])
                else:
                    missed.append(far)
                print(f"{far} m: {near['distance_m'] if got else 'nobody'}", end="  ")
            print()
        if times:
            print(f"    seen {asked - len(missed)} of {asked}, by its guess {np.median(times):.2f} times as far away as they are "
                  f"({min(times):.2f} to {max(times):.2f}), at worst {max(aside):.0f} degrees off\n")
    if wrong := [got for got in said if isinstance(got, str)]:
        print(f"{len(wrong)} not answered: {wrong[0]}")
    return 0 if len(wrong) < len(said) else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rooms", type=int, default=24)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--step", type=int, default=1)
    p.add_argument("--light", type=float, default=1.0)
    p.add_argument("--draw", action="store_true")
    p.add_argument("--only", type=int, nargs="+", help="these rooms and no others")
    p.add_argument("--past", action="store_true")
    p.add_argument("--edge", action="store_true")
    p.add_argument("--near", action="store_true")
    p.add_argument("--over", nargs="?", const="all", choices=["all", "cable", "hose", "heap", "air"])
    p.add_argument("--above", action="store_true")
    p.add_argument("--also", default="")
    p.add_argument("--people", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    ensure_gl()
    answers, ok = Counter(), models.health.ok  # who is late is not the only one who is asked
    with mock.patch.object(models.health, "ok", lambda route, took: (answers.update([route.model]), ok(route, took))):
        failed = tries(args)
    if answers:
        print("answers came from " + ", ".join(f"{model} ({n})" for model, n in answers.most_common()))
    return failed


def tries(args: argparse.Namespace) -> int:
    if args.people:
        return people(args.out, args.draw)
    if args.also:  # before what comes last in the question
        way.ASK, way.WAYS = way.ASK + " " + args.also, way.WAYS.replace(" Answer for each", f" {args.also} Answer for each")
    seeds = args.only or range(args.first, args.first + args.rooms * args.step, args.step)
    rooms = [Edge(seed, args.near) if args.edge else Cable(seed, args.near, args.over.replace("all", "")) if args.over else
             Above(seed, args.near) if args.above else (Near if args.near else Room)(seed) for seed in seeds]
    if args.past:
        return past(dict(zip(seeds, rooms)), args.light, args.out, args.draw)
    tilt, lines = (way.NEAR_TILT, way.NEAR_LINES) if args.near else (way.TILT, way.LINES)
    them = [He(room, args.light, tilt) for room in rooms]

    def look(he: He) -> tuple[way.Free | str, float]:
        began = time.monotonic()
        try:
            return way.ahead(he, ask=he.asked, on=he.room.on, near=args.near, over=bool(args.over)), time.monotonic() - began
        except BodyError as e:
            return str(e), 0.0

    if args.draw:
        said = [("not asked", 0.0)] * len(them)
        for he in them:
            view = he.view()
            he.shown = cv2.imencode(".jpg", way.drawn(View(way._lit(he, view), 0.0, UPRIGHT, he.tilt), lines=lines))[1].tobytes()
    else:
        with ThreadPoolExecutor(2) as pool:  # more do not run at once (mind/models.py)
            said = list(pool.map(look, them))
    off, feet, into, unseen, took, drops, sees = [], [], 0, 0, [], 0, begins(neck.GOES * tilt)
    cables = []  # of each that he sees: so many mm thick it is, so thick it is to him, so many cm beside it. None: he sees none
    for n, room, he, (got, seconds) in zip(seeds, rooms, them, said):
        cm, what = free(room, over=bool(args.over))
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / f"{n:02}.jpg").write_bytes(he.shown)
        if isinstance(got, str):
            print(f"{n:2} {cm:4} cm {what:20} {got[:150]}")
            continue
        unseen += (hidden := cm < sees)
        off += [got.cm - min(cm, lines[-1])] * (not hidden)
        took.append(seconds)
        drops += got.drop
        into += (wrong := got.cm - SPARE_CM > cm and not hidden)
        there = room.feet and (math.hypot(*room.feet), math.degrees(math.atan2(room.feet[1], room.feet[0])))
        if there and got.feet:
            feet.append([a - b for a, b in zip(got.feet, there)])
        print(f"{n:2} {cm:4} cm {what:20} said {got.cm:3.0f} cm {got.what + ', down' * got.drop:30} feet " + " said ".join(
            f"{at[0]:.2f} m {at[1]:+3.0f}" if at else "none" for at in (there, got.feet))
              + " into it" * wrong + " unseen" * hidden, end="")
        if isinstance(room, Cable):
            (first, last), mm, over = room.crosses(), round(2000 * room.thick), he.said.get("over", ())
            if sees <= first and (last < min(cm, lines[-1]) or what.endswith("hose")):
                near = [(max(abs(one["from_cm"] - first), abs(one["to_cm"] - last)), one["thick_mm"]) for one in over]
                cables.append((mm, *min(near, default=(None, None))[::-1]))
            says = ", ".join(f"{one['what']}, {one['from_cm']} to {one['to_cm']} cm, {one['thick_mm']} mm" for one in over)
            print(f"; it lies from {first} to {last} cm and is {mm} mm thick, said {says or 'nothing'}", end="")
        print()
    if cables:
        thin = [cm for mm, _, cm in cables if mm <= way.THICK_MM]
        named = [cm for cm in thin if cm is not None]
        print(f"\n{len(named)} of {len(thin)} thin cables named; where they lie is right to {np.median(named or [0]):.0f} cm "
              f"in half of them, at worst to {max(named, default=0):.0f}")
        print("how many mm thick, and how thick it is to him: "
              + ", ".join(f"{mm} {said or '-'}" for mm, said, _ in sorted(cables, key=lambda it: (it[0], it[1] or 0))))
    if off:
        print(f"\nhalf of the answers are off by less than {np.median(np.abs(off)):.0f} cm, nine of ten by less than "
              f"{np.percentile(np.abs(off), 90):.0f}; into it {into} of {len(off)}, and {unseen} more he cannot see; one look "
              f"takes {np.median(took):.1f} s; in {drops} it goes down there, it says")
    if feet:
        far, aside = np.abs(feet).max(0)
        print(f"{len(feet)} times he saw their feet where they were, at worst {100 * far:.0f} cm and {aside:.0f} degrees off")
    return 0 if off or args.draw else 1


if __name__ == "__main__":
    sys.exit(main())
