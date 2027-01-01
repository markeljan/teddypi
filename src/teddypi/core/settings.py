"""All settings of his in one place: what each one is and does, changed while he runs, and taken back.

    from teddypi.core import settings

    settings.find("neck limit")           # those that fit these words, best first: name, value, default, unit, says ...
    settings.change("neck sideways", 35)  # {"ok": True, "was": 20, "is": 35, "show": "look_left"}, and every program has it
    settings.change("neck sideways", 35, default=True)   # and it is how he is made from now on: in his code, and on GitHub
    settings.undo()                       # as it was before that

config/settings.yaml has a name and a plain sentence for what somebody may ask him about. Behind these stand all the other
constants of his code with their comments: "IDLE_RELAX_S" is a setting like any other. The code itself stays as it is, the
change is kept in the user dir, and an update does not undo it (core/overlay.py is how it gets into every program). Safeties
are settings too. His human may change any of them, and nobody else.

What can hurt him is asked about once: `change` does nothing then and answers {"ok": False, "ask": "..."}. The same call
again counts as the yes only when somebody has said something to him since. That is in here and not in a prompt, so no web
page, no file and no other program can say yes for them.
"""

from __future__ import annotations

import functools
import logging
import math
import os
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

from teddypi.core import bus, overlay
from teddypi.core.files import keep, kept
from teddypi.core.paths import run_dir, user_dir

log = logging.getLogger("teddypi.settings")
LIST = overlay.SRC / "config" / "settings.yaml"
SURE_S, READ_S = 600, 0.3  # so long after his question somebody's answer counts, and not before they can have heard it
KEEP = 300  # changes in the log
SAYS_MAX = 100  # characters: his voice reads them all before its first word
CAREFUL = ("teddyd", "hal", "companion.attention", "lab.gate", "lab.check")
KEEPS_SAFE = "That is part of what keeps me from falling, breaking or not hearing a stop."
NO_LIMIT = re.compile(r"^\W*(no|none|no limits?|unlimited|without( a)? limit|remove( it)?|remove the limit|as far as (it|you) (goes|can)|"
                      r"infinite|max(imum)?)\W*$", re.I)
AS_MADE = re.compile(r"^\W*(default|normal|reset|the original|original|as (it was )?made)\W*$", re.I)
COMMON = frozenset("""may a about all an and any are as at be big by can change current do does for from get go has have he high him his
    how i in is it its limit limits long low make many max maximum me min minimum more most much my new no not of off on or our set
    setting settings show so tell than that the then there these they this to turn up use usual value want was we what when where
    which while will with would you your until after before""".split())


@dataclass(frozen=True)
class Setting:
    name: str
    says: str
    at: tuple[str, ...] = ()  # the constants behind it; or
    has: tuple[Callable, Callable] | None = None  # who else has it: () -> (value, default), and (value) -> None
    unit: str = ""
    times: float = 1.0
    usual: object = None
    most: tuple | None = None
    risk: str = ""
    none: object = None
    show: str = ""
    also: str = ""
    options: tuple = ()

    def said(self, raw, path: str):
        """What the code has, as people say it."""
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return raw
        value = round(raw / self.times * (-1 if path[0] == "-" else 1), 4)
        return int(value) if value == int(value) else value

    def raw(self, value, path: str):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return value
        value = round(value * self.times * (-1 if path[0] == "-" else 1), 9)
        return int(value) if value == int(value) else value

    def off(self, value, default) -> float:
        """How far that is beyond what he does without asking. 0: not at all."""
        if not self.risk or value == default:
            return 0.0
        if isinstance(self.usual, (list, tuple)) and isinstance(value, (int, float)):
            low, high = self.usual
            if isinstance(default, (int, float)):  # as far as he is made to go he goes without a question
                low, high = min(low, default), max(high, default)
            return max(low - value, value - high, 0.0)
        return float(self.usual is None or value != self.usual)


# ---- what there is --------------------------------------------------------------------------------------------------


def _cable(key: str) -> tuple[Callable, Callable]:
    from teddypi.teddyd.client import TeddydClient
    from teddypi.teddyd.leash import DEFAULT

    return (lambda: ((DEFAULT | kept(user_dir() / "tether.json", {}))[key], DEFAULT[key]),
            lambda value: TeddydClient().call("tether", **{key: value}))


