"""The page of tools/browser_sim has its own copy of the gait, of his balance sensor and of the ankle that answers it: they
have to do exactly what motion/gait.py, lab/feel.py and motion/balance.py do."""

import importlib.util
import json
import math
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from teddypi.lab import feel
from teddypi.lab import moves as lab_moves
from teddypi.lab.calibration import Calibration
from teddypi.lab.joints import JOINTS
from teddypi.lab.physics import SIDS
from teddypi.motion import gait, recovery
from teddypi.teddyd import server
from teddypi.teddyd.movebook import LIFTED_MM, STEADILY, MoveBook
from teddypi.teddyd.studio import Studio

PAGE = Path(__file__).parents[1] / "tools" / "browser_sim"
ASKED = [{"forward": 50, "seconds": 3.0}, {"forward": -32, "seconds": 2.0}, {"side": 25, "seconds": 2.0}, {"seconds": 1.5},
         {"heading": 40.0}, {"heading": -40.0}, {"turn": 12.0}, {"turn": 12.0, "forward": 20.0}]
WALKS = """
({ numbers, played }) => played.map(([asked, senses]) => {
  const walk = new (asked.firm ? page.Firm : asked.twists ? page.Pivot : page.Walk)(numbers, asked);
  return senses.map((s, i) => (i ? walk.step(s, numbers.FRAME_S) : walk.start(s)));
})"""
FEELS = """
({ numbers, up, wrong, samples }) => {
  const feel = new page.Feel(numbers, up, wrong);
  return samples.map(([acc, gyro]) => { feel.read(acc, gyro); return [...feel.up, ...feel.gyro, ...feel.bias, feel.heading]; });
}"""
BALANCES = """
({ numbers, frames, leg, senses, dt }) => {
  const he = new page.Balanced(numbers, frames, leg);
  return senses.map((s) => [he.step(s, dt), he.done]);
}"""
TOLD = "({ counts, poses }) => poses.map((pose) => page.whole(pose, counts))"
POSTURES = """
({ names, limits, seen }) => seen.map(([up, joints]) => Object.create(page.Teddy.prototype, {
  senses: { value: { up, gyro: [0, 0, 0] } }, joints: { value: names.map((n) => joints[n]) },
  facts: { value: { recovery: limits } }, body: { value: { joints: names } } }).posture)"""
BACK = """
({ names, facts, stand, seen }) => seen.map(([up, joints]) => {
  const is = (value) => ({ value }), he = Object.create(page.Teddy.prototype, { senses: is({ up, gyro: [0, 0, 0] }),
    joints: is(joints), told: is(null), standing: is(stand), facts: is(facts), body: is({ joints: names }) });
  return he.interrupted ? he.steadyWay() : null;
})"""
STOPS = """
({ names, stand, stopped, limits }) => stopped.map(([joints, moving]) => {
  const is = (value) => ({ value }), said = [], he = Object.create(page.Teddy.prototype, { facts: is({ recovery: limits }),
    senses: is({ up: [-1, 0, 0], gyro: [0, 0, 0] }), joints: is(joints), standing: is(stand), dt: is(0.004),
    body: is({ joints: names, qadr: names.map((_, i) => i) }), data: is({ qpos: joints, qvel: [0, 0, 0, 0, 0, 0] }),
    motors: is((on) => said.push([on, he.idle])), on: is((what) => said.push(what)) });
  he.state = moving ? "moving" : "standing";
  he.stop();
  while (he.state !== "resting") he.watch();
  return said;
})"""
FALLS = """
({ times }) => {
  const heard = [], he = Object.create(page.Teddy.prototype, {
    onHisFeet: { value: true }, interrupted: { value: false }, motors: { value() {} },
    on: { value: (what) => heard.push(what) } });
  he.goTo(0.3, 0.5);
  for (let i = 0; i < times; i++) { he.fall(); he.up(); }
  return heard;
}"""

