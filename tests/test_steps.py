"""He finds better steps by himself: in his head (lab/steps.py), and then on the carpet (lab/contest.py)."""

import json
import math
import re
import time
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import needs_model, until

from teddypi.core import bus
from teddypi.core.client import LIKE, BodyError
from teddypi.core.files import keep, kept
from teddypi.core.paths import user_dir
from teddypi.lab import by_heart, contest, steps
from teddypi.lab.by_heart import ByHeart
from teddypi.lab.contest import Contest
from teddypi.lab.library import Library
from teddypi.lab.moves import MoveError, file_digest, read_file
from teddypi.lab.steps import FALL, KINDS, MOVES, Search, Steps, compared
from teddypi.lab.vary import Changes
from teddypi.motion import gait, going, usual
from teddypi.motion.around import measured
from teddypi.motion.way import Free
from teddypi.voice.changes import changes

HIS = lambda name: user_dir() / "moves" / f"{name}.json"  # noqa: E731


def test_every_number_he_may_change_is_one_of_his_steps():
    for about, kind in KINDS.items():
        for move in kind.moves:
            row = read_file(MOVES / f"{move}.json")
            search = Search(kind, now := kind.of(MOVES / f"{move}.json"))
            assert gait.made({"gait": row["gait"], "numbers": search.numbers()}).walking, about
            assert all(low <= now[k] <= high for k, (low, high) in kind.numbers.items()), about


def test_a_search_finds_its_way_and_goes_on_where_it_was():
    kind = KINDS["walk"]
    goal = np.linspace(0.2, 0.8, len(kind.numbers))
    search = Search(kind, {k: (low + high) / 2 for k, (low, high) in kind.numbers.items()})
    far = [np.linalg.norm(search.mean - goal)]
    for _ in range(80):
        rows = search.rows()
        search.learn(rows, ((rows - goal) ** 2).sum(1))
        far.append(np.linalg.norm(search.mean - goal))
    assert far[-1] < far[0] / 5
    again = Search(kind, search.numbers())
    assert again.recall(json.loads(json.dumps(search.to_json())))
    assert np.allclose(again.rows(), search.rows(), atol=1e-3) and again.rounds == 80
    other = Search(kind, search.numbers(), ever=80)
    assert not np.allclose(other.rows() - other.mean, Search(kind, search.numbers()).rows() - other.mean)  # other dice
    assert not Search(KINDS["turn"], vars(gait.TWISTS)).recall(search.to_json())  # that was about other numbers


def ways(cost, falls=0, pace=1.0, n=100):
    """n worlds with that cost, give or take a little."""
    out = np.stack([cost + 0.05 * np.sin(np.arange(n)), np.full(n, pace)])
    out[0, :falls] = FALL
    return out


def test_better_is_clearly_better_and_no_more_falls():
    assert compared(ways(-1), ways(-1.4, pace=1.4)) | {"gain": 0.4} == {
        "better": True, "worse": False, "gain": 0.4, "falls": [0, 0], "of": 100, "pace": 1.4, "quicker": 40}
    assert not compared(ways(-1), ways(-1.02))["better"]
    how = compared(ways(-1, falls=2), ways(-1.4, falls=3))
    assert not how["better"] and not how["worse"]  # that may be chance
    assert compared(ways(-1, falls=2), ways(-1.4, falls=9))["worse"]
    assert compared(ways(-1, falls=30), ways(-1, falls=5))["better"]  # as quick, and he stays on his feet
    assert not compared(ways(-1, falls=30), ways(-0.7, falls=5))["better"]


def test_who_needs_long_to_stop_goes_far_after_a_stop():
    class Went(dict):
        p = SimpleNamespace(dt=0.004)

    at = 0.1 * np.arange(1000) * Went.p.dt  # 10 cm a second, that is 10.6 cm a count
    feet = np.stack([np.zeros(1000), -at, np.zeros(1000)], -1)[None]
    one, four = (steps.goes_on(Went(l_pos=feet, r_pos=feet), gait.Gait(period=1.06, stops=n))[0] for n in (1, 4))
    assert one == pytest.approx(26.5, abs=0.1) and four == pytest.approx(106, abs=0.4) and one < steps.GOES_ON < four


# ---- what becomes of it -------------------------------------------------------------------------------------------------


def first(row):
    """The everyday walk whose steps these are, some of them longer or shorter."""
    names = row.get("like", {}).get("move"), row["gait"]
    return next(name for name in names if name and (MOVES / f"{name}.json").exists())


