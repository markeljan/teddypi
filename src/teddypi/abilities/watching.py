"""Keeping an eye out: "tell me when somebody comes in", and he says it aloud the moment it happens.

He compares what he sees now with how it looked when he was asked. As long as nothing changes in his picture that costs
nothing. When something does, a model that says no more than how likely it is (`models.decide`) looks at both pictures, up to
once a second, and two looks in a row have to agree. How well each model does that: tools/model_eval/run.py, set `watch`.

What he watches is in one direction. While he looks elsewhere he does not take what he sees for it, and once nobody wants
anything of him he turns back. Of two things that do not go into one picture he watches the newer one first, and says so. When
they tell him that this one is over, he turns back to the other at once.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from teddypi.abilities import AbilityError, ability, every, folder, on, say, stopped, things
from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import BodyState, Eye, Frame
from teddypi.core.files import keep, kept
from teddypi.mind.models import NoModel, decide
from teddypi.motion import neck
from teddypi.motion.around import LEVEL, LEVEL_DEG, Ended, View, pixels, sight
from teddypi.motion.going import _wrap

log = logging.getLogger("teddypi.abilities.watching")
SURE, TWICE = 0.8, 2  # so likely it has to be, and so many times in a row
LOOK_S, CALM_S = 1.0, 20.0  # between two looks of the model: when something changes, and when nothing does
SLOWLY = 5  # a model that takes long for its answer works on a plan with limits: it rests so many times as long
LEVELS, SHARE = 20, 0.003  # what changes: this share of the picture by so many of 256 levels. A ball 9 cm wide, 1 m away
MOVED_DEG = 4.0  # when his head or all of him has turned further than this, it is another picture
ASIDE_DEG = 12.5  # for so little he does not turn with his feet: so far his neck goes, and stays there
WIDE_DEG, HIGH_DEG = 40.0, 25.0  # things no further apart than this go into one picture
EDGE_PX = 50  # what is nearer to the edge of his picture than this he does not see well enough
QUIET_S = 30.0  # nobody has said a word or touched him for so long, and he has not moved: then he turns back to it
MOST_MIN = 720
TRIES = 5  # with no model that answers, then he owns up

ABOUT = """Teddy, a robot 37 cm tall that stands on the floor, keeps an eye out for somebody who has asked him to. The first \
picture is what he saw when he began to watch, the second one what he sees now, {ago} later."""
HAPPENED = """He was asked to say when this happens: "{what}". Going by the second picture, has it happened? What was already so \
in the first picture does not count, and neither does anything else that has changed."""


@dataclass(eq=False)
class Watch:
    what: str
    then_say: str
    began: float  # epoch
    until: float
    where: str = ""  # what he has to look at for it, in their words
    at: tuple = ()  # in which direction that is: to the left, as his place counts it, and above the horizon, degrees
    before: bytes = b""  # how it looked when he began
    way: tuple = ()  # and where his head pointed then: to the left, likewise, and up
    seen: np.ndarray | None = field(default=None, repr=False)  # the last picture that a model has looked at, small
    next: float = 0.0  # monotonic; no look before that
    calm: float = 0.0  # and at the latest then
    yes: int = 0
    failed: int = 0
    ends: float = 0.0  # `until`, monotonic: his clock jumps by days when the network puts it right after a start
    again: bool = False  # he was at it already when his program started


_on: list[Watch] | None = None  # None: not read yet, since this process has begun
_told = 0.0  # when something that he watched for was over, monotonic
_at_once = False  # they have told him that one is over: for what is left he need not wait until it is quiet
_asked = threading.Lock()  # "when somebody comes in, and when the cat jumps on the table": he looks for one after the other


def _all() -> list[Watch]:
    global _on
    if _on is None:
        off, those = time.monotonic() - time.time(), kept(folder() / "watching.json", [])
        _on = [Watch(**w, ends=w["until"] + off, again=True) for w in those if w["until"] > time.time()]
    return _on


def _now(those: list[Watch]) -> None:
    """These from now on, also after he was switched off and on."""
    global _on
    _on = those
    saved = ("what", "then_say", "began", "until", "where")
    keep(folder() / "watching.json", [{k: v for k, v in asdict(w).items() if k in saved} for w in those])


@ability
def watch_for(what: str, then_say: str = "", where: str = "", minutes: int = 60) -> dict:
    """Keep an eye out and say it aloud the moment it happens: "tell me when somebody comes in", "let me know when the light goes
    out", "keep an eye on the door". what: what has to happen, as a short sentence with everything they said about it ("somebody
    comes in through the door"). then_say: what you will say then, in your own words ("Hey, somebody is coming in!"). where: the
    thing to look at ("the door"), and this finds it and turns to it by itself. minutes: only if they say for how long, else it
    is an hour (720 at most). You go on talking meanwhile. `stop_watching` ends it."""
    if Eye("head").latest() is None:
        raise AbilityError("the camera in my head gives no picture")
    what, minutes = what.strip().rstrip(".!?"), min(MOST_MIN, max(1, minutes))
    with _asked:
        new = Watch(what, then_say.strip(), 0.0, 0.0, where.strip())
        if new.where:
            _face(new, _besides(new))
        new.began, new.until, new.ends = (now := time.time()), now + 60 * minutes, time.monotonic() + 60 * minutes
        _now([*(others := _besides(new)), new])
        view = _view(BodyClient().now())
    out = {"watching_for": what, "for_the_next_minutes": minutes, "goes_on": True}
    if unseen := [w.where or "what I was looking at" for w in others if _away(w, view)]:
        out["but"] = f"I can't see {' or '.join(unseen)} from here. When {what}, or when the time is over, I turn back there."
    return out


def _besides(new: Watch) -> list[Watch]:
    """What else he watches for."""
    return [w for w in _all() if not _the_same(w.what, new.what)]


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower())) - {"a", "an", "the"}


def _the_same(one: str, other: str) -> bool:
    """"Somebody comes in" and then "somebody comes in through the door": he would say it twice."""
    a, b = _words(one), _words(other)
    return a <= b or b <= a


@ability
def what_i_watch_for() -> dict:
    """What you are keeping an eye out for just now, and for how long still: "what are you watching for?", "are you still watching
    the door?". It changes nothing."""
    if not (those := _all()):
        return {"note": "I am not watching for anything"}
    him = BodyClient().now()
    return {"watching_for": [f"{w.what}, for {max(1, round((w.ends - time.monotonic()) / 60))} more minutes{_but(w, him)}" for w in those]}


