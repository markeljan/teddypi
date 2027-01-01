"""The cables. Plugged in (charger, Ethernet) he may go only so far from where they were laid out, and turn only so far
before they wind around him. The board can't tell whether he is plugged in, so that is a setting (tether.json).

Where he is now is reckoned: a step counts as far as his legs say that it took him (`legs.py`; if he did not feel them all
the time, with what it measured in the simulator), a turn with what the gyro says. Each step makes that less certain, and
so does each turn, which on some floors carries him off by centimetres. When he recognizes the carpet in front of him that
puts it right again (`place.py`). Where he does not, he may after a while not go out again until somebody who sees him says
that all is well (`seen`), or takes him up and puts him on his feet. The way home is always free.

His legs do not feel when both feet slide. On his carpet each walk ahead takes him 5 or 6 cm further than they say, one step as
much as five, steps to the side 5 cm less far, and steps back 1 or 2 (2026-12-29, 39 walks; nothing in his joints or his
balance shows it, and in the simulator his legs are right). So the carpet teaches him these few centimetres for each way to
walk (`learn`): of 6.9 cm that he was wrong after a walk ahead 4 remain, of 5.3 to the side 2.8.

A move is judged before it begins (`check`). Where his feet slide, it takes him further than that, and a long turn on the
spot takes him off as well: so his place counts while he walks and turns, too (`strained`), and there he puts his feet
together and stops.
"""

from __future__ import annotations

import logging
import math
import statistics
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple

from teddypi.core.files import keep, kept

log = logging.getLogger("teddypi.teddyd")
DEFAULT = {"on": True, "max_steps": 10}
STEP_M = 0.05  # a step forward: `max_steps` of them are the reach
DOUBT_M = 0.01  # how much less he knows where he is after 5 cm of steps, or one count of a turn
RISES = {"get_up_back": -0.04, "get_up_front": 0.23,  # how far ahead he stands afterwards (64 to 160 simulated worlds) ...
         "get_up_kneeling": 0.02, "get_up_sitting": -0.11}  # ... of where he stood before he went down
FELL = {"get_up_back": -0.18, "get_up_front": 0.18}  # ... of where he fell over (240 shoves from every side)
RISE_STEPS = 10  # give or take: as much doubt as after so many steps
TURN_DEG = 120  # the most he may be turned to one side, all turns together
WAYS = {"ahead": (1, 0), "back": (-1, 0), "left": (0, 1), "right": (0, -1)}
WALKS, SOON_M = 9, 0.05  # so many of his last walks that way say how far off his legs are, and that shows in the first 5 cm
WRONG_M = 0.15  # further off than that he has mistaken the carpet
SPARE_M = 0.1  # a turn of 60 degrees on the spot takes him off by 5 cm in half of 64 simulated worlds, by 15 in one of ten
SPARE_DEG = 15  # and a turn ends a few degrees further than it should, or a step turns him to and fro


class Step(NamedTuple):
    """What one count of a move does."""

    forward_m: float = 0.0
    left_m: float = 0.0
    turn_deg: float = 0.0
    seconds: float = 1.0
    sways_s: float = 0.0  # before the first one and after the last, together: once in a walk, however many there are
    once: bool = False  # it takes him this far in its first `seconds`, and a count of more than one no further
    move: str = ""  # which one that is, and which version of it
    version: str | None = None

    def times(self, count: float) -> float:
        return 1 if self.once else count

    @property
    def walks(self) -> bool:
        return math.hypot(self.forward_m, self.left_m) > 0.01

    @property
    def kind(self) -> str:
        """Which of WAYS he walks, or "" when that is no walk."""
        if self.once or not self.walks:
            return ""
        return max(WAYS, key=lambda way: WAYS[way][0] * self.forward_m + WAYS[way][1] * self.left_m)

    def way(self, count: float) -> At:
        """So far that takes him, as it was measured."""
        return At(self.forward_m * count, self.left_m * count)

    @property
    def turns(self) -> bool:
        return abs(self.turn_deg) > 5

    @property
    def doubts(self) -> float:
        """For so many usual steps it counts, where he gets less sure of his place: a count of the quick walk goes twice as
        far, and is twice as uncertain."""
        return max(1.0, math.hypot(self.forward_m, self.left_m) / STEP_M)

    @property
    def goes(self) -> bool:  # turning and stepping on the spot carry him off a little too, and he does that often
        return any(self[:3])


class At(NamedTuple):
    """Where he stands: metres ahead of where his cables were laid out, to the left of it, degrees turned to the left."""

    x: float = 0.0
    y: float = 0.0
    turned: float = 0.0

    def then(self, way: At) -> At:
        """After going that way from here."""
        c, s = math.cos(math.radians(self.turned)), math.sin(math.radians(self.turned))
        return At(self.x + c * way.x - s * way.y, self.y + s * way.x + c * way.y, self.turned + way.turned)

    def since(self, start: At) -> At:
        """The way from there to here."""
        c, s = math.cos(math.radians(start.turned)), math.sin(math.radians(start.turned))
        x, y = self.x - start.x, self.y - start.y
        return At(c * x + s * y, c * y - s * x, self.turned - start.turned)


