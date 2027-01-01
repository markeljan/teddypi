"""What he learns by heart: the moves that he made out of others (vary.py), those that somebody has shown him with their
hands (motion/taught.py), and any of his own that somebody has made his usual one (motion/usual.py). They go through the
check of an everyday move, in 64 worlds. One that holds up carries `verified` from then on, and his body program plays it
like those (teddyd/movebook.py): at once, without a try in the simulator before, out of the way he stands, and with his arms
alone while he talks. All others stay with the lab.

When he knows all of them, he goes through the longer and shorter steps that somebody may ask for next (`likely` in
steps.py), or they would have to wait for that check when they say "take bigger steps".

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

from .library import Library
from .steps import as_now, likely, tried

log = logging.getLogger(__name__)
AT_MOST_S = 900  # for one move, however busy he is
REST_S = 60  # before each of the steps that nobody has asked for, so that his computer stays cool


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
            asked = "like" in (move := row.get("move", {})) or "shown" in move.get("tags", ()) or path.stem in wanted
            if asked and row.get("tested", {}).get("as") != as_now(path):
                rows.append((row["updated"], path.stem))
        return [name for _, name in sorted(rows, reverse=True) if name not in self._no]

    def learn(self, name: str) -> bool:
        path, move = self.library.moves_dir / f"{name}.json", self.library.get(name)["move"]
        with tempfile.TemporaryDirectory() as folder:
            keep(file := Path(folder) / path.name, {"move": move})
            got, verified = self._check(file), kept(file).get("verified")
        self.library.note_test(move, {"as": as_now(path), "passed": got["passed"], "worlds": got["worlds"]}, verified)
        if verified:
            self._learned(move)
        return verified is not None

    @staticmethod
    def _check(file: Path) -> dict:
        done = subprocess.run([sys.executable, "-m", "teddypi.lab.cli", "check", "--write", "--idle", str(file)],
                              capture_output=True, text=True, timeout=AT_MOST_S)
        return json.loads(done.stdout)[file.stem]

    def run(self) -> None:
        while True:
            self._look.clear()
            while due := self.due():
                self._do(self.learn, due[0])
            while not self._look.wait(REST_S) and (step := next((s for s in likely() if s[0] not in self._no), None)):
                self._do(tried, *step, self._check)
            self._look.wait()

    def _do(self, what: Callable, name: str, *more) -> None:
        try:
            what(name, *more)
        except Exception:  # deleted meanwhile, or no answer: the lab goes on simulating it each time
            log.exception("%s by heart", name)
            self._no.add(name)
