"""A simulated Teddy lives through rough minutes: moves cut short, storms of requests, stops, shoves, being laid on the floor,
moves of his own, practice, programs that are killed. It says what was not as it should be (exit code 1).

    uv run python tools/endurance.py [--minutes 4] [--seed 1] [--world soft=0.9 ahead=5]

What goes wrong only now and then, or after days, shows here within minutes. On 2026-12-24 it found connections to teddyd
that nobody closed, memory that nobody gave back, and moves he refused because his arms were somewhere else. Two or three
seeds side by side see more than one long run. Whatever happens, this has to hold:

- a stop is obeyed, no joint gets a new target while it is latched, and the latch outlives a crash of teddyd
- the motors are off soon after the last move, also after one that was broken off (he holds on, on one leg for instance,
  but here only for seconds), and the senses never stand still
- he gets up after a shove, and when he is asked to after he was laid down
- every program runs on, with as many threads and open files as at the beginning, and hardly more memory
"""

import argparse
import collections
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO, BIN = Path(__file__).resolve().parents[1], Path(sys.executable).parent
HOLDS_ON_S = 10  # so long he holds on at most after a stop in the middle of a step: usually it is two minutes
IDLE_S = 25  # motors on for so long with nothing to do are forgotten
STILL_S = 0.6  # the feed has a new row every 10 ms
MORE_MB, MORE = {"teddyd": 30, "lab": 120}, 8  # memory, and threads or files, that a program may have in addition at the end


