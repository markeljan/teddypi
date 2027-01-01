"""He talks with his hands: when they move, when they do not, and that they come down when he is interrupted."""

import asyncio
import json
import random
import time

import pytest

from teddypi.core.client import BodyError
from teddypi.teddyd.movebook import SHIPPED
from teddypi.voice import hands
from teddypi.voice.hands import Hands

GESTURES = ["talk_open_both", "talk_weigh", "talk_offer_left"]  # right for anything
WITH_WORDS = ["talk_small", "talk_over", "talk_again_left", "talk_again_right", "talk_me_right"]  # these mean something


class Body:
    def __init__(self, takes_s: float = 0.05) -> None:
        self.did: list[str] = []
        self.at: list[float] = []  # when he was asked to
        self.busy, self.takes_s, self.until = False, takes_s, 0.0

    def asides(self) -> list[str]:
        return GESTURES + WITH_WORDS

    def aside(self, move: str) -> float:
        self.at.append(time.monotonic())
        if self.busy or time.monotonic() < self.until and move != "stand":
            raise BodyError("not now: my body is busy")
        self.did.append(move)
        self.until = time.monotonic() + self.takes_s
        return self.takes_s

    def act(self, move: str) -> None:
        self.did.append(move)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(hands, "ON", True)
    for name, value in (("CHANCE", (1.0,)), ("FIRST_S", 0.02), ("LATER_S", 0.2), ("ENOUGH_S", 0.03),
                        ("PAUSE_S", (0.01, 0.02)), ("AGAIN_S", 0.02), ("NOD_S", 0.05), ("LEAD_S", 0.02)):
        monkeypatch.setattr(hands, name, value)


def talk(seconds: float, body: Body | None = None, text: str = "", cut_after: float | None = None,
         show: tuple = (), posed: bool = False, timed: str = "", word_s: float = 0.0) -> list[str]:
    """What his hands do while he says something that takes so long. show: the gesture in his words, and how soon. posed:
    somebody has had their hands on him. timed: his words, from a voice that tells when it says each of them."""
    body = body or Body()

    async def run() -> None:
        body.began = time.monotonic()
        end = body.began + seconds
        h = Hands(body, lambda: end - time.monotonic(), lambda: posed)
        if show:
            h.show(*show)
        h.begin([(word, None) for word in text.split()] + [
            (word, body.began + n * word_s) for n, word in enumerate(timed.split())])
        if cut_after is not None:
            await asyncio.sleep(cut_after)
            h.end()
        await asyncio.sleep(max(0.0, end - time.monotonic()) + 0.15)
        assert h._task is None or h._task.done()

    asyncio.run(run())
    return body.did


def test_a_long_reply_has_gestures_and_never_the_same_twice_in_a_row():
    did = talk(0.5)
    assert 3 <= len(did) <= 8 and all(a != b for a, b in zip(did, did[1:]))


def test_a_short_answer_has_none():
    assert talk(0.04) == []


def test_without_luck_only_a_long_reply_has_them_and_only_later(monkeypatch):
    monkeypatch.setattr(hands, "CHANCE", (0.0,))
    assert talk(0.15) == [] and talk(0.5)


def test_every_second_or_third_reply_begins_with_them(monkeypatch):
    chance = hands.CHANCE
    monkeypatch.undo()
    assert chance == (1.0,) and hands.CHANCE[-1] == 1.0  # his real habits, only quicker
    monkeypatch.setattr(hands, "ON", True)
    monkeypatch.setattr(hands, "FIRST_S", 0.0)
    body, with_gestures = Body(takes_s=0.001), []

    async def run() -> None:
        h = Hands(body, lambda: 9.0)
        for _ in range(90):
            before = len(body.did)
            h.begin([("a", None), ("reply", None)])
            await asyncio.sleep(0.01)
            with_gestures.append(len(body.did) > before)
        h.end()

    random.seed(1)
    asyncio.run(run())
    assert 90 / 3 < sum(with_gestures) < 90 / 1.8 and "0000" not in "".join(str(int(w)) for w in with_gestures)


def test_more_words_of_it_are_no_other_beginning(monkeypatch):
    rolled = []
    monkeypatch.setattr(hands.random, "random", lambda: rolled.append(1) or 0.0)

    async def run() -> None:
        h, words = Hands(Body(), lambda: 0.0), []
        for word in ("Once", "upon", "a", "time"):
            h.begin(words)
            words.append((word, time.monotonic()))
        assert len(rolled) == 1
        h.begin([])
        assert len(rolled) == 2

    asyncio.run(run())


def test_they_fit_his_words():
    assert talk(0.06, text="Welcome, everyone!") == ["talk_open_both"]
    assert talk(0.06, text="Hmm. Maybe, or maybe not.") == ["talk_weigh"]
    assert talk(0.06, text="This is for you.") == ["talk_offer_left"]
    assert talk(0.06, text="You will need a tiny one.") == ["talk_small"]  # rather one that means something
    assert talk(0.06, text="It is over.") == ["talk_over"]


def test_one_that_means_something_comes_with_its_word_and_never_without():
    body = Body()
    did = talk(1.0, body, timed="There was a tiny kettle who had boiled for days and never once ran dry again", word_s=0.06)
    assert did[0] == "talk_small" and did[1:3] == ["talk_over", did[2]] and did[2].startswith("talk_again")
    assert [round(t - body.began - n * 0.06, 1) for t, n in zip(body.at, (3, 11, 15))] == [0, 0, 0]
    assert set(talk(1.0, text="Good morning.")) == set(GESTURES)


