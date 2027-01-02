"""What somebody wants to be different about a move, in numbers. "A bit slower, and with the other hand" is
{"tempo": 0.8, "other_hand": True}: his voice hands on their words, and `BodyClient.vary` makes the move. And how far he is to
look (`angle`)."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping

from teddypi.mind import when

FASTER, SLOWER = r"fast|quick|speed|hurr|brisk|rush", r"slow|take your time"
_STEP = r"(?:step|stride|pace)"
GIANT, TINY = r"giant|huge|enormous|gigantic|massive", r"tin(?:y|ier|iest)|baby"
BIGGER = (rf"big|larg|wid(?:e|er)\b|high|broad|great|exaggerat|deep|{GIANT}"
          rf"|long\w* (?:\w+ )?{_STEP}|{_STEP}s?\W+(?:\w+\W+)?long")
SMALLER = rf"small|narrow|lower|short|{TINY}|little {_STEP}"
# how a mood looks: quicker or slower, bigger or smaller
MOODS = ((r"energ|enthusias|live|wild|excit|happ|cheer|joy", 1, 1), (r"gentl|soft|tired|sleep|sad|shy|lazi|bored", -1, -1),
         (r"calm|relax|dignif|elegan|solemn|royal|majest|like a (?:king|queen)", -1, 0))
A_BIT = r"\b(?:a|just) (?:(?:tiny|little) )?(?:bit|little|tad|touch)\b|\bslightly\b|\bsomewhat\b"
MUCH = (r"\b(?:much|very|really|a lot|lots|way|far|extremely|super|as \w+ as (?:possible|you can)|twice|double|half"
        r"|\w+ times as)\b")
# "not so fast" is slower, and so is "don't turn it that fast", but "don't you want to do that faster?" is not
TOO = (r"\btoo\b|\bless\b|(?:\bnot|n['’]t) (?:so|such|that|as|too)\b|\b(?:no|not|don['’]t|without)(?: \w+){0,3} (?:hurr|rush)"
       rf"|\b(?:don['’]t|do not)\b.*\b(?:so|such|that) (?:{FASTER}|{SLOWER}|{BIGGER}|{SMALLER})(?!\w*er\b)")
OFTEN = r"\b(twice|\w+(?= (?:times|swings|waves)\b))(?!(?: times)? as\b)"
PARTS = r"[,;.!?]|\b(?:and|but|then)\b"
TIMES = {when.number(n): n for n in range(2, 13)} | {"twice": 2}
COMPARED = re.compile(r"\b(?:\w{3,}er|more|less|even|still|too|not (?:so|that|as))\b", re.I)  # with how he has just done it
# Asked for a quick turn, he turned as slowly as ever (2026-12-28). These take half the time, and are not as sure
QUICK = {"turn_left": "quick_left", "turn_right": "quick_right", "walk_forward": "walk_fast"}
THAN_NOW = re.compile(r"\bslower\b|\b(?:more|even|still) slow|\b(?:so|that|as|too|less) (?:fast|quick)", re.I)
ONE_STEP = re.compile(r"\b(?:an?|one|another|single) (?:[\w-]+ ){0,3}step\b", re.I)
LONGER = re.compile(r"\b(?:walk|go|keep)\b[^.,;]*\blong", re.I)  # not his steps, but he
NO_MORE = re.compile(r"\bno more\b|\b(?:stop|enough)\b", re.I)  # "No more big steps" is no wish for big ones
PACES = {0.5: "much slower", 0.71: "slower", 0.8: "a bit slower", 1.25: "a bit faster", 1.4: "faster", 2.0: "much faster"}
AS_EVER = re.compile(r"^\W*(?:(?:just|only|please|as|like|a|the|same|one|once|now|again|before|always|usual|normal(?:ly)?|time"
                     r"|with|your|left|right|hand|arm)\W*)*$", re.I)
ANGLE = re.compile(r"(\b(?:another|further|more|extra) )?\b(\d{1,3}) ?(?:°|deg(?:ree)?s?\b)( (?:more|further|farther)\b)?")
WAY = re.compile(r"\b(?:left|right|up|down)\b", re.I)
ALL_THE_WAY = re.compile(r"\ball the way\b|\bas far as (?:you|it|your|that)\b|\bmax(?:imum|ed)?\b|\b(?:fully|completely)\b"
                         r"|\b(?:to|until|till) (?:the|your|its) (?:very )?(?:end|limit|stop)\b", re.I)
FURTHER = re.compile(r"\b(?:more|further|farther|another|slightly|a (?:(?:little|tiny) )?(?:bit|little|tad|touch))\b", re.I)
TO_ITS_END = 999  # degrees, wherever that is
# about a head that is at its end, and not "how much further?", "walk further" or "go and get some more"
_MORE = (r"\W*(?:(?:and|it|your|head|neck|that|a|just|bit|little|tiny|even|still|much|to|the|left|right|up|down) )*more"
         r"(?: (?:than that|(?:to the )?(?:left|right|up|down)))?\W*$")
MORE_OF_IT = re.compile(rf"\b(?:further|farther)\b|\b(?:turn|go|look|move|tilt)\b{_MORE}", re.I)
ONLY_MORE = re.compile(rf"^{_MORE}", re.I)
# "The second one", but not "the second time", "the last minute", "the first door on the left" or "the first one who comes"
NTH = {w: n for n, w in enumerate("last first second third fourth fifth sixth seventh eighth ninth tenth".split())} | {
    when.number(n): n for n in range(1, 13)}
NTH_ONE = re.compile(
    rf"\b(?:the|your|that)(?: very)? ({'|'.join([*NTH][:11])})(?=\W*$|[,.;:!?]"
    r"| (?:ones?(?! (?:who|to)\b)|of (?:them|those|these|all)|moves?|waves?|kicks?|poses?|dances?|gestures?|bows?|was|is"
    r"|looks?|looked|better|best|most|please|again|instead|now|from now)\b)"
    rf"|\bnumber (\d\d?|{'|'.join([*NTH][11:])})\b", re.I)
NOT_THAT_ONE = re.compile(r"(?:(?<!why )\bnot|\b(?:than|except|but|besides|instead of|never(?: \w+)?)"
                          r"|n['\u2019]t(?! (?:you|we)\b)(?: \w+){0,3})\W+$", re.I)
# Said while he walks. "Right, ten more steps", "go right ahead" and "keep right on" name no side
SIDEWAYS = re.compile(r"(?:^\W*(?=left\b|right,? (?:a|just|slightly|some)\b)|\b(?:to (?:the|your)|bit|little|tad|touch"
                      r"|slightly|more|further|farther|degrees?|turn|go|going|walk|keep|stay|bear|head|veer|steer|curve"
                      r"|move|hard|sharp) )(left|right)\b(?! (?:ahead|now|away|there|here|on|up|down|to|into|until|through"
                      r"|past|over|after|before|behind|in)\b)", re.I)
_NOT = r"(?:\b(?:(?:can)?not|never)|n['\u2019]t)\b"
NOT_THERE = re.compile(rf"{_NOT}|\btoo\b", re.I)  # "not to the left", "you are too far to the left"
NOT_YET = re.compile(r"(?:n['\u2019]t|\b(?:not|never|until|till|before|unless))\b[^.,;!?]*\bstop\w*", re.I)  # ... "I say stop"
TO_STOP = re.compile(r"\b(?:stop|halt|freeze|wait|hold|whoa|on the spot|where you are|no more|never ?mind"
                     r"|stay(?! (?:to the )?(?:left|right))|(?:stand|keep|be|sit)(?: \w+)? still)\b", re.I)
ON_AND_ON = re.compile(r"\b(?:keep|as (?:long|far) as|for ?ever|until|till|all the way)\b", re.I)
GOES_ON = re.compile(r"\b(?:(?:go|walk|carry|move) (?:on|ahead)|continue|onwards?|further|farther|longer)\b", re.I)
_LIMIT = r"\b(?! than (?!(?:that|this|here|there|it)\b))"  # "no further than the chair"
# "No further!" and "don't go on" had sent him on for twenty more steps, because of "further" and "go on" (2026-12-31)
NO_FURTHER = re.compile(rf"(?:\bno(?:where)? (?:further|farther|longer)|{_NOT}(?:(?! much)[^,;.!?])*?\b(?:"
                        r"(?:go|walk|carry|move?|keep|turn)(?:ing)? (?:on|ahead|going|walking|moving|turning)|continu(?:e|ing)"
                        r"|onwards?|further|farther|longer|any ?more|(?:an?|one|1|another|single) "
                        rf"(?:\w+ )?{_STEP})){_LIMIT}", re.I)
NOT_MORE = re.compile(r"\bany (?:further|farther|longer|more)\b"  # "... and you fall", "that is further than I wanted"
                      r"|\b(?:further|farther|longer|more) than (?!(?:that|this|here|there|it)\b)", re.I)
WHY_NOT = re.compile(r"\bwhy (?:not|don['\u2019]t (?:you|we))\b"  # "Couldn't you go a bit further?" is a wish
                     r"|\b(?:can|couldn|won|wouldn|shouldn)['\u2019]t (?:you|we)\b", re.I)
NOT_ENOUGH = re.compile(rf"(?:{_NOT}|\b(?:should|would|will|might|may|could|must) be\b)"  # "ten more should be enough"
                        r"(?: [\w-]+){0,3} (?:(?:far|long|close|near|good) )?enough\b", re.I)
# "Keep going until I say that's enough" had ended his walk (2026-12-31)
TO_COME = re.compile(r"\b(?:until|till|before|unless|when|if|once|whether)\b[^,;.!?]*", re.I)
FAR_ENOUGH = re.compile(r"\b(?:far|long|close|near|good) enough\b|\bthat['\u2019]?s enough\b|\bthat(?:['\u2019]ll| will) do\b"
                        r"|\b(?:that|this|here)(?:['\u2019]s| is) as far as\b"
                        r"|^\W*(?:(?:ok|okay|yes|teddy|tony)\W+)*enough\W*$", re.I)
BIT_DEG, SOME_STEPS, MANY_STEPS = 20, 20, 40  # "a bit to the left", "go on", and "keep going until I say stop"
MORE_DEG = 45  # "further", while he turns on the spot
ROUNDS = {r"quarter": 90, r"half": 180, r"(?:full|whole|complete|entire) (?:turn|circle|round)": 360}
NOT_ROUND = re.compile(r"\b(?:back|other|once more|more time|again)\b", re.I)
OF_ANOTHER = re.compile(r"\bhow (?:much|far|many)\b|\bwhy\b|\b(?:walk|step|com(?:e|ing)|run|jump|kick|reach|bend|lean|squat"
                        r"|arms?|hands?|legs?|forwards?|back(?:wards?)?)\b", re.I)


def angle(text: str) -> tuple[int, bool]:
    """So many degrees somebody says, and whether on top of where it is now: "sixty degrees to the right" is (60, False), "ten
    degrees more" is (10, True), "a little to the left" (0, True), and "all the way" (TO_ITS_END, False). Of two different
    ways nobody knows which one that is about: (0, False)."""
    ways = len(WAY.findall(text))
    if (ends := len(ALL_THE_WAY.findall(text))) and ends >= ways:
        return TO_ITS_END, False
    if ways > 1:
        return 0, False
    said = {(int(n), bool(before or after)) for before, n, after in ANGLE.findall(when.digits(text))}
    return said.pop() if len(said) == 1 else (0, not said and bool(FURTHER.search(text)))


def further(text: str) -> int:
    """How far back it may be about a head that is at its end, in sentences: "can't you go further?" three, "more!" only one,
    and "walk further" none, nor has "no further!"."""
    enough = NO_FURTHER.search(WHY_NOT.sub("", text)) and "?" not in text
    return 0 if enough or OF_ANOTHER.search(text) else 3 if MORE_OF_IT.search(text) else 1 if ONLY_MORE.search(text) else 0


def changes(text: str, move: str = "") -> dict:
    """Nothing when none of it can be done to a move. move: what he does now ("wave with the left hand"), to know which hand
    is the other one."""
    out: dict = {}
    for part in re.split(PARTS, text.lower().replace("-", " ")):
        by = 1.25 if re.search(A_BIT, part) else 2.0 if re.search(MUCH, part) else 1.4
        turned = bool(re.search(TOO, part))
        words, before = re.sub(A_BIT, "", part), len(out)
        for what, more, less in (("tempo", FASTER, SLOWER), ("size", BIGGER, SMALLER)):
            up, down = (bool(re.search(rf"\b(?:{w})", words)) for w in (more, less))
            if up != down:  # and "half as fast" is slower
                out[what] = round(by if up != turned and not re.search(r"\bhalf\b", part) else 1 / by, 2)
        if len(out) == before and (mood := next((m for m in MOODS if re.search(rf"\b(?:{m[0]})", words)), None)):
            out |= {what: round(by ** (-way if turned else way), 2) for what, way in zip(("tempo", "size"), mood[1:]) if way}
        elif (often := re.search(OFTEN, words)) and (
                n := int(often[1]) if often[1].isdigit() else TIMES.get(often[1], 0)):
            out["swings"] = min(n, 12)
        side = re.search(r"\b(left|right) (?:hand|arm|one|side)\b", words)
        if re.search(r"\b(?:other|opposite) (?:hand|arm|side|way)\b|\bmirror", words) or side and (
                re.search(r"\b(?:left|right)\b", move) and not re.search(rf"\b{side[1]}\b", move)):
            out["other_hand"] = True
    return out


def strides(how: str, heard: str = "") -> dict:
    """The same about a walk, of which only how long his steps are can change: {"tempo": 0.8} or {"size": 1.4}. heard: what they
    have said. That comes first, but in it "a short walk" is no wish for short steps. how: what his voice makes of it. Nothing
    for a plain "slowly", because so he always walks, and nothing for one small step."""
    said = re.search(rf"\b{_STEP}s?\b", heard, re.I) and not NO_MORE.search(heard)
    steps = ", ".join(part for part in re.split(PARTS, heard) if said and re.search(rf"\b(?:{_STEP}s?|ones)\b", part, re.I))
    size, tempo = changes(steps).get("size"), quicker(heard)
    if not size and not tempo:
        steps = how if LONGER.search(heard) else re.sub(r"\blonger\b", "bigger", how)  # "Even longer."
        size, heard, tempo = changes(steps).get("size"), f"{how}, {heard}", quicker(how)
    if size and re.search(rf"\b(?:{TINY if size < 1 else GIANT})\b", re.sub(A_BIT, "", steps), re.I):
        size = 0.5 if size < 1 else 2.0
    if size:
        return {} if size < 1 and ONE_STEP.search(heard) else {"size": size}
    return {"tempo": tempo} if tempo and (tempo != quicker("slowly") or THAN_NOW.search(heard)) else {}


def as_who(text: str, walks: Mapping[str, str], heard: bool = False) -> str:
    """Which of his walks (name: what it looks like) "like a zombie" is. "": none of them. heard: in words of theirs only what
    stands behind "like" is about that. Come here, old friend, is no wish for the walk of somebody old."""
    if re.search(_NOT, text, re.I) or heard and not (so := re.search(r"\bsneak|\b(?:like|as|on|in)\b.*", text, re.I)):
        return ""
    said = {re.sub(r"(?:ing|s)$", "", w) for w in re.findall(r"[a-z]+", (so[0] if heard else text).lower().replace("_", " "))}
    for name, looks in walks.items():
        its = {w for w in re.search(r"\b(?:like|as if) ([\w ]+)", looks)[1].split() if len(w) > 2} - {"somebody", "very"}
        if said & {name.partition("_")[2], *its}:
            return name
    return ""


def how_many(heard: str) -> int:
    """So many steps they have named: "two big steps to the left" is 2, "three more like that" 3, "a giant step" 1. 0: no
    number, or more than one."""
    said = {int(n) for n in re.findall(rf"\b(\d\d?) (?:[a-z-]+ ){{0,3}}{_STEP}s?\b", when.digits(heard))} or {
        int(n) for n in re.findall(r"\b(\d\d?) more(?=\W*$|[,.;!?]| (?:like|of|please|then|and)\b)", when.digits(heard))}
    return said.pop() if len(said) == 1 else int(not said and bool(ONE_STEP.search(heard)))


def which_ones(heard: str) -> list[int]:
    """Of what he has shown them one after the other they mean these: "the second one" and "number two" are 2, "the last of
    them" is 0. "Not the first one" is none."""
    said = [(m[1] or m[2]).lower() for m in NTH_ONE.finditer(heard) if not NOT_THAT_ONE.search(heard[:m.start()])]
    return list(dict.fromkeys(NTH[word] if word in NTH else int(word) for word in said))


