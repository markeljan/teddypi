"""The work on one build, in a process of its own: `python -m teddypi.workshop run NAME` (shop.py starts it).

    a copy of his code, on a branch  ->  a coding agent builds it there (mind/agents.py: Codex, Claude Code ...)
    ->  a quick look: does all of it start? And does what protects him still work?
    ->  into his running code; the programs that use it start anew when nobody needs them; do they stay up?
    ->  he says that it is there, and whoever wanted it can try it. Meanwhile the few tests that are about it run
    ->  ten minutes later to GitHub's main, if nobody has taken it back

Only the tests with the mark "first" come before that: he stops, stays stopped, lets go when he is hot or falls. They take some
seconds, and only where they are about it. For what moves his joints, protects him or hears a stop he asks before it goes to work.
What is wrong goes back to the agent, and when that has not helped, once to the best one there is. What breaks him he takes back
by himself.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from teddypi.core import bus
from teddypi.core.files import keep as write
from teddypi.core.files import kept
from teddypi.mind import agents, models, myself
from teddypi.workshop import parts, shop
from teddypi.workshop.parts import NotNow, run

log = logging.getLogger("teddypi.workshop")
AT_ONCE = 2  # he builds so many things at the same time; the next one waits
TRIES = 3
BUILD_S = 7200  # the longest that he works on one thing
LOOK_S, TESTS_S = 90, 600  # what a check may take: what comes before somebody can try it, and its tests while they do
TESTS_AT_ONCE = 4  # most of them wait for his body in real time
WELL_S = 30  # every part of him works so soon after all of them have been started anew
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
LOCKED, LOCKED_TRIES = re.compile(r"Unable to create '([^']+\.lock)': File exists"), 40
UP = getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)  # it runs since he was switched on
TOO_BIG = 20_000_000  # bytes: GitHub takes no file above 100 MB, and he downloads a model when he first needs it
KEYS = re.compile(r"\b(?:sk-[\w-]{20,}|sk_[0-9a-f]{40,}|gh[pousr]_\w{30,}|github_pat_\w{30,}|AIza[\w-]{30,}|xox[abp]-[\w-]{20,}|"
                  r"AKIA[0-9A-Z]{16})\b|-----BEGIN [A-Z ]*PRIVATE KEY-----")
SHUT_OUT = re.compile(r"denied|authenti|\b40[13]\b|could not read|repository not found", re.I)  # GitHub, to one it does not know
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


def tests_about(tree: Path, files: list[str]) -> list[str]:
    """The few tests that are about these files: the changed ones, and of each module the two that speak of it the most."""
    out = [f for f in files if re.fullmatch(r"tests/test_\w+\.py", f) and (tree / f).exists()]
    texts = {t: t.read_text(errors="replace") for t in (tree / "tests").glob("test_*.py")}
    for f in files:
        if not (module := parts.module_of(f)) or parts.is_ability(f):
            continue
        package, _, name = f"{parts.overlay.PACKAGE}.{module}".rpartition(".")
        takes = re.compile(rf"\b{re.escape(package)}\.{name}\b|from {re.escape(package)} import (?:\([^)]*|[^\n]*)\b{name}\b")
        rows = sorted((-len(re.findall(rf"\b{name}\b", text)), t.name) for t, text in texts.items() if takes.search(text))
        out += [f"tests/{t}" for _, t in rows[:2]]
    for where, tests in CAREFUL.items():
        if any(f.startswith(where) for f in files):
            out += [t for t in tests if (tree / t).exists()]
    return list(dict.fromkeys(out))


def _python() -> str:
    return str(venv) if (venv := parts.REPO / ".venv/bin/python").exists() else sys.executable


def starts(tree: Path, files: list[str], env: dict[str, str]) -> str:
    """Does all of it start, in a process of its own? What does not, and which move nobody has checked."""
    modules = [m for f in files if (tree / f).exists() and (m := parts.module_of(f)) and not parts.is_ability(f)
               and not m.endswith("__main__")]
    moves = any(f.startswith(("data/moves/", "src/teddypi/motion/", "src/teddypi/lab/")) for f in files)
    if not (modules or moves or any(map(parts.is_ability, files))):
        return ""
    what = json.dumps([[f"{parts.overlay.PACKAGE}.{m}" for m in modules], any(map(parts.is_ability, files)), moves])
    code, said = _run([_python(), "-c", LOOK, what], tree, models.on_the_plan(**env), LOOK_S)
    if not (found := re.search(r"^LOOK (.*)$", said, re.M)):
        return f"It can't be read{'' if code is not None else ' within a minute and a half'}:\n{said[-3000:]}"
    return "\n\n".join(json.loads(found[1]))[:6000]


@contextlib.contextmanager
def _place(over: threading.Event) -> Iterator[None]:
    """Only so many at a time: an agent and the tests it runs take a few hundred MB each."""
    while True:
        for n in range(AT_ONCE):
            with shop.lock(f"place-{n}", wait=False) as mine:
                if mine:
                    yield
                    return
        if over.wait(1):
            raise Stopped


class Build:
    def __init__(self, name: str) -> None:
        self.name, self.b = name, shop.load(name)
        self.tree, self.branch = shop.folder() / "trees" / name, f"teddy/{name}"
        self.over = threading.Event()  # somebody has said stop
        self.agent = threading.Event()  # ends the agent that is at work, also when there is a new word for it
        self.given = self.b.get("given", 0)  # so many of the words somebody has added the agent knows
        self.tries = TRIES

    def update(self, **more) -> None:
        self.b = shop.update(self.name, **more)

    # ---- the whole way ----------------------------------------------------------------------------------------------

    def run(self) -> None:
        tidy()
        with self._watched():
            if self._round("", False):
                self.finish(KEEP_S)
            elif self.b["state"] == "live":  # a change of it came to nothing, and what he has of it still goes to everybody
                shop.spawn("finish", self.name)

    def finish(self, wait_s: float) -> None:
        """It is live, and somebody may be trying it already. Now the tests that are about it, and then it goes to everybody."""
        while wrong := self._late():
            if not self._round(f"It is in him and works, but its tests do not pass:\n\n{wrong}\n\nPut that right, and end as before.",
                               quiet=True):
                return
        if self._mine() and self.b["state"] == "live":
            self._remove()
            self.over.set()
            git("push", "-q", "-f", "origin", self.branch, check=False)  # to be seen on GitHub while it is tried
            time.sleep(wait_s)
            publish_due(wait_s)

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

    def _round(self, task: str, quiet: bool) -> bool:
        """From the wish, or what was wrong, to where it is live. False when it is not."""
        with shop.lock(self.name):
            try:
                return self._build(task, quiet)
            except Stopped:
                self.update(state=self._stays("stopped"))
            except models.NoModel as e:
                self._wait_for_an_agent(str(e))
            except (Failed, NotNow) as e:
                self._failed(str(e), quiet)
            except Exception as e:
                log.exception("%s", self.name)
                self._failed(f"something in my workshop broke: {type(e).__name__}: {str(e)[:200]}", quiet)
        return False

    def _stays(self, nothing: str) -> str:
        """Where it stands when he leaves it: what is in him of it stays there."""
        return nothing if not self.b["live"] else "kept" if shop.public(self.b) else "live"

    def _wait_for_an_agent(self, why: str) -> None:
        """His plans are used up, or a sign-in is over. The wish stays, and he goes on with it by himself (shop.go_on)."""
        log.warning("%s: %s", self.name, why)
        n = (self.b.get("lacks") or {"n": 0})["n"] + 1
        self.update(state=self._stays("needs"), lacks={"n": n, "t": time.time()})
        if n == 1:
            self._tell(False, waits=True, says=f"{shop.sentence(shop.called(self.b))} has to wait.",
                       why=shop.nobody() or "I go on with it in a minute.")

    def _watch(self) -> None:
        """Hears whoever says stop, or has another word for the agent."""
        while not self.over.wait(0.4):
            if shop._flag(self.name, "stop").exists():
                self.over.set()
            if self.over.is_set() or len(shop.load(self.name)["words"]) > self.given:
                self.agent.set()

    def _mine(self) -> bool:
        """Is nobody else at it by now? Another word on it, or taking it back, is a process of its own."""
        now = shop.load(self.name)
        return (now["state"], now["spawned"], now["live"]) == (self.b["state"], self.b["spawned"], self.b["live"])

    def _late(self) -> str:
        """The tests, while somebody is trying it already. What is wrong; "" also when that is nobody's business any more."""
        if self.b.get("tested"):
            return ""
        wrong = self._tests(self._last())
        if not self._mine():
            return ""
        self.tries -= 1
        self.update(tested=not wrong, unpublished=wrong[-600:])
        return wrong if self.tries > 0 else ""

    def _build(self, task: str, quiet: bool) -> bool:
        with _place(self.over):
            self.update(state="building", begun=time.time(), now="")
            there = self._first_by_hand() or self.b.get("redo")
            files = self._make(self._tree() or task or ("" if there else self._task()))
        while True:
            if question := self._question(files):
                self.update(state="asks", ask=question, asked=time.time())
                self._tell(True, asks=True, says=question)
                return False
            if not (task := self._put_right_by(self._go_live()) or self._more()):
                again = {"says": f"{shop.called(self.b)} is back in me."} if self.b.get("redo") else {}
                self.update(state="live", live_at=time.time(), redo=False)
                if not quiet:
                    self._tell(True, **again)
                return True
            with _place(self.over):
                self.update(state="building")
                files = self._make(task)

    def _make(self, task: str) -> list[str]:
        """The agent is at it until a quick look finds nothing wrong any more. The files it has changed. No task: they are there."""
        got = {}
        while True:
            if task:
                got = self._work(task)
                if got.get("ok") is False:
                    raise Failed(str(got.get("why") or got.get("says") or "it can't be done"))
                self.update(title=str(got.get("title") or self.b.get("title") or "")[:60], says=str(got.get("says") or "")[:400],
                            show=got["show"] if isinstance(got.get("show"), dict) else None)
            self.update(state="testing", tested=False)
            said = got.get("commit") or (self.b["wish"] if self._first_by_hand() else git("log", "-1", "--format=%s", self.branch)
                                         if self.b.get("redo") else self.b.get("title")) or "Something new"
            files = [] if (wrong := self._commit(str(said))) else self._files()
            wrong = wrong or self._wrong(files) or self._tests(files, first=True)
            if self.over.is_set():
                raise Stopped
            if not (task := self._put_right_by(wrong) or self._more()):
                self.update(tested=not files)
                return files
            self.update(state="building")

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

    def _perhaps(self) -> str:
        """Where to look first, which saves the agent some searching: what his papers and his code say in the words of the wish."""
        if self.b.get("task") or not (found := myself.find(self.b["wish"], 6, code=True)):
            return ""
        return ("\n\n<perhaps>\nFound by the words of the wish alone, so it may be beside the point:\n"
                + "\n".join(f"- {p.where}: {p.text[:140]}" for p in found) + "\n</perhaps>")

    def _more(self) -> str:
        """What somebody has added that the agent does not know yet."""
        new = shop.load(self.name)["words"][self.given:]
        self.given += len(new)
        out = "It was taken back, and is in your folder again. " if self.b.get("taken") and not self.b["live"] else ""
        return f"{out}His human says to that: {' '.join(new)}\n\nChange it accordingly, and end as before." if new else ""

    def _work(self, task: str) -> dict:
        end, before, job = time.monotonic() + BUILD_S, None, "code"
        if was := self.b.get("agent"):
            before = agents.Done(was["task"], str(self.tree), route=models._routes(was["route"])[0], session=was["session"],
                                 steps=was["steps"])
            if self.tries == 1:  # it has not found it, twice: the best one there is looks at it with fresh eyes
                before.route, job = None, "hard"
        while True:
            self.agent.clear()
            done = agents.work(task, self.tree, job, system=self._guide(), on_step=self._step, stop=self.agent, resume=before,
                               timeout=max(60.0, end - time.monotonic()), env=self._env(), body=False)
            self.update(given=self.given, lacks=None, agent={"task": self.b["wish"], "route": str(done.route), "session": done.session,
                                                 "steps": [*(before.steps if before else []), *done.steps][-agents.KEEPS:]})
            before = done
            if self.over.is_set():
                raise Stopped
            if not (task := self._more()):
                if not done.ok:
                    raise Failed("it is too big for me to build in one go")
                return answer(done.text)

    def _step(self, step: str) -> None:
        log.info("%s: %s", self.name, step)
        if m := re.match(r"NOW: *(.{3,160})", step):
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
        elif (was := self.b.get("taken")) and (self.b.get("redo") or not self.b["live"]):
            try:
                git("cherry-pick", f"{was[0]}..{was[1]}", cwd=self.tree)
            except RuntimeError as e:
                git("cherry-pick", "--abort", cwd=self.tree, check=False)
                return (f"This was in him, was taken back, and is to come back: {self.b['wish']}. His code has changed meanwhile in the same "
                        f"places. Run `git cherry-pick {was[0]}..{was[1]}` in your folder, bring both together and finish it:\n{e}")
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
        return git("diff", "--name-only", "--no-renames", self._base(), self.branch).splitlines()

    # ---- a quick look -----------------------------------------------------------------------------------------------

    def _wrong(self, files: list[str]) -> str:
        """What is wrong with it. "": nothing that he can find in a minute or two."""
        big = [f for f in files if (self.tree / f).is_file() and (self.tree / f).stat().st_size > TOO_BIG]
        if big:
            return f"{', '.join(big)} is too big for Git. Download it when it is first needed, into user_dir()."
        if key := leaks(git("diff", self._base(), self.branch)):
            return f"The repository is public, and there is {key} in what you wrote. Read keys from the environment."
        return starts(self.tree, files, self._env())

    def _tests(self, files: list[str], first: bool = False) -> str:
        """The few tests that are about it, or only what has to hold before it goes to work. What fails, alone too, and did not
        fail without it."""
        tests = [t for t in tests_about(self.tree, files) if not first or FIRST in (self.tree / t).read_text()]
        if not tests:
            return ""
        env, pytest = models.on_the_plan(**self._env()), [_python(), "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"]
        code, said = _run([*pytest, "-n", str(TESTS_AT_ONCE), "--dist", "worksteal", "--maxfail", "5", *(["-m", "first"] if first else []),
                           *tests], self.tree, env, LOOK_S if first else TESTS_S, self.over)
        if code in (0, 5) or code is None and not first or self.over.is_set():
            return ""
        if not (names := dict.fromkeys(re.findall(r"^(?:FAILED|ERROR) (.+?)(?: - .*)?$", said, re.M))):
            return f"The tests {'do not come to an end' if code is None else 'can not be run'}:\n{said[-3000:]}"

        def alone(name: str, tree: Path, src: Path) -> tuple[int | None, str]:
            return _run([*pytest, name], tree, env | {"PYTHONPATH": str(src)}, LOOK_S, self.over)

        bad = []
        with _without(self.b["live"] if self.b["state"] == "live" else []) as old:
            for name in names:
                code, said = alone(name, self.tree, self.tree / "src")
                if code and alone(name, old, old / "src")[0] != 1:  # 1: it fails without it too, 4: there was no such test yet
                    bad.append(said)
        return "A test fails:\n" + "\n\n".join(said[-3000:] for said in bad[:2]) if bad else ""

    def _last(self) -> list[str]:
        """The files of what went live last."""
        return git("diff", "--name-only", "--no-renames", *self.b["live"][-1]).splitlines() if self.b["live"] else []

    def _question(self, files: list[str]) -> str:
        """What he asks before it goes to work, because it is about what protects him. "": nothing to ask."""
        if self.b.get("yes"):
            return ""
        it = shop.sentence(shop.called(self.b))
        stops = [f for f in files if f.startswith(HEARS_STOP)]
        if stops and STOPS.search(git("diff", "-U0", self._base(), self.branch, "--", *stops)):
            return f"{it} is ready, but it changes how I stop. Shall I use it?"
        if any(f.startswith(tuple(CAREFUL)) for f in files):
            return f"{it} is ready. It changes the part of me that moves my joints and protects them. Shall I use it?"
        return ""

    # ---- into him ---------------------------------------------------------------------------------------------------

    def _go_live(self) -> str:
        """Into his running code. What is wrong with it there; then it is out again."""
        self.update(state="starting")
        while True:
            who = parts.who(self._files())
            if busy := parts.busy(who):
                self.update(waits_for={"teddyd": "body"}.get(busy[0], busy[0]))
                parts.wait_until_free(who, self.over)
                self.update(waits_for="")
            if self.over.is_set():
                raise Stopped
            with shop.lock("live"):
                if wrong := self._on_top_of(head := git("rev-parse", "HEAD")):
                    return wrong
                files = self._files()
                if not parts.busy(who := parts.who(files)):  # else somebody has begun to talk just now
                    return self._put_in(files, who, head)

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
        return self._wrong(self._files())

    def _put_in(self, files: list[str], who: list[str], head: str) -> str:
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
        self.update(live=[*self.b["live"], self.b["merging"]], merging=None, taken=None)
        return ""

    def _tell(self, ok: bool, **more) -> None:
        if self.b.get("by_hand") and not shop.load(self.name).get("left") and "undone" not in more:
            return  # whoever has changed it is waiting for it, and knows
        told = {"ok": ok, "name": self.name, "what": shop.called(self.b),
                "says": self.b.get("says") or "What I have changed in myself is at work now.",
                "show": self.b.get("show"), "asks": False, "waits": False, "why": ""} | more
        bus.publish("built", told | {"says": shop.sentence(told["says"])}, src="workshop")

    def _failed(self, why: str, quiet: bool = False) -> None:
        log.warning("%s: %s", self.name, why)
        self.update(state=self._stays("failed"), why=_short(why))
        if not quiet:
            it = shop.sentence(shop.called(self.b))
            self._tell(False, says=f"I could not change that. {it} is as it was." if self.b["live"] else f"{it} did not work out.",
                       why=why.partition("\n")[0][:300].rstrip(" :"))


