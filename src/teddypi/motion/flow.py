"""How a move with "flow" gets from pose to pose (lab/moves.py): every joint glides through the angles named for it.

Between two of them it never goes beyond either, and it stops only where it turns back or stays: Fritsch and Butland's
monotone cubic. It begins and ends at rest. A joint that a pose does not name is on its way to the next one that does,
so an arm can lead and the body follow.
"""

from __future__ import annotations


def curve(knots: list[tuple[float, float]], times: list[float]) -> list[float]:
    """The smooth way through knots (time, value) at these times, both in order."""
    long = [b[0] - a[0] for a, b in zip(knots, knots[1:])]
    steep = [(b[1] - a[1]) / t for a, b, t in zip(knots, knots[1:], long)]
    through = [0.0] * len(knots)  # how steep it is at each knot
    for i in range(1, len(knots) - 1):
        if steep[i - 1] * steep[i] > 0:
            before, after = 2 * long[i] + long[i - 1], long[i] + 2 * long[i - 1]
            through[i] = (before + after) / (before / steep[i - 1] + after / steep[i])
    out, i = [], 0
    for t in times:
        while i < len(long) - 1 and t > knots[i + 1][0]:
            i += 1
        x = (t - knots[i][0]) / long[i]
        bend = through[i] * (1 - x) ** 2 - through[i + 1] * x * (1 - x) + steep[i] * x * (3 - 2 * x)
        out.append(knots[i][1] + long[i] * x * bend)
    return out


def glide(steps: list[tuple[int, dict[int, float]]], start: dict[int, float],
          every_ms: int) -> list[tuple[int, dict[int, float], bool]]:
    """Frames on the way from `start` through these steps (ms, the joints named there): (ms, all joints, whether a step
    ends here). After its last step a joint stays."""
    now, ends, knots = 0, [0], {j: [(0, v)] for j, v in start.items()}
    for ms, pose in steps:
        now += ms
        ends.append(now)
        for j, v in pose.items():
            knots[j].append((now, v))
    for way in knots.values():
        if way[-1][0] < now:
            way.append((now, way[-1][1]))
    times = [0]
    for a, b in zip(ends, ends[1:]):
        n = max(1, round((b - a) / every_ms))
        times += [a + round((b - a) * i / n) for i in range(1, n + 1)]
    ways = {j: curve(way, times) for j, way in knots.items()}
    return [(times[i] - times[i - 1], {j: way[i] for j, way in ways.items()}, times[i] in ends)
            for i in range(1, len(times))]