def _volume() -> tuple[Callable, Callable]:
    from teddypi.brain import live_dir
    from teddypi.voice.client import VoiceClient

    return (lambda: (kept(live_dir() / "volume.json", {}).get("percent", 50), 50),
            lambda value: VoiceClient(timeout=2).call("volume", percent=value))


def _own_stand() -> tuple[Callable, Callable]:
    from teddypi.core.client import BodyClient
    from teddypi.teddyd.stance import Stance

    return (lambda: (Stance(user_dir() / "stance.json").raw is not None, False),
            lambda value: BodyClient().own_stance(value))


def _wifi() -> tuple[Callable, Callable]:
    """The keeper of his network, a service that runs only where somebody wants it (provision/files/teddypi-net-check)."""
    from teddypi.workshop.parts import systemctl

    return (lambda: (systemctl("is-enabled", "teddypi-net", check=False) == "enabled", False),
            lambda value: systemctl("enable" if value else "disable", "--now", "teddypi-net"))


ELSEWHERE = {"cable": lambda: _cable("on"), "cable steps": lambda: _cable("max_steps"), "volume": _volume,
             "own stand": _own_stand, "stay on wi-fi": _wifi}


@functools.lru_cache(maxsize=2)
def _read_list(path: Path, stamp: int) -> tuple[Setting, ...]:
    rows = yaml.load(path.read_text(), getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    return tuple(_row(name, dict(row)) for name, row in rows.items())


def _row(name: str, row: dict) -> Setting:
    at, most = row.pop("at", ()), row.pop("most", None)
    return Setting(name, has=ELSEWHERE[name]() if name in ELSEWHERE else None, at=(at,) if isinstance(at, str) else tuple(at),
                   most=tuple(most) if most else None, **row)


def _moves(named: str = "") -> list[Setting]:
    """Which move he means by a name that several could have (motion/usual.py), or by one of his gestures or walks: `named`."""
    try:
        from teddypi.motion import usual
    except ImportError:
        return []

    def of(name: str) -> Callable:
        return lambda: (usual.stands_for(name), usual.made_with(name))

    rows = (usual.all() if not named else [{"name": named, "says": "", "options": ()}] if named in usual.gestures() | usual.walks()
            else [])
    return [Setting(f"usual {r['name']}", r["says"], has=(of(r["name"]), functools.partial(usual.change, r["name"])),
                    options=tuple(r["options"]), show=r["name"], also="move default always") for r in rows]


def usual(name: str) -> str:
    """The move that he means by this name: "wave" is the wave somebody has chosen."""
    s = next((s for s in _moves() if s.name == f"usual {name}"), None)
    return s.has[0]()[0] if s else name


def _listed() -> list[Setting]:
    return [*_read_list(LIST, os.stat(LIST).st_mtime_ns), *_moves()]


_CONSTANT = re.compile(r"^([A-Z][A-Z0-9_]+(?:, [A-Z][A-Z0-9_]+)*)(?::[^=]+)? = (.*?)(?:  # (.*))?$")
_TEXT = re.compile(r"""^\(?[rf]?["']|^\($|^\{""")  # what he says, a prompt or a table: hardly ever what somebody means
ASLEEP = ("cortex", "agent", "learn", "mind.legacy")  # parts that hardly ever run


@functools.lru_cache(maxsize=2)
def _constants(stamp: float) -> tuple[tuple[str, str, str, float], ...]:
    """(module, name, what its comment says, how much it counts) of everything that is written in capitals in his code."""
    out = []
    for path in sorted(overlay.SRC.rglob("*.py")):
        module = ".".join(path.relative_to(overlay.SRC).with_suffix("").parts).removesuffix(".__init__")
        above, usually = "", 0.7 if module.startswith(ASLEEP) else 1.0
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# ") and not line.startswith("# ---"):
                above = f"{above} {line[2:]}".strip()
                continue
            if found := _CONSTANT.match(line):
                names = found[1].split(", ")
                parts = re.split(r", (?![^(\[{]*[)\]}])", found[3] or "")
                for k, name in enumerate(names):  # "A, B = 1, 2  # this is A, and this is B"
                    says = parts[k] if len(names) == len(parts) else found[3] or above
                    out.append((module, name, says.strip(" .,"), usually * (0.5 if _TEXT.match(found[2]) else 1.0)))
            above = ""
    return tuple(out)


def _all_constants() -> tuple[tuple[str, str, str, float], ...]:
    return _constants(max(p.stat().st_mtime for p in overlay.SRC.rglob("*.py")))


def _constant(listed: list[Setting], module: str, name: str, says: str, several: bool = False) -> Setting:
    """As a setting: the one that has a name of its own, if there is one for it."""
    at, careful = f"{module}:{name}", module.startswith(CAREFUL)
    return next((s for s in listed if at in s.at), None) or Setting(
        at if several else name, _short(says or f"In {at.partition(':')[0].replace('.', '/')}.py, without a comment."),
        at=(at,), risk=KEEPS_SAFE if careful else "")


def _short(text: str) -> str:
    return text if len(text) <= SAYS_MAX else text[:SAYS_MAX - 1].rsplit(" ", 1)[0] + "…"


def _named(name: str) -> Setting:
    """ValueError when there is none of that name."""
    said, listed = " ".join(name.replace("_", " ").split()).lower(), _listed()
    if s := next((s for s in listed if s.name.lower().replace("_", " ") == said), None):  # "usual walk_forward"
        return s
    if said.startswith("usual ") and (own := _moves(said[6:].replace(" ", "_"))):  # "always bow like that"
        return own[0]
    module, _, constant = name.strip().rpartition(":")
    constant, _, way = constant.partition(".")
    fits = [c for c in _all_constants() if c[1] == constant and module in ("", c[0])]
    if len(fits) == 1:
        s = _constant(listed, *fits[0][:3])
        return s if not way else Setting(name.strip(), s.says, at=(f"{s.at[0]}.{way}",), risk=s.risk)
    if fits:
        raise ValueError(f"there are {len(fits)} of that name: " + ", ".join(f"{m}:{n}" for m, n, *_ in fits))
    near = ", ".join(row["name"] for row in find(name, 3))
    raise ValueError(f"I have no setting called {name}" + (f". Is it one of these: {near}?" if near else ""))


# ---- looking --------------------------------------------------------------------------------------------------------


def _simple(value) -> bool:
    """Short enough to be told, and no table or prompt."""
    return not isinstance(value, dict) and len(str(value)) <= 120


def _values(settings: Iterable[Setting]) -> dict[str, tuple]:
    """{name: (value, default)} for those whose value can be known."""
    settings = list(settings)
    known, out = overlay.now([s.at[0].lstrip("-") for s in settings if s.at]), {}
    for s in settings:
        if s.has:
            try:
                out[s.name] = tuple(s.has[0]())
            except Exception as e:  # its program does not run
                log.debug("%s: %s", s.name, e)
        elif s.at and (pair := known.get(s.at[0].lstrip("-"))) is not None:  # neither: the list is newer than what runs
            out[s.name] = tuple(s.said(raw, s.at[0]) for raw in pair)
    return out


def _tell(s: Setting, value, default) -> dict:
    row = {"name": s.name, "value": value, "says": s.says}
    if value != default:
        row["default"] = default
    for key in ("unit", "usual", "risk", "show"):
        if (what := getattr(s, key)) not in ("", None):
            row[key] = what
    if s.options:
        row["options"] = list(s.options)
    if s.name.isupper():
        row["at"] = s.at[0]
    return row


def names() -> list[str]:
    """Of every setting that has a name of its own, for whoever has to pick one: "neck sideways (degrees)"."""
    units = {s.name: s.unit or ("on or off" if isinstance(s.usual, bool) else "") for s in _listed()}
    return [f"{name} ({unit})" if unit else name for name, unit in units.items()]


def all() -> list[dict]:  # noqa: A001 - settings.all() says what it is
    """Every setting with a name of its own. `find` knows the constants behind them too."""
    listed = _listed()
    values = _values(listed)
    return [_tell(s, *values[s.name]) for s in listed if s.name in values]


def _words(text: str) -> set[str]:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z]+|\d+", text.lower())} - COMMON


