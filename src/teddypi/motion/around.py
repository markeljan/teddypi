"""He looks around, or turns to somebody.

    from teddypi.motion.around import STOPS, face, look_around, turn_by
    got = look_around(BodyClient())           # about 10 s: ahead, his head to the left, to the right, and back
    got.wide                                  # all that in one picture (height x width x 3, BGR), 195 degrees wide
    got.why                                   # why he saw less than that, or None
    look_around(BodyClient(), STOPS)          # the same with his whole body: 21 s and some steps for 155 degrees
    turn_by(BodyClient(), 45)                 # 45 degrees to the left, 4 s; with quick=False 8 s
    face(BodyClient(), look)                  # to whoever is there; look(jpeg).people says where (companion/sight.py)

The wide picture has a scale: 0 is where he looked when he began, and looks again now; "30 left" is what he faces after
turning 30 degrees to the left, two counts of `turn_left`. Straight things stay upright in it, whatever he leaned.

His neck turns as far as somebody lets him, 80 degrees to each side since 2026-12-28, in one turn that the camera checks
(motion/neck.py), and not at all while its servo is off or locked. Then, and for anything further to the side, he
turns with his everyday moves, so everything that watches over them does here too: his cable, the stop, his balance.
Whoever sends him somewhere else meanwhile, or stops him, ends it. Turns come out a little different every time; he
goes by his gyro and corrects until he is close enough.

Where he has seen somebody last he remembers for some minutes (`whom`), and there he looks for them first: on that side, or he
turns round to them at once. Until 2027 he forgot them as soon as he had turned away, and looked all around for 41 s. Where he
does not expect them he goes on to the next side while a model still reads his picture (`find`).

He turns in big twists of both feet, `quick_left`, in half the time that he needs step by step, `turn_left`. Where they
throw him or get him nowhere he does the rest step by step, and after the second time in a row every turn for an hour.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future, wait
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from threading import Thread, get_native_id

import numpy as np

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import UNKNOWN, BodyState, Eye, Frame
from teddypi.core.files import jot, kept
from teddypi.core.paths import run_dir, user_dir
from teddypi.motion import neck, usual

GLANCE_DEG, SHORT_DEG = 60.0, 4.0  # to look around his head turns so far to each side, and never quite to where it has to end
LOOK_S, THERE_DEG, SHARE = 15.0, 3.0, 0.2  # so long a look may take, and so close it has arrived, or within this share of it:
# his head goes a tenth less far than its servo is told (neck.GOES), and how far it went he sees
STOPS = (0, 40, -40)  # of his whole body, degrees from where he begins, + = left
SEARCH = (0, 60, -60)  # the same when he looks for somebody: people he sees 43 degrees to the left and 33 to the right
BEHIND = (-180, -245, -115)  # and then behind him: one half turn, and from there his head to both sides. No gap is left, though
# it turns a tenth less far than its servo is told, and comes back a little. He turns by the side that he has looked at last:
# while somebody still reads that picture he is on his way there already
BY_HEAD_DEG = 90.0  # so far aside his head alone finds somebody, as long as his feet stay where they are
ON_CABLES, BY_BODY = (-145, 140), (-145, -230)  # on his cables he does not get round and looks back from both sides; with a
# neck that does not turn his whole body takes two turns for it
LEVEL_DEG = 0.0  # his head held so high, his camera looks straight ahead: 20 degrees up and 32 down is what he sees
ROOM_DEG = -16.0  # with his head aside and lower than this he may see nothing but a bare carpet, too little to watch his neck by
NEAR_DEG = 9.0  # close enough: less than one count of a turn
NEAR_QUICK = 12.0  # ... after a quick turn: one count more takes him 20 degrees round, and he would turn to and fro
TRIES, MOST, MOST_QUICK = 3, 4, 12  # turns that may miss for one goal, counts in one turn and in a quick one
QUICKLY = True  # whether he turns in big twists, in half the time, when nobody says how
FAILS, SLOW_S = 2, 3600.0  # after that has gone wrong so many times in a row he turns step by step for so long
SLIPS_DEG = 4.0  # a count that turns him by no more than this has got him nowhere
COUNT_DEG = 15.0  # so far round he is told to go with each count of a quick turn. In the simulator he ends 5 degrees further on a
# smooth floor and 5 before that on carpets like his, however long the turn is (1920 turns, 2027-01-01)
BEYOND_DEG, SHARE_ROUND = 10.0, 0.8  # never more than so much further. A count that gets him less than this share of it slips
QUIET_S, PICTURE_S = 0.7, 3.0  # he stands still before a picture, after so long at the latest; so long he waits for one
STILL_S, STILL_DPS = 0.1, 3.0  # and that is still: so long turning and tipping no faster than that
NEXT_S = 5.0  # he keeps his knees bent so long after a turn: somebody looks at his picture, then he turns on
TICK_S = 0.05  # so often he asks himself on the way whether he has come far enough
AT_ONCE_S = 0.05  # he waits so long for what somebody sees in his picture, where he expects nobody
TREMBLES_S = 0.1  # so long after his head has got somewhere his picture may still be blurred
SAID_S = 0.1  # told to stop he stops first, and so long later at the latest everybody has heard of it
STANDS_S = 3.0  # at the latest after so long he stands, when he is told to stop with the next step or twist
TOLD, FORTY_S = ("walk", "turn", "quick"), 60.0  # the gaits in which he can be told that; forty steps take him 45 s
PASSING_S = 1.1  # a step to the left and one to the right: in the middle of a walk he takes the calmest picture of so long
SHAKY_DPS, SAME_S = 40.0, 0.03  # turning or tipping faster than that he sees nothing clearly; so well a pose fits a picture
CALM_DPS = 8.0  # and slower than that, as before his first step, as clearly as he needs: he waits for no better picture
LIGHTER = 14  # grey levels: a point of his picture that is lighter or darker by more than that shows something else now
UPRIGHT_DEG = 20.0  # leaning more than this he gets up before he looks
SEEN_S, UNKNOWN_M = 300.0, 1.2  # so long he remembers where he has seen somebody, and so far away is who comes without a guess
THERE_M = 0.3  # where he stands himself, or so near to it, there is nobody any more
FALLS_S = 4.0  # thrown over while he looks or thinks, he begins to get up by himself after so long at the latest
PX_PER_DEG, UP_DEG, DOWN_DEG = 6, 40, 40  # of the wide picture
SIDE_DEG = 30  # so far to each side he sees at least (`sides`)
SCALE_PX, INK, PAPER = 26, (40, 40, 40), (235, 235, 235)


@dataclass
class View:
    """What he saw at one stop."""

    bgr: np.ndarray | None
    heading: float  # of his eyes, degrees from where he began, + = left
    up: tuple = (-1.0, 0.0, 0.0)  # which way is up for his balance sensor (x down, y right, z backward)
    tilt: float = 0.0  # of his head, degrees, + = up
    pan: float = 0.0  # the same, + = left: his body faces heading - pan
    place: tuple = (0.0, 0.0, 0.0)  # where he stood, as `BodyState.place` counts
    joints: dict | None = None  # degrees, by name; None: not known, so he stood with his knees bent


LEVEL = View(None, 0.0)


@dataclass
class Around:
    views: list[View] = field(default_factory=list)
    why: str | None = None  # why he did not see everything, or is not back
    heading: float = 0.0  # where he looks now, degrees from where he began

    @property
    def wide(self) -> np.ndarray | None:
        return wide(self.views) if self.views else None


@dataclass
class Faced:
    found: bool  # somebody is there
    turned_deg: float = 0.0  # so far he turned, + = left
    why: str | None = None  # why he does not look at them now, or did not look everywhere
    person: dict | None = None  # what the look said about them


class Ended(Exception):
    """Somebody stopped him, sent him elsewhere, or he fell: nothing more of this."""


def sender() -> str:
    """Who sends him on an errand, for the event `errand`: this thread of this program. (`get_ident` is that of a thread before it
    as soon as that one has ended.)"""
    return f"{os.getpid()}-{get_native_id()}"


class NoNeed(Exception):
    """He has broken off a look or a turn to where he need not look any more."""


def _file() -> Path:
    return user_dir() / "quick_turns.json"  # {"wrong": so many times in a row, "t": when that was last}


def turns_quickly() -> bool:
    """Whether he does it in big twists when nobody says how."""
    last = kept(_file()) or {}
    return QUICKLY and not (last.get("wrong", 0) >= FAILS and 0 <= time.time() - last["t"] < SLOW_S)


def _learn(wrong: int) -> None:
    """A quick turn has gone wrong so many times on the floor where he stands, or 0: it went well."""
    before = (kept(_file()) or {}).get("wrong", 0)
    if wrong or before:
        jot(_file(), {"wrong": wrong and before + wrong, "t": int(time.time())})
    if before < FAILS <= before + wrong:
        text = "Turning quickly does not work on this floor. I turn step by step now."
        bus.publish("warn", {"kind": "turns", "text": text})


def falls(job: dict) -> int:
    """So often he fell in it without a push: his body tries a move once more when he has got up."""
    how = job.get("params") or {}
    lies = job["state"] != "done" and how.get("guard") == "tilt"
    return 0 if how.get("pushed") else how.get("recoveries", 0) + lies


def cut_off(job: dict, what: str, since: float) -> str:
    """Why a move that he was asked for then has not been done, as he can say it."""
    if job["state"] != "cancelled":
        return job.get("error") or f"{what} was {job['state']}"
    time.sleep(SAID_S)
    stopped = bus.recent("stopped", n=1, max_age_s=time.monotonic() - since)
    return "I was told to stop" if stopped else "I was given something else to do"


class Turning:
    """Turns by his gyro, and looks. Degrees count from where he faced at the beginning, + = left. may_turn is asked
    before every turn and raises BodyError when there is no room. quick: in big twists (`quick_left`), as long as they
    work, or step by step; None: as he always does (`turns_quickly`)."""

    def __init__(self, body: BodyClient, may_turn: Callable[[], None] = lambda: None, quick: bool | None = None) -> None:
        self.body, self.may_turn = body, may_turn
        self._go(turns_quickly() if quick is None else quick)
        head = (state := body.teddyd.state())["head"]
        self.cables = bool(state.get("tether", {}).get("on"))  # they let him go and turn only so far
        self._locked, (right, left) = head["locked"], head["range_deg"]["pan"]  # what is switched off counts as locked
        self.neck_turns = "pan" not in self._locked
        self.goes = (right + SHORT_DEG, left - SHORT_DEG) if self.neck_turns else (0.0, 0.0)  # his head, to the sides
        self._bent = 0.0  # until then he keeps his knees bent
        self.walked_cm = 0.0  # so far, as his legs say; what a turn takes him along does not count
        self.past: list[int] = []  # on which side he has just walked past something, 1 left, -1 right (`going.Floor`)
        self._me = sender()
        self._sent: float | None = None  # when that was; None: it is none, he only looks
        self.anew()

    def takes_over(self) -> None:
        """Somebody has just sent him on this errand. The one before it is over, also while he only thinks about what he has
        seen. Out of a walk he stops with the next step: before that he sees nothing clearly. And out of a turn with the next
        twist: cut off in the middle of one, he falls twice as often in the turn after it. Ended when he has been asked for
        something newer by then."""
        self._sent = time.monotonic()
        bus.publish("errand", {"by": self._me})
        time.sleep(TICK_S)  # who was about to let him walk for the one before has done it by then
        self._from_now(self._sent)
        while (before := self._walks()) and self._steps(before[1]) and time.monotonic() < self._sent + STANDS_S:
            with suppress(BodyError):  # he is about to stop
                self.body.steer(count=0, job=before[0])
            time.sleep(TICK_S)
        if before:
            with suppress(BodyError):
                self.act("ready")
        self.still_mine()

    def _before(self) -> tuple[int, dict]:
        """The move that he is still in from before this: its number, and what its file says."""
        from teddypi.lab.moves import read_file

        job = self.body.teddyd.state().get("job")
        if not job or job["id"] > self._job or not (path := usual.file(job["skill"])):
            return 0, {}
        return job["id"], read_file(path)

    def _walks(self) -> tuple[int, str] | None:
        """It is a walk or a turn: its number and its gait."""
        number, move = self._before()
        return (number, move["gait"]) if "gait" in move else None

    def _goes_down(self) -> bool:
        """It takes him to the floor, on his knees, or to sit there."""
        from teddypi.lab.moves import ends

        move = self._before()[1].get("move")
        return bool(move) and ends(move) != "standing"

    def _steps(self, gait: str) -> bool:
        """He is at it, and can be told on the way that it is enough. Before that he bends his knees, or gets up."""
        does = bus.recent("moving", n=1, max_age_s=FORTY_S)
        return gait.startswith(TOLD) and bool(does) and does[0].data.get("gait") == gait

    def another(self, over: float | None = None) -> bool:
        """Somebody has sent him on another errand since. over: this one has ended at that time, so the next one may come from
        the same thread."""
        if self._sent is None:
            return False
        newest = bus.recent("errand", n=1, max_age_s=time.monotonic() - (over or self._sent))
        return bool(newest) and (over is not None or newest[0].data["by"] != self._me)

    def anew(self) -> None:
        """He goes on from here with something new: ahead is where he faces now, and what somebody has had him do or look at
        until now does not end it."""
        s = self._from_now()
        self._began, self.goal = s.heading, 0.0  # goal: where he last turned to, he may have got there within some degrees
        self._wish: int | None = None  # the number of the last look that he was asked for by this
        self._aimed = math.inf  # and how high
        self._astray = False  # he need not look there any more, but his head is still on its way
        self.level = s.head[1] if "tilt" in self._locked else max(LEVEL_DEG, s.head[1])  # so high he sees people, + = up
        self._stands = s.tilt <= UPRIGHT_DEG and not self._goes_down()  # as far as he knows

    def _from_now(self, since: float | None = None) -> BodyState:
        self._since = since or time.monotonic()
        self._job = self.body.teddyd.state()["newest_job"]  # the last one that he was asked for before this, or by this
        return _now(self.body)

    def _go(self, quick: bool) -> None:
        """In big twists from now on, or step by step."""
        self.quick, self.most, self.near = quick, MOST_QUICK if quick else MOST, NEAR_QUICK if quick else NEAR_DEG
        self.moves = {way: f"{'quick' if quick else 'turn'}_{way}" for way in ("left", "right")}
        self.per_count = {way: COUNT_DEG if quick else measured(move) for way, move in self.moves.items()}
        self.beyond = dict.fromkeys(self.moves, 0.0)  # so much further than he was told a quick turn takes him, long or short

    @property
    def heading(self) -> float:
        return _now(self.body).heading - self._began

    @property
    def pan(self) -> float:
        """So far his head is turned, degrees, + = left. A neck that may not turn hangs straight."""
        return _now(self.body).head[0] if self.neck_turns else 0.0

    @property
    def tilt(self) -> float:
        return _now(self.body).head[1]

    @property
    def glances(self) -> tuple[float, float, float]:
        """Of his head, to look around: ahead, to the left and to the right."""
        return 0.0, min(GLANCE_DEG, self.goes[1]), max(-GLANCE_DEG, self.goes[0])

    def all_round(self, side: float = 1, ahead: float = 0.0) -> tuple[float, ...]:
        """Where he looks for somebody, one after the other: ahead, then to this side, 1 left, -1 right."""
        behind = ON_CABLES if self.cables else BEHIND if self.neck_turns else BY_BODY
        return tuple(ahead + math.copysign(1, side) * deg for deg in SEARCH + behind)

    def seeks(self, by_head: bool = False) -> tuple[tuple[float, ...], int]:
        """The same when nobody tells him where: after a look ahead where he has seen somebody last. Are they no longer there he
        looks all around from there, and turns back for it. His cables may not let him get so far round: then he looks as he
        always does. And which of these looks he expects to show them. by_head: only where his feet need not turn him."""
        off, (ahead, left, right) = last_seen(self.body), self.glances
        if by_head or off is None or abs(off) <= BY_HEAD_DEG:
            aside = (left, right) if (off or 1) > 0 else (right, left)
            return (ahead, *aside) if by_head else self.all_round(off or 1), int(abs(off or 0.0) > SIDE_DEG)
        there = self.heading + off
        return (0.0, there, *self.all_round(off)[1:]) if self.cables else (0.0, *self.all_round(off, there)), 1

    def fell(self, since: float) -> bool:
        """He has fallen since then, in a move or between two, and is up again. That is somewhere else, so what he saw lies in
        another direction now."""
        return self._gets_up() or bool(bus.recent("fell", n=1, max_age_s=time.monotonic() - since))

    def still_mine(self) -> None:
        """Ended when somebody has told him to stop since, or given him something else to do, also when that still waits for his
        next step."""
        if bus.recent("stopped", n=1, max_age_s=time.monotonic() - self._since):
            raise Ended("I was told to stop")
        if self.body.teddyd.state()["newest_job"] > self._job or self.another():
            raise Ended("I was given something else to do")

    def act(self, move: str, count: int = 1, hold_s: float = NEXT_S,
            enough: Callable[[BodyState, int], bool] | None = None, eyes: dict | None = None) -> dict:
        """What the job says when it is done. enough: asked all the time while he walks, with his state and the number of the
        job, whether that is as far as he may go. Then he puts his feet down side by side, and the job is "cut". Meanwhile it
        may steer him (`BodyClient.steer`). eyes: on whom they stay meanwhile (`BodyClient.act`)."""
        asked, on = time.monotonic(), {"eyes": eyes | {"after": self._wish}} if eyes else {}
        if enough is None:
            self.still_mine()
            job = self.body.act(move, count, wait=True, hold_s=hold_s, over=True, **on)  # what lies there it knows itself
        else:
            job = self._until(enough, move, count, hold_s, on)
        self._job, ended = job["id"], time.monotonic()
        if eyes and job.get("wish") is not None:  # that was a look of this errand
            high = [deg for deg in (eyes.get("then_deg"), eyes.get("tilt_deg")) if deg is not None]
            self._wish, self._aimed, self._astray = job["wish"], (*high, self._aimed)[0], False
        if not move.startswith(("turn", "quick", "get_up")):
            self.walked_cm += math.hypot(*job.get("went_cm") or ())
        if job["state"] != "done":
            if self.quick and (fell := falls(job)):
                _learn(fell)
            raise Ended(cut_off(job, move, asked))
        self._bent, self._stands = ended + hold_s, True
        return job

    def tries(self, move: dict, called: str = "the move") -> dict:
        """Does a move that he has made up, if it holds up in the simulator: `LabClient.try_move`. That he takes up his stand for
        it is no new wish of somebody."""
        self.still_mine()
        asked, teddyd = time.monotonic(), self.body.teddyd
        try:
            got = self.body.lab.try_move(move, run=True)
        except BodyError:  # his body is busy, and that may be why
            self.still_mine()
            raise
        if got["executed"]:
            self._job = (job := got["body"]["job"])["id"]
            if not got["body"]["ok"]:
                raise Ended(cut_off(job, called, asked))
        elif (newest := teddyd.state()["newest_job"]) > self._job and teddyd.job(newest)["label"] == "lab":
            self._job = newest
        return got

    def _until(self, enough: Callable[[BodyState, int], bool], move: str, count: int, hold_s: float, on: dict) -> dict:
        with bus.subscribe("moved", "errand") as ends:
            self.still_mine()
            job = self.body.act(move, count, hold_s=hold_s, looks=False, **on)["id"]  # whoever asks sees where he goes
            cut = over = False
            try:
                while (end := ends.get(TICK_S)) is None or end.data.get("job") != job:
                    over = over or end is not None and self.another()
                    if not cut and (now := _now(self.body)).job == job and (over or enough(now, job)):
                        cut = self._stop_walking(job)
            except BaseException:  # nobody watches his way any more
                self._stop_walking(job)
                raise
        did = self.body.teddyd.call("job", id=job)["job"]
        if (did.get("params") or {}).get("guard") == "cables":  # he has stopped by himself, on both feet
            did, cut = did | {"state": "done"}, True
        return did | {"cut": cut}

    def _stop_walking(self, job: int) -> bool:
        """With the next step. False: he has not begun to walk yet, or is about to stop anyway."""
        try:
            self.body.steer(count=0, job=job)
        except BodyError:
            return False
        return True

    @property
    def bent(self) -> bool:
        """He keeps his knees bent after his last step, so the next one comes at once."""
        return self._bent > time.monotonic()

    def rise(self) -> None:
        """Up from the floor before he looks where to go: lying he sees the ceiling, and on his knees half of the room."""
        if self.lies() or (now := _now(self.body)).sitting or now.kneeling:
            self.act("get_up")

    def lies(self) -> bool:
        """He lies there, or is on his way down in a move from before this ("lie down. No, come here")."""
        return _now(self.body).tilt > UPRIGHT_DEG or not self._stands

    def bend(self, hold_s: float = NEXT_S) -> None:
        """He stands with his knees bent, as after every step, and for a while: every picture from the same height."""
        if self._bent - time.monotonic() < NEXT_S / 2:
            self.act("ready", hold_s=hold_s)

    def to(self, goal: float) -> None:
        """BodyError when he may not turn there (his cable, no room, told to stop) or does not get round, Ended when
        somebody ended it. His head does nothing for it."""
        self._round(goal)

    def turn_to(self, them: float, then: float | None = None) -> None:
        """`to` somebody who is there. His eyes stay on them while his feet turn him, so he need not look ahead first and
        begins at once. then: in the end he looks straight ahead and so high, down at his way; None: at them. Has he fallen on
        the way, he goes no further than that: he has to look for them anew."""
        off, self.goal, began = them - self.heading, them, time.monotonic()
        if not self.neck_turns or abs(off) < NEAR_DEG:
            self.straighten(then, off if self.neck_turns and then is None and abs(off) > THERE_DEG else 0.0)
            self._round(them, until=began)
            return
        if abs(self.pan) > THERE_DEG and (self._astray or self.tilt < ROOM_DEG):  # else it comes back blindly when he is round
            with suppress(BodyError):
                self.glance(self.pan / neck.GOES, ROOM_DEG)
        self._my_eyes()
        high, before = None if then is not None else self._goes(0.0, None).get("tilt"), self._wish
        with bus.subscribe("looked") as ends:
            self._round(them, {"heading": self._began + them, "tilt_deg": high, "then_deg": then}, began)
            if self.fell(began):
                return
            if then is not None and self._wish != before:  # first his camera checks that his head has come along
                self._looked(ends)
        if then is not None or self._head_is_mine() and abs(self.pan - (them - self.heading)) > NEAR_QUICK:
            self.straighten(then)  # his eyes have not come along

    def turn_on(self, goal: float, unless: Callable[[], bool] | None = None) -> None:
        """`to`, where nobody is: meanwhile he looks ahead again, and as high as he sees people. unless: asked on the way, whether
        he need not go there any more (NoNeed)."""
        enough = (lambda now, job: unless()) if unless else None
        ahead, eyes = self._goes(0.0, None), None
        if "pan" not in ahead or abs(goal - self.heading) < NEAR_DEG:
            self.straighten()
        else:
            self._my_eyes()
            eyes = {"heading": None, "tilt_deg": ahead.get("tilt")}
        self._round(goal, eyes, enough=enough)
        if unless and unless():
            raise NoNeed

    def _round(self, goal: float, eyes: dict | None = None, until: float | None = None,
               enough: Callable[[BodyState, int], bool] | None = None) -> None:
        """until: no further than to where he falls after that. enough: see `act`."""
        left, turned, self.goal = TRIES, False, goal
        while left and abs(off := goal - self.heading) >= (self.near if turned else NEAR_DEG):
            way = "left" if off > 0 else "right"
            self.may_turn()
            count = max(1, round((abs(off) - self.beyond[way]) / self.per_count[way]))
            was, asked = self.heading, time.monotonic()
            took = min(self.most, count)
            try:
                job = self.act(self.moves[way], took, enough=enough, eyes=eyes)
            except BodyError:
                if not self.quick:
                    raise
                if took <= MOST:
                    self._go(False)
                self.most = MOST  # not all the way at once: in pieces, as far as his cables let him
                continue
            self.still_mine()  # who had enough of it, or wants something else, has ended it early
            if not self.cables and self.fell(asked):  # up again, he has taken the shorter way round to there
                self._began += 360 * round((self.heading - goal) / 360)
            if job.get("cut") and not falls(job):  # that he has not got far says nothing about this floor
                return
            went, turned = (self.heading - was) / took * (1 if off > 0 else -1), True
            wrong = self.quick and (falls(job) or int(went <= SLIPS_DEG))
            if self.quick:
                _learn(wrong)
            if wrong:
                self._go(False)
            if until is not None and self.fell(until) or job.get("cut"):
                return
            if wrong:
                continue
            if went > SLIPS_DEG and not self.fell(asked):  # his carpet may be another one than in the simulator
                slips = not self.quick or went < SHARE_ROUND * COUNT_DEG
                self.per_count[way] = went if slips else COUNT_DEG
                self.beyond[way] = 0.0 if slips else min(BEYOND_DEG, took * (went - COUNT_DEG))
            left -= count <= self.most or went <= SLIPS_DEG  # a long way takes as many turns as it takes, if he gets on
            if went < 0:  # downhill on a slippery floor
                break
        if abs(goal - self.heading) > 2 * NEAR_DEG:
            raise BodyError("my feet slip on this floor, and I don't get round")

    def view(self) -> View:
        """What he sees now, as soon as he stands still."""
        until = time.monotonic() + QUIET_S
        while time.monotonic() < until and not self._still():
            time.sleep(TICK_S)
        return self._seen()

    def _still(self) -> bool:
        turns = self.body.feed.window(STILL_S)["gyro"]  # over some samples: a single one of its coarse axis says little
        return len(turns) > 0 and float(np.linalg.norm(turns.mean(0))) < STILL_DPS

    def glance(self, pan: float | None = None, tilt: float | None = None, unless: Callable[[], bool] = lambda: False,
               soon: Callable[[View], bool] | None = None) -> View:
        """What he sees with his head turned so far, + = left, or held so high, + = up; the body does nothing for it.
        BodyError when his neck cannot get there, Ended when somebody else wants his head or his body meanwhile, or stops
        him. unless: see `turn_on`. soon: gets what he sees as soon as his head is there, up to 3 s before his neck is sure of
        that, until it wants no more of it (True). After a BodyError nobody knows where that was."""
        self.still_mine()
        asked = {axis: deg for axis, deg in (("pan", pan), ("tilt", tilt)) if deg is not None}
        self._my_eyes()
        if not self._astray:
            self._seen()  # whoever moves his head just now ends first, and without a camera his neck stays still
        self._aimed = asked.get("tilt", self._aimed)
        with bus.subscribe("looked") as ends:
            self._wish, self._astray = self.body.look(**asked)["wish"], False
            end = self._looked(ends, unless, soon)
        if not all(arrived(end[axis], deg) for axis, deg in asked.items()):
            raise BodyError(end["why"] or "my head did not get there")
        return self._seen()

    def _my_eyes(self) -> None:
        """Ended when somebody else wants his head."""
        if not self._head_is_mine():
            raise Ended("I was told to look somewhere else")

    def _head_is_mine(self) -> bool:
        """Nobody else has wanted him to look somewhere since his last look for this."""
        return self._wish is None or self.body.teddyd.state()["head"]["wish"] == self._wish

    def _looked(self, ends, unless: Callable[[], bool] = lambda: False, soon: Callable[[View], bool] | None = None) -> dict:
        """How his last look for this has ended, as soon as it has."""
        since, head = time.monotonic(), None
        while (end := ends.get(TICK_S)) is None or end.data.get("wish") != self._wish:  # or one before this has ended
            if soon and (frame := Eye("head").latest()):
                before, head = head, self._sent_there()
                if (head and before and head["head_revision"] == before["head_revision"]
                        and (view := self._arrives(frame, head)) and soon(view)):
                    soon = None
            if unless():
                self._astray = True
                raise NoNeed
            if time.monotonic() > since + LOOK_S:
                raise BodyError("my neck does not answer")
        if "stop" in end.data["why"]:  # "stopped", or "overruled by a stop or a newer head command"
            raise Ended("I was told to stop, or to look somewhere else")
        return end.data

    def _sent_there(self) -> dict | None:
        """The state of his head when it has been sent to where his last look for this takes it. For a moment it knows where it is
        to go and has not set out: then `head_revision` is still that of the pulse before."""
        head = self.body.teddyd.state()["head"]
        there = all(abs(deg - head["goal_deg"][axis]) < 1 for axis, deg in head["head_deg"].items())
        return head if there and head["wish"] == self._wish else None

    def _arrives(self, frame: Frame, head: dict) -> View | None:
        """What he sees from there, while his neck still makes sure that it is there. None: it was on its way then."""
        taken = frame.mono - frame.meta.get("capture_uncertainty_s", 0.0)
        if frame.meta.get("head_revision") != head["head_revision"] or taken < head["head_settled_at"] + TREMBLES_S:
            return None
        pan, tilt = (neck.GOES * head["head_deg"][axis] for axis in ("pan", "tilt"))
        return self._saw(frame.bgr, _now(self.body), pan, tilt)

    def looks(self, pan: float = 0.0, tilt: float | None = None, **how) -> View:
        """`glance` where his head does not point there yet, else `view`. tilt: None = so high that he sees people."""
        return self.glance(**goes, **how) if (goes := self._goes(pan, tilt)) else self.view()

    def straighten(self, tilt: float | None = None, pan: float = 0.0) -> None:
        """Somebody asked him to look aside a moment ago, or he has looked at the floor: who turns with his body looks
        ahead, and so high that he sees people, or so low."""
        if goes := self._goes(pan, tilt):
            with suppress(BodyError):
                self.glance(**goes)

    def let_go(self, over: float | None = None) -> None:
        """Somebody wants something else of him. His head, which looks at the floor only for this, comes up when that is over,
        unless they want it higher or lower themselves. To one side is neither. over: when it was over, some time ago."""
        low = min(self.tilt, self._aimed)  # has it only begun to go down his daemon would let it go on some time
        if self._wish is not None and low < self.level - THERE_DEG:
            with suppress(BodyError):
                head = self.body.teddyd.state()["head"]
                aside = head["goal_deg"]["tilt"] == round(self._aimed, 1) and not self.another(over)
                self.body.look(tilt=self.level, after=head["wish"] if aside else self._wish)

    def _goes(self, pan: float, tilt: float | None) -> dict[str, float]:
        """What is left for his neck to do until his head points there. Is it on its way elsewhere, that is everything."""
        tilt = self.level if tilt is None else tilt
        there = (False, False) if self._astray else (abs(self.pan - pan) <= THERE_DEG, arrived(self.tilt, tilt))
        return {axis: deg for axis, deg, is_there in zip(("pan", "tilt"), (pan, tilt), there) if not is_there}

    def _seen(self) -> View:
        eye, since = Eye("head"), time.monotonic()
        until = since + PICTURE_S
        while (frame := eye.latest()) is None or frame.mono < since or frame.meta.get("head_moving"):
            if frame is not None and frame.mono >= since:  # his head is still on its way
                until = min(frame.mono + PICTURE_S, since + LOOK_S)
            if time.monotonic() > until:
                raise BodyError("the camera in my head gives no picture")
            time.sleep(0.03)
        if self._gets_up():
            return self._seen()
        return self._saw(frame.bgr, s := _now(self.body), self.pan, s.head[1])

    def _saw(self, bgr: np.ndarray, s: BodyState, pan: float, tilt: float) -> View:
        return View(bgr, s.heading - self._began + pan, tuple(s.up), tilt, pan, tuple(s.place), degrees(s.joints))

    def _gets_up(self) -> bool:
        """Has something thrown him over while he looked or thought, he gets up by himself (`teddyd`), and then he goes on with
        this, or when whoever has picked him up puts him down. After a stop he would wait for somebody to ask him for a move:
        whoever sent him on this has. Ended when he stays down."""
        if _now(self.body).tilt <= UPRIGHT_DEG or not self._stands:
            return False
        until = time.monotonic() + FALLS_S
        while (s := _now(self.body)).busy or s.tilt > UPRIGHT_DEG:
            self.still_mine()
            if s.busy or s.held:
                until = time.monotonic() + FALLS_S
            elif self.body.teddyd.state()["stays_down"] and bus.recent("fell", n=1, max_age_s=time.monotonic() - self._since):
                self.act("get_up")
                return True
            elif time.monotonic() > until:
                raise Ended("I fell over")
            time.sleep(TICK_S)
        return True

    def passing(self, tilt: float) -> View:
        """What he sees in the middle of a walk, at the calmest moment of a whole step: his head turns and tips by up to 60
        degrees a second, then by 10 to 20, and that blurs his picture by 3 to 5 pixels. But first he waits until his head has
        got down to `tilt`, and his body knows that. BodyError: he sees nothing clearly."""
        eye, seq, began, calm, best = Eye("head"), 0, time.monotonic(), SHAKY_DPS, None
        end = began + PASSING_S
        while (frame := eye.next(seq, max(0.0, end - time.monotonic()))) is not None:
            seq, rows = frame.seq, self.body.feed.window(0.5)
            if not len(rows):
                continue
            at = int(np.abs(rows["mono"] - frame.taken).argmin())
            if frame.meta.get("head_moving") or not arrived(float(rows["head"][at][1]), tilt):
                end = min(began + PICTURE_S, time.monotonic()) + PASSING_S
                continue
            # over some samples: a single one of its coarse axis says little
            turns = float(np.linalg.norm(rows["gyro"][max(0, at - 2):at + 3].mean(0)))
            if turns < calm and abs(rows["mono"][at] - frame.taken) < SAME_S:
                calm, best = turns, (frame.bgr, rows[at])
                if calm < CALM_DPS:
                    break
        if best is None:
            raise BodyError("I see nothing clearly while I walk")
        (bgr, row), pan = best, self.pan
        return View(bgr, float(row["heading"]) - self._began + pan, tuple(map(float, row["up"])), float(row["head"][1]), pan,
                    tuple(map(float, row["place"])), degrees(row["joints"]))


def look_around(body: BodyClient, stops: Sequence[float] = (), may_turn: Callable[[], None] = lambda: None) -> Around:
    """A picture ahead, one to the left and one to the right, by his head alone. With `stops`, or where his neck may not turn
    or does not get there, he turns with his whole body (STOPS), and back. What went wrong is in `why`; he looks ahead again
    unless he was stopped, fell or was given something else to do."""
    out, turning, stiff = Around(), Turning(body, may_turn), None  # stiff: why his neck does not get there
    turning.takes_over()
    try:
        if by_head := turning.neck_turns and not stops:
            stiff = _by_head(turning, out.views)
        if stiff:
            turning.view()  # without a picture he need not turn either
        if stiff or not by_head:
            _by_body(turning, out.views, stops or STOPS[len(out.views):])
    except Ended as e:
        out.why = str(e)
    except BodyError as e:
        out.why = stiff or str(e)
    out.heading = round(turning.heading, 1)
    return out


def _by_head(turning: Turning, views: list[View]) -> str | None:
    """His feet stay where they are. Why he does not see one of the sides like that, or None."""
    was = turning.tilt
    high = turning.level if turning.level - was > THERE_DEG else None  # None: his head stays as high as it is
    if (s := _now(turning.body)).busy or s.tilt > UPRIGHT_DEG:
        turning.act("stand")
    for pan in turning.glances:
        try:
            views.append(turning.glance(pan, high))
        except BodyError as e:
            return str(e)
    turning.glance(0.0, None if high is None else was)
    return None


def _by_body(turning: Turning, views: list[View], stops: Sequence[float]) -> None:
    """With all of him, and back, also from where he gets no further."""
    turning.straighten()
    turning.bend()
    try:
        for stop in stops:
            turning.to(stop)
            views.append(turning.view())
    except BodyError:
        with suppress(BodyError):
            turning.to(0.0)
        raise
    turning.to(0.0)


def turn_by(body: BodyClient, deg: float, may_turn: Callable[[], None] = lambda: None,
            quick: bool | None = None) -> tuple[float, str | None]:
    """Turn by so many degrees, + = left, as closely as his steps allow (NEAR_QUICK, step by step NEAR_DEG). How far he
    turned, and why not all of it, or None. quick: see `Turning`."""
    turning, why = Turning(body, may_turn, quick), None
    try:
        turning.takes_over()
        turning.to(deg)
    except (BodyError, Ended) as e:
        why = str(e)
    return round(turning.heading, 1), why


def face(body: BodyClient, look: Callable[[bytes], object], x: float | None = None,
         may_turn: Callable[[], None] = lambda: None, quick: bool | None = None) -> Faced:
    """Turn to somebody, best to one who looks at him. look(jpeg) says who is in the picture: `.people`, each with "x"
    from 0, left, to 1, right, and perhaps "facing" and "distance_m". Nobody ahead: he looks to the left and to the
    right, with his head alone where his neck goes so far, and then behind him, up to a minute. When nobody is there he
    looks ahead again. x: where in his picture he saw them a moment ago. quick: see `Turning`."""
    turning, out = Turning(body, may_turn, quick), Faced(False)
    try:
        turning.takes_over()
        since, where = time.monotonic(), None
        while (out := find(turning, look, x, where)).found:
            turning.turn_to(turning.goal)
            if not turning.fell(since):
                break
            since, x, where = time.monotonic(), None, turning.all_round(ahead=turning.goal)
    except (BodyError, Ended) as e:
        out.why = str(e)
    out.turned_deg = round(turning.heading, 1)
    return out


def find(turning: Turning, look: Callable[[bytes], object], x: float | None = None, where: Sequence[float] | None = None,
         meanwhile: Callable[[], None] = lambda: None, by_head: bool = False) -> Faced:
    """Who `face` turns to: `turning.goal` is where they are. When nobody is there he looks ahead again. Ended when somebody
    ended it. where: he looks there one after the other, degrees to his left; None: all around him, first where he has seen
    somebody last. by_head: only as far as he sees with a neck that turns, and his feet do nothing for it.

    A look takes more than a second. Where he expects them he waits for what it says, and does this meanwhile, and so after a
    half turn, which shows him nearly half of all that he has not seen yet, and before his feet go anywhere else. His head
    goes on to the next side, and comes back when they have been there. Nor does he wait until his neck is sure that it is
    where it should be: somebody looks at what he sees there already."""
    out = Faced(x is not None)
    if x is not None:
        turning.goal = turning.heading + turning.pan + bearing(x)
        return out
    by_head = by_head and turning.neck_turns
    asked: tuple[View, Future] | None = None  # his last picture, and what somebody sees in it
    early = False  # that is from this stop already

    def there() -> bool:
        """Somebody was in that picture. He waits for whoever looks at it."""
        nonlocal asked
        if asked:
            (view, says), asked = asked, None
            if people := says.result().people:
                out.person, off = whom(view, people)
                out.found, out.why, turning.goal = True, None, view.heading + off
        return out.found

    def seen() -> bool:
        """The same, as far as anybody knows by now."""
        return out.found or asked is not None and asked[1].done() and there()

    def goes_on(n: int) -> bool:
        """Before anybody knows: with his head, and with his feet only to where he expects them."""
        return n in (expected, len(stops)) or _by_neck(turning, stops[n])

    def asks(view: View | None) -> bool:
        """What is there? One picture after the other. None: his neck has not got to where the last one was from."""
        nonlocal asked, early
        if view and not asked:
            asked, early = (view, beside(look, _jpeg(view))), True
        elif early and not view:
            asked, early = None, False
        return early

    try:
        if not by_head and turning.lies():
            turning.act("get_up")
        stops, expected = (where, 0) if where else turning.seeks(by_head)
        for n, stop in enumerate(stops):
            early, view, waits = False, None, n == expected or abs(stop - turning.heading) > BY_HEAD_DEG
            try:
                view = _towards(turning, stop, seen, asks, by_head)
            except BodyError as e:  # no room on this side, perhaps on the other
                out.why = str(e)
            except NoNeed:
                return out
            if not early:
                if there():  # in the picture before this one
                    return out
                if view is None:
                    continue
                asks(view)
            if waits:
                meanwhile()
            elif asked and goes_on(n + 1) and not wait([asked[1]], AT_ONCE_S).done:
                continue
            if there():
                return out
        if there():
            return out
        if by_head:
            turning.straighten()
        else:
            _somebody().unlink(missing_ok=True)
            turning.turn_on(0.0)
    except BodyError as e:
        out.why = str(e)
    return out


def _towards(turning: Turning, deg: float, unless: Callable[[], bool], soon: Callable[[View | None], bool], by_head: bool
             ) -> View:
    """What there is so far to the left of where he began. His head turns there, and where it does not reach his feet go all the
    way: then he faces whoever is there, and his head sees both sides. But on his cables they go only as far as his neck does
    not. When his neck does not get there, all of him turns. unless, soon: see `Turning.glance`; None: that was elsewhere."""
    if turning.neck_turns:
        _, left, right = turning.glances
        if not _by_neck(turning, deg):
            turning.turn_on(deg - min(left, max(right, deg - turning.heading)) if turning.cables else deg, unless)
        aside = min(turning.goes[1], max(turning.goes[0], deg - turning.heading))
        try:
            return turning.looks(aside if abs(aside - turning.pan) > turning.near else turning.pan, unless=unless, soon=soon)
        except BodyError:
            soon(None)
            if by_head:
                raise
    turning.straighten()
    turning.turn_on(deg, unless)
    return turning.view()


def _by_neck(turning: Turning, deg: float) -> bool:
    """His head alone gets there, or as near to it as his feet would."""
    (right, left), off = turning.goes, deg - turning.heading
    return turning.neck_turns and right - turning.near <= off <= left + turning.near


def _somebody() -> Path:
    return run_dir() / "somebody.json"  # {"at": where he has seen somebody last, as `now().place` counts, "mono": when}


def whom(view: View, people: Sequence[dict]) -> tuple[dict, float]:
    """Best somebody who looks at him, else whoever is nearest, and how many degrees to the left of where he looks they are. That
    place he remembers."""
    them = min(people, key=lambda p: (not p.get("facing"), p.get("distance_m") or 99.0))
    off = bearing(them["x"], view)
    if -view.up[0] >= math.cos(math.radians(UPRIGHT_DEG)):  # lying he does not know which way he looks
        remember(spot_from(view.place, (them.get("distance_m") or UNKNOWN_M, view.pan + off)))
    return them, off


def noticed(s: BodyState | None, people: Sequence[dict]) -> None:
    """His eyes are always open, and who was in a picture that they took while he stood like that he remembers, too."""
    if people and s and not math.isnan(s.head[0]):
        whom(View(None, 0.0, tuple(s.up), s.head[1], s.head[0], tuple(s.place)), people)


def remember(spot: tuple[float, float]) -> None:
    """Somebody is there."""
    jot(_somebody(), {"at": [round(metres, 2) for metres in spot], "mono": time.monotonic()})


def last_seen(body: BodyClient) -> float | None:
    """So many degrees to his left somebody was when he saw them last. None: that is too long ago, or somebody has put him down
    elsewhere since, or he has gone there himself."""
    last = kept(_somebody()) or {}
    ago = time.monotonic() - last.get("mono", -math.inf)
    if not 0 <= ago < SEEN_S or bus.recent("felt.set_down", n=1, max_age_s=ago):
        return None
    far, off = towards(_now(body).place, last["at"])
    return off if far > THERE_M else None


def towards(at: Sequence[float], spot: Sequence[float]) -> tuple[float, float]:
    """From where he stands to this spot, both as `now().place` counts: metres, and degrees to his left."""
    x, y = spot[0] - at[0], spot[1] - at[1]
    return math.hypot(x, y), (math.degrees(math.atan2(y, x)) - at[2] + 180) % 360 - 180


def spot_from(at: Sequence[float], seen: tuple[float, float]) -> tuple[float, float]:
    """The other way round: what is so many metres away and so many degrees to his left."""
    a = math.radians(at[2] + seen[1])
    return at[0] + seen[0] * math.cos(a), at[1] + seen[0] * math.sin(a)


def beside(does: Callable, *args, **how) -> Future:
    """What it says, for later: it is done beside whatever he does meanwhile."""
    says = Future()

    def do() -> None:
        try:
            says.set_result(does(*args, **how))
        except Exception as e:  # for whoever asks what it says
            says.set_exception(e)

    Thread(target=do, name="beside", daemon=True).start()
    return says


def _now(body: BodyClient):
    if (s := body.now()) is None:
        raise BodyError("my body does not answer")
    return s


def arrived(deg: float, goal: float) -> bool:
    """His head has got to where it was to look, as well as his neck knows that."""
    return abs(deg - goal) <= max(THERE_DEG, SHARE * abs(goal))


def degrees(counts: Sequence[int]) -> dict[str, float] | None:
    """His joints as the feed has them, as angles by name. None: one of them has not answered yet."""
    from teddypi.lab.calibration import Calibration
    from teddypi.lab.joints import JOINTS

    if UNKNOWN in counts:
        return None
    cal = Calibration.load(user_dir() / "lab" / "calibration.json")
    return {j.name: cal.to_deg(i, float(counts[i - 1])) for i, j in JOINTS.items()}


def measured(move: str) -> float:
    """How far one count of a walk (metres) or a turn (degrees) takes him in the simulator, as he does it now."""
    went = json.loads(usual.file(usual.of(move)).read_text())["verified"]["travel"]
    far = abs(went["turn_deg"]) if move.startswith(("turn", "quick")) else math.hypot(went["forward_m"], went["left_m"])
    return far / went["steps"]


def _jpeg(view: View) -> bytes:
    import cv2

    return cv2.imencode(".jpg", view.bgr, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def small(view: View) -> np.ndarray:
    """His picture, grey and so small that only what is large in it counts."""
    import cv2

    return cv2.resize(np.asarray(view.bgr), (80, 60), interpolation=cv2.INTER_AREA).mean(axis=2)


def changes(one: np.ndarray, two: np.ndarray) -> np.ndarray:
    """Where a `small` picture is another one. That all of it got lighter or darker does not count."""
    off = one - two
    return np.abs(off - np.median(off)) > LIGHTER


# ---- one picture of all ----------------------------------------------------------------------------------------------


def sides() -> tuple[float, float]:
    """How far to the left and to the right of where his head points he sees, degrees."""
    return bearing(0.0), -bearing(1.0)


def _axes(view: View) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Where he looks (level), to the right of that, and up, as his head has them: x right, y down, z ahead."""
    torso, (down, right, back), pan = neck.axes(view.pan, view.tilt).T, view.up, math.radians(view.pan)
    up = torso @ (-back, -right, -down)  # his torso's axes: ahead, left, up
    up = up / np.linalg.norm(up)
    ahead = torso[:, 0] - (torso[:, 0] @ up) * up
    ahead /= np.linalg.norm(ahead)
    ahead = math.cos(pan) * ahead - math.sin(pan) * np.cross(ahead, up)
    return ahead, np.cross(ahead, up), up


