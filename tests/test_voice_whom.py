"""Whom was that said to (src/teddypi/voice/whom.py)? With stand-ins for Google's quick one and the `claude` held open."""
import asyncio
import re
import time
from types import SimpleNamespace

import pytest
from test_voice_talk import ask, camera, house, said, soon  # noqa: F401

from teddypi.mind import accounts, models, soul
from teddypi.mind.memory import memory
from teddypi.mind.models import Route
from teddypi.voice import eleven, games, whom
from teddypi.voice.audio import NEVER

OPUS, QUICK = Route("claude", "claude-opus-5-6", "low"), Route("gemini", "gemini-decision-2")


@pytest.fixture
def judge(monkeypatch):
    """`says`: how likely a line is for him that has these words in it; any other line is. `guess`: the same from the quick one,
    who is there only when a test has put something in there."""
    j = SimpleNamespace(says={}, takes_s=0.02, asked=[], made=[], fails="", guess={}, guessed=[], stuck="")

    class Open:
        def __init__(self, route, system) -> None:
            assert system == soul.role("whom")
            self.route, self.asked, self.closed = route, 0, False
            j.made.append(self)

        async def start(self) -> None:
            if j.fails == "to start":
                raise FileNotFoundError("claude")

        async def ask(self, text, timeout) -> str:
            assert not self.closed and timeout > 1
            self.asked += 1
            j.asked.append(text)
            await asyncio.sleep(j.takes_s)
            if j.fails:
                raise RuntimeError(j.fails)
            return str(next((n for words, n in j.says.items() if words in text.splitlines()[-1]), 90))

        def close(self) -> None:
            self.closed = True

    def decide(about, questions, timeout, by):
        assert by == QUICK and timeout <= 1 and "Answer with one number" not in about
        j.guessed.append(about)
        if j.stuck:
            models.health.failed(by, j.stuck)
            raise models.NoModel(j.stuck)
        n = next((n for words, n in j.guess.items() if words in about.splitlines()[-1]), 97)
        return {name: {"teddy": n / 100, "others": 1 - n / 100} for name in questions}

    pick = models.pick
    monkeypatch.delenv("TEDDYPI_MODEL_WHOM", raising=False)
    monkeypatch.setattr(models, "Open", Open)
    monkeypatch.setattr(models, "decide", decide)
    monkeypatch.setattr(models, "health", models._Health())
    monkeypatch.setattr(whom, "SETTLED_S", 0)
    there = {"whom": lambda: OPUS, "decide": lambda: QUICK if j.guess else None}
    monkeypatch.setattr(models, "pick", lambda job: pick(job) if job not in there else (
        r if (r := there[job]()) and not models.health.resting(r) else None))
    return j


class Listener:
    """As much of a conversation as the judge needs."""

    def __init__(self) -> None:
        self.log: list = []  # "doubt", "trust", and whether he was meant
        self.cut_t, self.came = NEVER, False
        self.brain = SimpleNamespace(lately_said=lambda: ["Teddy: Good morning."])
        self.hub = SimpleNamespace(engine=SimpleNamespace(others_t=NEVER, seems_for_him=lambda text: "Teddy" in text))
        self.tasks: list[asyncio.Task] = []

    def go(self, work) -> None:
        self.tasks.append(asyncio.create_task(work))

    def doubt(self, yes) -> bool:
        self.log.append("doubt" if yes else "trust")
        return True

    def whose(self, mine) -> None:
        self.log.append(mine)

    def after_all(self) -> None:
        self.log.append("after all")


def listening(judge, scene) -> Listener:
    """Plays `scene(whom, listener)` in a conversation that has just begun."""
    async def run():
        t = Listener()
        w = whom.Whom(t)
        await w.open()
        try:
            await asyncio.wait_for(scene(w, t), 10)
        finally:
            w.close()
            for task in t.tasks:
                task.cancel()
            for e in await asyncio.gather(*t.tasks, return_exceptions=True):
                assert e is None or isinstance(e, asyncio.CancelledError), e
        return t
    return asyncio.run(run())


