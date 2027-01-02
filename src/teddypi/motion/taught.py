"""He learns a move from somebody's hands: they move his arms, which hang loose, and he feels where every joint goes. When
they let go he can do it himself, as they have shown it to him.

    him = Turning(BodyClient())
    him.takes_over()
    way = felt(him)                     # waits until his arms are moved, and until they are left alone
    move = does(him, shown(way))        # he does it, as soon as it has held up in the simulator, and that is the move

His joints tell him where they are some 25 times a second while somebody moves them. Of all that only the bends are left:
where a joint turns back, stays or changes its pace. Between them it glides (motion/flow.py), so he does not copy the
trembling of a hand. Where somebody has been quicker than his motors are (`QUICKEST`) he takes longer.
"""

from __future__ import annotations

import math
import time
from bisect import insort
from collections.abc import Callable
from dataclasses import dataclass
from itertools import takewhile

import numpy as np

from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import UNKNOWN, BodyState
from teddypi.core.paths import user_dir
from teddypi.lab.calibration import Calibration
from teddypi.lab.joints import ARMS, JOINTS
from teddypi.lab.robot import robot_lock
from teddypi.motion import flow, gait, usual
from teddypi.motion.around import Ended, Turning, _now

TICK_S, ASKS_S = 0.02, 0.2  # he looks at his joints so often, and whether anybody wants something else
LOOSE_S = 8.0  # by then his motors have let go
AS_THEY_HANG = 8.0  # degrees: no further off, and his arms hang as they always do
MOVED_DEG, STILL_DEG = 4.0, 1.5  # a joint that somebody has begun to move, and one that they still do
LEAST_DEG = 8.0  # a joint that goes no further than that was only shaken along
WAITS_S, LETS_GO_S, LONGEST_S = 40.0, 2.5, 18.0  # for the first touch; so long nothing moves, and that was it; at the longest
BEFORE_S = 0.2  # so long before he notices it they have begun
HANDS_OFF_S, CALM_S = 10.0, 0.6  # so long he waits for them to let go of him, and after it
GRID_S, AT_ONCE = 0.04, 3  # seconds, and how many of these he takes together
OFF_DEG, MOST_BENDS = 3.0, 90  # his way may be so far beside theirs, and further when it bends more often
LONG_S, MOST_S = 8.0, 21.0  # one glide, and all of them (lab/moves.py has the limits)
QUICKEST, ROUNDS = 240.0, 10  # degrees a second: what is quicker takes longer, and that is found in so many rounds at most
READY_MS, HOLD_MS, HOME = 600, 300, 130.0  # at the beginning; in the end; and back to where his arms hang, degrees a second
LEAN = 1.5  # degrees further ahead from his ankles than in the stand, as in his gestures
OUTWARD_DEG, SLOWER, TRIES = 8.0, 1.3, 5  # an arm that would go through his hip goes so far aside; what else does not hold


@dataclass(frozen=True)
class Way:
    """How his arms went: seconds from the first touch on, `GRID_S` apart, and where each joint that somebody moved was."""

    t: np.ndarray
    joints: dict[str, np.ndarray]  # degrees


class Alone(BodyError):
    """Nobody has moved his arms."""


def felt(him: Turning, over: Callable[[], bool] = lambda: False, ready: Callable[[], None] = lambda: None) -> Way:
    """Somebody moves his arms, and this is how. He stands for it with loose joints. ready: is called as soon as they may
    begin. over: that was it, though they have not let go yet. BodyError: nobody has moved them (`Alone`), or he can't feel
    them. Ended: somebody wants something else of him, or he has fallen."""
    him.rise()
    _loose(him)
    with robot_lock():  # he does not talk with these hands now
        read, began = _reader(him.body), time.monotonic()
        ready()
        rows, asked = [read(_now(him.body))], -math.inf
        at = rows[0][1]  # where his arms were when they last moved
        first = last = math.inf  # when somebody has begun to move them, and when they last did
        while (now := time.monotonic()) < min(last + LETS_GO_S, first + LONGEST_S):
            rows.append(read(s := _now(him.body)))
            if np.abs((deg := rows[-1][1]) - at).max() > (STILL_DEG if first < now else MOVED_DEG):
                at, last, first = deg, now, min(first, now)
            if now > asked + ASKS_S:
                asked = now
                him.still_mine()
                if him.fell(began) or not s.limp:
                    raise Ended("I fell over" if him.fell(began) else "my motors came on")
                if over() and first <= now:
                    break
                if first > now and (over() or now > began + WAITS_S):
                    raise Alone("nobody has moved my arms")
            time.sleep(TICK_S)
    return _way(rows, first - BEFORE_S, min(last, now))


