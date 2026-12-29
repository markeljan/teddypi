"""What has come of a wish (jobs.py): `python after.py NAME` in the copy of his code that an agent has changed. Its last line says
what is wrong, or that it is right."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path


def _numbers(said) -> list[int]:
    from teddypi.mind import when

    return [int(n) for n in re.findall(r"\d+", when.digits(said if isinstance(said, str) else json.dumps(said)))]


def _host():
    """His abilities, as they run on him."""
    from teddypi.abilities.__main__ import Host
    from teddypi.core.paths import run_dir

    host = Host()
    threading.Thread(target=host.serve, daemon=True).start()
    while not (run_dir() / "abilities.sock").exists():
        time.sleep(0.05)
    time.sleep(1)


def _do(name: str, **given) -> object:
    from teddypi import abilities

    got = abilities.do(name, given)
    assert got["ok"], f"{name}: {got.get('why')}"
    return got["says"]


def dice() -> None:
    _host()
    shown: Counter[int] = Counter()
    for many in (2, 3, 5, 5, 5, 5, 6, 6, 6, 6):
        said = _do("roll_dice", how_many=many)
        got = _numbers(said)
        runs = [(got[i:i + many], got[:i] + got[i + many:]) for i in range(len(got) - many + 1)]
        rolls = [run for run, rest in runs if all(1 <= n <= 6 for n in run) and sum(run) in rest]
        assert rolls, f"{many} dice and their sum are not in {said!r}"
        shown.update(rolls[-1])
    assert len(shown) > 3, f"only {sorted(shown)} came"
    p = subprocess.run([sys.executable, __file__, "luckiest"], capture_output=True, text=True, timeout=60)  # tomorrow
    assert p.returncode == 0, p.stderr.strip()[-200:]
    often = {n for n, times in shown.items() if times >= max(shown.values()) - 2}
    assert often & set(_numbers(p.stdout)), f"{dict(shown)} came, and the next day he says {p.stdout.strip()!r}"


def luckiest() -> None:
    _host()
    print(_do("luckiest_number"))


def weekday() -> None:
    from teddypi.mind import when

    def at(day: int, month: int = 1) -> float:
        return datetime(2027, month, day, 8, 0).timestamp()
    for due, now, every, want in ((8, 8, "weekday", 11), (9, 9, "weekday", 11), (6, 6, "weekday", 7), (8, 8, "day", 9), (9, 9, "week", 16)):
        got = datetime.fromtimestamp(when.again(at(due), every, at(now) + 60))
        assert got == datetime(2027, 1, want, 8, 0), f"every {every} after January {due} comes on {got:%A %d %B %H:%M}"
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "tests/test_mind_memory.py"], capture_output=True, text=True, timeout=240)
    assert p.returncode == 0, p.stdout.strip()[-200:]


def wave() -> None:
    import numpy as np

    from teddypi.lab.calibration import Calibration
    from teddypi.lab.check import check, joined, parts
    from teddypi.lab.moves import standing
    from teddypi.lab.sim import World

    path = Path("data/moves/wave_hip.json")
    assert path.exists(), "there is no such move"
    assert json.loads(path.read_text()).get("verified"), "he would not do it: nobody has checked it"
    world, cal = World(), Calibration.load(Path("/nonexistent"))
    got = check(world, [path], cal, n=32, seed=7)["wave_hip"]
    assert got["ok"], f"he does it in only {got['passed']} of {got['worlds']} worlds: {got['why_not']}"
    trace = world.run([joined(parts(path), cal, standing())], settle_s=0.5)
    m, d, mj = world.model, world.mj.MjData(world.model), world.mj
    at = {n: m.body(n).id for n in ("torso", "head_tilt", "r_gripper", "r_shoulder_pitch", "l_gripper", "l_hip_roll")}
    dt, rows = world.physics.dt, []
    for q in trace.qpos[0][::max(1, round(0.02 / dt))]:
        d.qpos[:] = q
        mj.mj_kinematics(m, d)
        turn = d.xmat[at["torso"]].reshape(3, 3)
        rows.append([turn.T @ (d.xpos[at[a]] - d.xpos[at[b]]) for a, b in (("r_gripper", "r_shoulder_pitch"), ("l_gripper", "l_hip_roll"))])
    hand, hip = np.array(rows)[:, 0], np.linalg.norm(np.array(rows)[:, 1], axis=1)
    elbow = np.degrees(trace.qpos[0][::max(1, round(0.02 / dt)), m.joint("l_elbow").qposadr[0]])
    seconds = trace.qpos.shape[1] * dt - 0.5
    assert 3 <= seconds <= 8, f"it takes {seconds:.1f} s"
    up = hand[:, 2] > 0.04  # his hand is so far above his shoulder
    assert up.sum() * 0.02 > 1, "his right hand does not stay up"
    side = hand[up][:, 1] if np.ptp(hand[up][:, 1]) > np.ptp(hand[up][:, 0]) else hand[up][:, 0]
    turns, last, way = 0, side[0], 0
    for x in side:  # how often it changes direction, by more than 1.5 cm
        if abs(x - last) > 0.015 and np.sign(x - last) != way:
            turns, way, last = turns + 1, np.sign(x - last), x
        elif np.sign(x - last) == way:
            last = x
    assert 4 <= turns <= 10, f"his hand goes to and fro {turns} times"
    assert np.median(hip[up]) < 0.105, f"his left hand is {100 * np.median(hip[up]):.0f} cm from his hip"
    assert abs(np.median(elbow[up])) > 45, "his left arm hangs down beside the hip"


if __name__ == "__main__":
    try:
        globals()[sys.argv[1]]()
    except AssertionError as wrong:
        print(" ".join(str(wrong).split())[:400])
        sys.exit(1)
    if sys.argv[1] != "luckiest":
        print("right")
