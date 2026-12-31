"""Counting down by the clock: what he understands of it, when his mind hands it over, and each word on its second."""

import asyncio
import threading
import time
from datetime import datetime

import numpy as np
import pytest
from fake_eleven import pcm
from test_voice_talk import ask, house, soon  # noqa: F401
from test_voice_talk import said as he_said

from teddypi.core.client import BodyClient
from teddypi.mind import tools
from teddypi.mind.loop import Mind
from teddypi.mind.memory import memory
from teddypi.voice import countdown
from teddypi.voice.talk import ON_IT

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
    can = "call_me", "chicken_dance", "clap", "dance", "macarena", "push_ups", "take", "thank_you", "what_time"
    monkeypatch.setattr(BodyClient, "moves", lambda self: [{"name": n} for n in can])

    def ask(at, said, **args):
        now = datetime.fromisoformat(f"2026-12-31T{at}").timestamp()
        monkeypatch.setattr("teddypi.mind.tools.time.time", lambda: now)
        memory().event("heard", said, {"to_me": True}, 1, now - 2)
        told = tools.remember(**args)
        return told, [(f"{datetime.fromtimestamp(n['due']):%m-%d %H:%M:%S}", n["does"], n["say"])
                      for n in memory().notes(("promise",)) if n["due"]]
    return ask


NEW_YEAR = "01-01 00:00:00"


@pytest.mark.parametrize("said, at, do", [
    ("Teddy, take a picture of all of us in ten seconds.", "10 seconds", "picture"),
    ("Give us half a minute, then take a photo.", "30 seconds", "picture"),
    ("Take a picture in ten!", "10 seconds", "picture"), ("Take a selfie of us at midnight.", "midnight", "picture"),
    ("Now, in twenty seconds, take a picture of us.", "20 seconds", "picture"),
    ("Count down to midnight with us, and take a picture then.", "midnight", "picture"),
    ("Take a picture of us on the count of three!", "5 seconds", "countdown 3 then picture"),
    ("Take a photo with a countdown.", "5 seconds", "countdown 3 then picture"),
    ("Count down from five and take our picture.", "7 seconds", "countdown 5 then picture")])
def test_a_picture_at_a_certain_time(said, at, do):
    assert tools.picture_at(said) == {"remind_at": at, "do": do}


@pytest.mark.parametrize("said", [
    "Take a picture of us.", "Take a picture of the three of us.", "Take a picture in a second.", "Take three pictures.",
    "Film us for ten seconds.", "Take a video of us in ten seconds.", "Pose for a picture in ten seconds.",
    "What was on the picture that you took at midnight?", "Look at the picture on the wall.",
    "Remind me to take a picture of the cake in ten minutes.", "It's five to midnight, take a picture of us!",
    "In five minutes we have to leave, so take a picture of us.", "Take a picture of the countdown on TV.",
    "We leave in ten minutes. Take a picture of us now."])
def test_and_one_right_now(said):
    assert not tools.picture_at(said)


def test_another_one():
    assert tools.picture_at("Another one, on three!", True)["do"] == "countdown 3 then picture"
    assert tools.picture_at("And one more in ten seconds.", True)["remind_at"] == "10 seconds"
    assert not tools.picture_at("Another one, on three!")  # of what?


def test_what_is_noted_for_a_picture(asks):
    ten = "Take a picture of us in ten seconds."
    told, noted = asks("14:05", ten, do="see", remind_at="10 seconds")
    assert noted == [("12-31 14:05:10", "countdown 3 then picture", "")] and "The picture is not taken yet." in told
    _, noted = asks("14:05", "At noon take a picture of my plant.", do="take a picture", remind_at="12:00", every="day")
    assert noted[-1] == ("01-01 12:00:00", "picture", "")  # nobody has to smile
    for said, args in (("Count down to midnight with us.", {"do": "countdown 10"}), ("And then dance.", {"do": "dance"}),
                       ("And take a picture of us then.", {"do": "picture"})):
        _, noted = asks("21:40", said, remind_at="00:00", **args)
    assert noted[-1] == (NEW_YEAR, "countdown 10 then picture then dance", "Happy New Year.")


