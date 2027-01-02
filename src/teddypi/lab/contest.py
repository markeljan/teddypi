"""His new steps against his usual ones, on his carpet.

What he has found in his head (steps.py) is better there. When he is asked to practise he walks with both, by turns,
four times each and always from his place. How far that took him the carpet tells (teddyd/place.py), or else his legs and
his gyro. The new steps win when they throw him no more often and are the better ones by the rule he found them with:
quicker, straighter, more upright. Then they are his own way to walk from now on (motion/usual.py). Else he forgets
them. His simulator has learned from every one of these walks (twin.py), so what he finds next fits his carpet better.

Before the first walk he looks whether the floor in front of him is free. Whoever needs him comes first: what he has
walked by then counts, and when he practises again he goes on from there.
"""

from __future__ import annotations

import math

import numpy as np

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.files import keep, kept
from teddypi.core.paths import user_dir
from teddypi.motion import gait, usual
from teddypi.motion.around import NEXT_S, falls
from teddypi.motion.going import further, spare, standing_at
from teddypi.motion.way import Free
from teddypi.teddyd.place import HIGH_DEG, LOW_DEG

from .check import STEPS
from .moves import file_digest, read_file
from .steps import KINDS, MOVES, NEW, drop, measured, take

ORDER = (True, False, False, True, False, True, True, False)  # the new steps, or the usual ones
AHEAD = "walk", "walk_back", "walk_fast"  # for the others he needs hardly more room than where he stands
BETTER = {"leans": "is steadier", "turned": "is straighter", "aside": "is straighter"}  # why, if it is not quicker
TURNS_BETTER = BETTER | {"turned": "is more exact", "aside": "keeps me closer to my spot"}
TOO_OFTEN = 2  # falls with one of them, and the other one wins
SEEN = 3  # walks with each that the carpet has measured, or the legs count for all


def _file():
    return user_dir() / "lab" / "contests.json"


