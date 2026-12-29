"""Teddy's own files, for a robot that somebody switches off whenever they like.

What was written in the last half minute is not on the disk yet then, and a new file can be there with nothing in it: the
file system (ext4) writes its name first. So `keep` makes sure of a new one before it gets its name, and `kept` goes on
without a file that says nothing. One damaged file never keeps him from starting. A log that grows line by line can end in
half a line or in zeros: `add` begins a new one there, or what comes next would be lost with it.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger("teddypi.files")
_told: set[Path] = set()


def keep(path: Path, data, mode: int = 0o666) -> None:
    """Write `data` as JSON, a string as it is. Whoever reads the file finds the old content or the new, never a part."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
    with open(part, "w", opener=lambda name, flags: os.open(name, flags, mode)) as f:
        f.write(data if isinstance(data, str) else json.dumps(data, indent=1) + "\n")
        if not path.exists():  # when a file replaces another, ext4 does this by itself, and nobody waits for the disk
            f.flush()
            os.fsync(f.fileno())
    part.replace(path)


def kept(path: Path, default=None):
    """What `keep` wrote, or `default` when there is no such file or nothing in it that makes sense."""
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        if path not in _told:
            _told.add(path)
            log.warning("%s is damaged, going on without it: %s", path, e)
        return default


def add(path: Path, row: dict) -> None:
    """One more line of JSON at the end of a log. Whoever reads it leaves out a line that makes no sense."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab+") as f:  # written at the end, read where it was sought
        broken = f.seek(0, os.SEEK_END) and (f.seek(-1, os.SEEK_END), f.read(1))[1] != b"\n"
        f.write(b"\n" * bool(broken) + json.dumps(row, separators=(",", ":")).encode() + b"\n")


def stamp(*paths: Path) -> tuple:
    """Changes when any of these files or folders does."""
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)
