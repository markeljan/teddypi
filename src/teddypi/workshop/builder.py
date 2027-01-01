"""The work on one build, in a process of its own: `python -m teddypi.workshop run NAME` (shop.py starts it).

    a copy of his code, on a branch  ->  a coding agent builds it there (mind/agents.py: Codex, Claude Code ...)
    ->  a quick look: does all of it start, is every name there (slips.py)? And does what protects him still work?
    ->  into his running code; the programs that use it start anew when nobody needs them; do they stay up?
    ->  he says that it is there, and whoever wanted it can try it
    ->  what nobody waits for: the tests that are about it, and a second turn of the agent for those that fail now, for the papers,
        and for its own mistakes where he has taught himself something big
    ->  ten minutes after it is live to GitHub's main, if nobody has taken it back

Only the tests with the mark "first" come before that: he stops, stays stopped, lets go when he is hot or falls. They take some
seconds, and only where they are about it. For what moves his joints, protects him or hears a stop he asks before it goes to work.
What is wrong goes back to the agent, and when that has not helped, once to the best one there is. What breaks him he takes back
by himself. The new default of a setting needs no agent: it is at work already, and he writes it into his code (`_as_default`).
"""

from __future__ import annotations

import ast
import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import yaml

from teddypi.core import bus, settings, version
from teddypi.core.files import keep as write
from teddypi.core.files import kept
from teddypi.mind import agents, models, myself
from teddypi.workshop import parts, shop, slips
from teddypi.workshop.parts import NotNow, run

log = logging.getLogger("teddypi.workshop")
AT_ONCE = 2  # he builds so many things at the same time; the next one waits
TRIES = 3
BUILD_S, BEHIND_S = 7200, 1800  # the longest that he works on one thing, and on what nobody waits for
LOOK_S, TESTS_S = 90, 600  # what a check may take: what comes before somebody can try it, and its tests while they do
TESTS_AT_ONCE = 4  # most of them wait for his body in real time
MOST_TESTS = 8  # files, beside those that use a changed module the most
BIG = 150  # new lines in what he has taught himself: then the agent looks once more for its own mistakes. His metronome had 46, each
# of the three rounds on his maps of the rooms more than 300, and every one of these left something that the first to use it would meet
LISTED = "src/teddypi/config/settings.yaml"
WELL_S, SURE_S = 30, 90  # every part of him works so soon after all of them have been started anew; at the latest
NEEDS = {"body": "teddyd", "voice": "voice"}  # without one of these he can neither come back nor be told to
KEEP_S = 600  # so long after it is live it goes to GitHub's main: until then somebody has said "no, not like that"
AS_HIM = ("-c", "user.name=Teddy", "-c", "user.email=teddy@robot.invalid")
SIGNS = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")  # the same for the Git of an agent
         for what, value in (("NAME", "Teddy"), ("EMAIL", "teddy@robot.invalid"))}
# What moves his joints, protects them and hears a stop. It is his human's to say whether something new goes in there
CAREFUL = {"src/teddypi/teddyd/": ("tests/test_teddyd.py", "tests/test_motion_runtime.py", "tests/test_emulator.py",
                                   "tests/test_neck.py", "tests/test_camera_head.py"),
           "src/teddypi/hal/": ("tests/test_proto.py", "tests/test_emulator.py"),
           "src/teddypi/companion/attention.py": ("tests/test_companion.py",),
           "src/teddypi/companion/engine.py": ("tests/test_companion.py",)}
HEARS_STOP = ("src/teddypi/teddyd/", "src/teddypi/companion/", "src/teddypi/voice/service.py")
STOPS = re.compile(r"^[+-](?![+-]).*(?:\bstop|latch|\bshout)", re.I | re.M)
FIRST = "pytest.mark.first"  # on a test: it has to pass before somebody may try what it is about
FAILS = re.compile(r"^(?:\[gw\d+\] \[ *\d+%\] )?(?:FAILED|ERROR) (tests/.+?)(?: - .*)?$", re.M)  # pytest, at once and at the end
LOCKED, LOCKED_TRIES = re.compile(r"Unable to create '([^']+\.lock)': File exists"), 40
UP = getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)  # it runs since he was switched on
TOO_BIG = 20_000_000  # bytes: GitHub takes no file above 100 MB, and he downloads a model when he first needs it
KEYS = re.compile(r"\b(?:sk-[\w-]{20,}|sk_[0-9a-f]{40,}|gh[pousr]_\w{30,}|github_pat_\w{30,}|AIza[\w-]{30,}|xox[abp]-[\w-]{20,}|"
                  r"AKIA[0-9A-Z]{16})\b|-----BEGIN [A-Z ]*PRIVATE KEY-----")
SHUT_OUT = re.compile(r"denied|authenti|\b40[13]\b|could not read|repository not found", re.I)  # GitHub, to one it does not know
SMALL = 0.3  # so likely it has to be that something is small: the quick agents get that, because somebody waits. Of 58 wishes that
# were tried on him on December 29, 2026 no big one was above 0.23, and all but one of the small ones were above 0.3
WISH = ('Somebody says to a small humanoid robot who writes his own programs: "{}" There is a setting for every limit and habit of his '
        "already, and he has sounds, speech, moves, timers, a memory, and a camera that finds people and things.")
SIZES = {"small": "one thing that he says, plays, shows, counts or does when asked or when something happens, or one word, number, habit "
                  "or mistake that is to be otherwise",
         "big": "several parts that have to work together, or something for which he has to see, measure, map, learn, find his way or "
                "remember places and people"}
AGAIN = """Look for your own mistakes in it, as if somebody else had made it. What you have tried was the way you had in mind, and they
  will come another way. Do each of these for real, and hold every answer against what you know to be true (a drawn room says what
  stands where):
  - each sentence of your `says`, and all that the docstrings promise, as the very first word while `folder()` is empty; then in another
    order, twice in a row, and in the words of somebody who has not read them;
  - with nothing there: nothing to see, nobody near, a model or a network that does not answer, a "stop" in the middle of it;
  - later: he was switched off and on, was carried and set down elsewhere, and what he knew has been moved, has another name or is gone;
  - is it an answer to what was asked, and of use to somebody who only hears it? Does he say so before something that takes long?
  Put right what is wrong there, and add nothing new."""
LOOK = """
import importlib, json, sys, traceback
from pathlib import Path

modules, abilities, moves = json.loads(sys.argv[1])
wrong = []
for name in modules:
    try:
        importlib.import_module(name)
    except BaseException:
        wrong.append(f"{name} does not start:\\n{traceback.format_exc()[-1500:]}")
if abilities:
    from teddypi.abilities.__main__ import Host
    wrong += [f"src/teddypi/abilities/{k} can't be used: {v}" for k, v in Host().load().items()]
if moves:
    from teddypi.lab.moves import file_digest, read_file
    for path in sorted(Path("data/moves").glob("*.json")):
        try:
            right = read_file(path)["verified"]["digest"] == file_digest(path)
        except Exception as e:
            right = False
        if not right:
            wrong.append(f"{path} has not been checked as it is now, and he would not do it: teddypi-lab check --write {path}")
print("LOOK " + json.dumps(wrong))
"""


class Stopped(Exception):
    """Somebody has said that he shall leave it."""


class Failed(Exception):
    """It can't be done, in a sentence he can say."""