@pytest.mark.parametrize("said, args, noted", [
    ("Okay everybody, squeeze in. Teddy, take a picture of us on three!",  # what his model made of it
     {"do": "picture", "remind_at": "3 seconds", "say": "Picture, in three seconds."},
     ("12-31 14:05:05", "countdown 3 then picture", "")),
    ("Count down from three, say cheese and take a picture of us.",
     {"do": "countdown 3", "remind_at": "3 seconds", "say": "Cheese."},
     ("12-31 14:05:05", "countdown 3 then picture", "Cheese.")),
    ("Take a picture of us in ten seconds.",
     {"text": "Take a picture of everyone.", "remind_at": "10 seconds", "say": "Smile."},
     ("12-31 14:05:10", "countdown 3 then picture", "")),
    ("Count down to midnight with us, and then take a picture.",
     {"do": "countdown 10", "remind_at": "23:59:50", "say": "Happy New Year."},
     (NEW_YEAR, "countdown 10 then picture", "Happy New Year.")),
    ("Take a picture of us in ten seconds, and remind me at six to call Kim.",
     {"text": "Call Kim.", "remind_at": "18:00", "say": "Call Kim."}, ("12-31 18:00:00", "", "Call Kim.")),
    ("Remind me to take a picture of the cake in ten minutes.",
     {"text": "Take a picture of the cake.", "remind_at": "10 minutes", "say": "The cake wants its picture taken."},
     ("12-31 14:15:00", "", "The cake wants its picture taken."))])
def test_their_words_count_and_not_what_he_makes_of_them(asks, said, args, noted):
    assert asks("14:05", said, **args)[1] == [noted]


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


@pytest.mark.parametrize("said, does", [
    ("And then dance.", "dance"), ("Dance after that, please!", "dance"), ("Okay, and after it do the macarena!", "macarena"),
    ("Then take a picture of us.", "picture"), ("And then we all clap.", "clap"), ("And then?", ""), ("Dance.", ""),
    ("Good. And then a little dance?", "dance"), ("Can you dance after the countdown?", "dance"), ("Then we go to bed.", ""),
    ("And a picture after that!", "picture"), ("And then count to three.", ""), ("Okay then, thank you.", ""),
    ("And then we take a walk.", ""), ("And then don't dance.", ""), ("And then no dance.", ""), ("Who dances after that?", ""),
    ("And then what time is it?", ""), ("And at midnight you dance.", "dance"), ("Call me at midnight.", "")])
def test_he_only_says_that_he_will_do_it_afterwards(asks, said, does):
    asks("21:40", "Count down to midnight with us.", do="countdown 10", remind_at="00:00")
    told, noted = tools.then_too(said), [n["does"] for n in memory().notes(("promise",))]
    assert noted == ["countdown 10" + f" then {does}" * bool(does)] and told.startswith("Noted as") == bool(does)
    assert tools.then_too(said) == tools.NOTED_SO * bool(does)  # once is enough
    asks("21:50", "And then dance.", text="Dance.")  # by now it is about something else
    assert not tools.then_too("And then clap.")


@pytest.mark.parametrize("said, does", [
    ("And dance after the countdown.", "countdown 10 then dance"), ("No countdown, just dance.", "dance"),
    ("Dance, and don't forget the count!", "countdown 10 then dance"), ("Don't count. Dance.", "dance")])
def test_the_countdown_stays_unless_they_do_not_want_it(asks, said, does):
    asks("21:40", "Count down to midnight with us.", do="countdown 10", remind_at="00:00")
    assert asks("21:41", said, changes="n1", do="dance")[1] == [(NEW_YEAR, does, "Happy New Year.")]


