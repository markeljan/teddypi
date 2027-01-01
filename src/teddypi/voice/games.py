"""Two games whose rules his voice knows and does not keep (2027-01-01). Rock, paper, scissors: his sign is drawn here, and
his program says it at once, looks at their hand and reckons who has won. Left to itself his voice had rock first, 6 of 6
times, and when it had seen the other hand it changed its own: "Scissors. I win. Scissors cut paper." With a sign that was
drawn for it, it said that one in 5 of 13 rounds, and none in 6. And at "best of three" it got the score wrong, 2 of 2 times.
I spy: what he has spied is taken from his picture here, else he gave it away, or it was "the lamp", and there was no lamp."""

import random
import re
from collections import Counter
from collections.abc import Sequence

BEATS = {"rock": "scissors", "scissors": "paper", "paper": "rock"}
SO = {"rock": "Rock breaks scissors", "scissors": "Scissors cut paper", "paper": "Paper covers rock"}
NAME = re.compile(r"\b(?:(?:rock|stone|paper|scissors)\W+){2}(?:and )?(?:rock|stone|paper|scissors)\b", re.I)
# At "Let's play rock, paper, scissors" nobody holds out a hand yet: he had said "Rock." and looked for one, 5 of 6 times
ROUND = re.compile(r"(?:^|[.!?:;])(?:(?!\b(?:play\w*|games?|rules?|rounds? of|know|like|how|what|about|want|called|teach"
                   r"|explain|shall|let['’]?s (?:do|have|try) rock)\b)[^.!?:;])*" + NAME.pattern + r"(?!\W*\?)", re.I)
# ... and when they begin a new game, nobody has won a round of it yet
AT_NOUGHT = re.compile(r"\b(?:best (?:out )?of|first to) (?:\d+|two|three|five|seven|nine|ten)\b"
                       r"|\b(?:new|another) (?:game|match)\b|\b(?:start|begin)\w* (?:over(?! (?:here|there))|anew)\b"
                       r"|\bfrom (?:zero|scratch|the (?:start|beginning))\b", re.I)