def _but(watch: Watch, him: BodyState | None, when: str = "as soon as I can") -> str:
    """What has to be said with it while he looks elsewhere."""
    if him is None or not _away(watch, _view(him)):
        return ""
    return f". Just now I can't see {watch.where or 'what I was looking at'}, and " + (
        f"I turn back there {when}" if _can_turn(him) else "as I am now I can't turn back there")


def _can_turn(him: BodyState) -> bool:
    return not (him.latched or him.asleep or him.lying or him.sitting or him.kneeling)


@ability
def stop_watching(what: str = "") -> dict:
    """Stop keeping an eye out for what somebody had asked you to tell them: "you can stop watching the door". what: which one they
    mean, in their words ("the door"), when they name one. Else it is all of them."""
    global _at_once
    those, named = _all(), _words(what) - {"in", "on", "at", "for"}
    share = [len(named & _words(f"{w.what} {w.where}")) for w in those]
    if len(those) > 1 and named and not any(share):
        raise AbilityError(f"I am not watching for that, only for this: {'; '.join(w.what for w in those)}")
    over = [w for w, n in zip(those, share, strict=True) if len(those) == 1 or n == max(share)]
    _now(left := [w for w in those if w not in over])
    out = {"no_longer_watching_for": [w.what for w in over]} if over else {"note": "I was not watching for anything"}
    if left:
        him = BodyClient().now()
        _at_once = him is not None and _can_turn(him) and not (him.busy or him.held) and all(_away(w, _view(him)) for w in left)
        out["still_watching_for"] = [w.what + _but(w, him, "at once" if _at_once and w is left[-1] else "as soon as I can") for w in left]
    return out


def _view(him: BodyState | None) -> View:
    """Where he looks now."""
    if him is None:
        raise BodyError("my body does not answer")
    return View(None, him.place[2] + him.head[0], tuple(him.up), him.head[1], him.head[0])


def _off(deg: float) -> float:
    """How far to his left that direction is now."""
    view = _view(BodyClient().now())
    return _wrap(deg - view.heading + view.pan)


def _away(watch: Watch, view: View) -> bool:
    """Does he look elsewhere? What nobody has named, and he has not looked at yet, is where he looks next."""
    return bool(watch.at or watch.where) and not _sees(watch, view)


def _sees(watch: Watch, view: View) -> bool:
    """Is that in his picture, and not only at its edge?"""
    if not watch.at:
        return False
    (x,), (y,), (there,) = pixels(view, *(np.array([deg]) for deg in watch.at))
    return bool(there) and EDGE_PX < x < 640 - EDGE_PX and EDGE_PX < y < 480 - EDGE_PX


def _ahead(view: View) -> tuple[float, float]:
    """The direction in which his head points, also where he lies on his back."""
    (x,), (y,), _ = pixels(LEVEL, np.zeros(1), np.zeros(1))
    left, up = sight(x / 640, y / 480, view)
    return view.heading + left, up


