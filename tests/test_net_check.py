"""The keeper of his network (provision/files/teddypi-net-check): when it touches the port, how, and when it joins his Wi-Fi."""

from itertools import count
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "provision/files/teddypi-net-check"


class Over(Exception):
    pass


@pytest.fixture
def net():
    names = {"__name__": "net_check"}
    exec(compile(SCRIPT.read_text(), str(SCRIPT), "exec"), names)
    names["told"] = []
    names["tell"] = names["told"].append
    return names


def life(net, looks, *, cable=True, cure="off_and_on"):
    """Keeps a port for `looks` looks. It sends as long as `sends(look)` says so, or once the cure was tried. Returns
    what was done to it, and when."""
    did, now, look = [], 0.0, count()

    class Fake(net["Port"]):
        stuck = False

        def __init__(self):
            self.name = "eth0"

        def read(self, what):
            return "1" if cable else "0"

        def sends(self):
            self.stuck = self.stuck or not looks[next(look)]
            return not self.stuck

        def _try(self, what):
            did.append((now, what))
            if what == cure:
                self.stuck = False

        def off_and_on(self):
            self._try("off_and_on")

        def new_driver(self):
            self._try("new_driver")

        def works_again(self):
            return not self.stuck

    def sleep(s):
        nonlocal now
        now += s
        if now > 6 * 3600:
            raise Over

    with pytest.raises((Over, IndexError)):
        net["keep"](Fake(), sleep)
    return did


def test_a_port_that_sends_is_left_alone(net):
    assert life(net, [True] * 500) == [] and not net["told"]


def test_without_a_cable_there_is_nothing_to_mend(net):
    assert life(net, [False] * 500, cable=False) == []


def test_a_stuck_port_is_switched_off_and_on_and_he_hears_of_it(net):
    assert life(net, [True] * 5 + [False] * 1 + [True] * 100) == [(80.0, "off_and_on")]
    assert len(net["told"]) == 1 and "network" in net["told"][0]


def test_when_that_does_not_help_its_driver_starts_anew(net):
    assert [what for _, what in life(net, [False] + [True] * 100, cure="new_driver")] == ["off_and_on", "new_driver"]
    assert len(net["told"]) == 1


def test_a_port_that_nothing_helps_is_tried_less_and_less_often(net):
    tries = [t for t, what in life(net, [False] * 9000, cure=None) if what == "off_and_on"]
    assert [b - a for a, b in zip(tries, tries[1:])][:6] == [330, 630, 1230, 2430, 3630, 3630] and not net["told"]


def test_the_ports_own_count_decides(net, tmp_path, monkeypatch):
    monkeypatch.setattr(net["time"], "sleep", lambda s: None)
    port = net["Port"]("no-such-port")
    port.dir = tmp_path
    (tmp_path / "statistics").mkdir()
    sent = tmp_path / "statistics/tx_packets"
    sent.write_text("5\n")
    assert port.sends()  # the first look knows nothing to compare with
    sent.write_text("6\n")
    assert port.sends()
    assert not port.sends()  # and no frame of its own leaves either: there is no such port
    assert not port.linked()


def tries(net, lost, joins=lambda n: True):
    """When it joins his Wi-Fi, which is lost at the looks where `lost(second)` says so."""
    did, now = [], 0.0

    class Fake(net["Wifi"]):
        def __init__(self):
            self.name = "wlan0"

        def lost(self):
            return lost(now) and not (did and joins(len(did)))

        def join(self):
            did.append(now)
            return joins(len(did))

    def sleep(s):
        nonlocal now
        now += s
        if now > 1200:
            raise Over

    with pytest.raises(Over):
        net["stay"](Fake(), sleep)
    return did


def test_a_wifi_that_comes_back_by_itself_is_left_alone(net):
    assert tries(net, lambda s: s % 40 == 0) == []


def test_a_lost_wifi_is_joined_again(net):
    assert tries(net, lambda s: s >= 300) == [310]


def test_one_that_is_out_of_reach_is_tried_less_often(net):
    assert tries(net, lambda s: s >= 300, lambda n: False) == [310, 330, 370, 450, 570, 690, 810, 930, 1050, 1170]


def test_only_a_wifi_that_he_joins_by_himself(net, tmp_path):
    says = {"GENERAL.STATE": "30 (disconnected)", "GENERAL.AUTOCONNECT": "yes",
            "TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,TIMESTAMP,UUID": """802-3-ethernet:yes:-999:9:cable
802-11-wireless:yes:-10:8:cafe
802-11-wireless:no:200:7:guests
802-11-wireless:yes:100:6:home"""}
    net["ask"] = lambda what, *_: says[what].splitlines()
    net["Path"] = lambda _: tmp_path
    (tmp_path / "wlan0").mkdir()
    (state := tmp_path / "wlan0/operstate").write_text("down\n")
    wifi, asked = net["Wifi"]("wlan0"), []
    assert wifi.lost() and wifi.saved() == ["home", "cafe"]
    net["run"] = lambda *cmd: asked.append(cmd[5]) or cmd[5] == "cafe"
    assert wifi.join() and asked == ["home", "cafe"]
    says["GENERAL.AUTOCONNECT"] = "no"  # somebody has told him to leave it
    assert not wifi.lost()
    says |= {"GENERAL.AUTOCONNECT": "yes", "GENERAL.STATE": "50 (connecting (configuring))"}
    assert not wifi.lost()
    says["GENERAL.STATE"] = "30 (disconnected)"
    state.write_text("up\n")
    assert not wifi.lost() and not net["Wifi"]("wlan1").lost()