# ---- his running code -----------------------------------------------------------------------------------------------


@contextlib.contextmanager
def _without(live: list) -> Iterator[Path]:
    """His code as it was before: in a folder of its own for a moment."""
    tree = shop.folder() / "trees" / f".before-{os.getpid()}"
    try:
        git("worktree", "add", "-q", "--detach", str(tree), live[-1][0] if live else "HEAD")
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
    trees, known = shop.folder() / "trees", {b["name"]: b for b in shop.builds()}
    branches = git("for-each-ref", "--format=%(refname:lstrip=3)", "refs/heads/teddy", check=False).splitlines()
    for name in {p.name for p in trees.glob("[!.]*")} | set(branches):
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
    if mine := {Path(f).parts[3].removesuffix(".py") for f in files if parts.is_ability(f)}:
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
            return it.finish(0)
        with shop.lock(name):
            it.update(yes=True, state="starting")
            try:
                it._put_right()
                if wrong := it._go_live():
                    return it._failed(wrong)
                it.update(state="live", why="", live_at=time.time())
                it._tell(True)
            except (Stopped, NotNow) as e:
                return it._failed(str(e) or "somebody has said stop")
        it.finish(KEEP_S)


def finish(name: str) -> None:
    """It was live when he was switched off: its tests, and the rest of the ten minutes."""
    it = Build(name)
    with it._watched():
        it.finish(max(0.0, KEEP_S - (time.time() - it.b.get("live_at", 0))))


