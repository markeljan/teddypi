"""The process his abilities run in: reads each file of this folder, and again when it has changed. Socket
<run dir>/abilities.sock, a JSON object per line: {"op": "list"}, {"op": "do", "name", "given", "wait_s"}, {"op": "end", "name"},
{"op": "reload"}."""

from __future__ import annotations

import contextlib
import contextvars
import importlib.util
import inspect
import json
import logging
import math
import os
import signal
import socket
import sys
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path

from pydantic import TypeAdapter, ValidationError, validate_call

from teddypi import abilities
from teddypi.core import bus, overlay
from teddypi.core.client import BodyError
from teddypi.core.paths import run_dir

log = logging.getLogger("teddypi.abilities")
LOOKS_S = 1.0  # so often he looks whether a file has changed
WAITS_S = 60.0  # after he was switched on: until then the network is there, and his other programs run
MENDING_S = 900.0  # so long his workshop may be at a mistake of his
MISTAKES = (TypeError, AttributeError, NameError, LookupError, ValueError, ArithmeticError, ImportError, SyntaxError, AssertionError)
FOLDER = Path(abilities.__file__).parent


class Host:
    def __init__(self, folder: Path = FOLDER, package: str = abilities.__name__) -> None:
        self.folder, self.package = folder, package
        self.stamps: dict[str, tuple] = {}  # file -> what it looked like when it was read
        self.wrong: dict[str, str] = {}  # file -> why it can't be used
        self.can: dict[str, dict] = {}  # name -> {"says", "takes", "about", "run", "first"}
        self.runs: dict[str, list[Callable[[], None]]] = {}  # file -> what ends its watchers
        self.calls: set[abilities.Call] = set()
        self.lock = threading.RLock()
        self.mend: Callable[[str, str], None] | None = None  # what to do about a mistake in one: (file, what it said)
        self.mends: Callable[[str], bool] = lambda name: True  # ... and whether that is done for this file once more
        self.mended: dict[tuple, float] = {}  # each version of a file once, and when that began
        self.stops = bus.subscribe("stopped", on_event=lambda ev: [c.stop.set() for c in list(self.calls) if c.began < ev.mono])
        self.server: socket.socket | None = None

    # ---- the files --------------------------------------------------------------------------------------------------

    def _files(self) -> dict[str, tuple]:
        """Each ability with what its files look like now. A folder with an __init__.py is one ability."""
        out = {}
        for path in self.folder.iterdir():
            files = sorted(path.rglob("*.py")) if (path / "__init__.py").exists() else [path] if path.suffix == ".py" else []
            if files and not path.name.startswith("_"):
                out[path.stem] = tuple((str(f), st.st_mtime_ns, st.st_size) for f in files if (st := f.stat()))
        return out

    def load(self) -> dict[str, str]:
        """Read what is new or has changed, forget what is gone. Returns what can't be used, and why."""
        with self.lock:
            now = self._files()
            for name in [n for n in self.stamps if n not in now]:
                self._forget(name)
                del self.stamps[name]
                self.wrong.pop(name, None)
            for name, stamp in now.items():
                if self.stamps.get(name) != stamp:
                    self.stamps[name] = stamp
                    for file, *_ in stamp:  # Python would take a second change within the same second for the first one
                        with contextlib.suppress(OSError):  # there is none, or his card takes nothing any more
                            Path(importlib.util.cache_from_source(file)).unlink()
                    self._read(name)
            return dict(self.wrong)

    def _forget(self, name: str) -> None:
        """Also what it is at just now, and what is to be heard of it."""
        for end in self.runs.pop(name, ()):
            end()
        self.can = {k: a for k, a in self.can.items() if a["about"] != name}
        for call in list(self.calls):
            if call.file == name:
                call.stop.set()
        file, end, _ = abilities._sound
        if file == name and time.monotonic() < end:
            threading.Thread(target=self._hush, daemon=True).start()

    def at_work(self) -> list[str]:
        """The files of which something runs just now or is still to be heard. A new version would end that."""
        file, end, _ = abilities._sound
        return sorted({c.file for c in list(self.calls)} | ({file} if time.monotonic() < end else set()))

    @staticmethod
    def _hush() -> None:
        with contextlib.suppress(abilities.AbilityError):
            abilities.play([0.0] * 240)  # takes the place of the other

    def _read(self, name: str) -> None:
        module = f"{self.package}.{name}"
        before = {k: sys.modules.pop(k) for k in list(sys.modules) if k == module or k.startswith(f"{module}.")}
        abilities._new.clear()
        try:
            importlib.invalidate_caches()
            importlib.import_module(module)
            new = [(what, by, fn) for m, what, by, fn in abilities._new if m == module or m.startswith(f"{module}.")]
            moves = any("BodyClient" in Path(file).read_text() for file, *_ in self.stamps[name])  # nothing else moves him
            can = {by: self._tool(name, fn) | {"moves": moves} for what, by, fn in new if what == "ability"}
            for taken in [k for k in can if k in self.can and self.can[k]["about"] != name]:
                raise TypeError(f"{self.can[taken]['about']} has an ability called {taken} already")
        except BaseException as e:  # whatever is in there: the others go on, and what he could do before he still can
            for k in [k for k in sys.modules if k == module or k.startswith(f"{module}.")]:
                del sys.modules[k]
            sys.modules.update(before)
            self.wrong[name] = why = "".join(traceback.format_exception_only(e)).strip()
            log.error("%s can't be used: %s", name, why, exc_info=e)
            self._mistake(name, e)
            return
        self.wrong.pop(name, None)
        self._forget(name)
        self.can |= can
        self.runs[name] = [self._watch(name, what, by, fn) for what, by, fn in new if what != "ability"]
        log.info("%s: %s", name, ", ".join(can) or "watches")

    @staticmethod
    def _tool(name: str, fn: Callable) -> dict:
        takes = TypeAdapter(fn).json_schema()
        takes.pop("additionalProperties", None)
        return {"says": inspect.cleandoc(fn.__doc__), "takes": takes, "about": name, "run": validate_call(fn),
                "first": next(iter(inspect.signature(fn).parameters), None)}

    def _mistake(self, name: str, e: BaseException) -> dict:
        """Is it a mistake in what he has written, and not the world that did not play along? Then his workshop hears of it, and
        so does whoever wanted it: "The whistle refused to start. I will have a look at it.", and he was at it (2027-01-01)."""
        if not (self.mend and isinstance(e, MISTAKES)):
            return {}
        if (it := (name, self.stamps.get(name))) not in self.mended:
            self.mended[it] = time.monotonic() if self.mends(name) else -math.inf
            threading.Thread(target=self.mend, args=(name, "".join(traceback.format_exception(e))), daemon=True).start()
        return {"being_put_right": True} if time.monotonic() - self.mended[it] < MENDING_S else {}

    def _watch(self, name: str, what: str, by, fn: Callable) -> Callable[[], None]:
        def safely(*given) -> None:
            self.calls.add(call := abilities.Call(fn.__name__, name))
            before = abilities._call.set(call)
            try:
                fn(*given)
            except (abilities.AbilityError, BodyError) as e:
                log.info("%s.%s: %s", name, fn.__name__, e)
            except Exception as e:
                log.exception("%s.%s broke", name, fn.__name__)
                bus.publish("broke", {"ability": name, "why": f"{type(e).__name__}: {e}"} | self._mistake(name, e),
                            src="abilities")
            finally:
                abilities._call.reset(before)
                self.calls.discard(call)
        if what == "on":
            return bus.subscribe(*by, on_event=safely).close
        over = threading.Event()

        def again() -> None:
            while not over.is_set():
                safely()
                over.wait(by)
        threading.Thread(target=again, name=f"{name}.{fn.__name__}", daemon=True).start()
        return over.set

    # ---- doing it ---------------------------------------------------------------------------------------------------

    def do(self, name: str, given: dict | str, wait_s: float) -> dict:
        self.load()
        if not (it := self.can.get(name)):
            near = f". I can {', '.join(sorted(self.can))}" if self.can else ""
            return {"ok": False, "why": self.wrong.get(name) or f"I have not taught myself {name}{near}"}
        if isinstance(given, str):
            try:
                given = json.loads(given)
            except ValueError:
                pass
            if not isinstance(given, dict):
                given = {it["first"]: given} if it["first"] and given != "" else {}
        call, out, done, late = abilities.Call(name, it["about"]), {}, threading.Event(), False

        def run() -> None:
            abilities._call.set(call)
            t0 = time.monotonic()
            try:
                says = it["run"](**given)
                out.update({"ok": True, "says": says if isinstance(says, (str, dict, list, int, float, type(None))) else str(says)})
            except ValidationError as e:
                out.update({"ok": False, "why": "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())})
            except (abilities.AbilityError, BodyError) as e:
                out.update({"ok": False, "why": str(e)})
            except Exception as e:
                log.exception("%s broke", name)
                mine = [f for f in traceback.extract_tb(e.__traceback__) if self.folder.name in f.filename]
                where = f" ({Path(mine[-1].filename).name}, line {mine[-1].lineno})" if mine else ""
                out.update({"ok": False, "why": f"{type(e).__name__}: {e}{where}"} | self._mistake(it["about"], e))
            self.calls.discard(call)
            done.set()
            if late:
                bus.publish("did", {"ability": name, "s": round(time.monotonic() - t0, 1), **out}, src="abilities")

        self.calls.add(call)
        threading.Thread(target=contextvars.copy_context().run, args=(run,), name=name, daemon=True).start()
        if not done.wait(wait_s):
            late = True
            if not done.is_set():
                return {"ok": True, "still": True, "says": "I am still at it."}
        return out

    # ---- the socket -------------------------------------------------------------------------------------------------

    def answer(self, asked: dict) -> dict:
        match asked.get("op"):
            case "list":
                self.load()
                return {"abilities": [{"name": k, **{x: a[x] for x in ("says", "takes", "about", "moves")}}
                                      for k, a in sorted(self.can.items())],
                        "wrong": self.wrong, "at": self.at_work()}
            case "do":
                return self.do(str(asked["name"]), asked.get("given") or {}, float(asked.get("wait_s", abilities.WAIT_S)))
            case "end":
                its = [c for c in list(self.calls) if c.name == asked["name"]]
                for call in its:
                    call.stop.set()
                return {"ok": bool(its)}
            case "reload":
                return {"wrong": self.load()}
        return {"ok": False, "why": f"unknown op {asked.get('op')!r}"}

    def _client(self, line: socket.socket) -> None:
        with line, line.makefile("rw", encoding="utf-8") as f:
            try:
                for asked in f:
                    try:
                        got = self.answer(json.loads(asked))
                    except Exception as e:
                        log.exception("%s", asked[:200])
                        got = {"ok": False, "why": f"{type(e).__name__}: {e}"}
                    f.write(json.dumps(got, default=str) + "\n")
                    f.flush()
            except OSError:
                pass  # whoever asked has gone

    def serve(self) -> None:
        path = run_dir() / "abilities.sock"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(path))
        os.chmod(path, 0o660)
        self.server.listen(16)
        while True:
            try:
                line, _ = self.server.accept()
            except OSError:
                return  # end()
            threading.Thread(target=self._client, args=(line,), daemon=True).start()

    def end(self) -> None:
        self.stops.close()
        with contextlib.suppress(OSError, AttributeError):
            self.server.shutdown(socket.SHUT_RDWR)
            self.server.close()

    def look(self) -> None:
        while True:
            time.sleep(LOOKS_S)
            try:
                self.load()
            except Exception:
                log.exception("could not look at %s", self.folder)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    from teddypi.workshop import shop

    host = Host()
    host.mend, host.mends = shop.mend, shop.mends
    host.load()
    threading.Thread(target=host.look, name="files", daemon=True).start()
    overlay.follow("abilities")
    threading.Thread(target=go_on, name="workshop", daemon=True).start()
    host.serve()


def go_on() -> None:
    """Once after he was switched on: what his workshop was at when he was switched off. And then, every minute: his newest version
    where he may get it by himself, and what waits in his workshop until one of his coding agents can work again."""
    from teddypi.core import version
    from teddypi.workshop import shop

    done = run_dir() / "workshop" / "went-on"  # gone with the power
    first = not done.exists()
    done.parent.mkdir(parents=True, exist_ok=True)
    while True:
        time.sleep(WAITS_S)
        try:
            if first:
                done.touch()
                shop.catch_up()
            elif not version.by_himself():
                shop.go_on()
        except Exception:
            log.exception("the workshop could not go on")
        first = False


if __name__ == "__main__":
    main()
