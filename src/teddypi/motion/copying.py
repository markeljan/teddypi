"""He does with his arms what somebody in front of him does with theirs, like a mirror.

    mirror(BodyClient())            # their pose, for some seconds
    mirror(BodyClient(), poses=20)  # and each new one that they take then, a game

He looks up at them, and a model says where in the picture their shoulders, elbows and wrists are, and whether each part of
an arm points towards him, away from him or neither. The rest is reckoned here: from how high he holds his eyes follows in
which direction a spot lies, and how far away they are follows from their shoulders. Seen from so far below, an arm that is
stretched out towards him looks as if it were raised, and only the model's word tells the two apart.

His arms have three joints and theirs have seven. His upper arm and his forearm always lie in one plane, which his shoulder
turns ahead or up, so he comes as close as that lets him (`like`). What he makes of it goes through the simulator and the
gate, like any move that a brain makes up.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from contextlib import suppress

import numpy as np

from teddypi.core.client import BodyClient, BodyError
from teddypi.mind.models import NoModel, ask, ready
from teddypi.motion import gait, neck
from teddypi.motion.around import Ended, Turning, View, _jpeg

LOOKS_UP = 30.0  # degrees, of his head: somebody who stands a step and a half away fills his picture then
LONG = 0.78, 0.65  # their upper arm, and their forearm to the wrist, in widths of their shoulders
POINTS = {"towards him": 70.0, "half towards him": 35.0, "neither": 0.0, "away from him": -35.0}  # degrees
SURE_DEG, SURE_LONG = 25.0, 0.3  # how far off such a word may be, and how far such a length (0.3 = a third)
SEES_THEM = 0.03  # so far apart their shoulders are at least, for one metre of distance
AHEAD, ASIDE, BEND = (-50.0, 165.0), (-30.0, 155.0), (-105.0, 120.0)  # degrees: how far the plane of his arm turns, 0 =
# down and 90 = ahead; how far his upper arm goes outward in it; how far his elbow bends it, + = outward too
UPPER_MM, FORE_MM, THEIR_UPPER = 58.0, 112.0, 0.43  # his, to the tip of his claw; and how much of their arm is upper arm
PLACE = 1.5  # where the hand is counts so much more than how one part of the arm points
QUICKEST, SOONEST_MS = 150.0, 500  # degrees a second for the joint that has the longest way, 240 in the middle of it
LEAN = 1.5  # degrees further ahead from his ankles than in the stand, as in his gestures
OUTWARD_DEG, TRIES = 8.0, 4  # so far he takes an arm aside that would go through his hip, and tries again
HOLD_S, STAYS_S = 3.0, 28.0  # one pose, and in a game as long as he may wait for the next one
SAME_DEG = 12.0  # what is no further from it than this is the same pose
PATIENT_S, TICK_S = 12.0, 0.2  # so long he waits for a new one, and looks so often
LIGHTER, CHANGED, STILL = 14, 0.015, 0.004  # grey levels, and the parts of his picture that are another one now

SPOT = {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2,
        "description": "[y, x]: how far down and how far to the right in the picture, in thousandths of its height and its "
                       "width. Less than 0 or more than 1000 when it must be outside of the picture"}
WAY = {"enum": list(POINTS), "description": "towards the camera, half towards it, neither (in the plane of their chest: to the "
                                            "side, up or down), or away from it, behind them"}
ARM = {"type": "object", "additionalProperties": False,
       "required": ["shoulder", "elbow", "wrist", "upper_arm_points", "forearm_points"],
       "properties": {"shoulder": SPOT, "elbow": SPOT, "wrist": SPOT, "upper_arm_points": WAY, "forearm_points": WAY}}
SEEN = {"type": "object", "additionalProperties": False, "required": ["person", "arm_on_the_left", "arm_on_the_right"],
        "properties": {"person": {"type": "boolean", "description": "somebody faces him, and both shoulders can be seen"},
                       "arm_on_the_left": ARM, "arm_on_the_right": ARM}}
WHERE = """This is what Teddy, a robot 37 cm tall, sees with the camera in his head. He stands on the floor and looks up at a \
person who shows him a pose with their arms, and he wants to do the same with his. Where in the picture are the middle of \
their shoulder joints, their elbows and their wrists? One arm begins at the shoulder that is on the left in the picture, the \
other one at the shoulder on the right. If there are several people, take the one who is nearest.

