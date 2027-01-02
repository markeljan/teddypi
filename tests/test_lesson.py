"""What people say while they show him a move with their hands (voice/lesson.py). The sentences are made up."""

import pytest

from teddypi.voice.lesson import ANOTHER, TEACHES, as_read, its_name, starts_over


@pytest.mark.parametrize("heard", [
    "No, wrong. Let me start over.", "No, wrong", "Oh, that was wrong. Once more from the beginning.", "Start over, please.",
    "Sorry, let me do that again.", "Wait, that's not right. Let me show you again.", "No, no. Not like that.",
    "Can I start over?", "Oh. I show you once more.", "Sorry, my hand slipped. I'll start from the beginning.",
    "Begin again, please.", "Oops. Wrong arm.", "Hmm, that wasn't right.", "I messed that up.", "Sorry, again.",
    "Scratch that.", "I got it wrong, sorry.", "That's not it.", "Okay, let's start from the top.",
    "Teddy, that was all wrong.", "Let me try that one more time.", "I want to start again.", "No. Let's do it once more.",
    "It's not quite right, let me begin again.", "My hand slipped. Once more from the beginning.", "Again, from the top.",
    "All from the beginning, please."])
def test_they_begin_anew(heard):
    assert starts_over(heard)


@pytest.mark.parametrize("heard", [
    "Up, down, and up again.", "I move your arm over your head.", "From the left to the right.", "Once more up.",
    "And again. And again.", "Up again, like this.", "Then it goes over your head.", "Start from the left.", "We start here.",
    "Nothing wrong with that.", "What's wrong?", "Is something wrong?", "Is that wrong?", "You can't do it wrong.",
    "You are doing that right.", "That's right.", "I move your arm, and you remember it.", "Don't start over!",
    "We don't have to start over.", "No need to start again.", "Tomorrow I'll show you again.",
    "From the top, down to the side.", "Again from the top to the bottom.", "It starts from the top of your head.",
    "Good. Once more.", "That one is the royal wave.", "Not so fast.", "No.", "Does that hurt?", "Do it again.",
    "Once more, please.", "Try again!", "And down it goes, over and over again.", "No, that was good.",
    "Start over there, at the shoulder.", "That's not bad.", "Wrong?", "I show you my favorite move.", "It's not hard.",
    "That's the wrong way round, isn't it?"])
def test_that_is_part_of_the_move_or_about_something_else(heard):
    assert not starts_over(heard)


@pytest.mark.parametrize("name, heard, read, its", [
    ("royal way", "Call it the royal way.", "Call it the royal wave.", "royal wave"),
    ("royal_way", "Call it the royal way.", "Call it the royal wave", "royal wave"),
    ("dark wave", "It's the dark wave.", "It's the duck wave.", "duck wave"),
    ("propeller", "That one is the propeller.", "That one is the propeller.", "propeller"),
    ("helicopter", "That's the helicopter.", "That's the helicopters.", "helicopter"),  # he leaves out what does not matter
    ("duck wave", "What would you call it?", "What would you call it?", "duck wave"),  # his own idea
    ("royal wave", "That one is the royal wave.", "", "royal wave"),  # nobody else has heard it
    ("windmill", "It's the windmill.", "Is there any tea left?", "windmill")])
def test_its_name_as_the_better_ears_have_it(name, heard, read, its):
    assert as_read(name, heard, read) == its


@pytest.mark.parametrize("heard, name", [
    ("That's the royal wave.", "royal wave"), ("Up, down, and up again. That's the royal wave.", "royal wave"),
    ("This one is the helicopter.", "helicopter"), ("Call it the duck wave, please.", "duck wave"), ("Its name is Bob.", "Bob"),
    ("And that's called the queen's wave, by the way.", "queen's wave"),
    ("You can call that one the snow angel.", "snow angel"),
    ("That one is the wave with both hands.", "wave with both hands"), ("This is my secret handshake.", "secret handshake")])
def test_what_they_call_it(heard, name):
    assert its_name(heard) == name


@pytest.mark.parametrize("heard", [
    "That's the hard part.", "That's the way.", "This one is the last one.", "That's the right arm.", "Call it a day.",
    "You can call it whatever you like.", "Is that the royal wave?", "Don't call it the royal wave.", "That's the best wave.",
    "Up like this, and down.", "That's how it is called.", "Call me later.", "It's not the royal wave.", "What is it called?",
    "That's the most beautiful wave.", "This is my move.", "I'll call it something later.", "That's it.", "That's the wave."])
def test_that_is_no_name(heard):
    assert not its_name(heard)


@pytest.mark.parametrize("heard", [
    "Let me show you another one.", "Now let me teach you another one.", "I'll show you one more.", "Here's another one.",
    "I have another one for you.", "I want to show you something new.", "Now I'd like to show you a different wave."])
def test_it_is_another_move(heard):
    assert ANOTHER.search(heard)


@pytest.mark.parametrize("heard", [
    "Let me show you one more time.", "No, wrong. Let me start over.", "Let me show you again.", "Show me another one.",
    "Do another one.", "I won't show you another one.", "That last one was wrong. Let me show you again."])
def test_it_is_the_same_once_more_or_none(heard):
    assert not (ANOTHER.search(heard) or TEACHES.search(heard))
