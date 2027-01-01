"""He talks with his hands: small gestures while he speaks, picked here without asking a model, and the ones with a
meaning that he puts into his own words as a sign (`show`): "👋 Goodnight." waves, "🤷 Nobody knows." shrugs.

`begin` when a reply begins, `end` when somebody interrupts him; he stops by himself when he has said everything. Every
second or third longer reply gets small gestures from its first words on, a long one in any case after a while, "Yes."
never. A small gesture comes with the word that it fits, "tiny", "over there" or "never", and those that fit everything also
without one. teddyd plays them all by the way (`BodyClient.aside`): only when his body has nothing else to do and he stands
free, never in the way of a move that he is asked for. TEDDYPI_HANDS=0 turns this off.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import random
import re
import time
from collections import deque
from collections.abc import Callable, Sequence

from teddypi.core import settings
from teddypi.core.client import BodyClient, BodyError

ON = os.environ.get("TEDDYPI_HANDS", "1") == "1"
CHANCE = (0.2, 0.5, 1.0)  # that a reply gets gestures at once: right after one that did, the next one, the one after that
FIRST_S, LATER_S = 0.4, 5.0  # the first gesture comes this long after his first word; in a reply without luck
ENOUGH_S = 1.3  # with less than this still to say he does not begin another one
PAUSE_S = 0.4, 2.2  # between two gestures
AGAIN_S = 0.4  # not now, or hardly anything left to say as far as anybody knows: look again
NOD_S = 1.0  # his head nods beside whatever else he does
LEAD_S = 0.4  # it begins so long before its word: the hand is where it belongs 0.3 to 0.9 s later (docs/MOVES.md)
AHEAD_S = 2.5  # he waits so long for a word that has one
FITS = [{kind: re.compile(rf"\W*(?:{words})\b", re.I) for kind, words in kinds.items()} for kinds in ({  # these mean something
    "me": "me|mine|myself|my (?:name|heart)",
    "big": "big|huge|giant|enormous|whole|world|everything",
    "small": "small|little|tiny|short|a bit",
    "here": "here|now|today|this (?:one|place|room)",
    "far": "(?:over|out|up|down|back) there|far(?! more| less| better| too)|away|outside|elsewhere",
    "count": "first|one (?:by|after)|step by step",
    "again": "again|always|over and over|every (?:day|night|morning|time)",
    "over": "nothing|never|nobody|none|no more|(?:is|was|are|be) over",
}, {  # ... and these are right for anything
    "open": "we|us|our|all|everyone|everybody|together",
    "offer": "you|yours?|please",
    "weigh": "or|but|maybe|perhaps|either|though|think|wonder",
    "lean_in": "listen|secret|careful|sorry|sad|afraid|quiet",
    "beat": "must|very|really|because|then",
})]  # talk_<kind>, or that with a side, and the words that it goes with
# "Simon did not say it.", and both his arms moved (2027-01-01)
STANDS_STILL = re.compile(r"\bsimon (?:did|has) ?n[o'’]t\b|\b(?:stand|stay|hold|keep)(?:ing)? (?:(?:very|quite|perfectly) )?"
                          r"still\b|\b(?:not|n['’]t) (?:move|moving|budge)\b", re.I)
SIGNS = {  # what he writes in front of a sentence, when to, and the moves it stands for
    "👋": ("hello, goodbye, goodnight", "wave_small", "wave_right", "wave_left"),
    "🙏": ("thank you, or please", "thank_you"),
    "💛": ("you are sorry, touched or fond of somebody", "hand_on_heart_left", "hand_on_heart_right"),
    "🤗": ("a hug", "hug"),
    "😘": ("a kiss", "blow_kiss"),
    "👏": ("well done", "clap"),
    "🎉": ("good news", "cheer", "yes_fist"),
    "😂": ("that was funny", "laugh"),
    "😮": ("you did not expect that", "surprised"),
    "😢": ("something sad", "sad"),
    "🤷": ("nobody knows", "shrug", "scratch_head"),
    "🤔": ("you think it over", "think_left", "think_right"),
    "💡": ("you have an idea", "idea"),
    "👂": ("you did not hear that", "listen"),
    "🙉": ("too loud", "cover_ears"),
    "🤫": ("a secret, or somebody sleeps", "hush"),
    "✋": ("wait, careful", "stop_hand_left", "stop_hand_right"),
    "🙅": ("no, out of the question", "no_way"),
    "😤": ("hands on your hips: you are not impressed", "hands_on_hips", "fold_arms"),
    "🤦": ("something silly was done", "facepalm"),
    "😅": ("that was close, or hard work", "phew"),
    "👍": ("yes, you nod", "nod"),
    "🤞": ("you promise it", "promise"),
    "🫡": ("an order, taken seriously", "salute_right", "salute_left"),
    "💪": ("somebody has to be strong", "flex"),
    "🥺": ("you beg them", "beg"),
    "🥶": ("it is cold", "cold"),
    "🥱": ("it is late, or dull", "yawn", "what_time"),
    "😴": ("somebody goes to sleep", "good_night"),
    "😋": ("something good to eat", "yummy"),
    "🥂": ("you drink to somebody", "drink"),
    "🤙": ("they are to call somebody", "call_me"),
    "🤝": ("you meet somebody new", "shake_hands"),
    "👈": ("you show where a thing is, on your left", "point_left"),
    "👉": ("you show where a thing is, on your right", "point_right"),
}
RATHER = {sign: {move: re.compile(rf"\b(?:{words})\b", re.I) for move, words in moves.items()} for sign, moves in {
    "👋": {"goodbye": "bye|goodbye|good ?night|sleep|tomorrow|later|soon", "welcome": "welcome",
           "wave_both": "everybody|everyone|all"},
    "✋": {"calm_down": "easy|calm|slow|slowly|breathe|relax|patience"},
}.items()}  # ... and what it stands for when one of these words is in that sentence
KNOWN_S = 0.5  # that is known so soon after the sign: the piece of his voice that brings it ends 2 letters behind it


def about_signs() -> str:
    """For the prompt of a voice that leaves signs out of what it says."""
    signs = "; ".join(f"{sign} {when}" for sign, (when, *_) in SIGNS.items())
    return f"""# Your arms