def test_it_is_asked_while_the_sentence_is_still_being_said(judge):
    async def scene(w, t):
        words = "Did you bring the tickets for the museum with you?".split()
        for n in range(1, len(words) + 1):
            w.reads(" ".join(words[:n]).rstrip("?"), False)
            await asyncio.sleep(0.03)
        assert [q.splitlines()[-1] for q in judge.asked] == ["Heard: Did you bring the tickets ...",
                                                             "Heard: Did you bring the tickets for the museum with ..."]
        assert judge.asked[0].splitlines()[0] == "Teddy: Good morning."  # it knows what was said before, and is told once
        assert "Teddy" not in judge.asked[1]
        w.reads(" ".join(words), True)
        await soon(lambda: len(judge.asked) == 3)
        assert judge.asked[2] == "Heard: Did you bring the tickets for the museum with you?"
        w.reads("I went to the shop", True)  # a pause for breath
        w.reads("and it was closed.", True)
        await soon(lambda: judge.asked[-1] == "Heard: I went to the shop and it was closed.")
    assert listening(judge, scene).log == []


def test_no_sentence_is_asked_about_twice(judge):
    judge.says["him"], judge.takes_s = 4, 0.1

    async def scene(w, t):
        w.reads("Where did you buy him", False)
        await soon(lambda: judge.asked)
        w.reads("Where did you buy him?", True)  # the answer is still on its way
        w.heard("Where did you buy him?")
        await soon(lambda: w.mine is False)
        w.reads("Did you really build him", False)
        await soon(lambda: t.log[-1] == "doubt")  # it is there
        w.heard("Did you really build him?")  # he knows that it is over before the second pair of ears does
        assert w.mine is False and t.log == [True, False, "doubt", False]
        w.reads("What a day.", True)
        await soon(lambda: len(judge.asked) == 3)
        assert judge.asked == ["Teddy: Good morning.\nHeard: Where did you buy him ...",
                               "Heard: Where did you buy him?\nHeard: Did you really build him ...",
                               "Heard: Did you really build him?\nHeard: What a day."]
    listening(judge, scene)


def test_after_a_line_for_somebody_else_a_clear_beginning_is_enough(judge):
    judge.takes_s = 0.2

    async def scene(w, t):
        for likely, words in ((60, "And what would you like to do today?"), (40, "So how far is it to the moon?")):
            judge.says[words[:15]], n, w.others = likely, len(judge.asked), True
            w.reads(" ".join(words.split()[:5]), False)
            await soon(lambda: len(judge.asked) == n + 1)
            w.heard(words)
            assert w.mine is None
            await soon(lambda: w.turn[0].judged)
            assert w.mine is (True if likely == 60 else None) and w.turn[0].score is None
            await soon(lambda: w.mine and w.turn[0].score == likely)
        assert t.log == [True, "after all", True]
        w.others = True
        w.reads("Tell me what you did", False)
        await soon(lambda: w.lines[0].judged)
        w.heard("Tell me what you did this morning.")
        assert w.mine and w.turn[0].score is None  # that was known before he had the words
    listening(judge, scene)


@pytest.mark.parametrize("words, likely, others, again", [
    ("What is your favourite colour?", 70, True, True), ("What is your favourite colour?", 70, False, False),
    ("What would you cook?", 35, True, False), ("Be quiet, Teddy.", 90, True, False)])
def test_used_to_talk_of_others_he_is_told_once_more_what_was_for_him(judge, words, likely, others, again):
    judge.says[words[:-1]] = likely

    async def scene(w, t):
        w.others = others
        w.heard(words)
        await soon(lambda: w.turn[0].score is not None)
        assert w.mine and t.log.count("after all") == again
    listening(judge, scene)


def test_an_answer_that_is_out_of_date_does_not_count(judge):
    judge.says["Did you see the big"], judge.takes_s = 5, 0.1

    async def scene(w, t):
        for paused in (False, True):
            w.reads("Did you see the big", False)
            await soon(lambda: w.asking)
            w.reads("Did you see the big red ball, Teddy?", paused)
            await soon(lambda: not w.asking)
            assert not t.log and w.lines[-1].score == (100 if paused else None)
            w.lines = []
    listening(judge, scene)


