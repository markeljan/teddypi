"""A floor that is not flat, in the simulator: low ridges, as a cable, a fold in the carpet or its edge.

    p = Uneven(model_path())                  # a Physics
    p.variant(replace(world, uneven=True))    # each of these worlds has its ridges somewhere else

He stands between them, and whatever way he goes he meets one with one of his first steps. What throws him there is not
a toe that gets caught. His sole tips on it, his joints give way and double that, and he goes over backward or ahead: a
gentle hill as high does it as often (2026-12-31).
"""

from __future__ import annotations

import math
from dataclasses import astuple
from pathlib import Path

import numpy as np

from .physics import Physics, Variant

SIDES, EACH = 4, 4  # before him, to his left, behind him and to his right, so many on each side
NEAR_M = 0.105, 0.13  # so far from the middle of his soles there is none yet, ahead and behind him, and to his sides
FIRST_M, NEXT_M = 0.08, (0.06, 0.15)  # the first one is so much further at most, and each so far from the next
THICK_M, SUNK_M = (0.002, 0.0055), 0.001  # so thick they are, and so deep they lie in the pile
ASKEW_DEG = 25  # they do not lie quite across his way
SOLES_M = 0.01  # in front of the middle of his torso


class Uneven(Physics):
    def __init__(self, path: Path, threads: int | None = None) -> None:
        super().__init__(path, threads, _ridges)
        self.ridges = np.array([self.model.geom(f"ridge{n}").id for n in range(SIDES * EACH)]).reshape(SIDES, EACH)

    def variant(self, v: Variant, base=None):
        """The same world always has the same ridges."""
        m, dice = super().variant(v, base), np.random.default_rng(abs(hash(astuple(v))))
        for side, ridges in enumerate(self.ridges if v.uneven else []):
            far = NEAR_M[side % 2] + np.cumsum([dice.uniform(0, FIRST_M), *dice.uniform(*NEXT_M, EACH - 1)])
            for g, at, askew, thick in zip(ridges, far, dice.uniform(-ASKEW_DEG, ASKEW_DEG, EACH), dice.uniform(*THICK_M, EACH)):
                turn = math.radians(90 * side + askew)  # to his left
                c, s = math.cos(turn / 2), math.sin(turn / 2)
                m.geom_size[g, 0] = thick / 2
                m.geom_pos[g] = at * math.sin(turn), -at * math.cos(turn) - SOLES_M, thick / 2 - SUNK_M
                m.geom_quat[g] = math.sqrt(0.5) * np.array([c, -s, c, s])
        return m


def _ridges(spec) -> None:
    import mujoco as mj

    for n in range(SIDES * EACH):
        g = spec.worldbody.add_geom()
        g.name, g.type, g.size = f"ridge{n}", mj.mjtGeom.mjGEOM_CAPSULE, [THICK_M[1] / 2, 0.6, 0]
        g.pos, g.quat = (0, 0, -1), (1, 1, 0, 0)  # not as the world lies, or MuJoCo takes it for one that never moves
        g.contype, g.conaffinity, g.condim, g.friction = 5, 5, 4, (0.5, 0.005, 0.0001)
    spec.option.disableflags |= mj.mjtDisableBit.mjDSBL_MIDPHASE  # what lies somewhere else in every world has no tree
