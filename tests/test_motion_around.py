"""He looks around with his head or his whole body (motion/around.py): where he sees things, the wide picture, and who
ends it."""

import math
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import until

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.feed import BODY_DTYPE, UNKNOWN, Frame
from teddypi.motion import around, neck
from teddypi.motion.around import (
    LEVEL_DEG, NEAR_DEG, NEAR_QUICK, STOPS, View, bearing, face, look_around, pixels, turn_by, wide)

cv2 = pytest.importorskip("cv2")
from test_camera_head import heads, watching  # noqa: E402, F401  (a fixture)
from test_neck import ROOM  # noqa: E402

BLANK = np.zeros((480, 640, 3), np.uint8)


def turned(axis, deg):
    """A rotation matrix, counterclockwise about x, y or z."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return {"x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]), "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]),
            "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])}[axis]


def body(heading, forward, left):
    """How his torso stands in the room (x to his left, y behind him, z up), and which way is up for his sensor board
    (x down, y right, z backward)."""
    torso = turned("z", heading) @ turned("x", forward) @ turned("y", left)
    x, y, z = torso.T @ (0, 0, 1)
    return torso, (-z, -x, y)


def camera(tilt, pan=0.0):
    """The camera's axes in his torso, as rows: right, down, ahead."""
    return (turned("z", pan) @ turned("x", -tilt) @ np.array([[-1, 0, 0], [0, 0, -1], [0, -1, 0]]).T).T


STANDS = [(0, 0, 0, 0, 0), (40, 0, 0, 0, 0), (0, 8, 0, 0, 0), (0, 0, 8, 0, 0), (0, 0, 0, 15, 0), (0, 0, 0, 0, 16),
          (-35, 5, -6, -20, 0), (12, 6, -4, 5, -16)]


@pytest.mark.parametrize("heading, forward, left, tilt, pan", STANDS)
def test_he_knows_where_in_his_picture_a_direction_is(heading, forward, left, tilt, pan):
    torso, up = body(heading, forward, left)
    assert (up[2] > 0) == (forward > 0) and (up[1] > 0) == (left > 0)  # as his sensor says it (motion/balance.felt)
    heading += pan
    view = View(BLANK, heading, up, tilt, pan)
    for to_left, above in ((heading, tilt), (heading + 25, tilt + 7), (heading - 20, tilt - 10)):
        a, e = math.radians(to_left), math.radians(above)
        there = np.array([math.cos(e) * math.sin(a), -math.cos(e) * math.cos(a), math.sin(e)])  # he began facing -y
        x, y, z = camera(tilt, pan) @ torso.T @ there
        lens, none = neck.Lens.load(), np.zeros(3)
        (want,), _ = cv2.projectPoints(np.array([[x, y, z]]) @ lens.seat, none, none, lens.matrix, lens.distortion)
        u, v, seen = pixels(view, np.array(float(to_left)), np.array(float(above)))
        assert seen and (float(u), float(v)) == pytest.approx(tuple(want.ravel()), abs=0.5)
        assert heading + bearing(float(u) / 640, view, float(v) / 480) == pytest.approx(to_left, abs=0.2)


def picture(heading, forward, left, tilt=0.0, pan=0.0):
    """What he sees in a dark room with a red post straight ahead of where he began, a green one 40 degrees to the left
    and a blue one 40 to the right, and a white line on the horizon."""
    torso, up = body(heading, forward, left)
    pixels = np.stack(np.meshgrid(np.arange(640.0), np.arange(480.0)), -1).reshape(-1, 2)
    there = neck.Lens.load().rays(pixels).reshape(480, 640, 3) @ camera(tilt, pan) @ torso.T
    a = np.degrees(np.arctan2(there[..., 0], -there[..., 1]))
    e = np.degrees(np.arctan2(there[..., 2], np.hypot(there[..., 0], there[..., 1])))
    bgr = BLANK.copy()
    bgr[np.abs(e) < 0.6] = 255
    for deg, color in ((0, (0, 0, 255)), (40, (0, 255, 0)), (-40, (255, 0, 0))):
        bgr[np.abs(a - deg) < 1.5] = color
    return View(bgr, heading + pan, up, tilt, pan)


BY_BODY = [(2, 3, 0), (42, 1, 5), (-37, 6, -4, 5.0)]
BY_HEAD = [(1, 5, 2, 4.0), (1, 4, 2, 4.0, 16.0), (0, 5, 1, 4.0, -16.0)]


@pytest.mark.parametrize("stands, left", [(BY_BODY, 42), (BY_HEAD, 17)])
def test_the_wide_picture_is_straight_and_its_scale_is_right(stands, left):
    out = wide([picture(*how) for how in stands])
    column = lambda deg: round((left + around.sides()[0] - deg) * around.PX_PER_DEG)  # noqa: E731
    room = out[around.SCALE_PX:]
    lines = np.flatnonzero((room[:, column(20)] > 200).all(-1))  # the horizon, halfway between two posts
    assert 3 <= len(lines) <= 10
    for deg, channel in ((0, 2), (40, 1), (-40, 0)):
        for row in (lines[0] - 60, lines[-1] + 60):
            post = np.flatnonzero(room[row, :, channel] > 150)
            assert len(post) and abs(post.mean() - column(deg)) < 4
    assert (out[:around.SCALE_PX] > 200).mean() > 0.8  # the scale


LOW = -16.0  # so he holds his head when he has looked at something on the floor


class Body:
    """Turns, but never quite as far as it should. Its head can only nod. cable_deg: so far to each side it may turn.
    rug: there a count of a quick turn gets it so far, and this is what the job says about it."""

    locked, goes = {"pan": "switched off"}, 20

    def __init__(self, per_count=11.0, refuse=(), stop_at=None, tilt=1.0, cable_deg=1000, rug=None):
        self.heading, self.per_count, self.refuse, self.stop_at, self.did = 100.0, per_count, refuse, stop_at, []
        self.cable_deg, self.rug = cable_deg, rug
        self.stays_down = False  # as after a stop: fallen he waits until somebody asks for a move
        self.tilt, self.jobs, self.teddyd = tilt, 6, self
        self.pan, self.high, self.why, self.looks, self.goal, self.wish = 0.0, LOW, "", [], {"pan": 0.0, "tilt": LOW}, 0

    def now(self):
        return SimpleNamespace(heading=self.heading, up=(-1.0, 0.0, 0.0), tilt=self.tilt, head=(self.pan, self.high), job=0,
                               held=False, place=(0.0, 0.0, self.heading - 100), joints=(UNKNOWN,) * 16)

    def state(self):
        return {"head": {"locked": self.locked, "wish": self.wish, "range_deg": {"pan": [-self.goes, self.goes]}},
                "newest_job": self.jobs, "stays_down": self.stays_down}

    def look(self, pan=None, tilt=None):
        self.looks.append((pan, tilt))
        self.goal = {"pan": float(self.goal["pan"] if pan is None else pan),
                     "tilt": float(self.goal["tilt"] if tilt is None else tilt)}
        self.high, why = self.goal["tilt"], self.why if self.goal["pan"] < 0 else ""
        self.pan, self.wish = self.pan if why else self.goal["pan"], self.wish + 1
        bus.publish("looked", {"ok": not why, "pan": self.pan, "tilt": self.high, "why": why, "wish": self.wish})
        return self.goal | {"wish": self.wish}

    def act(self, move, count, hold_s, wait=False, looks=True, eyes=None, over=False):
        job = self._does(move, count, eyes)
        if not wait:  # somebody asks on the way whether that is enough
            self.did_last = job
            bus.publish("moved", {"job": job["id"], "move": move})
        return job

    def call(self, op, id):
        return {"job": self.did_last}

    def _does(self, move, count, eyes):
        per_count, job = self.rug if self.rug and move.startswith("quick") else (self.per_count, {})
        goes = per_count * count * (move.endswith("left") - move.endswith("right"))
        if move in self.refuse or abs(self.heading + goes - 100) > self.cable_deg:
            raise BodyError("the cable is too short")
        self.jobs += 1
        if move in ("stand", "ready", "get_up"):
            self.tilt = 1.0
            return {"id": self.jobs, "state": "done"}
        self.did.append((move, count))
        if len(self.did) == self.stop_at:
            bus.publish("stopped", {"latched": True})
            return {"id": self.jobs, "state": "cancelled"}
        self.heading += goes
        return {"id": self.jobs, "state": "done"} | job | ({"wish": self._stay(**eyes)} if eyes else {})


