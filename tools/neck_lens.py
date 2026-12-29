"""His camera's lens, how the camera sits on his head, and how far his neck really goes for each degree it is told: from a few
small looks at the room. For another camera, a new neck servo, or when camera and neck don't agree.

When only the head turns, how a point goes through the picture depends on where in the picture it is, and how much so depends on
the lens alone. And while he looks to the side, everything turns around the axis of his neck: that is how the camera is found to
sit on it. So nothing has to be measured or held before the camera. In drawn rooms with near and far things in them it finds the
lens to half a percent and the seat of the camera to half a degree. No picture is kept, only where the points were in it.

    .venv/bin/python tools/neck_lens.py look FILE.npz              looks around in steps of 10 degrees, half a minute
    .venv/bin/python tools/neck_lens.py settle FILE.npz [--write]  works it out in a minute or two; moves nothing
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
from teddypi.core.feed import Eye
from teddypi.lab.robot import robot_lock
from teddypi.motion.neck import CALIBRATION, axes

EYE = np.array([0.0, -0.013, 0.028])  # his lens, from where the axes of his neck cross (right, down, ahead: place.py)
RIM, NEAR = 300.0, 3.0  # pixels from the middle of the picture; nothing is nearer to him than one metre through this
LOOKS = [(0, -25), (0, -15), (0, -5), (0, 5), (10, 5), (10, -5), (0, -5), (-10, -5), (-10, 5), (0, 5), (0, 0)]
OWN, SEAT = 5, 3  # numbers that describe the lens (f, a1, a2, and the middle of the picture), and how the camera sits
SMALL = np.r_[1e-2, 1e-5, 1e-5, 1e-2, 1e-2, np.full(SEAT, 1e-5)]  # the step by which each of them is tried


def rot(v):
    return cv2.Rodrigues(np.asarray(v, float))[0]


def turned_out(lens, r):
    """How far out (radians) something lies that is seen r pixels from the middle."""
    s = (r / RIM) ** 2
    return r / lens[0] * (1 + lens[1] * s + lens[2] * s * s)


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


class Puzzle:
    """x: the lens, how the camera sits on the head (a small turn about right, down and ahead), then where the head points in
    each look (pan and tilt, degrees)."""

    def __init__(self, pairs, told):
        self.pairs, self.told = pairs, np.asarray(told, float)
        self.n = sum(len(p) for *_, p, _ in pairs)

    def misses(self, x):
        """For every point by how many pixels it is not where the turn of the head puts it. How near a thing is doesn't
        count: the lens sits 3 cm from the axes of the neck, so what is near moves a little more."""
        lens, seat = x[:OWN], rot(x[OWN:OWN + SEAT])
        heads = [axes(*h) for h in x[OWN + SEAT:].reshape(-1, 2)]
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
        may change (0: all, OWN: the lens stays as it is). Nothing here says which way is ahead, so the head points on the
        whole to where it was told to."""
        x, step = x.copy(), np.r_[SMALL, np.full(len(x) - len(SMALL), 1e-3)]
        which = np.arange(free, len(x))
        hold = np.zeros((2, len(x)))
        hold[0, OWN + SEAT::2] = hold[1, OWN + SEAT + 1::2] = 10.0
        ahead = hold[:, OWN + SEAT:] @ self.told.ravel()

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


