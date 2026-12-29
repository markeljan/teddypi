"""What he learns by heart: the moves that he made out of others (vary.py), and any of his own that somebody has made his
usual one (motion/usual.py). They go through the check of an everyday move, in 64 worlds. One that holds up carries
`verified` from then on, and his body program plays it like those (teddyd/movebook.py): at once, without a try in the
simulator before, out of the way he stands, and with his arms alone while he talks. All others stay with the lab.

It is a process of its own that gets only the time nobody else wants, one move after the other. A correction of the
simulator, or of how a move flows, makes them due again, as with his everyday moves.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from teddypi.core.files import keep, kept
from teddypi.motion import usual

from .library import BASIC, Library
from .moves import file_digest, read_file

log = logging.getLogger(__name__)
AT_MOST_S = 900  # for one move, however busy he is


class ByHeart(threading.Thread):
    def __init__(self, library: Library, learned: Callable[[dict], None]) -> None:
        super().__init__(name="lab-by-heart", daemon=True)
        self.library, self._learned = library, learned
        self._look, self._no = threading.Event(), set()  # moves whose test did not come to an end

    def look(self) -> None:
        """There may be something to learn."""
        self._look.set()

    def due(self) -> list[str]:
        """Those that this version of him has not tested, the newest first."""
        wanted, rows = set(usual.chosen().values()), []
        for path in self.library.moves_dir.glob("*.json"):
            row = kept(path) or {}
            if ("like" in row.get("move", {}) or path.stem in wanted) and row.get("tested", {}).get("as") != self._as(path):
                rows.append((row["updated"], path.stem))
        return [name for _, name in sorted(rows, reverse=True) if name not in self._no]

    @staticmethod
    def _as(path: Path) -> list[str]:
        """What a test holds for: this move, and the simulator that his everyday moves were tested in."""
        return [file_digest(path), read_file(BASIC / "stand.json")["verified"]["simulator"]]

    def learn(self, name: str) -> bool:
        path, move = self.library.moves_dir / f"{name}.json", self.library.get(name)["move"]
        with tempfile.TemporaryDirectory() as folder:
            keep(file := Path(folder) / path.name, {"move": move})
            done = subprocess.run([sys.executable, "-m", "teddypi.lab.cli", "check", "--write", "--idle", str(file)],
                                  capture_output=True, text=True, timeout=AT_MOST_S)
            verified = kept(file).get("verified")
        got = json.loads(done.stdout)[name]
        self.library.note_test(move, {"as": self._as(path), "passed": got["passed"], "worlds": got["worlds"]}, verified)
        return verified is not None

    def run(self) -> None:
        while True:
            self._look.clear()
            while due := self.due():
                try:
                    if self.learn(due[0]):
                        self._learned(self.library.get(due[0])["move"])
                except Exception:  # deleted meanwhile, or no answer: the lab goes on simulating it each time
                    log.exception("%s by heart", due[0])
                    self._no.add(due[0])
            self._look.wait()
