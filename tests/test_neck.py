"""The careful neck, against a fake head in a painted room: exact pictures for any angle, and servos that misbehave."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from teddypi.motion import neck  # noqa: E402

LENS = neck.Lens.load()
W, H = 640, 480


def room(seed=0, blobs=900):
    """Everything around Teddy as an equirectangular picture, 10 pixels a degree."""
    rng = np.random.default_rng(seed)
    img = np.full((1800, 3600), 120, np.uint8)
    for _ in range(blobs):
        x, y, w, h = rng.integers(0, 3600), rng.integers(300, 1500), rng.integers(8, 90), rng.integers(8, 90)
        cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), int(rng.integers(20, 235)), -1)
    return cv2.GaussianBlur(img, (3, 3), 0)


ROOM = room()
CARPETED = cv2.GaussianBlur(np.random.default_rng(4).normal(0, 1, (1800, 3600)), (0, 0), 6)
CARPETED = np.clip(120 + 30 * CARPETED / CARPETED.std(), 0, 255).astype(np.uint8)
RAYS = LENS.rays(np.stack(np.meshgrid(np.arange(W), np.arange(H)), -1).reshape(-1, 2))


def view(pan, tilt, world=ROOM, body=np.eye(3)):
    """What he sees of a room. world: all around him as it looks from where his neck is, ten pixels for each degree, and what is
    below the horizon lies on the floor. His camera is before his neck and moves when his head turns."""
    head = body @ neck.axes(pan, tilt)
    d, at = RAYS @ head.T, body @ neck.NODS_AT + head @ neck.EYE
    d = d * np.minimum(3.0, at[2] / np.maximum(1e-3, -d[:, 2]))[:, None] + at - neck.NODS_AT
    u = (1800 - np.degrees(np.arctan2(d[:, 1], d[:, 0])) * 10) % 3600
    v = 900 - np.degrees(np.arctan2(d[:, 2], np.hypot(d[:, 0], d[:, 1]))) * 10
    return cv2.remap(world, u.reshape(H, W).astype(np.float32), v.reshape(H, W).astype(np.float32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_WRAP)


class Head:
    """PWM servos: go where they are told, unless `fault` says otherwise. The body under them may turn too. gain: the servo
    turns so much further than it is told; sees: and the camera sees so much more of it; play: of the gears, degrees."""

    def __init__(self, fault=None, gain=1.0, world=ROOM, end=90.0, play=0.0, sees=1.0):
        self.pan = self.tilt = self.body = 0.0
        self.fault, self.gain, self.world, self.end, self.play, self.sees = fault, gain, world, end, play / 2, sees
        self.told, self.sent, self.t = {"pan": 0.0, "tilt": 0.0}, [], 0.0

    def send(self, ms, pulses):
        for axis, channel in neck.CHANNEL.items():
            if channel in pulses:
                self.told[axis] = (pulses[channel] - neck.CENTRE_US[axis]) / neck.US_PER_DEG
        self.sent.append((self.told["pan"], self.told["tilt"], ms, tuple(pulses)))
        if self.fault == "runaway" and abs(self.told["pan"]) > 6 or self.fault == "gone" and self.pan == 70:
            self.pan = 70.0
        elif not (self.fault == "stuck" and abs(self.told["pan"]) > 6):
            to = self.told["pan"] * self.gain
            self.pan = max(-self.end, min(self.end, to + self.play, max(to - self.play, self.pan)))
        if self.fault != "hangs":
            self.tilt = min(self.told["tilt"] + self.play, max(self.told["tilt"] - self.play, self.tilt))  # the gears

    def eye(self):
        return SimpleNamespace(bgr=view(self.pan * self.sees + self.body, self.tilt, self.world), mono=self.t)

    def pushes(self):
        """How far beyond its end the servo has been told to go."""
        return max(0.0, abs(self.told["pan"] * self.gain) - self.play - self.end)

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Walking(Head):
    """On a body that sways from side to side and never keeps quite to its way, and his pictures come late."""
    walks, late = 1, 0.05  # how much of that, and by so many seconds

    def torso(self, t):
        lean, turn = math.radians(5 * self.walks * math.sin(6 * t)), 4 * self.walks * math.sin(2 * t)
        return neck.attitude((-math.cos(lean), math.sin(lean), 0), turn)

    def sees_at(self, t):
        return view(self.pan, self.tilt, self.world, self.torso(t - self.late))

    def eye(self):
        return SimpleNamespace(bgr=self.sees_at(self.t), mono=self.t)

    def past(self, t):
        return [SimpleNamespace(gray=self.sees_at(at), mono=at) for at in np.arange(self.t - 1.1, self.t, 0.1) if at >= t]


class Turns(Walking):
    """On feet that turn him by so many degrees in three seconds, and a second later he stands. His servos go evenly where
    they are told, in the time they are given. hangs: once his feet turn him this one does no longer follow."""

    def __init__(self, by=50.0, hangs=None, **how):
        super().__init__(gain=neck.GOES, **how)
        self.by, self.hangs, self.began, self.late = by, hangs, math.inf, neck.LATE_S
        self.ways = {axis: [(0.0, 0.0, -1.0, 0.0)] for axis in neck.CHANNEL}  # from, to, since and until when

    def heading(self, t):
        part = min(1.0, max(0.0, (t - self.began) / 3))
        return self.by * part * part * (3 - 2 * part)

    def torso(self, t):
        return neck.attitude((-1, 0, 0), self.heading(t))

    def at(self, axis, t):
        was, to, since, until = next((way for way in reversed(self.ways[axis]) if way[2] <= t), self.ways[axis][0])
        return to if t >= until else was + (to - was) * (t - since) / (until - since)

    def send(self, ms, pulses):
        for axis, channel in neck.CHANNEL.items():
            if channel in pulses:
                self.told[axis] = (pulses[channel] - neck.CENTRE_US[axis]) / neck.US_PER_DEG
                if axis != self.hangs or self.t < self.began:
                    self.ways[axis].append((self.at(axis, self.t), self.gain * self.told[axis], self.t, self.t + ms / 1000))
        self.sent.append((self.told["pan"], self.told["tilt"], ms, tuple(pulses)))

    def sees_at(self, t):
        return view(self.at("pan", t - self.late), self.at("tilt", t - self.late), self.world, self.torso(t - self.late))

    def turns_to(self, n, off, over=False, **how):
        """`Neck.along`, and how far his eyes were beside them all the while. over: what he hears when his feet stand."""
        self.began, beside = self.t + 0.3, []
        them = self.heading(self.t) + off

        def turns():
            beside.append(abs(them - self.heading(self.t) - self.at("pan", self.t)))
            return self.t < self.began + 4 or over

        return n.along(them, turns=turns, **how), beside


class Talks(Turns):
    """Somebody with print on their clothes sits right before him, so far to his left. They sway and talk with their hands, and
    of what he sees they are the most."""
    print, hand = room(53, 3000)[700:1300, 900:1340], room(54, 3000)[700:760, 900:1150]

    def __init__(self, beside=0.0, by=0.0, **how):
        super().__init__(by, **how)
        self.beside, self.empty = beside, self.world

    def sees_at(self, t):
        sways, self.world = math.sin(5 * t), self.empty.copy()
        hands = ((self.hand, 24, 10 * math.sin(6 * t)), (self.hand, -24, 10 * math.sin(7 * t)))
        for what, aside, down in (self.print, 0, 4), *hands:
            (high, wide), x, y = what.shape, 1800 - 10 * (self.beside + 3 * sways + aside), 900 + 10 * (down + sways)
            self.world[round(y - high / 2):, round(x - wide / 2):][:high, :wide] = what
        return super().sees_at(t)


def make(head, tmp_path=None, pan=True, **kw):
    return neck.Neck(head.send, head.eye, pan, state_file=tmp_path and tmp_path / "neck.json", lens=LENS,
                     clock=head.clock, sleep=head.sleep, **kw)


def dim(head, light):
    """In so little light his camera's pictures are grainy, darker at the rim, and the chip has a pattern of its own."""
    y, x = np.mgrid[0:H, 0:W]
    rim, chip, dice = 1 - 0.35 * np.hypot(x - 320, y - 240) ** 2 / 400**2, np.random.default_rng(5), np.random.default_rng(1)
    pattern, real = chip.normal(0, 1, (1, W)) + chip.normal(0, 1, (H, 1)) + chip.normal(0, 1.5, (H, W)), head.eye

    def eye():
        frame = real()
        frame.bgr = np.clip(light * rim * frame.bgr + pattern + dice.normal(0, 4, (H, W)), 0, 255).astype(np.uint8)
        return frame

    head.eye = eye
    return head


