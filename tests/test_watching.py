"""He keeps an eye out for somebody (abilities/watching.py). The model here says how likely it is by how red the picture is."""

import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from teddypi.abilities import AbilityError, watching
from teddypi.core import bus
from teddypi.core.feed import EyeWriter
from teddypi.mind.models import NoModel


@pytest.fixture
def room(tmp_path, monkeypatch):
    """What he sees and says, and what the model is asked."""
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(watching, "_on", None)
    monkeypatch.setattr(watching, "LOOK_S", 0)
    monkeypatch.setattr(watching, "SLOWLY", 0)
    eye, it = EyeWriter("head", 640, 480), SimpleNamespace(said=[], asked=[], told=[], busy=False, head=(0.0, -12.0), heading=5.0, down=False)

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
    monkeypatch.setattr(watching, "BodyClient", lambda: SimpleNamespace(now=lambda: it))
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


def test_a_glance_elsewhere_is_no_change(room):
    watching.watch_for("the red ball comes in")
    room.shows()
    room.head = (30.0, -12.0)
    room.shows(ball=60)  # there has been a ball all the time
    room.shows(ball=60)
    room.busy = True
    room.shows(ball=200)  # he moves: whatever that is, he does not look
    room.busy = False
    assert not room.asked and not room.said
    room.shows(ball=200)
    room.shows(ball=200)
    assert room.said == ["You wanted to know when this happens: the red ball comes in. Now it has!"]


def test_it_goes_on_after_he_was_switched_off_and_ends_when_it_should(room, monkeypatch):
    watching.watch_for("the cat jumps down", minutes=5)
    monkeypatch.setattr(watching, "_on", None)
    room.shows()
    assert watching.stop_watching() == {"no_longer_watching_for": ["the cat jumps down"]}
    watching.watch_for("the cat jumps down", minutes=5)
    monkeypatch.setattr(watching, "time", SimpleNamespace(time=lambda: time.time() + 301, monotonic=time.monotonic))
    room.shows()
    (topic, data), = room.told
    assert topic == "did" and data["ok"] and data["says"].endswith("did not happen: the cat jumps down") and not room.said
    assert watching.stop_watching() == {"note": "I was not watching for anything"}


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


def test_without_a_camera_he_does_not_promise_it(room, monkeypatch):
    monkeypatch.setattr(watching, "Eye", lambda name: SimpleNamespace(latest=lambda **_: None))
    with pytest.raises(AbilityError, match="no picture"):
        watching.watch_for("somebody comes in")


def test_he_turns_to_what_he_has_to_watch(room, monkeypatch):
    seen, did = SimpleNamespace(called="the door", up=5.0), []
    eyes = SimpleNamespace(heading=0.0, neck_turns=True, off=lambda s: 60.0 - eyes.heading, glance=lambda pan, tilt: did.append(("look", pan, tilt)))

    def turn(to):
        did.append(("turn", to))
        eyes.heading = to
    eyes.to = turn
    monkeypatch.setattr(watching.things, "_begin", lambda: eyes)
    monkeypatch.setattr(watching.things, "_find", lambda eyes, what: seen)
    watching.watch_for("somebody comes in", where="the door")
    assert did == [("turn", 60.0), ("look", 0.0, 5.0)]