def made(move):
    """So many times as long as in the walk he was made to take these steps."""
    return read_file(MOVES / f"{move}.json").get("numbers", {}).get("stride", 1.0)


def passed(path, row, longer):
    """The file of steps that have passed the check: a count goes so many times as far as with those he was made with."""
    everyday = read_file(MOVES / f"{first(row)}.json")["verified"]
    travel = {k: v if k == "steps" else v * longer for k, v in everyday["travel"].items()}
    keep(path, row)
    keep(path, row | {"verified": everyday | {"digest": file_digest(path), "travel": travel}})


def checked(rows):
    """Stands in for the check of 64 worlds: everything passes, and a count goes as far as its stride."""
    for name, row in rows.items():
        passed(HIS(name), row, row["numbers"].get("stride", 1.0) / made(row["gait"]))
    yield None
    return True


@pytest.fixture
def dreams(tmp_path, monkeypatch):
    """He walks in his head without a simulator there: the longer his steps, the better, until `right` times as long."""
    def costs(self, move, numbers, some, seed, count=3, uneven=False):
        assert uneven == (seed >= steps.MEET_SEED)  # where the two meet, not every floor is flat
        self.tried += len(some)
        longer = (numbers or read_file(steps.best(move)).get("numbers", {})).get("stride", 1.0) / made(move)
        return ways(abs(longer - self.right) - 1.5, pace=longer, n=len(some))

    monkeypatch.setattr(Steps, "_costs", costs)
    monkeypatch.setattr(Steps, "_checked", staticmethod(checked))
    monkeypatch.setattr(Steps, "right", 1.5, raising=False)
    return Steps(None, None, None, tmp_path)


def through(it: Steps, about=None, until=math.inf):
    """All of it. Returns what he has found."""
    for _ in range(5000):
        found = it.think(about, until)
        if it.over:
            return found
    raise AssertionError("he never comes to an end")


def test_what_he_finds_becomes_a_move_that_waits_for_the_carpet(dreams, tmp_path):
    with bus.subscribe("dreamed", "skill_saved") as told:
        found = through(dreams, "walk")
        assert found["name"] == "new_walk_forward" and steps.waiting() == ["walk"]
        ev = told.get(2)
        assert ev.topic == "dreamed" and ev.data["effect"] == "walk" and "percent quicker" in ev.data["text"]
        assert told.get(2).topic == "skill_saved"
    row = read_file(HIS("new_walk_forward"))
    assert row["gait"] == "walk_forward" and 1.3 < row["numbers"]["stride"] < 1.7 and usual.holds(HIS("new_walk_forward"))
    assert usual.of("walk_forward") == "walk_forward"  # his body has not tried it
    assert dreams._due() != "walk" and "search" not in kept(tmp_path / "steps.json")["walk"]
    with bus.subscribe("dreamed") as told:
        assert dreams.found("walk") == found and told.get(2).data == ev.data  # whoever asks later hears the same
        assert through(dreams, "walk") is None and not dreams.found("turn")  # nothing is better than that


def test_what_throws_him_more_often_he_does_only_half(dreams, monkeypatch):
    """Longer steps are quicker and throw him. How often, he sees only where the two meet."""
    met = []

    def costs(self, move, numbers, some, seed, count=3, uneven=False):
        longer = (numbers or read_file(steps.best(move)).get("numbers", {})).get("stride", 1.0)
        if meeting := seed >= steps.MEET_SEED:
            met.append((seed, numbers and longer))
        return ways(-longer, falls=meeting and longer > 1.6, pace=longer, n=len(some))

    monkeypatch.setattr(Steps, "_costs", costs)
    found = through(dreams, "walk")
    half = read_file(HIS(found["name"]))["numbers"]["stride"]
    far = max(longer for _, longer in met if longer)
    assert far > 1.7 and half == pytest.approx((1 + far) / 2, abs=0.01)
    assert len({seed for seed, longer in met if longer == far}) == 3 * 64 / 8 / 4  # a short look was enough, that is clear
    met.clear()
    monkeypatch.setattr(steps, "compared", lambda was, now: compared(was, now) | {"better": False, "worse": False})
    assert through(dreams, "walk") is None and len({seed for seed, _ in met}) == 2 * 3 * 3 * 64 / 8  # and then he gives up