class Nodding(Body):
    """Its neck may turn. why: what the neck says when it is asked to look to the right."""

    locked = {}

    def __init__(self, why="", pan=0.0, high=LOW, goes=20, **how):
        super().__init__(**how)
        self.goes, self.eyes = goes, []  # eyes: on whom they stayed in each turn, and how high he looked at his way in the end
        self.why, self.pan, self.high, self.goal, self.busy = why, pan, high, {"pan": pan, "tilt": high}, False

    def now(self):
        return SimpleNamespace(**vars(super().now()) | {"busy": self.busy})

    def _stay(self, heading, after, tilt_deg=None, then_deg=None):
        """His eyes, on them while his feet turned him, as far as his neck goes (`Neck.along`)."""
        self.eyes.append((None if heading is None else round(heading - 100), then_deg))
        if after not in (None, self.wish):
            return None
        if not self.why:  # else his camera sees too little for that, and his head stays where it is
            left = 0.0 if heading is None or then_deg is not None else heading - self.heading
            self.pan, self.high = min(11.5, max(-11.5, left)), next(d for d in (then_deg, tilt_deg, self.high) if d is not None)
            self.goal = {"pan": 0.0, "tilt": self.high}
        self.wish += 1
        bus.publish("looked", {"ok": not self.why, "pan": self.pan, "tilt": self.high, "why": self.why, "wish": self.wish})
        return self.wish


GLANCES = (0, 16, -16)  # with a neck that goes 20 degrees to each side
ROUND = [(pan, LEVEL_DEG) for pan in GLANCES]  # to look around he holds his head so high that he sees the room


@pytest.fixture
def views(monkeypatch):
    monkeypatch.setattr(around, "QUIET_S", 0.0)
    monkeypatch.setattr(around, "AT_ONCE_S", 5.0)  # whoever looks at his pictures here is quick
    monkeypatch.setattr(around.Turning, "_seen", lambda self: View(
        BLANK, self.heading + self.pan, pan=self.pan, place=self.body.now().place))
    monkeypatch.setattr(around, "_jpeg", lambda view: b"\xff\xd8%.2f" % view.heading)


def test_that_somebody_elses_look_was_overruled_is_no_word_about_his_own(views):
    body = Nodding()
    looks = body.look

    def overrules(**to):
        why = "overruled by a stop or a newer head command"
        bus.publish("looked", {"ok": False, "pan": 0.0, "tilt": LOW, "why": why, "wish": body.wish})
        return looks(**to)

    body.look, turning = overrules, around.Turning(body)
    turning.glance(tilt=0.0)
    assert body.high == 0.0
    body.wish += 1  # somebody else wants him to look somewhere, and be it at the same spot
    with pytest.raises(around.Ended, match="somewhere else"):
        turning.glance(tilt=0.0)


@pytest.mark.parametrize("then", ["he gets up", "he waits to be asked", "he keeps falling", "he was laid down"])
def test_thrown_over_while_he_thinks_he_goes_on_when_he_is_up_again(monkeypatch, then):
    """His body gets up by itself. Until 2027 that was "something else to do", and nobody was looked for any more. But not when
    he was told to stop before this, and he still has not moved: then he lay there, and that was the end of it, too."""
    monkeypatch.setattr(around, "FALLS_S", 0.3)
    monkeypatch.setattr(around, "QUIET_S", 0.0)
    frame = lambda: SimpleNamespace(bgr=BLANK, mono=time.monotonic() + 1, meta={})  # noqa: E731
    monkeypatch.setattr(around, "Eye", lambda name: SimpleNamespace(latest=frame))
    body, turning = (him := Nodding(goes=80)), around.Turning(him)

    def rises():
        body.busy = True
        time.sleep(0.5)
        body.tilt, body.heading, body.busy = 2.0, body.heading + 30, False  # so far that has turned him

    def look(jpeg):
        if not body.looks:  # there is nobody ahead of him, and somebody behind him, who pushes him
            body.tilt = 85.0
            if then == "he gets up":
                threading.Timer(0.1, rises).start()
            if then != "he was laid down":
                threading.Timer(0.1, bus.publish, ("fell", {})).start()
            return SimpleNamespace(people=[])
        return SimpleNamespace(people=[{"x": 0.5}])

    body.high = body.goal["tilt"] = LEVEL_DEG
    body.stays_down = then in ("he waits to be asked", "he was laid down")
    turning.anew()
    if then in ("he keeps falling", "he was laid down"):
        with pytest.raises(around.Ended, match="fell over"):
            around.find(turning, look)
        return
    asked = then == "he waits to be asked"
    assert around.find(turning, look).found and not body.did and body.jobs == 6 + asked
    assert turning.goal == pytest.approx(60 if asked else 30 + 60, abs=6)  # there he saw them


def test_told_to_stop_while_he_thinks_he_does_not_go_on_later(views):
    """Nothing moved him just then, so nothing was cut off, and two seconds later he walked on as soon as somebody spoke to him."""
    body = Nodding(goes=80)

    def look(jpeg):
        bus.publish("stopped", {"latched": True})
        return SimpleNamespace(people=[{"x": 0.2}])

    assert face(body, look).why == "I was told to stop" and not body.did
    assert face(body, lambda jpeg: SimpleNamespace(people=[{"x": 0.2}])).why is None and body.did  # asked again he does it


@pytest.mark.parametrize("lies, past, looks", [(40.0, 0.0, [60]), (-150.0, -50.0, [60, 120, 0])])
def test_when_he_fell_on_the_way_round_he_looks_for_them_anew(views, lies, past, looks):
    """2027-01-01: pushed over in the middle of a turn he got up somewhere else, turned to where they had been, seen from the old
    spot, and looked 62 degrees past them. lies: his heading when he is up again. past: so far beside where they were they are."""
    body, seen = Nodding(goes=80), []
    turns, them = body.act, [160.0]
    off = lambda deg: (deg + 180) % 360 - 180  # noqa: E731

    def act(move, count, **how):
        job = turns(move, count, **how)
        if len(body.did) == 1:
            bus.publish("fell", {"tilt": 90})
            body.heading, body.pan, them[0] = 100 + lies, 60.0, 160 + past
            return job | {"params": {"recoveries": 1}}
        return job

    def look(jpeg):
        seen.append(round(off(body.heading + body.pan - 100)))
        return SimpleNamespace(people=[{"x": 0.5}] if abs(off(them[0] - body.heading - body.pan)) < 20 else [])

    body.act = act
    got = face(body, look)
    assert got.found and got.why is None and seen == pytest.approx([0, 60, *looks], abs=12)
    assert abs(off(body.heading + body.pan - them[0])) < 15 and got.turned_deg == pytest.approx(off(body.heading - 100), abs=0.1)


