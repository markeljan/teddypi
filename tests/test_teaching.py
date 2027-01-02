"""Learning a move from somebody's hands, as he is asked for it (abilities/teaching.py). How he feels and does it is in
test_motion_taught.py."""

import time
from threading import Event, Thread

import numpy as np
import pytest

from teddypi.abilities import AbilityError, teaching
from teddypi.core.files import keep, kept
from teddypi.core.paths import user_dir
from teddypi.lab.by_heart import ByHeart
from teddypi.lab.library import Library
from teddypi.lab.moves import MoveError
from teddypi.motion import usual
from teddypi.motion.around import Ended
from teddypi.motion.taught import Alone, Way
from teddypi.voice import eleven


@pytest.fixture
def he(monkeypatch, tmp_path):
    """His body learns whatever he is shown. His moves are in a library of their own."""
    class He:
        said, did, fails = [], [], None
        library = Library(user_dir() / "lab")
        lab = property(lambda self: self)

        def save(self, move, note=""):
            return self.library.save(move, note=note)

        def rename(self, name, new):
            try:
                self.library.rename(name, new)
            except MoveError as e:
                raise teaching.BodyError(str(e)) from e
            usual.renamed(name, new)

        def forget(self, name):
            try:
                self.library.delete(name)
            except MoveError as e:
                raise teaching.BodyError(str(e)) from e

    def felt(him, over, ready):
        if him.body.fails:
            raise him.body.fails
        ready()
        return Way(np.arange(50) * 0.04, {"left_elbow": np.linspace(0, 60, 50)})

    body = He()
    monkeypatch.setattr(teaching, "BodyClient", lambda: body)
    monkeypatch.setattr(teaching, "Turning", lambda b: type("Him", (), {
        "body": b, "takes_over": lambda self: None, "still_mine": lambda self: None})())
    monkeypatch.setattr(teaching, "felt", felt)
    monkeypatch.setattr(teaching, "does", lambda him, move: body.did.append(move["name"]) or move)
    monkeypatch.setattr(teaching, "_says", lambda text, wait_s=0.0: body.said.append(text))
    monkeypatch.setattr(teaching, "folder", lambda: tmp_path)
    return body


def names(he):
    return sorted(m["name"] for m in he.library.own())


def learned(name, **more):
    return {"learned": name, "seen": teaching.SEEN} | more


def test_he_is_shown_a_move_and_then_told_its_name(he):
    got = teaching.learn_move()
    assert got["learned"] == "shown_1" and got["but"] == teaching.ASKS in eleven.BY_HAND
    assert he.said == [teaching.BEGIN, teaching.MINE]  # they know when to let go, and when his arms will move ...
    assert {*he.said} <= {*eleven.ALWAYS}  # ... and it comes at once: recorded
    assert teaching.name_move("the royal wave!") == "It is called royal_wave now."
    assert names(he) == ["royal_wave"] and he.did == ["shown_1"]
    assert teaching.learn_move()["learned"] == "shown_1"  # another one
    assert names(he) == ["royal_wave", "shown_1"]
    teaching.name_move("helicopter", "royal wave")  # the older one
    assert names(he) == ["helicopter", "shown_1"]


def test_it_is_one_of_his_waves_when_they_call_it_that(he):
    teaching.learn_move("Royal wave")
    teaching.learn_move()
    teaching.name_move("robot dance")
    tags = {name: set(he.library.get(name)["move"]["tags"]) for name in names(he)}
    assert tags == {"royal_wave": {"shown", "wave"}, "robot_dance": {"shown", "dance"}}
    assert usual.change("wave", "royal_wave") and "robot_dance" in usual.all()[1]["options"]


