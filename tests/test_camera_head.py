"""Looking and stopping never wait for each other. The board is simulated and the camera is a fake that keeps time."""

import struct
import threading
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from conftest import turned, until
from test_neck import view

from teddypi.core import bus
from teddypi.core.client import BodyClient, BodyError
from teddypi.hal.emulator import Emulator, Puppet
from teddypi.motion.neck import CENTRE_US, GOES, US_PER_DEG
from teddypi.teddyd import camera as camera_module
from teddypi.teddyd import look as look_module
from teddypi.teddyd import server
from teddypi.teddyd.body import Body
from teddypi.teddyd.camera import Camera
from teddypi.teddyd.client import TeddydError
from teddypi.teddyd.head import Head, HeadBusy
from teddypi.teddyd.look import Look


class FakeCamera(Camera):
    """What the head of the simulated board would see of a painted room."""

    def __init__(self, board, fps=30):
        super().__init__(fps=fps)
        self.board, self.held_up = board, 0.0  # held_up: seconds that the next frame comes late
        self.goes = 1.0  # so much of what its servos are told
        self.turned = lambda: 0.0  # so far his body has turned under it

    def _open(self):
        cam, seen = self, {}

        class Capture:
            def read(self):
                late, cam.held_up = cam.held_up, 0.0
                time.sleep(1 / cam.fps + late)
                pan, tilt = (cam.goes * (cam.board.head.get(ch, CENTRE_US[a]) - CENTRE_US[a]) / US_PER_DEG
                             for a, ch in (("pan", 2), ("tilt", 1)))
                if (at := (pan + cam.turned(), tilt)) not in seen:
                    seen[at] = cv2.cvtColor(view(*at), cv2.COLOR_GRAY2BGR)
                return True, seen[at]

            def release(self):
                pass

        return Capture()


@pytest.fixture
def watching(teddy, monkeypatch):
    """The daemon with a camera and a neck that may turn."""
    d = teddy.d
    cam = FakeCamera(teddy.board)
    cam.head_state = d.head.state
    d.camera = d.look.camera = cam
    d.head.neck._eye, d.head.neck._past = cam.newest, cam.since
    d.head.pan_ok = True
    d.head.neck.off.clear()
    cam.start()
    until(lambda: cam.newest() is not None)
    yield teddy
    d.head.close()  # before the camera: his neck waits for its next picture
    cam.stop()


def test_somebody_may_ask_him_how_far_his_head_goes(narrow, watching):
    """The room's end stop is a stop of the simulated servo at 30 degrees. In between somebody says stop."""
    d, body, seen = watching.d, BodyClient(), []
    move = d.body.board.head
    end = CENTRE_US["pan"] + round(30 * US_PER_DEG)
    d.head.board = type("Board", (), {"head": lambda self, ms, pulses: move(ms, {c: min(end, p) for c, p in pulses.items()})})()
    sub = bus.subscribe("looked", on_event=lambda ev: seen.append(ev.data))
    body.explore_neck("left")
    until(lambda: d.head.neck.angle["pan"] > 21, 10)
    d.stop()
    until(lambda: seen, 3)
    assert not seen[0]["ok"] and d.head.state()["range_deg"]["pan"] == [-20, 20]
    body.explore_neck("left")
    until(lambda: len(seen) > 1, 30)
    sub.close()
    assert seen[1]["ok"] and seen[1]["explored"] == "left" and seen[1]["range_deg"]["pan"] == [-20, pytest.approx(26, abs=1)]
    assert body.look(pan=35)["pan"] == pytest.approx(26, abs=1.1)
    with pytest.raises(BodyError, match="left or right"):
        body.explore_neck("up")