class Contest:
    """`leg` after `leg`, until `won` says whether the new steps are the better ones."""

    def __init__(self, about: str, body: BodyClient | None = None) -> None:
        self.about, self.kind, self.body = about, KINDS[about], body or BodyClient()
        self.won: bool | None = None
        self.job: int | None = None  # the last walk
        self.free = about not in AHEAD  # the floor in front of him, as far as he needs it
        self.names = {True: [f"{NEW}_{m}" for m in self.kind.moves], False: [usual.of(m) for m in self.kind.moves]}
        self.these = [file_digest(usual.file(name)) for new in (True, False) for name in self.names[new]]
        got = kept(_file(), {}).get(about) or {}
        self.legs: list[dict] = got["legs"] if got.get("these") == self.these else []

    def close(self) -> None:
        self.body.close()

    def leg(self) -> int:
        """One more walk, and from the last one back to his place. Returns how often it threw him. BodyError: he cannot do
        it here and now."""
        n, pair = len(self.legs), len(self.kind.moves) > 1
        if not pair or n % 2 == 0:
            home(self.body)
        if not self.free:
            walks = [usual.of("walk_forward")] if self.about == "walk_back" else self.names[True] + self.names[False]
            fits(self.body, self.body.room_ahead(), walks)
            self.free = True
        if self.about == "walk_back":  # behind him are his cables, so he goes ahead first
            self._walk(usual.of("walk_forward"))
        new, side = ORDER[n], n % len(self.kind.moves)
        name = self.names[new][side]
        was, job = standing_at(self.body), self._walk(name)
        now, fell = standing_at(self.body), falls(job)
        self.legs.append({"new": new, "side": side, "seconds": job["seconds"], "tilt": job["max_tilt_deg"] or 0.0,
                          "fell": fell, "seen": way_between(was, now) if was and now and not fell else None,
                          "felt": [*(job["went_cm"] or (0.0, 0.0)), job["yaw_deg"] or 0.0]})
        self._keep({"these": self.these, "legs": self.legs})
        fallen = {new: sum(r["fell"] for r in self.legs if r["new"] == new) for new in (True, False)}
        if len(self.legs) == len(ORDER) or max(fallen.values()) >= TOO_OFTEN:
            self._decide(fallen)
        return fell

    def _walk(self, name: str) -> dict:
        """Exactly these steps, whatever his usual ones are."""
        job = self.body.teddyd.call("act", timeout=125, move=name, count=self._count(name), wait=True, wait_s=120,
                                    label="practice", hold_s=NEXT_S)["job"]
        self.job = job["id"]
        if job["state"] != "done" and not falls(job):  # his cables, somebody's hands, a stop
            raise BodyError(job.get("error") or "I was interrupted")
        return job

    @staticmethod
    def _count(name: str) -> int:
        return STEPS * (2 if read_file(usual.file(name))["gait"].startswith("quick") else 1)

    def _keep(self, row: dict | None) -> None:
        others = {k: v for k, v in kept(_file(), {}).items() if k != self.about}
        keep(_file(), others | ({self.about: row} if row else {}))

    def _decide(self, fallen: dict[bool, int]) -> None:
        seen = [r["new"] for r in self.legs if r["seen"]]
        by, did = "seen" if min(seen.count(True), seen.count(False)) >= SEEN else "felt", {}
        for new in (True, False):
            legs = [self._judged(r, by) for r in self.legs if r["new"] == new and r[by] and not r["fell"]]
            did[new] = {k: float(np.mean([leg[k] for leg in legs])) if legs else math.inf for k in ("slow", *BETTER)}
        self.won = (fallen[True], sum(did[True].values())) < (fallen[False], sum(did[False].values()))
        text = self._says(fallen, did)
        take(self.about) if self.won else drop(self.about)
        self._keep(None)
        bus.publish("learned", {"what": self.about, "better": self.won, "by": by, "text": text, "legs": self.legs})

    def _judged(self, leg: dict, by: str) -> dict[str, float]:
        """What one walk cost."""
        (ahead, left, turned), name = leg[by], self.names[leg["new"]][leg["side"]]
        walk = gait.made(read_file(usual.file(name)), self._count(name))
        asked = walk.heading if walk.seconds is None else None
        everyday = read_file(MOVES / f"{self.kind.moves[leg['side']]}.json")["verified"]
        cost = measured(np.array([[10 * ahead, 10 * left, turned]]), np.array([leg["seconds"]]),
                        np.array([leg["tilt"]]), everyday, asked)
        return {k: float(v[0]) for k, v in cost.items()}

    def _says(self, fallen: dict[bool, int], did: dict[bool, dict[str, float]]) -> str:
        """The outcome in a few words: how quick each was, and what else decided."""
        turns, everyday = "turn" in self.about, read_file(MOVES / f"{self.kind.moves[0]}.json")["verified"]
        travel, unit = everyday["travel"], "degrees" if turns else "centimetres"
        far = abs(travel["turn_deg"]) if turns else 100 * max(abs(travel["forward_m"]), abs(travel["left_m"]))
        # in ten seconds, because his voice reads "3.7 centimetres" as three
        new, old = (round(10 * max(0.0, -did[k]["slow"]) * far / everyday["seconds"]) for k in (True, False))
        out = (f"I have tried my new way to {self.kind.says} on the carpet: {new} {unit} in ten seconds, and {old} the way "
               "I did it until now.")
        if any(fallen.values()):
            out += f" The new one threw me {fallen[True]} times, the old one {fallen[False]}."
        elif did[self.won]["slow"] >= did[not self.won]["slow"]:
            why = max(BETTER, key=lambda k: did[not self.won][k] - did[self.won][k])
            out += f" The {'new' if self.won else 'old'} one {(TURNS_BETTER if turns else BETTER)[why]}."
        return out + (" From now on I do it the new way." if self.won else " So I keep the old one.")


def home(body: BodyClient) -> None:
    """Back to his place, if he is not there."""
    looks_down(body)
    back = body.go_back()
    if not back["there"]:
        raise BodyError(back["why"] or "I could not get back to my place")


def fits(body: BodyClient, there: Free, walks: list[str]) -> None:
    """For the longest of these walks he has enough free floor in front of him, as he has seen it. Else BodyError."""
    needs = spare(there) + further(body, "walk_forward") + 100 * max(travel(name)["forward_m"] for name in walks)
    if there.cm < needs:
        raise BodyError(f"I need {needs:.0f} cm in front of me for that, and {there.cm:.0f} are free"
                        + (f", then there is {there.what}" if there.what else ""))


def travel(name: str) -> dict:
    """How far STEPS of them take him, as it was checked in the simulator."""
    return read_file(usual.file(name))["verified"]["travel"]


def looks_down(body: BodyClient) -> None:
    """So far that he sees the carpet, which tells him where his steps have taken him."""
    if body.now().head[1] > HIGH_DEG:
        body.look(tilt=LOW_DEG, stays=True)


def way_between(was: tuple[float, float, float], now: tuple[float, float, float]) -> list[float]:
    """From there to there as he saw it when he began: cm ahead, cm to the left, degrees to the left."""
    x, y, a = now[0] - was[0], now[1] - was[1], math.radians(was[2])
    c, s = math.cos(a), math.sin(a)
    return [round(x * c + y * s, 1), round(y * c - x * s, 1), round(now[2] - was[2], 1)]
