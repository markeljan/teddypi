"""Settings and paths. The constants here are what somebody may tell him to change, under the names that they have in
config/settings.yaml (core/settings.py): they are read where they are used, so a change counts at once.

The rest is in ~/.config/teddypi/home.json (chmod 600: it holds Homebridge's password), written by provision/homebridge.sh:

    {"homebridge": {"url": "http://127.0.0.1:8581", "username": "teddy", "password": "..."},
     "desk_camera": "Desk",      the camera that watches Teddy; empty = the only one, or the one called desk
     "allow": ["Front door"]}    locks, garage doors and alarms the agent may switch; only the owner edits this
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

from teddypi.core.files import kept

CONFIG = Path(os.environ.get("TEDDYPI_HOME_CONFIG", Path.home() / ".config/teddypi/home.json"))
DATA = Path(os.environ.get("TEDDYPI_HOME_DATA", Path.home() / ".local/share/teddypi/home"))
EYE_URL = os.environ.get("TEDDYPI_DESK_EYE", "http://127.0.0.1:8771")
FILES = ("photo", "sheet", "clip")  # what is kept of a scored move, next to the words

AUTO_WATCH = False  # whether the desk camera opens unasked, while he moves and when somebody begins to talk to him
DAILY_MINUTES = 120.0  # so long a camera may be open: Blink may suspend an account that looks far more than usual
BATTERY_MINUTES = 10.0  # and one on batteries: Blink's two years on one set include 98 minutes of live view in all
PLACE = "the carpet"  # where he may walk, in words that a vision model finds in the desk camera's picture


def load() -> dict:
    try:
        return json.loads(CONFIG.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise RuntimeError(f"cannot read {CONFIG}: {e}") from e


def place() -> str:
    return PLACE


def scored(folder: Path, job: int = 0) -> Iterator[dict]:
    """The moves that moves.py has kept there, the newest first, or only those with this job id. One without "people" is
    from before 2026-12-23, and its pictures show the whole room: only its words are handed out."""
    for f in sorted(folder.glob(f"*-job{job}.json" if job else "*.json"), reverse=True):
        if move := kept(f):
            yield move if "people" in move else {k: v for k, v in move.items() if k not in FILES}
