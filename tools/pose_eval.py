"""How well does a model read off his own picture what somebody does with their arms (motion/copying.py)? It looks at
drawn people, of whom every angle is known, through his own lens.

    uv run python tools/pose_eval.py                 # 16 people, half a minute; needs the simulator (docs/MOTION_LAB.md)
    uv run python tools/pose_eval.py --first 16      # 16 others, to see that a change was not made for the first ones
    uv run python tools/pose_eval.py --out FOLDER    # keeps pictures and answers there; with --draw it asks nobody
    TEDDYPI_MODEL_ARMS=claude:claude-haiku-5-5:low uv run python tools/pose_eval.py    # another model

"Off" is the angle between where their hand is, seen from their shoulder, and where his is then, in the mirror. "At best"
is what his arms would do if he had read everything rightly: they have fewer joints than ours.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from way_eval import NOISE, UPRIGHT, his_view

from teddypi.core.client import BodyError
from teddypi.lab.sim import ensure_gl
from teddypi.motion import copying
from teddypi.motion.around import View

ARMS = {  # degrees: how high the upper arm is (0 hangs, 90 level), how far ahead of the side, how far the elbow bends the
    # forearm, and where to (0 ahead, 90 up)
    "hangs": (8, 0, 10, 0), "to the side": (90, 0, 5, 0), "up and out": (138, 5, 10, 0), "straight up": (170, 20, 5, 0),
    "forearm up": (90, 0, 90, 90), "forearm down": (90, 0, 90, -90), "biceps": (92, 5, 125, 90), "wave": (70, 15, 115, 85),
    "hand on the hip": (48, -25, 95, -55), "ahead": (88, 85, 5, 0), "ahead and up": (125, 80, 10, 0),
    "salute": (85, 20, 135, 75), "low and out": (45, 5, 10, 0), "hand ahead": (15, 20, 85, 0)}
ANY_DEG = 8.0  # nobody holds an arm exactly like that
UPPER, FORE, HAND = 0.172, 0.148, 0.085  # of how tall they are


def unit(v) -> np.ndarray:
    return np.asarray(v, float) / np.linalg.norm(v)


def turned(v: np.ndarray, axis, deg: float) -> np.ndarray:
    a, k = math.radians(deg), unit(axis)
    return v * math.cos(a) + np.cross(k, v) * math.sin(a) + k * (k @ v) * (1 - math.cos(a))


def arm(high: float, ahead: float, bend: float, to: float) -> tuple[np.ndarray, np.ndarray]:
    """Where upper arm and forearm of a left arm point: ahead of them, to their left, up."""
    e, a, b = math.radians(high), math.radians(ahead), math.radians(bend)
    upper, inside = np.array([math.sin(e) * math.sin(a), math.sin(e) * math.cos(a), -math.cos(e)]), np.array([1.0, 0, 0])
    if np.linalg.norm(axis := np.cross((0, 0, -1), upper)) > 1e-6:
        inside = turned(inside, axis, high)
    return upper, unit(math.cos(b) * upper + math.sin(b) * turned(inside, upper, -to))


class Person:
    """Somebody who stands in front of him and faces him, more or less."""

    def __init__(self, seed: int) -> None:
        dice = np.random.default_rng(seed)
        self.tall, self.far, self.aside = dice.uniform(1.25, 1.9), dice.uniform(1.4, 2.0), dice.uniform(-0.2, 0.2)
        self.turn = math.radians(180 + dice.uniform(-12, 12))
        self.does = {side: str(dice.choice(list(ARMS))) for side in ("left", "right")}
        self.arms = {}
        for side, outward in (("left", 1), ("right", -1)):
            both = arm(*(angle + dice.normal(0, ANY_DEG) for angle in ARMS[self.does[side]]))
            self.arms[side] = tuple(way * (1, outward, 1) for way in both)
        self.shirt, self.trousers = dice.uniform(0.05, 0.9, 3), dice.uniform(0.05, 0.5, 3)
        self.skin = np.array([0.85, 0.65, 0.52]) * dice.uniform(0.45, 1.1)
        self.hair, self.sleeve = np.array([0.25, 0.17, 0.1]) * dice.uniform(0.3, 2.6), dice.uniform(0.35, 1.0)
        self.wall = np.clip(np.array([0.8, 0.78, 0.74]) * dice.uniform(0.6, 1.15, 3), 0, 1)

    def at(self, ahead: float, left: float, up: float) -> np.ndarray:
        """A place on them, in parts of how tall they are, in his world."""
        c, s = math.cos(self.turn), math.sin(self.turn)
        x, y = self.tall * ahead, self.tall * left
        return np.array([self.far + c * x - s * y, self.aside + s * x + c * y, self.tall * up])

    def mirrored(self) -> copying.Arms:
        """What his arms had to do to be like theirs."""
        c, s = math.cos(self.turn), math.sin(self.turn)
        theirs = {"left": self.arms["right"], "right": self.arms["left"]}
        ways = {side: [np.array([s * w[1] - c * w[0], s * w[0] + c * w[1], w[2]]) for w in both]
                for side, both in theirs.items()}
        return {side: (upper, fore) for side, (upper, fore) in ways.items()}

    def draw(self) -> np.ndarray:
        import mujoco as mj

        spec, kind, solid = mj.MjSpec(), mj.mjtGeom, {"contype": 0, "conaffinity": 0}
        world, tall = spec.worldbody, self.tall

        def limb(a, b, thick, colour):
            world.add_geom(type=kind.mjGEOM_CAPSULE, size=[thick * tall, 0, 0], fromto=[*a, *b],
                           rgba=[*np.clip(colour, 0, 1), 1], **solid)

        def ball(at, thick, colour):
            world.add_geom(type=kind.mjGEOM_SPHERE, size=[thick * tall, 0, 0], pos=at,
                           rgba=[*np.clip(colour, 0, 1), 1], **solid)

        def box(half, at, colour):
            world.add_geom(type=kind.mjGEOM_BOX, size=half, pos=at, rgba=[*colour, 1], **solid)

        world.add_geom(type=kind.mjGEOM_PLANE, size=[6, 6, 0.1], rgba=[0.5, 0.42, 0.34, 1])
        box([0.02, 5, 1.4], [3.4, 0, 1.4], self.wall)
        box([3, 5, 0.02], [1.5, 0, 2.7], (0.93, 0.92, 0.9))
        box([0.02, 0.45, 1.0], [3.37, 1.3, 1.0], (0.45, 0.3, 0.2))
        for side, y in (("left", 1), ("right", -1)):
            shoulder, hip = self.at(0, 0.115 * y, 0.8), self.at(0, 0.055 * y, 0.52)
            knee, foot = self.at(0, 0.06 * y, 0.285), self.at(0, 0.065 * y, 0.03)
            c, s = math.cos(self.turn), math.sin(self.turn)
            upper, fore = (np.array([c * w[0] - s * w[1], s * w[0] + c * w[1], w[2]]) for w in self.arms[side])
            elbow = shoulder + UPPER * tall * upper
            wrist = elbow + FORE * tall * fore
            limb(self.at(0, 0.065 * y, 0.77), self.at(0, 0.045 * y, 0.55), 0.062, self.shirt)
            limb(shoulder, self.at(0, 0.075 * y, 0.81), 0.036, self.shirt)
            limb(shoulder, shoulder + self.sleeve * (elbow - shoulder), 0.031, self.shirt)
            limb(shoulder, elbow, 0.026, self.skin)
            limb(elbow, wrist, 0.021, self.skin)
            limb(wrist, wrist + HAND * tall * fore, 0.024, self.skin * 0.95)
            limb(hip, knee, 0.046, self.trousers)
            limb(knee, foot, 0.034, self.trousers)
            limb(foot, foot + self.at(0.1, 0, 0) - self.at(0, 0, 0), 0.024, self.trousers * 0.5)
            ball(self.at(0.068, 0.02 * y, 0.94), 0.009, (0.05, 0.05, 0.08))
        limb(self.at(0.01, 0, 0.7), self.at(0.01, 0, 0.57), 0.075, self.shirt)
        limb(self.at(0, 0, 0.82), self.at(0.02, 0, 0.87), 0.03, self.skin)
        limb(self.at(0.01, 0, 0.92), self.at(0.01, 0, 0.94), 0.066, self.skin)
        ball(self.at(0.078, 0, 0.92), 0.012, self.skin * 0.9)
        ball(self.at(-0.012, 0, 0.945), 0.073, self.hair)
        world.add_light(pos=[0.8, 0.9, 2.4], dir=[0.4, -0.4, -1], diffuse=[0.45] * 3)
        return his_view(spec, copying.LOOKS_UP)


def hands(pose: dict[str, float]) -> dict[str, np.ndarray]:
    """Where his hands are then, seen from his shoulders."""
    out = {}
    for side, outward in (("left", 1), ("right", -1)):
        upper, fore = copying.points(-pose[f"{side}_shoulder_pitch"], outward * pose[f"{side}_shoulder_roll"],
                                     outward * pose[f"{side}_elbow"])
        out[side] = unit(copying.UPPER_MM * upper + copying.FORE_MM * fore) * (1, outward, 1)
    return out


def off(got: dict[str, np.ndarray], wanted: copying.Arms) -> dict[str, float]:
    theirs = {side: unit(copying.THEIR_UPPER * upper + (1 - copying.THEIR_UPPER) * fore)
              for side, (upper, fore) in wanted.items()}
    return {side: math.degrees(math.acos(np.clip(got[side] @ theirs[side], -1, 1))) for side in got}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--people", type=int, default=16)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--draw", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    ensure_gl()
    seeds = range(args.first, args.first + args.people)
    people, views = [Person(seed) for seed in seeds], []
    for seed, person in zip(seeds, people):
        grain = np.random.default_rng(seed).normal(0, NOISE, (480, 640, 3))
        views.append(View(np.clip(person.draw() + grain, 0, 255).astype(np.uint8), 0.0, UPRIGHT, copying.LOOKS_UP))
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(args.out / f"{seed:02}.jpg"), views[-1].bgr)
    if args.draw:
        return 0

    def look(seed: int, view: View) -> tuple[copying.Arms | None | str, float]:
        began = time.monotonic()
        try:
            said = copying.asked(view)
        except BodyError as e:
            return str(e), 0.0
        took = time.monotonic() - began
        if args.out:
            (args.out / f"{seed:02}.json").write_text(json.dumps(said))
        return copying.read(said, view), took

    with ThreadPoolExecutor(2) as pool:  # more do not run at once (mind/models.py)
        said = list(pool.map(look, seeds, views))
    all_, best, took = [], [], []
    for seed, person, (arms, seconds) in zip(seeds, people, said):
        wanted = person.mirrored()
        does = f"{seed:2} his left: {person.does['right']:16} his right: {person.does['left']:16}"
        if not isinstance(arms, dict):
            print(does, (arms or "saw nobody")[:150])
            continue
        wrong, least = off(hands(copying.joints(arms)), wanted), off(hands(copying.joints(wanted)), wanted)
        print(does, " ".join(f"{side} {wrong[side]:3.0f} off (at best {least[side]:2.0f})" for side in wrong))
        all_ += wrong.values()
        best += least.values()
        took.append(seconds)
    if all_:
        print(f"\nhalf of the hands are off by less than {np.median(all_):.0f} degrees (at best {np.median(best):.0f}), eight "
              f"of ten by less than {np.percentile(all_, 80):.0f} ({np.percentile(best, 80):.0f}); more than 45: "
              f"{sum(x > 45 for x in all_)} of {len(all_)}; one look takes {np.median(took):.1f} s")
    return 0 if all_ else 1


if __name__ == "__main__":
    sys.exit(main())