def test_each_look_says_which_one_it_was(watching):
    body = BodyClient()
    with bus.subscribe("looked") as heard:
        wishes = [body.look(tilt=-20)["wish"] for _ in range(2)]
        ends = [heard.get(5).data for _ in wishes]
    assert [(e["wish"], e["ok"]) for e in ends] == [(wishes[0], False), (wishes[0] + 1, True)]
    assert watching.d.state()["head"]["wish"] == wishes[1] == wishes[0] + 1


def test_his_human_frees_his_neck_with_a_word(watching):
    d, body = watching.d, BodyClient()
    d.head.neck.lock("tilt", "stuck: asked for -1 degrees twice, the camera saw +0.0")
    with bus.subscribe("looked", "warn") as heard:
        body.look(tilt=-10)
        told = [heard.get(5), heard.get(5)]
        assert ["tilt is locked" in e.data["why"] if e.topic == "looked" else "tell me that it is free" in e.data["text"]
                for e in told] == [True, True]
        assert body.free_neck() == ["tilt"]
        end = heard.get(10).data
    assert end["ok"] and end["freed"] == ["tilt"] and abs(end["tilt"]) < 1.5 and not d.head.state()["locked"]
    assert body.look(tilt=-10)["tilt"] == -10


def test_with_his_head_up_he_looks_down_for_a_moment_to_see_where_he_stands(watching, monkeypatch):
    """Whoever talks to him he looks in the face, and there is no carpet up there. So after a walk his head goes down until
    he knows, and up again. Where he can't see anything, once is enough."""
    monkeypatch.setattr(server, "HEAD_RESTS_S", 0.1)
    d, body, seen = watching.d, BodyClient(), []
    d.camera.goes = GOES  # as his own neck
    time.sleep(1.2)  # until he has forgotten how it looked before that
    until(lambda: not d.places.due)
    monkeypatch.setattr(d.places, "look", lambda picture, up, pan, tilt, *_: seen.append(tilt) or d.places.blind())
    up, down = ({1: round(CENTRE_US["tilt"] + deg * US_PER_DEG)} for deg in (28, server.LOW_DEG))
    body.look(tilt=28)
    until(lambda: d.head.neck.angle["tilt"] > 20 and not d.head.busy, 8)
    body.look(tilt=28)  # the first time that he looked so high he went a little back
    until(lambda: heads(watching)[-1] == up and not d.head.busy, 8)
    before = len(heads(watching))
    watching.c.run("walk_forward", 2)
    assert d.places.due and len(heads(watching)) == before
    until(lambda: len(heads(watching)) == before + 2, 10)
    assert heads(watching)[before:] == [down, up] and seen == [pytest.approx(GOES * server.LOW_DEG, abs=2)] and not d.places.due
    assert d.head.state()["goal_deg"]["tilt"] == 28  # nobody has to know about it

    monkeypatch.setattr(server, "DOWN_S", 0.3)
    monkeypatch.setattr(d.exposure, "add", lambda *_: None)  # too dark
    until(lambda: not d.dips)
    watching.c.run("walk_backward", 2)
    until(lambda: not d.places.due, 10)
    assert heads(watching)[before + 2:] == [down, up] and len(seen) == 1

    watching.c.run("walk_forward", 2)
    until(lambda: heads(watching)[-1] == down, 10)
    body.look(tilt=5)  # somebody wants him to look elsewhere just then
    until(lambda: heads(watching)[-1] == {1: round(CENTRE_US["tilt"] + 5 * US_PER_DEG)} and not d.dips)


