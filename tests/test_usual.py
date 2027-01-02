"""Which move he does when somebody says only "wave" (motion/usual.py)."""

import json

import pytest

from teddypi.core import bus, settings
from teddypi.core.client import LIKE
from teddypi.core.paths import user_dir
from teddypi.lab.moves import file_digest, read_file
from teddypi.motion import usual


def mine(name, folder="lab/moves", **more):
    """A move that he made up himself: this one of his, under another name."""
    path = user_dir() / folder / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"move": read_file(usual.MOVES / "wave_right.json")["move"] | {"name": name, **more}}))


def steps(name, gait, **numbers):
    """Steps of his own that have passed their check."""
    path = user_dir() / "moves" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(row := {"gait": gait, "numbers": numbers, "description": "in his own way"}))
    path.write_text(json.dumps(row | {"verified": {"digest": file_digest(path)}}))
    return path


def test_the_words_and_what_can_take_their_place():
    wave, dance, walk = usual.all()
    assert (wave["name"], wave["value"], wave["default"]) == ("wave", "wave_right", "wave_right")
    assert {"wave_right", "wave_left", "wave_small", "wave_big", "wave_both", "goodbye"} <= set(wave["options"])  # and whatever he learns
    assert {"dance_little", "dance_disco", "macarena", "ymca", "chicken_dance"} <= set(dance["options"])
    assert (walk["name"], walk["value"], set(walk["options"])) == ("walk_forward", "walk_forward", {"walk_forward", *LIKE})
    assert all(row["says"] and row["options"][row["value"]] for row in (wave, dance, walk))
    mine("wave_2", description="wave hello with the right hand, slower")
    assert usual.all()[0]["options"]["wave_2"].endswith("slower")


def test_another_wave_from_now_on_and_back(tmp_path):
    assert usual.of("wave") == "wave" and usual.of("bow") == "bow"
    with bus.subscribe("usual") as told:
        got = usual.change("wave", "Wave both")
        assert (got["value"], got["was"]) == ("wave_both", "wave_right")
        assert told.get(2).data == {"name": "wave", "move": "wave_both", "was": "wave_right"}
    assert usual.of("wave") == "wave_both" and usual.of("wave_right") == "wave_right"
    assert json.loads((user_dir() / "usual.json").read_text()) == {"wave": "wave_both"}
    assert usual.change("wave", "goodbye")["was"] == "wave_both"
    assert usual.change("wave")["value"] == "wave_right" and usual.of("wave") == "wave" and not usual.chosen()


def test_the_place_of_any_other_gesture_can_be_taken_too():
    mine("bow_2", description="a deep bow")
    assert usual.change("bow", "bow_2")["was"] == "bow" and usual.of("bow") == "bow_2"
    row = next(row for row in usual.all() if row["name"] == "bow")
    assert set(row["options"]) == {"bow", "bow_2"} and row["default"] == "bow"
    assert usual.change("wave", "bow")["value"] == "bow_2"  # what he does by now when he is told to bow
    assert usual.change("bow", "bow")["value"] == "bow" and usual.chosen() == {"wave": "bow_2"}
    assert usual.change("dance", "wave")["value"] == "bow_2"


def test_a_walk_of_his_own_is_a_setting_like_any_other():
    with pytest.raises(ValueError, match="usual walk_forward can be .*walk_penguin"):
        settings.change("usual walk_forward", "my_walk")
    steps("my_walk", "walk_forward", lift=24)
    for name, move, now in (("usual walk_forward", "my_walk", "my_walk"), ("Usual walk forward", "default", "walk_forward"),
                            ("usual walk_forward", "Walk penguin", "walk_penguin"), ("usual walk_forward", "My walk", "my_walk"),
                            ("usual walk_forward", "walk_forward", "walk_forward")):
        got = settings.change(name, move)
        assert got["ok"] and got["is"] == now == usual.of("walk_forward"), (name, move)
    with pytest.raises(ValueError, match="something else than turn left"):
        settings.change("usual turn_left", "my_walk")


def test_to_the_left_and_to_the_right_change_together():
    steps("my_quick_left", "quick_left"), steps("my_quick_right", "quick_right"), steps("step_left_140", "step_left")
    with bus.subscribe("usual") as told:
        assert usual.change("quick_right", "my_quick_right")["was"] == "quick_right"
        assert [told.get(2).data["name"] for _ in range(2)] == ["quick_right", "quick_left"]
    usual.change("step_left", "step_left_140")  # there is none like it to the other side
    assert usual.chosen() == {"quick_right": "my_quick_right", "quick_left": "my_quick_left", "step_left": "step_left_140"}
    assert usual.change("quick_left", "quick_left")["was"] == "my_quick_left"  # "turn like before"
    assert usual.chosen() == {"step_left": "step_left_140"}


def test_his_usual_one_may_get_another_name():
    mine("shown_1")
    usual.change("wave", "shown_1")
    mine("royal_wave")
    usual.renamed("shown_1", "royal_wave")
    usual.renamed("bow_2", "deeper_bow")  # nobody has chosen that one
    assert usual.of("wave") == "royal_wave" and usual.of("bow") == "bow"


def test_a_move_that_he_forgets_does_not_leave_its_place_to_the_next_one():
    mine("shown_1")
    usual.change("wave", "shown_1")
    usual.change("bow", "wave_both")
    usual.forgotten("shown_1")
    mine("shown_1")  # another one, which has got the same name
    assert usual.chosen() == {"bow": "wave_both"}


def test_an_update_does_not_undo_a_choice():
    path = steps("my_walk", "walk_forward", lift=24)
    checked = path.read_text()
    usual.change("walk_forward", "my_walk")
    path.write_text(json.dumps(json.loads(checked) | {"verified": {"digest": "of an older gait.py"}}))
    assert usual.of("walk_forward") == "walk_forward" and usual.wanted() == {"walk_forward": "my_walk"}
    usual.change("wave", "wave_both")  # meanwhile
    path.write_text(checked)
    assert usual.of("walk_forward") == "my_walk" and usual.of("wave") == "wave_both"


@pytest.mark.parametrize("name, move, why", [
    ("wave", "moonwalk", "no gesture called moonwalk"), ("moonwalk", "wave", "no gesture called moonwalk"),
    ("wave", "walk_fast", "walk fast"), ("walk_forward", "walk_fast", "walk forward"), ("stand", "bow", "stand"),
    ("wave", "stand_tall", "stand tall"), ("kneel", "bow", "kneel"), ("get_up_back", "bow", "get up back"),
    ("wave", "lie_down", "lie down"), ("talk_far_left", "bow", "talk")])
def test_what_his_body_counts_on_stays_what_it_is(name, move, why):
    with pytest.raises(ValueError, match=why):
        usual.change(name, move)
    assert not usual.chosen()


def test_a_damaged_file_does_not_keep_him_from_waving():
    user_dir().mkdir(parents=True, exist_ok=True)
    (user_dir() / "usual.json").write_text("{")
    assert usual.of("wave") == "wave" and usual.change("wave", "wave_left")["value"] == "wave_left"
