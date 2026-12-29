"""What he does when somebody says only "wave": his usual one. Another move can take that place while he runs, and the very
next "wave" is that one, for whoever asks (`BodyClient.act`). Nothing has to be restarted, and an update does not undo it.

    usual.all()                          one row each: {"name": "wave", "value": "wave_both", "default": "wave_right",
                                         "options": {"wave_left": "wave hello with the left hand", ...}, "says": ...}
    usual.change("wave", "wave_both")    from now on; None: as he was made. The row, with what it "was"
    usual.of("wave")                     the move that he does now

`wave` and `dance` are only words: their files in data/moves say which move he was made with. The place of any other
gesture can be taken too ("from now on bow like this"), also by one that he made up himself (lab/vary.py). His walks,
postures and get-ups stay what they are, because his body counts on them. teddyd plays exactly the move that it is told.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

from teddypi.core import bus
from teddypi.core.files import keep, kept, stamp
from teddypi.core.paths import user_dir
from teddypi.motion.library import REPO_DATA_DIR

MOVES = REPO_DATA_DIR / "moves"
WORDS = {"wave": "which wave you do when somebody says only \"wave\"",
         "dance": "what you dance when nobody says which dance"}
NOT_THESE = {"stand"}, {"rest", "talk"}  # names, tags: how he stands is his stance, and `talk_*` are for while he talks


def _path() -> Path:
    return user_dir() / "usual.json"


def _folders() -> tuple[Path, ...]:
    """Where his moves are: the everyday ones first, then those that he made up himself."""
    return MOVES, user_dir() / "moves", user_dir() / "lab" / "moves"


@functools.lru_cache(maxsize=8)
def _read(path: Path, _stamp: tuple) -> dict[str, str]:
    return kept(path, {})


def chosen() -> dict[str, str]:
    """Only what somebody has changed: {"wave": "wave_both"}. Without a move that is gone by now: he always has a wave."""
    path = _path()
    return {name: move for name, move in _read(path, stamp(path)).items()
            if any((folder / f"{move}.json").exists() for folder in _folders())}


def of(name: str) -> str:
    """The move that he does when he is asked for this one."""
    return chosen().get(name, name)


def gestures() -> dict[str, dict]:
    """What he does on the spot, from his feet to his feet: {name: {"says", "tags"}}."""
    folders = _folders()
    return _gestures(folders, stamp(*folders))


@functools.lru_cache(maxsize=2)
def _gestures(folders: tuple[Path, ...], _stamp: tuple) -> dict[str, dict]:
    from teddypi.lab.moves import ends, objective_of, read_file

    found = {}
    for folder in folders:
        for path in sorted(folder.glob("*.json")):
            row = read_file(path)
            move = row.get("move")
            if not move or ends(move) != "standing" or objective_of(move) != "stable" or path.stem in NOT_THESE[0]:
                continue
            tags = move.get("tags") or []
            if not NOT_THESE[1] & set(tags) and not (move.get("limits") or {}).get("locomotion"):
                found.setdefault(path.stem, {"says": row.get("description") or move.get("description", ""), "tags": tags})
    return found


def made_with(name: str) -> str:
    """The move that this name has stood for from the beginning."""
    if name not in WORDS:
        return name
    path = MOVES / f"{name}.json"
    return _first(path, stamp(path))


@functools.lru_cache(maxsize=8)
def _first(path: Path, _stamp: tuple) -> str:
    from teddypi.lab.moves import read_file

    return read_file(path)["sequence"][0]


def stands_for(name: str) -> str:
    """The same, and always a move: a word that nobody has given another one is the move that it was made with."""
    return chosen().get(name, made_with(name))


def _row(name: str, known: dict[str, dict]) -> dict:
    default, value = made_with(name), stands_for(name)
    kin = [n for n, m in known.items() if n in (default, value) or name in m["tags"] or re.fullmatch(rf"{name}_\d+", n)]
    return {"name": name, "value": value, "default": default, "options": {n: known[n]["says"] for n in kin},
            "says": WORDS.get(name) or f"what you do when somebody says \"{name.replace('_', ' ')}\""}


def all() -> list[dict]:
    """The words, and whatever else somebody has changed."""
    known = gestures()
    return [_row(name, known) for name in dict.fromkeys((*WORDS, *chosen()))]


def change(name: str, move: str | None = None) -> dict:
    """From now on he does `move` when he is asked for `name`. ValueError says why not, in his words."""
    name, known = _spelled(name), gestures()
    name = next((word for word, usual in chosen().items() if usual == name), name)  # "wave_2" is his wave already
    if name not in (*WORDS, *known):
        raise ValueError(f"I have no gesture called {name.replace('_', ' ')}")
    default = made_with(name)
    move = default if move is None else _spelled(move)
    if move != default:
        move = stands_for(move)  # another one may have taken its place, too
    if move not in known:
        raise ValueError(f"I have no gesture called {move.replace('_', ' ')}")
    was = stands_for(name)
    keep(_path(), {n: m for n, m in chosen().items() if n != name} | ({} if move == default else {name: move}))
    bus.publish("usual", {"name": name, "move": move, "was": was})
    return _row(name, known) | {"was": was}


def _spelled(name: str) -> str:
    """"Wave both" is wave_both."""
    return "_".join(str(name).lower().replace("_", " ").split())
