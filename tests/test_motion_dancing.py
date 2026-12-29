"""He dances to music (motion/dancing.py): what becomes of a dance, and how one follows the other."""

import json
from itertools import accumulate

import pytest

from teddypi.core.client import BodyError
from teddypi.lab.library import read_file
from teddypi.motion import dancing
from teddypi.motion.beat import Beat
from teddypi.motion.dancing import a_pose_s, in_time
from teddypi.motion.library import REPO_DATA_DIR

DREAMS = json.loads((REPO_DATA_DIR / "dreams.json").read_text())["dreams"]
DANCES = {d["move"]["name"]: d["move"] for d in DREAMS if d["move"]["name"].startswith("dance_")}
DANCES["dance_disco"] = read_file(REPO_DATA_DIR / "moves" / "dance_disco.json")["move"]


def ends(move: dict) -> list[int]:
    return list(accumulate(k["ms"] + (k.get("hold_ms") or 0) for k in move["keyframes"]))


@pytest.mark.parametrize("a_minute, pose_s", [(60, 0.5), (76, 60 / 76), (118, 60 / 118), (131, 60 / 131), (140, 120 / 140)])
def test_he_has_time_enough_for_each_pose_and_it_is_on_a_beat(a_minute, pose_s):
    assert a_pose_s(60 / a_minute) == pytest.approx(pose_s)
    assert a_pose_s(120 / a_minute) == pytest.approx(pose_s)  # who hears every other beat dances the same


@pytest.mark.parametrize("name", sorted(DANCES))
def test_every_pose_falls_on_a_beat(name):
    period_s = 60 / 118.4
    whole = in_time(DANCES[name], period_s)
    assert whole["name"] == f"{name}_in_time" and "verified" not in whole
    assert len(whole["keyframes"]) == len(DANCES[name]["keyframes"])
    for beats in (8, 16, 99):
        move = in_time(DANCES[name], period_s, beats)
        *times, last = ends(move)
        beat_s = period_s / 2 if name == "dance_disco" else period_s  # as a robot he pops between two beats
        assert all(abs(t / 1000 - round(t / 1000 / beat_s) * beat_s) <= 0.001 for t in times)
        if beats < 99:
            assert times[-1] == pytest.approx(1000 * beats * period_s, abs=1)  # and in the stand on the next one
            assert last - times[-1] == pytest.approx(1000 * period_s, abs=1)
        else:
            assert move == whole
        assert move["keyframes"][-1]["pose"] == DANCES[name]["keyframes"][-1]["pose"]


class Body:
    """Whose lab tries dances in 2 s and whose body does them, on a clock of its own."""

    def __init__(self, now: list[float]) -> None:
        self.now, self.lab, self.tried, self.did, self.fails = now, self, [], [], {}

    def call(self, op: str, timeout: float, **asked) -> dict:
        if op == "tries_dance":
            self.tried.append((round(asked["period_s"], 3), asked["beats"], asked["first"]))
            n, seconds = len(self.tried), asked["beats"] * asked["period_s"]
            return {"dance": f"dance_{n}", "report_id": n, "seconds": seconds}
        if why := self.fails.get(len(self.did) + 1):
            raise BodyError(why)
        self.did.append((asked["report_id"], round(asked["period_s"], 3), asked["at"]))
        self.now[0] += 0.5 * self.tried[asked["report_id"] - 1][1]
        return {"job": {"state": "done"}}


class Music:
    """What his ears tell: the beat until `over`, and how loud it is."""

    def __init__(self, now: list[float], over: float = 1e9) -> None:
        self.now, self.over, self.deaf, self.period_s = now, over, (0.0, 0.0), 0.5

    def beat(self) -> Beat | None:
        a, b = self.deaf
        return None if self.now[0] > self.over or a < self.now[0] < b else Beat(self.period_s, 0.0)

    def loud(self, lately_s: float = 12.0) -> float:
        return 20.0 if self.now[0] > self.over else 500.0


@pytest.fixture
def now(monkeypatch) -> list[float]:
    clock = [100.0]
    monkeypatch.setattr(dancing.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(dancing.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    return clock


def test_he_begins_with_a_short_one_and_tries_the_next_while_he_dances(now):
    body = Body(now)
    got = dancing.dance(body, Music(now), enough_s=45)
    assert body.tried[:3] == [(0.5, 8, True), (0.5, 16, False), (0.5, 24, False)]
    assert got["danced"] == [f"dance_{i + 1}" for i in range(len(body.did))] and got["a_minute"] == 120
    assert got["why"] == "that was long enough"
    assert [i for i, *_ in body.did] == list(range(1, len(body.did) + 1)) and 100 + 45 < now[0] < 100 + 45 + 18


def test_it_ends_with_the_music_or_when_somebody_wants_something_else(now):
    assert dancing.dance(Body(now), Music(now, over=now[0] + 5))["why"] == "the music is over"
    body = Body(now)
    body.fails[2] = "teddyd is running another job"
    assert dancing.dance(body, Music(now)) == {"danced": ["dance_1"], "a_minute": 120, "why": body.fails[2]}
    body.did, body.fails = [], {1: "he is stopped"}
    with pytest.raises(BodyError, match="stopped"):
        dancing.dance(body, Music(now))
    began = now[0]
    with pytest.raises(BodyError, match="no music"):
        dancing.dance(body, Music(now, over=0))
    assert 12 <= now[0] - began < 13


def test_motors_that_whir_do_not_end_it_and_another_song_is_another_beat(now):
    """He does not hear the beat for a while, but there is as much to hear. Then it is quicker all at once."""
    body, music = Body(now), Music(now)
    music.deaf = now[0] + 1, now[0] + 10
    beats = []
    call = body.call

    def heard(op, **asked):
        if op == "dance":
            beats.append(asked["period_s"])
            if len(beats) == 2:
                music.period_s = 0.55
        return call(op, **asked)

    body.call = heard
    dancing.dance(body, music)
    assert beats[:2] == [0.5, 0.5] and set(beats[2:]) == {0.55}