Seen from so far below, an arm that is stretched out towards the camera looks as if it were raised. Its shape tells the two \
apart: what points at the camera looks short, and thicker the nearer it comes, and the hand is large and hides a part of the \
arm. An arm that is raised to the side or straight up is long and slender, and its hand is small. Look at each upper arm and \
each forearm by itself before you say where it points: behind a bent elbow the forearm goes somewhere else.

If nobody faces him, `person` is false and all numbers are 0."""

Arms = dict[str, tuple[np.ndarray, np.ndarray]]  # his own "left" and "right": where upper arm and forearm shall point


class Nobody(BodyError):
    """He sees nobody who shows him both arms."""


def mirror(body: BodyClient, poses: int = 1, over: Callable[[], bool] = lambda: False) -> int:
    """How many poses of theirs he has taken when he has done so many, they stop or go away, or it is `over`. BodyError: it
    does not work (`Nobody`: there is no one to begin with). Ended: somebody wants something else of him."""
    threading.Thread(target=ready, args=("arms",), daemon=True).start()
    him, now, done = Turning(body), {}, 0
    try:
        while not over():
            try:
                view, arms = look(him)
            except Nobody:
                if not done:
                    raise
                break
            pose = joints(arms)
            if not now or max(abs(pose[j] - now[j]) for j in pose) > SAME_DEG:
                now, done = _take(him, pose, now), done + 1
            body.teddyd.call("stay", seconds=STAYS_S, label="copying")
            if done >= poses:
                time.sleep(HOLD_S)
                break
            if not _they_move(him, _small(view), over):
                break
    except BodyError:
        with suppress(BodyError, Ended):
            him.act("stand")
        raise
    him.act("stand")
    return done


def _take(him: Turning, pose: dict[str, float], now: dict[str, float]) -> dict[str, float]:
    """He takes this pose, or one close to it in which his hands don't go through his hips. The one that he has then."""
    for _ in range(TRIES):
        got = him.body.lab.try_move(move(pose, now), run=True)
        if got["executed"]:
            job = got["body"]["job"]
            him._job, him._since = job["id"], time.monotonic()
            if not got["body"]["ok"]:
                raise Ended(job.get("error") or f"the pose was {job['state']}")
            return pose
        parts = {part for c in got["simulation"]["failed_checks"] if c["check"] == "no self-collision"
                 for pair in c["value"] for part in pair.split(" x ")}
        for side, outward in (("left", 1), ("right", -1)):
            if any(part.startswith(f"{side[0]}_") for part in parts):
                pose = pose | {f"{side}_shoulder_roll": pose[f"{side}_shoulder_roll"] + outward * OUTWARD_DEG}
        if not parts:
            break
    raise BodyError(f"I can't hold my arms like that: {got['simulation']['verdict']}")


def _they_move(him: Turning, before: np.ndarray, over: Callable[[], bool]) -> bool:
    """Waits until they stand there otherwise than in that picture, and hold still. False: they don't."""
    last, end = before, time.monotonic() + PATIENT_S
    while time.monotonic() < end and not over():
        time.sleep(TICK_S)
        if _other(now := _small(him._seen()), last) < STILL and _other(now, before) > CHANGED:
            return True
        last = now
    return False


def _small(view: View) -> np.ndarray:
    import cv2

    return cv2.resize(np.asarray(view.bgr), (80, 60), interpolation=cv2.INTER_AREA).mean(axis=2)


def _other(one: np.ndarray, two: np.ndarray) -> float:
    """How much of the picture is another one, 0 to 1. That all of it got lighter or darker does not count."""
    off = one - two
    return float(np.mean(np.abs(off - np.median(off)) > LIGHTER))


def look(him: Turning) -> tuple[View, Arms]:
    """What he sees when he looks up at them, and what his arms have to do to be like theirs."""
    view = him.glance(tilt=LOOKS_UP)
    if (arms := read(asked(view), view)) is None:
        raise Nobody("I see nobody in front of me who shows me both arms")
    return view, arms


def asked(view: View) -> dict:
    """What a model sees of them (SEEN)."""
    try:
        return ask(WHERE, [_jpeg(view)], SEEN, job="arms", timeout=15)
    except NoModel as e:
        raise BodyError(f"I can't tell what I see right now: {e}") from e


