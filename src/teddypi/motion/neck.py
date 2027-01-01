"""Careful head movement: a look is one smooth turn, and the camera checks it.

The head hangs on two PWM servos that report nothing back, and the pan servo can run to its end stop and stay there,
above all after a lot of travel in one direction (owner, 2026-12-22; one servo died that way on 2026-12-09). So:

- a look is one timed turn (he made that himself on 2026-12-28, because small steps stutter): aside and up or down at once,
  where his head has gone before and he will know the place again (`_at_once`), else one axis after the other. Where he feels
  his way, to find out how far his head goes or whether a locked axis is free, it still goes in steps of a few degrees;
- it must not push against what is in its way, most likely the end of the servo, for as long as he looks there. How far the
  head went does not tell: it goes about a tenth less far than the servo is told (`GOES`), and where it turns back the gears
  swallow up to two degrees (tools/neck_lens.py). But a small step back does: a head that hangs free follows, if only by what
  the gears leave of it, and one that is pressed against something does not (`_ease`). He tries that where a turn falls short
  of its goal, and the first time that he looks further to that side than the head has ever gone (`SURE`, and what `neck.json`
  knows). Where something was in its way he goes no further from then on, until he starts anew or somebody sets another limit;
- he starts only while the view holds still: somebody who carries him or stands up in front of him would make every
  step look wrong. In a walk all of him sways, and a picture shows how he stood when it was taken, not when it came. How
  late it comes he finds out himself, by that sway (`dates`). And he compares two from moments when he leaned the same way
  (`_swing`), and waits up to a second for the second one. Near things pass by meanwhile, so then the camera says that the
  head went there, and the servo how far. And while he sways nothing locks his neck or ends its way: the next look will
  find, too, what is wrong with it;
- somebody who sits right before him and talks with their hands says nothing about his head either. So he leaves out of each
  glance what moves there by itself (`holds_still`), and where a step seems to have gone wrong he watches a moment longer for
  that (`_watch`). Where too little else is left, they have to say it: whoever passes by in a wide turn shows that his head
  has gone, and the servo how far (`_says`);
- after every turn the camera says how far the head really went, from how the background moved in the picture
  (`turned`), and the estimate of where the head points follows that measurement, not the command. After a turn so wide that
  the pictures before and after it have nothing in common, the camera finds the place again from the last ones that he kept
  (`views`). Where he has none from there, another view is enough: a head that is stuck would still see the old one;
- his camera sits before the axes of his neck, so it moves, too, by 2 cm in a nod of 30 degrees. The room does not show that,
  but the floor at his feet does: it looked as if his head had gone 1 to 2 degrees less far. So every time he compares two
  pictures he knows where his camera was for both, and that what he sees below the horizon lies on the floor (`Spot`);
- in the dark, where no single point can be made out, it compares the two pictures as a whole (`likeness`). That is asked
  too before he believes that a step went wrong: grain and a dirty lens stay where they are when the head turns;
- a step that goes nowhere is tried once more, but not a small one: turning back, the play in the gears swallows up to
  2 degrees, and then he is near enough. After one that looks like it went the wrong way, much too far or to another place,
  the head goes back to the last good position and shows whether it still follows (`_judge`). If not, if the same happens
  again, or if a whole turn goes nowhere where it always has, that axis is locked until the owner has looked at it and says
  that it is free (`free`; `neck.json` survives a restart). Where he sees too little to know, he does not turn it aside and
  locks nothing. Up and down it counts as done there, as far as it has always gone;
- while his feet turn him to somebody his eyes stay on them (`along`): ten times a second his balance sense says how far he
  has come round, and his head goes back just as far, never further out than he looked when he began. His camera could tell
  nothing meanwhile. So it looks afterwards whether it sees again what it saw before, there where that has to be by then;
- a plain carpet shows too little, too, but further up is the room. So the head turns aside while it is up, and where the floor
  is not enough it looks up for that and goes down again (`_from_above`). When it has turned from something to a plain carpet, a
  head that is stuck would still see what was there. And one that should have gone up or down, and sees the very same bit of
  carpet, goes back and says that it can't tell: that may be dirt on the lens, so it locks nothing;
- the head may turn only so far one way before it has to rest, and it does not stay turned far to one side. Up and down,
  where the servo has never made trouble, it goes without a rest, and in the dark too;
- how far it goes to the side he finds out himself (`reach`), when somebody asks him to. Until then 80 degrees hold. And
  his human may set how far it may go (`RANGE` is the setting "neck sideways", core/settings.py): that holds until he
  tries it anew. Every step is checked then as before.

    neck = Neck(send, eye, pan=False)        # pan=False: the pan servo is out of order and never gets a pulse
    look = neck.aim(pan_deg, tilt_deg)       # blocks; look.ok, look.why, look.turn_body_deg
    neck.reach(1)                            # blocks: how far does it go to the left? Then neck.range is that
    neck.free()                              # blocks: the owner says that a locked neck may move again
    neck.state()                             # commanded and seen angles, range, moving, stuck

`where` finds the head again without any memory of commands: it compares the picture with a reference picture taken
while the head was straight. `from_hand` does it with Teddy's own hand as the landmark.

Angles are degrees as in teddyd: pan + = left, tilt + = up. This module sends nothing itself: teddyd hands it `send`
and `eye`, so its stop latch and its head lock stay in charge.
"""

from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from teddypi.core import overlay
from teddypi.core.files import keep, kept
from teddypi.core.paths import user_dir

CHANNEL = {"tilt": 1, "pan": 2}  # PWM outputs of the controller board
CENTRE_US = {"tilt": 1680, "pan": 1466}  # there his camera looks straight ahead. Made for 1500, his head sits a tooth too low
US_PER_DEG = 2000 / 180
MS_PER_DEG, LEAST_DEG = 15, 27.0  # a look goes so quickly, and a small one takes as long as one of so many degrees
WIDE_DEG = {"pan": 40.0, "tilt": 30.0}  # after a wider turn the two pictures may have nothing in common
VIEWS, NEAR_DEG = 6, 30.0  # so many pictures he keeps, and one from so near can tell where the head is
STEP_DEG, NOD_DEG, STEP_MS, SETTLE_S = 4.0, 6.0, 220, 0.18  # where he feels his way: a step aside, a step up or down
LEVEL_DEG = 0.0  # so high he holds his head to turn it aside when all that he sees is a plain carpet
PLAY_DEG = 3.0  # a step smaller than this may get lost between the gears, so it says nothing about the servo
SURE = {"pan": (-20.0, 20.0), "tilt": (-55.0, 8.0)}  # there it has always gone
# Short of the end; what he finds out goes first (`limits`). Up, his head was free at 35 and pushed against something at 40.
RANGE = {"pan": (-80.0, 80.0), "tilt": (-55.0, 32.0)}
PULSES = 500, 2500  # the servos know no others
FURTHEST_DEG, TRY_DEG, SPARE_DEG = 40.0, 3.0, 4.0  # how far he tries, in such steps; he stays so far from the end
GOES = 0.9  # of what the servo is told the head goes (measured on him on 2026-12-28: 0.89 aside, 0.92 up and down)
WENT, CAME = 0.7, 0.6  # of a step: less, and something may be in the way; of the way back from there: more, and it was not
FREE_DEG, CAME_DEG = 1.2, 1.6  # a step back of SPARE_DEG a free head follows so far; so far back, and it has come off that
NEAR = 0.1  # a look that misses by less than this share of its way has arrived
PICTURE_S, OLD_S = 0.4, 0.1  # wait this long for a fresh picture; one that is older shows no view that holds still now
LATE_S = 0.07  # so old is a picture when it comes (exposure, cable), as far as he knows before he has found it out (`dates`)
LAGS_S = np.arange(0.0, 0.301, 0.01)  # it may be anything of this
TIPS, TIP_DEG, TIP_S = 18, 2.0, 0.28  # by so many pairs of pictures he finds it out, in which he tips so far in such a time
SURE_S, AGAIN_S = 0.01, 60.0  # as exactly as this he wants to know it. Light changes it, so after such a time he looks again
BODY_MOVED_DEG, BODY_TURNED_DEG = 3.0, 10.0  # the body tipped or turned more than this during a step: no verdict on the servo
TELLS_S, SOON_S, LOOSE = 0.1, 0.15, 1.3  # while he turns his head is told so often where to go: where he looks at them so much
# later. It may take so many times as long for that, or it would stop each time
BESIDE_DEG, AHEAD_DEG = 5.0, 8.0  # so far beside them is near enough then; so nearly ahead of him he may look at his way
LEANS_DEG, SLOW_DEG = 20.0, 1.5  # leaning more than that he falls; turning less than that in SOON_S he can look again
ASIDE_DEG = 10.0  # a look so far aside shows whether his neck still follows
SHIFTS_DEG, ELSEWHERE_DEG = 6.0, 8.0  # his feet move him along a little when they turn him, so what he saw may lie so far
# beside where it should; further than the second number away his head has stopped on its way
SWAYS = 0.2  # from such a share of that on he sways
ONE_WAY_DEG, REST_S = 20.0, 1.5  # so far to one side before a rest
FAR_DEG, FAR_HOLD_S = 12.0, 8.0  # don't stay turned further than this for longer than this
ASKED_HOLD_S, EASY_DEG = 60.0, 10.0  # longer where somebody asked him to look, then back to where his neck may stay
BLIND_STEPS = 2  # steps in a row the camera may fail to confirm
STILL_S, STILL_DEG, CALM_S = 0.15, 1.0, 3.0  # a view that turns less meanwhile holds still; he waits so long for it
SWAY_S, NEXT_S = 1.1, 0.08  # in a walk he leans the same way again after so long; so often he looks for it
PROBE_DEG, PROBES = 3.0, 3  # the small step that shows whether the head still follows, and how often to try it
MIN_POINTS, SURELY = 12, 30  # so many that agree tell how the view has turned; so many, also where the whole pictures don't
COMMON = 0.3  # two pictures that have less of what they show in common than this say nothing of a turn
SAME = 0.6  # two pictures that are at least so much alike (`likeness`) show the same, below the second number something else
OTHER = 0.4
LEAD = 0.2  # and so much less alike they have to be for any turn that is not the one
AT_ONCE_DEG = 6.0  # while all of him sways more than this, in a walk, one axis after the other is surer
ENOUGH = 0.4  # two pictures that share so much of what they show can tell how the head has turned
DOUBTS, DOUBTS_S = 2, 600.0  # so many looks in one turn in a row without a yes of his camera: for so long he does without
BETTER = 0.03  # so much more alike they are at least when the head has done what it was told, than when it has not
ROUGH_DEG = 3.0  # by the whole pictures he is no further off than that
FINE_DEG, SHARED_DEG = 0.75, 45.0  # in such steps he compares them, and after a wider turn they share next to nothing
SHARES = 1.0, 0.5, 0.25, 0.12  # of a turn: the first after which two pictures share enough
CONTRAST, OVER_GRAIN = 0.05, 0.15  # what there has to be to see: a share of the brightness, and of its grain
MIDDLE = np.pad(np.ones((40, 60), bool), 10)  # of a picture: the rim of the lens looks the same wherever he looks
LITTLE = 0.15  # ... in so much of the picture at least
LIVELY, GRAIN, FEW = 0.35, 0.3, 0.02  # somebody moves there: more than such a share of what it shows has changed, and than its
# grain explains. In fewer fields of the picture than that it does no harm
STEADY_DEG, WATCH_S = 0.2, 0.2  # he sees that while he himself keeps so still, and for so long he watches for it
FOLLOW_DEG = 12.0  # nobody moves so far along with his head that it seems to hang, or to go elsewhere
RESTLESS = "I can't watch my neck now: somebody moves me, or something moves in front of me"
TOO_LITTLE = "I see too little to watch my neck, so I keep it still"
UNSURE = "the camera can't confirm that the head moves"
STOPPED = "stopped"
CALIBRATION = Path(__file__).resolve().parents[3] / "data" / "camera_calibration.npz"
# metres, from the model: where the axes of his neck cross when he stands (ahead of the middle between his soles, to the left,
# above the floor), and from there to his lens (right, down, ahead as the head looks)
NODS_AT, EYE = (-0.003, 0.0, 0.338), (0.0, -0.013, 0.028)
FAR_M, LOW_M = 2.5, 0.05  # so far away is a wall, more or less, and he never looks at the floor from nearer than that


