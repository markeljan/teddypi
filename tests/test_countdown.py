"""Counting down by the clock: what he understands of it, when his mind hands it over, and each word on its second."""

import asyncio
import time
from datetime import datetime

import numpy as np
import pytest
from fake_eleven import pcm
from test_voice_talk import ask, house, soon  # noqa: F401

from teddypi.core.client import BodyClient
from teddypi.mind import tools
from teddypi.mind.loop import Mind
from teddypi.mind.memory import memory
from teddypi.voice import countdown

RATE = 24_000


@pytest.mark.parametrize("do, first, after", [
    ("countdown 10", 10, []), ("count down from ten aloud", 10, ["aloud"]), ("countdown 10, then dance", 10, ["dance"]),
    ("count_down 5 and dance", 5, ["dance"]), ("countdown", 10, []), ("count down the last minute", 60, []),
    ("countdown(seconds=20)", 20, []), ("count down from 10 to midnight, say Hello, then dance", 10,
                                        ["to midnight", "say Hello", "dance"])])
def test_what_he_is_to_count(do, first, after):
    assert (countdown.read(do)[0], [part.strip() for part in countdown.read(do)[1]]) == (first, after)


def test_what_is_no_countdown():
    assert not any(map(countdown.read, ("dance", "count your squats", "squat 10")))
    assert countdown.spelled("Ten, nine, eight. Happy New Year.") == (10, "Happy New Year.")
    assert not any(map(countdown.spelled, ("One, two, three.", "Ten, and here we go.", "Three candles.", "")))


def test_a_long_one_only_says_the_tens_first():
    assert countdown.numbers(60) == [60, 50, 40, 30, 20, *range(10, 0, -1)]
    assert countdown.numbers(20) == [*range(20, 0, -1)]


def test_each_word_on_its_second():
    quiet, long = bytes(RATE), pcm(1.4)  # half a second of nothing before a word, and one that takes too long
    sound = countdown.sound({0: quiet + pcm(0.3) + quiet, 1: long, 2: pcm(0.5)}, RATE)

    def loud(a: float, b: float) -> np.ndarray:
        return np.abs(sound[round(a * RATE):round(b * RATE)].astype(int)) > 1000
    assert loud(0.02, 0.3).all() and not loud(0.4, 1).any()
    assert loud(1.02, 1.9).all() and abs(sound[2 * RATE - 1]) < 100  # it is out of the way when the next one comes
    assert loud(2.02, 2.5).all() and len(sound) < 2.6 * RATE


@pytest.fixture
def asks(monkeypatch):
    """asks("21:40", "Count down with us!", do="countdown 10", ...): what he is told, and what is noted after it."""
    monkeypatch.setattr(BodyClient, "moves", lambda self: [{"name": n} for n in ("clap", "dance", "macarena")])

    def ask(at, said, **args):
        now = datetime.fromisoformat(f"2026-12-31T{at}").timestamp()
        monkeypatch.setattr("teddypi.mind.tools.time.time", lambda: now)
        memory().event("heard", said, {"to_me": True}, 1, now - 2)
        told = tools.remember(**args)
        return told, [(f"{datetime.fromtimestamp(n['due']):%m-%d %H:%M:%S}", n["does"], n["say"])
                      for n in memory().notes(("promise",)) if n["due"]]
    return ask


NEW_YEAR = "01-01 00:00:00"


@pytest.mark.parametrize("args", [
    {"do": "countdown 10", "remind_at": "00:00"}, {"do": "count down from ten aloud", "remind_at": "23:59 tonight"},
    {"do": "countdown 10", "remind_at": "midnight", "say": "Happy New Year."}, {"do": "countdown 10"},
    {"do": "countdown 10, then say Happy New Year", "remind_at": "2026-12-31T00:00"},
    {"remind_at": "23:59:50", "say": "Ten. Nine. Eight. Seven. Six. Five. Four. Three. Two. One. Happy New Year."}])