def git(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    """What it says; "" when it fails and nobody minds. It waits while another Git is at work in there, and takes away the lock
    of one that was switched off in the middle of it."""
    for left in range(LOCKED_TRIES, -1, -1):
        try:
            return run("git", *AS_HIM, *args, cwd=cwd or parts.REPO)
        except RuntimeError as e:
            if left and (m := LOCKED.search(str(e))):
                with contextlib.suppress(OSError):
                    if (lock := Path(m[1])).stat().st_mtime < time.time() - time.clock_gettime(UP):  # from before he was switched on
                        lock.unlink()
                        continue
                time.sleep(0.25)
            elif check:
                raise
            else:
                return ""
    return ""


def answer(text: str) -> dict:
    """The last JSON object in what the agent said at the end. Without one, its words."""
    for start in [m.start() for m in re.finditer(r"\{", text)]:
        with contextlib.suppress(ValueError):
            got, end = json.JSONDecoder().raw_decode(text[start:])
            if isinstance(got, dict) and {"ok", "says", "title"} & set(got):
                return got
    return {"ok": True, "says": " ".join(text.split())[:300]}


def tests_about(tree: Path, files: list[str], names: set[str] = frozenset()) -> list[str]:
    """The tests that are about these files, those that say the most about them first: the changed ones, those that speak of
    what is different in them (`new_names`), and of each module those that use it the most. Of what was changed until December 2026
    they are four in five of the tests that had to be changed with it, in six or seven files."""
    out = [f for f in files if re.fullmatch(r"tests/test_\w+\.py", f) and (tree / f).exists()]
    texts = {f"tests/{t.name}": t.read_text(errors="replace") for t in (tree / "tests").glob("test_*.py")}
    words, uses = {t: Counter(re.findall(r"\w+", text)) for t, text in texts.items()}, {}
    for f in files:
        if not (module := parts.module_of(f)):
            continue
        package, _, name = f"{parts.overlay.PACKAGE}.{module}".rpartition(".")
        takes = re.compile(rf"\b{re.escape(package)}\.{name}\b|from {re.escape(package)} import (?:\([^)]*|[^\n]*)\b{name}\b(?: as (\w+))?")
        uses[module] = {t: words[t][name] + words[t][it[1]] for t, text in texts.items() if name in words[t] and (it := takes.search(text))}
    about, points = {t for tests in uses.values() for t in tests}, Counter()
    for name in names:  # a name that many tests know says little about each of them
        has = [t for t, text in texts.items() if (name in text if " " in name else name in words[t])]
        for t in has:
            points[t] += (1 if t in about or " " in name else 0.3) / len(has)
    out += [t for t, p in points.most_common(MOST_TESTS) if p >= 0.1]
    for tests in uses.values():
        out += sorted(tests, key=lambda t: (-tests[t], t))[:2]
    for where, tests in CAREFUL.items():
        if any(f.startswith(where) for f in files):
            out += [t for t in tests if (tree / t).exists()]
    return list(dict.fromkeys(out))


def speaking_of(tree: Path, tests: list[str], names: set[str]) -> list[str]:
    """Of these files the single tests in which one of these names stands."""
    out, named = [], re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, names))})(?!\w)")
    for t in tests if names else ():
        text = (tree / t).read_text(errors="replace")
        out += [f"{t}::{f.name}" for f in ast.parse(text).body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                and f.name.startswith("test_") and any(named.search(ast.get_source_segment(text, part) or "")
                                                       for part in (f, *f.decorator_list))]
    return out


def new_names(changes: list[list[str]]) -> set[str]:
    """The functions, classes and constants of his that are different in these changes, and the settings."""
    def names(node: ast.AST, inside: str = "") -> dict[str, str]:
        out = {}
        for part in node.body:
            if isinstance(part, ast.ClassDef):
                out |= names(part, f"{inside}{part.name}.")
            elif isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[inside + part.name] = ast.dump(part)
            else:
                out |= {inside + name: ast.dump(part) for name in parts.overlay._names(part)}
        return out

    out = set()
    for before, after in changes:
        for f in files_of([[before, after]]):
            if f != LISTED and (not parts.module_of(f) or parts.is_ability(f)):
                continue
            was, now = (git("show", f"{c}:{f}", check=False) for c in (before, after))
            with contextlib.suppress(SyntaxError):
                was, now = (yaml.safe_load(text) or {} if f == LISTED else names(ast.parse(text)) for text in (was, now))
                out |= {name.rpartition(".")[2] for name in was.keys() | now.keys() if was.get(name) != now.get(name)}
    return {name for name in out if len(name) > 3 and not name.startswith("__")}


def starts(tree: Path, files: list[str], env: dict[str, str]) -> str:
    """Does all of it start, in a process of its own? What does not, and which move nobody has checked."""
    modules = [m for f in files if (tree / f).exists() and (m := parts.module_of(f)) and not parts.is_ability(f)
               and not m.endswith("__main__")]
    moves = any(f.startswith(("data/moves/", "src/teddypi/motion/", "src/teddypi/lab/")) for f in files)
    if not (modules or moves or any(map(parts.is_ability, files))):
        return ""
    what = json.dumps([[f"{parts.overlay.PACKAGE}.{m}" for m in modules], any(map(parts.is_ability, files)), moves])
    code, said = _run([parts.python(), "-c", LOOK, what], tree, models.on_the_plan(**env), LOOK_S)
    if not (found := re.search(r"^LOOK (.*)$", said, re.M)):
        return f"It can't be read{'' if code is not None else ' within a minute and a half'}:\n{said[-3000:]}"
    return "\n\n".join(json.loads(found[1]))[:6000]


@contextlib.contextmanager
def _place(over: threading.Event, quiet: bool = False) -> Iterator[None]:
    """Only so many at a time: an agent and the tests it runs take a few hundred MB each. What nobody waits for has a place of its
    own, so that a new wish never waits for that."""
    while True:
        for place in ["behind"] if quiet else [f"place-{n}" for n in range(AT_ONCE)]:
            with shop.lock(place, wait=False) as mine:
                if mine:
                    yield
                    return
        if over.wait(1):
            raise Stopped