def bearing(x: float, view: View | None = None, y: float = 0.5) -> float:
    """How far to the left (degrees, to the right is negative) of where he looks something is that he sees there in his
    picture: x from 0, left, to 1, right, y from 0, top, to 1, bottom. view: with his lean and his head's tilt; without
    it both are level."""
    return sight(x, y, view or LEVEL)[0]


def sight(x: float, y: float, view: View) -> tuple[float, float]:
    """In which direction he sees that: `bearing`, and how many degrees above the horizon."""
    ahead, aside, up = _axes(view)
    ray = neck.Lens.load().rays([[x * 640, y * 480]])[0]
    level = math.hypot(ray @ ahead, ray @ aside)
    return -math.degrees(math.atan2(ray @ aside, ray @ ahead)), math.degrees(math.atan2(ray @ up, level))


def pixels(view: View, left_deg: np.ndarray, up_deg: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Where in his picture he sees these directions (degrees to the left of where he began, degrees above the
    horizon): x, y, and whether he sees them at all."""
    ahead, aside, up = _axes(view)
    a, e = np.radians(left_deg - view.heading), np.radians(up_deg)
    d = (np.cos(e) * np.cos(a))[..., None] * ahead - (np.cos(e) * np.sin(a))[..., None] * aside
    d = d + np.sin(e)[..., None] * up
    at, seen = neck.Lens.load().pixels(d.reshape(-1, 3))
    return at[:, 0].reshape(a.shape), at[:, 1].reshape(a.shape), seen.reshape(a.shape)


def wide(views: list[View]) -> np.ndarray:
    """All pictures in one, left is left, with a scale in degrees on top. Where two overlap, the one that looks there
    more directly counts more."""
    import cv2

    left, right = sides()
    first, last = max(v.heading for v in views) + left, min(v.heading for v in views) - right
    left = np.arange(first, last, -1 / PX_PER_DEG)
    left_deg, up_deg = np.meshgrid(left, np.arange(UP_DEG, -DOWN_DEG, -1 / PX_PER_DEG))
    total, weight = np.zeros((*left_deg.shape, 3), np.float32), np.zeros(left_deg.shape, np.float32)
    for view in views:
        u, v, seen = pixels(view, left_deg, up_deg)
        w = np.where(seen, np.maximum(1 - np.abs(left_deg - view.heading) / 60, 0.05) ** 6, 0).astype(np.float32)
        total += w[..., None] * cv2.remap(view.bgr, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR)
        weight += w
    rows = np.flatnonzero((weight > 0).mean(1) > 0.5)
    rows = slice(rows[0], rows[-1] + 1) if len(rows) else slice(None)
    out = (total[rows] / np.maximum(weight[rows], 1e-6)[..., None]).round().astype(np.uint8)
    scale = np.full((SCALE_PX, out.shape[1], 3), PAPER, np.uint8)
    for deg in range(math.ceil(last / 15) * 15, math.floor(first / 15) * 15 + 1, 15):
        x, text = round((first - deg) * PX_PER_DEG), str(abs(deg)) + (" left" if deg > 0 else " right" if deg else "")
        cv2.line(scale, (x, SCALE_PX - 7), (x, SCALE_PX), INK, 1)
        half = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)[0][0] // 2
        cv2.putText(scale, text, (x - half, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, INK, 1, cv2.LINE_AA)
    return np.concatenate([scale, out])