@pytest.mark.parametrize("words", ["Teddy, come and look at this big thing.", "Now stop that, all of you, right away."])
def test_his_name_and_stop_need_no_opinion(judge, words):
    async def scene(w, t):
        w.others = True
        for n in range(1, 9):
            w.reads(" ".join(words.split()[:n]), n == 8)
        w.heard(words)
        assert t.log == [True] and not w.others
        w.note("Teddy: Yes.")
        w.reads("What a day.", True)
        await soon(lambda: judge.asked)
        assert judge.asked == [f"Teddy: Good morning.\nHeard: {words}\nTeddy: Yes.\nHeard: What a day."]  # but it is told
    listening(judge, scene)


def test_he_is_told_before_he_has_the_words_and_told_again_when_his_name_comes_last(judge):
    judge.says["parcel"] = 3

    async def scene(w, t):
        w.reads("Did you put the parcel", False)
        await soon(lambda: t.log == ["doubt"])
        w.reads("Did you put the parcel on the table for me", False)
        await soon(lambda: len(judge.asked) == 2)
        assert t.log == ["doubt"]  # once is enough
        w.reads("Did you put the parcel on the table for me, Teddy?", True)
        w.heard("Did you put the parcel on the table for me, Teddy?")
        assert t.log == ["doubt", "trust", True, "after all"]
    listening(judge, scene)


def test_the_doubt_of_the_cues_is_put_right(judge):
    async def scene(w, t):
        w.reads("And then I thought", False)
        w.doubted()
        w.reads("And then I thought about you", False)
        await soon(lambda: t.log == ["trust"])
        w.heard("And then I thought about you and me.")
        assert t.log == ["trust", True] and w.turn[0].score is None  # that much is certain
        await soon(lambda: t.log == ["trust", True, "after all"])
    listening(judge, scene)


def test_whoever_talks_with_him_does_not_wait_and_a_late_no_silences_him(judge):
    judge.says["Rex"], judge.takes_s = 5, 0.2

    async def scene(w, t):
        w.heard("Good boy, Rex.")
        assert t.log == [True]
        await soon(lambda: t.log == [True, False])
        assert w.mine is False and w.others
        w.heard("Sit down, Rex.")
        assert w.mine is None  # now he waits
        await soon(lambda: w.mine is False)
        w.leave()  # he feels something, or it was written to him
        assert w.mine and t.log == [True, False, False]
        w.heard("Good boy, Rex.")
        w.turn_t -= whom.LATE_S
        w._be(True)
        await soon(lambda: w.turn[0].score == 5)
        assert w.mine  # by now he has said it
    listening(judge, scene)


def test_one_sentence_for_him_makes_it_his_turn(judge):
    judge.says.update({"cake": 4, "wave": 95})

    async def scene(w, t):
        w.others = True
        w.reads("I would like some cake.", True)
        w.reads("Can you wave?", True)
        w.reads("Some more", False)  # the next sentence has begun
        w.heard("I would like some cake. Can you wave?")
        await soon(lambda: w.mine is not None)
        assert w.mine and [line.score for line in w.turn] == [4, 95]
    listening(judge, scene)


def test_he_waits_a_second_and_not_longer(judge, monkeypatch):
    monkeypatch.setattr(whom, "WAIT_S", 0.2)
    judge.takes_s, judge.says["parcel"] = 0.5, 3

    async def scene(w, t):
        w.others, t0 = True, time.monotonic()
        w.heard("That was nice.")
        assert w.mine is None
        await soon(lambda: w.mine)
        assert 0.15 < time.monotonic() - t0 < 0.45 and t.log == [True]
        w.reads("Did you put the parcel", False)
        await soon(lambda: t.log == [True, "after all", "doubt"])
        w.heard("Did you put the parcel on the table?")
        await soon(lambda: w.mine is False, 0.4)  # then its beginning has to do
        assert t.log[-1] is False
    listening(judge, scene)


