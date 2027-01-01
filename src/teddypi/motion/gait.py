"""Standing and walking as a formula instead of a recording, corrected by the IMU while it runs.

The OEM gaits are fixed loops. `Walk` makes the same kind of steps from a handful of numbers (`Gait`), in any direction
and at any speed, so the core can steer it as it goes:

    walk = Walk(forward=60)               # mm/s, keeps its heading; negative = backward
    walk = Walk(heading=45)               # turns 45 degrees to the left on the spot and stops
    pose = walk.start(state)              # joint name -> degrees (lab frame)
    pose = walk.step(state, dt)           # call every `FRAME_S`
    walk.steer(forward=0, side=20)        # new speeds at any time; heading=... for another direction
    walk.finish()                         # puts the feet together; then `walk.done` is True

Every walk starts and ends in `stand()`. Before the first step he stands still for a moment and feels how he leans.

`state` needs `up` (world up in IMU axes), `gyro` (degrees/s, IMU axes) and `heading` (degrees, + = left, any zero).
Whatever is missing or None is simply not corrected.

Teddy's legs have no yaw joint. He turns while both feet are on the floor: one slides forward, the other back.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace

from .balance import felt
from .body_model import SOLE

FRAME_S = 0.05

# Leg geometry in mm, from the pinned model (measured on the CAD): hip roll axis -> hip pitch -> knee -> ankle pitch ->
# ankle roll axis -> sole. The sole's centre is further out than the ankle and a little ahead of it.
HIP_OUT, HIP_LINK, THIGH, SHANK, FOOT_LINK = 32.8, 46.5, 59.1, 58.06, 46.5
SOLE_OUT, SOLE_BACK, SOLE_DOWN = (SOLE["out"] - SOLE["in"]) / 2, (SOLE["back"] - SOLE["front"]) / 2, 13.5


def leg(side: int, forward: float, out: float, height: float) -> dict[str, float]:
    """Joint angles (degrees) that put the centre of the flat sole `forward` mm ahead of the hip, `out` mm to the
    outside of the body's middle, and `height` mm below the hip roll axis. `side` is +1 for the left leg."""
    x = side * (out - HIP_OUT - SOLE_OUT)  # ankle roll axis, + = left
    down = height - SOLE_DOWN
    length = math.hypot(x, down)
    roll = -math.asin(max(-1.0, min(1.0, x / length)))
    reach, back = length - HIP_LINK - FOOT_LINK, -(forward + SOLE_BACK)
    d2 = reach * reach + back * back
    c = (d2 - THIGH**2 - SHANK**2) / (2 * THIGH * SHANK)
    knee = math.acos(max(-1.0, min(0.9998, c)))  # never fully straight: the knee would flip through
    hip = math.atan2(back, reach) - math.atan2(SHANK * math.sin(knee), THIGH + SHANK * math.cos(knee))
    return {"hip_roll": math.degrees(roll), "hip_pitch": math.degrees(hip), "knee": math.degrees(knee),
            "ankle_pitch": math.degrees(-hip - knee), "ankle_roll": math.degrees(-roll)}


@dataclass(frozen=True)
class Gait:
    """The numbers that make a gait. Lengths in mm, angles in degrees, times in seconds."""

    period: float = 0.75  # left step + right step
    height: float = 200.0  # hip roll axis above the sole while standing
    out: float = 46.0  # sole centre from the middle of the body
    ahead: float = 20.0  # sole centre ahead of the hip
    lean: float = 0.0  # torso, + = forward
    lean_speed: float = 0.0  # more of it per 100 mm/s forward
    sway: float = 11.0  # the body moves this far over the standing foot
    sway_lead: float = 0.0  # how much earlier than the foot it does so, in periods
    rock: float = 0.5  # periods it does so with both feet on the floor, before the first step and after the last
    rises: float = 0.0  # periods he takes after the last one to come up into the stand; 0 = as many as he rocks
    starts: float = 1.0  # steps until he goes as fast as he should
    stops: float = 1.0  # steps in which he slows down; the last one puts his feet side by side
    dwell: float = 1.0  # above 1 the body waits over the standing foot
    lift: float = 12.0  # foot clearance
    swing: float = 0.40  # share of the period a foot is in the air
    push: float = 0.0  # the standing leg is this much longer in the middle of the step
    hip_out: float = 0.0  # hip roll added on the standing side, against sagging
    ankle_out: float = 0.0  # the same at the ankle
    arms: float = 8.0  # arm swing
    arms_out: float = 7.0  # degrees the arms are held further away from the hips than in the stand
    bent: float = 0.0  # degrees he walks bent forward on purpose, like somebody old
    waddle: float = 0.0  # degrees his torso leans over the foot that carries him, like a penguin
    turn_wide: float = 0.0  # feet this much further apart at full turning speed
    side_wide: float = 0.0  # ... and at full side speed
    roll_p: float = 0.0  # body shift (mm) per degree of roll away from upright
    roll_d: float = 0.0  # ... per degree/s
    pitch_p: float = 0.0  # hip (degrees) per degree of pitch
    pitch_d: float = 0.0
    ankle_share: float = 0.5  # what the ankles answer to pitch, per what the hips do
    upright: float = 0.0  # pitch the correction aims for, + = forward
    level: float = 0.0  # pitch he should stand at before the first step; the ankles take off what he is away from it
    level_share: float = 0.0  # ... this share of it (a sloping floor, joint zeros that are off, soft servos)
    level_rate: float = 0.0  # and this share per second of what he is away from `level_at` while he walks
    level_at: float = 0.5  # pitch he has on average in this gait
    side_level: float = 0.0  # mm the body moves over for every degree he leans to one side all the time
    step_p: float = 0.0  # mm the foot in the air lands further ahead per degree he leans forward, against falling
    step_d: float = 0.0  # ... per degree/s
    stride: float = 1.0  # how long his steps are beside those in MOVES, as far as max_forward and max_side let them
    max_forward: float = 90.0  # mm/s
    max_side: float = 40.0
    max_turn: float = 18.0  # degrees/s
    slip: float = 1.0  # speed the body gets per speed the feet are given
    back_slip: float = 1.0
    side_slip: float = 1.0
    turn_slip: float = 0.5
    turn_by: float = 1.0  # his feet slide in the first part of the time that both stand; this share of it
    creep: float = 0.0  # mm/s he drifts forward when stepping on the spot; taken off
    edge: float = 4.0  # degrees his soles tip at most, to hold his direction

    def tuned(self, **changes) -> Gait:
        known = {f.name for f in fields(self)}
        return replace(self, **{k: float(v) for k, v in changes.items() if k in known})

    def mix(self, other: Gait, share: float) -> Gait:
        """The gait `share` (0..1) of the way to `other`."""
        if share <= 0:
            return self
        blend = lambda name: (1 - share) * getattr(self, name) + share * getattr(other, name)  # noqa: E731
        return Gait(**{f.name: blend(f.name) for f in fields(self)})


