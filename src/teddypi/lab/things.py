"""Something for his hands in the simulator: it stands on the floor before his toes, or somebody holds it out to him.

    hold = Handling(model_path(), CAN)
    trace, went = hold.do("pick_up", joints, worlds, cal, seed)      # his hands (motion/grip.py) in these worlds

`went` says for each of them how it went: RIGHT, or what went wrong. Whoever gives him something lets go as soon as he
has it, and in every other world somebody takes it from him while he holds it out. In the others nobody does, and he
puts it down. All that he knows of this is what his joints tell him.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from teddypi.motion import gait, grip

from .physics import Physics, Trace, Variant
from .sim import controller

RIGHT = "right"
FELL_DEG = 45
AHEAD_M, ASIDE_M, TURNED_DEG = 0.02, 0.008, 12  # up to so far from his toes; to one side and turned, one sigma
TOES_M = 0.058  # before the middle of his soles
GIVEN_M = 0.138, 0.25  # so far before that and so high somebody holds it out, between his open hands
LETS_GO_S, TAKES_S = 0.4, 2.0  # after he has it, after he has begun to hold it out
NOTICES_S = 2.0  # by then he should know that it is gone
AWAY_M_S = np.array([0, -0.10, 0.12])  # so quickly somebody takes it away
UP_M = 0.17  # with its middle that high he holds it, and it does not stand on the floor


@dataclass(frozen=True)
class Thing:
    """Metres and kilograms. Round ones are cans."""

    wide: float
    high: float
    kg: float
    round: bool = True
    grip: float = 0.5  # its friction


CAN = Thing(0.066, 0.115, 0.05)
CARTON = Thing(0.07, 0.12, 0.08, round=False, grip=0.45)
FOR = {"pick_up": CAN, "take": CARTON}


class Handling(Physics):
    """His world with such a thing in it, and somebody's hand that can hold it."""

    def __init__(self, path: Path, thing: Thing = CAN, threads: int | None = None) -> None:
        self.thing = thing
        super().__init__(path, threads, self._add)
        m = self.model
        self.at = self.q0 + int(m.jnt_qposadr[m.joint("thing").id])  # its place and how it is turned, in a state
        self.hand, self.holds = int(m.body("somebody").id), int(m.equality("somebody").id)

    def _add(self, spec) -> None:
        import mujoco as mj

        t, body, hand = self.thing, spec.worldbody.add_body(), spec.worldbody.add_body()
        body.name, body.pos = "thing", (0, -0.4, t.high / 2)
        body.add_freejoint().name = "thing"
        g = body.add_geom()
        g.name, g.mass = "thing", t.kg
        g.type = mj.mjtGeom.mjGEOM_CYLINDER if t.round else mj.mjtGeom.mjGEOM_BOX
        g.size = [t.wide / 2, t.high / 2, 0] if t.round else [t.wide / 2, t.wide / 2, t.high / 2]
        g.contype, g.conaffinity, g.condim, g.priority = 5, 5, 6, 2  # it touches his hands and the floor in its own way
        g.friction, g.solref, g.solimp[:3] = (t.grip, 0.01, 0.002), (0.01, 1.0), (0.7, 0.95, 0.004)
        hand.name, hand.mocap, hand.pos = "somebody", True, body.pos
        e = spec.add_equality()
        e.name, e.type, e.objtype = "somebody", mj.mjtEq.mjEQ_WELD, mj.mjtObj.mjOBJ_BODY
        e.name1, e.name2, e.active = "somebody", "thing", False
        e.data[:11] = [0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1]
        e.solref, e.solimp[:3] = (0.06, 1.0), (0.5, 0.9, 0.01)  # not a vice: a hand gives way
        for key in spec.keys:
            key.qpos, key.mpos, key.mquat = [*key.qpos, *body.pos, 1, 0, 0, 0], list(body.pos), [1, 0, 0, 0]

    def run(self, *args, **kw) -> Trace:
        trace = super().run(*args, **kw)
        self._now = trace.end  # `steer` goes frame by frame: this is where the thing is when he is asked for the next
        return trace

    def put(self, states: np.ndarray, ahead, aside, high, turned) -> None:
        """So far (m) before the middle of his soles and to his left, its own middle so high, turned by so many degrees
        [world]."""
        d, v = self.mj.MjData(self.model), self.v0 + int(self.model.jnt_dofadr[self.model.joint("thing").id])
        for state, *there, deg in zip(states, aside, -ahead, high, turned):
            d.qpos[:] = state[self.q0:self.v0]
            self.mj.mj_kinematics(self.model, d)
            soles = np.mean([d.site(f"{side}_ankle_roll_site").xpos[:2] for side in "lr"], 0)
            half = np.radians(deg) / 2
            state[self.at:self.at + 7] = *(there[:2] + soles), there[2], np.cos(half), 0, 0, np.sin(half)
            state[v:v + 6] = 0

    def do(self, name: str, joints: np.ndarray, worlds: list[Variant], cal=None,
           seed: int = 0) -> tuple[Trace, list[str]]:
        """joints [world, 16]: how he stands when he begins (radians, as his servos read them)."""
        rng, n, given = np.random.default_rng(seed), len(worlds), name == "take"
        models = [self.variant(w) for w in worlds]
        starts = self.settle(joints, worlds, models)
        ahead, high = GIVEN_M if given else (TOES_M + self.thing.wide / 2, self.thing.high / 2)
        self.put(starts, ahead + rng.uniform(0, AHEAD_M, n), rng.normal(0, ASIDE_M, n),
                 high + rng.normal(0, ASIDE_M, n) * given, rng.normal(0, TURNED_DEG, n))
        tries = [_Try(self, i, grip.Hands(grip.MOVES[name]), models[i], given, takes=i % 2 == 0) for i in range(n)]
        for i, m in enumerate(models):
            m.body_pos[self.hand], m.eq_active0[self.holds] = starts[i, self.at:self.at + 3], given
        trace = self.steer(starts, [t.beside(controller(t.hands, cal)) for t in tries], worlds, models, gait.FRAME_S,
                           most_s=60.0, settle_s=0.5, seed=seed)
        return trace, [t.went(trace) for t in tries]