PLAYS, SCORE = re.compile(r"\b(?:play\w*|game|match|let['’]?s|again)\b", re.I), re.compile(r"\b(?:who|score)\b", re.I)
SO_MANY = ("none", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
SIGN = re.compile(r"\b(?:rock|stone|paper|scissors)\b", re.I)
LOOK = ("They play rock, paper, scissors with you, and this is what your eyes see. Which sign does the hand make that is held "
        "out to you: rock (a fist), paper (a flat hand) or scissors (two fingers)? none: there is no such hand.")
SIGNS = {"type": "object", "properties": {"sign": {"type": "string", "enum": [*BEATS, "none"]}}, "required": ["sign"],
         "additionalProperties": False}
NO_HAND = "You have looked, and no hand is held out to you. Ask them to hold theirs in front of your eyes."
# At "Let's play rock, paper, scissors" he looked already: "Your hand is not up yet. Show me, then I will say mine."
NOT_YET = ("There is nothing to look at yet: they hold out their hand when they say \"Rock, paper, scissors!\" Say \"Ready.\", "
           "if you have not said it, and nothing else.")
LOOKS, HOLDS_UP_S = 3, 1.5  # so often he looks for it, and so long after he has asked for it
SHOWS = re.compile(r"^(?=\s*(?:\S+\s+){0,8}\S*\s*$)(?!.*\b(?:who|when|where|why|tell|let['’]?s|play|spy|stop|enough)\b)"
                   r".*\b(?:here|now|this|that|there|see|look|hand|fist|ready|okay|yes|rock|stone|paper|scissors)\b",
                   re.I | re.S)
LET_ME_LOOK = "Let me look."
ALOUD = *(f"{sign.capitalize()}." for sign in BEATS), LET_ME_LOOK  # he has recorded them, so that his comes with theirs

I_SPY, SPIES = re.compile(r"\bi spy\b", re.I), re.compile(r"\bi spy\W+(?:with|some|an?\b|the\b)", re.I)
# "One of us says, I spy, with my little eye ..."
TELLS_HOW = re.compile(r"\b(?:say|says|goes|is|like|this|with|call\w*)\W*$", re.I)
HIS_TURN = re.compile(r"\b(?:again|another|more|next|now you|you (?:start|begin|go)|your turn|go (?:on|ahead|first))\b", re.I)
ELSE = re.compile(r"\b(?:look|see|show|watch|picture|photo|joke|riddle|story|song|sing|move|dance|wave)\b", re.I)
# "I spy with my little eye something green." "Something that you can eat." Then he is the one who guesses ...
THEIR_RIDDLE = re.compile(r"\b(?:i['’]?(?:ll| will)? (?:start|begin|go first)|my turn)\b"
                          r"|\b(?:i spy|little eye)\b[^.!?]*\bsomething\b"
                          r"|(?:^|[.!?])\W*(?:(?:it['’]?s|it is|okay|now|and|well|yes|no)\W+)*something\b(?! else)", re.I)
# ... until it is his turn again
YOUR_TURN = re.compile(r"\b(?:now you\b(?! (?:guess|try|have|can|may|know))|you (?:start|begin|go)\b(?! on guessing)"
                       r"|your turn\b(?! to guess))", re.I)
THEY_BEGIN = re.compile(r"\byou\b[^.!?]*\b(?:start|begin|first|go)\b|\byour turn\b", re.I)  # he leaves that to them
INVITES = re.compile(r"\b(?:let['’]?s|play|how about|what about|again|another|now|start|begin|go|turn|please)\b"
                     r"|^\W*i spy\W*$", re.I)
NO_GAME = re.compile(r"\b(?:not|never|no more|stop\w*|enough|instead|later|tomorrow|yesterday)\b|n['’]?t\b", re.I)
SPY = ("You play I spy, and this is what your eyes see. Choose one thing in it that the others are to guess. It stands there "
       "plainly, and it is no person. thing: what anybody would call it, one or two words, without its colour. colour: one "
       "word. where: where it is, in a few words, as if you told it to somebody in the same room.")
THING = {"type": "object", "properties": {name: {"type": "string"} for name in ("thing", "colour", "where")},
         "required": ["thing", "colour", "where"], "additionalProperties": False}


def drawn() -> str:
    return random.choice([*BEATS])


def sign(said: str) -> str:
    """Which of the three he has, in what he has said. The name of the game is none."""
    found = SIGN.search(NAME.sub(" ", said))
    return found[0].lower().replace("stone", "rock") if found else ""


def begins_anew(said: str) -> bool:
    return bool(AT_NOUGHT.search(said) or NAME.search(said) and PLAYS.search(said) and not (
        ROUND.search(said) or SCORE.search(said)))


def only_named(said: str) -> bool:
    """They have only spoken of the game: nobody holds out a hand for that."""
    return bool(NAME.search(said)) and not ROUND.search(said)


def score(tally: Counter[str]) -> str:
    """As he says it aloud. Of "none for you and two for them" he made "two to one", when they asked who had won."""
    his, theirs = (SO_MANY[n] if (n := tally[of]) < len(SO_MANY) else str(n) for of in ("you", "they"))
    if tally["you"] == tally["they"]:
        return f"it is {his} each" if tally["you"] else "nobody has a point"
    return f"it is {his} to {theirs} for you" if tally["you"] > tally["they"] else f"it is {theirs} to {his} for them"


def outcome(his: str, theirs: str, tally: Counter[str] | None = None) -> str:
    """What he is told when he has seen their hand. tally: who has won how many rounds so far. This one comes on top."""
    if theirs not in BEATS:
        return NO_HAND
    his = his or drawn()  # he has not said it, and nobody can tell what he had in mind
    who = "nobody" if his == theirs else "you" if BEATS[his] == theirs else "they"
    says = f"They have {theirs}, and you have {his}" + (
        ", too: nobody has won." if who == "nobody" else f". {SO[his if who == 'you' else theirs]}: {who} have won.")
    if tally is not None:
        tally[who] += 1
        if tally.total() > 1:
            says += f" So far {score(tally)}."
    return f"{says} Tell them."


def spied(thing: str, colour: str = "", where: str = "") -> str:
    """What he knows of the thing that he has spied. Asked for it he had told them more: "The lamp. White, and still switched
    off." Nobody had seen that."""
    what = ", ".join(s[0].lower() + s[1:] for s in (colour.strip(" ."), where.strip(" .")) if s)
    return f"What you spy is the {its_name(thing)}{f': {what}' if what else ''}. You have seen no more of it than that."


def says_so(thing: str, colour: str, where: str) -> str:
    """What he is told when he has looked for something to spy."""
    if not (name := its_name(thing)):
        return "You have looked, and there is nothing ahead of you that would do. Say so."
    return (f"You have looked. {spied(thing, colour, where)} Say now: \"I spy, with my little eye, something beginning with "
            f"{name[0].upper()}.\" What it is you say only when they have guessed it, or give up.")


def spies(said: str) -> int | None:
    """After how many of his words he begins with a riddle of his own, if he does."""
    return next((len(said[:m.start()].split()) for m in SPIES.finditer(said) if not TELLS_HOW.search(said[:m.start()])), None)


def his_riddle(lines: Sequence[str], is_open: bool, plays: bool, asks: str = "", begins: bool = False) -> bool:
    """I spy: is he to think of something now? lines: what they have said, the newest last. is_open: they still guess at what he
    thought of last. plays: and they have done nothing else since. asks: his question to his eyes. begins: he has begun with "I
    spy, with my little eye". When they have solved one, "Another one, please." is about the next, whatever he asks his eyes:
    he had looked in general, and chose for himself, 2 of 3 times (2027-01-01)."""
    now = lines[-1] if lines else ""
    if THEIR_RIDDLE.search(now):
        return False
    if I_SPY.search(now):
        return True
    if is_open or begins:
        return not is_open
    last = next((s for s in reversed(lines) if THEIR_RIDDLE.search(s) or I_SPY.search(s) or YOUR_TURN.search(s)), "")
    if not asks or THEIR_RIDDLE.search(last):
        return False
    return bool(I_SPY.search(asks) or HIS_TURN.search(now) and not ELSE.search(now) and (
        plays or any(map(I_SPY.search, lines))))


def invites(said: str) -> bool:
    """They want to play it now, and he is the one to begin. "I don't want to play I spy." "We played I spy yesterday." """
    return bool(I_SPY.search(said) and INVITES.search(said)) and not NO_GAME.search(said)


def its_name(thing: str) -> str:
    return re.sub(r"^(?:the|an?) ", "", thing.strip(" ."), flags=re.I)