@dataclass(frozen=True)
class Twists:
    """The numbers of a quick turn (`Pivot`). Lengths in mm, angles in degrees, times in seconds."""

    height: float = 193.1  # hip roll axis above the sole
    out: float = 54.0  # sole centre from the middle of the body, except in the first and the last twist: his feet
    # brush against each other when it is less
    ahead: float = 7.1
    lean: float = -0.11
    most: float = 17.7  # so far does half a twist turn him at most
    first: float = 9.0  # ... and the first one, out of the stand: he sinks into his knees in it, and that tips him back
    grip: float = 0.89  # the share of what his feet do that he is expected to turn; then he goes by what he feels
    first_s: float = 0.31  # the first twist
    twist_s: float = 0.36  # ... one in the middle
    last_s: float = 0.28  # ... and the last
    rise_at: float = 0.21  # so long after that one began he comes up into the stand
    rise_s: float = 0.84  # ... in this time
    calm: float = 8.3  # leaning further ahead or back than this, or about to, he waits before he lifts a foot
    choose: float = 7.0  # tipping this far he steps to that side, ahead or back; else to the other than last time
    shift_s: float = 0.12  # from the end of a twist until the foot comes up
    swing_s: float = 0.39  # it is in the air
    back_s: float = 0.16  # and then until the next twist
    over_at: float = 0.02  # his weight begins to go over to the foot that stands, after the twist
    over_s: float = 0.18  # ... and takes so long
    home_at: float = -0.24  # then back to the middle, after the step
    home_s: float = 0.4
    sway: float = 0.68  # so far over the foot that stands, as a share of `out`
    follow: float = 1.04  # that foot stands ahead or behind: his body goes along with this share of it
    lift: float = 16.4  # foot clearance
    push: float = 1.85  # the standing leg is this much longer in the middle of the step
    hip_out: float = 6.7  # hip roll added on the standing side, against sagging
    ankle_out: float = -0.04  # the same at the ankle
    edge: float = 8.1  # both ankles roll outward by so much in the middle of a twist
    arms: float = -7.7  # arm swing with a foot 40 mm ahead
    arms_out: float = 7.0  # the rest as in `Gait`
    roll_p: float = 0.038
    roll_d: float = 0.029
    pitch_p: float = -0.004
    pitch_d: float = 0.018
    ankle_share: float = 2.66
    upright: float = 0.5
    level: float = 0.7
    level_share: float = 0.55  # no more of what he feels in the stand is true, and all of it at once tipped him back
    level_rate: float = 0.47
    level_at: float = 0.31
    side_level: float = 2.44

    @property
    def round_s(self) -> float:
        return self.shift_s + self.swing_s + self.back_s


# Found by trying some hundred sets of numbers in simulated worlds twice as uncertain as those of lab/worlds.py, with
# the balance sensor he really has, and those of WALK on floors with cables and folds (lab/uneven.py, docs/MOVES.md).
# The ankles do the balancing, forward and back almost only against how fast he tips (pitch_d). When they answer half as
# strongly again he falls as often over cables and more often in a long walk.
# On the real carpet he fell on his back in the first steps, where his cables pull at him. So he sways before he lifts a
# foot (rock) and keeps his weight well forward over his feet (the less `ahead` they are, the further). That is what
# keeps him up on a cable, too. After the last step he takes longer to come up into the stand than he sways (rises): in
# the time of that he tipped over backward, ahead 5 of 282 times and back 12 of 473, with the longer one once of 755.
# Forward, back, sideways and curves: slow steps, and the leg that carries him rolls outward (hip_out, ankle_out). With
# his weight on it, it bends to the inside where no servo feels it, at the hip and beside the ankle, and he sagged
# towards the foot that was up. So he stands on his whole sole. On its inner edge he pivoted with every step, always to
# the same side ...
WALK = Gait(period=1.086, height=178.9, out=49.3, ahead=4.1, lean=1.0, lean_speed=0.0, sway=28.8, sway_lead=0.008,
            rock=0.75, rises=1.25, dwell=1.314, lift=13.8, swing=0.35, push=1.4, hip_out=3.87, ankle_out=1.91,
            arms=16.0, turn_wide=8.5, roll_p=0.097, roll_d=0.009, pitch_p=-0.014, pitch_d=0.02, ankle_share=2.6, upright=0.5,
            max_turn=8.0, slip=0.75, back_slip=0.75, side_slip=0.55, turn_slip=0.28, turn_by=0.45, creep=0.0,
            side_wide=14.0, level=0.7, level_share=1.0, level_rate=0.32, level_at=-0.27, side_level=3.5)
BACK = replace(WALK, ahead=8.0)  # with his weight as far forward as that he tipped over at his first step back
# ... and turning on the spot. A foot that carries him cannot slide on a carpet: it twists in the pile, and as soon as
# the other one comes up, it springs back and turns him the wrong way. So his feet slide past each other right after
# one of them has come down, before his weight moves over to it (turn_by). Then the foot that twists is the one that
# comes up next. And it has to come up: when a left and a right step took 0.7 s, it did so by only 2 to 4 mm, scraped
# over the pile and took him 36 and 29 degrees to the right when he was asked to turn left (2026-12-28). In 1.1 s, and
# with his weight further over the other foot, it is 10 to 20 mm. His weight lies further ahead over his feet than the
# search had put it (`ahead` 11.3): on carpets like his that tipped him over backward while he stepped, twice as often.
SPIN = Gait(period=1.078, height=179.1, out=52.0, ahead=8.0, lean=0.39, lean_speed=5.3, sway=30.1, sway_lead=0.015,
            rock=0.79, dwell=1.66, lift=24.0, swing=0.375, push=1.65, hip_out=1.83, ankle_out=-0.62, arms=8.5,
            turn_wide=9.4, roll_p=0.071, roll_d=0.026, pitch_p=-0.026, pitch_d=0.015, ankle_share=4.2, upright=0.5,
            max_turn=8.75, slip=0.83, back_slip=0.87, side_slip=0.55, turn_slip=0.48, turn_by=0.52, creep=2.1,
            side_wide=3.0, level=0.7, level_share=1.0, level_rate=0.45, level_at=0.38, side_level=2.5)
