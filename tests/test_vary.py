"""A move that he has, a bit differently (lab/vary.py), kept, chosen and learned by heart (Lab.vary, lab/by_heart.py)."""

import json

import pytest
from conftest import needs_model, until

from teddypi.core import bus
from teddypi.core.client import BodyError
from teddypi.core.paths import user_dir
from teddypi.lab.calibration import Calibration
from teddypi.lab.library import BASIC, Library
from teddypi.lab.moves import MoveError, compile_move, read_file, standing, validate
from teddypi.lab.service import KEPT, Lab, LabError
from teddypi.lab.vary import Changes, swings, vary, ways_to
from teddypi.motion import usual
from teddypi.teddyd.movebook import MoveBook
from teddypi.teddyd.studio import Studio

CAL = Calibration()


def his(name):
    return read_file(BASIC / f"{name}.json")["move"]


def path(move, joint):
    """How a joint goes, in degrees, one value for each keyframe that names it."""
    return [k["pose"][joint] for k in move["keyframes"] if joint in k["pose"]]


def seconds(move):
    return compile_move(move, CAL, standing())["duration_ms"] / 1000


# ---- in numbers -------------------------------------------------------------------------------------------------------

def test_slower_is_the_same_way_in_more_time():
    wave = validate(his("wave_right"))
    slow = vary(wave, "wave_2", Changes(tempo=0.5))
    assert [k["pose"] for k in slow["keyframes"]] == [k["pose"] for k in wave["keyframes"]]
    assert seconds(slow) == pytest.approx(2 * seconds(wave), rel=0.02)
    assert (slow["name"], slow["like"]) == ("wave_2", {"move": "wave_right", "tempo": 0.5})
    assert slow["description"] == wave["description"] + ", much slower" and slow["tags"] == wave["tags"]


def test_a_bigger_wave_swings_further_and_still_ends_in_the_stand():
    wave, big = validate(his("wave_right")), vary(his("wave_right"), "wave_2", Changes(size=1.5))
    now, then = path(wave, "right_elbow"), path(big, "right_elbow")
    swing = lambda way: max(way[2:-2]) - min(way[2:-2])  # noqa: E731
    assert (swing(now), swing(then)) == (40, pytest.approx(60)) and sum(then[2:4]) == pytest.approx(sum(now[2:4]))
    assert big["keyframes"][-1] == wave["keyframes"][-1]
    leans = lambda size: vary(his("goodbye"), "new", Changes(size=size))["limits"]["max_tilt_deg"]  # noqa: E731
    assert (leans(0.7), leans(1.25), leans(2.0)) == (32, 40, 45)


@pytest.mark.parametrize("name", ["wave_right", "wave_both", "clap", "shake_hands", "drums"])
def test_to_and_fro_as_often_as_somebody_says(name):
    often = swings(his(name))
    for n in (often - 1, often + 2):
        move = vary(his(name), "new", Changes(swings=n))
        assert swings(move) == n and move["keyframes"][-1]["pose"].keys() >= {"left_knee", "right_hip_pitch"}
        assert (seconds(move) > seconds(his(name))) == (n > often)
    at_about_the_same_pace = next(ways_to(his(name), "new", Changes(swings=often + 2), CAL))["like"].get("tempo", 1) >= 0.9
    assert at_about_the_same_pace


def test_nothing_goes_to_and_fro_in_a_bow():
    assert swings(his("bow")) == 0
    with pytest.raises(MoveError, match="to and fro"):
        vary(his("bow"), "bow_2", Changes(swings=3))


def test_with_the_other_hand():
    left = vary(his("wave_right"), "wave_2", Changes(other_hand=True))
    assert max(path(left, "left_shoulder_roll")) == 108 and min(path(left, "right_shoulder_roll")) == -26
    assert left["description"] == "wave hello with the left hand"
    for both in ("thank_you", "squat"):  # the second one only says what one side does
        with pytest.raises(MoveError, match="both his sides"):
            vary(his(both), "new", Changes(other_hand=True))


def test_only_what_he_does_on_his_feet_and_on_the_spot():
    for name in ("kneel", "get_up_back", "lie_down"):
        with pytest.raises(MoveError, match="on his feet"):
            vary(his(name), "new", Changes(tempo=0.8))
    with pytest.raises(MoveError, match="tempo goes from"):
        Changes(tempo=5)