@pytest.mark.parametrize("do, does", [
    ("countdown 10, then the chicken dance", "countdown 10 then chicken_dance"), ("take a picture of us", "picture"),
    ("countdown 10, then we dance", "countdown 10 then dance"), ("dance, then take a picture", "picture then dance"),
    ("countdown 10, then take a photo", "countdown 10 then picture"), ("take a picture, then clap", "picture then clap"),
    ("take", "take"), ("push-ups", "push_ups")])
def test_taking_a_picture_is_not_the_move_take(asks, do, does):
    assert tools._to_do(do) == does


def test_he_thinks_aloud_in_what_he_is_to_say(asks):
    """"Dance next, then. Fine." would have been his wish for the new year."""
    asks("21:40", "Count down to midnight with us.", do="countdown 10", say="Happy New Year, Sam.")
    _, noted = asks("21:41", "And then dance.", do="countdown 10, then dance", remind_at="00:00", say="Dance next, then. Fine.")
    assert noted == [(NEW_YEAR, "countdown 10 then dance", "Happy New Year, Sam.")]
    _, noted = asks("21:42", "No, count down and shout Prosit Neujahr!", do="countdown 10", remind_at="00:00",
                    say="Prosit Neujahr!")
    assert noted == [(NEW_YEAR, "countdown 10 then dance", "Prosit Neujahr!")]


def test_what_he_would_say_at_the_new_year(asks):
    _, noted = asks("21:40", "And then dance.", do="countdown 10, then dance", remind_at="00:00", say="Dance next, then. Fine.")
    assert noted == [(NEW_YEAR, "countdown 10 then dance", "Happy New Year.")]


def test_nobody_has_spoken_of_counting(asks):
    """For midnight he adds a countdown by himself, 6 of 6 times: fine, on that one evening."""
    told, noted = asks("21:40", "At eight tomorrow you wish Kim a happy birthday, and then you dance.",
                       do="countdown 10, then dance", remind_at="tomorrow 08:00", say="Happy birthday, Kim.")
    assert noted == [("01-01 08:00:00", "dance", "Happy birthday, Kim.")] and "count" not in told
    memory().event("said", "Shall I count down to it?", {}, 1, datetime(2026, 12, 31, 21, 41).timestamp())
    _, noted = asks("21:42", "Yes, and for Anna on Saturday at nine.", do="countdown 5", remind_at="2027-01-02 09:00",
                    say="Happy birthday, Anna.")
    assert noted[-1] == ("01-02 09:00:00", "countdown 5", "Happy birthday, Anna.")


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
    memory().note("To count", "promise", due=due, say=say, does=does)
    return due, asyncio.create_task(asyncio.to_thread(h.hub.remind, memory().notes(("promise",))[-1]))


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
            await h.eleven.speaks("Counting on my own. Nearly there.", 0.5)  # nor afterwards: by then it is out of date
            h.hub.reads("Three, two, one!")  # they count along
            h.hub.reads("Three, two, one!", paused=True)
            h.hub.reads("Teddy, look at the sky!", paused=True)
            assert await done and time.time() > due
            told = [m["text"] for m in h.eleven.got if m.get("type") == "contextual_update"]
            assert "<said>You just said aloud: Three. Two. One. Happy New Year.</said>" in told
            await soon(lambda: any("counted down from three and said" in m.get("text", "") for m in h.eleven.got))
            assert len(h.played) == n + 1
            await ask(h, "Four, three, two, one!", lambda e: e.speaks("Three. Two. One. Happy New Year, Sam.", 1.5))
            await asyncio.sleep(0.8)
            assert not h.hub.audio.talking  # his voice has heard them only now, and went on with it
            await ask(h, "Happy New Year, Teddy!", lambda e: e.speaks("Happy New Year, Kim.", 0.5))
            await soon(lambda: he_said()[-1:] == ["Happy New Year, Kim."])
            assert not {"What a fine evening this is.", "Counting on my own. Nearly there."} & {*he_said()}
            assert not any("look at the sky" in m.get("text", "") for m in h.eleven.got if m.get("type") == "user_message")
    asyncio.run(run())


