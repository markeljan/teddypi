"""Rock, paper, scissors, and I spy (teddypi.voice.games). How he plays them: test_voice_talk.py."""

from collections import Counter

import pytest

from teddypi.voice import games


@pytest.mark.parametrize("his, theirs, said", [
    ("rock", "paper", "They have paper, and you have rock. Paper covers rock: they have won. Tell them."),
    ("scissors", "paper", "They have paper, and you have scissors. Scissors cut paper: you have won. Tell them."),
    ("paper", "paper", "They have paper, and you have paper, too: nobody has won. Tell them."),
    ("rock", "none", games.NO_HAND)])
def test_who_has_won(his, theirs, said):
    assert games.outcome(his, theirs) == said


def test_every_sign_beats_one_and_loses_to_one():
    for his in games.BEATS:
        ends = ["nobody" if "nobody" in said else "he" if "you have won" in said else "they"
                for said in (games.outcome(his, theirs) for theirs in games.BEATS)]
        assert sorted(ends) == ["he", "nobody", "they"]
    assert "you have " in games.outcome("", "rock")  # he has not said which


def test_he_keeps_the_score():
    """ "So far it is one each", and it was one to none for him, and a draw. And asked who had won, "Two to one." It was two to
    none (2027-01-01)."""
    tally = Counter()
    for his, theirs, so_far in (("paper", "paper", ""), ("rock", "rock", "nobody has a point"),
                                ("rock", "scissors", "it is one to none for you"), ("scissors", "rock", "it is one each"),
                                ("rock", "none", ""), ("scissors", "rock", "it is two to one for them")):
        assert games.outcome(his, theirs, tally).partition(" So far ")[2].partition(".")[0] == so_far
    for words in ("Good. Best of three. Rock, paper, scissors!", "Let's play rock, paper, scissors.", "Let's start over.",
                  "New game. Rock, paper, scissors!", "First to five.", "You win. Let's do rock, paper, scissors again."):
        assert games.begins_anew(words), words
    for words in ("Rock, paper, scissors!", "Again. Paper, scissors, stone!", "So who has won?", "That was the best of them.",
                  "Who has won at rock, paper, scissors?", "What is the score now?", "I like rock, paper, scissors.",
                  "You start over there."):
        assert not games.begins_anew(words), words


def test_his_sign_is_not_the_name_of_the_game():
    for said, sign in {"Rock.": "rock", "Ready. Rock, paper, scissors. Paper!": "paper", "Rock, paper, scissors!": "",
                       "Paper, scissors, stone!": "", "Stone.": "rock",
                       "Looking.": "", "👋 Scissors, this time.": "scissors"}.items():
        assert games.sign(said) == sign, said


def test_a_round_begins_when_they_say_it_and_not_when_they_talk_about_it():
    for words in ("Rock, paper, scissors!", "Again: rock paper scissors", "Rock, paper, and scissors, go!",
                  "Ready? Rock, paper, scissors!", "And once more. Rock, paper, scissors!", "Okay, rock, paper, scissors, go.",
                  "Let's play again. Rock, paper, scissors!", "Rock, paper, scissors, what do you have?",
                  "Once more: rock, paper, scissors!", "No, again, rock paper scissors.", "Paper, scissors, stone!",
                  "Scissors, paper, rock!"):
        assert games.ROUND.search(words), words
    for words in ("Let's play rock, paper, scissors.", "Do you want to play rock, paper, scissors?", "Rock, paper, scissors?",
                  "What are the rules of rock, paper, scissors?", "How about rock, paper, scissors?", "Put paper on the rock.",
                  "Let's do rock, paper, scissors.", "Three rounds of rock, paper, scissors.", "I like rock paper scissors.",
                  "Do you know rock, paper, scissors?", "Teach me rock, paper, scissors."):
        assert not games.ROUND.search(words), words
        assert games.only_named(words) == ("Put" not in words), words