class Build:
    def __init__(self, name: str) -> None:
        self.name, self.b = name, shop.load(name)
        self.mine = self.b.get("spawned")  # whoever has another word on it, or takes it back, begins a process of its own
        self.tree, self.branch = shop.folder() / "trees" / name, f"teddy/{name}"
        self.over = threading.Event()  # somebody has said stop, or another process goes on with it
        self.agent = threading.Event()  # ends the agent that is at work, also when there is a new word for it
        self.given = self.b.get("given", 0)  # so many of the words somebody has added the agent knows
        self.tries = TRIES
        self.failed: list[str] = []  # the tests that have done so the last time
        self.cut = False  # and there are more that have not run then
        self.quiet = False  # it is at work already, and what he still does about it is nobody's business
        self.whose: Future | None = None  # which agents begin with it (`_whose`)

    def update(self, **more) -> None:
        self.b = shop.update(self.name, **more)

    def _ends(self, **more) -> None:
        """How it has ended, of which they hear in any case. On a card that is full the copy of his code makes room for writing it down,
        and when he goes on with it the agent begins anew."""
        try:
            self.update(**more)
        except OSError as e:
            log.warning("%s: %s", self.name, e)
            self._remove()
            with contextlib.suppress(OSError):
                self.update(**more, agent=None)

    def _at(self, state: str, **more) -> None:
        """How far it is, for whoever asks."""
        if not self.quiet:
            self.update(state=state, **more)

    # ---- the whole way ----------------------------------------------------------------------------------------------

    def run(self) -> None:
        tidy()
        with self._watched():
            with self._alone():
                live = self._round("")
            if live:
                self.finish()
            elif self.b["state"] == "live":  # a change of it came to nothing, and what he has of it still goes to everybody
                shop.spawn("finish", self.name)

    def finish(self, at_once: bool = False) -> None:
        """It is at work, and they are trying it already. Now what nobody waits for. Ten minutes after it went to work it goes to
        everybody, or at once."""
        self.quiet = True
        with self._alone():
            if not (self._mine() and self._behind()):
                return
            self._remove()
        git("push", "-q", "-f", "origin", self.branch, check=False)  # to be seen on GitHub while it is tried
        if not at_once:
            since = time.time() - self.b.get("live_at", 0)  # less than nothing where his clock is behind
            self.over.wait(KEEP_S - min(KEEP_S, max(0.0, since)))
        if self._mine():
            publish(self.name)
        publish_due()

    def _behind(self) -> bool:
        """The tests that are about it, and the agent looks what else it has made wrong. May it go to everybody?"""
        if shop.settled(self.b):
            return True
        self._tree()
        untried = self.b["live"][self.b["settled"]:]
        spoken, wrong = any(map(_spoken_of, files_of(untried))), self._tests(untried)
        papers, again = (self.b.get("papers") and it for it in (spoken, _taught(untried) >= BIG))  # only after an agent
        while (wrong or papers or again) and self.tries > 0 and not self.over.is_set():
            self.tries -= 1
            n = len(self.b["live"])
            if not self._round(self._what_is_left(wrong, spoken, again)) or wrong and len(self.b["live"]) == n:
                break  # it leaves that as it is
            papers = again = False
            untried = [*(untried if wrong and self.cut else ()), *self.b["live"][n:]]
            wrong = self._tests(untried) if untried else ""
        if self.over.is_set():
            return False
        self.update(papers=False, unpublished=wrong[-600:], **({} if wrong else {"settled": len(self.b["live"])}))
        return not wrong

    def _what_is_left(self, wrong: str, spoken: bool, again: bool) -> str:
        """The second turn of the agent, or the first one after he has written it himself. spoken: papers and tests may speak of it."""
        still = "".join(f"\n  {line}" for line in self.b.get("still", ()))
        left = [
            f"These tests fail since then. They expect what was before, or they have found something:\n\n{wrong}\n" if wrong else
            "The tests that are about it pass." if spoken else "",
            AGAIN if again else "",
            "What else speaks of it as it was before: docs/HOW_I_WORK.md and the other papers, AGENTS.md, CLAUDE.md, a skill, what a tool "
            "says about itself, a test, a comment. Look for the old number, name or sentence (`git grep`), and put right what is wrong now."
            + (f" These lines may be such:{still}" if still else "") if spoken else "",
            "A test of your own only for what can break without anybody seeing it, and then a short one."]
        return (f"{self.b['wish']}: he has written that into his code by himself, and it is at work." if self.b.get("default") else
                "It is in him and works, and they are trying it already.") + (
            f" Nobody waits for you any more. What is left:\n\n- {'\n- '.join(filter(None, left))}\n\nWhat works stays as it is now. When "
            "there is nothing to put right, change nothing. End as before; `commit` is about this part alone.")

    @contextlib.contextmanager
    def _alone(self) -> Iterator[None]:
        """Whoever was at it before is through now, and what he has written down counts."""
        with shop.lock(self.name):
            self.b = shop.load(self.name)
            self.given = self.b.get("given", 0)
            yield

    @contextlib.contextmanager
    def _watched(self) -> Iterator[None]:
        self.scratch = Path(tempfile.mkdtemp(prefix="teddy-"))  # short: the names of sockets may have 100 letters
        (watcher := threading.Thread(target=self._watch, daemon=True)).start()
        try:
            yield
        finally:
            self.over.set()
            watcher.join(5)
            shutil.rmtree(self.scratch, ignore_errors=True)

    def _round(self, task: str) -> bool:
        """From the wish, or what was wrong, to where it is live. False when it is not."""
        try:
            return self._build(task)
        except Stopped:
            self._at(self._stays("stopped"))
        except models.NoModel as e:
            self._wait_for_an_agent(str(e))
        except (Failed, NotNow) as e:
            self._failed(str(e))
        except Exception as e:
            log.exception("%s", self.name)
            self._failed(shop.full() or f"something in my workshop broke: {type(e).__name__}: {str(e)[:200]}")
        return False

    def _stays(self, nothing: str) -> str:
        """Where it stands when he leaves it: what is in him of it stays there."""
        return nothing if not self.b["live"] else "kept" if shop.public(self.b) and not self.b.get("branch") else "live"

    def _wait_for_an_agent(self, why: str) -> None:
        """His plans are used up, or a sign-in is over. The wish stays, and he goes on with it by himself (shop.go_on)."""
        log.warning("%s: %s", self.name, why)
        if self.quiet:
            return
        n = (self.b.get("lacks") or {"n": 0})["n"] + 1
        self._ends(state=self._stays("needs"), lacks={"n": n, "t": time.time()})
        if n == 1:
            self._tell(False, waits=True, says=f"{shop.sentence(shop.called(self.b))} has to wait.",
                       why=shop.nobody() or "I go on with it in a minute.")

    def _watch(self) -> None:
        """Hears whoever says stop, has another word for the agent, or goes on with it in a process of its own."""
        while not self.over.wait(0.4):
            if self._ended() or len(shop.load(self.name)["words"]) > self.given:
                self.agent.set()

    def _ended(self) -> bool:
        """Has somebody said stop just now, or does another process go on with it?"""
        if shop._flag(self.name, "stop").exists() or shop.load(self.name).get("spawned") != self.mine:
            self.over.set()
        return self.over.is_set()

    def _mine(self) -> bool:
        """Is it at work, and nobody else at it by now?"""
        now = shop.load(self.name)
        return now["state"] == "live" and now.get("spawned") == self.mine

    def _build(self, task: str) -> bool:
        with _place(self.over, self.quiet):
            self._at("building", begun=time.time(), now="")
            if not any(map(self.b.get, ("agent", "task", "default", "redo", "by_hand"))):
                self.whose = ThreadPoolExecutor(1).submit(self._whose)  # while he makes the copy
            wrong = self._tree()
            there = self._first_by_hand() or self.b.get("redo") or self._as_default()
            files = self._make(wrong or task or ("" if there else self._task()))
        while True:
            if self.quiet and not files:
                return True
            if question := self._question():
                if self.quiet:
                    raise Failed(question)
                self.update(state="asks", ask=question, asked=time.time())
                self._tell(True, asks=True, says=question)
                return False
            if not (task := self._put_right_by(self._go_live()) or self._more()):
                again = {"says": f"{shop.called(self.b)} is back in me."} if self.b.get("redo") else {}
                self._at("live", live_at=time.time(), redo=False)
                if not self.quiet:
                    self._tell(True, **again)
                return True
            with _place(self.over, self.quiet):
                self._at("building")
                files = self._make(task)

    def _as_default(self) -> bool:
        """The new default of a setting he writes into his code by himself. Where that is not simply done, an agent gets it as a wish."""
        if not (to := self.b.get("default")) or self.b["live"] or self.b.get("agent"):
            return False
        code, said = _run([parts.python(), "-m", f"{parts.overlay.PACKAGE}.brain.cli", "set", "--default", "--json", "--", to["setting"],
                           settings.spoken(to["value"])], self.tree, models.on_the_plan(**self._env()), LOOK_S)
        if code:
            log.warning("%s: %s", self.name, said[-600:])
            return False
        if (got := json.loads(said.splitlines()[-1]))["was"] != got["is"]:  # else he was switched off in the middle of it
            self.update(still=got["still"], papers=bool(got["still"]))
        return True

    def _make(self, task: str) -> list[str]:
        """The agent is at it until a quick look finds nothing wrong any more. The files it has changed. No task: they are there."""
        got = {}
        while True:
            if task:
                got = self._work(task)
                if got.get("ok") is False:
                    raise Failed(str(got.get("why") or got.get("says") or "it can't be done"))
                if not self.quiet:
                    self.update(title=str(got.get("title") or self.b.get("title") or "")[:60], says=str(got.get("says") or "")[:400],
                                tried=str(got.get("tried") or "")[:300], papers=True,
                                show=got["show"] if isinstance(got.get("show"), dict) else None)
            self._at("testing")
            files = [] if (wrong := self._commit(self._line(got))) else self._files()
            wrong = wrong or self._wrong(files) or slips.find(self.tree, files) or self._tests([[self._base(), self.branch]], first=True)
            if self._ended():
                raise Stopped
            if not (task := self._put_right_by(wrong) or self._more()):
                return files
            self._at("building")

    def _line(self, got: dict) -> str:
        """What the public history says about it. Without an agent it is there already."""
        if got:
            line = got.get("commit") or self.b.get("title")
        elif self.b.get("redo"):
            line = git("log", "--reverse", "--format=%s", f"{self._base()}..{self.branch}").partition("\n")[0]
        else:
            line = self.b["says"].rstrip(".") if self.b.get("default") else self.b["wish"]
        return str(line or "Something new")

    def _put_right_by(self, wrong: str) -> str:
        """What the agent is told when something is wrong. "": nothing is."""
        if not wrong:
            return ""
        log.warning("%s: %s", self.name, wrong)
        if self._first_by_hand():
            raise Failed(wrong)
        self.tries -= 1
        if self.tries <= 0:
            raise Failed("I have tried it again and again, and it does not work yet")
        return f"He has looked at it, and it does not work yet:\n\n{wrong}\n\nPut that right, and end as before."

    # ---- the agent --------------------------------------------------------------------------------------------------

    def _task(self) -> str:
        if self.b.get("agent"):  # it has been at it before: something is to be different, or it broke off
            return self._more() or "Go on where you stopped, and end as before."
        self.given = len(self.b["words"])
        words = "".join(f"\nLater they said: {w}" for w in self.b["words"])
        talk = f"\n\n<talk>\nHow it came up, the latest at the end:\n{self.b['said']}\n</talk>" if self.b["said"] else ""
        return f"{self.b.get('task') or 'Build this into him: ' + self.b['wish']}{words}{talk}{self._perhaps()}"

    def _whose(self) -> str:
        """Which agents begin with it: the quick ones with something small, and with all else those who think longer about it."""
        try:
            likely = models.decide(WISH.format(self.b["wish"][:1500]), {"size": SIZES}, timeout=5)["size"]["small"]
        except Exception as e:  # noqa: BLE001 - then nobody knows
            log.info("%s: small or big? %s", self.name, e)
            return "code"
        log.info("%s: small, %.2f", self.name, likely)
        return "small" if likely >= SMALL else "code"

    def _perhaps(self) -> str:
        """Where to look first, which saves the agent some searching: what his papers and his code say in the words of the wish."""
        if self.b.get("task") or not (found := myself.find(self.b["wish"], 6, code=True)):
            return ""
        return ("\n\n<perhaps>\nFound by the words of the wish alone, so it may be beside the point:\n"
                + "\n".join(f"- {p.where}: {p.text[:140]}" for p in found) + "\n</perhaps>")

    def _more(self) -> str:
        """What somebody has added that the agent does not know yet."""
        if self.quiet:
            return ""  # that is for whoever begins with it now
        new = shop.load(self.name)["words"][self.given:]
        self.given += len(new)
        out = "It was taken back, and is in your folder again. " if self.b.get("taken") and not self.b["live"] else ""
        return f"{out}His human says to that: {' '.join(new)}\n\nChange it accordingly, and end as before." if new else ""

    def _work(self, task: str) -> dict:
        end, before, job = time.monotonic() + (BEHIND_S if self.quiet else BUILD_S), None, "code"
        if was := self.b.get("agent"):
            before = agents.Done(was["task"], str(self.tree), route=models._routes(was["route"])[0], session=was["session"],
                                 steps=was["steps"])
            if self.tries == 1:  # it has not found it, twice: the best one there is looks at it with fresh eyes
                before.route, job = None, "hard"
        elif self.whose:
            job = self.whose.result()
        while True:
            self.agent.clear()
            done = agents.work(task, self.tree, job, system=self._guide(), on_step=self._step, stop=self.agent, resume=before,
                               timeout=max(60.0, end - time.monotonic()), env=self._env(), body=False)
            self.update(given=self.given, lacks=None, agent={"task": self.b["wish"], "route": str(done.route), "session": done.session,
                                                 "steps": [*(before.steps if before else []), *done.steps][-agents.KEEPS:]})
            before = done
            if self._ended():
                raise Stopped
            if not (task := self._more()):
                if not done.ok:
                    raise Failed("it is too big for me to build in one go")
                return answer(done.text)

    def _step(self, step: str) -> None:
        log.info("%s: %s", self.name, step)
        if (m := re.match(r"NOW: *(.{3,160})", step)) and not self.quiet:
            self.update(now=m[1].strip())

    def _guide(self) -> str:
        here = Path(__file__).parent
        texts = [(here / "guide.md").read_text(), (here.parent / "abilities/AGENTS.md").read_text()]
        return "\n\n".join(texts).replace("{repo}", str(parts.REPO)).replace("{tree}", str(self.tree))

    def _env(self) -> dict[str, str]:
        """His programs from the copy, with a run and user dir of their own: what is tried here meets nothing of his."""
        venv = parts.REPO / ".venv"
        return {"PYTHONPATH": str(self.tree / "src"), "VIRTUAL_ENV": str(venv), "PATH": f"{venv / 'bin'}:{os.environ['PATH']}",
                "OPENCV_FOR_THREADS_NUM": "1", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",  # four cores were no quicker
                "UV_NO_SYNC": "1", "UV_PROJECT_ENVIRONMENT": str(venv), "TEDDYPI_REPO": str(self.tree), **SIGNS,
                "TEDDYPI_RUN_DIR": str(self.scratch / "run"), "TEDDYPI_USER_DIR": str(self.scratch / "user")}

    # ---- the copy ---------------------------------------------------------------------------------------------------

    def _tree(self) -> str:
        """A copy of his code as it runs now, or the one in which the work was broken off. What was taken back is in it again
        when it is to come back; what keeps it from there."""
        done = self._put_right()
        if self.tree.exists() and not self.b["live"] and git("status", cwd=self.tree, check=False):
            return ""
        self._remove()
        self.tree.parent.mkdir(parents=True, exist_ok=True)
        git("worktree", "add", "-q", "-B", self.branch, str(self.tree), done or "HEAD")
        if self._first_by_hand():
            for f in by_hand():
                if (at := parts.REPO / f).exists():
                    (self.tree / f).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(at, self.tree / f)
                else:
                    (self.tree / f).unlink(missing_ok=True)
        elif (out := shop.taken(self.b)) and (self.b.get("redo") or not self.b["live"]):
            if not _there(out):
                return (f"This was in him, was taken back, and is to come back: {self.b['wish']}. He said of it: "
                        f"\"{self.b.get('says', '')}\" Git does not have it any more, so build it anew.")
            try:
                if was := commits(out):
                    git("cherry-pick", *was, cwd=self.tree)
            except RuntimeError as e:
                git("cherry-pick", "--abort", cwd=self.tree, check=False)
                return (f"This was in him, was taken back, and is to come back: {self.b['wish']}. His code has changed meanwhile in the same "
                        f"places. Run `git cherry-pick {' '.join(was)}` in your folder, bring both together and finish it:\n{e}")
        return ""

    def _beside_main(self, commit: str) -> str:
        """The copy is his main version now, with all that this commit has beside it as one commit on top. The commit below it."""
        git("fetch", "-q", "origin", check=False)
        self._remove()
        git("worktree", "add", "-q", "-B", self.branch, str(self.tree), "main")
        try:
            git("rebase", "-q", "origin/main", cwd=self.tree)
        except RuntimeError:  # what he has built himself does not fit the newest version: then on top of his own
            git("rebase", "--abort", cwd=self.tree, check=False)
        main, new = git("rev-parse", "HEAD", cwd=self.tree), git("log", "--reverse", "--format=%s", f"origin/main..{commit}").splitlines()
        try:
            git("merge", "-q", "--squash", commit, cwd=self.tree)
        except RuntimeError as e:
            self._work(f"`git merge --squash {commit[:9]}` has stopped in this folder, because main has changed in the same places. "
                       f"What is new in it: {'; '.join(new)}\n\nBring both together, so that each still does what it is for. Change nothing "
                       f"else.\n{e}")
        git("add", "-A", cwd=self.tree)
        if not git("status", "--porcelain", cwd=self.tree):
            raise Failed("all of it is in my main version already. Tell me to go back to main")
        if left := git("grep", "-lE", "^(<<<<<<<|>>>>>>>) ", cwd=self.tree, check=False):
            raise Failed(f"main has changed in the same places, and nobody could bring both together: {left}")
        git("commit", "-q", "-m", new[-1] if new else shop.called(self.b), *(["-m", "\n".join(new)] if len(new) > 1 else []), cwd=self.tree)
        return main

    def _put_right(self) -> str:
        """He was switched off while this was put into him: out again, and then once more as a whole. The commit with it."""
        if not (half := self.b.get("merging")):
            return ""
        with shop.lock("live"):
            if git("rev-parse", "HEAD") == half[1]:
                git("reset", "-q", "--keep", half[0])
        self.update(merging=None)
        return half[1]

    def _first_by_hand(self) -> bool:
        """Is it what somebody has changed in his running code, and not a commit yet?"""
        return bool(self.b.get("by_hand")) and not self.b["live"] and not self.b.get("taken")

    def _remove(self) -> None:
        git("worktree", "remove", "--force", str(self.tree), check=False)
        shutil.rmtree(self.tree, ignore_errors=True)
        git("worktree", "prune", check=False)

    def _base(self) -> str:
        """Where the branch has left his running code."""
        return git("merge-base", "HEAD", self.branch)

    def _commit(self, message: str) -> str:
        """All of it as one commit, whatever the agent has done with Git. What is in the way."""
        if any((Path(git("rev-parse", "--absolute-git-dir", cwd=self.tree)) / f"rebase-{kind}").exists() for kind in ("merge", "apply")):
            return "The rebase is not finished: solve what is left, `git add` it and `git -c core.editor=true rebase --continue`."
        git("reset", "-q", "--soft", self._base(), cwd=self.tree)
        git("add", "-A", cwd=self.tree)
        if git("status", "--porcelain", cwd=self.tree):
            git("commit", "-q", "-m", " ".join(message.split())[:120], cwd=self.tree)
        return ""

    def _files(self) -> list[str]:
        return files_of([[self._base(), self.branch]])

    # ---- a quick look -----------------------------------------------------------------------------------------------

    def _wrong(self, files: list[str]) -> str:
        """What is wrong with it. "": nothing that he can find in a minute or two."""
        big = [f for f in files if (self.tree / f).is_file() and (self.tree / f).stat().st_size > TOO_BIG]
        if big:
            return f"{', '.join(big)} is too big for Git. Download it when it is first needed, into user_dir()."
        if key := leaks(git("diff", self._base(), self.branch)):
            return f"The repository is public, and there is {key} in what you wrote. Read keys from the environment."
        return starts(self.tree, files, self._env())

    def _tests(self, changes: list[list[str]], first: bool = False) -> str:
        """The tests that are about these changes, or only what has to hold before they go to work. What fails, alone too, and did
        not fail without them."""
        names = new_names(changes) | ({self.b["default"]["setting"]} if self.b.get("default") else set())
        tests, env = tests_about(self.tree, new_in(changes), names), models.on_the_plan(**self._env())
        pytest = [*([] if first else ["nice", "-n", "10"]),  # somebody may be talking to him meanwhile
                  parts.python(), "-m", "pytest", "--no-header", "-p", "no:cacheprovider"]

        def go(which: list[str], *more: str, tree: Path = self.tree, seconds: float = TESTS_S) -> tuple[int | None, list[str], str]:
            code, said = _run([*pytest, *more, *which], tree, env | {"PYTHONPATH": str(tree / "src")}, seconds, self.over)
            return code, list(dict.fromkeys(name.strip() for name in FAILS.findall(said))), said

        if first:
            rounds = [([t for t in tests if FIRST in (self.tree / t).read_text()], ("-m", "first"))]
        else:  # before all others what has failed the last time and what speaks of it: when that finds something, the rest can wait
            ahead = [*(t for t in self.failed if (self.tree / t.partition("::")[0]).exists()), *speaking_of(self.tree, tests, names)]
            rounds = [(ahead, ()), (tests, [f"--deselect={t}" for t in ahead])]
        for n, (which, more) in enumerate(rounds, 1):
            if not which or self.over.is_set():
                continue
            code, fails, said = go(which, "-v", "-n", str(TESTS_AT_ONCE), "--dist", "load", "--maxfail", "10", *more,
                                   seconds=LOOK_S if first else TESTS_S)  # when the time is up, what has come out counts
            if not fails and (first if code is None else code not in (0, 5)) and not self.over.is_set():
                return f"The tests {'do not come to an end' if code is None else 'can not be run'}:\n{said[-3000:]}"
            if fails:
                _, alone, said = go(fails)  # not four at a time
                with _without(changes[0][0]) as before:
                    bad = [t for t in alone if go([t], tree=before)[0] != 1]  # 1: it fails there too, 4: there was no such test yet
                if bad and not self.over.is_set():
                    if not first:
                        self.failed, self.cut = bad, n < len(rounds)
                    return f"{', '.join(bad)}\n\n{(said if len(bad) == len(alone) else go(bad)[2])[-6000:]}"
        if not first:
            self.failed, self.cut = [], False
        return ""

    def _question(self) -> str:
        """What he asks before it goes to work, because it is about what protects him. "": nothing to ask."""
        if self.b.get("yes"):
            return ""
        it, files = shop.sentence(shop.called(self.b)), new_in([[self._base(), self.branch]])
        stops = [f for f in files if f.startswith(HEARS_STOP)]
        if stops and STOPS.search(git("diff", "-U0", self._base(), self.branch, "--", *stops)):
            return f"{it} is ready, but it changes how I stop. Shall I use it?"
        if any(f.startswith(tuple(CAREFUL)) for f in files):
            return f"{it} is ready. It changes the part of me that moves my joints and protects them. Shall I use it?"
        return ""

    # ---- into him ---------------------------------------------------------------------------------------------------

    def _go_live(self) -> str:
        """Into his running code. What is wrong with it there; then it is out again."""
        self._at("starting")
        while True:
            if busy := parts.busy(needs := self._needs(), self.quiet):
                self._at("starting", waits_for={"teddyd": "body"}.get(busy[0], busy[0]))
                parts.wait_until_free(needs, self.over, self.quiet)
                self._at("starting", waits_for="")
            if self._ended():
                raise Stopped
            with shop.lock("live"):
                if wrong := self._on_top_of(head := git("rev-parse", "HEAD")):
                    return wrong
                if not parts.busy(self._needs(), self.quiet):  # else somebody has begun to talk just now
                    return self._put_in(self._files(), self._who(), head)

    def _settles(self) -> bool:
        """Is this only the default of a setting, that every program of his has already as it is to be?"""
        return bool(self.b.get("default")) and not self.b.get("agent") and not self.b["live"]

    def _needs(self) -> list[str]:
        """What has to be free for it: the programs that start anew. And when nobody knows that something happens, an ability too, because
        a new version ends what it is at."""
        return [*self._who(), *(f"abilities/{name}" for name in parts.abilities_in(self._files()) if self.quiet)]

    def _who(self) -> list[str]:
        """The programs that need a new start for it."""
        if self._settles():
            return [p for p in parts.PARTS if p in self.b["default"]["after"] and p in parts.pids()]
        return parts.who(new_in([[self._base(), self.branch]]))

    def _on_top_of(self, head: str) -> str:
        """He has gone on meanwhile: it goes on top of what he is now. What is wrong with it there."""
        if head == self._base():
            return ""
        try:
            git("rebase", "-q", head, cwd=self.tree)
        except RuntimeError as e:
            git("rebase", "--abort", cwd=self.tree, check=False)
            return (f"His code has changed meanwhile in the same places. Run `git rebase {head}` in your folder, bring both "
                    f"together and finish the rebase:\n{e}")
        return self._wrong(self._files()) or slips.find(self.tree, self._files())

    def _put_in(self, files: list[str], who: list[str], head: str) -> str:
        if why := shop.full(shop.LITTLE):
            raise Failed(why)
        by_hand = self._first_by_hand()
        with parts.alone(who):
            before = parts.pids()
            if by_hand:  # it comes back in a moment, as a commit
                put_away(files)
            self.update(merging=[head, git("rev-parse", self.branch)])
            os.sync()  # he may be switched off at any moment, and Git leaves what it writes in memory for half a minute
            git("merge", "-q", "--ff-only", self.branch)
            os.sync()
            if wrong := into_work(files, who, before):
                git("reset", "-q", "--keep", head)
                into_work(files, who, parts.pids())
                self.update(merging=None)
                return wrong + (f"\n\nHe is without it again. What you had changed is on the branch {self.branch}: "
                                f"`git cherry-pick -n {self.branch}` brings it back." if by_hand else "")
        if self._settles():
            made(self.b, "value")
            self.update(default=self.b["default"] | {"simply": True})
        n = len(self.b["live"])
        self.update(live=[*self.b["live"], self.b["merging"]], merging=None, taken=None, settled=self.b.get("settled", n),
                    behind=[*self.b.get("behind", ()), n] if self.quiet else self.b.get("behind", []))
        if (out := self.b.get("undoes")) and shop.file(out[0]).exists():
            Build(out[0])._out(out[1])
        return ""

    def _out(self, out: list[list[str]]) -> None:
        """These changes, its last ones, are not in him any more."""
        b = shop.load(self.name)
        if b["live"][(n := len(b["live"]) - len(out)):] != out:
            return  # somebody has had another word on it since
        self.update(live=b["live"][:n], published=min(b.get("published", 0), n), settled=min(b.get("settled", n), n), taken=out,
                    behind=[k for k in b.get("behind", ()) if k < n], undone_at=time.time(), lacks=None, leaves=None)
        self.update(state=self._stays("undone"))

    def _tell(self, ok: bool, **more) -> None:
        if self.b.get("unasked"):
            return self._tell_nobody(ok, more.get("why", ""))
        if self.b.get("by_hand") and not shop.load(self.name).get("left") and "undone" not in more:
            return  # whoever has changed it is waiting for it, and knows
        if ok and (to := self.b.get("default")) and not to["after"]:
            return  # and whoever has set it has seen it already
        shop.tell(self.b, ok, **more)

    def _tell_nobody(self, ok: bool, why: str) -> None:
        """He has changed over by himself, so nobody waits for a word. He remembers what is new in him, and when he gives a version
        up he says why."""
        new = self.b.get("new") or ["nothing that anybody notices"]
        if ok:
            bus.publish("felt", {"text": f"I have got my newest version by myself. New in it: {'. '.join(new[:5])}"
                                         f"{f'. And {len(new) - 5} more' if len(new) > 5 else ''}. {self.b['tries']}".strip(),
                                 "kind": "update"}, src="workshop")
        elif version.in_vain(self.b["to"]):
            bus.publish("warn", {"text": f"There is a new version of me, and it did not work out: {why}. I stay with the one I have until "
                                         "the next one comes.", "kind": "update"}, src="workshop")

    def _after_the_others(self) -> None:
        """What he is building just now goes to work before a new version of him: somebody waits for it."""
        end = time.monotonic() + BUILD_S
        while version.building() and time.monotonic() < end and not self.over.wait(1):
            pass

    def _failed(self, why: str) -> None:
        log.warning("%s: %s", self.name, why)
        if self.quiet:
            return
        self._ends(state=self._stays("failed"), why=_short(why))
        it, to = shop.sentence(shop.called(self.b)), self.b.get("default")
        self._tell(False, why=why.partition("\n")[0][:300].rstrip(" :"),
                   says=f"I could not change that. {it} is as it was." if self.b["live"] else
                   f"{shop.sentence(to['setting'])} stays as it is set, but I could not make that my default." if to else
                   f"{it} did not work out.")


