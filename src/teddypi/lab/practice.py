"""Practising: Teddy does on his body what he has only dreamed so far, or has never done.

A dream holds up in the simulator. Whether his servos and his carpet agree, only his body can say. When he is asked to
practise, every kind of thing he dreamed about gets its turn, first what keeps both his feet on the floor, later what lifts
one and the dances, last what has tipped him over before: beyond what his body has done already the move in the middle and,
if that worked, the farthest. Each goes the way of every self-made move: tried in the simulator from where he stands, the
gate, the preflight. The twin beside it learns from it what his body is like, and the library counts how it went. He gives a
move up when it has tipped him over twice, or when it does not hold up any more in the worlds he has come to know; the next
dreams start from what he has learned.

Before all of that comes a better way to walk or to turn, when he has found one (steps.py): it meets his usual one on the
carpet (contest.py), four times each. Then come the everyday moves that his body has never done in the version he has now,
so nobody has to try out for him what an update brings (`never_done`). The ways to walk are the last of these: from his place,
where he has seen that the floor in front of him is free, and back to it.

A round ends when the time is up, at a stop, when somebody picks him up or asks him for something else, when his battery
is low and after three falls. When he gets warm he rests in between.

"Keep trying new things until I stop you" is keep_on: ten minutes after a round comes the next one with what he has dreamed
meanwhile, once nobody has needed him for a minute. That ends at a stop, when he is sent to sleep, after six falls or when
those have carried him away from his place, and when the time is up: after eight hours at most, and at ten in the evening.
He never begins it by himself, and a restart ends it too. Events:

    practising  {"state": "begins", "moves": n}, {"state": "rests", "why"}, {"state": "over", "worked", "tried", "why"} and
                "left": so many he has not come to; after a round that is not the last {"state": "waits"} and the same, with
                the numbers of that round
    practised   {"name", "says", "worked", "why" not, "gone": he gives it up, "n", "of"}       after every move;
                "first": an everyday one that his body had never done
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import closing, nullcontext, suppress

from teddypi.brain import live_dir, store
from teddypi.core import bus, overlay
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.files import kept
from teddypi.motion import usual
from teddypi.motion.around import falls, sender
from teddypi.motion.going import standing_at
from teddypi.motion.way import Free
from teddypi.teddyd.client import TeddydClient, TeddydError

from .check import STEPS as WALKS
from .contest import Contest, fits, home, looks_down, way_between
from .dream import EFFECTS, voice_busy, what_for
from .gate import UPRIGHT_DEG, Moved
from .library import Library
from .moves import ends, objective_of, read_file
from .steps import KINDS, waiting

log = logging.getLogger(__name__)
MINUTES, MOST_MINUTES = 5.0, 30.0
LONGEST, LATE = 480.0, 22  # when he keeps on: minutes at most, and the hour at which he leaves everybody in peace
EVERY_S, QUIET_S, LOOKS_S = 600.0, 60.0, 5.0  # ... from one round to the next; nobody has needed him; how often he looks
LOW_MV = 11_100  # below this he keeps what is left for what he is asked to do
WARM_C, COOL_C = 62, 55  # in between he rests, with his motors off
TIPS_OVER = 2  # so many times before he gives a move up
FALLS, BREAKS = 3, 2  # so many end the round. A break: a move was ended by something else than a fall
MOST_FALLS, FAR_CM = 6, 30  # and so many falls all of it, or when getting up has taken him so far from where he began
LEARNS_S = 6.0  # the twin may need so long after a move to learn from it
FIRST = "first"  # the kind of an everyday move that his body has never done
BOTH_WAYS = [kind.moves for kind in KINDS.values() if len(kind.moves) == 2]  # these steps bring him back to where he was
IN_PLACE = {"step_in_place", "brace"}
STEPS, ENOUGH = 2, 0.5  # so many he tries (WALKS ahead), and they have to take him so far, as a share of what the simulator says


overlay.when_changed("lab.practice:MINUTES", lambda: None)  # each round reads it anew


def never_done(moves: list[dict]) -> list[str]:
    """What he was made with and has not done yet in exactly the version he has (teddyd/record.py), out of all that his body
    says it can do. First steps and turns to both sides, then what is done on both his feet, on one, on his knees, and at
    last the walks ahead, each time the surest first. What has thrown him once comes last and gets one more try. Walking back
    he does on every way home, and lying down waits until somebody has made room for it: he does not see what is around him."""
    can = {m["name"]: m.get("went") or {"done": 0, "fell": 0} for m in moves
           if m["ok"] and m.get("source") == "basic moves" and not m.get("aside") and usual.of(m["name"]) == m["name"]}
    new = {name for name, went in can.items() if not went["done"] and went["fell"] < TIPS_OVER}
    rows = [(max(can[a]["fell"] for a in pair), 0, n, name) for n, pair in enumerate(BOTH_WAYS)
            if new & set(pair) and can.keys() >= set(pair) for name in pair]
    for name in new:
        row = read_file(usual.file(name))
        if name in IN_PLACE:
            late = 1
        elif goes_ahead(row):
            late = 4
        elif (move := row.get("move")) and objective_of(move) != "recover" and ends(move) != "lying":
            late = 3 if ends(move) != "standing" else 1 + bool(move.get("balance"))
        else:
            continue
        sure = row["verified"]
        rows.append((can[name]["fell"], late, sure["worlds"] - sure["passed"] + sure["tilt_deg"] / 100, name))
    return [name for *_, name in sorted(rows)]


def goes_ahead(row: dict) -> bool:
    """Is that a walk, which takes him away from his place?"""
    return "gait" in row and row["verified"]["travel"]["forward_m"] > 0.1


def offer(moves: list[dict]) -> str:
    """What he says about it when an update has brought him new moves, and nobody knows of them yet."""
    n = len(never_done(moves))
    return f" There are {n} moves that my body has never done. Say practise, and I try them out." if n > 1 else ""


def untried() -> str:
    with suppress(TeddydError):
        return offer(TeddydClient().call("moves")["moves"])
    return ""


def dreamed(library: Library) -> list[tuple[str, str]]:
    """(move, kind) of what he has only dreamed: the middle ones of all kinds, then the farthest. Dreams that take him
    somewhere stay out: his steered walks do that better, and nobody reckons where a dream carries him."""
    kinds: dict[str, list] = {}
    for row in [library.get(r["name"]) for r in library.own()]:
        move = row["move"]
        if (what := what_for(move)) and not move["limits"]["locomotion"]:
            kinds.setdefault(what[0], []).append((what[1], row["trials"], move))
    order = []
    for kind, moves in kinds.items():
        moves.sort(key=lambda m: m[0])
        done = max((i for i, (_, trials, _) in enumerate(moves) if trials["ok"]), default=-1)
        # no dance is part of another
        left = [m for m in moves if not m[1]["ok"]] if EFFECTS[kind].composed else moves[done + 1:]
        tips = any(trials["failed"] for _, trials, _ in left)
        for farthest, (_, _, move) in enumerate([left[(len(left) - 1) // 2], left[-1]][:len(left)] if left else []):
            later = EFFECTS[kind].lifts or EFFECTS[kind].composed or bool(move.get("balance"))
            order.append((tips, farthest, later, move["limits"]["max_tilt_deg"], kind, move["name"]))
    return [(name, kind) for *_, kind, name in sorted(order)]


def plan(lab) -> list[tuple[str, str]]:
    """(move, kind) in the order to try them: better steps, what he has never done, what he has dreamed."""
    new = never_done(lab.robot.moves()) if lab.robot.available else []
    return [(about, about) for about in waiting()] + [(name, FIRST) for name in new] + dreamed(lab.library)


def _till_late() -> float:
    """Minutes until ten in the evening. Who asks later than nine is still up: then it is an hour."""
    now = time.localtime()
    return max(60.0, 60.0 * (LATE - now.tm_hour) - now.tm_min)


def _low(s: dict) -> bool:
    return (s["battery_mv"] or 0) < LOW_MV


class Practice(threading.Thread):
    """One round, beside whatever else the lab does. keep_on: and then one after the other."""

    def __init__(self, lab, minutes: float | None = None, keep_on: bool = False) -> None:
        super().__init__(name="practice", daemon=True)
        most = min(LONGEST, _till_late()) if keep_on else MOST_MINUTES
        self.lab, self.keep_on = lab, keep_on
        self.minutes = min(most, max(0.5, float(minutes or (most if keep_on else MINUTES))))
        self.todo, self.began, self.until = plan(lab), time.time(), time.monotonic() + 60 * self.minutes
        self.worked = self.tried = self.falls = 0
        self.fell = self.breaks = 0  # in this round
        self.left, self.more = "", 0  # what he could not try here and now, and why. So many he has not come to
        self.floor: Free | None = None  # in front of his place, once he has looked at it
        self.no_way = ""  # why he does not walk in this round
        self.before = 0, 0  # how many had worked and how many he had tried when it began
        s = self._state()
        self.told_to_stop, self.away = False, s["tether"]["away_cm"]
        self.doing = s["job"]["id"] if s["busy"] else None  # while somebody asks for it
        self.wanted, self.waits = threading.Event(), threading.Event()  # somebody else wants the body; he leaves it alone
        self.asked = threading.Event()  # for the next round, now

    @property
    def leaves_off(self) -> bool:
        """He only finishes the move that he is in."""
        return self.told_to_stop or self.wanted.is_set() and not self.keep_on

    def breaks_off(self) -> bool:
        """Somebody wants the body now, and takes it over in the middle of a move. False: he is not at it."""
        self.wanted.set()
        return not self.waits.is_set()

    def give_way(self) -> None:
        """Leave the body alone after the move that is running, and wait for that."""
        self.wanted.set()
        self.waits.wait(20)
        if not self.keep_on:
            self.join(1)

    def again(self, asked: Practice) -> None:
        """Somebody asks for it while he waits for dreams: the next round begins now."""
        if asked.keep_on:
            self.minutes, self.until = asked.minutes, asked.until
        self.asked.set()

    def run(self) -> None:
        over, self.me = None, sender()
        with closing(bus.subscribe("stopped", on_event=self._stopped)), closing(bus.subscribe("errand", on_event=self._sent)):
            bus.publish("errand", {"by": self.me})  # the newest wish: whatever he was sent for before is over
            self._finishes()
            why = self._round() if self.todo else "I have tried them all"
            while self.keep_on and (over := self._waits_for_dreams(why)) is None:
                why = self._round()
        why = over or why
        bus.publish("practising", {"state": "over", "worked": self.worked, "tried": self.tried, "why": why} | self._more())
        log.info("practised: %d of %d worked (%s)", self.worked, self.tried, why)
        self.waits.set()

    def _stopped(self, ev) -> None:
        """Between two rounds nothing is there to stop, and the latch is off again as soon as somebody talks to him."""
        self.told_to_stop |= bool(ev.data.get("latched"))

    def _sent(self, ev) -> None:
        """Somebody sends him to them, has him look for something or shows him something. His next move would end that while he
        only thinks about it."""
        if ev.data["by"] != self.me:  # he has some of his own (contest.py)
            self.wanted.set()

    def _finishes(self) -> None:
        """What he is doing when somebody asks for it he does to its end first. A walk ends with the next step."""
        if self.doing:
            with suppress(BodyError), closing(BodyClient()) as body:
                body.steer(count=0, job=self.doing)
        while (s := self._state())["busy"] and s["job"]["id"] == self.doing and not self.wanted.wait(0.2):
            pass

    def _round(self) -> str:
        """Everything on the list, one after the other. Returns why it is over."""
        self.fell, self.breaks, self.left, self.more, went = 0, 0, "", 0, {}
        self.floor, self.no_way = None, ""
        self.before = self.worked, self.tried
        bus.publish("practising", {"state": "begins", "moves": len(self.todo)})
        n = 1
        try:
            for n, (name, kind) in enumerate(self.todo, 1):
                if not went.get(kind, True):
                    continue  # the one in the middle did not work, so the farthest will not
                # walk_fast is a move and a kind of steps
                if against := self.against() or self._rest() or name == kind and self._meets(name):
                    break
                if kind == FIRST:
                    self._does(name, n)
                elif name != kind:
                    went[kind] = self._try(name, n)
            else:
                return self.left or "I have tried them all"
        except (RuntimeError, OSError, ValueError) as e:  # teddyd, the lab or the preflight says no
            against = str(e)
        self.more += len(self.todo) - n + 1
        return against

    def _more(self) -> dict:
        return {"left": self.more} if self.more else {}

    def _waits_for_dreams(self, why: str) -> str | None:
        """Until it is time for what he has dreamed meanwhile. Returns what ends it for good instead. why: the last round
        is over."""
        begins = time.monotonic() + EVERY_S
        while True:
            try:
                s = self._state()
            except (OSError, RuntimeError):  # his body program begins anew
                s = None
            if over := self.ends(s):
                return over
            if not self.waits.is_set():
                self.waits.set()
                bus.publish("practising", {"state": "waits", "worked": self.worked - self.before[0],
                                           "tried": self.tried - self.before[1], "why": why} | self._more())
            now, mind = time.monotonic(), store.autonomy_state()
            if (s is None or self.wanted.is_set() or s["busy"] or s["held"] or _low(s)
                    or max(mind["paused_until"], mind["body_paused_until"]) > time.time()):
                self.wanted.clear()
                begins = max(begins, now + QUIET_S)
            elif self.asked.is_set() or now > begins and not voice_busy():
                self.asked.clear()
                begins = now + QUIET_S  # then he looks again, if there is nothing new
                if todo := plan(self.lab):
                    self.todo = todo
                    self.waits.clear()
                    if not self.wanted.is_set():
                        return None
                    self.waits.set()  # somebody was faster
            time.sleep(0.2)
            self.asked.wait(LOOKS_S)

    def ends(self, s: dict | None) -> str | None:
        """What ends it for good, also when he keeps on. s: how he is, if his body answers."""
        if time.monotonic() > self.until:
            return "The time is up"
        if s is None:
            return None
        mind = store.autonomy_state()
        return ("I was told to stop" if s["stop_latched"] or self.told_to_stop or (
                    mind["stop_at"] > self.began and mind["dream_mode"] == "off") else
                "I was sent to sleep" if kept(live_dir() / "asleep.json", {}).get("since", 0) > self.began else
                "I have fallen too often" if self.falls >= MOST_FALLS else
                "My falls have carried me away from my place" if s["tether"]["away_cm"] > self.away + FAR_CM else None)

    def against(self) -> str | None:
        """What speaks against going on. Being warm does not: he rests."""
        s = self._state()
        return self.ends(s) or (
            "Somebody is holding me" if s["held"] else
            "I am asked for something else" if s["busy"] and s["job"]["id"] != self.doing or self.wanted.is_set() else
            "Something keeps interrupting me" if self.breaks >= BREAKS else
            "I have fallen often enough" if self.fell >= FALLS else
            "My battery is low" if _low(s) else None)

    def _state(self) -> dict:
        """How he is, once a get-up that he began by himself is over."""
        while True:
            s = self.lab.robot.state(fresh=True)
            if not s["busy"] or (s["job"] or {}).get("label") != "reflex":
                return s
            time.sleep(0.2)

    def _stand(self) -> None:
        self.lab.robot.act("ready", label="practice")  # from the floor too

    def _rest(self) -> str | None:
        """Until he is cool enough, and on his feet. Returns what ended the round meanwhile."""
        warmest = lambda: (self._state()["hottest"] or [0, "", 0])[2] or 0  # noqa: E731
        if (warm := warmest()) >= WARM_C:
            bus.publish("practising", {"state": "rests", "why": f"my warmest joint has {warm} degrees"})
            while warmest() > COOL_C:
                if against := self.against():
                    return against
                self.wanted.wait(5)
        on_his_feet = lambda s: not s["lying"] and (s["tilt_deg"] or 0) <= UPRIGHT_DEG  # noqa: E731
        if not on_his_feet(self._state()):  # or he is just falling
            self._stand()
            if not on_his_feet(self._state()):
                return "I cannot get up"
        return None

    def _meets(self, about: str) -> str | None:
        """His new steps against his usual ones. Returns what ended the round meanwhile."""
        with closing(Contest(about)) as contest, closing(bus.subscribe("compared")) as twin:
            while contest.won is None:
                if against := self.against() or self._rest():
                    return against
                try:
                    fell = contest.leg()
                except BodyError as e:
                    self.left = f"I could not try my new way to {KINDS[about].says} here and now: {e}"
                    self.more += 1
                    return None
                self.falls, self.fell = self.falls + fell, self.fell + fell
                self._learned(twin, contest.job)
        self.tried, self.worked = self.tried + 1, self.worked + contest.won
        return None

    @staticmethod
    def _learned(twin, job: int | None) -> None:
        """The twin has learned from that move, or takes too long."""
        end = time.monotonic() + LEARNS_S
        while (left := end - time.monotonic()) > 0 and (ev := twin.get(left)) and ev.data.get("job") != job:
            pass

    def _try(self, name: str, n: int) -> bool | None:
        """One move, and whether he can do it. None: something else ended it, which says nothing about the move."""
        with closing(bus.subscribe("compared")) as twin:
            try:
                got = self.lab.run_move(name)
                if not got["executed"]:  # perhaps only because of the way he stands
                    self._stand()
                    got = self.lab.run_move(name)
            except Moved:  # somebody keeps moving him
                return self._broken_off()
            if got["executed"]:
                if got["body"]["broken_off"]:
                    return self._broken_off()
                if got["body"]["ok"] and n < len(self.todo):
                    self.lab.robot.stay()  # the next one begins with bent knees too
                self._learned(twin, got["body"]["job"]["id"])
        worked, row = got["executed"] and got["body"]["ok"], self.lab.library.get(name)
        gone = not worked and (not got["executed"] or row["trials"]["failed"] >= TIPS_OVER)
        if gone:
            self.lab.library.delete(name)
        why = None if worked else "it tipped me over" if got["executed"] else "it does not work in my head any more"
        self._tells(name, row["move"]["description"], n, got["executed"] and not worked, why, gone=gone)
        return worked

    def _broken_off(self) -> None:
        """Something else ended that one, which says nothing about the move."""
        self.breaks, self.more = self.breaks + 1, self.more + 1

    def _tells(self, name: str, says: str, n: int, fell: int, why: str | None, **more) -> None:
        """That one is through. why it did not work, if it did not."""
        self.tried, self.worked = self.tried + 1, self.worked + (why is None)
        self.falls, self.fell = self.falls + fell, self.fell + fell
        bus.publish("practised", {"name": name, "says": says, "worked": why is None, "why": why, "gone": False, "n": n,
                                  "of": len(self.todo)} | more)

    def _does(self, name: str, n: int) -> None:
        """An everyday move for the first time, as somebody would ask him for it: his body program plays it, gets him up
        when it throws him, and keeps the record."""
        row = read_file(usual.file(name))
        steps, was, way = "gait" in row and name not in IN_PLACE, None, None
        count = WALKS if (ahead := goes_ahead(row)) else STEPS if "gait" in row else 1
        with closing(bus.subscribe("compared")) as twin, closing(BodyClient()) if steps else nullcontext() as body:
            try:
                if ahead:
                    self._may_walk(body, name)
                if steps:
                    with suppress(BodyError):  # a locked neck stays where it is
                        looks_down(body)
                    was = standing_at(body)
                job = self.lab.robot.act(name, count, label="practice")
            except BodyError as e:
                if not steps:
                    raise
                # his cables or the floor do not let him go there, but all the rest he can do
                self.left, self.more = f"I could not try {name.replace('_', ' ')} here and now: {e}", self.more + 1
                return
            fell = falls(job)
            if not fell and (job["state"] != "done" or (job.get("params") or {}).get("pushed")):
                return self._broken_off()
            if was and (now := standing_at(body)):
                way = way_between(was, now)
            self._learned(twin, job["id"])
            why = "it tipped me over" if fell else falls_short(row, job, way, count) if steps else None
            self._tells(name, row.get("description") or row["move"].get("description", ""), n, fell, why, first=True)
            if ahead and not (self.told_to_stop or self.wanted.is_set() or self._state()["busy"]):
                with suppress(BodyError):  # the next walk says so
                    home(body)

    def _may_walk(self, body: BodyClient, name: str) -> None:
        """From his place, and only as far as he has seen that nothing is in his way. BodyError: not here and now."""
        if not self.no_way:
            try:
                home(body)
                self.floor = self.floor or body.room_ahead()
            except BodyError as e:
                self.no_way = str(e)
        if self.no_way or not self.floor:
            raise BodyError(self.no_way)
        fits(body, self.floor, [name])


def falls_short(row: dict, job: dict, way: list[float] | None, count: int) -> str | None:
    """Why these steps have not worked although he kept his feet: they took him less than half as far as in the simulator. A
    turn his gyro has measured, a way only the carpet that he sees (cm ahead, cm to the left, degrees): when both his feet
    slide his legs do not feel it."""
    travel = row["verified"]["travel"]
    turn, ahead, left = (travel[k] * count / travel["steps"] for k in ("turn_deg", "forward_m", "left_m"))
    if abs(turn) > 10:
        return None if (got := job["yaw_deg"]) / turn >= ENOUGH else (
            f"it turned me {abs(got):.0f} degrees{' the other way' if got * turn < 0 else ''} instead of {abs(turn):.0f}")
    if way is None:
        return None
    far, got, where = (ahead, way[0], "ahead") if goes_ahead(row) else (left, way[1], "to the side")
    if abs(far) < 0.03 or got / (100 * far) >= ENOUGH:
        return None
    return f"it took me {max(0.0, got if far > 0 else -got):.0f} centimetres {where} instead of {abs(100 * far):.0f}"
