"""What he can't know by himself: what is new in him, and from when to when somebody had switched him off.

Switched on again after three days, with his newest version, he is asked what is new and what he did yesterday. The small
model that talks looks nothing up, it makes something up, so both stand in front of it. NEWS.md, beside soul.md, has what is
new: a line in his own words for whatever somebody who lives with him notices, the newest first. What he has built himself
he has from his workshop: a line about it would stay with everybody when he takes it back."""

from __future__ import annotations

import itertools
import json
import time
from contextlib import suppress
from datetime import datetime
from operator import itemgetter
from pathlib import Path

from teddypi import workshop
from teddypi.core.paths import user_dir
from teddypi.mind import when
from teddypi.mind.memory import Memory, terms

NEWS = Path(__file__).resolve().parents[3] / "NEWS.md"
NEW_S, MOST, MOST_BUILT = 7 * 86400, 15, 5  # so long something is new, and so much of it he is told
UNASKED_S = 86400  # so long he tells it to whoever greets him, until he has told something of it
OFF_S, MATTERS_S = 600, 2 * 86400  # a shorter pause does not matter, and none that has been over for so long
UPTIME = Path("/proc/uptime")

CAME, BUILT = "Updated {}, and new since then:", "Built into yourself {}:"
UNTRIED = ("You have had an update. What came with it you have so far only tried in your simulator, unless you remember that you "
           "have done it. ")
IS_NEW = ("Asked what is new, what you have learned or what you can do now that you could not do before: one or two of these in "
          "your own words, the first ones first. Asked to show something new: one of these. Make nothing up.")
UNASKED = ("You have told nobody yet what is new in you. When somebody greets you or asks how you are, tell them one of those "
           "things, too, in one short sentence, this once.")


def lines(text: str | None = None) -> list[str]:
    """What stands in NEWS.md, or in this text of another version of it, each point in one piece. First those with words in
    quotation marks, which somebody can say to him at once: he tells the first ones first. He had been off for three days, 33
    lines were new, and games came after the edge of a table and his memory card (2027-01-01)."""
    text, out = NEWS.read_text() if text is None and NEWS.exists() else text or "", []
    for line in text.splitlines():
        if line.startswith("- "):
            out.append(line[2:].strip())
        elif out and line.startswith("  "):
            out[-1] += f" {line.strip()}"
    return sorted(out, key=lambda line: '"' not in line)


def look(mem: Memory, now: float | None = None) -> None:
    """When he starts, for every version of him starts him anew: what did not stand there before is new from now on. To
    somebody who has never talked with him nothing is."""
    now, has, here = time.time() if now is None else now, json.loads(mem.get("news", "{}")), lines()
    if came := [line for line in here if line not in has]:
        t = now if has or mem.events(("heard",), n=1) else 0.0
        mem.put("news", json.dumps({line: has.get(line, t) for line in here}))
        if t:  # for "when did you learn that?". It is nothing that he has found out about himself
            mem.event("learn", f"Got a newer version of myself. New in it: {' '.join(came)}", t=t, noted=True)


def _new(mem: Memory, now: float) -> list[tuple[float, str, str]]:
    """When it came, how, and what, the newest first, and those of one version in the order in which they stand there."""
    newest = {"key": itemgetter(0), "reverse": True}
    came = [(t, CAME, line) for line, t in json.loads(mem.get("news", "{}")).items() if now - t < NEW_S]
    built = [(t, BUILT, line) for t, line in workshop.news(now - NEW_S)]
    return sorted(sorted(came, **newest)[:MOST] + built[:MOST_BUILT], **newest)


def news(mem: Memory, now: float | None = None) -> str:
    """What is new in him, for the beginning of a conversation."""
    now = time.time() if now is None else now
    rows = _new(mem, now)
    untried = UNTRIED if any(how == CAME for _, how, _ in rows) else ""
    return "\n\n".join([f"# What is new in you\n\n{untried}{IS_NEW}", *(
        "\n".join([how.format(when.aloud(t, now)), *(f"- {line}" for *_, line in new)])
        for (t, how), new in itertools.groupby(rows, itemgetter(0, 1)))]) if rows else ""


def unasked(mem: Memory, now: float | None = None) -> str:
    """Whether he is to tell it by himself: on the first day, until he has told somebody one of these. Two words of it that
    say something are enough, and one where there is no more ("I can whistle now")."""
    now = time.time() if now is None else now
    if not (rows := _new(mem, now)) or now - rows[0][0] > UNASKED_S:
        return ""
    said = [{*terms(e["text"])} for e in mem.events(("said",), since=rows[0][0])]
    told = any(len(words & about) >= min(2, len(about)) for about in ({*terms(line)} for *_, line in rows) for words in said)
    return "" if told else UNASKED


def off(now: float | None = None) -> tuple[float, float] | None:
    """From when to when he was switched off the last time. His body program writes a row a minute (teddyd/pulse.py)."""
    now = time.time() if now is None else now
    try:
        on, rows = now - float(UPTIME.read_text().split()[0]), (user_dir() / "pulse.csv").read_text().splitlines()
    except (OSError, ValueError, IndexError):
        return None
    for row in reversed(rows if now - on < MATTERS_S else ()):
        with suppress(ValueError):
            if (t := datetime.fromisoformat(row.partition(",")[0]).timestamp()) < on:
                return (t, on) if on - t > OFF_S else None
    return None
