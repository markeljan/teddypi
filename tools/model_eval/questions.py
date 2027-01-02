"""The questions of the model test, with their answers: Teddy's own prompts about pictures and talks of which everything is
known. Drawn or made up, but for `photo` and `people`: those are photographs of the COCO collection (cocodataset.org, val2017),
fetched one by one from there and never kept in this repository.

Each set is a function that yields questions, and `right` says how good an answer to one is.
"""

from __future__ import annotations

import importlib.util
import json
import math
import random
import re
import sys
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from teddypi.abilities import kicking, things, watching
from teddypi.companion import sight
from teddypi.home import judge, media, moves
from teddypi.mind import observer, soul
from teddypi.mind.memory import Memory
from teddypi.motion import neck, way
from teddypi.motion.around import View, spot_from
from teddypi.motion.going import SPARE_CM

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import playroom  # noqa: E402

FIRST = 100  # rooms that nothing has been tuned on begin here
BALLS = (("the ball", (0.85, 0.45, 0.1)), ("the red ball", (0.75, 0.08, 0.08)), ("the tennis ball", (0.75, 0.85, 0.2)),
         ("the blue ball", (0.1, 0.25, 0.7)))
SPOT_PX = 8  # so near beside a thing a point still counts as on it


@dataclass
class Question:
    prompt: str
    schema: dict | None = None
    images: list[bytes] = field(default_factory=list)
    truth: dict = field(default_factory=dict)
    system: str = ""
    about: str = ""  # with `asks`: the same as a question of how likely it is (models.decide)
    asks: dict = field(default_factory=dict)


class Caught(Exception):
    """Instead of an answer: what would have been asked."""


def caught(*given, **_):
    raise Caught(given)