def test_the_one_that_is_due_and_after_a_restart_he_goes_on(dreams, tmp_path):
    for _ in range(40):
        dreams.think()
    assert dreams.about == "walk" and kept(tmp_path / "steps.json")["walk"]["search"]["rounds"] == 2
    again = Steps(None, None, None, tmp_path)
    again.think()
    assert again.about == "walk"
    again.think("turn")  # somebody asks for something else
    assert again.about == "turn" and not again.over
    assert through(again, until=time.monotonic()) is None  # and has no time: he had not even begun


def test_somebody_waits_and_he_looks_what_has_come_of_it(dreams, tmp_path):
    for _ in range(14 * 12):
        dreams.think("walk")
    assert through(dreams, "walk", until=time.monotonic())["name"] == "new_walk_forward"


def test_a_pair_is_found_and_taken_together(dreams):
    for move in KINDS["side_step"].moves:
        assert steps.best(move) == MOVES / f"{move}.json"
    assert through(dreams, "side_step")["name"] == "new_step_left" and steps.waiting() == ["side_step"]
    assert read_file(HIS("new_step_right"))["numbers"] == read_file(HIS("new_step_left"))["numbers"]
    steps.take("side_step")
    assert (usual.of("step_left"), usual.of("step_right")) == ("my_step_left", "my_step_right") and not steps.waiting()


def test_after_an_update_his_own_steps_have_to_pass_again(dreams, monkeypatch):
    through(dreams, "walk"), steps.take("walk")
    before, made = measured("walk_forward"), read_file(MOVES / "walk_forward.json")["verified"]["travel"]["forward_m"] / 3
    assert usual.of("walk_forward") == "my_walk_forward" and before == pytest.approx(1.5 * made, abs=0.01)
    row = read_file(HIS("my_walk_forward"))
    keep(HIS("my_walk_forward"), row | {"verified": row["verified"] | {"digest": "of an older gait.py"}})
    assert usual.of("walk_forward") == "walk_forward" and measured("walk_forward") == pytest.approx(made, abs=0.001)
    assert dreams._due() == "walk"  # that comes first
    dreams.think(), dreams.think()
    assert usual.of("walk_forward") == "my_walk_forward" and measured("walk_forward") == before  # all by itself

    def fails(rows):
        yield None
        return False

    def not_so_far(rows):
        return (yield from (checked if rows["my_walk_forward"]["numbers"]["stride"] < 1.3 else fails)(rows))

    for check, says, longer in ((not_so_far, "Half the way back", 1.25), (fails, "does not hold up any more", 1.0)):
        keep(HIS("my_walk_forward"), row | {"verified": row["verified"] | {"simulator": "an older one"}})
        monkeypatch.setattr(Steps, "_checked", staticmethod(check))
        with bus.subscribe("learned") as told:
            dreams._work = None
            dreams.think(), dreams.think(), dreams.think()
            assert says in told.get(2).data["text"]
        assert measured("walk_forward") == pytest.approx(longer * made, abs=0.005)
    assert usual.of("walk_forward") == "walk_forward" and not HIS("my_walk_forward").exists()


def test_his_own_steps_go_when_they_throw_him_again_and_again(dreams):
    for about, move, own in (("walk", "walk_forward", "my_walk_forward"), ("side_step", "step_left", "my_step_right")):
        through(dreams, about), steps.take(about)
        went = lambda done, fell: lambda: [{"name": move}, {"name": own, "went": {"done": done, "fell": fell}}]  # noqa: B023, E731
        steps.gives_up(own, went(0, 1))
        steps.gives_up(own, went(18, 2))  # no more often than others
        steps.gives_up(move, went(5, 2))  # that was not his own way
        assert usual.of(move) == f"my_{move}"
        with bus.subscribe("learned") as told:
            steps.gives_up(own, went(5, 2))
            assert told.get(2).data["text"] == (f"My own way to {KINDS[about].says} has thrown me 2 times in 7 tries. I "
                                                "do it again the way I was made with.")
        assert usual.of(move) == move and usual.holds(HIS(own))  # whoever wants it can still ask for it


def test_what_he_has_given_up_goes_without_a_word_when_it_does_not_pass_again(dreams, monkeypatch):
    def fails(rows):
        yield None
        return False

    through(dreams, "walk"), steps.take("walk"), usual.change("walk_forward")
    keep(HIS("my_walk_forward"), read_file(HIS("my_walk_forward")) | {"verified": {"digest": "of an older gait.py"}})
    monkeypatch.setattr(Steps, "_checked", staticmethod(fails))
    with bus.subscribe("learned") as told:
        dreams.think("walk"), dreams.think("walk")
        assert not HIS("my_walk_forward").exists() and told.get(0.3) is None