def read(said: dict, view: View) -> Arms | None:
    """Where his arms shall point (ahead, to his left, up) so that he is their mirror image. None: nobody is there."""
    if not said["person"]:
        return None
    turned = neck.attitude(view.up) @ neck.axes(view.pan, view.tilt)
    theirs = {"left": said["arm_on_the_left"], "right": said["arm_on_the_right"]}  # they face him: his left is on the left
    spots = np.array([[arm[part][::-1] for part in ("shoulder", "elbow", "wrist")] for arm in theirs.values()], float)
    rays = neck.Lens.load().rays(np.clip(spots, -80, 1080).reshape(-1, 2) / 1000 * (640, 480)) @ turned.T
    middle = rays[0] + rays[3]
    aside = math.atan2(middle[1], middle[0])
    c, s = math.cos(aside), math.sin(aside)
    rays = (rays @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])).reshape(2, 3, 3)  # "ahead" is where they stand
    if rays[:, 0, 0].min() <= 0 or (apart := rays[0, 0, 1] / rays[0, 0, 0] - rays[1, 0, 1] / rays[1, 0, 0]) < SEES_THEM:
        return None
    arms = {}
    for (side, arm), (shoulder, *others) in zip(theirs.items(), rays):
        at, ways = shoulder / shoulder[0] / apart, []  # in widths of their shoulders
        for ray, long, word in zip(others, LONG, (arm["upper_arm_points"], arm["forearm_points"])):
            there = ray * np.linspace(0.3, 2.0, 700)[:, None] * np.linalg.norm(at)
            far = np.linalg.norm(there - at, axis=1) + 1e-9
            towards = np.degrees(np.arcsin(np.clip((at - there)[:, 0] / far, -1, 1)))
            k = np.argmin(((towards - POINTS[word]) / SURE_DEG) ** 2 + (np.log(far / long) / SURE_LONG) ** 2)
            ways.append((there[k] - at) / far[k] * (-1, 1, 1))  # what points at him, his own points at them
            at = there[k]
        arms[side] = (ways[0], ways[1])
    return arms


def like(upper: np.ndarray, fore: np.ndarray) -> tuple[float, float, float]:
    """AHEAD, ASIDE and BEND of his arm that come closest to an upper arm and a forearm which point there: ahead, outward, up."""
    ends, hand = (AHEAD, ASIDE, BEND), THEIR_UPPER * upper + (1 - THEIR_UPPER) * fore

    def closest(*angles: np.ndarray) -> np.ndarray:
        tries = np.stack(np.meshgrid(*angles, indexing="ij"), -1).reshape(-1, 3)
        a, b = points(*tries.T)
        place = (UPPER_MM * a + FORE_MM * b) / (UPPER_MM + FORE_MM)
        off = ((a - upper) ** 2 + (b - fore) ** 2 + PLACE * (place - hand) ** 2).sum(-1)
        return tries[np.argmin(off + 1e-4 * np.abs(tries[:, 0]))]  # of two alike the one that is closer to a hanging arm

    best, step = closest(*(np.arange(a, b, 9.0) for a, b in ends)), 4.5
    while step > 0.5:
        best = closest(*(np.clip(at + step * np.arange(-2, 3), a, b) for at, (a, b) in zip(best, ends)))
        step /= 2
    return float(best[0]), float(best[1]), float(best[2])


def points(ahead, aside, bend) -> tuple[np.ndarray, np.ndarray]:
    """Where his upper arm and his forearm point with these angles: ahead, outward, up."""
    turned, first, second = np.radians(ahead), np.radians(aside), np.radians(np.add(aside, bend))
    upper, fore = (np.stack([np.sin(turned) * np.cos(a), np.sin(a) * np.ones_like(turned), -np.cos(turned) * np.cos(a)], -1)
                   for a in (first, second))
    return upper, fore


def joints(arms: Arms) -> dict[str, float]:
    """The angles of his arms that are most like it, as a pose of a move has them."""
    pose = {}
    for side, outward in (("left", 1), ("right", -1)):
        ahead, aside, bend = like(*(way * (1, outward, 1) for way in arms[side]))
        pose |= {f"{side}_shoulder_pitch": round(-ahead, 1), f"{side}_shoulder_roll": round(outward * aside, 1),
                 f"{side}_elbow": round(outward * bend, 1)}
    return pose


def move(arms: dict[str, float], now: dict[str, float] = {}) -> dict:
    """He takes this pose, from the stand or from where his arms are `now`, and stays in it."""
    stand = gait.stand()
    begins = stand | now
    far = max(abs(arms[j] - begins[j]) for j in arms)
    ankles = {f"{side}_ankle_pitch": stand[f"{side}_ankle_pitch"] - LEAN for side in ("left", "right")}
    there = {"ms": round(max(SOONEST_MS, 1000 * far / QUICKEST)), "hold_ms": 300, "pose": stand | arms | ankles}
    return {"name": "copied_pose", "description": "the pose of whoever stands in front of him", "keyframes": [there]}