def _loose(him: Turning) -> None:
    """He stands as he always does, and his motors have let go. Have they let go already and somebody holds his arms ("No,
    wrong. Let me start over."), it begins from there, or his motors would come on in their hands."""
    read = _reader(him.body)
    stand = np.array([gait.stand()[JOINTS[i].name] for i in ARMS])
    if not (s := _now(him.body)).limp or not s.held and np.abs(read(s)[1] - stand).max() > AS_THEY_HANG:
        him.act("stand", hold_s=0.0)
    until = time.monotonic() + LOOSE_S
    while not _now(him.body).limp:
        him.still_mine()
        if time.monotonic() > until:
            raise BodyError("my motors don't let go of my arms")
        time.sleep(TICK_S)


def _reader(body: BodyClient) -> Callable[[BodyState], tuple[np.ndarray, np.ndarray]]:
    """What tells of a state when each joint of his arms was measured, and where it was (degrees; `ARMS`)."""
    cal = Calibration.load(user_dir() / "lab" / "calibration.json")
    trim = {int(i): v for i, v in body.teddyd.call("calibration")["calibration"]["trim"].items()}

    def read(s: BodyState) -> tuple[np.ndarray, np.ndarray]:
        if any(s.joints[i - 1] == UNKNOWN for i in ARMS):
            raise BodyError("I can't feel my arms")
        return (np.array([s.mono - s.joint_age[i - 1] for i in ARMS]),
                np.array([cal.to_deg(i, s.joints[i - 1] + trim.get(i, 0)) for i in ARMS]))

    return read