def _alike(a: str, b: str) -> bool:
    return a == b or min(len(a), len(b)) > 3 and (a.startswith(b[:max(4, len(b) - 3)]) and b.startswith(a[:max(4, len(a) - 3)]))


def _score(asked: set[str], *fields: tuple[float, str]) -> float:
    """How well these words fit: each counts once, where it counts most."""
    fields = [(weight, _words(text)) for weight, text in fields]
    return sum(max((weight for weight, words in fields if any(_alike(w, x) for x in words)), default=0.0) for w in asked)


def find(words: str = "", n: int = 5) -> list[dict]:
    """The settings that these words are about, best first, with what they are now. Nothing said: the ones that were
    changed."""
    if not (asked := _words(words)) and not words.strip():
        rows = [r for r in all() if "default" in r]
        return rows[:n]
    exact, listed = words.strip().lower(), _listed()
    scored = [(_score(asked, (3.0, s.name), (2.0, s.also), (1.0, s.says)), s) for s in listed]
    best = max((points for points, _ in scored), default=0.0)
    if best < 1.8 * len(asked) or exact.upper() in words.split():  # none with a name of its own fits that well: the code itself
        every = _all_constants()
        names = [c[1] for c in every]
        scored += sorted(((usually * _score(asked, (2.0, name.replace("_", " ")), (1.5, says), (0.5, module.replace(".", " ")))
                           + 9.0 * (name == exact.upper()), _constant(listed, module, name, says, several=names.count(name) > 1))
                          for module, name, says, usually in every), key=lambda x: -x[0])[:3 * n]
        best = max(points for points, _ in scored)
    out: dict[str, Setting] = {}
    for points, s in sorted(scored, key=lambda x: (x[1].name.lower() != exact, -x[0])):
        if points > 0 and points >= 0.5 * best:
            out.setdefault(s.name, s)
    out = dict(list(out.items())[:3 * n])
    values = _values(out.values())
    return [_tell(s, *values[s.name]) for s in out.values()
            if s.name in values and (s.name.lower() == exact or _simple(values[s.name][0]))][:n]


