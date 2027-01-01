"""He finds better steps by himself.

How he walks and turns is a row of numbers (motion/gait.py): how long a step takes, how far a foot comes up, how far his
weight goes over. While he dreams (dream.py) he tries others in his head, a few seconds at a time and one kind of step
after the other: fourteen rows around the best that he knows, each in eight of the worlds he may really be in
(worlds.Belief), and three of these have thrown him before. The better half of the rows says where he looks next (a
separable CMA-ES, Ros and Hansen 2008).

What has come of that meets his usual steps in worlds that neither has seen, and in every fourth of these cables and
folds lie on the floor (uneven.py). When it gets him on more quickly, or more surely, and throws him no more often, it
goes through the check of every everyday move (check.py) and is a move of his own, `new_walk_forward`. So far it is only
dreamed: when he is asked to practise he walks with both on his carpet, by turns (practice.py, contest.py). If it is the
better one there too, it is `my_walk_forward` and how he walks from then on (motion/usual.py). When somebody improves
his walk or the simulator, it goes through that check again. Where it does not pass any more he goes half the way back
to how he was made, and only then gives it up.
"""

from __future__ import annotations

import copy
import functools
import logging
import math
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from teddypi.core import bus
from teddypi.core.files import keep, kept
from teddypi.core.paths import user_dir
from teddypi.motion import gait, usual
from teddypi.motion.library import REPO_DATA_DIR
from teddypi.teddyd.record import SELDOM

from .check import STEPS, check, walked
from .gate import FALL_DEG
from .moves import MoveError, file_digest, read_file
from .physics import SIDS, Trace
from .sim import World
from .uneven import Uneven
from .vary import Changes

