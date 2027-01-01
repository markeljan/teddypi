"""Somebody leads him with a stick under their thumb (lab/lead.py)."""

import json
import time
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import needs_model, until

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.lab.lead import AHEAD_DEG, SILENT_S, TICK_S, Lead, meant, strip
from teddypi.motion.neck import UNSURE


@pytest.mark.parametrize("ahead, left, move, curve", [
    (0.5, 0.0, "walk_forward", 0), (1.0, 0.1, "walk_fast", 0), (-1.0, 0.0, "walk_backward", 0),  # backwards never quickly
    (0.5, 0.2, "walk_forward", 0.27), (0.5, -0.5, "walk_forward", -0.71), (-0.5, 0.2, "walk_backward", -0.27),
    (0.0, 0.5, "turn_left", 0), (0.1, -1.0, "quick_right", 0), (-0.2, 0.9, "quick_left", 0)])
def test_he_goes_where_the_stick_points(ahead, left, move, curve):
    assert meant(ahead, left) == (move, pytest.approx(curve, abs=0.01))


def test_what_he_does_has_some_room():
    """A thumb is not exact. At a border he would do now this and now that."""
    assert meant(0.1, 0.1) is None
    aside = 0.3, 0.6  # 63 degrees
    assert [meant(*aside, doing)[0] for doing in ("", "walk_forward", "turn_left")] == [
        "turn_left", "walk_forward", "turn_left"]
    assert meant(0.35, 0.5, "turn_left")[0] == "turn_left" and meant(0.35, 0.5)[0] == "walk_forward"
    assert meant(0.7, 0, "walk_fast")[0] == "walk_fast" and meant(0.7, 0, "walk_forward")[0] == "walk_forward"


UPRIGHT = (-1.0, 0.0, 0.0)  # which way is up, in the axes of his board


class Him:
    """His body as Lead knows it: he does what he is asked for, and `over` ends it."""

    def __init__(self):
        self.asked, self.steered, self.looked, self.refuses = [], [], [], ""
        self.state = SimpleNamespace(heading=0.0, job=0, head=(0.0, -16.0), busy=False, tilt=2.0)
        self.feed = SimpleNamespace(window=lambda s: {"up": np.array([UPRIGHT] * 9)})
        self.sees_why = None  # what keeps his neck from turning
        self.jobs, self.t = {}, 0.0
        self.teddyd = SimpleNamespace(job=lambda i: self.jobs[i], state=lambda: {"head": {"goal_deg": {"pan": 40, "tilt": 8}}})

    def now(self):
        return self.state

    def look(self, pan=None, tilt=None, after=None, stays=False):
        self.looked.append((pan, tilt, after))
        bus.publish("looked", {"wish": 6, "ok": False, "why": "another wish"})
        bus.publish("looked", {"wish": 7, "ok": self.sees_why is None, "why": self.sees_why or ""})
        return {"wish": 7}

    def act(self, move, count, label, looks):
        if self.refuses:
            raise BodyError(self.refuses)
        self.asked.append((move, count))
        self.state.job = n = len(self.asked)
        self.jobs[n] = {"id": n, "state": "running", "error": None}
        return self.jobs[n]

    def steer(self, heading=None, count=None, job=None):
        if self.jobs[job]["state"] != "running":
            raise BodyError("I'm not walking")
        self.steered.append((heading, count))

    def over(self, state, error=None):
        self.jobs[len(self.asked)] |= {"state": state, "error": error}
        self.state.job = 0


@pytest.fixture
def him():
    return Him()


@pytest.fixture
def led(him):
    """led(ahead, left, seconds) pushes the stick for so long, and says what Teddy had to say."""
    lead = Lead(him, clock=lambda: him.t)

    def push(ahead, left, seconds=0.5, silent=False):
        said = []
        for _ in range(round(seconds / TICK_S)):
            him.t += TICK_S
            if not silent:
                lead.push(ahead, left)
            said += [why] if (why := lead.tick()) else []
        return said
    push.lead = lead
    return push


