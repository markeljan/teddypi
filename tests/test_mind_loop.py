"""The always-on part of the mind, the memory tools, the soul and the import of the old files. No model, no robot."""

import asyncio
import contextlib
import json
import os
import re
import sqlite3
import subprocess
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from teddypi.brain import store
from teddypi.core import bus
from teddypi.mind import legacy, models, pictures, soul, tools, when
from teddypi.mind.loop import Mind, describe
from teddypi.mind.memory import memory
from teddypi.mind.models import NoModel


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TEDDYPI_BRAIN_DIR", str(tmp_path / "brain"))
    monkeypatch.setenv("TEDDYPI_LIVE_DIR", str(tmp_path / "live"))
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    (tmp_path / "live").mkdir()
    (tmp_path / "brain" / "journal").mkdir(parents=True)
    monkeypatch.setattr(tools, "READ_S", 0)  # each call here has read the answer to the one before
    return tmp_path


def wait(ready, seconds=3.0):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        time.sleep(0.01)
    assert ready()


# ---- the loop -------------------------------------------------------------------------------------------------------

def test_body_events_become_sentences():
    assert describe("moved", {"move": "walk_forward", "result": "done", "t_start": 10, "t_end": 14.2,
                              "max_tilt_deg": 8.4, "turn_deg": -12}) == (
        "walk forward: done (4.2 s, leaned up to 8 degrees, turned -12 degrees)")
    assert describe("moved", {"move": "wave", "result": "failed", "error": "too hot"}) == "wave: failed. too hot"
    assert describe("moved", {"move": "walk_forward_140", "result": "done"}) == "walk forward: done"  # not 140 steps
    assert describe("fell", {"move": "bow", "text": "I fell forward during bow."}) == "I fell forward during bow."
    assert describe("recovered", {"tries": 2}) == "Got up again after 2 tries"
    assert describe("felt.lifted", {"text": "Somebody picked me up."}) == "Somebody picked me up."
    assert describe("home.motion", {"device": "x"}) == ""
    whistle = {"ok": True, "name": "whistle", "what": "my whistle", "says": "I can whistle now.", "asks": False, "waits": False, "why": ""}
    assert describe("built", whistle) == "Built into myself: my whistle. I can whistle now."
    assert describe("built", whistle | {"undone": True, "says": "I have taken my whistle back."}) == "I have taken my whistle back."
    assert describe("built", whistle | {"name": "branch-ears-7", "says": "I run the branch ears now."}) == "I run the branch ears now."
    assert describe("built", whistle | {"asks": True, "says": "Shall I?"}) == ""
    assert describe("dreaming", {"state": "thinking", "about": "crouch"}) == ""
    assert "left foot up. Nothing came of it" in describe("dreaming", {"state": "over", "about": "left_foot_up", "found": []})


def test_switched_on_with_a_damaged_memory_he_mends_it_first():
    for i in range(300):
        memory().event("heard", f"The walnut tree number {i} is in the garden")
    memory().backup()
    memory().db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    memory().close()
    with open(memory().path, "r+b") as f:
        f.seek(4096)
        f.write(bytes(8 * 4096))
    mind = Mind(lambda text: True, asker=None)
    mind.start()

    def mended():
        with contextlib.suppress(sqlite3.DatabaseError):
            return memory().events(("felt",))
    wait(mended)
    mind.close()
    assert len(memory().events(("heard",), n=500)) == 300 and memory().recall("walnut tree number 200")


def test_while_it_is_quiet_he_copies_his_memory_now_and_then():
    copy, now = memory().path.with_suffix(".bak.sqlite"), time.time()
    memory().event("heard", "Good night", t=now - 60)
    mind = Mind(lambda text: True, asker=lambda *a, **k: {"notes": [], "ended": [], "confirmed": []})
    mind.not_before = now + 9e9  # no model can be reached
    mind.step(now + 61)
    assert not copy.exists()  # somebody has just talked with him
    mind.step(now + 1801)
    made = copy.stat().st_mtime_ns
    mind.step(now + 1900)
    assert copy.stat().st_mtime_ns == made
    os.utime(copy, (now - 4 * 3600,) * 2)
    mind.step(now + 2000)
    assert copy.stat().st_mtime_ns >= made


def test_what_the_bus_reports_is_remembered():
    mind = Mind(lambda text: True, asker=None)
    mind.start()
    wait(lambda: list((bus.run_dir() / "bus").glob("*")))
    bus.publish("felt.lifted", {"text": "Somebody picked me up."}, src="teddyd")
    bus.publish("moved", {"move": "wave", "result": "failed", "error": "too hot", "job": 7}, src="teddyd")
    bus.publish("home.nothing", {"device": "lamp"}, src="home")
    bus.publish("built", {"ok": True, "name": "purr", "what": "my purr", "says": "I can purr now."}, src="workshop")
    wait(lambda: len(memory().events()) == 3)
    mind.close()
    lifted, wave, purr = memory().events()
    assert memory().recall("when did you learn to purr?")[0]["text"] == purr["text"] == "Built into myself: my purr. I can purr now."
    assert purr["text"] not in [e["text"] for e in memory().unnoted()]  # the talk about it is enough for the observer
    assert lifted["kind"] == "felt" and lifted["src"] == "felt.lifted" and lifted["weight"] == 1
    assert wave["weight"] == 2 and wave["data"] == {"job": 7}


def test_reads_after_the_conversation_and_not_during_it():
    calls = []
    mind = Mind(lambda text: True, asker=lambda *a, **k: calls.append(k["job"]) or {"notes": [], "ended": [], "confirmed": []})
    now = time.time()
    memory().put("slept", str(now))
    mind.step(now)
    assert not calls and mind.work is None  # nothing to read
    memory().event("heard", "my bike has a flat tyre", t=now)
    mind.step(now + 20)
    assert mind.work is None  # still talking
    mind.step(now + 50)
    mind.work.join(5)
    assert calls == ["note"] and memory().backlog()[0] == 0


def test_no_model_means_later():
    def down(*a, **k):
        raise NoModel("everything is down")

    mind = Mind(lambda text: True, asker=down)
    now = time.time()
    memory().put("slept", str(now))
    memory().event("heard", "hello there", t=now - 100)
    mind.step(now)
    mind.work.join(5)
    assert memory().backlog()[0] == 1 and mind.not_before > now + 200
    done = mind.work
    mind.step(now + 60)
    assert mind.work is done  # not tried again yet


def test_sleeps_at_night_when_it_is_quiet():
    mind = Mind(lambda text: True)
    night = datetime(2031, 3, 4, 3, 0).timestamp()
    assert not mind.sleepy(night)  # nothing ever happened
    memory().event("heard", "goodnight", t=night - 4 * 3600, noted=True)
    assert mind.sleepy(night) and not mind.sleepy(night - 3.9 * 3600)
    memory().put("slept", str(night - 20 * 3600))
    assert mind.sleepy(night) and not mind.sleepy(night + 9 * 3600)
    assert mind.sleepy(night + 12 * 3600)  # switched off at night: sleep when it is quiet
    memory().put("slept", str(night - 3600))
    assert not mind.sleepy(night)
    memory().put("slept", "0")
    memory().event("heard", "are you awake?", t=night - 60)
    assert not mind.sleepy(night)