@pytest.mark.parametrize("meanwhile", ["nod", "stop"])
def test_a_nod_or_a_stop_while_he_looks_at_the_carpet_does_not_leave_his_head_down(watching, monkeypatch, meanwhile):
    monkeypatch.setattr(server, "HEAD_RESTS_S", 0.1)
    d, body = watching.d, BodyClient()
    until(lambda: not d.places.due)
    monkeypatch.setattr(d.exposure, "add", lambda *_: None)  # too dark, so he looks for long
    up, down = ({1: round(CENTRE_US["tilt"] + deg * US_PER_DEG)} for deg in (20, server.LOW_DEG))
    body.look(tilt=20)
    until(lambda: d.head.neck.angle["tilt"] > 15 and not d.head.busy, 8)
    watching.c.run("walk_forward", 2)
    until(lambda: heads(watching)[-1] == down and d.head.neck.angle["tilt"] < -12, 10)
    if meanwhile == "nod":
        assert body.act("nod", wait=True)["look"]["ok"]
    else:
        body.stop(latch=True)
        time.sleep(0.4)
        assert heads(watching)[-1] == down  # whoever is stopped keeps his head still, too
        body.unlatch()
        until(lambda: heads(watching)[-1] == up, 8)
        body.stop(latch=True)  # and stopped on its way up
        time.sleep(0.2)
        assert down[1] - 20 < heads(watching)[-1][1] < up[1] - 20
        body.unlatch()
    until(lambda: heads(watching)[-1] == up, 8)  # so long the carpet might still show him where he stands


def heads(teddy):
    """Pulses that reached the head servos: {channel: us}."""
    return [v for _, kind, v in list(teddy.board.log) if kind == "head"]


@pytest.mark.parametrize("operation", ["burst", "scan", "snapshot"])
@pytest.mark.parametrize("command", ["head", "stop"])
def test_camera_request_does_not_queue_head_or_stop_on_same_socket(teddy, command, operation):
    d, c = teddy.d, teddy.c
    entered, release = threading.Event(), threading.Event()

    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return {"frames": []}

    setattr(d.look, operation, slow)
    result = []
    thread = threading.Thread(target=lambda: result.append(c.call(operation)))
    thread.start()
    try:
        assert entered.wait(1)
        started = time.monotonic()
        if command == "head":
            assert c.call("head", timeout=0.5, tilt_deg=5)["head_deg"]["tilt"] == 5
        else:
            assert c.call("stop", timeout=0.5, latch=True)["latched"]
        assert time.monotonic() - started < 0.5
        assert not d.state()["busy"] and not d.recent
    finally:
        release.set()
        thread.join(2)
    assert result == [{"frames": []}]


def test_freshness_filter_never_waits_or_returns_old_frame(tmp_path):
    cam = FakeCamera(Emulator(Puppet()))
    cam.start()
    until(lambda: cam.newest() is not None)
    started = time.monotonic()
    assert cam.snapshot(tmp_path / "x.jpg", newer_than=started + 10) is None
    assert time.monotonic() - started < 0.1
    cam.stop()


def test_the_camera_keeps_its_last_pictures_for_the_neck():
    cam = FakeCamera(Emulator(Puppet()))
    cam.start()
    until(lambda: cam.frames > 50)
    now, past = cam.newest(), cam.since(0)
    assert past[0].mono == pytest.approx(now.mono - 1.1, abs=0.15) and 0 <= now.mono - past[-1].mono < 0.15  # they are big
    assert 8 <= len(past) <= 12 and all(0.08 < b.mono - a.mono < 0.2 for a, b in zip(past, past[1:]))
    assert past[0].gray.shape == now.bgr.shape[:2]
    assert [p.mono for p in cam.since(past[3].mono)] == [p.mono for p in past[3:]] and not cam.since(time.monotonic() + 1)
    cam.stop()


@pytest.mark.first
def test_head_obeys_stop_latch(teddy):
    teddy.c.stop(latch=True)
    with pytest.raises(TeddydError, match="stop latch"):
        teddy.c.head(0, 5)
    time.sleep(0.05)
    assert not heads(teddy)
    teddy.c.unlatch()
    assert teddy.c.head(0, 5)["tilt"] == 5
    until(lambda: heads(teddy))