# ---- what the camera says -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Lens:
    """What of his picture lies in which direction. Directions are the head's: right, down, and ahead where it points. The
    camera does not look quite there, `seat` has its axes. All of it was measured with tools/neck_lens.py."""

    matrix: np.ndarray
    distortion: np.ndarray
    seat: np.ndarray = field(default_factory=lambda: np.eye(3))

    @classmethod
    def load(cls, path: Path = CALIBRATION) -> Lens:
        with np.load(path) as f:
            return cls(f["mtx_array"], f["dist_array"], f["seat_array"])

    def rays(self, points: np.ndarray) -> np.ndarray:
        """Pixels [n, 2] -> unit directions as the head has them (x right, y down, z ahead)."""
        import cv2

        exact = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 40, 1e-9)  # as it comes, the rim is 3 pixels off
        points = np.asarray(points, np.float64).reshape(-1, 1, 2)
        flat = cv2.undistortPoints(points, self.matrix, self.distortion, None, None, None, exact)
        rays = np.c_[flat.reshape(-1, 2), np.ones(len(flat))]
        return rays / np.linalg.norm(rays, axis=1, keepdims=True) @ self.seat.T

    def pixels(self, rays: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The way back: pixels [n, 2], and which of them are in the picture. The same as cv2.projectPoints, which takes five
        times as long, because it always reckons with how they would change, too."""
        (k1, k2, p1, p2, k3, k4, k5, k6), at = self._bends, rays @ self.seat
        x, y = at[:, :2].T / np.where(at[:, 2], at[:, 2], 1.0)
        far, cross = x * x + y * y, 2 * x * y
        bent = (1 + far * (k1 + far * (k2 + far * k3))) / (1 + far * (k4 + far * (k5 + far * k6)))
        flat = np.c_[x * bent + p1 * cross + p2 * (far + 2 * x * x), y * bent + p1 * (far + 2 * y * y) + p2 * cross]
        p = (flat * self.matrix[[0, 1], [0, 1]] + self.matrix[:2, 2]).astype(np.float32)
        return p, self.known(rays) & (p >= 0).all(1) & (p[:, 0] <= 639) & (p[:, 1] <= 479)

    @cached_property
    def _bends(self) -> list[float]:
        return np.pad(self.distortion.ravel(), (0, 8 - self.distortion.size)).tolist()

    def known(self, rays: np.ndarray) -> np.ndarray:
        """Which of these directions the lens is described for: as far out as 49 degrees."""
        return rays @ self.seat[:, 2] > 0.65

    @cached_property
    def grid(self) -> tuple[tuple[np.ndarray, np.ndarray], np.ndarray]:
        """Every second point of a picture that is `small`: which ones, and in which direction they lie."""
        y, x = (i.ravel() for i in np.mgrid[1:120:2, 1:160:2])
        rays = self.rays(np.c_[4 * x + 1.5, 4 * y + 1.5])
        near = self.known(rays)
        return (y[near], x[near]), rays[near]


def axes(pan: float, tilt: float) -> np.ndarray:
    """The head's axes (columns: right, down, forward) in the body frame (x forward, y left, z up)."""
    (sp, cp), (st, ct) = ((math.sin(a), math.cos(a)) for a in (math.radians(pan), math.radians(tilt)))
    return np.array([[sp, st * cp, ct * cp], [-cp, st * sp, ct * sp], [0.0, -ct, st]])


def pan_tilt(camera: np.ndarray) -> tuple[float, float]:
    x, y, z = camera[:, 2]
    return math.degrees(math.atan2(y, x)), math.degrees(math.asin(max(-1.0, min(1.0, z))))


def attitude(up, heading_deg: float = 0.0) -> np.ndarray:
    """The torso's axes (columns forward, left, up) in a level world, from the IMU's up direction and the heading."""
    z = np.array([-up[2], -up[1], -up[0]], float)  # IMU axes: x down, y right, z backward
    z /= np.linalg.norm(z)
    x = np.array([1.0, 0.0, 0.0]) - z[0] * z
    x = x / np.linalg.norm(x) if np.linalg.norm(x) > 1e-3 else np.array([0.0, 0.0, 1.0])
    level = np.stack([x, np.cross(z, x), z])
    c, s = math.cos(math.radians(heading_deg)), math.sin(math.radians(heading_deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ level


@dataclass(frozen=True)
class Spot:
    """Where his camera is when he stands, and how his head holds it. It sits before the axes of his neck, so it does not only
    turn when the head does: looking down from straight ahead it goes back by two centimetres, and the floor before his feet
    is a third of a metre away. Taken for far away that seems to lie two degrees beside where it is."""

    axes: np.ndarray  # the head's axes in the room
    at: np.ndarray  # metres, from the floor between his feet

    @classmethod
    def of(cls, angle: dict[str, float], body: np.ndarray | None) -> Spot:
        head, body = axes(**angle), np.eye(3) if body is None else body
        return cls(body @ head, body @ (NODS_AT + head @ EYE))

    def seen(self, rays: np.ndarray, there: Spot) -> np.ndarray:
        """Directions in the head [n, 3]: in which one the camera has the same from there? What he looks at from above lies on
        the floor, as far as he knows."""
        room = rays @ self.axes.T
        far = np.minimum(FAR_M, max(LOW_M, self.at[2]) / np.maximum(1e-3, -room[:, 2]))
        seen = (room * far[:, None] + self.at - there.at) @ there.axes
        return seen / np.linalg.norm(seen, axis=1, keepdims=True)


Spots = tuple[Spot, Spot]  # where the camera was for the first of two pictures, and where for the second


@dataclass(frozen=True)
class Turn:
    """How the camera turned between two pictures, in its own frame at the first one."""

    rotation: np.ndarray
    points: int  # background points that agree
    spread_deg: float  # how well they agree
    pairs: tuple[np.ndarray, np.ndarray] | None = field(default=None, repr=False)  # where all lay that he has found again

    def applied(self, pan: float, tilt: float, body: np.ndarray | None = None) -> tuple[float, float]:
        """Where the head points now if it pointed at (pan, tilt) in the first picture. `body`: how the torso turned
        in between, as its first axes seen from its second."""
        now = axes(pan, tilt) @ self.rotation
        return pan_tilt(now if body is None else body @ now)

    def nearer(self, spots: Spots) -> Turn:
        """The same turn, with the floor as near as it is."""
        turn = None if self.pairs is None else _agree(*self.pairs, spots)
        return turn if turn and turn.points >= self.points else self


def _fit(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The rotation R with b = R a in the least-squares sense."""
    u, _, vt = np.linalg.svd(b.T @ a)
    return u @ np.diag([1, 1, np.linalg.det(u @ vt)]) @ vt


def _spanned(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Axes for each two of these directions [n, 3]: the middle between them, and what they both are square to."""
    x, z = a + b, np.cross(a, b)
    x, z = (v / np.linalg.norm(v, axis=1, keepdims=True) for v in (x, z))
    return np.stack([x, np.cross(z, x), z], 2)


def _agree(a: np.ndarray, b: np.ndarray, spots: Spots | None = None, tolerance_deg: float = 0.5, rounds: int = 200
           ) -> Turn | None:
    """RANSAC: the turn most points agree on, so people and hands moving in the picture don't count. a, b: in which directions
    each of them lies in the two pictures. spots: as in `turned`."""
    if len(a) < MIN_POINTS:
        return None
    pairs = a, b
    if spots:  # as he would see them in the first one if the camera had only turned and not moved
        here, there = spots
        a = here.seen(a, there) @ there.axes.T @ here.axes
    i, j = np.random.default_rng(0).integers(len(a), size=(2, rounds))  # two of them each time, and all of these at once
    i, j = (k[(a[i] * a[j]).sum(1) <= 0.9995] for k in (i, j))  # nearly the same direction says nothing about roll
    i, j = (k[(b[i] * b[j]).sum(1) < 1 - 1e-9] for k in (i, j))
    if not len(i):
        return None
    turns = _spanned(a[i], a[j]) @ _spanned(b[i], b[j]).transpose(0, 2, 1)
    ok = np.linalg.norm(b - a @ turns, axis=2) < 2 * math.sin(math.radians(tolerance_deg) / 2)
    best = ok[ok.sum(1).argmax()]
    if best.sum() < max(MIN_POINTS, 0.3 * len(a)):
        return None
    r = _fit(a[best], b[best])
    error = np.linalg.norm(b[best] - a[best] @ r.T, axis=1)
    return Turn(r.T, int(best.sum()), float(np.degrees(np.sqrt((error**2).mean()))), pairs)


def _gray(image: np.ndarray) -> np.ndarray:
    import cv2

    return image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def turned(before: np.ndarray, after: np.ndarray, lens: Lens, spots: Spots | None = None,
           still: tuple[np.ndarray | None, np.ndarray | None] = (None, None)) -> Turn | None:
    """How far the camera turned between two pictures taken a moment apart (tracks points, good to about 0.1 degree).
    spots: where it was for the two, within a few degrees; so it finds the points again in two pictures that have only their
    edges in common, and what is near does not mislead it. still: what of each of them counts (`holds_still`). None: too
    dark, too plain, or too different to say."""
    import cv2

    a, b, both = _gray(before), _gray(after), None
    soft, window = cv2.GaussianBlur(a, (0, 0), 1.2).astype(np.float32), (25, 25)
    options = {"winSize": window, "maxLevel": 4}
    if spots:
        (y, x), rays = lens.grid
        both = np.zeros((60, 80), np.uint8)
        both[y // 2, x // 2] = 255 * lens.pixels(spots[0].seen(rays, spots[1]))[1]
        both = cv2.resize(both, a.shape[::-1], interpolation=cv2.INTER_NEAREST)
        options["flags"] = cv2.OPTFLOW_USE_INITIAL_FLOW
    if still[0] is not None:
        both = np.where(_fields(still[0], 8), 255 if both is None else both, 0).astype(np.uint8)
    p = cv2.goodFeaturesToTrack(soft, 400, 0.01, 8, mask=both)
    if p is None:
        return None
    x, y = p.reshape(-1, 2).astype(int).T
    p = p[(cv2.blur(soft * soft, window) - cv2.blur(soft, window) ** 2)[y, x] > grain(a) ** 2]  # a landmark, not grain
    if len(p) < MIN_POINTS:
        return None
    there = lens.pixels(spots[0].seen(lens.rays(p), spots[1]))[0].reshape(-1, 1, 2) if spots else None
    q, there, _ = cv2.calcOpticalFlowPyrLK(a, b, p, there, **options)
    back, here, _ = cv2.calcOpticalFlowPyrLK(b, a, q, p.copy(), **options)
    ok = (there.ravel() == 1) & (here.ravel() == 1) & (np.linalg.norm((p - back).reshape(-1, 2), axis=1) < 1.0)
    if still[1] is not None:
        ok &= _among(q.reshape(-1, 2), still[1])
    return _agree(lens.rays(p[ok]), lens.rays(q[ok]), spots) if ok.sum() >= MIN_POINTS else None


def _among(pixels: np.ndarray, still: np.ndarray) -> np.ndarray:
    """Which of these pixels lie in such a field?"""
    x, y = np.clip(pixels // 8, 0, (79, 59)).astype(int).T
    return still[y, x]


def grain(gray: np.ndarray) -> float:
    """How much the brightness jumps from pixel to pixel for no reason: the deviation of white noise."""
    import cv2

    jumps = np.abs(cv2.Laplacian(gray, cv2.CV_16S)).astype(np.uint16)
    upto = np.cumsum(cv2.calcHist([jumps], [0], None, [1024], [0, 1024]))  # their median, without putting them in order
    return float(np.searchsorted(upto, (jumps.size // 2 - (jumps.size % 2 == 0), jumps.size // 2), "right").mean()) / 3.0


def small(image: np.ndarray) -> np.ndarray:
    """All of a picture at a quarter of its size, without its grain and without what only gets darker towards the rim."""
    import cv2

    little = cv2.resize(_gray(image), (160, 120), interpolation=cv2.INTER_AREA).astype(np.float32)
    return cv2.GaussianBlur(little, (0, 0), 1) - cv2.GaussianBlur(little, (0, 0), 10)


def plain(image: np.ndarray, still: np.ndarray | None = None) -> bool:
    """Too little in it to judge a turn by: a dark room, a wall, a hand over the camera. still: only these fields count."""
    shows = small(gray := _gray(image))
    least, shows = LITTLE * shows.size, shows if still is None else shows[_fields(still, 2)]
    return shows.size < least or float(shows.std()) <= max(0.3, CONTRAST * float(gray.mean()), OVER_GRAIN * grain(gray))


def _fields(still: np.ndarray, size: int) -> np.ndarray:
    """The same for a picture that is so many times as large."""
    return still.repeat(size, 0).repeat(size, 1)


def holds_still(now: np.ndarray, others: Sequence[np.ndarray]) -> np.ndarray | None:
    """Which fields (60 x 80) of what he sees now show the same in these other pictures, all of them from a head that rests?
    None: all but a few. Somebody who talks with their hands right before him says nothing about his head."""
    import cv2

    about = lambda square, wide: cv2.GaussianBlur(square, (0, 0), wide)  # noqa: E731
    here, moved = small(now), np.zeros((120, 160), np.float32)
    for other in others:
        moved = np.maximum(moved, about((here - small(other)) ** 2, 2))
    rough = (GRAIN * grain(_gray(now))) ** 2
    lively = cv2.dilate((moved > rough + LIVELY**2 * about(here**2, 4)).astype(np.uint8), np.ones((7, 7), np.uint8))
    still = lively.reshape(60, 2, 80, 2).max((1, 3)) == 0
    return None if still.mean() > 1 - FEW else still


def shares(lens: Lens, turn: np.ndarray) -> float:
    """So much of the second picture lies in the first one, if the camera turned like this in between."""
    return float(lens.pixels(lens.grid[1] @ turn.T)[1].mean())


def likeness(before: np.ndarray, after: np.ndarray, lens: Lens, ways: Sequence[Spots], every: int = 1,
             still: tuple[np.ndarray | None, np.ndarray | None] = (None, None)) -> np.ndarray:
    """How much the whole second picture looks like the first one, 1 is the same, whatever the light, if they were taken from
    there: a number for each of `ways`. -1: then they would hardly share anything. every: only so many of the points, which
    is quicker and good to 0.05. still: as in `turned`."""
    import cv2

    (a, b), ((y, x), rays), out = (small(before), small(after)), lens.grid, []
    at, rays = (y[::every], x[::every]), rays[::every]
    counts = None if still[1] is None else still[1][at[0] // 2, at[1] // 2]
    for here, there in ways:
        p, ok = lens.pixels(there.seen(rays, here))
        shared = ok.mean()
        if still[0] is not None:
            ok &= _among(p, still[0])
        if counts is not None:
            ok &= counts
        if shared < COMMON or ok.mean() < LITTLE:
            out.append(-1.0)
            continue
        x, y = cv2.remap(a, ((p[ok] - 1.5) / 4)[None], None, cv2.INTER_LINEAR).ravel(), b[at][ok]
        x, y = x - x.mean(), y - y.mean()
        out.append(float(x @ y / max(1e-6, np.linalg.norm(x) * np.linalg.norm(y))))
    return np.array(out)


def matched(reference: np.ndarray, now: np.ndarray, lens: Lens, spots: Spots | None = None,
            still: tuple[np.ndarray | None, np.ndarray | None] = (None, None)) -> Turn | None:
    """The same as `turned` for pictures taken far apart in time or angle: matches landmarks by how they look."""
    import cv2

    orb, masks = cv2.ORB_create(1500), (None if s is None else 255 * _fields(s, 8).astype(np.uint8) for s in still)
    (pa, da), (pb, db) = (orb.detectAndCompute(_gray(i), mask) for i, mask in zip((reference, now), masks))
    if da is None or db is None or min(len(pa), len(pb)) < MIN_POINTS:
        return None
    pairs = [m[0] for m in cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2)
             if len(m) == 2 and m[0].distance < 0.8 * m[1].distance]
    if len(pairs) < MIN_POINTS:
        return None
    a, b = (np.array([k[i].pt for i in ids]) for k, ids in
            ((pa, [m.queryIdx for m in pairs]), (pb, [m.trainIdx for m in pairs])))
    return _agree(lens.rays(a), lens.rays(b), spots, tolerance_deg=1.0, rounds=500)


def moving_spot(still: np.ndarray, moved: np.ndarray, lens: Lens) -> np.ndarray | None:
    """Direction (camera frame) of the one thing that moved between two pictures from a still head: Teddy's own hand
    after a small wiggle. None when nothing, or half the picture, moved."""
    import cv2

    change = cv2.absdiff(cv2.GaussianBlur(_gray(still), (7, 7), 0), cv2.GaussianBlur(_gray(moved), (7, 7), 0))
    _, mask = cv2.threshold(change, 18, 255, cv2.THRESH_BINARY)
    mask = cv2.dilate(cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), np.ones((15, 15), np.uint8))
    n, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    if n < 2:
        return None
    k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    share = stats[k, cv2.CC_STAT_AREA] / mask.size
    return lens.rays(centres[k][None])[0] if 0.002 < share < 0.35 else None


def from_hand(spot: np.ndarray, hand: np.ndarray, eye: Callable[[float, float], np.ndarray]) -> tuple[float, float]:
    """Pan and tilt that put `hand` (body frame, metres, from the joint angles) in the direction `spot` of the camera.
    `eye(pan, tilt)` is where the camera sits, because it moves with the head."""
    pan = tilt = 0.0
    for _ in range(12):
        ray = np.asarray(hand, float) - eye(pan, tilt)
        ray /= np.linalg.norm(ray)
        seen = axes(pan, tilt) @ spot
        pan += math.degrees(math.atan2(ray[1], ray[0]) - math.atan2(seen[1], seen[0]))
        tilt += math.degrees(math.asin(ray[2]) - math.asin(max(-1.0, min(1.0, seen[2]))))
    return pan, tilt


# ---- moving ---------------------------------------------------------------------------------------------------------


def limits(state_file: Path | None = None) -> dict[str, tuple[float, float]]:
    """How far the head goes (degrees, low and high): `RANGE`, or what he found out since somebody set that. Beyond this
    the body turns."""
    state = kept(state_file or user_dir() / "neck.json") or {}
    found = (state.get("range") or {}) if state.get("found_t", 1.0) > overlay.changed_at("motion.neck:RANGE") else {}
    clip = lambda v: max(-90.0, min(90.0, float(v)))  # noqa: E731
    return RANGE | {axis: (clip(low), clip(high)) for axis, (low, high) in found.items() if axis == "pan"}


@dataclass(frozen=True)
class Glance:
    image: np.ndarray
    body: np.ndarray | None  # the torso's `attitude` when it was taken
    others: tuple[Glance, ...] = ()  # what else he has seen while his head was like this

    @cached_property
    def still(self) -> np.ndarray | None:
        """What of it may say something about his head (`holds_still`). None: all of it."""
        same = [other.image for other in self.others if _apart(other, self) <= STEADY_DEG]
        return holds_still(self.image, same) if same else None

    @property
    def all_of_it(self) -> Glance:
        return replace(self, others=()) if self.others else self


Saw = tuple[Glance, dict[str, float]]  # what he saw, and where his head pointed then


def _angle(turn: np.ndarray) -> float:
    return math.degrees(math.acos(min(1.0, max(-1.0, (float(np.trace(turn)) - 1) / 2))))


def _tips(turn: np.ndarray) -> float:
    """So much of a camera's turn, in degrees, goes round its own line of sight: the horizon tips."""
    angle = math.radians(_angle(turn))
    return math.degrees((turn[1, 0] - turn[0, 1]) * (0.5 if angle < 1e-6 else angle / (2 * math.sin(angle))))


def _swing(a: Glance | None, b: Glance | None, step: float = 0.0) -> float:
    """How far has his body tipped or turned between the two, as a share of what he can reckon with? With more than 1 he leans
    another way, and they say nothing about that step of the head."""
    if a is None or b is None or a.body is None or b.body is None:
        return 0.0
    lean = math.degrees(math.acos(min(1.0, float(a.body[2] @ b.body[2]))))
    return max(lean / max(BODY_MOVED_DEG, abs(step) / 4), _angle(b.body.T @ a.body) / BODY_TURNED_DEG)


def _swung(a: Glance, b: Glance) -> np.ndarray | None:
    """How his torso has turned in between: its first axes seen from its second."""
    return None if a.body is None or b.body is None else b.body.T @ a.body


def _spots(a: Glance, at: dict[str, float], b: Glance, to: dict[str, float]) -> Spots:
    """Where his camera was for two glances, if his head pointed `at` there in the first and `to` there in the second."""
    was, now = (None, None) if a.body is None or b.body is None else (a.body, b.body)
    return Spot.of(at, was), Spot.of(at | to, now)


def _points_to(turn: Turn, a: Glance, at: dict[str, float], b: Glance) -> tuple[dict[str, float], int]:
    """Where his head points in the second glance, by what the pictures show, and how many points say so."""
    there = lambda turn: dict(zip(("pan", "tilt"), turn.applied(at["pan"], at["tilt"], _swung(a, b))))  # noqa: E731
    turn = turn.nearer(_spots(a, at, b, there(turn)))
    return there(turn), turn.points


def _apart(a: Glance, b: Glance) -> float:
    """So many degrees his body has turned between the two."""
    return 0.0 if a.body is None or b.body is None else _angle(b.body.T @ a.body)


def _faces(body: np.ndarray) -> float:
    """In which direction he faces, in degrees, when his torso stands like that (`attitude`)."""
    return math.degrees(math.atan2(body[1, 0], body[0, 0]))


def _lively(*glances: Glance | None) -> bool:
    """Does somebody move there?"""
    return any(glance is not None and glance.still is not None for glance in glances)


def _emptier(before: Glance | None, after: Glance | None) -> bool:
    """Is there nothing to see any more, a carpet or a wall, though it is still light? A head that is stuck would still see
    what was there before."""
    if before is None or after is None or plain(before.image) or not plain(after.image):
        return False
    return float(_gray(after.image).mean()) > 0.5 * float(_gray(before.image).mean())


@dataclass(kw_only=True)
class Look:
    """How a look went. `ok` means the head arrived; `seen` that the camera confirmed it."""

    ok: bool = False
    pan: float = 0.0
    tilt: float = 0.0
    seen: bool = False
    why: str = ""
    turn_body_deg: float = 0.0  # what is left for the body to turn (+ = left)
    steps: list[dict] = field(default_factory=list)
    wish: int = 0  # the number under which somebody has asked for it (teddyd/head.py)

    def public(self) -> dict:
        return {k: round(v, 1) if isinstance(v, float) else v for k, v in asdict(self).items()}


def _stuck(got: float, step: float) -> bool:
    """Hardly anything of that step."""
    return abs(got) < 0.3 * abs(step) and abs(step) >= 1.5


def _odd(got: float, step: float) -> bool:
    """No step of a head that follows: hardly any, the wrong way or much too far."""
    return _stuck(got, step) or got * step < 0 and abs(got) > 1.5 or abs(got) > 2 * abs(step) + 2


def _as_told(got: float, step: float) -> bool:
    """What the head does of a step when all is well: `GOES` of it, give or take."""
    return 0.7 <= got / step <= 1.1


class Neck:
    """`send(ms, {channel: pulse})` puts pulses on the wire. `eye()` returns the newest camera frame (`.bgr`, and
    `.mono`, its time.monotonic() capture time) or None. `pan=False` keeps channel 2 silent for good.

    Optional: `body(t)` returns the torso's `attitude` at monotonic time t, so that a push or a wave is not mistaken for
    the head turning; `past(t)` the frames of the last second (`.gray`, `.mono`), but none from before t, so that he need not
    wait to see that his view holds still; `at` is where the servos were last told to go (the board can be asked);
    `state_file` keeps locks across restarts. One thread moves the neck; `state()` may be read from any."""

    def __init__(self, send: Callable[[int, dict[int, int]], None], eye: Callable[[], object | None],
                 pan: bool = False, *, body: Callable[[float], np.ndarray | None] = lambda t: None,
                 past: Callable[[float], Sequence] = lambda t: (), at: tuple[float, float] = (0.0, 0.0),
                 state_file: Path | None = None, lens: Lens | None = None, clock=time.monotonic, sleep=time.sleep) -> None:
        self._send, self._eye, self._past, self._body, self._clock, self._sleep = send, eye, past, body, clock, sleep
        self.lens = lens or Lens.load()
        self.state_file = state_file
        self.command = {"pan": float(at[0]), "tilt": float(at[1])}  # what the servos were told
        self.angle = {axis: GOES * deg for axis, deg in self.command.items()}  # where the head points, as the camera saw it
        self.seen = self.moving = False
        self.holds = {"pan": False, "tilt": False}  # whether the servo had a pulse since this program started
        self.one_way = 0.0  # so far the pan servo has gone one way since it turned back or rested, + = left
        self.pan_rests = -REST_S  # since then the pan servo has not turned
        self.rests = 0.0  # since then neither of them has, as far as the camera can tell
        self._seen_at = 0.0  # when the picture was taken that he has looked at last
        self.far_until: float | None = None
        self.stays = False  # it is turned far because somebody asked him to look there
        self.about: dict[str, float] = {}  # where a nod or a shake began that something else has cut off
        self._unsure: Saw | None = None  # what he saw before his feet turned him, if nobody has checked his head since
        self.reference: np.ndarray | None = None
        self.off = {} if pan else {"pan": "switched off"}
        state = kept(state_file, {}) if state_file else {}
        self.locked: dict[str, str] = state.get("locked", {})
        self.found, self.found_t = state.get("range") or {}, state.get("found_t", 1.0)  # how far it goes, known since when
        self.range: dict[str, tuple[float, float]] = {}
        # So far nothing is in his head's way: he has been there. Degrees that were counted from elsewhere say nothing.
        been = state.get("clear", {}) if state.get("centre_us") == CENTRE_US else {}
        self.clear = {axis: tuple(ends) for axis, ends in (SURE | self.found | been).items()}
        self.least = {"pan": GOES, "tilt": GOES}  # so much of a turn the camera sees at least, when nothing is in the way
        self.views: list[tuple[dict[str, float], dict[str, float], Glance]] = []  # what was told, where it pointed, the picture
        self.doubts: list[float] = []  # when his camera could not confirm a look in one turn, since the last that it could
        self.late = float(state.get("late", LATE_S))  # so many seconds after it was taken a picture comes
        self.tips: list[tuple[float, float, np.ndarray]] = []  # when, so far he saw himself tip, and felt it for all LAGS_S
        self._limit()
        overlay.when_changed("motion.neck:RANGE", self._limit)

    def _limit(self) -> None:
        self.range = limits(self.state_file) if self.state_file else dict(RANGE)

    def state(self) -> dict:
        angles = lambda d: {k: round(v, 1) for k, v in d.items()}  # noqa: E731
        return {"head_deg": angles(self.command), "seen_deg": angles(self.angle) if self.seen else None,
                "range_deg": {k: [round(low), round(high)] for k, (low, high) in self.range.items()},
                "moving": self.moving, "stuck": next(iter(self.locked), None), "locked": self.off | self.locked,
                "late_s": round(self.late, 3)}

    # ---- locks ------------------------------------------------------------------------------------------------------

    def lock(self, axis: str, why: str) -> None:
        self.locked[axis] = why
        self._save()

    def free(self, cancelled: Callable[[], bool] = lambda: False) -> Look:
        """Nobody but the owner takes a lock off, after looking at the servo. Then each axis that was locked goes a step
        beyond the middle, and he looks ahead: what still does not follow is locked again. While the camera sees too little
        to watch that, everything stays as it is."""
        if (now := self._calm(cancelled)) is None or plain(now.image) or cancelled():
            return Look(pan=self.angle["pan"], tilt=self.angle["tilt"], why=STOPPED if cancelled() else TOO_LITTLE)
        was, self.locked = self.locked, {}
        self.one_way, self.clear = 0.0, SURE | {axis: tuple(ends) for axis, ends in self.found.items()}
        self._save()
        for axis in was:
            look = self.aim(**(self.angle | {axis: -math.copysign(STEP_DEG, self.angle[axis])}), cancelled=cancelled,
                            _stepped=True)
            if not look.ok:
                return look
        return self.aim(0.0, 0.0, cancelled=cancelled, _stepped=True)

    def _save(self) -> None:
        if self.state_file:
            keep(self.state_file, {"locked": self.locked, "range": self.found, "found_t": self.found_t, "clear": self.clear,
                                   "centre_us": CENTRE_US, "late": round(self.late, 3),
                                   "t": time.strftime("%Y-%m-%dT%H:%M:%S")})

    # ---- looking ----------------------------------------------------------------------------------------------------

    def aim(self, pan: float, tilt: float, ms: int = 0, cancelled: Callable[[], bool] = lambda: False,
            stays: bool = False, *, _stepped: bool = False) -> Look:
        """Turn the head towards (pan, tilt) in one go, or else one axis at a time, taking at least `ms`. Returns early when
        `cancelled()`. Never raises for a servo that misbehaves. stays: no glance, somebody asked him to look there (`rest`).
        _stepped: in small steps, each one checked."""
        out, asked, was = Look(), {"pan": float(pan), "tilt": float(tilt)}, self.angle["pan"]
        want = {k: min(self.range[k][1], max(self.range[k][0], v)) for k, v in asked.items()}
        far = max(abs(want[k] - self.angle[k]) for k in want)
        step_ms = int(max(STEP_MS, ms * STEP_DEG / max(far, STEP_DEG)))
        blocked = []
        if not _stepped:
            self._remember()
        self.about.clear()
        before, self.moving = self.moving, True
        try:
            if not _stepped:
                self._at_once(want, ms, cancelled, out)
            high = want["tilt"] if _stepped else max(want["tilt"], self.command["tilt"])  # aside it turns while it is up
            for axis, to in (("tilt", high), ("pan", want["pan"]), ("tilt", want["tilt"])):
                if out.why:
                    break
                if why := self._blocked(axis):
                    if abs(want[axis] - self.angle[axis]) > 2 and why not in blocked:
                        blocked.append(why)
                elif not (self._travel(axis, to, step_ms if _stepped else ms, cancelled, out, _stepped)
                          or axis == "pan" and self._from_above(to, ms, cancelled, out)):
                    if axis == "tilt" or out.why in (STOPPED, RESTLESS):
                        break
                    blocked.append(out.why)  # up and down it goes all the same
                    out.why = ""
        finally:
            self.moving = before
        out.pan, out.tilt, out.seen = self.angle["pan"], self.angle["tilt"], self.seen
        out.why = out.why or "; ".join(blocked)
        out.ok = not out.why
        if out.ok and not _stepped:
            self._remember()
        left = asked["pan"] - self.angle["pan"]
        out.turn_body_deg = left if abs(left) > 5 and left * asked["pan"] > 0 else 0.0
        if abs(self.command["pan"]) < FAR_DEG:
            self.far_until = None
        elif stays or self.far_until is None or self.angle["pan"] * was < 0 or self.stays and abs(self.angle["pan"] - was) > 2:
            self.far_until, self.stays = self._clock() + (ASKED_HOLD_S if stays else FAR_HOLD_S), stays
        return out

    def _at_once(self, want: dict[str, float], ms: int, cancelled: Callable[[], bool], out: Look) -> None:
        """Aside and up or down in one turn, as anybody does it, where the head has gone before. That is the whole look if the
        camera then sees that both have arrived. If not, the head goes back, and there one after the other: each of them
        watched as ever, and what is wrong with one of them comes out."""
        start, was = dict(self.command), dict(self.angle)
        steps = {k: want[k] - start[k] for k in want}
        wide = max(steps.values(), key=abs)
        if (min(map(abs, steps.values())) < 1 or not all(self.holds.values()) or any(map(self._blocked, want))
                or not all(self.clear[k][0] - 0.5 <= want[k] <= self.clear[k][1] + 0.5 for k in want)
                or len(self.doubts) >= DOUBTS and self._clock() < self.doubts[-1] + DOUBTS_S
                or self._sways(AT_ONCE_DEG) or self._sees_nothing() or cancelled()):
            return
        if self._calm(cancelled, wide) is None:
            out.why = "" if cancelled() else RESTLESS
            return
        self._breathe(steps["pan"])
        self._remember()
        to = {k: was[k] + self.least[k] * steps[k] for k in want}  # there it points then, if neither of them hangs
        stands = Glance(np.empty(0), self._body(self._clock()))  # what he saw before his feet turned him does not help
        known = [(at, view) for _, at, view in reversed(self.views)
                 if shares(self.lens, axes(**at).T @ axes(**to)) >= ENOUGH and _swing(view, stands, wide) <= 1]
        if not known or cancelled():
            return
        self._pulses(want, ms := math.ceil(max(ms, MS_PER_DEG * max(abs(wide), LEAST_DEG))))
        self.angle, self.seen, found = dict(to), False, None
        self._sleep(ms / 1000 + SETTLE_S)
        after, until, tries = self._glance(self._clock()), self._clock() + SWAY_S, 3
        while tries and not found and not cancelled() and after is not None:
            if min(_swing(view, after, wide) for _, view in known) <= 1 or self._clock() >= until:
                found, tries = next((got for at, view in known for every in (False, True)
                                     if (got := self._there(view, after, at, was, to, every))), None), tries - 1
            if not found:  # while he waves he may lean another way than before, and somebody right before him may move
                after = self._watch(after)
        if found and not cancelled():
            self.angle, self.seen, self.doubts = {k: 0.0 if abs(want[k]) < 1 else found[k] for k in want}, True, []
            out.steps += [{"axis": k, "asked": round(steps[k], 1), "got": round(found[k] - was[k], 1)} for k in want]
            return
        out.steps += [{"axis": k, "asked": round(steps[k], 1), "got": None, "note": "both"} for k in want]
        if not cancelled():
            self.doubts = [*self.doubts[1 - DOUBTS:], self._clock()]
            self._pulses(start, ms)
            self.angle = was
            self._sleep(ms / 1000 + SETTLE_S)
        if cancelled():
            self.angle = {k: GOES * v for k, v in self.command.items()}  # where it was held

    def _there(self, a: Glance, b: Glance, at: dict[str, float], was: dict[str, float], to: dict[str, float],
               every: bool = False) -> dict[str, float] | None:
        """The head pointed `at` there in the first glance. Is it `to` there in the second one, and not where it would be if
        one of its servos, or both, had stayed where it `was`? Then where exactly. every: as in `_between`."""
        if every:
            if not _lively(a, b):
                return None
            a, b = a.all_of_it, b.all_of_it
        way, sways = {k: abs(to[k] - was[k]) for k in to}, self._sways() or _swing(a, b) > SWAYS
        if _swing(a, b, max(way.values())) > 1:
            return None
        turn = turned(a.image, b.image, self.lens, _spots(a, at, b, to), (a.still, b.still))
        here, points = _points_to(turn, a, at, b) if turn else (to, 0)
        ends = here, was, *(to | {k: was[k]} for k in to if way[k])
        like, *others = self._alike(a, at, b, ends)
        if not turn:
            sure = like >= max(OTHER if sways else SAME, max(others) + LEAD)
        else:  # only a few points may look like others
            sure = like >= max(LEAD, max(others) + BETTER) or points >= SURELY and max(others) < OTHER
        more = {k: max(SPARE_DEG, way[k] / 4) for k in way}
        less = more if sways else {k: max(PLAY_DEG, NEAR * way[k]) for k in way}
        off = {k: math.copysign(1, to[k] - was[k]) * (here[k] - to[k]) for k in to}
        return (to if sways or every else here) if sure and all(-less[k] <= off[k] <= more[k] for k in to) else None

    def _from_above(self, pan: float, ms: int, cancelled: Callable[[], bool], out: Look) -> bool:
        """He looks at the floor, and there was too little on it to watch his neck by. So up first, where he sees the room."""
        if out.why != TOO_LITTLE or self.command["tilt"] >= LEVEL_DEG or self._blocked("tilt"):
            return False
        out.why = ""
        return (self._travel("tilt", LEVEL_DEG, ms, cancelled, out, False)
                and self._travel("pan", pan, ms, cancelled, out, False))

    def dip(self, tilt: float, cancelled: Callable[[], bool] = lambda: False) -> Look:
        """Up or down in the middle of a walk. All of him sways then, so no picture could tell what the head does: it goes only
        where it has always gone, and the next look, when he stands again, shows whether it went."""
        out, (least, most) = Look(why=self._blocked("tilt") or ""), self.range["tilt"]
        to, (low, high) = min(most, max(least, float(tilt))), self.clear["tilt"]
        if not out.why and not low <= to <= high:
            out.why = RESTLESS
        if not out.why and abs(step := to - self.command["tilt"]) >= 1:
            self.moving = True
            self.about.pop("tilt", None)
            try:
                self._pulse("tilt", to, ms := math.ceil(MS_PER_DEG * max(abs(step), LEAST_DEG)))
                self._sleep(ms / 1000 + SETTLE_S)
            finally:
                self.moving = False
            self.holds["tilt"], self.seen = True, False
            self.angle["tilt"] = GOES * self.command["tilt"]  # where it was held when somebody overruled this
            out.why = STOPPED if cancelled() else ""
        out.pan, out.tilt, out.seen, out.ok = self.angle["pan"], self.angle["tilt"], self.seen, not out.why
        return out

    def along(self, them: float | None, tilt: float | None = None, then: float | None = None,
              turns: Callable[[], bool | None] = lambda: False, cancelled: Callable[[], bool] = lambda: False) -> Look:
        """While his feet turn him to somebody his eyes stay on them, as anybody's do: as far as he comes round his head goes
        back. So it begins when he does, and when his turn is broken off he still looks at them. them: in which direction
        they are, in the degrees of his heading (`attitude`); None: nobody is there, and he looks ahead meanwhile. tilt: so
        high he looks at them, None: as he does now. then: in the end he looks straight ahead and so high, down at his way,
        as soon as they are nearly there and his camera has seen that his head has come along; None: still at them, as far as
        his feet leave them aside. turns: does he still turn? False: he has got round. None: that was broken off."""
        before, out = self._here(), Look(why=self._blocked("pan") or "")
        if not out.why and (before is None or before.body is None or plain(before.image)):
            out.why = TOO_LITTLE
        if not out.why:
            self.about.clear()
            # whom he looks at may move: they are still the best mark he has, his feet turn him much further than they go
            saw = self._unsure if self._unsure and not self.seen else (before.all_of_it, dict(self.angle))
            start, seen, self.moving = dict(self.command), self.seen, True
            try:
                try:
                    round_, again, then = self._goes_along(saw, them, tilt, then, turns, cancelled)
                finally:  # also when somebody overrules it on the way
                    self.angle, self.seen = {k: GOES * deg for k, deg in self.command.items()}, False
                steps = {k: self.command[k] - start[k] for k in start if abs(self.command[k] - start[k]) >= 1}
                self.holds |= dict.fromkeys(steps, True)
                out.steps = [{"axis": k, "asked": round(step, 1), "got": None, "note": "along"} for k, step in steps.items()]
                looks: list[tuple[float, float]] = []
                if cancelled() or not round_:
                    out.why = STOPPED if cancelled() else "my turn was broken off"
                elif saw[0].image is before.image and max(map(abs, steps.values()), default=0) < PLAY_DEG:  # nothing to do
                    self.seen, looks = seen, [] if then is None else [(0.0, then)]
                else:
                    looks = self._is_sure(saw, again, None if them is None else start["pan"], then, cancelled)
                for to in looks:
                    if cancelled() or out.why:
                        break
                    look = self.aim(*to, cancelled=cancelled)
                    out.steps, out.why, self.moving = out.steps + look.steps, look.why, True
                if looks and out.why and not cancelled():  # his camera can't say, but he need not look past them
                    self._looks(dict(zip(("pan", "tilt"), looks[-1])))
                    self._sleep(max(0.0, self.rests - self._clock()))
                if cancelled() and not self.seen:
                    out.why = STOPPED
            finally:
                self.moving = False
                self._unsure = saw if cancelled() and not self.seen else None  # he turns on, and looks when he has got round
            self.far_until, self.stays = self._clock() + FAR_HOLD_S if abs(self.command["pan"]) >= FAR_DEG else None, False
        out.pan, out.tilt, out.seen, out.ok = self.angle["pan"], self.angle["tilt"], self.seen, not out.why
        return out

    def _goes_along(self, saw: Saw, them: float | None, tilt: float | None, then: float | None,
                    turns: Callable[[], bool | None], cancelled: Callable[[], bool]
                    ) -> tuple[bool, Saw | None, float | None]:
        """`along`, until he has got round. Has he? What he saw when his camera could say that his head has come along, and
        how high he looks in the end (`then`), None where they are still too far aside for that."""
        start, rested, again, tries = self.command["pan"], self._rested(-self.command["pan"]), None, 2
        if them is None:
            self._sleep(max(0.0, rested - self._clock()))
        self._looks({"pan": 0.0 if them is None else None, "tilt": tilt})

        def aside(ago: float) -> float | None:
            """So far to his left they were a moment ago. None: nobody is there, or nobody can say, or he falls."""
            if them is None or (now := self._body(self._clock() - ago)) is None \
                    or now[2, 2] < math.cos(math.radians(LEANS_DEG)):
                return None
            return (them - _faces(now) + 180) % 360 - 180

        while (on := turns()) and not cancelled():
            left, lately, before = aside(0.0), aside(SOON_S / 3), aside(SOON_S)
            if None not in (left, lately, before):
                calm = abs(left - before) < SLOW_DEG and self._clock() >= self.rests
                if calm and tries and not again and abs(left) <= AHEAD_DEG:
                    again, tries = self._again(saw, cancelled, 1), tries - 1
                    if again and then is not None:
                        self._looks({"pan": 0.0, "tilt": then})
                        them = None  # from now on he looks at his way
                elif self._clock() >= rested:
                    told, goes = self.command["pan"], (left + 3 * (left - lately)) / GOES
                    to = min(goes + BESIDE_DEG / GOES, max(goes - BESIDE_DEG / GOES, told))
                    step = min(max(0.0, start), max(min(0.0, start), to)) - told  # never further out than he looked at first
                    if abs(step) >= 0.5:
                        most, ms = 1000 * TELLS_S / MS_PER_DEG, 1000 * TELLS_S * LOOSE
                        self._pulse("pan", told + min(most, max(-most, step)), round(ms))
                        self.angle["pan"] = GOES * self.command["pan"]
            self._sleep(TELLS_S)
        if on is not None and not cancelled() and (left := aside(0.0)) is not None:
            to, then = left / GOES, then if abs(left) <= 2 * AHEAD_DEG else None
            # from further aside he would not look down in a walk, and a little beside them is near enough
            most = max(EASY_DEG - 0.5, min(abs(start), abs(to) - BESIDE_DEG))
            self._looks({"pan": min(most, max(-most, to)) if then is None else 0.0})
        return on is not None, again, then

    def _looks(self, to: dict[str, float | None]) -> None:
        """There, as quickly as he looks anywhere, and nobody checks it. None leaves an axis alone."""
        to = {axis: min(self.range[axis][1], max(self.range[axis][0], deg)) for axis, deg in to.items()
              if deg is not None and not self._blocked(axis)}
        if (far := max((abs(deg - self.command[axis]) for axis, deg in to.items()), default=0)) >= 1:
            self._pulses(to, math.ceil(MS_PER_DEG * max(far, LEAST_DEG)))
            self.angle |= {axis: GOES * self.command[axis] for axis in to}

    def _is_sure(self, saw: Saw, again: Saw | None, start: float | None, then: float | None,
                 cancelled: Callable[[], bool]) -> list[tuple[float, float]]:
        """He has got round. Has his head come along? Where his camera can't say that, a look a little aside and back does:
        each of them is checked as ever, and what is wrong with his neck comes out. Then down at his way, if he is to.
        start: so far aside his head was at first, None: for nobody. Returns these looks."""
        self._sleep(max(0.0, self.rests - self._clock()))
        if again is not None and then is None:
            self.seen = True
            return []
        self.seen, (pan, high) = self._again(again or saw, cancelled) is not None, (self.command[k] for k in ("pan", "tilt"))
        if again is not None:  # he looks down at his way already
            return [] if self.seen else [(pan, again[1]["tilt"] / GOES), (pan, then)]
        aside = [] if self.seen or start is None else [(pan + math.copysign(ASIDE_DEG, start or pan), high), (pan, high)]
        return aside + ([] if then is None else [(0.0, then)])

    def _again(self, saw: Saw, cancelled: Callable[[], bool], tries: int = 2) -> Saw | None:
        """His feet have turned him since he saw that, and his head has gone elsewhere. Does he see it again, there where it
        has to be by now? Then what he sees now."""
        to, fresh = dict(self.angle), self._clock()
        while tries and not cancelled() and (now := self._glance(fresh)) is not None:
            if now.body is not None and self._came_along(*saw, now, to):
                return now, to
            fresh, tries = self._clock() + 0.03, tries - 1
        return None

    def _came_along(self, a: Glance, at: dict[str, float], b: Glance, to: dict[str, float]) -> bool:
        """The head pointed `at` there in the first glance. Is it `to` there in the second one, and not anywhere on the way,
        where one of its servos may have stopped? Of a plain wall he can't tell that, nor which way a servo has gone that
        hardly had to move beside the other one."""
        ends, least = [], max(PLAY_DEG, max(abs(at[axis] - to[axis]) for axis in to) / 3)
        for axis, other, sides in (("pan", "tilt", (-1.5, 0.0, 1.5)), ("tilt", "pan", (-4.0, -2.0, 0.0, 2.0, 4.0))):
            if abs(way := at[axis] - to[axis]) >= least:
                back = np.arange(-SHIFTS_DEG, abs(way) + SHIFTS_DEG + 1, 2.0) * math.copysign(1, way)
                ends += [{axis: to[axis] + k, other: to[other] + side} for k in back for side in sides]

        def points(near: dict[str, float]) -> bool | None:
            if (turn := turned(a.image, b.image, self.lens, _spots(a, at, b, near))) is None:
                return None
            here, _ = _points_to(turn, a, at, b)
            return max(abs(here[k] - to[k]) for k in to) <= SHIFTS_DEG and self._alike(a, at, b, [here])[0] >= LEAD

        if (sure := points(to)) is None and ends:
            off, alike = np.array([max(abs(end[k] - to[k]) for k in to) for end in ends]), self._alike(a, at, b, ends, 4)
            there = np.where(off <= SHIFTS_DEG, alike, -1.0)
            if (sure := points(ends[int(there.argmax())])) is None:
                best, rest = there.max(), alike[off > ELSEWHERE_DEG].max(initial=-1.0)
                sure = best >= max(SAME, rest + LEAD / 2) or best >= max(OTHER, rest + LEAD)
        return bool(sure)

    def reach(self, side: int, cancelled: Callable[[], bool] = lambda: False) -> Look:
        """How far does the head go to that side (1 left, -1 right)? On in small steps from where it has always gone, to
        `FURTHEST_DEG` at most, or as far as somebody lets him. Where the camera sees less of a step than it should,
        something was in the way: back at once, and from now on he stays `SPARE_DEG` short of it. Anything else that looks
        wrong ends it, and he knows no more than before. Then he looks ahead again. In what it returns `pan` is how far he
        may go from now on."""
        known, tilt = self.range["pan"], self.angle["tilt"]
        most = max(FURTHEST_DEG, abs(known[side > 0]))
        out = self.aim(side * min(abs(known[side > 0]), SURE["pan"][1]), tilt, cancelled=cancelled, _stepped=True)
        if not out.ok:
            return out
        step, far = side * TRY_DEG, None
        self.range["pan"], self.moving = (-most, most), True
        try:
            while far is None and not out.why:
                good = self.command["pan"]
                if abs(self.angle["pan"] + step) > most:
                    far = self.angle["pan"]  # nothing in the way yet, but this is enough
                elif (now := self._calm(cancelled)) is None or plain(now.image) or cancelled():
                    out.why = STOPPED if cancelled() else "I see too little to try how far my neck goes"
                else:
                    self._breathe(step)
                    got, note = self._step("pan", step, STEP_MS)
                    out.steps.append({"axis": "pan", "asked": step, "got": None if got is None else round(got, 1)}
                                     | ({"note": note} if note else {}))
                    if note not in ("", "stuck"):
                        out.why = f"the camera could not follow the head ({note})"
                        if note == "runaway":
                            self.lock("pan", f"ran away at {self.angle['pan']:+.0f} degrees, trying how far it goes")
                        break
                    self.angle["pan"] += got
                    if got * side < WENT * TRY_DEG:
                        far, self.command["pan"] = self.angle["pan"] - side * SPARE_DEG, good
                        back, _ = self._step("pan", -step, STEP_MS)
                        self.angle["pan"] += -step if back is None else back
        finally:
            low, high = known if far is None else (known[0], max(0.0, far)) if side > 0 else (min(0.0, far), known[1])
            self.range["pan"], self.moving = (low, high), False
        if far is not None:
            self.clear["pan"] = low, high
            self.found, self.found_t = {"pan": (low, high)}, time.time()
            self._save()
        ahead = self.aim(0.0, tilt, cancelled=cancelled, _stepped=True)
        out.pan, out.why, out.turn_body_deg = self.range["pan"][side > 0], out.why or ahead.why, 0.0
        out.ok = not out.why
        return out

    def easier(self) -> float | None:
        """Where the head has to go back to by now, because it has been turned far for too long. None: it may stay."""
        if self.far_until is None or self._clock() < self.far_until:
            return None
        to = math.copysign(EASY_DEG, self.command["pan"]) if self.stays else 0.0
        return None if abs(to - self.command["pan"]) < 1 else to

    def rest(self, cancelled: Callable[[], bool] = lambda: False) -> Look | None:
        """Call this now and then: brings the head back when it is time (`easier`)."""
        pan = self.easier()
        return None if pan is None else self.aim(pan, self.angle["tilt"], cancelled=cancelled)

    def swing(self, axis: str = "tilt", times: int = 2, deg: float = 7.0, ms: int = 260,
              cancelled: Callable[[], bool] = lambda: False) -> Look:
        """A nod (tilt) or a head shake (pan): small swings back and forth that end where they began, checked there. Where it
        cuts off another one, they end where that one began."""
        out = Look(pan=self.angle["pan"], tilt=self.angle["tilt"], why=self._blocked(axis) or "")
        if out.why:
            return out
        again, before = bool(self.about), self._glance(self._clock() - 0.2)
        start = self.about.setdefault(axis, self.command[axis])
        size = min(abs(deg), 10.0)
        self.moving = True
        try:
            for k in range(2 * max(1, min(4, times))):
                if cancelled():
                    out.why = STOPPED
                    break
                self._pulse(axis, start + (-size if k % 2 == 0 else size * 0.6), ms)
                self._sleep(ms / 1000)
            for one, deg in self.about.items():
                if not self._blocked(one):
                    self._pulse(one, deg, ms)
            self._sleep(ms / 1000 + SETTLE_S)
        finally:
            self.moving = False
        self.about.clear()
        if axis == "pan":
            self.one_way = 0.0
        _, went = self._between(before, self._glance(self._clock()))
        out.seen = went is not None and max(map(abs, went.values())) < STEP_DEG  # more than that is not the nod
        if out.seen:  # again: he is back where he was before the one that was cut off, and there his angles are from
            self.angle, self.seen = self.angle if again else {k: self.angle[k] + went[k] for k in went}, True
        out.pan, out.tilt, out.ok = self.angle["pan"], self.angle["tilt"], not out.why
        return out

    def _blocked(self, axis: str) -> str | None:
        why = self.off.get(axis) or self.locked.get(axis)
        return why and f"{axis} is locked: {why}"

    def _pulse(self, axis: str, deg: float, ms: int) -> None:
        self._pulses({axis: deg}, ms)

    def _pulses(self, to: dict[str, float], ms: int) -> None:
        for axis, deg in to.items():
            self.command[axis] = min(self.range[axis][1] + 5, max(self.range[axis][0] - 5, deg))
        until = self._clock() + ms / 1000
        if "pan" in to:
            self.pan_rests = until
        self.rests = until + SETTLE_S
        pulses = {axis: round(CENTRE_US[axis] + self.command[axis] * US_PER_DEG) for axis in to}
        self._send(int(ms), {CHANNEL[axis]: min(PULSES[1], max(PULSES[0], pulse)) for axis, pulse in pulses.items()})

    def _picture(self, after: float) -> np.ndarray | None:
        """The newest picture, waiting a moment if it was taken before `after`."""
        end = self._clock() + PICTURE_S
        while True:
            frame = self._eye()
            if frame is not None and frame.mono >= after:
                self._seen_at = frame.mono
                return frame.bgr
            if self._clock() >= end:
                return None
            self._sleep(0.01)

    def _glance(self, after: float) -> Glance | None:
        image = self._picture(after)
        return None if image is None else self._from(image, self._seen_at)

    def _here(self) -> Glance | None:
        """What he sees now, and what he has seen in the last second while his head was like this. So he knows what of it
        moves by itself."""
        now, t = self._glance(self._clock() - 0.2), self._seen_at
        return now and replace(now, others=tuple(
            self._from(p.gray, p.mono) for p in self._past(self.rests)[::3] if p.mono < t - STILL_S / 2))

    def _watch(self, now: Glance) -> Glance:
        """Another glance with his head like this. A moment later, as long as somebody may move there."""
        at_once = self._sways(STEADY_DEG, WATCH_S) or now.others and not _lively(now)
        later = self._glance(self._clock() + (0.03 if at_once else WATCH_S))
        return now if later is None else replace(later, others=(*now.others, replace(now, others=())))

    def _from(self, image: np.ndarray, t: float) -> Glance:
        """That picture, which came at `t`, and how his body stood when it was taken."""
        return Glance(image, self._body(t - self.late))

    def dates(self, cancelled: Callable[[], bool] = lambda: False) -> None:
        """When was a picture taken? Call this now and then while nothing is asked of the head. While all of him sways, in a
        walk or a dance, his camera sees the horizon tip, and he feels it: so much earlier as its pictures come late. (Near
        things that pass by seem to go to and fro as well, but they don't tip.)"""
        known = len(self.tips) >= TIPS and self.tips[0][0] > self._clock() - AGAIN_S
        if known or not self._sways(TIP_DEG):
            return
        past, head, new = self._past(max([self.rests, *(t for t, *_ in self.tips)])), axes(**self.angle), False
        while past and not cancelled():
            first, past = past[0], [p for p in past if p.mono >= past[0].mono + TIP_S]
            if not past or self._body(first.mono - LAGS_S[-1]) is None:
                break
            ends = first.mono, past[0].mono
            felt = np.array([_tips((self._body(ends[0] - late) @ head).T @ self._body(ends[1] - late) @ head)
                             for late in LAGS_S])
            spots = tuple(Spot.of(self.angle, self._body(t - self.late)) for t in ends)
            if np.ptp(felt) >= TIP_DEG and (turn := turned(first.gray, past[0].gray, self.lens, spots)):
                self.tips, new = [*self.tips[1 - TIPS:], (ends[1], _tips(turn.rotation), felt)], True
        if new and len(self.tips) >= TIPS // 2 and (late := self._lateness()) is not None:
            self.late = late
            self._save()

    def _lateness(self) -> float | None:
        """For which of LAGS_S does he see best what he has felt? None: that is not clear yet."""
        saw, felt = np.array([t[1] for t in self.tips]), np.array([t[2] for t in self.tips])
        like = saw @ felt / np.sqrt((saw @ saw) * (felt**2).sum(0) + 1e-9)
        if not 0 < (k := int(like.argmax())) < len(LAGS_S) - 1:
            return None
        part = float(LAGS_S[1])
        share, quick = saw @ felt[:, k] / (felt[:, k] @ felt[:, k]), (felt[:, k + 1] - felt[:, k - 1]) / (2 * part)
        off = saw - share * felt[:, k]
        if math.sqrt(off @ off / (len(saw) - 2) / max(1e-9, quick @ quick)) > SURE_S * share:
            return None
        before, best, after = like[k - 1:k + 2]
        return float(LAGS_S[k]) + part / 2 * (before - after) / (before - 2 * best + after)

    def _sees_nothing(self) -> bool:
        return (now := self._glance(self._clock() - 0.2)) is None or plain(now.image)

    def _remember(self) -> None:
        """Keeps what he sees with his head like this: after a wide turn the camera finds the place again (`_measure`)."""
        now, told = self._here(), dict(self.command)
        if now is not None and not plain(now.image):
            others = [v for v in self.views if max(abs(v[0][k] - told[k]) for k in told) > SPARE_DEG]
            self.views = [*others[1 - VIEWS:], (told, dict(self.angle), replace(now, image=_gray(now.image)))]

    def _measure(self, before: Glance | None, after: Glance | None, axis: str, step: float, every: bool = False
                 ) -> tuple[str, dict[str, float] | None]:
        """`_between` for a whole turn, and if that can't say, from a picture that he took near there before."""
        why, went = self._between(before, after, axis, step, every=every)
        if why and after is not None:
            for told, at, view in reversed(self.views):
                beside = {k: self.command[k] - told[k] for k in told}  # so far from there he should be now
                if max(map(abs, beside.values())) <= NEAR_DEG and _swing(view, after) <= 1:
                    along = abs(beside[axis]) >= PLAY_DEG and all(abs(v) < 1 for k, v in beside.items() if k != axis)
                    if off := self._between(view, after, *(axis, beside[axis]) if along else (), at=at, every=every)[1]:
                        return "", {k: at[k] + off[k] - self.angle[k] for k in off}
                    why = "lost" if why == "elsewhere" else why  # it has looked different there
        return why, went

    def _between(self, a: Glance | None, b: Glance | None, axis: str = "", step: float = 0.0,
                 at: dict[str, float] | None = None, every: bool = False) -> tuple[str, dict[str, float] | None]:
        """What the head did on the body between two glances: "" and the degrees of each axis. Or why nobody can say:
        "blind" (no picture, too dark, too plain, or he was pushed) or "elsewhere" (another view). axis, step: what it was
        told to do; without them it should have rested. at: where it pointed in the first one. every: also what moves there
        by itself counts."""
        at = at or self.angle
        if a is None or b is None:
            return "blind", None
        if every:
            a, b = a.all_of_it, b.all_of_it
        if _swing(a, b, step) > 1:
            return "blind", None  # he was pushed, or he is walking: no verdict on the servo
        still, went, to = (a.still, b.still), None, at | ({axis: at[axis] + self.least[axis] * step} if axis else {})
        if not (turn := turned(a.image, b.image, self.lens, None, still)) and (
                turn := matched(a.image, b.image, self.lens, _spots(a, at, b, to), still)):
            turn = turned(a.image, b.image, self.lens, _spots(a, at, b, _points_to(turn, a, at, b)[0]), still) or turn
        if turn:
            there, _ = _points_to(turn, a, at, b)
            went = {k: there[k] - at[k] for k in at}
            if not axis:
                return "", went
            said, *others = self._alike(a, at, b, [there] + [
                {axis: at[axis] + share * self.least[axis] * step} for share in SHARES])
            other = next((like for like in others if like != -1), -1)  # had he turned as he was told, or as far as one can say
            if others[0] >= max(SAME, said + BETTER):
                went = None  # a few points that look like others: all the rest of the picture has turned as it should
            elif not _odd(went[axis], step):
                return "", went
            elif other > said - BETTER:
                return "blind", None  # along an edge points slide, and it would look the same if he had turned
            elif _stuck(went[axis], step) and abs(went[axis]) > STILL_DEG:
                return "", went  # a little is not nothing: neither grain nor dirt on the lens moves
        why, whole = self._overall(a, b, axis, step, at)
        if why and went and (not _stuck(went[axis], step) or whole and _stuck(whole[axis], step)):
            return "", went
        if axis and not why:  # that is good to two degrees, but now he knows where to look for the same points
            there = {k: v + whole[k] for k, v in at.items()}
            if turn := turned(a.image, b.image, self.lens, _spots(a, at, b, there), still):
                there, _ = _points_to(turn, a, at, b)
                finer = {k: there[k] - at[k] for k in at}
                whole = finer if max(abs(finer[k] - whole[k]) for k in whole) <= ROUGH_DEG else whole
        if axis and why and not went and (there := self._there(a, b, at, at, to)):  # only their edges may be in both pictures
            return "", {k: there[k] - at[k] for k in at}
        return why, None if why else whole

    def _overall(self, a: Glance, b: Glance, axis: str, step: float, at: dict[str, float]
                 ) -> tuple[str, dict[str, float] | None]:
        """The same from the whole pictures: which turn makes them most alike, from one step the wrong way to two and a half
        the right way? Where little in the picture tells them apart, along a wall, say, that is a guess ("blind"). On a plain
        carpet grain, or dirt on the lens, may be most of what he sees. That stays where it is, so there he only believes that
        his head has gone as it was told. Or he sees the "same" as before, and nothing of what he should see then."""
        bare = plain(a.image, a.still) or plain(b.image, b.still)
        if bare and not axis:
            return "blind", None
        if axis:  # on a carpet they are no longer alike one degree beside the right one
            part, ends = min(FINE_DEG, abs(step) / 4), np.clip(sorted((-step, 2.5 * step)), -SHARED_DEG, SHARED_DEG)
            told = self.least[axis] * step
            goes = np.union1d(part * np.arange(math.ceil(ends[0] / part), math.floor(ends[1] / part) + 1), [step, told])
        ways = [{axis: float(deg)} for deg in goes] if axis else [{}] + [{k: d} for k in at for d in (-PROBE_DEG, PROBE_DEG)]
        ends = [{k: at[k] + deg for k, deg in way.items()} for way in ways]
        like = self._alike(a, at, b, ends, 4)  # roughly first, because they are many
        close = np.flatnonzero(like >= like.max() - LEAD / 2)
        like[close] = self._alike(a, at, b, [ends[i] for i in close])
        best = int(like.argmax())
        alike = like >= like[best] - BETTER
        if axis and alike[as_told := int(abs(goes - told).argmin())] and np.ptp(goes[alike]) > ROUGH_DEG:
            best = as_told  # along a wall many angles look alike, and nothing speaks against the one he was told
        if like[best] < SAME or bare and not _as_told(goes[best], step):
            if bare and axis == "tilt" and like[abs(goes - told) <= max(PLAY_DEG, NEAR * abs(told))].max() < OTHER:
                middle = tuple(MIDDLE if still is None else MIDDLE & still for still in (a.still, b.still))
                if likeness(a.image, b.image, self.lens, [_spots(a, at, b, at)], 1, middle)[0] >= SAME + LEAD:
                    return "same", None
            return "elsewhere" if like[best] < OTHER and not bare and not _lively(a, b) else "blind", None
        if not axis:
            return ("", {"pan": 0.0, "tilt": 0.0}) if best == 0 else ("blind", None)
        if like[ways.index({axis: step})] == -1 and ways[best] != {axis: 0.0}:
            return "blind", None  # where it should be now they share too little to say, so what else looks alike proves nothing
        sure = like[best] - like[abs(goes - goes[best]) > min(abs(step), SHARED_DEG) / 2].max() >= LEAD
        if not sure and not bare and _as_told(goes[best], step):
            sure = like[best] >= like[ways.index({axis: 0.0})] + BETTER  # a head that hangs must not explain it as well
        beside = self._alike(a, at, b, [{axis: at[axis] + goes[best] + side * part / 2} for side in (-1, 1)])
        bend = beside.sum() - 2 * like[best]  # the top lies between them
        off = part / 4 * (beside[0] - beside[1]) / bend if beside.min() > -1 and bend < 0 else 0.0
        return "" if sure else "blind", {"pan": 0.0, "tilt": 0.0, axis: float(goes[best] + np.clip(off, -part / 2, part / 2))}

    def _alike(self, a: Glance, at: dict[str, float], b: Glance, ends: Sequence[dict[str, float]], every: int = 1
               ) -> np.ndarray:
        """`likeness` of the two if the head pointed `at` there in the first one, for each of these ends of it in the second."""
        return likeness(a.image, b.image, self.lens, [_spots(a, at, b, end) for end in ends], every, (a.still, b.still))

    def _calm(self, cancelled: Callable[[], bool] = lambda: False, step: float = 0.0) -> Glance | None:
        """A glance while the head rests and the view holds still. None: it does not, so no step could be judged. While he
        walks all of him sways, and then it is compared with one from when he leaned the same way. It is good enough then for
        a turn as wide as `step`."""
        end, seen = self._clock() + CALM_S, [(p.mono, self._from(p.gray, p.mono)) for p in self._past(self.rests)]
        now, t = self._glance(self._clock() - OLD_S), self._seen_at
        while now is not None and not cancelled():
            if plain(now.image):
                return now  # with nothing to see the steps are blind, and those are counted
            if old := [was for at, was in seen if STILL_S - 0.01 < t - at < SWAY_S]:
                was, still = old[-1], STILL_DEG
                if _swing(was, now) > SWAYS:
                    was, still = min(old, key=lambda was: _swing(was, now)), max(STILL_DEG, abs(step) / 10)
                _, went = self._between(was, now)
                if went and max(map(abs, went.values())) < still:
                    return now
                rests = replace(now, others=tuple(old)).still  # somebody moves there, and all the rest holds still?
                if rests is not None and not plain(now.image, rests):
                    return now
            if self._clock() >= end:
                break
            seen.append((t, now))
            after = max(seen[0][0] + STILL_S, t + NEXT_S)
            self._sleep(max(0.0, after - self._clock()))
            now, t = self._glance(max(after, self._clock() - OLD_S)), self._seen_at
        return None

    def _travel(self, axis: str, target: float, ms: int, cancelled: Callable[[], bool], out: Look,
                stepped: bool) -> bool:
        if cancelled():
            out.why = STOPPED
            return False
        if abs(target - (self.angle if stepped else self.command)[axis]) < 1.0:
            return True
        if stepped and not self.holds[axis]:  # it may have hung down without a pulse: first to where we think it is
            self._pulse(axis, self.command[axis], 2 * ms)
            self._sleep(2 * ms / 1000 + SETTLE_S)
            self.holds[axis] = True
        if not stepped and axis == "pan" and self._sees_nothing():
            self.seen, out.why = False, TOO_LITTLE
            return False
        view = self._glance(self._clock() - 0.2)
        if view and not self._calm(cancelled, 0.0 if stepped else target - self.command[axis]) and not cancelled():
            out.why = RESTLESS
            return False
        blind = stuck = leapt = eased = 0
        if axis == "pan" and not stepped:
            self._breathe(target - self.command[axis])
        for _ in range(60):
            left = target - (self.angle if stepped else self.command)[axis]
            if abs(left) < 1.0:
                return True
            if cancelled():
                out.why = STOPPED
                return False
            step = math.copysign(min(abs(left), STEP_DEG if axis == "pan" else NOD_DEG), left)
            if not stepped:  # what he took another corner of the room for he would take it for again: so then not as wide
                step = math.copysign(min(abs(left), WIDE_DEG[axis] / 2), left) if leapt else left
                ms = math.ceil(max(ms, MS_PER_DEG * max(abs(step), LEAST_DEG)))
            elif axis == "pan":
                self._breathe(step)
            if cancelled() or self._blocked(axis):
                out.why = self._blocked(axis) or STOPPED
                return False
            got, note = self._step(axis, step, ms, cancelled, timed=not stepped)
            self.holds[axis] = True
            out.steps.append({"axis": axis, "asked": round(step, 1), "got": None if got is None else round(got, 1)}
                             | ({"note": note} if note else {}))
            if cancelled():
                self.seen, self.angle[axis] = False, GOES * self.command[axis]
                out.why = STOPPED
                return False
            if note in ("restless", "unsure"):
                self.seen = False
                out.why = RESTLESS if note == "restless" else UNSURE
                return False
            if note == "moved" or note == "leapt" and not leapt:  # the head is where it was, so once more
                leapt += note == "leapt"
                continue
            if note in ("leapt", "runaway"):
                self.seen, self.angle[axis] = False, GOES * self.command[axis]
                if self._sways():
                    out.why = UNSURE
                    return False
                self.lock(axis, f"ran away: asked for {step:+.0f} degrees, the camera saw "
                                + ("another place" if got is None else f"{got:+.0f}"))
                out.why = self._blocked(axis)
                return False
            if got is None and note not in ("wide", "far"):
                blind += 1
                self.seen = False
                self.angle[axis] += self.least[axis] * step  # all we have is the command
                if not stepped and axis == "tilt" and not self._beyond(axis, step):
                    return True  # up and down it has always followed as far as this
                if not stepped or blind > BLIND_STEPS:
                    out.why = UNSURE
                    return False
                continue
            blind = 0
            got = self.least[axis] * step if got is None else got
            self.angle[axis] += got
            self.seen = True
            if note == "stuck" and abs(step) < PLAY_DEG:
                return True
            if stepped:
                stuck = stuck + 1 if note == "stuck" else 0
                if stuck > 1:
                    out.why = self._stuck(axis, step, got)
            else:
                most, new = self.least[axis] * abs(step), self._beyond(axis, step)
                short = most - got * step / abs(step) >= max(PLAY_DEG, NEAR * most) and (note == "stuck" or not eased)
                if short or new or note == "wide" and axis == "pan":
                    out.why, eased = self._ease(axis, step, got, short, out), eased or short
                    if not out.why and abs(target - self.command[axis]) <= SPARE_DEG:
                        return True  # near enough, and it leans on nothing
            if out.why:
                return False
            if not stepped and abs(self.command[axis]) < 1:
                self.angle[axis] = 0.0  # straight ahead: what the camera measured there and back does not add up
        out.why = "did not arrive"
        return False

    def _sways(self, deg: float = STILL_DEG, lately: float = 1.0) -> bool:
        """Does his body move just now, because he walks or somebody has him in his hands? No picture is good enough then to
        lock his neck. If something is wrong with it, the next look will find that, too, when he stands still."""
        now, *before = (self._body(self._clock() - 0.1 * k) for k in range(round(10 * lately) + 1))
        return now is not None and any(was is not None and _angle(was.T @ now) > deg for was in before)

    def _stuck(self, axis: str, step: float, got: float) -> str:
        if self._sways():
            return UNSURE
        self.lock(axis, f"stuck: asked for {step:+.0f} degrees, the camera saw {got:+.1f}")
        return self._blocked(axis) or ""

    def _beyond(self, axis: str, step: float) -> bool:
        """Has that turn brought the head further out than he knows that it can go?"""
        side = 1 if step > 0 else -1
        return self.command[axis] * side > self.clear[axis][side > 0] * side + 0.5

    def _ends(self, known: dict[str, tuple[float, float]], axis: str, side: int, at: float) -> None:
        low, high = known[axis]
        known[axis] = (low, at) if side > 0 else (at, high)

    def _ease(self, axis: str, step: float, got: float, short: bool, out: Look) -> str:
        """Does the servo push against something after that turn? It would for as long as he looks there, and it broke like
        that once. So a little back, and on until the head follows. Says what was in its way, or "" if nothing was. A head that
        hardly moved where it has always gone is stuck, and that locks the axis."""
        side, told = (1 if step > 0 else -1), self.command[axis]
        start, sure = told - step, SURE[axis][side > 0] * side
        caught = _stuck(got, step) and (start + got) * side <= sure - SPARE_DEG
        far = caught or short and got * side <= WENT * abs(step)  # back to where the head seems to be, if it is there
        to = start + got if caught else (start + got if far else told) - side * SPARE_DEG
        last = to * side if caught else min(start * side, sure) - 2 * SPARE_DEG
        tries = 0
        while to * side >= last:
            back, before = abs(self.command[axis] - to), self._here()
            self._turn(axis, to)
            *_, went = self._went(before, axis, -side * back, self._between)
            came, tries = None if went is None else -side * went[axis], tries + 1
            out.steps.append({"axis": axis, "asked": round(-side * back, 1), "note": "back",
                              "got": None if went is None else round(went[axis], 1)})
            if came is None:  # nobody can say, but it leans on that less than before
                self.angle[axis] -= side * min(back, SPARE_DEG)
                return UNSURE if short or _lively(before) else ""
            if tries == 1 and came >= (CAME * back if far else FREE_DEG):  # nothing was in its way
                goes = came / back if far else abs(got / step)  # so far this servo goes, or the camera was mistaken
                if short and not self._sways():
                    self.least[axis] = max(0.5, min(self.least[axis], goes))
                self.angle[axis] += goes * (to - start) - got if far else -side * came
                if told * side > self.clear[axis][side > 0] * side:
                    self._ends(self.clear, axis, side, told)
                    self._save()
                return ""
            self.angle[axis] -= side * came
            if self._sways():
                return UNSURE
            if came >= CAME_DEG and not caught:
                self._ends(self.clear, axis, side, to)
                if told * side > sure and to * side > sure - 2 * SPARE_DEG:  # else it is no end, but something that goes away
                    self._ends(self.range, axis, side, to)
                self._save()
                way = {"pan": ("to the right", "to the left"), "tilt": ("down", "up")}[axis][to > 0]
                return f"my head goes no further than {abs(to):.0f} degrees {way}, something is in its way there"
            to = (start + got if short and not far and tries == 1 else to) - side * SPARE_DEG
        if not caught:
            self._turn(axis, start + got)
        return self._stuck(axis, step, got)

    def _turn(self, axis: str, to: float) -> None:
        self._pulse(axis, to, ms := max(STEP_MS, math.ceil(abs(to - self.command[axis]) * MS_PER_DEG)))
        self._sleep(ms / 1000 + SETTLE_S)

    def _breathe(self, step: float) -> None:
        """Rest before the pan servo has gone too far one way without turning back."""
        self._sleep(max(0.0, self._rested(step) - self._clock()))

    def _rested(self, step: float) -> float:
        """So late the pan servo may begin to go so far on."""
        if step * self.one_way < 0:
            self.one_way = 0.0
        on = abs(self.one_way + step) <= ONE_WAY_DEG
        self.one_way = step + (self.one_way if on else 0.0)
        return -math.inf if on else self.pan_rests + REST_S

    def _step(self, axis: str, step: float, ms: int, cancelled: Callable[[], bool] = lambda: False,
              timed: bool = False) -> tuple[float | None, str]:
        """One command and what the camera saw of it. timed: a whole turn, no small step. "far": all that he can say is that he
        sees something else now, because it was so wide or nothing but a plain carpet is there. "wide": not even that."""
        before, good = self._here(), self.command[axis]
        if cancelled() or timed and axis == "pan" and (before is None or plain(before.image)):
            return None, "unsure"
        self._pulse(axis, good + step, ms)
        began, wide = self._clock(), timed and abs(step) > WIDE_DEG[axis]
        self._sleep(ms / 1000 + SETTLE_S)
        way = self._past(began) if wide else ()
        look = self._measure if timed else self._between
        after, why, went = self._went(before, axis, step, look)
        # A passing obstruction can hide the new view. Recheck with fresh frames, without another pulse. And in a walk he
        # may lean another way than before: a moment later he leans as he did.
        if timed and why and not (wide and why == "elsewhere") and after is not None and not plain(after.image):
            until, tries = self._clock() + SWAY_S, 3
            while tries and not cancelled():
                after = self._watch(after)
                if _swing(before, after, step) > 1 and self._clock() < until:
                    continue
                why, went = self._says(before, after, axis, step, look)
                tries = 0 if not why else tries - 1
        if why == "same" and not cancelled():  # that is no proof to lock it for, but it must not go on pushing like that
            self._turn(axis, good)
        if cancelled() or why == "same":
            return None, "unsure"
        if wide and why and after is not None and not plain(after.image):
            return None, "far" if why == "elsewhere" else "blind" if axis == "tilt" and _lively(before, after) else "wide"
        if timed and axis == "pan" and why == "blind" and _emptier(before, after):
            return None, "far"
        if why in ("elsewhere", "lost") and (self._bare(before, after, axis, step)
                                             or self._between(after, self._glance(self._clock() + 0.03))[1] is None):
            why = "blind"  # nothing there to know it by; or not even the same picture twice from a head that rests: that is grain
        if why == "blind":
            return None, why
        got = None if went is None else went[axis]
        if got is not None and _stuck(got, step) and self.holds[axis]:
            if self._passed(before, way, step):
                return None, "wide"
            if not timed:
                self.command[axis] = good  # ask for the same again, not for more: a servo that comes loose must not leap
            return got, "stuck"
        if got is not None and not _odd(got, step):
            told = self.least[axis] * step
            sways = self._sways() or _swing(before, after) > SWAYS  # also when he leans the same way just then
            if timed and sways and abs(got) >= abs(told) - max(SPARE_DEG, abs(step) / 4):
                got = told  # near things pass by in a walk: they show that it went there, but the servo knows better how far
            return got, ""
        return got, self._judge(axis, good, step, before, cancelled)

    def _went(self, before: Glance | None, axis: str, step: float, look: Callable) -> tuple[Glance | None, str, dict | None]:
        """What the newest picture says of that step, by `look`. That the head has not gone as it should would lock his neck,
        or leave it a false end, and a picture that comes late says just that, or somebody who moves right before him. So then
        he looks for a moment what moves there by itself, and has another picture say it, too."""
        after, told = self._glance(self._clock()), self.least[axis] * step
        why, went = self._says(before, after, axis, step, look)
        if after is not None and (why or _stuck(went[axis], step) or abs(went[axis] - told) >= max(PLAY_DEG, NEAR * abs(told))):
            after = self._watch(after)
            why, went = self._says(before, after, axis, step, look)
            if why and _lively(after):  # all may seem to move beside one that came late
                after = self._watch(replace(after, others=()))
                why, went = self._says(before, after, axis, step, look, True)
        return after, why, went

    def _bare(self, before: Glance, after: Glance, axis: str, step: float) -> bool:
        """Has his head gone as it was told, then only plain carpet is in both pictures, and that is what both show there. So what
        stands out in each of them, the end of a wall, say, and then a ball before his feet, cannot be in the other one."""
        import cv2

        swung = np.eye(3) if before.body is None or after.body is None else before.body.T @ after.body
        then = axes(**self.angle | {axis: self.angle[axis] + self.least[axis] * step})
        turn, ((y, x), rays) = axes(**self.angle).T @ swung @ then, self.lens.grid
        for glance, way in (before, turn), (after, turn.T):
            both = np.zeros((60, 80), np.uint8)
            both[y // 2, x // 2] = self.lens.pixels(rays @ way)[1]
            both = cv2.erode(both, np.ones((5, 5), np.uint8)).astype(bool)  # he is a degree or two off
            if not plain(glance.image, both if glance.still is None else both & glance.still):
                return False
        return True

    def _passed(self, before: Glance, way: Sequence, step: float) -> bool:
        """Has he seen something else on the way? Then his head did turn, and it only looks alike where it is now, as two
        corners of an empty room do. One that is stuck sees the same all the while."""
        for now in (self._from(p.gray, p.mono) for p in way):
            if _swing(before, now, step) <= 1 and -1 < self._alike(before, self.angle, now, [{}])[0] < SAME:
                return True
        return False

    def _says(self, before: Glance | None, after: Glance | None, axis: str, step: float, look: Callable, lively: bool = False
              ) -> tuple[str, dict | None]:
        """`look`, also where somebody moves right before him, and too little else is there to say. Then they have to: whom he
        sees pass by in a wide turn shows whether his head has gone or hangs. But not how far, and no servo goes further than
        told."""
        (why, went), told = look(before, after, axis, step), self.least[axis] * step
        if lively or _lively(before, after):
            if why and abs(told) >= FOLLOW_DEG and (every := look(before, after, axis, step, every=True)[1]):
                if abs(told - every[axis]) <= min(abs(told) / 2, 2 * max(PLAY_DEG, NEAR * abs(told))):
                    return "", every | {axis: told}
                if _stuck(every[axis], step):
                    return "", every
            if went and abs(went[axis]) > abs(told) and not _odd(went[axis], step):
                return "", went | {axis: told}
        return why, went

    def _judge(self, axis: str, good: float, step: float, before: Glance, cancelled: Callable[[], bool]) -> str:
        """That step looked wrong. The servo, or somebody who moves him or stands up in front of him? Back to the last
        good position. "leapt": the old view is back, so it was the head (or somebody who came and went). When it is
        not, a small step the other way shows whether the head still follows: "moved" (he was, not the head) or
        "runaway". Nobody can say while the view does not hold still ("restless") or shows too little ("unsure")."""
        probe, stays = -math.copysign(PROBE_DEG, step), False
        self._turn(axis, good)
        if self._sways():
            return "unsure"
        for _ in range(PROBES):
            now = self._calm(cancelled)
            if now is None:
                return "restless"
            _, went = self._between(before, now)
            if went and math.hypot(*went.values()) < 2:
                return "leapt"
            self._turn(axis, good + probe)
            _, went = self._between(now, self._glance(self._clock()), axis, probe)
            self._turn(axis, good)
            if went and 0.3 <= went[axis] / probe <= 2:
                return "moved"
            stays = stays or went is not None
        return "runaway" if stays else "unsure"

    # ---- where does the head point? ---------------------------------------------------------------------------------

    def straight(self, image: np.ndarray) -> None:
        """Remember this picture as "head straight". Valid until the body moves."""
        self.reference = _gray(image).copy()

    def where(self, image: np.ndarray) -> tuple[float, float] | None:
        """Pan and tilt from the picture alone, against the reference; also corrects the running estimate."""
        turn = matched(self.reference, image, self.lens) if self.reference is not None else None
        if turn is None:
            return None
        pan, tilt = turn.applied(0.0, 0.0)
        self.angle, self.seen = {"pan": pan, "tilt": tilt}, True
        return pan, tilt