def test_when_nobody_can_tell_he_goes_by_the_cues_alone(judge, monkeypatch):
    async def scene(w, t):
        w.others, judge.fails = True, "You've hit your limit"
        w.heard("That was nice.")
        await soon(lambda: w.mine)  # at once, not after a second
        assert judge.made[0].closed and models.health.resting(OPUS) == "You've hit your limit"
        w.reads("Is it going to rain today or not?", True)
        w.heard("Is it going to rain today or not?")
        assert w.mine and len(judge.asked) == 1 and len(judge.made) == 1
        accounts.answered("claude")  # the plan has started again
        w.tried_t = w.judge_t = NEVER
        judge.fails = ""
        w.heard("What about tomorrow?")
        assert w.mine
        await soon(lambda: w.judge)
        w.reads("And after that?", True)
        await soon(lambda: len(judge.asked) == 2)
    listening(judge, scene)

    judge.fails = "to start"

    async def nobody(w, t):
        assert not w.judge and judge.made[-1].closed
        w.others = True
        w.heard("That was nice.")
        assert t.log == [True]
    listening(judge, nobody)


def test_after_many_questions_a_fresh_one_takes_over_and_knows_what_was_said(judge, monkeypatch):
    monkeypatch.setattr(whom, "MANY", 3)

    async def scene(w, t):
        for n, word in enumerate(("one", "two", "three", "four"), 1):
            w.reads(f"This is {word}.", True)
            await soon(lambda: len(judge.asked) == n and not w.asking)
        assert [j.asked for j in judge.made] == [3, 1] and judge.made[0].closed and not judge.made[1].closed
        assert judge.asked[3] == ("Teddy: Good morning.\nHeard: This is one.\nHeard: This is two.\nHeard: This is three.\n"
                                  "Heard: This is four.")
    listening(judge, scene)


# ---- the quick one, and Claude where it is in doubt ---------------------------------------------------------------------

def last(judge) -> str:
    return judge.guessed[-1].splitlines()[-1]


def test_in_a_talk_with_him_alone_nobody_else_is_asked(judge):
    judge.guess["elephant"] = 60

    async def scene(w, t):
        assert last(judge) == "Teddy: Good morning."  # so the line to it is open
        w.reads("How much does an elephant", False)
        await soon(lambda: w.lines[0].judged == 5)
        assert last(judge) == "Heard: How much does an elephant ..."
        w.reads("How much does an elephant weigh?", True)
        w.heard("How much does an elephant weigh?")
        await soon(lambda: w.turn[0].score == 60)
        w.note("Teddy: Five tons.")
        w.heard("And a mouse?")
        await soon(lambda: w.turn[0].score == 97)
        assert judge.guessed[-1].endswith("\n\nTeddy: Good morning.\nHeard: How much does an elephant weigh?\n"
                                          "Teddy: Five tons.\nHeard: And a mouse?")
        assert w.mine and t.log == [True, True] and len(judge.made) == 1 and not judge.asked  # Claude would be there
    listening(judge, scene)


def test_where_the_quick_one_is_sure_he_knows_it_at_once_and_only_its_doubts_go_to_claude(judge):
    judge.guess.update({"parcel": 1, "for dinner": 9, "for lunch": 20})
    judge.says.update({"for dinner": 5, "for lunch": 70})

    async def scene(w, t):
        w.reads("Did you put the parcel", False)
        await soon(lambda: t.log == ["doubt"])
        w.heard("Did you put the parcel on the table?")
        await soon(lambda: w.mine is False)
        assert w.others and not judge.asked
        await soon(lambda: w.judge)  # there are others in the room, so Claude is on its way
        w.reads("What would you cook for dinner", False)
        await soon(lambda: "for dinner ..." in last(judge) and not w.asking)
        w.reads("What would you cook for dinner tonight", False)  # with every word the doubt can end
        await soon(lambda: "tonight ..." in last(judge) and not w.asking)
        assert t.log == ["doubt", False] and not judge.asked and not w.lines[0].judged
        w.reads("What would you cook for dinner tonight?", True)
        w.heard("What would you cook for dinner tonight?")
        assert w.mine is None  # he waits
        await soon(lambda: w.mine is False)
        assert judge.asked == ["Teddy: Good morning.\nHeard: Did you put the parcel on the table?\n"
                               "Heard: What would you cook for dinner tonight?"]
        w.note("Teddy: Porridge.")
        w.heard("And what would you cook for lunch?")
        await soon(lambda: w.mine)
        assert judge.asked[1] == "Teddy: Porridge.\nHeard: And what would you cook for lunch?" and len(judge.made) == 1
        assert t.log[-2:] == [True, "after all"]
    listening(judge, scene)


