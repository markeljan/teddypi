"""He dances to music (motion/dancing.py): what becomes of a dance, and how one follows the other."""

import json
import threading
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
    """Whose lab tries dances and whose body does them, on a clock of its own."""

    def __init__(self, now: list[float]) -> None:
        self.now, self.lab, self.tried, self.did, self.fails = now, self, [], [], {}
        self.while_he_dances, self.acts, self.stands = lambda: None, [], threading.Event()

    def call(self, op: str, timeout: float, **asked) -> dict:
        if op == "tries_dance":
            self.tried.append((round(asked["period_s"], 3), asked["beats"], asked["first"]))
            n, seconds = len(self.tried), asked["beats"] * asked["period_s"]
            return {"dance": f"dance_{n}", "report_id": n, "seconds": seconds}
        if why := self.fails.get(len(self.did) + 1):
            raise BodyError(why)
        self.did.append((asked["report_id"], round(asked["period_s"], 3), asked["at"]))
        if self.while_he_dances():
            return {"job": {"state": "cancelled" if self.stands.wait(5) else "done"}}
        self.now[0] += 0.5 * self.tried[asked["report_id"] - 1][1]
        return {"job": {"state": "done"}}

    def act(self, move: str) -> None:
        self.acts.append(move)
        self.stands.set()


class Music:
    """What his ears tell: the beat, and how loud it is."""

    def __init__(self, now: list[float], over: float = 1e9) -> None:
        self.now, self.over, self.deaf, self.period_s, self.forgot = now, over, False, 0.5, 0

    def beat(self) -> Beat | None:
        return None if self.now[0] > self.over or self.deaf else Beat(self.period_s, 0.0)

    def loud(self, lately_s: float = 12.0) -> float:
        return 20.0 if self.now[0] > self.over else 500.0

    def forget(self) -> None:
        self.forgot += 1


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


def test_it_ends_when_somebody_wants_something_else(now):
    body = Body(now)
    body.fails[2] = "teddyd is running another job"
    assert dancing.dance(body, Music(now)) == {"danced": ["dance_1"], "a_minute": 120, "why": body.fails[2]}
    body.did, body.fails = [], {1: "he is stopped"}
    with pytest.raises(BodyError, match="stopped"):
        dancing.dance(body, Music(now))
    began = now[0]
    with pytest.raises(BodyError, match="no music"):
        dancing.dance(body, Music(now, over=0))
    assert dancing.LISTENS_S <= now[0] - began < dancing.LISTENS_S + 1


def test_when_the_music_stops_he_stops_and_when_it_goes_on_he_does(now):
    body, music = Body(now), Music(now)

    def stops():
        if len(body.did) == 2:
            music.over = 0
        return len(body.did) == 2

    body.while_he_dances = stops
    assert dancing.dance(body, music) == {"danced": ["dance_1", "dance_2"], "a_minute": 120, "why": "the music is over"}
    assert body.acts == ["stand"] and len(body.did) == 2
    body, music = Body(now), Music(now)
    body.while_he_dances = stops
    sleep = dancing.time.sleep

    def soon(seconds):
        sleep(seconds)
        if music.over == 0 and now[0] > back[0]:
            music.over = 1e9

    back = [now[0] + 7]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(dancing.time, "sleep", soon)
        assert dancing.dance(body, music)["why"] == "that was long enough" and body.acts == ["stand"] and len(body.did) > 3
    assert music.forgot == 1


def test_motors_that_whir_do_not_end_it_and_another_song_is_another_beat(now):
    """He does not hear the beat for a while, but there is as much to hear. Then it is quicker all at once."""
    body, music = Body(now), Music(now)

    def whirs():
        music.deaf, music.period_s = len(body.did) == 1, 0.55 if len(body.did) == 2 else 0.5
        return False

    body.while_he_dances = whirs
    dancing.dance(body, music)
    assert [beat_s for _, beat_s, _ in body.did][:4] == [0.5, 0.5, 0.55, 0.5]
    assert (0.55, 8, True) in body.tried  # the one that he had tried meanwhile was too quick