def test_he_goes_on_as_long_as_they_push_and_stops_when_they_let_go(him, led):
    assert led(0.5, 0, 3) == [] and him.asked == [("walk_forward", 2)]
    assert len(him.steered) == 28 and set(him.steered) == {(None, 2)}  # always two more steps, straight on
    led(0, 0)
    assert him.steered[28:] == [(None, 0)] * 5  # until he has stopped
    him.over("done")
    led(0, 0)
    assert len(him.steered) == 33 and him.asked == [("walk_forward", 2)]
    led(0.0, 1.0, 1)
    assert him.asked[1:] == [("quick_left", 1)] and him.steered[-1] == (None, 3)


def test_heard_from_no_more_he_stops(him, led):
    led(0.5, 0)
    led(0.5, 0, SILENT_S + 0.3, silent=True)
    assert him.steered[-1] == (None, 0) and him.steered.count((None, 0)) == 3
    him.over("done")
    led(0.5, 0, 2, silent=True)
    assert len(him.asked) == 1


def test_a_thumb_on_its_way_passes_what_nobody_means(him, led):
    for ahead, left in ((0.3, 0), (0.6, 0.6), (0, 0.9), (0, 1), (0, 1)):
        led(ahead, left, TICK_S)
    assert him.asked == [("walk_forward", 2), ("quick_left", 1)]


def test_a_curve_leads_him_and_then_he_goes_on_as_he_faces(him, led):
    led(0.5, 0.3, 1.2)
    leads = [to for to, _ in him.steered]
    assert leads == sorted(leads) and 4 < leads[-1] < 8
    led(0.5, 0.5, 8)  # he does not follow, perhaps he hangs on something
    assert him.steered[-1][0] == AHEAD_DEG
    him.state.heading = 15.0
    led(0.5, 0)
    him.state.heading = 18.0  # so far he sways while he walks
    led(0.5, 0)
    assert him.steered[-1] == (15.0, 2)


def test_what_ends_it_is_told_and_not_begun_again_before_they_let_go(him, led):
    him.refuses = "my battery is down to 10.80 V, and below 10.9 V I don't move"
    assert led(0.5, 0, 2) == ["My battery is down to 10.80 V, and below 10.9 V I don't move."]
    him.refuses = ""
    assert led(0.5, 0.5, 2) == [] and not him.asked
    led(0, 0, TICK_S), led(0.5, 0)
    him.over("failed", "My cables don't reach any further, so I stopped.")
    assert led(0.5, 0, 2) == ["My cables don't reach any further, so I stopped."] and len(him.asked) == 1
    led(0, 0, TICK_S), led(-0.5, 0)
    him.over("cancelled")
    assert led(-0.5, 0, 2) == ["I was told to stop."]
    led(0, 0, TICK_S), led(0.5, 0)
    him.over("cancelled")
    him.state.job = 99
    assert led(0.5, 0, 2) == ["I was given something else to do."] and len(him.asked) == 3
    led(0, 0, TICK_S), led(0.5, 0)
    him.over("done")  # his steps ran out, because the line was slow
    assert led(0.5, 0) == [] and len(him.asked) == 5


def test_he_sees_where_he_goes_and_his_head_comes_up_again(him, led):
    led(0.5, 0)
    assert him.looked == [(0, -16, None)]
    him.over("done")
    led.lead.close()
    assert him.looked[1:] == [(None, 8, 7)]  # unless somebody has wanted to look elsewhere since: that was wish 7


def test_pulled_along_in_his_picture_he_looks_there_and_says_what_keeps_him(him, led):
    led.lead.glance(-20.0, 6.0)
    led.lead.glance(2.0, -9.0)  # a hand is not exact
    assert him.looked == [(20, 14, None), (None, -1, None)] and led(0, 0) == []
    him.sees_why = "I see too little to watch my neck, so I keep it still"
    led.lead.glance(10.0, 0.0)
    assert led(0, 0) == ["I see too little to watch my neck, so I keep it still."]  # once
    with pytest.raises(ValueError):
        led.lead.glance(float("nan"), 0.0)
    led.lead.close()
    assert him.looked[-1] == (None, 8, 7)  # as high as before the first one


