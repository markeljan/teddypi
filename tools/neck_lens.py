"""Is the lens of his camera described rightly (data/camera_calibration.npz), and how far does his head really go for each
degree it is told (`motion/neck.py` US_PER_DEG)? For a new neck servo, another camera, or when the two don't agree.

When only the head turns, how a point goes through the picture depends on where in the picture it is, and how much so depends on
the lens alone. So a few small looks at the room settle both, and nothing has to be measured or held before the camera. In drawn
rooms it finds an error of a tenth or a quarter in either to one percent. Keeps no picture, only where the points were in it.

    .venv/bin/python tools/neck_lens.py look FILE.npz      looks around in steps of 10 degrees, about half a minute
    .venv/bin/python tools/neck_lens.py settle FILE.npz    works it out, a minute or two; moves nothing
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
from teddypi.motion.neck import CALIBRATION, axes, pan_tilt

EYE = np.array([0.0, -0.013, 0.028])  # his lens, from where the axes of his neck cross (right, down, ahead: place.py)
RIM = 300.0  # pixels from the middle of the picture
HELD = .8, .9, .95, 1.05, 1.1, 1.25  # how much worse is it with f so many times as large?
LOOKS = [(0, -25), (0, -15), (0, -5), (0, 5), (10, 5), (10, -5), (0, -5), (-10, -5), (-10, 5), (0, 5), (0, 0)]


def rot(v):
    return cv2.Rodrigues(np.asarray(v, float))[0]


def rays(px, lens, mid):
    """Pixels -> directions, for a lens that is told as: so many radians out for so many pixels out."""
    f, a1, a2 = lens
    d = px - mid
    r = np.maximum(1e-9, np.hypot(d[:, 0], d[:, 1]))
    s = (r / RIM) ** 2
    out = r / f * (1 + a1 * s + a2 * s * s)
    return np.c_[np.sin(out)[:, None] * d / r[:, None], np.cos(out)]


def out_deg(lens, r):
    s = (r / RIM) ** 2
    return math.degrees(r / lens[0] * (1 + lens[1] * s + lens[2] * s * s))


def as_kept(matrix, dist):
    """The stored lens data told in the same way (fitted up to 330 pixels from the middle), and how well that fits."""
    turn = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    px = np.concatenate([np.c_[r * np.cos(turn), r * np.sin(turn)] for r in np.arange(10, 331, 10)]) + matrix[:2, 2]
    many = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 200, 1e-10)
    flat = cv2.undistortPoints(px.reshape(-1, 1, 2), matrix, dist, None, None, None, many).reshape(-1, 2)
    d = px - matrix[:2, 2]
    r, a = np.hypot(*d.T), np.arctan(np.hypot(*flat.T))
    ok = np.isfinite(a) & (a < math.radians(60))
    r, a = r[ok], a[ok]
    s = (r / RIM) ** 2
    x, *_ = np.linalg.lstsq(np.c_[r, r * s, r * s * s], a, rcond=None)
    lens = np.array([1 / x[0], x[1] / x[0], x[2] / x[0]])
    return lens, float(np.degrees(np.abs(r / lens[0] * (1 + lens[1] * s + lens[2] * s * s) - a)).max())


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


def misses(par, pairs, mid, fixed=None, near=3.0):
    """For every point of every pair by how many pixels it is not where a turn alone puts it. How near a thing is doesn't
    count: the lens sits 3 cm from the axes of the neck, so what is near moves a little more."""
    lens = fixed if fixed is not None else par[:3]
    own = 0 if fixed is not None else len(par) % 3 + 3  # f, a1, a2, and the middle of the picture if that is free too
    if own == 5:
        mid = par[3:5]
    turns = [np.eye(3)] + [rot(v) for v in par[own:].reshape(-1, 3)]
    out = []
    for i, j, p, q in pairs:
        a, b = rays(p, lens, mid), rays(q, lens, mid)
        there = a @ (turns[i].T @ turns[j])  # where the point should be if it were far away
        shift = turns[j].T @ (turns[i] @ EYE - turns[j] @ EYE)
        side = shift - (there @ shift)[:, None] * there
        miss = b - there
        much = np.clip((miss * side).sum(1) / np.maximum(1e-12, (side * side).sum(1)), 0, near)
        out.append(lens[0] * (miss - much[:, None] * side))
    return np.concatenate(out)


def fit(par, pairs, mid, fixed=None, hold_f=None, soft=1.0, rounds=40):
    """The least misses, where a point that is off by far more than a pixel hardly counts."""
    def run(x):
        full = np.r_[hold_f, x] if hold_f is not None else x
        return misses(full, pairs, mid, fixed)

    x = par[1:] if hold_f is not None else par
    lam, e = 1e-3, run(x)
    cost = np.log1p((e**2).sum(1) / soft**2).sum()
    for _ in range(rounds):
        w = 1 / (1 + (e**2).sum(1) / soft**2)
        J = np.empty((e.size, len(x)))
        for k in range(len(x)):
            h = 1e-3 if hold_f is None and fixed is None and (k == 0 or len(x) % 3 == 2 and k in (3, 4)) else 1e-6
            y = x.copy()
            y[k] += h
            J[:, k] = ((run(y) - e) / h).ravel()
        W = np.repeat(w, 3)
        A, g = J.T @ (J * W[:, None]), J.T @ (e.ravel() * W)
        for _ in range(8):
            y = x - np.linalg.solve(A + lam * np.diag(np.diag(A)), g)
            e2 = run(y)
            cost2 = np.log1p((e2**2).sum(1) / soft**2).sum()
            if cost2 < cost:
                done = cost - cost2 < 1e-7 * cost
                x, e, cost, lam = y, e2, cost2, lam / 5
                break
            lam *= 5
        else:
            break
        if done:
            break
    return (np.r_[hold_f, x] if hold_f is not None else x), e, cost


def settle(pairs, told, matrix, dist):
    """told: (pan, tilt) of each look."""
    mid, (kept, off), linked = np.array(matrix[:2, 2]), as_kept(matrix, dist), {0}
    for _ in told:
        linked |= {j for i, j, *_ in pairs if i in linked} | {i for i, j, *_ in pairs if j in linked}
    if len(linked) < len(told):
        sys.exit(f"only {len(linked)} of {len(told)} looks hang together: more light, or a room with more in it")
    n, found = sum(len(p) for *_, p, _ in pairs), {}
    print(f"{len(pairs)} pairs of looks, {n} points; the stored lens: f {kept[0]:.0f}, told in my way within {off:.2f} degrees")
    start = np.concatenate([cv2.Rodrigues(axes(*told[0]).T @ axes(*t))[0].ravel() for t in told[1:]])

    def how(e, cost):
        d = np.linalg.norm(e, axis=1)
        return f"half of all points within {np.median(d):.2f} px, {100 * np.mean(d < 1):.0f} % within one, cost {cost / n:.3f}"

    def against(lens):
        return ", ".join(f"{r} px {out_deg(lens, r):.1f}/{out_deg(kept, r):.1f} = {out_deg(lens, r) / out_deg(kept, r):.3f}"
                         for r in (100, 200, 300))

    for name, times in (("the lens as stored", 1.0), ("if every angle were 0.8 of that", 0.8), ("if 1.25 of that", 1.25)):
        x, lens = start, kept / (times, 1, 1)
        for soft in (30.0, 6.0, 1.0):  # the head may have gone a third further than it was told: first the turns alone
            x, e, cost = fit(x, pairs, mid, fixed=lens, soft=soft)
        found[times] = np.r_[lens, x]
        print(f"{name}: {how(e, cost)}")
    x, e, cost = min((fit(found[t], pairs, mid) for t in (1.0, 0.8)), key=lambda f: f[2])
    print(f"as I find it: f {x[0]:.0f}, {how(e, cost)}; degrees from the middle, mine/stored: {against(x)}")
    y, e, cost = fit(np.r_[x[:3], mid, x[3:]], pairs, mid)
    print(f"with another middle of the picture, {y[3]:.0f} {y[4]:.0f} (stored {mid[0]:.0f} {mid[1]:.0f}): f {y[0]:.0f}, "
          f"{how(e, cost)}; {against(y)}")
    held = [(f, fit(np.r_[f, x[1:]], pairs, mid, hold_f=f, rounds=12)[2] / n) for f in x[0] * np.array(HELD)]
    print("how sure that is, the cost with f held at " + ", ".join(f"{f:.0f}: {c:.3f}" for f, c in held))
    for name, turns in (("the lens as I find it", x[3:]), ("the lens as stored", found[1.0][3:])):
        at = [told[0]] + [pan_tilt(axes(*told[0]) @ rot(v)) for v in turns.reshape(-1, 3)]
        went = [(axis, t1[k] - t0[k], a1[k] - a0[k]) for t0, t1, a0, a1 in zip(told, told[1:], at, at[1:])
                for k, axis in enumerate(("pan", "tilt")) if abs(t1[k] - t0[k]) > 3]
        print(f"with {name}, told -> went: " + "  ".join(f"{axis} {t:+.1f} -> {w:+.1f} ({w / t:.2f})" for axis, t, w in went))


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
            settle(*read(sys.argv[2]), kept["mtx_array"], kept["dist_array"])