@pytest.mark.parametrize("pan,tilt", [(4, 0), (-4, 0), (0, 4), (0, -4), (3, -2), (12, 0)])
def test_the_camera_measures_a_turn(pan, tilt):
    a, b = view(10, -10), view(10 + pan, -10 + tilt)
    assert then(neck.turned(a, b, LENS), a, (10, -10), b) == pytest.approx((10 + pan, -10 + tilt), abs=0.25)


def then(turn, a, at, b):
    """Where his head points in the second picture, by that turn, if it pointed `at` there in the first one."""
    return tuple(neck._points_to(turn, neck.Glance(a, None), dict(zip(("pan", "tilt"), at)), neck.Glance(b, None))[0].values())


def about(was, now):
    return tuple(neck.Spot.of(dict(zip(("pan", "tilt"), angles)), None) for angles in (was, now))


@pytest.mark.parametrize("was, now", [((0, -29), (0, -49)), ((0, 0), (0, -29)), ((0, -29), (30, -29)), ((30, -29), (0, -14))])
def test_his_camera_moves_when_he_looks_down_at_the_floor_before_his_feet(was, now):
    """It sits three centimetres before his neck. So what is near moves further in the picture than what is far, and until
    2027-01-01 he took what lay at his feet for one or two centimetres nearer than it is."""
    a, b = view(*was, CARPETED), view(*now, CARPETED)
    turn = neck.turned(a, b, LENS, about(was, (now[0] + 1, now[1] + 2)))
    assert then(turn, a, was, b) == pytest.approx(now, abs=0.15)
    assert math.dist(neck._agree(*turn.pairs).applied(*was), now) > 0.5


@pytest.mark.parametrize("pan", [-20, 10, 40])
@pytest.mark.parametrize("start, tilt", [(27, -41), (-15, 41)])
def test_and_a_wide_one_from_what_little_the_two_pictures_share(pan, start, tilt):
    a, b = view(pan, start), view(pan, start + tilt)
    assert neck.turned(a, b, LENS) is None
    turn = neck.turned(a, b, LENS, about((pan, start), (pan + 1, start + tilt + 2)))
    assert then(turn, a, (pan, start), b) == pytest.approx((pan, start + tilt), abs=0.2)


def test_someone_walking_by_does_not_count():
    a, b = view(0, 0), view(4, 0)
    cv2.rectangle(a, (60, 40), (230, 470), 200, -1)
    cv2.rectangle(b, (200, 40), (370, 470), 200, -1)
    assert neck.turned(a, b, LENS).applied(0, 0) == pytest.approx((4, 0), abs=0.4)


def test_landmarks_find_the_head_again():
    n = make(Head())
    n.straight(view(0, 0))
    assert n.where(view(-14, 9)) == pytest.approx((-14, 9), abs=0.8)
    assert n.where(view(0, 0, room(5))) is None  # another room: no answer instead of a wrong one


def test_one_timed_target_per_axis():
    head = Head()
    got = make(head).aim(17, -10)
    assert got.ok and got.seen and (got.pan, got.tilt) == pytest.approx((17, -10), abs=1.2)
    assert [(s[2], s[3]) for s in head.sent] == [(neck.MS_PER_DEG * neck.LEAST_DEG, channel) for channel in ((2,), (1,))]


def test_one_pan_target_even_from_cold_and_with_fast_setting(monkeypatch, narrow):
    monkeypatch.setattr(neck, "STEP_MS", 110)
    head = Head()
    got = make(head).aim(80, 0, ms=110)
    assert got.ok and got.seen and len(head.sent) == 1
    assert head.sent[0][0] == pytest.approx(20, abs=0.1)
    assert head.sent[0][2] >= 400


def test_wide_pan_respects_known_limit_and_slows_down():
    head = Head()
    n = make(head)
    n.range["pan"] = (-45, 60)
    n.aim(80, 0, ms=110)
    assert [s[0] for s in head.sent] == pytest.approx([60, 60 - neck.SPARE_DEG], abs=0.1)  # back a little: it is not caught
    assert head.sent[0][2] >= 900


def test_from_one_side_to_the_other_is_one_turn():
    """The owner, 2026-12-28: "just do it in one action". The first and the last picture have nothing in common then, but he
    knows the place again."""
    head = Head(gain=0.89, play=1.0)
    n = make(head)
    n.range["pan"] = (-80, 80)
    assert n.aim(80, 0).ok and n.aim(-80, 0).ok and n.aim(-80, 0).ok
    began, sent = head.t, len(head.sent)
    got = n.aim(80, 0)
    assert got.ok and got.seen and not n.locked and got.pan == pytest.approx(head.pan, abs=2)
    assert [s[0] for s in head.sent[sent:]] == pytest.approx([80], abs=0.1)
    assert head.t - began < neck.REST_S + 160 * neck.MS_PER_DEG / 1000 + neck.SETTLE_S + 0.3


@pytest.mark.parametrize("start, to", [(56, -60), (0, 40), (20, -20)])
def test_one_picture_that_comes_late_does_not_lock_his_neck(start, to, tmp_path):
    """From the room's other side it would say that the head has not moved at all."""
    head = Head(gain=neck.GOES)
    n = make(head, tmp_path)
    n.clear["pan"] = n.range["pan"] = (-80, 80)
    assert n.aim(start, 0).ok
    real, late, sent = head.eye, [head.eye().bgr], len(head.sent)
    n._eye = lambda: SimpleNamespace(bgr=late.pop(), mono=head.t) if late and len(head.sent) > sent else real()
    look = n.aim(to, 0)
    assert not late and look.ok and not n.locked and look.pan == pytest.approx(head.pan, abs=1.5)
    assert all(abs(s[0] - to) <= neck.SPARE_DEG + 0.1 for s in head.sent[sent:])  # and he does not go back to try again


def test_nor_does_it_leave_him_a_false_end(tmp_path):
    """The first time that he turns so far he goes a little back, to see whether anything is in his way there."""
    head = Head(gain=neck.GOES)
    n = make(head, tmp_path)
    known, n.range["pan"] = dict(n.clear), (-80, 80)
    real, late = head.eye, []

    def eye():
        if len(head.sent) == 1:
            late[:] = [real().bgr]
        return SimpleNamespace(bgr=late.pop(), mono=head.t) if len(head.sent) == 2 and late else real()

    n._eye = eye
    look = n.aim(known["pan"][1] + 15, 0)
    assert len(head.sent) == 2 and not late and look.ok and look.pan == pytest.approx(head.pan, abs=1.5)
    assert n.clear["pan"][1] >= known["pan"][1] + 14 and n.range["pan"] == (-80, 80)


def test_after_his_body_has_turned_another_view_is_enough():
    """What he remembers of a place counts no more then. A head that is stuck would still see what it saw before."""
    head = Head(gain=0.89, play=1.0)
    n = make(head, body=lambda t: neck.attitude((-1, 0, 0), head.body))
    n.range["pan"] = n.clear["pan"] = (-80, 80)
    assert n.aim(80, 0).ok and n.aim(0, 0).ok
    head.body = 120.0
    sent = len(head.sent)
    got = n.aim(80, 0)
    assert got.ok and len(head.sent) == sent + 1 and got.pan == pytest.approx(head.pan, abs=2)
    head.end = 0.0  # and now something holds it where it is
    head.send, n._send = None, lambda ms, pulses, send=head.send: (send(ms, pulses), setattr(head, "pan", 71.0))
    assert not n.aim(-80, 0).ok and "stuck" in n.locked["pan"]


def been_awake(head, **kw):
    """A neck that has turned so far before, and both servos have had a pulse: until then nobody knows where they are."""
    n = make(head, **kw)
    n.clear = dict(neck.RANGE)
    head.t += 2
    assert n.aim(5, -10).ok and n.aim(0, -16).ok
    head.t += 2  # a rest
    return n


@pytest.mark.parametrize("light", [1.0, 0.1])
@pytest.mark.parametrize("to", [(25, 8), (-17, -40), (-36, 14)])
def test_aside_and_up_he_looks_in_one_turn(to, light):
    """As anybody turns to a face: both servos in one frame. Then one look at the picture, and he knows that he is there."""
    n = been_awake(dim(head := Head(gain=neck.GOES, play=1.0), light))
    began, sent = head.t, len(head.sent)
    got = n.aim(*to)
    assert got.ok and got.seen and (got.pan, got.tilt) == pytest.approx((head.pan, head.tilt), abs=2)
    assert [s[2:] for s in head.sent[sent:]] == [(neck.MS_PER_DEG * max(27, abs(to[0])), (2, 1))] and head.t - began < 1


@pytest.mark.parametrize("fault, axis, says", [("stuck", "pan", "stuck"), ("runaway", "pan", "ran"),
                                               ("hangs", "tilt", "stuck")])
