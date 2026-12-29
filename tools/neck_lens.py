"""His camera's lens, how the camera sits on his head, and how far his neck really goes for each degree it is told: from a few
small looks at the room. For another camera, a new neck servo, or when camera and neck don't agree.

When only the head turns, how a point goes through the picture depends on where in the picture it is, and how much so depends on
the lens alone. What stands upright in the room (door frames, legs of tables, corners) points to one spot far above or below the
picture, and his balance sensor knows where up is: that is how the camera is found to sit on him. So nothing has to be measured
or held before the camera. In drawn rooms with near and far things in them it finds the lens to half a percent and the seat of
the camera to half a degree. No picture is kept, only where the points and the lines were in it.

    .venv/bin/python tools/neck_lens.py look FILE.npz              looks around in steps of 10 degrees, a minute or two
    .venv/bin/python tools/neck_lens.py settle FILE.npz [--write]  works it out, as long again; moves nothing
                                                                   --write: into data/camera_calibration.npz
"""

from __future__ import annotations

import json
import math
import sys
import time

import cv2
import numpy as np

from teddypi.core.client import BodyClient
from teddypi.core.feed import BodyFeed, Eye
from teddypi.lab.robot import robot_lock
from teddypi.motion.neck import CALIBRATION, attitude, axes

EYE = np.array([0.0, -0.013, 0.028])  # his lens, from where the axes of his neck cross (right, down, ahead: place.py)
RIM, NEAR = 300.0, 3.0  # pixels from the middle of the picture; nothing is nearer to him than one metre through this
LOOKS = [(0, -40), (0, -30), (0, -20), (0, -10), (0, 0), (10, 0), (10, -10), (10, -20), (0, -20), (-10, -20), (-10, -10),
         (-10, 0), (0, 0), (0, -10), (0, 0)]
OWN, SEAT, LEAN = 5, 3, 1  # numbers for the lens (f, a1, a2, and the middle of the picture), for how the camera sits, and for
FIXED = OWN + SEAT + LEAN  # how far the axis that his head pans about leans to his left
SMALL = np.r_[1e-2, 1e-5, 1e-5, 1e-2, 1e-2, np.full(SEAT + LEAN, 1e-5)]  # the step by which each of them is tried
SHORT, FINE = 30.0, 1.0  # pixels: shorter lines say nothing; degrees: so well one points to where upright lines do
STRAIGHT, WIDE, HIGH = 420.0, 1100, 1000  # the picture without the bend of the lens: focal length and size
STAYS_DEG = 0.15  # so well the one axis of his neck stays where it is while the other one turns


def rot(v):
    return cv2.Rodrigues(np.asarray(v, float))[0]


def turned_out(lens, r):
    """How far out (radians) something lies that is seen r pixels from the middle."""
    s = (r / RIM) ** 2
    return r / lens[0] * (1 + lens[1] * s + lens[2] * s * s)


def head(pan, tilt, lean=0.0):
    """The head's axes in his torso, as `axes`, where the axis he pans about leans to his left by so much (radians)."""
    if not lean:
        return axes(pan, tilt)
    tips = rot((-lean, 0, 0))
    return tips @ rot((0, 0, math.radians(pan))) @ tips.T @ axes(0.0, tilt)


def rays(px, lens):
    """Pixels -> directions in the camera (right, down, ahead)."""
    d = px - lens[3:5]
    r = np.maximum(1e-9, np.hypot(d[:, 0], d[:, 1]))
    out = turned_out(lens, r)
    return np.c_[np.sin(out)[:, None] * d / r[:, None], np.cos(out)]


def as_told(matrix, dist):
    """A lens of OpenCV's described in this way, as far as 330 pixels from its middle."""
    turn = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    d = np.concatenate([np.c_[r * np.cos(turn), r * np.sin(turn)] for r in np.arange(10, 331, 10)])
    many = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 200, 1e-10)
    flat = cv2.undistortPoints((d + matrix[:2, 2]).reshape(-1, 1, 2), matrix, dist, None, None, None, many).reshape(-1, 2)
    r, a = np.hypot(*d.T), np.arctan(np.hypot(*flat.T))
    ok = np.isfinite(a) & (a < math.radians(60))
    r, a = r[ok], a[ok]
    s = (r / RIM) ** 2
    x = np.linalg.lstsq(np.c_[r, r * s, r * s * s], a, rcond=None)[0]
    return np.r_[1 / x[0], x[1] / x[0], x[2] / x[0], matrix[:2, 2]]