def on_his_way(heard: str) -> dict | None:
    """What somebody wants who says this while he walks. `side`: he is to go more to the "left" or the "right", `deg`: so far,
    `straight`: on from here, `steps`: so many from now on. What they do not say is not there. None: he is to stop, or to go
    at another pace."""
    heard = when.digits(WHY_NOT.sub("", heard))  # "a hundred and eighty degrees" are not eighty after an "and"
    parts, bit = re.split(PARTS, heard), re.compile(A_BIT, re.I)
    if TO_STOP.search(NOT_YET.sub("", heard)):
        return None
    enough = [part for part in parts if (now := TO_COME.sub("", part)) and (
        NO_FURTHER.search(NOT_YET.sub("", now)) or FAR_ENOUGH.search(NOT_ENOUGH.sub("", now)))]
    says = [NOT_MORE.sub("", part) for part in parts if part not in enough and not NOT_THERE.search(NOT_YET.sub("", part))]
    sides, rest = {part: side[1].lower() for part in says if (side := SIDEWAYS.search(part))}, ", ".join(says)
    straight, on = re.search(r"\bstraight\b|\bforwards?\b", rest, re.I), [part for part in says if part not in sides]
    if any(map(SIDEWAYS.search, enough)):
        return {"straight": True}
    if enough and any(parts.index(part) > parts.index(enough[0]) for part in sides):
        return None  # "That's enough, now turn left.": on the spot
    if not sides and not straight and (quicker(heard) or "size" in strides("", heard)):
        return None
    out = {"side": [*sides.values()][-1]} if sides else {}  # "not to the left, to the right!"
    if deg := next(filter(None, (angle(part)[0] for part in says)), 0) or BIT_DEG * any(
            bit.search(part) and (part in sides or not (GOES_ON.search(part) or quicker(part))) for part in says):
        out["deg"] = deg
    if straight:
        out["straight"] = True
    if (n := how_many(heard if says == parts else rest)) or enough:
        out["steps"] = n
    elif any(NOT_YET.search(part) or ON_AND_ON.search(part) for part in on):
        out["steps"] = MANY_STEPS
    elif any(map(GOES_ON.search, on)):
        out["steps"] = SOME_STEPS
    return out


