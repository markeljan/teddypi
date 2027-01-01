"""Everything he remembers and has learned, as one file to keep somewhere else. All of it lies on one SD card, in a robot that
is switched off by cutting its power, and it is gone with that card.

His page at home gives it to a computer with his own key ("Save a copy of him": /copy), not with the one that guests scan.
tools/put_back.sh puts it back, also onto a new card. It is an ordinary ZIP file: everything lies in it as in his own folder
(core.paths.user_dir), and `code.bundle` has the branches of his code that are not on GitHub.
"""

from __future__ import annotations

import contextlib
import logging
import os
import sqlite3
import subprocess
import sys
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path

from teddypi.core.paths import user_dir

log = logging.getLogger("teddypi.backup")
REPO = Path(__file__).parents[3]
# What stays behind: what is not his or can be made again, and the films and measurements of his last moves, which he has
# learned from already
LEFT_OUT = {"simulation", "workshop/trees", "home", "recordings", "traces", "lab/reports"}
MEMORY, CODE, ABOUT = "brain/memory.sqlite", "code.bundle", "READ ME.txt"
SAYS = """This is Teddy, as he was on {day}: all that he remembers, and what he has learned.

Keep it where you keep private things. What was said to him is in it, and the pictures that he has taken. What he is told to
forget later is still in this file.

To put it back, also onto a new SD card once he has been set up on it, type this in a terminal on your computer:

    scp {name} pi@teddypi.local:
    ssh pi@teddypi.local teddypi/tools/put_back.sh {name}

If your computer has unpacked the file, compress the folder again first. Whatever it takes the place of is kept on the robot.

Passwords, keys and sign-ins are not in it, because only he may read them. On a new card he needs them again. These were his:
{secret}
"""


class _Out:
    """What ZipFile writes to. Whatever has come in since the last time goes out to whoever downloads it."""

    def __init__(self) -> None:
        self.pieces: list[bytes] = []

    def write(self, piece: bytes) -> int:
        self.pieces.append(bytes(piece))
        return len(piece)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        pieces, self.pieces = self.pieces, []
        return b"".join(pieces)


def name() -> str:
    return f"teddy-{time.strftime('%Y-%m-%d')}.zip"


def pack() -> Iterator[bytes]:
    """The file, piece by piece while it is made. He goes on meanwhile, and nothing of it is written on his own card, which may
    be full or worn out."""
    from teddypi.mind.memory import Memory

    out, (files, secret) = _Out(), _files()
    code = _git("bundle", "create", "-", "--branches", "--not", "--remotes", capture_output=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as z:
        day = time.strftime("%B %-d, %Y, %-I:%M %p")
        z.writestr(ABOUT, SAYS.format(day=day, name=name(), secret="\n".join(secret) or "none"))
        if not code.returncode:  # else all of it is on GitHub
            z.writestr(CODE, code.stdout)
        # what the card can't read is zeros in it: he mends it by himself when he starts, with his own last copy among the files
        with contextlib.suppress(sqlite3.Error), contextlib.closing(Memory()) as memory:
            z.writestr(MEMORY, memory.db.serialize())
        for path in files:
            try:
                z.write(path, path.relative_to(user_dir()))
            except OSError as e:  # gone since, or his card can't read it any more: then the others are needed all the more
                log.warning("not in the copy: %s", e)
            yield out.take()
    yield out.take()


def _files() -> tuple[list[Path], list[str]]:
    """What goes with him, and the names of his keys and sign-ins, which don't: nobody but he may read those."""
    files, secret = [], []
    for folder, folders, names in user_dir().walk():
        inside = folder.relative_to(user_dir())
        folders[:] = sorted(f for f in folders if str(inside / f) not in LEFT_OUT and f != "node_modules" and f[0] != ".")
        for path in (folder / n for n in sorted(names) if n[0] != "." and n != CODE):
            if ".sqlite" in path.name and not path.name.endswith(".bak.sqlite"):
                continue
            with contextlib.suppress(OSError):
                if path.stat().st_mode & 0o044:
                    files.append(path)
                else:
                    secret.append(str(path.relative_to(user_dir())))
    secret += map(str, sorted((Path.home() / ".config/teddypi").glob("*")))
    with contextlib.suppress(OSError):  # and the names alone of the keys in there
        lines = [line.partition("=") for line in (REPO / ".env").read_text().splitlines()]
        secret += [f"{REPO / '.env'}: {key}" for key, _, value in lines if key.isidentifier() and value]
    return files, secret


def put_back(file: Path) -> Path:
    """All that is in such a file goes to where it was. None of his programs may run meanwhile. Returns the folder with what it
    has taken the place of."""
    his = user_dir()
    aside = his.with_name(f"{his.name}.before-{time.strftime('%Y-%m-%d-%H%M%S')}")
    with zipfile.ZipFile(file) as z:
        if damaged := z.testzip():
            raise ValueError(f"this file is damaged, at {damaged}")
        # a Mac unpacks it by itself, and compressed again everything is in a folder, with more that is the Mac's
        found = [n for n in z.namelist() if n.endswith(ABOUT) and z.read(n).startswith(b"This is Teddy")]
        if not found:
            raise ValueError("this is no copy of Teddy")
        top = found[0].removesuffix(ABOUT)
        parts = {it.filename.removeprefix(top): it for it in z.infolist() if it.filename.startswith(top) and not it.is_dir()}
        parts = {to: it for to, it in parts.items() if to != ABOUT and not to.startswith((".", "__MACOSX")) and "/." not in to}
        there = {his / to for to in parts}
        if any(to.startswith("brain/memory.") for to in parts):  # the journal and the copy of the one that is there go with it
            there.update((his / "brain").glob("memory.*"))
        for old in there:
            if old.exists():
                to = aside / old.relative_to(his)
                to.parent.mkdir(parents=True, exist_ok=True)
                old.rename(to)
        for to, it in parts.items():
            it.filename = to
            z.extract(it, his)
    if (code := his / CODE).exists() and not _git("fetch", "-q", code, "+refs/heads/*:refs/copy/*").returncode:
        code.unlink()  # under names of their own they take the place of nothing
    os.sync()
    return aside


def _git(*args: str | Path, **how) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", REPO, *args], stdin=subprocess.DEVNULL, **how)


if __name__ == "__main__":
    try:
        aside = put_back(Path(sys.argv[1]))
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        sys.exit(f"Not put back: {e}")
    print(f"He has it all back. What it has taken the place of is in {aside}")
