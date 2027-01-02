"""A drawn room with things in it whose names and places are known, seen through Teddy's own lens, and a Teddy who walks,
turns and looks in it. For the questions and the errands of the model test (questions.py, jobs.py): nothing here is real.

    room = Room(3)                                   # the same number gives the same room
    eyes = Eyes(room)                                # needs the simulator (docs/MOTION_LAB.md)
    picture, what = eyes.see((0, 0, 0), tilt=-30)    # 640 x 480 as his camera has it; which thing each pixel shows
    he = He(room)                                    # a BodyClient whose body is in that room
    he.act("walk_forward", 3, wait=True); he.turn(45); he.look_around()

Room coordinates: metres, x and y on the floor, headings in degrees, + = to the left. He is not simulated here: a step takes
him as far as it takes him in the simulator on average, give or take a tenth, and what stands in his way ends it.

For other programs, an ability that looks around for example, it is his body program and his camera, in a run dir of its own.
There he is on his cables, as the real one is: no further than half a metre, and no more than 120 degrees to one side.

    export TEDDYPI_RUN_DIR=/tmp/playroom; python tools/model_eval/playroom.py 3 &       # says what stands where
    python -c "from teddypi.abilities import things; print(things.find_thing('the blue book'))"
    kill %1; python tools/model_eval/playroom.py 5 --at 0.3 -0.2 90 &                   # carried into another room
    kill %1; python tools/model_eval/playroom.py 5 --turned 100 &     # his cables let him turn 20 degrees further to the left
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import random
import socketserver
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import BodyFeedWriter, BodyState, EyeWriter, flags
from teddypi.core.paths import run_dir
from teddypi.lab.sim import ensure_gl
from teddypi.motion import neck
from teddypi.motion.around import measured
from teddypi.motion.library import REPO_DATA_DIR
from teddypi.teddyd import sock_path
from teddypi.teddyd.leash import STEP_M, At, Leash, Step
from teddypi.teddyd.place import seen_from

UPRIGHT = (-1.0, 0.0, 0.0)
SIDE, WIDE = 1280, 106.0  # pixels and degrees of the straight picture that his lens then bends
WALLS, CARPET = 1.9, 1.3  # metres from the middle
WOOL = 256, 3  # pixels of the carpet's picture, and how often a metre it comes again: `teddyd/place.py` takes one for the next
HIS_HALF = 0.09  # he is so wide, to each side
COLOURS = {"red": (0.80, 0.07, 0.07), "blue": (0.06, 0.18, 0.75), "green": (0.07, 0.50, 0.15), "yellow": (0.93, 0.78, 0.05),
           "orange": (0.95, 0.42, 0.03), "white": (0.93, 0.93, 0.91), "black": (0.05, 0.05, 0.06), "purple": (0.42, 0.12, 0.60)}
BROWN, GREY, WOOD, LEAF = (0.62, 0.45, 0.28), (0.55, 0.56, 0.58), (0.45, 0.28, 0.14), (0.13, 0.42, 0.12)
SMALL, BIG = ("ball", "cube", "cup", "bottle", "book", "toy car", "slipper"), ("cardboard box", "plant", "chair", "lamp", "bin")
SIDES = {"n": 0.0, "e": math.pi / 2, "s": math.pi, "w": -math.pi / 2}  # of the room: where each wall is from its middle
WAYS = {"walk_forward": (1, 0), "walk_fast": (1, 0), "walk_backward": (-1, 0), "step_left": (0, 1), "step_right": (0, -1)}
TURNS = {"turn_left": 1, "quick_left": 1, "turn_right": -1, "quick_right": -1}


@dataclass
class Thing:
    name: str  # "the red ball"
    kind: str
    colour: str  # "" = it has the colour that such a thing has
    x: float
    y: float
    turned: float  # radians
    half: float  # so far it reaches from its middle, metres
    parts: list = field(default_factory=list)  # (type, size, place, turn about x y z, colour) of each piece


def _parts(kind: str, rgb: tuple) -> tuple[float, list]:
    """How far such a thing reaches, and what it is made of: x and y from its middle, z from the floor."""
    dark = tuple(0.55 * c for c in rgb)
    match kind:
        case "ball":
            return 0.045, [("sphere", (0.045,), (0, 0, 0.045), (0, 0, 0), rgb)]
        case "cube":
            return 0.05, [("box", (0.033, 0.033, 0.033), (0, 0, 0.033), (0, 0, 0), rgb)]
        case "cup":
            handle = [("capsule", (0.006, 0.014), (0.05, 0, z), (0, math.pi / 2, 0), rgb) for z in (0.03, 0.075)]
            return 0.06, [("cylinder", (0.038, 0.05), (0, 0, 0.05), (0, 0, 0), rgb),
                          ("cylinder", (0.033, 0.0005), (0, 0, 0.1005), (0, 0, 0), (0.18, 0.10, 0.05)), *handle,
                          ("capsule", (0.006, 0.022), (0.064, 0, 0.0525), (0, 0, 0), rgb)]
        case "bottle":
            return 0.035, [("cylinder", (0.033, 0.08), (0, 0, 0.08), (0, 0, 0), rgb),
                           ("ellipsoid", (0.033, 0.033, 0.03), (0, 0, 0.16), (0, 0, 0), rgb),
                           ("cylinder", (0.012, 0.02), (0, 0, 0.2), (0, 0, 0), rgb),
                           ("cylinder", (0.014, 0.009), (0, 0, 0.225), (0, 0, 0), (0.9, 0.9, 0.9))]
        case "book":
            return 0.12, [("box", (0.075, 0.105, 0.002), (0, 0, 0.002), (0, 0, 0), rgb),
                          ("box", (0.072, 0.101, 0.012), (0.001, 0, 0.016), (0, 0, 0), (0.93, 0.91, 0.85)),
                          ("box", (0.075, 0.105, 0.002), (0, 0, 0.03), (0, 0, 0), rgb),
                          ("box", (0.045, 0.012, 0.0004), (0, 0.03, 0.0324), (0, 0, 0), (0.95, 0.93, 0.85))]
        case "toy car":
            wheels = [("cylinder", (0.016, 0.007), (x, y, 0.016), (math.pi / 2, 0, 0), (0.05, 0.05, 0.05))
                      for x in (-0.042, 0.042) for y in (-0.033, 0.033)]
            return 0.08, [("box", (0.075, 0.032, 0.016), (0, 0, 0.032), (0, 0, 0), rgb),
                          ("box", (0.036, 0.027, 0.014), (-0.008, 0, 0.061), (0, 0, 0), (0.55, 0.72, 0.85)),
                          ("box", (0.034, 0.028, 0.003), (-0.008, 0, 0.077), (0, 0, 0), rgb), *wheels]
        case "slipper":  # a sole, round at both ends, and a cap over the toes that is open to the heel
            sole = [("cylinder", (0.040, 0.008), (-0.085, 0, 0.008), (0, 0, 0), dark), ("box", (0.08, 0.040, 0.008), (-0.005, 0, 0.008), (0, 0, 0), dark),
                    ("cylinder", (0.045, 0.008), (0.075, 0, 0.008), (0, 0, 0), dark),
                    ("ellipsoid", (0.10, 0.034, 0.004), (-0.02, 0, 0.0165), (0, 0, 0), tuple(0.5 + 0.5 * c for c in rgb))]
            cap = [("ellipsoid", (0.032, 0.036, 0.03), (0.092, 0, 0.012), (0, 0, 0), rgb)]
            for x, wide, high in ((0.0, 0.042, 0.052), (0.02, 0.044, 0.050), (0.04, 0.045, 0.045), (0.06, 0.044, 0.038), (0.08, 0.040, 0.030), (0.098, 0.030, 0.022)):
                arc = [(wide * math.cos(a), 0.012 + high * math.sin(a)) for a in np.linspace(0, math.pi, 8)]
                for (y1, z1), (y2, z2) in itertools.pairwise(arc):  # its middle, half its length, and its lean about x
                    cap.append(("capsule", (0.0115, math.hypot(y2 - y1, z2 - z1) / 2), (x, (y1 + y2) / 2, (z1 + z2) / 2),
                                (math.atan2(y1 - y2, z2 - z1), 0, 0), rgb))
            return 0.13, [*sole, *cap]
        case "cardboard box":
            return 0.17, [("box", (0.13, 0.10, 0.09), (0, 0, 0.09), (0, 0, 0), BROWN),
                          ("box", (0.1305, 0.018, 0.0906), (0, 0, 0.0905), (0, 0, 0), (0.78, 0.66, 0.47))]
        case "plant":
            leaves = [("ellipsoid", (0.10, 0.022, 0.012), (0.075 * math.cos(a), 0.075 * math.sin(a), 0.21 + 0.03 * (n % 3)),
                       (0, -0.7, a), LEAF) for n, a in enumerate(np.linspace(0, 2 * math.pi, 10)[:-1])]
            return 0.15, [("cylinder", (0.06, 0.06), (0, 0, 0.06), (0, 0, 0), (0.70, 0.33, 0.20)),
                          ("cylinder", (0.065, 0.01), (0, 0, 0.12), (0, 0, 0), (0.66, 0.30, 0.18)),
                          ("ellipsoid", (0.05, 0.05, 0.10), (0, 0, 0.2), (0, 0, 0), LEAF), *leaves]
        case "chair":
            legs = [("cylinder", (0.014, 0.22), (x, y, 0.22), (0, 0, 0), WOOD) for x in (-0.18, 0.18) for y in (-0.18, 0.18)]
            back = [("cylinder", (0.014, 0.23), (-0.18, y, 0.67), (0, 0, 0), WOOD) for y in (-0.18, 0.18)]
            return 0.28, [*legs, *back, ("box", (0.21, 0.21, 0.012), (0, 0, 0.45), (0, 0, 0), WOOD),
                          ("box", (0.01, 0.2, 0.05), (-0.18, 0, 0.8), (0, 0, 0), WOOD)]
        case "lamp":
            return 0.12, [("cylinder", (0.11, 0.01), (0, 0, 0.01), (0, 0, 0), (0.1, 0.1, 0.1)),
                          ("cylinder", (0.01, 0.55), (0, 0, 0.55), (0, 0, 0), (0.1, 0.1, 0.1)),
                          ("cylinder", (0.13, 0.1), (0, 0, 1.15), (0, 0, 0), (0.96, 0.9, 0.72))]
        case "bin":
            return 0.12, [("cylinder", (0.11, 0.14), (0, 0, 0.14), (0, 0, 0), GREY),
                          ("cylinder", (0.10, 0.0005), (0, 0, 0.2805), (0, 0, 0), (0.08, 0.08, 0.08))]
    raise ValueError(kind)


def _top(kind: str, size: tuple, at: tuple, turned: tuple, *_) -> float:
    """How high above the floor a piece of a thing reaches."""
    upright = abs(math.cos(turned[0]) * math.cos(turned[1]))
    return at[2] + {"capsule": size[0] + size[-1] * upright, "cylinder": size[-1] * upright + size[0] * (1 - upright)}.get(kind, size[-1])


def called(kind: str, colour: str) -> str:
    return f"the {colour} {kind}".replace("  ", " ")


class Room:
    """He begins at `start`. Every small thing has a twin in colour or shape somewhere, so that half a look is not enough."""

    def __init__(self, seed: int, things: int = 6) -> None:
        self.seed, dice = seed, random.Random(seed)
        self.start = (dice.uniform(-0.3, 0.3), dice.uniform(-0.3, 0.3), dice.uniform(-180, 180))
        shapes, inks = dice.sample(SMALL, 3), dice.sample(list(COLOURS), 3)
        pairs = [(shapes[0], inks[0]), (shapes[0], inks[1]), (shapes[1], inks[0]), (shapes[1], inks[2]), (shapes[2], inks[1])]
        big = dice.sample(BIG, 3)
        wanted = [*pairs[:max(2, things - 2)], *((kind, "") for kind in big[:2 if things > 3 else 1])]
        self.absent = [called(shapes[2], inks[0]), called(shapes[0], inks[2]), called(big[2], "")]  # near misses, and one that is none
        self.things: list[Thing] = []
        for kind, colour in wanted:
            half, parts = _parts(kind, COLOURS.get(colour, GREY))
            for _ in range(400):
                far = dice.uniform(0.45, 1.25) if kind in SMALL else dice.uniform(0.85, 1.45)
                way = dice.uniform(-math.pi, math.pi)
                x, y = self.start[0] + far * math.cos(way), self.start[1] + far * math.sin(way)
                if max(abs(x), abs(y)) < WALLS - 0.1 - half and all(
                        math.hypot(x - t.x, y - t.y) > half + t.half + 0.12 for t in self.things):
                    self.things.append(Thing(called(kind, colour), kind, colour, x, y, dice.uniform(0, 2 * math.pi), half, parts))
                    break
        self.wall = dice.choice(((0.80, 0.79, 0.75), (0.72, 0.78, 0.80), (0.84, 0.78, 0.68)))
        self.door = dice.choice("nesw")

    def named(self, name: str) -> Thing:
        return next(t for t in self.things if t.name == name)

    def far(self, thing: Thing | tuple[float, float], at: tuple[float, float, float]) -> tuple[float, float]:
        """From somebody there to the thing's middle, or to a place: metres, and degrees to the left of where they look."""
        x, y = (thing.x, thing.y) if isinstance(thing, Thing) else thing
        x, y = x - at[0], y - at[1]
        return math.hypot(x, y), (math.degrees(math.atan2(y, x)) - at[2] + 180) % 360 - 180

    def all_of_it(self) -> list[tuple[str, tuple[float, float], float]]:
        """What stands or hangs there: its name, the place of its middle, and how high its upper edge is."""
        out = [(t.name, (t.x, t.y), max(itertools.starmap(_top, t.parts))) for t in self.things]
        for side, a in SIDES.items():
            along, high, name = (0.5, 2.0, "the door") if side == self.door else (-0.4, 1.72, "a picture on the wall")
            out.append((name, (WALLS * math.cos(a) - along * math.sin(a), WALLS * math.sin(a) + along * math.cos(a)), high))
        return out

    def blocked(self, x: float, y: float) -> Thing | str | None:
        """What he would stand on, or walk into, with his middle there."""
        for t in self.things:
            if math.hypot(x - t.x, y - t.y) < t.half + HIS_HALF - 0.02:
                return t
        return "the wall" if max(abs(x), abs(y)) > WALLS - HIS_HALF else None


