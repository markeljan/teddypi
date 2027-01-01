"""What is new in him, and from when to when he was switched off (mind/since.py)."""

import asyncio
import time
from datetime import datetime

import pytest
from test_voice_talk import house, soon  # noqa: F401

from teddypi.core.files import keep
from teddypi.core.paths import user_dir
from teddypi.mind import since
from teddypi.mind.memory import Memory, memory

NOW = datetime(2027, 1, 1, 12, 15).timestamp()
OFF = datetime(2026, 12, 29, 18, 16).timestamp()


@pytest.fixture
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(since, "NEWS", tmp_path / "NEWS.md")
    monkeypatch.setattr(since, "UPTIME", tmp_path / "uptime")
    (tmp_path / "NEWS.md").write_text(
        "# What is new in me\n\nFor whoever asks.\n\n## 1 January\n- I sing in tune.\n- I can juggle two balls: say\n"
        '  "juggle".\n\n## 31 December\n- I whistle louder.\n')
    return Memory(tmp_path / "memory.sqlite")


def test_what_came_with_a_version_is_new_for_a_week(mem):
    mem.event("heard", "Goodnight, Teddy.", t=OFF)
    assert since.news(mem, NOW) == ""
    since.look(mem, NOW - 600)
    told = since.news(mem, NOW)  # what somebody can say to him at once comes first
    assert told.startswith("# What is new in you\n\n") and told.endswith(
        'Updated today at five past twelve in the afternoon, and new since then:\n- I can juggle two balls: say "juggle".\n'
        "- I sing in tune.\n- I whistle louder.")
    assert "juggle" in mem.recall("when did you learn to juggle?")[0]["text"]
    assert not mem.unnoted()[1:]  # the observer has nothing to read but the talk

    since.look(mem, NOW + 60)  # started again, and nothing has changed
    since.NEWS.write_text("- I can stand on my toes.\n" + since.NEWS.read_text())
    since.look(mem, NOW + 2 * 86400)
    told = since.news(mem, NOW + 2 * 86400)
    assert told.index("Updated today at a quarter past twelve in the afternoon, and new since then:\n- I can stand on my toes."
                      ) < told.index("Updated Fri 1 Jan 12:05, and new since then:\n- I can juggle")
    assert "juggle" not in since.news(mem, NOW + 8 * 86400) and "toes" in since.news(mem, NOW + 8 * 86400)
    assert since.news(mem, NOW + 10 * 86400) == ""


def test_to_whoever_has_never_talked_with_him_nothing_is_new(mem):
    since.look(mem, NOW)
    assert since.news(mem, NOW) == "" and not mem.events(("learn",))


def test_he_tells_it_unasked_once(mem):
    assert since.unasked(mem, NOW) == ""
    mem.event("heard", "Goodnight, Teddy.", t=OFF)
    since.look(mem, NOW)
    assert since.unasked(mem, NOW + 60) == since.UNASKED
    mem.event("said", "Hello. It is noon.", t=NOW + 70)
    assert since.unasked(mem, NOW + 600) == since.UNASKED
    mem.event("said", "Hello. I can juggle two balls now.", t=NOW + 700)
    assert since.unasked(mem, NOW + 800) == "" and "I sing in tune." in since.news(mem, NOW + 800)


def test_on_the_second_day_nobody_hears_it_unasked(mem):
    mem.event("heard", "Goodnight, Teddy.", t=OFF)
    since.look(mem, NOW)
    assert since.unasked(mem, NOW + 90_000) == "" != since.news(mem, NOW + 90_000)


def built(name: str, at: float, **more) -> None:
    keep(user_dir() / "workshop" / f"{name}.json", {
        "name": name, "wish": f"learn to {name}", "title": f"my {name}", "says": f"I can {name} now.", "state": "kept", "t": at,
        "live": [["a", "b"]], "live_at": at} | more)


