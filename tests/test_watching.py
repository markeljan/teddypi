"""He keeps an eye out for somebody (abilities/watching.py). The model here says how likely it is by how red the picture is."""

import time
from dataclasses import replace
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from test_things import _until, he  # noqa: F401

from teddypi.abilities import AbilityError, watching
from teddypi.core import bus
from teddypi.core.client import BodyError
from teddypi.core.feed import BodyState, Eye, EyeWriter
from teddypi.mind.models import NoModel
from teddypi.motion.around import Ended


@pytest.fixture
def room(tmp_path, monkeypatch):
    """What he sees and says, and what the model is asked."""
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(watching, "_on", None)
    monkeypatch.setattr(watching, "LOOK_S", 0)
    monkeypatch.setattr(watching, "SLOWLY", 0)
    eye, it = EyeWriter("head", 640, 480), SimpleNamespace(said=[], asked=[], told=[], head=(0.0, -12.0), turned=5.0, flags=0, down=False)

    def shows(level=0, ball=0):
        """A grey room with a red square in it, so many pixels wide."""
        picture = np.full((480, 640, 3), 90 + level, np.uint8)
        picture[200:200 + ball, 300:300 + ball] = (0, 0, 255)
        eye.write(picture)
        watching.look()

    def decide(about, questions, images, timeout):
        if it.down:
            raise NoModel("nobody answers")
        it.asked.append(questions["happened"])
        before, now = (cv2.imdecode(np.frombuffer(i, np.uint8), cv2.IMREAD_COLOR).astype(int) for i in images)
        return {"happened": 0.95 if ((now[..., 2] - now[..., 0] > 100).sum() > (before[..., 2] - before[..., 0] > 100).sum()) else 0.05}
    it.shows = shows
    monkeypatch.setattr(watching, "decide", decide)
    monkeypatch.setattr(watching, "say", lambda text: it.said.append(text) or True)
    monkeypatch.setattr(watching, "BodyClient", lambda: SimpleNamespace(
        now=lambda: BodyState(head=it.head, place=(0.0, 0.0, it.turned), flags=it.flags)))
    monkeypatch.setattr(bus, "publish", lambda topic, data, src="": it.told.append((topic, data)))
    shows()
    yield it
    eye.close()


def test_he_says_it_when_it_has_happened_and_asks_nobody_before(room):
    assert watching.watch_for("the red ball comes in.", "There it is!") == {
        "watching_for": "the red ball comes in", "for_the_next_minutes": 60, "goes_on": True}
    for _ in range(5):
        room.shows()
    assert not room.asked and not room.said  # nothing has changed, so there is nothing to ask
    room.shows(level=60)  # the light: he looks, and that was not it
    room.shows(level=60)
    assert len(room.asked) == 1 and "the red ball comes in" in room.asked[0] and not room.said
    room.shows(level=60, ball=60)
    assert not room.said  # one look can be wrong
    room.shows(level=60, ball=60)
    assert room.said == ["There it is!"] and len(room.asked) == 3
    room.shows(ball=60)
    assert len(room.asked) == 3 and watching.stop_watching() == {"note": "I was not watching for anything"}  # it is over


def test_a_glance_elsewhere_is_no_change_and_what_happened_meanwhile_he_notices(room):
    watching.watch_for("the red ball comes in")
    room.shows()
    room.head = (45.0, -12.0)
    room.shows(ball=60)  # there has been a ball all the time
    room.shows(ball=60)
    room.head, room.flags = (0.0, -12.0), 1
    room.shows(ball=200)  # he moves: whatever that is, he does not look
    assert not room.asked and not room.said
    room.flags = 0
    room.shows(ball=200)
    room.shows(ball=200)
    assert room.said == ["You wanted to know when this happens: the red ball comes in. Now it has!"]


def test_a_little_to_the_side_it_is_another_picture(room):
    watching.watch_for("the red ball comes in")
    room.shows()
    room.turned = 15.0
    room.shows(ball=60)  # and there it has been all the time
    room.shows(ball=60)
    assert not room.asked and not room.said