def _face(watch: Watch, others: list[Watch]) -> None:
    """All of him turns to it, or to the middle between it and what else he watches, where one picture can hold that too. Only the
    last few degrees are for his neck, which would not stay far to a side."""
    with things.looking(stays=True) as eyes:
        if watch.at and abs(off := _off(watch.at[0])) > ASIDE_DEG:
            eyes.to(eyes.heading + off)
        if watch.where:
            seen = things._find(eyes, watch.where)
            watch.at = eyes.off(seen) - _off(0.0), seen.up
        beside, high = [0.0], [watch.at[1]]
        for left, up in sorted(((_wrap(w.at[0] - watch.at[0]), w.at[1]) for w in others if w.at), key=lambda at: abs(at[0])):
            if np.ptp([*beside, left]) <= WIDE_DEG and np.ptp([*high, up]) <= HIGH_DEG:
                beside.append(left), high.append(up)
        middle, most = watch.at[0] + (max(beside) + min(beside)) / 2, neck.FAR_DEG - 1
        try:
            if abs(off := _off(middle)) > ASIDE_DEG:
                eyes.to(eyes.heading + off)
            eyes.glance(min(most, max(-most, _off(middle) / neck.GOES)) if eyes.neck_turns else None,
                        min(things.HIGH, max(things.LEVEL, (max(high) + min(high)) / 2 + LEVEL_DEG)))
        except (BodyError, Ended) as e:
            if not _sees(watch, _view(BodyClient().now())):
                raise AbilityError(f"I see {watch.where or 'it'}, but I can't turn to it: {e}") from e
    if not _sees(watch, view := _view(BodyClient().now())):
        watch.at = _ahead(view)  # high up, or right before his feet: as well as his neck allows


@on("felt.set_down")
def _carried(event) -> None:
    """Somebody has put him down, and nothing is any more where it was."""
    for watch in _all():
        watch.at, watch.before = (), b""


@every(0.3)
def look() -> None:
    """At what he was asked to watch. When he has come to look elsewhere and nobody wants anything of him, he turns back to it."""
    him, frame = (BodyClient().now(), Eye("head").latest(max_age=1.0)) if _all() else (None, None)
    if frame is None or him is None or him.busy or frame.meta.get("head_moving"):
        return
    view = _view(him)
    for watch in _all():
        if not (watch.at or watch.where):
            watch.at = _ahead(view)
        sees = _sees(watch, view)
        if watch.again and time.time() > watch.until and time.monotonic() < watch.ends - 60:
            _now([w for w in _all() if w is not watch])  # it was over while he was switched off: whoever did that knows
        elif time.monotonic() > watch.ends:
            _over(watch, sees, f"I have watched for it all the time you gave me, and it did not happen: {watch.what}" if sees else
                  f"the time you gave me is over, and in the end I did not see {watch.where or 'it'} any more: {watch.what}")
        elif sees and happened(watch, frame, view):
            _over(watch)
    if (those := _all()) and (him := BodyClient().now()) and not him.busy:  # a model may have thought about it for a second
        _turn_back(those, him)


def _turn_back(those: list[Watch], him: BodyState) -> None:
    """When he sees nothing of what he watches for: to the newest, and to what goes into one picture with it."""
    global _at_once
    at_once, _at_once = _at_once, False
    if not all(_away(w, _view(him)) for w in those) or not at_once and min(him.idle_s, time.monotonic() - _told) < QUIET_S:
        return
    *others, watch = those
    try:
        if not _can_turn(him):
            raise BodyError("as I am now I can't turn")
        _face(watch, others)
    except (AbilityError, BodyError, Ended) as e:
        if stopped() or not isinstance(e, Ended) and not isinstance(e.__cause__, Ended):  # else somebody wants him first
            _over(watch, False, f"I can't watch for it any longer, I don't get back to {watch.where or 'where I looked'} ({e}): {watch.what}")


def happened(watch: Watch, frame: Frame, view: View) -> bool:
    """Has it? Asks a model only when there is something new to see."""
    now, small = time.monotonic(), cv2.resize(frame.bgr, (80, 60), interpolation=cv2.INTER_AREA).astype(np.int16)
    way = view.heading, view.tilt
    if not watch.before or any(abs(_wrap(a - b)) > MOVED_DEG for a, b in zip(watch.way, way, strict=True)):
        watch.before, watch.way, watch.seen, watch.yes, watch.calm = frame.jpeg(), way, small, 0, now + CALM_S
        return False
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
    global _told
    _told = time.monotonic()
    _now([w for w in _all() if w is not watch])
    if not says:
        try:
            say(watch.then_say or f"You wanted to know when this happens: {watch.what}. Now it has!")
            return
        except (OSError, RuntimeError) as e:
            says = f"it has happened, and nobody could hear it from me ({e}): {watch.what}"
    bus.publish("did", {"ability": "watch_for", "ok": ok, "says" if ok else "why": says}, src="abilities")
