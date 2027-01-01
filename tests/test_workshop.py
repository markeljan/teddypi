"""He builds something into himself: a stand-in for the coding agent, everything else as it is, with a GitHub in a folder."""

import errno
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from teddypi import workshop
from teddypi.core import bus, settings
from teddypi.mind import agents, models
from teddypi.mind.memory import memory
from teddypi.teddyd.client import TeddydClient
from teddypi.voice.client import VoiceClient
from teddypi.workshop import builder, parts, shop, slips

HERE = Path(__file__).parents[1]
WHISTLE = '''"""Whistling."""
from teddypi.abilities import ability


@ability
def whistle(tune: str = "happy") -> str:
    """Whistle a tune."""
    return f"a {tune} one"
'''
SLIPS = '''"""What breaks once he gets there stands before a "!", all else is as it may be."""
import json
import cv2
from teddypi.core import bus
from teddypi.core.client import BodyClient


def look(him: BodyClient, far: float) -> str:
    fast, why = far < 1, ""
    if fast:
        name = "a"
    try:
        him.look(tilt=far)
        lost = False
    except RuntimeError as e:
        why, over, lost = str(e), True, True
    cv2.nothing_of_this_is_known()
    him.lok()  # !
    json.dumpz({})  # !
    bus.publsh("x")  # !
    _round(far, 2)  # !
    return (name if fast else why) + str(lost) + str(over)  # !


def _round(far: float) -> float:
    try:
        from teddypi.core import not_there_yet
    except ImportError:
        not_there_yet = None
    try:
        return round(far)
    except ValueError:
        kept = 0
    return kept or not_there_yet or _helper(far)  # !


class Walk:
    def on(self) -> None:
        from teddypi.core.client import BodyKlient  # !
        self.further()  # !
        if hasattr(self, "when_there"):
            self.when_there()
'''
SAYS = {"ok": True, "title": "my whistle", "commit": "Whistles", "says": "I can whistle now.", "show": {"ability": "whistle"}}


looks = pytest.mark.skipif(not Path(sys.executable).with_name("ty").exists(), reason="ty is not here: uv sync")


class World:
    """GitHub, his running code, and an agent who does what the test says."""

    def __init__(self, root: Path) -> None:
        self.github, self.his, self.started, self.up = root / "github.git", root / "his", [], {"voice": 1, "teddyd": 2}
        self.told, self.behind = [], []  # what the agent has heard, while somebody waited for it and afterwards
        self.uses: dict[str, set[str]] = {}  # part -> modules that it has read
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.github)], check=True)
        shutil.copytree(HERE / "src", self.his / "src", ignore=shutil.ignore_patterns("__pycache__", "vendor", "static"))
        (self.his / "tests").mkdir()
        (self.his / ".gitignore").write_text("__pycache__/\n.env\n")
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(self.github))
        self.commit("first")
        self.git("push", "-q", "-u", "origin", "main")

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return builder.git(*args, cwd=cwd or self.his)

    def commit(self, message: str, cwd: Path | None = None, **files: str) -> str:
        for name, text in files.items():
            path = (cwd or self.his) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "-m", message, cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def public(self, path: str) -> str | None:
        try:
            return self.git("show", f"main:{path}", cwd=self.github)
        except RuntimeError:
            return None

    def has(self, path: str) -> bool:
        return (self.his / path).exists()

    def agent(self, *turns, behind=()) -> None:
        """What the agent does each time it is asked: files, or a function of the folder; then what it says at the end. After that
        it finds nothing to do any more. behind: the same for what nobody waits for."""
        todo, later = iter(turns), iter(behind)

        def work(task, cwd, job="code", **how):
            quiet = "Nobody waits for you any more" in task
            (self.behind if quiet else self.told).append((task, how | {"job": job}))
            files, says = next(later if quiet else todo, ({}, SAYS))
            done = agents.Done(task, str(cwd), route=models.Route("codex", "gpt", "low"), session="s1", ok=True, steps=["wrote it"])
            if callable(files):
                done.ok = files(Path(cwd), how) is not False
            else:
                for name, text in files.items():
                    (Path(cwd) / name).parent.mkdir(parents=True, exist_ok=True)
                    (Path(cwd) / name).write_text(text)
            done.text = says if isinstance(says, str) else f"Here it is:\n{json.dumps(says)}"
            return done
        agents.work = work


def connect(world: World, monkeypatch) -> list[threading.Thread]:
    """His workshop works on this copy of him, and nothing really starts anew. Returns whoever is at work."""
    monkeypatch.setattr(agents, "work", None)
    monkeypatch.setattr(models, "decide", lambda *_, **__: {"size": {"small": 0.0}})
    monkeypatch.setattr(parts, "REPO", world.his)
    monkeypatch.setattr(builder, "KEEP_S", 0.05)
    monkeypatch.setattr(parts, "STEADY_S", 0.0)
    monkeypatch.setattr(parts, "UP_S", 1.0)
    monkeypatch.setattr(parts, "pids", lambda: dict(world.up))
    monkeypatch.setattr(parts, "_free", lambda part, quiet=False: True)
    monkeypatch.setattr(parts.overlay, "tell", lambda uses=(), **_: [
        {"part": p, "pid": pid, "uses": [m for m in uses if m in world.uses.get(p, ())], "values": {}, "wrong": [], "places": []}
        for p, pid in world.up.items()])

    def systemctl(what, unit="", check=True):
        if what == "restart":
            world.started.append(unit)
            world.up[unit.removeprefix("teddypi-")] += 100
        return ""
    monkeypatch.setattr(parts, "systemctl", systemctl)
    threads = []

    def spawn(what, name):
        shop.update(name, spawned=time.time())
        shop._flag(name, "stop").unlink(missing_ok=True)
        it = {"run": lambda: builder.Build(name).run(), "branch": lambda: builder.change_over(name, shop.load(name)["branch"])}.get(
            what, lambda: getattr(builder, what)(name))
        threads.append(threading.Thread(target=it, daemon=True))
        threads[-1].start()
    monkeypatch.setattr(shop, "spawn", spawn)
    return threads


@pytest.fixture
def teddy(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("needs git")
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    world = World(tmp_path)
    threads = connect(world, monkeypatch)
    with bus.subscribe("built") as world.built:
        yield world
        for t in threads:
            t.join(20)


def until(what, seconds: float = 15.0):
    end = time.monotonic() + seconds
    while not (got := what()):
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.02)
    return got


def test_from_a_wish_to_a_new_ability_that_is_live_and_public(teddy):
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    got = workshop.start("Whistle when I come in", said="human: can you whistle?")
    assert got == {"name": "whistle-come", "says": "I am on it, and I tell you when it works."}
    ev = teddy.built.get(20).data
    assert ev == {"ok": True, "name": "whistle-come", "what": "my whistle", "says": "I can whistle now.", "show": {"ability": "whistle"},
                  "asks": False, "waits": False, "why": ""}
    assert teddy.has("src/teddypi/abilities/whistle.py") and not teddy.started  # nothing of him starts anew for that
    task, how = teddy.told[0]
    assert "Whistle when I come in" in task and "human: can you whistle?" in task and how["body"] is False
    assert "src/teddypi/abilities/" in how["system"] and str(teddy.his) in how["system"] and "{repo}" not in how["system"]
    assert "- src/teddypi/abilities/__init__.py:1: " in task  # where to look first
    until(lambda: shop.load("whistle-come")["state"] == "kept")
    assert not teddy.behind  # it is small, and nothing else speaks of it
    assert teddy.public("src/teddypi/abilities/whistle.py") and teddy.git("log", "-1", "--format=%an %s", "main", cwd=teddy.github) == "Teddy Whistles"
    assert "I can whistle now." in workshop.status()
    assert [says for _, says in workshop.news(time.time() - 60)] == ["My whistle: I can whistle now."] and not workshop.news(time.time())
    assert teddy.git("rev-parse", "HEAD") == teddy.git("rev-parse", "main", cwd=teddy.github)  # the same commit: nothing to bring together


def test_what_does_not_work_goes_back_to_the_agent(teddy):
    bad = WHISTLE.replace("from teddypi.abilities import ability", "from teddypi.abilities import abillity")
    teddy.agent(({"src/teddypi/abilities/whistle.py": bad}, SAYS), ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"]
    assert "cannot import name 'abillity'" in teddy.told[1][0] and teddy.told[1][1]["resume"].session == "s1"


@looks
def test_a_slip_that_no_start_shows_is_found_before_anybody_gets_there(teddy):
    """His map of the room turned him all around, and then there was none: `ended` was there only when something had gone wrong."""
    bad = WHISTLE.replace("    return", "    try:\n        tune = tune.strip()\n    except ValueError:\n        ended = True\n"
                                        "    if ended:\n        return \"\"\n    return")
    teddy.agent(({"src/teddypi/abilities/whistle.py": bad}, SAYS),
                ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS | {"tried": "whistled it once, and it was a happy one"}))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"]
    assert "whistle.py:12: `ended` is set in an `except` alone" in teddy.told[1][0]
    assert "whistled it once" in workshop.status()


@looks
def test_what_breaks_only_when_he_gets_there(tmp_path):
    (tmp_path / "src/teddypi/core").mkdir(parents=True)
    for name in ("core/client.py", "core/bus.py"):
        shutil.copy(HERE / "src/teddypi" / name, tmp_path / "src/teddypi" / name)
    (tmp_path / "src/teddypi/walk.py").write_text(SLIPS)
    found = {int(line) for line in re.findall(r"^src/teddypi/walk\.py:(\d+): ", slips.find(tmp_path, ["src/teddypi/walk.py"]), re.M)}
    assert found == {n for n, line in enumerate(SLIPS.splitlines(), 1) if line.endswith("# !")}


@looks
def test_nothing_of_him_breaks_when_he_gets_there():
    assert slips.find(HERE, [str(f.relative_to(HERE)) for f in (HERE / "src/teddypi").rglob("*.py")]) == ""


def test_after_three_tries_he_says_so_and_is_as_he_was(teddy):
    before = teddy.git("rev-parse", "HEAD")
    teddy.agent(*[({"src/teddypi/core/bus.py": f"import nothing_{n}\n"}, SAYS) for n in range(3)])
    workshop.start("a new bus")
    ev = teddy.built.get(30).data
    assert not ev["ok"] and "again and again" in ev["why"] and teddy.git("rev-parse", "HEAD") == before and not teddy.started
    # the last time the best one there is, with fresh eyes
    assert [(how["job"], how["resume"] and str(how["resume"].route)) for _, how in teddy.told] == [
        ("code", None), ("code", "codex:gpt:low"), ("hard", "None")]
    assert "did not work out" in workshop.status()


def test_the_agent_says_that_it_cannot_be_done(teddy):
    teddy.agent(({}, {"ok": False, "title": "flying", "why": "I would need wings for that."}))
    workshop.start("fly")
    assert teddy.built.get(20).data["why"] == "I would need wings for that."