def test_reminders_wait_for_someone_to_hear_them():
    said, there = [], [False]
    mind = Mind(lambda p: said.append(p["say"] or p["text"]) or there[0])
    now = time.time()
    memory().note("Take the bread out of the oven.", "promise", due=now - 1, say="The bread. Now.")
    memory().note("Call the dentist.", "promise", due=now + 500)
    mind.remind(now)
    assert said == ["The bread. Now."] and len(memory().due(now)) == 1
    there[0] = True
    mind.remind(now + 10)
    assert not memory().due(now + 10) and len(memory().due(now + 501)) == 1
    there[0] = False
    mind.remind(now + 600)
    assert not store.inbox_list()
    mind.remind(now + 500 + 3601)  # an hour late: said when they are back
    assert store.inbox_list()[0].endswith("Call the dentist.") and not memory().due(now + 9999)


def test_on_a_full_card_he_reminds_them_once(monkeypatch):
    said, now = [], time.time()
    mind = Mind(lambda p: said.append(p["text"]) or True)
    memory().note("Take the bread out of the oven.", "promise", due=now - 2)
    memory().note("Call the dentist.", "promise", due=now - 1)
    with monkeypatch.context() as full:
        full.setattr(mind.mem, "writing", lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database or disk is full")))
        mind.remind(now)
        mind.remind(now + 2)
    assert said == ["Take the bread out of the oven.", "Call the dentist."] and len(memory().due(now)) == 2
    mind.remind(now + 4)  # there is room again
    assert len(said) == 2 and not memory().due(now)


def test_a_reminder_that_comes_again():
    said = []
    mind = Mind(lambda p: said.append(p["text"]) or True)
    fri = datetime(2026, 12, 25, 8).timestamp()  # a Friday
    memory().note("Take the vitamins.", "promise", due=fri, every="day", now=fri - 60)
    memory().note("Put the bins out.", "promise", due=fri, every="weekday", now=fri - 60)
    memory().note("Call Ana.", "promise", due=fri, every="week", now=fri - 60)
    mind.remind(fri + 3)
    mind.remind(fri + 5)
    assert said == ["Take the vitamins.", "Put the bins out.", "Call Ana."]
    assert [n["due"] for n in memory().notes()] == [datetime(2026, 12, d, 8).timestamp() for d in (26, 28)] + [
        datetime(2027, 1, 1, 8).timestamp()]
    assert "Put the bins out. (due on Monday at eight in the morning, every weekday)" in memory().working(now=fri + 5)


def test_a_reminder_every_two_hours_is_said_once_each_time():
    calls = []
    mind = Mind(lambda p: calls.append(p["every"]))  # no voice can be reached
    ten = datetime(2026, 12, 25, 10).timestamp()
    memory().note("Drink some water.", "promise", due=ten, every="two hours", now=ten - 60)
    mind.remind(ten + 3)
    assert calls == ["2 hours"] and memory().notes()[0]["due"] == ten
    mind.remind(ten + 3601)
    assert memory().notes()[0]["due"] == ten + 7200 and not store.inbox_list()  # too late for that one, and no matter
    mind.say = lambda p: True
    mind.remind(ten + 5 * 3600)
    assert memory().notes()[0]["due"] == ten + 6 * 3600


# ---- tools ----------------------------------------------------------------------------------------------------------

def test_timers_are_set_changed_and_called_off():
    def ask(**args):
        return tools.call("remember", {"text": "The tea is ready.", "say": "The tea.", **args})

    memory().event("heard", "set a timer for three minutes, for the tea")
    assert "remind them in 3 minutes, once." in (got := ask(remind_at="3 minutes")) and "n1" in got
    assert 170 < memory().notes()[0]["due"] - time.time() <= 180
    assert re.search("in 90 minutes, (today |tomorrow )?at ", ask(remind_at="1 hour and 30 minutes", changes="n1"))
    assert [n["id"] for n in memory().notes()] == ["n2"]  # one, not two
    assert "[n2] reminder, due in 90 minutes, " in tools.call("recall", {"query": "tea"})
    assert tools.call("forget", {"what": "n2", "sure": True}) == "Called off: The tea is ready. Tell them."
    assert not memory().notes() and memory().events(("heard",))  # what was said around it stays
    assert "reminder, over: The tea is ready." in tools.call("recall", {"query": "tea"})
    assert "every day" in ask(remind_at="2099-01-01T08:00", every="day")
    ask(remind_at="2098-12-27T08:00", every="weekday", changes="n3")  # a Saturday
    assert memory().notes()[0]["due"] == datetime(2098, 12, 29, 8).timestamp()
    assert "You will wake them" in (got := ask(remind_at="7:00", wake=True)) and "louder each time, until they answer" in got
    assert memory().notes()[-1]["wake"] and ", to wake them)" in memory().working()
    assert ask(every="day").startswith("Not noted") and ask(every="Monday", remind_at="8:00").startswith("Not noted")
    assert "and every 2 hours from then on, at night only if they are up." in ask(every="two hours")
    assert 7190 < memory().notes()[-1]["due"] - time.time() <= 7200
    for wrong in ("soon", "10", "tomorrow at 8", "1 month"):
        assert ask(remind_at=wrong).startswith("Not noted"), wrong


def test_what_he_is_to_do_at_a_time(monkeypatch):
    def ask(**args):
        return tools.call("remember", args)

    monkeypatch.setattr("teddypi.abilities.known", lambda: [{"name": "rain"}])
    monkeypatch.setattr("teddypi.core.client.BodyClient", lambda: SimpleNamespace(
        moves=lambda: [{"name": n} for n in ("bow", "push_ups", "dance", "turn_left", "quick_left")]))
    got = ask(text="Sam wants the rain every evening at ten.", remind_at="22:00", every="day", do="rain(seconds=600)")
    assert got.startswith("Noted as n1. You will do `rain seconds=600` by yourself ") and "every day from then on" in got
    assert ", every day, and you do `rain seconds=600` by yourself)" in memory().working()
    due = memory().notes()[0]["due"]
    assert "do `bow` by yourself" in ask(changes="n1", do="Bow.")  # and its time stays
    n = memory().notes()[0]
    assert (n["id"], n["does"], n["due"], n["every"], len(memory().notes())) == ("n2", "bow", due, "day", 1)
    memory().event("heard", "At half past ten, only this once.")
    ask(changes="n2", remind_at="22:30")  # and nor does he forget what he is to do
    memory().event("heard", "Fine.")
    assert [(n["does"], n["every"]) for n in memory().notes()] == [("bow", "day"), ("bow", "")]
    assert "wake them with `play_lullaby` " in ask(remind_at="07:00", wake=True, do="play lullaby")
    for do, does in (("push ups 10", "push_ups 10"), ("a dance", "dance"), ("turn left by 90 degrees", "turn_left 90"),
                     ("turn_left 90 quickly", "quick_left 90"), ("bow quickly", "bow"), ("play_nothing", "")):
        got = ask(remind_at="10 minutes", do=do)
        assert (f"do `{does}` by yourself in 10 minutes, once" in got) if does else "`build`, with the time in" in got, do
    assert ask(do="bow", text="Bow.") == "Not noted: give the time as remind_at too."
    for do in ("search Will it rain in Oslo today?", "search(what=Will it rain in Oslo today?)"):  # and what the web says then
        got = ask(remind_at="08:00", every="day", do=do)
        assert 'You will look up "Will it rain in Oslo today?" and tell them, ' in got and "every day from then on" in got
        assert memory().notes()[-1]["does"] == "search Will it rain in Oslo today?"
    assert 'wake them with what the web says to "What is in the news?", ' in ask(
        remind_at="06:45", wake=True, do='search "What is in the news?"')
    assert "do not know the town, ask them" in ask(remind_at="08:00", do="search Will it rain here today?")
    ask(text="Sam lives in Porto.")
    assert 'look up "Will it rain here today?" and tell them, ' in ask(remind_at="08:00", do="search Will it rain here today?")
    for said, does in (("Can you wake me up at half past six every weekday, please?", ""), ("Bow, and wake me at six.", "bow")):
        memory().event("heard", said)
        ask(text="Wake Sam.", say="Up.", remind_at="06:30", wake=True, do="bow")
        assert memory().notes()[-1]["does"] == does, said
    ask(text="Sam likes tea.")
    ask(text="Kim lives in York.")
    assert tools.for_the_web("Will it rain here today, and near me tomorrow?") == (
        "Will it rain in Porto today, and near Porto tomorrow?")
    for what in ("Is it warm where my mother lives?", "Will it rain here, and in Sam's town?"):  # that may be another one
        assert not tools.for_the_web(what), what
    for what in ("Is it dry here in Rome?", "What is Norway's biggest city?", "Where does the king of Norway live?"):
        assert tools.for_the_web(what) == what
    for note, town in (("Sam lives in Rio de Janeiro. They like tea.", "Rio de Janeiro"), ("Sam lives in the west.", ""),
                       ("Your human and Kim live in St. Gallen, Switzerland, with a cat.", "St. Gallen, Switzerland")):
        assert (m["town"].strip(" .") if (m := tools.LIVES_IN.match(note)) else "") == town
    assert ask(remind_at="17:00", text="Call the dentist.").startswith("Not noted yet, you have left out `say`")


def test_a_timer_that_runs_is_changed_without_sums():
    def ask(**args):
        return tools.call("remember", {"text": "The eggs are done.", "say": "The eggs.", **args})

    set_t = time.time() - 50
    memory().note("The eggs are done.", "promise", due=set_t + 180, now=set_t)
    assert "due in 2 minutes and 10 seconds: The eggs" in tools.call("recall", {"query": "eggs"})
    got = ask(remind_at="5 minutes", changes="n1")  # in all, not from now on
    assert ", 5 minutes in all. You will remind them in 4 minutes and 10 seconds, once" in got and '"2 more minutes"' in got
    assert "n3, 7 minutes in all. You will" in ask(remind_at="2 more minutes", changes="n2")  # his sum: 6
    assert "n4, 4 minutes in all. You will" in ask(remind_at="4 minutes in all", changes="n3")
    assert "n5, 3 minutes in all. You will" in ask(remind_at="1 minute less", changes="[n4]")
    assert "n6, 5 minutes in all. You will" in ask(remind_at="2 more minutes", changes="n5 2 more minutes")
    assert "Nothing else has changed: n5 is not set." in (got := ask(remind_at="five more minutes", changes="n5"))
    assert "in 5 minutes, once" in got  # that one is over
    assert "whole length" not in ask(remind_at="tomorrow 08:00")


def test_two_more_minutes_come_on_top_whatever_he_makes_of_them():
    def ask(remind_at, changes=""):
        return tools.call("remember", {"text": "The eggs are done.", "say": "The eggs.", "remind_at": remind_at,
                                       "changes": changes})

    m, now = memory(), time.time()
    first = m.event("heard", "Set a timer for six minutes.", t=now - 32)
    m.note("The eggs are done.", "promise", due=now - 30 + 360, now=now - 30, evidence=[first])
    m.event("heard", "Give them two more minutes.", t=now)
    assert ", 8 minutes in all." in ask("7 and a half minutes", "n1")  # what was left, and two
    assert ", 4 minutes in all." in ask("4 minutes", "n2")  # those two minutes he has had
    m.event("heard", "And ten more minutes for the bread.", {"to_me": False}, t=now)
    assert ", 5 minutes in all." in ask("5 minutes", "n3")
    m.event("heard", "Ten more minutes and I am done with this book.", t=now - 60)
    assert ", 6 minutes in all." in ask("6 minutes", "n4")  # that was not said just now
    m.event("heard", "Make it four minutes in all.", t=now + 0.05)
    assert ", 4 minutes in all." in ask("3 minutes", "n5")  # what will be left by then
    m.event("heard", "Half a minute more.", t=now + 0.1)
    assert "in 9 minutes, once" in ask("9 minutes")  # one more timer


def test_two_more_minutes_need_no_other_word():
    def ask(**args):
        return tools.call("remember", args)

    ask(text="The eggs.", say="Your eggs are done.", remind_at="6 minutes")
    assert "You will remind them in 8 minutes, once" in ask(remind_at="2 more minutes", changes="n1")
    (eggs,), sure = memory().notes(), {"sure": True}
    assert (eggs["id"], eggs["text"], eggs["say"], eggs["wake"]) == ("n2", "The eggs.", "Your eggs are done.", 0)
    tools.call("forget", {"what": "n2", **sure})  # he has said it, and they want more time
    assert "You will remind them in 2 minutes, once" in (got := ask(remind_at="2 minutes", changes="n2")) and "n2 is not" in got
    assert memory().notes()[0]["say"] == "Your eggs are done."
    ask(text="The bread, twelve minutes.", say="Twelve minutes are over.", remind_at="12 minutes")
    got = ask(remind_at="1 minute less", changes="n4")
    assert "left out `text`, what it is about and `say`, the one short sentence you will say then. Call" in got
    assert [n["id"] for n in memory().notes()] == ["n3", "n4"]
    assert "remind them in 11 minutes" in ask(text="The bread.", say="Your bread.", remind_at="1 minute less", changes="n4")
    ask(text="Wake Sam.", say="Time to get up.", remind_at="06:30", wake=True, every="day")
    got = ask(remind_at="06:45", every="day", changes="n6")
    assert "You will wake them" in got
    assert memory().notes()[-1]["say"] == "It is a quarter to seven in the morning. Time to get up."


@pytest.mark.parametrize("heard", ["", "Mmh. Five more minutes."])
@pytest.mark.parametrize("wake, rung_s, remind_at, then", [
    (True, 270, "5 more minutes", "wake them in 5 minutes, once"),  # they slept on for a while. It had called after 30 s
    (True, 400, "5 minutes", "wake them in 5 minutes, once"),  # ... and this was in the past
    (True, 20, "5 minutes", "wake them in 5 minutes, once"),
    (False, 60, "5 more minutes", "remind them in 5 minutes, once")])
def test_five_more_minutes_begin_when_they_are_asked_for(heard, wake, rung_s, remind_at, then):
    m, now = memory(), time.time()
    m.note("Sam's nap.", "promise", due=now - rung_s, say="Time is up.", wake=wake, now=now - rung_s - 120)
    if heard:
        m.event("heard", heard, t=now)
    got = tools.call("remember", {"remind_at": remind_at, "changes": "n1"})
    assert f"You will {then}" in got and (" in all." in got) == (not wake)
    assert [n["id"] for n in m.notes()] == ["n2"]


def test_what_goes_without_saying_he_may_leave_out():
    def ask(**args):
        return re.search(r"You will (.*?)[,.:]", tools.call("remember", args))[1], memory().notes()[-1]

    did, eggs = ask(say="Your eggs are done.", remind_at="6 minutes")
    assert did == "remind them in 6 minutes" and eggs["text"] == 'Timer: "Your eggs are done."'
    did, nap = ask(text="Sam lies down for half an hour.", say="Half an hour is up, Sam.", remind_at="30 minutes", wake=True)
    did, nap = ask(remind_at="45 minutes", changes=nap["id"])
    assert did == "wake them in 45 minutes" and nap["say"].endswith(". Time to get up.") and "hour" not in nap["text"]
    assert tools.call("forget", {"what": f"{nap['id']} alarm"}).startswith("Called off: Alarm")  # it has rung
    assert ask(remind_at="5 minutes", changes=nap["id"])[0] == "wake them in 5 minutes"
    did, bank = ask(text="Sam calls the bank at noon.", say="It is noon. Time to call the bank.", remind_at="Monday 12:00")
    did, bank = ask(remind_at="Monday 13:00", changes=bank["id"])
    assert did.endswith("at one in the afternoon") and bank["say"] == "Time to call the bank."


def test_after_midnight_tomorrow_is_today(monkeypatch):
    monkeypatch.setattr(time, "time", datetime(2026, 12, 25, 0, 30).timestamp)
    bank = {"text": "Call the bank.", "say": "The bank."}
    got = tools.call("remember", {**bank, "remind_at": "tomorrow 12:00"})
    assert "You will remind them today at noon, once. It is past midnight, so that is today" in got
    got = tools.call("remember", {**bank, "remind_at": "26 December 12:00"})
    assert "You will remind them tomorrow at noon, once. To" in got
    for said, day in (("Tomorrow you can wake me at eight instead.", "today"), ("Wake me tomorrow, on Saturday.", "tomorrow"),
                      ("Wake me the day after tomorrow at eight.", "tomorrow"), ("Wake me at eight.", "tomorrow")):
        memory().event("heard", said)
        got = tools.call("remember", {"text": "Wake Sam.", "wake": True, "remind_at": "Saturday 08:00"})
        assert f"You will wake them {day} at eight in the morning" in got and ("past midnight" in got) == (day == "today")


def test_a_reminder_does_not_end_because_something_is_noted_about_it():
    def ask(text, **args):
        return tools.call("remember", {"text": text, **args})

    ask("Timer for the eggs.", say="The eggs.", remind_at="4 minutes")
    ask("Wake Sam.", say="Up.", remind_at="06:30", every="weekday", wake=True)
    for text in "The timer for the eggs is six minutes now.", "Six in all.":
        got = ask(text, changes="n1")
        assert got.startswith("Nothing has changed yet: [n1] reminder, due in 4 minutes: ") and "with remind_at" in got
        assert "that day" not in got and [n["id"] for n in memory().notes()] == ["n1", "n2"]
    assert "`forget` with what=\"n2\" and that day" in ask("Sam is not woken on Monday.", changes="n2")


def test_an_alarm_stays_one_when_its_time_is_changed():
    ask = {"text": "Wake Sam from the nap.", "say": "Time to get up."}
    tools.call("remember", {**ask, "remind_at": "20 minutes", "wake": True})
    got = tools.call("remember", {**ask, "remind_at": "30 minutes", "changes": "n1"})
    assert "You will wake them in 30 minutes, once" in got
    got = tools.call("remember", {**ask, "remind_at": "40 minutes", "changes": "n2", "wake": False})
    assert "You will remind them in 40 minutes, once" in got


def test_at_eight_instead_does_not_wake_them_at_half_past_six_as_well():
    ask = {"text": "Wake Sam.", "say": "Time to get up.", "wake": True}
    tools.call("remember", {**ask, "remind_at": "06:30", "every": "day"})
    first = datetime.fromtimestamp(memory().notes()[0]["due"])
    got = tools.call("remember", {**ask, "remind_at": f"{first:%Y-%m-%d}T08:00"})
    assert "But that day you also wake them" in got and f'`forget` with what="n1" and day="{first:%Y-%m-%d}"' in got
    tools.call("forget", {"what": "n1", "day": f"{first:%Y-%m-%d}"})
    memory().end([2])
    assert "also wake them" not in tools.call("remember", {**ask, "remind_at": f"{first:%Y-%m-%d}T09:00"})
    assert "also wake them" not in tools.call("remember", {**ask, "remind_at": "5 minutes"})  # a nap
    later = f"{first + timedelta(days=3):%Y-%m-%d}"
    assert f'and day="{later}"' in tools.call("remember", {**ask, "remind_at": f"{later}T09:00"})


def test_one_alarm_for_one_time(monkeypatch):
    """ "Wake me at seven with a rooster" he noted for himself and for them, in one breath."""
    monkeypatch.setattr(tools, "_to_do", str)
    monkeypatch.setattr(time, "time", datetime(2026, 12, 28, 23, 0).timestamp)  # between seven and half past they are on two days

    def ask(text, at="07:00", **more):
        return tools.call("remember", {"text": text, "say": "It is seven.", "remind_at": at, "wake": True, **more})

    def alarms():
        return [(n["id"], n["does"], n["every"]) for n in memory().notes()]
    ask("Wake Sam at seven with a rooster.", every="day", do="rooster")
    got = ask("Sam wants to hear a rooster at seven.", do="rooster 2")
    assert alarms() == [("n2", "rooster 2", "day")] and "place" not in got and "also" not in got
    ask("Up.", "07:30")
    monkeypatch.setattr(tools, "TWICE_S", 0)  # later on
    got = ask("The dentist is at eight.")  # that day only, and the rooster comes on all others
    first, (daily, *_) = datetime.fromtimestamp(memory().notes()[-1]["due"]), memory().notes()
    assert alarms() == [("n2", "rooster 2", "day"), ("n3", "", ""), ("n4", "rooster 2", "")]
    assert daily["skip"] == f"{first:%Y-%m-%d}" and "`forget` with what=\"n3\"" in got and "what=\"n2\"" not in got
    got = ask("Wake Sam for the train.")
    assert alarms()[2:] == [("n5", "rooster 2", "")] and "takes the place of what you had noted" in got and "dentist" in got
    ask("Call the dentist.", "18:00", wake=False)
    ask("Water the plants.", "18:00", wake=False)  # that is something else
    assert len(alarms()) == 5


def test_five_more_minutes_do_not_end_the_alarm_of_every_morning():
    ask = {"text": "Wake Sam.", "say": "Half past six.", "wake": True}
    tools.call("remember", {**ask, "remind_at": "06:30", "every": "weekday"})
    got = tools.call("remember", {**ask, "remind_at": "5 more minutes", "changes": "n1"})  # not tomorrow at 6:35
    assert "You will wake them in 5 minutes, once" in got and "What they have every weekday stays: [n1] reminder, due" in got
    first = memory().notes()[0]["due"]
    assert [(n["id"], n["every"]) for n in memory().notes()] == [("n1", "weekday"), ("n2", "")]
    got = tools.call("remember", {**ask, "remind_at": f"{datetime.fromtimestamp(first):%Y-%m-%d}T08:00", "changes": "n1"})
    assert memory().notes()[0]["due"] == when.again(first, "weekday", first) > first  # that day they sleep until eight
    then = when.again(first, "weekday", first + 86400 * 4)
    tools.call("remember", {**ask, "remind_at": f"{when.date(then)}T09:00", "changes": "n1"})  # and on a day of next week
    assert memory().notes()[0]["skip"].split() == [when.date(first), when.date(then)]
    memory().end([3, 4])
    tools.call("remember", {**ask, "remind_at": "07:00", "every": "weekday", "changes": "n1"})
    assert [n["id"] for n in memory().notes()] == ["n2", "n5"]


def test_make_it_half_past_seven_goes_for_every_morning(monkeypatch):
    """He changed the next morning alone, found that out by himself, and once both times stayed (2026-12-29)."""
    monkeypatch.setattr(time, "time", datetime(2026, 12, 28, 20, 0).timestamp)  # a Monday

    def ask(*said, **args):
        for words in said:
            memory().event("heard", words)
        return tools.call("remember", args)

    def noted():
        return [(n["id"], n["every"], f"{datetime.fromtimestamp(n['due']):%a %H:%M}") for n in memory().notes()]
    wish = {"text": "The weather in the morning.", "say": "The weather.", "do": "search Is it dry in Oslo today?"}
    ask("Tell me the weather every morning at eight.", **wish, every="day", remind_at="tomorrow 08:00")
    assert "every day from then on" in ask("Make it half past seven.", changes="n1", remind_at="tomorrow 07:30")
    assert noted() == [("n2", "day", "Tue 07:30")] and memory().notes()[0]["does"] == "search Is it dry in Oslo today?"
    tools.call("forget", {"what": "n2", "day": "tomorrow"})
    ask("Eight was better.", changes="n2", remind_at="08:00")  # but not tomorrow, as before
    assert noted() == [("n3", "day", "Wed 08:00")]
    assert "it comes again, as always" in ask("Do come tomorrow.", changes="n3", remind_at="tomorrow 08:00")
    assert noted() == [("n3", "day", "Tue 08:00")]
    assert "What they have every day stays" in ask("On Thursday at nine.", changes="n3", remind_at="Thursday 09:00")
    assert noted() == [("n3", "day", "Tue 08:00"), ("n4", "", "Thu 09:00")] and memory().notes()[0]["skip"] == "2026-12-31"
    got = tools.call("forget", {"what": "n4"})  # not that there is none at all then: he changed and called off, 43 times
    assert "So on Thursday at eight in the morning n3 comes, as always" in got and 'and day="2026-12-31"' in got
    assert noted() == [("n3", "day", "Tue 08:00")] and not memory().notes()[0]["skip"]
    memory().end([3])
    ask("What is on every Friday at six?", text="The cinema.", say="The cinema.", remind_at="Friday 18:00", every="week")
    ask("Seven is enough.", changes="n5", remind_at="19:00")
    assert noted() == [("n6", "week", "Fri 19:00")]
    memory().end([6])
    # it has just woken them: that is for today, unless they say more
    ask("Wake me at half past six on weekdays.", text="Wake Sam.", say="Up.", remind_at="06:30", every="weekday", wake=True)
    monkeypatch.setattr(time, "time", datetime(2026, 12, 29, 6, 31).timestamp)
    memory().kept(memory().notes()[0], time.time())
    assert noted() == [("n7", "weekday", "Wed 06:30")]
    assert "every weekday stays" in ask("Let me sleep until seven.", changes="n7", remind_at="07:00")
    assert noted() == [("n7", "weekday", "Wed 06:30"), ("n8", "", "Tue 07:00")]
    ask("From tomorrow on at seven.", changes="n7", remind_at="tomorrow 07:00")
    assert noted() == [("n8", "", "Tue 07:00"), ("n9", "weekday", "Wed 07:00")]
    # and "every day" does not stick to the next wish
    news = {"text": "The news.", "say": "The news.", "wake": True, "every": "day"}
    assert "once: you call" in ask("What is set?", "Wake me tomorrow at six with the news.", **news, remind_at="tomorrow 06:00")
    assert "every day from" in ask("Wake me at five every day.", "From tomorrow.", **news, remind_at="tomorrow 05:00")


def test_no_plants_tomorrow_is_not_a_note(monkeypatch):
    """He noted the reminder once more, as a sentence, and said that tomorrow is left out (2026-12-29)."""
    monkeypatch.setattr(time, "time", datetime(2026, 12, 28, 20, 0).timestamp)

    def ask(said, **args):
        memory().event("heard", said)
        return tools.call("remember", args)
    ask("Every day.", text="Water the plants.", say="The plants.", remind_at="18:00", every="day")
    ask("On weekdays.", text="Alarm.", say="Up.", remind_at="06:30", every="weekday", wake=True)
    leave_out = '`forget` with what="n1" and '
    assert leave_out in ask("No plants tomorrow, Kim does it.", text="Water the plants.") and len(memory().notes()) == 2
    assert (got := ask("No plants tomorrow, Kim does it.", text="Kim is there tomorrow.")).startswith("Noted. [n3]")
    assert got.endswith(f'To leave out tomorrow of n1, "Water the plants.": {leave_out}day="tomorrow".')
    assert (got := ask("Don't wake me on Friday.")).endswith('of n2, "Alarm.": `forget` with what="n2" and day="Friday".'), got
    assert "leave out" not in ask("On Friday the plants come.", text="Plants come on Friday.")
    # an alarm, or something else about the same person, is no correction of a fact
    ask("I am Sam.", text="Your human is called Sam.")
    fact = memory().notes()[-1]["id"]
    ask("I live in Porto.", text="Sam lives in Porto.", changes=fact)
    ask("Wake me at noon.", text="Wake Sam.", say="Up.", remind_at="12:00", wake=True, changes=fact)
    assert fact in {n["id"] for n in memory().notes()}
    # it calls by itself, and that need not be built
    monkeypatch.setattr("teddypi.abilities.known", lambda: [])
    monkeypatch.setattr("teddypi.core.client.BodyClient", lambda: SimpleNamespace(moves=lambda: [{"name": "bow"}]))
    for do in ("alarm", "wake Sam up", "say: Time to get up."):
        assert "You will wake them at ten at night, once" in ask("At ten.", say="Time to get up.", remind_at="22:00", wake=True,
                                                                 do=do), do
    assert "leave `do` out" in ask("With a rooster.", say="Up.", remind_at="22:30", wake=True, do="wake them with a rooster")


def test_the_day_and_the_half_of_the_day_come_from_their_words(monkeypatch):
    """What went wrong with reminders that come again, in 4 of 10 talks (2026-12-29)."""
    clock = [datetime(2026, 12, 29, 13, 54).timestamp()]
    monkeypatch.setattr(time, "time", lambda: clock[0])

    def ask(said, tool="remember", **args):
        clock[0] += 40
        memory().event("heard", said)
        return tools.call(tool, args)

    def new():
        return memory().notes()[-1]["id"]

    def due():
        return {n["id"]: (f"{datetime.fromtimestamp(n['due']):%a %H:%M}", n["every"], n["skip"]) for n in memory().notes()}
    ask("Every evening at eight.", text="Remind Sam every evening at eight to water the plants.", say="The plants.",
        remind_at="20:00", every="day")
    # "Not tomorrow." "Oh, do come tomorrow." That was one more for tonight, and none tomorrow, or only a sentence, or all of it
    # once more
    anew = {"text": "Remind Sam every evening at eight to water the plants.", "say": "The plants.", "remind_at": "20:00"}
    for again in (anew | {"text": "Remind Sam on Wednesday at eight in the evening to water the plants."},
                  anew | {"every": "day"}, anew | {"every": "day", "changes": "n1"},
                  {"changes": "n1", "remind_at": "20:00"}, {"changes": "n1", "text": "Do water them."}):
        ask("Not tomorrow.", "forget", what="n1", day="tomorrow")
        assert "every day, but not tomorrow: Remind Sam" in tools.call("recall", {"query": "plants"})
        assert "it is to come tomorrow at eight in the evening after all" in ask("Don't remind me tomorrow, Kim is there.",
                                                                                changes="n1", text="Kim is there.")
        assert due() == {"n1": ("Tue 20:00", "day", "2026-12-30")}
        assert ask("Kim can't come. So do remind me tomorrow.", **again).startswith(
            "Tomorrow at eight in the evening it comes again, as always. It is due at eight in the evening, every day: ")
        assert due() == {"n1": ("Tue 20:00", "day", "")}, again
    # "On Friday make it nine" is nine in the evening, unless they say otherwise
    assert "on Friday at nine in the evening, once" in ask("On Friday make it nine.", changes="n1", remind_at="Friday 09:00")
    assert "on Saturday at nine in the morning, once" in ask("On Saturday at nine in the morning.", changes="n1",
                                                             remind_at="2027-01-02T09:00")
    assert "at half past nine in the evening, and every day" in ask("Make it half past nine.", changes="n1", remind_at="9:30")
    # with its id and "wake" he called off the one of every morning, which has that word in its text
    ask("Wake me on weekdays.", text="Sam wants to be woken on weekdays.", say="Up.", remind_at="06:30", every="weekday",
        wake=True)
    usual = new()
    ask("Tomorrow at eight instead.", changes=usual, remind_at="08:00")
    once = new()
    assert due()[usual] == ("Thu 06:30", "weekday", "2026-12-30") and due()[once][0] == "Wed 08:00"
    got = ask("Forget that. As always.", "forget", what=f"{once} wake", sure=True)
    assert got.startswith("Called off") and got.count(usual) == 2 and due()[usual] == ("Wed 06:30", "weekday", ""), got
    # one that was made of what he is to say then gets no scrap of it as its text
    ask("In twenty minutes.", say="Twenty minutes. Time to get up.", remind_at="20 minutes", wake=True)
    ask("Make it half an hour.", changes=new(), remind_at="30 minutes")
    assert memory().notes()[-1]["text"] == 'Alarm: "Time to get up."'
    ask("In an hour.", say="Sam.", remind_at="1 hour", wake=True)
    assert memory().notes()[-1]["say"].endswith("Time to get up, Sam.")
    # "In Porto.", noted in one text with the reminder: with that the town would have gone
    ask("In Porto.", text="Sam lives in Porto. Sam wants to know at six whether it will rain.", say="The weather.",
        remind_at="18:00", every="day")
    assert [n["text"] for n in memory().notes(("fact",))] == ["Sam lives in Porto."]
    # a day off is a day without an alarm, and whatever else is set for it stays
    assert tools.day_off("I'm off on Friday.") == (f' To leave out Friday of {usual}, "Sam wants to be woken on weekdays.": '
                                                   f'`forget` with what="{usual}" and day="Friday".')
    ask("I'm off on Friday.", "forget", what=usual, day="Friday")
    assert not any(map(tools.day_off, ("I'm off on Friday.", "I'm off on Sunday.", "What is on Thursday?", "I'm off.")))


def test_whoever_was_woken_at_four_means_the_next_day(monkeypatch):
    monkeypatch.setattr(time, "time", datetime(2026, 12, 28, 20, 0).timestamp)
    tools.call("remember", {"text": "Wake Sam.", "say": "Up.", "remind_at": "04:00", "every": "day", "wake": True})
    monkeypatch.setattr(time, "time", datetime(2026, 12, 29, 4, 2).timestamp)
    memory().kept(memory().notes()[0], time.time())
    for at in ("tomorrow 08:00", "Wednesday 08:00"):
        memory().event("heard", "Tomorrow you can wake me at eight instead.")
        assert "tomorrow at eight in the morning, once" in tools.call("remember", {"changes": "n1", "remind_at": at})
        tools.call("forget", {"what": memory().notes()[-1]["id"]})
    assert [(n["id"], n["skip"]) for n in memory().notes()] == [("n1", "")]


def test_the_web_is_not_asked_for_a_date(monkeypatch):
    """At half past three in the morning he had made of "tomorrow" the date of the day after (2026-12-29)."""
    def asks(what, at):
        tools.call("remember", {"text": what, "say": "Now.", "remind_at": at, "do": f"search {what}"})
        return memory().notes()[-1]["does"].removeprefix("search ")
    monkeypatch.setattr(time, "time", datetime(2026, 12, 29, 3, 30).timestamp)
    assert asks("What is new on Wednesday 30 December 2026?", "tomorrow 07:00") == "What is new today?"
    assert asks("Is it dry in Oslo on 29 December 2026, and warm?", "20:00") == "Is it dry in Oslo today and warm?"
    assert asks("Is it dry in Oslo on Wednesday, December 30?", "21:00") == "Is it dry in Oslo tomorrow?"
    assert asks("Who was born on 1 May 1990?", "22:00") == "Who was born on 1 May 1990?"


def test_not_tomorrow_leaves_the_alarm_of_every_morning_as_it_is():
    tools.call("remember", {"text": "Wake Sam.", "say": "Get up.", "remind_at": "tomorrow 06:30", "every": "day", "wake": True})
    first = datetime.fromtimestamp(memory().notes()[0]["due"])
    second, third = first + timedelta(days=1), first + timedelta(days=2)
    got = tools.call("forget", {"what": "n1", "day": f"{second:%A}"})
    assert got.startswith(f"Left out on {second:%A}, and only then. It is due ")
    assert got.endswith(", every day: Wake Sam. Tell them.")
    assert memory().notes()[0]["due"] == first.timestamp()
    tools.call("forget", {"what": "n1 wake", "day": f"{first:%A} {first.day}"})
    assert memory().notes()[0]["due"] == third.timestamp()  # both days are left out now
    assert "it does not come" in tools.call("forget", {"what": "n1", "day": f"{second:%Y-%m-%d}"})
    assert tools.call("forget", {"what": "n1", "day": "soon"}).startswith("Nothing changed: 'soon' is not a day")
    assert tools.call("forget", {"what": "n1"}) == "Called off: Wake Sam. (every day) Tell them."
    tools.call("remember", {"text": "Drink some water.", "say": "Water.", "every": "2 hours"})
    today = when.day(memory().notes()[0]["due"]) == when.day(time.time())
    tools.call("forget", {"what": "n2", "day": "today" if today else "tomorrow"})
    assert datetime.fromtimestamp(memory().notes()[0]["due"]).hour < 2  # after midnight it goes on


def test_an_id_is_right_when_the_words_beside_it_fit_nothing_else():
    tools.call("remember", {"text": "Sam lay down and wants to be woken.", "say": "Up.", "remind_at": "30 minutes"})
    assert tools.call("forget", {"what": "n1 the nap", "sure": True}).startswith("Called off: Sam lay down")


def test_what_is_over_is_neither_called_off_nor_deleted(monkeypatch):
    for text in "Timer for the eggs.", "Water the plants.":
        tools.call("remember", {"text": text, "say": text, "remind_at": "4 minutes"})
    tools.call("forget", {"what": "n1 eggs", "sure": True})
    got = tools.call("forget", {"what": "n1 eggs", "sure": True})
    assert got.startswith("Nothing called off and nothing deleted, that is over already. Still set: [n2] reminder, due in 4 min")
    assert "Still set: [n2]" in tools.call("forget", {"what": "the bins", "day": "Monday"})
    assert "[n1] reminder, over" in tools.call("recall", {"query": "eggs"})
    monkeypatch.setattr(tools, "READ_S", 5)
    for _ in range(2):  # both at once: he has not read the answer to the first
        got = tools.call("forget", {"what": "eggs", "sure": True})
        assert got.startswith("Nothing deleted yet. This would go for good:")
    tools.call("remember", {"text": "Timer for the rice.", "say": "The rice.", "remind_at": "9 minutes"})
    assert "nothing deleted, that is over" in tools.call("forget", {"what": "n1 timer", "sure": True})

    # and without its id: "Stop the egg timer."
    monkeypatch.setattr(tools, "READ_S", 0)
    assert tools.call("forget", {"what": "rice timer", "sure": True}).startswith("Called off: Timer for the rice.")
    for _ in range(2):
        assert "nothing deleted, that is over" in tools.call("forget", {"what": "the timer for the eggs", "sure": True})
    for text in "Timer for the bread.", "Timer for the tea.":
        tools.call("remember", {"text": text, "say": text, "remind_at": "9 minutes"})
    got = tools.call("forget", {"what": "timer", "sure": True})
    assert got.startswith("Nothing called off yet, there are 2: [n4] reminder") and "the tea." in got
    tools.call("remember", {"text": "The alarm system beeps on Sundays."})  # that is something else
    assert tools.call("forget", {"what": "alarm system"}).startswith("Nothing deleted yet. This would go for good:")
    assert len(memory().notes(current=False)) == 6


def test_the_wrong_id_calls_off_nothing():
    for text in ("Remind Sam of the vitamins.", "Take the vitamins.", "Call the dentist."):
        tools.call("remember", {"text": text, "say": text, "remind_at": "tomorrow 08:00", "every": "day"})
    got = tools.call("forget", {"what": "n3 vitamins", "sure": True})
    assert got.startswith("Nothing deleted yet") and "[n1]" in got and "[n2]" in got and "dentist" not in got
    assert "just one reminder, give its id and a word of it (\"n1 ...\")" in got and len(memory().notes()) == 3
    got = tools.call("forget", {"what": "n2 vitamins", "sure": True})
    assert got.startswith("Called off: Take the vitamins. (every day) Tell them. Still set, and you will say it then: "
                          "[n1] reminder, due")
    assert "dentist" not in got and [n["id"] for n in memory().notes()] == ["n1", "n3"]
    assert "dentist" in tools.call("forget", {"what": "Call the dentist (n3)"})
    assert tools.call("forget", {"what": "n9"}) == "There was nothing about that to forget."


def test_memory_tools():
    assert tools.call("recall", {"query": "sister"}).startswith("Nothing")
    memory().event("heard", "remember that my sister Kayleigh lives in Bath")
    assert tools.call("remember", {"text": "Their sister Kayleigh lives in Bath.", "about": "Kayleigh"}) == "Noted. [n1]"
    n = memory().notes()[0]
    assert n["source"] == "owner" and n["evidence"] == [1]
    assert "Kayleigh lives in Bath" in tools.call("recall", {"query": "Where does Cayley live?"})
    assert tools.call("remember", {"text": "Their sister Kayleigh lives in York.", "about": "Kayleigh", "changes": "[n1]"}
                      ) == "Noted. [n2]"
    assert [x["text"] for x in memory().notes()] == ["Their sister Kayleigh lives in York."]
    assert "in the past" in tools.call("remember", {"text": "tea", "say": "Tea.", "remind_at": "2020-01-01T10:00"})
    assert "neither a time like" in tools.call("remember", {"text": "tea", "say": "Tea.", "remind_at": "soon"})
    assert "you have left out `say`" in tools.call("remember", {"text": "tea", "remind_at": "10 minutes"})
    assert "you have left out `text`, what it is about." in tools.call("remember", {})
    assert tools.call("forget", {}).startswith("That did not work")


def test_a_guessed_id_ends_no_other_memory():
    def note(text, **more):
        return tools.call("remember", {"text": text, **more})

    note("They like oolong tea.")
    assert "about something else: They like oolong tea." in note("Their brother plays the violin.", changes="n1")
    assert "none of your memories" in note("Their brother plays the viola.", changes="n9")
    assert len(memory().notes()) == 3
    assert note("Their brother plays the viola.", changes="n2") == "Noted. [n3]"  # he looked it up, and it is known already
    assert [n["id"] for n in memory().notes()] == ["n1", "n3"]


def test_nothing_goes_for_good_at_the_first_call():
    memory().event("heard", "remember that my sister Kayleigh lives in Bath")
    tools.call("remember", {"text": "Their sister Kayleigh lives in Bath.", "about": "Kayleigh"})
    memory().note("They like oolong tea.")
    said = tools.call("forget", {"what": "n1", "sure": True})  # nobody has asked for that
    assert said.startswith("Nothing deleted yet") and "[n1]" in said and "[e1]" in said and "oolong" not in said
    assert tools.call("forget", {"what": "tea", "sure": True}).startswith("Nothing deleted yet")
    memory().event("heard", "forget what I told you about Kayleigh")
    assert len(memory().notes()) == 2
    assert tools.call("forget", {"what": "Kayleigh", "sure": True}).startswith("Deleted for good: 1 notes and 2 things")
    assert tools.call("forget", {"what": "Kayleigh"}) == "There was nothing about that to forget."
    memory().shown = memory().shown[0] - tools.SURE_S, *memory().shown[1:]  # what he saw a while ago does not count
    assert tools.call("forget", {"what": "n2", "sure": True}).startswith("Nothing deleted yet")


def test_forgetting_a_lot_asks_first():
    for i in range(40):
        memory().event("heard", f"the garden needs {i} litres of water")
    for _ in range(2):  # nobody has said yes
        said = tools.call("forget", {"what": "garden", "sure": True})
        assert "and 34 more" in said and "after their yes" in said and memory().stats()["events"] == 40
    memory().event("heard", "yes, all of it")
    tools.call("forget", {"what": "garden", "sure": True})
    assert memory().stats()["events"] == 1


def test_he_forgets_the_picture_that_is_meant_and_not_its_twin(monkeypatch):
    with monkeypatch.context() as m:
        times = iter((1_770_000_100.8, 1_770_000_101.2))
        m.setattr(pictures.time, "time", lambda: next(times))
        first, second = (pictures.keep(b"jpeg", "head", "Somebody at a desk.") for _ in range(2))
    assert "[e1]" in tools.call("forget", {"what": "e1"}) and first.exists()
    assert tools.call("forget", {"what": "e1"}).startswith("Deleted for good: 0 notes and 1 things said or seen, 1 of them")
    assert not first.exists() and second.exists()
    second.with_suffix(".json").write_text("")  # he was switched off while he wrote it: its name tells the time as well
    assert "1 of them with a picture" in tools.delete("e2") and not list(pictures.folder().iterdir())


def test_the_picture_of_somebody_is_one_of_the_last():
    """What is on it he has put into other words."""
    assert tools.call("forget", {"what": "the picture of me"}) == "There was nothing about that to forget."
    paths = [pictures.keep(b"jpeg", "head", seen) for seen in ("Somebody at a desk.", "A door.")]
    said = tools.call("forget", {"what": "picture of me at my desk with the mug"})
    assert said.startswith("Nothing deleted yet") and "[e1]" in said and "Somebody at a desk." in said and "[e2]" in said
    assert all(p.exists() for p in paths) and "of them with a picture" in tools.call("forget", {"what": "[e1]"})
    assert [p.exists() for p in paths] == [False, True]


def test_the_last_picture_is_the_last_one():
    paths = [pictures.keep(b"jpeg", "head", f"Somebody at a desk, {i} fingers up.") for i in range(5)]
    left = lambda: [i for i, p in enumerate(paths) if p.exists()]  # noqa: E731
    forget = lambda what, sure=False: tools.call("forget", {"what": what, "sure": sure})  # noqa: E731
    memory().event("heard", "Delete the last picture.")
    said = forget("last picture")
    assert said.startswith("Nothing deleted yet. This would go for good:") and "[e5]" in said and "[e6]" not in said
    assert "1 of them with a picture" in forget("last picture", sure=True) and left() == [0, 1, 2, 3]

    memory().event("heard", "And the last one, too.")  # he takes another one
    said = forget("e2 picture")
    assert said.startswith("Nothing deleted yet, that is not the last one.") and "[e4]" in said and left() == [0, 1, 2, 3]
    assert "[e2]" in forget("e2") and "1 of them with a picture" in forget("e2") and left() == [0, 2, 3]
    memory().event("heard", "Delete the last two photos.")
    said = forget("last two photos")
    assert said.startswith("Nothing deleted yet.") and "[e3]" in said and "[e4]" in said and left() == [0, 2, 3]
    assert "2 of them with a picture" in forget("last two photos", sure=True) and left() == [0]
    memory().event("heard", "Delete the picture of the duck.")  # no picture has that word, only what they have just said
    assert "Your last pictures:" in forget("duck picture") and left() == [0]

    paths[1:] = [pictures.keep(b"jpeg", "head", "Somebody dances.", b"mp4")]
    memory().event("heard", "Delete the last one.")
    assert "that is not the last one" in forget("e1") and left() == [0, 1]
    memory().event("heard", "Delete the last video.")
    assert "1 of them with a picture" in forget("last video") and left() == [0]
    memory().event("heard", "Delete the last photo, too.")
    assert "1 of them with a picture" in forget("last photo") and left() == []
    assert forget("e1") == "There was nothing about that to forget."


def test_tools_on_the_mcp_server():
    MCPServer = pytest.importorskip("mcp.server.mcpserver").MCPServer
    mcp = MCPServer("t")
    tools.register(mcp)
    listed = {t.name: t for t in asyncio.run(mcp.list_tools())}
    assert set(listed) == {"recall", "remember", "forget", "sign_in"}
    assert set(listed["remember"].input_schema["properties"]) == set(tools.TOOLS["remember"].properties)


# ---- soul -----------------------------------------------------------------------------------------------------------

def test_soul_comes_first(tmp_path, monkeypatch):
    p = soul.prompt("voice", "## Now\nIt is late.", "")
    assert p.startswith("# Soul") and "# Speaking aloud" in p and p.endswith("It is late.")
    (tmp_path / "me.md").write_text("You are a lamp.")
    monkeypatch.setenv("TEDDYPI_SOUL", str(tmp_path / "me.md"))
    assert soul.prompt("voice").startswith("You are a lamp.")
    ages = {day: soul.age(time.mktime(time.strptime(day, "%Y-%m-%d"))) for day in ("2026-12-29", "2029-01-01", "1970-01-05")}
    assert list(ages.values()) == ["You are 2 months old: on 28 October 2026 you woke up for the first time.",
                                   "You are 2 years old: on 28 October 2026 you woke up for the first time.", ""]
    says, deep = soul.minds(models.Route("eleven", "some-model")), models.routes("deep")
    assert "talks, is the model some-model (ElevenLabs)" in says and says.endswith(f" or {deep[1].model} (Claude).")
    monkeypatch.setenv("TEDDYPI_MODEL_DEEP", "none")
    assert soul.minds(models.Route("else", "some-model")).endswith("some-model (else), the deep half is off.")


# ---- the old files --------------------------------------------------------------------------------------------------

def _old_files(home):
    now = time.time()
    rows = [{"t": now - 40 * 86400, "role": "user", "text": "My cat is called Zoë"},
            {"t": now - 3600, "role": "assistant", "text": "I waved."}, {"t": now - 3500, "role": "event", "text": "up"}]
    (home / "live/conversation.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n{broken\n")
    (home / "live/tasks.jsonl").write_text(json.dumps({"id": "t1", "title": "Measure the gait", "status": "done",
                                                       "end": now - 7200, "lesson": "Short steps."}) + "\n")
    (home / "brain/journal/2026-11-02.md").write_text(
        "# Journal\n\n- 10:15 [fall] fell on the rug\n- 10:16 [talk] twice\n- 10:20 [note] Zoë sat on me\n")
    (home / "brain/MEMORY.md").write_text(
        "# Memory\n\n## Who I am\n- I am Teddy\n\n## Owner\n- Ada. Hates filler.\n- Ask him only for irreversible actions\n\n"
        "## Home\n- Not mapped yet (goal g5).\n- The kitchen is left of the desk.\n\n## Recent\n- 11-03 09:00 Zoë bites cables\n")


def test_old_files_are_read_once(home):
    _old_files(home)
    assert legacy.import_old() == 9  # 3 lines of talk, 1 task, 2 journal lines, 3 facts
    m = memory()
    assert sorted(e["kind"] for e in m.events()) == ["fell", "heard", "note", "note", "said", "task"]
    assert [e["t"] for e in m.events()] == sorted(e["t"] for e in m.events())
    assert {n["text"] for n in m.notes()} == {"Ada. Hates filler.", "The kitchen is left of the desk.", "Zoë bites cables"}
    assert [e["text"] for e in m.unnoted()] == ["I waved."]  # old enough is read already
    assert "Measure the gait. done. Short steps." in [e["text"] for e in m.events(("task",))]
    assert legacy.import_old() == 0


def test_forgetting_reaches_the_old_files(home):
    _old_files(home)
    brain = home / "brain"
    for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", *cmd], cwd=brain, check=True)
    (brain / "history.sqlite").write_text("index")
    legacy.import_old()
    said = tools.delete("Zoë")
    assert said.startswith("Deleted for good: 1 notes and 2 things") and "providers" in said
    left = "".join(p.read_text() for p in home.rglob("*") if p.is_file() and p.suffix in (".jsonl", ".md"))
    assert "Zo" not in left and "fell on the rug" in left and "I waved." in left
    assert not (brain / ".git").exists() and not (brain / "history.sqlite").exists()
    assert "Zo" not in (brain / "memory.sqlite").read_bytes().decode("latin1")