def test_whoever_waits_for_a_look_always_hears_how_it_ended(teddy):
    ends = []
    for k in range(4):  # each overrules the one before, most of them before they began
        teddy.d.head.gesture("nod", done=lambda look, k=k: ends.append((k, look.ok, look.why)))
    until(lambda: len(ends) == 3)
    assert all(not ok and why for _, ok, why in ends) and {k for k, *_ in ends} == {0, 1, 2}
    teddy.c.stop()
    until(lambda: len(ends) == 4)
    assert ends[3][:2] == (3, False)
    waiting = threading.Timer(0.3, teddy.c.stop)
    waiting.start()
    t = time.monotonic()
    job = teddy.c.call("act", move="nod", wait=True)["job"]
    assert job["state"] == "failed" and time.monotonic() - t < 1


def test_told_to_look_down_and_to_nod_he_nods_down_there(watching):
    head, ends = watching.d.head, []
    up = head.aim(tilt=-20, done=lambda look: ends.append(("look", look.ok)))["wish"]
    head.gesture("nod", done=lambda look: ends.append(("nod", look.ok)))
    until(lambda: len(ends) == 2, 8)
    went, there = [us[1] for us in heads(watching)], round(CENTRE_US["tilt"] - 20 * US_PER_DEG)
    assert ends == [("look", True), ("nod", True)] and went[0] == went[-1] == there and len(went) == 6
    assert head.wishes == up and head.state()["goal_deg"]["tilt"] == -20  # what his head went there for still holds
    head.aim(tilt=0, done=lambda look: ends.append(("down", look.ok)))
    head.gesture("nod", done=lambda look: ends.append(("nod", look.ok)))
    head.aim(tilt=10, done=lambda look: ends.append(("up", look.ok)))  # a newer look overrules both
    until(lambda: len(ends) == 5, 8)
    assert sorted(ends[2:]) == [("down", False), ("nod", False), ("up", True)]


def test_the_neck_turns_only_when_it_is_switched_on(teddy):
    with pytest.raises(TeddydError, match="pan servo"):
        teddy.c.head(5, 0)
    job = teddy.c.run("look_left")
    assert job["state"] == "failed" and "pan servo" in job["error"]
    teddy.c.head(0, -20)
    until(lambda: heads(teddy))
    time.sleep(0.6)
    assert all(set(ch) == {1} for ch in heads(teddy))  # channel 2 never got a pulse


def test_the_camera_knows_which_mains_the_lamps_hang_on(tmp_path, monkeypatch):
    device = tmp_path / "video0"
    device.touch()
    assert not camera_module.no_stripes(str(device), 60)  # one that cannot do it goes on without
    assert not camera_module.no_stripes(str(tmp_path / "gone"), 60)
    asked = []
    monkeypatch.setattr(camera_module.fcntl, "ioctl", lambda fd, what, value: asked.append((what, *struct.unpack("Ii", value))))
    assert camera_module.no_stripes(str(device), 60) and asked == [(0xC008561C, 0x980918, 2)]


