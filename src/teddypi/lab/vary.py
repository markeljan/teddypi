"""A move that he has, a bit differently: slower, bigger, to and fro more often, with the other hand. Nobody has to write
it, so "wave a bit slower" takes no longer than a try in the simulator, which has the last word on it as on every other
move (`Lab.vary`).

    vary(move, "wave_2", Changes(tempo=0.75))        three quarters as quick
    vary(move, "wave_2", Changes(size=1.3))          what goes to and fro goes further, or he goes further from his stand
    vary(move, "wave_2", Changes(swings=6))          to and fro six times
    vary(move, "wave_2", Changes(other_hand=True))   left and right change places

A joint goes to and fro when it turns back at least three times away from where it is in the stand: the hand of a wave, the
hips below it. His legs change together, so his soles stay as flat on the floor as they were.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass, fields, replace
from itertools import product

from .calibration import Calibration
from .joints import JOINTS
from .moves import GIVE_IT_TIME, MAX_KEYFRAMES, MoveError, compile_move, counted, mirror_move, standing, validate

LIMITS = {"tempo": (0.3, 2.5), "size": (0.3, 2.0), "swings": (1, 12)}
LEAST_MS = 20  # between two keyframes
MAX_TILT_DEG = 45  # what a move may allow itself (moves.py)
QUICKER = 1.1  # less than that nobody would call quicker
TURNS_DEG = 2.0  # less than that is no turning back
AWAY = 0.25  # nearer to the stand than this share of the farthest it gets, a joint is back in it
SWUNG = 0.5  # less than this share of it the other way, first or last, is no swing: he rises a little before he bows
WIDE_DEG = 8.0  # his arms go to and fro when one of their joints does it by this much
BOTH, ONLY_ARMS, ONLY_LEGS = PARTS = frozenset({"arms", "legs"}), frozenset({"arms"}), frozenset({"legs"})
STAYS = "middle", "far", "near"  # of a swing that gets wider: its middle, or the end farther from the stand, or the nearer one
ARMS = frozenset(j.name for j in JOINTS.values() if "shoulder" in j.name or "elbow" in j.name)
CLOSE_DEG = 1.0
SLOWER = tuple(0.95 ** n for n in range(18))  # shares of the tempo that somebody asked for, until his servos can follow


@dataclass(frozen=True)
class Changes:
    tempo: float = 1.0  # 0.5 = half as quick
    size: float = 1.0
    swings: int | None = None  # None: as often as it is
    other_hand: bool = False

    def __post_init__(self) -> None:
        for what, (least, most) in LIMITS.items():
            if (value := getattr(self, what)) is not None and not least <= value <= most:
                raise MoveError(f"{what} goes from {least:g} to {most:g}")

    def then(self, more: Changes) -> Changes:
        """Both, one after the other: slower, and then slower still."""
        within = lambda what, v: round(min(LIMITS[what][1], max(LIMITS[what][0], v)), 3)  # noqa: E731
        return Changes(within("tempo", self.tempo * more.tempo), within("size", self.size * more.size),
                       more.swings or self.swings, self.other_hand != more.other_hand)

    def said(self, what: str) -> str:
        """What the new move is, when `what` is the old one: "wave hello with the left hand, slower, to and fro 6 times"."""
        if self.other_hand:
            what = re.sub(r"(?<![a-z])(left|right)(?![a-z])", lambda m: "right" if m[0] == "left" else "left", what)
        how = [("much " if not 0.6 <= by <= 1.6 else "") + (less if by < 1 else more)
               for by, less, more in ((self.tempo, "slower", "faster"), (self.size, "smaller", "bigger")) if abs(by - 1) > 0.02]
        often = [f"to and fro {self.swings} times" if self.swings > 1 else "to and fro once"] if self.swings else []
        return ", ".join([what, *how, *often])

    def row(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v != getattr(Changes(), k)}


CHANGES = tuple(f.name for f in fields(Changes))


@dataclass
class Way:
    """How a joint of his arms, or both legs together, go through a move."""

    at: list[int]  # the keyframes that name it ...
    poses: list[dict[str, float]]  # ... and what they say
    home: dict[str, float]  # where it is in the stand
    turns: list[int]  # where it turns back while it goes to and fro: places in `at`
    wide: float  # by how many degrees

    @property
    def part(self) -> str:
        return "legs" if ARMS.isdisjoint(self.home) else "arms"

    def wider(self, size: float, stays: str) -> list[dict[str, float]]:
        """The poses with other swings. On the way in and out it finds back to what it was."""
        turns = [self.poses[t] for t in self.turns]
        lead = max(self.home, key=lambda j: abs(turns[0][j] - turns[1][j]))
        ends_at_home = all(abs(v - self.home[j]) < CLOSE_DEG for j, v in self.poses[-1].items())
        moved = {-1: dict.fromkeys(self.home, 0.0), len(self.at) - ends_at_home: dict.fromkeys(self.home, 0.0)}
        for n, (t, pose) in enumerate(zip(self.turns, turns)):
            beside = turns[max(0, n - 1):n] + turns[n + 1:n + 2]
            middle = {j: sum(p[j] for p in beside) / len(beside) for j in self.home}
            far = abs(pose[lead] - self.home[lead]) > abs(middle[lead] - self.home[lead])
            share = {"middle": 0.5, "far": 0.0 if far else 1.0, "near": 1.0 if far else 0.0}[stays]
            moved[t] = {j: share * (size - 1) * (pose[j] - middle[j]) for j in self.home}
        known, out = sorted(moved), []
        for k, pose in enumerate(self.poses):
            b = next(i for i in known if i >= k)
            a = b if b == k else known[known.index(b) - 1]
            f = (k - a) / (b - a) if b > a else 1.0
            out.append({j: v + (1 - f) * moved[a][j] + f * moved[b][j] for j, v in pose.items()})
        return out


def _turns(poses: list[dict[str, float]], home: dict[str, float]) -> list[int]:
    """Where it turns back while it goes to and fro away from home: places in `poses`. Of his legs the joint decides that
    does it most."""
    return max((_turns_of([p[j] for p in poses], home[j]) for j in poses[0]), key=lambda found: found[1])[0]


def _turns_of(values: list[float], home: float) -> tuple[list[int], float]:
    """The same for one joint, and by how many degrees at least it turns back."""
    path, turns, way, last = [home, *values, home], [], 0, 0
    for k, v in enumerate(path):
        if way == 0:
            if abs(v - home) > TURNS_DEG:
                way, last = 1 if v > home else -1, k
        elif (v - path[last]) * way >= 0:
            last = k
        elif abs(v - path[last]) > TURNS_DEG:
            turns.append(last - 1)
            way, last = -way, k
    farthest = max((v - home for v in values), key=abs)
    swung = lambda t: not -SWUNG * abs(farthest) < (values[t] - home) * (1 if farthest > 0 else -1) < 0  # noqa: E731
    while turns and not swung(turns[0]):
        turns = turns[1:]
    while turns and not swung(turns[-1]):
        turns = turns[:-1]
    run, longest = [], []
    for t in turns:
        run = [*run, t] if abs(values[t] - home) >= AWAY * abs(farthest) else []
        longest = max(longest, run, key=len)
    if len(longest) < 3:
        return [], 0.0
    return longest, min(abs(values[a] - values[b]) for a, b in zip(longest, longest[1:]))


def _home(move: dict) -> dict[str, float]:
    return {JOINTS[s].name: 0.0 if move["relative"] else deg for s, deg in standing().items()}


def _parts(pose: dict[str, float]) -> list[dict[str, float]]:
    """His legs together, and each joint of his arms by itself."""
    legs = {j: v for j, v in pose.items() if j not in ARMS}
    return ([legs] if legs else []) + [{j: v} for j, v in pose.items() if j in ARMS]


def _ways(move: dict) -> list[Way]:
    """What goes to and fro in it, the widest first."""
    home, named, out = _home(move), {}, []
    for i, k in enumerate(move["keyframes"]):
        for pose in _parts(k["pose"]):
            at, poses = named.setdefault(frozenset(pose), ([], []))
            at.append(i)
            poses.append(pose)
    for joints, (at, poses) in named.items():
        if turns := _turns(poses, home):
            wide = max(min(abs(poses[a][j] - poses[b][j]) for a, b in zip(turns, turns[1:])) for j in joints)
            out.append(Way(at, poses, {j: home[j] for j in joints}, turns, wide))
    return sorted(out, key=lambda w: w.wide, reverse=True)


def _main(move: dict) -> frozenset[str]:
    """What a move is about: "arms", "legs" or both."""
    if about := BOTH & set(move["tags"]):
        return about
    home = _home(move)
    arms = any(j in ARMS and abs(v - home[j]) > 20 for k in move["keyframes"] for j, v in k["pose"].items())
    return ONLY_ARMS if arms else ONLY_LEGS


def _swinging(move: dict) -> Way | None:
    """What he does most of all when he goes to and fro in it."""
    about = _main(move)
    return next((w for w in _ways(move) if w.wide >= WIDE_DEG and w.part in about), None)


def swings(move: dict) -> int:
    """How often he goes to and fro in it, 0 when he does not."""
    way = _swinging(validate(move))
    return (len(way.turns) + 1) // 2 if way else 0


def _as_often(m: dict, swings: int, parts: frozenset[str]) -> None:
    if (way := _swinging(m)) is None:
        raise MoveError("nothing goes to and fro in it, so he can only do the whole move several times")
    more, frames = swings - (len(way.turns) + 1) // 2, m["keyframes"]
    if more and "flow" in m:
        m["keyframes"] = _flows_on(m, way, more, parts | {way.part})
    elif more:  # full stops: the keyframes between two of its turns once more each time, or left out
        a, b = (way.at[turn] for turn in _alike(way.turns, way.poses, 2 * max(1, -more)))
        frames[b + 1:b + 1] = [copy.deepcopy(k) for _ in range(more) for k in frames[a + 1:b + 1]]
        if more < 0:
            del frames[a + 1:b + 1]
    if len(m["keyframes"]) > MAX_KEYFRAMES:
        raise MoveError("so often is too long for one move")


def _alike(turns: list[int], poses: list[dict[str, float]], apart: int = 2) -> tuple[int, int]:
    """Two of its turns, so many turns apart, where he is in the same pose: nobody sees when all between them comes again or
    never comes."""
    return min(zip(turns, turns[apart:]), key=lambda ab: sum(abs(poses[ab[0]][j] - v) for j, v in poses[ab[1]].items()))


Track = list[tuple[float, dict[str, float]]]  # what the keyframes say about a joint, or about his legs, and when (ms)


def _flows_on(m: dict, main: Way, more: int, parts: frozenset[str]) -> list[dict]:
    """So many swings of the main one more. Whatever else goes to and fro in these parts of him has times of its own, and
    goes on with that; the rest takes its time in the middle of the move."""
    tracks: dict[frozenset, Track] = {}
    now, home, events = 0, _home(m), []
    for k in m["keyframes"]:
        now += k["ms"]
        for pose in _parts(k["pose"]):
            tracks.setdefault(frozenset(pose), []).extend((t, pose) for t in sorted({now, now + k["hold_ms"]}))
        now += k["hold_ms"]
    main_track = tracks[frozenset(main.home)]
    turns = _turns([pose for _, pose in main_track], home)
    a, b = (main_track[turn][0] for turn in _alike(turns, [pose for _, pose in main_track]))
    for joints, track in tracks.items():
        if ("arms" if joints <= ARMS else "legs") in parts and (turns := _turns([pose for _, pose in track], home)):
            events += _swings_on(track, turns, more * (b - a))
        else:
            events += [(t + more * (b - a) * (t > a), pose) for t, pose in track]
    frames, last = [], 0
    for t, pose in sorted(events, key=lambda e: e[0]):
        if frames and t - last < LEAST_MS and pose.keys().isdisjoint(frames[-1]["pose"]):
            frames[-1]["pose"] |= pose
        else:
            frames.append({"ms": max(LEAST_MS, round(t - last)), "pose": dict(pose), "ease": "smooth", "hold_ms": 0})
            last += frames[-1]["ms"]
    return frames


def _swings_on(track: Track, turns: list[int], extra: float) -> Track:
    """As many whole swings as fit into so much time, and what is left of it spread over all of them."""
    poses = [pose for _, pose in track]
    a, b = _alike(turns, poses)
    n = max(round(extra / (track[b][0] - track[a][0])), -((len(turns) - 1) // 2))
    if n < 0:
        a, b = _alike(turns, poses, -2 * n)
    whole = track[b][0] - track[a][0]
    begins, ends, shift = track[turns[0]][0], track[turns[-1]][0], n * whole if n > 0 else whole * -(n < 0)
    more = [(t + i * whole, pose) for i in range(1, n + 1) for t, pose in track[a + 1:b + 1]]
    track = (track[:a + 1] if n < 0 else track[:b + 1] + more) + [(t + shift, pose) for t, pose in track[b + 1:]]
    ends, left = ends + shift, extra - shift
    return [(t + left * (min(1.0, max(0.0, (t - begins) / (ends - begins))) if ends > begins else t > begins), pose)
            for t, pose in track]


def _as_big(m: dict, size: float, stays: str, parts: frozenset[str]) -> None:
    """These parts of him. His legs always count: in a gesture of his arms all of him takes part. A bigger bow leans more."""
    home, ways = _home(m), _ways(m)
    m["limits"]["max_tilt_deg"] = min(MAX_TILT_DEG, max(1.0, size) * m["limits"]["max_tilt_deg"])
    for part in parts & (_main(m) | ONLY_LEGS):
        swinging = [w for w in ways if w.part == part]
        if swinging and swinging[0].wide >= (WIDE_DEG if part == "arms" else TURNS_DEG):
            for way in swinging:
                for i, pose in zip(way.at, way.wider(size, stays)):
                    m["keyframes"][i]["pose"] |= pose
        else:
            for k in m["keyframes"]:
                k["pose"] |= {j: home[j] + size * (v - home[j])
                              for j, v in k["pose"].items() if (j in ARMS) == (part == "arms")}


def _as_quick(m: dict, tempo: float) -> None:
    """Every keyframe at its share of the time, and never two at once."""
    asked = now = 0.0
    for k in m["keyframes"]:
        for what, least in (("ms", LEAST_MS), ("hold_ms", 0)):
            if k[what]:
                asked += k[what] / tempo
                k[what] = round(max(least, asked - now))
                now += k[what]
    m["return_ms"] = round(min(5000, max(100, m["return_ms"] / tempo)))


def _same(a: dict, b: dict) -> bool:
    """The same poses, whatever their times."""
    return len(a["keyframes"]) == len(b["keyframes"]) and all(
        abs(v - q["pose"].get(j, 999)) < CLOSE_DEG
        for p, q in zip(a["keyframes"], b["keyframes"]) for j, v in p["pose"].items())


def vary(move: dict, name: str, how: Changes, stays: str = "middle", parts: frozenset[str] = BOTH) -> dict:
    """The move with these changes, under a new name. parts: of him, that get bigger or go on longer. MoveError when that
    makes no sense."""
    old = counted(validate(move), 1)
    if old["limits"].get("objective") or old["limits"]["locomotion"]:
        raise MoveError("only what he does on the spot and on his feet can be done a bit differently")
    m = mirror_move(old, name) if how.other_hand else copy.deepcopy(old) | {"name": name}
    if how.other_hand and (old["symmetric"] or _same(m, old)):
        raise MoveError("both his sides do the same in it, so it is no different with the other hand")
    if how.swings:
        _as_often(m, how.swings, parts)
    if how.size != 1:
        _as_big(m, how.size, stays, parts)
    if how.tempo != 1:
        _as_quick(m, how.tempo)
    for k in m["keyframes"]:
        k["pose"] = {j: round(v, 1) for j, v in k["pose"].items()}
    return validate(m | {"description": how.said(old["description"]), "like": {"move": old["name"], **how.row()}, "author": ""})


def ways_to(move: dict, name: str, how: Changes, cal: Calibration) -> Iterator[dict]:
    """The same changes in several ways, the most natural one first. When his hands clap or he pounds his chest a wider
    swing may only begin farther away; when it throws him over, only his arms do it, and when his hand is at his face, all of
    him but that. Each goes as far and as quick as his joints do."""
    bigger, least = how.size != 1, min(QUICKER, 1 + (how.tempo - 1) / 3) if how.tempo > 1 else 0
    tried = [vary(move, name, replace(how, size=1.0))] if bigger else []
    for parts, stays in product(PARTS if bigger or how.swings else (BOTH,), STAYS if bigger else STAYS[:1]):
        for tempo in SLOWER:
            m = _within(vary(move, name, how.then(Changes(tempo=tempo)), stays, parts), cal)
            if not any(GIVE_IT_TIME in e for e in compile_move(m, cal, standing())["errors"]):
                break
        else:
            continue
        if m["like"].get("tempo", 1.0) >= least and not any(_same(m, other) for other in tried):
            tried.append(m)
            yield m


def _within(m: dict, cal: Calibration) -> dict:
    """No joint beyond its end: arms that point straight up do not go any further up."""
    if not m["relative"]:
        ends = {j.name: cal.limits_deg(s) for s, j in JOINTS.items()}
        for k in m["keyframes"]:
            k["pose"] = {j: min(ends[j][1], max(ends[j][0], v)) for j, v in k["pose"].items()}
    return m