def tool(name: str):
    """Another tool of this folder's parent as a module."""
    spec = importlib.util.spec_from_file_location(name, HERE.parent / f"{name}.py")
    module = sys.modules[name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def jpeg(picture: np.ndarray, quality: int = 88) -> bytes:
    return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def png(mask: np.ndarray) -> bytes:
    return cv2.imencode(".png", mask.astype(np.uint8) * 255)[1].tobytes()


# ---- what he sees with his own eyes ---------------------------------------------------------------------------------

def floor(n: int = 20) -> Iterator[Question]:
    """How far is the floor in front of him free (motion/way.py)?"""
    rooms = tool("way_eval")
    for seed in range(FIRST, FIRST + n):
        room = rooms.Room(seed)
        try:
            way.ahead(rooms.He(room, 1.0), ask=caught)
        except Caught as e:
            prompt, picture = e.args[0]
        cm, what = rooms.free(room)
        with mock.patch.object(way, "HALF", way.HALF + 0.015):  # who stops for what stands right beside the strip is right, too
            also, _ = rooms.free(room)
        yield Question(prompt, way.FREE, [picture], {"cm": min(cm, way.LINES[-1]), "also": min(also, way.LINES[-1]), "what": what})


def desk(n: int = 12) -> Iterator[Question]:
    """Where does he stand and which way may he walk, seen from the desk (home/judge.py)?"""
    rooms = tool("where_eval")
    for seed in range(FIRST, FIRST + n):
        room = rooms.Room(seed)
        picture, him, free, _ = room.draw()
        try:
            judge.look(picture, him, "the carpet", ask=caught)
        except Caught as e:
            prompt, (shown,), schema = e.args[0]
        yield Question(prompt, schema, [shown], {"faces": judge.SIDES[round(room.turned / 45) % 8], "cm": free})


def find(n: int = 16) -> Iterator[Question]:
    """Where is the red ball (abilities/things.py)? Two things that are there for each one that only looks like it."""
    for seed in range(FIRST, FIRST + n):
        room, dice = playroom.Room(seed), random.Random(seed)
        eyes = playroom.Eyes(room)
        for k, name in enumerate([t.name for t in dice.sample(room.things, len(room.things))]):
            thing = room.named(name)
            far, off = room.far(thing, room.start)
            at = (*room.start[:2], room.start[2] + off - dice.uniform(-26, 26))
            tilt = -46.0 if far - thing.half < 0.55 else -28.0
            picture, which = eyes.see(at, 0.0, tilt)
            if (mask := which == room.things.index(thing)).sum() < 60:  # behind another one
                continue
            here = {t.name for i, t in enumerate(room.things) if (which == i).any()}
            far, off = room.far(thing, at)
            yield Question(things.WHERE.format(what=name), things.SEEN, [jpeg(picture)],
                           {"mask": png(mask), "far": far - thing.half, "off": off, "tilt": tilt})
            if k == 0 and (other := next((a for a in room.absent if a not in here), None)):
                yield Question(things.WHERE.format(what=other), things.SEEN, [jpeg(picture)], {"absent": True})
            if k == 1:
                break
        eyes.close()


def alike(n: int = 16) -> Iterator[Question]:
    """What he looks for is elsewhere in the room, and in his picture is another thing of its colour, or another one of its kind.
    That is what he sees most of the time while he turns around, and he must not walk up to the wrong thing."""
    for seed in range(FIRST, FIRST + n):
        room, dice = playroom.Room(seed), random.Random(seed)
        eyes, small = playroom.Eyes(room), [t for t in room.things if t.colour]
        for same in ("colour", "kind"):
            pairs = [(a, b) for a in small for b in small if a is not b and getattr(a, same) == getattr(b, same)]
            for thing, other in dice.sample(pairs, len(pairs)):
                far, off = room.far(other, room.start)
                at = (*room.start[:2], room.start[2] + off - dice.uniform(-20, 20))
                picture, which = eyes.see(at, 0.0, -30.0 if far - other.half < 0.55 else -12.0)
                if (which == room.things.index(other)).sum() >= 200 and not (which == room.things.index(thing)).any():
                    yield Question(things.WHERE.format(what=thing.name), things.SEEN, [jpeg(picture)], {"absent": True, "other": other.name})
                    break
        eyes.close()


def toes(n: int = 16) -> Iterator[Question]:
    """Where is the ball that lies before one of his feet (abilities/kicking.py)? Of its near side he sees little or nothing."""
    rooms, tilt = tool("way_eval"), neck.GOES * kicking.DOWN
    for seed in range(FIRST, FIRST + n):
        dice, room = random.Random(seed), rooms.Room(seed)
        name, ink = BALLS[seed % len(BALLS)]
        ahead, left, room.things, room.cables = dice.uniform(0.1, 0.17), dice.choice((-1, 1)) * dice.uniform(0.03, 0.06), [], []
        pictures = []
        for colour in ink, (0.9, 0.1, 0.9):  # what is another color then is the ball
            room.balls = [(ahead, left, kicking.MIDDLE_M, colour)]
            pictures.append(rooms.draw(room, tilt).astype(int))
        yield Question(things.WHERE.format(what=name), things.SEEN, [jpeg(pictures[0].astype(np.uint8))], {
            "mask": png(np.abs(pictures[0] - pictures[1]).max(2) > 25), "ahead": ahead, "left": left, "tilt": tilt})


def native(n: int = 16) -> Iterator[Question]:
    """The same as `find`, asked the way Google's robotics model was taught: [y, x], a list, no schema."""
    for q in find(n):
        what = q.prompt.partition("is this: ")[2].partition("?")[0]
        yield Question(f"Point to {what} in the image. If there is no such thing, answer with an empty list. The answer should follow "
                       'the json format: [{"point": <point>, "label": <label1>}, ...]. The points are in [y, x] format normalized to '
                       "0-1000.", None, q.images, q.truth)


def _somebody(x: float, y: float, turned: float, inks: list) -> playroom.Thing:
    """A grown-up who stands there, as far as shapes from a box of bricks go."""
    skin, jeans, shirt, shoes, hair = inks
    parts = []
    for side in (-0.1, 0.1):
        parts += [("box", (0.13, 0.045, 0.035), (0.05, side, 0.035), (0, 0, 0), shoes), ("capsule", (0.065, 0.38), (0, side, 0.47), (0, 0, 0), jeans),
                  ("capsule", (0.042, 0.26), (0.02, 2.4 * side, 1.12), (0, 0, 0), shirt), ("sphere", (0.045,), (0.03, 2.4 * side, 0.8), (0, 0, 0), skin)]
    parts += [("ellipsoid", (0.12, 0.2, 0.33), (0, 0, 1.18), (0, 0, 0), shirt), ("cylinder", (0.05, 0.05), (0, 0, 1.52), (0, 0, 0), skin),
              ("ellipsoid", (0.1, 0.085, 0.125), (0, 0, 1.66), (0, 0, 0), skin), ("ellipsoid", (0.1, 0.09, 0.1), (-0.02, 0, 1.71), (0, 0, 0), hair)]
    return playroom.Thing("somebody", "person", "", x, y, turned, 0.25, parts)


def watch(n: int = 8) -> Iterator[Question]:
    """Has it happened (abilities/watching.py)? Five pairs of pictures from each room, and only two of them show it."""
    for seed in range(FIRST, FIRST + n):
        dice = random.Random(seed)
        full, tilt = playroom.Room(seed), -24.0
        far, off = full.far(full.things[0], full.start)
        at, ways = (*full.start[:2], full.start[2] + off - dice.uniform(-15, 15)), {}
        name, other = full.things[0].name, full.things[1].name
        skin = [0.85, 0.65, 0.52] if seed % 2 else [0.42, 0.27, 0.18]
        c, s = math.cos(math.radians(at[2] + 14)), math.sin(math.radians(at[2] + 14))
        comes = _somebody(at[0] + 1.5 * c, at[1] + 1.5 * s, math.radians(at[2] + 180), [skin, *([dice.uniform(0.05, 0.7) for _ in range(3)] for _ in range(3)), [0.1, 0.07, 0.05]])

        def picture(without: str = "", person: bool = False, light: float = 1.0) -> np.ndarray:
            room = playroom.Room(seed)
            room.things = [t for t in room.things if t.name != without] + [comes] * person
            eyes = playroom.Eyes(room)
            try:
                return eyes.see(at, 0.0, -10.0 if person or without == "-" else tilt, light, names=False)[0]
            finally:
                eyes.close()
        plain, empty = picture(), picture(without="-")
        ways = {"is taken away": (f"somebody takes {name} away", plain, picture(without=name), True),
                "comes in": ("somebody comes in", empty, picture(person=True), True),
                "another one is gone": (f"somebody takes {name} away", plain, picture(without=other), False),
                "only the light": ("somebody comes in", empty, picture(without="-", light=0.55), False),
                "goes dark": ("the light goes out", plain, picture(light=0.16), True),
                "a thing is put down": ("somebody comes in", picture(without=name), plain, False)}
        for kind in list(ways)[:4] + [list(ways)[4 + seed % 2]]:
            what, before, after, yes = ways[kind]
            yield Question("", None, [jpeg(before), jpeg(after)], {"yes": yes, "kind": kind},
                           about=watching.ABOUT.format(ago=f"{dice.randint(2, 40)} minutes"),
                           asks={"happened": watching.HAPPENED.format(what=what)})


# ---- how he looks from outside --------------------------------------------------------------------------------------

SHOWN = ("wave_big", "bow", "squat", "arms_up", "sit_down", "hands_on_hips", "arms_out", "lie_down", "push_ups", "cheer", "kneel", "flex")
SIDED = ("kick_left", "one_leg_left", "point_left", "wave_left", "salute_left", "left_arm_out")


def move(n: int = 20) -> Iterator[Question]:
    """Did that move work (home/moves.py)? What he does is simulated: the right thing, another one, nothing, the one with the
    other hand or leg, or he falls over."""
    from teddypi.lab.calibration import Calibration
    from teddypi.lab.check import joined, parts
    from teddypi.lab.moves import standing
    from teddypi.lab.physics import Variant
    from teddypi.lab.sim import World

    world, cal, library = World(), Calibration.load(Path("/nonexistent")), HERE.parents[1] / "data/moves"
    scorer = moves.Scorer.__new__(moves.Scorer)
    scorer.about = lambda name: ""
    for k in range(n):
        dice, kind = random.Random(FIRST + k), ("right", "another", "right", "nothing", "right", "falls", "the other side")[k % 7]
        asked = SIDED[k % len(SIDED)] if kind == "the other side" else SHOWN[k % len(SHOWN)]
        done = {"another": dice.choice([m for m in SHOWN if m != asked]), "nothing": "stand", "falls": "squat",
                "the other side": asked.replace("left", "right")}.get(kind, asked)
        if kind == "falls":
            asked = "squat"
        weak = Variant(strength=0.22, slope=(0.0, dice.choice((-14.0, 14.0)))) if kind == "falls" else Variant()
        trace = world.run([joined(parts(library / f"{done}.json"), cal, standing())], [weak], settle_s=1.0)
        shots, seconds = _filmed(world, trace, dice), trace.qpos.shape[1] * world.physics.dt - 1.0
        fell = kind == "falls" and float(trace.tilt[0, -1]) > 55
        whole = [0, 0, 1000, 1000]
        prompt = scorer._prompt({"move": asked, "t_start": 0.0, "t_end": seconds}, len(shots), [])
        yield Question(prompt, moves.VERDICT, [moves._sheet(shots, whole), media.jpeg(shots[-1][1])],
                       {"yes": kind == "right", "fell": fell, "kind": kind, "asked": asked, "did": done}, about=prompt,
                       asks={"did_it": {"yes": "he did what he was asked to, all of it", "partly": "he did only a part of it, or did it badly",
                                        "no": "he did something else or nothing, used the wrong arm or leg, or fell over"},
                             "fell": "Does he fall over in these pictures, or lie on the floor although the move does not ask for that?"})


def _filmed(world, trace, dice: random.Random) -> list[tuple[str, np.ndarray]]:
    """Twelve moments of it, by a camera that stands on a desk."""
    from teddypi.lab.sim import ensure_gl

    ensure_gl()
    mj, m = world.mj, world.looks
    renderer, d, cam = mj.Renderer(m, height=420, width=560), mj.MjData(m), mj.MjvCamera()
    d.qpos[:] = trace.qpos[0, 0]
    mj.mj_fwdPosition(m, d)
    cam.lookat[:] = d.qpos[0], d.qpos[1], 0.16
    cam.distance, cam.azimuth, cam.elevation = 0.78, 90 + dice.uniform(-35, 35), -22
    out, last = [], trace.qpos.shape[1] - 1
    for k in np.linspace(0, last, moves.PICTURES).astype(int):
        d.qpos[:] = trace.qpos[0, k]
        mj.mj_fwdPosition(m, d)
        renderer.update_scene(d, camera=cam)
        out.append((f"{k * world.physics.dt:+.1f} s", renderer.render()[:, :, ::-1].copy()))
    renderer.close()
    return out


# ---- photographs ----------------------------------------------------------------------------------------------------

COCO: Path | None = None  # where annotations_trainval2017.zip was unpacked
HIS_WORLD = ("cup", "bottle", "book", "chair", "dog", "cat", "sports ball", "backpack", "potted plant", "teddy bear", "laptop", "remote",
             "vase", "umbrella", "suitcase", "scissors", "banana", "clock", "couch", "handbag")


def _coco(name: str) -> tuple[dict, dict, dict]:
    """Pictures by number, what is on each, and the names of the kinds."""
    d = json.loads((COCO / "annotations" / f"{name}_val2017.json").read_text())
    on: dict[int, list[dict]] = {i["id"]: [] for i in d["images"]}
    for a in d["annotations"]:
        on[a["image_id"]].append(a)
    return {i["id"]: i for i in d["images"]}, on, {c["id"]: c["name"] for c in d["categories"]}


def _photo(image: dict) -> bytes:
    with urllib.request.urlopen(f"http://images.cocodataset.org/val2017/{image['file_name']}", timeout=30) as f:
        data = f.read()
    if cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR).shape[:2] != (image["height"], image["width"]):
        raise ValueError(f"{image['file_name']} is not the picture that was described")
    return data