def test_what_he_only_says_that_he_will_do_after_it_is_noted(house):  # noqa: F811
    """And what he wants to do at once, too: "The dance comes after the countdown.", he said, and danced (2026-12-31)."""
    async def run():
        async with house() as h:
            def does():
                return [n["does"] for n in memory().notes(("promise",)) if n["due"]]

            async def notes(e):
                await e.calls("remember", do="countdown 10", remind_at="midnight", say="Happy New Year.", text="To count.")
                await e.speaks("Then I will count.", 0.3)
            await ask(h, "Count down to midnight with us.", notes)
            await soon(lambda: not h.hub.audio.talking)
            await asyncio.sleep(1.8)
            await ask(h, "And then clap, Teddy.", lambda e: e.speaks("No. My hands are cold.", 0.3))
            await soon(lambda: not h.hub.audio.talking)
            await asyncio.sleep(1.8)
            assert does() == ["countdown 10"]
            await ask(h, "And then dance with us!", lambda e: e.speaks("I will dance once the year has turned.", 0.3))
            await soon(lambda: does() == ["countdown 10 then dance"])
            await soon(lambda: any("and do `dance`" in m.get("text", "") for m in h.eleven.got))
            await asyncio.sleep(1.8)

            async def at_once(e):
                assert "and do `macarena`" in (await e.calls("act", move="macarena", after=True))["result"]["result"]
                assert (await e.calls("think", task="Arrange it."))["result"]["result"] == tools.NOTED_SO
                await e.speaks("And then the macarena.", 0.3)
            await ask(h, "And after that do the macarena!", at_once)
            await asyncio.sleep(1.5)
            assert does() == ["countdown 10 then macarena"] and not h.hub.body_now().busy
            await ask(h, "Okay, then clap your hands, Teddy.", lambda e: e.calls("act", move="clap"))
            await soon(lambda: h.hub.body_now().busy)
            assert not h.hub.live.talk.to_count  # what comes now comes after the clapping
            assert not any("nothing has begun" in m.get("text", "") for m in h.eleven.got)
    asyncio.run(run())


def test_after_a_stop_he_knows_that_it_is_over(house, monkeypatch):  # noqa: F811
    """"Still counting.", he said."""
    async def run():
        async with house() as h:
            await ask(h, "Hello, Teddy.", lambda e: e.speaks("Hello.", 0.3))
            await soon(lambda: not h.hub.audio.talking)
            _, done = counts(h, monkeypatch, "countdown 3 then bow", 5)
            await soon(lambda: h.hub.counts_until > time.monotonic(), 5)
            await asyncio.sleep(0.9)
            h.hub.reads("Stop.")
            h.hub.reads("Stop.", paused=True)
            await soon(lambda: any("Stop. <senses>You are quiet now" in m.get("text", "")
                                   and "your countdown is over" in m["text"] for m in h.eleven.got), 4)
            assert await done
    asyncio.run(run())


def test_called_off_in_the_last_moment(house, monkeypatch):  # noqa: F811
    """His mind has given it to him already."""
    async def run():
        async with house() as h:
            _, done = counts(h, monkeypatch, "countdown 3 then bow", 6)
            await asyncio.sleep(0.3)
            memory().end([int(memory().notes(("promise",))[-1]["id"][1:])])
            assert await done and not h.played and not h.hub.rang[1]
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


@pytest.fixture
def camera(monkeypatch):
    """When he has taken a picture, and which are kept."""
    taken, kept = [], []
    monkeypatch.setattr(BodyClient, "_tool_see", lambda self, eye="head": taken.append(time.time()) or {
        "eye": eye, "age_s": 0.0, "jpeg": b"jpeg"})
    monkeypatch.setattr("teddypi.voice.talk.models.ask",
                        lambda text, *a, **k: "Two people, and a cat." if ON_IT in text else "")
    monkeypatch.setattr("teddypi.voice.talk.pictures.keep", lambda jpeg, eye, seen, mp4=b"": kept.append((eye, seen, mp4)))
    return taken, kept