def test_an_update_that_walks_better_than_he_does_gets_its_chance(dreams):
    through(dreams, "walk"), steps.take("walk")
    row = read_file(HIS("my_walk_forward"))
    keep(HIS("my_walk_forward"), row | {"verified": row["verified"] | {"digest": "of an older gait.py"}})
    dreams.right = 1.0  # as long as he was made to step
    with bus.subscribe("dreamed") as told:
        assert through(dreams)["name"] == "new_walk_forward"
        assert told.get(2).data["text"].startswith("The way I was made to walk ahead is better than my own since my last")
    assert read_file(HIS("new_walk_forward"))["numbers"]["stride"] == 1.0 and steps.waiting() == ["walk"]
    assert usual.of("walk_forward") == "my_walk_forward"  # until his carpet has said so


def test_who_takes_the_new_steps_without_waiting_keeps_them(dreams):
    through(dreams, "walk")
    ways = next(r["options"] for r in usual.all() if r["name"] == "walk_forward")
    assert set(ways) == {"walk_forward", "new_walk_forward", *LIKE}
    usual.change("walk_forward", "new walk forward")
    assert not steps.waiting()
    dreams.think("walk")  # he looks for better ones again, and writes them under that name
    assert usual.of("walk_forward") == "my_walk_forward" and not HIS("new_walk_forward").exists()
    usual.change("walk_forward")
    assert usual.of("walk_forward") == "walk_forward" and HIS("my_walk_forward").exists()


def test_steps_that_somebody_has_written_down_for_him_wait_for_the_carpet_too(dreams):
    list(checked({"new_walk_forward": {"gait": "walk_forward", "numbers": {"stride": 1.2}}}))
    assert steps.waiting() == ["walk"] and Steps.found("walk") is None  # nothing that he has dreamed up
    assert Contest("walk", body=SimpleNamespace()).names[True] == ["new_walk_forward"]
    found = through(dreams, "walk")  # and he may still know better ones
    assert found["name"] == "new_walk_forward" and read_file(HIS("new_walk_forward"))["numbers"]["stride"] > 1.3


# ---- what somebody asks for ---------------------------------------------------------------------------------------------


@pytest.fixture
def asks(monkeypatch):
    """"Take bigger steps": asks("walk_forward", size=1.4). No simulator is there, steps hold up when they are no more
    than 1.6 times as long as he was made to take them, and a fast walk gets no further than it is."""
    def check(world, files, write):
        for path in files:
            asks.checked.append(path.stem)
            if (longer := (row := read_file(path))["numbers"]["stride"] / made(first(row))) <= 1.6:
                passed(path, row, min(longer, 1.0) if row["gait"] == "walk_fast" else longer)

    def asks(name, usually=False, **how):
        return steps.stretched(None, name, Changes(**how), usually)

    asks.checked = []
    monkeypatch.setattr(steps, "check", check)
    return asks


def test_bigger_steps_smaller_ones_and_as_before(asks):
    with bus.subscribe("skill_saved") as told:
        big = asks("walk_forward", size=1.4)
        assert told.get(2).data["name"] == "walk_forward_140" == big["move"]
    assert big["description"] == "Walk forward with steps 40 percent longer than I was made to take, about 9 cm per count."
    assert big["seconds"] == 2.1
    assert big["like"] == {"move": "walk_forward", "tempo": 1.4, "size": 1.4}
    assert measured("walk_forward_140") == pytest.approx(1.4 * measured("walk_forward"))
    assert usual.of("walk_forward") == "walk_forward"  # that was for once
    assert asks("walk_forward_140", tempo=0.71)["move"] == "walk_forward"
    assert "steps 30 percent shorter than I was made to take, about 4 cm" in asks("walk_forward", tempo=0.71)["description"]
    assert asks("walk_forward", size=1.4) == big and asks.checked == ["walk_forward_140", "walk_forward_70"]