def test_it_goes_on_after_he_was_switched_off_and_ends_when_it_should(room, monkeypatch):
    watching.watch_for("the cat jumps down", minutes=5)
    monkeypatch.setattr(watching, "_on", None)
    room.shows()
    assert watching.stop_watching() == {"no_longer_watching_for": ["the cat jumps down"]}
    watching.watch_for("the cat jumps down", minutes=5)
    monkeypatch.setattr(watching, "time", SimpleNamespace(time=lambda: time.time() + 301, monotonic=lambda: time.monotonic() + 301))
    room.shows()
    (topic, data), = room.told
    assert topic == "did" and data["ok"] and data["says"].endswith("did not happen: the cat jumps down") and not room.said
    assert watching.stop_watching() == {"note": "I was not watching for anything"}


@pytest.mark.parametrize("behind", [False, True])
def test_what_was_over_while_he_was_switched_off_is_nobodys_business(room, monkeypatch, behind):
    """He had not watched all the time they gave him. behind: his clock stands still until he has the time from the network."""
    watching.watch_for("the cat jumps down")
    monkeypatch.setattr(watching, "_on", None)
    if behind:
        room.shows()
        watching.watch_for("somebody comes in")  # before that
    monkeypatch.setattr(watching, "time", SimpleNamespace(time=lambda: time.time() + 40000, monotonic=time.monotonic))
    room.shows()
    assert [w.what for w in watching._all()] == ["somebody comes in"] * behind and not room.told and not room.said
    assert not behind or "for 60 more minutes" in watching.what_i_watch_for()["watching_for"][0]


def test_he_owns_up_when_nobody_can_tell_him_what_he_sees(room, monkeypatch):
    monkeypatch.setattr(watching, "CALM_S", 0)
    watching.watch_for("the red ball comes in")
    room.down = True
    for n in range(8):
        room.shows(level=30 * (n % 2))
    (topic, data), = room.told
    assert topic == "did" and not data["ok"] and "can't watch for it any longer" in data["why"]


def test_the_same_in_other_words_is_one_watch(room):
    for what, on in (("Somebody comes in.", ["Somebody comes in"]), ("the light goes out", ["Somebody comes in", "the light goes out"]),
                     ("somebody comes in through the door", ["the light goes out", "somebody comes in through the door"]),
                     ("the light goes on", ["the light goes out", "somebody comes in through the door", "the light goes on"])):
        watching.watch_for(what)
        assert [w.what for w in watching._all()] == on, what


def test_of_two_things_he_ends_the_one_that_they_name(room):
    def watches():
        watching._now([])
        watching.watch_for("Somebody comes in", minutes=5), watching.watch_for("the cat jumps on the table", minutes=9)
        watching._all()[0].where, watching._all()[0].at = "the door", (room.turned, 0.0)
    door, cat, over, still = "Somebody comes in", "the cat jumps on the table", "no_longer_watching_for", "still_watching_for"
    for what, says in (("the door", {over: [door], still: [cat]}), ("the cat on the table", {over: [cat], still: [door]}),
                       ("somebody comes in through the door", {over: [door], still: [cat]}), ("", {over: [door, cat]})):
        watches()
        assert watching.stop_watching(what) == says, what
    watches()
    with pytest.raises(AbilityError, match=f"only for this: {door}; {cat}"):
        watching.stop_watching("the window")
    watching.stop_watching("the cat")
    (left,) = watching.what_i_watch_for()["watching_for"]
    assert left.startswith(f"{door}, for 5 more minutes")
    assert watching.stop_watching("the entrance") == {over: [door]}  # there is no other that they could mean
    assert watching.what_i_watch_for() == {"note": "I am not watching for anything"}


def test_without_a_camera_he_does_not_promise_it(room, monkeypatch):
    monkeypatch.setattr(watching, "Eye", lambda name: SimpleNamespace(latest=lambda **_: None))
    with pytest.raises(AbilityError, match="no picture"):
        watching.watch_for("somebody comes in")