def until(what, seconds: float = 30, every: float = 0.05):
    """What it returns as soon as that is something, or None. A program that is just starting refuses the first calls."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if got := what():
                return got
        except (RuntimeError, OSError, ValueError):
            pass
        time.sleep(every)
    return None


def plain(text) -> str:
    return re.sub(r"[\d.]+", "#", str(text))[:110]


class Life:
    def __init__(self, seed: int, world: list[str], folder: Path) -> None:
        self.rng, self.folder, self.began = random.Random(seed), folder, time.monotonic()
        self.wrong, self.answers, self.did = collections.Counter(), collections.Counter(), collections.Counter()
        self.doing, self.programs, self.crash = collections.deque(maxlen=6), {}, False
        self.commands = {
            "teddyd": [sys.executable, "-m", "teddypi.teddyd.server", "--sim", *(["--world", *world] if world else [])],
            "lab": [BIN / "teddypi-lab", "serve", "--host", "127.0.0.1", "--port", str(8800 + seed % 100)],
            "dream": [BIN / "teddypi-lab", "dream"]}

    def say(self, *words) -> None:
        print(f"{time.monotonic() - self.began:6.1f}", *words, flush=True)

    def bad(self, what: str, *more) -> None:
        self.wrong[what] += 1
        if self.wrong[what] <= 3:
            self.say("WRONG:", what, *more, "| after", ", ".join(self.doing))

    # ---- his programs -----------------------------------------------------------------------------------------------

    def start(self, name: str) -> None:
        (self.folder / f"{name}.sock").unlink(missing_ok=True)
        with open(self.folder / f"{name}.log", "a") as log:
            self.programs[name] = subprocess.Popen(self.commands[name], cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
        up = {"teddyd": lambda: self.state()["posture"], "lab": lambda: self.lab.call("moves", timeout=3)}.get(name)
        if up and not until(up, 60):
            self.bad(f"{name} does not start")

    def kill(self, name: str, how=signal.SIGKILL) -> None:
        self.programs[name].send_signal(how)
        self.programs[name].wait(20)

    def needs(self) -> dict:
        out = {}
        for name, p in self.programs.items():
            proc = Path(f"/proc/{p.pid}")
            mb = int(re.search(r"VmRSS:\s+(\d+)", (proc / "status").read_text())[1]) // 1024
            out[name] = {"MB": mb, "threads": len(os.listdir(proc / "task")), "files": len(os.listdir(proc / "fd"))}
        return out

    # ---- what he is asked for ---------------------------------------------------------------------------------------

    def state(self) -> dict:
        from teddypi.teddyd.client import TeddydClient

        return TeddydClient().state(fresh=True)  # a new connection each time, as his voice does it

    def ask(self, what, *args, **kw):
        try:
            got = what(*args, **kw)
        except (RuntimeError, ValueError) as e:
            self.answers[plain(e)] += 1
            return None
        if isinstance(got, dict) and got.get("state") not in (None, "done", "queued", "running"):
            self.answers[f"{got.get('skill')} {got['state']}: {plain(got.get('error') or '')}"] += 1
        return got

    def move(self, wait: bool = True):
        move = self.rng.choice([m for m in self.body.moves() if m["ok"]])["name"]
        self.doing.append(move)
        return self.ask(self.body.act, move, count=self.rng.randint(1, 3), wait=wait, timeout=100)

    def begin(self) -> None:
        """A move, and then a moment somewhere in the middle of it."""
        self.move(wait=False)
        time.sleep(self.rng.uniform(0.02, 3))

    def rest(self) -> None:
        def limp() -> bool:
            s = self.state()
            return not s["busy"] and s["torque_on"] == 0

        if not until(limp, 90, 0.2):
            self.bad("he does not come to rest", {k: self.state()[k] for k in ("busy", "job", "torque_on", "posture")})

    def a_move(self) -> None:
        self.move()
        if self.rng.random() < 0.5:
            self.rest()

    def cut_short(self) -> None:
        self.begin()
        self.move()

    def a_storm(self) -> None:
        def many() -> None:
            for _ in range(6):
                self.move(wait=False)
                time.sleep(self.rng.uniform(0, 0.4))

        askers = [threading.Thread(target=many, daemon=True) for _ in range(3)]
        for t in askers:
            t.start()
        for t in askers:
            t.join(60)
        if any(t.is_alive() for t in askers):
            self.bad("a storm of requests hangs")
        self.rest()

    def a_stop(self) -> None:
        self.begin()
        self.body.stop()
        if not until(lambda: not self.state()["busy"], 0.2, 0.01):
            self.bad("busy after a stop", self.state()["job"])
        self.rest()

    def a_latched_stop(self) -> None:
        self.begin()
        self.body.stop(latch=True)
        time.sleep(self.rng.uniform(0.5, 2))
        if self.rng.random() < 0.6:
            self.push(9)
            time.sleep(5)
        if self.rng.random() < 0.3:
            self.teddyd_crashes()
        s = self.state()
        if not s["stop_latched"] or s["busy"]:
            self.bad("a latched stop is not kept", {k: s[k] for k in ("stop_latched", "busy", "job")})
        if (self.ask(self.body.act, "wave", wait=True, timeout=30) or {}).get("state") == "done":
            self.bad("he moved although he was stopped")
        self.body.unlatch()
        self.gets_up()

    def push(self, newton: float) -> None:
        from teddypi.core import bus

        self.doing.append("shoved")
        bus.publish("sim.push", {"n": newton, "deg": self.rng.uniform(-180, 180)})

    def a_shove(self) -> None:
        self.ask(self.body.act, "stand", wait=True, timeout=100)  # after a stop he stays down until he is asked for a move
        stood = self.state()["posture"] == "standing"
        if moving := self.rng.random() < 0.5:  # it may be one that ends on the floor
            self.begin()
        self.push(self.rng.uniform(5, 11))
        time.sleep(6)
        self.rest()
        if stood and not moving and self.state()["posture"] == "lying" and not self.had_enough():
            self.bad("he stays on the floor after a shove", self.state()["tilt_deg"])

    def had_enough(self) -> bool:
        """After five falls in ten minutes he says that he stays down, until somebody asks him for something."""
        from teddypi.core import bus

        return any(ev.data.get("kind") == "fall" for ev in bus.recent("warn", max_age_s=10))

    def laid_down(self) -> None:
        from teddypi.core import bus

        self.rest()
        how = self.rng.choice(["on_back", "face_down", "on_side", "standing"])
        self.doing.append(how)
        bus.publish("sim.place", {"start": how})
        time.sleep(4)
        self.gets_up()

    def gets_up(self) -> None:
        self.ask(self.body.act, "stand", wait=True, timeout=100)
        self.rest()
        if self.state()["posture"] != "standing":
            self.bad("he does not get up", self.state()["posture"])

    def gestures_by_the_way(self) -> None:
        for _ in range(3):
            self.ask(self.body.aside, self.rng.choice(self.body.asides()))
            time.sleep(self.rng.uniform(0.3, 2))

    def looks(self) -> None:
        by = self.rng.uniform
        for _ in range(3):
            self.ask(self.body.look, pan=by(-20, 20), tilt=by(-55, 32), stays=self.rng.random() < 0.3)
            time.sleep(by(0.05, 1.5))

    def something_dreamed(self) -> None:
        if own := [m["name"] for m in self.lab.moves()]:
            self.doing.append(self.rng.choice(own))
            self.ask(self.body.act, self.doing[-1], wait=True, timeout=60)

    def something_made_up(self) -> None:
        side = self.rng.choice(["left", "right"])
        ranges = {"shoulder_pitch": (-80, 80), "shoulder_roll": (-10, 40), "elbow": (-60, 60)}
        there = {"ms": self.rng.randint(500, 1200), "pose": {f"{side}_{k}": self.rng.uniform(*v) for k, v in ranges.items()}}
        self.ask(self.lab.try_move, {"name": "by_chance", "description": "an arm somewhere", "keyframes": [there],
                                     "return_to_start": True, "return_ms": 900}, run=True)

    def practice(self) -> None:
        from teddypi.core import bus

        since = time.time()
        if self.ask(self.lab.practise, minutes=1) is None:
            return
        if self.rng.random() < 0.5:
            time.sleep(self.rng.uniform(3, 40))
            self.rng.choice([self.move, self.body.stop])()
        over = lambda: any(e.t > since and e.data["state"] == "over" for e in bus.recent("practising", n=8))  # noqa: E731
        if not until(over, 110, 0.3):
            self.bad("practice has no end")
        self.rest()

    def turns(self) -> None:
        self.ask(self.body.turn, self.rng.uniform(-90, 90))

    def a_long_walk(self) -> None:
        """As somebody walks him who watches his way: another direction and more steps every moment, until that is enough or
        something lies there. Half of the time his head goes down for it, and it has to come up again."""
        self.ask(self.body.teddyd.call, "tether", on=self.rng.random() < 0.3, reset=True)
        self.doing.append(self.rng.choice(["walk_forward", "walk_backward", "walk_fast"]))
        looks, tilt = self.rng.random() < 0.5, lambda: self.state()["head"]["goal_deg"]["tilt"]
        high = tilt()
        if (job := self.ask(self.body.teddyd.act, self.doing[-1], count=self.rng.randint(5, 40), wait=False,
                            **({"tilt_deg": -32} if looks else {}))) is None:
            return

        def steer(count: int) -> str:
            to, further = self.rng.uniform(-60, 60), self.rng.random() < 0.5  # "a bit to the left", or in this direction
            self.body.steer(None if further else self.body.now().heading + to, count, job["id"], turn=further * to)
            return "goes on"

        for _ in range(self.rng.randint(1, 20)):
            time.sleep(self.rng.uniform(0.05, 1))
            self.ask(steer, self.rng.randint(1, 40))
        ends = self.rng.choice(["a stop", "a move", "a shove", "enough", "his steps", "a box"])
        self.doing.append(ends)
        self.did[f"... with {ends}{' and open eyes' if looks else ''}"] += 1
        if ends == "a stop":
            self.body.stop()
            if not until(lambda: not self.state()["busy"], 0.2, 0.01):
                self.bad("he walks on after a stop", self.state()["job"])
            if self.ask(steer, 5):
                self.bad("he can be sent on after a stop")
        elif ends == "a move":
            self.move()
        elif ends == "a shove":
            self.push(self.rng.uniform(5, 11))
        elif ends == "enough":
            self.ask(steer, 0)
        elif ends == "a box" and self.ask(lambda: self.body.steer(job=job["id"], why="There is a box.") or "stops"):
            over = until(lambda: (j := self.body.teddyd.job(job["id"]))["state"] not in ("queued", "running") and j, 40)
            if not over or over["state"] != "failed" or over["error"] != "There is a box." and not over["params"]["recoveries"]:
                self.bad("he does not stop before a box", over and {k: over[k] for k in ("state", "error", "count", "params")})
        self.rest()
        if looks and ends != "a move" and not until(lambda: abs(tilt() - high) < 1, 10):
            self.bad("his head stays down", tilt(), "and not", high)

    def led(self) -> None:
        """With a stick under somebody's thumb (lab/lead.py) that points now here and now there, and then they let go, or are
        heard no more, or close the page. Meanwhile somebody stops him, asks for something else or shoves him."""
        from teddypi.core.client import BodyClient
        from teddypi.lab.lead import LEAST, TICK_S, Lead

        by, tilt = self.rng.uniform, lambda: self.state()["head"]["goal_deg"]["tilt"]
        self.ask(self.body.teddyd.call, "tether", on=self.rng.random() < 0.3, reset=True)
        lead, high = Lead(BodyClient()), tilt()
        lead.looks()

        def leads(seconds: float, stick: tuple[float, float] | None) -> None:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if stick:
                    lead.push(*stick)
                if why := lead.tick():
                    self.answers[f"led: {plain(why)}"] += 1
                time.sleep(TICK_S)

        between = self.rng.choices(["", "a stop", "a move", "a shove"], [12, 1, 1, 1], k=self.rng.randint(2, 9))
        for what in between:
            stick = by(-1, 1), by(-1, 1)
            leads(by(0.1, 4), stick)
            if what:
                self.did[f"... with {what}"] += 1
            if what == "a stop" and lead.job:
                self.body.stop()
                leads(2, (1.0, 0.0))
                if self.state()["busy"]:
                    self.bad("led on after a stop, and nobody had let go", self.state()["job"])
            elif what == "a move":
                self.move(wait=False)
            elif what == "a shove":
                self.push(by(5, 11))
        self.doing.append(end := self.rng.choice(["let go", "heard no more", "closed"]))
        leads(1.5 if end != "closed" else 0, (LEAST / 2, 0.0) if end == "let go" else None)
        lead.close()
        lead.body.close()
        if not set(between) & {"a move", "a shove"} and not until(lambda: not self.state()["busy"], 4):
            if (s := self.state())["posture"] == "standing":  # else he fell, and first gets up
                self.bad("he goes on with nobody leading him", s["job"])
        self.rest()
        if "a move" not in between and not until(lambda: abs(tilt() - high) < 1, 10):
            self.bad("his head stays down after he was led", tilt(), "and not", high)

    def goes_back(self) -> None:
        self.ask(self.body.go_back)

    def another_pose(self) -> None:
        self.rest()
        self.ask(self.rng.choice([self.body.keep_stance, self.body.forget_stance]))
        self.rest()

    def lab_crashes(self) -> None:
        self.kill("lab")
        self.move(wait=False)
        self.start("lab")

    def teddyd_crashes(self) -> None:
        self.doing.append("teddyd killed")
        self.crash = True
        self.kill("teddyd")
        time.sleep(0.5)
        self.start("teddyd")
        time.sleep(1)
        self.crash = False

    def a_pause(self) -> None:
        time.sleep(self.rng.uniform(1, 12))

    OFTEN = {a_move: 10, cut_short: 6, something_dreamed: 4, something_made_up: 3, a_shove: 4, a_stop: 3, a_latched_stop: 2,
             laid_down: 2, turns: 2, a_long_walk: 2, led: 2, goes_back: 1, another_pose: 1, a_storm: 1, practice: 0.7,
             gestures_by_the_way: 3, looks: 3, lab_crashes: 0.4, teddyd_crashes: 0.4, a_pause: 3}

    # ---- and what has to hold meanwhile -----------------------------------------------------------------------------

    def watch(self) -> None:
        """His senses and his motors, all the time."""
        from teddypi.core.feed import UNKNOWN, BodyFeed

        feed, idle, held = BodyFeed(), None, None
        while self.programs:
            time.sleep(0.05)
            if self.crash:
                idle = held = None
                continue
            s = feed.latest()
            if s is None or time.monotonic() - s.mono > STILL_S:
                self.bad("his senses stand still")
                time.sleep(1)
                feed, idle, held = BodyFeed(), None, None
                continue
            if s.busy or s.limp:
                idle = None
            elif idle is None:
                idle = s.mono
            elif s.mono - idle > IDLE_S:
                self.bad("his motors are on with nothing to do")
                idle = s.mono + 60
            if not s.latched:
                held = None
            elif held is None:
                held = (s.mono + 0.4, None)  # what was on its way when he heard the stop
            elif s.mono > held[0]:
                if held[1] and any(new not in (old, UNKNOWN) for old, new in zip(held[1], s.goals)):  # unknown: let go
                    self.bad("he moves although he was stopped")
                held = (held[0], tuple(s.goals))

    def live(self, minutes: float) -> bool:
        from teddypi.core import settings
        from teddypi.core.client import BodyClient, LabClient

        settings.change("frozen after a stop", HOLDS_ON_S, sure=True)
        self.body, self.lab = BodyClient(), LabClient()
        for name in self.commands:
            self.start(name)
        until(lambda: len(self.lab.moves()) > 40, 60, 0.5)  # what every Teddy gets once, from data/dreams.json
        self.kill("dream", signal.SIGTERM)  # it would only take the processor from the others
        del self.programs["dream"]
        self.rest()
        threading.Thread(target=self.watch, daemon=True).start()
        before, slow = self.needs(), []
        self.say("begins", before)
        while time.monotonic() - self.began < 60 * minutes:
            something = self.rng.choices(list(self.OFTEN), list(self.OFTEN.values()))[0]
            self.did[something.__name__] += 1
            self.doing.append(something.__name__)
            something(self)
            for name, p in list(self.programs.items()):
                if p.poll() is not None:
                    self.bad(f"{name} has ended", p.returncode)
                    self.start(name)
            t = time.perf_counter()
            self.state()
            slow.append(1000 * (time.perf_counter() - t))
        self.rest()
        after = self.needs()
        for _ in range(16):  # while the lab thinks about his last move it takes 100 MB more, for some seconds
            time.sleep(0.5)
            for name, now in self.needs().items():
                after[name] = {what: min(n, after[name][what]) for what, n in now.items()}
        for name, now in after.items():
            for what, most in (("MB", MORE_MB[name]), ("threads", MORE), ("files", MORE)):
                if now[what] > before[name][what] + most:
                    self.bad(f"{name} needs more and more {what}", before[name][what], "->", now[what])
        self.say("ends", after, f"state answers in {sorted(slow)[len(slow) // 2]:.1f} ms, at most {max(slow):.0f}")
        self.say("he lived through", dict(self.did.most_common()))
        self.say("and said:")
        for what, n in self.answers.most_common(12):
            print(f"{n:10}", what)
        for name in self.commands:
            log = (self.folder / f"{name}.log").read_text()
            if errors := re.findall(r"^(?:\w+\.)*(\w+(?:Error|Exception): .*)", log, re.M):
                self.say(f"in {name}.log:", dict(collections.Counter(map(plain, errors)).most_common(5)))
        self.say("WRONG:", dict(self.wrong)) if self.wrong else self.say("nothing was wrong")
        return not self.wrong


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--minutes", type=float, default=4)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--world", nargs="*", default=[],
                   help="his floor and his servos, as for teddyd --sim: soft=0.9 friction=0.6")
    args = p.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="teddy-endurance-"))
    os.environ |= {"TEDDYPI_RUN_DIR": str(folder), "TEDDYPI_PAN": "1",  # nothing here reaches the real one
                   "MALLOC_MMAP_THRESHOLD_": "262144"}  # as in teddypi-lab.service
    life, good = Life(args.seed, args.world, folder), False
    try:
        good = life.live(args.minutes)
    finally:
        programs, life.programs = life.programs, {}
        for program in programs.values():
            program.kill()
            program.wait(20)
        if good:
            shutil.rmtree(folder, ignore_errors=True)
        else:
            print("his logs, events and recordings:", folder)
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