def test_what_looks_like_somebody_elses_waits_for_claude(judge):
    judge.guess.update({"kettle": 9, "shoes": 9, "lamp": 30})
    judge.says.update({"kettle": 5, "shoes": 80, "lamp": 40})
    judge.takes_s = 0.2

    async def scene(w, t):
        for words, mine in (("Is the kettle on?", False), ("Where are my shoes?", True)):
            t.log.clear()
            w.others = False
            w.heard(words)
            assert w.mine  # nobody has judged it yet, and in a talk with him that is no reason to wait
            await soon(lambda: w.mine is None)
            await soon(lambda: w.turn[0].score is not None)
            assert t.log == [True, mine]
        w.others = False
        w.heard("How bright is that lamp?")  # that can be for him or not, and he does not wait
        await soon(lambda: w.turn[0].guess == 30)
        assert w.mine
        await soon(lambda: w.turn[0].score == 40)
        w.heard("Is the kettle on?")
        t.came = True  # he has begun
        await soon(lambda: w.turn[0].guess == 9)
        assert w.mine
        await soon(lambda: w.mine is False)
    listening(judge, scene)


def test_a_yes_that_comes_late_counts_as_well(judge, monkeypatch):
    monkeypatch.setattr(whom, "WAIT_S", 0.1)
    judge.guess.update({"what he's ...": 2, "the car ...": 2, "?": 8})
    judge.takes_s, judge.says["?"] = 0.3, 66

    async def scene(w, t):
        w.reads("Can you see what he's", False)
        await soon(lambda: t.log == ["doubt"])
        w.heard("Can you see what he's doing?")
        await soon(lambda: w.mine is False)  # nobody has told in time, and its beginning was not for him
        await soon(lambda: w.mine)
        assert t.log == ["doubt", False, True, "after all"]
        w.reads("Did she take the car", False)
        await soon(lambda: t.log[-1] == "doubt")
        w.heard("Did she take the car again?")
        await soon(lambda: w.mine is False)
        w.turn_t -= whom.LATE_S
        await soon(lambda: w.turn[0].score == 66)
        assert w.mine is False and t.log[-1] is False  # that was too long ago
    listening(judge, scene)


def test_a_doubt_alone_does_not_silence_him(judge):
    judge.guess.update({"cook": 9, "parcel": 2})
    models.health.failed(OPUS, "You've hit your limit")

    async def scene(w, t):
        for words, n in (("What would you cook?", whom.OTHERS), ("Where is my parcel?", 2)):
            w.others = True
            w.heard(words)
            assert w.mine is None
            await soon(lambda: w.mine is not None)
            assert w.mine is (n > 2) and w.turn[0].score == n
        assert not judge.made
    listening(judge, scene)


def test_when_the_quick_one_is_gone_claude_does_it_alone_until_it_is_back(judge):
    judge.guess["parcel"], judge.says["parcel"] = 1, 3

    async def scene(w, t):
        judge.stuck = "timed out"
        w.others = True
        w.heard("Where is my parcel?")
        await soon(lambda: w.mine is False)
        assert not w.quick and judge.asked == ["Teddy: Good morning.\nHeard: Where is my parcel?"]
        w.reads("Did you put the parcel", False)
        await soon(lambda: t.log[-1] == "doubt")
        assert judge.asked[1:] == ["Heard: Did you put the parcel ..."] and len(judge.guessed) == 2
        judge.stuck, w.tried_t = "", NEVER
        models.health.ok(QUICK, 0.1)
        w.heard("Did you put the parcel on the table?")
        await soon(lambda: w.quick and w.turn[0].score is not None and not w.asking)
        w.reads("What a day.", True)
        await soon(lambda: last(judge) == "Heard: What a day.")
        assert len(judge.made) == 1
    listening(judge, scene)