def test_a_penguin_with_shorter_steps_is_still_a_penguin(asks):
    small, was = asks("walk_penguin", tempo=0.71), read_file(MOVES / "walk_penguin.json")
    assert small["move"] == "walk_penguin_70" and small["like"]["move"] == "walk_penguin"
    says = "Walk ahead like a penguin with steps 30 percent shorter than I was made to take, about 4 cm"
    assert small["description"].startswith(says)
    row = read_file(HIS(small["move"]))
    shorter = {"stride": pytest.approx(0.7 * made("walk_penguin"), abs=0.001)}
    assert row["arms"] == was["arms"] and row["numbers"] == was["numbers"] | shorter
    assert asks("walk_penguin_70", size=1.4)["move"] == "walk_penguin"
    assert usual.of("walk_forward") == "walk_forward" and asks.checked == ["walk_penguin_70"]


def test_half_as_much_when_he_cannot_do_all_of_it(asks):
    assert asks("walk_backward", size=2)["move"] == "walk_backward_150" and asks.checked == ["walk_backward_180", "walk_backward_150"]
    with pytest.raises(MoveError, match="steps as long as that do not hold up"):
        asks("walk_backward_150", size=1.5)
    assert len(asks.checked) == 2  # he remembers what comes of steps like that
    assert asks("walk_forward", size=2)["move"] == asks.checked[2] == "walk_forward_160"  # more is not worth a try
    for name, how, why in (("walk_fast", {"tempo": 1.25}, "no longer"), ("walk_forward", {"size": 1.03}, "no longer"),
                           ("walk_forward_160", {"size": 1.4}, "no longer"), ("step_left", {"size": 1.4}, "no longer"),
                           ("turn_left", {"tempo": 1.25}, "only when he walks"), ("walk_forward", {"swings": 3}, "only how long")):
        with pytest.raises(MoveError, match=why):
            asks(name, **how)
    assert sorted(p.stem for p in HIS("").parent.glob("*.json")) == ["walk_backward_150", "walk_forward_160"]


def test_he_has_tried_the_likely_ones_before_anybody_asks(asks, monkeypatch):
    said = ("take bigger steps", "slower", "a bit bigger", "a little slower", "much bigger steps", "half as fast")
    assert [next(iter(changes(words).values())) for words in said] == pytest.approx(steps.LIKELY, abs=0.01)
    names = [name for name, _ in steps.likely()]
    assert names[:4] == ["walk_forward_140", "walk_backward_140", "walk_forward_70", "walk_backward_70"]
    assert len(set(names)) == len(names) and {"walk_fast_70", "step_left_70"} < {*names} and not {"walk_fast_140", "step_left_140"} & {*names}
    monkeypatch.setattr(by_heart, "REST_S", 0)
    monkeypatch.setattr(ByHeart, "_check", staticmethod(lambda file: steps.check(None, [file], write=True)))
    learns = ByHeart(Library(user_dir() / "lab"), None)
    learns.start()
    until(lambda: not list(steps.likely()), timeout=20)
    assert asks.checked == names
    assert asks("walk_backward", usually=True, size=1.4)["usual"]["value"] == "walk_backward_140"
    assert asks("walk_forward", tempo=0.5)["move"] == "walk_forward_50" and asks.checked == names  # at once
    learns.look()  # and what they may want next, from there
    until(lambda: not list(steps.likely()), timeout=20)
    assert asks.checked[len(names):] == ["walk_backward_110"]


def test_from_now_on_to_both_sides_and_whatever_he_has_dreamed_is_void(asks, dreams):
    went = measured("step_right")
    through(dreams, "side_step")
    row = asks("step_left", usually=True, size=0.71)["usual"]
    assert (row["name"], row["value"], row["was"]) == ("step_left", "step_left_70", "step_left") and not steps.waiting()
    assert usual.of("step_right") == "step_right_70" and measured("step_right") == pytest.approx(went * 0.7, rel=0.01)
    assert asks("step_right", usually=True, size=1.4)["usual"]["value"] == "step_right" and not usual.wanted()


def test_how_somebody_wants_him_to_walk_he_leaves_alone(asks, dreams, monkeypatch):
    asks("walk_forward", usually=True, tempo=0.71)
    assert steps.wishes("walk") == ["walk_forward_70"] and dreams._due() == "turn"
    row = read_file(HIS("walk_forward_70"))
    keep(HIS("walk_forward_70"), row | {"verified": row["verified"] | {"digest": "of an older gait.py"}})
    assert usual.of("walk_forward") == "walk_forward" and dreams._due() == "walk"
    assert through(dreams) is None and usual.of("walk_forward") == "walk_forward_70"  # checked again, and no more than that
    assert through(dreams, "walk")["name"] == "new_walk_forward"  # but he looks for a better way when they want him to
    went = lambda: [{"name": "walk_forward_70", "went": {"done": 5, "fell": 2}}]  # noqa: E731
    with bus.subscribe("learned") as told:
        steps.gives_up("walk_forward_70", went)
        assert "I do it again the way I was made with" in told.get(2).data["text"] and not usual.wanted()