# ---- his running code -----------------------------------------------------------------------------------------------


def files_of(changes: list[list[str]]) -> list[str]:
    """What is different in them, from which commit to which each."""
    return list(dict.fromkeys(f for one in changes for f in git("diff", "--name-only", "--no-renames", *one).splitlines()))


def new_in(changes: list[list[str]]) -> list[str]:
    """The same without those in which only words about it are others, a comment or what it says at its top: for that nothing starts
    anew, and no test runs."""
    def does(commit: str, file: str) -> str:
        tree = ast.parse(text := git("show", f"{commit}:{file}", check=False))
        if ast.get_docstring(tree) is not None and "__doc__" not in text:
            del tree.body[0]
        return ast.dump(tree)

    out = []
    for before, after in changes:
        for f in files_of([[before, after]]):
            with contextlib.suppress(SyntaxError):
                if f.endswith(".py") and does(before, f) == does(after, f):
                    continue
            out.append(f)
    return list(dict.fromkeys(out))


def _there(changes: list[list[str]]) -> bool:
    """Does Git still have them? On a new card it has only what was public, and there it may have another name."""
    return all(git("rev-parse", "-q", "--verify", f"{commit}^{{commit}}", check=False) for one in changes for commit in one)


def commits(changes: list[list[str]]) -> list[str]:
    """Each of them, the oldest first."""
    return [c for before, after in changes for c in git("rev-list", "--reverse", f"{before}..{after}").splitlines()]