def test_a_program_that_uses_it_starts_anew_and_what_breaks_it_is_taken_back(teddy, monkeypatch):
    before = teddy.git("rev-parse", "HEAD")
    teddy.uses["voice"] = {"mind.soul"}
    soul = (teddy.his / "src/teddypi/mind/soul.py").read_text()
    seen = []

    def started(who, was):
        seen.append((list(who), (teddy.his / "src/teddypi/mind/soul.py").read_text() != soul))
        return "teddypi-voice breaks off again and again" if len(seen) == 1 else ""
    monkeypatch.setattr(parts, "started", started)
    teddy.agent(({"src/teddypi/mind/soul.py": soul + "\nA = 1\n"}, SAYS), ({"src/teddypi/mind/soul.py": soul + "\nA = 2\n"}, SAYS))
    workshop.start("another soul")
    assert teddy.built.get(30).data["ok"]
    assert seen == [(["voice"], True), (["voice"], False), (["voice"], True)] and teddy.started == ["teddypi-voice"] * 3
    assert "breaks off again and again" in teddy.told[1][0] and teddy.git("rev-parse", "HEAD~1") == before


QUIET = """import pytest
from teddypi.workshop import parts


def test_he_waits_until_nobody_talks():
    assert parts.QUIET_S == {quiet}


def test_wrong_without_it_too():
    assert False


def test_something_else():
    assert parts.UP_S > 0
"""


def test_what_nobody_waits_for_comes_when_it_is_at_work(teddy, monkeypatch):
    """The tests that expect what was before, and the papers: a second turn of the agent, while they try it."""
    where, paper = "src/teddypi/workshop/parts.py", "docs/HOW_I_WORK.md"
    code = (teddy.his / where).read_text()
    teddy.commit("So far", **{"tests/test_waiting.py": QUIET.format(quiet="6.0"), paper: "I wait for 6 seconds of quiet."})
    teddy.git("push", "-q", "origin", "main")
    before, seen = teddy.git("rev-parse", "HEAD"), []
    monkeypatch.setattr(parts, "_free", lambda part, quiet=False: seen.append((part, quiet)) or True)
    monkeypatch.setattr(parts, "started", lambda who, before: "")
    teddy.uses["voice"] = {"workshop.parts"}
    less = code.replace("QUIET_S = 6.0", "QUIET_S = 2.0")
    teddy.agent(({where: less}, SAYS | {"commit": "He waits less"}), behind=[
        ({"tests/test_waiting.py": QUIET.format(quiet="2.0"), paper: "I wait for 2 seconds of quiet.",
          where: less.replace("nobody has said anything for so long", "quiet for so long")},
         {"ok": True, "title": "the papers", "commit": "Papers and tests know that he waits less", "says": "It is written down."})])
    workshop.start("Wait less")
    assert teddy.built.get(20).data["ok"] and not teddy.behind and teddy.started == ["teddypi-voice"]  # they can try it now
    assert workshop.status() == "My whistle is in me: I can whistle now."
    until(lambda: shop.load("wait-less")["state"] == "kept", 60)
    task, how = teddy.behind[0]
    assert "assert 2.0 == 6.0" in task and "docs/HOW_I_WORK.md" in task and how["resume"].session == "s1"
    assert "test_he_waits_until" in task and "test_wrong_without_it_too, " not in task
    assert teddy.built.get(0.1) is None and workshop.status() == "My whistle is in me: I can whistle now."  # nobody has to hear of that
    assert teddy.started == ["teddypi-voice"] and set(seen) == {("voice", False)}  # and nothing starts anew for a comment
    assert "2 seconds" in teddy.public(paper) and "== 2.0" in teddy.public("tests/test_waiting.py")
    assert teddy.git("log", "-2", "--format=%s", "main", cwd=teddy.github) == "Papers and tests know that he waits less\nHe waits less"
    workshop.undo()  # both of it: for them it is one thing
    assert teddy.built.get(20).data["undone"] and teddy.git("diff", before) == "" and shop.load("wait-less")["live"] == []
    until(lambda: "6 seconds" in teddy.public(paper))
    clear_away("wait-less")
    workshop.redo()
    assert teddy.built.get(20).data["ok"] and "2 seconds" in (teddy.his / paper).read_text() and "2.0" in (teddy.his / where).read_text()
    until(lambda: "2 seconds" in teddy.public(paper), 60)
    assert len(teddy.told) == len(teddy.behind) == 1 and teddy.git("log", "-1", "--format=%s") == "He waits less"


def test_what_he_has_promised_for_the_next_minute_comes_first(monkeypatch):
    """A new start would make an alarm late, and take the countdown from them."""
    monkeypatch.setattr(VoiceClient, "status", lambda self: {"engaged": False, "session": "off"})
    monkeypatch.setattr(TeddydClient, "state", lambda self, **_: {"busy": False, "torque_on": []})
    for due_in, waits in ((3600, []), (30, ["teddyd", "voice"]), (-5, ["teddyd", "voice"]), (-60, [])):
        tea = memory().note("the tea is ready", "promise", due=time.time() + due_in)
        assert parts.busy(["teddyd", "lab", "voice"]) == waits
        memory().end([tea])
    memory().note("drink something", "promise", due=time.time() + 30, every="2 minutes")  # he would never get to it
    assert not parts.busy(["teddyd", "lab", "voice"])


def test_in_something_big_he_looks_for_his_own_mistakes(teddy, monkeypatch):
    """While they try it, and without a word. It does not end what it is at just now."""
    path, big = "src/teddypi/abilities/whistle.py", WHISTLE + "# and one more tune\n" * builder.BIG
    waits, over = [], threading.Event()
    monkeypatch.setattr(parts, "_free", lambda part, quiet=False: waits.append((part, quiet)) or over.is_set())
    teddy.agent(({path: big}, SAYS), behind=[({path: big.replace("a {tune} one", "one {tune} tune")}, SAYS | {"commit": "Says what it was"})])
    name = workshop.start("Whistle whatever I like")["name"]
    assert teddy.built.get(20).data["ok"] and not waits
    until(lambda: waits, 30)
    assert set(waits) == {("abilities/whistle", True)} and "a {tune} one" in (teddy.his / path).read_text()
    over.set()
    until(lambda: shop.load(name)["state"] == "kept")
    (task, how), = teddy.behind
    assert "Look for your own mistakes" in task and "docs/HOW_I_WORK.md" not in task and "These tests fail" not in task
    assert "one {tune} tune" in teddy.public(path) and teddy.built.get(0.1) is None and not teddy.started


TWICE = """from teddypi.workshop import parts


def test_that_names_it():
    assert parts.QUIET_S == {one}


def test_that_gets_there_by_another_way():
    assert max(value for name, value in vars(parts).items() if name.startswith("QUIET")) == {other}
"""


def test_what_the_first_tests_find_is_put_right_before_the_others_run(teddy):
    where, tests = "src/teddypi/workshop/parts.py", "tests/test_twice.py"
    teddy.commit("So far", **{tests: TWICE.format(one="6.0", other="6.0")})
    teddy.git("push", "-q", "origin", "main")
    code = (teddy.his / where).read_text()
    teddy.agent(({where: code.replace("QUIET_S = 6.0", "QUIET_S = 2.0")}, SAYS),
                behind=[({tests: TWICE.format(one="2.0", other=other)}, SAYS) for other in ("6.0", "2.0")])
    workshop.start("Wait less")
    until(lambda: shop.load("wait-less")["state"] == "kept", 60)
    first, then = (task for task, _ in teddy.behind)
    assert "test_that_names_it" in first and "by_another_way" not in first
    assert "test_that_names_it" not in then and "by_another_way" in then


def test_a_further_word_ends_what_nobody_waits_for(teddy):
    where = "src/teddypi/workshop/parts.py"
    code = (teddy.his / where).read_text()

    def tidies(folder, how):
        assert how["stop"].wait(20)
        return False
    teddy.agent(({where: code.replace("QUIET_S = 6.0", "QUIET_S = 2.0")}, SAYS), ({where: code.replace("QUIET_S = 6.0", "QUIET_S = 3.0")}, SAYS),
                behind=[(tidies, ""), ({"docs/HOW_I_WORK.md": "3 seconds"}, SAYS)])
    workshop.start("Wait less")
    teddy.built.get(20)
    until(lambda: teddy.behind, 30)
    assert workshop.more("a second longer") == "Good, I change that."
    assert teddy.built.get(20).data["ok"] and "QUIET_S = 3.0" in (teddy.his / where).read_text() and "a second longer" in teddy.told[1][0]
    until(lambda: shop.load("wait-less")["state"] == "kept", 60)
    assert teddy.public("docs/HOW_I_WORK.md") and len(teddy.behind) == 2 and shop.load("wait-less")["behind"] == [2]
    workshop.undo()  # the second longer, and what was written about it
    teddy.built.get(20)
    assert "QUIET_S = 2.0" in (teddy.his / where).read_text() and not teddy.has("docs/HOW_I_WORK.md")


def test_taken_back_while_he_still_tidies_up_behind_it(teddy):
    where, before = "src/teddypi/workshop/parts.py", teddy.git("rev-parse", "HEAD")
    code = (teddy.his / where).read_text()

    def tidies(folder, how):
        (folder / "docs").mkdir(exist_ok=True)
        (folder / "docs/HOW_I_WORK.md").write_text("2 seconds")
        return not how["stop"].wait(20)
    teddy.agent(({where: code.replace("QUIET_S = 6.0", "QUIET_S = 2.0")}, SAYS), behind=[(tidies, SAYS)])
    workshop.start("Wait less")
    teddy.built.get(20)
    until(lambda: teddy.behind, 30)
    assert workshop.undo() == "I take it back."
    assert teddy.built.get(20).data["undone"] and teddy.git("rev-parse", "HEAD") == before
    time.sleep(1)
    assert teddy.git("rev-parse", "HEAD") == before and shop.load("wait-less")["state"] == "undone" and "= 6.0" in teddy.public(where)


ELBOW = """from teddypi.motion import neck


def test_how_far():
    assert neck.RANGE["pan"][1] == {far}
"""


