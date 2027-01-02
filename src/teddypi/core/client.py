"""One door to Teddy's body, for any brain.

    body = BodyClient()
    body.act("wave")                         # under way within 5 ms; returns its job
    body.act("walk_forward", 2, wait=True)   # returns when it is over
    body.look(tilt=-20)
    body.stop()
    body.now()                               # BodyState from shared memory, no request
    body.context()                           # the body in a few words, for a model's prompt
    body.picture("head")                     # JPEG of the newest frame
    body.look_around()                       # his head turns left and right: one wide JPEG of the room
    body.turn(90)                            # to the left, by his gyro; face() = to whoever is there
    body.come(); body.go_back()              # up to somebody; back to his place

A live voice model gets `body.tool_schemas("gemini")` (or "openai", "anthropic") and each of its calls is answered by
`body.call_tool(name, args)`, which returns a small dict and never raises. What the body does later (it fell, somebody
lifted it, the move ended) arrives as events: `bus.subscribe("moved", "fell", "felt")`.

Every guard stays in teddyd: a move this client asks for can still be refused, stopped or overruled there.
"""

from __future__ import annotations

import asyncio
import contextlib
import http.client
import json
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import partial
from typing import TYPE_CHECKING

from teddypi.core import bus
from teddypi.core.feed import BodyFeed, BodyState, Eye
from teddypi.core.files import kept, stamp
from teddypi.core.paths import run_dir, user_dir
from teddypi.motion import usual
from teddypi.teddyd.client import TeddydClient, TeddydError

if TYPE_CHECKING:
    from teddypi.motion.beat import Ears

BodyError = TeddydError
EYE_AGE_S = {"head": 2.0}  # other eyes come over the network, seconds late
MOVES_S = 30.0  # the list of moves is asked again after this long, or when a move was saved
BLINDLY = 5  # so many steps ahead he takes without a look at the floor: they are over before somebody has read his picture
DESK_CM = 35.0  # so far "plenty" of free floor goes at least, as the desk camera's look counts it (home/judge.py)
LOOKS = {"ahead": (0, 0), "up": (None, 30), "down": (None, -45), "left": (30, None), "right": (-30, None)}
# ahead as somebody else walks: with arms and steps of their own, and in all else a walk like any other (docs/MOVES.md)
LIKE = ("walk_zombie", "walk_penguin", "walk_soldier", "walk_model", "walk_sneak", "walk_old", "walk_gorilla", "walk_cowboy",
        "walk_tightrope")
WAYS = {"walk_forward": "forward", "walk_fast": "forward", **dict.fromkeys(LIKE, "forward"), "walk_backward": "back",
        "step_left": "left", "step_right": "right"}
SEEN_S = 300  # a look from the desk is good for a walk so long, and for a turn six times as long
TRIES = 8  # of all that he is about to practise a model hears so many names
NUMB_S = 2.0  # so long without a word from any joint: the line to them hangs or is cut (teddyd/body.py, numb)
POWER = ((12_200, "full"), (11_500, "good"), (11_100, "getting low"), (10_900, "low"), (1, "too low to move"))


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict
    required: tuple[str, ...]

    @property
    def schema(self) -> dict:
        return {"type": "object", "properties": self.properties, "required": list(self.required)}