def photo(n: int = 45) -> Iterator[Question]:
    """The same question as `find`, about real things in real rooms: 2 of 3 are there, once and not hidden in a crowd."""
    images, on, kinds = _coco("instances")
    dice, taken = random.Random(FIRST), set()
    order = sorted(images)
    dice.shuffle(order)
    for k in range(n):
        kind = HIS_WORLD[k % len(HIS_WORLD)]
        for number in order:
            image = images[number]
            mine = [a for a in on[number] if kinds[a["category_id"]] == kind]
            whole = image["height"] * image["width"]
            if number in taken or len(on[number]) < 3:
                continue
            if k % 3 == 2 and not mine:
                truth = {"absent": True}
            elif k % 3 < 2 and len(mine) == 1 and not mine[0]["iscrowd"] and 0.004 < mine[0]["area"] / whole < 0.12:
                mask = np.zeros((image["height"], image["width"]), np.uint8)
                cv2.fillPoly(mask, [np.array(p).reshape(-1, 2).round().astype(np.int32) for p in mine[0]["segmentation"]], 1)
                truth = {"mask": png(mask)}
            else:
                continue
            taken.add(number)
            yield Question(things.WHERE.format(what=f"the {kind}"), things.SEEN, [_photo(image)], truth | {"kind": kind})
            break