def test_and_when_one_of_the_two_does_not_follow_he_finds_out_which(fault, axis, says):
    n = been_awake(head := Head(gain=neck.GOES))
    head.fault, sent = fault, len(head.sent)
    assert not n.aim(25, 8).ok and list(n.locked) == [axis] and says in n.locked[axis]
    there, back, *then = head.sent[sent:]
    assert there[3] == back[3] == (2, 1) and back[:2] == pytest.approx((0, -16), abs=0.1)
    assert all(len(s[3]) == 1 for s in then)


def test_when_his_camera_never_says_yes_to_that_he_does_without():
    """It would only cost him time: there, back, and then one after the other after all. Ten minutes later he tries again."""
    n, both = been_awake(head := Head(gain=neck.GOES)), []
    n._there = lambda *_: None
    for wait in (0, 0, 0, 0, neck.DOUBTS_S, 0):
        head.t += wait
        sent, to = len(head.sent), (25, 8) if n.command["pan"] < 20 else (0, -16)
        assert n.aim(*to).ok
        both.append(sum(len(s[3]) == 2 for s in head.sent[sent:]))
    assert both == [2, 2, 0, 0, 2, 0]


@pytest.mark.parametrize("to, been", [((30, 0), 20), ((75, 20), 80)])
def test_where_he_has_not_looked_yet_he_looks_one_after_the_other(to, been):
    """So far it has never gone, or he would not know the place."""
    n = been_awake(head := Head(gain=neck.GOES))
    n.clear["pan"] = -been, been
    for turns in ({1}, {2}):
        sent = len(head.sent)
        assert n.aim(*to).ok and {len(s[3]) for s in head.sent[sent:]} == turns
        assert n.aim(0, -16).ok and len(head.sent[-1][3]) == 2


def test_stopped_on_the_way_there_he_does_not_go_back():
    n = been_awake(head := Head(gain=neck.GOES))
    sent = len(head.sent)
    got = n.aim(25, 8, cancelled=lambda: len(head.sent) > sent)
    assert got.why == neck.STOPPED and len(head.sent) == sent + 1 and not n.locked
    assert (got.pan, got.tilt) == pytest.approx((0.9 * 25, 0.9 * 8), abs=0.1)


def test_the_estimate_follows_the_camera_not_the_command():
    head = Head(gain=0.8)
    n = make(head)
    got = n.aim(16, 0)
    assert got.ok and got.seen and got.steps[0]["got"] == pytest.approx(12.8, abs=0.5)
    assert got.pan == pytest.approx(head.pan, abs=0.5)
    assert n.aim(0, 0).ok and n.angle["pan"] == 0


@pytest.mark.parametrize("gain,sees,end,goes", [(1.3, 1, 90, 60), (1, 1.3, 90, 60), (0.8, 1, 90, 60), (1, 1.3, 55, 52),
                                                (1.3, 1, 45, 33), (1.3, 1, 30, 18)])
def test_he_needs_no_exact_servo_nor_camera_to_find_the_end(gain, sees, end, goes):
    """The camera saw his real head turn by 1.3 degrees for each one that the servo was told (2026-12-28)."""
    head = Head(gain=gain, sees=sees, end=end)
    n = make(head)
    n.range["pan"] = (-60, 60)
    for k, to in enumerate((-60, 0, -60, 0, -20, 0)):
        sent = len(head.sent)
        got = n.aim(to, 0)
        assert got.ok == (k > 0 or goes == 60) and not n.locked and head.pushes() == 0
        if k:  # and now he goes there in one turn
            assert [s[0] for s in head.sent[sent:]] == pytest.approx([max(to, -goes)], abs=0.5)
    assert n.range["pan"] == pytest.approx((-goes, 60), abs=0.5)


@pytest.mark.parametrize("play", [0.0, 1.0, 2.0])
def test_a_neck_like_his_own_is_not_taken_for_one_with_something_in_its_way(play):
    """Measured on him on 2026-12-28: it goes 0.89 of what it is told, and turning back the gears swallow up to 2 degrees. As
    he believed until then, a small step back in which the head follows only half as far would have been the end of his neck."""
    head = Head(gain=0.89, play=play)
    n = make(head)
    n.range["pan"] = (-60, 60)
    for k, to in enumerate((16, -16, 0, 60, 0, -60, 0, 60, -16, -60, 0)):
        sent = len(head.sent)
        assert n.aim(to, 0).ok and not n.locked, to
        assert len(head.sent) - sent == (2 if k in (3, 5) else 1), to  # twice: so far for the first time
    assert n.range["pan"] == (-60, 60) and n.clear["pan"] == (-60, 60)


@pytest.mark.parametrize("play", [0.0, 2.0])
@pytest.mark.parametrize("end", [30.0, 50.0])
def test_and_where_something_is_in_its_way_he_notices(play, end):
    head = Head(gain=0.89, play=play, end=end)
    n = make(head)
    n.range["pan"] = (-60, 60)
    got = n.aim(-60, 0)
    assert not got.ok and "something is in its way" in got.why and not n.locked and head.pushes() == 0
    assert end - 6 < -n.range["pan"][0] < end + 4
    assert n.aim(0, 0).ok and n.aim(-60, 0).ok and head.pushes() == 0


def test_where_he_has_been_once_he_goes_at_once_also_after_a_restart(tmp_path):
    head = Head(gain=0.89, play=1.0)
    for told in (2, 1):
        n = make(head, tmp_path)
        n.range["pan"] = (-60, 60)
        sent = len(head.sent)
        assert n.aim(50, 0).ok and len(head.sent) - sent == told
        assert n.aim(0, 0).ok
    assert n.clear["pan"] == (-20, 50)
    n.lock("pan", "stuck")
    assert n.free().ok and n.clear["pan"] == (-20, 20)  # whatever it was, he tries it again


@pytest.mark.parametrize("sees", [1.0, 1.3])
def test_a_head_that_runs_away_on_the_way_back_from_far_is_noticed(tmp_path, sees):
    """On 2026-12-09 the servo ran to its end on any pulse. So far apart the camera can't compare the pictures any more."""
    head = Head(sees=sees)
    n = make(head, tmp_path)
    n.range["pan"] = (-60, 60)
    assert n.aim(-60, 0).ok and n.aim(0, 0).ok and n.aim(-60, 0).ok
    send = head.send
    n._send = lambda ms, pulses: (send(ms, pulses), setattr(head, "pan", 90.0))
    assert not n.aim(0, 0).ok and "pan" in n.locked


def test_at_the_end_of_his_neck_he_eases_off(tmp_path):
    """Somebody lets him look 60 degrees aside, and the servo ends at 44. It must not push on there: it broke like that once."""
    head = Head(end=44.0)
    n = make(head, tmp_path)
    n.range["pan"] = (-60, 60)
    got = n.aim(-60, 0)
    assert not got.ok and got.seen and "no further than 40 degrees to the right" in got.why and not n.locked
    assert head.told["pan"] == head.pan == pytest.approx(-40, abs=1.5) and len(head.sent) == 3
    assert n.state()["range_deg"]["pan"] == [round(got.pan), 60]
    assert n.aim(0, 0).ok
    sent = len(head.sent)
    assert n.aim(-60, 0).ok and min(s[0] for s in head.sent[sent:]) > -44  # now he knows it
    n._limit()  # somebody sets another limit
    assert n.range == neck.RANGE


@pytest.mark.first
def test_a_servo_that_stays_at_its_end_is_locked(tmp_path):
    head = Head()
    n = make(head, tmp_path)
    n.range["pan"] = (-60, 60)
    assert n.aim(-50, 0).ok
    send, head.end = head.send, 0.0
    n._send = lambda ms, pulses: (send(ms, pulses), setattr(head, "pan", -50.0))
    got = n.aim(0, 0)
    assert not got.ok and "stuck" in got.why and "pan" in n.locked and head.told["pan"] == pytest.approx(-50, abs=0.5)


@pytest.mark.parametrize("pictures", [1, 2])
def test_a_mistaken_camera_is_not_the_end_of_his_neck(pictures, tmp_path):
    """One such picture he does not believe. After two of them he goes back to where his head seems to be, and sees there that
    nothing was in its way."""
    for wrong in (-24.0, -1.0):
        head = Head()
        n = make(head, tmp_path)
        n.range["pan"], between, told = (-60, 60), n._between, []

        def mistaken(a, b, axis="", step=0.0, **how):
            told.append(step)
            is_wrong = step == -40 and told.count(-40) <= pictures
            return ("", {"pan": wrong, "tilt": 0.0}) if is_wrong else between(a, b, axis, step, **how)

        n._between = mistaken
        n.holds["pan"] = True
        got = n.aim(-40, 0)
        assert got.ok and got.seen and not n.locked and n.range["pan"] == (-60, 60)
        assert got.pan == pytest.approx(head.pan, abs=1) and -40.1 < head.pan < neck.SPARE_DEG - 39.9