class LabClient:
    """The Motion Lab: what would happen if? Its simulator runs in one process (teddypi-lab.service) for everybody."""

    def __init__(self, path: str | None = None) -> None:
        self._path = path

    @property
    def path(self) -> str:
        """Looked up at each call: the run dir may not be there yet when this client is made."""
        return str(self._path or run_dir() / "lab.sock")

    def call(self, op: str, timeout: float = 60.0, **params) -> dict:
        """BodyError with the lab's reason when it refuses."""
        conn = http.client.HTTPConnection("lab", timeout=timeout)
        conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.sock.settimeout(timeout)
        try:
            conn.sock.connect(self.path)
            conn.request("POST", f"/{op}", json.dumps(params), {"Content-Type": "application/json"})
            reply = json.loads(conn.getresponse().read())
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise BodyError(f"the Motion Lab does not answer at {self.path} ({e})") from e
        finally:
            conn.close()
        if "error" in reply:
            raise BodyError(reply["error"])
        return reply

    def moves(self) -> list[dict]:
        """Self-made moves: designed with a brain, or dreamed."""
        return self.call("moves", timeout=5)["moves"]

    def try_move(self, move: dict | str, run: bool = False) -> dict:
        """Play a move (JSON, or the name of a saved one) in the simulator from the pose he is in now, also in a dozen
        other likely worlds. run: and on the body right after, when it holds up."""
        return self._ask("try", run=run, **({"name": move} if isinstance(move, str) else {"move": move}))

    def run(self, name: str, wait: bool = True) -> dict:
        """A saved move on the body, if it holds up in the simulator from where he is now."""
        return self._ask("run", name=name, wait=wait)

    def _ask(self, op: str, **params) -> dict:
        """And by whom: until such a move begins, somebody may want something else of him (docs/CORE.md, the newest wish)."""
        from teddypi.motion.around import sender

        return self.call(op, timeout=90, by=sender(), **params)

    def save(self, move: dict, note: str = "") -> dict:
        return self.call("save", move=move, note=note)

    def rename(self, name: str, new: str) -> dict:
        """One of these gets another name."""
        return self.call("rename", timeout=10, name=name, new=new)

    def forget(self, name: str) -> dict:
        """One of these is gone."""
        return self.call("forget", timeout=10, name=name)

    def vary(self, name: str, usually: bool = False, **how) -> dict:
        """See `BodyClient.vary`."""
        return self.call("vary", timeout=90, name=name, usually=usually, **how)

    def dream(self, about: str | None = None, seconds: float = 60, idea: dict | None = None) -> dict:
        """Think about one kind of move now (crouch, left_foot_up, walk ...: `dreams()["about"]`), or about an idea."""
        return self.call("dream", timeout=10, about=about, seconds=seconds, idea=idea)

    def dreams(self, since: float | None = None) -> dict:
        """What he dreams and has dreamed up. since (epoch seconds): `lately` says how much he has tried since then and
        what is new."""
        return self.call("dreams", timeout=5, since=since)

    def practise(self, minutes: float | None = None, keep_on: bool = False) -> dict:
        """Do on the body what it has never done, everyday moves and dreams, the gentle things first (lab/practice.py), in
        the background and for 5 minutes, or until somebody asks for something else. keep_on: every ten minutes what he has
        dreamed since, until he is told to stop or the time is up. `practised` events say how it went, `learned` which steps
        are better."""
        return self.call("practise", timeout=30, minutes=minutes, keep_on=keep_on)