def test_his_head_alone_looks_around_and_no_foot_moves(views):
    body = Nodding()
    got = look_around(body)
    assert got.why is None and body.looks == [*ROUND, (0.0, LOW)] and not body.did and body.jobs == 6
    assert [v.heading for v in got.views] == [v.pan for v in got.views] == list(GLANCES)
    body = Nodding(tilt=88.0)
    assert look_around(body).why is None and body.jobs == 7 and not body.did  # lying he gets up first
    body = Nodding()
    assert look_around(body, STOPS).why is None and body.did and body.looks == [(None, LEVEL_DEG)]  # with all of him
    body = Nodding(high=20.0)
    assert look_around(body).why is None and body.looks == [(pan, None) for pan in (*GLANCES, 0.0)]  # high enough
    body = Nodding(high=20.0, goes=80)
    assert look_around(body).why is None and body.looks == [(pan, None) for pan in (0, 60, -60, 0.0)]  # all that is ahead


def test_what_his_neck_does_not_show_him_he_turns_to_with_all_of_him(views):
    body = Nodding(neck.RESTLESS)
    got = look_around(body)
    assert got.why is None and [v.pan for v in got.views] == [0, 16, 0] and body.looks[:-1] == ROUND
    assert abs(got.views[2].heading - STOPS[2]) < NEAR_DEG and abs(got.heading) < NEAR_QUICK and body.did
    body = Nodding(neck.RESTLESS, refuse=("quick_right", "turn_right"))  # his cable: he shows what he saw
    got = look_around(body)
    assert got.why == neck.RESTLESS and [v.pan for v in got.views] == [0, 16] and body.looks[-1] == (0.0, None)
    body = Nodding("stopped")
    got = look_around(body)
    assert "told to stop" in got.why and len(got.views) == 2 and body.looks == ROUND  # and he stays like that


def test_he_turns_to_somebody_and_his_eyes_stay_on_them(views):
    body = Nodding(pan=16.0)  # he was asked to look to the left, and sees them in the middle of his picture
    got = face(body, lambda jpeg: 1 / 0, x=0.56)
    assert got.found and abs(body.heading - 116) < NEAR_DEG and body.did
    assert body.looks == [] and body.eyes == [(16, None)]  # he need not look ahead first
    assert body.heading + body.pan == pytest.approx(116, abs=1) and body.high == LEVEL_DEG  # the rest his head has done
    body = Nodding()  # so little his feet don't do, but his head does
    got = face(body, lambda jpeg: 1 / 0, x=0.44)
    assert got.found and not body.did and len(body.looks) == 1 and body.looks[0][1] == LEVEL_DEG
    assert body.pan == pytest.approx(7, abs=1)


def test_where_his_eyes_cannot_stay_on_them_he_looks_ahead_when_he_has_got_round(views):
    body = Nodding(neck.TOO_LITTLE, pan=60.0, goes=80)  # a dark room: no look can be checked, so his head keeps still meanwhile
    assert face(body, lambda jpeg: 1 / 0, x=0.56).found and body.did and {*body.eyes} == {(60, None)}
    assert body.looks == [(0.0, LEVEL_DEG)] and body.pan == 0.0


def test_looking_down_to_one_side_he_looks_up_before_he_turns(views):
    """A bare carpet is too little to watch his neck by: his head stayed aside until he had got round, and came back blindly in
    six seconds (2027-01-01)."""
    body = Nodding(pan=54.0, high=-46.0, goes=80)
    around.Turning(body).turn_to(60.0, LOW)
    assert body.looks == [(60.0, around.ROOM_DEG)] and {*body.eyes} == {(60, LOW)}


def test_who_wants_his_head_meanwhile_gets_it(views):
    body = Nodding(pan=16.0)
    turning, does = around.Turning(body), body.act
    turning.glance(tilt=0.0)

    def act(*a, **k):
        body.look(pan=-16.0)  # somebody else wants him to look to the right, just before his turn begins
        return does(*a, **k)

    body.act = act
    turning.turn_to(30.0)  # he has got round, and that is all that was wanted
    assert body.did and body.pan == -16.0 and body.looks == [(None, 0.0), (-16.0, None)]
    for turns in (turning.turn_to, turning.turn_on):
        with pytest.raises(around.Ended, match="somewhere else"):
            turns(60.0)
    assert len(body.did) == 1


@pytest.fixture
def in_a_room(watching, monkeypatch):  # noqa: F811
    """The real daemon and the real neck; the camera sees a painted room."""
    for name, quicker in (("MS_PER_DEG", 5), ("SETTLE_S", 0.12), ("REST_S", 0.2)):
        monkeypatch.setattr(neck, name, quicker)
    client = BodyClient(str(watching.d.run_dir / "teddyd.sock"))
    until(client.now)
    yield watching, client
    client.close()


def test_the_picture_he_makes_with_his_neck_is_the_room(in_a_room):
    teddy, client = in_a_room
    teddy.d.camera.goes = neck.GOES  # as his own neck
    teddy.d.head.neck.clear["pan"] = (-80.0, 80.0)  # he has been everywhere before
    got = look_around(client)
    assert got.why is None and [v.pan for v in got.views] == pytest.approx([0, 54, -54], abs=1.5)
    pans = [(us[2] - neck.CENTRE_US["pan"]) / neck.US_PER_DEG for us in heads(teddy) if 2 in us]
    assert pans == pytest.approx([0, 60, -60, 0], abs=1.2)  # in one go each
    assert not teddy.moves()
    room = cv2.cvtColor(got.wide, cv2.COLOR_BGR2GRAY)[around.SCALE_PX:]
    first = max(v.heading for v in got.views) + around.sides()[0]
    left = np.tile(first - np.arange(room.shape[1]) / around.PX_PER_DEG, (room.shape[0], 1)).astype(np.float32)
    off = []
    for top in np.arange(around.UP_DEG, 0, -1 / around.PX_PER_DEG):  # it begins where most of the width is seen
        up = np.tile(top - np.arange(room.shape[0])[:, None] / around.PX_PER_DEG, (1, room.shape[1])).astype(np.float32)
        real = cv2.remap(ROOM, 1800 - 10 * left, 900 - 10 * up, cv2.INTER_LINEAR)
        off.append(np.abs(real - room.astype(float)).mean())
    assert min(off) < 12 < 30 < np.median(off)


