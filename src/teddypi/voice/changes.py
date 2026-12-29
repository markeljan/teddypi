"""What somebody wants to be different about a move, in numbers. "A bit slower, and with the other hand" is
{"tempo": 0.8, "other_hand": True}: his voice hands on their words, and `BodyClient.vary` makes the move. And how far he is to
look (`angle`)."""

from __future__ import annotations

import re

from teddypi.mind import when

FASTER, SLOWER = r"fast|quick|speed|hurr|brisk", r"slow"
BIGGER, SMALLER = r"big|larg|wid(?:e|er)\b|high|broad|great|exaggerat|deep", r"small|tin(?:y|ier)|narrow|lower|short"
# how a mood looks: quicker or slower, bigger or smaller
MOODS = ((r"energ|enthusias|live|wild|excit|happ|cheer|joy", 1, 1), (r"gentl|soft|tired|sleep|sad|shy|lazi|bored", -1, -1),
         (r"calm|relax|dignif|elegan|solemn|royal|majest|like a (?:king|queen)", -1, 0))
A_BIT = r"\b(?:a|just) (?:(?:tiny|little) )?(?:bit|little|tad|touch)\b|\bslightly\b|\bsomewhat\b"
MUCH = (r"\b(?:much|very|really|a lot|lots|way|far|extremely|super|as \w+ as (?:possible|you can)|twice|double|half"
        r"|\w+ times as)\b")
OFTEN = r"\b(twice|\w+(?= (?:times|swings|waves)\b))(?!(?: times)? as\b)"
TIMES = {when.number(n): n for n in range(2, 13)} | {"twice": 2}
COMPARED = re.compile(r"\b(?:\w{3,}er|more|less|even|still|too|not (?:so|that|as))\b", re.I)  # with how he has just done it
AS_EVER = re.compile(r"^\W*(?:(?:just|only|please|as|like|a|the|same|one|once|now|again|before|always|usual|normal(?:ly)?|time"
                     r"|with|your|left|right|hand|arm)\W*)*$", re.I)
ANGLE = re.compile(r"(\b(?:another|further|more|extra) )?\b(\d{1,3}) ?(?:°|deg(?:ree)?s?\b)( (?:more|further|farther)\b)?")
WAY = re.compile(r"\b(?:left|right|up|down)\b", re.I)
ALL_THE_WAY = re.compile(r"\ball the way\b|\bas far as (?:you|it|your|that)\b|\bmax(?:imum|ed)?\b|\b(?:fully|completely)\b"
                         r"|\b(?:to|until|till) (?:the|your|its) (?:very )?(?:end|limit|stop)\b", re.I)
FURTHER = re.compile(r"\b(?:more|further|farther|another|slightly|a (?:(?:little|tiny) )?(?:bit|little|tad|touch))\b", re.I)
TO_ITS_END = 999  # degrees, wherever that is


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


def changes(text: str, move: str = "") -> dict:
    """Nothing when none of it can be done to a move. move: what he does now ("wave with the left hand"), to know which hand
    is the other one."""
    out: dict = {}
    for part in re.split(r"[,;.!?]|\b(?:and|but|then)\b", text.lower().replace("-", " ")):
        by = 1.25 if re.search(A_BIT, part) else 2.0 if re.search(MUCH, part) else 1.4
        turned = bool(re.search(r"\btoo\b|\bless\b|(?:\bnot|n['’]t) (?:so|that|as|too)\b", part))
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