OVER = re.compile(r".*(?:[,;.!](?=\s|$)"  # ... or without a mark: what is still being said may come without any
                  r"|\b(?:enough|further|farther|step)(?=\s+(?:or|because|before|otherwise|there|you|we)\b))", re.I)


def enough_so_far(text: str) -> str:
    """What is over of a sentence that somebody is still saying, when he is to go no further by that: "That's enough," of
    "That's enough, or you"."""
    over = OVER.match(text)
    return over[0] if over and on_his_way(over[0]) == {"steps": 0} else ""


def round_to(heard: str, deg: float) -> int | None:
    """So many degrees he is to turn in all, + = left, when somebody says this while he turns by `deg` on the spot. 0: that is
    enough. None: it is about something else, or he is to stop, to turn the other way or at another pace."""
    says, turn = on_his_way(heard), next((n for what, n in ROUNDS.items() if re.search(rf"\b(?:{what})\b", heard, re.I)), 0)
    if says is None or "straight" in says or says.get("side") == ("right" if deg > 0 else "left") or NOT_ROUND.search(heard):
        return None
    if (steps := says.get("steps")) == 0:
        return 0
    if NOT_THERE.search(heard := NOT_MORE.sub("", NOT_YET.sub("", WHY_NOT.sub("", heard)))):
        return None
    (far, _), more = angle(heard), FURTHER.search(heard) or GOES_ON.search(heard)
    if far == TO_ITS_END:
        far = 360
    elif steps == MANY_STEPS:
        far, more = far or 360, True
    elif not (far := far or turn):
        if not more or steps and 5 < steps != SOME_STEPS:
            return None
        far = BIT_DEG if re.search(A_BIT, heard, re.I) else 15 * steps if steps and steps <= 5 else MORE_DEG
    return round(math.copysign(far + abs(deg) * bool(more), deg))


def quicker(text: str) -> float:
    """So many times as quick as now they want it: 1.25 is "a bit quicker", 0.71 is "slower". 0 when they say nothing of the
    kind, or something else about each of two things."""
    said = {changes(part).get("tempo", 0) for part in re.split(PARTS, text)} - {0}
    return said.pop() if len(said) == 1 else 0
