"""A constant of his code with another value, in every program of his, while they run and after they start anew.

core/settings.py decides what is changed; this is how it gets there. `settings.json` in the user dir says
{"now": {"motion.neck:RANGE.pan.1": 35}}: a module, one of its constants, and the way into it. The code stays as it
is, and an update of it does not undo what somebody has set. A program has the new value

- from its start: a module that something is changed in is read as if the change stood in its source, right behind the
  constant (`_Loader`). What the code makes of that number while it starts is right too;
- while it runs: `follow("voice")` at its start, and from then on it is told (`tell`). The constant is set where it stands
  and in every module that has taken it over. Where the code has made something of it already (a default, what `__init__`
  keeps), the program answers that only a new start will do, or calls what has asked for it with `when_changed`.

A value that keeps a program from starting is taken back by itself after two tries (`_give_up`): he can always be told to
do it differently.
"""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import fcntl
import functools
import importlib.machinery
import importlib.util
import json
import logging
import math
import os
import re
import select
import socket
import sys
import threading
import time
import types
import weakref
from collections.abc import Callable, Iterator
from pathlib import Path

from teddypi.core.files import keep, kept
from teddypi.core.paths import run_dir, user_dir

log = logging.getLogger("teddypi.settings")
SRC = Path(__file__).resolve().parents[1]
ANSWER_S = 0.7  # so long a program has to answer
LASTS_S = 10.0  # a program that has run for so long with a new value can live with it
TRIES = 2  # starts that broke off before that, and it goes
ME = __name__
PACKAGE = ME.partition(".")[0]

_own: dict[tuple[str, str], object] = {}  # what the code itself says, for the constants that are changed here
_hooks: dict[tuple[str, str], list[Callable[[], Callable[[], None] | None]]] = {}


# ---- the file -------------------------------------------------------------------------------------------------------


def file() -> Path:
    return user_dir() / "settings.json"


@functools.lru_cache(maxsize=4)
def _read(path: Path, stamp: tuple) -> dict:
    return kept(path, {})


def saved() -> dict:
    """{"now": {where: value}, "log": [...]}, as it is this moment."""
    path = file()
    try:
        st = os.stat(path)
    except OSError:
        return {}
    return _read(path, (st.st_mtime_ns, st.st_size, st.st_ino))


@contextlib.contextmanager
def editing() -> Iterator[dict]:
    """The same to change it; it is written at the end. One at a time, whoever does it."""
    folder = run_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "settings.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(json.dumps(saved()))
        data.setdefault("now", {}), data.setdefault("log", [])
        yield data
        keep(file(), data)


def where(path: str) -> tuple[str, str, tuple[str, ...]]:
    """"motion.neck:RANGE.pan.1" -> ("teddypi.motion.neck", "RANGE", ("pan", "1"))"""
    module, _, rest = path.partition(":")
    name, *keys = rest.split(".")
    return f"{PACKAGE}.{short(module)}", name, tuple(keys)


def short(module: str) -> str:
    """How a module is called in here: without the package in front."""
    return module.removeprefix(f"{PACKAGE}.")


def _changes(module: str, name: str) -> list[tuple[tuple[str, ...], object]]:
    found = [(where(path), value) for path, value in saved().get("now", {}).items()]
    return [(keys, value) for (m, n, keys), value in found if (m, n) == (module, name)]


# ---- values ---------------------------------------------------------------------------------------------------------