def test_one_change_after_the_other():
    both = Changes(tempo=0.8, other_hand=True).then(Changes(tempo=0.8, swings=5, other_hand=True))
    assert both == Changes(tempo=0.64, swings=5) and both.said("clap") == "clap, slower, to and fro 5 times"
    assert Changes(tempo=0.8).then(Changes(tempo=1.25)).said("clap") == "clap"


def test_no_further_and_no_quicker_than_his_joints_go():
    up = [m for m in ways_to(his("arms_up"), "arms_2", Changes(size=1.3), CAL)]
    assert all(not compile_move(m, CAL, standing())["errors"] for m in up)
    quick = list(ways_to(his("wave_right"), "wave_2", Changes(tempo=2.5), CAL))
    assert len(quick) == 1 and 1.2 <= quick[0]["like"]["tempo"] < 1.6  # as quick as it gets
    assert not list(ways_to(his("think_right"), "think_2", Changes(tempo=1.3), CAL))  # that would be 1.04


# ---- with the simulator -------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def world():
    from teddypi.lab.sim import World

    return World()


@pytest.fixture
def lab(world):
    return Lab(world, None, CAL, root=user_dir() / "lab", live=False)


@needs_model
def test_he_changes_his_wave_while_he_runs(lab):
    """"Wave a bit slower. Yes, like that, from now on." And then with the other hand."""
    slow = lab.vary("wave", Changes(tempo=0.75), usually=True)
    assert slow["move"] == "wave_2" and slow["usual"]["was"] == "wave_right" and usual.of("wave") == "wave_2"
    left = lab.vary("wave", Changes(other_hand=True))
    assert left["move"] == "wave_3" and left["like"] == {"move": "wave_right", "tempo": 0.75, "other_hand": True}
    assert "left hand, slower" in left["description"] and usual.of("wave") == "wave_2"
    assert {"wave_2", "wave_3"} < set(usual.all()[0]["options"])
    assert lab.vary("wave_3", Changes(tempo=1.3), usually=True)["usual"]["name"] == "wave_3"
    assert usual.change("wave_2", "wave_both")["name"] == "wave"  # his wave goes by both names


@needs_model
def test_what_cannot_be_says_why_and_leaves_nothing_behind(lab):
    with pytest.raises(LabError, match="joints go no further"):
        lab.vary("think_right", Changes(tempo=1.3))
    with pytest.raises(LabError, match="torque limit"):
        lab.vary("pose_heart", Changes(size=1.3))
    with pytest.raises(MoveError, match="only when he walks"):
        lab.vary("turn_left", Changes(tempo=0.8))
    assert not lab.library.own()


@needs_model
def test_a_walk_with_bigger_steps(lab):
    """"Take bigger steps." His body program steers him by the same rules, and he gets further with every count."""
    big = lab.vary("walk_forward", Changes(size=1.4))
    book = MoveBook(Studio(user_dir()), lambda: {"raw": {s: CAL.to_pulse(s, deg) for s, deg in standing().items()}, "held": {}})
    row = next(m for m in book.list() if m["name"] == big["move"] == "walk_forward_140")
    assert row["ok"] and row["like"] == big["like"] and row["description"] == big["description"]
    assert book.step("walk_forward_140").forward_m > 1.2 * book.step("walk_forward").forward_m


@needs_model
def test_only_the_newest_stay_and_the_one_that_somebody_chose(lab, monkeypatch):
    monkeypatch.setattr(lab, "simulate", lambda move, **_: {"passed": True, "report_id": None, "duration_s": 3.0})
    monkeypatch.setattr(lab.library, "report", lambda _: {"compiled": {"move": None}})
    dreamed = [lab.library.save(his("dance_little") | {"name": f"dance_{n}", "author": "dream"})["saved"] for n in range(1, 9)]
    for word in ("wave", "dance"):
        lab.vary(word, Changes(tempo=0.8), usually=True)
        for n in range(KEPT + 2):
            lab.vary(word, Changes(tempo=0.9 - 0.02 * n))
    assert [r["name"] for r in lab._numbered("wave")] == ["wave_2", *(f"wave_{n}" for n in range(5, 5 + KEPT))]
    assert [r["name"] for r in lab._numbered("dance")] == [*dreamed, "dance_9", *(f"dance_{n}" for n in range(12, 12 + KEPT))]
    assert lab.vary("wave", Changes(size=0.9))["move"] == f"wave_{5 + KEPT}"  # a number never comes again


