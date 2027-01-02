"""Which moves teddyd plays when asked, and their servo frames. Nothing here invents a joint angle.

A move is a file in Motion Lab format (degrees, lab/moves.py): `~/.local/share/teddypi/moves/<name>.json`, or else
`data/moves/<name>.json`. It is played only while it carries `verified` with the digest of exactly this move, and nothing
else is ever played in its place.

`resolve` gives the segments to play: `Motion` (keyframes), `Steered` (a gait, a pose on one leg, the end of a get-up:
it watches where he leans while it runs; what his hands do goes by what they feel) or `Later`, one of these that is made
from where the joints are when its turn comes: after a get-up he is somewhere else than when he was asked.

`ready` is the stand with bent knees in which every checked move begins and ends (data/moves/stand.json). `stand` is how he
stands around: the same, unless somebody has shown him a stance (stance.py). A gesture that flows begins there with all of
him and ends there; one of the arms, and what he does by the way, leaves his legs alone; for everything else he gets ready
first.

What was read is kept until its file changes, so a command does not wait for the disk.
"""

from __future__ import annotations

import functools
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

from teddypi.core.files import stamp
from teddypi.motion import gait, grip
from teddypi.motion.library import REPO_DATA_DIR, Frame, Motion
from teddypi.motion.recovery import recovery
from teddypi.teddyd.leash import Step
from teddypi.teddyd.legs import feet
from teddypi.teddyd.motor import IDS
from teddypi.teddyd.stance import Stance

log = logging.getLogger(__name__)
SHIPPED = REPO_DATA_DIR / "moves"
CODE = Path(gait.__file__).parent  # what a walk does stands there, so its check holds only for exactly that
MAX_COUNT = 5  # steps to the side, or whole moves, in one request
MOST_STEPS = 40  # of a walk, 2 m and more: what throws him is beginning and stopping, not going on
MOST_ROUND = 12  # counts of a turn on the spot: half a turn in one piece, by his gyro all the way
MOST_AGAIN = 10  # push-ups: what a move repeats of itself (`again`) goes on in one piece
ARMS = (6, 7, 8, 14, 15, 16)
READY, LOW = "ready", "rest"
SOON_MS, THERE_MS = 100, 40  # that close to the stand, and to his stance, is in it
LEGS_DEG = 10  # and so are legs that are off by less: his weight bends them a few degrees
# ms per degree of the legs and of the arms: into the stand, and into his stance. Out of the squat his knees take 2 s like
# that. In 1.3 s he sat down backwards in 31 of 182 simulated tries where his servos give way most, in 1.8 s in none.
PACE, GENTLY = (21, 8), (25, 12.5)
STEADILY = (30, 8)  # from one leg, or out of the middle of a step
LIFTED_MM = 10  # a foot higher than the other one by this carries nothing
NEARLY_DEG, AWRY_DEG = 12, 25  # after a fall: so near its end a turn is over, and so far round he turns back first
LEAVES_MS, COMES_MS = 700, 1000  # so long a gesture takes him out of his stance, and back into it at its end
FRESH_S = 0.1  # with an older reading his arms seem to be behind, as if something were between his hands

# On the way: (so many degrees to the left of where he faces, so many counts from now on, so many degrees further to the left
# than he was to go, what his cables allow of a turn) -> (counts in all, degrees still to turn). ValueError: too late.
Steer = Callable[[float | None, int | None, float, Callable[[float], float]], tuple[int, float]]


@dataclass
class Steered:
    """Targets come one at a time, each from what the senses say right now."""

    name: str
    step: Callable[[object, float], dict[int, int] | None]  # (senses, dt) -> servo -> counts; None = done
    plan: dict  # what the `moving` event says about it, so that the twin can do the same
    finish: Callable[[], None] | None = None  # a walk: puts his feet together with one more step, and is done
    steer: Steer | None = None  # ... or changes it on the way, a walk ahead or back and a turn on the spot
    tells: Callable[[], str | None] | None = None  # what he has just found out, in his words, once
    twists: bool = False  # a quick turn: whatever comes next waits until he has finished the twist he is in


@dataclass
class Later:
    name: str
    make: Callable[[], Motion | Steered]
    duration_ms: int = 0
    rest: Callable[[float], Motion | Steered] | None = None  # of steps: what is left, when they lead so far to his left now
    heading: Callable[[], float] = lambda: 0.0  # where they lead, degrees to the left of where he faced when they began
    turns: bool = False  # ... on the spot