# ... and the four steps into standing firm, and back (Firm): quicker ones. With those of the turn he falls there.
FIRM = Gait(period=0.7, height=178.9, out=48.4, ahead=11.4, lean=2.2, lean_speed=5.3, sway=19.3, sway_lead=0.025,
            rock=1.26, dwell=1.18, lift=13.2, swing=0.27, push=1.95, hip_out=3.45, ankle_out=1.2, arms=8.5,
            turn_wide=7.5, roll_p=0.076, roll_d=0.029, pitch_p=-0.025, pitch_d=0.002, ankle_share=3.9, upright=0.5,
            max_turn=10.1, slip=0.83, back_slip=0.87, side_slip=0.55, turn_slip=0.384, turn_by=0.42, creep=2.1,
            side_wide=3.0, level=0.7, level_share=1.0, level_rate=0.45, level_at=0.71, side_level=2.6)
# ... and twice as quick as the walk: steps as long, and twice as many. He speeds up over five of them and slows down
# over four, and then he comes up slowly: the faster he is to go, the more often he falls without that. The foot in the
# air saves him, too: the faster he tips forward the further ahead it lands (step_p, step_d).
QUICK = Gait(period=0.506, height=188.7, out=54.5, ahead=9.5, lean=-1.4, lean_speed=2.4, sway=15.7, sway_lead=0.069,
             rock=0.66, rises=1.7, starts=5.0, stops=4.0, dwell=1.9, lift=13.6, swing=0.405, push=2.1, hip_out=6.0,
             ankle_out=0.4, arms=11.2, roll_p=0.136, roll_d=0.042, pitch_p=-0.005, pitch_d=0.03, ankle_share=1.68,
             upright=0.5, level=0.7, level_share=1.0, level_rate=0.4, level_at=1.24, side_level=1.9, step_p=0.75,
             step_d=0.07, max_forward=135.0, slip=0.835, edge=6.0)
# ... and turning quickly, which takes no steps but between two twists of his feet (Pivot).
TWISTS = Twists()
# Both feet flat, his weight over the middle of the soles. His hips are 7 mm further back than in Hiwonder's stand,
# because his joints give way forward under load: like this the moves that begin here forgive 14 mm to either side. The
# stand before was made for the weight in the CAD (body_model.FRONT_MM), with the hips 2.5 cm further forward: from
# there he fell on his face in five of six turns.
STAND = Gait(height=213.0, ahead=12.5, out=50.0, lean=0.0)

STAND_ARMS = {"left_shoulder_pitch": 4.0, "right_shoulder_pitch": 4.0, "left_shoulder_roll": 10.0,
              "right_shoulder_roll": -10.0, "left_elbow": -8.0, "right_elbow": 8.0}
HEADING_GAIN = 5.0  # degrees/s per degree off course, on the spot: slow steps would only twist his feet in the pile
# While he walks he only holds his direction, by the mean of a whole cycle: every step turns him 10 degrees to and fro.
# When he answered every twist at once, his feet slid apart in the middle of walking, and that threw him (2026-12-24,
# 4:20 pm). Ahead and back he does it with the sole of the foot that carries him: tipped a little to one side it pushes
# him on with that edge, past his middle, and that turns him, by about 2.5 degrees/s for every degree. His feet cannot do
# that by sliding past each other: on a carpet like his it does not turn him while he walks, it only slows him down.
EDGE_GAIN, EDGE_SUMS = 0.5, 0.15  # degrees per degree off course, and the same per second
STRAIGHT_GAIN, STRAIGHT_DPS = 0.67, 7.0  # to the side and on the spot his feet slide
STRAIGHT_SLOWS = 0.52  # and he goes this share slower while he steers as much as he may: at full speed it does nothing
HEADING_OK = 4.0  # end a turn on the spot this close: the last step still turns him
# While a left and a right step turn him less than this share of what they should, his feet slide further, up to so many
# times as far, and so much more every second. A carpet that grips well needs that; on others it would only throw him.
ENOUGH, FURTHER, FURTHER_S = 0.75, 2.0, 1.0
STUCK_DEG, STUCK_S = 8.0, 4.0  # or when he has not come this much closer in this time: a slippery floor, a weak battery
WRONG_DEG = 8.0  # or when a foot that scrapes over the carpet has dragged him back by so much, by the mean of a cycle
LEVEL_MAX, SIDE_MAX, SIDE_S, ANKLE_MAX = 7.0, 12.0, 2.0, 36.0  # degrees, mm, seconds, degrees
CATCH_MAX = 60.0  # mm
STILL_DPS, STILL_S, SETTLE_S = 12.0, 0.15, 0.8  # he feels how he leans once he stood still this long; at most 0.8 s
SINK_S, ARMS_OUT = 1.3, 15.0  # when he stands firm: so long he takes to bend his knees, degrees his arms go out
TURN_AGAIN, TURN_TRIES = 7.0, 3  # so many degrees off at the end are worth 3 s of stepping again, and so often
# The quick turn. Once he should have turned this far, what he feels counts as much as what he expected. At the end he
# takes another round when more than so many times half a twist would be left, but no more than this many. And he aims so
# many degrees further: in the last twist he comes up into the stand already, and it turns him less.
TRUST_DEG, ONE_MORE, MORE_ROUNDS, FURTHER_DEG = 10.0, 1.35, 3, 5.0
WAIT_S, TIPS_S = 0.6, 0.14  # he waits so long at most until he does not rock; in this time what he tips shows as a lean
HOLDS_S = 0.2  # at the end of a quick turn he stops balancing only so long before he stands


def _smooth(x: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * min(1.0, max(0.0, x)))


def _clip(x: float, limit: float) -> float:
    return max(-limit, min(limit, x))