def test_a_new_default_needs_no_agent(teddy, monkeypatch):
    """It is at work before his code says so, nothing starts anew for it, and it goes back out as one thing with the setting."""
    neck, heard = "src/teddypi/motion/neck.py", []
    far = settings.find("neck sideways")[0]["value"]
    os.symlink(HERE / "data", teddy.his / "data")
    before = teddy.commit("So far", **{"tests/test_far.py": ELBOW.format(far=far), "docs/NECK.md": f"The neck goes {far} degrees sideways."})
    teddy.git("push", "-q", "origin", "main")
    teddy.uses["voice"], tell = {"motion.neck"}, parts.overlay.tell
    monkeypatch.setattr(parts.overlay, "tell", lambda made=None, **how: heard.append(made) if made else tell(**how))
    monkeypatch.setattr(settings.bus, "recent", lambda *_, **__: [])
    teddy.agent(behind=[({"tests/test_far.py": ELBOW.format(far=35), "docs/NECK.md": "The neck goes 35 degrees sideways."}, SAYS)])
    got = settings.change("neck sideways", 35, default=True)
    assert got["is"] == 35 and got["show"] == "look_left" and got["default"].startswith("It goes into my code")
    assert settings.find("neck sideways")[0]["value"] == 35  # and that at once
    name = "neck-sideways-35-degrees"
    until(lambda: shop.load(name)["live"] or shop.load(name)["state"] == "failed")
    assert "35" in subprocess.run(["grep", "RANGE = ", neck], cwd=teddy.his, capture_output=True, text=True).stdout
    assert teddy.git("log", "-1", "--format=%s", shop.load(name)["live"][0][1]) == \
        f"Neck sideways is 35 degrees by default now, before it was {far} degrees"
    until(lambda: shop.load(name)["state"] == "kept", 60)
    task = teddy.behind[0][0]
    assert not teddy.told and "he has written that into his code by himself" in task and f"assert 35.0 == {far}" in task
    assert "docs/NECK.md:1: The neck goes" in task and "35" in teddy.public("docs/NECK.md") and not workshop.news(0)
    assert not teddy.started and teddy.built.get(0.1) is None and heard == [{"motion.neck:RANGE.pan.1": 35, "motion.neck:RANGE.pan.0": -35}]
    with pytest.raises(ValueError, match="neck sideways is a setting"):
        workshop.more("a bit further", name)
    assert settings.undo()["is"] == far and settings.find("neck sideways")[0]["value"] == far  # at once too
    until(lambda: shop.load(name)["state"] == "undone")
    until(lambda: heard[-1] == {"motion.neck:RANGE.pan.1": far, "motion.neck:RANGE.pan.0": -far})
    assert teddy.git("diff", before) == ""
    until(lambda: not settings.overlay.saved()["now"])  # nothing is set any more, as before
    until(lambda: f"{far} degrees" in teddy.public("docs/NECK.md"))
    assert workshop.redo() == "I put it back in." and settings.find("neck sideways")[0]["value"] == 35
    until(lambda: shop.load(f"{name}-2")["live"])
    assert workshop.undo() in ("I take it back.", "I have stopped, and I am as I was.")
    assert settings.find("neck sideways")[0]["value"] == far


def test_a_part_that_breaks_off_is_seen_at_once(teddy, monkeypatch):
    monkeypatch.setattr(parts, "UP_S", 20)
    monkeypatch.setattr(parts, "systemctl", lambda *a, **_: "activating\n1" if a[0] == "show" else "")
    t0 = time.monotonic()
    assert "teddypi-voice does not come up with this code" in parts.started(["voice"], dict(teddy.up)) and time.monotonic() - t0 < 2


def test_nobody_is_working_on_his_body_while_it_starts_anew(teddy, monkeypatch, tmp_path):
    monkeypatch.setenv("TEDDYPI_ROBOT_LOCK", str(tmp_path / "robot.lock"))
    with parts.alone(["teddyd"]) as mine, parts.alone(["teddyd"], wait_s=0) as again, parts.alone(["voice"], wait_s=0) as other:
        assert mine and not again and other
    with parts.alone(["teddyd"], wait_s=0) as mine:
        assert mine


def test_undo_at_once_and_when_everybody_has_it(teddy, monkeypatch):
    monkeypatch.setattr(builder, "KEEP_S", 1.0)
    before = teddy.git("rev-parse", "HEAD")
    teddy.agent(*[({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS)] * 2)
    workshop.start("whistle")
    teddy.built.get(20)
    assert workshop.undo() == "I take it back."
    ev = teddy.built.get(20).data
    assert ev["undone"] and ev["ok"] and teddy.git("rev-parse", "HEAD") == before and "taken my whistle back" in workshop.status()
    assert not workshop.news(0)
    workshop.start("whistle again")
    teddy.built.get(20)
    workshop.keep()  # and not a little later
    until(lambda: shop.load("whistle-again")["state"] == "kept")
    assert teddy.public("src/teddypi/abilities/whistle.py")
    workshop.undo()
    assert teddy.built.get(20).data["undone"] and not teddy.has("src/teddypi/abilities/whistle.py")
    until(lambda: teddy.public("src/teddypi/abilities/whistle.py") is None)


@pytest.mark.parametrize("writes", [True, False])
def test_on_a_full_card_he_says_that_he_could_not(teddy, monkeypatch, writes):
    """Until January 1, 2027 he said that he was on it, and nobody ever heard of it again."""
    left, write = [shop.ROOM], shop.write

    def no_room(path, data):
        if not left[0] and not writes and (shop.folder() / "trees/whistle").exists():
            raise OSError(errno.ENOSPC, "No space left on device", str(path))
        write(path, data)

    def fills_it(folder, how):
        (folder / "src/teddypi/abilities/whistle.py").write_text(WHISTLE)
        left[0] = 0
    monkeypatch.setattr(shop.shutil, "disk_usage", lambda _: SimpleNamespace(free=left[0]))
    monkeypatch.setattr(shop, "write", no_room)
    teddy.agent((fills_it, SAYS), ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    ev = teddy.built.get(20).data
    assert not ev["ok"] and ev["why"].startswith("there is no room left on my memory card")
    assert shop.load("whistle")["state"] == "failed" and not teddy.has("src/teddypi/abilities/whistle.py")
    for word in (workshop.start, workshop.more):
        with pytest.raises(ValueError, match="no room left"):
            word("whistle louder")
    got = settings.change("wander time", 20, default=True)
    assert got["is"] == 20 and got["default"].startswith("It is set, but it does not get into my code: there is no room")
    workshop.branch("main")
    assert "no room left" in teddy.built.get(20).data["why"] and not shop.mends("whistle")

    left[0] = shop.ROOM
    workshop.more("whistle louder")
    assert teddy.built.get(20).data["ok"] and teddy.has("src/teddypi/abilities/whistle.py")
    assert ("Build this into him: whistle" in teddy.told[1][0]) != writes  # without the copy whoever begins anew hears all of it
    left[0] = shop.LITTLE
    monkeypatch.setattr(builder.Build, "_alone", lambda it, real=builder.Build._alone: left.__setitem__(0, 0) or real(it))
    assert workshop.undo() == "I take it back."
    ev = teddy.built.get(20).data
    assert ev["says"] == "I could not take my whistle back." and "no room left" in ev["why"]
    assert teddy.has("src/teddypi/abilities/whistle.py")


def test_what_keeps_him_from_taking_it_back_he_says(teddy, monkeypatch):
    def no_quiet_moment(*_):
        raise parts.NotNow("I did not have a quiet moment for it")
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    teddy.built.get(20)
    monkeypatch.setattr(parts, "wait_until_free", no_quiet_moment)
    assert workshop.undo() == "I take it back."
    ev = teddy.built.get(20).data
    assert not ev["ok"] and not ev["undone"] and ev["says"] == "I could not take my whistle back." and "a quiet moment" in ev["why"]
    assert teddy.has("src/teddypi/abilities/whistle.py") and not shop.load("whistle")["leaves"]


@pytest.fixture
def renamed(teddy, tmp_path):
    """He has built a whistle while main went on, so its commit has another name on GitHub, and since an update he runs that one."""
    subprocess.run(["git", "clone", "-q", str(teddy.github), str(other := tmp_path / "other")], check=True)
    teddy.commit("somebody else", cwd=other, README="hello")
    teddy.git("push", "-q", "origin", "main", cwd=other)
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS),
                (lambda folder, how: (folder / "src/teddypi/abilities/whistle.py").unlink(), SAYS | {"says": "I no longer whistle."}),
                ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"]
    until(lambda: shop.load("whistle")["state"] == "kept" and not shop.alive(shop.load("whistle") | {"spawned": 0}))
    teddy.git("fetch", "-q")
    teddy.git("reset", "-q", "--hard", "origin/main")
    return teddy


def test_half_a_year_later_he_still_takes_it_back(renamed):
    shop.catch_up()
    for log in filter(Path.is_file, (renamed.his / ".git/logs").rglob("*")):
        log.write_text(re.sub(r"> \d+ ", f"> {time.time() - 180 * 86400:.0f} ", log.read_text()))
    renamed.git("gc", "-q", "--prune=now")
    workshop.undo("whistle")
    assert renamed.built.get(20).data["undone"] and not renamed.has("src/teddypi/abilities/whistle.py") and len(renamed.told) == 1
    until(lambda: renamed.public("src/teddypi/abilities/whistle.py") is None)


def test_on_a_new_card_git_does_not_have_what_he_built(renamed):
    renamed.git("reflog", "expire", "--expire=now", "--all")
    renamed.git("gc", "-q", "--prune=now")
    assert workshop.undo("whistle") == "I take it back."
    assert renamed.built.get(20).data["says"] == "I no longer whistle." and not renamed.has("src/teddypi/abilities/whistle.py")
    assert "Take my whistle out again: he had built it for the wish \"whistle\"" in renamed.told[1][0]
    assert shop.load("whistle")["state"] == "undone" and not shop.load("whistle")["leaves"]
    workshop.redo("whistle")
    assert renamed.built.get(20).data["ok"] and renamed.has("src/teddypi/abilities/whistle.py") and "build it anew" in renamed.told[2][0]


def test_a_change_of_what_everybody_has_gets_there_too(teddy):
    where, state = "src/teddypi/abilities/whistle.py", lambda: shop.file("whistle").exists() and shop.load("whistle")["state"]
    teddy.agent(({where: WHISTLE}, SAYS), ({where: WHISTLE.replace("happy", "sad")}, SAYS), ({}, {"ok": False, "why": "I have one mouth"}))
    workshop.start("whistle")
    until(lambda: state() == "kept")
    workshop.more("a sad one")
    until(lambda: "sad" in teddy.public(where) and state() == "kept")
    workshop.more("in four parts")
    until(lambda: len(teddy.told) == 3 and state() == "kept")  # what is in him of it stays, and everybody has that
    assert shop.load("whistle")["why"] == "I have one mouth" and "sad" in teddy.public(where)
    workshop.undo()
    until(lambda: "happy" in teddy.public(where) and state() == "kept")
    with pytest.raises(ValueError, match="the last change of my whistle is out already. Only if they want more of it out: name='whistle'"):
        workshop.undo()
    workshop.undo("whistle")
    until(lambda: teddy.public(where) is None and state() == "undone")
    assert not teddy.has(where)


def test_what_is_live_gets_to_everybody_although_a_change_of_it_failed(teddy, monkeypatch):
    monkeypatch.setattr(builder, "KEEP_S", 0.5)
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS), (lambda *_: time.sleep(1.2), {"ok": False, "why": "I have one mouth"}))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"]
    workshop.more("in four parts")  # and he is still at that when it would have gone to GitHub
    assert not teddy.built.get(20).data["ok"]
    until(lambda: shop.load("whistle")["state"] == "kept")
    assert teddy.public("src/teddypi/abilities/whistle.py")