class Eyes:
    """His camera in the drawn room."""

    def __init__(self, room: Room) -> None:
        ensure_gl()  # before mujoco: it chooses its way to draw when it is imported
        import mujoco as mj

        self.mj, self.room = mj, room
        spec, types = mj.MjSpec(), {n: getattr(mj.mjtGeom, f"mjGEOM_{n.upper()}") for n in
                                    ("sphere", "box", "capsule", "cylinder", "ellipsoid", "plane")}
        spec.visual.global_.offwidth = spec.visual.global_.offheight = SIDE
        spec.visual.headlight.diffuse, spec.visual.headlight.ambient, spec.visual.map.znear = [0.25] * 3, [0.3] * 3, 0.005
        spec.visual.quality.shadowsize = 4096
        world, noise, off = spec.worldbody, np.random.default_rng(room.seed), {"contype": 0, "conaffinity": 0}
        for name, rgb, grain in (("carpet", (150, 143, 134), 16), ("wood", (124, 88, 56), 6)):
            size, again = WOOL if name == "carpet" else (256, 3)
            texture = np.clip(np.array(rgb) + noise.normal(0, grain, (size, size, 1)), 0, 255)
            if name == "wood":
                texture[::32] *= 0.72  # planks
            spec.add_texture(name=name, type=mj.mjtTexture.mjTEXTURE_2D, width=size, height=size, nchannel=3,
                             data=np.broadcast_to(texture, (size, size, 3)).astype(np.uint8).ravel().tolist())
            spec.add_material(name=name, texrepeat=[again] * 2, texuniform=True).textures[mj.mjtTextureRole.mjTEXROLE_RGB] = name
        world.add_geom(type=types["plane"], size=[6, 6, 0.1], material="wood", pos=[0, 0, -0.001])
        world.add_geom(type=types["box"], size=[CARPET, CARPET, 0.0005], material="carpet", **off)
        for side, a in SIDES.items():
            frame = world.add_body(name=f"wall_{side}", quat=[math.cos(a / 2), 0, 0, math.sin(a / 2)])
            frame.add_geom(type=types["box"], size=[0.02, WALLS + 0.02, 1.25], pos=[WALLS + 0.02, 0, 1.25], rgba=[*room.wall, 1], **off)
            frame.add_geom(type=types["box"], size=[0.008, WALLS, 0.04], pos=[WALLS - 0.008, 0, 0.04], rgba=[0.93, 0.93, 0.92, 1], **off)
            if side == room.door:
                frame.add_geom(type=types["box"], size=[0.012, 0.42, 1.0], pos=[WALLS - 0.012, 0.5, 1.0], rgba=[0.9, 0.88, 0.83, 1], **off)
                frame.add_geom(type=types["sphere"], size=[0.025, 0, 0], pos=[WALLS - 0.05, 0.17, 1.0], rgba=[0.6, 0.55, 0.4, 1], **off)
            else:
                frame.add_geom(type=types["box"], size=[0.008, 0.3, 0.22], pos=[WALLS - 0.008, -0.4, 1.5],
                               rgba=[*noise.uniform(0.2, 0.7, 3), 1], **off)
        for t in room.things:
            body = world.add_body(name=t.name, pos=[t.x, t.y, 0.0005], quat=[math.cos(t.turned / 2), 0, 0, math.sin(t.turned / 2)])
            for kind, size, at, (rx, ry, rz), rgb in t.parts:
                quat, q = np.zeros(4), np.zeros(4)
                mj.mju_euler2Quat(quat, np.array([rx, 0, 0]), "xyz")
                for euler in ([0, ry, 0], [0, 0, rz]):
                    mj.mju_euler2Quat(q, np.array(euler, float), "xyz")
                    out = np.zeros(4)
                    mj.mju_mulQuat(out, q, quat)
                    quat = out
                body.add_geom(type=types[kind], size=[*size, *[0] * (3 - len(size))], pos=list(at), quat=quat.tolist(),
                              rgba=[*rgb, 1], **off)
        world.add_light(pos=[0.7, 0.9, 2.3], dir=[-0.25, -0.35, -1], diffuse=[0.5] * 3, castshadow=True)
        world.add_light(pos=[-1.0, -0.6, 2.3], dir=[0.3, 0.2, -1], diffuse=[0.22] * 3, castshadow=False)
        world.add_camera(name="his", pos=[0, 0, 0.3], fovy=WIDE)
        self.model = spec.compile()
        self.data = mj.MjData(self.model)
        self.renderer = mj.Renderer(self.model, SIDE, SIDE)
        self.ids = {self.model.body(t.name).id: n for n, t in enumerate(room.things)}
        lens = neck.Lens.load()
        self.seat = lens.seat  # the camera looks further down than his head points: drawn along its own axes
        rays = lens.rays(np.stack(np.meshgrid(np.arange(640.0), np.arange(480.0)), -1).reshape(-1, 2)) @ self.seat
        flat = rays[:, :2] / rays[:, 2:] * (SIDE / 2 / math.tan(math.radians(WIDE / 2))) + SIDE / 2 - 0.5
        self.bend = [k.astype(np.float32).reshape(480, 640) for k in flat.T]
        self.dice = np.random.default_rng(room.seed)

    def see(self, at: tuple[float, float, float], pan: float = 0.0, tilt: float = 0.0, light: float = 1.0,
            names: bool = True) -> tuple[np.ndarray, np.ndarray | None]:
        """From his eyes when he stands there: the picture (BGR), and for each pixel the number of the thing in `room.things`
        that it shows, or -1."""
        mj, (x, y, heading) = self.mj, at
        c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        turned = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        self.model.cam_pos[0] = np.array([x, y, 0]) + turned @ seen_from(UPRIGHT, pan, tilt)
        right, down, ahead = (turned @ neck.attitude(UPRIGHT) @ neck.axes(pan, tilt) @ self.seat).T
        mj.mju_mat2Quat(self.model.cam_quat[0], np.stack([right, -down, -ahead], 1).ravel())
        mj.mj_forward(self.model, self.data)
        self.renderer.update_scene(self.data, camera="his")
        straight = self.renderer.render()[:, :, ::-1].astype(np.float32)
        picture = cv2.remap(straight, *self.bend, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        picture = np.clip(light * picture + self.dice.normal(0, 4.0, picture.shape), 0, 255).astype(np.uint8)
        if not names:
            return picture, None
        self.renderer.enable_segmentation_rendering()
        what, kind = np.moveaxis(self.renderer.render(), 2, 0)
        self.renderer.disable_segmentation_rendering()
        body = np.where(kind == mj.mjtObj.mjOBJ_GEOM, self.model.geom_bodyid[what], 0)
        which = np.full(body.shape, -1, np.int16)
        for number, n in self.ids.items():
            which[body == number] = n
        return picture, cv2.remap(which, *self.bend, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=-1)

    def close(self) -> None:
        self.renderer.close()


class _Teddyd:
    """What his body program would answer."""

    def __init__(self, he: He) -> None:
        self.he, self.jobs, self.last = he, itertools.count(1), None

    def call(self, op: str, timeout: float = 10.0, **more) -> dict:
        he = self.he
        match op:
            case "act":
                move, count, job = more["move"], more.get("count") or 1, next(self.jobs)
                watched = move in WAYS and not more.get("wait") and more.get("tilt_deg") is None
                self.last = he._walks(move, count, job) if watched else he._do(move, count, job)
                if (eyes := more.get("eyes")) and eyes.get("after") in (None, he.wish):
                    self.last["wish"] = he._comes_along(eyes.get("heading"), eyes.get("tilt_deg"), eyes.get("then_deg"))
                return {"job": self.last}
            case "steer":
                return he._steered(more.get("job"), more.get("count"), more.get("heading"))
            case "head":
                if more.get("after") in (None, he.wish):
                    he._look(more.get("pan_deg"), more.get("tilt_deg"))
                return {"head_deg": dict(he.goal), "wish": he.wish}
            case "state":
                return {"state": he._state() | {"newest_job": self.last["id"] if self.last else 0}}
            case "job":
                return {"job": self.last}
            case "stop":
                he.did.append(("stop", 1))
            case "moves":
                return {"moves": [{"name": n, "description": "", "source": "library", "ok": True, "ms": 2000} for n in he.can]}
            case "snapshot":
                path = run_dir() / "snap.jpg"
                path.write_bytes(cv2.imencode(".jpg", he.sees(), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
                return {"path": str(path), "head_deg": dict(he.head)}
        return {}

    def state(self, fresh: bool = False) -> dict:
        return self.call("state")["state"]

    def head(self, pan_deg: float = 0.0, tilt_deg: float = 0.0, ms: int = 0, stays: bool = False) -> dict:
        return self.call("head", pan_deg=pan_deg, tilt_deg=tilt_deg)["head_deg"]

    def snapshot(self) -> dict:
        return self.call("snapshot")

    def job(self, job_id: int | None = None) -> dict:
        if self.last is None:
            raise BodyError("nothing done yet")
        return self.last

    def stop(self, latch: bool = False) -> None:
        self.call("stop")

    def unlatch(self) -> None:
        pass

    def close(self) -> None:
        pass


class He(BodyClient):
    """Teddy in that room, for whatever works with a BodyClient. What he did is in `did`, where he is in `at`, how long his
    body would have been busy with it in `body_s`, what he walked into in `bumps`. It is all done at once, except for a walk that
    somebody watches (`Turning.act` with `enough`): that takes its time, and he can be steered. turned: he is on his cables, and
    has turned so far to the left since they were laid out. None: nothing holds him."""

    count_s = 1.05  # of such a walk

    def __init__(self, room: Room, eyes: Eyes | None = None, light: float = 1.0, turned: float | None = None) -> None:
        super().__init__()
        self._drawer = ThreadPoolExecutor(1)  # what draws belongs to the thread that has made it
        self.room, self.eyes, self.light = room, eyes or self._drawer.submit(Eyes, room).result(), light
        self.teddyd = _Teddyd(self)
        self.at, self.head = room.start, {"pan": 0.0, "tilt": 0.0}
        self.goal, self.goes = dict(self.head), neck.GOES  # where his head was told to go, and so much of that it goes aside
        self.wish = 0  # so often it was told
        self.did: list[tuple[str, int]] = []
        self.bumps: list[str] = []
        self.body_s, self.dice, self.moved_t = 0.0, random.Random(room.seed), time.monotonic()
        self.walks: dict | None = None  # the walk that somebody watches
        self.slid = 0.0, 0.0  # so much further his legs think he is, because he has pushed against something
        self.leash = None if turned is None else Leash(run_dir() / "tether.json", run_dir() / "leash.json")
        if self.leash:
            self.leash.reset()
            self.leash.turned = turned
        self.can = ["walk_forward", "walk_backward", "step_left", "step_right", "turn_left", "turn_right", "stand", "ready", "wave",
                    "point_left", "point_right", "point_forward_left", "point_forward_right", "bow", "clap", "arms_up"]
        self._picture, self._over, begun = self.sees(), threading.Event(), threading.Event()
        self._films = threading.Thread(target=self._camera, args=(begun,), daemon=True)
        self._films.start()
        begun.wait(5)

    def close(self) -> None:
        self._over.set()
        self._films.join()
        self._drawer.shutdown()

    def _place(self) -> tuple[float, float, float]:
        """Reckoned from where he was set down, which is all that his legs and his gyro know."""
        (x0, y0, turned), (x, y, heading) = self.room.start, self.at
        x, y = x + self.slid[0], y + self.slid[1]
        c, s = math.cos(math.radians(turned)), math.sin(math.radians(turned))
        return (x - x0) * c + (y - y0) * s, (y - y0) * c - (x - x0) * s, heading - turned

    def now(self) -> BodyState:
        return BodyState(t=time.time(), mono=time.monotonic(), heading=self.at[2], place=self._place(),
                         head=(self.head["pan"], self.head["tilt"]), battery_mv=12000, temps=(35,) * 16, joint_age=(0.0,) * 16,
                         idle_s=time.monotonic() - self.moved_t, flags=flags(busy=bool(walks := self.walks)),
                         job=walks["id"] if walks else 0)

    def sees(self) -> np.ndarray:
        return self._drawer.submit(self.eyes.see, self.at, self.head["pan"], self.head["tilt"], self.light, False).result()[0]

    def _camera(self, begun: threading.Event) -> None:
        """The newest picture again and again, where everything that wants to see looks for it, and what he feels."""
        writer, feels = EyeWriter("head", 640, 480), BodyFeedWriter()
        while not self._over.wait(0.02 if begun.is_set() else 0):
            feels.write(self.now())
            writer.write(self._picture, meta={"head_deg": self.head})
            begun.set()
        writer.close()
        feels.close()

    def _state(self) -> dict:
        return {"posture": "standing", "tilt_deg": 1.0, "busy": bool(self.walks), "stop_latched": False, "battery_mv": 12000,
                "heading_deg": round(self.at[2], 1), "camera": "ok", "torque_on": False,
                "head": {"locked": {}, "goal_deg": dict(self.goal), "head_deg": dict(self.goal), "wish": self.wish,
                         "head_revision": self.wish, "head_settled_at": self.moved_t,
                         "range_deg": {axis: [*ends] for axis, ends in neck.RANGE.items()}},
                "tether": self.leash.public() if self.leash else
                {"on": False, "turned_deg": round(self.at[2] - self.room.start[2], 1)}}

    def _look(self, pan: float | None, tilt: float | None) -> None:
        for axis, deg in (("pan", pan), ("tilt", tilt)):
            if deg is not None:
                low, high = neck.RANGE[axis]
                self.goal[axis] = round(min(high, max(low, float(deg))), 1)
                self.head[axis] = self.goal[axis] * (self.goes if axis == "pan" else 1)
        self.body_s, self.moved_t = self.body_s + 0.8, time.monotonic()
        self.did.append(("look", 1))
        self._picture = self.sees()
        self.wish += 1
        bus.publish("looked", {**self.head, "why": "", "wish": self.wish})

    def _comes_along(self, them: float | None, tilt: float | None, then: float | None) -> int:
        """His head while his feet turn him: it stays on them as far as his neck goes, or comes back ahead (`Neck.along`)."""
        aside, took = 0.0 if them is None else (them - self.at[2] + 180) % 360 - 180, self.body_s
        self._look(aside / self.goes if then is None else 0.0, tilt if then is None else then)
        self.did.pop()  # that was no look of its own, and took no longer
        self.body_s = took
        return self.wish

    def _may(self, move: str, count: int) -> Step:
        """What a count of it does to his cables."""
        if move not in self.can:
            raise BodyError(f"unknown move {move}")
        (ahead, left), side = WAYS.get(move, (0, 0)), TURNS.get(move, 0)
        does = Step(STEP_M * ahead, STEP_M * left, side * measured(move) if side else 0.0)
        if self.leash:
            try:
                self.leash.check(does, count)
            except ValueError as e:
                raise BodyError(str(e)) from None
        self.did.append((move, count))
        return does

    def _count(self, move: str, share: float = 1.0, to: float | None = None, pushes: bool = False) -> tuple[list[float], str]:
        """One count of a walk, or a share of it: cm ahead and to the left, and what was in the way. to: he goes round to this
        heading. pushes: what is in the way holds him, but his legs don't notice."""
        (x, y, heading), (ahead, left), went, hit = self.at, WAYS[move], [0.0, 0.0], ""
        for _ in range(round(20 * share)):
            steers = 0.0 if to is None else min(0.5, max(-0.5, (to - heading + 180) % 360 - 180))
            heading += self.dice.uniform(-0.25, 0.25) + steers
            step, a = measured(move) / 20 * self.dice.uniform(0.85, 1.1), math.radians(heading)
            dx, dy = step * (ahead * math.cos(a) - left * math.sin(a)), step * (ahead * math.sin(a) + left * math.cos(a))
            if (there := self.room.blocked(x + dx, y + dy)) and not self.room.blocked(x, y):
                hit = there if isinstance(there, str) else there.name
                if not pushes:
                    break
                self.slid = self.slid[0] + dx, self.slid[1] + dy
            else:
                x, y = x + dx, y + dy
            went = [went[0] + 100 * step * ahead, went[1] + 100 * step * left]
        self.at = (x, y, heading)
        return went, hit

    def _do(self, move: str, count: int, job: int) -> dict:
        does, began, went, turned, hit = self._may(move, count), self.at[2], [0.0, 0.0], 0.0, ""
        if move in WAYS:
            for _ in range(count):
                more, hit = self._count(move)
                went = [a + b for a, b in zip(went, more)]
                if hit:
                    self.bumps.append(hit)
                    break
            self.body_s += 0.6 * count + 1.2
        elif side := TURNS.get(move, 0):
            turned = side * measured(move) * count * self.dice.uniform(0.85, 1.12)
            self.body_s += (0.9 if move.startswith("turn_") else 0.4) * count + 1.2
        else:
            self.body_s += 3.0
        self.at = (*self.at[:2], self.at[2] + turned)
        return self._done(move, count, job, does, went, began, {"note": f"stopped: {hit} is in the way"} if hit else {})

    def _walks(self, move: str, count: int, job: int) -> dict:
        """One step after the other, two to a count, for whoever watches where he goes."""
        does, began = self._may(move, count), self.at[2]
        self.walks = {"id": job, "left": count, "heading": None}

        def walk() -> None:
            went, n, hit = [0.0, 0.0], 0, ""
            while self.walks["left"] > 0 and not self._over.wait(self.count_s / 2):
                more, there = self._count(move, 0.5, self.walks["heading"], pushes=True)
                if there and not hit:
                    self.bumps.append(there)
                went, n, hit, self._picture = [a + b for a, b in zip(went, more)], n + 0.5, there, self.sees()
                self.walks["left"] -= 0.5
            self.did[begun] = move, n
            self.body_s += 0.6 * n + 1.2
            self._done(move, math.ceil(n), job, does, went, began, {})

        begun = len(self.did) - 1
        threading.Thread(target=walk, daemon=True).start()
        return {"id": job, "skill": move, "state": "running"}

    def _steered(self, job: int | None, count: int | None, heading: float | None) -> dict:
        if not (walks := self.walks) or walks["left"] <= 0 or job not in (None, walks["id"]):
            raise BodyError("I'm not walking")
        walks |= {k: v for k, v in (("left", count), ("heading", heading)) if v is not None}
        return {"looks": False, "count": walks["left"], "heading": walks["heading"]}

    def _done(self, move: str, count: int, job: int, does: Step, went: list[float], began: float, more: dict) -> dict:
        self._picture, self.moved_t = self.sees(), time.monotonic()
        turned = self.at[2] - began
        if self.leash:
            self.leash.moved(does, count, 0.0, True, turned, way=At(went[0] / 100, went[1] / 100))
        self.walks, self.teddyd.last = None, {
            "id": job, "skill": move, "state": "done", "said": "", "went_cm": [round(v, 1) for v in went],
            "yaw_deg": round(turned, 1), "seconds": 0.0, "max_tilt_deg": 5.0, **more}
        bus.publish("moved", {"move": move, "job": job, "result": "done"})
        return self.teddyd.last


class _Asks(socketserver.StreamRequestHandler):
    """Somebody who talks to his body program, a line of JSON for each request."""

    def handle(self) -> None:
        for line in self.rfile:
            asked = json.loads(line)
            op, rid = asked.pop("op"), asked.pop("rid", None)
            try:
                says = {"ok": True, **self.server.he.teddyd.call(op, **asked)}
            except Exception as e:  # noqa: BLE001 - his body program tells whoever has asked, too
                says = {"ok": False, "error": str(e)}
            self.wfile.write((json.dumps({"rid": rid, **says}) + "\n").encode())


def main() -> None:
    ap = argparse.ArgumentParser(description="His body program and his camera in a drawn room, for whatever sees or walks.")
    ap.add_argument("room", nargs="?", type=int, default=3, help="the same number is the same room")
    ap.add_argument("--turned", type=float, default=0.0, metavar="DEG", help="so far he has turned to the left since his cables were "
                                                                            "laid out: 120 are the most to each side")
    ap.add_argument("--free", action="store_true", help="no cables hold him")
    ap.add_argument("--at", nargs=3, type=float, metavar=("X", "Y", "DEG"), help="somebody sets him down there: metres from the "
                                                                                 "middle of the room, and which way he looks")
    args = ap.parse_args()
    if not os.environ.get("TEDDYPI_RUN_DIR"):
        ap.error("it needs a folder of its own: export TEDDYPI_RUN_DIR=/tmp/playroom")
    room = Room(args.room)
    if args.at:
        room.start = tuple(args.at)
        if there := room.blocked(*args.at[:2]):
            ap.error(f"{getattr(there, 'name', there)} is there")
    run_dir().mkdir(parents=True, exist_ok=True)
    he = He(room, turned=None if args.free else args.turned)
    he.can += sorted({p.stem for p in (REPO_DATA_DIR / "moves").glob("*.json")} - set(he.can))
    Path(sock_path()).unlink(missing_ok=True)
    asks = socketserver.ThreadingUnixStreamServer(sock_path(), _Asks)
    asks.he, asks.daemon_threads = he, True
    threading.Thread(target=asks.serve_forever, daemon=True).start()
    print(f"He stands in a room with four walls, {2 * WALLS:.1f} m long each. What is there, from where he stands to its middle:")
    for name, place, high in room.all_of_it():
        far, left = room.far(place, he.at)
        print(f"  {name}: {far:.2f} m, {abs(left):.0f} degrees to his {'left' if left > 0 else 'right'}, up to {high:.2f} m above the floor")
    for a in SIDES.values():  # the place of each wall that is nearest to him
        ahead = WALLS - he.at[0] * math.cos(a) - he.at[1] * math.sin(a)
        left = room.far((he.at[0] + ahead * math.cos(a), he.at[1] + ahead * math.sin(a)), he.at)[1]
        print(f"  a wall: {ahead:.2f} m, {abs(left):.0f} degrees to his {'left' if left > 0 else 'right'}, all of it")
    print("That is all.", flush=True)
    bus.publish("felt.set_down", {"text": "I've been put down and I'm still again."}, src="teddyd")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        he.close()


if __name__ == "__main__":
    main()