class Walk:
    """`heading` (degrees from where he faces at the start, + = left) is held against drift; None: `turn` is a plain
    turning speed. `seconds` ends the walk by itself. A turn on the spot ends when he stands and faces the heading, when
    he does not get on, or after `TURN_TRIES` corrections."""

    def __init__(self, forward: float = 0.0, side: float = 0.0, turn: float | None = None, heading: float | None = None,
                 seconds: float | None = None, gait: Gait | None = None, spin: Gait | None = None) -> None:
        self.walking, self.spinning = gait or WALK, spin or gait or SPIN
        self.want, self.now = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]  # forward and side in mm/s, turn in degrees/s
        self.heading = 0.0 if heading is None and turn is None else heading
        self.seconds = seconds
        self.arms: dict[str, float] = {}  # how he holds them while he walks, degrees, where that is not as in the stand
        self.steer(forward, side, turn)
        self._begin()

    def _begin(self) -> None:
        self.turned: float | None = None  # degrees since the start
        self._last, self._faced = None, []  # his heading before, and `turned` over the last cycle
        self.now, self.time = [0.0, 0.0, 0.0], 0.0
        self.ending = self.done = self._arrived = False
        self._tries, self._rest = TURN_TRIES, 0.0
        self._closest: tuple[float, float] | None = None  # degrees still to turn when he last got on, and when that was
        self._best = math.inf  # degrees still to turn when he was nearest, by the mean of a cycle
        self.further = 1.0  # so many times as far do his feet slide
        self.roll = self.pitch = self.droll = self.dpitch = 0.0
        self.off_level = self.off_side = 0.0  # degrees the ankles have to make up for, mm the body
        self.edge = self._missed = 0.0  # degrees his soles tip, + = he turns to the left; what he was off, summed up
        self.caught = {1: 0.0, -1: 0.0}  # mm each foot stands further ahead, to catch him
        self.placed = {1: [0.0, 0.0], -1: [0.0, 0.0]}  # ... and further ahead and out, in a stance of its own (Firm)
        self.place = {1: [0.0, 0.0], -1: [0.0, 0.0]}  # where the next step of each foot puts it
        self._from: dict[int, list[float] | None] = {1: None, -1: None}  # where a foot in the air comes from
        self.sunk = 0.0  # mm he stands lower
        self.size = 0.0  # 0 standing .. 1 the whole gait
        self._settling, self._still, self._lean, self._side = SETTLE_S, 0.0, 0.0, 0.0
        self._rock()

    def _rock(self) -> None:
        """He shifts his weight from side to side until it swings over the foot that stands first. Without that it is
        still 5 cm beside this foot when the other one comes up: so he fell on his first walk over the real carpet."""
        self.spin = self._spins()  # 0 the walk's numbers .. 1 the ones for turning on the spot
        self.first = self._first()  # the phase of the first step, and later of the last one
        self.phase, self.last, self.size = self.first - self.gait.rock, math.inf, 0.0

    def _first(self) -> float:
        """The phase he begins with. Everything begins with the right foot, but a turn to the left on the spot with the
        left one: so it mirrors a turn to the right. Begun with the outer foot, a turn carries him back."""
        return 0.5 if self._spins() and self._turn() > 0 else 0.0

    def _turn(self) -> float:
        """How fast he wants to turn, degrees/s."""
        if self.heading is None:
            return self.want[2]
        if self._on_the_spot():
            return _clip(HEADING_GAIN * self._off(), self.spinning.max_turn)
        return 0.0 if self.want[0] else _clip(STRAIGHT_GAIN * (self.heading - self._facing()), STRAIGHT_DPS)

    def _on_the_spot(self) -> bool:
        """He turns until he faces `heading`. In everything else he only holds it."""
        return self.heading is not None and self.seconds is None and not (self.want[0] or self.want[1])

    # ---- steering ---------------------------------------------------------------------------------------------------

    def steer(self, forward: float | None = None, side: float | None = None, turn: float | None = None,
              heading: float | None = None) -> None:
        """New speeds (mm/s, degrees/s) from the next frame on; what is left out stays."""
        if turn is not None:
            self.heading = None
        if heading is not None:
            self.heading, self._closest = float(heading), None
        for i, (v, limit) in enumerate(zip((forward, side, turn), self._limits())):
            if v is not None:
                self.want[i] = _clip(float(v), limit)

    def go_on(self, seconds: float) -> None:
        """In the middle of a walk that ends by itself: it ends after so many seconds more, 0 = with the next step."""
        self.seconds += seconds - self.left

    def finish(self) -> None:
        self.ending = True

    def _walked(self) -> bool:
        return self.seconds is not None and self.phase - self.first >= self.seconds / self.gait.period

    def _limits(self) -> tuple[float, float, float]:
        return self.walking.max_forward, self.walking.max_side, self.spinning.max_turn

    @property
    def gait(self) -> Gait:
        """The walk, or the turn on the spot, or something in between."""
        return self.walking.mix(self.spinning, self.spin)

    def _spins(self) -> float:
        if self.heading is not None and not self._on_the_spot():
            return 0.0
        forward, side, turn = (abs(n) / limit for n, limit in zip((*self.want[:2], self._turn()), self._limits()))
        return min(1.0, 2 * turn) * max(0.0, 1 - 3 * (forward + side))

    @property
    def steps(self) -> bool:
        """He lifts his feet. Before and after that he rocks."""
        return self.first <= self.phase < self.last

    @property
    def left(self) -> float:
        """Seconds of steps that he has still before him, of a walk that ends by itself."""
        return self.seconds - max(0.0, self.phase - self.first) * self.gait.period

    # ---- controller -------------------------------------------------------------------------------------------------

    def start(self, state=None) -> dict[str, float]:
        self._begin()
        self._feel(state)
        return self.pose()

    def step(self, state, dt: float) -> dict[str, float]:
        """The pose to be in `dt` seconds from now."""
        self._feel(state)
        if self.turned is not None:
            self._faced = [*self._faced, self.turned][-round(self.gait.period / dt):]
        if self._felt and self._settling > 0 and not self._settled(dt):
            return self.pose()
        self.time += dt
        self._level(dt)
        if self._rest > 0:
            self._rest -= dt
            return self.pose()
        self._course()
        self._edge(dt)
        g, rate = self.gait, 2 * dt / self.gait.period  # full speed after half a step
        if self._faced and self._on_the_spot() and self.phase > self.first + 1 and not self.ending:
            got = math.copysign(1.0, self.now[2]) * (self.turned - self._faced[0])
            grows = FURTHER_S * dt * (1 if got < ENOUGH * abs(self.now[2]) * g.period else -1)
            self.further = min(FURTHER, max(1.0, self.further + grows))
        if self._walked():
            self.ending = True
        stops = max(1, round(g.stops))
        if self.ending and self.last == math.inf:  # one more step to put the feet side by side, or a few to slow down
            self.last = max(self.first, (math.ceil(2 * self.phase + 0.8) + stops - 1) / 2) if self.steps else self.first
        speed = 1.0
        if self.heading is not None and not self._on_the_spot():
            speed -= STRAIGHT_SLOWS * min(1.0, abs(self.want[2]) / STRAIGHT_DPS)
        want = (0.0, 0.0, 0.0)
        if self.steps and not self.ending:
            want = speed * self.want[0] - g.creep, speed * self.want[1], self.want[2]
        change = rate / (stops if self.ending else max(1.0, g.starts))
        self.now = [n + _clip(w - n, m * change) for n, w, m in zip(self.now, want, self._limits())]
        if not self.ending:
            self.spin += _clip(self._spins() - self.spin, rate)
        self.phase += dt / g.period
        self._put(g, dt)
        rises = g.rises or g.rock
        self.size = _clip(1 + min((self.phase - self.first) / max(0.01, g.rock),
                                  (self.last - self.phase) / max(0.01, rises)), 1.0)
        self.done = self.phase >= self.last + rises - 1e-6
        if self.done:
            self.size = 0.0
            if self._arrived and self._tries and abs(self._off()) > TURN_AGAIN:
                self.ending = self.done = self._arrived = False  # stand still for a moment and turn the rest of the way
                self._tries, self._rest, self._closest = self._tries - 1, 0.4, None
                self._rock()
        return self.pose()

    def _put(self, g: Gait, dt: float) -> None:
        """The foot in the air goes to where he would fall, and to its place in a stance. There it stays until its next
        step."""
        ahead, stand = _clip(g.step_p * (self.pitch - g.level_at) + g.step_d * self.dpitch, CATCH_MAX), 1 - g.swing
        for side, shift in ((1, 0.0), (-1, 0.5)):
            q = (self.phase + shift + stand / 2 - 0.25) % 1.0
            if self.steps and q >= stand:
                self.caught[side] += (ahead - self.caught[side]) * dt / max(dt, (1 - q) * g.period)
                self._from[side], way = self._from[side] or self.placed[side], _smooth((q - stand) / g.swing)
                self.placed[side] = [x + way * (w - x) for x, w in zip(self._from[side], self.place[side])]
            elif self._from[side]:
                self.placed[side], self._from[side] = [*self.place[side]], None

    def _settled(self, dt: float) -> bool:
        """He stands still, and the ankles know what they have to take off."""
        self._settling -= dt
        still = abs(self.dpitch) + abs(self.droll) < STILL_DPS
        self._still, self._lean, self._side = (
            (self._still + dt, self._lean + self.pitch * dt, self._side + self.roll * dt) if still else (0.0, 0.0, 0.0))
        if self._still < STILL_S - 1e-6 and self._settling > 0:
            return False
        lean, side = (self._lean / self._still, self._side / self._still) if self._still else (self.pitch, self.roll)
        self.off_level, self._settling = _clip(self.gait.level_share * (lean - self.gait.level), LEVEL_MAX), 0.0
        self.off_side = self._over(side)
        return True

    def _level(self, dt: float) -> None:
        """What he leans away from the usual all the time is taken off by the ankles and by moving over."""
        if self._felt:
            more = self.gait.level_rate * dt * (self.pitch - self.gait.level_at)
            self.off_level = _clip(self.off_level + more, LEVEL_MAX)
            self.off_side += dt / SIDE_S * (self._over(self.roll) - self.off_side)

    def _over(self, roll: float) -> float:
        return _clip(self.gait.side_level * roll, SIDE_MAX)

    def _off(self) -> float:
        """Degrees still to turn."""
        return (self.heading or 0.0) - (self.turned or 0.0)

    def _course(self) -> None:
        if self.heading is None:
            return
        self.want[2] = self._turn() if self.turned is not None else 0.0
        if self.ending or not self._on_the_spot():
            return
        off, mean = abs(self._off()), abs(self.heading - self._facing())
        if self.turned is None or off < HEADING_OK:
            self.ending = self._arrived = True
        elif self._closest is None:
            self._closest, self._best = (off, self.time), mean
        elif off <= self._closest[0] - min(STUCK_DEG, self._closest[0] / 2):
            self._closest = off, self.time
        elif self.time > self._closest[1] + STUCK_S or mean > self._best + WRONG_DEG:
            self.finish()
        self._best = min(self._best, mean)

    def _edge(self, dt: float) -> None:
        """Walking ahead or back he tips his soles, until he faces where he should. Before two steps are through he does not
        know where he faces."""
        if self.heading is None or not self.want[0] or self.phase < self.first + 1:
            self.edge = self._missed = 0.0
            return
        off, most = self.heading - self._facing(), self.gait.edge
        if abs(self.edge) < most or off * self.edge < 0:
            self._missed += off * dt
        self.edge = _clip(EDGE_GAIN * off + EDGE_SUMS * self._missed, most)

    def _facing(self) -> float:
        """`turned` as the mean of a whole cycle: every step turns him to and fro."""
        return sum(self._faced) / len(self._faced) if self._faced else 0.0

    def _feel(self, state) -> None:
        self._felt = (got := felt(state)) is not None
        self.pitch, self.roll, self.dpitch, self.droll = got or (self.walking.upright, 0.0, 0.0, 0.0)
        self.pitch -= self.size * self.walking.bent if got else 0.0
        heading = state.get("heading") if isinstance(state, dict) else getattr(state, "heading", None)
        if heading is not None:
            step = 0.0 if self._last is None else (heading - self._last + 180) % 360 - 180
            self.turned, self._last = (self.turned or 0.0) + step, heading

    def pose(self) -> dict[str, float]:
        g, k, p = self.gait, self.size, self.phase % 1.0
        stance = STAND.mix(g, k)
        height, out_mm, ahead, lean = stance.height - self.sunk, stance.out, stance.ahead, stance.lean
        wave = _clip(g.dwell * math.sin(2 * math.pi * (p + g.sway_lead)), 1.0)  # + = over the left foot
        body = k * (g.sway * wave - self.off_side - _clip(g.roll_p * self.roll + g.roll_d * self.droll, 15.0))
        fix = k * _clip(g.pitch_p * (self.pitch - g.upright) + g.pitch_d * self.dpitch, 12.0)
        lean += k * (g.bent + g.lean_speed * self.now[0] / 100)
        tip = k * g.waddle * wave
        stand, both = 1 - g.swing, max(0.02, 0.5 - g.swing)  # share of the period on the floor; on both feet, twice
        travel = stand * g.period
        forward, turn = self.now[0], _clip(self.now[2], g.max_turn)
        ahead_mm = forward * travel / (g.slip if forward > 0 else g.back_slip)
        side_mm = self.now[1] * travel / g.side_slip
        out_mm += k * (g.turn_wide * abs(turn) / g.max_turn + g.side_wide * abs(self.now[1]) / g.max_side)
        slide = self.further * math.radians(turn * g.period / 2) * out_mm / g.turn_slip
        tips = self.edge if self.want[0] > 0 else -self.edge  # backwards the other edge does it
        pose = {j: deg + k * (self.arms.get(j, deg) - deg) for j, deg in STAND_ARMS.items()}
        swung = 1.0 if 0.25 < p < 0.75 else -1.0  # the arms swing against the legs
        for side, name, shift in ((1, "left", 0.0), (-1, "right", 0.5)):
            q = (p + shift + stand / 2 - 0.25) % 1.0  # 0..stand on the floor, then in the air; left mid stance at 1/4
            if q < stand:
                s, up_mm, press = 0.5 - q / stand, 0.0, math.sin(math.pi * q / stand)
                # slides only while both feet stand
                spin = min(0.0, q / both / g.turn_by - 1) + min(1.0, max(0.0, 1 - (stand - q) / both) / g.turn_by)
            else:
                a = (q - stand) / g.swing
                s, up_mm, press = _smooth(a) - 0.5, g.lift * math.sin(math.pi * a) * self.steps, 0.0
                spin = 1 - 2 * _smooth(a)
                swung = side * (1 - 2 * _smooth(a))
            further, wider = self.placed[side]
            joints = leg(side, ahead + s * ahead_mm + side * spin * slide + k * self.caught[side] + further,
                         out_mm + side * (s * side_mm - body) + wider,
                         height - side * HIP_OUT * math.sin(math.radians(tip)) + k * (g.push * press - up_mm))
            joints["hip_roll"] -= side * k * g.hip_out * press + tip
            joints["ankle_roll"] += k * (side * g.ankle_out - tips) * press
            joints["hip_pitch"] += fix - lean
            joints["ankle_pitch"] += _clip(fix * g.ankle_share + k * self.off_level, ANKLE_MAX)
            pose |= {f"{name}_{j}": v for j, v in joints.items()}
        arm = k * g.arms * swung * (1 if self.want[0] >= 0 else -1)
        pose["left_shoulder_pitch"] -= arm
        pose["right_shoulder_pitch"] += arm
        pose["left_shoulder_roll"] += k * g.arms_out
        pose["right_shoulder_roll"] -= k * g.arms_out
        return pose