@pytest.mark.first
def test_a_runaway_is_locked_and_the_lock_survives_a_restart(tmp_path):
    head = Head("runaway")
    n = make(head, tmp_path)
    got = n.aim(20, 0)
    assert not got.ok and "ran away" in got.why and head.sent[-1][0] < 6 and n.state()["stuck"] == "pan"
    sent = len(head.sent)
    again = make(head, tmp_path)
    got = again.aim(20, -8)
    assert "locked" in got.why and got.turn_body_deg == pytest.approx(20)
    assert all(neck.CHANNEL["pan"] not in s[3] for s in head.sent[sent:])
    assert got.tilt == pytest.approx(-8, abs=1.2)  # tilt still works


def test_only_his_human_frees_a_neck_that_did_not_follow(tmp_path):
    """Told that it is free he tries it in small steps. What still does not follow is locked again, and while he sees nothing
    he leaves it as it is."""
    head = Head(end=0.0)  # its pan servo holds fast
    n = make(head, tmp_path)
    assert "stuck" in n.aim(12, 0).why and "stuck" in n.free().why and "pan" in n.locked
    head.end, head.world = 90.0, np.zeros_like(ROOM)  # nothing is caught any more, but it is dark
    sent = len(head.sent)
    got = n.free()
    assert not got.ok and got.why == neck.TOO_LITTLE and "pan" in make(head, tmp_path).locked and len(head.sent) == sent
    head.world = ROOM
    got = n.free()
    assert got.ok and got.seen and max(abs(s[0]) for s in head.sent[sent:]) == pytest.approx(neck.STEP_DEG, abs=0.1)
    assert not make(head, tmp_path).locked and n.aim(12, 0).ok


def test_someone_stepping_in_front_is_not_a_runaway(tmp_path):
    head, other = Head(), room(9)
    n = make(head, tmp_path)
    real, seen = head.eye, []

    def eye():
        seen.append(head.t)
        return SimpleNamespace(bgr=view(0, 0, other), mono=head.t) if 4 <= len(seen) <= 6 else real()

    n._eye = eye
    got = n.aim(16, 0)
    assert got.ok and not n.locked and head.pan == pytest.approx(16, abs=1.3)


@pytest.mark.parametrize("light", [0.1, 0.03])
def test_in_the_dark_he_sees_from_the_whole_picture_what_his_head_does(light):
    """There hardly a point stands out of the grain, and the grain itself never moves."""
    head = dim(Head(), light)
    n = make(head)
    assert light > 0.05 or neck.turned(head.eye().bgr, head.eye().bgr, LENS) is None
    got = n.aim(8, -18)
    assert got.ok and got.seen and (got.pan, got.tilt) == pytest.approx((head.pan, head.tilt), abs=1.0)
    assert (head.pan, head.tilt) == pytest.approx((8, -18), abs=1.5)
    assert "stuck" in make(dim(Head(end=0.0), light)).aim(8, 0).why  # and what holds fast he still notices


@pytest.mark.parametrize("fault", [None, "stuck", "runaway"])
@pytest.mark.parametrize("world", [room(3, 0), room(3, 40)])
def test_where_he_sees_too_little_he_locks_nothing(world, fault):
    """A plain wall, or a room that is as good as dark: what stays the same there is the grain and the rim of the lens. Up and
    down it goes all the same, also to see whether there is more to see further up, and he does not say that he has seen it."""
    head = dim(Head(fault, world=world), 0.5 if world.min() == world.max() else 0.02)
    n = make(head)
    for pan, why in ((0, ""), (15, neck.TOO_LITTLE), (-15, neck.TOO_LITTLE)):
        got = n.aim(pan, -30)
        assert got.ok != bool(why) and got.why == why and not got.seen and len(got.steps) <= (2 if why else 1)
        assert got.tilt == pytest.approx(-27, abs=1) and head.tilt == pytest.approx(-30, abs=1)
    assert not n.locked and all(neck.CHANNEL["pan"] not in s[3] for s in head.sent)


def carpet(*things):
    """A room with a plain carpet, and things on it that differ, so many degrees to his left."""
    img = ROOM.copy()
    img[980:] = 110
    for deg in things:
        cv2.rectangle(img, (1770 - 10 * deg, 1180 + deg), (1830 - 9 * deg, 1290 + deg), 40 + 3 * deg, -1)
    return cv2.GaussianBlur(img, (3, 3), 0)


def been_there(head):
    """A neck that has turned so far to both sides before."""
    n = make(head)
    n.clear["pan"] = neck.RANGE["pan"]
    return n


@pytest.mark.parametrize("things, up", [((), [0, 0]), ((0,), [0]), ((0, 50), []), ((50,), [])])
def test_over_a_plain_carpet_his_head_turns_aside_where_he_sees_the_room(things, up):
    """Before something in his way he looks at the floor on both sides of it. There was too little on it to watch his neck by, so
    his head stayed turned to the side, and he walked on like that (31 December)."""
    n = been_there(dim(head := Head(gain=neck.GOES, world=carpet(*things)), 0.8))
    assert n.aim(0, -32).ok
    sent = len(head.sent)
    for pan in (55, -65):
        got = n.aim(pan, -32)
        assert got.ok and got.pan == pytest.approx(head.pan, abs=3)
        assert abs(head.told["pan"] - pan) <= neck.SPARE_DEG + 0.1 and head.told["tilt"] == pytest.approx(-32, abs=0.1)
    assert [round(s[1]) for s in head.sent[sent:] if s[3] == (1,) and s[1] > -30] == up
    assert n.aim(0, -32).ok and head.pan == pytest.approx(0, abs=1) and not n.locked


def test_and_there_he_notices_when_it_is_stuck():
    n = been_there(dim(head := Head("stuck", world=carpet()), 0.8))
    assert n.aim(0, -32).ok
    assert not n.aim(40, -32).ok and "stuck" in n.locked["pan"] and head.tilt == pytest.approx(-32, abs=1)


@pytest.mark.parametrize("to", [-16, 0, 25])
@pytest.mark.parametrize("hangs", [True, False])
def test_over_a_plain_carpet_he_does_not_believe_a_servo_that_hangs(hangs, to):
    """It always sees the same of the carpet, so it did not go up. That may be dirt on the lens, too: he locks nothing."""
    world = carpet()
    world[980:] = (110 + 3 * (CARPETED[980:] - 120.0) / 30).round()
    n = make(dim(head := Head(world=world), 0.8))
    assert n.aim(0, -51).ok and neck.plain(head.eye().bgr)
    head.fault = "hangs" if hangs else None
    got = n.aim(0, to)
    assert not n.locked and got.ok != hangs and got.why == (neck.UNSURE if hangs else "")
    assert got.tilt == pytest.approx(head.tilt, abs=6) and head.told["tilt"] == pytest.approx(-51 if hangs else to, abs=5)


@pytest.mark.parametrize("flies", [False, True])
def test_a_ball_on_a_plain_carpet_is_no_broken_servo(flies, tmp_path, monkeypatch):
    """2027-01-01: he saw carpet and the end of a wall, looked further down, and there lay a ball. The two pictures were as
    different as can be, and he locked his neck. But if it had gone as it was told, only carpet was in both of them."""
    world = carpet()
    cv2.ellipse(world, (1800, 1580), (130, 60), 0, 0, 360, 50, -1)
    n = been_there(dim(head := Head(gain=neck.GOES, world=world), 0.8))
    send, measure = n._send, n._measure

    def sends(ms, pulses):
        send(ms, pulses)
        head.tilt = 20.0 if flies and head.told["tilt"] < -40 else head.tilt

    monkeypatch.setattr(n, "_send", sends)
    monkeypatch.setattr(n, "_measure", lambda before, after, axis, step, **how: (
        ("lost", None) if step < -10 and head.told["tilt"] < -40 else measure(before, after, axis, step, **how)))
    assert n.aim(0, -32).ok
    assert n.aim(0, -55).ok != flies and ("tilt" in n.locked) == flies


def wall(*hangs):
    """A plain wall, its skirting board and the floor all around him, and dark pictures on it, so many degrees to his left."""
    img = np.full((1800, 3600), 150, np.uint8)
    img[1010:1040], img[1040:] = 190, 70
    for deg in hangs:
        img[640:820, 1800 - 10 * deg - 50:1800 - 10 * deg + 50] = 60
    return cv2.GaussianBlur(img, (3, 3), 0)