def near(a: dict[int, float], b: dict[int, float]) -> bool:
    """The legs are in the same pose, wherever the arms are."""
    return max(abs(a[i] - b[i]) for i in a if i not in ARMS) <= LEGS_DEG


def smooth(x: float) -> float:
    """From 0 to 1, slowly at both ends."""
    return 0.5 - 0.5 * math.cos(math.pi * min(1.0, max(0.0, x)))


@functools.lru_cache(maxsize=1024)  # he has 300 and dreams up more
def _read_move(path: Path, _stamp: tuple) -> dict:
    from teddypi.lab.moves import read_file

    return read_file(path)


def read_move(path: Path) -> dict:
    return _read_move(path, stamp(path))


class MoveBook:
    def __init__(self, studio, joints: Callable[[], dict], shipped: Path = SHIPPED,
                 kneels: Callable[[], bool] = lambda: False, up: Callable[[], tuple | None] = lambda: None) -> None:
        self.studio, self._joints, self._kneels, self._up = studio, joints, kneels, up
        self.own = (studio.user_dir / "moves", shipped)
        self.by_heart = studio.user_dir / "lab" / "moves"  # the lab's, his own as soon as they have passed the same check
        self.stance = Stance(studio.user_dir / "stance.json")
        self._listed: tuple[tuple, list[dict]] = ((), [])

    def _own(self, name: str) -> Path | None:
        """The file of a move (lab/moves.py says what it can hold)."""
        name = "stand" if name == READY else name
        if name.replace("_", "").isalnum():
            for folder in self.own:
                if read_move(path := folder / f"{name}.json"):
                    return path
            if self._checked(path := self.by_heart / f"{name}.json"):
                return path
        return None

    def _row(self, name: str) -> dict:
        path = self._own(name)
        return {} if path is None else read_move(path)

    def version(self, name: str) -> str | None:
        """What tells this move from an older or a newer one of the same name."""
        return (self._row(name).get("verified") or {}).get("digest")

    def _checked(self, path: Path) -> bool:
        """It passed the checks (teddypi-lab check), and it is still exactly the move that passed them."""
        from teddypi.lab.moves import file_digest

        try:
            return read_move(path)["verified"]["digest"] == file_digest(path, read_move)
        except (KeyError, TypeError, ValueError, OSError, ImportError) as e:
            log.debug("%s is not verified: %r", path.stem, e)
            return False

    def _calibration(self):
        """The Motion Lab's joint calibration (counts <-> degrees), read again when it changes."""
        from teddypi.lab.calibration import Calibration

        path = self.studio.user_dir / "lab" / "calibration.json"
        key = stamp(path)
        if getattr(self, "_cal", (None, None))[0] != key:
            self._cal = (key, Calibration.load(path))
        return self._cal[1]

    def degrees(self, raw: dict) -> dict[str, float | None]:
        from teddypi.lab.joints import JOINTS

        cal = self._calibration()
        return {JOINTS[i].name: None if raw.get(i) is None else cal.to_deg(i, raw[i]) for i in JOINTS}

    def _compile(self, row: dict, aside: bool = False) -> Motion:
        """Servo frames, of a get-up those before his feet carry him. A move begins where it was checked: standing. So
        he takes that pose first, if he is not in it, or on the way in his first movements (`_out_and_back`)."""
        from teddypi.lab.moves import standing, steering

        name, now = row["move"]["name"], self._now()
        here = self._from_here(row["move"], now)
        which, legs = self._moved_by(name, aside)
        c, frames = self._frames(row["move"], now if here else standing())
        if not here and which == IDS and self._flows(name) and self.in_stance():
            return Motion(name, self._out_and_back(c["frames_deg"], now))
        frames = ([] if here else self._to_stand(which).frames) + frames[:steering(c)[0]]
        if name == "stand":  # out of the squat his knees have further to go than the file gives them time for
            frames = max(frames, self._to_stand(which).frames, key=lambda way: sum(f.ms for f in way))
        return Motion(name, [Frame(f.ms, {i: p for i, p in f.pos.items() if i in which} | legs) for f in frames])

    def _out_and_back(self, frames: list[dict], now: dict[int, float]) -> list[Frame]:
        """A gesture of all of him out of his stance: whatever he stands away from the stand fades out as it begins, and
        towards its end he comes back into the stance. In between it is as it was checked."""
        from teddypi.lab.moves import standing

        stand, stance, t, out = standing(), self._stance(), 0, []
        end = sum(f["ms"] for f in frames)
        for f in frames:
            t += f["ms"]
            still, again = 1 - smooth(t / LEAVES_MS), 1 - smooth((end - t) / COMES_MS)
            out.append(Frame(f["ms"], self._counts({i: deg + still * (now[i] - stand[i]) + again * (stance[i] - stand[i])
                                                    for i, deg in f["pose"].items()})))
        return out

    def _moved_by(self, name: str, aside: bool) -> tuple[tuple[int, ...], dict[int, int]]:
        """The joints a move is played with, and what the others hold meanwhile. All of them, but a gesture of the arms
        leaves his legs as they are on his knees, where they carry nothing, and in his stance, where they hold it. So
        does "stand" on his knees, which ends one early."""
        if self._kneels():
            return (ARMS, {}) if name == "stand" or self.is_aside(name) else (IDS, {})
        if self.legs_rest(name, aside):
            return ARMS, {i: p for i, p in self._counts(self._stance()).items() if i not in ARMS}
        return IDS, {}

    def _frames(self, move: dict, start: dict[int, float]) -> tuple[dict, list[Frame]]:
        """The compiled move from that pose, and its servo frames. ValueError when he cannot play it like that."""
        from teddypi.lab.moves import compile_move

        c = compile_move(move, self._calibration(), start)
        if c["errors"]:
            raise ValueError("; ".join(c["errors"][:3]))
        limits, trim = (self.studio.calibration()[k] for k in ("limits", "trim"))
        for f in c["raw_frames"]:
            for i, v in f["pos"].items():
                lo, hi = limits.get(i, (0, 1000))
                if not lo <= v <= hi:
                    raise ValueError(f"servo {i} target {v} is outside its soft limits [{lo}, {hi}]")
        return c, [Frame(f["ms"], {i: v - trim.get(i, 0) for i, v in f["pos"].items()}) for f in c["raw_frames"]]

    def _now(self, which: str = "raw") -> dict[int, float]:
        """The joints in degrees: as measured, or "held" (Body.joints)."""
        cal, raw = self._calibration(), self._joints()[which]
        if any(v is None for v in raw.values()):
            raise ValueError("not every servo answers; cannot start from an unknown pose")
        return {i: cal.to_deg(i, v) for i, v in raw.items()}

    def _from_here(self, move: dict, now: dict[int, float]) -> bool:
        """Whether a move may begin where the joints are: one that names them all, when the legs are in the stand or in
        its first pose already and the arms get there in time. Out of the low squat of `rest` a punch would throw him over.
        A get-up begins on the floor, and `stand` is the way into the stand. Balancing begins in the stand."""
        from teddypi.lab.moves import compile_move, from_anywhere, full_pose, standing

        if (move.get("limits") or {}).get("objective") == "recover":
            return True
        if not from_anywhere(move) or move.get("balance") or self._kneels():
            return False
        stand, first = standing(), full_pose(move)
        if not (near(now, stand) or near(now, first) or len(move["keyframes"]) == 1 and near(first, stand)):
            return False
        # one that flows does not stop at its first pose, so all of it has to be possible from here
        begins = move if move.get("flow") else move | {"keyframes": move["keyframes"][:1]}
        return not compile_move(begins, self._calibration(), now)["errors"]

    def _counts(self, pose: dict) -> dict[int, int]:
        """Joint angles (by name or servo) as servo counts, within the limits."""
        from teddypi.lab.joints import resolve

        cal, (limits, trim) = self._calibration(), (self.studio.calibration()[k] for k in ("limits", "trim"))
        out = {}
        for joint, deg in pose.items():
            i = resolve(joint).sid if isinstance(joint, str) else joint
            lo, hi = limits.get(i, (0, 1000))
            out[i] = min(max(cal.to_pulse(i, deg), lo), hi) - trim.get(i, 0)
        return out

    def _to_stand(self, which: tuple[int, ...] = IDS) -> Motion:
        """Into the pose walks and moves begin in (these joints of it), the arms quicker than the legs. No frames when
        he is close: his weight bends the joints a few degrees, and the next frame makes up for that."""
        from teddypi.lab.moves import standing

        now, goal = ({i: deg for i, deg in pose.items() if i in which} for pose in (self._now(), standing()))
        return Motion("stand", self._way(now, goal, PACE))

    def interrupted(self) -> bool:
        """On one leg, or in the middle of a step: his two legs are not alike, and he has not come to rest like that."""
        from teddypi.lab.joints import mirror

        now = self._now()
        return not near(now, mirror(now)) and not self.came_to_rest() and self._up() is not None

    def steadily(self) -> Motion | Steered:
        """Into the stand from there: slower, and the ankles that carry him answer his lean on the way. Without this he fell
        on the way in 88 of 543 simulated tries in worlds like his carpet, with it in 33 (2026-12-31)."""
        from teddypi.lab.moves import standing

        if not self.interrupted():  # he has fallen meanwhile and got up
            return Motion("stand", [])
        left, right = (foot[2] for foot in feet(self.degrees(self._joints()["raw"]), self._up()))
        carries = "both" if abs(left - right) < LIFTED_MM else "left" if left < right else "right"
        return self.balancing(Motion("stand", self._way(self._now(), standing(), STEADILY)), carries)

    def _way(self, now: dict[int, float], goal: dict[int, float], pace: tuple[float, float],
             soon_ms: float = SOON_MS) -> list[Frame]:
        from teddypi.lab.moves import eased

        ms = max(abs(goal[i] - now[i]) * pace[i in ARMS] for i in goal)
        return [Frame(t, self._counts(pose)) for t, pose in eased(now, goal, round(ms))] if ms > soon_ms else []

    # ---- his stance -------------------------------------------------------------------------------------------------

    def rests(self) -> dict[int, int]:
        """The servo counts he stands in when he has nothing to do."""
        from teddypi.lab.moves import standing

        trim = self.studio.calibration()["trim"]
        return self.stance.raw or {i: p + trim.get(i, 0) for i, p in self._counts(standing()).items()}

    def _stance(self) -> dict[int, float] | None:
        return self.stance.raw and self._angles(self.stance.raw)

    def _angles(self, raw: dict[int, int]) -> dict[int, float]:
        cal = self._calibration()
        return {i: cal.to_deg(i, v) for i, v in raw.items()}

    def in_stance(self) -> bool:
        return self._stands_like(self._stance())

    def legs_rest(self, name: str, aside: bool = False) -> bool:
        """In his stance his legs hold it while he does this: by the way, or a gesture in which they have nothing to say."""
        if parts := self._parts(name):
            return all(self.legs_rest(part, aside) for part in parts)
        return self.is_aside(name) and (aside or not self._flows(name)) and self.in_stance()

    def in_stand(self) -> bool:
        """Ready for any move, with bent knees."""
        from teddypi.lab.moves import standing

        return self._stands_like(standing())

    def came_to_rest(self) -> bool:
        """In a pose that he takes by himself when he is done: the stand, or a stance of his, an earlier one too."""
        return self.in_stand() or any(self._stands_like(self._angles(raw)) for raw in self.stance.every())

    def _stands_like(self, pose: dict[int, float] | None) -> bool:
        try:
            return pose is not None and near(self._now(), pose)
        except ValueError:  # a servo does not answer
            return False

    def _low(self, move: dict) -> dict[int, float] | None:
        """The squat of `rest`, when he is asked for that and is in it already: it does not take him up and down again."""
        from teddypi.lab.moves import full_pose

        low = full_pose(move, -1) if move["name"] == LOW else None
        return low if self._stands_like(low) else None

    def _to_stance(self) -> Motion:
        """Gently into his stance: straight from the stand, and from elsewhere by way of it. His legs were shown to stand
        like that with all of him at rest, so his arms come along."""
        from teddypi.lab.moves import standing

        now, goal = self._now(), self._stance()
        first = [] if near(now, goal) or near(now, standing()) else self._to_stand().frames
        return Motion("stand", first + self._way(standing() if first else now, goal, GENTLY, THERE_MS))

    def _steered(self, row: dict, count: int, ms: int = 0) -> Later:
        """Steps. A walk ahead or back and a turn on the spot can be changed on the way."""
        legs = gait.made(row, count)  # a number that a walk does not have is refused here, not while he walks
        walks = isinstance(legs, gait.Walk) and bool(legs.want[0])
        turns = isinstance(legs, gait.Walk) and legs.seconds is None and bool(legs.heading)
        paced = isinstance(legs, gait.Walk) and not isinstance(legs, gait.Firm) and not turns  # so many steps, also to the side
        each = legs.seconds / count if paced else legs.heading / count if turns else 0.0  # seconds, or degrees

        def begin(row: dict = row, n: int = count, off: float = 0.0) -> Steered:
            nonlocal legs
            legs = gait.made(row, n)
            if off:
                legs.steer(heading=off)
            what = {k: row[k] for k in ("gait", "numbers", "arms") if k in row} | {"count": n}
            return Steered(row["gait"], self._follow(legs), what, legs.finish, steer if walks or turns else None,
                           twists=isinstance(legs, gait.Pivot))

        def rest(off: float) -> Motion | Steered:
            nonlocal each
            if turns and abs(off) < NEARLY_DEG or paced and (legs.ending or legs.left < each / 2):  # he was about to stop
                return Motion(row["gait"], [])
            if not turns:
                return begin(n=max(1, round(legs.left / each)) if paced else count, off=off)
            way, each = "left" if off > 0 else "right", math.copysign(each, off)  # perhaps it is the other one now
            return begin(row | {"gait": f"{row['gait'].split('_')[0]}_{way}"}, max(1, round(off / each)), off)

        def heading() -> float:
            return (legs.turned if turns and legs.ending else legs.heading) or 0.0  # told "enough" he goes no further round

        def steer(off: float | None, more: int | None, turn: float, within: Callable[[float], float]) -> tuple[int, float]:
            if legs.ending:
                raise ValueError("I'm about to stop")
            now = legs.turned or 0.0
            if turns and more and off is None:
                off = more * each
            if off is not None or turn:
                legs.steer(heading=now + within((legs.heading - now if off is None else off) + turn))
            if walks and more is not None:
                legs.go_on(more * each)
            elif more == 0:
                legs.finish()
            return round((legs.seconds if walks else legs.heading) / each), legs.heading - now

        return Later(row["gait"], begin, ms, rest, heading, turns)

    def again(self, move: Motion | Later, off: Callable[[], float]) -> list[Motion | Later]:
        """He fell in the middle of it, and is up again: what he does now. Of steps only what was left of them. And first he
        turns to where he was going, or to whom he had in front of him, which is `off` degrees to his left by then."""
        steps = move if isinstance(move, Later) and move.rest else None
        rest = Later(move.name, lambda: steps.rest(off()), move.duration_ms) if steps else move
        return [rest] if steps and steps.turns else [Later("turn", lambda: self._back(off())), rest]

    def _back(self, off: float) -> Motion | Steered:
        """So far round on the spot, the way he always turns. A few degrees a walk puts right on its way."""
        from teddypi.motion.around import turns_quickly

        path = self._own(name := "quick_left" if turns_quickly() else "turn_left")
        if abs(off) < AWRY_DEG or path is None or not self._checked(path):
            return Motion(name, [])
        return replace(self._steered(read_move(path), 1).rest(off), steer=None)  # "enough" now would not end what comes after

    def balancing(self, motion: Motion, legs: str, start: dict[int, float] | None = None) -> Steered:
        """The same, and on top of it the ankles of these legs answer the balance sensor (motion/balance.py). It goes on
        from `start` (degrees), or else from where the joints are now."""
        from teddypi.lab.moves import balanced

        cal, trim, frames = self._calibration(), self.studio.calibration()["trim"], []
        pose = start = start or self._now("held")
        for f in motion.frames:
            pose = pose | {i: cal.to_deg(i, p + trim.get(i, 0)) for i, p in f.pos.items()}
            frames.append({"ms": f.ms, "pose": pose})
        return Steered(motion.name, self._follow(balanced(frames, start, legs)),
                       {"frames": [[f.ms, f.pos] for f in motion.frames], "balance": legs})

    def _balanced(self, move: dict) -> Steered:
        """The part of a move in which his ankles balance: all of it, or the end of a get-up. That goes on from the last
        frame before it, as in the simulator."""
        from teddypi.lab.moves import standing, steering

        c, frames = self._frames(move, standing())
        k = steering(c)[0]
        return self.balancing(Motion(move["name"], frames[k:]), move["balance"], c["frames_deg"][k - 1]["pose"] if k else None)

    def _handling(self, name: str) -> Steered:
        """What his hands do (motion/grip.py). What his arms cannot press together is between them."""
        hands = grip.Hands(grip.MOVES[name])
        feels = lambda senses: SimpleNamespace(up=senses.up, gyro=senses.gyro,  # noqa: E731
                                               joints=self.degrees(senses.lately(FRESH_S)))
        return Steered(name, self._follow(hands, feels), {"hands": name}, tells=hands.tells)

    def _follow(self, walk, feels: Callable = lambda senses: senses
                ) -> Callable[[object, float], dict[int, int] | None]:
        started = False

        def step(senses, dt: float) -> dict[int, int] | None:
            nonlocal started
            state = feels(senses)
            if not started:
                walk.start(state)
                started = True
            return None if walk.done else self._counts(walk.step(state, dt))

        return step

    # ---- what the body asks -----------------------------------------------------------------------------------------

    def resolve(self, name: str, count: int = 1, aside: bool = False) -> list[Motion | Later]:
        """The segments to play. aside: by the way. ValueError says why a move is not available."""
        if type(count) is not int or not 1 <= count <= self.most(name):
            raise ValueError(f"count must be an integer from 1 to {self.most(name)}")
        if (path := self._own(name)) is None:
            raise ValueError(f"I don't know a move called {name!r}")
        if not self._checked(path):
            raise ValueError(f"{name} has changed since it was checked, or never was: teddypi-lab check --write {path}")
        if name == "stand" and self.stance.raw:  # on his knees only his arms come down
            row = read_move(path)
            return [Later(name, lambda: self._compile(row) if self._kneels() else self._to_stance(), 1000)]
        return self._segments(path, count, aside)

    def _segments(self, path: Path, count: int, aside: bool) -> list[Motion | Later]:
        row = read_move(path)
        if "gait" in row:
            ms = round(1000 * (step.sways_s + count * step.seconds)) if (step := self.step(path.stem)) else 0
            return [Later("stand", self._to_stand), self._steered(row, count, ms)]
        if "hands" in row:  # once, however often he is asked to
            ms = round(1000 * row["verified"].get("seconds", 0))
            return [Later("stand", self._to_stand), Later(row["hands"], lambda: self._handling(row["hands"]), ms)]
        if "sequence" not in row:
            from teddypi.lab.moves import counted

            if "again" in row["move"]:  # in one go, however often
                row, count = row | {"move": counted(row["move"], count)}, 1
            m = row["move"]
            if low := self._low(m):
                return [Later(LOW, lambda: Motion(LOW, self._way(self._now(), low, GENTLY)))]
            ms = sum(k["ms"] + k.get("hold_ms", 0) for k in m["keyframes"]) + m.get("return_ms", 900) * bool(m.get("return_to_start"))
            if m.get("balance"):  # a get-up begins with its frames on the floor, everything else standing
                first = (m["name"], lambda: self._compile(row)) if m.get("balance_from") else ("stand", self._to_stand)
                return [Later(*first), Later(m["name"], lambda: self._balanced(m), ms)] * count
            return [Later(m["name"], lambda: self._compile(row, aside), ms)] * count
        out = []
        for part in row["sequence"]:  # the digest of the sequence covers its parts
            once = self._segments(path.with_name(part.lstrip("*") + ".json"), 1, aside)
            out += once * (count if part.startswith("*") else 1)
        return out

    def takes_ms(self, name: str) -> int:
        """How long a move takes by the way from where he is now, standing up first included."""
        if name == "stand" and self.stance.raw and not self._kneels():
            return self._to_stance().duration_ms
        ms, move = sum(m.duration_ms for m in self.resolve(name)), self._row(name).get("move")
        if move is not None and not self._low(move) and not self._from_here(move, self._now()):
            ms += self._to_stand(self._moved_by(name, aside=True)[0]).duration_ms
        return ms

    def ends(self, name: str) -> str:
        """How he is after it: "standing", "lying", "kneeling" or "sitting"."""
        from teddypi.lab.moves import ends

        return ends(self._row(name).get("move") or {})

    def near_the_floor(self, name: str) -> bool:
        """On the way down or up he leans as far as it takes: that is no fall."""
        return bool((self._row(name).get("move") or {}).get("limits", {}).get("objective"))

    def repeats(self, name: str) -> bool:
        """A count of more than one repeats a part of this move, and not all of it: ten push-ups."""
        return "again" in (self._row(name).get("move") or {})

    def most(self, name: str) -> int:
        """So often he does it at once."""
        steps = self._row(name).get("gait", "")
        if steps.startswith(("turn", "quick")):
            return MOST_ROUND
        return MOST_STEPS if steps.startswith("walk") else MOST_AGAIN if self.repeats(name) else MAX_COUNT

    def _tags(self, name: str) -> list[str]:
        return (self._row(name).get("move") or {}).get("tags") or []

    def is_way_down(self, name: str) -> bool:
        """It only takes him to the floor, so there is nothing to do when he is there already. Push-ups end on the floor
        too, but he is asked for them for their own sake."""
        return "rest" in self._tags(name)

    def is_aside(self, name: str) -> bool:
        """A gesture that teddyd may play by the way while he talks (`Teddyd.aside`): the ones made for it, and the everyday
        ones that his arms can do alone. On his knees he does these without getting up."""
        if parts := self._parts(name):
            return all(map(self.is_aside, parts))
        tags = self._tags(name)
        return "talk" in tags or "arms" in tags and "legs" not in tags

    def _parts(self, name: str) -> list[str]:
        """The moves that one is made of: "wave" is "wave_right". Empty for all others."""
        return [part.lstrip("*") for part in self._row(name).get("sequence", ())]

    def _flows(self, name: str) -> bool:
        """All of him takes part in this gesture, from the stand and back into it."""
        return bool((self._row(name).get("move") or {}).get("flow")) and self.ends(name) == "standing"

    def step(self, name: str) -> Step | None:
        """How far one count of a walk or a turn takes him, and how long, as measured when it was checked."""
        row = self._row(name)
        found = row.get("verified") or {}
        if (t := found.get("travel")) is None:
            return None
        n, whole = t["steps"], found.get("seconds", t["steps"])
        one = whole / n
        if "gait" in row:  # he sways before the first step and after the last, however many there are
            walk = gait.made(row)
            one = walk.seconds or abs(walk.heading) / walk.spinning.max_turn
        return Step(*(t[k] / n for k in ("forward_m", "left_m", "turn_deg")), one, max(0.0, whole - n * one),
                    move=name, version=self.version(name))

    def recovery(self, state) -> list[str] | None:
        """The get-up for how he lies (motion/recovery.py), or None when none fits."""
        return recovery(state)

    def list(self) -> list[dict]:
        """Every move with whether he can do it, and if not, why. Whoever talks with him waits for it, and to look at 300 of
        them takes his computer a while: it does so again only when one of them, or the code that they are checked with, has
        changed. How long `stand` and `rest` take depends on how he stands now."""
        files = [f for folder in (*self.own, self.by_heart) for f in sorted(folder.glob("*.json"))]
        now, (then, rows) = (files, stamp(*files, *CODE.glob("*.py"))), self._listed
        if now != then:
            everyday = {f.stem for f in files if f.parent in self.own and read_move(f)}
            names = sorted(everyday | {f.stem for f in files if f.parent == self.by_heart and self._checked(f)})
            rows = [self._entry(name, "basic moves" if name in everyday else "self-made") for name in names]
            self._listed = now, rows
        return [self._entry(row["name"], row["source"]) if row["name"] in ("stand", LOW) else row for row in rows]

    def _entry(self, name: str, source: str) -> dict:
        row = self._row(name)
        entry = {"name": name, "description": row.get("description") or row.get("move", {}).get("description", ""),
                 "source": source, "digest": self.version(name), "tags": self._tags(name),
                 **({"like": like} if (like := (row.get("move") or row).get("like")) else {}),
                 **({"aside": True} if "talk" in self._tags(name) else {})}  # no move to ask for
        try:
            return entry | {"ok": True, "ms": sum(m.duration_ms for m in self.resolve(name))}
        except ValueError as e:
            return entry | {"ok": False, "why": str(e)}