def test_when_both_are_gone_he_goes_by_the_cues_alone(judge):
    judge.guess["parcel"], judge.fails = 1, "to start"

    async def scene(w, t):
        judge.stuck = "timed out"
        w.others = True
        w.heard("Where is my parcel?")
        await soon(lambda: w.mine)
        assert not w.tells and judge.made[0].closed
    listening(judge, scene)


def test_the_owner_can_do_without_a_second_opinion(judge, monkeypatch):
    judge.guess["parcel"] = 1
    monkeypatch.setenv("TEDDYPI_MODEL_WHOM", "none")
    monkeypatch.setattr(models, "pick", lambda job: next(iter(models.routes(job)), None))

    async def scene(w, t):
        w.heard("Where is my parcel?")
        assert w.mine and not w.tells and not judge.guessed and not judge.made
    listening(judge, scene)


def test_what_has_not_reached_him_he_is_told_when_it_was_for_him(judge):
    judge.guess.update({"parcel": 1, "drum": 97, "table": 30})
    judge.says["table"] = 40  # Claude's answer: perhaps, and he would answer that if he had heard it

    async def scene(w, t):
        for text in ("Did they bring the parcel?", "It is on the table.", "Uh.", "Play the drum."):
            w.reads(text, True)
        w.reads("And then", True)  # that is not over
        assert w.missed() is None  # nobody knows yet
        await soon(lambda: w.missed() == ["Play the drum."])
        w.lines[3].read_t -= whom.MISSED_S
        assert w.missed() == []
        w.reads("dance.", True)
        await soon(lambda: w.missed() == ["And then dance."])
        w.heard("And then dance.")
        assert w.missed() == []
        w.reads("And then dance.", True)  # the second pair of ears is slow
        assert w.missed() == []
    listening(judge, scene)


def test_without_a_second_opinion_the_cues_tell_what_he_has_missed(judge, monkeypatch):
    monkeypatch.setenv("TEDDYPI_MODEL_WHOM", "none")
    monkeypatch.setattr(models, "pick", lambda job: next(iter(models.routes(job)), None))

    async def scene(w, t):
        w.reads("The news at nine.", True)
        w.reads("Teddy, turn round.", True)
        assert not w.tells and w.missed() == ["Teddy, turn round."] and not t.log
    listening(judge, scene)


def test_after_talk_of_others_claude_is_there_from_the_start(judge):
    judge.guess["parcel"] = 1

    async def run():
        t = Listener()
        t.hub.engine.others_t = time.monotonic() - 5
        w = whom.Whom(t)
        await w.open()
        assert w.others and w.judge and w.quick
        w.close()
        assert judge.made[0].closed and not w.tells
    asyncio.run(run())


# ---- the whole service ------------------------------------------------------------------------------------------------

def told(h, text: str) -> int:
    return sum(m.get("text") == text for m in h.eleven.got)


async def hello(h) -> None:
    await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Hello."))
    await soon(lambda: said() == ["Hello."])
    await asyncio.sleep(0.6)  # his microphone opens again