log = logging.getLogger(__name__)
MOVES = REPO_DATA_DIR / "moves"
NEW, MINE = "new", "my"  # new_walk_forward is only dreamed so far, my_walk_forward has won on his carpet
WISH = "wish"  # how somebody wants him to walk (`stretched`)
ROWS, WORLDS, HARD = 14, 8, 3  # rows of numbers in a round, worlds for each of them, and how many of these are hard
FALL = 12.0  # what a fall costs, in walks as he does them now
GOES_ON = 80.0  # mm at most after a stop: where his cables end his body program leaves him 10 cm (teddyd/leash.py)
FIRST, ROUNDS = 0.08, 24  # how far he looks to begin with, as a share of what a number may be; rounds until he judges
MEETS, COUNTS = 64, (3, 1, 5)  # worlds in which two rows meet, for each of these counts
AGAIN = 3  # so many times at most, when the better one has fallen a little more often: that may be chance
MEET_SEED, APART = 1_000_000, 500  # no search has seen these worlds, and every meeting has others
BETTER, SURE = 0.05, 2.5  # so much better it has to be, and so many times more than chance would explain
WAIT_S = 0.5  # between two looks whether the check is over
OPEN = 0.5  # the share of the worlds that he would guess knowing nothing: the check has only those
SHORT, LONGER = 0.5, 0.07  # the shortest steps that somebody may ask for, and what nobody would call longer
LIKELY = (1.4, 1 / 1.4, 1.25, 0.8, 2.0, 0.5)  # "bigger steps", "slower", "a bit bigger" ... (voice/changes.py)
ORDER = [i for pair in zip(range(WORLDS // 2), range(WORLDS // 2, WORLDS)) for i in pair]  # of these two kinds by turns
# Those of eight worlds in which the floor is not flat, one of each kind, when he judges. Looking for better steps there
# too, he found slower ones that fell over cables as often (60 and 68 of 192, his usual ones 34; 2026-12-31)
UNEVEN = 1, 5

# What the numbers may be. A walk is calm, a step a second as he counts them aloud, and the quick one is quick.
WALKS = {"period": (0.9, 1.4), "height": (168, 204), "out": (46, 60), "ahead": (-2, 20), "lean": (-4, 6),
         "lean_speed": (0, 9), "sway": (10, 42), "sway_lead": (-0.05, 0.09), "rock": (0.5, 1.5), "dwell": (1, 2),
         "lift": (10, 36), "swing": (0.24, 0.46), "push": (0, 7), "hip_out": (0, 7), "ankle_out": (-4, 4),
         "arms": (4, 22), "roll_p": (0, 0.3), "roll_d": (0, 0.06), "pitch_p": (-0.1, 0.1), "pitch_d": (0, 0.05),
         "ankle_share": (0, 6), "level_rate": (0.15, 0.8), "level_at": (-2, 2), "side_level": (0, 5)}
TWISTS = {"height": (165, 205), "out": (50, 66), "ahead": (0, 20), "lean": (-4, 6), "most": (12, 26), "first": (4, 20),
          "grip": (0.5, 1), "first_s": (0.15, 0.5), "twist_s": (0.2, 0.5), "last_s": (0.15, 0.5), "rise_at": (0, 0.6),
          "rise_s": (0.4, 1.3), "calm": (2, 14), "choose": (0, 10), "shift_s": (0.05, 0.4), "swing_s": (0.2, 0.6),
          "back_s": (0, 0.4), "over_at": (0, 0.2), "over_s": (0.12, 0.5), "home_at": (-0.3, 0.2), "home_s": (0.15, 0.6),
          "sway": (0.3, 1), "follow": (0, 1.3), "lift": (10, 36), "push": (0, 7), "hip_out": (0, 9),
          "ankle_out": (-4, 4), "edge": (-5, 20), "arms": (-30, 30), "roll_p": (0, 0.3), "roll_d": (0, 0.06),
          "pitch_p": (-0.1, 0.1), "pitch_d": (0, 0.05), "ankle_share": (0, 6), "level_share": (0.2, 1),
          "level_rate": (0.15, 0.8), "level_at": (0, 2), "side_level": (0, 5)}


@dataclass(frozen=True)
class Kind:
    """One kind of step: the moves that have the same numbers, and what these may be."""

    moves: tuple[str, ...]
    numbers: dict[str, tuple[float, float]]
    says: str
    longest: float = 1.8  # so many times as long as he was made to take them, and he still passes the check

    def of(self, path: Path) -> dict[str, float]:
        """What these numbers are in this move file."""
        walk = gait.made(read_file(path))
        all_ = walk.twists if isinstance(walk, gait.Pivot) else walk.spinning if walk.seconds is None else walk.walking
        return {k: getattr(all_, k) for k in self.numbers}


KINDS = {
    "walk": Kind(("walk_forward",), WALKS | {"stride": (0.8, 2), "starts": (1, 6), "stops": (1, 5), "slip": (0.6, 1)},
                 "walk ahead", longest=1.6),
    "turn": Kind(("quick_left", "quick_right"), TWISTS, "turn"),  # as he always turns (motion/around.py)
    "walk_back": Kind(("walk_backward",), WALKS | {"stride": (0.8, 2), "back_slip": (0.5, 1)}, "walk backward"),
    "walk_fast": Kind(("walk_fast",), WALKS | {
        "period": (0.45, 0.9), "stride": (0.6, 1.6), "max_forward": (80, 220), "slip": (0.6, 1), "starts": (1, 6),
        "stops": (1, 5), "rises": (0.5, 3), "step_p": (0, 1), "step_d": (0, 0.15)}, "walk fast", longest=1),
    "side_step": Kind(("step_left", "step_right"), WALKS | {"stride": (0.8, 2.5), "side_slip": (0.35, 0.9),
                                                            "side_wide": (0, 18)}, "step sideways", longest=1),
    "slow_turn": Kind(("turn_left", "turn_right"), WALKS | {
        "max_turn": (6, 20), "turn_slip": (0.2, 0.7), "turn_by": (0.3, 1), "turn_wide": (0, 14), "creep": (0, 4)},
        "turn step by step"),
}


class Search:
    """Where he looks for better numbers of one kind of step: around `mean`, each number from 0, the least it may be, to
    1, and so `wide` to every side."""

    def __init__(self, kind: Kind, begin: dict[str, float], ever: int = 0) -> None:
        """ever: rounds in earlier searches, so that this one has other dice and other worlds."""
        self.kind, self.ever = kind, ever
        self.low, self.high = np.array(list(kind.numbers.values()), float).T
        self.mean = np.clip((np.array([begin[k] for k in kind.numbers]) - self.low) / (self.high - self.low), 0, 1)
        self.var, self.sigma, self.rounds = np.ones(len(self.mean)), FIRST, 0
        self.path, self.drift = np.zeros(len(self.mean)), np.zeros(len(self.mean))

    @property
    def seed(self) -> int:
        return self.ever + self.rounds

    def numbers(self, x: np.ndarray | None = None) -> dict[str, float]:
        """A row of them, as a move file has it. None: the best he knows."""
        at = self.low + (self.high - self.low) * (self.mean if x is None else x)
        return {k: float(f"{v:.4g}") for k, v in zip(self.kind.numbers, at)}

    def rows(self) -> np.ndarray:
        """What he tries in this round. The same ones when he is asked again, also after a restart."""
        dice = np.random.default_rng(self.seed).standard_normal((ROWS, len(self.mean)))
        return np.clip(self.mean + self.sigma * np.sqrt(self.var) * dice, 0, 1)

    def learn(self, rows: np.ndarray, costs: np.ndarray) -> None:
        n, half = len(self.mean), ROWS // 2
        w = math.log(half + 0.5) - np.log(np.arange(1, half + 1))
        w /= w.sum()
        few = 1 / (w ** 2).sum()
        far = (rows[np.argsort(costs)[:half]] - self.mean) / self.sigma
        step = w @ far
        self.mean = self.mean + self.sigma * step
        keeps, holds = (few + 2) / (n + few + 5), 4 / (n + 4)
        self.path += -keeps * self.path + math.sqrt(keeps * (2 - keeps) * few) * step / np.sqrt(self.var)
        self.drift += -holds * self.drift + math.sqrt(holds * (2 - holds) * few) * step
        one = 2 / ((n + 1.3) ** 2 + few) * (n + 2) / 3
        all_ = min(1 - one, 2 * (few - 2 + 1 / few) / ((n + 2) ** 2 + few) * (n + 2) / 3)
        self.var = (1 - one - all_) * self.var + one * self.drift ** 2 + all_ * (w @ far ** 2)
        by_chance = math.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))
        self.sigma = min(0.3, self.sigma * math.exp(keeps / (1 + keeps) * (np.linalg.norm(self.path) / by_chance - 1)))
        self.rounds += 1

    def to_json(self) -> dict:
        return {"numbers": list(self.kind.numbers), "rounds": self.rounds, "sigma": self.sigma,
                **{k: getattr(self, k).round(5).tolist() for k in ("mean", "var", "path", "drift")}}

    def recall(self, row: dict) -> bool:
        """Go on where he was, if it was about these numbers."""
        if row.get("numbers") == list(self.kind.numbers):
            self.rounds, self.sigma = row["rounds"], row["sigma"]
            self.mean, self.var, self.path, self.drift = (np.array(row[k]) for k in ("mean", "var", "path", "drift"))
        return self.rounds > 0


def cleared(trace: Trace) -> np.ndarray:
    """How far his feet really come up, in mm: the lowest edge of the sole, in the lower quarter of all steps [run]. A
    step is where one knee is told to bend more than the other. On his carpet a foot that hardly comes up scrapes, and
    then he turns on it (2026-12-28)."""
    p, late = trace.p, round(0.1 / trace.p.dt)
    hx, hy, _ = p.sole_half
    up = lambda what: trace[what][..., 2]  # noqa: E731
    low = np.stack([up(f"{s}_pos") - hx * np.abs(up(f"{s}_x")) - hy * np.abs(up(f"{s}_y")) for s in "lr"], -1)
    low = 1000 * (low - np.minimum.accumulate(low[:, :1], 1))
    hip, knee = ([SIDS.index(left), SIDS.index(left + 8)] for left in (4, 3))
    out = np.zeros(len(low))
    for i, q in enumerate(trace.programs):
        thigh, shank = np.abs(q.goals[:, hip]), np.abs(q.goals[:, knee]) - np.abs(q.goals[:, hip])
        long = gait.THIGH * np.cos(thigh) + gait.SHANK * np.cos(shank)
        lifts = long[:, ::-1] - long  # mm each foot is told to be above the other one
        in_air = lifts > 0.6 * max(1.0, lifts.max())
        peaks = []
        for foot in (0, 1):
            edges = np.flatnonzero(np.diff(np.r_[0, in_air[:, foot].astype(int), 0]))
            peaks += [low[i, q.ends[a] - 1:q.ends[b - 1] + late, foot].max() for a, b in zip(edges[::2], edges[1::2])]
        out[i] = np.percentile(peaks, 25) if peaks else 0.0
    return out


def measured(went: np.ndarray, seconds: np.ndarray, tilt: np.ndarray, usual: dict,
             asked: float | None) -> dict[str, np.ndarray]:
    """What walks cost, by what his body can measure too: where each has taken him (mm ahead, mm to the left, degrees to
    the left), how long it took and how far he leaned. `slow` is -1 for one that is as quick as his everyday steps are in
    the check (`verified` in their file); what else is wrong with it comes on top. asked: degrees, a turn."""
    travel = usual["travel"]
    usually = np.array([1000 * travel["forward_m"], 1000 * travel["left_m"], travel["turn_deg"]])
    main = 2 if asked else int(np.argmax(np.abs(usually[:2])))
    way = went[:, main] * np.sign(usually[main])
    if asked:
        way = np.minimum(way, abs(asked))
    aside = np.abs(went[:, 1 - main]) if main < 2 else np.hypot(went[:, 0], went[:, 1])
    return {"slow": -np.nan_to_num(way / seconds / (abs(usually[main]) / usual["seconds"])),
            "leans": 0.03 * over(tilt, 14), "turned": 0.02 * over(np.abs(went[:, 2] - (asked or 0.0)), 6),
            "aside": 0.004 * over(aside, 20)}


def goes_on(trace: Trace, g: gait.Gait) -> np.ndarray:
    """How far he still goes when he is told to stop, in mm [run]. He slows down evenly over `stops` steps, so he gets half
    as far as at his best pace. When he was really told so in the middle of a long walk (2026-12-29, six rows in 48 worlds
    each), one in ten got about that far and the others less."""
    period, feet = round(g.period / trace.p.dt), (trace["l_pos"] + trace["r_pos"])[..., :2] / 2
    count = np.linalg.norm(feet[:, period:] - feet[:, :-period], axis=-1).max(1, initial=0.0)
    return 1000 * count * max(1, round(g.stops)) / 4


def judge(trace: Trace, rows: list[dict], verdicts: list[dict], usual: dict,
          walk: gait.Walk | gait.Pivot) -> tuple[np.ndarray, np.ndarray]:
    """The sum of that for walks in his head, with what only the simulator knows: how far his feet come up, how much he
    rocks, whether his servos can do it, and how soon he can stop. A fall costs FALL. And how quick he was."""
    asked = walk.heading if walk.seconds is None else None
    went = np.array([[1000 * r["forward_m"], 1000 * r["left_m"], r["yaw_deg"]] for r in rows], float)
    tilt = np.array([r["max_tilt_deg"] for r in rows])
    parts = measured(went, np.array([q.ends[-1] for q in trace.programs]) * trace.p.dt, tilt, usual, asked)
    ahead, steady = np.degrees(np.arctan2(trace.up[..., 2], -trace.up[..., 0])), round(0.5 / trace.p.dt)
    rocks = np.array([ahead[i, steady:q.ends[-1]].std() for i, q in enumerate(trace.programs)])
    cost = (sum(parts.values()) + 0.08 * over(8.0, cleared(trace)) + 0.08 * over(rocks, 2.5)
            + 4 * over(np.array([r["torque_saturation_s"] for r in rows]), 0.14)
            + 0.5 * np.array([not v["passed"] for v in verdicts]))
    if asked is None:
        cost = cost + 0.05 * over(goes_on(trace, walk.walking), GOES_ON)
    return np.where((tilt > FALL_DEG) | ~trace.finite, FALL, np.nan_to_num(cost, nan=FALL)), -parts["slow"]


def over(x: np.ndarray, most: float) -> np.ndarray:
    return np.maximum(0.0, x - most)


def total(costs: np.ndarray) -> float:
    """Of all worlds, and the worst quarter of them counts more."""
    return float(costs.mean() + 0.3 * np.sort(costs)[-max(1, len(costs) // 4):].mean())


class Steps:
    """All of that, a little at a time (`think`), for whoever has computing time to spare. What he knows lasts in a
    file, so he goes on where he was after somebody has switched him off."""

    def __init__(self, world, cal, belief, root: Path) -> None:
        self.world, self.cal, self.belief, self.path = world, cal, belief, root / "steps.json"
        self.about: str | None = None  # the kind of step he thinks about
        self.until = math.inf
        self.tried = 0  # walks in his head since he woke up
        self._work: Generator[None, None, dict | None] | None = None

    def think(self, about: str | None = None, until: float = math.inf) -> dict | None:
        """A second or two of it, about this kind of step or the one that is due. Returns what he has found when that
        has just become a move of his. None: he is not that far yet. until (time.monotonic): then he looks what has come
        of it."""
        self.until = until
        if self._work is None or about not in (None, self.about):
            self.about = about or self._due()
            self._work = self._better(self.about, asked=about is not None)
        try:
            return next(self._work)
        except StopIteration as end:
            self._work = None
            return end.value

    @property
    def over(self) -> bool:
        """He is through with it for now, whatever has come of it."""
        return self._work is None

    @functools.cached_property
    def _floors(self) -> World:
        """The simulator, in which not every floor is flat."""
        world = copy.copy(self.world)
        world.physics = Uneven(world.path, world.physics.threads)
        return world

    def _due(self) -> str:
        """The one that he has begun, or else the one he has not thought about for longest. What an update has made
        doubtful comes first, and where somebody has said how he is to walk he looks for nothing better by himself."""
        known = kept(self.path, {})
        return min(KINDS, key=lambda k: (not self._doubtful(k), bool(wishes(k)), known.get(k, {}).get("done", 0.0)))

    @staticmethod
    def _doubtful(about: str) -> dict[str, dict[str, dict]]:
        """What is not as he was made and has not passed the check as he walks now, in the simulator of today, as
        {MINE: its files}."""
        today, out = read_file(MOVES / "stand.json")["verified"]["simulator"], {}
        names = {who: [f"{who}_{move}" for move in KINDS[about].moves] for who in (MINE, NEW)} | {WISH: wishes(about)}
        for who, those in names.items():
            paths = [p for name in those if (p := user_dir() / "moves" / f"{name}.json").exists()]
            if paths and not (len(paths) == len(those) and all(
                    usual.holds(p) and read_file(p)["verified"].get("simulator") == today for p in paths)):
                out[who] = {p.stem: read_file(p) for p in paths}
        return out

    def _better(self, about: str, asked: bool) -> Generator[None, None, dict | None]:
        kind, updated = KINDS[about], False
        for who, files in self._doubtful(about).items():
            his = not files.keys().isdisjoint(usual.wanted().values())  # not what he has given up
            whole = who == WISH or len(files) == len(kind.moves)
            if whole and (yield from self._checked(files)):
                updated |= his
                continue
            # Since he steers with his soles he walks at full speed all the time. The way that had won on his carpet asked too
            # much of his joints then, in 9 of 64 worlds, and would have been gone. Half the way back it was still 20 % quicker
            # than how he was made, and passed in 61 (2026-12-31)
            if whole and his and who == MINE and (half := _half_back(kind, files)) and (yield from self._checked(half)):
                updated = True
                text = (f"My own way to {kind.says} did not hold up any more after my last update. Half the way back to how I "
                        "was made it does, so that is how I do it now.")
                bus.publish("learned", {"what": about, "text": text})
                continue
            for name in files:
                (user_dir() / "moves" / f"{name}.json").unlink(missing_ok=True)
            if his:
                text = f"My own way to {kind.says} does not hold up any more. I do it again the way I was made with."
                bus.publish("learned", {"what": about, "text": text})
        if wishes(about) and not asked:
            return None
        if usual.of(kind.moves[0]) == f"{NEW}_{kind.moves[0]}":  # somebody did not want to wait for his body to try it
            take(about)
        known = kept(self.path, {}).get(about, {})
        if updated:  # what somebody has improved in how he walks may be better than his own way by now
            was_made = kind.of(MOVES / f"{kind.moves[0]}.json")
            if found := (yield from self._offers(about, was_made, known.get("ever", 0), made=True)):
                return found
        row = read_file(best(kind.moves[0]))
        search = Search(kind, kind.of(best(kind.moves[0])), known.get("ever", 0))
        if "search" in known and known.get("from") == row.get("numbers", {}):
            search.recall(known["search"])
        hard = known.get("hard", [])  # [seed, which one]: worlds that have thrown him with some rows, not with all
        while search.rounds < ROUNDS and time.monotonic() < self.until:
            seed, rows, costs = search.seed, search.rows(), []
            some = [[seed, i] for i in ORDER[:WORLDS - len(hard[:HARD])]] + hard[:HARD]
            for x in rows:
                costs.append(self._costs(kind.moves[seed % len(kind.moves)], search.numbers(x), some, seed)[0])
                yield None
            fell = (np.array(costs) >= FALL).sum(0)
            search.learn(rows, np.array([total(c) for c in costs]))
            hard = hard[HARD:] + [w for w, n in zip(some, fell) if 1 < n < ROWS - 1]
            known |= {"from": row.get("numbers", {}), "search": search.to_json(), "hard": hard}
            self._keep(about, known)
        found = (yield from self._offers(about, search.numbers(), search.seed)) if search.rounds else None
        if found or search.rounds >= ROUNDS:
            self._keep(about, {"done": time.time(), "ever": search.seed})
        return found

    def _offers(self, about: str, numbers: dict[str, float], seed: int,
                made: bool = False) -> Generator[None, None, dict | None]:
        """Steps with these numbers meet the best he has. Better ones are a move of his from now on, and wait for his
        carpet. seed: which worlds they meet in. made: they are how he was made to walk."""
        kind, where = KINDS[about], MEET_SEED + 2 * APART * seed
        how = yield from self._meet(kind, numbers, where)
        if not how["better"] and how["gain"] > BETTER and not made:
            # Quicker, but they throw him more often: the last rounds have gone too far. Half the way there he was still
            # quicker by 44 % and fell 3 times in 576 worlds, all the way 20 times, and the usual way 9 (2026-12-29)
            numbers = between(numbers, kind.of(best(kind.moves[0])))
            how = yield from self._meet(kind, numbers, where + APART)
        if not how["better"]:
            return None
        if last := read_file(best(kind.moves[0])).get("found") if about in waiting() else None:
            how["quicker"] = round((1 + how["quicker"] / 100) * (100 + last["quicker"])) - 100  # than his usual steps
        row = {"numbers": numbers, "author": "dream", "found": how | {"made": made},
               "description": f"{kind.says} my own way, {_quicker(how['pace'])} I was made to"}
        if not (yield from self._checked({f"{NEW}_{m}": {"gait": read_file(best(m))["gait"]} | row for m in kind.moves})):
            return None
        new = self.found(about)
        bus.publish("skill_saved", {"name": new["name"], "description": new["says"], "source": "dream"})
        return new

    def _keep(self, about: str, row: dict) -> None:
        keep(self.path, kept(self.path, {}) | {about: row})

    def _costs(self, move: str, numbers: dict[str, float] | None, some: list, seed: int,
               count: int = STEPS, uneven: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """What this move costs with these numbers in some worlds, [seed, which one], and its pace. None: as he does it
        best so far. uneven: the floor is not flat in some of them."""
        row = read_file(best(move))
        if numbers is not None:
            row = {"gait": row["gait"], "numbers": numbers}
        count *= 2 if row["gait"].startswith("quick") else 1
        walk = gait.made(row, count)
        drawn = {k: self.belief.worlds(WORLDS, k, OPEN) for k in {k for k, _ in some}}
        worlds = [replace(drawn[k][i], uneven=uneven and i in UNEVEN) for k, i in some]
        self.tried += len(some)
        return judge(*walked(self._floors if uneven else self.world, row, self.cal, worlds, seed, count),
                     read_file(MOVES / f"{move}.json")["verified"], walk)

    def _meet(self, kind: Kind, numbers: dict[str, float], seed: int) -> Generator[None, None, dict]:
        """The best he has and what he has found now, in worlds that neither has seen: with a few steps, with one and
        with many. Returns how they did."""
        was, now, once = [], [], MEETS // WORLDS
        for k in range(1, AGAIN * once + 1):
            for count in COUNTS:
                seed += 1
                some = [[seed, i] for i in range(WORLDS)]
                for move in kind.moves:
                    was.append(self._costs(move, None, some, seed, count, uneven=True))
                    yield None
                    now.append(self._costs(move, numbers, some, seed, count, uneven=True))
                    yield None
            how = compared(*(np.concatenate(x, 1) for x in (was, now)))
            if (k >= once // 4 and how["worse"] or k in (once // 4, once) and how["gain"] < BETTER
                    or k % once == 0 and how["better"]):
                break  # it is clear, so he need not walk on
        log.info("%s: %s", kind.says, how)
        return how

    @staticmethod
    def _checked(rows: dict[str, dict]) -> Generator[None, None, bool]:
        """The check of an everyday move (check.py) for these files, in a process of its own that gets only the time
        nobody else wants. Returns whether all of them hold; then they are among his moves."""
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f"{name}.json" for name in rows]
            for path, row in zip(paths, rows.values()):
                keep(path, {k: v for k, v in row.items() if k != "verified"})
            asks = [sys.executable, "-m", "teddypi.lab.cli", "check", "--write", "--idle", *map(str, paths)]
            check = subprocess.Popen(asks, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                while check.poll() is None:
                    time.sleep(WAIT_S)
                    yield None
            finally:
                check.kill()
                check.wait()
            done = [read_file(path) for path in paths]
        if holds := all("verified" in row for row in done):
            for path, row in zip(paths, done):
                keep(user_dir() / "moves" / path.name, row)
        return holds

    @staticmethod
    def found(about: str) -> dict | None:
        """He tells (`dreamed`) what better steps of this kind he has found that his body has not tried, if he has. Those
        that somebody has written down for him wait for his carpet as well, but they are no find of his."""
        kind = KINDS[about]
        name, says = f"{NEW}_{kind.moves[0]}", f"a better way to {kind.says}"
        if about not in waiting() or not (how := read_file(usual.file(name)).get("found")):
            return None
        was, now = how["falls"]
        more = how["quicker"]
        why = (f"{more} percent quicker, and in my head about as steady as my usual way" if more > 2 else
               f"in my head it throws me {now} times in {how['of']} instead of {was}")
        text = (f"The way I was made to {kind.says} is better than my own since my last update: {why}. " if how["made"] else
                f"Worked out {says} in a daydream: {why}. ") + f"My body has not tried it yet ({name})"
        bus.publish("dreamed", {"name": name, "effect": about, "value": how["quicker"], "unit": "%", "says": says,
                                "holds_up": f"{how['of'] - now} of {how['of']}", "text": text})
        return {"name": name, "says": says}


def between(one: dict[str, float], other: dict[str, float]) -> dict[str, float]:
    """The numbers of the steps half the way from one to the other."""
    return {k: float(f"{(v + other[k]) / 2:.4g}") for k, v in one.items()}


def _half_back(kind: Kind, files: dict[str, dict]) -> dict[str, dict]:
    """These steps of his own, {name: its file}, half the way back to how he was made. {}: they have a number that his steps
    do not have any more."""
    try:
        return {name: row | {"numbers": between(kind.of(user_dir() / "moves" / f"{name}.json"), kind.of(MOVES / f"{move}.json")),
                             "description": f"{kind.says} my own way, half the way back to how I was made to"}
                for move in kind.moves for name, row in files.items() if name == f"{MINE}_{move}"}
    except ValueError:
        return {}


def compared(was: np.ndarray, now: np.ndarray) -> dict:
    """Costs and pace [2, world] of two ways in the same worlds. The new one is better when it is so clearly where
    neither falls, and falls no more often; or when it falls clearly less often and is no worse. It is worse when it falls
    clearly more often."""
    fell, stood = [int((x[0] >= FALL).sum()) for x in (was, now)], (was[0] < FALL) & (now[0] < FALL)
    gains = (was[0] - now[0])[stood]
    gain, sure = float(gains.mean()), SURE * float(gains.std()) / math.sqrt(len(gains))
    less = (fell[0] - fell[1]) / math.sqrt(max(1, sum(fell)))
    better = gain > max(BETTER, sure) and fell[1] <= fell[0] or gain > -BETTER and less > SURE
    pace = [float(x[1][stood].mean()) for x in (was, now)]
    return {"better": bool(better), "worse": bool(less < -2), "gain": round(gain, 3), "falls": fell, "of": len(stood),
            "pace": round(pace[1], 2), "quicker": round(100 * (pace[1] / pace[0] - 1))}


def _quicker(pace: float) -> str:
    """In round numbers: his voice reads "1.76 times" as one time (2026-12-29)."""
    more = round(100 * pace) - 100
    return f"{abs(more)} percent {'quicker' if more > 0 else 'slower'} than" if abs(more) > 2 else "as quickly as"


def best(move: str) -> Path:
    """What the next one has to beat: what he has found and not yet tried on the carpet, or else what he does now."""
    new = usual.file(f"{NEW}_{move}")
    return new if new and usual.holds(new) else usual.file(usual.of(move))


def waiting() -> list[str]:
    """The kinds of steps for which he has found something that his body has not tried."""
    def waits(move: str) -> bool:
        new = usual.file(f"{NEW}_{move}")
        return bool(new) and usual.holds(new) and usual.of(move) != new.stem

    return [about for about, kind in KINDS.items() if all(map(waits, kind.moves))]


def wishes(about: str) -> list[str]:
    """The moves by which he takes these steps from now on because somebody wants it (`stretched`)."""
    found = {f"{who}_{move}" for who in (MINE, NEW) for move in KINDS[about].moves}
    return [move for move in map(usual.wanted().get, KINDS[about].moves) if move and move not in found]


def take(about: str) -> None:
    """What was new is his own way from now on, and what he does when he is asked for that."""
    moves = KINDS[about].moves
    for move in moves:
        new = usual.file(f"{NEW}_{move}")
        keep(new.with_name(f"{MINE}_{move}.json"), read_file(new))
    usual.change(moves[0], f"{MINE}_{moves[0]}")
    drop(about)


def stretched(world: World, name: str, how: Changes, usually: bool = False) -> dict:
    """"Take bigger steps", "walk a bit slower": this walk with longer or shorter steps. Each takes as long as before, or he
    rocks more. With steps 1.4 times as long as he was made to take them it is called `walk_forward_140`. It goes through
    the check of every everyday move at once, some seconds, and when that is too much for him he tries half as much of a
    change. usually: from now on he walks like that, a pair of moves to both sides. MoveError says why he cannot."""
    path, by = usual.file(usual.of(name)), how.size if how.size != 1 else how.tempo
    walk = read_file(path)["gait"]
    about = next((k for k, kind in KINDS.items() if walk in kind.moves and "stride" in kind.numbers), None)
    if about is None or by == 1 or how.swings or how.other_hand:
        raise MoveError("only how long his steps are can change, and only when he walks")
    kind = KINDS[about]
    why = f"his steps get no {'longer' if by > 1 else 'shorter'} than that"
    for much in (by, (1 + by) / 2):
        if (goal := _goal(kind, path, much)) is None:
            break
        sides = {m: path if m == walk else usual.file(usual.of(m)) for m in (kind.moves if usually else (walk,))}
        new = {m: _with(world, kind, p, goal) for m, p in sides.items()}
        if not all("verified" in row for _, row in new.values()):
            why = f"steps as {'long' if by > 1 else 'short'} as that do not hold up in the simulator"
            continue
        move, row = new[walk]
        if abs(_each(row) / _each(read_file(path)) - 1) < LONGER:
            break
        out = {"move": move, "description": row["description"], "like": row.get("like", {"move": move}),
               "seconds": round(row["verified"]["seconds"] / row["verified"]["travel"]["steps"], 1)}
        for m, (name, row) in new.items():
            if not (MOVES / f"{name}.json").exists():
                keep(user_dir() / "moves" / f"{name}.json", row)
        bus.publish("skill_saved", {"name": move, "description": out["description"], "source": "lab"})
        if usually:
            drop(about)  # what he has found himself is something else than they want
            out["usual"] = usual.change(walk, move)
        return out
    raise MoveError(why)


def _made(path: Path) -> Path:
    """The everyday walk that came with him and whose steps these are, some of them longer or shorter: also that of a
    penguin, `walk_penguin`."""
    row = read_file(path)
    return next(file for name in (path.stem, row.get("like", {}).get("move"), row["gait"])
                if name and (file := MOVES / f"{name}.json").exists())


def _goal(kind: Kind, path: Path, much: float) -> float | None:
    """How many times as long as he was made to take them such steps are, when they are to be so many times as long as those
    in this file. None: about the same."""
    was = kind.of(path)["stride"] / kind.of(_made(path))["stride"]
    goal = round(min(max(was, kind.longest), max(SHORT, was * much)), 1)
    return goal if abs(goal / was - 1) >= LONGER else None


def _with(world: World, kind: Kind, path: Path, goal: float) -> tuple[str, dict]:
    """A walk with such steps: its name and its file, with `verified` when it has passed the check."""
    name, row = _walk(kind, path, goal)
    return name, row if "tested" in row else tried(name, row, lambda file: check(world, [file], write=True))


def _walk(kind: Kind, path: Path, goal: float) -> tuple[str, dict]:
    """The same before the check, or with `tested` when he knows already what comes of it."""
    row, walk = read_file(path), _made(path).stem
    everyday, made = read_file(file := MOVES / f"{walk}.json"), kind.of(file)["stride"]
    numbers = row.get("numbers", {}) | {"stride": made if goal == 1 else round(goal * made, 3)}
    if numbers == everyday.get("numbers", {}) | {"stride": made}:
        return walk, everyday | {"tested": as_now(file)}
    name, more = f"{walk}_{100 * goal:.0f}", round(100 * goal) - 100
    known = read_file(file := _strides() / f"{name}.json")
    if known.get("numbers") == numbers and known["tested"] == as_now(file):
        return name, known
    of = usual.file(row.get("like", {}).get("move", "")) or path
    beside = round(numbers["stride"] / kind.of(of)["stride"], 2)
    says = walk if walk == row["gait"] else everyday["description"].split(",")[0].rstrip(".")
    return name, {k: row[k] for k in ("gait", "arms") if k in row} | {
        "numbers": numbers, "like": {"move": of.stem, "tempo": beside, "size": beside},
        "description": f"{says[0].upper()}{says[1:].replace('_', ' ')} with steps {abs(more)} percent "
                       f"{'longer' if more > 0 else 'shorter'} than I was made to take"}


def _strides() -> Path:
    """Where the longer and shorter steps are that he has tried in his head, also those that do not hold up."""
    return user_dir() / "lab" / "strides"


def as_now(path: Path) -> list[str]:
    """What a check of this file holds for: what it says, how he walks, and the simulator of his everyday moves."""
    return [file_digest(path), read_file(MOVES / "stand.json")["verified"]["simulator"]]


def tried(name: str, row: dict, check: Callable[[Path], object]) -> dict:
    """This walk after the check of every everyday move, which writes `verified` into its file when it holds up."""
    with tempfile.TemporaryDirectory() as folder:
        keep(file := Path(folder) / f"{name}.json", row)
        check(file)
        row = read_file(file) | {"tested": as_now(file)}
    if "verified" in row:
        row["description"] += f", about {_each(row):.0f} cm per count."
    keep(_strides() / f"{name}.json", row)
    return row


def likely() -> Iterator[tuple[str, dict]]:
    """The longer and shorter steps that somebody may ask for next and that he has not tried yet: names and files. He tries
    them on idle time (by_heart.py), so that he can walk like that as soon as they say it."""
    for much in LIKELY:
        for kind in KINDS.values():
            for path in (usual.file(usual.of(move)) for move in kind.moves if "stride" in kind.numbers):
                if goal := _goal(kind, path, much):
                    name, row = _walk(kind, path, goal)
                    if "tested" not in row:
                        yield name, row


def _each(row: dict) -> float:
    """How far one count of this walk takes him, in cm."""
    went = row["verified"]["travel"]
    return 100 * math.hypot(went["forward_m"], went["left_m"]) / went["steps"]


def gives_up(move: str, moves: Callable[[], list[dict]]) -> None:
    """This one has just thrown him. When it is his own way to walk, or how somebody wants him to, and it has done so before
    and more often than once in SELDOM times (teddyd/record.py), he walks as he was made to again, and says so. The file
    stays, for whoever asks for it. moves: what his body says about all that he can do."""
    about = next((k for k, kind in KINDS.items() if any(usual.of(m) == move != m for m in kind.moves)), None)
    if about is None or not (went := next((m.get("went") for m in moves() if m["name"] == move), None)):
        return
    if went["fell"] > 1 and went["fell"] * SELDOM > (n := went["done"] + went["fell"]):
        usual.change(KINDS[about].moves[0])
        text = (f"My own way to {KINDS[about].says} has thrown me {went['fell']} times in {n} tries. I do it again the way "
                "I was made with.")
        bus.publish("learned", {"what": about, "better": False, "text": text})


def drop(about: str) -> None:
    """He gives up what he has found."""
    for move in KINDS[about].moves:
        (user_dir() / "moves" / f"{NEW}_{move}.json").unlink(missing_ok=True)