def test_what_protects_him_waits_for_a_yes(teddy):
    guard = (teddy.his / "src/teddypi/teddyd/leash.py").read_text()
    teddy.agent(({"src/teddypi/teddyd/leash.py": guard + "\nFAR = 1\n"}, SAYS))
    name = workshop.start("longer cables")["name"]
    ev = teddy.built.get(20).data
    assert ev["asks"] and "Shall I use it?" in ev["says"] and "FAR" not in (teddy.his / "src/teddypi/teddyd/leash.py").read_text()
    with shop.lock(name):
        shop.update(name, spawned=0)
    shop.catch_up()  # he was switched off before anybody had answered
    assert teddy.built.get(5).data == ev
    with pytest.raises(ValueError, match="nobody has answered yet"):
        workshop.keep()
    bus.publish("heard", {"text": "what a day", "to_me": False})
    with pytest.raises(ValueError, match="nobody has answered yet"):
        workshop.keep()
    time.sleep(0.35)
    bus.publish("heard", {"text": "yes, do it"})
    assert workshop.keep() == "Then I use it from now on."
    assert teddy.built.get(20).data["ok"] and "FAR" in (teddy.his / "src/teddypi/teddyd/leash.py").read_text()


HOW_FAR = """import os
import pytest
from teddypi.teddyd import leash


@pytest.mark.first
def test_he_stops():
    assert leash.FAR < 9


def test_as_far_as_agreed():
    assert leash.FAR == 2


def test_wrong_without_it_too():
    assert False


def test_wrong_when_others_run_beside_it():
    assert "PYTEST_XDIST_WORKER" not in os.environ
"""


def test_what_protects_him_is_tested_before_and_the_rest_while_somebody_tries_it(teddy):
    where = "src/teddypi/teddyd/leash.py"
    code = (teddy.his / where).read_text()
    teddy.commit("So far", **{where: code + "\nFAR = 2\n", "tests/test_teddyd.py": HOW_FAR})
    teddy.git("push", "-q", "origin", "main")
    far = [({where: f"{code}\nFAR = {n}\nNEAR = 1\n"}, SAYS) for n in (10, 3, 2)]
    teddy.agent(*far[:2], behind=far[2:])
    workshop.start("longer cables")
    assert teddy.built.get(30).data["asks"] and len(teddy.told) == 2
    assert "assert 10 < 9" in teddy.told[1][0] and "as_far_as_agreed" not in teddy.told[1][0]
    time.sleep(0.35)
    bus.publish("heard", {"text": "yes, do it"})
    workshop.keep()
    assert teddy.built.get(20).data["ok"] and "FAR = 3" in (teddy.his / where).read_text() and len(teddy.told) == 2
    until(lambda: shop.load("longer-cables")["state"] == "kept", 40)
    assert len(teddy.told) == 2 and "assert 3 == 2" in teddy.behind[0][0] and "test_wrong" not in teddy.behind[0][0]
    assert "FAR = 2\nNEAR" in teddy.public(where)


def test_he_asks_about_how_he_stops_in_particular(teddy):
    engine = (teddy.his / "src/teddypi/companion/engine.py").read_text()
    teddy.agent(({"src/teddypi/companion/engine.py": engine + "\nSTOP_LATER_S = 1\n"}, SAYS))
    workshop.start("stop later")
    assert "changes how I stop" in teddy.built.get(20).data["says"]


def test_another_word_while_he_is_at_it_and_after(teddy):
    def waits(folder, how):
        assert how["stop"].wait(10)
        return False
    teddy.agent((waits, ""), ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS),
               ({"src/teddypi/abilities/whistle.py": WHISTLE.replace("happy", "sad")}, SAYS))
    workshop.start("whistle")
    until(lambda: teddy.told)
    assert workshop.more("a bit louder") == "Good, I build it like that."
    assert teddy.built.get(20).data["ok"] and "a bit louder" in teddy.told[1][0] and teddy.told[1][1]["resume"].session == "s1"
    assert workshop.more("and a sad one", "my whistle") == "Good, I change that."
    assert teddy.built.get(20).data["ok"] and "and a sad one" in teddy.told[2][0] and "a bit louder" not in teddy.told[2][0]
    assert "sad" in (teddy.his / "src/teddypi/abilities/whistle.py").read_text() and len(shop.load("whistle")["live"]) == 2
    workshop.undo()  # only the last change
    teddy.built.get(20)
    assert "happy" in (teddy.his / "src/teddypi/abilities/whistle.py").read_text()


def test_he_clears_away_what_nobody_goes_on_with(teddy):
    for name, state in (("taken-back", "undone"), ("failed", "failed"), ("forgotten", "")):
        teddy.git("worktree", "add", "-q", "-B", f"teddy/{name}", str(shop.folder() / "trees" / name))
        if state:
            shop.write(shop.file(name), {"name": name, "wish": name, "state": state, "t": 0, "live": [], "words": []})
    teddy.git("branch", "own/123")
    builder.tidy()
    assert [p.name for p in (shop.folder() / "trees").iterdir()] == ["failed"]
    assert teddy.git("branch", "--format=%(refname:short)").splitlines() == ["main", "own/123", "teddy/failed"]


@pytest.mark.parametrize("wish, called, name", [
    ("Be a metronome: click at the beats per minute that I name, for thirty seconds if I say nothing", "Be a metronome", "metronome"),
    ("Okay Teddy. Please learn to tell the time!", "Please learn to tell the time", "tell-time"),
    ("Beep every 2.5 seconds", "Beep every 2.5 seconds", "beep-2-5-seconds"), ("Hey! Do it", "Hey! Do it", "something"),
    ("map the rooms around you and remember where everything is that somebody could ask for",
     "map the rooms around you and remember where everything is", "map-rooms-around-remember")])
def test_what_he_calls_a_wish(tmp_path, monkeypatch, wish, called, name):
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path))
    assert shop.called({"wish": wish}) == f'"{called}"' and shop._name(wish) == name
    assert shop.called({"wish": wish, "title": "my metronome"}) == "my metronome"


def test_which_one_they_mean(teddy, monkeypatch):
    monkeypatch.setattr(builder, "KEEP_S", 9)
    go = threading.Event()
    teddy.agent((lambda folder, how: go.wait(10), SAYS), ({"src/teddypi/abilities/hum.py": WHISTLE.replace("whistle", "hum")},
                                                       {**SAYS, "title": "my hum"}))
    workshop.start("whistle")
    until(lambda: teddy.told)
    workshop.start("hum")
    assert teddy.built.get(20).data["what"] == "my hum" and "at work on \"whistle\"" in workshop.status()
    assert workshop.undo() == "I take it back."  # what they have just seen, and not what he is at
    assert teddy.built.get(20).data["says"] == "I have taken my hum back." and not teddy.has("src/teddypi/abilities/hum.py")
    with pytest.raises(ValueError, match="my hum is out already. Only if they want \"whistle\" out as well: name='whistle'"):
        workshop.undo()  # said twice, and meant once
    assert workshop.undo("whistle") == "I have stopped, and I am as I was."
    go.set()
    until(lambda: shop.load("whistle")["state"] == "stopped")
    with pytest.raises(ValueError, match="my hum is out already, and nothing else"):
        workshop.undo()


def clear_away(name: str) -> None:
    """Some time later, when he builds something else."""
    until(lambda: shop.lock(name, wait=False).__enter__())
    shop.update(name, spawned=0)
    builder.tidy()
    assert not (shop.folder() / "trees" / name).exists()


def test_in_again_what_was_taken_back(teddy, monkeypatch):
    file, before = "src/teddypi/abilities/whistle.py", teddy.git("rev-parse", "HEAD")
    with pytest.raises(ValueError, match="nothing of that kind"):
        workshop.redo()
    teddy.agent(({file: WHISTLE}, SAYS), (lambda folder, how: (folder / file).write_text(WHISTLE.replace("happy", "sad")) > 0, SAYS))
    monkeypatch.setattr(builder, "KEEP_S", 9)
    workshop.start("whistle")
    teddy.built.get(20)
    workshop.undo()
    assert teddy.built.get(20).data["undone"] and not teddy.has(file) and teddy.git("rev-parse", "HEAD") == before
    assert workshop.redo() == "I put it back in."
    ev = teddy.built.get(20).data
    assert ev["ok"] and ev["says"] == "My whistle is back in me." and teddy.has(file) and len(teddy.told) == 1  # nobody builds it again
    workshop.keep()
    until(lambda: shop.load("whistle")["state"] == "kept")
    assert teddy.public(file) and teddy.git("log", "-1", "--format=%s") == "Whistles"
    workshop.undo()  # also from GitHub, and once more in again, and there too
    assert teddy.built.get(20).data["undone"] and not teddy.has(file)
    until(lambda: teddy.public(file) is None)
    clear_away("whistle")
    assert workshop.more("but a sad one") == "Good, I change that."  # they want it after all, in another form
    assert teddy.built.get(20).data["ok"] and '"sad"' in (teddy.his / file).read_text()
    assert "It was taken back, and is in your folder again. His human says to that: but a sad one" in teddy.told[1][0]
    workshop.keep()
    until(lambda: '"sad"' in (teddy.public(file) or ""))


def test_in_again_where_his_code_has_changed_meanwhile(teddy, monkeypatch):
    monkeypatch.setattr(builder, "KEEP_S", 1.0)
    file, code = "src/teddypi/mind/soul.py", (teddy.his / "src/teddypi/mind/soul.py").read_text()

    def bring_together(folder, how):
        assert "<<<<" not in (folder / file).read_text()
        (folder / file).write_text(code + "\nA = 1\nB = 2\n")
    teddy.agent(({file: code + "\nA = 1\n"}, SAYS), (bring_together, SAYS))
    workshop.start("another soul")
    teddy.built.get(20)
    workshop.undo()
    teddy.built.get(20)
    teddy.commit("somebody else", **{file: code + "\nB = 2\n"})
    teddy.git("push", "-q", "origin", "main")
    clear_away("another-soul")
    workshop.redo()
    assert teddy.built.get(20).data["ok"] and (teddy.his / file).read_text().endswith("A = 1\nB = 2\n")
    assert "His code has changed meanwhile in the same places" in teddy.told[1][0]
    until(lambda: (teddy.public(file) or "").endswith("A = 1\nB = 2"))


def test_stop(teddy):
    teddy.agent((lambda folder, how: not how["stop"].wait(10), ""))
    workshop.start("whistle")
    until(lambda: teddy.told)
    teddy.told[0][1]["on_step"]("NOW: I am making the tune.")
    assert "I am making the tune." in workshop.status()
    assert workshop.undo() == "I have stopped, and I am as I was."
    until(lambda: shop.load("whistle")["state"] == "stopped")
    assert not teddy.has("src/teddypi/abilities/whistle.py")


def test_two_at_a_time(teddy):
    go = threading.Event()
    teddy.agent(*[(lambda folder, how: go.wait(10), SAYS)] * 3)
    names = [workshop.start(f"whistle number {n}")["name"] for n in ("one", "two")]
    until(lambda: len(teddy.told) == 2)
    third = workshop.start("whistle number three")
    assert "as soon as I am through with" in third["says"]
    time.sleep(0.2)
    assert len(teddy.told) == 2 and shop.load(third["name"])["state"] == "waiting" and names[0] != names[1]
    go.set()
    for _ in range(3):
        assert teddy.built.get(20).data["ok"]  # nothing has changed, and that may be right: a setting did it