SINKS = """
({ leans }) => leans.map(([lean, doing, wish]) => {
  const is = (value) => ({ value }), said = [], tags = { kneel: ["legs", "rest"], bow: ["body"], wave: ["arms"] };
  const leaning = { get() { return this.lean; } };
  const he = Object.create(page.Teddy.prototype, { tilt: leaning, ahead: leaning,
    posture: { get() { return this.lean ? "standing" : "kneeling"; } },
    onHisFeet: { get() { return this.lean < 20 && this.lean > 0; } },
    handsOnly: is((row) => row.tags.includes("arms")), onHisKnees: is(() => []), interrupted: is(false), motors: is(() => 0),
    segments: is(() => []), moves: is(new Map(Object.entries(tags).map(([name, tags]) => [name, { name, tags }]))),
    on: is((what, about) => said.push([what, about?.name || about])) });
  he.lean = lean; he.start({ name: doing });
  if (wish === "go") he.goTo(1, 0); else he.play(wish);
  he.lean = 0;  // he is on his knees by now
  if (he.state === "moving") he.finished();
  return [said, he.state];
})"""

TWIST = """
({ wishes }) => wishes.map((wish) => {
  const is = (value) => ({ value }), said = [], rows = ["quick_left", "wave", "bow"].map((name) => [name, { name, tags: [] }]);
  const turn = Object.create(page.Pivot.prototype, { start: is(() => 0), finish: is(() => said.push("finishes his twist")) });
  const he = Object.create(page.Teddy.prototype, { tilt: is(3), ahead: is(3), posture: is("standing"), onHisFeet: is(true),
    interrupted: is(false), motors: is(() => 0), feeling: is(() => ({ now: () => 0 })), facts: is({ walk: { FRAME_S: 0.02 } }),
    segments: is(() => []), moves: is(new Map(rows)), on: is((what, about) => said.push([what, about?.name])) });
  he.start({ name: "quick_left" }, { queue: [() => he.steered(turn), () => said.push("and then a wave")] });
  he.program = he.queue.shift()();
  if (wish === "go") he.goTo(1, 0); else he.play(wish);
  he.program = null;
  he.queue.forEach((next) => next());
  he.finished();
  return said;
})"""

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _build():
    spec = importlib.util.spec_from_file_location("browser_sim_build", PAGE / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _in_the_page(does: str, given: dict):
    """What a function of the page's code makes of `given`."""
    run = f"""(async () => {{ const page = await import(process.argv[1]), does = {does};
      console.log(JSON.stringify(does(JSON.parse(require("node:fs").readFileSync(0))))); }})()"""
    ran = subprocess.run(["node", "--input-type=commonjs", "-e", run, str(PAGE / "teddy.js")], input=json.dumps(given),
                         text=True, capture_output=True, timeout=60)
    assert ran.returncode == 0, ran.stderr[-600:]
    return json.loads(ran.stdout)


def _senses(rng: random.Random, turn: float, seconds: float = 7) -> list[dict]:
    """Seven seconds of somebody who sways, and turns by `turn` degrees in the first four."""
    out, sway = [], [(rng.uniform(1, 5), rng.uniform(2, 9), rng.uniform(0, 6)) for _ in range(2)]
    for i in range(round(seconds / gait.FRAME_S)):
        t = i * gait.FRAME_S
        pitch, roll = (math.radians(a * math.sin(w * t + p)) * min(1.0, t) for a, w, p in sway)
        out.append({"up": [-math.cos(pitch) * math.cos(roll), math.sin(roll), math.sin(pitch)],
                    "gyro": [rng.gauss(0, 5) * min(1.0, t) for _ in range(3)],
                    "heading": (170 + turn * min(1.0, t / 4) + 180) % 360 - 180})
    return out


def test_the_page_steps_as_he_does():
    rng = random.Random(4)
    played = [(asked, _senses(rng, asked.get("heading", 20.0) + 1)) for asked in ASKED]
    there = _in_the_page(WALKS, {"numbers": _build().walking(), "played": played})
    for (asked, senses), poses in zip(played, there, strict=True):
        walk = gait.Walk(**asked)
        mine = [walk.start(senses[0])] + [walk.step(s, gait.FRAME_S) for s in senses[1:]]
        assert walk.done or "turn" in asked, asked
        for i, (here, page) in enumerate(zip(mine, poses, strict=True)):
            assert page == pytest.approx(here, abs=1e-6), f"{asked}, frame {i}"


@pytest.mark.parametrize("name", [p.stem for p in sorted((PAGE.parents[1] / "data" / "moves").glob("*.json"))
                                  if "gait" in lab_moves.read_file(p)])
def test_the_page_does_every_walk_as_he_does(name):
    senses, build = _senses(random.Random(6), 10, 20), _build()
    walk = gait.made(lab_moves.read_file(PAGE.parents[1] / "data" / "moves" / f"{name}.json"))
    mine = [walk.start(senses[0])] + [walk.step(s, gait.FRAME_S) for s in senses[1:]]
    there, = _in_the_page(WALKS, {"numbers": build.walking(), "played": [(build.gaits()[name], senses)]})
    assert walk.done and max(abs(here[k] - mine[0][k]) for here in mine for k in here) > 5
    for i, (here, page) in enumerate(zip(mine, there, strict=True)):
        assert page == pytest.approx(here, abs=1e-6), f"frame {i}"


@pytest.mark.parametrize("heading", [130.0, -80.0])
def test_the_page_twists_as_he_does(heading):
    """A quick turn of several rounds, in which he rocks so much that he waits before a step."""
    senses, walk = _senses(random.Random(8), heading, 20), gait.Pivot(heading)
    lean = math.radians(15)
    senses = [s | {"up": [-math.cos(lean), 0.0, math.sin(lean)]} if 10 < i < 25 else s for i, s in enumerate(senses)]
    mine = [walk.start(senses[0])] + [walk.step(s, gait.FRAME_S) for s in senses[1:]]
    assert walk.done and walk.rounds > 2 and set(walk.ways) == {1, -1} and walk.time > walk.clock + 0.1
    asked = {"heading": heading, "twists": True}
    there, = _in_the_page(WALKS, {"numbers": _build().walking(), "played": [(asked, senses)]})
    for i, (here, page) in enumerate(zip(mine, there, strict=True)):
        assert page == pytest.approx(here, abs=1e-6), f"frame {i}"


@pytest.mark.parametrize("faces, tries", [
    (lambda t: 2.0 * min(t, 3), 0),  # a floor on which he does not get on
    (lambda t: min(30.0, 10 * t) - 9 * (4.5 < t < 7), 1),  # the pile turns him back while he puts his feet together
    (lambda t: -6.0 * max(0.0, t - 1.5), 0),  # his feet scrape over the carpet and take him the other way
])
def test_the_page_ends_a_turn_as_he_does(faces, tries):
    times = [i * gait.FRAME_S for i in range(round(14 / gait.FRAME_S))]
    senses = [{"up": [-1.0, 0.0, 0.0], "gyro": [0.0, 0.0, 0.0], "heading": faces(t)} for t in times]
    walk = gait.Walk(heading=30)
    mine = [walk.start(senses[0])] + [walk.step(s, gait.FRAME_S) for s in senses[1:]]
    assert walk.done and gait.TURN_TRIES - walk._tries == tries
    there, = _in_the_page(WALKS, {"numbers": _build().walking(), "played": [({"heading": 30}, senses)]})
    for i, (here, page) in enumerate(zip(mine, there, strict=True)):
        assert page == pytest.approx(here, abs=1e-6), f"frame {i}"


def test_the_page_tells_his_servos_whole_counts():
    cal, rng = Calibration(), random.Random(2)
    poses = [[rng.uniform(-90, 90) for _ in SIDS] for _ in range(50)]
    counts = [[cal.to_deg(s, 0), cal.to_deg(s, 1) - cal.to_deg(s, 0)] for s in SIDS]
    for pose, page in zip(poses, _in_the_page(TOLD, {"counts": counts, "poses": poses}), strict=True):
        assert page == pytest.approx([cal.to_deg(s, cal.to_pulse(s, v)) for s, v in zip(SIDS, pose)], abs=1e-6)


def test_the_page_feels_as_he_does():
    """Standing still, swaying, jolts, a moment in the air, lying still: with a crooked sensor and wrong zero points."""
    rng, wrong = np.random.default_rng(7), np.random.default_rng(1)
    he = feel.Feeler(up := [0.05, -0.02, 0.998], np.random.default_rng(1))
    crooked, zero = wrong.normal(0, feel.CROOKED_DEG, 2), wrong.uniform(-1, 1, 3) * feel.ZERO_DPS
    samples, seen, rests = [], [], 0
    for i in range(620):
        t = i * feel.IMU_S
        sways, jolts, flies, lies = 1.2 < t < 4, 2.5 < t < 2.8, 3 < t < 3.1, t > 4
        lean = math.radians(20) * math.sin(4 * (t - 1.2)) if sways else 0.0
        way = np.array([0, 1, 0.02]) if lies else np.array([0.03, math.sin(lean), math.cos(lean)])
        acc = 9.81 * way / np.linalg.norm(way) + rng.normal(0, 0.05 if not jolts else 6, 3)
        gyro = np.array([-math.radians(80) * math.cos(4 * (t - 1.2)), 0.3, 0.5]) * sways + rng.normal(0, 0.003, 3)
        samples.append(((acc * (0.01 if flies else 1)).tolist(), gyro.tolist()))
    for acc, gyro in samples:
        he.read(np.array(acc), np.array(gyro))
        rests += he.gyro == (0.0, 0.0, 0.0)
        seen.append([*he.up, *he.gyro, *he.bias, he.heading])
    assert 100 < rests < 500
    there = _in_the_page(FEELS, {"numbers": _build().balancing()[0], "up": up, "samples": samples,
                                 "wrong": {"crooked": crooked.tolist(), "zero": zero.tolist()}})
    np.testing.assert_allclose(there, seen, atol=1e-7)


@pytest.mark.parametrize("name", ["kick_left", "pose_crane", "get_up_back"])  # on his right leg, his left leg, both
def test_the_page_balances_as_he_does(name):
    move = lab_moves.read_file(PAGE.parents[1] / "data" / "moves" / f"{name}.json")["move"]
    _, he = lab_moves.steering(lab_moves.compile_move(move, Calibration(), lab_moves.standing()))
    ms = np.diff([0, *he.ends]) * 1000
    senses = _senses(random.Random(5), 0) * 3
    there = _in_the_page(BALANCES, {"numbers": _build().balancing()[1], "leg": move["balance"], "dt": gait.FRAME_S,
                                    "senses": senses, "frames": [[float(t), pose] for t, pose in zip(ms, he.poses)]})
    moved, ankle = 0, f"{he.legs[0]}_ankle_pitch"
    for i, (sense, (page, done)) in enumerate(zip(senses, there, strict=True)):
        here = he.step(sense, gait.FRAME_S)
        moved = max(moved, abs(here[ankle] - he.pose()[ankle]))
        assert page == pytest.approx(here, abs=1e-6) and done == he.done, f"frame {i}"
        if done:
            break
    assert he.done and moved > 2


def _poses(name: str) -> list[dict[int, float]]:
    """Degrees by servo, frame by frame, as he plays that move from the stand."""
    move = lab_moves.read_file(PAGE.parents[1] / "data" / "moves" / f"{name}.json")["move"]
    return [f["pose"] for f in lab_moves.compile_move(move, Calibration(), lab_moves.standing())["frames_deg"]]


def _broken_off() -> list[dict[int, float]]:
    """On one leg, in the middle of steps, low on both legs, near the stand."""
    out = [pose for name in ("kick_left", "one_leg_right", "pose_crane", "bow", "rest", "wave_right")
           for pose in _poses(name)[::4]]
    for walk in (gait.Walk(forward=50, seconds=3.0), gait.Pivot(60.0)):
        senses = _senses(random.Random(3), 0)
        steps = [walk.start(senses[0])] + [walk.step(s, gait.FRAME_S) for s in senses[1:]]
        out += [{s: pose[JOINTS[s].name] for s in SIDS} for pose in steps[::9]]
    return out


def test_out_of_a_step_and_off_one_leg_the_page_gets_back_as_he_does(tmp_path):
    cal, rng, seen, mine = Calibration(), random.Random(9), [], []
    for pose in _broken_off():
        counts = {s: cal.to_pulse(s, deg) for s, deg in pose.items()}
        pitch, roll = (math.radians(rng.uniform(-12, 12)) for _ in range(2))
        up = [-math.cos(pitch) * math.cos(roll), math.sin(roll), math.sin(pitch) * math.cos(roll)]
        book = MoveBook(Studio(tmp_path), lambda c=counts: {"raw": c, "held": c}, up=lambda u=up: u)
        seen.append((up, [cal.to_deg(s, counts[s]) for s in SIDS]))
        mine.append(book.steadily().plan if book.interrupted() else None)
    facts = {"walk": _build().walking(), "steadily": {"pace": STEADILY, "lifted_mm": LIFTED_MM}}
    there = _in_the_page(BACK, {"names": [JOINTS[s].name for s in SIDS], "stand": [lab_moves.standing()[s] for s in SIDS],
                                "facts": facts, "seen": seen})
    for here, page in zip(mine, there, strict=True):
        assert (here is None) == (page is None)
        if here:
            (start, *way), legs = page
            assert legs == here["balance"] and start[0] == 0 and [ms for ms, _ in way] == [ms for ms, _ in here["frames"]]
            for (_, pose), (_, counts) in zip(way, here["frames"], strict=True):
                assert pose == pytest.approx([cal.to_deg(s, counts[s]) for s in SIDS], abs=0.13)
    assert {None if m is None else m["balance"] for m in mine} == {None, "left", "right", "both"}


def test_stopped_on_one_leg_the_page_holds_on_as_he_does():
    """In the stand, on one leg, low on both, and on one leg when no move was going on: when does he let go?"""
    stand, squat = lab_moves.standing(), _poses("rest")[-1]
    crane = max(_poses("pose_crane"), key=lambda pose: abs(pose[3] - pose[11]))
    limits = {"upright_deg": recovery.UPRIGHT_DEG, "off_his_soles_deg": recovery.OFF_HIS_SOLES_DEG}
    stopped = [(stand, True), (crane, True), (squat, True), (crane, False)]
    said = _in_the_page(STOPS, {"names": [JOINTS[s].name for s in SIDS], "stand": [stand[s] for s in SIDS], "limits": limits,
                                "stopped": [([pose[s] for s in SIDS], moving) for pose, moving in stopped]})
    assert [what for _, what in said] == ["rests"] * 4 and all(on is False for (on, _), _ in said)
    soon, late = server.IDLE_RELAX_S, server.HOLDS_ON_S
    assert [round(after, 1) for (_, after), _ in said] == [soon, late, late, soon]


def test_asked_for_something_on_his_way_down_the_page_goes_down_first():
    """Not before he leans, and not out of a bow: that he can break off anywhere."""
    knees, begins = ["later", "kneel"], ["moves", "kneel"]
    there = _in_the_page(SINKS, {"leans": [(25, "kneel", "wave"), (25, "kneel", "bow"), (25, "kneel", "go"), (10, "kneel", "bow"),
                                           (25, "bow", "wave"), (25, "kneel", "kneel")]})
    assert there[0] == [[begins, knees, ["done", "kneel"], ["moves", "wave"]], "moving"]  # on his knees his hands are free
    assert there[1] == [[begins, knees, ["done", "kneel"]], "down"] == there[2]  # and for a bow or a walk he gets up again
    assert there[3][0][:2] == [begins, ["moves", "bow"]] and there[4][0][:2] == [["moves", "bow"], ["falls", "bow"]]
    assert there[5][0][1:3] == [knees, ["done", "kneel"]]


def test_asked_for_something_in_a_quick_turn_the_page_finishes_the_twist_he_is_in():
    """Cut off there he fell. What would have come after it is left out."""
    for wish, said in zip(("bow", "go"), _in_the_page(TWIST, {"wishes": ["bow", "go"]}), strict=True):
        assert said == [["moves", "quick_left"], "finishes his twist", ["done", "quick_left"], ["moves", wish]]


def test_the_page_gets_the_frames_of_a_move_that_flows():
    """It knows nothing of the curve (motion/flow.py): it plays them one by one, and only from the stand they begin in."""
    build, path = _build(), PAGE.parents[1] / "data" / "moves" / "wave_right.json"
    move, row = lab_moves.read_file(path)["move"], build.for_the_page(path)
    frames = lab_moves.compile_move(move, Calibration(), lab_moves.standing())["frames_deg"]
    assert move["flow"] and [(ms, eases) for ms, eases, _ in row["keys"]] == [(f["ms"], 0) for f in frames]
    for (*_, pose), frame in zip(row["keys"], frames, strict=True):
        assert pose == pytest.approx([frame["pose"][s] for s in SIDS], abs=0.01)
    everywhere = move | {"keyframes": [{"ms": 400, "pose": {JOINTS[s].name: 0.0 for s in SIDS}}]}
    assert not build.begins_here(everywhere) and build.begins_here({k: v for k, v in everywhere.items() if k != "flow"})


def test_the_page_leaves_out_what_his_hands_do():
    """There is nothing on it that he could pick up."""
    files = {p.stem: lab_moves.read_file(p) for p in (PAGE.parents[1] / "data" / "moves").glob("*.json")}
    assert {m["name"] for m in _build().everyday()} == {name for name, row in files.items() if "hands" not in row}


def test_after_a_fall_he_walks_on_to_where_somebody_pointed_but_only_once():
    assert _in_the_page(FALLS, {"times": 2}) == ["moves", "falls", "up", "moves", "falls", "up"]


def test_the_page_tells_knees_and_seat_apart_as_he_does():
    """Every keyframe of the ways down and up again, leaning by anything from flat on his back to flat on his face."""
    build, names = _build(), [JOINTS[s].name for s in SIDS]
    rows = {name: build.for_the_page(PAGE.parents[1] / "data" / "moves" / f"{name}.json")
            for name in ("kneel", "sit_down", "lie_down", "bow", "get_up_kneeling", "get_up_sitting")}
    seen = [([-math.cos(math.radians(lean)), 0.02, math.sin(math.radians(lean))], dict(zip(names, pose)))
            for row in rows.values() for *_, pose in row["keys"] for lean in range(-90, 91, 10)]
    limits = {"upright_deg": recovery.UPRIGHT_DEG, "off_his_soles_deg": recovery.OFF_HIS_SOLES_DEG}
    there = _in_the_page(POSTURES, {"names": names, "limits": limits, "seen": seen})
    mine = [recovery.posture({"up": up, "joints": joints}) for up, joints in seen]
    lies = lambda how: how if how in ("standing", "kneeling", "sitting") else "lying"  # noqa: E731
    assert there == [lies(how) for how in mine]
    assert {"standing", "kneeling", "sitting", "lying"} == set(there)
    assert [row.get("to") for row in rows.values()] == ["kneeling", "sitting", "lying", None, "up", "up"]