def test_the_same_one_does_not_come_back_at_once_with_the_other_hand():
    did = talk(1.0, text="Again and again and again.")
    again = [n for n, name in enumerate(did) if "again" in name]
    assert len(again) > 2 and all(b - a > 2 for a, b in zip(again, again[1:]))


def test_a_busy_body_is_left_alone_and_asked_again_later():
    body = Body()
    body.busy = True
    assert talk(0.1, body) == []
    body.busy = False
    assert talk(0.1, body)


def test_interrupted_his_arms_come_down():
    did = talk(0.5, Body(takes_s=0.3), cut_after=0.1)
    assert len(did) == 2 and did[1] == "stand"


def test_interrupted_between_two_gestures_he_does_nothing_more(monkeypatch):
    monkeypatch.setattr(hands, "PAUSE_S", (0.3, 0.3))
    assert len(talk(0.5, cut_after=0.2)) == 1


def test_the_gesture_in_his_words_comes_when_he_gets_there_and_the_small_ones_after_it():
    body, t0 = Body(takes_s=0.15), time.monotonic()
    did = talk(0.6, body, show=("👋", 0.2), timed="Yes. Hello.", word_s=0.2)
    assert did[0].startswith("wave_") and set(did[1:]) <= set(GESTURES) and len(did) > 1
    assert 0.2 < body.at[0] - t0 < 0.35 and body.at[1] - body.at[0] > 0.15  # not even asked for before
    assert talk(0.05, Body(takes_s=0.2), show=("👏",)) == ["clap"]  # also with one word
    did = talk(0.2, show=("👍",))
    assert did[0] == "nod" and did[1] in GESTURES


def test_interrupted_the_arm_he_waves_with_comes_down():
    assert talk(0.4, Body(takes_s=0.3), cut_after=0.1, show=("👏",)) == ["clap", "stand"]
    assert talk(0.4, cut_after=0.1, show=("👋", 0.2)) == []  # he did not get that far


@pytest.mark.parametrize("sign, words, move", [
    ("👋", "Goodnight, everybody.", "goodbye"),
    ("👋", "Welcome home. Did you sleep?", "welcome"),
    ("👋", "Hello, all of you.", "wave_both"),
    ("👋", "Hello. It is late, and I would rather sleep.", "wave_"),  # only the sentence that he shows it with
    ("✋", "Slowly. There is no hurry.", "calm_down"),
    ("✋", "Wait.", "stop_hand_")])
def test_a_sign_stands_for_the_gesture_that_fits_his_words(sign, words, move):
    did, = talk(0.05, Body(takes_s=0.2), show=(sign,), timed=words, word_s=0.02)
    assert did.startswith(move) and (did != "wave_both" or move == did)


def test_the_words_behind_a_sign_come_a_moment_after_it():
    body, words = Body(), []

    async def run() -> None:
        h = Hands(body, lambda: 0.0)
        h.begin(words)
        h.show("👋")
        await asyncio.sleep(0.2)
        assert not body.did
        words.append(("Goodbye.", time.monotonic()))
        await h._chosen
        h.show("🤫")  # for this one there is nothing to wait for
        await asyncio.sleep(0.04)
        assert body.did == ["goodbye", "hush"]

    asyncio.run(run())


def shown(signs: str, learns: set[str] = frozenset()) -> list[str]:
    """What his arms do for these signs, one after the other."""
    body = Body(takes_s=0.001)

    async def run() -> None:
        h = Hands(body, lambda: 0.0, learns=lambda: learns)
        for sign in signs:
            h.show(sign)
            if h._chosen:
                await h._chosen

    asyncio.run(run())
    return body.did


def test_the_same_sign_once_more_is_another_gesture():
    did = shown("👋" * 12)
    assert len(did) == 12 and all(a != b for a, b in zip(did, did[1:])) and len({*did}) == 3
    assert shown("👏" * 2) == ["clap"] * 2  # there is only one


def test_a_gesture_that_he_falls_with_is_none_to_talk_with():
    assert shown("🤷" * 3, learns={"shrug"}) == ["scratch_head"] * 3
    assert shown("🤫", learns={"hush"}) == []


def test_every_sign_stands_for_moves_that_go_by_the_way():
    moves = {move for _, *moves in hands.SIGNS.values() for move in moves} | {m for by in hands.RATHER.values() for m in by}
    tags = {move: json.loads((SHIPPED / f"{move}.json").read_text())["tags"] for move in moves - {"nod"}}
    assert all("arms" in of and "legs" not in of for of in tags.values()) and hands.RATHER.keys() <= hands.SIGNS.keys()


def test_a_gesture_in_his_words_is_no_reason_to_break_off_a_move():
    body = Body()
    body.busy = True
    assert talk(0.2, body, show=("👏",)) == []


def test_a_pose_that_somebody_gave_him_is_left_alone():
    assert talk(0.3, show=("👋",), posed=True) == []


def test_while_he_says_that_he_stands_still_he_does():
    """"Simon did not say it.", and both his arms moved (2027-01-01)."""
    assert not talk(0.3, text="Simon did not say it.") and not talk(0.3, text="I will stand still until you say green light.")
    assert talk(0.3, text="Simon said it, and I still like it.")


def test_turned_off_he_keeps_still(monkeypatch):
    monkeypatch.setattr(hands, "ON", False)
    assert talk(0.2, show=("👋",)) == []