# ---- changing -------------------------------------------------------------------------------------------------------


def _wanted(s: Setting, value, was, default):
    """What somebody has said, as this setting has it. ValueError says why it can't be that."""
    said = value if isinstance(value, str) else ""
    if value is None or NO_LIMIT.match(said) and not isinstance(default, bool):
        if s.none is None:
            raise ValueError(f"{s.name} needs a value" + (f" in {s.unit}" if s.unit else ""))
        return s.none
    if AS_MADE.match(said):
        return default
    if s.options:
        pick = said.strip().lower().replace(" ", "_")
        if pick not in s.options:
            raise ValueError(f"{s.name} can be {', '.join(s.options)}")
        return pick
    number = isinstance(was, (int, float)) and not isinstance(was, bool)
    value = overlay.fit(value, float(was) if number else was)
    if number:
        value = int(value) if value == int(value) else round(value, 4)
        if s.most and not s.most[0] <= value <= s.most[1]:
            raise ValueError(f"{s.name} goes from {s.most[0]:g} to {s.most[1]:g} {s.unit}".rstrip() + ", and no further")
    return value


def _asked() -> Path:
    return run_dir() / "settings" / "asked.json"


def _allowed(s: Setting) -> float:
    """So far beyond the usual somebody has let him go, by answering his question."""
    asked = kept(_asked(), {}).get(s.name)
    if not asked or not 0 <= (since := time.monotonic() - asked["t"]) < SURE_S:
        return 0.0
    heard = [ev for ev in bus.recent("heard", n=5, max_age_s=since) if ev.age() < since - READ_S and ev.data.get("to_me", True)]
    return asked["off"] if heard else 0.0