def for_opencv(lens, far_deg=55.0):
    """The way back: matrix, distortion (eight numbers), and by how many pixels at most they put a point elsewhere."""
    r = np.arange(4.0, 640.0, 4.0)
    out = turned_out(lens, r)
    end = np.argmax((out > math.radians(far_deg)) | (np.gradient(out) <= 0)) or len(r)
    r, t = r[:end], np.tan(out[:end])
    s, w = t**2, np.ones(end)
    for _ in range(20):  # r (1 + k4 s + k5 s2 + k6 s3) = f t (1 + k1 s + k2 s2 + k3 s3), each as heavy as it counts in pixels
        both = np.c_[t, t * s, t * s**2, t * s**3, -r * s, -r * s**2, -r * s**3]
        x = np.linalg.lstsq(both * w[:, None], r * w, rcond=None)[0]
        w = 1 / (1 + x[4] * s + x[5] * s**2 + x[6] * s**3)
    matrix = np.array([[x[0], 0, lens[3]], [0, x[0], lens[4]], [0, 0, 1.0]])
    dist = np.array([[x[1] / x[0], x[2] / x[0], 0, 0, x[3] / x[0], *x[4:]]])
    back = cv2.projectPoints(np.c_[t, 0 * t, 0 * t + 1], np.zeros(3), np.zeros(3), matrix, dist)[0].reshape(-1, 2)
    return matrix, dist, float(np.abs(back[:, 0] - lens[3] - r).max())


def follow(a, b):
    """The same points in two pictures."""
    p = cv2.goodFeaturesToTrack(cv2.GaussianBlur(a, (0, 0), 1.2), 500, 0.01, 8)
    if p is None:
        return np.zeros((0, 2)), np.zeros((0, 2))
    how = {"winSize": (25, 25), "maxLevel": 4, "criteria": (3, 40, 0.005)}
    q, there, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None, **how)
    back, here, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, **how)
    p, q, back = (i.reshape(-1, 2).astype(float) for i in (p, q, back))
    rim = (np.minimum(p, q) > 12).all(1) & (np.maximum(p, q) < (628, 468)).all(1)
    ok = (there.ravel() == 1) & (here.ravel() == 1) & (np.linalg.norm(p - back, axis=1) < 0.5) & rim
    return p[ok], q[ok]


def together(frames, told):
    """The points that two looks have in common, for all looks that are not too far apart."""
    pairs = []
    for i in range(len(frames)):
        for j in range(i + 1, len(frames)):
            apart = max(abs(told[i][0] - told[j][0]), abs(told[i][1] - told[j][1]))
            if 1 < apart < 21:
                p, q = follow(frames[i], frames[j])
                if len(p) >= 40:
                    pairs.append((i, j, p, q))
    return pairs


def linked(pairs, looks):
    """Whether these looks hang together, each by what it shares with another."""
    got = {looks[0]}
    for _ in looks:
        got |= {j for i, j, *_ in pairs if i in got} | {i for i, j, *_ in pairs if j in got}
    return got >= set(looks)


