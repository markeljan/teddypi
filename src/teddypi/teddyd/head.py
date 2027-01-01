"""The head's own thread. Asking returns at once; `motion/neck.py` then turns it there in one go and checks that with the
camera, because the neck reports nothing back and its pan servo breaks when it is driven far one way.

The pan servo failed on 2026-12-09 and ran to its end stop on any pulse. While pan is off channel 2 never gets a pulse:
TEDDYPI_PAN=1, or the setting "head may turn" (core/settings.py), turns it on.

`epoch` counts everything that overrules a movement in progress: a newer request or a stop. Whatever the head is doing
belongs to one epoch, and no pulse leaves after that epoch has passed or while the stop latch is on. The pulse that is still
at work then ends where the head is (`_hold`), and no later look goes on with one that was stopped. Only a nod overrules no
look: "look up" and then "nod", and he looks up and nods there. Whoever asked to
hear how a look ended (`done`) always does, also when it was overruled before it began.
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from teddypi.core import overlay
from teddypi.hal.proto import PwmCmd
from teddypi.motion.neck import CENTRE_US, CHANNEL, US_PER_DEG, Look, Neck

log = logging.getLogger(__name__)
PAN = os.environ.get("TEDDYPI_PAN") == "1"  # may it turn sideways at all?
AXIS = {ch: axis for axis, ch in CHANNEL.items()}
GESTURES = {"look_left": (30, None), "look_right": (-30, None), "look_up": (None, 30), "look_down": (None, -45),
            "look_center": (0, 0), "nod": "tilt", "shake_head": "pan"}  # (pan, tilt) to look at, or the axis to swing
SAYS = {"look_left": "turn head left", "look_right": "turn head right", "look_up": "tilt head up",
        "look_down": "tilt head down", "look_center": "head straight", "nod": "nod yes", "shake_head": "shake head no"}


HOLD_MS = 40  # as quickly as that the board holds a head that is on its way
AT_END_DEG = 4.5  # asked to look further when it is this close to the end of its range, the head hardly moves any more


class HeadBusy(ValueError):
    """Overruled by a stop or a newer head command."""


class Head:
    def __init__(self, board, eye: Callable = lambda: None, attitude: Callable = lambda t: None,
                 state_file: Path | None = None, pan: bool | None = None, past: Callable = lambda t: ()) -> None:
        self.board = board
        self.pan_ok = PAN if pan is None else pan
        self.epoch = self._running = 0
        self.revision = 0  # counts the pulses sent; a picture carries the one it was taken under
        self.wishes = 0  # counts where somebody has asked it to look; no stop, no nod, and no look at the carpet of his own
        self.settled_at = 0.0
        self.busy = False  # somebody has asked it to look somewhere, and it has not got there
        self.blocked = False  # the stop latch
        self.stuck: str | None = None
        self.running = True
        self.on_stuck: Callable[[str], None] = lambda why: None
        self._cond = threading.Condition()  # sending and overruling only; never held while anything moves
        self._todo: list[tuple] = []  # (epoch, fn(cancelled) -> Look, done): the nods last
        self._aims = False  # what is on its way, or begins next, is a look to `goal`
        self._never: list[Callable[[Look], None]] = []  # the `done` of what was overruled before it began
        self._sent = {axis: self._asked_before(axis) for axis in CHANNEL}
        self._way: dict[str, tuple[float, float, float, float]] = {}  # from where, to where, since when and until when
        self.goal = dict(self._sent)
        self.neck = Neck(self._send, eye, pan=self.pan_ok, body=attitude, past=past, at=(self._sent["pan"], self._sent["tilt"]),
                         state_file=state_file, sleep=self._pause)
        overlay.when_changed("teddyd.head:PAN", self._pan)
        self._thread = threading.Thread(target=self._loop, name="neck", daemon=True)
        self._thread.start()

    def _pan(self) -> None:
        """Somebody has switched it on or off while he runs."""
        self.pan_ok = PAN
        self.neck.off = {} if PAN else {"pan": "switched off"}

    def _asked_before(self, axis: str) -> float:
        """Where the board last sent this servo (it remembers across our restarts)."""
        try:
            pulse = self.board.pwm_read(CHANNEL[axis], PwmCmd.READ_POSITION)
        except Exception:
            pulse = None
        return 0.0 if not pulse else (pulse - CENTRE_US[axis]) / US_PER_DEG

    # ---- the wire ---------------------------------------------------------------------------------------------------

    def _send(self, ms: int, pulses: dict[int, int]) -> None:
        with self._cond:
            if self.blocked or self.epoch != self._running:
                for ch in pulses:
                    self.neck.command[AXIS[ch]] = self._sent[AXIS[ch]]  # it was not carried out
                raise HeadBusy("cancelled by stop or a newer head command")
            self.board.head(ms, pulses)
            now = time.monotonic()
            was = {axis: self._at(axis, now) for axis in CHANNEL}
            self._sent |= {AXIS[ch]: (p - CENTRE_US[AXIS[ch]]) / US_PER_DEG for ch, p in pulses.items()}
            self._way |= {AXIS[ch]: (was[AXIS[ch]], self._sent[AXIS[ch]], now, now + ms / 1000) for ch in pulses}
            self.revision += 1
            self.settled_at = now + ms / 1000 + 0.1

    def _at(self, axis: str, now: float) -> float:
        """So far this servo has got by now, if it follows: a new pulse may come while it is still on its way."""
        was, to, since, until = self._way.get(axis, (0.0, self._sent[axis], 0.0, 0.0))
        return to if now >= until else was + (to - was) * (now - since) / (until - since)

    def _hold(self) -> None:
        """Under `_cond`: a head that is on its way stays where it is, and that is where it has been told to go."""
        now, still = time.monotonic(), {}
        for axis, (*_, until) in self._way.items():
            if now < until:
                self._sent[axis] = self.neck.command[axis] = at = self._at(axis, now)
                still[CHANNEL[axis]] = round(CENTRE_US[axis] + at * US_PER_DEG)
        self._way.clear()
        if still:
            self.settled_at = now + HOLD_MS / 1000 + 0.1
            try:
                self.board.head(HOLD_MS, still)
                self.revision += 1
            except Exception:  # a stop has more to do than this
                log.exception("holding the head")

    def _pause(self, s: float) -> None:
        """The neck's sleep: what has been overruled waits for nothing any more."""
        if s < 0.1:
            return time.sleep(s)
        with self._cond:
            self._cond.wait_for(lambda: self.epoch != self._running or not self.running, s)

    def close(self) -> None:
        self.running = False
        self.overrule(blocked=True)
        self._thread.join(1)

    def _loop(self) -> None:
        while self.running:
            with self._cond:
                self.busy = bool(self._todo)
                self._cond.wait_for(lambda: self._todo or self._never or not self.running, 1.0)
                todo = self._todo.pop(0) if self._todo else None
                never, self._never = self._never, []
                if todo is None and not self.blocked and (pan := self.neck.easier()) is not None:
                    todo = (self.epoch, self.neck.rest, None)  # nothing asked: a head that stayed far to one side comes back
                    self.goal = self.goal | {"pan": pan}  # else the next look up would turn it aside again
                epoch, fn, done = todo or (self.epoch, self.neck.dates, None)
                self._running = epoch
            for over in never:
                self._tell(over, "overruled by a stop or a newer head command")
            try:
                look = fn(lambda: self.epoch != epoch)
            except HeadBusy as e:
                look = str(e)
            except Exception as e:
                log.exception("neck")
                look = f"{type(e).__name__}: {e}"
            if todo is None:
                continue
            with self._cond:
                if self.epoch == epoch:
                    self._aims = False
                    if isinstance(look, Look) and not look.ok:  # it must not go on trying with the next look
                        self.goal = dict(self.neck.command)
            self._tell(done, look)
            why = "; ".join(f"{k}: {v}" for k, v in self.neck.locked.items())
            if why and why != self.stuck:
                self.on_stuck(why)
            self.stuck = why or None

    def _tell(self, done: Callable[[Look], None] | None, look: Look | str) -> None:
        if done is None:
            return
        try:
            done(Look(pan=self.neck.angle["pan"], tilt=self.neck.angle["tilt"], why=look) if isinstance(look, str) else look)
        except Exception:
            log.exception("telling how a look ended")

    # ---- asking -----------------------------------------------------------------------------------------------------

    def _start(self, fn: Callable[[Callable[[], bool]], object], asked_at: int | None = None,
               done: Callable[[Look], None] | None = None, own: bool = False, aims: bool = False, nods: bool = False) -> int:
        """Hand `fn(cancelled)` to the neck thread; it overrules whatever runs. asked_at: the epoch when this was
        asked for; refused when something else came in between. own: nobody has asked for it. aims: it goes to `goal` and
        stays there. nods: it waits until the head is there."""
        with self._cond:
            if self.blocked:
                raise HeadBusy("stop latch: head motion refused")
            if asked_at is not None and asked_at != self.epoch:
                raise HeadBusy("cancelled before start by stop or a newer command")
            if not (nods and self._aims):
                self._drop()
                self._aims = aims
            self.wishes += not (own or nods)
            if done is not None:
                this, tell = self.wishes, done
                done = lambda look: tell(replace(look, wish=this))  # noqa: E731
            self._todo.append((self.epoch, fn, done))
            self.busy = True
            self._cond.notify_all()
            return self.epoch

    def _drop(self) -> None:
        """Under `_cond`: a new epoch. What was asked but has not begun never will, and what is on its way ends there."""
        self.epoch += 1
        self._hold()
        self._never += [done for *_, done in self._todo if done is not None]
        self._todo, self._aims = [], False
        self._cond.notify_all()

    def aim(self, pan: float | None = None, tilt: float | None = None, ms: int = 0,
            done: Callable[[Look], None] | None = None, stays: bool = False) -> dict:
        """Look there; None leaves an axis alone. Returns the angles it is going to (within the neck's range), and the number
        of this "wish". `done` gets the outcome: where the camera says it ended, and how far the body has to turn for the
        rest. stays: somebody asked him to look to that side, so he does for a minute. A glance is over after 8 s. ms: slower
        than usual."""
        if not all(math.isfinite(float(v)) for v in (pan or 0, tilt or 0, ms)):
            raise ValueError("head angles/duration must be finite")
        if pan and not self.pan_ok:
            raise ValueError("my neck cannot turn: the pan servo is off (TEDDYPI_PAN). Turn the body instead")
        asked = {axis: self.goal[axis] if deg is None else float(deg) for axis, deg in (("pan", pan), ("tilt", tilt))}
        ms = max(0, min(3000, int(ms)))
        stays = stays and pan is not None
        with self._cond:
            look = lambda cancelled: self.neck.aim(asked["pan"], asked["tilt"], ms, cancelled, stays)  # noqa: E731
            self._start(look, done=done, aims=True)
            self.goal = {k: min(self.neck.range[k][1], max(self.neck.range[k][0], v)) for k, v in asked.items()}
            return {**self.goal, "wish": self.wishes}

    def dip(self, tilt: float) -> int:
        """Down or up in the middle of a walk, when no camera can check it (`Neck.dip`). Returns the number of this wish."""
        with self._cond:
            self._start(lambda cancelled: self.neck.dip(tilt, cancelled), aims=True)
            low, high = self.neck.range["tilt"]
            self.goal = self.goal | {"tilt": min(high, max(low, float(tilt)))}
            return self.wishes

    def along(self, them: float | None, tilt: float | None, then: float | None, turns: Callable[[], bool | None],
              done: Callable[[Look], None] | None = None, asked_at: int | None = None) -> int:
        """While his feet turn him to somebody his eyes stay on them (`Neck.along`). Returns the number of this wish. Asked
        afterwards to look up or down he still looks at them."""
        if not self.pan_ok:
            raise ValueError("my neck cannot turn: the pan servo is off (TEDDYPI_PAN)")

        def look(cancelled: Callable[[], bool]) -> Look:
            over = self.neck.along(them, tilt, then, turns, cancelled)
            with self._cond:
                if not cancelled():
                    self.goal = self.goal | {"pan": self.neck.command["pan"]}
            return over

        with self._cond:
            self._start(look, asked_at, done, aims=True)
            high, (low, most) = tilt if then is None else then, self.neck.range["tilt"]
            self.goal = {"pan": 0.0, "tilt": self.goal["tilt"] if high is None else min(most, max(low, float(high)))}
            return self.wishes

    def explore(self, side: str, done: Callable[[Look], None] | None = None) -> None:
        """Find out how far the neck goes to that side, "left" or "right" (`Neck.reach`): about 15 s, then he looks ahead
        again and `state()["range_deg"]` says it. Only when somebody asks for it. A stop or a newer look ends it, and
        then he knows no more than before."""
        if side not in ("left", "right"):
            raise ValueError("explore: left or right")
        if not self.pan_ok:
            raise ValueError("my neck cannot turn: the pan servo is off (TEDDYPI_PAN)")
        self._start(lambda cancelled: self.neck.reach(1 if side == "left" else -1, cancelled), done=done)
        self.goal = self.goal | {"pan": 0.0}

    def free(self, done: Callable[[Look], None] | None = None) -> None:
        """His human has looked at the neck and says that it may move again (`Neck.free`)."""
        self._start(self.neck.free, done=done)
        self.goal = {"pan": 0.0, "tilt": 0.0}

    def gesture(self, name: str, asked_at: int | None = None, done: Callable[[Look], None] | None = None) -> str | None:
        """look_left, nod, ... Returns at once: None, or what whoever asked should know."""
        what, note = GESTURES[name], None
        if what == "pan" or (what != "tilt" and what[0]):
            if not self.pan_ok:
                raise ValueError("my neck cannot turn: the pan servo is off (TEDDYPI_PAN)")
        if isinstance(what, str):
            self._start(lambda cancelled: self.neck.swing(what, cancelled=cancelled), asked_at, done, nods=True)
        else:
            if overlay.changed_at("motion.neck:RANGE"):  # his human has set how far it may go: so far he looks
                what = tuple(self.neck.range[axis][v > 0] if v else v for axis, v in zip(("pan", "tilt"), what))
            pan, was = what[0], self.neck.command["pan"]
            goal = self.aim(*what, done=done, stays=True)["pan"]
            if pan and abs(goal - was) < AT_END_DEG:
                note = "my neck goes no further that way; to see more there I have to turn" if abs(goal) < abs(pan) else (
                    f"my head is there already, {abs(goal):.0f} degrees aside")
        return note

    def through(self, positions: list[tuple[float, float]], at_each: Callable[[int], None],
                asked_at: int | None = None, own: bool = False) -> bool:
        """Visit positions one by one (blocking), call at_each(k) at each, then go back. Returns whether the head is back.
        HeadBusy when overruled before it was everywhere. own: nobody has asked for it."""
        start, over, failed, back = dict(self.neck.command), threading.Event(), [], []

        def walk(cancelled) -> None:
            try:
                for k, (pan, tilt) in enumerate(positions):
                    look = self.neck.aim(pan, tilt, 0, cancelled)
                    if cancelled():
                        raise HeadBusy("cancelled by stop or a newer head command")
                    if not look.ok:
                        raise ValueError(f"the head did not get to pan {pan:.0f}, tilt {tilt:.0f}: {look.why}")
                    at_each(k)
                with contextlib.suppress(HeadBusy):
                    back.append(self.neck.aim(start["pan"], start["tilt"], 0, cancelled).ok)
            except Exception as e:
                failed.append(e)
            finally:
                over.set()

        epoch = self._start(walk, asked_at, own=own)
        while not over.wait(0.05):
            if self.epoch != epoch and self._running != epoch:  # overruled before it started
                raise HeadBusy("cancelled by stop or a newer head command")
        if failed:
            raise failed[0]
        return any(back)

    def overrule(self, blocked: bool | None = None) -> int | None:
        """A stop: whatever the head was doing ends here. blocked: set or lift the stop latch. Returns which wish was on its
        way, or None."""
        with self._cond:
            if blocked is not None:
                self.blocked = blocked
            cut = self.wishes if self._aims else None
            self._drop()
            if cut is not None:
                self.goal = dict(self._sent)
            return cut

    def state(self) -> dict:
        angles = lambda d: {k: round(v, 1) for k, v in d.items()}  # noqa: E731
        with self._cond:  # where the last pulse sent it, its number and when it will have got there belong together
            s = self.neck.state()
            return {**s, "head_deg": angles(self._sent), "goal_deg": angles(self.goal), "wish": self.wishes,
                    "head_pose_known": self.revision > 0,
                    "head_revision": self.revision, "head_moving": s["moving"] or time.monotonic() < self.settled_at,
                    "head_settled_at": self.settled_at, "pan_ok": self.pan_ok}
