"""teddyd: the body daemon. The only process that owns the controller board (/dev/ttyAMA0) and the camera.

Reading needs no request: every IMU sample goes to `core.feed.BodyFeed`, every camera frame to `core.feed.Eye("head")`,
and what happens (moved, fell, felt.lifted, ...) to `core.bus`. Asking for something goes over a Unix socket with JSON
lines (`client.TeddydClient`, or `core.client.BodyClient` for a brain):

  request  {"op": "act", "move": "wave", "count": 1, "wait": true, "rid": 7}
  reply    {"rid": 7, "ok": true, "job": {"id": 3, "skill": "wave", "state": "done", "said": [], ...}}
  event    {"event": "job" | "warn", ...}          (only to connections that sent {"op": "subscribe"})

everyday:  act {move, count, wait, eyes} (eyes: on whom they stay while his feet turn him), moves, stop {latch}, unlatch,
           state, head {pan_deg, tilt_deg, ms}, relax, job {id}, snapshot, scan, burst, tether {on, max_steps, reset, seen},
           ping, subscribe, aside {move} (a gesture while he talks), stance {forget, own} (he stands as he stands now from
           now on, when he has nothing to do); execute and catalog are the older names of act and moves
learning:  run, play, pose, torque, joints, skills, motions, motion_get/save/delete, skill_save/delete, calibration,
           servo_calibration, servo_calibrate

One body job runs at a time and the newest preempts. What stays here whatever a brain does: stop and its latch, the
guards in body.py, his stance and then torque off whenever idle, getting up after a fall, and warnings (battery, heat,
camera, neck).
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import fcntl
import gc
import hashlib
import itertools
import json
import logging
import math
import os
import queue
import signal
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import NamedTuple

from teddypi.core import bus, overlay
from teddypi.core.feed import UNKNOWN, BodyFeedWriter, BodyState, Eye, flags
from teddypi.core.files import add
from teddypi.core.paths import robot_lock, run_dir, user_dir
from teddypi.motion import neck
from teddypi.motion.balance import LEGS
from teddypi.teddyd import sock_path
from teddypi.teddyd.body import (EVERYDAY_HOT_C, EVERYDAY_MV, JOINT_NAMES, LOW_BATTERY_MV, LYING_DEG, PROPPED_S, RAW,
                                 UPRIGHT_DEG, Body)
from teddypi.teddyd.camera import Camera
from teddypi.teddyd.head import GESTURES, SAYS, Head, HeadBusy
from teddypi.teddyd.leash import At, Leash, Step, older, risen
from teddypi.teddyd.look import Look
from teddypi.teddyd.motor import IDS
from teddypi.teddyd.movebook import ARMS, MAX_COUNT, MOST_STEPS, READY
from teddypi.teddyd.place import HIGH_DEG, LOW_DEG, Exposure, Places
from teddypi.teddyd.pulse import Now, Pulse
from teddypi.teddyd.record import Record
from teddypi.teddyd.stance import HANDS, Pose, Shown
from teddypi.teddyd.studio import parse_frames
from teddypi.teddyd.touch import Touch

log = logging.getLogger("teddypi.teddyd")
IDLE_RELAX_S = 1.5  # torque off this long after the last job (a brain's next step usually comes sooner)
HOLDS_ON_S = 120.0  # stopped in the middle of a step, his motors stay on so long at most
ONCE_MORE_S = 2.0  # a stop so long after the first one is another one
WATCH_S = 20
IDLE_HOT_C = 80
ASIDE_HOT_C = 60  # no gestures by the way with a servo this warm
SHAKY = "has thrown me over more than once"  # ... and none of these (record.py)
MOST_STAY_S = 30.0  # he waits no longer for a move that somebody is working out
WARN_EVERY_S = 300
KEEP_JOBS = 200  # finished job records answered by the `job` op
JOBS_LOG = Path(os.environ.get("TEDDYPI_JOBS_LOG") or user_dir() / "jobs.jsonl")
TRACE_DIR = JOBS_LOG.parent / "traces"
TRACE_HZ, KEEP_TRACES = 50, 300
RESTING_S = 300  # nothing happened this long: "resting", the time to dream and tidy up
LOOK_STILL_S = 0.3  # still for so long after a step he looks where he stands
LOOK_EVERY_S = 600  # and now and then, because the light changes
LOOK_SHAKEN_S = 2.0  # and still for so long after something shook him: somebody may have moved him
SLID_CM = 5  # further than he sways: that was somebody
NO_EYE_S = 1.0  # as long as there is no picture he tries again this often
LOOKS_FIRST_S = 3.0  # he waits no longer for his head before he begins to walk: from 80 degrees aside it takes that long
HEAD_RESTS_S, DOWN_S = 5.0, 6.0  # his head rests so long before he lowers it for that himself, and so long he looks there
SELF_RIGHT = os.environ.get("TEDDYPI_SELF_RIGHT", "1") == "1"  # get up after a fall that happened outside a job
REFLEX = "reflex"  # the label of that job
REST_AFTER_FALL_S = 3.0  # a fall is over this soon; when he comes to rest later, somebody has picked him up
LIMP_S = 0.5  # and a joint that was let go has found its place
STILL_S, READS = 0.3, 5  # his stance is read this often, and only when nothing moves
DEG_PER_COUNT = 0.24
TIPPED_S = 6  # he fell this soon after he took his stance: it does not carry him here
TIPPED_AGAIN_S = 600


@dataclass
class Job:
    id: int
    skill: str
    count: int
    state: str = "queued"  # queued -> running -> done | failed | cancelled
    said: list[str] = field(default_factory=list)
    error: str | None = None
    started: float | None = None
    seconds: float | None = None
    hold_s: float = 0.0  # keep torque on this long after the job (a pose being held) before going limp
    guard_tilt_deg: float | None = None  # opt-in for raw jobs: stop when Teddy tilts past this
    max_tilt_deg: float | None = None  # how far Teddy leaned during the job (judging a new gait)
    max_tilt_raw_deg: float | None = None  # the same from the accelerometer alone (spikes on fast moves)
    yaw_deg: float | None = None  # how far he turned during the job, from the gyro (+ = left)
    rot_deg: list[float] | None = None  # gyro integral on each axis during the job (x, y, z)
    went_cm: list[float] | None = None  # ahead and to the left of where it began, as his legs say; None: a brain's own frames
    label: str | None = None  # the caller's tag (e.g. a learning experiment id), kept in the job log
    params: dict | None = None  # what ran: frames count/ms/hash for "_play"
    t_start: float | None = None  # wall clock (epoch s), to line up with camera frames and logs
    t_end: float | None = None
    ms: int | None = None  # about how long it takes, known before it begins (moves of the library)
    end_tilt_deg: float | None = None  # posture right after the job (fell = lying_after)
    lying_after: bool | None = None
    hottest_before: list | None = None  # [servo, joint, deg C]
    hottest_after: list | None = None
    battery_mv: int | None = None
    trace: str | None = None  # path of the IMU trace when asked for (trace: true)
    everyday: bool = False  # verified library moves with bounded recovery
    aside: bool = field(default=False, repr=False)  # a gesture by the way (Teddyd.aside): nobody is told about it
    tilt_deg: float | None = field(default=None, repr=False)  # so he looks at his way: before he begins, or further on
    eyes: dict | None = field(default=None, repr=False)  # on whom his eyes stay while this turns him (`_eyes_stay`)
    wish: int | None = None  # the number of that look
    in_hands: bool = field(default=False, repr=False)  # somebody was handling him when it was asked for
    in_stance: bool = field(default=False, repr=False)  # his legs carry him in his stance, or are on their way there
    step: Step = field(default=Step(), repr=False)  # how far one count usually takes him
    way: At | None = field(default=None, repr=False)  # how far his legs say it was
    frames: list | None = field(default=None, repr=False)  # a brain's own keyframes ("_play")
    finished: threading.Event = field(default_factory=threading.Event, repr=False)
    generation: int = field(default=0, repr=False)
    want_trace: bool = field(default=False, repr=False)

    def public(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self) if f.repr}

    @property
    def move(self) -> str:
        """What he calls it: a move from the Motion Lab goes by the name it has there ("lab:hello")."""
        lab, _, name = (self.label or "").partition(":")
        return name if self.frames is not None and lab == "lab" and name else "stand" if self.skill == READY else self.skill


class Tips(NamedTuple):
    """How he left the upright. Nobody knows yet whether it becomes a fall."""
    alone: bool = True  # he was doing nothing and had not just done something
    pushed: bool = False
    says: str = "I fell over."
    heading: float = 0.0


class Teddyd:
    def __init__(self, body: Body, camera: Camera | None = None) -> None:
        self.body, self.camera = body, camera
        self.run_dir = run_dir()
        self.head = Head(body.board, camera.newest if camera else lambda: None, self._attitude,
                         body.studio.user_dir / "neck.json", past=getattr(camera, "since", lambda t: ()))
        self.head.on_stuck = lambda why: self.emit("warn", text=f"Something is wrong with my neck ({why}). I'll keep it "
                                                   "still until you have looked at it and tell me that it is free.",
                                                   kind="neck")
        self.latch_file = self.run_dir / "stop-latched"  # the run dir survives service restarts
        self.look = Look(self.head, camera, Path(os.environ.get("TEDDYD_SNAP_DIR", self.run_dir)), self.heading)
        self.command_lock = threading.Lock()  # ordering of commands; never held while the body moves
        self.body_lock = threading.Lock()  # held while a job runs, and by whoever else uses the servos
        self.generation = 0
        self.queue: queue.Queue[Job] = queue.Queue(maxsize=1)
        self.current: Job | None = None
        self.latest: Job | None = None  # the last one that was asked for
        self.newest = 0  # and its number, where gestures by the way and his own get-ups do not count
        self.ended: Job | None = None  # and the last one that is over
        self.stop_latched = self.latch_file.exists()
        self.head.overrule(blocked=self.stop_latched)
        self.leash = Leash(body.studio.user_dir / "tether.json", self.run_dir / "leash.json", body.book.version)
        self.place = self.leash.at  # at this moment, also in the middle of a move
        self.record = Record(body.studio.user_dir / "record.json")
        self.places, self.eye, self.exposure, self.looked = Places(self.leash), Eye("head"), Exposure(), -1e9
        self.looked_after: int | None = None  # the job before the last look
        self.dips = self.dipped = False  # he lowers his head to see where he stands; he did, and has seen nothing
        self.lowered: tuple[int, float] | None = None  # for a job: which wish of his head that was, and where it goes back to
        self.raised: tuple[int, float] | None = None  # the same for its last way back
        self.torque_maybe_on = True
        self.limp_t = 0.0  # since then
        self.unsettled = False  # he did something, and stands as he ended it
        self.shown = Shown()
        self.tipped_t = -1e9  # when he last fell out of his stance by himself
        self.stay_down = False  # after a stop, or motors switched off by hand: he gets up only when asked for a move
        self.broken_off = False  # his last move did not come to its end, and nobody has made him let go since
        self.let_go = False  # in his last move his reflex let go of his joints, and how he has come down is not settled yet
        self.told_t: float | None = None  # when somebody said stop, the first time since that move began
        self.hold_s = 0.0  # the last job asked to hold its pose this long
        now = time.monotonic()
        self.last_end = now  # of a job
        self.last_life = now  # job, touch, word or head command
        self.last_warn = -1e9
        self.numb = False  # his joints do not answer, and he has said so
        self.mode, self.posture = "awake", None  # looked at ten times a second
        self.touch = Touch()
        self.upright_t = -1e9  # last time he stood, and what happened since
        self.fall_rate = self.fall_hit = 0.0
        self.tips = Tips()  # how he left the upright the last time
        self.fell = False  # and has not got up yet
        self.rose: list[tuple[float, float]] = []  # how far each get-up of this job took him, and which way (`Leash.moved`)
        self.falls: collections.deque[float] = collections.deque(maxlen=5)  # when he got up by himself
        self.recent: collections.deque[dict] = collections.deque(maxlen=KEEP_JOBS)
        self.unfinished: dict[int, Job] = {}  # waiting or running
        self.ids = itertools.count(self._last_logged_id() + 1)  # ids stay unique in the log across restarts
        self.waiting: list[tuple[float, Job, object]] = []  # (deadline, job, reply) of callers that wait
        self.subs: dict[socket.socket, threading.Lock] = {}
        self.outbox: queue.SimpleQueue = queue.SimpleQueue()  # everything slow: events, replies, the job log
        self.camera_slots = threading.BoundedSemaphore(2)  # no unbounded request/thread queue
        self.feed = BodyFeedWriter()
        self.pulse = Pulse(body.studio.user_dir / "pulse.csv", self._pulse,
                           lambda text, kind: self.emit("warn", text=text, kind=kind))
        self.running = True
        body.notify = self._body_says
        body.in_hands = lambda: self.current is not None and self.current.in_hands
        self.turned = 0.0  # so far he was turned when the part of a move began that he is in
        body.strained = lambda: self.leash.strained(self._here(), self.turned)
        body.within = lambda off: self.leash.within(self._here(), off)
        body.senses.on_sample.append(self._sample)
        if camera is not None:
            camera.on_change = self._camera_changed
            camera.head_state = self.head.state

    def start(self) -> Teddyd:
        self.threads = [threading.Thread(target=fn, name=fn.__name__.strip("_"), daemon=True)
                        for fn in (self._worker, self._housekeeping, self._postman)]
        for t in self.threads:
            t.start()
        self._ears = bus.subscribe("heard", on_event=lambda ev: self._alive())
        self.pulse.start()
        return self

    def close(self) -> None:
        """What he is doing ends here, and he goes limp: from now on nobody watches how warm his servos get."""
        if not self.running:
            return
        self.running = False
        with self.command_lock:
            self.generation += 1
            self.body.stop()
            self._drop_queued()
        self.queue.put(None)
        self._ears.close()
        self.pulse.close()
        self.head.close()
        worker, housekeeping, postman = self.threads
        worker.join(2)
        housekeeping.join(2)
        self.body.relax()
        self.outbox.put(None)  # after the last event
        postman.join(2)
        self.body.close()  # no samples after this
        self.feed.close()

    # ---- telling others ---------------------------------------------------------------------------------------------

    def publish(self, topic: str, **data) -> None:
        self.outbox.put(lambda: bus.publish(topic, data, src="teddyd"))

    def _body_says(self, topic: str, **data) -> None:
        if topic == "fell":  # no news when he lay down, somebody has laid him down, or he has told it already
            if self.upright_t < 0 or self.body.asleep or self.tips.alone and not self._hit_the_floor():
                return
            self.upright_t, self.fell = -1e9, True
            data["text"] = self.tips.says
        if topic == "moving":
            self.turned = self._here().turned
        if topic == "recovered":  # a fall and the get-up after it took him the way he faced when he was half way round
            now, half = self.body.senses.heading, (self.body.senses.heading - self.tips.heading) / 2 if self.fell else 0.0
            self.rose.append((risen(data["moves"], self.fell), self.leash.since(now) - half))
            self.fell = False
        if topic != "moving" or self.doing:  # a gesture by the way is no news; a fall during one is
            self.publish(topic, **data)

    def emit(self, event: str, **kw) -> None:
        """To the connections that subscribed on the socket; `warn` also goes to the bus."""
        line = (json.dumps({"event": event, "t": round(time.time(), 2), **kw}) + "\n").encode()
        self.outbox.put(lambda: self._tell(line))
        if event == "warn":
            self.publish("warn", **kw)

    def _tell(self, line: bytes) -> None:
        for conn, lock in list(self.subs.items()):
            try:
                with lock:
                    conn.sendall(line)
            except OSError:
                self.subs.pop(conn, None)

    def _postman(self) -> None:
        while (letter := self.outbox.get()) is not None:
            try:
                letter()
            except Exception:
                log.exception("outbox")

    def _alive(self) -> None:
        self.last_life = time.monotonic()

    # ---- jobs -------------------------------------------------------------------------------------------------------

    @property
    def doing(self) -> Job | None:
        """What he is doing. A gesture by the way does not count."""
        job = self.current
        return None if job is None or job.aside else job

    def wanted(self) -> bool:
        """Is he doing something, or about to? From the moment on in which it was asked for. A gesture by the way does not
        count."""
        return self.doing is not None or any(not job.aside for job in [*self.unfinished.values()])

    def raw(self) -> dict[str, dict]:
        """What `run` knows: a few things of the body's own, and the sequences of recordings that a learning brain saved."""
        out = {k: {"description": v, "source": "builtin"} for k, v in (RAW | SAYS).items()}
        return out | {k: v | {"source": "user"} for k, v in self.body.studio.skills().items()}

    def tether(self, on: bool | None = None, max_steps: int | None = None, reset: bool = False, seen: bool = False) -> dict:
        if on is not None or max_steps is not None:
            self.leash.change(on, max_steps)
        elif reset:
            self.leash.reset()
        elif seen:
            self.leash.seen()
        return self.leash.public() | {"looking": self.places.due}

    def submit(self, skill: str, count: int = 1, frames=None, hold_s: float = 0.0, guard_tilt_deg: float | None = None,
               label: str | None = None, trace: bool = False, everyday: bool = False, since: int | None = None,
               aside: bool = False, balance: str | None = None, balance_from: int = 0, tilt_deg: float | None = None,
               eyes: dict | None = None) -> Job:
        """Queue a job; it starts within a millisecond and takes over from a running one. ValueError = refused.
        since: the `generation` it was decided at; refused when a stop or another job came in between.
        balance: the legs whose ankles keep his balance (motion/balance.py) from frame `balance_from` on.
        tilt_deg: his head goes there first, about a second, so that he sees where he walks, and up again when he is done.
        eyes: on whom they stay while he turns (`_eyes_stay`)."""
        params, ms = None, 0
        if everyday:
            if frames is not None:
                raise ValueError("custom frames require learning mode")
            most = self.body.book.most(skill)
            if type(count) is not int or not 1 <= count <= most:
                raise ValueError(f"count must be an integer from 1 to {most}")
            if skill != "get_up":
                ms = sum(m.duration_ms for m in self.body.book.resolve(skill, count))
        elif frames is not None:
            parsed, skill = parse_frames(frames), "_play"
            frames = [{"ms": f.ms, "pos": f.pos} for f in parsed]
            canon = json.dumps([[f.ms, sorted(f.pos.items())] for f in parsed], separators=(",", ":"))
            params = {"frames": len(parsed), "ms": sum(f.ms for f in parsed),
                      "hash": hashlib.sha1(canon.encode()).hexdigest()[:10]}
            if balance is not None:
                if balance not in [*LEGS] or balance_from not in range(len(parsed)):
                    raise ValueError(f"balance: {', '.join(LEGS)}, the legs that carry him; balance_from: a frame, from 0 on")
                params |= {"balance": balance, "balance_from": balance_from}
        elif skill not in (known := self.raw()):
            self.body.book.resolve(skill, 1)  # says so when there is no such move at all
            raise ValueError(f"{skill} is a move of the library, ask for it with `act`; `run` knows {', '.join(known)}")
        if self.stop_latched:
            raise ValueError("stopped by the user (stop latch): don't move again until they ask for a move")
        steps = count if everyday else max(1, min(MAX_COUNT, int(count)))
        step = (everyday and self.body.book.step(skill)) or older(skill)
        self.leash.check(step, steps)
        job = Job(next(self.ids), skill, steps, hold_s=max(0.0, min(120.0, float(hold_s or 0))), frames=frames,
                  guard_tilt_deg=None if guard_tilt_deg is None else max(5.0, min(120.0, float(guard_tilt_deg))),
                  label=None if label is None else str(label)[:80], params=params, want_trace=bool(trace),
                  ms=ms or None, everyday=everyday, in_hands=self.touch.held, step=step, aside=aside, tilt_deg=tilt_deg,
                  eyes=eyes)
        with self.command_lock:
            if since not in (None, self.generation):
                raise ValueError("overtaken by a stop or a newer command")
            self.stay_down = self.stay_down and skill in GESTURES
            self.generation += 1
            job.generation = self.generation
            self.body.cancel()
            self._drop_queued()
            self.latest = self.unfinished[job.id] = job
            self.newest = self.newest if aside or label == REFLEX else job.id
            self.queue.put(job)
        self._announce(job)
        return job

    def aside(self, name: str) -> int:
        """A small gesture by the way, while he talks: only when his body has nothing else to do and he stands or kneels
        free. Whatever he is asked for takes over from it at once. Nobody is told about it: no events, no entry in the
        job log, and he does not count as busy. "stand" ends one early. Returns how many milliseconds it takes;
        ValueError = not now."""
        generation, hot = self.generation, self.body.hottest()
        running = self.latest if self.latest and not self.latest.finished.is_set() else None
        if name == "stand" and running is None:
            return 0
        if name != "stand" and not self.body.book.is_aside(name):
            raise ValueError(f"{name} is not a gesture for talking")
        if self.record.shaky(name, self.body.book.version(name)):
            raise ValueError(f"not by the way: {name} {SHAKY}")
        if running and not (name == "stand" and running.aside) or time.monotonic() - self.last_end < self.hold_s:
            raise ValueError("not now: my body is busy")
        if self.stay_down or self.touch.held or self.body.asleep or self.body.posture() not in ("standing", "kneeling"):
            raise ValueError("not now: I was told to stop, or my hands are not free")
        if hot and hot[2] >= ASIDE_HOT_C:
            raise ValueError(f"not now: my {hot[1]} is warm")
        if reserved():
            raise ValueError("not now: somebody works with my body")
        ms = self.body.book.takes_ms(name)
        self.submit(name, everyday=True, since=generation, aside=True)
        return ms

    def stay(self, msg: dict, reply) -> None:
        """Somebody tries in the simulator what he does next. For so many seconds he waits as he is: motors that are on stay
        on, and he does nothing by the way. Moves begin with bent knees, so out of his stance, on the way into it and in the
        middle of a gesture by the way he gets ready first; the answer comes when he is. It changes nothing while he does
        what somebody else has asked for."""
        seconds = max(0.0, min(MOST_STAY_S, float(msg.get("seconds", 0))))
        with self.command_lock:
            running = None if self.latest is None or self.latest.finished.is_set() else self.latest
            if running is None:
                self.generation += 1  # what he was about to do by himself is overtaken
                self.hold_s = time.monotonic() - self.last_end + seconds
        if self.body.posture() == "standing" and (running.aside if running else self.body.book.in_stance()):
            self._job(self.submit(READY, label=msg.get("label"), hold_s=seconds, everyday=True), msg | {"wait": True}, reply)
        else:
            reply({"job": None})

    def _announce(self, job: Job) -> None:
        if not job.aside:
            self.emit("job", **job.public())

    def stop(self, latch: bool = False) -> None:
        """latch: the user said stop; refuse new motion until unlatch (the voice service unlatches when they speak
        again), so no brain carries on moving after a spoken stop."""
        with self.command_lock:
            self.generation += 1
            self.stay_down = True
            self.stop_latched = self.stop_latched or latch
            self.body.stop()  # first the servos ...
            if latch and self.told_t is None:
                self.told_t = time.monotonic()
            elif latch and time.monotonic() - self.told_t > ONCE_MORE_S:
                self.broken_off = False
            cut = self.head.overrule(blocked=self.stop_latched)
            if self.raised and self.raised[0] == cut:  # his head came up by itself, and does so once it may again
                self.lowered = self.raised
            self._drop_queued()
            if latch:
                self.latch_file.parent.mkdir(parents=True, exist_ok=True)
                self.latch_file.touch()
        self.publish("stopped", latched=self.stop_latched)

    def unlatch(self) -> None:
        with self.command_lock:
            self.latch_file.unlink(missing_ok=True)
            self.stop_latched = False
            self.head.overrule(blocked=False)

    def _drop_queued(self) -> None:
        try:
            old = self.queue.get_nowait()
        except queue.Empty:
            return
        self._finish(old, "cancelled")

    def _worker(self) -> None:
        body = self.body
        while (job := self.queue.get()) is not None:
            with self.body_lock:
                with self.command_lock:
                    if job.generation != self.generation or self.stop_latched:
                        self._finish(job, "cancelled")
                        continue
                    self.current, self.told_t = job, None
                    self._leaves(job)
                    body.begin()
                state, error = "failed", None
                try:
                    state = self._play(job)
                except ValueError as e:  # refused: he may not or cannot
                    error = str(e)
                except Exception as e:
                    log.exception("job %d (%s) failed", job.id, job.skill)
                    error = f"{type(e).__name__}: {e}"
                if error and body.cancelled.is_set():
                    state = "cancelled"
                elif state == "failed":
                    error = error or (job.said[-1] if job.said else None)
                    if job.label == REFLEX:
                        self.emit("warn", text="I fell over and can't get up by myself.", kind="fall", why=error)
                self._finish(job, state, error)
                self.hold_s, self.current, self.ended = job.hold_s, None, job
                self.last_end = time.monotonic()
                self.torque_maybe_on, self.broken_off = True, state != "done"
                self.let_go = body.abort_reason == "tilt" and job.skill != "stand"  # nor for ever again
                on_his_feet = state == "done" or body.abort_reason in ("cables", "in_the_way")
                self.unsettled = on_his_feet and job.skill != "stand" and (job.everyday or job.move != job.skill)
                if job.in_stance and (body.report.recoveries or body.abort_reason == "tilt"):
                    self._tipped()

    def _play(self, job: Job) -> str:
        body, s = self.body, self.body.senses
        if self.leash.heading is None:  # asked for in his first tenth of a second: from here his turns count
            self.leash.facing(s.heading)
        self.leash.check(job.step, job.count)  # again: what he did until now is known only now
        job.state, job.started, job.t_start, body.job = "running", time.monotonic(), round(time.time(), 3), job.id
        hot = body.hottest()
        job.hottest_before = None if hot is None else list(hot)
        cal = body.studio.calibration()
        job.params = {**(job.params or {}), "start_tilt_deg": s.tilt, "start_lying": body.lying(),
                      "calibration_digest": body.studio.digest(cal)}
        self._announce(job)
        log.info("skill %s x%d (job %d)", job.skill, job.count, job.id)
        done = threading.Event()
        tracer = threading.Thread(target=self._trace, args=(job, done), daemon=True) if job.want_trace else None
        if tracer:
            tracer.start()
        try:
            if job.skill in GESTURES:
                ok = self._gesture_job(job.skill)
            elif job.everyday:
                if job.tilt_deg is not None:
                    body.ready()  # else he says why not before he looks anywhere
                    self._looks_first(job.tilt_deg)
                if job.eyes is not None:
                    self._eyes_stay(job)
                ok = body.perform(job.skill, job.count, job.said.append, job.aside)
                if ok and body.lying():
                    self.upright_t = -1e9  # he lay down, that was no fall
                elif (not ok and body.abort_reason != "tilt" and (s.tilt or 0) >= UPRIGHT_DEG
                        and body.book.near_the_floor(job.skill)):  # nor was this, but he may tip over from there
                    self.tips = Tips(says="I stopped on my way down and tipped over.")
                    self.fall_rate, self.fall_hit = 0.0, 1.0  # 1 g: he feels nothing but his own weight
            elif job.frames is not None:
                ok = body.play_frames(job.frames, job.said.append, job.guard_tilt_deg, job.move,
                                      **{k: job.params[k] for k in ("balance", "balance_from") if k in job.params})
            else:
                ok = body.run(job.skill, job.count, job.said.append, job.guard_tilt_deg)
        finally:
            if job.everyday:
                job.params |= {"recoveries": body.report.recoveries, "got_up_first": body.report.got_up_first,
                               "completed_segments": body.report.segments}
                if body.report.recoveries and self.tips.pushed:
                    job.params["pushed"] = True
            if body.motor.caught:
                job.params["caught"] = {str(i): n for i, n in body.motor.caught.items()}
            if body.abort_reason:
                job.params["guard"] = body.abort_reason
            job.max_tilt_deg = None if s.peak is None else round(s.peak, 1)
            job.max_tilt_raw_deg = None if s.peak_raw is None else round(s.peak_raw, 1)
            heading, rot = body.zero
            job.yaw_deg = round(s.heading - heading, 1)
            job.rot_deg = [round(a - b, 1) for a, b in zip(s.rot, rot)]
            job.way = None if body.lying() else body.went()  # what he did down there his legs do not know
            done.set()
            if tracer:
                tracer.join(2)
        return "done" if ok else "cancelled" if body.cancelled.is_set() else "failed"

    def _gesture_job(self, name: str) -> bool:
        """A head gesture asked for as a job (the offline agent does): wait for it."""
        over, out = threading.Event(), []
        self.head.gesture(name, done=lambda look: (out.append(look), over.set()))
        while not over.wait(0.05):
            if self.body.cancelled.is_set():
                return False
        return out[0].ok

    def _eyes_stay(self, job: Job) -> None:
        """On somebody while this turns him to them, as far as his neck goes: `heading` is where they are, in degrees of
        `BodyState.heading`, None: nobody is there, and he looks ahead. tilt_deg: so high he looks at them, None: as he does
        now. then_deg: so high he looks straight ahead in the end, down at his way; None: still at them. after: only when
        nobody has wanted him to look anywhere since that wish."""
        head, eyes, after = self.head, job.eyes, job.eyes.get("after")
        if not head.pan_ok or "pan" in head.neck.locked or after not in (None, head.wishes):
            return
        turns = lambda: {"running": True, "done": False}.get(job.state)  # noqa: E731
        with contextlib.suppress(HeadBusy):  # a stop came first
            job.wish = head.along(eyes.get("heading"), eyes.get("tilt_deg"), eyes.get("then_deg"), turns, self._looked)

    def _looked(self, look, **more) -> None:
        """Everybody hears how a look has ended."""
        self.publish("looked", **{k: v for k, v in look.public().items() if k != "steps"}, **more)

    def _looks_first(self, tilt_deg: float) -> None:
        """His head goes there while the rest of him keeps still: the camera cannot check a turn of it once he walks. From
        whoever stands beside him and has sent him off it turns back as well, or he would not see where he goes."""
        head = self.head
        self._lowers(lambda: head.aim(0.0 if abs(head.goal["pan"]) > neck.PLAY_DEG else None, tilt_deg)["wish"])
        end = time.monotonic() + LOOKS_FIRST_S
        while head.busy and time.monotonic() < end and not self.body.cancelled.wait(0.01):
            pass

    def _looks_now(self, job: Job, tilt_deg: float) -> bool:
        """The same when he walks already and is sent further than he should go blindly. False: somebody watches his way as it
        is, or he can't look there now. A head that is turned aside stays so, because no camera could check its way back."""
        head = self.head
        if job.tilt_deg is not None or head.busy or abs(head.neck.command["pan"]) > neck.EASY_DEG or "tilt" in head.neck.locked:
            return False
        job.tilt_deg = tilt_deg
        return self._lowers(lambda: head.dip(tilt_deg))

    def _lowers(self, wish: Callable[[], int]) -> bool:
        """His head goes down for a walk, and when that is over as far up as it was."""
        lowered = self.lowered
        back = lowered[1] if lowered and lowered[0] == self.head.wishes else self.head.goal["tilt"]
        try:
            self.lowered = wish(), back
        except HeadBusy:  # a stop came first
            return False
        return True

    def _looks_up(self, now: float) -> None:
        """What his head went down for is over, and he has seen on the carpet where he stands."""
        if (self.lowered is None or self.stop_latched or self._busy() or self.head.busy
                or self.places.due and now < self.last_end + DOWN_S):
            return
        (wish, back), self.lowered = self.lowered, None
        if self.head.wishes == wish:  # else somebody has wanted him to look somewhere since
            with contextlib.suppress(HeadBusy):
                self.raised = self.head.aim(tilt=back)["wish"], back

    def _finish(self, job: Job, state: str, error: str | None = None) -> None:
        """Record it and tell whoever waits. The slow part (log file, events, replies) is the postman's."""
        job.t_end = round(time.time(), 3)
        if job.started is not None:
            tilt, hot = self.body.tilt_deg(), self.body.hottest()
            job.seconds = round(time.monotonic() - job.started, 2)
            job.end_tilt_deg = None if tilt is None else round(tilt, 1)
            job.lying_after = self.body.lying()
            job.hottest_after = None if hot is None else list(hot)
            now, got_up = self.body.senses.heading, self.leash.since(self.body.zero[0])  # ... before he took a step
            went = self.leash.moved(job.step, job.count, job.seconds, state == "done", self.leash.since(now), self.rose,
                                    job.way, got_up)
            self.leash.heading, self.rose = now, []  # that is counted
            job.went_cm = None if job.frames is not None else [round(100 * went.x, 1), round(100 * went.y, 1)]
        job.battery_mv = self.body.board.battery_mv
        job.error, job.state = error, state  # last: whoever asks at this moment finds all of it, or that it still runs
        rec = job.public()
        job.finished.set()
        if not job.aside:
            self.recent.append(rec)
            self.outbox.put(lambda: self._report(job, rec))
        elif job.started is not None and job.move != "stand":
            self.outbox.put(lambda: self._count(job))
        self.unfinished.pop(job.id, None)  # only now: whoever asks for it finds it at any moment

    def _report(self, job: Job, rec: dict) -> None:
        for entry in [w for w in self.waiting if w[1] is job]:
            self.waiting.remove(entry)
            entry[2]({"job": rec, "timed_out": False})
        self._tell((json.dumps({"event": "job", "t": round(time.time(), 2), **rec}) + "\n").encode())
        if job.started is not None:
            self._count(job)
            bus.publish("moved", {"move": job.move, "job": job.id, "result": job.state, "error": job.error,
                                  "t_start": job.t_start, "t_end": job.t_end, "max_tilt_deg": job.max_tilt_deg,
                                  "turn_deg": job.yaw_deg, "went_cm": job.went_cm, "lying": job.lying_after, "label": job.label,
                                  "guard": (job.params or {}).get("guard"), "steered": (job.params or {}).get("steered", False),
                                  "recoveries": (job.params or {}).get("recoveries", 0),
                                  "got_up_first": (job.params or {}).get("got_up_first", False)}, src="teddyd")
        try:
            add(JOBS_LOG, rec)
        except OSError as e:
            log.warning("job log: %s", e)

    def _count(self, job: Job) -> None:
        """How often a move goes well on this body is for `moves` to say, and which gestures he leaves out by the way."""
        how, version = job.params or {}, self.body.book.version(job.move) if job.everyday else None
        fell = how.get("recoveries", 0) > 0 or how.get("guard") == "tilt"
        if version and (fell or job.state == "done") and not how.get("pushed"):
            self.record.count(job.move, version, fell, job.aside)

    def job(self, job_id=None) -> dict:
        """A job's record: the last finished one, or by id (running/queued ones too)."""
        if job_id is None:
            if not self.recent:
                raise ValueError("no finished job yet")
            return self.recent[-1]
        jid = int(job_id)
        if (job := self.unfinished.get(jid)) is not None:
            return job.public()
        for rec in reversed(self.recent):
            if rec["id"] == jid:
                return rec
        raise ValueError(f"no job {jid} among the last {KEEP_JOBS} (older ones: {JOBS_LOG})")

    @staticmethod
    def _last_logged_id() -> int:
        try:
            with open(JOBS_LOG, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 8192))
                lines = f.read().replace(b"\0", b"").splitlines()  # zeros: he was switched off
        except OSError:
            return 0
        for line in reversed(lines):
            try:
                return int(json.loads(line)["id"])
            except (ValueError, KeyError, TypeError):
                continue
        return 0

    def _trace(self, job: Job, done: threading.Event) -> None:
        """Balance at TRACE_HZ during a job: fused tilt, pitch / roll of the gravity direction, raw gyro (deg/s)."""
        import math

        s, rows, t0 = self.body.senses, [], time.monotonic()
        while not done.wait(1 / TRACE_HZ):
            row = {"t": round(time.monotonic() - t0, 3), "tilt": None if s.tilt is None else round(s.tilt, 1)}
            if (g := s.up) is not None:  # upright: gravity along -X; pitch toward +Z (his back), roll sideways
                row["pitch"] = round(math.degrees(math.atan2(g[2], -g[0])), 1)
                row["roll"] = round(math.degrees(math.atan2(g[1], -g[0])), 1)
                row["gyro"] = [round(v, 1) for v in s.gyro_raw]
            rows.append(row)
        try:
            TRACE_DIR.mkdir(parents=True, exist_ok=True)
            path = TRACE_DIR / f"{job.id}.jsonl"
            head = {"job": job.id, "skill": job.skill, "t0": job.t_start, "hz": TRACE_HZ}
            path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in [head, *rows]))
            job.trace = str(path)
            for old in sorted(TRACE_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)[:-KEEP_TRACES]:
                old.unlink(missing_ok=True)
        except OSError as e:
            log.warning("trace: %s", e)

    # ---- what he feels ----------------------------------------------------------------------------------------------

    def heading(self) -> float:
        return round(self.body.senses.heading, 1)

    def _attitude(self, t: float):
        """How the torso stood when a picture was taken, for the neck: a push is not a runaway servo."""
        got = self.body.senses.attitude_at(t)
        return None if got is None else neck.attitude(*got)

    def _here(self) -> At:
        """Where he is at this moment. Reckoned anew for whoever asks: a walk that began 2 ms after somebody had told him that
        he stands on his place was over at once, because his cables did not reach to where he had been before."""
        job, b, heading = self.doing, self.body, self.body.senses.heading
        if job is None:
            return self.leash.now(heading)
        if not job.started or job.t_end:  # while his way is being counted he stays where he was
            return self.place
        way = self.leash.carried(job.step, b.went()) if job.step.goes else None
        return self.leash.now(heading, b.zero[0], way, self.rose)

    def _sample(self) -> None:
        """Every IMU sample (board thread, 102 a second): into shared memory, and remember how a fall went."""
        b, s = self.body, self.body.senses
        now, job, trim, head = s.t, self.doing, b._cal["trim"], self.head
        self.place = self._here()
        tilt = s.tilt or 0.0
        if tilt < UPRIGHT_DEG:
            self.upright_t, self.fall_rate, self.fall_hit = now, 0.0, 0.0
        else:
            if not self.fall_hit and not (b.rising and b.motor.playing):  # this moment he leaves it, and not on his way up
                self.tips = self._tips(now)._replace(heading=s.heading)
            self.fall_rate = max(self.fall_rate, s.tilt_rate)
            self.fall_hit = max(self.fall_hit, sum(a * a for a in s.acc) ** 0.5)
        goals = b.motor.goals
        self.feed.write(BodyState(
            t=time.time(), mono=now, acc=s.acc, gyro=s.gyro, up=tuple(s.up or (0, 0, 0)), tilt=tilt, tilt_rate=s.tilt_rate,
            heading=s.heading, place=self.place,
            joints=tuple(UNKNOWN if (p := s.raw[i]) is None else max(0, p - trim.get(i, 0)) for i in IDS),
            joint_age=tuple(now - s.raw_t[i] for i in IDS), goals=tuple(goals.get(i, UNKNOWN) for i in IDS),
            temps=tuple(s.temp[i] or 0 for i in IDS), head=(head.neck.angle["pan"], head.neck.angle["tilt"]),
            battery_mv=b.board.battery_mv or 0,
            flags=flags(busy=job is not None, latched=self.stop_latched, lying=tilt > LYING_DEG, asleep=b.asleep,
                        falling=b.abort_reason == "tilt" and job is not None, held=self.touch.held, limp=not goals,
                        draining=self.pulse.draining, kneeling=self.posture == "kneeling",
                        sitting=self.posture == "sitting", on_battery=self.pulse.ends is not None),
            mode_id=("active", "awake", "resting").index(self.mode), idle_s=max(0.0, now - self.last_life),
            job=job.id if job else 0, move=(b.motor.playing or job.move) if job else ""))

    def _housekeeping(self) -> None:
        """Ten times a second: torque off when idle, touch, falls outside a job, mode, warnings."""
        next_watch = time.monotonic() + 3
        while self.running:
            time.sleep(0.1)
            try:
                now = time.monotonic()
                self._feel(now)
                self._idle_torque(now)
                self._time_out_waiters(now)
                if now >= next_watch and self._idle_for(now):
                    next_watch = now + WATCH_S
                    self._watch(now)
                self._looks_up(now)
                self._where(now)  # last, because it takes a tenth of a second
            except Exception:
                log.exception("housekeeping")
                time.sleep(1)

    def _busy(self) -> bool:
        return self.current is not None or bool(self.unfinished)  # the queue is empty before the worker has begun

    def _idle_for(self, now: float) -> bool:
        """Idle long enough to go limp. Never earlier: letting go right as a step ends drops him mid-sway (2026-10-29:
        fell on his back after turn_left)."""
        return not self._busy() and now - self.last_end >= max(IDLE_RELAX_S, self.hold_s) and not self._holds_on(now)

    def _holds_on(self, now: float) -> bool:
        """Stopped in the middle of a step, on one leg or bent low, he would sink or tip over as soon as his motors are off
        (2,200 stops in worlds like his carpet, 2026-12-31: with his legs near the stand he never did, else in 16 of 1,380,
        on one leg in 6 of 42). So he stays as he is, until somebody asks him for something else, says stop once more or
        takes him in their hands, a joint gets warm, or it has been long enough."""
        if not self.broken_off:
            return False
        body, hot = self.body, self.body.hottest()
        self.broken_off = bool(
            body.motor.goals and now - self.last_end < HOLDS_ON_S and not self.touch.held
            and (hot is None or hot[2] < EVERYDAY_HOT_C)
            and (body.posture() in ("standing", None) or body.on_his_feet()) and not body.book.came_to_rest())
        return self.broken_off

    def _idle_torque(self, now: float) -> None:
        # idle = torque off, whatever pose it ended in (Teddy carries no load and holds the pose limp)
        if not self._idle_for(now) or self.unsettled and self._settles():
            return
        if not self.torque_maybe_on:
            if now - self.limp_t > LIMP_S and None not in (raw := self.body.senses.raw).values():
                self.shown.rests(raw)
        elif self.body_lock.acquire(blocking=False):
            try:
                if not self._busy():
                    self.body.relax()
                    self.torque_maybe_on, self.limp_t = False, now
            finally:
                self.body_lock.release()

    # ---- his stance (stance.py) -------------------------------------------------------------------------------------

    def _settles(self) -> bool:
        """Before his motors go off he takes his stance: once after everything he did, by the way (no job, no event), and
        only out of a pose that he takes by himself. Not after a stop, in somebody's hands, or while somebody works with
        him."""
        body, book, generation = self.body, self.body.book, self.generation
        if book.stance.raw and self.head.state()["head_moving"]:  # it checks whether the picture moves as it should
            return True
        self.unsettled = False
        if (not book.stance.raw or self.stop_latched or self.stay_down or self.touch.held or body.asleep or reserved()
                or body.posture() != "standing"):
            return False
        try:
            if book.came_to_rest():
                self.submit("stand", everyday=True, since=generation, aside=True)
                return True
        except ValueError as e:  # something else was asked for, or a servo does not answer
            log.info("not into my stance: %s", e)
        return False

    def _tips(self, now: float) -> Tips:
        s, job = self.body.senses, self.current
        did = job or (self.ended if now - self.last_end < 1 else None)
        # In a move of his own, and shortly after it, he may turn as fast as if somebody had pushed him.
        if (did is None or job is not None and job.in_stance) and s.pushed():
            return Tips(did is None, True, f"Someone pushed me over, {s.leans()}.")
        if did is None or did.move == "stand":
            return Tips(did is None, False, f"I lost my balance and fell {s.leans()}.")
        return Tips(False, False, f"I fell {s.leans()}{' during' if job else ', right after'} {did.move.replace('_', ' ')}.")

    def _hit_the_floor(self) -> bool:
        """He tipped over fast and hit the floor. Laid down by hand is slower and softer."""
        return self.fall_rate >= 120 and self.fall_hit >= 1.6

    def _tipped(self) -> None:
        """He fell out of his stance. Twice by himself, and it does not carry him here: another floor, or other shoes."""
        if self.tips.pushed:
            return
        now, before = time.monotonic(), self.tipped_t
        self.tipped_t = now
        if now - before < TIPPED_AGAIN_S and self.body.book.stance.drop("he fell over twice"):
            self.emit("warn", text="I fell over twice in the pose I was shown for standing. I'll keep my knees bent until "
                                   "somebody shows me a new one.", kind="stance")

    def _leaves(self, job: Job) -> None:
        """He begins to move. After a gesture by the way, out of standing limp, the pose before it still counts."""
        s, book, limp = self.body.senses, self.body.book, not self.body.motor.goals
        job.in_stance = bool(book.stance.raw) and (job.skill == "stand" or book.legs_rest(job.skill, job.aside))
        if not job.aside:
            self.shown.begins(None)
        elif limp and None not in s.raw.values():
            self.shown.begins(Pose(dict(s.raw), round(s.tilt or 0, 1), round(time.time(), 1)))

    def keep_stance(self) -> dict:
        """From now on this is how he stands when he has nothing to do. Nothing moves for it, so no stop is in its way.
        ValueError: not like this."""
        body, s, book = self.body, self.body.senses, self.body.book
        if self.wanted():
            raise ValueError("I'm still moving. Tell me again when I stand still")
        if (how := body.posture()) != "standing":
            raise ValueError(f"I can only keep a pose in which I stand on my feet, and now I'm {how or 'not sure how I am'}")
        reads = [s.positions(max_age=0) for _ in range(READS)]
        if any(None in r.values() for r in reads):
            raise ValueError("not all of my joints answer. Tell me again in a moment")
        if s.still_for() < STILL_S or any(max(r[i] for r in reads) - min(r[i] for r in reads) > HANDS for i in IDS):
            raise ValueError("somebody is moving me. Hold me still or let go of me, and tell me again")
        now = Pose({i: round(statistics.median(r[i] for r in reads)) for i in IDS}, round(s.tilt, 1), round(time.time(), 1))
        pose, before = self.shown.meant(now), book.rests()
        most = max((i for i in IDS if i not in ARMS), key=lambda i: abs(pose.raw[i] - before[i]))
        book.stance.take(pose)
        self.unsettled = pose is not now
        log.info("his stance from now on: %s", pose)
        return {"tilt_deg": pose.tilt_deg, "since": pose.t,
                "changed": {"joint": JOINT_NAMES[most], "deg": round(abs(pose.raw[most] - before[most]) * DEG_PER_COUNT)}}

    def forget_stance(self) -> dict:
        """Back to the stance he had before, or to bent knees."""
        if not self.body.book.stance.drop("not wanted any more"):
            raise ValueError("nobody has shown me how to stand, so there is nothing to forget")
        self.unsettled = True
        return {"now": "the one before" if self.body.book.stance.raw else "bent knees"}

    def own_stance(self, on: bool) -> dict:
        """Whether he stands around in the pose that somebody has shown him last, or in the plain stand of his moves."""
        stance = self.body.book.stance
        if on and not (stance.raw or stance.again()):
            raise ValueError("nobody has shown me yet how I should stand")
        while not on and stance.drop("the plain stand is wanted"):
            pass
        self.unsettled = True
        return {"now": "as somebody has shown me" if on else "bent knees"}

    def _feel(self, now: float) -> None:
        s, busy = self.body.senses, self._busy()
        self.posture = self.body.posture()
        felt = self.touch.feed(now, busy or s.moving, s.tilt, s.tilt_raw, s.heading, s.raw)
        for kind, data in felt:
            if kind == "limb_moved" and reserved():  # he has asked for these hands (motion/taught.py)
                continue
            self.publish(f"felt.{kind}", **data)
            if kind == "set_down" and not self.body.lying():
                self.leash.reset()  # whoever put him on his feet there saw his cables
                self.fell = False
        if busy or felt or self.touch.held:
            self._alive()
        if not busy:
            self.leash.facing(s.heading)
        self._fallen(now, busy)
        idle = now - self.last_life
        mode = "resting" if self.body.asleep or idle > RESTING_S else "active" if idle < 2 else "awake"
        if mode != self.mode:
            self.mode = mode
            self.publish("mode", mode=mode, idle_s=round(idle, 1))

    def _fallen(self, now: float, busy: bool) -> None:
        """A fall outside a job: he hit the floor and lies still, or leans on something. Hands that pick him up keep him
        moving. When his reflex has let go of his joints in a move, a soft fall is one, too. He gets up by himself, five
        times in ten minutes at most, and never after a stop: then he waits until somebody asks for a move."""
        s = self.body.senses
        if busy or self.touch.held or self.body.asleep or s.still_for() < PROPPED_S:
            return
        let_go = self.let_go and s.still_since - self.last_end < REST_AFTER_FALL_S
        hit = self._hit_the_floor() and s.still_since - self.upright_t <= REST_AFTER_FALL_S
        if (s.tilt or 0) < UPRIGHT_DEG or not (let_go or hit) or self.body.on_his_feet():
            if let_go and not reserved():
                self._straightens_up()
            return
        self.let_go = False
        if self.latest and self.latest.skill == "stand" and self.upright_t - self.last_end < TIPPED_S:
            self._tipped()
        self._body_says("fell", tilt=round(s.tilt), up=[round(x, 2) for x in s.up])
        with self.command_lock:
            may, generation = SELF_RIGHT and not self.stay_down and not self.stop_latched, self.generation
        if may and len(self.falls) == self.falls.maxlen and now - self.falls[0] < 600:
            self.emit("warn", text="I keep falling over, so I'll stay down. Can you help me up?", kind="fall")
        elif may:
            self.falls.append(now)
            try:
                self.submit("get_up", everyday=True, label=REFLEX, since=generation)
            except ValueError as e:  # a stop or another job came first
                log.info("not getting up: %s", e)

    def _straightens_up(self) -> None:
        """His reflex has let go of his joints in the middle of a move, and he has kept his feet. He does not stay bent over
        like that, but goes into the stand, by the way (2027-01-01: 13 s, until somebody asked for something)."""
        self.let_go = False
        with self.command_lock:
            may, generation = SELF_RIGHT and not self.stay_down and not self.stop_latched, self.generation
        if may and not self.body.book.came_to_rest():
            try:
                self.submit("stand", everyday=True, since=generation, aside=True)
            except ValueError as e:  # a stop or another job came first, or a servo does not answer
                log.info("not into the stand: %s", e)

    def _where(self, now: float) -> None:
        """Standing still after steps or a turn, he looks at the carpet and puts right where he thinks he is. And when
        something has shaken him, because hands that push him over the carpet are too soft to be felt."""
        s, still = self.body.senses, self.body.senses.still_for()
        shaken = s.still_since > self.looked
        late = now - self.looked > LOOK_EVERY_S or shaken and still > LOOK_SHAKEN_S
        if (not (late or self.places.due) or self._busy() or self.touch.held or self.posture != "standing"
                or still < LOOK_STILL_S):
            return
        if (frame := self.eye.latest()) is None:  # no camera, or not yet
            self.looked = now - LOOK_EVERY_S + NO_EYE_S
            self.places.blind()
            return
        if self.head.neck.angle["tilt"] > HIGH_DEG:
            self._look_down(now)
            return
        stood = frame.age() < LOOK_STILL_S / 2 and not frame.meta.get("head_moving") and s.attitude_at(frame.mono)
        if not stood or (picture := self.exposure.add(frame, stood[0])) is None:
            return
        job, was = self.recent[-1]["id"] if self.recent else None, self.leash.at
        pushed = shaken and job == self.looked_after  # if he is somewhere else, he has not gone there himself
        self.looked, self.looked_after, self.dipped = now, job, False
        head = frame.meta.get("head_seen_deg") or {k: neck.GOES * v for k, v in (frame.meta.get("head_deg") or {}).items()}
        try:
            at = self.places.look(picture, stood[0], head.get("pan") or 0.0, head.get("tilt") or 0.0,
                                  self.body.book.degrees(s.positions()), pushed)
        except Exception:
            self.places.blind()  # not again before the next step
            raise
        if at and pushed and at["off_cm"] >= SLID_CM:
            self.publish("felt.slid", text=f"Someone moved me {_way(self.leash.at.since(was))}.", cm=round(at["off_cm"]))
        elif at and not late:
            self.publish("placed", job=job, **at)

    def _look_down(self, now: float) -> None:
        """His head is up, as when he looks into somebody's face, and there is no carpet to see. When he has walked or turned,
        and nobody needs him or his eyes any more, he looks down for a moment. Whatever else he wants to know from the carpet
        can wait until his head is down."""
        asked, wish = self.head.epoch, self.head.wishes
        if not self.places.due or self.dips or self.head.busy or self.torque_maybe_on or self.stop_latched:
            return
        if self.dipped or "tilt" in self.head.neck.locked:
            self.places.blind()
            self.dipped = False
        elif now > self.head.settled_at + HEAD_RESTS_S:
            self.dips = True
            threading.Thread(target=self._dip, args=(asked, wish), name="carpet", daemon=True).start()

    def _dip(self, asked: int, wish: int) -> None:
        def until_seen(_: int) -> None:
            this, until = self.head.epoch, time.monotonic() + DOWN_S
            while self.places.due and self.head.epoch == this and time.monotonic() < until:
                time.sleep(0.05)

        back = False
        try:
            back = self.head.through([(self.head.neck.command["pan"], LOW_DEG)], until_seen, asked, own=True)
            self.dipped = back and self.places.due
        except HeadBusy:  # he is to look somewhere else, or was stopped
            pass
        except ValueError as e:  # it is dark, or somebody walks about in front of him
            log.info("no look at the carpet: %s", e)
            self.dipped = True
            with contextlib.suppress(ValueError):
                self.head.aim()  # up again all the same
        finally:
            if not back and self.head.wishes == wish:  # he has nodded or was stopped down there: up again after that
                self.lowered = wish, self.head.goal["tilt"]
            self.dips = False

    def _watch(self, now: float) -> None:
        """Every WATCH_S while idle: silent joints, torque someone left on, heat, battery, the servos' own settings."""
        numb = self.body.numb()
        if bool(numb) != self.numb:
            self.numb = bool(numb)
            text = "I can feel all my joints again." if not numb else (
                f"{numb[0].upper()}{numb[1:]}, so I can't move. Please switch me off for ten seconds and on again. If that "
                "does not help, one of the plugs on my joints has come loose.")
            log.warning(text)
            self.emit("warn", text=text, kind="joints")
        if numb or not self.body_lock.acquire(blocking=False):
            return
        try:
            if any(self.body.senses.torques().values()):  # another tool, a crash mid-skill
                self.body.relax()
                was_on = True
            else:
                was_on = False
            self.body.temps()
            self.body.check_eeprom()
        except ValueError as e:
            log.warning("%s", e)
            was_on = False
        finally:
            self.body_lock.release()
        hot, mv = self.body.hottest(), self.body.board.battery_mv
        if now - self.last_warn < WARN_EVERY_S:
            return
        if was_on and hot and hot[2] >= IDLE_HOT_C:
            text = f"My {hot[1]} was at {hot[2]} degrees, so I switched my motors off to cool down."
        elif mv and mv < LOW_BATTERY_MV:
            text = f"My battery is low, at {mv / 1000:.1f} volts. Please charge me."
        else:
            return
        self.last_warn = now
        log.warning(text)
        self.emit("warn", text=text, kind="battery" if text.startswith("My battery") else "heat")

    def _pulse(self) -> Now:
        hot = self.body.hottest()
        rests = not self._busy() and not self.torque_maybe_on
        return Now(self.body.board.battery_mv, hot and hot[2], rests, self.leash.set["on"], EVERYDAY_MV)

    def _camera_changed(self, ok: bool) -> None:
        text = "I can see again, my camera is back." if ok else (
            "I can't see anything, my camera is not there. Maybe its plug has come loose.")
        (log.info if ok else log.warning)(text)
        self.emit("warn", text=text, kind="camera")

    def state(self) -> dict:
        """Everything at once, from the last readings (temperatures at most a few seconds old, the rest much newer)."""
        b, s, cur = self.body, self.body.senses, self.doing
        now, tilt, raw, trend, posture = time.monotonic(), s.tilt, s.tilt_raw, self.pulse.per_hour, b.posture()
        head = self.head.state()
        return {
            "busy": self.wanted(), "job": cur.public() if cur else None,
            "newest_job": self.newest,  # also while it waits for the one before it
            "stays_down": self.stay_down,  # should he fall now he lies there until somebody asks him for a move
            "tilt_deg": None if tilt is None else round(tilt, 1), "tilt_raw_deg": None if raw is None else round(raw, 1),
            "heading_deg": self.heading(), "posture": posture, "lying": b.lying(), "asleep": b.asleep,
            "held": self.touch.held, "in_stance": posture == "standing" and b.book.in_stance(),
            "battery_mv": b.board.battery_mv, "battery_per_hour": trend and round(trend, 2),  # volts; None: not known yet
            "battery_left_min": self.pulse.left(),  # to walk on it alone; None: he is charged, or it is not known yet
            "card": self.pulse.card,  # what is wrong with his memory card, in his words
            "imu_age_s": None if s.t is None else round(now - s.t, 2),
            "torque_on": sum(bool(v) for v in s.torque.values()), "temps": dict(s.temp),
            "numb": b.numb(),  # joints that do not answer; whether their motors are on nobody knows
            "hottest": None if (hot := b.hottest()) is None else list(hot),
            "sensors_age_s": round(now - min(s.temp_t.values()), 1) if all(s.temp_t.values()) else None,
            "head_deg": head["head_deg"], "head": head,
            "camera": self.camera.status() if self.camera else {"ok": False, "device": None},
            "tether": self.tether(), "stop_latched": self.stop_latched, "mode": self.mode,
            "idle_s": round(now - self.last_life, 1),
        }

    # ---- requests ---------------------------------------------------------------------------------------------------

    def act(self, msg: dict, reply) -> None:
        """A named move: head gestures run beside whatever the body does, the rest is an everyday job."""
        name = str(msg.get("move") or msg.get("skill") or "")
        if name in GESTURES:
            self._alive()
            answer = lambda look: reply({"job": {"skill": name, "state": "done" if look.ok else "failed",  # noqa: E731
                                                 "error": look.why or None, "look": look.public()}})
            if msg.get("wait"):
                self.head.gesture(name, done=answer)
            else:
                note = self.head.gesture(name)
                reply({"job": {"skill": name, "state": "running"} | ({"note": note} if note else {})})
            return
        self._job(self.submit(name, msg.get("count", 1), label=msg.get("label"), trace=bool(msg.get("trace")),
                              hold_s=msg.get("hold_s", 0), everyday=True, tilt_deg=msg.get("tilt_deg"),
                              eyes=self._eyes(msg.get("eyes"))), msg, reply)

    @staticmethod
    def _eyes(eyes: dict | None) -> dict | None:
        """What `act` was told about them, in numbers. ValueError: that is none."""
        if eyes is None:
            return None
        eyes = {k: float(v) for k, v in dict(eyes).items() if v is not None}
        if not {*eyes} <= {"heading", "tilt_deg", "then_deg", "after"} or not all(map(math.isfinite, eyes.values())):
            raise ValueError("eyes: heading, tilt_deg, then_deg and after, all of them numbers")
        return eyes

    def _job(self, job: Job, msg: dict, reply) -> None:
        if not msg.get("wait"):
            reply({"job": job.public()})
            return
        entry = (time.monotonic() + float(msg.get("wait_s", 180)), job, reply)
        self.waiting.append(entry)
        if job.finished.is_set() and entry in self.waiting:  # it ended before the entry was in
            self.outbox.put(lambda: self._late(entry))

    def _late(self, entry) -> None:
        if entry in self.waiting:
            self.waiting.remove(entry)
            entry[2]({"job": entry[1].public(), "timed_out": False})

    def _time_out_waiters(self, now: float) -> None:
        for entry in [w for w in self.waiting if now > w[0]]:
            self.outbox.put(lambda e=entry: e in self.waiting and (
                self.waiting.remove(e), e[2]({"job": e[1].public(), "timed_out": True})))

    def handle(self, msg: dict, reply, asked_at: int | None = None) -> None:
        """Runs one request; `reply(dict)` sends the answer (later, from another thread, when it waits for a job)."""
        op = str(msg.get("op"))
        fn = getattr(self, f"_op_{op}", None)
        if fn is not None:
            reply(fn(msg))
        elif op in ("act", "execute"):
            self.act(msg, reply)
        elif op == "stay":
            self.stay(msg, reply)
        elif op in ("run", "play", "pose"):
            frames = None
            if op != "run":
                frames = msg.get("frames") if op == "play" else [{"ms": msg.get("ms", 500), "pos": msg.get("positions") or {}}]
                frames = frames or []
            self._job(self.submit(str(msg.get("skill", "")), msg.get("count", 1), frames=frames, hold_s=msg.get("hold_s", 0),
                                  guard_tilt_deg=msg.get("guard_tilt_deg"), label=msg.get("label"),
                                  trace=bool(msg.get("trace")) and op != "pose", balance=msg.get("balance"),
                                  balance_from=msg.get("balance_from", 0)), msg, reply)
        elif op == "scan":
            reply(self.look.scan(msg.get("pans") or (30, 0, -30), msg.get("tilt_deg"), msg.get("settle_s", 0.2), asked_at))
        else:
            raise ValueError(f"unknown op {op!r}")

    def _op_steer(self, msg):
        """In the middle of a walk or a turn: another direction, `turn` degrees further to the left, or so many steps from now
        on. why: he stops, for this reason. job: only while he still does this one. The answer's `looks`: somebody watches
        where he goes. tilt_deg: whoever asks will do that from now on, so his head goes there, and `looks` is whether it
        does."""
        heading, count, why = msg.get("heading"), msg.get("count"), str(msg.get("why") or "")[:200]
        turn, heading, tilt = float(msg.get("turn") or 0), None if heading is None else float(heading), msg.get("tilt_deg")
        if not math.isfinite(turn + (heading or 0)):
            raise ValueError(f"{heading if turn == 0 else turn} is no direction")
        if count is not None and (type(count) is not int or not 0 <= count <= MOST_STEPS):
            raise ValueError(f"count must be an integer from 0 to {MOST_STEPS}")
        if (job := self.current) is None or msg.get("job") not in (None, job.id):
            raise ValueError("I'm not walking")
        steps, goes = self.body.steer(heading, count, why, turn)
        job.count = max(1, steps)
        if heading is not None or turn:
            job.params |= {"steered": True, "heading": round(goes, 1)}
        return {"job": job.id, "move": job.skill, "count": job.count, "heading": round(goes, 1),
                "looks": job.tilt_deg is not None if tilt is None else self._looks_now(job, float(tilt))}

    def _op_aside(self, msg):
        return {"ms": self.aside(str(msg.get("move") or ""))}

    def _op_stance(self, msg):
        if (own := msg.get("own")) is not None:
            return {"stance": self.own_stance(bool(own))}
        return {"stance": self.forget_stance() if msg.get("forget") else self.keep_stance()}

    def _op_ping(self, msg):
        return {"pong": True}

    def _op_skills(self, msg):
        """Everything with a name: the moves of the library, and what `run` knows."""
        details = {m["name"]: {"description": m["description"], "source": "library"} for m in self.body.book.list()}
        details |= {"get_up": {"description": "get up from lying, or wake up from sleep", "source": "builtin"}} | self.raw()
        return {"skills": {k: v.get("description", "") for k, v in details.items()}, "details": details, "max_count": MAX_COUNT}

    def _op_moves(self, msg):
        rows = [m | ({"went": went} if (went := self.record.of(m["name"], m["digest"], m.get("aside", False))) else {})
                | ({"ok": False, "why": SHAKY} if m.get("aside") and self.record.shaky(m["name"], m["digest"]) else {})
                for m in self.body.book.list()]
        turns = {"look_left", "look_right", "shake_head"}
        return {"moves": rows + [{"name": n, "description": SAYS[n], "source": "head"} | (
            {"ok": True} if self.head.pan_ok or n not in turns else {"ok": False, "why": "the pan servo is off"})
            for n in GESTURES]}

    def _op_catalog(self, msg):
        return {"skills": {m["name"]: {"description": m["description"], "available": m["ok"], "availability_reason": m.get("why")}
                           for m in self.body.book.list()}}

    def _op_job(self, msg):
        return {"job": self.job(msg.get("id"))}

    def _op_stop(self, msg):
        self.stop(bool(msg.get("latch")))
        return {"stopped": True, "latched": self.stop_latched}

    def _op_unlatch(self, msg):
        self.unlatch()
        return {"latched": False}

    def _op_state(self, msg):
        return {"state": self.state()}

    def _op_head(self, msg):
        self._alive()
        looked = self._looked
        if side := msg.get("explore"):
            self.head.explore(side, lambda look: looked(look, explored=side, steps=look.public()["steps"],
                                                        range_deg=self.head.neck.state()["range_deg"]))
            return {"exploring": side}
        if msg.get("free"):
            was, now = list(self.head.neck.locked), lambda: self.head.neck.locked
            self.head.free(lambda look: looked(look, freed=[axis for axis in was if axis not in now()]))
            return {"was_locked": was}
        if (after := msg.get("after")) is not None:
            wish = self.head.wishes
            for_job = self.lowered and self.lowered[0] == wish  # a job has begun since, and it goes back up when that is over
            if after in (wish, wish - 1 if for_job else wish):  # else somebody has wanted him to look somewhere since
                self.lowered = wish, float(msg["tilt_deg"])
            return {"head_deg": self.head.goal, "wish": wish}
        pan, tilt, lowered = msg.get("pan_deg", 0), msg.get("tilt_deg", 0), self.lowered
        aside = tilt is None and lowered and lowered[0] == self.head.wishes  # his head is only down for a walk, or for an errand
        if aside and not self._busy():
            tilt, aside = lowered[1], False  # that is over
        goal = self.head.aim(pan, tilt, msg.get("ms", 0), looked, stays=bool(msg.get("stays")))
        if aside:
            self.lowered = goal["wish"], lowered[1]  # and goes up all the same when it is
        return {"wish": goal.pop("wish"), "head_deg": goal}

    def _op_snapshot(self, msg):
        return self.look.snapshot()

    def _op_burst(self, msg):
        return self.look.burst(msg.get("frames", 4), msg.get("seconds", 2.0))

    def _op_relax(self, msg):
        self.stop()
        with self.body_lock:
            self.body.relax()
            self.torque_maybe_on = False
        return {"relaxed": True}

    def _op_tether(self, msg):
        return {"tether": self.tether(msg.get("on"), msg.get("max_steps"), bool(msg.get("reset")), bool(msg.get("seen")))}

    def _op_joints(self, msg):
        return self.body.joints()

    def _op_torque(self, msg):
        """E.g. off on one leg to pose it by hand, then `joints` to record the pose."""
        on = bool(msg.get("on"))
        with self.body_lock:
            self.body.torque(msg.get("ids") or IDS, on)
            self.stay_down, self.broken_off = True, False  # somebody's fingers are at work
            if on:
                self.torque_maybe_on, self.last_end = True, time.monotonic()
                self.hold_s = max(0.0, min(120.0, float(msg.get("hold_s", 0))))
        return {"torque": on}

    # writing moves (studio.py)

    def _op_motions(self, msg):
        return {"motions": self.body.studio.list_motions()}

    def _op_motion_get(self, msg):
        return self.body.studio.get_motion(msg.get("name", ""))

    def _op_motion_save(self, msg):
        return self.body.studio.save_motion(msg.get("name", ""), msg.get("frames"), msg.get("description", ""))

    def _op_motion_delete(self, msg):
        return self.body.studio.delete_motion(msg.get("name", ""))

    def _op_skill_save(self, msg):
        return self.body.studio.save_skill(msg.get("name", ""), msg.get("motions"), msg.get("description", ""))

    def _op_skill_delete(self, msg):
        return self.body.studio.delete_skill(msg.get("name", ""))

    def _op_calibration(self, msg):
        if msg.get("trim") is None and msg.get("limits") is None:
            return {"calibration": self.body.studio.calibration()}  # reading never waits for a move to end
        with self.body_lock:
            self.body.studio.set_calibration(msg.get("trim"), msg.get("limits"))
            return {"calibration": self.body.reload_calibration()}

    def _op_servo_calibration(self, msg):
        with self.body_lock:
            return {"servos": self.body.servo_calibration(msg.get("ids") or IDS)}

    def _op_servo_calibrate(self, msg):
        # the servos' own EEPROM offset / angle limits: only to fix a bad calibration, so a brain must say why
        reason = str(msg.get("reason") or "").strip()
        if len(reason) < 10:
            raise ValueError("servo_calibrate changes the servo itself; only use it to fix a bad calibration and "
                             "pass reason='what is wrong and how you know'")
        sid = int(msg.get("id", 0))
        with self.body_lock:
            got = self.body.servo_calibrate(sid, msg.get("offset"), msg.get("limits"), bool(msg.get("save")))
        entry = {"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": sid, "offset": msg.get("offset"),
                 "limits": msg.get("limits"), "save": bool(msg.get("save")), "reason": reason, "now": got}
        log.warning("servo_calibrate %s", entry)
        add(self.body.studio.user_dir / "servo-calibration-log.jsonl", entry)
        return {"servo": sid, **got}

    # ---- the socket -------------------------------------------------------------------------------------------------

    def _client(self, conn: socket.socket) -> None:
        lock = threading.Lock()

        def send(obj: dict) -> None:
            try:
                with lock:
                    conn.sendall((json.dumps(obj) + "\n").encode())
            except OSError:
                pass

        def dispatch(msg: dict, asked_at: int | None = None) -> None:
            rid = msg.get("rid")
            try:
                self.handle(msg, lambda r: send({"rid": rid, "ok": True, **r}), asked_at)
            except Exception as e:
                send({"rid": rid, "ok": False, "error": str(e)})

        def picture(msg: dict, asked_at: int) -> None:
            try:
                dispatch(msg, asked_at)
            finally:
                self.camera_slots.release()

        try:
            for line in conn.makefile("r", encoding="utf-8"):
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                    if not isinstance(msg, dict):
                        raise ValueError("request must be an object")
                except ValueError as e:
                    send({"ok": False, "error": str(e)})
                    continue
                if msg.get("op") == "subscribe":
                    self.subs[conn] = lock
                    send({"rid": msg.get("rid"), "ok": True, "subscribed": True})
                elif msg.get("op") in ("snapshot", "scan", "burst"):  # these take time; stop and head must not queue behind
                    if self.camera_slots.acquire(blocking=False):
                        threading.Thread(target=picture, args=(msg, self.head.epoch), daemon=True).start()
                    else:
                        send({"rid": msg.get("rid"), "ok": False, "error": "camera request capacity reached; retry later"})
                else:
                    dispatch(msg)
        except OSError:
            pass
        finally:
            self.subs.pop(conn, None)
            conn.close()

    def serve(self, path: str | Path | None = None) -> None:
        p = Path(path or sock_path())
        p.parent.mkdir(parents=True, exist_ok=True)
        p.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(p))
        os.chmod(p, 0o660)
        srv.listen(16)
        log.info("listening on %s", p)
        while self.running:
            try:
                conn, _ = srv.accept()
            except OSError as e:  # too many open files: those who are connected still have a body to talk to
                log.error("no room for one more connection: %s", e)
                time.sleep(1)
                continue
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, struct.pack("ll", 1, 0))  # never wait for a stuck reader
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()