class Firm(Walk):
    """He stands so that nobody pushes him over easily: he steps on the spot until one foot is ahead and both are further
    apart, bends his knees, stands like that for `seconds` and steps back into the stand. A step that catches him comes too
    late (docs/MOVES.md)."""

    def __init__(self, seconds: float = 5.0, foot: int = -1, gait: Gait | None = None, apart: float = 80.0,
                 wide: float = 22.0, low: float = 45.0, count: int = 2) -> None:
        self.firm = {side: [side * foot * apart / 2, wide] for side in (1, -1)}  # mm ahead and out; `foot` is the one ahead
        self.low, self.count = low, count  # mm, and left and right steps on the way there and back
        super().__init__(gait=gait or FIRM, seconds=seconds)

    def _begin(self) -> None:
        self.part, self._since, self._share = "out", 0.0, 0.0  # "out", "stand" or "back"; so much of the way his feet are out
        super()._begin()

    def _first(self) -> float:
        """The first step goes ahead, there and back. With one back, when he has just begun to sway, he fell forward."""
        return 0.5 if (self.firm[1][0] > 0) == (self.part == "out") else 0.0

    def _walked(self) -> bool:
        return self.part == "out" and self.phase - self.first >= self.count

    def _on_the_spot(self) -> bool:
        """On the way back he turns to where he faced before: feet that come together like that turn him by 15 degrees."""
        return self.part == "back"

    def _course(self) -> None:
        super()._course()
        if self.part == "back" and any(map(any, self.placed.values())):  # his feet are not together yet
            self.ending = self._arrived = False
            self._closest = None

    def step(self, state, dt: float) -> dict[str, float]:
        if self.part == "stand":
            self._feel(state)
            self._since += dt
            self.sunk = self.low * _smooth(min(self._since, self.seconds - self._since) / SINK_S)
            if self._since >= self.seconds - 1e-6:
                self.part, self.ending = "back", False
                self._rock()
            return self.pose()
        if self.steps:  # so much of the way with every step
            done = min(1.0, (math.floor(self.phase - self.first) + 1) / self.count)
            self._share = done if self.part == "out" else min(self._share, 1 - done)
            self.place = {side: [self._share * x for x in self.firm[side]] for side in (1, -1)}
        pose = super().step(state, dt)
        if self.done and self.part == "out":
            self.done, self.part = False, "stand"
        return pose

    def pose(self) -> dict[str, float]:
        pose, share = super().pose(), abs(self.placed[1][0] / self.firm[1][0])
        for side, name in ((1, "left"), (-1, "right")):  # out of the way of his knees
            pose[f"{name}_shoulder_roll"] += side * share * ARMS_OUT
        return pose