@pytest.fixture
def around(he, monkeypatch):  # noqa: F811
    """He stands in the drawn room of test_things.py, and his models see everything right."""
    it = SimpleNamespace(said=[], told=[], asked=set(), happens="", he=None)

    def make(*what, **more):
        it.he = him = he(*what, **more)
        monkeypatch.setattr(watching, "BodyClient", lambda: him)
        assert Eye("head").next(timeout=5)
        return it

    def decide(about, questions, images, timeout):
        it.asked.add(what := questions["happened"].split('"')[1])
        return {"happened": 0.95 if what == it.happens else 0.05}
    monkeypatch.setattr(watching, "_on", None)
    monkeypatch.setattr(watching, "_told", 0.0)
    monkeypatch.setattr(watching, "_at_once", False)
    for name, value in {"LOOK_S": 0, "SLOWLY": 0, "CALM_S": 0, "QUIET_S": 0.3}.items():
        monkeypatch.setattr(watching, name, value)
    monkeypatch.setattr(watching, "decide", decide)
    monkeypatch.setattr(watching, "say", lambda text: it.said.append(text) or True)
    publish = bus.publish
    monkeypatch.setattr(bus, "publish", lambda topic, data, src="": it.told.append(data) if topic == "did" else publish(topic, data, src))

    def looks(seconds=0.0, until=None):
        """What he watches for is looked at again and again. Which questions the model gets meanwhile."""
        it.asked.clear()
        end = time.monotonic() + (seconds or 5)
        while time.monotonic() < end and not (until and until()):
            watching.look()
            time.sleep(0.02)
        return set(it.asked)
    it.looks = looks
    it.faces = lambda name: abs(it.he.room.far(it.he.room.named(name), it.he.at)[1]) if name else it.he.at[2]
    return make


DOOR, CAT = "somebody comes in", "the cat jumps on the table"


@pytest.mark.parametrize("off", [0, 60, -100, 170])
def test_he_turns_to_what_he_has_to_watch(around, off):
    x, y = 1.5 * np.cos(np.radians(off)), 1.5 * np.sin(np.radians(off))
    it = around(("the door", x, y, 0.2))
    assert "but" not in watching.watch_for(DOOR, where="the door")
    assert it.faces("the door") < 13 and it.looks(0.2) == {DOOR}


def test_two_things_that_go_into_one_picture_he_watches_from_the_middle(around):
    it = around(("the door", 1.4, 0.5, 0.2), ("the table", 1.4, -0.45, 0.2))  # 20 degrees to his left, 18 to his right
    watching.watch_for(DOOR, where="the door")
    assert "but" not in watching.watch_for(CAT, where="the table")
    assert it.looks(0.2) == {DOOR, CAT}


def test_what_he_can_not_see_meanwhile_he_says_and_then_he_turns_back_to_it(around):
    it = around(("the door", 1.5, 0.0, 0.2), ("the table", 0.0, 1.5, 0.2))
    watching.watch_for(DOOR, where="the door")
    got = watching.watch_for(CAT, "The cat!", where="the table")
    assert got["but"] == f"I can't see the door from here. When {CAT}, or when the time is over, I turn back there."
    assert it.looks(0.5) == {CAT}  # what he sees now is not the door
    door, cat = watching.what_i_watch_for()["watching_for"]
    assert cat == f"{CAT}, for 60 more minutes" and door.startswith(f"{DOOR}, for 60 more minutes. Just now I can't see the door")
    it.happens = CAT
    it.looks(until=lambda: it.said)
    assert it.said == ["The cat!"] and it.faces("the table") < 20
    it.looks(until=lambda: it.faces("the door") < 13)
    assert it.looks(0.2) == {DOOR} and not it.told


@pytest.mark.parametrize("so, turns", [(0, "I turn back there at once"), (1, "I turn back there as soon as I can"),
                                       (512, "as I am now I can't turn back there")])
def test_told_that_one_is_over_he_turns_back_to_the_other_at_once(around, monkeypatch, so, turns):
    it = around(("the door", 1.5, 0.0, 0.2), ("the table", 0.0, 1.5, 0.2))
    watching.watch_for(DOOR, where="the door"), watching.watch_for(CAT, where="the table")
    monkeypatch.setattr(watching, "QUIET_S", 60)
    now = it.he.now
    monkeypatch.setattr(it.he, "now", lambda: replace(now(), flags=so))  # nothing, somebody else wants him, he sits
    assert watching.stop_watching("the table") == {
        "no_longer_watching_for": [CAT], "still_watching_for": [f"{DOOR}. Just now I can't see the door, and {turns}"]}
    monkeypatch.setattr(it.he, "now", now)
    if so:
        assert it.looks(0.3) == set() and it.faces("the door") > 50  # he waits until it is quiet
    else:
        it.looks(until=lambda: it.faces("the door") < 13)
        assert it.looks(0.2) == {DOOR}
        it.he.act("turn_left", 5)
        assert it.looks(0.3) == set() and it.faces("the door") > 50  # that was for the one time