def test_another_wish_for_his_head_ends_it_and_so_does_a_stop(in_a_room):
    teddy, client = in_a_room

    def meanwhile(do):
        until(lambda: client.now().head[0] > 9, 20)  # on his way to the left
        do()

    for do, why in ((lambda: client.look(tilt=10), "look somewhere else"), (lambda: client.stop(latch=True), "stop")):
        client.look(0, 0)
        until(lambda: abs(client.now().head[0]) < 1, 20)
        other = threading.Thread(target=meanwhile, args=(do,))
        other.start()
        got = look_around(client)
        other.join()
        assert why in got.why and len(got.views) <= 2 and not teddy.moves()  # 2 when that was his last step to the left
    assert client.now().head[0] > 5  # a stop is a stop: he does not look ahead again first


@pytest.mark.parametrize("per_count", [7.0, 11.0, 15.0])
def test_he_sees_every_side_and_ends_where_he_began(views, per_count):
    body = Body(per_count)
    got = look_around(body)
    assert got.why is None
    assert [v.heading for v in got.views] == pytest.approx(around.STOPS, abs=NEAR_QUICK)
    assert abs(got.heading) < NEAR_QUICK and abs(body.heading - 100) < NEAR_QUICK
    assert len(body.did) <= 10


def test_a_picture_belongs_to_where_he_looks_when_it_is_taken(monkeypatch):
    body = Body()

    class Eye:
        def __init__(self, name):
            pass

        def latest(self):
            body.heading += 1.5  # he goes on turning a little while he settles
            return SimpleNamespace(mono=math.inf, meta={}, bgr=BLANK)

    monkeypatch.setattr(around, "Eye", Eye)
    monkeypatch.setattr(around, "QUIET_S", 0.0)
    view = around.Turning(body).view()
    assert view.heading == 1.5 and view.joints is None
    now = body.now
    body.now = lambda: SimpleNamespace(**vars(now()) | {"joints": (500,) * 16})
    assert len(around.Turning(body).view().joints) == 16  # so he need not bend his knees for the floor to lie where he sees it


@pytest.mark.parametrize("sways, looks", [(0, 1), (3, 4), (999, 7)])
def test_he_takes_his_picture_as_soon_as_he_stands_still(monkeypatch, sways, looks):
    body, asked, t = Body(), [], [0.0]

    def window(seconds):
        asked.append(seconds)
        rows = np.zeros(10, BODY_DTYPE)
        rows["gyro"][:, 0], rows["gyro"][3, 1] = 8.0 * (len(asked) <= sways), 15.6  # that axis says so also when he stands
        return rows

    body.feed = SimpleNamespace(window=window)
    monkeypatch.setattr(around, "time", SimpleNamespace(
        monotonic=lambda: t[0], time=time.time, sleep=lambda s: t.__setitem__(0, round(t[0] + s, 3))))
    monkeypatch.setattr(around, "QUIET_S", 0.33)
    monkeypatch.setattr(around.Turning, "_seen", lambda self: View(BLANK, self.heading))
    around.Turning(body).view()
    assert len(asked) == looks and t[0] == pytest.approx(around.TICK_S * min(sways, looks))


def test_in_the_middle_of_a_walk_he_takes_the_calmest_picture_of_a_step(monkeypatch):
    body, rows, t = Body(), np.zeros(101, BODY_DTYPE), np.arange(101) / 100
    rows["mono"], rows["heading"], rows["up"], rows["head"], rows["joints"] = t, 100 + 20 * t, (-1, 0, 0), (0, -32), 500
    rows["gyro"][:, 1], rows["place"][:, 0] = 60 * np.cos(2 * math.pi * t), t / 10  # in every step he nods, and gets 10 cm on
    body.feed, frames = SimpleNamespace(window=lambda seconds: rows), [(0.1, {}), (0.25, {"head_moving": True}), (-9.0, {})]

    class Eye:
        def __init__(self, name):
            pass

        def next(self, after, timeout):
            return Frame(BLANK, 0.0, frames[after][0], after + 1, "head", frames[after][1]) if frames[after:] else None

    monkeypatch.setattr(around, "Eye", Eye)
    with pytest.raises(BodyError, match="nothing clearly while I walk"):
        around.Turning(body).passing(-32)
    frames[:0] = [(0.7, {})]
    frames += [(0.8, {"late_s": 0.05}), (0.85, {"late_s": 0.05})]  # the camera took them a little earlier
    view = around.Turning(body).passing(-32)
    assert (view.heading, view.tilt, view.pan, view.place) == (pytest.approx(15), -32, 0, pytest.approx((0.075, 0, 0)))
    assert len(view.joints) == 16 and 40 < abs(view.joints["left_knee"] - view.joints["right_knee"]) + 90
    rows["joints"][75, 3] = UNKNOWN
    assert around.Turning(body).passing(-32).joints is None
    rows["head"][:76] = 0, 0  # by the calmest one his body did not know yet that his head had got down
    assert around.Turning(body).passing(-32).tilt == -32
    rows["head"] = 0, 0  # and so high he would see the wall
    with pytest.raises(BodyError, match="nothing clearly while I walk"):
        around.Turning(body).passing(-32)
    rows["head"] = 0, -32
    waited, clock = [], [0.0]
    monkeypatch.setattr(around, "time", SimpleNamespace(monotonic=lambda: clock[0], time=time.time, sleep=time.sleep))

    def after(self, seq, timeout, first=Eye.next):
        waited.append(timeout)
        clock[0] += 0.5
        return first(self, seq, timeout)

    frames[:] = [(0.7, {"head_moving": True}), (0.7, {"head_moving": True}), (0.7, {}), (0.75, {})]
    monkeypatch.setattr(Eye, "next", after)  # his head is on its way down: a whole step from when it is there
    assert around.Turning(body).passing(-32).place == pytest.approx((0.075, 0, 0))
    assert waited == pytest.approx([around.PASSING_S] * 3 + [around.PASSING_S - 0.5])
    monkeypatch.undo()
    monkeypatch.setattr(around, "Eye", Eye)
    frames[:], rows["gyro"] = [(0.7, {})], 1.0  # before his first step he stands, and no picture gets better than that
    monkeypatch.setattr(Eye, "next", lambda self, after, timeout, first=Eye.next: first(self, after, timeout) or pytest.fail())
    assert around.Turning(body).passing(-32).place == pytest.approx((0.07, 0, 0))


def test_a_stop_ends_it_at_once(views):
    body = Body(16.0, stop_at=2)
    got = look_around(body)
    assert len(body.did) == 2 and got.why == "I was told to stop"
    assert len(got.views) == 2 and got.wide is not None  # ahead and to the left; on the way to the right he was stopped


def test_without_room_on_one_side_he_shows_what_he_saw_and_turns_back(views):
    body = Body(refuse=("quick_right", "turn_right"))
    got = look_around(body, stops=(0, -40))
    assert "cable" in got.why and len(got.views) == 1 and not body.did
    body = Body()

    def nobody_sees_me():
        if len(body.did) == 1:
            raise BodyError("the desk camera does not see me")

    got = look_around(body, may_turn=nobody_sees_me)
    assert "desk camera" in got.why and len(body.did) == 1


@pytest.mark.parametrize("deg", [25, 90, -100, 230])
@pytest.mark.parametrize("per_count", [7.0, 15.0])
def test_he_turns_as_far_as_he_is_told(deg, per_count):
    body = Body(per_count)
    turned, why = turn_by(body, deg, quick=False)
    assert why is None and abs(turned - deg) < NEAR_DEG and body.heading == pytest.approx(100 + turned, abs=0.1)
    assert max(count for _, count in body.did) <= around.MOST  # in between somebody else has a say
    assert turn_by(body, 5) == (0, None)  # closer than he can turn


