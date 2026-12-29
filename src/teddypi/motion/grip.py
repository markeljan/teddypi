"""His hands: he picks something up, holds it out, takes it from somebody, puts it down. He feels whether he has it.

    hands = Hands(pick_up)                # stands in front of the thing, it is right before his toes
    pose = hands.start(state)             # joint name -> degrees (lab frame), like gait.Walk
    pose = hands.step(state, dt)          # call every `gait.FRAME_S`
    hands.has, hands.wide                 # whether he holds something now, and how far apart his hands are (mm)
    hands.offers                          # whether he holds it out for somebody
    hands.became, hands.tells()           # what has become of it, and what is new about that in his words, once

He has no grippers. His hands are fixed, and what he holds he holds between his fingertips, pressed together by both
shoulders. Nothing tells him that he touches something, so he watches his joints while his arms close: with nothing in
the way they are where they were told to be, a little late, and with something between his hands both stay behind.
Then he presses a little (`press`), and as long as his shoulders stay behind by that, it is still there.

`state` needs `joints` (joint name -> degrees, as the servos read them) beside what `balance.felt` wants. Without them
he does the same, with empty hands.

What he does is a generator of frames, so it can go on by what he has found out: see `pick_up`. `MOVES` has their names,
for move files ({"hands": "pick_up"}). Both ankles balance (balance.py), because his weight is near his toes when he
reaches out of a squat.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from . import gait
from .balance import Balanced

SIDES = (("left", 1), ("right", -1))
FREE_S = 0.3, 0.55  # so long after his arms begin to close he learns how late they are with nothing in the way. Sooner
# it would not be true: they come from the other side, and servos rub (up to 2.6 degrees in his recordings of 2026-12-24)
LATE = 2  # frames: the joints he reads are where they were told to be so long ago
Frame = tuple[float, dict[str, float]]  # milliseconds until he is in this pose (joint name -> degrees)
STILL_THERE_DEG = 1.2  # as long as his shoulders are behind by this much, something is between his hands
WIDE_MM = 114.0, 5.5  # between his fingertips with his arms straight down, and more for every degree of shoulder roll
TIGHTER_DPS, TIGHTER_MOST = 8.0, 4.0  # else he presses his hands together, and when that finds nothing, it is gone
TOLD = {"nothing": "I felt nothing between my hands, so I have nothing.",
        "offered": "I have it between my hands and am holding it out.",
        "taken": "My hands are empty now. Somebody must have taken it.",
        "put down": "Nobody has taken it, so I have put it on the floor before me.",
        "lost": "It has slipped out of my hands."}


@dataclass(frozen=True)
class Numbers:
    """Degrees and milliseconds. Arms: shoulder pitch (minus = forward and up), roll and elbow (plus = outward, both).
    With the elbow at -15 his forearms are parallel when his hands are 7 cm apart."""

    hip: float = -82.0  # the squat: both soles flat, his weight not too near his toes, and as low as his knees let him
    # before his thighs touch his shins
    knee: float = 144.0
    ankle: float = -72.0
    elbow: float = -15.0
    open_roll: float = 17.0  # 21 cm between his fingertips
    near_roll: float = -7.0  # 8 cm
    closed_roll: float = -16.0  # 3 cm
    past_pitch: float = -32.0  # going down his hands stay behind the thing ...
    open_pitch: float = -66.0  # ... then they go out on both sides of it, to where the middle of something wide is,
    near_pitch: float = -44.0  # come in to where the middle of a can is: it stands right in front of his toes,
    closed_pitch: float = -50.0  # and closed they have to be a little further out again, his thumbs clear of his thighs
    further: float = -10.0  # so much more at the second try: what slips away slips ahead
    lift_pitch: float = -60.0  # close to him while he gets up
    offer_pitch: float = -88.0
    feel: float = 2.0  # both shoulders this much further behind than with nothing in the way: he has it
    feel_s: float = 0.06
    press: float = 2.0
    down_ms: float = 2000.0
    reach_ms: float = 400.0
    close_ms: float = 1400.0
    wait_ms: float = 200.0  # closed as far as they go: only now something thin holds them up
    lift_ms: float = 2200.0
    offer_ms: float = 900.0
    waits_ms: float = 6000.0  # so long he holds out what he has picked up,
    keeps_ms: float = 12000.0  # and what somebody gave him to hold


class Hands(Balanced):
    """`doing(self)` gives the frames (ms, pose) one after the other and may look at `has` before each."""

    def __init__(self, doing: Callable[[Hands], Iterator[Frame]], n: Numbers | None = None) -> None:
        self.doing, self.n = doing, n or Numbers()
        super().__init__([(0, gait.stand()), (100, gait.stand())], "both")

    def start(self, state=None) -> dict[str, float]:
        self.poses, self.ends = [gait.stand()] * 2, [0.0, 0.1]
        self.has, self.arms, self.wide = False, None, None  # arms: how he holds it (pitch, roll, elbow)
        self.became, self._news = "nothing", []  # what has become of the thing (TOLD)
        self._closing, self._free, self._late_s = None, [], 0.0
        self.offers, self._tighter, self._told, self._over = False, 0.0, [], False
        self._frames = self.doing(self)
        return super().start(state)

    def over(self) -> float:
        return self.ends[-1] if self._over else math.inf

    def tells(self) -> str | None:
        return self._news.pop(0) if self._news else None

    def step(self, state, dt: float) -> dict[str, float]:
        self._feel(getattr(state, "joints", None), dt)
        while not self._over and self.time > self.ends[-1] - 1e-6:
            if (frame := next(self._frames, None)) is None:
                self._over = True
                if self.became == "nothing":
                    self._it("nothing")
                self._then(500, gait.stand())  # his ankles stop balancing gently
            else:
                self._then(*frame)
        pose = super().step(state, dt)
        self._told = [*self._told, pose][-LATE:]
        return pose

    def pose(self) -> dict[str, float]:
        pose = super().pose()
        if self.has:
            for side, sign in SIDES:
                pose[f"{side}_shoulder_roll"] -= sign * self._tighter
        return pose

    # ---- frames -----------------------------------------------------------------------------------------------------

    def _then(self, ms: float, pose: dict[str, float]) -> None:
        self.poses.append(pose)
        self.ends.append(self.ends[-1] + ms / 1000)

    def _cut(self, pose: dict[str, float]) -> None:
        """The frame that is running ends here and now."""
        self.poses[-1], self.ends[-1] = pose, self.time

    @property
    def closes(self) -> bool:
        """His hands are coming together, and he feels for something between them."""
        return self._closing is not None

    @property
    def low(self) -> float:
        """How far down he is: 0 standing, 1 in the squat."""
        stand = gait.stand()["left_knee"]
        return (self.poses[-1]["left_knee"] - stand) / (self.n.knee - stand)

    def posed(self, low: float, pitch: float, roll: float, elbow: float | None = None) -> dict[str, float]:
        """`low`: 0 standing, 1 in the squat. The same with both arms."""
        n, stand = self.n, gait.stand()
        squat = dict(zip(("hip_pitch", "knee", "ankle_pitch"), (n.hip, n.knee, n.ankle)))
        pose = {}
        for side, sign in SIDES:
            for joint, deg in squat.items():
                up = stand[f"{side}_{joint}"]
                pose[f"{side}_{joint}"] = up + low * (deg - up)
            for joint in ("hip_roll", "ankle_roll"):
                pose[f"{side}_{joint}"] = stand[f"{side}_{joint}"]
            pose |= {f"{side}_shoulder_pitch": pitch, f"{side}_shoulder_roll": sign * roll,
                     f"{side}_elbow": sign * (n.elbow if elbow is None else elbow)}
        return pose

    def holding(self, low: float, pitch: float | None = None) -> dict[str, float]:
        """The same with what he has between his hands."""
        return self.posed(low, self.arms[0] if pitch is None else pitch, *self.arms[1:])

    def reach(self, pitch: float) -> Iterator[Frame]:
        """Open hands in the squat, on both sides of whatever is there."""
        yield self.n.reach_ms + (1 - self.low) * self.n.lift_ms, self.posed(1, pitch, self.n.open_roll)

    def down(self) -> Iterator[Frame]:
        n = self.n
        yield n.down_ms / 2, self.posed(0.5, 0.6 * n.past_pitch, n.open_roll)
        yield n.down_ms / 2, self.posed(1, n.past_pitch, n.open_roll)

    def rise(self) -> Iterator[Frame]:
        """Out of the squat, or from wherever he is when it has been taken from him."""
        n = self.n
        if self.low > 0.5:
            yield n.reach_ms, self.posed(1, n.past_pitch, n.open_roll)
            yield n.down_ms / 2, self.posed(0.5, 0.6 * n.past_pitch, n.open_roll)
        yield n.down_ms / 2, gait.stand()

    def close(self, low: float, near: float, end: float) -> Iterator[Frame]:
        """His hands come together until he feels something, his arms going to the pitch `near` and on to `end`."""
        n = self.n
        self._closing, self._free, self._late_s, self._tighter = self.time, [], 0.0, 0.0
        per_deg = n.close_ms / (n.open_roll - n.closed_roll)
        for pitch, roll, ms in ((near, n.near_roll, per_deg * (n.open_roll - n.near_roll)),
                                (end, n.closed_roll, per_deg * (n.near_roll - n.closed_roll)),
                                (end, n.closed_roll, n.wait_ms)):
            if not self.has:
                yield ms, self.posed(low, pitch, roll)
        self._closing = None

    def offer(self, ms: float) -> Iterator[Frame]:
        """He holds out what he has, until somebody takes it or nobody has for so long."""
        yield self.n.offer_ms, self.holding(0, self.n.offer_pitch)
        if self.has:
            self.offers = True
            self._it("offered")
            yield ms, self.holding(0, self.n.offer_pitch)
            self.offers = False

    def put_down(self) -> Iterator[Frame]:
        """On the floor in front of his toes, standing as it stood when he took it."""
        n = self.n
        yield n.offer_ms, self.holding(0, n.lift_pitch)
        if self.has:
            yield n.lift_ms, self.holding(1)
        if self.has:
            yield 200, self.holding(1)
        if self.has:
            pitch, roll = self.arms[0], self.arms[1] - self._tighter
            self.has, self._tighter = False, 0.0
            self._it("put down")
            yield 350, self.posed(1, pitch, min(n.open_roll, roll + 12))
            yield 250, self.posed(1, pitch, n.open_roll)

    # ---- what he feels ----------------------------------------------------------------------------------------------

    def _it(self, became: str) -> None:
        self.became = became
        self._news.append(TOLD[became])

    def _feel(self, joints: dict[str, float] | None, dt: float) -> None:
        if len(self._told) < LATE or any((joints or {}).get(f"{side}_shoulder_roll") is None for side, _ in SIDES):
            return
        told = self._told[-LATE]
        behind = [sign * (joints[f"{side}_shoulder_roll"] - told[f"{side}_shoulder_roll"]) for side, sign in SIDES]
        if self._closing is not None:
            self._feel_closing(joints, behind, self.time - self._closing, dt)
        elif self.has:
            if min(behind) < STILL_THERE_DEG:
                self._tighter += TIGHTER_DPS * dt
            if self._tighter > TIGHTER_MOST:
                self._cut(self.pose())
                self._it("taken" if self.offers else "lost")
                self.has, self._tighter, self.offers = False, 0.0, False

    def _feel_closing(self, joints: dict[str, float], behind: list[float], since: float, dt: float) -> None:
        if since < FREE_S[0]:
            return
        if since < FREE_S[1] or not self._free:
            self._free.append(behind)
            return
        usual = [sum(b) / len(b) for b in zip(*self._free)]
        self._late_s = self._late_s + dt if min(b - u for b, u in zip(behind, usual)) > self.n.feel else 0.0
        if self._late_s < self.n.feel_s:
            return
        stopped = sum(sign * joints[f"{side}_shoulder_roll"] for side, sign in SIDES) / 2
        now, roll = self.pose(), stopped - self.n.press
        self.has, self.wide, self._closing = True, WIDE_MM[0] + WIDE_MM[1] * stopped, None
        self.arms = now["left_shoulder_pitch"], roll, now["left_elbow"]
        self._cut(now | {f"{side}_shoulder_roll": sign * roll for side, sign in SIDES})


def pick_up(hands: Hands) -> Iterator[Frame]:
    """What stands right in front of his toes, 6 to 9 cm wide and 9 to 13 cm high. When it slips away he tries once
    more, a little further ahead. He holds it out for somebody to take, and puts it down again if nobody does."""
    n = hands.n
    yield from hands.down()
    for further in (0.0, n.further):
        yield from hands.reach(n.open_pitch + further)
        yield from hands.close(1, n.near_pitch + further, n.closed_pitch + further)
        if hands.has:
            yield 200, hands.holding(1)
            yield n.lift_ms, hands.holding(0, n.lift_pitch)
        if hands.has:
            break
        yield from hands.reach(n.open_pitch + further)
    if hands.has:
        yield from hands.offer(n.waits_ms)
    if hands.has:
        yield from hands.put_down()
    yield from hands.rise()


def take(hands: Hands) -> Iterator[Frame]:
    """What somebody holds between his open hands, in front of his chest. He keeps it until somebody takes it back, and
    puts it on the floor if nobody does."""
    n = hands.n
    yield n.offer_ms, hands.posed(0, n.offer_pitch, n.open_roll)
    for _ in range(3):
        yield n.offer_ms, hands.posed(0, n.offer_pitch, n.open_roll)
        yield from hands.close(0, n.offer_pitch, n.offer_pitch)
        if hands.has:
            break
        yield n.reach_ms, hands.posed(0, n.offer_pitch, n.open_roll)
    if hands.has:
        yield from hands.offer(n.keeps_ms)
    if hands.has:
        yield from hands.put_down()
    yield from hands.rise()


MOVES = {"pick_up": pick_up, "take": take}