def test_told_so_while_a_model_still_thinks_about_what_he_sees_he_turns_back_as_well(around, monkeypatch):
    it = around(("the door", 1.5, 0.0, 0.2), ("the table", 0.0, 1.5, 0.2))
    watching.watch_for(DOOR, where="the door"), watching.watch_for(CAT, where="the table")
    monkeypatch.setattr(watching, "QUIET_S", 60)
    asks = watching.decide
    monkeypatch.setattr(watching, "decide", lambda *given, **more: watching.stop_watching("the table") and asks(*given, **more))
    watching.look(), watching.look()
    monkeypatch.setattr(watching, "decide", asks)
    assert [w.what for w in watching._all()] == [DOOR]
    it.looks(until=lambda: it.faces("the door") < 13)
    assert it.looks(0.2) == {DOOR}


def test_led_away_from_it_he_turns_back_when_it_is_quiet(around):
    it = around(("the door", 1.5, 0.0, 0.2))
    watching.watch_for(DOOR, where="the door")
    it.he.act("turn_left", 5)
    assert it.faces("the door") > 50 and it.looks(0.2) == set()
    it.looks(until=lambda: it.faces("the door") < 13)
    assert it.looks(0.2) == {DOOR}


def test_where_nobody_named_a_thing_it_is_what_he_had_before_him(around):
    it = around()
    watching.watch_for("it gets dark")
    it.looks(0.1)
    it.he.act("turn_right", 4)
    assert it.looks(0.2) == set() and it.faces("") < -40
    it.looks(until=lambda: abs(it.faces("")) < 13)
    assert it.looks(0.2) == {"it gets dark"}


@pytest.mark.parametrize("why", ["cables", "sits", "gone"])
def test_when_he_does_not_get_back_to_it_he_says_so_once(around, monkeypatch, why):
    it = around(("the door", 1.5, 0.0, 0.2))
    watching.watch_for(DOOR, where="the door")
    it.he.act("turn_left", 5)
    there = it.faces("")
    if why == "sits":
        now = it.he.now
        monkeypatch.setattr(it.he, "now", lambda: BodyState(place=now().place, head=now().head, idle_s=60, flags=512))
    elif why == "cables":
        monkeypatch.setattr(it.he, "_may_go", lambda move: (_ for _ in ()).throw(BodyError("my cable holds me")))
    else:
        it.he.room.things.clear()
    it.looks(until=lambda: it.told)
    (told,) = it.told
    assert not told["ok"] and "don't get back to the door" in told["why"] and told["why"].endswith(DOOR)
    assert watching.stop_watching() == {"note": "I was not watching for anything"}
    if why == "gone":  # he has looked for it all around, and turns back: first all of him, then his head
        _until(lambda: it.he.did[-1][0] == "look" and abs((it.faces("") - there + 180) % 360 - 180) < 20)
    assert abs((it.faces("") - there + 180) % 360 - 180) < 20


def test_somebody_who_wants_him_for_something_else_comes_first(around, monkeypatch):
    it = around(("the door", 1.5, 0.0, 0.2))
    watching.watch_for(DOOR, where="the door")
    it.he.act("turn_left", 5)
    face, tried = watching._face, []

    def once_in_vain(*given):
        tried.append(time.monotonic())
        if len(tried) == 1:
            raise Ended("I was given something else to do")
        face(*given)
    monkeypatch.setattr(watching, "_face", once_in_vain)
    it.looks(until=lambda: it.faces("the door") < 13)
    assert len(tried) == 2 and not it.told


def test_carried_elsewhere_he_looks_for_it_again(around):
    it = around(("the door", 1.5, 0.0, 0.2))
    watching.watch_for(DOOR, where="the door")
    it.looks(0.1)
    it.he.at = (0.3, -0.5, 80.0)
    it.he._picture, it.he.moved_t = it.he.sees(), time.monotonic()
    watching._carried(None)
    assert it.looks(0.2) == set() and it.faces("the door") > 50
    it.looks(until=lambda: it.faces("the door") < 13)
    assert it.looks(0.2) == {DOOR}