def plain(value):
    """What of it can stand in a file, or in an answer."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, re.Pattern):
        return value.pattern
    if isinstance(value, range):
        return [value.start, value.stop]
    if isinstance(value, (tuple, list)):
        return [plain(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(map(plain, value), key=str)
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    return str(value)


def fit(value, like, name: str = ""):
    """The value in the form that the code has there. ValueError with a sentence when it does not fit."""
    if isinstance(like, bool):
        word = str(value).strip().lower()
        if word in ("on", "yes", "true", "1", "always"):
            return True
        if word in ("off", "no", "false", "0", "never"):
            return False
        raise ValueError(f"that is on or off, and not {value!r}")
    if isinstance(like, (int, float)):
        if isinstance(value, str):
            if not (found := re.search(r"-?\d+(?:\.\d+)?", value.replace(",", ""))):
                raise ValueError(f"that is a number, and not {value!r}")
            value = found[0]
        value = float(value)
        if value.is_integer() and isinstance(like, int):
            return int(value)
        if isinstance(like, int) and not re.search(r"_(M?S|DEG|DPS|C|M?V|C?M|MM|DB|PCT|HZ|MIN|KG|G)$", name):
            return round(value)  # it counts something
        return value
    if isinstance(like, str):
        return str(value)
    if isinstance(like, Path):
        return Path(value)
    if isinstance(like, re.Pattern):
        try:
            return re.compile(str(value), like.flags)
        except re.error as e:
            raise ValueError(f"that is no pattern: {e}") from None
    if isinstance(value, str):
        with contextlib.suppress(ValueError):
            value = json.loads(value)
    if like is None:
        return value
    if isinstance(like, range) and isinstance(value, (list, tuple)) and len(value) == 2:
        return range(*map(int, value))
    if isinstance(like, dict) and isinstance(value, dict):
        return type(like)(value)
    if isinstance(like, (tuple, list, set, frozenset)) and isinstance(value, (list, tuple)):
        first = next(iter(like), None)
        return type(like)(v if first is None or isinstance(v, (list, dict)) else fit(v, first, name) for v in value)
    raise ValueError(f"that is made like {plain(like)!r}" if isinstance(like, (tuple, list, set, frozenset, dict, range)) else
                     "that is no number and no word but a piece of code: it is changed there")


def inside(value, keys: tuple[str, ...]):
    """What is there on that way into it. KeyError when there is nothing."""
    for key in keys:
        if isinstance(value, dict):
            value = value[next((k for k in value if str(k) == key), key)]
        elif dataclasses.is_dataclass(value) and hasattr(value, key):
            value = getattr(value, key)
        elif isinstance(value, (tuple, list)) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            raise KeyError(key)
    return value


def _put(own, keys: tuple[str, ...], value, name: str = ""):
    """The same with that value there."""
    if not keys:
        return fit(value, own, name)
    key, rest = keys[0], keys[1:]
    new = _put(inside(own, (key,)), rest, value, name)
    if isinstance(own, dict):
        return own | {next(k for k in own if str(k) == key): new}
    if dataclasses.is_dataclass(own):
        return dataclasses.replace(own, **{key: new})
    return type(own)([*own[:int(key)], new, *own[int(key) + 1:]])


def changed(module: str, name: str, own):
    """What the code says there, with everything that somebody has changed in it. What does not fit any more (a newer
    version has made something else of it) counts for nothing."""
    _own[module, name] = own
    for keys, value in _changes(module, name):
        try:
            own = _put(own, keys, value, name)
        except (KeyError, TypeError, ValueError) as e:
            log.warning("%s:%s %s is not %r any more, it stays as the code has it: %r", module, name, ".".join(keys), value, e)
    return own


# ---- from the start -------------------------------------------------------------------------------------------------


def _names(node: ast.stmt) -> list[str]:
    """What this line of a module gives a value to."""
    goals = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
    return [n.id for goal in goals for n in ast.walk(goal) if isinstance(n, ast.Name)]


class _Loader(importlib.machinery.SourceFileLoader):
    def get_code(self, fullname: str):
        """Behind each constant that is changed: `X = changed(module, "X", X)`. Not kept as bytecode."""
        tree, body = ast.parse(self.get_data(self.path), self.path), []
        want = {n for m, n, _ in map(where, saved().get("now", {})) if m == fullname}
        for node in tree.body:
            body.append(node)
            for name in want.intersection(_names(node)):
                call = f"{name} = __import__({ME!r}, fromlist=['_']).changed({fullname!r}, {name!r}, {name})"
                new = ast.parse(call).body[0]
                for part in ast.walk(new):
                    if hasattr(part, "lineno"):
                        part.lineno = part.end_lineno = node.end_lineno
                body.append(new)
        tree.body = body
        return compile(tree, self.path, "exec", dont_inherit=True)


class _Finder:
    @staticmethod
    def find_spec(fullname: str, path=None, target=None):
        if not fullname.startswith(f"{PACKAGE}.") or not (now := saved().get("now")):
            return None
        if fullname not in {where(p)[0] for p in now}:
            return None
        _give_up(fullname)
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is not None and type(spec.loader) is importlib.machinery.SourceFileLoader:
            spec.loader = _Loader(spec.loader.name, spec.loader.path)
        return spec


def install() -> None:
    """teddypi/__init__.py does this, before anything else of him is read."""
    if _Finder not in sys.meta_path:
        sys.meta_path.insert(0, _Finder)


def _unit() -> str:
    """The service that this process is. Nothing for what one of them has started: a shell, a coding agent."""
    if os.environ.get("SYSTEMD_EXEC_PID") == str(os.getpid()):
        with contextlib.suppress(OSError):
            if found := re.search(r"/(teddypi-[\w-]+)\.service", Path("/proc/self/cgroup").read_text()):
                return found[1]
    return ""


def _give_up(module: str) -> None:
    """This module is read with something changed. When that was the last thing changed and this service has broken off with
    it TRIES times, it goes."""
    last = next(iter(saved().get("log", [])[-1:]), {})
    if last.get("lasts") or module not in {where(path)[0] for path in last.get("before") or ()} or not (unit := _unit()):
        return
    with editing() as data:
        last = data["log"][-1]
        tries = last.setdefault("starts", {})
        tries[unit] = tries.get(unit, 0) + 1
        if tries[unit] <= TRIES:
            return
        for path, before in last["before"].items():
            data["now"].pop(path, None)
            if before is not None:
                data["now"][path] = before
        last |= {"undone": True, "lasts": True}
    log.error("%s did not start with %s = %r, so I took that back", unit, last.get("name"), last.get("is"))
    from teddypi.core import bus

    bus.publish("warn", {"text": f"With my new setting for {last.get('name')} a part of me did not start. I have put it back "
                                 f"to {last.get('was')}.", "kind": "setting"}, src="settings")


def _lasts() -> None:
    """This program has run for a while with everything that is changed in it."""
    if any(not e.get("lasts") for e in saved().get("log", [])[-1:]):
        with editing() as data:
            last = data["log"][-1]
            if all(_here(where(path)[0]) for path in last.get("before") or ()):
                last["lasts"] = True


# ---- while he runs --------------------------------------------------------------------------------------------------


@functools.lru_cache(maxsize=64)
def _tree(path: str, stamp: int) -> ast.Module:
    return ast.parse(Path(path).read_text(), path)


def _here(module: str):
    """The module in this process, also when it was started as `python -m`."""
    main = sys.modules.get("__main__")
    return main if getattr(getattr(main, "__spec__", None), "name", "") == module else sys.modules.get(module)


@functools.lru_cache(maxsize=512)
def _text(path: str, stamp: int) -> str:
    return Path(path).read_text(encoding="utf-8")


_TAKES = re.compile(r"^from[ \t]+(\.*[\w.]*)[ \t]+import[ \t]+(\([^)]*\)|[^\n]*)", re.M)


def _takes(m, module: str, name: str) -> list[str]:
    """Under which names a module has taken this constant over while it was read. Only looks at its text: this happens in
    the program that keeps him on his feet, and reading Python as Python would hold it up for too long."""
    try:
        text = _text(m.__file__, os.stat(m.__file__).st_mtime_ns)
    except OSError:
        return []
    if name not in text:
        return []
    out = []
    for source, names in _TAKES.findall(text):
        if source.startswith("."):
            source = importlib.util.resolve_name(source, m.__package__ or PACKAGE)
        if source == module:
            for part in re.sub(r"#.*", "", names).strip("()").split(","):
                its, _, other = part.partition(" as ")
                if its.strip() == name:
                    out.append((other or its).strip())
    return out


class _Starts(ast.NodeVisitor):
    """Whether a module makes something of a constant while it is read, or its objects do while they are made."""

    def __init__(self, name: str) -> None:
        self.name, self.found, self.own = name, False, False

    def visit_FunctionDef(self, node) -> None:
        for part in [*node.args.defaults, *filter(None, node.args.kw_defaults), *node.decorator_list]:
            self.visit(part)
        if node.name in ("__init__", "__post_init__"):
            for part in node.body:
                self.visit(part)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node) -> None:
        for part in [*node.args.defaults, *filter(None, node.args.kw_defaults)]:
            self.visit(part)

    def visit_Name(self, node) -> None:
        self.found |= node.id == self.name and isinstance(node.ctx, ast.Load)


@functools.lru_cache(maxsize=4096)
def _made_at_start(path: str, stamp: int, name: str) -> bool:
    look = _Starts(name)
    look.visit(_tree(path, stamp))
    return look.found


def made_at_start(module: str, name: str) -> bool:
    try:
        path = path_of(module)
        return _made_at_start(str(path), os.stat(path).st_mtime_ns, name)
    except (OSError, SyntaxError):
        return False


def when_changed(path: str, do: Callable[[], None]) -> None:
    """Somebody has made something of this constant when he started, and makes it anew when it changes: `do()`. A method
    is forgotten with its object."""
    module, name, _ = where(path)
    _hooks.setdefault((module, name), []).append(weakref.WeakMethod(do) if hasattr(do, "__self__") else lambda: do)


def changed_at(path: str) -> float:
    """When somebody has last given this constant a value that still holds. 0: it is as the code has it."""
    module, name, _ = where(path)
    if not _changes(module, name):
        return 0.0
    return next((e["t"] for e in reversed(saved().get("log", [])) if not e.get("undone")
                 and any(where(p)[:2] == (module, name) for p in e.get("before") or ())), 1.0)


def _loaded() -> list[tuple[str, object]]:
    names = {getattr(getattr(m, "__spec__", None), "name", n) or n for n, m in list(sys.modules.items())}
    return [(n, m) for n in names if n.startswith(f"{PACKAGE}.") and getattr(m := _here(n), "__file__", None)]


def refresh(module: str, name: str) -> list[list[str]] | None:
    """This process gets the value that holds now. Returns where it stands here, [module, name] each, and None when somebody
    has made something of it anew (`when_changed`) or nobody has it."""
    if (home := _here(module)) is None:
        return None  # when it is read, it is read like that
    if not hasattr(home, name):
        raise KeyError(f"{module} has no {name}")
    new, places = changed(module, name, _own.get((module, name), getattr(home, name))), [[module, name]]
    setattr(home, name, new)
    for other, m in _loaded():
        if other != module:
            for its in _takes(m, module, name):
                setattr(m, its, new)
                places.append([other, its])
    doing = [do for ref in _hooks.get((module, name), ()) if (do := ref())]
    for do in doing:
        do()
    return None if doing else places


def _answer(asked: dict, part: str) -> dict:
    places, wrong, values = [], [], {}
    for path, value in asked.get("made", {}).items():
        module, name, keys = where(path)
        if hasattr(home := _here(module), name):
            _own[module, name] = _put(_own.get((module, name), getattr(home, name)), keys, value, name)
            refresh(module, name)
    for path in asked.get("changed", ()):
        try:
            places += refresh(*where(path)[:2]) or []
        except Exception as e:
            log.exception("%s has not changed", path)
            wrong.append(f"{path}: {e}")
    for path in asked.get("values", ()):
        module, name, keys = where(path)
        with contextlib.suppress(KeyError, AttributeError):
            here = getattr(_here(module), name)
            values[path] = [plain(inside(here, keys)), plain(inside(_own.get((module, name), here), keys))]
    return {"part": part, "pid": os.getpid(), "places": places, "wrong": wrong, "values": values,
            "uses": [m for m in asked.get("uses", ()) if _here(f"{PACKAGE}.{short(m)}")]}


def _listen(server: socket.socket, part: str) -> None:
    while True:
        try:
            line, _ = server.accept()
        except OSError:
            return
        with line, contextlib.suppress(OSError, ValueError):
            line.settimeout(1.0)
            with line.makefile("rw", encoding="utf-8") as f:
                f.write(json.dumps(_answer(json.loads(f.readline()), part)) + "\n")


def _missed() -> None:
    """What has changed while this program was starting: after it had read that module, and before it could hear of it."""
    for module, name in {where(path)[:2] for path in saved().get("now", {})} | {*_own}:
        if hasattr(home := _here(module), name):
            has = getattr(home, name)
            if plain(changed(module, name, _own.get((module, name), has))) != plain(has):
                refresh(module, name)


def follow(part: str) -> None:
    """A program of his that goes on for long calls this once at its start: every change reaches it from now on."""
    path = run_dir() / "settings" / f"{part}.sock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(16)
    _missed()
    threading.Thread(target=_listen, args=(server, part), name="settings", daemon=True).start()
    timer = threading.Timer(LASTS_S, _lasts)
    timer.daemon = True
    timer.start()


def tell(changed: list[str] = (), values: list[str] = (), uses: list[str] = (), made: dict[str, object] | None = None) -> list[dict]:
    """Every program that follows hears what has changed, and says what these values are there and which of these modules it
    has read. made: what the code itself says there since a moment ago, which they have read as it was before. All at the same
    time, a few milliseconds; one that does not answer in time is left out."""
    lines = []
    for path in (run_dir() / "settings").glob("*.sock"):
        line = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        line.settimeout(ANSWER_S)
        try:
            line.connect(str(path))
            line.sendall((json.dumps({"changed": list(changed), "values": list(values), "uses": list(uses), "made": made or {}})
                          + "\n").encode())
            lines.append(line)
        except ConnectionRefusedError:  # its process is gone
            line.close()
            path.unlink(missing_ok=True)
        except OSError:
            line.close()
    out, until, open_ = [], time.monotonic() + ANSWER_S, list(lines)
    while open_ and (ready := select.select(open_, [], [], max(0.0, until - time.monotonic()))[0]):
        for line in ready:
            open_.remove(line)
            with contextlib.suppress(OSError, ValueError), line.makefile("r", encoding="utf-8") as f:
                out.append(json.loads(f.readline()))
        if values and not changed and all(any(path in a["values"] for a in out) for path in values):
            break  # somebody knows each of them, and a dreamer at the end of the line may take his time
    for line in lines:
        line.close()
    return out


def late(answers: list[dict]) -> list[str]:
    """Those programs in which something was made of it already, so that only a new start brings the new value."""
    return sorted({a["part"] for a in answers if any(made_at_start(*place) for place in a["places"])})


# ---- without any program of his -------------------------------------------------------------------------------------


class _Rest(dict):
    """The other names in the expression that a constant is made of: constants of the same module, or what Python has."""

    def __init__(self, module: str, **own) -> None:
        super().__init__({"__file__": str(path_of(module)), "os": os, "re": re, "Path": Path, "math": math, "time": time} | own)
        self.module = module

    def __missing__(self, name: str):
        try:
            return in_code(self.module, name)
        except NameError:
            raise KeyError(name) from None  # then Python looks among its own


def _stands(tree: ast.Module, name: str) -> tuple[ast.expr, int | None]:
    """The expression that this constant is made of, and which part of it when it makes several at once."""
    for node in tree.body:
        if name in _names(node) and getattr(node, "value", None) is not None:
            goal = node.targets[0] if isinstance(node, ast.Assign) else node.target
            several = isinstance(goal, (ast.Tuple, ast.List))
            return node.value, [getattr(e, "id", None) for e in goal.elts].index(name) if several else None
    raise NameError(name)


def _value(tree: ast.Module, module: str, name: str, **own):
    node, part = _stands(tree, name)
    rest = _Rest(module, **own)
    value = eval(compile(ast.Expression(node), str(path_of(module)), "eval"), rest, rest)  # noqa: S307 - his own code
    return value if part is None else value[part]


@functools.lru_cache(maxsize=4096)
def _in_code(module: str, name: str, stamp: int):
    return _value(_tree(str(path_of(module)), stamp), module, name)


def path_of(module: str) -> Path:
    path = SRC.joinpath(*module.split(".")[1:])
    return path / "__init__.py" if path.is_dir() else path.with_suffix(".py")


def in_code(module: str, name: str):
    """What the source says, without reading the whole module: some are big, and some begin to do something."""
    try:
        return _in_code(module, name, os.stat(path_of(module)).st_mtime_ns)
    except OSError:
        raise NameError(f"{module}:{name}") from None


def now(paths: list[str]) -> dict[str, tuple]:
    """{path: (what it is now, what the code itself says)}. Whoever runs with it is asked first, then the source."""
    out: dict[str, tuple] = {}
    for got in tell(values=paths) if paths else ():
        for path, pair in got["values"].items():
            out.setdefault(path, tuple(pair))
    for path in paths:
        if path not in out:
            module, name, keys = where(path)
            with contextlib.suppress(Exception):  # it is made of something else that only a running program knows
                own = in_code(module, name)
                new = own
                for k, value in _changes(module, name):
                    new = _put(new, k, value, name)
                out[path] = plain(inside(new, keys)), plain(inside(own, keys))
    return out


# ---- in the code itself ---------------------------------------------------------------------------------------------


def write(path: str, value) -> Path:
    """From now on the code itself says this: only the value in its line is written anew. The file, one of those that this
    process runs from, so it is for a copy of him (teddypi/workshop). ValueError where it does not simply stand there."""
    module, name, keys = where(path)
    file, nobody = path_of(module), types.SimpleNamespace(environ={}, getenv=lambda _, default=None: default, path=os.path)
    try:
        text = file.read_text(encoding="utf-8")
        whole = _put(_value(ast.parse(text), module, name, os=nobody), keys, value, name)
        for new in _written(text, name, keys, whole):
            with contextlib.suppress(Exception):  # one of several ways to write it, and not the right one
                if plain(_value(ast.parse(new), module, name, os=nobody)) == plain(whole):
                    file.write_text(new, encoding="utf-8")
                    return file
    except Exception as e:  # it is made of something that only a running program knows
        log.info("%s can't be written: %r", path, e)
    raise ValueError(f"{name} in {file.relative_to(SRC.parents[1])} is made of something else, and not just written there")


def _written(text: str, name: str, keys: tuple[str, ...], whole) -> Iterator[str]:
    """The ways to write it: the number where it stands, in a table beside what this one takes from elsewhere
    (`SURE | {"pan": ...}`), or as what holds when the environment says nothing (`os.environ.get(..., "1")`)."""
    node, part = _stands(ast.parse(text), name)
    keys, at = (*(() if part is None else (str(part),)), *keys), 0
    whole = whole if part is None else {str(part): whole}
    while at < len(keys):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr) and _step(node.right, keys[at]) is not None:
            node = node.right
        if (inner := _step(node, keys[at])) is None:
            break
        node, at = inner, at + 1
    value = inside(whole, keys[:at])
    if at < len(keys):
        if isinstance(value, dict) and at >= (part is not None):
            key = next(k for k in value if str(k) == keys[at])
            row, last = f"{_literal(key)}: {_literal(value[key])}", getattr(node, "right", None)
            beside = isinstance(last, ast.Dict) and last.keys  # SURE | {"pan": ...} already: into the same table
            has = ast.get_source_segment(text, last if beside else node)
            yield _instead(text, last if beside else node, f"{has[:-1].rstrip(', ')}, {row}}}" if beside else f"{has} | {{{row}}}")
        return
    asks = [n for n in ast.walk(node) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("get", "getenv")
            and "env" in ast.unparse(n.func)]
    for call in asks:
        for said in ("1", "0") if isinstance(value, bool) else (f"{value:g}" if isinstance(value, float) else str(value),):
            new = f"{ast.unparse(call.func)}({_literal(call.args[0].value)}, {_literal(said)})"
            yield _instead(text, call, new)
    if not asks:
        yield _instead(text, node, _literal(value))


def _step(node: ast.expr, key: str) -> ast.expr | None:
    """Where that part of it is written."""
    if isinstance(node, ast.Dict):
        return next((v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and str(k.value) == key), None)
    if isinstance(node, (ast.Tuple, ast.List)) and key.isdigit() and int(key) < len(node.elts):
        return node.elts[int(key)]
    return next((k.value for k in node.keywords if k.arg == key), None) if isinstance(node, ast.Call) else None


def _instead(text: str, node: ast.expr, new: str) -> str:
    """Python counts the columns in bytes."""
    lines = text.encode().splitlines(keepends=True)
    begin, end = (sum(map(len, lines[:line - 1])) + column for line, column in (
        (node.lineno, node.col_offset), (node.end_lineno, node.end_col_offset)))
    whole = b"".join(lines)
    return (whole[:begin] + new.encode() + whole[end:]).decode()


def _literal(value) -> str:
    """As his code writes it: 10_900 and "double quotes"."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool) or value is None or isinstance(value, float):
        return repr(value)
    if isinstance(value, int):
        return f"{value:_}" if abs(value) >= 10_000 else str(value)
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_literal(k)}: {_literal(v)}" for k, v in value.items()) + "}"
    if isinstance(value, (tuple, list)):
        body = ", ".join(map(_literal, value))
        return f"[{body}]" if isinstance(value, list) else f"({body}{',' * (len(value) == 1)})"
    raise ValueError(f"nobody writes {type(value).__name__} like that")
