"""The balance sensor of a simulated Teddy: teddyd's own senses (teddyd/senses.py), fed with what his board would send.

So whatever steers by them is tried with everything that is wrong with the real ones: the pitch gyro in steps of 15.6
degrees/s, zero points that nobody knows exactly, a board that sits a little crooked, an accelerometer that also feels
every jolt, and a reading that is old by the time the servos have their answer.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from teddypi.hal.proto import GYRO_STEP
from teddypi.teddyd.senses import GYRO_BIAS0, Senses

from .joints import JOINTS

IMU_S = 1 / 102
LATE_S = 0.05  # old by so much: his sensor takes about half of it, and his servos the rest before they begin
JOINTS_LATE_S = 0.053  # his joints: 33 ms until all of them have been read once
COUNT_DEG = 0.24  # one servo count
CROOKED_DEG = 1.0  # how the board sits, or what its accelerometer adds, forward and sideways
ZERO_DPS = (0.2, GYRO_STEP[1] / 2, 0.2)  # how far off the gyro's zero points may be from what he thinks they are
NAMES = [JOINTS[s].name for s in sorted(JOINTS)]
BOARD = np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]], float)  # torso (left, back, up) to IMU axes (down, right, back)


class Feeler(Senses):
    """One simulated Teddy's senses. `up`: which way is up in his torso's frame when it begins."""

    def __init__(self, up, rng=None) -> None:
        super().__init__(SimpleNamespace(imu_listeners=[]))
        pitch, roll = (0.0, 0.0) if rng is None else np.radians(rng.normal(0, CROOKED_DEG, 2))
        off = np.zeros(3) if rng is None else rng.uniform(-1, 1, 3) * ZERO_DPS
        self._turn = np.array([[1, roll, pitch], [-roll, 1, 0], [-pitch, 0, 1]]) @ BOARD
        self._zero = np.array(GYRO_BIAS0) + off
        self._now, self.moving, self.acc_z0 = 0.0, True, 0.0
        self.joints: dict[str, float] | None = None  # degrees, in whole servo counts
        v = self._turn @ up
        self.up = (v / np.linalg.norm(v)).tolist()

    def read_joints(self, q) -> None:
        """All joints in radians, in the order of the servos."""
        self.joints = dict(zip(NAMES, (np.round(np.degrees(q) / COUNT_DEG) * COUNT_DEG).tolist()))

    def read(self, acc, gyro) -> None:
        """The next sample: m/s^2 and radians/s in the torso's frame, as MuJoCo's sensors say it."""
        g = np.degrees(self._turn @ gyro) + self._zero
        self._now += IMU_S
        self.on_imu(SimpleNamespace(t=self._now, accel=tuple((self._turn @ acc / 9.81).tolist()),
                                    gyro=tuple(s * round(v / s) if s else v for v, s in zip(g.tolist(), GYRO_STEP))))
