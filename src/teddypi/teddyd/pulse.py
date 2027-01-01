"""His pulse: one row a minute about his battery, his warmth and his computer, in a file that survives a power cut.

When he falls silent the last rows say what came before: an empty battery, heat, a full memory, a loose network cable.
And when his charging cable is in but the battery goes down all the same, he says so himself.

The board tells only the voltage. From how it goes he knows when he lives on his battery alone and for how many minutes he can
still walk on it (`Pulse.left`). He asks for his charger in time, and when he has it again, whether to mind his cables. Switched
on with his charger in he asks that too, but only once until the cable limit has been on again.

The rows also tell him how his memory card is. When it is full, or takes nothing any more as cards do at their end, he says so
while his human can still save a copy of him (core/backup.py), and goes on moving and talking without it.

`cut_off` is for the moment when nobody answers him over the network: whether it is his own cable, which whoever stands
beside him can mend.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import math
import mmap
import os
import shutil
import statistics
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple

import numpy as np

from teddypi.core.paths import user_dir

log = logging.getLogger("teddypi.teddyd")
SAMPLES, SAMPLE_S = 30, 2.0  # one row a minute
KEEP_BYTES = 300_000  # twice this much is kept, about eight days
HEAD = "time,volts,volts_per_hour,servo_c,computer_c,load,free_mb,network,rested"
LOOK_BACK_S, LEAST_S = 2400, 1500  # how his battery changes, from the minutes at rest out of the last 40, at least 25 apart
NOT_CHARGING = -0.12  # volts an hour. His computer alone takes about 0.25 when nothing charges him
NOT_FULL_V = 12.3  # above this a charger may have stopped because he is full
AGAIN_S = 3 * 3600
# His battery alone: volts at rest, and how many minutes until 10.9 V (2026-12-29, while somebody played with him)
LASTS = (10.0, 10.5, 10.9, 11.1, 11.23, 11.41, 11.6, 11.72, 11.92, 12.08, 12.6), (-45, -20, 0, 10, 16, 26, 33, 41, 56, 71, 120)
GIVES_V = 0.2  # a step draws it down by so much, so a walk ends that far above his battery's limit (`body.EVERYDAY_MV`)
ALONE_V, CHARGER_V = 12.2, 12.4  # alone it never shows more, and on the charger never less once it is full
JUMP_V = 0.15  # so much more it shows as soon as the charger is in (0.23 to 0.33); alone it never rose by more than 0.02
CALM, WHILE_S, FEWEST = 5, 1800, 6  # samples at rest that make a minute count, and the minutes that tell the pace
SLOW, FAST = 0.4, 2.0  # of that day's pace: any slower, and something charges him or nobody can tell yet; no faster than that
IN_TIME_MIN = 15  # so long before his battery is too low to walk he asks for his charger
DAY = 1440  # rows
ROOM = 500 << 20  # bytes left on his memory card: with less it is as good as full
FULL = "My memory card is nearly full, and then I can't write anything down any more. Shall I make room on it?"
AT_ITS_END = ("My memory card takes nothing new any more, so whatever I learn now I forget when I'm switched off. Please save "
              "a copy of me from my page, and give me a new card.")
LOOSE = "I can't reach my mind. My network cable has come out. Can you push it back in?"
STUCK = "I can't reach my mind. My network has stopped. Can you pull out my network cable, and push it back in?"


class Now(NamedTuple):
    battery_mv: int | None
    servo_c: int | None
    rests: bool  # motors off and nothing to do: they would bend the battery's voltage
    plugged_in: bool  # as far as he was told
    least_mv: int = 10_900  # below this he makes no moves


class Pulse:
    def __init__(self, path: Path, look: Callable[[], Now], warn: Callable[[str, str], None]) -> None:
        self.path, self.look, self.warn = path, look, warn  # warn: what he says, and what kind of news that is
        self.rested: deque[tuple[float, float]] = deque()  # (when, volts) of the minutes at rest
        self.per_hour: float | None = None  # volts; + = he is being charged
        self.draining = False  # plugged in, and his battery goes down all the same
        self.warned = -1e9
        self.calm: deque[tuple[float, float]] = deque()  # (when, volts) of the last minutes, while he rested in them
        self.ends: float | None = None  # when he can walk no longer on his battery alone
        self.told = math.inf  # ... for so many minutes he has said that already
        self.new = True  # he has just been started, and doesn't know yet whether his charger is in
        self.asked = path.with_name("cables-asked")  # it is there once he has asked, until he minds his cables again
        self.sent: dict[str, str] = {}  # what each network port had sent a minute ago
        self.card, self.card_t, self.lost = "", -math.inf, 0  # what is wrong with it, when he said so, rows it has not kept
        self._over = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="pulse", daemon=True).start()

    def close(self) -> None:
        self._over.set()

    def _run(self) -> None:
        seen = []
        while not self._over.wait(SAMPLE_S):
            try:
                seen.append(self.look())
                if len(seen) == SAMPLES:
                    minute, seen = seen, []
                    self.beat(time.monotonic(), minute)
            except Exception:
                log.exception("pulse")

    def beat(self, now: float, minute: Sequence[Now]) -> None:
        known, last, rested = [s.battery_mv for s in minute if s.battery_mv], minute[-1], all(s.rests for s in minute)
        if last.plugged_in:
            with contextlib.suppress(OSError):
                self.asked.unlink()
        volts = statistics.median(known) / 1000 if known else None
        if rested and volts:
            self.rested.append((now, volts))
        while self.rested and now - self.rested[0][0] > LOOK_BACK_S:
            self.rested.popleft()
        self.per_hour = trend(self.rested)
        self.card = self._writes(volts, last.servo_c, rested)
        if self.card and now - self.card_t > 60 * DAY:
            self.card_t = now
            self.warn(self.card, "card")
        self.draining = bool(last.plugged_in and volts and volts < NOT_FULL_V
                             and self.per_hour is not None and self.per_hour < NOT_CHARGING)
        if self.draining and now - self.warned > AGAIN_S:
            self.warned = now
            self.warn(f"I am plugged in, but my battery is still going down. It is at {volts:.1f} volts. "
                      "Can you look at my charger?", "charger")
        if len(calm := [s.battery_mv for s in minute if s.battery_mv and s.rests]) >= CALM:
            self._lasts(now, statistics.median(calm) / 1000, last)

    def _lasts(self, now: float, volts: float, last: Now) -> None:
        self.calm.append((now, volts))
        while now - self.calm[0][0] > WHILE_S:
            self.calm.popleft()
        seen, pace = [v for _, v in self.calm], None
        if len(seen) >= FEWEST:
            pace = -statistics.linear_regression([t / 60 for t, _ in self.calm], [lasts(v) for v in seen]).slope
        if volts > CHARGER_V or min(seen[-2:]) > min(seen) + JUMP_V or pace is not None and pace < -SLOW:
            if not last.plugged_in and (self.ends is not None or self.new and not self.asked.exists()):
                self.warn(f"I have my charger{'' if self.ends is None else ' again'}, but I don't mind my cables just now. "
                          "Shall I mind them again?", "battery")
                with contextlib.suppress(OSError):
                    self.asked.touch()
            self.ends, self.told, self.new = None, math.inf, False
        elif volts < ALONE_V and (self.ends is not None or max(seen) > CHARGER_V or pace is not None and pace > SLOW):
            if max(seen) > CHARGER_V:  # the charger has just come out, and how the volts fell then says nothing about the pace
                self.calm, pace = deque(list(self.calm)[-1:]), None
            self.new = False
            pace = 1 + ((pace or 1) - 1) * min(1.0, 60 * len(self.calm) / WHILE_S)  # few minutes say little about it
            minutes = max(0.0, lasts(volts) - lasts(last.least_mv / 1000 + GIVES_V)) / min(FAST, max(SLOW, pace))
            self.ends, left = now + 60 * minutes, round(minutes)
            if left <= (at := 0 if left < 1 else IN_TIME_MIN) < self.told:
                self.told = at
                self.warn(("My battery is too low for me to walk now." if left < 1 else
                           f"My battery is going down. I can walk for {about(left)} more.")
                          + f" Can you {'look at' if last.plugged_in else 'plug in'} my charger?", "battery")

    def left(self, now: float | None = None) -> int | None:
        """So many minutes he can still walk on his battery alone. None: something charges him, or it is too early to tell."""
        ends = self.ends
        return None if ends is None else max(0, round((ends - (time.monotonic() if now is None else now)) / 60))

    def _writes(self, *row) -> str:
        """The next row, and what is wrong with the card: nothing as a rule."""
        try:
            self.lost = 0 if self._write(*row) else self.lost + 1
            if self.lost < 3:
                return FULL if shutil.disk_usage(self.path.parent).free < ROOM else ""
            return AT_ITS_END
        except OSError as e:
            log.warning("pulse: %s", e)
            return {errno.ENOSPC: FULL, errno.EROFS: AT_ITS_END, errno.EIO: AT_ITS_END}.get(e.errno, "")

    def _write(self, volts: float | None, servo_c: int | None, rested: bool) -> bool:
        """False: the card has not kept it."""
        before, self.sent = self.sent, ports()
        network = "+".join(p + " stuck" * (before.get(p) == n) for p, n in sorted(self.sent.items())) or "none"
        row = (time.strftime("%Y-%m-%dT%H:%M:%S%z"), volts and f"{volts:.3f}", self.per_hour and f"{self.per_hour:.2f}",
               servo_c, *computer(), network, int(rested))
        if self.path.exists() and self.path.stat().st_size > KEEP_BYTES:
            os.replace(self.path, self.path.with_suffix(".old.csv"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            if not f.tell():
                f.write(HEAD + "\n")
            f.write(line := ",".join("" if x is None else str(x) for x in row) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return on_card(self.path, line.encode())


def on_card(path: Path, line: bytes) -> bool:
    """Whether this last line of it is on the card itself, and not only in the computer's memory. At their end many cards say
    yes to everything and keep nothing of it: he would be the Teddy of that day again at each start, and never know."""
    try:
        with (open(path, "rb", buffering=0, opener=lambda name, flags: os.open(name, flags | os.O_DIRECT)) as f,
              mmap.mmap(-1, 8192) as part):
            f.seek(max(0, os.fstat(f.fileno()).st_size - len(line)) // 4096 * 4096)
            return line in part[:f.readinto(part)]
    except (OSError, AttributeError):  # not every file system can be read like that, and no Mac
        return True


def lasts(volts: float) -> float:
    return float(np.interp(volts, *LASTS))


def about(minutes: int) -> str:
    """As people say it, because he does not know it any better."""
    return "a minute" if minutes < 2 else f"about {minutes if minutes < 8 else 5 * round(minutes / 5)} minutes"


def trend(points: Sequence[tuple[float, float]]) -> float | None:
    """Volts an hour through (seconds, volts), or None while they say too little."""
    if len(points) < 12 or points[-1][0] - points[0][0] < LEAST_S:
        return None
    return 3600 * statistics.linear_regression(*zip(*points)).slope


def read(path: Path | str) -> str:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def ports() -> dict[str, str]:
    """The network ports that are up, with the packets each has sent. One that sent none for a whole minute is stuck: a
    Raspberry Pi 5's does that now and then (provision/files/teddypi-net-check)."""
    return {p.name: read(p / "statistics/tx_packets") for p in Path("/sys/class/net").glob("*")
            if p.name != "lo" and read(p / "operstate") == "up"}


def cut_off(path: Path | None = None) -> str:
    """What he says when nobody answers him and it is his own cable: LOOSE, STUCK, or nothing when that is not to blame. Only
    a cable that was in within the last day has come out: he may as well live on Wi-Fi."""
    try:
        rows = (path or user_dir() / "pulse.csv").read_text().splitlines()[-DAY:]
    except OSError:
        return ""
    seen = [row.split(",")[HEAD.split(",").index("network")] for row in rows if row.count(",") == HEAD.count(",")]
    if cables := [p for p in ports() if p.startswith("e")]:
        return STUCK if seen and all(f"{p} stuck" in seen[-1] for p in cables) else ""
    return LOOSE if any(s.startswith("e") for s in seen) else ""


def computer() -> tuple[float | None, float, int | None]:
    """Degrees C, load, free memory in MB."""
    heat = read("/sys/class/thermal/thermal_zone0/temp")
    memory = dict(line.split(":") for line in read("/proc/meminfo").splitlines() if ":" in line)
    free = int(memory["MemAvailable"].split()[0]) // 1024 if "MemAvailable" in memory else None
    return round(int(heat) / 1000, 1) if heat else None, round(os.getloadavg()[0], 2), free