def test_exposure_never_blocks_head_and_a_picture_keeps_its_pose(tmp_path, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    board = Emulator(Puppet())
    body = Body(board.device)
    cam = Camera()
    head = Head(body.board, cam.newest, pan=True)
    cam.head_state = head.state
    looking = Look(head, cam, tmp_path)

    class Capture:
        def read(self):
            entered.set()
            assert release.wait(2)
            cam.stop()
            return True, np.zeros((48, 64, 3), np.uint8)

        def release(self):
            pass

    monkeypatch.setattr(cam, "_open", lambda: Capture())
    cam.start()
    try:
        assert entered.wait(1)
        t = time.monotonic()
        head.aim(0, -2, ms=100)  # succeeds while the camera is exposing
        assert time.monotonic() - t < 0.05
        until(lambda: head.revision)
    finally:
        release.set()
    until(lambda: cam.newest() is not None)
    first = looking.snapshot()
    assert first["head_revision"] == 1 and first["captured_monotonic_s"] >= first["capture_started_monotonic_s"]
    assert abs(first["captured_epoch_s"] - time.time()) < 1 and first["head_pose_known"]
    encode = cv2.imencode

    def encode_during_turn(*args):
        head.aim(0, 2, ms=100)
        until(lambda: head.revision > 1)
        return encode(*args)

    monkeypatch.setattr(cv2, "imencode", encode_during_turn)
    later = looking.snapshot()
    for k in ("head_deg", "head_revision", "captured_monotonic_s", "captured_epoch_s"):
        assert later[k] == first[k]
    head.close(), body.close(), board.close()


def test_camera_capacity_is_bounded_but_head_and_stop_still_work(teddy):
    d, c = teddy.d, teddy.c
    entered, release = threading.Semaphore(0), threading.Event()

    def burst(*args, **kwargs):
        entered.release()
        release.wait(3)
        return {"frames": []}

    d.look.burst = burst
    threads = [threading.Thread(target=c.burst) for _ in range(2)]
    for thread in threads:
        thread.start()
    try:
        assert entered.acquire(timeout=1) and entered.acquire(timeout=1)
        with pytest.raises(TeddydError, match="capacity"):
            c.snapshot()
        assert c.head(0, 1)["tilt"] == 1
        c.stop(latch=True)
    finally:
        release.set()
        for thread in threads:
            thread.join(2)


def test_scan_looks_around_and_comes_back(watching):
    before = watching.d.head.neck.angle["pan"]
    got = watching.c.scan([10, 0, -10], 0)
    assert [v["pan_deg"] for v in got["views"]] == pytest.approx([10, 0, -10], abs=1)
    assert all(not v["head_moving"] for v in got["views"]) and got["heading_deg"] is not None
    assert watching.d.head.neck.angle["pan"] == pytest.approx(before, abs=1)


@pytest.mark.parametrize("command", ["head", "stop"])
def test_scan_is_cancelled_without_restoring_over_stop_or_new_head(watching, command):
    d, c = watching.d, watching.c
    errors = []

    def scan():
        try:
            c.scan([10, -10])
        except TeddydError as exc:
            errors.append(str(exc))

    thread = threading.Thread(target=scan)
    thread.start()
    until(lambda: heads(watching))
    if command == "head":
        c.head(3, 0)
    else:
        c.stop(latch=True)
    thread.join(2)
    assert not thread.is_alive() and errors and "cancelled" in errors[0]
    sent = len(heads(watching))
    if command == "stop":
        time.sleep(0.8)
        assert len(heads(watching)) == sent  # nothing moves it any more, not even back
    else:
        # The board finishes the first timed turn before the replacement can settle.
        until(lambda: len(heads(watching)) >= 2 and not d.head.neck.moving)
        assert d.head.neck.angle["pan"] == pytest.approx(3, abs=1)


@pytest.mark.parametrize("command", ["stop", "head"])
def test_delayed_scan_cannot_start_after_newer_stop_or_head(watching, command):
    d, c = watching.d, watching.c
    entered, release = threading.Event(), threading.Event()
    original = d.look.scan

    def delayed(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        return original(*args, **kwargs)

    d.look.scan = delayed
    errors = []

    def request():
        try:
            c.scan([5])
        except TeddydError as exc:
            errors.append(str(exc))

    thread = threading.Thread(target=request)
    thread.start()
    assert entered.wait(1)
    c.stop(latch=False) if command == "stop" else c.head(0, 1)
    time.sleep(0.1)
    before = len(heads(watching))
    release.set()
    thread.join(2)
    assert errors and "cancelled before start" in errors[0]
    if command == "stop":
        assert len(heads(watching)) == before


def test_a_picture_is_taken_only_after_the_head_settled(watching):
    d, c = watching.d, watching.c
    settled, aim = [], d.head.neck.aim

    def aimed(*args):
        out = aim(*args)
        settled.append(d.head.settled_at)
        return out

    d.head.neck.aim = aimed
    got = c.scan([12, -12])
    for v, t in zip(got["views"], settled):
        assert v["capture_started_monotonic_s"] >= t and not v["head_moving"]


def test_a_scan_waits_for_a_frame_that_is_late(watching):
    """A busy computer delivers its pictures late; that is no reason to give up a scan."""
    d, through = watching.d, watching.d.head.through

    def held_up(stops, shoot, asked_at):
        def late(k):
            d.camera.held_up = 0.5
            shoot(k)

        through(stops, late, asked_at)

    d.head.through = held_up
    got = watching.c.scan([10, -10])
    assert len(got["views"]) == 2 and not any(v["head_moving"] for v in got["views"])


def test_a_stop_prevents_any_followup_after_a_timed_turn(watching):
    d, c = watching.d, watching.c
    c.head(30, 0)
    until(lambda: heads(watching))
    time.sleep(0.15)
    c.stop()
    time.sleep(0.1)
    sent, at = len(heads(watching)), watching.board.head[2]
    assert sent == 2 and 1 < (at - CENTRE_US["pan"]) / US_PER_DEG < 15  # it stays where it was by then
    time.sleep(0.5)
    assert len(heads(watching)) == sent and watching.board.head[2] == at and d.head.neck.angle["pan"] < 15
    d.head.gesture("look_up")
    until(lambda: d.head.neck.angle["tilt"] > 20 and not d.head.busy, 8)
    assert watching.board.head[2] == at  # and no later look goes on with it


def test_only_the_asked_axis_moves_once(watching):
    done = []
    watching.d.head.gesture("look_down", done=done.append)
    until(lambda: done, 8)
    assert done[0].ok and done[0].seen and done[0].tilt == pytest.approx(-45, abs=2)
    assert heads(watching) == [{1: round(CENTRE_US["tilt"] - 45 * US_PER_DEG)}]


def test_where_his_head_was_sent_and_the_number_of_that_pulse_are_told_together(watching, monkeypatch):
    """A picture is kept with both. For a moment the new angles stood beside the number of the pulse before."""
    head, done, seen = watching.d.head, [], {}
    send = head.board.head
    monkeypatch.setattr(head.board, "head", lambda ms, pulses: (time.sleep(0.05), send(ms, pulses)))
    head.gesture("look_down", done=done.append)
    while not done:
        now = head.state()
        seen.setdefault(now["head_revision"], set()).add(now["head_deg"]["tilt"])
        time.sleep(0.001)
    assert done[0].ok and len(seen) > 1 and all(len(at) == 1 for at in seen.values())


def test_asked_to_look_further_he_says_where_his_neck_ends(narrow, watching):
    """"Turn your head left", "a little more left" (2026-12-23): the second time nothing moved, and he did not know why."""
    ask = lambda: BodyClient().call_tool("act", {"move": "look_left"})  # noqa: E731
    first, neck = ask(), watching.d.head.neck
    assert first["ok"] and "note" not in first
    until(lambda: neck.angle["pan"] > 18.5 and not neck.moving, 8)
    assert "no further" in ask()["note"]
    until(lambda: neck.stays, 2)  # and he goes on looking there
    watching.d.head.neck.range["pan"] = (-36, 36)  # as he found out: then the look ends before his neck does
    assert "note" not in ask()
    until(lambda: watching.d.head.neck.angle["pan"] > 28, 8)
    assert ask()["note"] == "my head is there already, 30 degrees aside"


def test_while_nobody_asks_he_finds_out_how_late_his_pictures_come(watching, monkeypatch):
    """Each of them says it, and whoever wants him to look somewhere doesn't wait for that. What is wrong with his neck he
    says when somebody does, not before."""
    head, runs, ended, said = watching.d.head, [], [], []
    head.on_stuck = said.append

    def dates(cancelled):
        runs.append(list(said))
        if len(runs) != 2:
            return
        until(cancelled, 5)
        head.neck.late = 0.123
        ended.append(time.monotonic())

    until(lambda: watching.d.camera.newest().meta["late_s"] == head.neck.late)
    monkeypatch.setattr(head.neck, "dates", dates)
    monkeypatch.setitem(head.neck.locked, "pan", "stuck")
    until(lambda: len(runs) == 2)
    assert runs[1] == [] and not head.busy
    head.aim(tilt=-10)
    began = time.monotonic()
    until(lambda: ended and abs(head.neck.command["tilt"] + 10) < 0.5)
    assert ended[0] - began < 0.2
    until(lambda: watching.d.camera.newest().meta["late_s"] == 0.123)
    until(lambda: said == ["pan: stuck"])


@pytest.fixture
def turning(watching, monkeypatch):
    """He looks at somebody 36 degrees to his left, and a turn takes him 30 degrees round, or as far as it gets."""
    d, senses, client = watching.d, watching.body.senses, BodyClient()
    d.camera.goes, d.camera.turned = GOES, lambda: senses.heading
    d.head.neck.clear["pan"] = -80, 80  # he has looked there before

    def perform(*_):
        began = senses.heading
        for far in [*range(1, 31), *[30] * 16]:  # in the end he comes to stand
            turned(senses, began + far)
            if watching.body.cancelled.wait(0.05):
                return False
        return True

    with bus.subscribe("looked") as heard:
        wish = client.look(pan=40, tilt=0)["wish"]
        end = heard.get(8).data
    assert end["ok"] and end["wish"] == wish
    d.head.neck.pan_rests -= 2  # meanwhile somebody has told him that there they are
    monkeypatch.setattr(watching.body, "perform", perform)
    yield SimpleNamespace(d=d, board=watching.board, client=client, wish=wish, them=senses.heading + 36)
    client.close()


def test_his_eyes_stay_on_them_while_his_feet_turn_him(turning):
    """His head begins when he does, and everybody hears how that look has ended."""
    head, sent = turning.d.head, len(heads(turning))
    with bus.subscribe("looked") as heard:
        job = turning.client.act("quick_left", 2, wait=True, eyes={"heading": turning.them, "after": turning.wish})
        end = heard.get(5).data
    assert job["state"] == "done" and job["wish"] == end["wish"] == turning.wish + 1 and end["ok"] and end["seen"]
    assert end["pan"] == pytest.approx(6, abs=1) and abs(end["tilt"]) < 1
    assert head.goal["pan"] == head.neck.command["pan"] == pytest.approx(6 / GOES, abs=1)  # asked to look up he still does
    pans = [(pulses[2] - CENTRE_US["pan"]) / US_PER_DEG for pulses in heads(turning)[sent:]]
    assert len(pans) > 4 and pans == sorted(pans, reverse=True) and pans[0] < 40


def test_when_he_has_to_see_his_way_he_looks_down_as_soon_as_he_faces_them(turning):
    head = turning.d.head
    with bus.subscribe("looked") as heard:
        turning.client.act("quick_left", 2, wait=True, eyes={"heading": turning.them, "then_deg": -32})
        end = heard.get(5).data
    assert end["ok"] and abs(end["pan"]) < 1 and end["tilt"] == pytest.approx(-32 * GOES, abs=2)
    assert head.goal == {"pan": 0.0, "tilt": -32.0}


def test_when_nobody_is_there_he_looks_ahead_meanwhile(turning):
    with bus.subscribe("looked") as heard:
        job = turning.client.act("quick_left", 2, eyes={"heading": None})["id"]
        until(lambda: abs(turning.d.head.neck.command["pan"]) < 1)
        assert turning.client.teddyd.call("job", id=job)["job"]["state"] == "running"  # long before he has got round
        end = heard.get(5).data
    assert end["ok"] and end["seen"] and end["pan"] == pytest.approx(0, abs=1)


def test_a_stop_leaves_his_head_where_it_is(turning):
    sent = len(heads(turning))
    with bus.subscribe("looked") as heard:
        job = turning.client.act("quick_left", 2, eyes={"heading": turning.them})["id"]
        until(lambda: len(heads(turning)) > sent + 3)
        turning.client.stop()
        end, told = heard.get(5).data, len(heads(turning))
    assert "stop" in end["why"] and not end["ok"]
    until(lambda: turning.client.teddyd.call("job", id=job)["job"]["state"] == "cancelled")
    time.sleep(0.3)
    assert len(heads(turning)) == told


def test_his_eyes_follow_only_who_still_wants_that(turning):
    """Somebody has asked him meanwhile to look elsewhere, or his neck is locked: his feet turn him all the same."""
    head, client = turning.d.head, turning.client
    job = client.act("quick_left", 2, wait=True, eyes={"heading": turning.them, "after": turning.wish - 1})
    assert job["state"] == "done" and job["wish"] is None and head.wishes == turning.wish and head.neck.command["pan"] == 40
    head.neck.lock("pan", "stuck")
    assert client.act("quick_left", 2, wait=True, eyes={"heading": None})["wish"] is None
    for wrong in {"heading": "there"}, {"them": 3}, {"heading": float("nan")}:
        with pytest.raises(BodyError):
            client.act("quick_left", 2, eyes=wrong)


def test_his_head_came_back_by_itself_and_looking_up_is_straight_up(watching, monkeypatch):
    """The state says where it went, and the next look does not turn it aside again."""
    monkeypatch.setattr("teddypi.motion.neck.FAR_HOLD_S", 0.2)
    head = watching.d.head
    head.aim(20, 0)
    until(lambda: head.neck.angle["pan"] > 18, 8)
    until(lambda: head.state()["goal_deg"]["pan"] == 0, 3)
    until(lambda: abs(head.neck.angle["pan"]) < 1.5 and not head.neck.moving, 8)
    head.gesture("look_up")
    until(lambda: head.neck.angle["tilt"] > 15, 8)
    assert abs(head.neck.angle["pan"]) < 1.5


def test_a_newer_command_overrules_an_older_one(watching):
    head = watching.d.head
    head.aim(20, 0)
    epoch = head.epoch
    head.aim(0, 5)
    with pytest.raises(HeadBusy):
        head.gesture("nod", asked_at=epoch)


@pytest.mark.first
def test_latched_stop_survives_daemon_restart_without_accepting_head(teddy, tmp_path):
    from teddypi.teddyd.server import Teddyd

    teddy.c.stop(latch=True)
    teddy.d.close()
    board = Emulator(Puppet())
    again = Teddyd(Body(board.device)).start()
    try:
        assert again.stop_latched
        with pytest.raises(ValueError, match="stop latch"):
            again.head.aim(0, 5)
        time.sleep(0.05)
        assert not [v for _, kind, v in board.log if kind == "head"]
        again.unlatch()
        assert not again.latch_file.exists() and again.head.aim(0, 5)["tilt"] == 5
    finally:
        again.close()
        board.close()


def test_snapshot_files_stay_bounded_when_encoders_finish_out_of_order(tmp_path):
    entered, release = threading.Event(), threading.Event()

    class Cam:
        width, height = 640, 480

        def snapshot(self, path, **kwargs):
            if path.name == "snap-000001.jpg":
                entered.set()
                assert release.wait(3)
            path.write_bytes(b"jpeg")
            return {"frame_age_s": 0.01}

    looking = Look(None, Cam(), tmp_path)
    thread = threading.Thread(target=looking.snapshot)
    thread.start()
    try:
        assert entered.wait(1)
        for _ in range(50):
            looking.snapshot()
    finally:
        release.set()
        thread.join(2)
    assert len(list(tmp_path.glob("snap-*.jpg"))) == look_module.KEEP_SNAPSHOTS
    assert (tmp_path / "snap-000001.jpg").exists()
