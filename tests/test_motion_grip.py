"""His hands (motion/grip.py): on joints that do what they are told a little late, with something to hold in the
simulator, and the whole way through his body program."""

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import needs_model, until
from test_core_client import verify

from teddypi.core import bus
from teddypi.motion import gait, grip
from teddypi.motion.grip import TOLD, Hands, pick_up, take


def width(joints):
    """mm between his fingertips"""
    return grip.WIDE_MM[0] + grip.WIDE_MM[1] * (joints["left_shoulder_roll"] - joints["right_shoulder_roll"]) / 2


class Arms:
    """Joints that are where they were told to be two frames ago, in whole servo counts and 0.8 degrees behind, and
    something between his hands that they cannot press together. thing(time, hands): how wide it is in mm, or 0."""

    def __init__(self, thing=lambda t, hands: 0.0, seed=0):
        self.thing, self.rng, self.told, self.time = thing, random.Random(seed), [gait.stand()] * 3, 0.0

    def senses(self, hands):
        joints, was = dict(self.told[-3]), self.told[-4] if len(self.told) > 3 else self.told[-3]
        for joint, deg in joints.items():
            rub = 0.8 * ((deg < was[joint]) - (deg > was[joint]))
            joints[joint] = round((deg + rub) / 0.24 + self.rng.uniform(-0.6, 0.6)) * 0.24
        if (gap := self.thing(self.time, hands) - width(joints)) > 0:
            joints["left_shoulder_roll"] += gap / grip.WIDE_MM[1]
            joints["right_shoulder_roll"] -= gap / grip.WIDE_MM[1]
        return SimpleNamespace(up=(-1.0, 0.0, 0.0), gyro=(0.0, 0.0, 0.0), joints=joints)

    def do(self, doing, most_s=60.0):
        """Everything he goes through: [(time, pose, has, offers)]."""
        hands, story = Hands(doing), []
        self.told.append(hands.start(self.senses(hands)))
        while not hands.done and self.time < most_s:
            self.told.append(hands.step(self.senses(hands), gait.FRAME_S))
            self.time += gait.FRAME_S
            story.append((self.time, self.told[-1], hands.has, hands.offers))
        assert hands.done
        return hands, story


def told(hands):
    """All that he has said about it."""
    return list(iter(hands.tells, None))


def squat(pose):
    return pose["left_knee"] > 0.9 * grip.Numbers().knee


@pytest.mark.parametrize("doing", [pick_up, take])
@pytest.mark.parametrize("seed", range(4))
def test_with_nothing_there_his_hands_stay_empty(doing, seed):
    hands, story = Arms(seed=seed).do(doing)
    assert not any(has or offers for _, _, has, offers in story) and told(hands) == [TOLD["nothing"]]
    assert story[-1][1] == pytest.approx(gait.stand())
    poses = [pose for _, pose, _, _ in story]
    assert max(abs(b[k] - a[k]) for a, b in zip(poses, poses[1:]) for k in a) < 240 * gait.FRAME_S


@pytest.mark.parametrize("joints", [None, {}, {"left_shoulder_roll": 14.0}], ids=["unknown", "no answer", "one arm"])
def test_when_his_arms_do_not_say_where_they_are_he_holds_nothing(joints):
    hands, state = Hands(pick_up), SimpleNamespace(up=(-1.0, 0.0, 0.0), gyro=(0.0, 0.0, 0.0), joints=joints)
    hands.start(state)
    while not hands.done and hands.time < 60:
        pose = hands.step(state, gait.FRAME_S)
    assert hands.done and hands.became == "nothing" and pose == pytest.approx(gait.stand())


@pytest.mark.parametrize("wide", [55.0, 70.0, 100.0])
def test_he_picks_it_up_holds_it_out_and_puts_it_down_again(wide):
    hands, story = Arms(lambda t, hands: wide).do(pick_up)
    first = next(i for i, (_, _, has, _) in enumerate(story) if has)
    assert squat(story[first][1]) and hands.wide == pytest.approx(wide, abs=8)
    held = [i for i, (_, _, has, _) in enumerate(story) if has]
    offered = [(t, pose) for t, pose, _, offers in story if offers]
    assert held == list(range(first, held[-1] + 1)) and squat(story[held[-1]][1])  # he lets go of it on the floor
    assert offered[-1][0] - offered[0][0] == pytest.approx(grip.Numbers().waits_ms / 1000, abs=0.1)
    assert offered[-1][1]["left_shoulder_pitch"] == pytest.approx(grip.Numbers().offer_pitch)
    assert offered[-1][1]["left_knee"] == pytest.approx(gait.stand()["left_knee"])
    assert story[-1][1] == pytest.approx(gait.stand()) and told(hands) == [TOLD["offered"], TOLD["put down"]]