# ---- on the carpet ------------------------------------------------------------------------------------------------------


class Body:
    """Walks as far as the test says, and sees where that has taken him. goes: move -> cm or degrees of one leg; strays:
    move -> so many cm to the left meanwhile."""

    def __init__(self, goes: dict[str, float], throws: tuple[str, ...] = (), sees: bool = True,
                 strays: dict[str, float] = {}, free: float = math.inf) -> None:
        self.goes, self.throws, self.sees, self.strays, self.did, self.jobs = goes, throws, sees, strays, [], 100
        self.at, self.teddyd, self.guard = [0.0, 0.0, 0.0], self, None  # cm ahead, cm left, degrees left
        self.free, self.looked = free, 0

    def now(self):
        return SimpleNamespace(head=(0.0, 0.0))

    def close(self):
        pass

    def state(self):
        return {"tether": dict(zip(going.PLACE, self.at)) | {"looking": False}}

    def room_ahead(self):
        self.looked += 1
        return Free(self.free, "a black cable")

    def go_back(self):
        self._told("back", [0.0, 0.0, 0.0])
        return {"there": True, "why": None}

    def _told(self, move, at):
        went = [a - b for a, b in zip(at, self.at)]
        self.jobs, self.at = self.jobs + 1, at
        bus.publish("moved", {"job": self.jobs, "move": move, "went_cm": went[:2], "turn_deg": went[2]})
        if self.sees:
            bus.publish("placed", {"job": self.jobs, "ahead_cm": at[0], "left_cm": at[1], "turned_deg": at[2]})

    def call(self, op, move, count, **more):
        assert op == "act"
        far, turns = self.goes.get(move, 0.0), "quick" in move
        a, was = math.radians(self.at[2]), self.at
        self._told(move, [was[0], was[1], was[2] + far] if turns else
                   [was[0] + far * math.cos(a), was[1] + far * math.sin(a) + self.strays.get(move, 0.0), was[2]])
        self.did.append((move, count))
        fell = move in self.throws
        params = {"recoveries": int(fell)} | ({"guard": self.guard} if self.guard else {})
        return {"job": {"id": self.jobs, "state": "failed" if self.guard else "done", "seconds": 6.0, "max_tilt_deg": 9.0,
                        "went_cm": [0.0 if turns else far + 1.0, 0.0], "yaw_deg": far if turns else 0.5, "params": params,
                        "error": "my cable is too short" if self.guard else None}}


def settled(about: str, body: Body) -> tuple[Contest, dict]:
    match = Contest(about, body)
    with bus.subscribe("learned") as told:
        while match.won is None:
            match.leg()
        return match, told.get(2).data


def test_the_better_steps_on_the_carpet_are_his_from_then_on(dreams):
    through(dreams, "walk")
    match, told = settled("walk", body := Body({"walk_forward": 12.0, "new_walk_forward": 18.0}))
    assert match.won and body.looked == 1 and [m for m, _ in body.did] == [
        "new_walk_forward" if new else "walk_forward" for new in contest.ORDER] and {n for _, n in body.did} == {3}
    assert told["better"] and told["by"] == "seen"
    assert "30 centimetres in ten seconds, and 20 the way" in told["text"] and "From now on" in told["text"]
    assert usual.of("walk_forward") == "my_walk_forward" and not steps.waiting()
    assert not kept(user_dir() / "lab" / "contests.json")


def test_what_is_only_better_in_his_head_is_forgotten(dreams):
    through(dreams, "walk")
    match, told = settled("walk", Body({"walk_forward": 12.0, "new_walk_forward": 11.0}, sees=False))
    assert not match.won and told["by"] == "felt" and "I keep the old one" in told["text"]  # his legs have counted
    assert usual.of("walk_forward") == "walk_forward" and not HIS("new_walk_forward").exists()


