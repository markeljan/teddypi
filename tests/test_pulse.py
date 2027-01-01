"""One row a minute that survives a power cut, and a word when the charger does not charge."""

import csv
import errno
import os

import numpy as np
import pytest

from teddypi.teddyd import pulse as pulse_module
from teddypi.teddyd.pulse import (
    AT_ITS_END, FULL, HEAD, KEEP_BYTES, LOOSE, SAMPLES, STUCK, Now, Pulse, computer, cut_off, on_card, ports, trend)


# 2026-12-29, from 2:05 pm on: volts at rest every minute, after somebody had pulled out his charger to play with him
ALONE = np.interp(np.arange(76), np.arange(0, 80, 5), [12.08, 12.04, 11.95, 11.92, 11.83, 11.75, 11.72, 11.64, 11.51, 11.41,
                                                       11.33, 11.22, 11.11, 11.0, 10.89, 10.8])


def minutes(pulse, volts, *, rests=True, plugged_in=True, start=0.0):
    """One beat a minute with these voltages. Returns when the next one is due."""
    for i, v in enumerate(volts):
        pulse.beat(start + 60.0 * i, [Now(round(1000 * v), 41, rests, plugged_in)] * SAMPLES)
    return start + 60.0 * len(volts)


def minute(pulse, at):
    return minutes(pulse, [12.6], start=at)


@pytest.fixture
def pulse(tmp_path):
    said = []
    p = Pulse(tmp_path / "pulse.csv", lambda: None, lambda text, kind: said.append(text))
    p.said = said
    return p


def falling(v, per_hour, n):
    return [v - per_hour * i / 60 for i in range(n)]


def test_he_says_once_a_day_that_his_memory_card_is_full_or_at_its_end(pulse, monkeypatch):
    at = minute(pulse, 0.0)
    assert not pulse.card and not pulse.said
    with monkeypatch.context() as full:
        full.setattr(pulse_module, "ROOM", 1 << 60)
        at = minute(pulse, minute(pulse, at))
        assert pulse.card == FULL and pulse.said == [FULL]
    at = minute(pulse, at)
    assert not pulse.card  # somebody has made room

    def broken(*row):
        raise OSError(errno.EROFS, "Read-only file system")
    monkeypatch.setattr(pulse, "_write", broken)
    at = minute(pulse, at)
    assert pulse.card == AT_ITS_END and pulse.said == [FULL]  # his state says it at once
    minute(pulse, at + 86400)
    assert pulse.said == [FULL, AT_ITS_END]


def test_a_card_that_says_yes_and_keeps_nothing(pulse, monkeypatch):
    monkeypatch.setattr(os, "O_DIRECT", 0, raising=False)  # also where no file can be read past the computer's memory
    for n in (10, 4090, 8192, 9000):
        pulse.path.write_text("x" * n + "\n" + "the row\n")
        assert on_card(pulse.path, b"the row\n") and not on_card(pulse.path, b"a later row\n")
    monkeypatch.setattr(pulse_module, "on_card", lambda *a: False)
    at = minute(pulse, minute(pulse, 0.0))
    assert not pulse.said  # twice may be chance
    minute(pulse, at)
    assert pulse.said == [AT_ITS_END]


def test_he_says_that_his_charger_does_not_charge(pulse):
    minutes(pulse, falling(12.29, 0.25, 24))
    assert pulse.per_hour is None and not pulse.said and not pulse.draining  # too early to know
    minutes(pulse, falling(12.19, 0.25, 90), start=24 * 60)
    assert pulse.per_hour == pytest.approx(-0.25, abs=0.01)
    assert len(pulse.said) == 1 and "charger" in pulse.said[0]  # once is enough for hours
    assert pulse.draining
    minutes(pulse, falling(11.9, -0.3, 60), start=114 * 60)  # somebody has looked at it
    assert not pulse.draining


@pytest.mark.parametrize("volts, how", [
    (falling(12.2, -0.3, 60), {}),  # it goes up
    (falling(12.1, 0.02, 60), {}),  # it stays
    (falling(12.6, 0.25, 60), {}),  # nearly full: the charger may have stopped
    (falling(12.2, 0.25, 60), {"plugged_in": False}),
    (falling(12.2, 0.25, 60), {"rests": False}),  # his motors pull it down
])
def test_no_word_about_the_charger(pulse, volts, how):
    minutes(pulse, volts, **how)
    assert not pulse.said and not pulse.draining


def test_a_move_now_and_then_does_not_hide_it(pulse):
    for i, v in enumerate(falling(12.25, 0.25, 60)):
        busy = i % 5 == 0
        pulse.beat(60.0 * i, [Now(round(1000 * v) - 400 * busy, 45, not busy, True)] * SAMPLES)
    assert pulse.per_hour == pytest.approx(-0.25, abs=0.01) and pulse.said