def test_one_that_waits_for_a_quiet_moment_does_not_keep_the_others(teddy, monkeypatch):
    teddy.uses["voice"], neck = {"motion.neck"}, "src/teddypi/motion/neck.py"
    talks = [True]
    monkeypatch.setattr(parts, "_free", lambda part, quiet=False: part != "voice" or not talks)
    monkeypatch.setattr(parts, "started", lambda who, before: "")
    monkeypatch.setattr(builder, "AT_ONCE", 1)
    code = (teddy.his / neck).read_text()
    teddy.agent(({neck: code + "\nLONG = 1\n"}, {**SAYS, "title": "my neck"}), ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("a longer neck")
    until(lambda: shop.file("longer-neck").exists() and shop.load("longer-neck").get("waits_for"))
    assert workshop.wait("longer-neck") == "My neck works. I am just putting it into me. It is only waiting for my voice to be free."
    workshop.start("whistle")
    assert teddy.built.get(20).data["what"] == "my whistle" and (teddy.his / neck).read_text() == code
    talks.clear()
    assert teddy.built.get(20).data["what"] == "my neck" and "LONG" in (teddy.his / neck).read_text()
    assert teddy.has("src/teddypi/abilities/whistle.py") and teddy.started == ["teddypi-voice"]


def test_he_has_gone_on_meanwhile(teddy):
    def writes(folder, how):
        teddy.commit("something else", **{"src/teddypi/abilities/hum.py": WHISTLE.replace("whistle", "hum")})
        (folder / "src/teddypi/abilities/whistle.py").write_text(WHISTLE)
    teddy.agent((writes, SAYS))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"] and teddy.has("src/teddypi/abilities/hum.py") and teddy.has("src/teddypi/abilities/whistle.py")
    until(lambda: shop.load("whistle")["state"] == "kept")
    assert teddy.public("src/teddypi/abilities/whistle.py") and not teddy.public("src/teddypi/abilities/hum.py")  # that is not his to publish


def test_the_same_place_was_changed_by_somebody_else(teddy):
    def writes(folder, how):
        teddy.commit("first", **{"src/teddypi/abilities/whistle.py": WHISTLE.replace("happy", "gay")})
        (folder / "src/teddypi/abilities/whistle.py").write_text(WHISTLE)

    def joins(folder, how):
        with pytest.raises(RuntimeError):
            teddy.git("rebase", re.search(r"git rebase (\w+)", teddy.told[1][0])[1], cwd=folder)
        (folder / "src/teddypi/abilities/whistle.py").write_text(WHISTLE.replace("happy", "gay or happy"))
        teddy.git("add", "-A", cwd=folder)
        teddy.git("-c", "core.editor=true", "rebase", "--continue", cwd=folder)
    teddy.agent((writes, SAYS), (joins, SAYS), (lambda folder, how: False, ""))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"] and "gay or happy" in (teddy.his / "src/teddypi/abilities/whistle.py").read_text()
    until(lambda: "did not work out" in shop.load("whistle").get("unpublished", ""))  # GitHub does not have the first one
    assert teddy.public("src/teddypi/abilities/whistle.py") is None and shop.load("whistle")["state"] == "live"


def test_what_one_of_his_minds_has_changed_by_hand(teddy):
    (teddy.his / "src/teddypi/abilities/whistle.py").write_text(WHISTLE)
    (teddy.his / "notes.txt").write_text("not a part of it")
    name = workshop.start("Whistles", by_hand=True)["name"]
    assert workshop.wait(name, 20) == "\"Whistles\" is in me: it works." and not teddy.told
    assert teddy.git("log", "-1", "--format=%s") == "Whistles" and teddy.git("status", "--porcelain") == "?? notes.txt"
    (teddy.his / "src/teddypi/abilities/whistle.py").write_text("import nothing_of_that_name\n")
    assert "No module named 'nothing_of_that_name'" in workshop.wait(workshop.start("Whistles better", by_hand=True)["name"], 20)
    assert "nothing_of_that_name" in (teddy.his / "src/teddypi/abilities/whistle.py").read_text()  # it is still there to go on with
    assert teddy.built.get(0.1) is None  # whoever has changed it knows how it went
    teddy.git("checkout", "-q", "--", ".")
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE + "# softer\n"}, SAYS))
    workshop.more("softer", name)  # from here on an agent goes on with it
    assert teddy.built.get(20).data["ok"] and "one of his own minds has written it" in teddy.told[0][0] and "softer" in teddy.told[0][0]


def test_what_was_changed_by_hand_and_breaks_him_waits_on_its_branch(teddy, monkeypatch):
    teddy.uses["voice"] = {"motion.neck"}
    monkeypatch.setattr(parts, "started", lambda who, before: "teddypi-voice does not come up with this code." if len(teddy.started) == 1 else "")
    code = (teddy.his / "src/teddypi/motion/neck.py").read_text()
    (teddy.his / "src/teddypi/motion/neck.py").write_text(code + "\nLONG = 1\n")
    name = workshop.start("A longer neck", by_hand=True)["name"]
    said = workshop.wait(name, 20)
    assert "does not come up" in said and f"git cherry-pick -n teddy/{name}" in said
    assert (teddy.his / "src/teddypi/motion/neck.py").read_text() == code and teddy.started == ["teddypi-voice"] * 2
    teddy.git("cherry-pick", "-n", f"teddy/{name}")
    assert "LONG" in (teddy.his / "src/teddypi/motion/neck.py").read_text()


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_he_goes_on_after_he_was_switched_off(teddy, monkeypatch):
    def off(folder, how):
        sys.exit()  # his process is gone in the middle of it
    teddy.agent((off, ""), ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    until(lambda: teddy.told)
    shop.update("whistle", spawned=0)
    until(lambda: not shop.alive(shop.load("whistle")))
    assert "broke off" in workshop.status("whistle")
    shop.catch_up()
    assert teddy.built.get(20).data["ok"] and until(lambda: teddy.public("src/teddypi/abilities/whistle.py"))

    teddy.commit("He hums", **{"src/teddypi/abilities/hum.py": WHISTLE.replace("whistle", "hum")})  # half in: nobody knows of it yet
    head, before = teddy.git("rev-parse", "HEAD"), teddy.git("rev-parse", "HEAD^")
    teddy.git("branch", "teddy/hum")
    shop.write(shop.file("hum"), shop.load("whistle") | {"name": "hum", "state": "starting", "live": [], "merging": [before, head],
                                                         "published": False, "spawned": 0, "by_hand": True, "wish": "He hums"})
    shop.catch_up()
    until(lambda: shop.load("hum")["state"] == "kept")
    assert shop.load("hum")["live"][0][0] == before and teddy.public("src/teddypi/abilities/hum.py") and teddy.git("status", "--porcelain") == ""

    with monkeypatch.context() as while_he_talks:
        while_he_talks.setattr(parts, "wait_until_free", lambda *_: sys.exit())
        assert workshop.undo("hum") == "I take it back."
        time.sleep(0.3)
        with shop.lock("hum"):
            shop.update("hum", spawned=0)
    assert teddy.has("src/teddypi/abilities/hum.py")
    shop.catch_up()
    assert teddy.built.get(20).data["undone"] and not teddy.has("src/teddypi/abilities/hum.py")
    shop.catch_up()
    assert teddy.built.get(0.2) is None


def test_main_has_changed_in_the_same_places(teddy, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(teddy.github), str(other)], check=True)
    teddy.commit("somebody else", cwd=other, **{"src/teddypi/abilities/whistle.py": WHISTLE.replace("happy", "sad")})
    teddy.git("push", "-q", "origin", "main", cwd=other)

    def joins(folder, how):
        (folder / "src/teddypi/abilities/whistle.py").write_text(WHISTLE.replace("happy", "sad or happy"))
        teddy.git("add", "-A", cwd=folder)
        teddy.git("-c", "core.editor=true", "cherry-pick", "--continue", cwd=folder)
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS), (joins, "done"))
    workshop.start("whistle")
    until(lambda: shop.file("whistle").exists() and shop.load("whistle")["state"] == "kept")
    assert "sad or happy" in teddy.public("src/teddypi/abilities/whistle.py") and "What the commit is for: Whistles" in teddy.told[1][0]