def test_what_it_is_to_be_is_no_name_yet(he):
    """ "Can you learn a new wave from me?" The next one took its place, and he had never asked (2027-01-01)."""
    for n, words in enumerate(("a new wave", "another wave", "wave"), 2):
        assert teaching.learn_move(words) == learned(f"wave_{n}", but="What do you call that?")
    assert teaching.learn_move("my own move") == learned("shown_1", but="What do you call that?")
    assert "wave" in he.library.get("wave_3")["move"]["tags"]


def test_what_was_wrong_makes_room_for_what_they_show_him_then(he):
    """ "No, wrong. Let me show you again." The wrong one stayed as well, and had the name (2027-01-01)."""
    teaching.learn_move("helicopter")
    for again in (False, True, True):
        assert teaching.learn_move(again=again) == learned("shown_1", but=teaching.ASKS)
    teaching.name_move("royal wave")
    assert teaching.learn_move(again=True) == learned("royal_wave")
    assert teaching.learn_move("queen's wave", again=True) == learned("queen_s_wave")
    assert names(he) == ["helicopter", "queen_s_wave"] and {*he.said} <= {*eleven.ALWAYS}
    was = [p.name for p in (user_dir() / "lab" / "deleted").iterdir()]  # whatever had to make room is not lost
    assert sum(name.startswith("shown_1-") for name in was) and sum(name.startswith("royal_wave-") for name in was)
    teaching.forget_move()
    assert teaching.learn_move(again=True) == learned("shown_1", but=teaching.ASKS)  # nothing to take the place of


def test_what_he_was_just_about_to_do_is_wrong(he, monkeypatch):
    """ "No, wrong. Let me start over.", and he was trying it in his head: he did that as well, kept it, and his motors came on
    while they moved his arms (2027-01-02)."""
    thinks, may = Event(), Event()
    does = teaching.does
    monkeypatch.setattr(teaching, "does", lambda him, move: thinks.set() or may.wait(5) and does(him, move))
    got = []

    def lesson(name):
        try:
            got.append(teaching.learn_move(name))
        except AbilityError as e:
            got.append(str(e))
    (first := Thread(target=lesson, args=("duck wave",))).start()
    assert thinks.wait(5)
    (second := Thread(target=lesson, args=("royal wave",))).start()
    time.sleep(0.3)
    assert he.said == [teaching.BEGIN, teaching.MINE]  # their arms would be in his way
    may.set()
    first.join(5)
    second.join(5)
    assert got == ["I was given something else to do", learned("royal_wave")]
    assert names(he) == ["royal_wave"] and he.said == [teaching.BEGIN, teaching.MINE] * 2


def test_he_learns_it_by_heart(he):
    teaching.learn_move()
    teaching.name_move("helicopter")
    assert ByHeart(he.library, lambda move: None).due() == ["helicopter"]


def test_told_its_name_at_once_he_asks_no_more(he):
    assert teaching.learn_move("Helicopter") == learned("helicopter")
    assert he.library.get("helicopter")["move"]["description"] == "somebody has shown it to you by moving your left arm"
    assert teaching.learn_move("helicopter") == learned("helicopter")  # not like that, once more
    assert names(he) == ["helicopter"] and len(kept(user_dir() / "lab" / "moves" / "helicopter.json")["history"]) == 2


def test_a_name_that_they_say_while_he_does_it_is_its_name(he, monkeypatch):
    """ "There! That's the royal wave.": it would have gone to the one that he had been shown before (2027-01-01)."""
    teaching.learn_move("helicopter")
    does = teaching.does
    monkeypatch.setattr(teaching, "does", lambda him, move: [
        teaching.name_move(words) for words in ("The royal wave", "A wave")] and does(him, move))
    assert teaching.learn_move("a new wave") == learned("royal_wave")
    assert names(he) == ["helicopter", "royal_wave"] and he.did == ["helicopter", "wave_2"]
    he.fails = teaching.BodyError("nobody has moved my arms")
    with pytest.raises(teaching.AbilityError):
        teaching.learn_move()
    assert teaching.name_move("duck wave") == "It is called duck_wave now."  # that lesson is over: it is about the last one