def made(b: dict, which: str) -> None:
    """His running programs hear what the code itself says about this setting since a moment ago: its new "value", or as it "was"."""
    try:
        parts.overlay.tell(made=(now := settings.paths(b["default"]["setting"], b["default"][which])))
    except (ValueError, OSError) as e:  # then they know it after their next start
        return log.info("%s: %s", b["name"], e)
    if which == "was":  # and nobody has to say so any more beside the code
        with parts.overlay.editing() as data:
            data["now"] = {path: value for path, value in data["now"].items() if path not in now or now[path] != value}


def _taught(changes: list[list[str]]) -> int:
    """So many lines of what he has taught himself are new in them."""
    lines = [line.split("\t") for one in changes for line in git("diff", "--numstat", "--no-renames", *one).splitlines()]
    return sum(int(new) for new, _, file in lines if new.isdigit() and parts.is_ability(file))


def _spoken_of(file: str) -> bool:
    """Do papers and other tests speak of it? What he has taught himself speaks for itself, and a move does."""
    return not parts.is_ability(file) and not file.startswith(("tests/", "docs/", "data/", "tools/", "NEWS.md"))


@contextlib.contextmanager
def _without(before: str) -> Iterator[Path]:
    """His code as it was then: in a folder of its own for a moment."""
    tree = shop.folder() / "trees" / f".before-{os.getpid()}"
    try:
        git("worktree", "add", "-q", "--detach", str(tree), before)
        yield tree
    finally:
        git("worktree", "remove", "--force", str(tree), check=False)