def change(name: str, value, why: str = "", by: str = "", sure: bool = False, default: bool = False) -> dict:
    """Give it that value: a number in its unit, on or off, "no limit", "default". {"ok": True, "name", "was", "is"}, with
    `show`, a move that shows it, or {"ok": False, "ask": a question for his human}. ValueError says why it can't be.
    sure: only for a program that has just asked them itself (`teddy set --sure`). default: his code says so too from now on, and
    GitHub once its tests are through; his workshop does that, and "default" in the answer is what he can say about it. Nobody needs that
    for the value to last: it stays until somebody changes it, in every version of him."""
    s = _named(name)
    if (pair := _values([s]).get(s.name)) is None:
        raise ValueError(f"I can't see what {s.name} is now, so I leave it alone")
    was, made = pair
    new = _wanted(s, value, was, made)
    told = {"name": s.name, "was": was, "is": new} | ({"unit": s.unit} if s.unit else {})
    if new == was and not (default and new != made):
        return {"ok": True, **told, "note": "it was that already"} | ({"default": "That is how I am made already."} if default else {})
    off = s.off(new, made)
    if off > max(s.off(was, made), 0.0 if sure else _allowed(s)) and not sure:
        keep(_asked(), kept(_asked(), {}) | {s.name: {"t": time.monotonic(), "off": off if math.isfinite(off) else 1.0}})
        return {"ok": False, "ask": f"{s.risk} Do you really want {s.name} to be {spoken(new, s.unit)}?"}
    done = _carry_out(s, was, new, made, why, by)
    return {"ok": True, **told, **({"show": s.show} if s.show else {}), **done,
            **(_as_made(s, new, made, done.get("after", [])) if default else {})}


def _as_made(s: Setting, new, made, after: list[str]) -> dict:
    """It is how he is made from now on: his workshop writes it into his code."""
    if s.has:
        return {"default": "That one is not in my code: it stays like that until somebody changes it."}
    from teddypi.workshop import shop

    try:
        got = shop.default(s.name, new, made, s.unit, after, s.show)
    except ValueError as e:
        return {"default": f"It is set, but it does not get into my code: {e}."}
    with overlay.editing() as data:  # whoever takes the change back takes that back too
        next(e for e in reversed(data["log"]) if e["name"] == s.name)["build"] = got["name"]
    return {"default": got["says"]}


def spoken(value, unit: str = "") -> str:
    return (("on" if value else "off") if isinstance(value, bool) else str(value)) + (f" {unit}" if unit else "")


def _carry_out(s: Setting, was, new, default, why: str, by: str) -> dict:
    """Written down and told to every program. What only a new start brings comes as {"after": the programs that need one}."""
    paths = [] if s.has else [p.lstrip("-") for p in s.at]
    if s.has:
        try:
            s.has[1](new)
        except RuntimeError as e:  # his body or his voice says why not
            raise ValueError(str(e)) from e
    with overlay.editing() as data:
        before = {path: data["now"].get(path) for path in paths}
        for path, at in zip(paths, s.at):
            data["now"].pop(path, None)
            if new != default:
                data["now"][path] = overlay.plain(s.raw(new, at))
        data["log"] = [*data["log"][-KEEP:], {"t": round(time.time(), 1), "name": s.name, "was": was, "is": new,
                                              **({"before": before} if paths else {}), **({"why": why} if why else {}),
                                              **({"by": by} if by else {})}]
    return _spread(paths, s, was, new)


def _spread(paths: list[str], s: Setting, was, new) -> dict:
    answers = overlay.tell(changed=paths) if paths else []
    after = overlay.late(answers)
    bus.publish("setting", {"name": s.name, "was": was, "is": new, "after": after,
                            "text": f"{s.name} is {spoken(new, s.unit)} now, before it was {spoken(was)}"},
                src="settings")
    if wrong := [w for a in answers for w in a["wrong"]]:
        log.warning("%s: %s", s.name, "; ".join(wrong))
    return {"after": after} if after else {}