def lines(gray, lens):
    """Where the straight lines in this picture begin and end, pixels [n, 2] each."""
    matrix, dist, _ = for_opencv(lens)
    flat = np.array([[STRAIGHT, 0, WIDE / 2], [0, STRAIGHT, HIGH / 2], [0, 0, 1.0]])
    u, v = cv2.initUndistortRectifyMap(matrix, dist, np.eye(3), flat, (WIDE, HIGH), cv2.CV_32FC1)
    out = np.hypot(*np.meshgrid(np.arange(WIDE) - WIDE / 2, np.arange(HIGH) - HIGH / 2)) / STRAIGHT
    real = (out < math.tan(math.radians(54))) & (np.minimum(u, v) > 1) & (u < 638) & (v < 478)
    real = cv2.erode(real.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    straight = cv2.GaussianBlur(cv2.remap(gray, u, v, cv2.INTER_LINEAR), (0, 0), 0.8)
    got = cv2.createLineSegmentDetector(cv2.LSD_REFINE_ADV).detect(straight)[0]
    got = np.zeros((0, 2, 2)) if got is None else got.reshape(-1, 2, 2).astype(float)
    at = np.clip(got.round().astype(int), 0, (WIDE - 1, HIGH - 1))
    got = got[real[at[..., 1], at[..., 0]].all(1) & (np.linalg.norm(got[:, 0] - got[:, 1], axis=1) > SHORT)]
    if not len(got):
        return got[:, 0], got[:, 1]
    to = np.c_[(got.reshape(-1, 2) - (WIDE / 2, HIGH / 2)) / STRAIGHT, np.ones(2 * len(got))]
    back = cv2.projectPoints(to[:, None], np.zeros(3), np.zeros(3), matrix, dist)[0].reshape(-1, 2, 2)
    return back[:, 0], back[:, 1]


def upright(planes, long, guess, most_deg=(35.0, 8.0)):
    """Where up is, if most of what stands upright in the room does so: the direction that lies in most of these planes, not
    further from the guess than so much ahead or back, and to a side. planes: normals; all in his torso's axes. With it: which
    lines say so, how sure it is (degrees), and how much of all that another direction has."""
    def turned(back, side):
        return rot((math.radians(side), 0, 0)) @ rot((0, math.radians(back), 0)) @ guess

    ways = np.array([turned(b, s) for b in np.arange(-most_deg[0], most_deg[0] + 0.1, 0.25)
                     for s in np.arange(-most_deg[1], most_deg[1] + 0.1, 0.25)])
    fine = math.sin(math.radians(FINE))
    score = np.concatenate([(np.maximum(0, 1 - (w @ planes.T / fine) ** 2) * long).sum(1) for w in np.array_split(ways, 40)])
    up = ways[score.argmax()]

    def best(n, w):
        v = np.linalg.eigh((n * w[:, None]).T @ n)[1][:, 0]
        return v * np.sign(v @ guess)

    for _ in range(10):
        on = np.abs(planes @ up) < fine
        up = best(planes[on], long[on])
    dice, again = np.random.default_rng(0), []
    for _ in range(50):  # the same from other draws of these lines
        k = dice.integers(0, on.sum(), on.sum())
        again.append(best(planes[on][k], long[on][k]))
    off = lambda v: np.degrees(np.arccos(np.clip(v @ up, -1, 1)))  # noqa: E731
    return up, on, float(np.percentile(off(np.array(again)), 80)), float(score[off(ways) > 5].max() / score.max())


class Puzzle:
    """x: the lens, how the camera sits on the head (a small turn about right, down and ahead), how far the axis of his neck
    leans to his left, then where the head points in each look (pan and tilt, degrees)."""

    def __init__(self, pairs, told):
        self.pairs, self.told = pairs, np.asarray(told, float)
        self.n = sum(len(p) for *_, p, _ in pairs)

    def misses(self, x):
        """For every point by how many pixels it is not where the turn of the head puts it. How near a thing is doesn't
        count: the lens sits 3 cm from the axes of the neck, so what is near moves a little more."""
        lens, seat = x[:OWN], rot(x[OWN:OWN + SEAT])
        heads = [head(*h, x[FIXED - 1]) for h in x[FIXED:].reshape(-1, 2)]
        out = []
        for i, j, p, q in self.pairs:
            to = (heads[j] @ seat).T
            there = rays(p, lens) @ (to @ heads[i] @ seat).T  # where the point should be if it were far away
            shift = to @ (heads[i] @ EYE - heads[j] @ EYE)
            side = shift - (there @ shift)[:, None] * there
            miss = rays(q, lens) - there
            much = np.clip((miss * side).sum(1) / np.maximum(1e-12, (side * side).sum(1)), 0, NEAR)
            out.append(lens[0] * (miss - much[:, None] * side))
        return np.concatenate(out)

    def fit(self, x, free, soft=1.0, rounds=40):
        """The least misses, where a point that is off by far more than a pixel hardly counts. free: the first number of x that
        may change (0: all, OWN: the lens stays as it is). Nothing here says which way is ahead: that is where the head
        points when it is told 0. And while it only nods it does not turn aside, or a camera that hangs askew would look
        nearly the same."""
        x, step = x.copy(), np.r_[SMALL, np.full(len(x) - len(SMALL), 1e-3)]
        which = np.arange(free, len(x))
        hold = np.zeros((2, len(x)))
        hold[0, FIXED::2], hold[1, FIXED + 1::2] = 10.0 * (np.abs(self.told.T) < 0.5)
        ahead = hold[:, FIXED:] @ self.told.ravel()
        for i, k in np.argwhere(np.abs(np.diff(self.told, axis=0)) < 0.5):  # look i and the next, pan or tilt: not asked to
            row = np.zeros(len(x))
            row[FIXED + 2 * i + k], row[FIXED + 2 * i + 2 + k] = -1 / STAYS_DEG, 1 / STAYS_DEG
            hold, ahead = np.r_[hold, row[None]], np.r_[ahead, 0.0]

        def cost(e, x):
            return np.log1p((e**2).sum(1) / soft**2).sum() + ((hold @ x - ahead) ** 2).sum()

        e, lam = self.misses(x), 1e-3
        best = cost(e, x)
        for _ in range(rounds):
            J = np.empty((e.size, len(which)))
            for k, i in enumerate(which):
                y = x.copy()
                y[i] += step[i]
                J[:, k] = ((self.misses(y) - e) / step[i]).ravel()
            W, H = np.repeat(1 / (1 + (e**2).sum(1) / soft**2), 3) / soft**2, hold[:, which]
            A = J.T @ (J * W[:, None]) + H.T @ H
            g = J.T @ (e.ravel() * W) + H.T @ (hold @ x - ahead)
            for _ in range(8):
                y = x.copy()
                y[which] -= np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), g)
                e2 = self.misses(y)
                if (new := cost(e2, y)) < best:
                    break
                lam *= 5
            else:
                return x, e, best / self.n
            done, x, e, best, lam = best - new < 1e-7 * best, y, e2, new, lam / 5
            if done:
                break
        return x, e, best / self.n