class Pivot(Walk):
    """A quick turn on the spot, out of big twists. While both feet carry the same weight, one slides ahead and the
    other back, and he turns between them, by up to 40 degrees in a third of a second. As soon as one of them carries
    more than two thirds of him, the light one only slides along and he stays where he is. That is why the turn of
    `Walk`, whose feet slide while his weight goes over, takes so many steps. After a twist one long step crosses his
    feet over for the next one: the foot behind goes ahead of the other, or the one ahead goes behind it. Each of these
    carries him by a step, so they come by turns, and he stays on the spot. Only when he tips far he steps to that side.
    The first twist begins with his feet side by side, the last one brings them there."""

    def __init__(self, heading: float, twists: Twists | None = None) -> None:
        self.twists = t = twists or TWISTS
        super().__init__(heading=heading, spin=SPIN.tuned(max_turn=2 * t.most / (t.round_s + t.twist_s)))

    @property
    def gait(self) -> Twists:
        return self.twists

    def _rock(self) -> None:
        """He does not sway before a twist. How many rounds of a step and a twist it takes, and how far apart his feet
        go first."""
        off, t = abs(self.heading) + FURTHER_DEG, self.twists
        self.rounds = max(1, math.ceil((off - t.first + t.most) / (2 * t.most) - 1e-6))
        self.most_rounds, self.grip = self.rounds + MORE_ROUNDS, t.grip
        self.apart = [self._apart(min(t.first, off / (2 * self.rounds)), STAND.out)]  # mm from the middle, after every twist
        self.ways: list[int] = []  # every round: 1 when the foot behind steps ahead, -1 when the one ahead steps back,
        # and that is the first: after the first twist he tips back, on his real carpet too (2026-12-29)
        self.clock = self.waited = 0.0  # seconds without the ones he waited, and how long he waits now

    def steer(self, forward: float | None = None, side: float | None = None, turn: float | None = None,
              heading: float | None = None) -> None:
        """On the way he can still be told to turn further, or less far, but not the other way round: his feet cross over
        for this one. In his last twist it is too late for either."""
        if heading is None:
            return super().steer(forward, side, turn)
        if self.ending:
            return
        way = math.copysign(1.0, self.heading)
        super().steer(heading=way * max(1.0, way * heading))
        n, since = self._round()
        rounds = math.ceil((abs(self.heading) + FURTHER_DEG - way * (self.turned or 0.0)) / (2 * self.twists.most) - 1e-6)
        self.rounds = n + max(1 + (since > self.twists.round_s), rounds)
        self.most_rounds = self.rounds + MORE_ROUNDS

    def _apart(self, half: float, out: float) -> float:
        """How far from the middle his feet have to go to turn him by `half` on the way there."""
        t = self.twists
        return out * math.tan(math.radians(min(ONE_MORE * t.most / t.grip, max(0.0, half) / self.grip)))

    def _begins(self, n: int) -> float:
        """When round n begins: the twist before it is over."""
        return self.twists.first_s + n * (self.twists.round_s + self.twists.twist_s)

    def _round(self) -> tuple[int, float]:
        """The round he is in, and since when; below 0 in the first twist."""
        n = math.floor((self.clock - self.twists.first_s) / (self.twists.round_s + self.twists.twist_s))
        n = min(self.rounds - 1, max(0, n))
        return n, self.clock - self._begins(n)

    @property
    def steps(self) -> bool:
        first, other, *_ = self._feet()
        return first[2] + other[2] > 1e-6

    def finish(self) -> None:
        """He ends with the round he is in, or with the next one when he twists already, and turns no further in it than his
        feet are apart by then."""
        n, since = self._round()
        self.rounds, self.ending = min(self.rounds, n + 1 + (since > self.twists.round_s)), True
        way = math.copysign(1.0, self.heading)
        self.heading = way * min(abs(self.heading), max(1.0, way * (self.turned or 0.0)))

    def step(self, state, dt: float) -> dict[str, float]:
        self._feel(state)
        if self._felt and self._settling > 0 and not self._settled(dt):
            return self.pose()
        self.time += dt
        self._level(dt)
        if self._waits(dt):
            return self.pose()
        self.clock += dt
        self._plan()
        t = self.twists
        self.done = self.clock >= self._begins(self.rounds) - t.twist_s + max(t.last_s, t.rise_at + t.rise_s) - 1e-6
        return self.pose()

    def _tips(self) -> float:
        """How far he leans ahead (+) or back, or is about to."""
        return self.pitch - self.twists.level_at + TIPS_S * self.dpitch

    def _waits(self, dt: float) -> bool:
        """He would lift a foot now, but he rocks: then both stay down until that is over."""
        since = self._round()[1]
        lifts = since < self.twists.shift_s <= since + dt
        rocks = lifts and abs(self._tips()) > self.twists.calm
        self.waited = self.waited + dt if rocks and self.waited < WAIT_S else 0.0
        return self.waited > 0

    def _plan(self) -> None:
        """After a twist he feels which way he leans, and so which foot steps. When it comes up he feels how far he has
        come, and so how far apart his feet have to be for the twist that follows."""
        t, n, (now, since) = self.twists, len(self.apart), self._round()
        self.ending |= now == self.rounds - 1 and since > t.round_s  # he comes up already
        if len(self.ways) < min(n, self.rounds) and self.clock >= self._begins(len(self.ways)):
            tips, last = self._tips(), self.ways[-1] if self.ways else 1
            self.ways.append((1 if tips > 0 else -1) if abs(tips) > t.choose else -last)
        if n > self.rounds or self.clock < self._begins(n - 1) + t.shift_s - FRAME_S:
            return
        got = math.copysign(1.0, self.heading) * (self.turned or 0.0)
        if got < -WRONG_DEG:
            self.finish()
        should = sum((1 if i == 0 else 2) * math.degrees(math.atan(a / (t.out if i else STAND.out)))
                     for i, a in enumerate(self.apart))
        self.grip = min(1.0, max(0.35, (t.grip * TRUST_DEG + max(0.0, got)) / (TRUST_DEG + should)))
        left = abs(self.heading) + FURTHER_DEG - got
        if n == self.rounds < self.most_rounds and not self.ending and left > ONE_MORE * t.most:
            self.rounds += 1
        self.apart.append(self._apart(left / (2 * (self.rounds - n) + 1), t.out))

    def _feet(self):
        """[ahead, out, up, carrying] of the foot on the side he turns to, and of the other one. How far his weight is
        over that other one (-1..1). How much of the turn's stance he has (0..1), how far he is in a twist (0..1)."""
        t, (n, since) = self.twists, self._round()
        if since < 0:  # the first twist
            way = _smooth(self.clock / t.first_s)
            a = way * self.apart[0]
            return [a, STAND.out, 0.0, 0.0], [-a, STAND.out, 0.0, 0.0], 0.0, way, way
        last, ahead = n == self.rounds - 1, self.ways[n] if n < len(self.ways) else 1
        a, b = self.apart[n], (self.apart[n + 1] if n + 1 < len(self.apart) else self.apart[n])
        down = t.shift_s + t.swing_s  # then the foot is on the floor again
        air = min(1.0, max(0.0, 1 + (since - down) / t.swing_s))
        up, went = math.sin(math.pi * air), _smooth(air)
        over, home = _smooth((since - t.over_at) / t.over_s), _smooth((since - down - t.home_at) / t.home_s)
        was, will = STAND.out if n == 0 else t.out, STAND.out if last else t.out
        # From where his body was in the twist: one foot stands on the spot, the other one goes to the other side of it,
        # and his body follows into the new middle between them.
        body = ahead * (a * t.follow * over * (1 - home) + (a + b) * home)
        stands = [ahead * a - body, was + home * (will - was), 0.0, up]
        steps = [ahead * (2 * (a + b) * went - a) - body, was + went * (will - was), up, 0.0]
        first, other = (stands, steps) if ahead > 0 else (steps, stands)
        size, way = 1.0, 0.0
        if (since := since - t.round_s) >= 0:
            way = _smooth(since / (t.last_s if last else t.twist_s))
            turned = way * (b if last else 2 * b)
            first[0], other[0] = first[0] + turned, other[0] - turned
            if last:
                size = 1 - _smooth((since - t.rise_at) / t.rise_s)
        return first, other, -ahead * over * (1 - home), size, way

    def pose(self) -> dict[str, float]:
        t, (first, other, over, k, way) = self.twists, self._feet()
        begins = 1 if self.heading > 0 else -1  # the side that steps first
        height, ahead, lean = ((1 - k) * getattr(STAND, x) + k * getattr(t, x) for x in ("height", "ahead", "lean"))
        rises = self.clock - self._begins(self.rounds) + t.twist_s - t.rise_at  # so long since he began to come up
        holds = k if rises < 0 else _smooth((t.rise_s - rises) / HOLDS_S)  # he balances until he stands
        fix = holds * _clip(t.pitch_p * (self.pitch - t.upright) + t.pitch_d * self.dpitch, 12.0)
        sway = -self.off_side - _clip(t.roll_p * self.roll + t.roll_d * self.droll, 15.0)
        body = k * sway - begins * over * t.sway * t.out  # + = to the left
        edge, pose = t.edge * math.sin(math.pi * way), dict(STAND_ARMS)
        for side, name in ((1, "left"), (-1, "right")):
            at, out, up, press = first if side == begins else other
            joints = leg(side, ahead + at, out - side * body, height + t.push * press - t.lift * up)
            joints["hip_roll"] -= side * t.hip_out * press
            joints["ankle_roll"] += side * (t.ankle_out * press + edge)
            joints["hip_pitch"] += fix - lean
            joints["ankle_pitch"] += _clip(fix * t.ankle_share + k * self.off_level, ANKLE_MAX)
            pose |= {f"{name}_{j}": v for j, v in joints.items()}
        arm = t.arms * first[0] / 40
        pose["left_shoulder_pitch"] += arm
        pose["right_shoulder_pitch"] += arm
        pose["left_shoulder_roll"] += k * t.arms_out
        pose["right_shoulder_roll"] -= k * t.arms_out
        return pose