@pytest.mark.parametrize("hangs", [(0, 200), (-20, 60, 140), (10, 45, -50, 170)])
@pytest.mark.parametrize("ways", [(6, 60, 0, -60, 0), (-5, -60, 60, 5, 0)])
def test_before_a_plain_wall_he_knows_what_his_head_does(hangs, ways, tmp_path):
    n = make(dim(head := Head(gain=neck.GOES, world=wall(*hangs)), 0.8), tmp_path)
    for pan in ways:
        look = n.aim(pan, 0)
        assert not n.locked and (abs(look.pan - head.pan) < 3 or not look.ok), (pan, look, head.pan)


@pytest.mark.parametrize("hangs", [None, "pan"])
def test_two_views_that_look_alike_are_no_stuck_servo(hangs, tmp_path):
    """2027-01-01: in an almost empty room he looked from one corner to the other. They look alike, and he locked his neck. What
    he sees on the way tells: a head that hangs sees the same all the while."""
    n = make(head := Turns(hangs=hangs, world=np.tile(ROOM[:, :1200], 3)), tmp_path, body=head.torso, past=head.past)
    n.range["pan"] = (-80, 80)
    assert n.aim(66, 0).ok
    head.began, head.by = head.t, 0  # his feet stand still, and from now on it hangs
    look = n.aim(66 - 120 / neck.GOES, 0)
    assert look.ok == (not hangs) and ("pan" in n.locked) == bool(hangs)
    assert look.pan == pytest.approx(head.at("pan", head.t), abs=1)


@pytest.mark.parametrize("step", [23, -23, 30, -13])
def test_a_carpet_looks_different_after_one_degree(step, monkeypatch):
    wool = cv2.GaussianBlur(np.random.default_rng(3).normal(0, 1, (1800, 3600)), (0, 0), 5)
    world = np.clip(120 + 25 * wool / wool.std(), 0, 255).astype(np.uint8)
    for lost in "turned", "matched":  # and no single point finds itself again
        monkeypatch.setattr(neck, lost, lambda *a: None)
    n, went = make(Head()), neck.GOES * step
    a, b = (neck.Glance(view(0, tilt, world), None) for tilt in (-went, 0))
    why, got = n._between(a, b, "tilt", step, {"pan": 0.0, "tilt": -went})
    assert not why and got["tilt"] == pytest.approx(went, abs=0.5)


def test_a_few_points_that_look_like_others_are_no_stuck_servo(tmp_path, monkeypatch):
    n, turned = make(Head(gain=neck.GOES), tmp_path), neck.turned
    hangs = neck.Turn(neck.axes(0, 0).T @ neck.axes(-1.4, 0), 16, 0.1)  # so they say whenever he turns
    monkeypatch.setattr(neck, "turned", lambda a, b, lens, spots=None, still=(None, None): (
        turned(a, b, lens, spots, still) if spots or np.array_equal(a, b) else hangs))
    look = n.aim(-9, 0)
    assert look.ok and not n.locked and look.pan == pytest.approx(-9 * neck.GOES, abs=0.5)


def test_being_carried_somewhere_else_is_not_a_runaway(tmp_path):
    head = Head()
    n = make(head, tmp_path)
    send = head.send

    def sending(ms, pulses):
        send(ms, pulses)
        if len(head.sent) == 1:  # in the middle of a step somebody puts him down in another room
            head.world = room(9)

    n._send = sending
    got = n.aim(16, 0)
    assert got.ok and not n.locked and head.pan == pytest.approx(16, abs=1.3)
    assert got.pan == pytest.approx(head.pan, abs=1)
    assert [s["note"] for s in got.steps if "note" in s] == ["moved"]


def test_a_head_that_rests_turns_at_once(tmp_path):
    """That his view holds still the last pictures say. Those from before the last turn was over say nothing about it."""
    def remembers(head):
        """What the camera of this head has seen in the last second."""
        seen, look, sleep = [], head.eye, head.sleep

        def step(s):
            while s > 1e-9:
                sleep(min(s, 0.03))
                s -= 0.03
                seen.append(look())
        head.sleep = step
        step(0.3)
        return lambda t: [SimpleNamespace(gray=neck._gray(p.bgr), mono=p.mono) for p in seen if p.mono >= max(t, head.t - 1.1)]

    def turns(head, **kw):
        """When each turn of a look began, and how long the one before it had been over."""
        n, sent, began = make(head, **kw), [], head.t
        send = n._send
        n._send = lambda ms, pulses: (sent.append((head.t, ms / 1000)), send(ms, pulses))
        assert n.aim(20, -20).ok
        return [t - over for (t, _), over in zip(sent, [began, *(t + s for t, s in sent)], strict=False)]

    head = Head()
    assert turns(head, past=remembers(head)) == pytest.approx([0, neck.SETTLE_S + neck.STILL_S], abs=0.04)
    assert turns(Head()) == pytest.approx([neck.STILL_S, neck.SETTLE_S + neck.STILL_S], abs=0.04)
    pushed = Head()  # somebody has just turned him: from the pictures alone he sees that, and waits until it is over
    past = remembers(pushed)
    pushed.body = 10
    assert turns(pushed, past=past)[0] == pytest.approx(neck.STILL_S, abs=0.04)


def test_he_keeps_his_head_still_while_the_view_does_not(tmp_path):
    head, rooms = Head(), [room(k) for k in range(20, 24)]
    n = make(head, tmp_path)
    n._eye = lambda: SimpleNamespace(bgr=view(head.pan, head.tilt, rooms[int(head.t * 10) % 4]), mono=head.t)
    got = n.aim(16, 0)
    assert not got.ok and got.why == neck.RESTLESS and not n.locked and got.turn_body_deg == pytest.approx(16)
    assert not head.sent


def test_a_head_that_shot_off_and_stays_there_is_locked(tmp_path):
    head = Head("runaway")
    n = make(head, tmp_path)
    send = head.send

    def sending(ms, pulses):
        send(ms, pulses)
        head.fault = "gone" if head.pan == 70 else head.fault

    n._send = sending
    got = n.aim(20, 0)
    assert not got.ok and "ran away" in got.why and n.locked
    assert [s["note"] for s in got.steps if "note" in s] == ["runaway"]
    assert max(abs(s[0]) for s in head.sent[1:]) <= neck.PROBE_DEG + 0.1


def test_a_head_that_hung_down_without_power_is_not_a_runaway(tmp_path):
    head = Head()
    head.tilt = -9.0  # the servo gets its first pulse with the first look
    n = make(head, tmp_path)
    got = n.aim(0, 4)
    assert got.ok and not n.locked and got.tilt == pytest.approx(4, abs=0.5) and head.tilt == pytest.approx(4, abs=0.5)
    low = Head()
    low.tilt = -30.0  # there it is where it is told to go: no servo that is stuck
    n = make(low, tmp_path)
    assert n.aim(0, -32).ok and not n.locked and low.tilt == pytest.approx(-32, abs=0.5)


def test_a_push_during_a_nod_does_not_count_as_the_neck():
    head = Head()
    n = make(head)
    n.aim(0, -10)
    sleep = head.sleep
    n._sleep = lambda s: (sleep(s), setattr(head, "body", head.body + 8 * s))  # pushed round, and he has no IMU here
    assert n.swing("tilt").ok and n.angle["pan"] == pytest.approx(0, abs=0.5)


def test_a_stuck_servo_is_not_pushed_harder(narrow):
    head = Head("stuck")
    got = make(head).aim(30, 0)
    assert not got.ok and "stuck" in got.why
    assert [s[0] for s in head.sent] == pytest.approx([20, 0, 20, 0], abs=0.1)  # the first may have been limp till then


def test_a_small_step_back_that_gets_lost_in_the_gears_is_no_broken_servo(tmp_path):
    head = Head(play=2.0)
    n = make(head, tmp_path)
    assert n.aim(0, -20).ok
    got = n.aim(0, n.angle["tilt"] + 1.8)  # so it was on 2026-12-24 at the end of a look, and he locked his neck
    assert got.ok and got.seen and got.tilt == pytest.approx(head.tilt, abs=0.5) and not n.locked
    assert n.aim(0, 0).ok and head.tilt == pytest.approx(0, abs=1.3)


@pytest.mark.parametrize("body", [-120, -60, 0, 60, 120])
def test_from_a_face_to_the_floor_and_back_he_knows_how_he_holds_his_head(body):
    """By that he reckons where he stands on the carpet, and two degrees are 10 cm of it."""
    head = Head(play=1.0)
    head.body = body
    n = make(head)
    for tilt in (30, 30, -16, 30, -16, 0, 30, -16):
        assert n.aim(0, tilt).ok and n.angle["tilt"] == pytest.approx(head.tilt, abs=0.6)  # half the play, and a little


def test_down_to_the_floor_and_up_again_he_looks_without_a_rest():
    head = Head()
    n = make(head)
    for tilt in (-35, 0):
        began = head.t
        got = n.aim(0, tilt)
        assert got.ok and got.seen and head.tilt == pytest.approx(tilt, abs=1.2) and head.t - began < 3.5