def test_what_is_said_to_somebody_else_he_neither_answers_nor_does(house, judge, caplog):  # noqa: F811
    caplog.set_level("INFO")
    judge.says.update({"tickets": 4, "umbrella": 8})

    async def run():
        async with house() as h:
            await hello(h)
            assert not judge.asked

            async def joins_in(e):
                result.append((await e.calls("act", move="wave"))["result"])
                await e.speaks("I have none.")
            result: list[dict] = []
            talk = asyncio.create_task(h.somebody_says("Did you bring the tickets for the museum with you?", joins_in, 3.2))
            await soon(lambda: told(h, eleven.DOUBT), 5)
            assert not talk.done()  # he knows it before they have finished
            await soon(lambda: told(h, eleven.UNHEARD) == 1, 5)
            assert memory().events(("heard",))[-1]["data"] == {"to_me": False}
            assert time.monotonic() - h.hub.engine.others_t < 2

            await h.somebody_says("And the umbrella?", joins_in)  # too short to be told in time, so he waits
            await soon(lambda: told(h, eleven.UNHEARD) == 2)
            assert result == [eleven.NOT_FOR_HIM] * 2 and not h.teddy.moves()
            assert said() == ["Hello."] and len(h.played) == 1

            async def does_it(e):
                assert (await e.calls("act", move="wave"))["result"]["ok"]
                await e.speaks("Like this.")
            judge.takes_s = 0.4
            await h.somebody_says("Can you wave?", does_it)
            await soon(lambda: said() == ["Hello.", "Like this."])
            assert h.teddy.moves() and not memory().events(("heard",))[-1]["data"]
            waited, = [float(x[1]) for m in caplog.messages if (x := re.match(r"he waited ([\d.]+) s to know", m))]
            assert 0.2 < waited < 1
    asyncio.run(run())


def test_when_two_others_play_he_does_not_join_in(house, judge, monkeypatch):  # noqa: F811
    """Rock, paper, scissors: what he has his program says, before his voice has begun to answer (games.py)."""
    looked = []
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda *_, **__: looked.append(1) or {"sign": "rock"})
    monkeypatch.setattr(games, "drawn", lambda: "paper")
    judge.says = {"Rock, paper, scissors": 4}

    async def run():
        async with house() as h:
            def won():
                return [m for m in h.eleven.got if "They have rock, and you have paper." in m.get("text", "")]
            eyes = asyncio.create_task(camera())
            await hello(h)
            await ask(h, "Rock, paper, scissors!", lambda e: e.speaks("Scissors.", 0.3))
            await soon(lambda: looked)
            await asyncio.sleep(1)  # whoever talks with him does not wait, and a moment later he knows better
            assert not {"Paper.", "Scissors."} & set(said()) and not won()
            judge.says = {}
            await ask(h, "And with you. Rock, paper, scissors!", lambda e: e.speaks("Scissors.", 0.3))
            await soon(lambda: "Paper." in said() and won())
            assert "Scissors." not in said()
            eyes.cancel()
    asyncio.run(run())


def test_a_moment_too_late_he_falls_silent(house, judge):  # noqa: F811
    judge.says["Rex"], judge.takes_s = 5, 0.6

    async def run():
        async with house() as h:
            await hello(h)
            await h.somebody_says("Good boy, Rex.", lambda e: e.speaks("I am a bear, and I do my best every day.", 3.0))
            await soon(lambda: len(h.played) == 2 and h.hub.audio.talking)  # whoever talks with him does not wait
            await soon(lambda: not h.hub.audio.talking, 1.5)
            assert told(h, eleven.UNHEARD) == 1 and said() == ["Hello."]
            await h.eleven.send("audio", audio_base_64="AAAA", event_id=h.eleven.number)  # the rest of it
            await asyncio.sleep(0.1)
            assert len(h.played) == 2
    asyncio.run(run())


@pytest.mark.parametrize("likely, news", [(4, "contextual_update"), (90, "user_message")])
def test_what_he_began_for_somebody_elses_words_is_no_news(house, judge, likely, news):  # noqa: F811
    judge.says["hello"], judge.takes_s = likely, 0.5

    async def run():
        async with house() as h:
            await hello(h)
            await h.somebody_says("Come on, say hello to him.", lambda e: e.calls("see", eye="desk", question="Who is it?"))
            got = await soon(lambda: [m for m in h.eleven.got if "You could not look" in m.get("text", "")], 5)
            assert got[0]["type"] == news and h.hub.live.talk.whom.mine is (likely == 90)
    asyncio.run(run())