@pytest.mark.parametrize("deg, move", [(90, "quick_left"), (-180, "quick_right")])
def test_a_quick_turn_goes_in_one_piece(deg, move):
    body = Body(15.4)
    turned, why = turn_by(body, deg, quick=True)
    assert why is None and abs(turned - deg) < NEAR_DEG
    assert [name for name, _ in body.did] == [move] and around.MOST < body.did[0][1] <= around.MOST_QUICK


@pytest.mark.parametrize("goes", [lambda told: told - 10, lambda told: told + 9, lambda told: 0.6 * told])
def test_how_far_a_quick_turn_takes_him_he_knows_after_the_first_one(goes):
    """On a smooth floor each of them ends some degrees further on than he was told, on a carpet before that, and where he slips
    he gets only a share of it."""
    body, feet = Body(), []

    def turns(move, count, eyes):
        body.heading += goes(15 * count) * (1 if move == "quick_left" else -1)
        body.jobs += 1
        feet.append(count)
        return {"id": body.jobs, "state": "done"}
    body._does = turns
    turning = around.Turning(body, quick=True)
    for goal in 75, 187:
        feet.clear()
        turning.to(goal)
        assert abs(turning.heading - goal) < NEAR_QUICK
    assert len(feet) == 1  # right at once


def test_a_little_to_the_side_is_one_quick_turn_and_not_three():
    body = Body(20.0)
    assert turn_by(body, 10) == (20.0, None) and body.did == [("quick_left", 1)]


def ways(body, deg=90, **how):
    """With which moves he turns so far."""
    before = len(body.did)
    turned, why = turn_by(body, deg, **how)
    assert why is None and abs(turned - deg) < NEAR_DEG
    return [move for move, _ in body.did[before:]]


def test_he_turns_quickly_unless_somebody_has_told_him_not_to(monkeypatch):
    assert {*ways(Body(16.0))} == {"quick_left"} and {*ways(Body(16.0), quick=False)} == {"turn_left"}  # "slowly"
    monkeypatch.setattr(around, "QUICKLY", False)
    assert {*ways(Body(16.0))} == {"turn_left"} and {*ways(Body(16.0), quick=True)} == {"quick_left"}


THROWN = {"params": {"recoveries": 1}}


@pytest.mark.parametrize("rug", [(0.5, {}), (-1.5, {}), (9.0, THROWN)])  # on the spot, the wrong way, he falls
def test_where_a_quick_turn_goes_wrong_he_does_the_rest_step_by_step(rug, monkeypatch):
    body, warned = Body(15.0, rug=rug), []
    monkeypatch.setattr(around.bus, "publish", lambda topic, data: topic == "warn" and warned.append(data["text"]))
    for _ in range(around.FAILS):  # one that went wrong is no reason yet to give them up
        assert not warned
        first, *rest = ways(body)
        assert first == "quick_left" and {*rest} == {"turn_left"}
    assert len(warned) == 1 and "step by step" in warned[0]
    assert {*ways(body)} == {"turn_left"}  # from now on, in every program of his
    assert ways(body, quick=True)[0] == "quick_left"  # unless somebody asks for one
    body.rug = None
    with monkeypatch.context() as later:
        later.setattr(around, "SLOW_S", 0.0)  # an hour later he tries again
        assert {*ways(body)} == {"quick_left"}
    assert {*ways(body)} == {"quick_left"} and len(warned) == 1  # that one went well, so it is all forgotten


def test_a_push_says_nothing_about_his_turns():
    body = Body(15.0, rug=(15.0, {"params": {"recoveries": 1, "pushed": True}}))
    assert [{*ways(body)} for _ in range(around.FAILS + 1)] == [{"quick_left"}] * (around.FAILS + 1)


def test_thrown_over_he_may_have_got_there_the_other_way_round(monkeypatch):
    """Up again his body takes the shorter way: to face behind him, half a turn to the right is as good as one to the left."""
    body = Body(15.0)
    act = body.act

    def thrown(move, count, **how):
        body.heading -= 360
        bus.publish("fell", {"text": "I fell."})
        return act(move, count, **how) | {"params": {"recoveries": 1, "pushed": True}}

    monkeypatch.setattr(body, "act", thrown)
    assert turn_by(body, 180.0) == (180.0, None) and body.did == [("quick_left", 12)]


def test_a_turn_that_ends_early_for_the_next_errand_says_nothing_about_the_floor():
    class Called(Body):
        def act(self, move, count, **how):
            bus.publish("errand", {"by": "somebody else"})
            return super().act(move, 1, **how)

    for _ in range(around.FAILS):
        assert turn_by(Called(20.0), 180) == (20.0, "I was given something else to do")
    assert {*ways(Body(15.0))} == {"quick_left"}


def test_when_a_quick_turn_leaves_him_on_the_floor_he_has_learned_that_too():
    body = Body(15.0, rug=(0.0, {"state": "failed", "error": "I fell", "params": {"recoveries": 1, "guard": "tilt"}}))
    assert turn_by(body, 90) == (0, "I fell")  # got up, tried it once more and fell again
    assert {*ways(body)} == {"turn_left"}


def test_he_turns_as_far_as_his_cables_let_him():
    body = Body(15.0, cable_deg=125)
    turned, why = turn_by(body, 180)  # not in one piece then
    assert turned == 120 and "cable" in why and {move for move, _ in body.did} == {"quick_left"}


def test_he_says_why_he_did_not_turn_all_the_way():
    assert turn_by(Body(refuse=("quick_left", "turn_left")), 60) == (0, "the cable is too short")
    assert turn_by(Body(refuse=("quick_left",)), 60) == (55.0, None)  # changed, say, and not checked again
    turned, why = turn_by(Body(stop_at=2), 90, quick=False)
    assert turned == 44 and why == "I was told to stop"
    slides = Body(per_count=2.0)  # his feet slide back, and he would turn for ever
    assert turn_by(slides, 90, quick=False) == (8.0 * around.TRIES, "my feet slip on this floor, and I don't get round")
    downhill = Body(per_count=-9.0)
    assert turn_by(downhill, 90, quick=False)[0] == -36 and len(downhill.did) == 1  # the wrong way


class Room:
    """People at these degrees from where he began. He sees 40 to each side."""

    def __init__(self, body, **people):
        self.began, self.looks = body.heading - 100, 0  # there his errand begins, and from there his pictures count
        self.people = {float(deg[1:]) * (1 if deg[0] == "l" else -1): what for deg, what in people.items()}

    def __call__(self, jpeg):
        self.looks += 1
        assert jpeg.startswith(b"\xff\xd8")
        off = {(deg - self.began - float(jpeg[2:]) + 180) % 360 - 180: what for deg, what in self.people.items()}
        x = lambda deg: float(pixels(View(BLANK, 0.0), np.array(deg), np.array(0.0))[0]) / 640  # noqa: E731
        return SimpleNamespace(people=[what | {"x": x(deg)} for deg, what in off.items() if abs(deg) < 40])