def _way(way: At) -> str:
    ahead, left = 100 * way.x, 100 * way.y
    where = ("forward" if ahead > 0 else "back") if abs(ahead) >= abs(left) else f"to my {'left' if left > 0 else 'right'}"
    return f"{math.hypot(ahead, left):.0f} cm {where}"


def reserved() -> bool:
    """Does somebody hold the robot lock: a test, a learning batch, a person at work?"""
    try:
        with open(robot_lock()) as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)  # closing the file lets go of it again
    except BlockingIOError:
        return True
    except OSError:  # nobody ever held it
        pass
    return False


def simulated_board(start: str, puppet: bool, world: list[str]) -> str:
    """Start the simulated controller board (its own process: physics must not share our interpreter) and return its
    device. It ends when we do."""
    args = [sys.executable, "-m", "teddypi.hal.emulator", "--start", start, "--world", *world, *["--puppet"] * puppet]
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                            start_new_session=True)  # Ctrl-C is for us; we still have to switch the servos off
    line = proc.stdout.readline()
    if not line:
        raise SystemExit("the simulated board did not start")
    simulated_board.proc = proc  # keep its stdin open
    return json.loads(line)["device"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-camera", action="store_true")
    ap.add_argument("--device", default="/dev/ttyAMA0")
    ap.add_argument("--sim", action="store_true", help="a simulated Teddy instead of the robot; set TEDDYPI_RUN_DIR to a "
                    "folder of his own, here and in whatever talks to him")
    ap.add_argument("--start", default="standing", help="with --sim: standing, on_back, face_down, on_side")
    ap.add_argument("--world", nargs="*", default=[], metavar="NAME=NUMBER", help="with --sim: what is not as he "
                    "expects it, and nobody tells him: friction=0.6 strength=0.8 lean=2 (lab/worlds.py)")
    ap.add_argument("--puppet", action="store_true", help="with --sim: no physics, joints just go where they are told")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    device = args.device
    if args.sim:
        if not os.environ.get("TEDDYPI_RUN_DIR"):
            ap.error("a simulated Teddy needs a folder of his own: TEDDYPI_RUN_DIR=/tmp/teddypi-sim")
        device = simulated_board(args.start, args.puppet, args.world)
        log.info("simulated Teddy; talk to him with TEDDYPI_RUN_DIR=%s", os.environ["TEDDYPI_RUN_DIR"])
    sys.setswitchinterval(0.0005)  # the balance thread gets its turn 10 times sooner than by default
    camera = None if args.no_camera or args.sim else Camera()
    d = Teddyd(Body(device), camera).start()  # wires camera.on_change before the camera thread runs
    if camera:
        camera.start()
    overlay.follow("teddyd")
    gc.collect()
    gc.freeze()  # what is loaded now stays; later collections have little left to look at
    for s in (signal.SIGTERM, signal.SIGINT):  # systemctl stop, Ctrl-C
        signal.signal(s, lambda *_: sys.exit())
    try:
        d.serve()
    finally:
        d.close()


if __name__ == "__main__":
    main()