def test_in_a_walk_they_see_for_themselves_where_he_looks(him, led):
    """All of him sways then, and his camera can't always tell that his head has gone there."""
    him.sees_why = UNSURE
    led(0.5, 0)
    led.lead.glance(10.0, 0.0)
    assert led(0.5, 0) == []
    him.over("done")
    led(0, 0)
    led.lead.glance(10.0, 0.0)
    assert led(0, 0) == ["The camera can't confirm that the head moves."]


def test_the_floor_he_will_walk_on_is_drawn_into_his_picture(him, led):
    ahead = strip(UPRIGHT, 0.0, -16.0)
    left, right, half, whole = [np.reshape(row, (-1, 2)) for row in ahead["lines"]]
    assert np.all(left[:60, 0] < right[:60, 0]) and left[0, 1] > left[-1, 1]  # from before his toes away from him
    assert right[0, 0] - left[0, 0] > 2 * (right[-1, 0] - left[-1, 0])
    assert 340 < half[:, 0].mean() < 370  # right of the middle, as his lens is
    assert [says for *_, says in ahead["marks"]] == ["50 cm", "1 m"] and half[0, 1] > whole[0, 1]
    assert strip(UPRIGHT, 20.0, -16.0)["marks"][1][0] > ahead["marks"][1][0] + 150  # his head to the left, his way to the right
    assert strip(UPRIGHT, 0.0, 25.0) == {"lines": [], "marks": []}

    assert led.lead.way() == ahead and led.lead.way() is None  # only what is new
    him.state.head = (20.0, -16.0)
    assert led.lead.way() == strip(UPRIGHT, 20.0, -16.0)
    him.state.tilt = 80.0
    assert led.lead.way() == {"lines": [], "marks": []} and led.lead.way() is None


@needs_model
def test_led_from_the_page_he_walks_and_stops_when_the_line_is_silent(tmp_path):
    from starlette.testclient import TestClient
    from test_teddyd import simulated

    from teddypi.lab.calibration import Calibration
    from teddypi.lab.robot import RobotLink
    from teddypi.lab.server import create_app
    from teddypi.lab.service import Lab
    from teddypi.lab.sim import World

    with simulated() as (_, c):
        until(lambda: c.state()["posture"] == "standing")
        c.call("tether", on=False)
        lab = Lab(World(threads=1), RobotLink(), Calibration(), root=tmp_path, live=False)
        page, him = TestClient(create_app(lab, None, ("secret", "for guests"))), BodyClient()
        with pytest.raises(Exception), page.websocket_connect("/lead") as line:
            line.receive_text()
        with page.websocket_connect("/lead?token=secret") as line:
            def push(ahead, left, seconds):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    line.send_text(json.dumps({"ahead": ahead, "left": left}))
                    time.sleep(0.1)

            push(0.6, 0, 4.5)
            assert him.now().busy and him.now().place[0] > 0.05 and round(c.state()["head"]["goal_deg"]["tilt"]) == -16
            until(lambda: not him.now().busy, 4)  # nobody has said that they let go
            assert c.job()["state"] == "done" and c.job()["label"] == "led", c.job()
            line.send_text(json.dumps({"look_left": 0, "look_up": 10}))  # they have pulled his picture down
            until(lambda: round(c.state()["head"]["goal_deg"]["tilt"]) == -6)
            push(0, -1, 2)
            assert him.now().move.startswith("quick_right")
            c.stop(latch=True)
            push(0, -1, 0.5)
            told = [json.loads(line.receive_text())]
            while not told[-1]["why"]:
                told.append(json.loads(line.receive_text()))
            assert told[-1]["why"] == "I was told to stop." and him.now().tilt < 20
            assert len(told[0]["way"]["lines"]) == 4  # the floor before him, to be drawn into his picture
        him.close()