def settle(pairs, told, matrix, dist):
    """told: (pan, tilt) of each look. Returns the lens, and how the camera sits on his head."""
    if not linked(pairs, range(len(told))):
        sys.exit("these looks don't hang together: more light, or a room with more in it")
    puzzle, stored = Puzzle(pairs, told), as_told(matrix, dist)
    print(f"{len(told)} looks, {len(pairs)} pairs of them, {puzzle.n} points")
    x = np.r_[stored, np.zeros(SEAT), puzzle.told.ravel()]
    for soft in (30.0, 6.0, 1.0):  # at first the lens may be far off
        x, e, cost = puzzle.fit(x, OWN, soft)
    print(f"with the lens as stored (f {stored[0]:.0f}, middle {stored[3]:.0f} {stored[4]:.0f}): {says(e, cost)}")
    for soft in (30.0, 6.0, 1.0):
        x, e, cost = puzzle.fit(x, 0, soft)
    print(f"with mine (f {x[0]:.1f}, middle {x[3]:.1f} {x[4]:.1f}): {says(e, cost)}")
    for r in (100, 200, 300, 400):
        mine, was = (math.degrees(turned_out(lens, r)) for lens in (x, stored))
        print(f"   {r} px from the middle: {mine:.2f} degrees" + (f", stored {was:.2f}: {mine / was:.3f}" if r < 330 else ""))
    print("on his head the camera looks {:+.2f} degrees up, {:+.2f} to the right and is rolled by {:+.2f} (its right side "
          "down)".format(*np.degrees(x[OWN:OWN + SEAT])))
    at = x[OWN + SEAT:].reshape(-1, 2)
    for k, axis in enumerate(("pan", "tilt")):
        way, last = [], 0
        for a, b, p, q in zip(puzzle.told[:, k], puzzle.told[1:, k], at[:, k], at[1:, k]):
            if abs(b - a) > 1:
                way.append(f"{b - a:+.1f} -> {q - p:+.2f}" + ("" if (b - a) * last > 0 else " (turned back)"))
                last = b - a
        print(f"{axis}, told -> went: " + "  ".join(way))
    print("where he looked, told -> really: " + "  ".join(
        f"{a:.0f} {b:.0f} -> {c:.1f} {d:.1f}" for (a, b), (c, d) in zip(told, at)))
    surely(pairs, told, x)
    return x[:OWN], x[OWN:OWN + SEAT]


def surely(pairs, told, x):
    """How much the result hangs on single looks: the same without each of them."""
    got = []
    for out in range(len(told)):
        rest = [p for p in pairs if out not in p[:2]]
        if linked(rest, [i for i in range(len(told)) if i != out]):
            got.append(Puzzle(rest, told).fit(x, 0, rounds=8)[0][:OWN + SEAT])
    off = np.abs(np.array(got) - x[:OWN + SEAT]).max(0)
    print(f"without any one of {len(got)} looks: f within {off[0]:.1f}, the middle within {off[3]:.1f} and {off[4]:.1f} px, "
          "how the camera sits within {:.2f}, {:.2f} and {:.2f} degrees".format(*np.degrees(off[OWN:])))


def write(lens, seat, path):
    matrix, dist, off = for_opencv(lens)
    print(f"as OpenCV has it, at most {off:.2f} px off:", json.dumps(
        {"mtx_array": matrix.tolist(), "dist_array": dist.tolist(), "seat_array": rot(seat).tolist()}))
    if path:
        np.savez(path, mtx_array=matrix, dist_array=dist, seat_array=rot(seat))
        print("written to", path)


def look(to):
    cv2.setNumThreads(1)
    body, eye = BodyClient(), Eye("head")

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
        at = got[-1][2]
        return np.median([g for _, g, _ in got], 0).astype(np.uint8), (at["pan"], at["tilt"])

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
    pairs, told = together([g for g, _ in seen], [t for _, t in seen]), [t for _, t in seen]
    np.savez(to, told=np.array(told), ij=np.array([(i, j, len(p)) for i, j, p, _ in pairs]),
             p=np.concatenate([p for *_, p, _ in pairs]), q=np.concatenate([q for *_, q in pairs]))
    print(len(pairs), "pairs of looks kept in", to)


def read(path):
    with np.load(path) as f:
        told, ij, p, q = f["told"], f["ij"], f["p"], f["q"]
    ends = np.r_[0, np.cumsum(ij[:, 2])]
    return [(int(i), int(j), p[a:b], q[a:b]) for (i, j, _), a, b in zip(ij, ends, ends[1:])], [tuple(t) for t in told.tolist()]


if __name__ == "__main__":
    if sys.argv[1] == "look":
        with robot_lock():
            look(sys.argv[2])
    else:
        with np.load(CALIBRATION) as kept:
            found = settle(*read(sys.argv[2]), kept["mtx_array"], kept["dist_array"])
        write(*found, CALIBRATION if "--write" in sys.argv else None)
