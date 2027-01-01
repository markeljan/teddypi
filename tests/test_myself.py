"""How he works, asked in the words of people, and answered from his own papers without a model."""

import re
import time

import pytest

from teddypi.core import settings
from teddypi.mind import myself

SAID = {"stop", "wait", "hold on", "slower", "bigger", "with the other hand", "practise", "update yourself", "forget that",
        "a bit to the left", "straight on now", "a bit further", "ten more steps", "map this room",
        "tell me when somebody comes in", "show me all your waves", "use the second one from now on", "kick the ball"}


@pytest.mark.parametrize("asked, of", [
    ("How do you know that you are falling?", "falling"), ("What brain do you run on?", "think with"),
    ("Do you record what I say?", "hear and see go"), ("What if the wifi goes down?", "without the internet"),
    ("Why can't you turn your head further?", "head further"), ("How did you learn to dance?", "dance"),
    ("How do you change your own code?", "build new things"), ("How do you work?", "do you work"),
    ("What happens when I pull the plug?", "switches you off"), ("Do you have a map of the house?", "map of the rooms"),
    ("How do you know where you are?", "standing"), ("Teddy, where are you?", "standing"),
    ("Which way are you facing?", "standing"), ("Who are you?", "do you work"),
    ("Do you know who I am?", "who somebody is"), ("What do you know about me?", "remember"),
    ("How do you know when to stop?", "says stop"), ("How do you follow me?", "follow them"), ("Can you come to me?", "come to somebody"),
    ("What do you do when something stands in your way?", "in your way"), ("How do you get around a chair?", "in your way"),
    ("Can I drive you with my phone?", "steer you"), ("Why do you interrupt yourself?", "interrupt yourself"),
    ("Why do you stop talking in the middle of a sentence?", "interrupt yourself"), ("How far can you walk in one go?", "walk"),
    ("What can't you do?", "can you not do"), ("How do you find my keys?", "find a thing"), ("How do you wave?", "wave"),
    ("How do you know when somebody comes in?", "watch for something"), ("How do you copy my pose?", "copy somebody"),
    ("What's new?", "new in you"), ("What have you learned lately?", "new in you"), ("Can you play football?", "kick a ball"), ("Can you throw a ball?", "can you not do"), ("How do you stand on one leg?", "balance")])
def test_a_plain_answer_comes_first(asked, of):
    first = myself.find(asked)[0]
    assert first.where.startswith(myself.PLAIN) and of in first.where


def test_every_question_of_the_paper_finds_its_answer():
    assert len(myself.questions()) > 30 and all(myself.find(q, 1)[0].where.endswith(q) for q in myself.questions())
    too_long = [p.where for p in myself._read(myself._files(False))[0] if p.where.startswith(myself.PLAIN) and len(p.text) > myself.PIECE]
    assert not too_long  # he would never hear the end of it


def test_he_tells_how_he_is_set_now():
    said = myself.how("How hot may you get?", 1)
    assert "My settings now: heat limit: " in said and "degrees Celsius; heat stop: " in said
    names = {n.partition(" (")[0] for n in settings.names()}
    quoted = {q for p in myself._read(myself._files(False))[0] if p.where.startswith(myself.PLAIN)
              for q in re.findall(r'"([a-z][a-z ]+)"', p.text)}
    assert quoted - SAID <= names  # a setting that has another name by now is not found


@pytest.mark.parametrize("wish, where", [
    ("undo the last build", "workshop/builder.py"), ("stop talking when somebody interrupts you", "voice/talk.py"),
    ("which wave you do when somebody says wave", "motion/usual.py")])
def test_the_places_in_his_code(wish, where):
    assert any(p.where.startswith(f"src/teddypi/{where}:") for p in myself.find(wish, 6, code=True))


def test_a_place_in_his_code_is_called_as_it_is_and_what_never_runs_comes_later():
    code = '''"""What this file is for."""

def first():
    """Says something."""

class Second:
    x: int = 0

    def third(self):
        """Says something, too."""

def fourth():
    """The last one."""
'''
    assert [where for where, _ in myself._sayings("a.py", code)] == ["a.py:1", "a.py:3 first", "a.py:9 Second.third", "a.py:12 fourth"]
    found = [p.where for p in myself.find("remember where things are in the room", 6, code=True) if ".py:" in p.where]
    assert found and not found[0].startswith(myself.ASLEEP)
    assert re.search(r"\.py:\d+", myself.how("latch", 6, code=True))
    began = time.perf_counter()
    assert myself.how("xylophone quux") == "" and time.perf_counter() - began < 0.2