def test_count_down_to_midnight(asks, args):
    """However he writes it down."""
    told, noted = asks("21:40", "Teddy, count down to midnight with us.", **args)
    assert noted == [(NEW_YEAR, "countdown 10", "Happy New Year.")]
    assert "from ten by yourself" in told and "over at midnight" in told and 'say "Happy New Year."' in told


def test_what_comes_after_it_can_be_said_later(asks):
    asks("21:40", "Count down to midnight with us.", do="countdown 10", remind_at="00:00")
    assert asks("21:41", "And then dance!", do="dance", remind_at="00:00")[1] == [
        (NEW_YEAR, "countdown 10 then dance", "Happy New Year.")]
    assert asks("21:42", "And wish everybody a happy new year.", remind_at="23:59", say="Happy New Year, everybody.")[1] == [
        (NEW_YEAR, "countdown 10 then dance", "Happy New Year, everybody.")]
    n = next(n["id"] for n in memory().notes(("promise",)))
    told, noted = asks("21:43", "Do the macarena instead.", changes=n, do="macarena")
    assert noted == [(NEW_YEAR, "countdown 10 then macarena", "Happy New Year, everybody.")] and "do `macarena`" in told
    assert "none of your moves" in asks("21:44", "No, juggle.", changes=n, do="countdown 10, then juggle", remind_at="00:00")[0]


def test_other_times(asks):
    assert asks("21:40", "At midnight, wish everybody a happy new year, and dance.", do="dance",
                say="Happy New Year, everybody.", remind_at="2026-12-31T23:59")[1] == [
        (NEW_YEAR, "dance", "Happy New Year, everybody.")]
    tools.forget("n1")
    assert asks("21:50", "Count down to ten o'clock, and then clap.", do="countdown 5, then clap", remind_at="22:00")[1] == [
        ("12-31 22:00:00", "countdown 5 then clap", "")]
    assert ("12-31 23:50:00", "", "Open the bottle.") in asks("21:51:20", "Remind us at ten to midnight to open the bottle.",
                                                              remind_at="23:50", say="Open the bottle.")[1]
    assert ("12-31 21:54:20", "countdown 3", "") in asks("21:52:20", "In two minutes count down from three.", do="countdown 3",
                                                         remind_at="2 minutes")[1]
    assert "you say the numbers" in asks("21:53", "Count down from ten.", do="countdown 10")[0]


def test_his_mind_begins_early_with_it():
    """It hands over a countdown some seconds before its first number, and a wish for midnight, too. Anything else in time."""
    said, now = [], datetime(2026, 12, 31, 23, 50).timestamp()
    mem, midnight = memory(), datetime(2027, 1, 1).timestamp()
    mind = Mind(lambda p: said.append(p["text"]) or True, mem)
    for text, does, say in (("count", "countdown 10 then dance", "Happy New Year."), ("wish", "", "Happy New Year, Sam."),
                            ("tea", "", "The tea."), ("dance", "dance", "")):
        mem.note(text, "promise", due=midnight, say=say, does=does, t=now)
    for at, new in ((-60, []), (-16, []), (-14.5, ["count"]), (-6, []), (-4, ["wish"]), (-1, []), (0.5, ["tea", "dance"]),
                    (3, [])):
        said.clear()
        mind.remind(midnight + at)
        assert sorted(said) == sorted(new), at
    assert not [n for n in mem.notes(("promise",)) if n["due"]]


# ---- the whole service, on a simulated body ----------------------------------------------------------------------------

def counts(h, monkeypatch, does: str, in_s: float, say: str = "Happy New Year."):
    """He is to be through with it in so many seconds. Each number lasts 0.1 s here, and his wish 0.1 s, too."""
    due = time.time() + in_s
    monkeypatch.setattr(countdown, "ahead", lambda p: 9)
    return due, asyncio.create_task(asyncio.to_thread(h.hub.remind, {
        "id": "n1", "text": "", "say": say, "every": "", "wake": False, "does": does, "due": due, "t": time.time() - 60}))