# What `verified` does not say: push-ups, where his feet slide back into the plank (with the get-up he then stands 11 cm
# ahead), and the older skills of the learning tools, which nobody has measured.
OLDER = {"push_ups": Step(-0.12, seconds=5, once=True),
         "walk_forward": Step(STEP_M), "walk_backward": Step(-STEP_M), "step_left": Step(0, 0.03), "step_right": Step(0, -0.03),
         "turn_left": Step(turn_deg=15), "turn_right": Step(turn_deg=-15)}


def risen(names: Sequence[str], fell: bool) -> float:
    """How far ahead of where he stood before he stands after these get-ups."""
    return sum((FELL if fell else RISES).get(name, 0.0) for name in names)


def older(name: str) -> Step:
    return OLDER.get(name) or Step(STEP_M if "walk" in name else 0)  # user gaits like walk_forward_own


class Leash:
    def __init__(self, settings: Path, reckoning: Path, version: Callable[[str], str | None] | None = None) -> None:
        """reckoning: in the run dir, so that it outlives this process but not a restart of the computer. version: which one
        of a move he has now."""
        self.settings, self.reckoning = settings, reckoning
        self.set = DEFAULT | kept(settings, {})
        at = kept(reckoning, {})
        self.x, self.y, self.turned, self.walked = (at.get(k, 0.0) for k in ("x", "y", "turned", "walked"))
        self.laid = 0  # how often he began anew
        # by `kind`: so much further than his legs said his last walks took him, metres ahead and to the left, and which move
        # that was. When that has other steps now, they tell nothing any more
        self.walks: dict[str, list] = {
            kind: rows for kind, all_of_them in kept(settings.with_name("walks.json"), {}).items()
            if (rows := [r for r in all_of_them if len(r) == 4 and (version is None or version(r[2]) == r[3])])}
        # each move since he last looked at the carpet, how far his legs said it took him, and how he faced when it began
        self.strode: list[tuple[Step, At | None, float]] = []
        self.heading: float | None = None  # what his gyro said when `turned` was last counted

    @property
    def at(self) -> At:
        return At(self.x, self.y, self.turned)

    @property
    def reach(self) -> float:
        return STEP_M * self.set["max_steps"]

    @property
    def out(self) -> float:
        """So far from where the cables were laid out he may walk now, a quarter turn before it included: on his way, too, each
        step makes him less sure of his place (`check`)."""
        return max(0.0, (self.reach - DOUBT_M * (self.walked + 6)) / (1 + DOUBT_M / STEP_M))

    def change(self, on: bool | None = None, max_steps: int | None = None) -> None:
        self.set |= {k: v for k, v in (("on", None if on is None else bool(on)), (
            "max_steps", None if max_steps is None else max(1, min(100, int(max_steps))))) if v is not None}
        keep(self.settings, self.set)
        self.reset()

    def reset(self) -> None:
        """He stands where the cables are laid out."""
        self.x = self.y = self.turned = self.walked = 0.0
        self.laid += 1
        self._keep()

    def placed(self, was: At, at: At, less: float = 0.0) -> None:
        """When he reckoned to be at `was` he saw that he was at `at`, and that takes away the doubt of so many steps. What
        he did since then counts on from there."""
        self.x, self.y, self.turned = at.then(self.at.since(was))
        self.walked = max(0.0, self.walked - less)
        self._keep()

    def _further(self, kind: str) -> tuple[float, float]:
        """So much further than his legs say a walk that way takes him, metres ahead and to the left."""
        ahead, left = zip([0.0, 0.0], *(row[:2] for row in self.walks.get(kind, [])))  # one alone does not convince him yet
        return statistics.median(ahead), statistics.median(left)

    def carried(self, step: Step, way: At | None) -> At | None:
        """How far this has taken him when his legs say so."""
        if way is None or step.kind not in self.walks:
            return way
        soon, (ahead, left) = min(1.0, math.hypot(way.x, way.y) / SOON_M), self._further(step.kind)
        return At(way.x + soon * ahead, way.y + soon * left, way.turned)

    def learn(self, strode: Sequence[tuple[Step, At | None, float]], last: At, at: At) -> None:
        """The carpet shows that these moves have taken him from there to there. When it was one walk he knows how far off his
        legs were."""
        if len(strode) != 1:
            return
        (step, felt, faced), = strode
        if not step.kind or felt is None or math.hypot(felt.x, felt.y) < SOON_M / 2:
            return
        way = at.since(last._replace(turned=faced))
        off = [round(way.x - felt.x, 3), round(way.y - felt.y, 3)]
        if math.hypot(*off) < WRONG_M:
            self.walks[step.kind] = [*self.walks.get(step.kind, []), [*off, step.move, step.version]][-WALKS:]
            keep(self.settings.with_name("walks.json"), self.walks)

    def since(self, heading: float) -> float:
        """How far he has turned since that was last counted."""
        return 0.0 if self.heading is None else heading - self.heading

    def now(self, heading: float, began: float = 0.0, way: At | None = None,
            rose: Sequence[tuple[float, float]] = ()) -> At:
        """Where he is at this moment, also in the middle of a move, before `moved` counts it. began: his heading when its
        steps began. way: what `carried` says."""
        x, y, _ = self.at.then(At(turned=self.since(began))).then(way) if way else self.at
        for ahead, turned in rose:
            to = math.radians(self.turned + turned)
            x, y = x + ahead * math.cos(to), y + ahead * math.sin(to)
        return At(x, y, self.turned + self.since(heading))

    def facing(self, heading: float) -> None:
        """What his gyro says between two moves: hands that turn him, or a fall, wind his cables too."""
        self.turned += self.since(heading)
        self.heading = heading

    def seen(self) -> None:
        """Somebody sees that he is on his place and his cables are loose, but not how far he has come."""
        self.walked = 0.0
        self._keep()

    def check(self, step: Step, count: int) -> None:
        """ValueError when these steps would lead too far."""
        if not self.set["on"]:
            return
        count = step.times(count)
        far = math.hypot(*self.at.then(self.carried(step, step.way(count)))[:2])
        doubt = DOUBT_M * (self.walked + count * step.doubts)
        if step.walks and far > math.hypot(self.x, self.y) and far + doubt > self.reach:
            raise ValueError(f"after {self.walked:.0f} steps I'm not sure enough any more where I am. Somebody has to lift me "
                             "and set me down where I may walk" if doubt > far else
                             f"that is about {far * 100:.0f} cm from where my cables were laid out, too far for them. I can "
                             "walk back, or somebody sets me down where I may walk")
        turned = self.turned + step.turn_deg * count
        if step.turns and abs(turned) > max(TURN_DEG, abs(self.turned)):
            raise ValueError(f"I'd have turned {abs(turned):.0f} degrees to the {'left' if turned > 0 else 'right'} in all, "
                             "and my cables would wind around me. I can turn the other way")

    def within(self, at: At, off: float) -> float:
        """In the middle of a move somebody sends him so many degrees further to the left (- = right): as much of it as he
        may turn, all turns together."""
        most = max(TURN_DEG, abs(self.turned)) if self.set["on"] else math.inf
        return min(most, max(-most, at.turned + off)) - at.turned

    def strained(self, at: At, turned: float | None = None) -> str:
        """In the middle of a move he has come to where his cables end, or they wind around him: in his words, "" = neither.
        From near where they end he may go SPARE_M further, or he could not turn round to walk home. turned: how far he was
        when this part of the move began. After a fall that may be far, and the way back is free."""
        if not self.set["on"]:
            return ""
        if math.hypot(at.x, at.y) > max(self.reach, math.hypot(self.x, self.y) + SPARE_M):
            return "My cables don't reach any further, so I stopped."
        if abs(at.turned) > max(TURN_DEG, abs(self.turned if turned is None else turned)) + SPARE_DEG:
            return (f"I've turned {abs(at.turned):.0f} degrees to the {'left' if at.turned > 0 else 'right'} in all, and my "
                    "cables would wind around me, so I stopped. I can turn the other way.")
        return ""

    def moved(self, step: Step, count: int, seconds: float, done: bool, turn_deg: float,
              rose: Sequence[tuple[float, float]] = (), way: At | None = None, got_up: float = 0.0) -> At:
        """A move is over: it ran for so long, and he turned so far. rose: getting up in between took him so far ahead
        (`risen`), turned so far by then. way: how far his steps took him, as his legs say; got_up: so far he had turned
        before the first of them. Says where he is now, seen from where it began."""
        start, count = self.at, step.times(count)
        share = 1.0 if done else min(1.0, max(0.0, seconds - step.sways_s / 2) / (step.seconds * count))
        if step.goes or rose:
            self.strode.append((step, None if rose else way, start.turned))
        if step.goes:
            from_there = At(turned=got_up) if way else At(turned=turn_deg / 2)
            self.x, self.y = self.at.then(from_there).then(self.carried(step, way or step.way(count * share)))[:2]
            self.walked += count * share * step.doubts
        for ahead, turned in rose:
            self.x, self.y = self.at.then(At(turned=turned)).then(At(ahead))[:2]
            self.walked += RISE_STEPS
        self.turned += turn_deg
        if step.goes or rose or abs(turn_deg) > 1:
            self._keep()
        return self.at.since(start)

    def _keep(self) -> None:
        try:
            keep(self.reckoning, {"x": self.x, "y": self.y, "turned": self.turned, "walked": self.walked})
        except OSError as e:
            log.warning("leash: %s", e)

    def public(self) -> dict:
        return {**self.set, "walked": round(self.walked), "away_cm": round(100 * math.hypot(self.x, self.y)),
                "ahead_cm": round(100 * self.x), "left_cm": round(100 * self.y), "turned_deg": round(self.turned),
                "goes_cm": int(100 * self.out),
                # for whoever counts his steps: so much further each walk that way takes him, however many it has
                "further_cm": {kind: round(100 * sum(a * b for a, b in zip(way, self._further(kind))), 1)
                               for kind, way in WAYS.items() if kind in self.walks}}