def undo(name: str) -> None:
    """As it was before its last change."""
    b = shop.load(name)
    if b.get("branch"):
        return change_over(name, b["live"][-1][0], back=True)
    it, (before, after) = Build(name), b["live"][-1]
    files = git("diff", "--name-only", "--no-renames", before, after).splitlines()
    parts.wait_until_free(who := parts.who(files))
    with shop.lock("live"):
        with shop.lock("push"):  # is it on its way to GitHub just now? Then it goes back from there too
            b = shop.load(name)
            public, left = shop.public(b), b["live"][:-1]
            if git("rev-parse", "HEAD") == after and not public:
                git("reset", "-q", "--keep", before)
            else:
                try:
                    git("revert", "--no-edit", f"{before}..{after}")
                except RuntimeError:
                    git("revert", "--abort", check=False)
                    return shop.start(f"Take back what the commits {before[:9]}..{after[:9]} have built ({shop.called(b)}). What was "
                                      "built later stays") and None
            it.update(live=left, published=min(b.get("published", 0), len(left)), taken=[before, after], undone_at=time.time(), lacks=None)
            it.update(state=it._stays("undone"))
        with parts.alone(who):
            wrong = into_work(files, who, parts.pids())
        os.sync()
        git("push", "-q", "origin", "--delete", it.branch, check=False)
    it._tell(not wrong, undone=True, says=f"I have taken {shop.called(b)} back.", show=None, why=wrong[:600])
    if public:
        push(git("rev-list", "--reverse", f"{after}..HEAD").splitlines()[-len(git("rev-list", f"{before}..{after}").splitlines()):])