class BodyClient:
    def __init__(self, sock: str | None = None) -> None:
        self.teddyd = TeddydClient(sock)
        self.lab = LabClient()
        self.feed = BodyFeed()
        self._moves: tuple[float, tuple, list[dict]] = (-1e9, (), [])  # when he was asked, `_which` then, his answer
        self._asking = threading.Lock()
        self._asides: list[str] = []  # gestures for while he talks
        self._about: dict[str, str] = {}  # what he can dream about; empty while the lab is not running

    def close(self) -> None:
        self.teddyd.close()

    # ---- acting -----------------------------------------------------------------------------------------------------

    def act(self, move: str, count: int = 1, wait: bool = False, timeout: float = 120.0, label: str | None = None,
            hold_s: float = 0.0, looks: bool = True, eyes: dict | None = None, over: bool = False) -> dict:
        """Do a move by name; it takes over from a running one. BodyError says why it may not. A move he made up, which his
        body does not know, is simulated first, from where he is now (about 0.3 s). hold_s: more is to come, so he stays
        that long as he ends it before he goes back to how he stands around. The job's "ms": about how long it takes.
        "wave" is the wave that somebody has chosen as his usual one (motion/usual.py): the job's "skill".
        looks: for more than five of his usual steps ahead he looks down first, about a second, and again on the way
        (motion/going.py). What he sees in his way ends the walk before he gets there: the job has failed then, and its
        "error" says what it is. Where he cannot see the floor he walks all the same. Fewer steps he takes at once, but for
        those that would take him to something he remembers: then he looks first, some 4 s, and BodyError says that it is there
        still. over: somebody insists that he tries to get over it: a cable that lies flat does not end such a walk. Only where
        the floor ends he looks all the same.
        eyes: on whom they stay while this turns him to them, as far as his neck goes (motion/around.py): {"heading": where
        they are, in the degrees of `now().heading`, or None: nobody is there, and he looks ahead}. With "then_deg" he looks
        straight ahead and so high in the end, with "tilt_deg" so high at them. With "after" only when nobody has wanted him to
        look anywhere since that wish. The job's "wish" is the number of this look (`look`)."""
        move = usual.of(move)
        ask = partial(self.teddyd.call, "act", move=move, count=count, label=label, hold_s=hold_s, eyes=eyes)
        try:
            last = kept(run_dir() / "floor.json", {}) if looks else {}
            if last.get("drop") or not over and (last.get("what") or last.get("over")):
                from teddypi.motion import going

                going.mind_the_way(self, move, count, self.room_ahead, over)
            if looks and count > BLINDLY and (went := self._along(
                    move, lambda down: ask(timeout=5, tilt_deg=down)["job"], over=over)):
                job, watcher = went
                if wait:
                    watcher.join(timeout)
                return self.teddyd.call("job", id=job["id"])["job"] if wait else job
            return ask(timeout=timeout + 5 if wait else 5, wait=wait, wait_s=timeout)["job"]
        except BodyError:
            own = next((m for m in self.moves() if m["name"] == move and m["source"] == "self-made"), None)
            if own is None:
                raise
        got = self.lab.run(move, wait=wait)
        if not got["executed"]:
            raise BodyError(f"{move} would not work from here: {got['simulation']['verdict']}")
        return got["body"]["job"] if wait else {"id": None, "skill": move, "state": "running", "ms": own["ms"]}

    def _along(self, move: str, begin: Callable[[float], dict], left: int = 0, over: bool = False
               ) -> tuple[dict, threading.Thread] | None:
        """He takes these steps and looks where he goes (`going.along`). begin gets how far down his head has to look for that.
        None: they are not of that kind, or his camera is out."""
        from teddypi.motion import going

        if not going.by_sight(move) or Eye("head").latest() is None:
            return None
        return going.along(self, lambda: begin(going.TILT), move, self._floor(over), left)

    def _looks_now(self, goes: dict, left: int) -> bool:
        """He walks already, and nobody has watched where he goes. Now he does. False: he can't."""
        def begin(down: float) -> dict:
            now = self.teddyd.call("steer", job=goes["job"], tilt_deg=down)
            if not now["looks"]:
                raise BodyError("I can't look where I go now")
            return now | {"id": now["job"]}

        try:
            return self._along(goes["move"], begin, left) is not None
        except BodyError:
            return False

    def steer(self, heading: float | None = None, count: int | None = None, job: int | None = None, why: str = "",
              turn: float = 0.0, looks: bool = True) -> dict:
        """In the middle of a walk, ahead or back, he goes on in a curve, without a stop. turn: so many degrees further to
        the left than he was to go (- = right). 20 take him about 2 s, 90 about 6. heading: in this direction, in the degrees
        of `now().heading`. count: he takes so many steps from now on, however many he was to take, 0 = he stops with the
        next one. In the middle of a turn on the spot he turns further or less far, a count is 15 degrees more from where he
        faces by then, and 0 = that is enough. A quick turn he cannot turn round in the middle of. why: he stops with the
        next one because something is in his way, in his own words, and the job has failed for that. job: only while he still
        does this one. BodyError: he neither walks nor turns, or he is about to stop.
        looks: a walk of five steps or fewer he has begun blindly. With more than five before him he looks where he goes from
        now on, as with `act`, and his head goes down for that while he walks. The answer: "looks", whether he does (not
        when his head is turned aside, his camera is out or these steps are too quick for it: he goes on all the same),
        "count", so many steps he has altogether now, and "heading", in which direction he goes."""
        goes = self.teddyd.call("steer", heading=heading, count=count, job=job, why=why, turn=turn)
        if looks and not (goes["looks"] or why) and (count or 0) > BLINDLY:
            goes["looks"] = self._looks_now(goes, count)
        return goes

    def vary(self, move: str, tempo: float = 1.0, size: float = 1.0, swings: int | None = None, other_hand: bool = False,
             usually: bool = False) -> dict:
        """A gesture of his, a bit differently, as a new move: tempo 0.75 = three quarters as quick, size 1.3 = bigger, swings
        = so often to and fro, other_hand = left and right change places. Of a walk only how long the steps are can change, by
        size or tempo, and `seconds` is one count of it. It is tried in the simulator, about a second (a walk some more), and
        does not move him: `act` does. usually: from now on it is what he does when he is asked for `move`. Answers {"move":
        its name, "description", "seconds"}; BodyError: why it does not work like that."""
        return self.lab.vary(move, usually, tempo=tempo, size=size, swings=swings, other_hand=other_hand)

    def aside(self, move: str) -> float:
        """One of `asides()`, by the way: only when his body has nothing else to do, and whatever he is asked for takes
        over from it. "stand" ends one early. It is no event and no job. Returns the seconds it takes; BodyError = not
        now."""
        return self.teddyd.call("aside", timeout=2, move=usual.of(move))["ms"] / 1000

    def asides(self) -> list[str]:
        """Small gestures for while he talks. No brain has to know them, so they are not among his `moves`."""
        self.moves()
        return self._asides

    def keep_stance(self) -> dict:
        """He stands from now on as somebody's hands have put him, whenever he has nothing to do. Nothing moves for it, and
        a stop is not in its way. When only gestures of his own moved him since, it is the pose before them. Answers
        within half a second: {"tilt_deg", "since": when he stood like that, "changed": {"joint", "deg"}, the biggest
        difference to how he stood until now}. BodyError: why not like this."""
        return self.teddyd.call("stance", timeout=5)["stance"]

    def forget_stance(self) -> dict:
        """Back to the stance he had before that, or to bent knees: {"now": which}."""
        return self.teddyd.call("stance", timeout=5, forget=True)["stance"]

    def own_stance(self, on: bool) -> dict:
        """on: he stands around as somebody has shown him last (`keep_stance`), also when that was put aside. Off: in the
        plain `stand`, in which his moves begin and end. BodyError: nobody has shown him any."""
        return self.teddyd.call("stance", timeout=5, own=on)["stance"]

    def stop(self, latch: bool = False) -> None:
        """Stand still now. latch: and refuse to move until `unlatch` (the human said stop)."""
        self.teddyd.stop(latch=latch)

    def unlatch(self) -> None:
        """Only when the human asks for a move again."""
        self.teddyd.unlatch()

    def look(self, pan: float | None = None, tilt: float | None = None, stays: bool = False, after: int | None = None) -> dict:
        """Turn the head there, checked by its camera; None leaves an axis alone. Returns the angles it goes to and the number
        of this "wish": the event `looked` has it, too, and says how it went. A glance to the side is over after 8 s; stays:
        somebody asked for it, so he looks there for a minute. after: the wish with this number was for something that is
        over. His head goes there as soon as nothing moves him any more, and not at all when it has had another wish since."""
        got = self.teddyd.call("head", pan_deg=pan, tilt_deg=tilt, stays=stays, after=after)
        return got["head_deg"] | {"wish": got["wish"]}

    def explore_neck(self, side: str) -> None:
        """Find out how far his head goes to that side ("left" or "right"), at most to its limit, each small step checked
        with the camera. Returns at once; some 15 s later the event `looked` has `explored`, `range_deg` and `why` it
        did not work out. Only when his human asks for it, one side after the other with a rest in between."""
        self.teddyd.call("head", explore=side)

    def free_neck(self) -> list[str]:
        """Only when his human has just said that they have looked at his neck and that it is free: nothing else takes the
        lock off a neck that did not follow. He tries it in small steps, each one checked with the camera, and looks ahead;
        what still does not follow is locked again. Returns at once what was locked ("tilt", "pan"); a few seconds later
        the event `looked` has `freed` and, when it did not work out, `why`."""
        return self.teddyd.call("head", free=True)["was_locked"]

    # ---- knowing ----------------------------------------------------------------------------------------------------

    def now(self) -> BodyState | None:
        """The newest body sample (at most 10 ms old), or None when teddyd is not running."""
        return self.feed.latest(max_age=1.0)

    def moves(self) -> list[dict]:
        """Every move he knows, with those he made up himself: name, description, ok, and why not when it is not ok.
        "tags": what kind it is, so "all your waves" are those with "wave" in it, and likewise "dance" and "pose".
        "like": only for one that was made out of another because somebody asked for it (`vary`): which one, and the changes.
        "went" says how often his body has done exactly this move ("done") and how often it has thrown him over ("fell");
        without it he has never tried. A name whose place another move has taken says all that about the other one, and
        "usual" which one it is.
        In an event loop nobody can wait for it, or he hears and says nothing meanwhile: when he has no other moves than
        before, it gives his last answer there, and asks him again in the background."""
        now, (asked, which, rows) = time.monotonic(), self._moves
        if now - asked > MOVES_S or bus.recent("skill_saved", "skill_forgotten", "moved", "usual", n=1, max_age_s=now - asked):
            if not (rows and which == self._which() and _in_a_loop()):
                return self._ask_moves()
            if self._asking.acquire(blocking=False):
                threading.Thread(target=self._ask_again, daemon=True).start()
        return rows

    @staticmethod
    def _which() -> tuple:
        """Changes when he gets a move, forgets one or takes another one as his usual one."""
        his = {f.name for folder in ("moves", "lab/moves") for f in (user_dir() / folder).glob("*.json")}
        return his, stamp(user_dir() / "usual.json")

    def _ask_again(self) -> None:
        try:
            self._ask_moves()
        except BodyError:
            self._moves = (-1e9, (), [])  # whoever asks next hears why
        finally:
            self._asking.release()

    def _ask_moves(self) -> list[dict]:
        now, which = time.monotonic(), self._which()
        rows = self.teddyd.call("moves")["moves"]
        self._asides = [m["name"] for m in rows if m.get("aside") and m["ok"]]
        rows = [m for m in rows if not m.get("aside")]
        try:
            own, known, self._about = self.lab.moves(), {m["name"] for m in rows}, self.lab.dreams()["about"]
        except BodyError:
            own, self._about = [], {}
        rows += [{"name": m["name"], "description": m["description"], "ok": m["ok"], "ms": m["duration_ms"],
                  "source": "self-made", "tags": m["tags"], **({"like": m["like"]} if m.get("like") else {}),
                  **({} if m["ok"] else {"why": "it did not hold up in the simulator"}),
                  **({"went": {"done": t["ok"], "fell": t["failed"]}} if any((t := m["trials"]).values()) else {})}
                 for m in own if m["name"] not in known]
        by_name, instead = {m["name"]: m for m in rows}, usual.chosen()
        rows = [m if (other := by_name.get(instead.get(m["name"]))) in (m, None)
                else other | {"name": m["name"], "usual": other["name"]} for m in rows]
        self._moves = (now, which, rows)
        return rows

    def picture(self, eye: str = "head", max_side: int | None = None) -> bytes | None:
        """The newest frame of an eye as JPEG, or None when there is no recent one."""
        frame = Eye(eye).latest(max_age=EYE_AGE_S.get(eye, 10.0))
        return None if frame is None else frame.jpeg(max_side=max_side)

    def dance(self, ears: Ears, enough_s: float = 45.0) -> dict:
        """To the music that he hears, in time with it: one of his dances after the other, until it is over, until somebody
        wants something else, or when it has been enough_s. ears: motion/beat.py. He plays no tune to it. {"danced": which,
        "a_minute": how quick the music is, "why": what ended it}. BodyError when he hears no beat."""
        from teddypi.motion.dancing import dance

        return dance(self, ears, enough_s)

    def look_around(self) -> dict:
        """The room in one wide picture with a scale in degrees. His head turns to the left, to the right and back, about
        10 s; while his neck may not turn, all of him does, 33 s, and sees further (motion/around.py). {"jpeg", "shows":
        how far it reaches, "why": what kept him from seeing more, or None}. BodyError when he saw nothing."""
        import cv2

        from teddypi.motion.around import look_around, sides

        got = look_around(self)
        if (wide := got.wide) is None:
            raise BodyError(got.why)
        left, right = (max(way * v.heading for v in got.views) + far for way, far in zip((1, -1), sides()))
        return {"jpeg": cv2.imencode(".jpg", wide, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes(), "why": got.why,
                "shows": f"the room from {left:.0f} degrees to the left to {right:.0f} to the right"}

    # He goes on until he is there or something ends it: a stop, another request, a fall, his cables. "why" says what kept
    # him from it, or None (motion/around.py, motion/going.py). quick: he turns in big twists and walks fast, or (False) he
    # turns step by step, which takes him twice as long; None: as he always does (motion.around.turns_quickly). walks: "with
    # long strides", the steps that he takes instead of his usual ones, by the names that `vary` gives them:
    # {"walk_forward": "walk_forward_140"}.

    def turn(self, deg: float, quick: bool | None = None) -> dict:
        """On the spot, so many degrees by his gyro, + = left, right to about 12: some 4 s for 45. Step by step 9 s, right to
        about 9. {"turned_deg", "why"}."""
        from teddypi.motion.around import turn_by

        turned, why = turn_by(self, deg, quick=quick)
        return {"turned_deg": turned, "why": why}

    def face(self, x: float | None = None, quick: bool | None = None) -> dict:
        """To somebody, best to one who looks at him. Nobody ahead: he looks to the left, to the right and behind him, up to a
        minute.
        x: where in his picture they were a moment ago, from 0, left, to 1. {"found", "person", "turned_deg", "why"}."""
        from teddypi.motion.around import face

        return _plain(face(self, _who, x, quick=quick))

    def come(self, x: float | None = None, quick: bool | None = None, walks: dict[str, str] = {}, over: bool = False) -> dict:
        """Up to them, and he stops 70 cm in front of them: up to two minutes. First he looks at the floor before his feet and
        again on the way, and he walks only as far as it is free. {"there", "walked_cm", "person", "why"}. over: somebody has
        told him to step over what is in his way. A cable that lies flat does not end it then, where there is room for his feet
        behind it. One of 5 mm throws him about one time in seven: then he gets up and comes all the same."""
        from teddypi.motion.going import TURN, come

        return _plain(come(self, _who, x, lambda: self._may_go(TURN), self._floor(over), quick, walks))

    def follow(self, over=lambda: False, again=lambda: False) -> dict:
        """Up to them, and after them as soon as they go on, until they have stood still with him for a minute, or it is
        `over()`: then he is "there". `again()`: they have called him once more. Answers like `come`."""
        from teddypi.motion.following import follow
        from teddypi.motion.going import TURN

        return _plain(follow(self, _who, over, again, lambda: self._may_go(TURN), self.room_ahead))

    def go_back(self, quick: bool | None = None, walks: dict[str, str] = {}, over: bool = False) -> dict:
        """To where his cables were laid out or somebody set him down, looking the way he did there, as he reckons it. From
        the other end of the room he looks at the floor before he walks and on the way. Answers like `come`; over: see there."""
        from teddypi.motion.going import go_back

        return _plain(go_back(self, quick=quick, walks=walks, ahead=self._floor(over)))

    def go_to(self, ahead_m: float, left_m: float, quick: bool | None = None, walks: dict[str, str] = {},
              over: bool = False) -> dict:
        """To a spot on the floor: metres ahead of where his cables were laid out or somebody set him down, and to the left of
        it, as `now().place` counts. Before he walks and on the way he looks at the floor. Answers like `come`; over: see
        there."""
        from teddypi.motion.going import go_to

        return _plain(go_to(self, ahead_m, left_m, self._floor(over), quick, walks))

    def _floor(self, over: bool) -> Callable:
        """`room_ahead`, and over: what he may step over does not end it."""
        return partial(self.room_ahead, over=True) if over else self.room_ahead

    def room_ahead(self, turning=None, seen=None, to: tuple[float, float] | None = None, passing: bool = False,
                   near: bool = False, half: float = 0.0, over: bool = False):
        """The free floor in front of him (motion/way.py). Only where he cannot see it himself the desk camera is asked.
        Without cables he may leave his place, and where he cannot see the floor he walks all the same, some steps at a
        time. seen, to, passing, near, half, over: see `way.ahead`; what he does not see in passing, or right before his toes,
        nobody else tells him (BodyError)."""
        from teddypi.motion import way
        from teddypi.motion.around import Turning

        on_cables = self.teddyd.state()["tether"]["on"]
        try:
            return way.ahead(turning or Turning(self), on=None if on_cables else "the floor", seen=seen, to=to, passing=passing,
                             near=near, half=half or way.HALF, over=over)
        except BodyError as e:
            if passing or near:
                raise
            if not on_cables:
                return way.Free()
            try:
                self._may_go("walk_forward")
            except BodyError as desk:
                raise BodyError(f"{e}, and {desk}") from desk
            return way.Free(DESK_CM)

    def _may_go(self, move: str) -> None:
        """BodyError when the desk camera sees no room for a walk that way, or cables that a turn would pull at
        (docs/HOME.md). A yes may be some minutes old, before a no he has it look again. A turn waits for no first look."""
        from teddypi.home import desk

        if not self.teddyd.state()["tether"]["on"]:
            return
        way, asked = WAYS.get(move), time.time()
        try:
            at = desk.where(max_age_s=SEEN_S) if way else desk.where(wait_s=0, max_age_s=6 * SEEN_S)
        except desk.HomeError as e:
            if way is None:
                return
            raise BodyError(f"nobody sees from outside whether I may walk: {e}") from e
        if _against(at, way) and at["age_s"] > time.time() - asked:
            with contextlib.suppress(desk.HomeError):  # then the old look has to do
                at = desk.where()
        if why := _against(at, way):
            raise BodyError(f"I may not {f'walk {way}' if way else 'turn'} now: {why}")
        if way and not at["reckoned"]:
            self.teddyd.call("tether", seen=True)

    def context(self) -> str:
        """The body in two or three short sentences."""
        from teddypi.teddyd.pulse import about

        s = self.now()
        if s is None:
            return "Your body does not answer right now."
        pose = ("lying down" if s.lying else f"leaning over by {s.tilt:.0f} degrees" if s.tilt >= 20 else
                "kneeling, with both hands free" if s.kneeling else
                "sitting on the floor, leaning on both hands" if s.sitting else "standing")
        doing = f"doing {s.move}" if s.busy else "being handled by someone" if s.held else "still"
        power = next((word for mv, word in POWER if s.battery_mv >= mv), "unknown")
        if s.on_battery and (left := self.teddyd.state()["battery_left_min"]) is not None:
            power += ", nothing charges you, and "
            power += f"you can walk for {about(left)} more" if left else "it is too low to walk"
        out = [f"You are {pose}, {doing}{', and you were told to stop' if s.latched else ''}.",
               f"Battery {s.battery_mv / 1000:.1f} V ({power})" + (f", hottest joint {hot} C." if (hot := max(s.temps)) else ".")]
        if min(s.joint_age) > NUMB_S:
            out.append("None of your joints answers, so you can't move. Being switched off for ten seconds and on again may help.")
        if last := bus.recent("moved", "fell", "felt", n=1, max_age_s=60):
            ev = last[0]
            what = ev.data.get("text") or (f"Your last move, {ev.data.get('move')}, ended: {ev.data.get('result')}"
                                           + (f" ({ev.data['error']})" if ev.data.get("error") else "") + ".")
            out.append(f"{ev.age():.0f} s ago: {what}")
        return " ".join(out)

    # ---- for models that call functions -----------------------------------------------------------------------------

    def tools(self) -> dict[str, Tool]:
        can = {m["name"]: m.get("description", "") for m in self.moves() if m.get("ok")}
        known = "; ".join(f"{name}: {text}" if text else name for name, text in can.items())
        kinds = "; ".join(f"{name}: {text}" for name, text in self._about.items())
        dream = Tool("daydream", "Work on a new move in your head while your body rests: you imagine thousands of ways, and "
                     f"one that works becomes a move of yours. You can think about: {kinds}", {
                         "about": {"type": "string", "enum": sorted(self._about)}}, ("about",))
        practise = Tool("practise", "Do with your real body what it has never done: better steps that you have found, your "
                        "new moves, what you have only dreamed so far, the gentle things first. What works is yours, what "
                        "tips you over twice you give up. Anything else you do ends it. Nothing on the list means: dream "
                        "first.", {
                            "minutes": {"type": "integer", "minimum": 1, "maximum": 480, "description": "Only when they say "
                                        "how long. Otherwise it is 5, or until you are told to stop."},
                            "keep_on": {"type": "boolean", "description": "For \"keep trying new things until I stop you\": "
                                        "then you also try what you dream meanwhile, about every ten minutes."}}, ())
        return {t.name: t for t in (
            *([dream, practise] if self._about else []),
            Tool("act", "Do something with your body, now. It starts at once and takes over from what you were doing. "
                 f"Your moves: {known}", {
                     "move": {"type": "string", "enum": sorted(can) or ["none"]},
                     "count": {"type": "integer", "minimum": 1, "description":
                               "How often: 40 steps of a walk at most, 12 of a turn, 10 push-ups, and 5 of anything else."}},
                 ("move",)),
            Tool("stop", "Stand still at once and do not move again until your human asks you to.", {}, ()),
            Tool("look", "Turn your head.", {"to": {"type": "string", "enum": list(LOOKS)}}, ("to",)),
            Tool("see", "Take a look: the newest picture from one of your eyes.", {
                "eye": {"type": "string", "enum": ["head", "around", "desk"],
                        "description": "head: what is in front of you. around: the room in one wide picture; your head "
                                       "turns left and right for it, about 10 s. desk: yourself, seen from the desk camera."}},
                 ()),
            Tool("feel", "How your body is: posture, battery, heat, what just happened to it.", {}, ()))}

    def tool_schemas(self, style: str = "openai") -> list[dict]:
        """Function definitions in the shape of "openai" (Realtime and Responses), "gemini" or "anthropic"."""
        out = []
        for t in self.tools().values():
            if style == "openai":
                out.append({"type": "function", "name": t.name, "description": t.description, "parameters": t.schema})
            elif style == "gemini":
                out.append({"name": t.name, "description": t.description, "parameters_json_schema": t.schema})
            elif style == "anthropic":
                out.append({"name": t.name, "description": t.description, "input_schema": t.schema})
            else:
                raise ValueError("style: openai, gemini or anthropic")
        return out

    def call_tool(self, name: str, args: dict | None = None) -> dict:
        """Answer a model's function call: {"ok": true, ...} or {"ok": false, "why": ...}. `see` puts JPEG bytes in
        "jpeg"; how a picture is handed over differs per model, so that is up to the caller."""
        try:
            if (run := getattr(self, f"_tool_{name}", None)) is None:
                raise ValueError(f"there is no tool {name}")
            return {"ok": True, **run(**(args or {}))}
        except (BodyError, OSError, ValueError, TypeError) as e:
            return {"ok": False, "why": str(e)}

    def _tool_act(self, move: str, count: int = 1) -> dict:
        job = self.act(move, int(count))
        return {"doing": move, "job": job.get("id"), **({"takes_about_s": round(ms / 1000, 1)} if (ms := job.get("ms")) else {}),
                **({"note": job["note"]} if job.get("note") else {})}

    def _tool_daydream(self, about: str) -> dict:
        self.lab.dream(about)
        return {"thinking_about": about, "for_about_s": 60}

    def _tool_practise(self, minutes: int | None = None, keep_on: bool = False) -> dict:
        got = self.lab.practise(minutes, bool(keep_on))
        out = {"will_try": got["moves"][:TRIES]}
        if (more := len(got["moves"]) - TRIES) > 0:
            out["and_more"] = more
        out["for_minutes_at_most"] = got["minutes"] and round(got["minutes"])
        if got.get("keeps_on"):
            out["after_that"] = "every ten minutes what you have dreamed meanwhile, until you are told to stop"
        return out

    def _tool_stop(self) -> dict:
        self.stop(latch=True)
        return {"stopped": True}

    def _tool_look(self, to: str) -> dict:
        goes = self.look(*LOOKS[to], stays=True)
        return {"head_deg": {axis: goes[axis] for axis in ("pan", "tilt")}}

    def _tool_feel(self) -> dict:
        return {"body": self.context()}

    def _tool_see(self, eye: str = "head") -> dict:
        if eye == "around":
            return {"eye": eye, "age_s": 0.0, **self.look_around()}
        frame = Eye(eye).latest(max_age=EYE_AGE_S.get(eye, 10.0))
        if frame is not None:
            return {"eye": eye, "age_s": round(frame.age(), 1), "jpeg": frame.jpeg()}
        if eye != "desk":
            raise ValueError(f"no picture from the {eye} camera right now")
        from teddypi.home import desk  # nobody was watching: open the camera, which takes up to half a minute

        try:
            got = desk.get("picture", wait=30)
        except desk.HomeError as e:
            raise ValueError(str(e)) from e
        return {"eye": eye, "age_s": float(got.headers["x-age-s"]), "jpeg": got.data}


def _in_a_loop() -> bool:
    """Whoever waits here keeps everything else in this event loop waiting."""
    try:
        return bool(asyncio.get_running_loop())
    except RuntimeError:
        return False


def _against(at: dict, way: str | None) -> str:
    """What a look from the desk (home.desk.where) says against a walk that way, or against a turn on the spot (None)."""
    if way is None:
        near = at["cables"] in ("tight", "under his feet") or at["somebody"] == "within his reach"
        return at["why_not"] if near else ""
    if not at["may_walk"]:
        return at["why_not"]
    floor = at["room"].get(way, "unclear")
    return "" if floor == "plenty" else f'the free floor there, seen from the desk, is "{floor}"'


def _plain(got) -> dict:
    return {k: round(v) if isinstance(v, float) else v for k, v in asdict(got).items()}


def _who(jpeg: bytes):
    """Who is in this picture, and where?"""
    from teddypi.companion.sight import look
    from teddypi.mind.models import NoModel

    try:
        return look(jpeg)
    except NoModel as e:
        raise BodyError(f"I can't make out who is there: {e}") from e