@pytest.mark.parametrize("likely", [6, 90])
def test_what_would_last_waits_for_the_verdict(house, judge, likely):  # noqa: F811
    judge.says["lemons"], judge.takes_s = likely, 0.4

    async def run():
        async with house() as h:
            await hello(h)

            async def keeps_it(e):
                got.append((await e.calls("remember", text="They need four lemons."))["result"])
            got: list[dict] = []
            await h.somebody_says("Four lemons, please.", keeps_it)
            await soon(lambda: got)
            assert got[0]["ok"] is (likely == 90) and bool(memory().recall("lemons", kinds=("fact",))) is (likely == 90)
    asyncio.run(run())


def test_stop_is_done_whoever_it_was_said_to(house, judge):  # noqa: F811
    judge.says["down"], judge.takes_s = 5, 0.8

    async def run():
        async with house() as h:
            await hello(h)
            h.hub.live.talk.whom.others = True

            async def stops(e):
                done.append((await e.calls("stop"))["result"])
                assert h.hub.live.talk.whom.mine is None  # it did not wait
            done: list[dict] = []
            await h.somebody_says("Put that down.", stops)
            await soon(lambda: done)
            assert done[0]["ok"]
    asyncio.run(run())


def test_a_mere_sound_gets_no_answer(house, judge):  # noqa: F811
    """Not while they think, but whoever makes it while he tells a story hears the rest of that."""
    for text, sound in (("Uh.", True), ("Oh!", True), ("Hmm...", True), ("Um, ", True), ("Uh-huh.", False), ("Oh?", False),
                        ("Mm-hm.", False), ("Oh no.", False)):
        assert bool(whom.A_SOUND.match(text)) is sound, text

    async def run():
        async with house() as h:
            async def answers(e):
                got = await e.calls("act", move="bow")
                await e.speaks("Take your time.", 0.4)
                return got["result"]
            assert not (await ask(h, "Uh.", answers))["ok"]
            told = await soon(lambda: [m for m in h.eleven.got if "not said a word yet" in m.get("text", "")])
            assert told[0]["type"] == "contextual_update" and not said() and not h.hub.body_now().busy
            assert not h.hub.live.talk.whom.others  # nobody has talked to anybody else
            await ask(h, "What is the capital of Peru?", lambda e: e.speaks("Lima.", 0.4))
            await soon(lambda: "Lima." in said() and not h.hub.audio.talking)
            await asyncio.sleep(0.5)
            h.hub.live.talk.cut_t = time.monotonic()  # as if that came over his words
            await ask(h, "Oh.", lambda e: e.speaks("And so it ended well.", 0.4))
            await soon(lambda: "And so it ended well." in said())
    asyncio.run(run())


def test_words_for_him_that_he_was_told_to_ignore_reach_him_after_all(house, judge):  # noqa: F811
    judge.says["big"] = 5
    words = "Did you see the big red ball, Teddy?"

    async def run():
        async with house() as h:
            await hello(h)
            await h.somebody_says(words, None, 2.5)  # the voice stays silent, as it was told to
            assert told(h, eleven.DOUBT) == 1
            h.eleven.answers.append(lambda e: e.speaks("I did."))
            await soon(lambda: said() == ["Hello.", "I did."])
            assert told(h, eleven.ONCE_MORE) == 1 and h.eleven.got[-1] == {"type": "user_message", "text": words}
    asyncio.run(run())


def test_an_answer_that_nobody_heard_is_none_when_he_was_meant_after_all(house, judge, monkeypatch):  # noqa: F811
    monkeypatch.setattr(whom, "WAIT_S", 0.3)
    judge.guess.update({" ...": 2, "ball?": 8})
    judge.takes_s, judge.says["ball?"] = 1.0, 70
    words = "Did you see the big red ball?"

    async def run():
        async with house() as h:
            async def keeps_out(e):
                h.eleven.answers.append(lambda e: e.speaks("I did."))
                await e.speaks("Ask your friend.")
            await hello(h)
            await h.somebody_says(words, keeps_out, 2.5)
            await soon(lambda: said() == ["Hello.", "I did."])
            assert told(h, eleven.DOUBT) == told(h, eleven.UNHEARD) == told(h, eleven.ONCE_MORE) == 1
    asyncio.run(run())