def says(e, cost):
    d = np.linalg.norm(e, axis=1)
    return f"half of all points within {np.median(d):.2f} px, {100 * np.mean(d < 1):.0f} % within one, cost {cost:.3f}"


def settle(pairs, told, matrix, dist, ups=None, seen=()):
    """told: (pan, tilt) of each look; ups: up in his torso's axes at each; seen: its number, and where they begin and end, for
    all straight lines. Returns the lens, and how the camera sits when he looks ahead."""
    if not linked(pairs, range(len(told))):
        sys.exit("these looks don't hang together: more light, or a room with more in it")
    puzzle, stored = Puzzle(pairs, told), as_told(matrix, dist)
    print(f"{len(told)} looks, {len(pairs)} pairs of them, {puzzle.n} points")
    x = np.r_[stored, np.zeros(SEAT + LEAN), puzzle.told.ravel()]
    for soft in (30.0, 6.0, 1.0):  # at first the lens may be far off
        x, e, cost = puzzle.fit(x, OWN, soft)
    print(f"with the lens as stored (f {stored[0]:.0f}, middle {stored[3]:.0f} {stored[4]:.0f}): {says(e, cost)}")
    for soft in (30.0, 6.0, 1.0):
        x, e, cost = puzzle.fit(x, 0, soft)
    print(f"with mine (f {x[0]:.1f}, middle {x[3]:.1f} {x[4]:.1f}): {says(e, cost)}")
    for r in (100, 200, 300, 400):
        mine, was = (math.degrees(turned_out(lens, r)) for lens in (x, stored))
        print(f"   {r} px from the middle: {mine:.2f} degrees" + (f", stored {was:.2f}: {mine / was:.3f}" if r < 330 else ""))
    at = x[FIXED:].reshape(-1, 2)
    for k, axis in enumerate(("pan", "tilt")):
        way, last = [], 0
        for a, b, p, q in zip(puzzle.told[:, k], puzzle.told[1:, k], at[:, k], at[1:, k]):
            if abs(b - a) > 1:
                way.append(f"{b - a:+.1f} -> {q - p:+.2f}" + ("" if (b - a) * last > 0 else " (turned back)"))
                last = b - a
        print(f"{axis}, told -> went: " + "  ".join(way))
    print("where he looked, told -> really: " + "  ".join(
        f"{a:.0f} {b:.0f} -> {c:.1f} {d:.1f}" for (a, b), (c, d) in zip(told, at)))
    seat = rot(x[OWN:OWN + SEAT])
    print(f"going by the axes of his neck, {sits(seat)}; the one he pans about leans {math.degrees(x[FIXED - 1]):+.2f} to "
          "his left of square")
    surely(pairs, told, x)
    if len(seen):
        seat = stands(x, seat, ups, seen)
    return x[:OWN], seat