They talk too. Put a sign in front of a sentence and they do it while you say it: {signs}. Like this: "👋 Goodnight."
"💛 I'm sorry." "🤷 Nobody knows." "🙅 No. Not tonight."

The sign is for your arms only. Nobody hears or sees it, and you do not talk about it. It goes in front of the first
sentence that you say anyway: never add a sentence to have a sign. Use one whenever it fits, but one in an answer at most,
not the same one twice in a row, and none for a plain fact. A move that you are asked for is `act`.""" if ON else ""


class Hands:
    def __init__(self, body: BodyClient, left: Callable[[], float], still: Callable[[], bool] = lambda: False,
                 learns: Callable[[], set[str]] = set) -> None:
        """left: how many seconds of speech are still to come, as far as anybody knows. still: his arms have to be, and his
        head. Somebody has just had their hands on him, and a gesture would undo what they did; or he looks for his way, and a
        nod is something else to look at, a hand in the picture something in his way. learns: the moves that he falls with."""
        self.body, self.left, self.has_to_be_still, self.learns = body, left, still, learns
        self.still = False  # he films: whatever his arms do shakes the picture
        self._quiet = 0  # replies since the last gesture
        self._lately: deque[str] = deque(maxlen=2)  # gestures
        self._said: Sequence = ()  # each word of what he is saying, and when it is heard
        self._until = 0.0  # when the gesture that runs is over
        self.showed = "", float("-inf")  # the last move that a sign of his stood for, and when it began
        self._task: asyncio.Task | None = None
        self._chosen: asyncio.Task | None = None

    def begin(self, words: Sequence) -> None:
        """He says something. words: each word of it, and when it is heard; None where the voice does not tell. The same list
        once more is not another beginning: he only knows more of it."""
        if not ON or words is self._said:
            return
        if self._task:
            self._task.cancel()
        self._said = words
        lucky = random.random() < CHANCE[min(self._quiet, len(CHANCE) - 1)]
        self._quiet += 1
        self._task = asyncio.create_task(self._talk(FIRST_S if lucky else LATER_S))

    @property
    def has_a_sign(self) -> bool:
        """He shows one just now, or it is still to come."""
        return bool(self._chosen) and not self._chosen.done()

    def show(self, sign: str, in_s: float = 0.0) -> None:
        """What a sign in his words stands for, when he gets there. The small gestures wait until it is over."""
        if ON and (not self._chosen or self._chosen.done()):
            self._chosen = asyncio.create_task(self._show(sign, in_s))

    async def _meant(self, sign: str) -> str:
        """One of the moves for this sign: one that fits the sentence, if there is one, and another one than the last time."""
        at, rather = time.monotonic(), []
        while sign in RATHER and not rather and time.monotonic() < at + KNOWN_S:
            await asyncio.sleep(0.05)
            behind = " ".join(word for word, t in self._said if t and t > at - 0.1)
            sentence, end, _ = re.match(r"([^.!?]*)([.!?]?)(.*)", behind, re.S).groups()
            rather = [move for move, words in RATHER[sign].items() if words.search(sentence)][:1]
            if end or sentence.count(" ") > 4:
                break
        usual = settings.usual("wave") if sign == "👋" else ""
        for moves in rather, [usual] if usual not in ("", "wave", "wave_right") else (), SIGNS[sign][1:]:
            if able := [move for move in moves if move not in self.learns()]:
                return random.choice([move for move in able if move not in self._lately] or able)
        return ""

    @property
    def moving(self) -> bool:
        """They are to be heard: his arms move, or did a moment ago."""
        return time.monotonic() < self._until + 0.3

    def end(self) -> None:
        """He was interrupted: the arms come down."""
        for task in (self._task, self._chosen):
            if task:
                task.cancel()
        if time.monotonic() < self._until:
            self._task = asyncio.create_task(self._gesture("stand"))

    async def _talk(self, after_s: float) -> None:
        await asyncio.sleep(after_s)
        while (left := self.left()) > 0:
            took = 0.0
            if STANDS_STILL.search(" ".join(word for word, _ in self._said)):
                return
            if left > ENOUGH_S and (not self._chosen or self._chosen.done()):
                with contextlib.suppress(BodyError, OSError, IndexError):  # out of reach, or he knows no gestures
                    name, in_s = await asyncio.to_thread(self._next)
                    await asyncio.sleep(in_s)
                    took = await self._gesture(name)
            if took:
                self._quiet = 0
            await asyncio.sleep(took + random.uniform(*PAUSE_S) if took else AGAIN_S)

    async def _show(self, sign: str, in_s: float) -> None:
        await asyncio.sleep(in_s)
        move = await self._meant(sign)
        for _ in range(4 if move else 0):  # a small one may still be going on
            if took := await self._gesture(move):
                self._quiet, self.showed = 0, (move, time.monotonic())
                await asyncio.sleep(took + PAUSE_S[0])
                return
            await asyncio.sleep(AGAIN_S)

    def _next(self) -> tuple[str, float]:
        """The next small gesture, and in how many seconds: with one of the words that he is about to say, rather one that
        means something. Not the same as one of the last two, nor that with the other hand, if he knows any others."""
        now = time.monotonic()
        soon = [(" ".join(word for word, _ in self._said[n:n + 3]), in_s) for n, (_, at) in enumerate(self._said)
                if -LEAD_S <= (in_s := at - LEAD_S - now if at else 0.0) < AHEAD_S]
        lately = tuple(re.sub(r"_(left|right|both)$", "", name) for name in self._lately)
        known = self.body.asides()
        names = [name for name in known if not name.startswith(lately)] or known
        for kinds in FITS:
            for phrase, in_s in soon:
                fit = tuple(f"talk_{kind}" for kind, its_words in kinds.items() if its_words.match(phrase))
                if fitting := [name for name in names if name.startswith(fit)]:
                    return random.choice(fitting), max(0.0, in_s)
        return random.choice([name for name in names if name.startswith(tuple(f"talk_{kind}" for kind in FITS[1]))]), 0.0

    async def _gesture(self, name: str) -> float:
        """Seconds that it takes; 0 = not now."""
        if self.still or self.has_to_be_still():
            return 0.0
        before, self._until = self._until, time.monotonic() + 3  # until teddyd says: he may be interrupted right now
        try:
            took = await asyncio.to_thread(self._play, name)
        except (BodyError, OSError):  # his body is busy or out of reach
            self._until = before
            return 0.0
        self._until = 0.0 if name == "stand" else time.monotonic() + took
        self._lately.append(name)
        return took

    def _play(self, name: str) -> float:
        if name == "nod":
            self.body.act(name)
            return NOD_S
        return self.body.aside(name)