def test_in_the_middle_of_a_walk_it_goes_down_unwatched_and_the_next_look_shows_whether_it_did():
    head = Head()
    n, eye = make(head), head.eye
    assert n.aim(17, 5).ok
    head.eye, sent, began = lambda: pytest.fail("all that he sees sways"), len(head.sent), head.t
    n._eye = head.eye
    got = n.dip(-32)
    assert got.ok and not got.seen and not n.moving and head.t - began < 1
    assert [(s[1], s[3]) for s in head.sent[sent:]] == [(pytest.approx(-32, abs=0.1), (1,))]
    assert head.pan == pytest.approx(17, abs=0.1)
    assert n.dip(-32).ok and len(head.sent) == sent + 1  # it is there already
    assert n.dip(20).why == neck.RESTLESS and len(head.sent) == sent + 1  # so far up it has never been
    n._eye = eye
    got = n.aim(17, 5)
    assert got.ok and got.seen and head.tilt == pytest.approx(5, abs=1.2)
    n.dip(-32)
    head.tilt, n._send = 5.0, lambda ms, pulses: None  # that time it had not moved, and does not now
    assert not n.aim(17, 5).ok and "stuck" in n.locked["tilt"]
    assert "stuck" in n.dip(-32).why


def test_the_head_rests_after_travelling_one_way():
    head = Head()
    n = make(head)
    n.aim(-17, 0)
    assert n.aim(20, 0).ok
    moving = len(head.sent) * (neck.STEP_MS / 1000 + neck.SETTLE_S)
    assert head.t >= moving + neck.REST_S - 0.5
    assert n.rest() is None
    head.t += neck.FAR_HOLD_S + 1
    assert abs(n.rest().pan) < 1.2


def test_and_for_up_and_down_it_need_not_rest():
    n = been_there(head := Head(gain=neck.GOES))
    assert n.aim(0, -32).ok
    began = head.t
    assert n.aim(60, -32).ok and head.t - began < 60 * neck.MS_PER_DEG / 1000 + 0.6
    began = head.t
    assert n.aim(60, 0).ok and n.aim(0, 0).ok and head.t - began > neck.REST_S + 60 * neck.MS_PER_DEG / 1000 - 0.05


def test_asked_to_look_there_he_looks_longer_than_at_a_glance():
    """And then his neck goes back only as far as it may stay for as long as somebody likes."""
    head = Head()
    n = make(head)
    assert n.aim(30, 0, stays=True).ok
    head.t += neck.FAR_HOLD_S + 1
    assert n.rest() is None
    head.t += neck.ASKED_HOLD_S / 2
    n.aim(30, 5, stays=True)  # "keep looking left"
    head.t += neck.ASKED_HOLD_S - 5
    assert n.rest() is None
    head.t += 10
    assert abs(n.rest().pan - neck.EASY_DEG) < 1.2
    head.t += 1000
    assert n.rest() is None
    n.aim(-30, 0, stays=True)
    assert n.aim(16, 0).ok  # a glance at somebody else
    head.t += neck.FAR_HOLD_S + 1
    assert abs(n.rest().pan) < 1.2


@pytest.mark.parametrize("gain, sees", [(1.1, 1.0), (1.0, 1.1), (0.9, 1.0), (0.8, 1.0)])
def test_every_look_goes_by_what_the_servo_was_told(gain, sees):
    """Where the camera has seen more than that, he left out the next look: he seemed to be there already."""
    head = Head(gain=gain, sees=sees)
    n = make(head)
    n.range["pan"] = (-60, 60)
    for to in (-15, -20, -60, -14, 0, 30, 40, -14, -60, 0, -14):  # the first time so far out he stays a little short
        assert n.aim(to, 0).ok and abs(head.told["pan"] - to) <= neck.SPARE_DEG + 0.1, to
    head.t += neck.FAR_HOLD_S + 1
    assert n.rest() and abs(head.told["pan"]) < 0.1


def test_a_glance_to_the_other_side_counts_anew():
    """Looking around he glances left and then right: his neck has not been on one side all the while."""
    head = Head()
    n = make(head)
    n.aim(16, 0)
    head.t += neck.FAR_HOLD_S - 2
    n.aim(-16, 0)
    head.t += neck.FAR_HOLD_S - 2
    assert n.rest() is None
    head.t += 3
    assert abs(n.rest().pan) < 1.2


def test_plain_view_means_no_pan():
    head = Head(world=np.full_like(ROOM, 100))
    got = make(head).aim(30, 0)
    assert not got.ok and not got.seen and got.why == neck.TOO_LITTLE
    assert not head.sent


@pytest.mark.first
def test_stop_ends_a_look():
    head = Head()
    n = make(head)
    assert n.aim(30, 0, cancelled=lambda: True).why == "stopped" and not head.sent
    assert n.aim(30, 5, cancelled=lambda: bool(head.sent)).why == "stopped" and len(head.sent) == 1


def test_lost_camera_after_turn_stops_without_retry_or_lock():
    head = Head()
    n = make(head)
    n._eye = lambda: None if head.sent else head.eye()
    got = n.aim(15, 0)
    assert not got.ok and not got.seen and got.why == neck.UNSURE
    assert len(head.sent) == 1 and not n.locked


def test_range_is_kept(narrow):
    head = Head()
    got = make(head).aim(80, 60)
    assert got.pan <= neck.RANGE["pan"][1] + 1.2 and got.tilt <= neck.RANGE["tilt"][1] + 1.2
    assert got.turn_body_deg == pytest.approx(80 - got.pan)


def test_he_finds_out_how_far_his_head_goes(tmp_path, narrow):
    """Mark, 2026-12-23: it goes further than 20 degrees, he may try, but not too far."""
    head = Head(end=31.0)
    n = make(head, tmp_path)
    got = n.reach(1)
    assert got.ok and got.pan == pytest.approx(27, abs=1.2) and n.state()["range_deg"]["pan"] == [-20, round(got.pan)]
    told = [s[0] for s in head.sent]
    assert max(told) < 31 + neck.TRY_DEG + 0.5 and sum(t > 31 for t in told) == 1  # leans on the end once, and not hard
    assert head.pan == pytest.approx(0, abs=1.2)
    again = make(head, tmp_path)  # after a restart, and in any other program
    assert again.range["pan"] == neck.limits(tmp_path / "neck.json")["pan"] == n.range["pan"]
    look = again.aim(35, 0)
    assert look.ok and head.pan == pytest.approx(27, abs=1.2) and look.turn_body_deg == pytest.approx(8, abs=1.5)
    assert again.aim(-35, 0).ok and head.pan == pytest.approx(-20, abs=1.2)


def test_he_does_not_try_further_than_he_should(tmp_path, narrow):
    head = Head()
    n = make(head, tmp_path)
    assert n.reach(-1).ok and n.range["pan"][0] == pytest.approx(-38, abs=2.5) and n.range["pan"][1] == 20
    assert min(s[0] for s in head.sent) > -neck.FURTHEST_DEG - 1


@pytest.mark.parametrize("trouble", ["stop", "dark", "dark before", "pushed"])
def test_what_he_did_not_see_he_does_not_know(tmp_path, trouble):
    head = Head()
    n = make(head, tmp_path)
    eye = head.eye
    if trouble.startswith("dark"):
        still_light = 19 if "before" in trouble else 25
        n._eye = lambda: eye() if head.pan < still_light else SimpleNamespace(bgr=np.zeros((H, W), np.uint8), mono=head.t)
    elif trouble == "pushed":
        n._eye = lambda: SimpleNamespace(bgr=view(head.pan + 200 * head.t, 0), mono=head.t) if head.pan > 25 else eye()
    got = n.reach(1, cancelled=lambda: trouble == "stop" and head.pan > 25)
    assert not got.ok and n.range == neck.RANGE and neck.limits(tmp_path / "neck.json") == neck.RANGE
    assert max(s[0] for s in head.sent) < (20.1 if "before" in trouble else 31)


def test_a_dead_pan_servo_never_gets_a_pulse():
    head = Head()
    n = make(head, pan=False)
    got = n.aim(20, -8)
    assert got.tilt == pytest.approx(-8, abs=1.2) and got.turn_body_deg == pytest.approx(20) and "pan" in got.why
    assert not n.swing("pan").ok and all(neck.CHANNEL["pan"] not in s[3] for s in head.sent)
    assert n.state()["stuck"] is None and "pan" in n.state()["locked"]  # known, so nothing to warn about


def test_a_nod_is_small_and_ends_where_it_began():
    head = Head()
    n = make(head)
    n.aim(0, -10)
    first = len(head.sent)
    assert n.swing("tilt", times=2).ok and head.tilt == pytest.approx(-10, abs=1.2)
    assert max(abs(s[1] + 10) for s in head.sent[first:]) <= 10