def test_he_counts_down_by_the_clock_and_dances(house, monkeypatch, caplog):  # noqa: F811
    """Nobody has talked to him, and there is no conversation. Somebody talks beside it, and he goes on."""
    caplog.set_level("INFO")

    async def run():
        async with house() as h:
            due, done = counts(h, monkeypatch, "countdown 3 then bow", 4.5)
            heard_t = time.monotonic() + due - time.time()
            await soon(lambda: h.played, 3)
            assert abs(time.time() - (due - 3 - 0.13)) < 0.1  # so long it takes to the air
            assert abs(len(h.played[0]) / RATE - 3.15) < 0.05  # three, two, one and his wish, in one piece
            assert "Three. Two. One. Happy New Year." in h.hub.live.last_lines
            h.hub.reads("What a night this has been, everybody!")
            h.hub.reads("What a night this has been, everybody!", paused=True)
            await asyncio.sleep(1)
            assert h.hub.audio.talking and not h.hub.body_now().busy and h.hub.audio.voice_until > heard_t
            await done
            assert time.time() > due
            await soon(lambda: h.hub.body_now().move == "bow", 3)
            assert "counted down from three" in h.hub.rang[1] and "begun `bow`" in h.hub.rang[1]
    asyncio.run(run())


@pytest.mark.parametrize("word", ["Stop.", "Wait."])
def test_a_stop_ends_the_countdown(house, monkeypatch, word):  # noqa: F811
    async def run():
        async with house() as h:
            _, done = counts(h, monkeypatch, "countdown 3 then bow", 4.5)
            await soon(lambda: h.played, 3)
            await asyncio.sleep(0.9)
            h.hub.reads(word)
            await asyncio.sleep(0.3)
            assert not h.hub.audio.speaker.queue and time.monotonic() > h.hub.audio.speaker.until
            assert await done
            await asyncio.sleep(0.5)
            assert h.hub.body_now().move != "bow" and not h.hub.rang[1]
    asyncio.run(run())


def test_he_counts_down_in_a_conversation(house, monkeypatch):  # noqa: F811
    """What he would answer just before it nobody hears, and he knows afterwards what he has done."""
    async def run():
        async with house() as h:
            await ask(h, "Hello, Teddy.", lambda e: e.speaks("Hello.", 0.3))
            await soon(lambda: not h.hub.audio.talking)
            due, done = counts(h, monkeypatch, "countdown 3", 6)
            await asyncio.sleep(due - 3 - 1.5 - time.time())  # he is to begin in a second and a half
            n = len(h.played)
            await h.eleven.speaks("What a fine evening this is.", 1.0)
            await asyncio.sleep(0.5)
            assert len(h.played) == n
            await soon(lambda: len(h.played) > n)
            h.hub.reads("Three, two, one!")  # they count along
            h.hub.reads("Three, two, one!", paused=True)
            h.hub.reads("Teddy, look at the sky!", paused=True)
            assert await done and time.time() > due
            told = [m["text"] for m in h.eleven.got if m.get("type") == "contextual_update"]
            assert "<said>You just said aloud: Three. Two. One. Happy New Year.</said>" in told
            await soon(lambda: any("counted down from three and said" in m.get("text", "") for m in h.eleven.got))
            assert not any("look at the sky" in m.get("text", "") for m in h.eleven.got if m.get("type") == "user_message")
    asyncio.run(run())


def test_too_late_for_the_numbers(house, monkeypatch):  # noqa: F811
    """He was switched off at midnight. Whoever switches him on again hears his wish, and no numbers."""
    async def run():
        async with house() as h:
            _, done = counts(h, monkeypatch, "countdown 10 then bow", -30)
            assert await done and h.eleven.read_out == ["Happy New Year."]
            await soon(lambda: h.hub.body_now().move == "bow", 3)
            h.eleven.read_out.clear()
            due, done = counts(h, monkeypatch, "countdown 10", 2.5)  # asked for it in the last moment: two, one ...
            assert await done and h.hub.live.last_lines[-1] == "Two. One. Happy New Year."
    asyncio.run(run())