def test_his_arms_wait_until_he_has_said_that_it_is_his_turn(monkeypatch):
    said = []
    monkeypatch.setattr(teaching, "say", lambda text: time.sleep(0.2) or said.append(text))
    teaching._says(teaching.BEGIN)
    assert not said  # but they begin as soon as they hear that
    teaching._says(teaching.MINE, 5)
    assert teaching.MINE in said


def test_a_name_that_another_move_has_gets_a_number(he):
    assert teaching.learn_move("wave") == learned("wave_2", but="What do you call that?")  # he came with one, and it stays
    assert teaching.learn_move("bow") == learned("bow_2")
    teaching.learn_move()
    assert teaching.name_move("bow") == "It is called bow_3 now."
    assert teaching.name_move("bow 3") == "It is called bow_3 now."  # that it is already


@pytest.mark.parametrize("name, spelled", [("the royal wave!", "royal_wave"), ("Opas Größe", "opas_grosse"),
                                           ("My 2nd one", "move_2nd_one"), ("こんにちは", ""), ("  ", "")])
def test_any_name_becomes_one_that_he_can_write(he, name, spelled):
    assert teaching._spelled(name) == spelled
    assert teaching.learn_move("very, " * 20 + "long")["learned"].startswith("very_very")  # and short enough for a file


def test_a_name_that_he_cannot_write_he_keeps_beside_it(he):
    assert teaching.learn_move("こんにちは") == learned("shown_1")
    assert he.library.get("shown_1")["move"]["description"].startswith('they call it "こんにちは"; somebody has shown')


def test_what_he_cannot_write_he_says(he):
    with pytest.raises(AbilityError, match="nobody has shown me"):
        teaching.name_move("helicopter")
    teaching.learn_move()
    with pytest.raises(AbilityError, match="spell"):
        teaching.name_move("こんにちは")
    with pytest.raises(AbilityError, match="no self-made move"):
        teaching.name_move("helicopter", "bow")  # this one is not his own


@pytest.mark.parametrize("why", [Alone("nobody has moved my arms"), Ended("I was told to stop")])
def test_why_it_did_not_work(he, why):
    he.fails = why
    with pytest.raises(AbilityError, match=str(why)):
        teaching.learn_move("x")
    assert not names(he)


def test_a_new_name_stays_his_usual_one(he):
    teaching.learn_move("hello")
    usual.change("wave", "hello")
    teaching.name_move("best wave")
    assert usual.of("wave") == "best_wave"


def test_he_forgets_it_again(he):
    """ "Forget that wave again." There was nothing that could do it (2027-01-01)."""
    with pytest.raises(AbilityError, match="nobody has shown me"):
        teaching.forget_move()
    for name in ("royal wave", "helicopter", "a new wave"):
        teaching.learn_move(name)
    usual.change("wave", "royal_wave")
    with pytest.raises(AbilityError, match="is called wave_2"):
        teaching.forget_move("that dance")
    assert teaching.forget_move("that wave") == "wave_2 is gone."
    with pytest.raises(AbilityError, match="nobody has shown me"):  # which one they mean now he cannot know
        teaching.forget_move("the move")
    with pytest.raises(AbilityError, match="no self-made move"):
        teaching.forget_move("bow")  # that one came with him
    assert teaching.forget_move("the royal wave") == "royal_wave is gone." and names(he) == ["helicopter"]
    assert usual.of("wave") == "wave"  # and he waves as he used to


def test_what_was_made_out_of_it_knows_the_new_name(he):
    teaching.learn_move("hello")
    move = he.library.get("hello")["move"]
    he.library.save(move | {"name": "hello_2", "like": {"move": "hello", "tempo": 2}})
    keep(user_dir() / "lab" / "moves" / "broken.json", {})
    teaching.name_move("bye", "hello")
    assert he.library.get("hello_2")["move"]["like"] == {"move": "bye", "tempo": 2}