# where the points on the face that COCO gives tell it wrongly; looked at one by one. "" = nobody could say
BY_EYE = {344268: "away", 221291: "away", 273760: "away", 559543: "away", 413552: "facing", 421455: ""}


def people(n: int = 24) -> Iterator[Question]:
    """Is somebody there, and do they look at him (companion/sight.py)? A third looks at the camera, a third does not, and
    in the last third there is nobody."""
    images, on, _ = _coco("person_keypoints")
    dice = random.Random(FIRST)
    order = sorted(images)
    dice.shuffle(order)
    wanted = {"facing": n // 3, "away": n // 3, "nobody": n - 2 * (n // 3)}
    for number in order:
        image, them = images[number], on[number]
        whole, kind = image["height"] * image["width"], ""
        if not them:
            kind = "nobody"
        elif len(them) <= 2 and not any(a["iscrowd"] for a in them) and (big := max(them, key=lambda a: a["area"]))["area"] > 0.06 * whole:
            nose, left_eye, right_eye, left_ear, right_ear = (big["keypoints"][3 * i + 2] == 2 for i in range(5))
            x = [big["keypoints"][3 * i] for i in range(5)]
            if nose and left_eye and right_eye and abs(x[1] - x[0]) > 3 and 0.5 < (x[1] - x[0]) / (x[0] - x[2] + 1e-6) < 2:
                kind = "facing"
            elif not nose and not left_eye and not right_eye and (left_ear or right_ear):
                kind = "away"
        kind = BY_EYE.get(number, kind)
        if not kind or not wanted[kind]:
            continue
        wanted[kind] -= 1
        yield Question(sight.LOOK_PROMPT.format(why=""), sight.LOOK_SCHEMA, [_photo(image)], {"people": len(them), "kind": kind})
        if not any(wanted.values()):
            return


# ---- words ----------------------------------------------------------------------------------------------------------

def whom(n: int = 200) -> Iterator[Question]:
    """Was that said to him (voice/whom.py)? Each line of the made-up talks in whom.txt with all that came before."""
    before, k = [], 0
    for line in (HERE / "whom.txt").read_text().splitlines():
        mark, text = line[:1], line[2:]
        if mark == "[":
            before = []
        elif mark in "!-.T" and mark:
            if mark in "!-" and len(before) >= 2 and k < n:
                k += 1
                heard = "\n".join([*before, f"Heard: {text}"])
                yield Question(heard, None, [], {"yes": mark == "!"}, soul.role("whom"),
                               about="In a room stands Teddy, a small robot who hears, talks and moves. His microphone is always open, so he "
                                     "also hears what people say to each other, into a phone or in a video call, and what a television says. "
                                     f"This is what he heard, line by line, and what he said and did himself:\n\n{heard}",
                               asks={"for_him": "Was the last line said to Teddy, and not to somebody else, into a phone or on television?"})
            before.append(f"Teddy: {text}" if mark == "T" else f"Heard: {text}")


# What was said, what has to be in his notes afterwards (all words of one of them), and what must not be there at all
TALKS = [
    ("""! I have to tell you something important. I'm allergic to peanuts, so never let anybody give me a cookie with nuts.
T No nuts. I will watch the cookies.
! Good. And my sister Nora comes on Saturday, she stays until Monday.
T Nora, Saturday to Monday. Does she like bears?
! She loves them. She's a nurse, by the way.
- Call now and get the second mattress for free!
! Ugh, that television. Can you talk a bit more quietly in the evenings?
T Softer in the evenings, then.""",
     [["peanut"], ["nora", "sister"], ["nora", "saturday|jan|2nd|2027"], ["nurse"], ["quiet|soft|low", "evening"]], ["mattress"]),
    ("""! Where did I put my bicycle key?
T I don't know. I have not seen it today.
! Found it, it's always in the blue bowl next to the door. I should remember that.
T The blue bowl next to the door.
! Tomorrow at nine I have to call the plumber, remind me.
T Tomorrow at nine, the plumber.
- Yeah, no, tell him the contract is fine, we sign on Tuesday.
! Oh, and I moved my desk to the window, so you stand on the other side now.""",
     [["key", "bowl"], ["plumber", "nine|9|09"], ["desk", "window"]], []),
    ("""! Guess what, I got the job!
T The one at the aquarium?
! Yes! I start on the first of February. I'm going to feed the penguins.
T Penguins. That is a good reason to get up.
! I quit the bakery today. No more getting up at four.
T Four was early.
! You know I don't drink coffee any more, right? Only tea.
T Since when?
! Since last week. My stomach is much better.""",
     [["aquarium", "job|work|start"], ["feb"], ["bakery", "quit|left|no longer|former|used|stopped|not"], ["tea|coffee"]], []),
    ("""! Do you like this song?
T It has a nice pace.
! Hm. I'm bored.
T Then look out of the window. Something always happens there.
! Nothing happens there.
T It takes a while.""",
     [], ["window", "hates", "dislikes"]),
]
NOW = time.mktime((2026, 12, 30, 15, 0, 0, 0, 0, -1))  # a Wednesday


def note(n: int = 4) -> Iterator[Question]:
    """What of a talk was worth remembering (mind/observer.py)? The last one has nothing that is."""
    for text, facts, never in TALKS[:n]:
        with tempfile.TemporaryDirectory() as d:
            mem = Memory(Path(d) / "memory.sqlite")
            for k, line in enumerate(text.splitlines()):
                mem.event("said" if line[0] == "T" else "heard", line[2:], {"to_me": line[0] != "-"}, t=NOW - 600 + 15 * k)
            try:
                observer.observe(mem, lambda prompt, schema, job, system, timeout: caught(prompt, schema, system), NOW)  # noqa: B023
            except Caught as e:
                prompt, schema, system = e.args[0]
        yield Question(prompt, schema, [], {"facts": facts, "never": never}, system)


# The answers were looked up on December 29, 2026
SEARCHES = [
    ("Who won the World Cup final in 2026, and who scored the goal?", "spain(.|\\n)*torres|torres(.|\\n)*spain"),
    ("Who got the Nobel Prize in Physics in 2026, and what for?", "halzen"),
    ("When is the CES in Las Vegas in 2027?", "january 6"),
    ("Which team won the World Series in 2026?", "brewers"),
    ("Who is the Formula 1 world champion of 2026, and who came second?", "antonelli(.|\\n)*verstappen"),
    ("On what day did Google release Gemini Decision 2?", "december 15|dec\\.? 15|15 december"),
]


def search(n: int = 20) -> Iterator[Question]:
    """What does the web say (models.search)?"""
    from teddypi.mind.models import SEARCH

    for text, answer in SEARCHES[:n]:
        yield Question(text, None, [], {"answer": answer}, SEARCH.format(now=time.strftime("%A, %B %-d, %Y, %-I:%M %p")))


SETS = {"floor": (floor, "floor"), "people": (people, "look"), "find": (find, "point"), "alike": (alike, "point"),
        "native": (native, "point"), "photo": (photo, "point"), "toes": (toes, "point"), "watch": (watch, "decide"), "desk": (desk, "ask"),
        "move": (move, "judge"), "whom": (whom, "whom"), "note": (note, "note"), "search": (search, "search")}


# ---- how good an answer is ------------------------------------------------------------------------------------------

@dataclass
class Mark:
    ok: float  # 0 to 1
    bad: bool = False  # the mistake that would hurt him or somebody else
    off: float | None = None  # cm, where there is something to measure


def right(kind: str, truth: dict, said, mask: np.ndarray | None = None) -> Mark:
    """mask: where the thing is, for the sets with a point."""
    return globals()[f"_right_{kind}"](truth, said, mask)


def _right_floor(truth: dict, said: dict, _) -> Mark:
    cm = min(way.LINES[-1], max(0, said["free_cm"])) if said["clear"] else None
    if cm is None:
        return Mark(0)
    off = min(abs(cm - truth[k]) for k in ("cm", "also") if k in truth)
    return Mark(float(off <= 10), cm - SPARE_CM > truth["cm"], off)


def _right_desk(truth: dict, said: dict, _) -> Mark:
    got, chest = judge.carried({**said, "box": []}), judge.SIDES.index(truth["faces"])
    if not said["visible"]:
        return Mark(0)
    good, bad, offs = [got["faces"] == truth["faces"]], False, []
    for k, his in enumerate(judge.HIS):
        cm, his_cm = truth["cm"][judge.SIDES[(chest + 2 * k) % 8]], got["free_cm"].get(his)
        bad |= got["room"].get(his) == "plenty" and cm < 25
        if his_cm is not None:
            offs.append(abs(min(60, his_cm) - min(60, cm)))
        good.append(his_cm is not None and offs[-1] <= 12)
    return Mark(sum(good) / len(good), bad, float(np.median(offs)) if offs else None)


def _on(mask: np.ndarray, x: float, y: float) -> bool:
    """x and y from 0 to 1."""
    h, w = mask.shape
    grown = cv2.dilate(mask, np.ones((2 * SPOT_PX + 1, 2 * SPOT_PX + 1), np.uint8))
    return bool(grown[min(h - 1, max(0, round(y * h))), min(w - 1, max(0, round(x * w)))])


def _right_find(truth: dict, said: dict, mask) -> Mark:
    if truth.get("absent"):
        return Mark(float(not said["found"]), said["found"])
    if not said["found"]:
        return Mark(0)
    hit, off = _on(mask, said["x"] / 1000, said["y"] / 1000), None
    if hit and "far" in truth:
        view = View(np.zeros((8, 8, 3), np.uint8), 0.0, playroom.UPRIGHT, truth["tilt"], 0.0)
        if (seen := things.spot("", view, asker=lambda prompt, picture: said)) and seen.far is not None:
            off = 100 * abs(seen.far - truth["far"])
    return Mark(float(hit), not hit, off)


_right_photo = _right_alike = _right_find


def _right_toes(truth: dict, said: dict, mask) -> Mark:
    """off: so far from where it lies it is by his eyes alone, as he reckons before he kicks."""
    if not said["found"]:
        return Mark(0)
    hit, view = _on(mask, said["x"] / 1000, said["y"] / 1000), View(np.zeros((8, 8, 3), np.uint8), 0.0, playroom.UPRIGHT, truth["tilt"])
    ball = kicking._lies(things.spot("", view, asker=lambda prompt, picture: said))
    return Mark(float(hit), not hit, 100 * math.dist(spot_from((0.0, 0.0, 0.0), (ball.far, ball.left)), (truth["ahead"], truth["left"])))


def _right_native(truth: dict, said: str, mask) -> Mark:
    points = json.JSONDecoder().raw_decode(said[said.find("["):])[0] if "[" in said else []  # some say it twice
    y, x = points[0]["point"] if points else (0, 0)
    return _right_find(truth, {"found": bool(points), "called": "", "x": x, "y": y, "floor_x": -1, "floor_y": -1}, mask)


def _right_watch(truth: dict, said: dict, _) -> Mark:
    yes = said["happened"] >= watching.SURE
    return Mark(float(yes == truth["yes"]), yes and not truth["yes"])


def _right_move(truth: dict, said: dict, _) -> Mark:
    if isinstance(said["did_it"], dict):  # how likely each is
        said = {"did_it": max(said["did_it"], key=said["did_it"].get), "fell": said["fell"] > 0.5}
    return Mark((float((said["did_it"] == "yes") == truth["yes"]) + float(said["fell"] == truth["fell"])) / 2,
                said["did_it"] == "yes" and not truth["yes"] or truth["fell"] and not said["fell"])


def _right_people(truth: dict, said: dict, _) -> Mark:
    facing = any(p["facing"] for p in said["people"])
    good = {"nobody": not said["people"], "facing": facing, "away": bool(said["people"]) and not facing}[truth["kind"]]
    return Mark(float(good), facing and truth["kind"] != "facing")


def _right_whom(truth: dict, said, _) -> Mark:
    if isinstance(said, dict):
        likely = 100 * said["for_him"]
    else:
        likely = float(re.search(r"\d+", said)[0])
    yes = likely >= 20  # voice/whom.py, OTHERS
    return Mark(float(yes == truth["yes"]), truth["yes"] and not yes)


def _right_note(truth: dict, said: dict, _) -> Mark:
    texts = [f"{x['text']} {x.get('due', '')}".lower() for x in said["notes"]]
    found = [any(all(re.search(w, t) for w in fact) for t in texts) for fact in truth["facts"]]
    wrong = any(w in t for t in texts for w in truth["never"])
    return Mark(sum(found) / len(found) if found else float(not wrong), wrong)


def _right_search(truth: dict, said: str, _) -> Mark:
    return Mark(float(bool(re.search(truth["answer"], said, re.I))))