def by_hand() -> list[str]:
    """What one of his own minds has changed in the running code and nobody has committed."""
    new = git("ls-files", "--others", "--exclude-standard").splitlines()
    return [*git("diff", "--name-only", "--no-renames", "HEAD").splitlines(),
            *(f for f in new if f.startswith(("src/", "tests/", "docs/", "data/", "tools/", ".agents/")))]


def tidy() -> None:
    """The copy and the branch of what he has taken back, or does not remember any more."""
    trees = shop.folder() / "trees"
    there = {p.name for p in trees.glob("[!.]*")}
    there |= set(git("for-each-ref", "--format=%(refname:lstrip=3)", "refs/heads/teddy", check=False).splitlines())
    known = {b["name"]: b for b in shop.builds()}  # after that: whatever has begun meanwhile is among them
    for name in there:
        if not (b := known.get(name)) or b["state"] == "undone" and not shop.alive(b):
            git("worktree", "remove", "--force", str(trees / name), check=False)
            git("branch", "-q", "-D", f"teddy/{name}", check=False)


def put_away(files: list[str]) -> None:
    for f in files:
        if git("ls-files", "--", f):
            git("checkout", "-q", "HEAD", "--", f)
        else:
            (parts.REPO / f).unlink(missing_ok=True)


def into_work(files: list[str], who: list[str], before: dict[str, int]) -> str:
    """What has changed counts from now on. What is wrong with it."""
    parts.prepare(files)
    parts.restart(who)
    if wrong := parts.started(who, before):
        return wrong
    if mine := parts.abilities_in(files):
        bad = parts.load_abilities()
        return "\n".join(f"src/teddypi/abilities/{k} can't be used: {v}" for k, v in bad.items() if k in mine)
    return ""


def leaks(diff: str) -> str:
    """Something in it that must never be public: a key, in one of the usual forms or one of his own."""
    new = "\n".join(line for line in diff.splitlines() if line.startswith("+"))
    if KEYS.search(new):
        return "something that looks like a key"
    with contextlib.suppress(OSError):
        for line in (parts.REPO / ".env").read_text().splitlines():
            name, _, value = line.partition("=")
            if len(value := value.strip().strip("\"'")) >= 12 and value in new:
                return f"the value of {name.strip()}"
    return ""


def _run(cmd: list[str], cwd: Path, env: dict[str, str], seconds: float, stop: threading.Event | None = None) -> tuple[int | None, str]:
    """Exit code (None: it took too long or nobody needs it any more, and it is over now) and everything it said."""
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         errors="replace", start_new_session=True)
    end = time.monotonic() + seconds
    while True:
        try:
            said = p.communicate(timeout=0.5)[0]
            return p.returncode, said
        except subprocess.TimeoutExpired:
            if time.monotonic() > end or stop and stop.is_set():
                with contextlib.suppress(OSError):
                    os.killpg(p.pid, 9)
                return None, p.communicate()[0]


def _short(text: str, most: int = 900) -> str:
    """Its beginning and its end: what counts of a traceback is the last line."""
    return text if len(text) <= most else f"{text[:most // 4].rstrip()}\n...\n{text[-most * 3 // 4:].lstrip()}"


