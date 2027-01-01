"""Somebody leads him with a stick under their thumb (web/live.js). He goes for as long as they push it, in a curve when they
push it aside, and stops when they let go. Pushed all the way he goes quickly.

    lead = Lead(BodyClient()); lead.looks()
    lead.push(1.0, 0.0)      # where the stick is: all the way ahead. Again and again, also when it stays there
    lead.tick()              # every TICK_S: keeps him going. Says why, when something else than they has ended it
    lead.close()

He is asked for all of it like for any other move, and always only for the next two or three steps (`BodyClient.steer`). So he
stops by himself when nobody is heard any more, whatever has broken: the phone, its network, this program. A stop, his cables,
his battery and a warm joint are what they always are. What has ended a walk is not begun again before they have let go.
"""

from __future__ import annotations

import contextlib
import math
import time
from collections.abc import Callable

import numpy as np

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.motion.around import UPRIGHT_DEG, View
from teddypi.motion.neck import UNSURE
from teddypi.motion.way import HALF, TOES, spot

TICK_S = 0.1
SILENT_S = 0.6  # heard from no more for so long, they have let go. The page tells ten times a second where the stick is
LEAST = 0.25  # of the way (0..1): pushed less far than that he stands
ALL_THE_WAY, NO_MORE = 0.9, 0.6  # pushed so far he goes quickly, until the stick is back as far as that
ASIDE_DEG, KEEPS_DEG = 60, 10  # further aside than that is a turn on the spot. What he does already has so much more room
STRAIGHT_DEG = 8  # a thumb is not exact
CURVE_DPS, AHEAD_DEG = 12.0, 20.0  # so fast a curve gets at most, and so far it leads him from where he faces
WALKS = "walk_forward", "walk_fast", "walk_backward"
QUICK = "walk_fast", "quick_left", "quick_right"
FIRST = {"quick_left": 1, "quick_right": 1}, 2  # counts that he begins with, by move
THEN = {"quick_left": 3, "quick_right": 3}, 2  # and has left from now on: with fewer a quick turn is in its last twist already
EYES = {"pan": 0.0, "tilt": -16.0}  # so his head points meanwhile: he sees from 30 cm before his toes up to the horizon
FURTHEST_M, MARKS = 1.6, {0.5: "50 cm", 1.0: "1 m"}  # of the strip of floor before him that is drawn into his picture
A_STEP_S = 1.1  # he sways that long to one side and the other
LOOK_S = 4.0  # by then a look is over


def meant(ahead: float, left: float, doing: str = "") -> tuple[str, float] | None:
    """What somebody wants who pushes the stick so far (-1..1): the move, and how sharp a curve (-1..1, + = he turns to his
    left). doing: what he does now. None: he is to stand."""
    if (size := math.hypot(ahead, left)) < LEAST:
        return None
    quick, aside = size > (NO_MORE if doing in QUICK else ALL_THE_WAY), abs(math.degrees(math.atan2(left, ahead)))
    back = aside > 90
    off = 180 - aside if back else aside  # from straight ahead or straight back
    walks = doing in WALKS and (doing == "walk_backward") == back
    if off > ASIDE_DEG + (KEEPS_DEG if walks else -KEEPS_DEG if "_left" in doing or "_right" in doing else 0):
        return ("quick_" if quick else "turn_") + ("left" if left > 0 else "right"), 0.0
    curve = math.copysign(min(1.0, max(0.0, off - STRAIGHT_DEG) / (ASIDE_DEG - STRAIGHT_DEG)), left)
    if back:  # he goes where the stick points: back and to his left, so he turns to the right
        return "walk_backward", -curve
    return "walk_fast" if quick else "walk_forward", curve


def said(why: BodyError | str) -> str:
    return f"{str(why)[:1].upper()}{str(why)[1:].rstrip('.')}."


def strip(up: tuple[float, float, float], pan: float, tilt: float) -> dict:
    """Where he goes when he walks straight ahead, as wide as he is, in a picture of his camera (640 x 480): `lines`, each a
    row of x and y, and `marks`, x, y and how far that is from his toes. His camera sits askew, so this is not its middle."""
    view, along = View(None, 0.0, up, tilt, pan), np.linspace(0, FURTHEST_M, 80) + TOES
    across = np.linspace(HALF, -HALF, 12)
    rows = [(along, np.full_like(along, side)) for side in (HALF, -HALF)]
    rows += [(np.full_like(across, far + TOES), across) for far in MARKS]
    seen = [np.stack([x, y], 1)[ok].astype(float).round(1).tolist() for x, y, ok in (spot(view, *row) for row in rows)]
    return {"lines": [sum(row, []) for row in seen if len(row) > 1],
            "marks": [[*row[-1], says] for row, says in zip(seen[2:], MARKS.values(), strict=True) if len(row) == len(across)]}


