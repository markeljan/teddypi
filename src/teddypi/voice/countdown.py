"""Counting down aloud by the clock: "count down to midnight with us". What he says in the end falls on the time itself, and
"One." a second before it. Among his reminders that is one whose `does` is "countdown 10 then dance"."""

from __future__ import annotations

import re
from datetime import datetime

import numpy as np

from teddypi.mind import when

FEWEST, USUAL, MOST = 3, 10, 60  # seconds
EACH = 20  # from here on he says every second, of a longer one only the tens until ten: "Fifty-seven." takes him too long
READY_S = 5  # so long before he begins he gets everything ready
ASKED = re.compile(r"\bcount(?:s|ing)?[ _-]*down\b|\bcountdown\b", re.I)
WISH = re.compile(r"\b(?:happy|merry|new year)\b", re.I)
_NEXT = re.compile(r"[,;.]\s*(?:and\b\s*)?(?:then\b)?|\b(?:and\s+)?then\b|\band\b", re.I)
_NUMBER = r"(?:zero|\d{1,2}|" + "|".join(sorted((when.number(n) for n in range(1, MOST + 1)), key=len, reverse=True)) + ")"
_ALL_OF_IT = re.compile(rf"\W*((?:{_NUMBER}\b\W*){{3,}})(.*)", re.I | re.S)


def read(do: str) -> tuple[int, list[str]] | None:
    """From which number, and what is to come after it: (10, ["dance"]) for "count down from ten, then dance"."""
    if not (m := ASKED.search(do)):
        return None
    here, *rest = _NEXT.split(re.sub(r"\d+:\d+(?::\d+)?", " ", do[m.end():].strip(" ()`")))
    here = when.digits(here)
    n = re.search(r"\d+", here)
    first = MOST if re.search(r"\bminute\b", here) else int(n[0]) if n else USUAL
    return max(FEWEST, min(first, MOST)), [part for part in (here[n.end():] if n else "", *rest) if part.strip()]


def spelled(say: str) -> tuple[int, str] | None:
    """He has written all of it into what he says then: (3, "Happy New Year.") for "Three, two, one. Happy New Year."."""
    if not (m := _ALL_OF_IT.fullmatch(say)):
        return None
    down = [int(n) for n in re.findall(r"\d+", when.digits(re.sub(r"\bzero\b", "0", m[1], flags=re.I)))]
    if down[0] < FEWEST or down != sorted({*down}, reverse=True):
        return None
    return min(down[0], MOST), m[2].strip(" -–…")


def begins(words: list[str]) -> int | None:
    """Where somebody counts down in these words: 3 in "Hold it up. Three. Two."."""
    n = [int(d) if (d := when.digits(w).strip(" .,;:!?…–-")).isdigit() else 0 for w in words]
    return next((i for i, (a, b) in enumerate(zip(n, n[1:])) if b and a == b + 1), None)


def parts(does: str) -> tuple[int, str]:
    """(10, "dance") for "countdown 10 then dance", and (0, "dance") for "dance"."""
    m = re.fullmatch(r"countdown (\d+)(?: then (.*))?", does)
    return (int(m[1]), m[2] or "") if m else (0, does)


def numbers(first: int) -> list[int]:
    return [n for n in range(first, 0, -1) if n <= (first if first <= EACH else USUAL) or n % 10 == 0 or n == first]


def ahead(promise: dict) -> float:
    """So long before its time he has to begin with it. A wish at midnight is to come on the stroke of it, too, and not when
    nobody is talking."""
    first, t = parts(promise["does"])[0], datetime.fromtimestamp(promise["due"])
    midnight = not (t.hour or t.minute) and WISH.search(promise["say"])
    return first + READY_S if (first or midnight) and not promise["wake"] else 0


def click(rate: int) -> np.ndarray:
    """What a camera sounds like: its shutter opens, and closes a moment later."""
    t = np.arange(rate * 9 // 100) / rate
    x = np.random.default_rng(1).normal(size=len(t)) * (np.exp(-t / 0.004) + 0.7 * (t > 0.055) * np.exp(-(t - 0.055) / 0.007))
    x -= np.convolve(x, np.ones(rate // 2000) / (rate // 2000), "same")  # his small loudspeaker has no lows
    return (x / np.abs(x).max() * 26000).astype(np.int16)


def sound(words: dict[float, bytes], rate: int) -> np.ndarray:
    """Each of these recordings (16 bit) so many seconds after the beginning. What is quiet before a word does not count, and
    it is over when the next one comes."""
    begins, pieces = sorted(words), []
    for t, then in zip(begins, [*begins[1:], None]):
        x = np.frombuffer(words[t], np.int16)
        loud = np.flatnonzero(np.abs(x.astype(np.int32)) > 0.03 * np.abs(x.astype(np.int32)).max(initial=1))
        x = x[max(0, loud[0] - rate // 100):loud[-1] + rate // 15] if len(loud) else x[:0]
        if then is not None:
            room, end = round((then - t) * rate), rate // 30
            if len(x) > room:
                x = np.concatenate((x[:room - end], (x[room - end:room] * np.linspace(1, 0, end)).astype(np.int16)))
            x = np.pad(x, (0, room - len(x)))
        pieces.append(x)
    return np.concatenate(pieces) if pieces else np.zeros(0, np.int16)