@pytest.mark.parametrize("where, looks", [("l0", 1), ("l33", 1), ("r38", 1), ("l70", 2), ("r90", 3)])
def test_he_turns_to_whoever_is_there(views, where, looks):
    body = Body()
    room = Room(body, **{where: {"facing": False, "distance_m": 2.0}})
    got = face(body, room)
    assert got.found and got.why is None and got.person["distance_m"] == 2.0 and room.looks == looks
    assert abs(body.heading - 100 - next(iter(room.people))) < NEAR_QUICK
    assert got.turned_deg == pytest.approx(body.heading - 100, abs=0.1)


@pytest.mark.parametrize("where, looks", [("l0", 1), ("l38", 1), ("l90", 2), ("r70", 3)])
def test_with_a_neck_that_goes_so_far_he_finds_them_before_he_turns(views, where, looks):
    body = Nodding(goes=80)
    room = Room(body, **{where: {"facing": False, "distance_m": 2.0}})
    where = next(iter(room.people))
    got = face(body, room)
    assert got.found and got.why is None and room.looks == looks and abs(body.heading - 100 - where) < NEAR_QUICK
    assert len({way for way, _ in body.did}) <= 1  # straight to them, and nowhere else
    assert [pan for pan, _ in body.looks] == [None, *(60, -60)[:looks - 1]]
    assert {at for at, _ in body.eyes} <= {where}


def test_he_turns_to_them_as_quickly_as_he_is_asked_to(views):
    got = face(body := Body(16.0), Room(body, l70={"facing": True}), quick=True)
    assert got.found and got.why is None and {move for move, _ in body.did} == {"quick_left"}


@pytest.mark.parametrize("deg, looks, turns", [(-160, 4, -180), (-105, 6, -180), (110, 5, -180), (-95, 3, 0)])
def test_who_stands_behind_him_he_finds_too(views, deg, looks, turns):
    """After one half turn, by his head. He turns by the side that he has looked at last."""
    body = Nodding(goes=80)
    room = Room(body, **{f"{'l' if deg > 0 else 'r'}{abs(deg)}": {"facing": True}})
    turned, him = [], body.act
    body.act = lambda move, *a, **k: (him(move, *a, **k), turned.append(body.heading - 100))[0]
    assert face(body, room).found and room.looks == looks
    assert abs((body.heading - 100 - deg + 180) % 360 - 180) < NEAR_QUICK
    assert (min(turned) < -150) == (turns < 0) and (not turns or any(abs(at - turns) < NEAR_QUICK for at in turned))


class Turned(Nodding):
    """With a neck that turns. feet: where he faced after each turn."""

    def __init__(self, **how):
        super().__init__(goes=80, per_count=15.0, **how)
        self.feet, self.at = [], (0.0, 0.0)

    def _does(self, move, count, eyes):
        job = super()._does(move, count, eyes)
        self.feet.append(round(self.heading - 100))
        return job

    def now(self):
        return SimpleNamespace(**vars(super().now()) | {"place": (*self.at, self.heading - 100)})


@pytest.mark.parametrize("away, looks, pans", [(-122, 2, []), (160, 2, []), (-70, 2, [60]), (70, 2, [-60]), (20, 1, [])])
def test_where_he_has_seen_somebody_he_looks_for_them_first(views, away, looks, pans):
    """Sent around the room he had somebody behind his back who had stood before him a minute ago, and looked all around for
    them, up to 41 s (2027-01-01)."""
    body = Turned()
    assert face(body, Room(body, l0={"facing": True, "distance_m": 1.0})).found and not body.did
    turn_by(body, away)  # somebody has him look there
    body.feet, body.looks, was = [], [], body.heading
    got = face(body, room := Room(body, l0={"facing": True, "distance_m": 1.0}))
    assert got.found and got.why is None and room.looks == looks
    assert abs((body.heading - 100 + 180) % 360 - 180) < NEAR_QUICK and [pan for pan, _ in body.looks if pan] == pans
    assert body.feet == sorted(body.feet, reverse=away > 0)  # straight to them
    assert abs(got.turned_deg - (body.heading - was)) < 0.1


def test_he_knows_where_they_stand_also_when_he_has_gone_elsewhere(views):
    body = Turned()
    assert face(body, Room(body, l0={"facing": True, "distance_m": 1.0})).found
    body.at = 2.0, 1.0  # past them and to their left, and there they stand 135 degrees to his right
    assert around.last_seen(body) == pytest.approx(-135, abs=1)
    assert face(body, room := Room(body, r135={"facing": True})).found and abs(body.heading - 100 + 135) < NEAR_QUICK
    assert room.looks == 2 and body.feet == sorted(body.feet, reverse=True)
    body.at = 1.9, 0.2  # somebody has gone, say, where he stands now himself
    around.remember((2.0, 0.0))
    assert around.last_seen(body) is None


def test_who_is_not_there_any_more_he_looks_for_all_around(views):
    body = Turned()
    around.remember((-1.0, -0.6))
    got = face(body, room := Room(body, l90={"facing": True}))  # they have gone round him
    assert got.found and abs(body.heading - 190) < NEAR_QUICK and room.looks == 6
    body = Turned()
    around.remember((-1.0, 0.6))
    got = face(body, room := Room(body))  # there is nobody at all
    assert not got.found and got.why is None and room.looks == 7 and body.pan == 0
    assert abs(got.turned_deg) < NEAR_QUICK and max(body.feet) - min(body.feet) < 180 + 2 * NEAR_QUICK
    assert around.last_seen(body) is None
    body = Turned()
    face(body, room := Room(body))
    assert room.looks == 6  # as if he had never seen anybody


def test_on_his_cables_he_turns_there_only_as_far_as_his_neck_does_not(views):
    body = Turned(cable_deg=125)
    body.state = lambda: Body.state(body) | {"tether": {"on": True}}
    around.remember((-1.0, -0.6))  # 149 degrees to his right
    got = face(body, room := Room(body, r149={"facing": True}))
    assert room.looks == 2 and -89 - NEAR_QUICK < body.feet[-1] < -75
    assert "cable" in got.why  # all the way he does not get


class Late(Turned):
    """His turns and looks to one side take him a while. Told on the way that it is enough he ends a turn where he is.
    been: where his head has got to."""

    turns = None  # the job he is in, and what it is
    look_s = 0.4

    def __init__(self, **how):
        super().__init__(**how)
        self.been = []

    def now(self):
        return SimpleNamespace(**vars(super().now()) | {"job": self.turns[0] if self.turns else 0})

    def act(self, move, count, hold_s, wait=False, looks=True, eyes=None, over=False):
        if wait:
            return super().act(move, count, hold_s, wait, looks, eyes)
        self.turns = self.jobs + 1, move, count, eyes
        threading.Timer(0.4, self._ends, self.turns).start()
        return {"id": self.jobs + 1}

    def steer(self, count, job):
        self._ends(job, *self.turns[1:2], count, self.turns[3])

    def _ends(self, job, move, count, eyes):
        if self.turns and self.turns[0] == job:
            self.did_last, self.turns = self._does(move, count, eyes), None
            bus.publish("moved", {"job": job, "move": move})

    def look(self, pan=None, tilt=None):
        if pan is None:
            return super().look(pan, tilt)
        self.looks.append((pan, tilt))
        self.wish += 1
        threading.Timer(self.look_s, self._looks_there, (self.wish, pan)).start()
        return {"wish": self.wish}

    def _looks_there(self, wish, pan):
        if self.wish == wish:
            self.pan = pan
            self.been.append(round(pan))
            bus.publish("looked", {"ok": True, "pan": pan, "tilt": self.high, "why": "", "wish": wish})


