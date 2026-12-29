"""How often each everyday move has gone well on this body, and how often it has thrown him over.

The simulator says which moves ought to hold up, and only his body can say which do. So every one he plays is counted, in
exactly the version he has: a move that was made anew begins at nothing again. A move that was stopped, that made room for
another one, or in which he felt that somebody pushed him over says nothing about itself and is not counted. (The moves he
made up himself are counted by the lab.)

What he does by the way while he talks is counted apart from that: there his arms move alone, and a wave that goes well like
this says little about the one he makes with all of him. One that throws him over again and again he leaves out.
"""

from __future__ import annotations

import time
from pathlib import Path

from teddypi.core.files import keep, kept


BY_THE_WAY = " by the way"
SELDOM = 10  # once in so many times is still too often


class Record:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._rows: dict[str, dict] = kept(path) or {}

    def count(self, name: str, digest: str, fell: bool, aside: bool = False) -> None:
        name += BY_THE_WAY if aside else ""
        row = self._rows.get(name) or {}
        if row.get("digest") != digest:
            row = {"digest": digest, "done": 0, "fell": 0}
        which = "fell" if fell else "done"
        self._rows = self._rows | {name: row | {which: row[which] + 1, "last": round(time.time())}}
        if fell or not aside:  # while he talks there is one every few seconds: those are written with the next of the others
            keep(self.path, self._rows)

    def of(self, name: str, digest: str | None, aside: bool = False) -> dict | None:
        """{"done", "fell"}, or None: this version he has never done."""
        row = self._rows.get(name + (BY_THE_WAY if aside else ""))
        return {k: row[k] for k in ("done", "fell")} if row and row["digest"] == digest else None

    def shaky(self, name: str, digest: str | None) -> bool:
        """By the way this one has thrown him over twice or more, and more often than SELDOM."""
        went = self.of(name, digest, aside=True)
        return went is not None and went["fell"] > 1 and went["fell"] * SELDOM > went["done"] + went["fell"]