def undo(name: str = "", build: str = "") -> dict:
    """Takes the last change back, or the last one of this setting. The same answer as `change`. ValueError: there is
    none. build: his workshop takes out of his code what this change had written there."""
    s, entry = None, None
    if name:
        s = _named(name)
    for e in reversed(overlay.saved().get("log", [])):
        if not e.get("undone") and (s is None or e["name"] == s.name) and (not build or e.get("build") == build):
            entry = e
            break
    if entry is None:
        raise ValueError("there is nothing to take back" + (f" of {s.name}" if s else ""))
    s = s or _named(entry["name"])
    if s.has:
        s.has[1](entry["was"])
    before = entry.get("before") or {}
    if entry.get("build"):  # his code has the new one, for some seconds more: so the old one has to stand there by itself
        before = {at.lstrip("-"): overlay.plain(s.raw(entry["was"], at)) for at in s.at}
    with overlay.editing() as data:
        for path, value in before.items():
            data["now"].pop(path, None)
            if value is not None:
                data["now"][path] = value
        for e in data["log"]:
            if e["t"] == entry["t"] and e["name"] == entry["name"]:
                e["undone"] = True
    if entry.get("build") and not build:
        from teddypi.workshop import shop

        shop.undo(entry["build"])
    return {"ok": True, "name": s.name, "was": entry["is"], "is": entry["was"], **({"unit": s.unit} if s.unit else {}),
            **({"show": s.show} if s.show else {}), **_spread(list(before), s, entry["is"], entry["was"])}


# ---- how he is made --------------------------------------------------------------------------------------------------


def paths(name: str, value) -> dict[str, object]:
    """Where this setting stands in his code, and what stands there when it has that value. Nothing for one that a program of
    his keeps elsewhere."""
    s = _named(name)
    return {} if s.has else {at.lstrip("-"): overlay.plain(s.raw(value, at)) for at in s.at}


def a_copy() -> bool:
    """Does this process run from a copy of his code, where somebody is at work on it, and not from the code that he runs?"""
    return (overlay.SRC.parents[1] / ".git").is_file()


def write(name: str, value) -> dict:
    """The code that this process runs from says so from now on, and nobody else hears of it: for his workshop and the agents in
    it, in a copy of him. {"name", "was", "is", "unit", "files", "still": lines that may speak of the old one}."""
    s = _named(name)
    if s.has or not s.at:
        raise ValueError(f"{s.name} does not stand in one place in the code")
    made = overlay.now([s.at[0].lstrip("-")]).get(s.at[0].lstrip("-"))
    was = s.said(made[1], s.at[0]) if made else None
    new = _wanted(s, value, was, was)
    files = {str(overlay.write(at, to).relative_to(overlay.SRC.parents[1])) for at, to in paths(s.name, new).items()}
    return {"name": s.name, "was": was, "is": new, "unit": s.unit, "files": sorted(files), "still": _speaks_of(s, was)}


def _speaks_of(s: Setting, was, most: int = 20) -> list[str]:
    """Lines of his papers, tests and programs that may speak of the old number, the likeliest first: it stands there, and words of
    this setting near by."""
    if isinstance(was, bool) or not isinstance(was, (int, float)):
        return []
    in_code = [abs(s.raw(was, at)) for at in s.at]
    numbers = {re.escape(x) for x in (f"{was:g}", *(f"{x:g}" for x in in_code), *(f"{x:_}" for x in in_code))}
    number, out = re.compile(rf"(?<![\w.])(?:{'|'.join(numbers)})(?:\.0)?(?![\w.]*\d)"), []
    root, constants = overlay.SRC.parents[1], " ".join(at.partition(":")[2].replace("_", " ") for at in s.at)
    for path in sorted(p for kind in ("md", "py", "yaml") for p in root.rglob(f"*.{kind}")):
        where = path.relative_to(root)
        if {".git", ".venv", "archive"} & set(where.parts):
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for n, line in enumerate(lines):
            if number.search(line):
                near = _words(" ".join(lines[max(0, n - 1):n + 2]))
                points = sum(weight for words, weight in ((_words(s.name), 2), (_words(f"{s.also} {constants}") - _words(s.name), 1))
                             for w in words if any(_alike(w, x) for x in near))
                out.append((points < 2, where.parts[0] == "tests", -points, f"{where}:{n + 1}: {line.strip()[:160]}"))
    return [line for far, *_, line in sorted(out)[:most] if not far]  # which tests expect it shows when they run


def lately(n: int = 10) -> list[dict]:
    """What was changed, the last first: name, was, is, t, why, by, undone."""
    return [{k: v for k, v in e.items() if k not in ("before", "starts", "lasts")}
            for e in reversed(overlay.saved().get("log", [])[-n:])]
