"""Learning a move from somebody's hands: they move his arms, and he does it after them. How: motion/taught.py."""

import re
import time
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from threading import Lock, Thread

from teddypi.abilities import AbilityError, ability, folder, say, stopped
from teddypi.core.client import BodyClient, BodyError
from teddypi.core.files import keep, kept
from teddypi.motion import usual
from teddypi.motion.around import Ended, Turning
from teddypi.motion.taught import does, felt, shown

BEGIN = "My arms are loose. Move them, and let go when that was all."
MINE = "My turn."  # he has noticed that they have let go, and before his arms move they should be out of his way
ASKS = "What do you call that?"
ARTICLES = re.compile(r"^(?:(?:the|a|an|my|your|his|her|our|this|that)_)+")
# "Can you learn a new wave from me?" That is what it is to be, and no name yet: the next lesson would take its place
ANY_ONE = re.compile(r"(?:(?:new|other|another|different|nice|little|own|one|move|moves|wave|gesture|greeting|dance)(?:_|$))+")
LAST = "last.json"  # the move that he has been shown last, and whether it has no name yet
SEEN = "you have just done it after them, and they have seen it"
TURN_S = 4.0  # so long at most his arms wait until he has said that it is his turn
_told: list[str] | None = None  # what they call it, when they say so while he is still at it
_one = Lock()  # he learns one at a time


@ability
def learn_move(name: str = "", again: bool = False) -> dict:
    """Learn a move from somebody who moves his arms with their own hands: "I'll show you a move", "let me teach you a wave",
    "learn this", "I move your arms and you remember it". At once and without a word: his arms hold on until he says himself
    that they are loose. He feels where they are moved, and when they let go he does it after them and keeps it. name: what
    they call it, if they have said so. Else he asks for it himself, and it goes to `name_move`. again: the last one was
    wrong, and this one takes its place. Only his arms, 18 seconds at most. To take somebody's pose is `copy_pose`.
    """
    him, before, spelled = Turning(BodyClient()), kept(folder() / LAST, {}), _spelled(name)
    last, its = before.get("name"), []
    if nameless := not name.strip() or bool(ANY_ONE.fullmatch(spelled)):
        called = _free(next(iter(usual.kinds(spelled)), "shown_1"))
    else:
        called, its = _free(spelled, last) if spelled else _free("shown_1"), [name] if spelled else []
    if again := again and bool(last):
        called, nameless = last, before.get("nameless", False)
    says = f"they call it \"{name}\"; " if name.strip() and not spelled else ""
    says += "somebody has shown it to you by moving your "
    global _told
    told = _told = its if again else []
    try:
        with _after_the_last(him):
            way = felt(him, stopped, lambda: _says(BEGIN))
            him.still_mine()  # "No, wrong. Let me start over.", just now: then it is not his turn
            _says(MINE, TURN_S)
            sides = {joint.split("_")[0] for joint in way.joints}
            move = does(him, shown(way, called, says + ("arms" if len(sides) > 1 else f"{min(sides)} arm")))
            if _told is not told:
                raise Ended("I was given something else to do")  # and he does not keep what was wrong
            if again:  # the other one waits in the folder `deleted`, should it have been the better one
                with suppress(BodyError):
                    him.body.lab.forget(last)
            him.body.lab.save(move, f"shown by hand, {way.t[-1]:.1f} s")
            keep(folder() / LAST, {"name": called, "t": int(time.time()), "nameless": nameless})
    except (BodyError, Ended) as e:
        raise AbilityError(str(e)) from e
    finally:
        if _told is told:  # else the next lesson has taken its place
            _told = None
    if told:
        name_move(told[-1])
        called, nameless = kept(folder() / LAST)["name"], False
    return {"learned": called, "seen": SEEN} | ({"but": ASKS} if nameless else {})


@ability
def name_move(name: str, move: str = "") -> str:
    """Give one of his own moves a name: "call it the royal wave", "that one is called helicopter". name: in their words. move:
    which one, as it is called now, when it is not the one that somebody has just shown him with `learn_move`.
    """
    body, last = BodyClient(), kept(folder() / LAST, {}).get("name")
    if not (new := _spelled(name)):
        raise AbilityError("I can't spell that name")
    if _told is not None and not move:  # "That's the royal wave", and he is just doing it: not the one before it
        if ANY_ONE.fullmatch(new):
            return ""  # "It's a wave."
        _told.append(name)
        return f"It will be called {new}."
    if not (old := _spelled(move) or last):
        raise AbilityError("nobody has shown me a move yet")
    new = _free(new, old)
    if new != old:
        try:
            body.lab.rename(old, new)
        except BodyError as e:
            raise AbilityError(str(e)) from e
        if old == last:
            keep(folder() / LAST, {"name": new, "t": int(time.time())})
    return f"It is called {new} now."


@ability
def forget_move(move: str = "") -> str:
    """Forget a move that somebody has shown him or that he has made up himself: "forget that wave again", "delete the royal
    wave". move: which one, as it is called, when it is not the one that somebody has just shown him with `learn_move`. Those
    that came with him he keeps.
    """
    last, spelled = kept(folder() / LAST, {}).get("name"), _spelled(move)
    if any_one := not spelled or bool(ANY_ONE.fullmatch(spelled)):
        if not last:
            raise AbilityError("nobody has shown me a move yet")
        if not {*usual.kinds(spelled)} <= {*usual.kinds(last)}:  # "that dance", and the last one was a wave
            raise AbilityError(f"the last move that I have been shown is called {last}")
    try:
        BodyClient().lab.forget(name := last if any_one else spelled)
    except BodyError as e:
        raise AbilityError(str(e)) from e
    if name == last:
        (folder() / LAST).unlink(missing_ok=True)
    return f"{name} is gone."


@contextmanager
def _after_the_last(him: Turning) -> Iterator[None]:
    """"No, wrong.", and he was just trying that one in his head: he does it, and then his arms are loose for the next one. Else
    his motors came on in their hands."""
    him.takes_over()
    with _one:
        if stopped():
            raise Ended("I was told to stop")
        him.takes_over()
        yield


def _says(text: str, wait_s: float = 0.0) -> None:
    """Beside what he does: they begin as soon as they hear it. Without a voice he learns it all the same. wait_s: so long at
    most until he has said it. He may be in the middle of a sentence, and then his arms were quicker."""
    def speak() -> None:
        with suppress(OSError, RuntimeError):
            say(text)

    (saying := Thread(target=speak, daemon=True)).start()
    saying.join(wait_s)


def _spelled(name: str) -> str:
    """"The royal wave!" is royal_wave."""
    plain = unicodedata.normalize("NFKD", name.replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    plain = ARTICLES.sub("", re.sub(r"[^a-z0-9]+", "_", plain).strip("_"))
    return plain if not plain or plain[0].isalpha() else f"move_{plain}"


def _free(name: str, its: str | None = None) -> str:
    """This name, or the next one that no other move has. its: a move that may keep it, or is shown once more."""
    word = name = name[:44].rstrip("_")
    n = 1
    if numbered := re.fullmatch(r"(.+)_(\d+)", name):
        word, n = numbered[1], int(numbered[2])
    while name != its and usual.file(name):
        n += 1
        name = f"{word}_{n}"
    return name