def test_a_nod_that_cuts_off_another_ends_where_that_one_began():
    head = Head()
    n = make(head)
    n.aim(8, -10)
    there, real = (head.pan, head.tilt), head.send
    for cut_off in "tilt", "pan":
        def once(ms, pulses, count=len(head.sent)):
            if len(head.sent) > count:
                raise ValueError("a newer head command")
            real(ms, pulses)

        n._send = once
        with pytest.raises(ValueError):
            n.swing(cut_off)
        assert abs(getattr(head, cut_off) - there[cut_off == "tilt"]) > 5
        n._send = real
    assert n.swing("tilt").ok and (head.pan, head.tilt) == pytest.approx(there, abs=0.3)
    assert (n.angle["pan"], n.angle["tilt"]) == pytest.approx(there, abs=1.2) and not n.about


def test_a_turning_body_is_not_the_neck():
    head = Head()
    imu = lambda t: neck.attitude((-1, 0, 0), head.body)  # noqa: E731
    n = make(head, body=imu)
    sleep = head.sleep

    def swaying(s):
        sleep(s)
        head.body += 2.0 * s  # he turns left slowly while the head looks right

    n._sleep = swaying
    got = n.aim(-12, 0)
    assert got.ok and not n.locked and head.pan == pytest.approx(-12, abs=1.3)
    assert got.pan == pytest.approx(head.pan, abs=0.6)
    n._sleep = lambda s: (sleep(s), setattr(head, "body", head.body + 60 * s))  # carried around: no verdict, no lock
    assert not n.aim(12, 0).ok and not n.locked


def test_in_a_walk_he_looks_where_he_is_told_to(tmp_path):
    """He compares pictures from moments when he leaned the same way, and has one for that from the last second."""
    head = Walking(gain=0.9)
    n = make(head, tmp_path, body=head.torso, past=head.past)
    n.clear["pan"] = -40.0, 40.0  # so far his head has gone before
    head.t = 2.0
    waits, began, send = {}, 0.0, n._send
    n._send = lambda ms, pulses: (waits.setdefault(began, head.t - began), send(ms, pulses))
    for pan, tilt in ((30, 0), (-15, 0), (-15, -20), (0, 0)):
        began = head.t = head.t + 1.2
        got = n.aim(pan, tilt)
        assert got.ok and got.seen and not n.locked and head.told == pytest.approx({"pan": pan, "tilt": tilt}, abs=0.1)
        assert (got.pan, got.tilt) == pytest.approx((head.pan, 0.9 * head.tilt), abs=0.6)
    assert len(waits) == 4 and max(waits.values()) < 0.3, waits
    assert all(len(s[3]) == 1 for s in head.sent)  # one after the other, that is surer


def test_how_far_it_went_in_a_walk_the_servo_knows_better():
    """Near things pass by, and by those one look in seventy was up to 11 degrees wrong about where he looks."""
    head = Walking(gain=0.9)
    n = make(head, body=head.torso, past=head.past)
    n.clear["pan"], head.t = neck.RANGE["pan"], 2.0
    n._measure = lambda *_: ("", {"pan": -32.0, "tilt": 0.0})
    assert n.aim(-25, 0).pan == pytest.approx(0.9 * -25, abs=0.1)


def test_while_he_waves_he_turns_to_a_face_in_one_turn():
    head = Walking(gain=0.9)
    n = been_awake(head, body=head.torso, past=head.past)
    head.walks, sent = 0.4, len(head.sent)
    for to in ((25, 8), (-5, -16)):
        head.t += 2
        got = n.aim(*to)
        assert got.ok and got.seen and (got.pan, got.tilt) == pytest.approx((head.pan, 0.9 * head.tilt), abs=0.6)
    assert [s[3] for s in head.sent[sent:]] == [(2, 1), (2, 1)]


@pytest.mark.parametrize("fault, says", [("stuck", "stuck"), ("runaway", "ran away")])
def test_in_a_walk_nothing_locks_his_neck_but_the_next_look_does(tmp_path, fault, says):
    head = Walking(fault, gain=0.9)
    n = make(head, tmp_path, body=head.torso, past=head.past)
    head.t = 2.0
    for pan in (30, -20):
        got = n.aim(pan, 0)
        assert not got.ok and got.why in (neck.UNSURE, neck.RESTLESS) and not n.locked
        assert abs(head.told["pan"]) < 10  # and does not push on against what holds it
    head.walks, head.t = 0, head.t + 5  # he stands
    assert not n.aim(30, 0).ok and says in n.locked["pan"]


@pytest.mark.parametrize("late, pan, tilt", [(0.03, 0, 0), (0.05, -40, -30), (0.14, 20, 10)])
def test_in_a_walk_he_finds_out_how_late_his_pictures_come(tmp_path, late, pan, tilt):
    head = Walking()
    head.late, head.pan, head.tilt = late, 0.9 * pan, 0.9 * tilt
    n = make(head, tmp_path, body=head.torso, past=head.past, at=(pan, tilt))
    for _ in range(4):
        head.t += 1
        n.dates()
    assert n.late == pytest.approx(late, abs=0.01) and n.state()["late_s"] == pytest.approx(n.late, abs=0.001)
    assert make(head, tmp_path).late == pytest.approx(n.late, abs=0.001)  # also when he has been switched off


def test_he_compares_no_pictures_for_that_when_it_would_tell_him_nothing(monkeypatch):
    head, seen = Walking(), []
    n = make(head, body=head.torso, past=head.past)
    turned = neck.turned
    monkeypatch.setattr(neck, "turned", lambda *a: (seen.append(head.t), turned(*a))[1])
    head.walks = 0  # he stands
    head.t = 2.0
    n.dates()
    head.walks, n.rests = 1, 2.5  # his head has turned until just now
    n.dates()
    n.rests = 0.0
    n.dates(lambda: True)  # somebody wants him to look somewhere
    assert not seen and n.late == neck.LATE_S
    for _ in range(12):
        head.t += 1
        n.dates()
    assert neck.TIPS <= len(seen) < neck.TIPS + 6 and n.late == pytest.approx(0.05, abs=0.005)  # that is enough
    head.late, head.t = 0.1, head.t + neck.AGAIN_S  # until later: in the evening his camera takes longer for a picture
    for _ in range(8):
        head.t += 1
        n.dates()
    assert n.late == pytest.approx(0.1, abs=0.01)


def test_his_camera_may_come_back_while_he_looks_up(tmp_path):
    """Without a picture from before that he can't tell how far his head went, but he has asked for no more than ever."""
    head = Head()
    n = make(head, tmp_path, body=lambda t: np.eye(3))
    n._eye = lambda: head.eye() if head.sent else None
    assert n.aim(0, -10).ok and head.tilt == pytest.approx(-10, abs=1.2) and not n.locked


def aside(head, pan=60, light=1.0):
    """He has looked to the left, and there somebody is."""
    n = been_awake(dim(head, light) if light < 1 else head, body=head.torso, past=head.past)
    n.range["pan"] = (-80, 80)
    assert n.aim(pan, 0).ok
    head.sent.clear()
    head.t += 2  # until somebody has told him that there they are
    return n


@pytest.mark.parametrize("then", [None, -32])
def test_while_his_feet_turn_him_to_somebody_his_eyes_stay_on_them(then):
    """Until 2027 he looked ahead first, and only then his feet began. then: he comes to them, and has to see his way."""
    n = aside(head := Turns(by=50))
    got, beside = head.turns_to(n, 54, then=then)
    assert got.ok and got.seen and not n.locked and not n.moving
    assert np.mean(beside[:-1]) < 6 and max(beside[:-4]) < 12
    pans = [s[0] for s in head.sent]
    assert all(0 <= b <= a + 0.1 for a, b in zip([60, *pans], pans))  # back and back, and never further out than it was
    assert (n.command["pan"], n.command["tilt"]) == pytest.approx((4 / neck.GOES, 0) if then is None else (0, then), abs=1)
    assert (got.pan, got.tilt) == pytest.approx((head.at("pan", head.t), head.at("tilt", head.t)), abs=1)
    assert head.t < head.began + 4.7  # his camera has looked while he came to stand, and this is the last of it


def test_only_so_far_aside_stays_his_head_that_he_can_see_his_way_in_a_walk():
    """His feet have come round as near to them as they can. Sent on from there he looks down while he walks."""
    n = aside(head := Turns(by=42))
    assert head.turns_to(n, 54)[0].ok and neck.EASY_DEG - 1 < n.command["pan"] < neck.EASY_DEG