def test_no_key_and_nothing_huge_gets_into_a_public_repository(teddy):
    (teddy.his / ".env").write_text("NAME=x\nELEVENLABS_API_KEY='abcdef0123456789'\n")
    assert builder.leaks("+key = 'abcdef0123456789'") == "the value of ELEVENLABS_API_KEY"
    assert builder.leaks("+token = 'ghp_" + "a" * 36 + "'") and not builder.leaks("-key = 'abcdef0123456789'\n+x = 1")
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE + "KEY = 'abcdef0123456789'\n"}, SAYS),
               ({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"] and "The repository is public" in teddy.told[1][0] and "abcdef" not in teddy.told[1][0]


def test_main_has_gone_on_and_he_publishes_on_top_of_it(teddy, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(teddy.github), str(other)], check=True)
    teddy.commit("somebody else", cwd=other, README="hello")
    teddy.git("push", "-q", "origin", "main", cwd=other)
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    until(lambda: shop.file("whistle").exists() and shop.load("whistle")["state"] == "kept")
    assert teddy.public("README") == "hello" and teddy.public("src/teddypi/abilities/whistle.py") and not teddy.has("README")


def test_without_github_it_stays_with_him(teddy):
    teddy.git("remote", "set-url", "origin", str(teddy.his / "nowhere"))
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    assert teddy.built.get(20).data["ok"]
    assert "nowhere" in until(lambda: shop.load("whistle").get("unpublished")) and shop.load("whistle")["state"] == "live"


def test_a_github_that_does_not_know_him(teddy):
    (teddy.github / "hooks").mkdir(exist_ok=True)
    hook = teddy.github / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\necho 'Permission denied to this key' >&2\nexit 1\n")
    hook.chmod(0o755)
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    with bus.subscribe("warn") as warns:
        workshop.start("whistle")
        assert "sign me in there again" in warns.get(20).data["text"]
        builder.publish("whistle")
        assert warns.get(0.2) is None and shop.load("whistle")["state"] == "live"  # once a day is enough


def test_the_lock_of_a_git_that_was_switched_off_and_of_one_that_is_at_work(teddy):
    lock = teddy.his / ".git/index.lock"
    lock.touch()
    os.utime(lock, (1e9, 1e9))  # from before he was switched on
    teddy.commit("goes on", **{"a.txt": "a"})
    lock.touch()
    threading.Timer(0.6, lock.unlink).start()
    t0 = time.monotonic()
    teddy.commit("waits", **{"a.txt": "b"})
    assert time.monotonic() - t0 > 0.5 and teddy.git("log", "-2", "--format=%s").split() == ["waits", "goes", "on"]
    assert builder.git("no-such-thing", check=False) == ""
    with pytest.raises(RuntimeError, match="no-such-thing"):
        builder.git("no-such-thing")


def test_which_tests_are_about_a_file():
    got = builder.tests_about(HERE, ["src/teddypi/motion/neck.py", "tests/test_proto.py", "src/teddypi/abilities/whistle.py", "soul.md"])
    assert got[0] == "tests/test_proto.py" and "tests/test_neck.py" in got and len(got) <= 3
    assert builder.tests_about(HERE, ["src/teddypi/abilities/room_map/walls.py"]) == ["tests/test_room_map.py"]
    assert builder._spoken_of("src/teddypi/motion/neck.py") and not builder._spoken_of("NEWS.md")  # which needs no second turn
    assert {"tests/test_teddyd.py", "tests/test_emulator.py"} <= set(builder.tests_about(HERE, ["src/teddypi/teddyd/leash.py"]))


def test_what_speaks_of_the_change_is_tested_first(tmp_path):
    """A test that only drives through it says so in the end, and one that names what is different says it at once."""
    (tmp_path / "tests").mkdir()
    uses = "from teddypi.motion import neck\n\n\n"
    for name, text in {"test_a.py": uses + "def test_far():\n    assert neck.RANGE\n\n\ndef test_other():\n    assert neck.Neck\n",
                       "test_b.py": "def test_said():\n    assert find('neck sideways')\n", "test_c.py": "def test_c():\n    pass\n",
                       "test_d.py": uses + "def test_d():\n" + "    neck.Neck(neck)\n" * 9}.items():
        (tmp_path / "tests" / name).write_text(text)
    names = {"RANGE", "neck sideways"}
    tests = builder.tests_about(tmp_path, ["src/teddypi/motion/neck.py", builder.LISTED], names)
    assert set(tests[:2]) == {"tests/test_a.py", "tests/test_b.py"} and tests[2:] == ["tests/test_d.py"]
    assert set(builder.speaking_of(tmp_path, tests, names)) == {"tests/test_a.py::test_far", "tests/test_b.py::test_said"}


def test_something_small_goes_to_the_quick_agents(teddy, monkeypatch):
    """Somebody waits for it. What has several parts goes to those who think longer, and so does all when nobody can say."""
    likely = {"Whistle": lambda: 0.5, "Map the room": lambda: 0.2, "Juggle": lambda: 1 / 0}
    monkeypatch.setattr(models, "decide", lambda about, questions, timeout: {
        "size": {"small": next(p for wish, p in likely.items() if f'"{wish}"' in about)()}})
    for wish in likely:
        teddy.agent(({"src/teddypi/abilities/whistle.py": f"{WHISTLE}\n# {wish}\n"}, SAYS))
        workshop.start(wish)
        assert teddy.built.get(20).data["ok"]
    assert [how["job"] for _, how in teddy.told] == ["small", "code", "code"]


def test_what_is_different_has_a_name(teddy):
    neck, bus_py = "src/teddypi/motion/neck.py", "src/teddypi/core/bus.py"
    was = teddy.git("rev-parse", "HEAD")
    code, talks = (teddy.his / neck).read_text(), (teddy.his / bus_py).read_text()
    listed = (teddy.his / builder.LISTED).read_text()
    now = teddy.commit("more", **{neck: code + "\nLONGER = 3\n\n\ndef stretch():\n    return LONGER\n",
                                  bus_py: '# another comment\n"""Other words."""' + talks.split('"""', 2)[2],
                                  builder.LISTED: listed.replace("  usual: ", "  usual:  ").replace("neck sideways:", "neck to the side:")})
    assert builder.new_names([[was, now]]) == {"LONGER", "stretch", "neck sideways", "neck to the side"}
    assert set(builder.new_in([[was, now]])) == {neck, builder.LISTED}  # nothing starts anew for words about it


def test_a_branch_by_a_few_words(teddy):
    for name in ("claude/voice-wip", "claude/new-walk"):
        teddy.git("branch", name)
    assert builder.which_branch("the new walk") == "claude/new-walk" and builder.which_branch("main") == "main"
    with pytest.raises(RuntimeError, match="there is no branch flying"):
        builder.which_branch("flying")


OTHER_VERSION = """#!/bin/sh
[ ! -e moving ] || { echo "Not now: he is moving or his motors are on." >&2; exit 1; }
before=$(git rev-parse --short HEAD)
git switch -q "$1" 2> /dev/null || git switch -q --detach "$1"
[ ! -e no-network ] || { echo "uv: no network" >&2; exit 1; }
[ ! -e misfit ] || echo "His own changes do not fit the new version. They wait on the branch own/abc:"
echo "$before -> $(git rev-parse --short HEAD). To go back: tools/update.sh $before"
sleep 60
"""
HEALTH = """import os
print("WRONG camera     nothing comes from it")
print("WRONG lab        nobody answers" if os.path.exists("lame") else "ok    lab")
print("WRONG voice      breaks off again and again" if os.path.exists("dumb") else "ok    voice")
"""


def test_he_runs_another_branch_and_comes_back(teddy, monkeypatch):
    back = []
    monkeypatch.setattr(shop, "bring_back", back.append)
    monkeypatch.setattr(parts, "answers", lambda part, wait_s=0: part != "voice" or not teddy.has("deaf"))
    monkeypatch.setattr(builder, "WELL_S", 0.1)
    (teddy.his / "tools").mkdir()
    (teddy.his / "tools/update.sh").write_text(OTHER_VERSION)
    (teddy.his / "tools/update.sh").chmod(0o755)
    main = teddy.commit("The way there", **{"tools/health.py": HEALTH, "misfit": ""})
    for branch, file in {"new-walk": "walk", "new-lab": "lame", "new-voice": "deaf", "newer-voice": "dumb", "no-network": "no-network"}.items():
        teddy.git("switch", "-q", "-c", f"teddy/{branch}", "main")
        teddy.commit(branch, **{file: ""})
    teddy.git("switch", "-q", "-c", "teddy/older", "main")
    teddy.git("rm", "-qr", "src/teddypi/workshop")
    teddy.commit("from before he could change himself")
    teddy.git("switch", "-q", "main")

    def goes(where: str) -> dict:
        assert "gone for a moment" in workshop.branch(where)["says"]
        return teddy.built.get(20).data
    ev = goes("the new walk")
    assert ev["ok"] and ev["says"] == "I run the branch new-walk now." and teddy.has("walk")  # his camera was out before
    assert teddy.git("branch", "--show-current") == "teddy/new-walk" and "I run the branch new-walk now" in workshop.status()
    workshop.undo()
    ev = teddy.built.get(20).data
    assert ev["undone"] and "back to what I was" in ev["says"] and not teddy.has("walk")
    assert teddy.git("branch", "--show-current") == "main" and teddy.git("rev-parse", "HEAD") == main
    with pytest.raises(ValueError, match="nothing of that kind"):
        workshop.more("quicker")  # a branch is nothing that he has built just now
    until(lambda: back == ["own/abc"])  # what he had built and what does not fit any more, once he is on his main version again
    assert "gone for a moment" in workshop.redo() and teddy.built.get(20).data["ok"] and teddy.has("walk")

    assert goes("new lab")["says"] == "I run the branch new-lab now, but something is wrong with my lab."
    assert goes("main")["says"] == "I run my newest version now." and workshop.keep() == "It stays."
    assert "tell me to update myself" in goes("older")["says"] and goes("main")["ok"]
    for branch, why in (("new voice", "my voice does not come up with it"), ("newer voice", "my voice does not come up with it"),
                        ("no network", "uv: no network"), ("flying", "there is no branch")):
        ev = goes(branch)
        assert not ev["ok"] and why in ev["why"] and teddy.git("branch", "--show-current") == "main", ev
        assert teddy.git("rev-parse", "HEAD") == main and "did not work out" in ev["says"]
    (teddy.his / "moving").touch()
    assert "Not now" in goes("new walk")["why"]


NEWEST = OTHER_VERSION.replace('git switch -q "$1" 2> /dev/null || git switch -q --detach "$1"', """touch .git/way-back
if [ "$1" = main ]; then git switch -q main && git merge -q --ff-only origin/main; else git switch -q --detach "$1"; fi""")


@pytest.fixture
def newest(teddy, monkeypatch):
    """GitHub's main goes on: `newest(steady="")` is a version with that file. Then he gets it, unasked or not, and this is what
    becomes of it."""
    monkeypatch.setattr(parts, "answers", lambda part, wait_s=0: part != "voice" or not teddy.has("deaf"))
    monkeypatch.setattr(builder, "WELL_S", 0.1)
    monkeypatch.setattr(builder, "SURE_S", 0.1)
    monkeypatch.setattr(shop, "bring_back", lambda branch: None)
    (teddy.his / "tools").mkdir()
    (teddy.his / "tools/update.sh").write_text(NEWEST)
    (teddy.his / "tools/update.sh").chmod(0o755)
    teddy.commit("The way there", **{"tools/health.py": HEALTH})
    teddy.git("push", "-q", "origin", "main")
    other = teddy.his.parent / "other"
    teddy.git("clone", "-q", str(teddy.github), str(other), cwd=teddy.his.parent)

    def goes_on(**files: str) -> str:
        teddy.commit(f"With {' and '.join(files)}", cwd=other, **files)
        teddy.git("push", "-q", "origin", "main", cwd=other)
        return teddy.git("rev-parse", "HEAD", cwd=other)

    def gets(to: str, **how) -> dict:
        name = shop.branch("main", to=to, new=["Walks well"], **how)["name"]
        b = until(lambda: (b := shop.load(name))["state"] not in shop.BUSY and b)
        assert not (teddy.his / ".git/way-back").exists()  # he knows now whether it works
        return b
    return goes_on, gets


def test_a_new_version_that_nobody_has_asked_for(teddy, newest):
    goes_on, gets = newest
    main = lambda: (teddy.git("branch", "--show-current"), teddy.git("rev-parse", "main"))  # noqa: E731
    for n in range(5):  # of these he remembers the last ones only: his list is for what he has built
        shop.write(shop.file(f"branch-main-{n}"), {"name": f"branch-main-{n}", "wish": "", "branch": "main", "state": "live", "t": n,
                                                   "live": [], "words": [], "unasked": True})
    with bus.subscribe("felt", "warn") as heard:
        good = goes_on(walk="well")
        assert gets(good, unasked=True)["state"] == "live" and main() == ("main", good)
        assert [b["t"] for b in shop.builds()][1:] == [4, 3]
        ev = heard.get(5)
        assert ev.topic == "felt" and "newest version by myself. New in it: Walks well." in ev.data["text"]
        with pytest.raises(ValueError):
            workshop.undo()  # "take that back" is about something that they have asked for
        lame = goes_on(lame="")  # his lab does not work with it, and nobody is there who would notice
        for _ in range(2):
            b = gets(lame, unasked=True)
            assert b["state"] == "failed" and "my lab does not come up with it" in b["why"] and main() == ("main", good)
            time.sleep(1)  # they are called by the second
        ev = heard.get(5)  # and only now, when he gives it up
        assert ev.topic == "warn" and "my lab does not come up with it. I stay with the one I have" in ev.data["text"]
        assert teddy.built.get(0.1) is None and heard.get(0.1) is None
    assert gets(lame)["state"] == "live" and "something is wrong with my lab" in teddy.built.get(5).data["says"]  # they want it


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_switched_off_in_the_middle_of_a_new_version(teddy, newest, monkeypatch):
    """At his next start he is what he was before (tests/test_update.py), and then he begins once more. The same on the way back."""
    was, new, real = teddy.git("rev-parse", "HEAD"), newest[0](walk="well"), builder._version

    def cut_off(begins) -> str:
        monkeypatch.setattr(builder, "_version", lambda *_: sys.exit())
        begins()
        name = shop.builds()[0]["name"]
        until(lambda: shop.load(name)["state"] == "starting"
              and not shop.alive(shop.update(name, spawned=time.time() + 60)))  # his clock is behind
        monkeypatch.setattr(builder, "_version", real)
        shop.catch_up()
        return teddy.built.get(20).data["says"]
    assert cut_off(lambda: shop.branch("main", to=new)) == "I run my newest version now." and teddy.git("rev-parse", "main") == new
    assert cut_off(workshop.undo) == "I am back to what I was before." and teddy.git("rev-parse", "HEAD") == was
    shop.catch_up()
    assert teddy.built.get(0.2) is None
    shop.update(shop.builds()[0]["name"], state="waiting", again=0, spawned=0.0)  # he had said that it comes after what he was building
    shop.catch_up()
    assert teddy.built.get(20).data["says"] == "I run my newest version now." and teddy.git("rev-parse", "HEAD") == new


def test_what_he_is_building_goes_to_work_before_a_new_version(teddy, newest, monkeypatch):
    goes_on, _ = newest
    at_work = ["my whistle"]
    monkeypatch.setattr(builder.version, "building", lambda: at_work)
    name = shop.branch("main", to=goes_on(walk="well"))["name"]
    time.sleep(0.5)
    assert shop.how_far(shop.load(name)) == "My newest version is next." and not teddy.has("walk")
    at_work.clear()
    assert teddy.built.get(20).data["says"] == "I run my newest version now." and teddy.has("walk")
    at_work.append("my whistle")
    name = shop.branch("main", to=goes_on(jump="high"))["name"]
    assert "I have stopped" in workshop.undo()
    until(lambda: shop.load(name)["state"] == "stopped")
    assert teddy.built.get(0.1) is None and not teddy.has("jump")


def test_stop_in_the_middle_of_a_new_version(teddy, newest, monkeypatch):
    """He says that he is as he was, so he is: on the version before, or on the new one when it was the way back."""
    was, new, real, said = teddy.git("rev-parse", "HEAD"), newest[0](walk="well"), builder._version, []

    def and_stop(want, *more):
        monkeypatch.setattr(builder, "_version", real)
        waits = real(want, *more)
        said.append(workshop.undo())
        return waits

    def stopped(begins) -> tuple[str, str, str]:
        said.clear()
        monkeypatch.setattr(builder, "_version", and_stop)
        begins()
        until(lambda: said and shop.builds()[0]["state"] not in shop.BUSY)
        assert "I go back as soon as I am through" in said[0]
        return shop.builds()[0]["state"], teddy.git("branch", "--show-current"), teddy.git("rev-parse", "HEAD")
    assert stopped(lambda: shop.branch("main", to=new)) == ("stopped", "main", was)
    time.sleep(1)  # they are called by the second
    shop.branch("main", to=new)
    assert teddy.built.get(20).data["ok"] and teddy.git("rev-parse", "HEAD") == new
    assert stopped(workshop.undo) == ("live", "main", new)
    workshop.undo()
    assert teddy.built.get(20).data["undone"] and teddy.git("rev-parse", "HEAD") == was


def test_what_was_broken_before_is_no_reason_to_go_back(teddy, newest, monkeypatch):
    goes_on, gets = newest
    teddy.commit("His camera is out, and so its program", **{"tools/health.py": HEALTH + "print('WRONG services   not running')\n"})
    teddy.git("push", "-q", "origin", "main")
    teddy.git("pull", "-q", cwd=teddy.his.parent / "other")
    assert gets(goes_on(walk="well"), unasked=True)["state"] == "live"


def test_a_branch_that_they_want_to_keep_goes_into_main(teddy, monkeypatch, tmp_path):
    monkeypatch.setattr(parts, "answers", lambda part, wait_s=0: True)
    monkeypatch.setattr(parts, "started", lambda who, before: "")
    teddy.uses["voice"] = {"mind.soul"}
    soul = (teddy.his / "src/teddypi/mind/soul.py").read_text()
    (teddy.his / "tools").mkdir()
    (teddy.his / "tools/update.sh").write_text(OTHER_VERSION)
    (teddy.his / "tools/update.sh").chmod(0o755)
    teddy.commit("The way there", **{"tools/health.py": HEALTH})
    teddy.git("switch", "-q", "-c", "claude/new-walk")
    teddy.commit("A step", **{"walk": "one"})
    teddy.commit("A better walk", **{"walk": "one, two", "src/teddypi/mind/soul.py": soul + "\nWALKS = 1\n"})
    teddy.git("push", "-q", "origin", "main", "claude/new-walk")
    teddy.git("switch", "-q", "main")
    teddy.git("branch", "-q", "-D", "claude/new-walk")
    other = tmp_path / "other"  # main goes on meanwhile, in the same place too
    teddy.git("clone", "-q", str(teddy.github), str(other), cwd=tmp_path)
    teddy.commit("A better bow", cwd=other, **{"bow": "deep", "src/teddypi/mind/soul.py": soul + "\nBOWS = 1\n"})
    teddy.git("push", "-q", "origin", "main", cwd=other)

    def bring_together(folder, how):
        assert "<<<<<<<" in (folder / "src/teddypi/mind/soul.py").read_text()
        (folder / "src/teddypi/mind/soul.py").write_text(soul + "\nBOWS = 1\nWALKS = 1\n")
    teddy.agent((lambda folder, how: False, {}), (bring_together, {"ok": True, "title": "", "commit": "", "says": ""}))
    workshop.branch("the new walk")
    assert teddy.built.get(20).data["ok"] and teddy.has("walk") and not teddy.has("bow")
    assert workshop.keep() == "Then it goes into my main version, and stays."
    ev = teddy.built.get(20).data
    assert not ev["ok"] and "not in my main version yet" in ev["says"] and teddy.has("walk") and not teddy.has("bow")  # nobody could
    teddy.started.clear()
    workshop.keep()
    ev = teddy.built.get(20).data
    assert ev["ok"], ev["why"]
    assert ev["says"] == "The branch new-walk is in my main version now." and teddy.started == ["teddypi-voice"]
    assert teddy.has("walk") and teddy.has("bow") and teddy.git("branch", "--show-current") == "main"
    until(lambda: teddy.public("walk") == "one, two")
    assert "BOWS = 1\nWALKS = 1" in teddy.public("src/teddypi/mind/soul.py")
    assert teddy.git("log", "--format=%s", "-2", "main", cwd=teddy.github).splitlines() == ["A better walk", "A better bow"]
    until(lambda: shop.load(ev["name"])["state"] == "kept")
    assert not workshop.news(0)  # what is new in it stands in NEWS.md
    workshop.undo()  # and from there it is like anything that he has built himself
    assert teddy.built.get(20).data["undone"] and not teddy.has("walk") and teddy.has("bow")
    until(lambda: teddy.public("walk") is None)


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
@pytest.mark.parametrize("where", ["_beside_main", "_wrong", "wait_until_free", "into_work"])
def test_what_happens_before_a_branch_is_in_main(teddy, newest, monkeypatch, where):
    """They want to keep it. When they say stop he is as he was, and when he is switched off it holds at his next start all the same."""
    of = parts if where == "wait_until_free" else builder if where == "into_work" else builder.Build
    real, main, was = getattr(of, where), newest[0](bow="deep"), teddy.git("rev-parse", "main")
    teddy.git("switch", "-q", "-c", "claude/new-walk")
    walks = teddy.commit("A better walk", walk="one, two")
    teddy.git("switch", "-q", "main")
    workshop.branch("the new walk")
    assert teddy.built.get(20).data["ok"] and teddy.git("rev-parse", "HEAD", "main").split() == [walks, was]
    name = shop.builds()[0]["name"]

    def there(does) -> None:
        def once(*args):
            monkeypatch.setattr(of, where, real)
            does()
            return real(*args)
        monkeypatch.setattr(of, where, once)
        workshop.keep()
        until(lambda: shop.load(name)["state"] in shop.BUSY)
        with shop.lock(name):
            pass  # nobody is at it any more
    there(workshop.undo)
    assert shop.load(name)["state"] == "live" and teddy.git("rev-parse", "HEAD", "main").split() == [walks, was]
    there(sys.exit)
    shop.update(name, spawned=0.0)
    shop.catch_up()
    assert teddy.built.get(20).data["says"] == "The branch new-walk is in my main version now."
    assert teddy.git("branch", "--show-current") == "main" and teddy.has("walk") and teddy.has("bow")
    until(lambda: teddy.public("walk") == "one, two")
    assert teddy.git("log", "--format=%s", f"{main}..main", cwd=teddy.github) == "A better walk"


def test_what_did_not_fit_a_new_version_comes_back_by_itself(teddy):
    where = "src/teddypi/teddyd/leash.py"
    code = (teddy.his / where).read_text()
    teddy.git("switch", "-q", "-c", "own/abc", "main")
    teddy.commit("He goes further", **{where: code + "\nFAR = 1\n"})
    teddy.git("switch", "-q", "main")
    teddy.commit("the new version", **{where: code + "\nNEAR = 1\n"})
    teddy.git("push", "-q", "origin", "main")
    teddy.agent(({where: code + "\nNEAR = 1\nFAR = 1\n"}, SAYS))
    name = workshop.bring_back("own/abc")["name"]
    until(lambda: shop.load(name)["state"] == "kept")
    assert "He goes further" in teddy.told[0][0] and "own/abc" in teddy.told[0][0] and "Build this" not in teddy.told[0][0]
    ev = teddy.built.get(1).data
    assert ev["ok"] and not ev["asks"] and "FAR" in teddy.public(where) and "NEAR" in teddy.public(where)  # they have said yes to it before
    with pytest.raises(ValueError, match="nothing on own/abc"):
        teddy.git("branch", "-f", "own/abc", "main")
        workshop.bring_back("own/abc")


def test_a_service_of_his_own(teddy, monkeypatch, tmp_path):
    (units := tmp_path / "units").mkdir()
    monkeypatch.setenv("TEDDYPI_UNITS", str(units))
    did = []
    monkeypatch.setattr(parts, "systemctl", lambda *a, check=True: did.append(" ".join(a)))
    monkeypatch.setattr(parts, "run", lambda sudo, *cmd: subprocess.run(cmd, check=True))
    (units / "teddypi-llm.service").symlink_to("/dev/null")
    names = [f"provision/systemd/teddypi-{n}.service" for n in ("map", "once", "llm")]
    teddy.commit("services", **dict(zip(names, ("[Service]\n[Install]\n", "[Service]\n", "[Install]\n"), strict=True)))
    parts.prepare(names)
    assert did == ["daemon-reload", "enable --now teddypi-map.service"] and (units / "teddypi-llm.service").is_symlink()
    did.clear()
    parts.prepare(names)  # changed, and it runs already
    (teddy.his / names[0]).unlink()
    parts.prepare(names[:1])
    assert did == ["daemon-reload", "disable --now teddypi-map.service", "daemon-reload"] and not (units / "teddypi-map.service").exists()


def test_which_programs_start_anew(teddy):
    teddy.uses |= {"voice": {"motion.neck", "voice.talk"}, "teddyd": {"motion.neck"}}
    assert parts.who(["src/teddypi/motion/neck.py"]) == ["teddyd", "voice"] and parts.who(["src/teddypi/voice/talk.py"]) == ["voice"]
    assert parts.who(["src/teddypi/voice/prompts/codex_developer.md"]) == ["voice"]
    assert parts.who(["src/teddypi/abilities/whistle.py", "data/moves/wave.json", "soul.md", "docs/CORE.md"]) == []
    assert parts.is_ability("src/teddypi/abilities/rooms/__init__.py") and not parts.is_ability("src/teddypi/abilities/__main__.py")


def test_a_wish_waits_until_a_coding_agent_can_work_again(teddy, monkeypatch):
    signed_in, tried = [], []
    monkeypatch.setattr(models, "missing", lambda via: "" if signed_in else f"{via.title()} is not signed in")
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    work = agents.work

    def maybe(*args, **how):
        tried.append(1)
        if not signed_in:
            raise models.NoModel("no agent for code: codex: Codex is not signed in")
        return work(*args, **how)
    monkeypatch.setattr(agents, "work", maybe)
    name = workshop.start("Whistle when I come in")["name"]
    ev = teddy.built.get(20).data
    assert not ev["ok"] and ev["waits"] and ev["says"] == '"Whistle when I come in" has to wait.'
    assert "ChatGPT and" in ev["why"] and "need a sign-in" in ev["why"] and "I go on by myself" in ev["why"]
    until(lambda: shop.load(name)["state"] == "needs")
    assert workshop.status().startswith('"Whistle when I come in" has to wait. ')
    shop.update(name, spawned=0, lacks=shop.load(name)["lacks"] | {"t": 0})
    shop.go_on()
    assert len(tried) == 1  # nobody has signed him in yet
    signed_in.append(1)
    shop.go_on()
    assert teddy.built.get(20).data["says"] == "I can whistle now." and not shop.load(name)["lacks"]


def test_what_breaks_later_he_puts_right_by_himself(teddy):
    path = "src/teddypi/abilities/whistle.py"
    broken = WHISTLE.replace('return f"a {tune} one"', 'return {}[tune]')
    teddy.agent(({path: broken}, SAYS), ({path: WHISTLE}, SAYS | {"says": "My whistle works again."}))
    name = workshop.start("Whistle when I come in")["name"]
    assert teddy.built.get(20).data["ok"]
    until(lambda: shop.load(name)["state"] == "kept" and not shop.alive(shop.load(name) | {"spawned": 0}))
    shop.write(shop.file("gone"), shop.load(name) | {"name": "gone", "t": time.time(), "state": "live", "published": 0, "spawned": 0,
                                                     "live": [["1" * 40, "2" * 40]]})  # Git does not have it: this card is a new one
    (teddy.his / path).write_text(f"{broken}\n")
    shop.mend("whistle", "KeyError: 'happy'")  # somebody is still writing it
    assert len(teddy.told) == 1
    (teddy.his / path).write_text(broken)
    shop.mend("whistle", "Traceback ...\nKeyError: 'happy'")
    assert teddy.built.get(20).data["says"] == "My whistle works again."
    assert "KeyError: 'happy'" in teddy.told[1][0] and "noticed it himself" in teddy.told[1][0]
    until(lambda: shop.load(name)["state"] == "kept" and not shop.alive(shop.load(name) | {"spawned": 0}))
    teddy.commit("an ability from elsewhere", **{"src/teddypi/abilities/hum.py": broken.replace("whistle", "hum")})
    teddy.git("push", "-q", "origin", "main")
    teddy.agent(({"src/teddypi/abilities/hum.py": WHISTLE.replace("whistle", "hum")}, SAYS))
    shop.mend("hum", "KeyError: 'happy'")
    assert teddy.built.get(20).data["ok"] and "the ability hum" in teddy.told[2][0]
    assert shop.mends("whistle")
    for _ in range(3):  # and no more than twice a day
        shop.mend("whistle", "KeyError: 'happy'")
    assert shop.mends("hum") and not shop.mends("whistle")
    assert len([b for b in shop.builds()]) == 3 and len(shop.load(name)["words"]) == 2
    assert shop.load("gone")["unpublished"] == "Git does not have it any more"


def test_he_says_which_branches_there_are(teddy):
    assert workshop.branches() == "I run main. There is no other version of me than main."
    teddy.git("switch", "-q", "-c", "claude/better-voice")
    teddy.commit("A better voice", **{"src/teddypi/voice/new.py": "A = 1\n"})
    teddy.git("push", "-q", "origin", "claude/better-voice")
    teddy.git("switch", "-q", "main")
    assert re.fullmatch(r"I run main\. Beside main there is one: claude/better-voice \(.* ago: A better voice\)",
                        workshop.branches())
    with pytest.raises(ValueError, match="nothing called a purr$"):
        workshop.undo("a purr")
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("Whistle when I come in")
    assert teddy.built.get(20).data["ok"]
    with pytest.raises(ValueError, match="nothing called a purr, but whistle-come$"):
        workshop.undo("a purr")


def test_from_a_shell(teddy, capsys):
    """`teddy build`, for people at a computer and for whichever of his minds has a shell."""
    from teddypi.brain import cli

    def types(*words):
        wrong = cli.main(["build", *words])
        out = capsys.readouterr()
        return (out.err if wrong else out.out).strip()

    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS),
                ({"src/teddypi/abilities/whistle.py": WHISTLE + "\nLOUDER = 1\n"}, SAYS | {"says": "I whistle louder now."}))
    assert types() == "I am building nothing right now."
    assert types("Whistle", "when", "I come in") == "I am on it, and I tell you when it works. (whistle-come)"
    assert teddy.built.get(20).data["ok"] and "I can whistle now." in types("--status")
    assert types("--more", "louder please") and teddy.built.get(20).data["says"] == "I whistle louder now."
    assert types("--undo", "--name", "whistle") == "I take it back." and teddy.built.get(20).data["undone"]
    assert types("--redo") and teddy.built.get(20).data["ok"] and "LOUDER" in (teddy.his / "src/teddypi/abilities/whistle.py").read_text()
    assert types("--keep") and types("--branches").startswith("I run main.")
    assert types("--undo", "--name", "a purr") == "error: I have built nothing called a purr, but whistle-come"