@needs_model
def test_the_same_wish_again_is_the_same_move(lab, monkeypatch):
    slow = lab.vary("wave", Changes(tempo=0.75))
    assert lab.vary("wave", Changes(tempo=0.75)) == slow and lab.vary("wave", Changes(tempo=0.8))["move"] == "wave_3"
    lab.library.note_test(lab.library.get("wave_2")["move"], {}, {"digest": "of 64 worlds"})
    monkeypatch.setattr(lab, "simulate", None)  # he knows it by heart
    assert lab.vary("wave_right", Changes(tempo=0.75))["move"] == "wave_2"
    assert lab.vary("wave", Changes(tempo=0.75), usually=True)["usual"]["value"] == "wave_2" == usual.of("wave")
    assert [r["name"] for r in lab.library.own()] == ["wave_2", "wave_3"]


@needs_model
def test_he_learns_it_by_heart(lab):
    studio = Studio(user_dir())
    book = MoveBook(studio, lambda: {"raw": {s: CAL.to_pulse(s, deg) for s, deg in standing().items()}, "held": {}})
    lab.vary("wave", Changes(tempo=0.75))
    lab.library.save(his("bow") | {"name": "my_bow"})
    assert lab.by_heart.due() == ["wave_2"] and "wave_2" not in [m["name"] for m in book.list()]
    with bus.subscribe("skill_saved") as told:
        assert lab.by_heart.learn("wave_2")
        assert told.get(2).data["name"] == "wave_2"
    row = next(m for m in book.list() if m["name"] == "wave_2")
    assert row["ok"] and row["source"] == "self-made" and "wave" in row["tags"] and book.is_aside("wave_2")
    assert not lab.by_heart.due() and Library(user_dir() / "lab").get("wave_2")["tested"]["worlds"] == 64
    usual.change("bow", "my_bow")
    assert lab.by_heart.due() == ["my_bow"]  # somebody wants it from now on
    lab.library.save(lab.library.get("wave_2")["move"] | {"description": "another one", "return_ms": 700})
    assert "wave_2" in lab.by_heart.due() and "wave_2" not in [m["name"] for m in book.list()]
    lab.library.delete("my_bow")
    assert usual.of("bow") == "bow"  # he still knows how to bow


@needs_model
def test_from_the_words_to_his_body(world, teddy, monkeypatch):
    """"Wave a bit slower, and like that from now on": the robot's tool, the lab and his body program together. At first the
    lab simulates it once more and teddyd plays its frames, and as soon as he knows it by heart teddyd does it by itself."""
    from teddypi import mcp_server as server
    from teddypi.lab.robot import RobotLink
    from teddypi.lab.server import open_door

    monkeypatch.setenv("TEDDYPI_USER_DIR", str(teddy.body.studio.user_dir))
    lab = Lab(world, RobotLink(), CAL, root=user_dir() / "lab", live=False)
    stand = {s: CAL.to_pulse(s, deg) for s, deg in standing().items()}
    teddy.puppet.pos.update(stand)
    until(lambda: lab.feed.latest().joints == tuple(stand[s] for s in range(1, 17)))
    door = open_door(lab)
    try:
        got = server.change_move("wave", tempo=0.8, usually=True)
        assert (got["move"], got["job"]["state"], got["usual"]["value"]) == ("wave_2", "done", "wave_2")
        with pytest.raises(BodyError, match="wave_2"):
            teddy.c.call("act", move="wave_2")
        assert lab.by_heart.learn("wave_2")
        job = server.gesture("wave", wait=False)
        assert job["skill"] == "wave_2" and teddy.c.call("moves")["moves"][-1] is not None
        server.body.stop()
        assert next(m for m in server.body.moves() if m["name"] == "wave")["usual"] == "wave_2"
    finally:
        door.should_exit = True


def test_a_move_that_did_not_hold_up_is_not_his_and_not_tested_again(tmp_path, monkeypatch):
    lab = Library(user_dir() / "lab")
    lab.save(vary(his("wave_right"), "wave_2", Changes(tempo=0.75)))
    lab.note_test(lab.get("wave_2")["move"], {"as": ["another", "simulator"], "passed": 40, "worlds": 64}, None)
    book = MoveBook(Studio(user_dir()), dict)
    assert book._own("wave_2") is None and "verified" not in json.loads((user_dir() / "lab/moves/wave_2.json").read_text())