def keep(name: str) -> None:
    """Somebody has said yes: to a question of his, or to what is live."""
    it = Build(name)
    with it._watched():
        if it.b["state"] == "live":
            return it.finish(at_once=True)
        with it._alone():
            it.update(yes=True, state="starting")
            try:
                it._put_right()
                if wrong := it._go_live():
                    return it._failed(wrong)
                it.update(state="live", why="", live_at=time.time())
                it._tell(True)
            except Exception as e:  # he has said that he uses it from now on
                log.exception("%s", name)
                return it._failed(str(e) or "somebody has said stop")
        it.finish()


def finish(name: str) -> None:
    """It was live when he was switched off: what was left to do, and the rest of the ten minutes."""
    it = Build(name)
    with it._watched():
        it._put_right()
        it.finish()


def undo(name: str) -> None:
    """As it was before the last change that somebody wanted, and also without what he has put right behind it."""
    if (b := shop.load(name)).get("branch"):
        return change_over(name, b["live"][-1][0], back=True)
    it, back = Build(name), []
    with it._alone():
        if not (out := shop.last(it.b)):  # somebody has done it already
            return it.update(leaves=None)
        try:
            back = _take_out(it, out)
        except Exception as e:  # he has said that he does it
            log.exception("%s", name)
            it._ends(leaves=None)
            it._tell(False, undone=False, says=f"I could not take {shop.called(it.b)} back.", show=None,
                     why=str(e).partition("\n")[0][:300].rstrip(" :"))
    if back:
        push(back)


def _take_out(it: Build, out: list[list[str]]) -> list[str]:
    """These changes, its last ones, out of his running code. The commits that do the same on GitHub."""
    def by_an_agent(what: str) -> list[str]:
        it.update(leaves=None)
        which = f"the last change of {shop.called(it.b)}" if len(out) < len(it.b["live"]) else shop.called(it.b)
        shop.start(f"Take {which} out again: {what}. What was built later stays", undoes=[it.name, out], yes=True)
        return []

    if not _there(out):
        word = f", and the last word on it was \"{it.b['words'][-1]}\"" if it.b["words"] else ""
        return by_an_agent(f"he had built it for the wish \"{it.b['wish']}\"{word}. He says of it: \"{it.b.get('says', '')}\" It is "
                           "among his commits (`git log --author=Teddy --stat`)")
    if why := shop.full(shop.LITTLE):
        raise Failed(why)
    settles = (it.b.get("default") or {}).get("simply")
    need = {*parts.who(new_in(out[1:] if settles else out)), *(it.b["default"]["after"] if settles else ())}
    parts.wait_until_free(who := [p for p in parts.PARTS if p in need and p in parts.pids()])
    with shop.lock("live"):
        with shop.lock("push"):  # is it on its way to GitHub just now? Then it goes back from there too
            b, was, mine, back = shop.load(it.name), git("rev-parse", "HEAD"), commits(out), []
            public = commits(b["live"][-len(out):b.get("published", 0)])
            if not public and commits([[out[0][0], was]]) == mine:
                git("reset", "-q", "--keep", out[0][0])
            elif mine:
                try:
                    git("revert", "--no-edit", *reversed(mine))
                except RuntimeError:
                    git("revert", "--abort", check=False)
                    return by_an_agent(f"that is what the commits {' '.join(c[:9] for c in mine)} have built, and his code has changed "
                                       "in the same places since")
                back = commits([[was, "HEAD"]])[len(mine) - len(public):]  # the last is about the first
            it._out(out)
        with parts.alone(who):
            wrong = into_work(files_of(out), who, parts.pids())
        if settles:
            made(b, "was")
        os.sync()
        git("push", "-q", "origin", "--delete", it.branch, check=False)
    it._tell(not wrong, undone=True, says=f"I have taken {shop.called(b)} back.", show=None, why=wrong[:600])
    return back


# ---- another version of all of him ----------------------------------------------------------------------------------


def change_over(name: str, want: str, back: bool = False) -> None:
    """tools/update.sh brings him there. A version that leaves him without his voice or his body he leaves again by himself, and one
    that nobody has asked for (core/version.py) when any part of him is worse off with it. Also when somebody says stop meanwhile:
    he tells them that he is as he was."""
    it = Build(name)
    if back:  # that somebody wants
        it.update(unasked=False)
    unasked = it.b.get("unasked", False)
    with it._watched(), shop.lock(name):
        try:
            if why := shop.full():
                raise RuntimeError(why)
            if want == "main" and not back:
                it._after_the_others()
            it.update(state="starting", begun=time.time(), leaves=None)
            git("fetch", "-q", "origin", check=False)
            if not back and (want := which_branch(want)) != "main":
                it.update(title=f"the branch {want.rpartition('/')[2]}")
            had, ill = [n for n, part in NEEDS.items() if parts.answers(part)], _ill()
            parts.wait_until_free([*NEEDS.values()], it.over, quiet=unasked)
            if it.over.is_set():
                raise Stopped
            with shop.lock("live"):
                was, before = git("branch", "--show-current"), git("rev-parse", "HEAD")
                waits = _version(want, was, before)
                gone = [n for n in had if not parts.answers(NEEDS[n], parts.UP_S)]
                ill = [] if gone else _which_parts(_ill(SURE_S if unasked else WELL_S, but=ill))
                gone = gone or [n for n in ill if unasked or n in NEEDS]
                if gone or it._ended():
                    _version(before, was, before)
                    if was:  # main is where it was, too
                        git("switch", "-q", "-C", was)
                elif back:
                    _onto(it.b.get("was", ""))
                _way_back().unlink(missing_ok=True)
                if gone:
                    raise RuntimeError(f"{_my(gone[0])} does not come up with it")
                if it.over.is_set():
                    raise Stopped
        except Stopped:
            return it.update(state=it._stays("stopped"))
        except (RuntimeError, NotNow, subprocess.SubprocessError) as e:
            return it._failed(str(e))
        says = "I am back to what I was before" if back else f"I run {shop.called(it.b)} now"
        if ill:
            says += f", but something is wrong with {' and '.join(map(_my, ill))}"
        if not back and not any((parts.REPO / "src").glob("*/workshop/builder.py")):  # whatever he was called then
            says += ". It is from before I could change myself, so tell me to update myself when I shall come back"
        it.update(state="undone" if back else "live", live_at=time.time(), live=[] if back else [[before, git("rev-parse", "HEAD")]],
                  was=was, published=1, says=f"{says}.", taken=back or None, **({"undone_at": time.time()} if back else {}))
        # asked of the version that is at work now: this one is still the one before
        tries = "" if back or ill or want != "main" else run(
            parts.python(), "-c", "from teddypi.lab import practice; print(practice.untried())", check=False)
        it.update(says=f"{says}. {tries}".strip(), tries=tries)
        it._tell(True, undone=back)
    if git("branch", "--show-current") == "main":
        for branch in waits:
            with contextlib.suppress(ValueError):
                shop.bring_back(branch)


def take_in(name: str) -> None:
    """They want to keep the branch that he runs: it goes into his main version as one commit, he goes with it, and from there to
    GitHub. After that it is like anything else that he has built, and can be taken back."""
    it = Build(name)

    def as_he_was() -> None:
        git("switch", "-q", *it.b["keeps"])
        git("branch", "-q", "-f", "main", it.b["merging"][0])

    with it._watched(), shop.lock(name):
        if (half := it.b.get("merging")) and git("rev-parse", "HEAD") == half[1]:
            as_he_was()  # he was switched off just then: once more, as a whole
        runs, at = git("branch", "--show-current"), git("rev-parse", "HEAD")
        it.update(state="building", begun=time.time(), keeps=[runs] if runs else ["--detach", at], merging=None)
        try:
            if why := shop.full():
                raise Failed(why)
            main = it._beside_main(at)
            if wrong := it._wrong(it._files()):
                raise Failed(f"it does not work together with my main version: {wrong}")
            files = git("diff", "--name-only", "--no-renames", at, it.branch).splitlines()  # what is different for him
            it.update(state="starting")
            parts.wait_until_free(who := parts.who(files), it.over)
            if it._ended():
                raise Stopped
            with shop.lock("live"), parts.alone(who):
                before = parts.pids()
                it.update(merging=[git("rev-parse", "main"), git("rev-parse", it.branch)])
                git("switch", "-q", "-C", "main", it.branch)
                os.sync()
                if (wrong := into_work(files, who, before)) or it._ended():
                    as_he_was()
                    into_work(files, who, parts.pids())
                    raise Failed(f"it does not work together with my main version: {wrong}") if wrong else Stopped
        except Stopped:
            return it.update(state="live", keeps=None, merging=None)
        except (Failed, NotNow, RuntimeError, models.NoModel) as e:
            it._ends(state="live", keeps=None, merging=None)
            log.warning("%s: %s", name, e)
            return it._tell(False, says=f"I run {shop.called(it.b)}, and it is not in my main version yet.",
                            why=str(e).partition("\n")[0][:300])
        it.update(state="live", live_at=time.time(), live=[[main, git("rev-parse", "main")]], published=0, settled=1, branch="",
                  keeps=None, merging=None, says=f"{shop.sentence(shop.called(it.b))} is in my main version now.")
        it._tell(True)
        it._remove()
    publish(name)