def test_what_slips_away_he_tries_once_more_further_ahead():
    closing = []

    def thing(t, hands):
        if hands.closes and (not closing or t > closing[-1][1] + 0.2):
            closing.append([t, t, hands.pose()["left_shoulder_pitch"]])
        if hands.closes:
            closing[-1][1] = t
        return 70.0 if len(closing) > 1 else 0.0
    _, story = Arms(thing).do(pick_up)
    assert len(closing) == 2 and closing[1][2] < closing[0][2] - 5 and any(offers for *_, offers in story)


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("when, says", [("offers", ["offered", "taken"]), ("has", ["lost"])])
def test_he_notices_when_it_is_gone(seed, when, says):
    gone = []

    def thing(t, hands):
        if getattr(hands, when) and not gone:
            gone.append(t + 1.0)
        return 0.0 if gone and t > gone[0] else 70.0
    hands, story = Arms(thing, seed).do(pick_up)
    last = [t for t, _, has, _ in story if has][-1]
    assert gone[0] < last < gone[0] + 1.5 and told(hands) == [TOLD[x] for x in says]
    assert any(squat(pose) for t, pose, _, _ in story if t > last + 1) == (when == "has")  # he looks for it once more


def test_he_takes_what_somebody_holds_between_his_hands():
    hands, story = Arms(lambda t, hands: 70.0 if t > 4 else 0.0).do(take)  # not there yet when he closes them first
    assert any(offers for *_, offers in story) and hands.wide == pytest.approx(70, abs=8)
    assert not any(squat(pose) for t, pose, has, _ in story if t < 5 or not has and t < 10)


@needs_model
@pytest.mark.parametrize("name", grip.MOVES)
def test_in_the_simulator_he_holds_it_out_until_somebody_takes_it_or_puts_it_down(name):
    """Somebody takes it in the first of the two worlds and nobody in the other one."""
    from teddypi.lab.calibration import Calibration
    from teddypi.lab.moves import standing
    from teddypi.lab.sim import model_path, radians
    from teddypi.lab.things import FOR, RIGHT, Handling
    from teddypi.lab.worlds import TYPICAL

    stands = np.tile(radians(standing()), (2, 1))
    trace, went = Handling(model_path(), FOR[name]).do(name, stands, [TYPICAL] * 2, Calibration(), seed=1)
    assert went == [RIGHT] * 2 and trace.tilt.max() < 20


@needs_model
def test_his_body_program_picks_up_a_can_and_says_what_became_of_it(tmp_path, monkeypatch):
    """In real time on the simulated board: his joints are read one after the other while he moves, and that has to be
    quick enough for him to feel the can, and that somebody takes it."""
    from teddypi import config
    from teddypi.hal.emulator import Emulator, Physical
    from teddypi.lab import physics
    from teddypi.lab.things import CAN, TOES_M, Handling
    from teddypi.teddyd.body import Body
    from teddypi.teddyd.client import TeddydClient
    from teddypi.teddyd.server import Teddyd
    from teddypi.teddyd.studio import Studio

    with monkeypatch.context() as m:
        m.setattr(physics, "Physics", lambda path, threads: Handling(path, CAN, threads))
        teddy = Physical("standing", world={"soft": 0.9})
    at, d = teddy.p.at - teddy.p.q0, teddy.d
    x, y = np.mean([d.site(f"{side}_ankle_roll_site").xpos[:2] for side in "lr"], 0)
    d.qpos[at:at + 3] = x, y - TOES_M - CAN.wide / 2 - 0.01, CAN.high / 2
    file = tmp_path / "user" / "moves" / "pick_up.json"
    file.parent.mkdir(parents=True)
    verify(file, {"hands": "pick_up", "description": "picks it up"})
    board = Emulator(teddy, eeprom=config.eeprom())
    body = Body(board.device, studio=Studio(tmp_path / "user", defaults=()))
    daemon = Teddyd(body).start()
    sock = daemon.run_dir / "teddyd.sock"
    threading.Thread(target=daemon.serve, args=(sock,), daemon=True).start()
    until(lambda: sock.exists() and body.senses.tilt is not None and None not in body.senses.temp.values())
    client, felt = TeddydClient(str(sock)), bus.subscribe("felt.hands")
    try:
        with ThreadPoolExecutor(1) as asks:
            job = asks.submit(client.act, "pick_up", timeout=40)
            until(lambda: d.qpos[at + 2] > 0.24 or job.done(), 20)
            time.sleep(1.0)
            d.mocap_pos[0], d.eq_active[teddy.p.holds] = d.qpos[at:at + 3] + [0, -0.05, 0.1], True  # somebody takes it
            job = job.result()
        assert job["state"] == "done" and job["max_tilt_deg"] < 25
        assert job["said"] == [TOLD["offered"], TOLD["taken"]] == [felt.get(1.0).data["text"] for _ in job["said"]]
        assert d.qpos[at + 2] > 0.3 and body.senses.tilt < 10
    finally:
        felt.close()
        client.close()
        daemon.close()
        board.close()