def test_where_nobody_is_he_looks_ahead_meanwhile():
    n = aside(head := Turns(by=-100), pan=-60)
    got = n.along(None, tilt=0, turns=lambda: head.t < 4)
    assert got.ok and abs(got.pan) < 1 and abs(head.at("pan", head.t)) < 1 and len(head.sent) == 1


@pytest.mark.parametrize("hangs, then", [("pan", None), ("pan", -32), ("tilt", -32)])
def test_a_neck_that_does_not_come_along_is_noticed(hangs, then):
    n = aside(head := Turns(by=50, hangs=hangs))
    got, _ = head.turns_to(n, 54, then=then)
    assert not got.ok and [*n.locked] == [hangs] and "stuck" in n.locked[hangs]
    assert head.turns_to(n, 4)[0].ok == (hangs == "tilt")  # with a locked pan his eyes don't stay on anybody


@pytest.mark.parametrize("hangs", [None, "pan"])
def test_also_when_he_turns_in_two_pieces(hangs):
    """His feet go on at once, before his camera has looked whether his head came along in the first one."""
    n = aside(head := Turns(by=45, hangs=hangs))
    over = lambda: head.t > head.began + 4.1  # noqa: E731
    got, _ = head.turns_to(n, 54, cancelled=over)
    assert got.why == neck.STOPPED and not got.seen and not n.locked
    first, head.by = head.heading, 6  # so little that his head alone would not show it
    head.heading = lambda t: 45 + first(t)
    head.ways["pan"] = head.ways["pan"][-1:]
    got, beside = head.turns_to(n, 9)
    if hangs:
        assert not got.ok and [*n.locked] == ["pan"]
    else:
        assert got.ok and got.seen and got.pan == pytest.approx(3, abs=1) and max(beside) < 8 and not n.locked


def test_a_turn_that_is_broken_off_leaves_his_eyes_on_them():
    n = aside(head := Turns(by=30))
    got, beside = head.turns_to(n, 54, over=None)
    assert got.why == "my turn was broken off" and not got.seen and beside[-1] < 6 and not n.locked


def test_in_the_dark_his_head_keeps_still_while_he_turns():
    n = aside(head := Turns())
    head.world = np.full_like(ROOM, 20)
    got, _ = head.turns_to(n, 54, then=-32)
    assert got.why == neck.TOO_LITTLE and not head.sent and not n.locked
    head.world = ROOM
    n.lock("pan", "stuck")
    assert "pan is locked" in head.turns_to(n, 54)[0].why and not head.sent


def test_when_his_head_had_nothing_to_do_nobody_looks_after_it():
    """They are nearly ahead of him, and he looks down at his way already."""
    n = aside(head := Turns(by=20), pan=0)
    assert n.aim(0, -32).ok
    head.sent.clear()
    got, _ = head.turns_to(n, 20, then=-32)
    assert got.ok and got.seen and not head.sent and head.t < head.began + 4.2


def before_somebody(beside, **how):
    head = Talks(beside, **how)
    n = make(head, past=head.past)
    n.clear = dict(neck.RANGE)
    head.t = 5.0
    return head, n


@pytest.mark.parametrize("beside", [0, 12, -20])
def test_somebody_who_talks_with_their_hands_before_him_is_no_fault_of_his_neck(beside):
    """That locked it in front of every second visitor, or his head went no further than to them (until 2027)."""
    head, n = before_somebody(beside)
    for to in (0, -16), (20, 10), (-30, 0), (0, 0):
        head.t += 2
        got = n.aim(*to)
        assert got.ok and not n.locked and n.range == neck.RANGE
        assert (got.pan, got.tilt) == pytest.approx((head.at("pan", head.t), head.at("tilt", head.t)), abs=1.5)
        assert (n.command["pan"], n.command["tilt"]) == pytest.approx(to, abs=0.1)


@pytest.mark.parametrize("beside", [-27, -50])
def test_with_somebody_before_him_he_takes_no_corner_of_the_room_for_another(beside):
    """2027-01-01: far aside two pictures had so little in common that something else looked more like it. He believed an angle
    nine degrees wrong, and once that his head had gone the other way, and locked it."""
    head, n = before_somebody(beside, world=wall(0, 90, 180, -90))
    for pan in 60, -60, 60:
        head.t += 2
        got = n.aim(pan, 0)
        assert not n.locked and (got.ok or pan < 0)  # so far to the other side nobody can say, before such a wall
        assert got.pan == pytest.approx(head.at("pan", head.t), abs=2) or not got.ok


def test_what_he_took_for_another_corner_he_does_not_ask_in_the_same_way_again(tmp_path, monkeypatch):
    """The answer would be the same, and it would lock his neck. In smaller turns his camera can follow it."""
    n, real = make(head := Head(gain=neck.GOES), tmp_path), neck.Neck._measure
    monkeypatch.setattr(neck.Neck, "_measure", lambda self, a, b, axis, step, every=False: (
        ("", {"pan": -43.5, "tilt": 0.0}) if step > 40 else real(self, a, b, axis, step, every)))
    n.clear = dict(neck.RANGE)
    look = n.aim(60, 0)
    assert look.ok and not n.locked and look.pan == pytest.approx(head.pan, abs=1) and head.pan == pytest.approx(54, abs=1)
    assert [s.get("note") for s in look.steps] == ["leapt", None, None, None]


@pytest.mark.parametrize("hangs, to", [("pan", (20, 0)), ("pan", (-50, 10)), ("tilt", (0, -40))])
def test_a_servo_that_hangs_he_notices_with_somebody_before_him_too(hangs, to):
    head, n = before_somebody(-20, hangs=hangs)
    assert n.aim(0, -16).ok
    head.t += 2
    head.began = head.t
    assert not n.aim(*to).ok and [*n.locked] == [hangs]


def test_what_moves_there_by_itself_he_leaves_out():
    there = view(0, 0)
    they = there.copy()
    they[200:300, 250:400] = they[100:200, 30:180]
    assert neck.holds_still(there, [there]) is None
    still = neck.holds_still(they, [there, they])
    assert not still[26:37, 32:49].any() and still[:20].all() and still[45:].all() and still[:, 60:].all()
    dice = np.random.default_rng(3)
    grainy = [np.clip(there * 0.4 + dice.normal(0, 6, there.shape), 0, 255).astype(np.uint8) for _ in range(4)]
    assert neck.holds_still(grainy[0], grainy[1:]) is None


@pytest.mark.parametrize("then", [None, -32])
def test_his_eyes_stay_on_somebody_who_talks_with_their_hands(then):
    n = aside(head := Talks(50, by=50))
    got, beside = head.turns_to(n, 54, then=then)
    assert got.ok and got.seen and not n.locked and n.range["pan"] == (-80, 80) and np.mean(beside[:-1]) < 6
    assert (got.pan, got.tilt) == pytest.approx((head.at("pan", head.t), head.at("tilt", head.t)), abs=2)


def test_where_his_camera_cannot_say_after_the_turn_he_looks_at_them_all_the_same(monkeypatch):
    n = aside(head := Talks(50, by=50))
    monkeypatch.setattr(n, "_again", lambda *_: None)
    monkeypatch.setattr(n, "aim", lambda *to, **_: neck.Look(why=neck.UNSURE) if n._looks({"pan": 14}) is None else None)
    got, _ = head.turns_to(n, 54)
    assert got.why == neck.UNSURE and n.command["pan"] == pytest.approx(4 / neck.GOES, abs=1)


def test_attitude_follows_the_imu_axes():
    assert neck.attitude((-1, 0, 0)) == pytest.approx(np.eye(3))
    back = neck.attitude((0, 0, -1))  # on the back: forward points up
    assert back[:, 0] == pytest.approx((0, 0, 1))
    left = neck.attitude((-1, 0, 0), 90) @ np.array([1, 0, 0])
    assert left == pytest.approx((0, 1, 0))


def test_own_hand_gives_the_absolute_angle():
    eye = lambda pan, tilt: np.array([0.0, 0.0, 0.05]) + neck.axes(pan, tilt) @ np.array([0, -0.01, 0.03])  # noqa: E731
    hand = np.array([0.2, 0.08, 0.0])
    ray = hand - eye(11, -7)
    spot = neck.axes(11, -7).T @ (ray / np.linalg.norm(ray))
    assert neck.from_hand(spot, hand, eye) == pytest.approx((11, -7), abs=0.1)


def test_the_moving_hand_is_found():
    a, b = view(0, 0), view(0, 0)
    cv2.circle(a, (420, 330), 30, 240, -1)
    cv2.circle(b, (432, 330), 30, 240, -1)
    spot = neck.moving_spot(a, b, LENS)
    want = LENS.rays(np.array([[426.0, 330.0]]))[0]
    assert math.degrees(math.acos(min(1, float(spot @ want)))) < 2
    assert neck.moving_spot(a, a, LENS) is None
