"""Keeping an eye out: "tell me when somebody comes in", and he says it aloud the moment it happens.

He compares what he sees now with how it looked when he was asked. As long as nothing changes in his picture that costs
nothing. When something does, a model that says no more than how likely it is (`models.decide`) looks at both pictures, up to
once a second, and two looks in a row have to agree. How well each model does that: tools/model_eval/run.py, set `watch`.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from teddypi.abilities import AbilityError, ability, every, folder, say, things
from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import Eye, Frame
from teddypi.core.files import keep, kept
from teddypi.mind.models import NoModel, decide
from teddypi.motion.around import LEVEL_DEG, Ended

log = logging.getLogger("teddypi.abilities.watching")
SURE, TWICE = 0.8, 2  # so likely it has to be, and so many times in a row
LOOK_S, CALM_S = 1.0, 20.0  # between two looks of the model: when something changes, and when nothing does
SLOWLY = 5  # a model that takes long for its answer works on a plan with limits: it rests so many times as long
LEVELS, SHARE = 20, 0.003  # what changes: this share of the picture by so many of 256 levels. A ball 9 cm wide, 1 m away
MOVED_DEG = 4.0  # when his head or all of him has turned further than this, it is another picture
ASIDE_DEG = 25.0  # so far beside the middle he still has it well in his picture without turning his neck
MOST_MIN = 720
TRIES = 5  # with no model that answers, then he owns up

ABOUT = """Teddy, a robot 37 cm tall that stands on the floor, keeps an eye out for somebody who has asked him to. The first \
picture is what he saw when he began to watch, the second one what he sees now, {ago} later."""
HAPPENED = """He was asked to say when this happens: "{what}". Going by the second picture, has it happened? What was already so \
in the first picture does not count, and neither does anything else that has changed."""


@dataclass
class Watch:
    what: str
    then_say: str
    began: float  # epoch
    until: float
    before: bytes = b""  # how it looked then
    way: tuple = ()  # where he looked: his head to the left and up, and his heading
    seen: np.ndarray | None = field(default=None, repr=False)  # the last picture that a model has looked at, small
    next: float = 0.0  # monotonic; no look before that
    calm: float = 0.0  # and at the latest then
    yes: int = 0
    failed: int = 0


_on: list[Watch] | None = None  # None: not read yet, since this process has begun


def _all() -> list[Watch]:
    global _on
    if _on is None:
        _on = [Watch(**w) for w in kept(folder() / "watching.json", [])]
    return _on


def _now(those: list[Watch]) -> None:
    """These from now on, also after he was switched off and on."""
    global _on
    _on = those
    keep(folder() / "watching.json", [{k: v for k, v in asdict(w).items() if k in ("what", "then_say", "began", "until")} for w in those])


@ability
def watch_for(what: str, then_say: str = "", where: str = "", minutes: int = 60) -> dict:
    """Keep an eye out and say it aloud the moment it happens: "tell me when somebody comes in", "let me know when the light goes
    out", "keep an eye on the door". what: what has to happen, as a short sentence with everything they said about it ("somebody
    comes in through the door"). then_say: what you will say then, in your own words ("Hey, somebody is coming in!"). where: the
    thing to look at ("the door"), and this finds it and turns to it by itself. minutes: only if they say for how long, else it
    is an hour (720 at most). You go on talking meanwhile. `stop_watching` ends it."""
    if Eye("head").latest() is None:
        raise AbilityError("the camera in my head gives no picture")
    if where.strip():
        _face(where)
    now, minutes = time.time(), min(MOST_MIN, max(1, minutes))
    what = what.strip().rstrip(".!?")
    _now([w for w in _all() if not _the_same(w.what, what)] + [Watch(what, then_say.strip(), now, now + 60 * minutes)])
    return {"watching_for": what, "for_the_next_minutes": minutes, "goes_on": True}


def _the_same(one: str, other: str) -> bool:
    """"Somebody comes in" and then "somebody comes in through the door": he would say it twice."""
    a, b = (set(re.findall(r"\w+", what.lower())) - {"a", "an", "the"} for what in (one, other))
    return a <= b or b <= a


@ability
def stop_watching() -> dict:
    """Stop keeping an eye out for what somebody had asked you to tell them: "you can stop watching the door". Tells you what that
    was, so ask it, too, when somebody wants to know what you are watching for: `watch_for` begins it again."""
    had = [w.what for w in _all()]
    _now([])
    return {"no_longer_watching_for": had} if had else {"note": "I was not watching for anything"}


def _face(where: str) -> None:
    """All of him turns to it. His neck would not hold it to a side for long, and need not."""
    eyes = things._begin()
    seen = things._find(eyes, where)
    try:
        if abs(eyes.off(seen)) > ASIDE_DEG / 2:
            eyes.to(eyes.heading + eyes.off(seen))
        eyes.glance(0.0 if eyes.neck_turns else None, min(things.HIGH, max(things.LEVEL, seen.up + LEVEL_DEG)))
    except (BodyError, Ended) as e:
        if abs(eyes.off(seen)) > ASIDE_DEG:
            raise AbilityError(f"I see {seen.called}, but I can't turn to it: {e}") from e


@every(0.3)
def look() -> None:
    """At what he was asked to watch."""
    if not (those := _all()):
        return
    him, frame = BodyClient().now(), Eye("head").latest(max_age=1.0)
    if frame is None or him is None or him.busy:
        return
    for watch in those:
        if time.time() > watch.until:
            _over(watch, True, f"I have watched for it all the time you gave me, and it did not happen: {watch.what}")
        elif happened(watch, frame, (*him.head, him.heading)):
            _over(watch)


def happened(watch: Watch, frame: Frame, way: tuple[float, float, float]) -> bool:
    """Has it? Asks a model only when there is something new to see."""
    now, small = time.monotonic(), cv2.resize(frame.bgr, (80, 60), interpolation=cv2.INTER_AREA).astype(np.int16)
    if not watch.before or any(abs((a - b + 180) % 360 - 180) > MOVED_DEG for a, b in zip(watch.way, way, strict=True)):
        watch.before, watch.way, watch.seen, watch.yes, watch.calm = frame.jpeg(), way, small, 0, now + CALM_S
        return False
    watch.way = way  # what he takes for his heading drifts
    changed = float((np.abs(small - watch.seen).max(axis=2) > LEVELS).mean()) > SHARE  # in colour: a red ball on a grey carpet
    if now < watch.next or not (changed or watch.yes or now > watch.calm):
        return False
    minutes = (time.time() - watch.began) / 60
    try:
        likely = decide(ABOUT.format(ago="a moment" if minutes < 1 else f"{minutes:.0f} minutes" if minutes >= 1.5 else "a minute"),
                        {"happened": HAPPENED.format(what=watch.what)}, [watch.before, frame.jpeg()], timeout=15)["happened"]
    except NoModel as e:
        log.warning("%s", e)
        watch.failed, watch.next = watch.failed + 1, time.monotonic() + CALM_S
        if watch.failed >= TRIES:
            _over(watch, False, f"I can't watch for it any longer, I can't tell what I see right now: {watch.what}")
        return False
    took, watch.seen, watch.failed = time.monotonic() - now, small, 0
    watch.yes = watch.yes + 1 if likely >= SURE else 0
    watch.next, watch.calm = time.monotonic() + (0 if watch.yes else max(LOOK_S, SLOWLY * took)), time.monotonic() + CALM_S
    log.info("%s: %.2f after %.2f s", watch.what, likely, took)
    return watch.yes >= TWICE


def _over(watch: Watch, ok: bool = True, says: str = "") -> None:
    """It has happened, and he says so at once. Or (`says`) it has not, and he tells that when he next talks with somebody."""
    _now([w for w in _all() if w is not watch])
    if not says:
        try:
            say(watch.then_say or f"You wanted to know when this happens: {watch.what}. Now it has!")
            return
        except (OSError, RuntimeError) as e:
            says = f"it has happened, and nobody could hear it from me ({e}): {watch.what}"
    bus.publish("did", {"ability": "watch_for", "ok": ok, "says" if ok else "why": says}, src="abilities")