def test_what_he_has_built_himself_is_new_too(mem):
    built("hum", NOW - 600)
    told = since.news(mem, NOW)
    assert told.startswith("# What is new in you\n\nAsked what is new") and told.endswith(  # without a word about an update
        "Make nothing up.\n\nBuilt into yourself today at five past twelve in the afternoon:\n- My hum: I can hum now.")
    mem.event("heard", "Goodnight, Teddy.", t=OFF)
    since.look(mem, NOW - 300)
    built("purr", NOW - 60)
    for name, more in {"bark": {"live": []}, "other-ears": {"branch": "other-ears"}, "neck": {"default": {"setting": "neck"}}}.items():
        built(name, NOW - 30, **more)  # taken back, another version of him, and a setting
    told = since.news(mem, NOW)
    assert "You have had an update." in told and told.count("Built into yourself") == 2
    assert told.index("I can purr now.") < told.index("I can juggle two balls") < told.index("I can hum now.")
    assert "purr" not in since.news(mem, NOW + 8 * 86400)


def test_that_he_has_built_something_he_tells_once_too(mem):
    built("purr", NOW)
    mem.event("said", "Hello. It is noon.", t=NOW + 70)
    assert since.unasked(mem, NOW + 600) == since.UNASKED
    mem.event("said", "Listen, I can purr.", t=NOW + 700)
    assert since.unasked(mem, NOW + 800) == ""


@pytest.mark.parametrize(("on_for_s", "minutes_before", "knows"), [
    (600, 0, True), (3 * 86400, 0, False), (600, 3 * 1440 - 380, False)])
def test_he_knows_since_when_he_was_switched_off(mem, on_for_s, minutes_before, knows):
    """minutes_before: so much later than that somebody switched him off."""
    row = "{},12.41,,31,48.1,0.4,5200,eth0,1\n"
    since.UPTIME.write_text(f"{on_for_s - 0.5} 900.0\n")
    (path := user_dir() / "pulse.csv").parent.mkdir(parents=True, exist_ok=True)
    minutes = [*(OFF + 60 * (i + minutes_before) for i in range(-3, 1)), *(NOW - on_for_s + 60 * i for i in range(1, 9))]
    path.write_text("time,volts,volts_per_hour,servo_c,computer_c,load,free_mb,network,rested\n" + "".join(
        row.format(time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(t))) for t in minutes) + "2027-01-0")
    off = since.off(NOW)
    assert off == ((OFF, NOW - 599.5) if knows else None)
    if knows:
        assert mem.lately(NOW, off) == (
            "You were switched off for 2 days and 18 hours, from Tue 29 Dec 18:16 until today at five past twelve in the "
            "afternoon, and of that time you know nothing. Since then you have not moved.")


def test_without_such_a_file_he_says_nothing_about_it(mem):
    assert since.off(NOW) is None


def test_what_he_did_before_somebody_switched_him_off_for_the_night(mem):
    for h in (18.5, 22):
        mem.event("moved", "wave: done (6.0 s)", t=NOW - 12.25 * 3600 + (h - 24) * 3600)
    off = (NOW - 13.25 * 3600, NOW - 4 * 3600)  # from 23:00 to 8:15
    assert mem.lately(NOW, off).startswith(
        "You were switched off for 9 hours, from Thu 31 Dec 23:00 until today at a quarter past eight in the morning, and of "
        "that time you know nothing. Last night you did 2 moves from 18:30 to 22:00: wave 2.")


def test_both_stand_in_front_of_him_when_somebody_talks_to_him(mem, house):  # noqa: F811
    async def run():
        async with house() as h:
            memory().event("heard", "Goodnight, Teddy.", t=time.time() - 9000)
            since.look(memory())
            since.UPTIME.write_text("600 2400")
            (path := user_dir() / "pulse.csv").parent.mkdir(parents=True, exist_ok=True)
            path.write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z,12.4\n", time.localtime(time.time() - 8000)))
            await h.somebody_says("Hello Teddy.", lambda e: e.speaks("Hello.", 0.4))
            await soon(lambda: h.eleven.prompt)
            now = h.eleven.prompt.partition("# Now\n\n")[2]
            assert "\n- I can juggle two balls: say" in h.eleven.prompt and "You were switched off for 2 hours, from " in now
            assert since.UNASKED in now
    asyncio.run(run())


def test_the_real_list_can_be_read():
    assert all(len(line) < 160 and line.endswith((".", "?")) for line in since.lines()) and len(since.lines()) > 5
