"""What he does when somebody says only "wave": his usual one. Another move can take that place while he runs, and the very
next "wave" is that one, for whoever asks (`BodyClient.act`). Nothing has to be restarted, and an update does not undo it.

    usual.all()                          one row each: {"name": "wave", "value": "wave_both", "default": "wave_right",
                                         "options": {"wave_left": "wave hello with the left hand", ...}, "says": ...}
    usual.change("wave", "wave_both")    from now on; None: as he was made. The row, with what it "was"
    usual.of("wave")                     the move that he does now

`wave` and `dance` are only words: their files in data/moves say which move he was made with. The place of any other
gesture can be taken too ("from now on bow like this"), also by one that he made up himself (lab/vary.py), and that of a
walk or a turn by better steps of the same kind that he has found himself, or longer ones that somebody wants
(lab/steps.py), as long as their check holds: after an update of how he walks he takes his old ones until he has tried his
own again. Steps and turns to the left and to the right change together. His postures and get-ups stay what they are,
because his body counts on them. teddyd plays exactly the move that it is told.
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
NOT_THESE = {"stand", "stand_tall"}, {"rest", "talk"}  # names, tags: he only stands, or `talk_*`: for while he talks


def _path() -> Path:
    return user_dir() / "usual.json"


def _folders() -> tuple[Path, ...]:
    """Where his moves are: the everyday ones first, then those that he made up himself."""
    return MOVES, user_dir() / "moves", user_dir() / "lab" / "moves"


def file(move: str) -> Path | None:
    """Where this move is, as his body program looks for it (teddyd/movebook.py): his own ones first."""
    everyday, his, lab = _folders()
    return next((path for folder in (his, everyday, lab) if (path := folder / f"{move}.json").exists()), None)


def _code() -> tuple[Path, ...]:
    """What decides how he walks, beside the numbers in the file."""
    from teddypi.motion import balance, body_model, gait

    return tuple(Path(m.__file__) for m in (gait, balance, body_model))


def holds(path: Path) -> bool:
    """For steps: nobody has changed how he walks since they were checked."""
    return _holds(path, stamp(path, *_code()))


@functools.lru_cache(maxsize=64)
def _holds(path: Path, _stamp: tuple) -> bool:
    from teddypi.lab.moves import file_digest, read_file

    row = read_file(path)
    return "gait" not in row or (row.get("verified") or {}).get("digest") == file_digest(path)


@functools.lru_cache(maxsize=8)
def _read(path: Path, _stamp: tuple) -> dict[str, str]:
    return kept(path, {})


def wanted() -> dict[str, str]:
    """What somebody has changed: {"wave": "wave_both"}, also steps that wait for a new check after an update of how he
    walks. Without a move that is gone by now: he always has a wave."""
    path = _path()
    return {name: move for name, move in _read(path, stamp(path)).items() if file(move)}


def chosen() -> dict[str, str]:
    """Of these, what he can do now."""
    return {name: move for name, move in wanted().items() if holds(file(move))}


def kinds(name: str) -> list[str]:
    """What kind of move that is, by its name, as tags: "show me all your waves" are those with "wave"."""
    return [kind for kind in (*WORDS, "pose") if kind in name.split("_")]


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


def walks() -> dict[str, dict]:
    """His walks and turns, and what he has found himself to take their place: {name: {"says", "tags", "gait"}}."""
    folders = _folders()[:2]
    return _walks(folders, stamp(*folders, *_code()))


@functools.lru_cache(maxsize=2)
def _walks(folders: tuple[Path, ...], _stamp: tuple) -> dict[str, dict]:
    from teddypi.lab.moves import read_file

    rows = {path.stem: (path, read_file(path)) for folder in folders for path in sorted(folder.glob("*.json"))}
    return {name: {"says": row.get("description", ""), "tags": [], "gait": row["gait"]}
            for name, (path, row) in rows.items() if "gait" in row and holds(path)}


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
    kin = [n for n, m in known.items() if n in (default, value) or name in m["tags"] or re.fullmatch(rf"{name}_\d+", n)
           or "gait" in m and m["gait"] == known.get(name, {}).get("gait")]
    return {"name": name, "value": value, "default": default, "options": {n: known[n]["says"] for n in kin},
            "says": WORDS.get(name) or f"what you do when somebody says \"{name.replace('_', ' ')}\""}


def all() -> list[dict]:
    """The words, and whatever else somebody has changed."""
    known, gaits = gestures() | walks(), [w["gait"] for w in walks().values()]
    several = [name for name in walks() if gaits.count(name) > 1]
    return [_row(name, known) for name in dict.fromkeys((*WORDS, *chosen(), *several))]


def change(name: str, move: str | None = None) -> dict:
    """From now on he does `move` when he is asked for `name`, and to the other side its twin, when it is a step or a turn
    ("turn like before"). ValueError says why not, in his words."""
    name, known = _spelled(name), gestures() | walks()
    name = next((word for word, usual in chosen().items() if usual == name), name)  # "wave_2" is his wave already
    if name not in (*WORDS, *known):
        raise ValueError(f"I have no gesture called {name.replace('_', ' ')}")
    default = made_with(name)
    move = default if move is None else _spelled(move)
    if move != default:
        move = stands_for(move)  # another one may have taken its place, too
    if move not in known:
        raise ValueError(f"I have no gesture called {move.replace('_', ' ')}")
    if known[move].get("gait") != known.get(name, {}).get("gait"):
        raise ValueError(f"{move} is something else than {name}, so it cannot take its place".replace("_", " "))
    new = {name: move}
    if "gait" in known[move] and _other_side(move) in known:
        new[_other_side(name)] = _other_side(move)
    was = {n: stands_for(n) for n in new}
    keep(_path(), {n: m for n, m in (wanted() | new).items() if m != made_with(n)})
    for n, m in new.items():
        bus.publish("usual", {"name": n, "move": m, "was": was[n]})
    return _row(name, known) | {"was": was[name]}


def renamed(name: str, new: str) -> None:
    """A move of his is called otherwise now. Where it has taken the place of another one it stays there."""
    if name in (rows := kept(_path(), {})).values():
        keep(_path(), {n: new if m == name else m for n, m in rows.items()})


def forgotten(name: str) -> None:
    """A move of his is gone. Else the next one of that name would stand at once where it has stood."""
    if name in (rows := kept(_path(), {})).values():
        keep(_path(), {n: m for n, m in rows.items() if m != name})


def _other_side(name: str) -> str:
    """step_right_140 for step_left_140."""
    return re.sub("left|right", lambda side: "right" if side[0] == "left" else "left", name)


def _spelled(name: str) -> str:
    """"Wave both" is wave_both."""
    return "_".join(str(name).lower().replace("_", " ").split())