# ---- another version of all of him ----------------------------------------------------------------------------------


def change_over(name: str, want: str, back: bool = False) -> None:
    """tools/update.sh brings him there. A version that leaves him without his voice or his body he leaves again by himself."""
    it = Build(name)
    with shop.lock(name):
        it.update(state="starting", begun=time.time())
        try:
            git("fetch", "-q", "origin", check=False)
            if not back and (want := which_branch(want)) != "main":
                it.update(title=f"the branch {want.rpartition('/')[2]}")
            had, ill = [n for n, part in NEEDS.items() if parts.answers(part)], _ill()
            parts.wait_until_free([*NEEDS.values()])
            with shop.lock("live"):
                was, before = git("branch", "--show-current"), git("rev-parse", "HEAD")
                waits = _version(want, was, before)
                gone = [n for n in had if not parts.answers(NEEDS[n], parts.UP_S)]
                ill = [] if gone else _ill(WELL_S, but=ill)
                if gone := gone or [n for n in NEEDS if n in ill]:
                    _version(before, was, before)
                    _onto(was)
                    raise RuntimeError(f"my {gone[0]} does not come up with it")
                if back:
                    _onto(it.b.get("was", ""))
        except (RuntimeError, NotNow, subprocess.SubprocessError) as e:
            return it._failed(str(e))
        says = "I am back to what I was before" if back else f"I run {shop.called(it.b)} now"
        if ill:
            says += f", but something is wrong with my {' and my '.join(ill)}"
        if not back and not any((parts.REPO / "src").glob("*/workshop/builder.py")):  # whatever he was called then
            says += ". It is from before I could change myself, so tell me to update myself when I shall come back"
        it.update(state="undone" if back else "live", live_at=time.time(), live=[] if back else [[before, git("rev-parse", "HEAD")]],
                  was=was, published=1, says=f"{says}.", taken=back or None, **({"undone_at": time.time()} if back else {}))
        it._tell(True, undone=back)
    if git("branch", "--show-current") == "main":
        for branch in waits:
            with contextlib.suppress(ValueError):
                shop.bring_back(branch)