@dataclass
class _Try:
    """One of these worlds, with somebody beside him."""

    physics: Handling
    i: int
    hands: grip.Hands
    model: object
    gives: bool
    takes: bool
    had_s: float = 0.0
    offered_s: float = 0.0
    high: float = 0.0  # where it is while he holds it out
    noticed_s: float = 0.0  # so long he goes on holding it out when it is gone

    def beside(self, step: Callable) -> Callable:
        def both(senses, dt: float):
            targets, m, p = step(senses, dt), self.model, self.physics
            self.had_s += dt * self.hands.has
            self.offered_s += dt * self.hands.offers
            thing = p._now[self.i, p.at:p.at + 3]
            if self.gives and self.had_s > LETS_GO_S:
                self.gives, m.eq_active0[p.holds] = False, False
            if self.hands.offers and not self.high and self.offered_s > 0.3:
                self.high = float(thing[2])
            if self.takes and self.offered_s > TAKES_S:
                if not m.eq_active0[p.holds]:
                    m.body_pos[p.hand], m.eq_active0[p.holds] = thing, True
                m.body_pos[p.hand] += AWAY_M_S * dt
                self.noticed_s += dt * self.hands.offers
            return targets

        return both

    def went(self, trace: Trace) -> str:
        """RIGHT, or what went wrong first."""
        p, became = self.physics, self.hands.became
        if not trace.tilt[self.i].max() < FELL_DEG:
            return "fell"
        if not self.offered_s:
            return "did not get it"
        if self.high < UP_M:
            return "only thought that he had it"
        if self.takes and self.offered_s > TAKES_S:
            return RIGHT if became == "taken" and self.noticed_s < NOTICES_S else "did not notice that it was taken"
        if became != "put down":
            return "let go of it"
        x, y = trace.end[self.i, p.at + 4:p.at + 6]
        stands = 1 - 2 * (x * x + y * y) > 0.95 and trace.end[self.i, p.at + 2] < p.thing.high / 2 + 0.01
        return RIGHT if stands else "knocked it over"