def sits(seat):
    """In words. A camera that sits straight has right, down and ahead where the head has them."""
    ahead, right = seat[:, 2], seat[:, 0]
    return ("the camera looks {:+.2f} degrees up and {:+.2f} to the right, and its right side hangs {:+.2f} degrees".format(
        *np.degrees([math.asin(-ahead[1]), math.atan2(ahead[0], ahead[2]), math.asin(right[1])])))


def stands(x, seat, ups, seen):
    """The same going by what stands upright in the room, and by his balance sensor."""
    look, a, b = seen
    look, up = look.astype(int), ups.mean(0) / np.linalg.norm(ups.mean(0))
    planes = np.cross(rays(a, x[:OWN]), rays(b, x[:OWN]))
    planes /= np.linalg.norm(planes, axis=1, keepdims=True)
    heads = np.array([head(*h, x[FIXED - 1]) @ seat for h in x[FIXED:].reshape(-1, 2)])
    level = np.array([rot(np.cross(u, up)) for u in ups])  # he sways a little
    planes = np.einsum("nij,njk,nk->ni", level[look], heads[look], planes)
    is_up, on, sure, other = upright(planes, np.linalg.norm(a - b, axis=1), up)
    ahead = axes(0.0, 0.0)
    axis = np.cross(is_up, up)
    turn = rot(axis / max(1e-12, np.linalg.norm(axis)) * math.asin(min(1.0, np.linalg.norm(axis))))
    seat = ahead.T @ turn @ ahead @ seat
    print(f"{on.sum()} of {len(on)} lines in {len(set(look[on]))} looks stand upright, sure to {sure:.2f} degrees, the next "
          f"best direction has {other:.2f} of that. Going by them, {sits(seat)}")
    leans = turn @ rot((-x[FIXED - 1], 0, 0)) @ (0, 0, 1)
    print("the axis he pans about leans {:+.2f} ahead and {:+.2f} to his left".format(*np.degrees(np.arcsin(leans[:2]))))
    if other > 0.7:
        print("another direction is nearly as good: don't trust this one")
    return seat


def surely(pairs, told, x):
    """How much the result hangs on single looks: the same without each of them."""
    got = []
    for out in range(len(told)):
        rest = [p for p in pairs if out not in p[:2]]
        if linked(rest, [i for i in range(len(told)) if i != out]):
            got.append(Puzzle(rest, told).fit(x, 0, rounds=5)[0][:FIXED])
    off = np.abs(np.array(got) - x[:FIXED]).max(0)
    print(f"without any one of {len(got)} looks: f within {off[0]:.1f}, the middle within {off[3]:.1f} and {off[4]:.1f} px, "
          "the camera within {:.2f}, {:.2f} and {:.2f} degrees, the axis within {:.2f}".format(*np.degrees(off[OWN:])))


def write(lens, seat, path):
    matrix, dist, off = for_opencv(lens)
    print(f"as OpenCV has it, at most {off:.2f} px off:", json.dumps(
        {"mtx_array": matrix.tolist(), "dist_array": dist.tolist(), "seat_array": seat.tolist()}))
    if path:
        np.savez(path, mtx_array=matrix, dist_array=dist, seat_array=seat)
        print("written to", path)


