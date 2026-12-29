"""He dances to the music that he hears: his own dances, as quick as the music, and each pose falls on a beat.

    ears = Ears()               # motion/beat.py; whoever has the microphone lets it hear every piece
    BodyClient().dance(ears)    # one dance after the other, until the music is over or he has had enough

Every keyframe of his dances but the last ends on a beat (motion/tunes.py). So one of them fits any music when all of its
times are stretched alike. To quick music, which leaves him less time for a pose than he needs, he takes one to every other
beat. A stretched dance is a move like any that a brain makes up: it goes through the simulator and the gate before his body
does it (`Lab.tries_dance`), and it is kept nowhere. That takes the longer the longer it is. So he begins with eight beats of
one, and while he does them he tries sixteen of the next, and so on. Before each he hears where the beat is by now.
"""

from __future__ import annotations

import copy
import math
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import accumulate
from typing import TYPE_CHECKING

from .beat import Beat, Ears
from .tunes import beat_s

if TYPE_CHECKING:
    from teddypi.core.client import BodyClient

POSE_S = 0.456  # his quickest dances go from pose to pose in 0.48 s, and they still hold when that is a twentieth less
FIGURE, LONGEST_S = 8, 18.0  # beats; what is longer than that needs more servo frames than the gate lets through
LISTENS_S, AGAIN_S, LOOKS_S = 12.0, 4.0, 0.4  # so long he listens for a beat, first of all and when it has become quiet
STILL_S, QUIET = 0.4, 0.35  # it is quiet when he hears no more than this share of the music while he stands still
SAME = 0.02  # music that is quicker or slower by more than this is another song
ENOUGH_S = 45.0  # after so long he does not begin another one


def a_pose_s(period_s: float) -> float:
    """How long he has for a pose: a beat, or two of quick music, or half a very slow one."""
    return period_s * 2.0 ** math.ceil(math.log2(POSE_S / period_s) - 1e-9)


def in_time(dance: dict, period_s: float, beats: float = math.inf) -> dict:
    """This dance with a pose to every beat of such music, or the first so many beats of it and then into the stand. No pose
    comes late by more than the rounding of one."""
    move, beat = copy.deepcopy(dance), beat_s(dance)
    *poses, last = move["keyframes"]
    ends = accumulate(k["ms"] + (k.get("hold_ms") or 0) for k in poses)
    first = [k for k, ms in zip(poses, ends) if ms <= 1000 * beat * beats + 1]
    if len(first) < len(poses):
        last["ms"] = 1000 * beat
    exactly = given = 0.0
    for k in (keyframes := [*first, last]):
        for part in ("ms", "hold_ms"):
            if k.get(part):
                exactly += k[part] * a_pose_s(period_s) / beat
                k[part] = round(exactly - given)
                given += k[part]
    return ({k: v for k, v in move.items() if k not in ("verified", "like")}
            | {"name": f"{dance['name']}_in_time", "keyframes": keyframes})


def dance(body: BodyClient, ears: Ears, enough_s: float = ENOUGH_S) -> dict:
    """{"danced": the names, "a_minute": how quick the music is, "why": what ended it}. BodyError when he hears no beat, or
    when he may not dance."""
    from teddypi.core.client import BodyError

    began, beat = time.monotonic(), _hear(ears, LISTENS_S)
    if beat is None:
        raise BodyError("I hear no music with a beat")
    danced, loud, ahead = [], ears.loud(), ThreadPoolExecutor(1)

    def tries(beat: Beat, figures: int) -> tuple[float, dict]:
        pose_s = a_pose_s(beat.period_s)
        beats = FIGURE * min(figures, int(LONGEST_S / pose_s / FIGURE))
        return pose_s, body.lab.call("tries_dance", timeout=90, period_s=beat.period_s, beats=beats, first=figures == 1)

    def ended(why: str) -> dict:
        return {"danced": danced, "a_minute": round(60 / beat.period_s), "why": why}

    try:
        coming = ahead.submit(tries, beat, 1)
        while True:
            pose_s, this = coming.result()
            if (now := _by_now(ears, beat, loud)) is None:
                return ended("the music is over")
            beat = now
            if abs(a_pose_s(beat.period_s) / pose_s - 1) > SAME:
                coming = ahead.submit(tries, beat, 1)
                continue
            if goes_on := time.monotonic() + this["seconds"] < began + enough_s:
                coming = ahead.submit(tries, beat, len(danced) + 2)
            job = body.lab.call("dance", timeout=90, report_id=this["report_id"], period_s=beat.period_s, at=beat.at)["job"]
            danced.append(this["dance"])
            if job["state"] != "done":
                return ended(job.get("error") or "something else came first")
            if not goes_on:
                return ended("that was long enough")
            time.sleep(STILL_S)
    except BodyError as e:
        if not danced:
            raise
        return ended(str(e))
    finally:
        ahead.shutdown(wait=False, cancel_futures=True)


def _hear(ears: Ears, seconds: float) -> Beat | None:
    until = time.monotonic() + seconds
    while (beat := ears.beat()) is None and time.monotonic() < until:
        time.sleep(LOOKS_S)
    return beat


def _by_now(ears: Ears, beat: Beat, loud: float) -> Beat | None:
    """The beat by now, None when the music is over. He often does not hear it while his motors whir: then it goes on as it
    was, as long as there is still something to hear while he stands still."""
    if now := ears.beat():
        return now
    return beat if ears.loud(STILL_S) > QUIET * loud else _hear(ears, AGAIN_S)