def test_who_throws_him_twice_has_lost(dreams):
    through(dreams, "walk")
    match, told = settled("walk", Body({"walk_forward": 12.0, "new_walk_forward": 20.0}, throws=("new_walk_forward",)))
    assert not match.won and len(told["legs"]) == 4 and "threw me 2 times, the old one 0" in told["text"]


def test_he_does_not_walk_into_what_lies_there(dreams):
    through(dreams, "walk")
    goes = {"walk_forward": 12.0, "new_walk_forward": 18.0}
    match = Contest("walk", body := Body(goes, free=20.0))
    with pytest.raises(BodyError, match=r"I need \d\d cm in front of me for that, and 20 are free, then there is a black cable"):
        match.leg()
    assert not body.did and not match.legs


def test_turns_go_to_and_fro_and_an_interruption_costs_one_turn():
    list(checked({f"new_quick_{side}": {"gait": f"quick_{side}", "numbers": {"lift": 20}} for side in ("left", "right")}))
    goes = {"quick_left": 80.0, "quick_right": -80.0, "new_quick_left": 88.0, "new_quick_right": -88.0}
    match = Contest("turn", body := Body(goes))
    for _ in range(3):
        match.leg()
    assert body.did == [("new_quick_left", 6), ("quick_right", 6), ("quick_left", 6)] and not body.looked
    body.guard = "cables"
    with pytest.raises(BodyError, match="cable"):
        match.leg()
    again = Body(goes)
    again._told("stand", [0.0, 0.0, 0.0])
    match, told = settled("turn", again)
    assert match.won and len(again.did) == 5  # he went on with the fourth
    new, old = map(int, re.search(r"(\d+) degrees in ten seconds, and (\d+) the way", told["text"]).groups())
    assert new == pytest.approx(1.1 * old, abs=1)


def test_he_says_why_the_slower_steps_are_the_better_ones(dreams):
    through(dreams, "walk")
    match, told = settled("walk", Body({"walk_forward": 12.0, "new_walk_forward": 11.9}, strays={"walk_forward": 6.0}))
    assert match.won and "The new one is straighter. From now on" in told["text"]


def test_where_the_carpet_says_he_is():
    assert contest.way_between((10.0, 5.0, 90.0), (10.0, 20.0, 95.0)) == [15.0, 0.0, 5.0]
    body = Body({})
    assert going.standing_at(body) is None
    body._told("walk_forward", [3.0, -1.0, 4.0])
    assert going.standing_at(body) == (3.0, -1.0, 4.0)
    bus.publish("moved", {"job": 998, "move": "ready", "went_cm": [0.0, 0.2], "turn_deg": 0.4})
    assert going.standing_at(body) == (3.0, -1.0, 4.0)  # he has only bent his knees for a look at the floor
    body.at = [0.0, 0.0, 0.0]
    assert going.standing_at(body) is None  # somebody has given him another place
    body.at = [3.0, -1.0, 4.0]
    bus.publish("moved", {"job": 999, "move": "walk_forward", "went_cm": [5.0, 0.2], "turn_deg": 0.4})
    assert going.standing_at(body) is None  # he has gone on since and not recognized the carpet


@needs_model
def test_in_his_head_his_everyday_steps_are_the_measure(tmp_path):
    from teddypi.lab.calibration import Calibration
    from teddypi.lab.sim import World
    from teddypi.lab.worlds import Belief

    world = World(threads=2)
    it = Steps(world, Calibration(), Belief(centre=world.physics.centre_mm), tmp_path)
    for move in ("walk_forward", "quick_left"):
        cost, pace = it._costs(move, None, [[7, i] for i in range(8)], 7)
        stands = cost < FALL
        assert stands.sum() >= 6 and 0.7 < pace[stands].mean() < 1.3 and -1.4 < cost[stands].mean() < -0.3
    uneven, _ = it._costs(move, None, [[7, i] for i in range(8)], 7, uneven=True)
    assert np.flatnonzero(uneven != cost).tolist() == list(steps.UNEVEN)


@needs_model
def test_what_is_his_passes_the_same_check_as_everything_else():
    name, numbers = "new_step_in_place", {"lift": 15.0}
    row = {"gait": "step_in_place", "numbers": numbers, "description": "step on the spot", "author": "dream"}
    work = Steps._checked({name: row})
    with pytest.raises(StopIteration) as end:
        while True:
            next(work)
    row = read_file(HIS(name))
    assert end.value.value is True and usual.holds(HIS(name))
    assert row["verified"]["passed"] >= 58 and row["author"] == "dream"