def _way(rows: list[tuple[np.ndarray, np.ndarray]], begin: float, end: float) -> Way:
    """What was measured between these moments, evenly, without the trembling, and only the joints that went anywhere."""
    grid, joints = np.arange(begin, end + GRID_S, GRID_S), {}
    for k, sid in enumerate(ARMS):
        when, first = np.unique([row[0][k] for row in rows], return_index=True)
        way = np.interp(grid, when, [rows[i][1][k] for i in first])
        way = np.convolve(np.pad(way, AT_ONCE // 2, "edge"), np.ones(AT_ONCE) / AT_ONCE, "valid")
        if np.ptp(way) >= LEAST_DEG:
            joints[JOINTS[sid].name] = way
    if not joints:
        raise Alone("my arms have hardly moved")
    return Way(grid - grid[0], joints)


def shown(way: Way, name: str = "shown", says: str = "a move that somebody has shown him by moving his arms") -> dict:
    """That as a move of his (lab/moves.py), which begins and ends in the stand."""
    stand, cal = gait.stand(), Calibration.load(user_dir() / "lab" / "calibration.json")
    sides = {JOINTS[i].name: cal.limits_deg(i) for i in ARMS}
    joints = {j: np.clip(at, *sides[j]) for j, at in way.joints.items()}
    found, off = {j: bends(way.t, path) for j, path in joints.items()}, OFF_DEG
    while len(at := sorted({i for some in found.values() for i in _so_near(some, off)})) > MOST_BENDS:
        off *= 1.1
    knots = {j: _so_near(some, off) for j, some in found.items()}
    ms = _times(way.t, joints, knots, at)
    if sum(ms) > 1000 * MOST_S:
        raise BodyError("that was too much at once. Show me something shorter")
    begins = stand | {j: path[0] for j, path in joints.items()}
    begins |= {f"{side}_ankle_pitch": stand[f"{side}_ankle_pitch"] - LEAN for side in ("left", "right")}
    poses = [begins, *({j: path[i] for j, path in joints.items() if i in knots[j]} for i in at[1:])]
    keys = [{"ms": long, "pose": {j: round(float(deg), 1) for j, deg in pose.items()}}
            for long, pose in zip([READY_MS, *ms], poses)]
    keys[-1]["hold_ms"] = HOLD_MS
    far = max(abs(path[-1] - stand[j]) for j, path in joints.items())
    return {"name": name, "description": says, "tags": ["shown", *usual.kinds(name)], "flow": True, "keyframes": keys,
            "return_to_start": True, "return_ms": round(max(READY_MS, 1000 * far / HOME))}


def bends(t: np.ndarray, way: np.ndarray) -> list[tuple[float, int]]:
    """The points that a joint has to glide through (flow.curve), the most important ones first: each is where it would still
    be furthest beside this way without it, and so many degrees."""
    at = sorted({*range(0, len(t) - 1, round(LONG_S / GRID_S)), len(t) - 1})
    found = [(math.inf, i) for i in at]
    while True:
        beside = np.abs(np.array(flow.curve([(t[i], way[i]) for i in at], t.tolist())) - way)
        beside[at] = 0.0
        if beside.max() <= OFF_DEG:
            return found
        insort(at, int(beside.argmax()))
        found.append((float(beside.max()), int(beside.argmax())))


def _so_near(found: list[tuple[float, int]], off: float) -> list[int]:
    """Those that keep a joint that near to the way, in their order."""
    return sorted(i for _, i in takewhile(lambda point: point[0] > off, found))


def _times(t: np.ndarray, joints: dict[str, np.ndarray], knots: dict[str, list[int]], at: list[int]) -> list[int]:
    """How many ms he takes from each of these points to the next: as long as they did, or where a joint is too quick for its
    motor as long as that needs."""
    long = np.diff(t[at])
    for _ in range(ROUNDS):  # where he takes longer in one place, he goes differently through the next
        ends = np.concatenate([[0.0], np.cumsum(long)])
        when, fine = dict(zip(at, ends)), np.linspace(0, ends[-1], math.ceil(ends[-1] / TICK_S) + 1)
        here, slower = np.searchsorted(ends, (fine[1:] + fine[:-1]) / 2) - 1, np.ones(len(long))
        for j, path in joints.items():
            goes = np.array(flow.curve([(when[i], path[i]) for i in knots[j]], fine.tolist()))
            np.maximum.at(slower, here, np.abs(np.diff(goes)) / np.diff(fine) / QUICKEST)
        if slower.max() <= 1:
            break
        long = long * slower
    return [math.ceil(1000 * s) for s in long]


def does(him: Turning, move: dict) -> dict:
    """He does it as soon as they have taken their hands off him, and as soon as it holds up in the simulator: where an arm
    would go through his hip, a bit further aside, and else slower. The move that he has done."""
    until = time.monotonic() + HANDS_OFF_S
    while _now(him.body).held:
        him.still_mine()
        if time.monotonic() > until:
            raise BodyError("I can't do it while somebody holds me")
        time.sleep(TICK_S)
    time.sleep(CALM_S)
    for _ in range(TRIES):
        if (got := him.tries(move))["executed"]:
            return move
        move = gentler(move, got["simulation"]["failed_checks"])
    raise BodyError(f"I can't do that by myself: {got['simulation']['verdict']}")


def gentler(move: dict, failed: list[dict]) -> dict:
    """The same with the arms that touch him further outward; if it is not that, slower."""
    parts = {part for c in failed if c["check"] == "no self-collision" for pair in c["value"] for part in pair.split(" x ")}
    aside = {f"{side}_shoulder_roll": outward * OUTWARD_DEG for side, outward in (("left", 1), ("right", -1))
             if any(part.startswith(f"{side[0]}_") for part in parts)}
    if aside:
        keys = [k | {"pose": k["pose"] | {j: round(k["pose"][j] + deg, 1) for j, deg in aside.items() if j in k["pose"]}}
                for k in move["keyframes"]]
        return move | {"keyframes": keys}
    return move | {"keyframes": [k | {"ms": round(k["ms"] * SLOWER)} for k in move["keyframes"]],
                   "return_ms": round(move["return_ms"] * SLOWER)}