def look():
    """What he sees at each of LOOKS (grey), where he was told to look, and where up was for his torso."""
    cv2.setNumThreads(1)
    body, feed, eye = BodyClient(), BodyFeed(), Eye("head")

    def picture():
        """The middle of nine pictures from a head that stands still, so their grain doesn't matter."""
        got, since, end = [], time.monotonic() + 0.5, time.monotonic() + 8
        while len(got) < 9:
            time.sleep(0.03)
            f = eye.latest()
            if time.monotonic() > end:
                sys.exit("his camera gives no picture from a head that stands still")
            if f is None or f.meta.get("head_moving") or f.mono < since or got and f.mono == got[-1][0]:
                continue
            got.append((f.mono, cv2.cvtColor(f.bgr, cv2.COLOR_BGR2GRAY), f.meta["head_deg"]))
        at, up = got[-1][2], attitude(feed.window(0.5)["up"].mean(0)).T @ (0.0, 0.0, 1.0)
        return np.median([g for _, g, _ in got], 0).astype(np.uint8), (at["pan"], at["tilt"]), up

    seen, says = [picture()], []
    print("he looks", seen[0][1], flush=True)
    for pan, tilt in LOOKS:
        body.look(pan, tilt, stays=True)
        time.sleep(1.0)
        end = time.monotonic() + 10
        while time.monotonic() < end and ((f := eye.latest()) is None or f.meta.get("head_moving")):
            time.sleep(0.05)
        head = body.teddyd.state()["head"]
        if head.get("stuck"):
            sys.exit(f"his neck has locked itself, so I stop here: {json.dumps(head)[:400]}")
        seen.append(picture())
        says.append(head.get("seen_deg"))
        print("asked for", (pan, tilt), "told", seen[-1][1], "by the camera", says[-1], flush=True)
    return zip(*seen)


def keep(to, pictures, told, ups, matrix, dist):
    """The points and the lines of these pictures, into a file. A line is straight only with the right lens, so that comes
    first."""
    pairs = together(pictures, told)
    puzzle, x = Puzzle(pairs, told), np.r_[as_told(matrix, dist), np.zeros(SEAT + LEAN), np.ravel(told)]
    for free, soft in ((OWN, 30.0), (0, 30.0), (0, 6.0), (0, 1.0)):
        x, *_ = puzzle.fit(x, free, soft, 15)
    ends = [lines(gray, x[:OWN]) for gray in pictures]
    np.savez(to, told=np.array(told), ij=np.array([(i, j, len(p)) for i, j, p, _ in pairs]), ups=np.array(ups),
             p=np.concatenate([p for *_, p, _ in pairs]), q=np.concatenate([q for *_, q in pairs]),
             look=np.concatenate([np.full(len(a), k) for k, (a, _) in enumerate(ends)]),
             a=np.concatenate([a for a, _ in ends]), b=np.concatenate([b for _, b in ends]))
    print(len(pairs), "pairs of looks, and", sum(len(a) for a, _ in ends), "lines, kept in", to)


def read(path):
    with np.load(path) as f:
        f = dict(f)
    ends = np.r_[0, np.cumsum(f["ij"][:, 2])]
    pairs = [(int(i), int(j), f["p"][a:b], f["q"][a:b]) for (i, j, _), a, b in zip(f["ij"], ends, ends[1:])]
    return pairs, [tuple(t) for t in f["told"].tolist()], f.get("ups"), (f["look"], f["a"], f["b"]) if "look" in f else ()


if __name__ == "__main__":
    with np.load(CALIBRATION) as kept:
        stored = kept["mtx_array"], kept["dist_array"]
    if sys.argv[1] == "look":
        with robot_lock():
            got = look()
        keep(sys.argv[2], *map(list, got), *stored)
    else:
        pairs, told, ups, seen = read(sys.argv[2])
        write(*settle(pairs, told, *stored, ups, seen), CALIBRATION if "--write" in sys.argv else None)