# The everyday walks and the numbers each of them has. One count is a left and a right step, as in the original moves,
# about 5 cm, or 15 degrees.
MOVES = {
    "walk_forward": lambda count, g=WALK: Walk(forward=50 * g.stride, seconds=count * g.period, gait=g, spin=SPIN),
    "walk_fast": lambda count, g=QUICK: Walk(forward=129 * g.stride, seconds=2 * count * g.period, gait=g),
    "walk_backward": lambda count, g=BACK: Walk(forward=-37 * g.stride, seconds=count * g.period, gait=g, spin=SPIN),
    "step_left": lambda count, g=WALK: Walk(side=21 * g.stride, seconds=count * g.period, gait=g, spin=SPIN),
    "step_right": lambda count, g=WALK: Walk(side=-21 * g.stride, seconds=count * g.period, gait=g, spin=SPIN),
    "step_in_place": lambda count, g=WALK: Walk(seconds=count * g.period, gait=g, spin=SPIN),
    "turn_left": lambda count, g=SPIN: Walk(heading=15 * count, spin=g),
    "turn_right": lambda count, g=SPIN: Walk(heading=-15 * count, spin=g),
    "quick_left": lambda count, g=TWISTS: Pivot(15 * count, g),
    "quick_right": lambda count, g=TWISTS: Pivot(-15 * count, g),
    "brace": lambda count, g=FIRM: Firm(seconds=5.0 * count, gait=g),
}


def made(row: dict, count: int = 1) -> Walk:
    """What a move file with a "gait" makes him do. It may have numbers of its own, for a way to walk that he tries or
    likes better, and say how he holds his arms: {"gait": "walk_forward", "numbers": {"lift": 20}, "arms": {"left_elbow": -60}}."""
    if (name := row["gait"]) not in MOVES:
        raise ValueError(f"no such walk: {name}. I know {', '.join(MOVES)}")
    usual, numbers, arms = MOVES[name].__defaults__[0], row.get("numbers") or {}, row.get("arms") or {}
    if wrong := [k for known, given in ((usual.__annotations__, numbers), (STAND_ARMS, arms)) for k, v in given.items()
                 if k not in known or type(v) not in (int, float)]:
        raise ValueError(f"a walk has no {', '.join(sorted(wrong))}, or that is no number")
    walk = MOVES[name](count, replace(usual, **{k: float(v) for k, v in numbers.items()}))
    if arms and isinstance(walk, Pivot):
        raise ValueError("in a quick turn he needs his arms")
    walk.arms = {joint: float(deg) for joint, deg in arms.items()}
    return walk


def stand() -> dict[str, float]:
    """The pose every walk starts and ends in."""
    return Walk().pose()