@pytest.mark.parametrize("them, behind", [("r149", True), ("l0", False)])
def test_called_from_behind_he_begins_to_turn_at_once(views, monkeypatch, them, behind):
    """He had looked ahead first for a second and a half, until somebody had read his picture."""
    monkeypatch.setattr(around, "AT_ONCE_S", 0.01)
    body, room = Late(high=LEVEL_DEG), None
    around.remember((-1.0, -0.6))  # there, 149 degrees to his right, he has seen them
    room, moves = Room(body, **{them: {"facing": True}}), []

    def look(jpeg):
        time.sleep(0.2)
        moves.append(body.turns is not None)
        return room(jpeg)

    got = face(body, look)
    assert got.found and got.why is None and moves == ([True, False] if behind else [True])
    assert abs(body.heading - 100 + 149 * behind) < NEAR_QUICK
    if not behind:  # they stood before him after all, so he has gone no further
        assert body.feet == [0] and not around._file().exists()  # and that is no fault of the floor


@pytest.mark.parametrize("them, looks", [("l70", [60, -60]), ("r70", [60, -60]), ("r160", [60, -60])])
def test_while_somebody_reads_his_picture_he_looks_on(views, monkeypatch, them, looks):
    monkeypatch.setattr(around, "AT_ONCE_S", 0.01)
    body = Late(high=LEVEL_DEG)
    room, at = Room(body, **{them: {"facing": True}}), []

    def look(jpeg):
        time.sleep(0.2)
        at.append((float(jpeg[2:]), body.looks[-1][0] if body.looks else 0))  # whither he looks by the time somebody has read it
        return room(jpeg)

    got = face(body, look)
    assert got.found and got.why is None
    assert abs((body.heading - 100 - next(iter(room.people)) + 180) % 360 - 180) < NEAR_QUICK
    assert [pan for pan, _ in body.looks if pan][:2] == looks and at[:2] == [(0.0, 0), (60.0, -60)]
    if them == "l70":  # he has come back from the other side before he got there
        assert len(at) == 2
    if them == "r70":  # his feet had set out for what is behind him, and had to stop and begin anew
        assert len(body.feet) == 1


@pytest.mark.parametrize("them, eyes", [("l2", 0), ("l6", 6)])
def test_when_they_are_found_he_does_not_look_on(views, monkeypatch, them, eyes):
    """His head had set out for the next side already. It went there, made sure of that and came back, 6 s in all
    (2027-01-01)."""
    monkeypatch.setattr(around, "AT_ONCE_S", 0.01)
    around.remember((0.5, 1.0))  # to his left they stood a moment ago, and now they have come before him
    body, seen = Late(high=LEVEL_DEG), around.Turning._seen
    room = Room(body, **{them: {"facing": True}})

    def look(jpeg):
        time.sleep(0.2)
        return room(jpeg)

    def rests(turning):
        while body.looks and round(body.looks[-1][0]) not in body.been:
            time.sleep(0.02)
        return seen(turning)

    monkeypatch.setattr(around.Turning, "_seen", rests)
    assert face(body, look).found and not body.feet
    time.sleep(0.5)  # longer than any look takes him here
    assert body.been == [eyes] and len(body.looks) == 2


def test_after_a_half_turn_he_waits_for_what_somebody_sees(views, monkeypatch):
    """They are behind him in one of two cases, and he looked away from them and back again for that second."""
    monkeypatch.setattr(around, "AT_ONCE_S", 0.01)
    body, at = Late(high=LEVEL_DEG), []
    room = Room(body, r178={"facing": True})

    def look(jpeg):
        time.sleep(0.2)
        at.append(len(body.looks))
        return room(jpeg)

    assert face(body, look).found and [pan for pan, _ in body.looks] == [60, -60] and at[-1] == 2


@pytest.mark.parametrize("short", [0, 11.9])
def test_after_a_half_turn_his_head_does_the_rest(views, monkeypatch, short):
    """Where his feet had left him 12 degrees short of it his neck did not quite reach the next stop, and they turned him twice
    more, 12 s (2027-01-01)."""
    body = Turned()
    does = body._does

    def falls_short(move, count, eyes):
        job = does(move, count, eyes)
        if len(body.feet) == 1:
            body.heading = 100 - 180 + short
        return job

    monkeypatch.setattr(body, "_does", falls_short)
    assert not face(body, room := Room(body)).found and room.looks == 6 and abs(body.heading - 100) < NEAR_QUICK
    assert -165 < min(body.feet[1:]) and body.feet[1:] == sorted(body.feet[1:])  # nothing but the way back


class Sure(Late):
    """His head is at the side at once, but his neck takes longer to be sure of that. finds: what it says in the end."""

    look_s = 0.8

    def __init__(self, monkeypatch, finds="", **how):
        super().__init__(high=LEVEL_DEG, **how)
        self.finds, self.told, self.sure, self.pulses, self.rests = finds, 0.0, True, 1, 0.0
        latest = lambda: Frame(BLANK, 0.0, time.monotonic(), 0, "head", {"head_revision": self.pulses})  # noqa: E731
        monkeypatch.setattr(around, "Eye", lambda name: SimpleNamespace(latest=latest))
        monkeypatch.setattr(around, "AT_ONCE_S", 0.01)

    def state(self):
        told, goal = ({"pan": pan, "tilt": self.high} for pan in (self.told, self.looks[-1][0] if self.looks else 0.0))
        return super().state() | {"head": super().state()["head"] | {
            "head_deg": told, "goal_deg": goal, "head_revision": self.pulses, "head_settled_at": self.rests}}

    def look(self, pan=None, tilt=None):
        if pan is not None:  # it is told where to go a moment before it sets out, and until then it rests where it was
            self.sure = False
            threading.Timer(0.03, setattr, (self, "told", pan)).start()
            threading.Timer(0.07, self._sets_out).start()
        return super().look(pan, tilt)

    def _sets_out(self):
        self.pulses, self.rests = self.pulses + 1, time.monotonic() + 0.2

    def _looks_there(self, wish, pan):
        if self.wish == wish:
            self.sure = True
            if self.finds:
                bus.publish("looked", {"ok": False, "pan": 0.0, "tilt": self.high, "why": self.finds, "wish": wish})
            else:
                super()._looks_there(wish, pan)


@pytest.mark.parametrize("them, turned", [("l70", 70), ("r70", -70)])
def test_he_asks_who_is_there_before_his_neck_is_sure(views, monkeypatch, them, turned):
    """Before bare walls that takes it up to three seconds longer than his head needs to get there."""
    body, asked = Sure(monkeypatch), []
    room = Room(body, **{them: {"facing": True}})

    def look(jpeg):
        asked.append((float(jpeg[2:]), body.sure))
        assert body.sure or time.monotonic() > body.rests + around.TREMBLES_S > around.TREMBLES_S
        return room(jpeg)

    got = face(body, look)
    side = round(60 * neck.GOES)
    assert got.found and got.why is None and asked == [(0.0, True), (side, False), (-side, False)][:2 + (turned < 0)]
    assert abs(body.heading - 100 - turned) < NEAR_QUICK and body.feet == sorted(body.feet, reverse=turned < 0)