@pytest.mark.parametrize("charged_before", [[12.62] * 10, []])
def test_on_his_battery_alone_he_knows_how_long_he_can_walk(pulse, charged_before):
    at, thought, said = minutes(pulse, charged_before, plugged_in=False), [], []
    pulse.said.clear()  # about his cables
    assert pulse.left(at) is None
    ends = int(np.argmax(ALONE < 11.1))  # that afternoon a walk ended here: the step had drawn it down to 10.9
    for i, v in enumerate(ALONE):
        at = minutes(pulse, [v], plugged_in=False, start=at)
        thought.append(pulse.left(at - 60))
        said += [(ends - i, text) for text in pulse.said[len(said):]]
    known = 0 if charged_before else 10
    assert None not in thought[known:] and all(abs(ends - i - got) < 0.3 * (ends - i) + 2 for i, got in
                                               list(enumerate(thought))[known:ends])
    (soon, first), (now, second) = said
    assert 11 <= soon <= 19 and "about 15 minutes more" in first and now <= 1 and "too low for me to walk" in second
    assert all("Can you plug in my charger?" in text for text in (first, second))


@pytest.mark.parametrize("minds_cables, says", [(False, ["Shall I mind them again?"]), (True, [])])
def test_he_has_his_charger_again(pulse, minds_cables, says):
    at = minutes(pulse, [12.62] * 3 + list(ALONE[:40]), plugged_in=minds_cables)
    assert pulse.left(at) and not [text for text in pulse.said if "minutes more" in text]
    pulse.said.clear()
    minutes(pulse, [11.95, 12.0, *np.linspace(12.0, 12.62, 40)], plugged_in=minds_cables, start=at)
    assert pulse.left(at) is None and len(pulse.said) == len(says) and all(a in b for a, b in zip(says, pulse.said))


def test_switched_on_with_his_charger_in_he_asks_once_about_his_cables(pulse):
    def switched_on(volts, minds_cables=False) -> int:
        p = Pulse(pulse.path, pulse.look, pulse.warn)
        pulse.said.clear()
        minutes(p, volts, plugged_in=minds_cables)
        return sum("Shall I mind them again?" in text for text in pulse.said)
    assert not switched_on(ALONE[:20])  # nobody has plugged him in
    assert switched_on([12.62] * 5) == 1 and not switched_on([12.62] * 5)  # they don't want it
    assert not switched_on([12.62] * 5, minds_cables=True) and switched_on([12.62] * 5) == 1  # it was on again since


@pytest.mark.parametrize("volts", [
    [12.62] * 5 + [12.44, 12.41] * 10,  # he works hard on his charger
    [11.5] * 30,  # it stays
    np.linspace(11.5, 12.6, 60),  # and here it is charged
])
def test_with_his_charger_in_it_does_not_end(pulse, volts):
    for at in range(0, 60 * len(volts), 60):
        minutes(pulse, [volts[at // 60]], start=at)
        assert pulse.left(at) is None
    assert not pulse.said


def test_the_file_keeps_the_last_days(pulse):
    minutes(pulse, [12.1, 12.0])
    rows = list(csv.DictReader(pulse.path.open()))
    assert [r["volts"] for r in rows] == ["12.100", "12.000"] and ",".join(rows[0]) == HEAD
    assert rows[0]["servo_c"] == "41" and rows[0]["rested"] == "1" and rows[0]["volts_per_hour"] == ""
    pulse.path.write_text(HEAD + "\n" + "x" * KEEP_BYTES)
    minutes(pulse, [11.9])
    assert [r["volts"] for r in csv.DictReader(pulse.path.open())] == ["11.900"]
    assert (pulse.path.parent / "pulse.old.csv").stat().st_size > KEEP_BYTES


def test_a_network_port_that_sends_nothing_is_stuck(pulse, monkeypatch):
    sent = iter([{"eth0": "10"}, {"eth0": "25"}, {"eth0": "25", "wlan0": "7"}, {"eth0": "31", "wlan0": "9"}, {}])
    monkeypatch.setattr(pulse_module, "ports", lambda: next(sent))
    minutes(pulse, [12.1] * 5)
    rows = [r["network"] for r in csv.DictReader(pulse.path.open())]
    assert rows == ["eth0", "eth0", "eth0 stuck+wlan0", "eth0+wlan0", "none"]


@pytest.mark.parametrize("a_minute_ago, now, says", [
    (["eth0", "eth0 stuck"], {"eth0": "25"}, STUCK),
    (["eth0 stuck", "eth0"], {"eth0": "31"}, ""),  # it sends again: then it is the router, or somebody else's computer
    (["eth0", "eth0"], {}, LOOSE),
    (["eth0+wlan0", "wlan0"], {"wlan0": "7"}, LOOSE),  # his Wi-Fi is up, but he would not be asked if it reached far enough
    (["wlan0", "wlan0"], {"wlan0": "7"}, ""),  # he has no cable
    (["none"], {}, ""),
    ([], {}, ""),
])
def test_he_says_what_can_be_done_when_his_cable_is_to_blame(pulse, monkeypatch, a_minute_ago, now, says):
    monkeypatch.setattr(pulse_module, "ports", lambda: now)
    assert cut_off(pulse.path) == ""  # there is no file yet
    row = ",".join("{}" if name == "network" else "" for name in HEAD.split(","))
    pulse.path.write_text("\n".join([HEAD, *(row.format(network) for network in a_minute_ago)]) + "\n12.1,he was switched off")
    assert cut_off(pulse.path) == says


def test_nothing_known_is_no_reason_to_stop(pulse):
    pulse.beat(0.0, [Now(None, None, False, True)] * SAMPLES)
    assert list(csv.DictReader(pulse.path.open()))[0]["volts"] == ""
    assert trend([]) is None
    heat, load, free = computer()
    assert (heat is None or heat > 0) and load >= 0 and free > 0 and "lo" not in ports()