def test_he_counts_down_to_a_picture(house, camera):  # noqa: F811
    """The voice would film the next five seconds."""
    async def run():
        taken, kept = camera
        async with house() as h:
            mind = Mind(h.hub.remind)
            threading.Thread(target=mind.run, daemon=True).start()

            async def then(e) -> None:
                got = (await e.calls("see", eye="head", film=5, keep=True))["result"]
                assert got["ok"] and "The picture is not taken yet." in got["result"]
                assert "already" in (await e.calls("see", eye="head", keep=True))["result"]["now"]  # in the same breath
                await e.speaks("In five seconds. Look at me.", 0.5)
            await ask(h, "Teddy, take a picture of all of us in five seconds.", then)
            note = memory().notes(("promise",))[0]
            assert note["does"] == "countdown 3 then picture" and not taken
            await soon(lambda: kept, 9)
            assert 0 <= taken[0] - note["due"] < 0.2 and len(taken) == 1
            assert "Three. Two. One." in h.hub.live.last_lines and abs(len(h.played[-1]) / RATE - 0.09) < 0.01  # click
            assert kept == [("head", "Two people, and a cat.", b"")]
            await soon(lambda: any("On it: Two people" in m.get("text", "") for m in h.eleven.got), 5)
            assert any("counted down from three and taken the picture" in m.get("text", "") for m in h.eleven.got)
            mind.close()
    asyncio.run(run())


@pytest.mark.parametrize("words_first", [False, True])
@pytest.mark.parametrize("says, heard", [
    ("Hold it up. Three. Two. One. I am waiting to see it.", ["Hold it up."]), ("Three. Two. One.", []),
    ("One minute. I will count the last three.", ["One minute. I will count the last three."])])
def test_no_number_before_it_is_time(house, words_first, says, heard):  # noqa: F811
    async def run():
        async with house() as h:
            h.eleven.words_first = words_first

            async def then(e) -> None:
                assert "no number yet" in (await e.calls("remember", do="picture", remind_at="1 minute"))["result"]["result"]
                await e.speaks(says, 1.5)
            await ask(h, "Teddy, take a picture of me and my cake in one minute.", then)
            await asyncio.sleep(0.8)
            assert h.hub.audio.talking == ([says] == heard)  # else he is quiet long before it is over
            await soon(lambda: not h.hub.audio.talking)
            await soon(lambda: he_said() == heard)
            await h.somebody_says("Now count from three.", lambda e: e.speaks("Three. Two. One.", 0.4))
            await soon(lambda: he_said()[-1:] == ["Three. Two. One."])
    asyncio.run(run())


def test_a_picture_at_midnight_and_then_he_dances(house, camera, monkeypatch):  # noqa: F811
    """Nobody has talked to him for a while."""
    async def run():
        (taken, kept), tilts, see = camera, [], BodyClient._tool_see
        async with house() as h:
            monkeypatch.setattr(BodyClient, "_tool_see", lambda self, eye="head": (
                tilts.append(round(h.hub.body_now().head[1])) or see(self, eye)))
            due, done = counts(h, monkeypatch, "countdown 3 then picture then bow", 4.5)
            assert await done and tilts[0] > 25  # at their faces
            await soon(lambda: h.hub.body_now().move == "bow", 3)
            assert 0.05 < taken[0] - due < 0.6  # when he has said his wish
            await soon(lambda: kept, 3)
            assert "taken the picture and begun `bow`" in h.hub.rang[1] and "`bow` goes on until it is done" in h.hub.rang[1]
            await soon(lambda: not h.hub.looks_up, 10)
    asyncio.run(run())