def test_for_a_mind_that_speaks_mcp(teddy):
    from mcp.server.mcpserver.exceptions import ToolError

    from teddypi.workshop.tools import build

    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS), ({"src/teddypi/abilities/whistle.py": WHISTLE + "\nLOUDER = 1\n"}, SAYS))
    assert build("Whistle when I come in", said="human: can you whistle?")["name"] == "whistle-come"
    assert teddy.built.get(20).data["ok"] and "human: can you whistle?" in teddy.told[0][0]
    assert "I can whistle now." in build(then="status")["says"] and build("louder", then="more")["says"]
    assert teddy.built.get(20).data["ok"] and "louder" in teddy.told[1][0]
    assert build(then="undo")["says"] == "I take it back." and teddy.built.get(20).data["undone"]
    assert build(then="branches")["says"].startswith("I run main.")
    for wrong in ({"then": "undo", "name": "a purr"}, {"what": ""}):
        with pytest.raises(ToolError):
            build(**wrong)


def test_his_page_shows_what_he_has_built_and_takes_it_back(teddy, tmp_path):
    from starlette.testclient import TestClient

    from teddypi.workshop.page import app

    web = TestClient(app())
    assert web.get("/").status_code == 200 and web.get("/now").json() == {"made": [], "changed": [], "shows": []}
    teddy.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS))
    assert "I tell you when it works" in web.post("/tell", json={"do": "start", "what": "Whistle when I come in"}).json()["says"]
    assert teddy.built.get(20).data["ok"]
    row, = web.get("/now").json()["made"]
    assert (row["called"], row["says"], row["can"]) == ("My whistle", "I can whistle now.", ["undo", "more"])
    assert web.post("/tell", json={"do": "undo", "name": row["name"]}).json()["says"] == "I take it back."
    assert teddy.built.get(20).data["undone"]
    assert until(lambda: web.get("/now").json()["made"][0]["can"]) == ["redo", "more"]
    assert web.post("/tell", json={"do": "undo", "name": "a purr"}).status_code == 400
    shown = tmp_path / "user/abilities/room_map/page"
    shown.mkdir(parents=True)
    (shown / "kitchen.png").write_bytes(b"png")
    (tmp_path / "user/secret.txt").write_text("not for the page")
    assert web.get("/now").json()["shows"] == [{"name": "room_map", "called": "Room map"}]
    assert 'alt="Kitchen"' in web.get("/of/room_map/").text and web.get("/of/room_map/kitchen.png").content == b"png"
    assert web.get("/of/room_map/..%2F..%2F..%2Fsecret.txt").status_code == 404 and web.get("/of/..%2F/secret.txt").status_code == 404
    (shown / "index.html").write_text("<h1>Mine</h1>")
    assert web.get("/of/room_map/").text == "<h1>Mine</h1>"


def test_a_setting_on_his_page(tmp_path, monkeypatch):
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(parts.overlay, "_own", {})
    from starlette.testclient import TestClient

    from teddypi.workshop.page import app

    web = TestClient(app())
    row, made = web.get("/settings", params={"about": "neck limit"}).json()[0], f"{settings.find('neck sideways')[0]['value']} degrees"
    assert (row["name"], row["is"], row["made"]) == ("neck sideways", made, None)
    asked = web.post("/set", json={"name": "neck sideways", "to": "84"}).json()
    assert not asked["ok"] and "84 degrees" in asked["ask"]
    assert web.post("/set", json={"name": "neck sideways", "to": "84", "sure": True}).json()["is"] == 84
    assert [(r["name"], r["is"], r["made"]) for r in web.get("/now").json()["changed"]] == [("neck sideways", "84 degrees", made)]
    assert web.post("/set", json={"name": "neck sideways", "to": "default"}).json()["ok"] and not web.get("/now").json()["changed"]