def test_what_he_saw_there_does_not_count_when_his_neck_was_not_there(views, monkeypatch):
    body, asked = Sure(monkeypatch, "the camera can't confirm that the head moves"), []
    room = Room(body, l70={"facing": True})

    def look(jpeg):
        asked.append(float(jpeg[2:]))
        time.sleep(0.6 * (len(asked) == 2))  # somebody is still reading it when his neck gives up
        return room(jpeg)

    got = face(body, look)
    assert got.found and got.why is None and abs(body.heading - 100 - 70) < NEAR_QUICK
    assert asked == [0.0, round(60 * neck.GOES), 60.0] and body.feet[0] == 60  # there he has turned with all of him


@pytest.mark.parametrize("last, them, pans", [(None, "r70", [60, -60]), (70, "l70", [60]), (-70, "r70", [-60]),
                                              (None, "l150", [60, -60])])
def test_by_his_head_alone(views, last, them, pans):
    """Asked to look at somebody his feet do nothing for it. He looks where he has seen them last first, too."""
    body, turning = Turned(high=LEVEL_DEG), None
    if last:
        around.remember((math.cos(math.radians(last)), math.sin(math.radians(last))))
    turning = around.Turning(body)
    got = around.find(turning, room := Room(body, **{them: {"facing": True}}), by_head=True)
    assert got.found == (them != "l150") and not body.did and [pan for pan, _ in body.looks if pan] == pans
    assert got.found and abs(turning.goal - next(iter(room.people))) < 6 or body.pan == 0


@pytest.mark.parametrize("what", ["long ago", "put down elsewhere", "lying", "by his open eyes"])
def test_what_he_remembers_of_somebody(monkeypatch, what):
    body = Turned()
    if what == "by his open eyes":
        assert around.last_seen(body) is None  # he has never seen anybody
        body.pan = 30.0
        around.noticed(body.now(), [{"x": 0.5, "facing": False, "distance_m": 2.0}])
        assert around.last_seen(body) == pytest.approx(30 + bearing(0.5), abs=1)
        around.noticed(body.now(), [])  # nobody is in this picture, and that says nothing about the others
        around.noticed(None, [{"x": 0.0}])
        assert around.last_seen(body) == pytest.approx(30 + bearing(0.5), abs=1)
        return
    around.remember((1.0, 0.0))
    assert around.last_seen(body) == 0.0
    if what == "long ago":
        now = time.monotonic() + around.SEEN_S
        monkeypatch.setattr(around.time, "monotonic", lambda: now)
    elif what == "put down elsewhere":
        bus.publish("felt.set_down", {})
    else:
        around.noticed(SimpleNamespace(**vars(body.now()) | {"up": (0.0, 0.0, -1.0)}), [{"x": 0.0}])
        assert around.last_seen(body) == 0.0  # lying he does not know which way he looks
        return
    assert around.last_seen(body) is None


@pytest.mark.parametrize("side", [1, -1])
def test_all_around_him_no_gap_is_left(side):
    """Somebody stood in one, and he said that he sees nobody (2026-12-31, on the simulated Teddy)."""
    turning = around.Turning(Nodding(goes=80))
    ahead, *others = turning.all_round(side)
    seen, (left, right) = set(), around.sides()
    for deg in (ahead, *others):
        feet = 0.0 if abs(deg) < 100 else math.copysign(180.0, deg)
        by_head = deg - feet
        looks = feet + neck.GOES * (by_head - math.copysign(4.0, by_head) * (by_head != 0))  # it comes back a little
        seen |= {round(looks + d) % 360 for d in range(-round(right), round(left) + 1)}
    gaps = [d for d in range(360) if d not in seen]
    assert len(gaps) <= 6, gaps  # and nobody is as narrow as that


def test_while_a_model_looks_he_looks_there_too_and_his_head_comes_back_while_he_turns(views):
    body, thinks = Nodding(goes=80), []
    assert not face(body, lambda jpeg: thinks.append(round(body.pan, -1)) or SimpleNamespace(people=[])).found
    assert thinks[:3] == [0, 60, -60] and all(pan != 0.0 for pan, _ in body.looks)
    assert body.eyes and {at for at, _ in body.eyes} == {None} and body.pan == 0


def test_nobody_is_there_all_around_him(views):
    body = Nodding(goes=80)
    got = face(body, room := Room(body))
    assert not got.found and got.why is None and abs(got.turned_deg) < NEAR_QUICK and body.pan == 0 and room.looks == 6
    body = Nodding(goes=80, cable_deg=110)  # so far it lets him turn, so he looks back from both sides
    body.state = lambda: Body.state(body) | {"tether": {"on": True}}
    got = face(body, room := Room(body))
    assert not got.found and got.why is None and abs(got.turned_deg) < NEAR_QUICK and room.looks == 5
    body.cable_deg = 50
    assert "cable" in face(body, room := Room(body)).why and room.looks == 3  # behind him he has not looked


def test_when_his_neck_does_not_get_there_all_of_him_turns(views):
    body = Nodding(goes=80, why=neck.RESTLESS)
    room = Room(body, r60={"facing": False, "distance_m": 2.0})
    assert face(body, room).found and abs(body.heading - 40) < NEAR_DEG


def test_he_prefers_who_looks_at_him_and_then_who_is_near(views):
    body = Body()
    away, near, far = {"facing": False, "distance_m": 0.5}, {"facing": True, "distance_m": 1.0}, {"facing": True}
    assert face(body, Room(body, l30=away, r30=near, l5=far)).person["distance_m"] == 1.0
    assert abs(body.heading - 70) < NEAR_DEG


def test_nobody_there_and_he_turns_back(views):
    body = Body()
    got = face(body, Room(body))
    assert not got.found and got.why is None and abs(got.turned_deg) < NEAR_QUICK
    body = Body(refuse=("turn_left",))  # the cable: he looks to the other side all the same
    got = face(body, Room(body, r60={}))
    assert got.found and got.why is None and abs(got.turned_deg + 60) < NEAR_DEG


def test_he_need_not_look_when_somebody_knows_where(views):
    body = Body()
    got = face(body, lambda jpeg: 1 / 0, x=0.05)
    assert got.found and abs(got.turned_deg - bearing(0.05)) < NEAR_DEG and got.turned_deg > 25


def test_lying_he_gets_up_before_he_looks(views):
    body = Body(tilt=88.0)
    face(body, lambda jpeg: SimpleNamespace(people=[{"x": 0.5}] if body.tilt < 20 else []))
    assert body.jobs == 7 and not body.did


def test_something_else_to_do_meanwhile_ends_it(views):
    """While somebody with eyes thinks about the picture, he is asked to wave: no turn may take over from that."""
    body = Body()

    def look(jpeg):
        body.jobs += 1
        return SimpleNamespace(people=[{"x": 0.0}])

    got = face(body, look)
    assert got.found and got.turned_deg == 0 and not body.did and "something else" in got.why
    body = Body(stop_at=1)
    room = Room(body, l70={})
    got = face(body, room)
    assert not got.found and got.why == "I was told to stop" and len(body.did) == 1 and room.looks == 1