class Lead:
    def __init__(self, body: BodyClient, clock: Callable[[], float] = time.monotonic) -> None:
        self.body, self.clock = body, clock
        self.stick, self.heard = (0.0, 0.0), -math.inf
        self.job: int | None = None  # what he does for them now, and which move that is
        self.move = ""
        self.meant = ""  # what they wanted at the last tick
        self.to: float | None = None  # where a curve has led him, in the degrees of `BodyState.heading`
        self.curved = False
        self.waits = False  # until they let go: something else has ended it
        self.last = clock()
        self.high = self.wish = None  # where his head was held before, and the number of the last look that this asked for
        self.seen: tuple | None = None  # how he held himself when `way` was asked last
        self.trouble = ""

    def push(self, ahead: float, left: float) -> None:
        """Where the stick is: +1 is all the way ahead, or to his left."""
        if not math.isfinite(ahead + left):
            raise ValueError("the stick is nowhere")
        self.stick, self.heard = (ahead, left), self.clock()

    def looks(self) -> None:
        """His eyes on the way before him, because whoever leads him sees what he sees."""
        with contextlib.suppress(BodyError):  # a neck that is locked: then as it is
            now = self.body.teddyd.state()["head"]["goal_deg"]
            if any(abs(now[axis] - deg) > 3 for axis, deg in EYES.items()):
                self._look(now["tilt"], **EYES)

    def glance(self, left: float, up: float) -> None:
        """So many degrees further that way, for a minute or until he sets out again. Takes until he looks there."""
        if not math.isfinite(left + up):
            raise ValueError("that is no direction")
        by = {axis: deg for axis, deg in (("pan", left), ("tilt", up)) if abs(deg) > max(abs(left), abs(up)) / 4}
        try:  # a hand is not exact, and a neck that can't turn aside may well go up
            now = self.body.teddyd.state()["head"]["goal_deg"]
            with bus.subscribe("looked") as told:
                wish = self._look(now["tilt"], **{axis: now[axis] + deg for axis, deg in by.items()}, stays=True)
                while (ev := told.get(LOOK_S)) and ev.data.get("wish") != wish:
                    pass
            under_way = self.job and ev and ev.data["why"] == UNSURE  # he sways, but they see where he looks
            if ev and not ev.data["ok"] and wish == self.wish and not under_way:  # else they have pulled on meanwhile
                self.trouble = said(ev.data["why"])
        except BodyError as e:
            self.trouble = said(e)

    def _look(self, high: float, **to) -> int:
        self.high = high if self.high is None else self.high
        self.wish = self.body.look(**to)["wish"]
        return self.wish

    def way(self) -> dict | None:
        """`strip` as he sees it now, without lines while he does not stand. None: as it was."""
        if (now := self.body.now()) is None or (held := (now.head, now.busy, now.tilt < UPRIGHT_DEG)) == self.seen:
            return None
        self.seen = held
        if not held[-1]:
            return {"lines": [], "marks": []}
        return strip(tuple(self.body.feed.window(A_STEP_S)["up"].mean(0).tolist()), *now.head)

    def tick(self) -> str | None:
        """Goes on as the stick says. Why he has stopped, when that was not their doing."""
        now, dt = self.clock(), min(0.5, self.clock() - self.last)
        self.last = now
        wish = meant(*self.stick, self.move if self.job else "") if now - self.heard < SILENT_S else None
        self.waits &= wish is not None
        try:
            if self.job and (why := self._ended()) is not None:
                self.job = None
                if why:
                    raise BodyError(why)
            if wish is None:
                self.meant = ""
                self._stops()
            elif not self.waits:
                self._goes(*wish, dt)
        except BodyError as e:
            self.job, self.waits = None, wish is not None
            return said(e)
        why, self.trouble = self.trouble, ""
        return why or None

    def close(self) -> None:
        """They are done, or their line is down: he stops, and his head comes up again."""
        end = self.clock() + 3
        with contextlib.suppress(BodyError):
            while self.job and self._ended() is None and self.clock() < end:
                self._stops()
                time.sleep(TICK_S)
            if self.wish is not None:
                self.body.look(tilt=self.high, after=self.wish)

    def _goes(self, move: str, curve: float, dt: float) -> None:
        settled, self.meant = move == self.meant, move
        if self.job and move == self.move:
            self._goes_on(curve * dt * CURVE_DPS)
        elif settled:  # a thumb on its way there passes others
            self.looks()
            self.job = self.body.act(move, FIRST[0].get(move, FIRST[1]), label="led", looks=False)["id"]
            self.move, self.to, self.curved = move, None, False

    def _goes_on(self, turn: float) -> None:
        if self.move in WALKS and (turn or self.curved) and (now := self.body.now()):
            to = now.heading if self.to is None or not turn else self.to + turn  # no curve any more: on as he faces now
            self.to, self.curved = min(now.heading + AHEAD_DEG, max(now.heading - AHEAD_DEG, to)), bool(turn)
        with contextlib.suppress(BodyError):  # he has not taken his first step yet, or is about to take his last
            self.body.steer(self.to, THEN[0].get(self.move, THEN[1]), self.job)

    def _stops(self) -> None:
        if self.job:
            with contextlib.suppress(BodyError):
                self.body.steer(count=0, job=self.job)

    def _ended(self) -> str | None:
        """None: he is still at it. "": he is through with it, else why he is not."""
        job = self.body.teddyd.job(self.job)
        if job["state"] in ("queued", "running"):
            return None
        if job["state"] == "cancelled":
            return "I was given something else to do" if (now := self.body.now()) and now.job else "I was told to stop"
        return "" if job["state"] == "done" else job["error"] or "it did not work out"