def take_in(name: str) -> None:
    """They want to keep the branch that he runs: it goes into his main version as one commit, he goes with it, and from there to
    GitHub. After that it is like anything else that he has built, and can be taken back."""
    it = Build(name)
    with it._watched(), shop.lock(name):
        runs, at = git("branch", "--show-current"), git("rev-parse", "HEAD")
        it.update(state="building", begun=time.time())
        try:
            main = it._beside_main(at)
            if wrong := it._wrong(it._files()):
                raise Failed(f"it does not work together with my main version: {wrong}")
            files = git("diff", "--name-only", "--no-renames", at, it.branch).splitlines()  # what is different for him
            it.update(state="starting")
            parts.wait_until_free(who := parts.who(files), it.over)
            with shop.lock("live"), parts.alone(who):
                before = parts.pids()
                git("switch", "-q", "-C", "main", it.branch)
                os.sync()
                if wrong := into_work(files, who, before):
                    git("switch", "-q", *([runs] if runs else ["--detach", at]))
                    into_work(files, who, parts.pids())
                    raise Failed(f"it does not work together with my main version: {wrong}")
        except (Failed, NotNow, RuntimeError, models.NoModel) as e:
            it.update(state="live")
            log.warning("%s: %s", name, e)
            return it._tell(False, says=f"I run {shop.called(it.b)}, and it is not in my main version yet.",
                            why=str(e).partition("\n")[0][:300])
        it.update(state="live", live_at=time.time(), live=[[main, git("rev-parse", "main")]], published=0, tested=True, branch="",
                  says=f"{shop.sentence(shop.called(it.b))} is in my main version now.")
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
    raise RuntimeError("".join(said).strip()[-400:] or f"tools/update.sh: exit code {p.returncode}")


def _ill(wait_s: float = 0, but: list[str] = ()) -> list[str]:
    """The parts of him in which tools/health.py finds something wrong, but those that nobody waits for."""
    end = time.monotonic() + wait_s
    while (ill := [part for part in re.findall(r"^WRONG (\w+)", run(_python(), "tools/health.py", "--wait=0", check=False), re.M)
                   if part not in but]) and time.monotonic() < end:
        time.sleep(1)
    return ill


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


def publish_due(after_s: float = KEEP_S) -> None:
    """Everything that has been live for so long, also what he did not get to before he was switched off."""
    for b in reversed(shop.builds()):
        if (b["state"] == "live" and not shop.public(b) and b.get("tested", True)
                and time.time() - b.get("live_at", 0) >= after_s - 1):
            publish(b["name"])


def publish(name: str) -> None:
    b = shop.load(name)
    commits = [c for before, after in b["live"][b.get("published", 0):]
               for c in git("rev-list", "--reverse", f"{before}..{after}").splitlines()]
    if not (why := push(commits, b)):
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
    return starts(tree, git("diff", "--name-only", "--no-renames", "HEAD^", "HEAD", cwd=tree).splitlines(), env)