def test_he_looks_once_more_only_while_it_is_about_their_hand():
    for words in ("Here.", "How about now?", "Can you see it now?", "Like this?", "It's paper.", "Okay, now.", "Look!"):
        assert games.SHOWS.search(words), words
    for words in ("Now let's play I spy. You start.", "What time is it?", "Who won?", "Stop, that's enough now.",
                  "I have to go to the kitchen now, because the kettle is boiling over."):
        assert not games.SHOWS.search(words), words


def test_what_he_spies_is_what_he_is_told_to_say():
    said = games.says_so("the bookshelf", "brown", "To your left.")
    assert "What you spy is the bookshelf: brown, to your left." in said and "something beginning with B." in said
    assert "nothing" in games.says_so("", "", "") and games.spied("a lamp").startswith("What you spy is the lamp. ")
    for words, before in {"I spy, with my little eye, something beginning with S.": 0, "Fine. I spy with my": 1,
                          "I spy a shoe, and it is red.": 0, "I will. I spy an apple.": 2,
                          "Yes, I know I spy. You start.": None, "I spy is a fine game.": None,
                          "One of us says, I spy, with my little eye, something beginning with B.": None,
                          "It goes like this: I spy, with my little eye.": None,
                          "One says, I spy with my little eye. Shall I? I spy, with my little eye": 10}.items():
        assert games.spies(words) == before, words
    for words in ("My turn. I spy with my little eye something yellow.", "Let's play I spy. I'll start."):
        assert games.THEIR_RIDDLE.search(words), words
    for words in ("Now let's play I spy. You start.", "Let's play I spy.", "Another one.", "Your turn."):
        assert not games.THEIR_RIDDLE.search(words), words


@pytest.mark.parametrize(("lines", "asks", "begins", "his"), [
    (["Let's play I spy. You start."], "What is there?", False, True),
    (["Do you know I spy?"], "", True, True),
    (["Do you want to play a game?", "You choose."], "", True, True),  # nobody has named it: he began by himself
    (["Do you want to play a game?", "You choose."], "What is there for I spy?", False, True),
    (["Do you want to play a game?", "You choose."], "What is there?", False, False),
    (["Let's play I spy. You start.", "I give up.", "Again!"], "What is there?", False, True),
    (["Let's play I spy. You start.", "I give up.", "One more time!"], "What is there?", False, True),
    (["Let's play I spy. You start.", "I give up.", "Show me another wave."], "What is there?", False, False),
    (["I spy with my little eye something yellow."], "What is yellow, for I spy?", False, False),
    (["I spy with my little eye something yellow.", "No, guess again."], "What is yellow, for I spy?", False, False),
    (["I spy with my little eye something yellow.", "No. One more try."], "Is anything yellow there?", False, False),
    (["I spy with my little eye something yellow.", "It is your turn to guess."], "What is yellow?", False, False),
    (["I spy with my little eye something yellow.", "Yes! Your turn."], "What is there?", False, True),
    (["I spy with my little eye something yellow.", "Yes, right."], "", True, True),
    (["Let's play I spy. I'll start.", "Something round.", "No, try again."], "What is round?", False, False),
    (["Simon says, wave.", "Your turn."], "Are they standing?", False, False),
    (["What do you see?"], "What is there?", False, False)])
def test_whose_riddle_it_is(lines, asks, begins, his):
    """In the middle of guessing theirs, "No, guess again." would have brought a riddle of his own (2027-01-01)."""
    assert games.his_riddle(lines, False, False, asks, begins) is his
    if not games.I_SPY.search(lines[-1]):  # they still guess at his
        assert not games.his_riddle(lines, True, True, asks, begins)


def test_he_begins_i_spy_only_when_they_want_to_play():
    for words in ("Let's play I spy.", "How about I spy?", "I spy!", "I'd like to play I spy.", "Now I spy. You begin."):
        assert games.invites(words), words
    for words in ("I don't want to play I spy.", "We played I spy yesterday.", "I like I spy.", "Stop playing I spy.",
                  "No more I spy.", "Thanks for playing I spy with me.", "Let's play something."):
        assert not games.invites(words), words