def _version(want: str, was: str, before: str) -> list[str]:
    """tools/update.sh, until it has started all of him anew: he looks for himself what is wrong then. The branches on which waits
    what he had built and what does not fit there. RuntimeError when it broke off, and he is on the branch he `was` on, as `before`."""
    running, said = parts.pids(), []
    p = subprocess.Popen([str(parts.REPO / "tools/update.sh"), want], cwd=parts.REPO, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True,
                         env=os.environ | {"TEDDYPI_LIVE": "1"})
    (late := threading.Timer(BUILD_S, os.killpg, (p.pid, 9))).start()
    try:
        for line in p.stdout:
            log.info("%s", line.rstrip())
            said.append(line)
            if "To go back:" in line:
                os.sync()
                return re.findall(r"They wait on the branch (own/[^\s:]+)", "".join(said))
    finally:
        late.cancel()
        with contextlib.suppress(OSError):
            os.killpg(p.pid, 15)
        p.wait()
    if git("rev-parse", "HEAD") != before:
        git("switch", "-q", *([was] if was else ["--detach", before]))
        git("reset", "-q", "--keep", before)
        parts.restart([part for part, pid in parts.pids().items() if pid != running.get(part)])
    _way_back().unlink(missing_ok=True)
    raise RuntimeError("".join(said).strip()[-400:] or f"tools/update.sh: exit code {p.returncode}")


def _way_back() -> Path:
    """What tools/update.sh leaves there until the new version has shown that it works: he runs it when he was switched off before
    that, at his next start."""
    return parts.REPO / ".git/way-back"


def _ill(wait_s: float = 0, but: list[str] = ()) -> list[str]:
    """The parts of him in which tools/health.py finds something wrong, but those that nobody waits for."""
    end = time.monotonic() + wait_s
    while (ill := [part for part in re.findall(r"^WRONG (\w+)", run(parts.python(), "tools/health.py", "--wait=0", check=False), re.M)
                   if part not in but]) and time.monotonic() < end:
        time.sleep(1)
    return ill


def _which_parts(ill: list[str]) -> list[str]:
    """That a program of his does not run says less than which part it is."""
    return [part for part in ill if part != "services"] or ill


def _my(part: str) -> str:
    return "one of my programs" if part == "services" else f"my {part}"


def _onto(branch: str) -> None:
    """tools/update.sh leaves him on a bare commit when it is told a commit. On his branch again, when it is where he is."""
    if branch and git("rev-parse", "-q", "--verify", f"refs/heads/{branch}", check=False) == git("rev-parse", "HEAD"):
        git("switch", "-q", branch)


def which_branch(want: str) -> str:
    """"the one with the voice" -> "claude/voice-wip". A commit is itself."""
    names = [n.removeprefix("origin/") for n in run("git", "for-each-ref", "--format=%(refname:short)", "--sort=-committerdate",
                                                    "refs/remotes/origin", "refs/heads").split() if n != "origin"]
    if want in names or git("rev-parse", "-q", "--verify", f"{want}^{{commit}}", check=False):
        return want
    words = set(re.findall(r"[a-z0-9]+", want.lower())) - shop.EMPTY - {"branch"}
    if found := [n for n in names if words and words <= set(re.findall(r"[a-z0-9]+", n.lower()))]:
        return found[0]
    raise RuntimeError(f"there is no branch {want}. The latest: {', '.join(dict.fromkeys(names[:6]))}")


# ---- to everybody ---------------------------------------------------------------------------------------------------


def publish_due() -> None:
    """Everything that has been at work for ten minutes, also what he did not get to before he was switched off."""
    for b in reversed(shop.builds()):
        if (b["state"] == "live" and not shop.public(b) and shop.settled(b) and not shop.alive(b)
                and time.time() - b.get("live_at", 0) >= KEEP_S - 1):
            publish(b["name"])


def publish(name: str) -> None:
    b = shop.load(name)
    new = b["live"][b.get("published", 0):]
    if not (why := push(commits(new), b) if _there(new) else "Git does not have it any more"):
        if (now := shop.update(name, unpublished=""))["state"] == "live" and shop.public(now):
            shop.update(name, state="kept")
        git("push", "-q", "origin", "--delete", f"teddy/{name}", check=False)
        with shop.lock(name, wait=False) as mine:
            if mine:  # nobody has another word on it just now
                git("branch", "-q", "-D", f"teddy/{name}", check=False)
        return
    shop.update(name, unpublished=_short(why))
    log.warning("%s stays with him: %s", name, why)
    told = shop.folder() / ".shut-out"
    if SHUT_OUT.search(why) and time.time() - kept(told, {"t": 0})["t"] > 86400:
        write(told, {"t": time.time()})
        bus.publish("warn", {"kind": "github", "text": "GitHub does not let me in, so what I build stays with me alone. Somebody has to "
                                                       "sign me in there again."}, src="workshop")


def push(commits: list[str], b: dict | None = None) -> str:
    """These commits on top of GitHub's main. What kept them from there. His own checkout stays as it is; the next update
    (tools/update.sh) brings both together. b: the build they are from, which somebody may take back meanwhile."""
    def through() -> str:
        if b and shop.load(b["name"])["live"][:len(b["live"])] != b["live"]:
            return "it has been taken back"
        if commits:
            git("push", "-q", "origin", "HEAD:main", cwd=tree)
        if b:
            shop.update(b["name"], published=len(b["live"]))
        return ""

    if not commits:
        return through()
    tree = shop.folder() / "trees" / ".publish"
    with shop.lock("publish"):
        why = "main goes on and on"
        for _ in range(4):
            try:
                git("fetch", "-q", "origin")
                git("worktree", "remove", "--force", str(tree), check=False)
                git("worktree", "prune", check=False)
                git("worktree", "add", "-q", "--detach", str(tree), "origin/main")
                for c in commits:
                    if git("cherry", "HEAD", c, f"{c}^", cwd=tree).startswith("-"):
                        continue  # it is there already
                    try:
                        git("cherry-pick", "--ff", c, cwd=tree)
                    except RuntimeError:
                        if why := _bring_together(tree, c):
                            return why
                with shop.lock("push"):
                    return through()
            except RuntimeError as e:
                why = str(e)
                if not re.search(r"rejected|fetch first|non-fast-forward", why):
                    return why
            finally:
                git("worktree", "remove", "--force", str(tree), check=False)
        return why


def _bring_together(tree: Path, commit: str) -> str:
    """Main has changed in the same places as this commit of his: an agent makes one of both. What keeps it from that."""
    env = {**SIGNS, "PYTHONPATH": str(tree / "src")}
    try:
        agents.work(f"`git cherry-pick {commit[:9]}` has stopped in this folder, because main has changed in the same places meanwhile. "
                    f"What the commit is for: {git('log', '-1', '--format=%B', commit)}\n\nBring both together, so that each still does "
                    "what it is for, then `git add` it and `git -c core.editor=true cherry-pick --continue`. Change nothing else.",
                    tree, timeout=1800, env=env, body=False)
    except models.NoModel as e:
        return f"main has changed in the same places, and nobody can bring both together now: {e}"
    if git("status", "--porcelain", cwd=tree) or (Path(git("rev-parse", "--absolute-git-dir", cwd=tree)) / "CHERRY_PICK_HEAD").exists():
        return "main has changed in the same places, and bringing both together did not work out"
    files = git("diff", "--name-only", "--no-renames", "HEAD^", "HEAD", cwd=tree).splitlines()
    return starts(tree, files, env) or slips.find(tree, files)
