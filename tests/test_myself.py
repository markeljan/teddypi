"""How he works, asked in the words of people, and answered from his own papers without a model."""

import re
import time

import pytest

from teddypi.core import settings
from teddypi.mind import myself

SAID = {"stop", "wait", "hold on", "slower", "bigger", "with the other hand", "practise", "update yourself", "forget that"}


@pytest.mark.parametrize("asked, of", [
    ("How do you know that you are falling?", "falling"), ("What brain do you run on?", "think with"),
    ("Do you record what I say?", "hear and see go"), ("What if the wifi goes down?", "without the internet"),
    ("Why can't you turn your head further?", "head further"), ("How did you learn to dance?", "dance"),
    ("How do you change your own code?", "build new things"), ("How do you work?", "do you work"),
    ("What happens when I pull the plug?", "switches you off"), ("Do you have a map of the house?", "standing")])
def test_a_plain_answer_comes_first(asked, of):
    first = myself.find(asked)[0]
    assert first.where.startswith(myself.PLAIN) and of in first.where


def test_every_question_of_the_paper_finds_its_answer():
    assert len(myself.questions()) > 30 and all(myself.find(q, 1)[0].where.endswith(q) for q in myself.questions())


def test_he_tells_how_he_is_set_now():
    said = myself.how("How hot may you get?", 1)
    assert "My settings now: heat limit: " in said and "degrees Celsius; heat stop: " in said
    names = {n.partition(" (")[0] for n in settings.names()}
    quoted = {q for p in myself._read(myself._files(False))[0] if p.where.startswith(myself.PLAIN)
              for q in re.findall(r'"([a-z][a-z ]+)"', p.text)}
    assert quoted - SAID <= names  # a setting that has another name by now is not found


def test_the_places_in_his_code():
    found = myself.find("restart the programs that use the changed files", 6, code=True)
    assert any(p.where.startswith("src/teddypi/workshop/") for p in found)
    assert re.search(r"\.py:\d+", myself.how("latch", 6, code=True))
    began = time.perf_counter()
    assert myself.how("xylophone quux") == "" and time.perf_counter() - began < 0.2
