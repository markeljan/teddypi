"""He builds something into himself: a stand-in for the coding agent, everything else as it is, with a GitHub in a folder."""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tonypi import workshop
from tonypi.core import bus
from tonypi.mind import agents, models
from tonypi.workshop import builder, parts, shop

HERE = Path(__file__).parents[1]
WHISTLE = '''"""Whistling."""
from tonypi.abilities import ability


@ability
def whistle(tune: str = "happy") -> str:
    """Whistle a tune."""
    return f"a {tune} one"
'''
SAYS = {"ok": True, "title": "my whistle", "commit": "Whistles", "says": "I can whistle now.", "show": {"ability": "whistle"}}


class World:
    """GitHub, his running code, and an agent who does what the test says."""

    def __init__(self, root: Path) -> None:
        self.github, self.his, self.told, self.started, self.up = root / "github.git", root / "his", [], [], {"voice": 1, "tonyd": 2}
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

    def agent(self, *turns) -> None:
        """What the agent does each time it is asked: files, or a function of the folder; then what it says at the end."""
        todo = iter(turns)

        def work(task, cwd, **how):
            self.told.append((task, how))
            files, says = next(todo)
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


@pytest.fixture
def tony(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("needs git")
    monkeypatch.setenv("TONYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TONYPI_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(agents, "work", None)
    world = World(tmp_path)
    monkeypatch.setattr(parts, "REPO", world.his)
    for name, value in {"KEEP_S": 0.05}.items():
        monkeypatch.setattr(builder, name, value)
    monkeypatch.setattr(parts, "STEADY_S", 0.0)
    monkeypatch.setattr(parts, "UP_S", 1.0)
    monkeypatch.setattr(parts, "pids", lambda: dict(world.up))
    monkeypatch.setattr(parts, "_free", lambda part: True)
    monkeypatch.setattr(parts.overlay, "tell", lambda uses=(), **_: [
        {"part": p, "pid": pid, "uses": [m for m in uses if m in world.uses.get(p, ())]} for p, pid in world.up.items()])

    def systemctl(what, unit="", check=True):
        if what == "restart":
            world.started.append(unit)
            world.up[unit.removeprefix("tonypi-")] += 100
        return ""
    monkeypatch.setattr(parts, "systemctl", systemctl)
    threads = []

    def spawn(what, name):
        shop.update(name, spawned=time.time())
        it = {"run": lambda: builder.Build(name).run(), "branch": lambda: builder.change_over(name, shop.load(name)["branch"])}.get(
            what, lambda: getattr(builder, what)(name))
        threads.append(threading.Thread(target=it, daemon=True))
        threads[-1].start()
    monkeypatch.setattr(shop, "spawn", spawn)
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


def test_from_a_wish_to_a_new_ability_that_is_live_and_public(tony):
    tony.agent(({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    got = workshop.start("Whistle when I come in", said="human: can you whistle?")
    assert got == {"name": "whistle-come", "says": "I am on it, and I tell you when it works."}
    ev = tony.built.get(20).data
    assert ev == {"ok": True, "name": "whistle-come", "what": "my whistle", "says": "I can whistle now.", "show": {"ability": "whistle"},
                  "asks": False, "why": ""}
    assert tony.has("src/tonypi/abilities/whistle.py") and not tony.started  # nothing of him starts anew for that
    task, how = tony.told[0]
    assert "Whistle when I come in" in task and "human: can you whistle?" in task and how["body"] is False
    assert "src/tonypi/abilities/" in how["system"] and str(tony.his) in how["system"] and "{repo}" not in how["system"]
    until(lambda: shop.load("whistle-come")["state"] == "kept")
    assert tony.public("src/tonypi/abilities/whistle.py") and tony.git("log", "-1", "--format=%an %s", "main", cwd=tony.github) == "Teddy Whistles"
    assert "I can whistle now." in workshop.status()
    assert tony.git("rev-parse", "HEAD") == tony.git("rev-parse", "main", cwd=tony.github)  # the same commit: nothing to bring together


def test_what_does_not_work_goes_back_to_the_agent(tony):
    bad = WHISTLE.replace("from tonypi.abilities import ability", "from tonypi.abilities import abillity")
    tony.agent(({"src/tonypi/abilities/whistle.py": bad}, SAYS), ({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    assert tony.built.get(20).data["ok"]
    assert "cannot import name 'abillity'" in tony.told[1][0] and tony.told[1][1]["resume"].session == "s1"


def test_after_three_tries_he_says_so_and_is_as_he_was(tony):
    before = tony.git("rev-parse", "HEAD")
    tony.agent(*[({"src/tonypi/core/bus.py": f"import nothing_{n}\n"}, SAYS) for n in range(3)])
    workshop.start("a new bus")
    ev = tony.built.get(30).data
    assert not ev["ok"] and "again and again" in ev["why"] and tony.git("rev-parse", "HEAD") == before and not tony.started
    assert "did not work out" in workshop.status()


def test_the_agent_says_that_it_cannot_be_done(tony):
    tony.agent(({}, {"ok": False, "title": "flying", "why": "I would need wings for that."}))
    workshop.start("fly")
    assert tony.built.get(20).data["why"] == "I would need wings for that."


def test_a_program_that_uses_it_starts_anew_and_what_breaks_it_is_taken_back(tony, monkeypatch):
    before = tony.git("rev-parse", "HEAD")
    tony.uses["voice"] = {"mind.soul"}
    soul = (tony.his / "src/tonypi/mind/soul.py").read_text()
    seen = []

    def started(who, was):
        seen.append((list(who), (tony.his / "src/tonypi/mind/soul.py").read_text() != soul))
        return "tonypi-voice breaks off again and again" if len(seen) == 1 else ""
    monkeypatch.setattr(parts, "started", started)
    tony.agent(({"src/tonypi/mind/soul.py": soul + "\nA = 1\n"}, SAYS), ({"src/tonypi/mind/soul.py": soul + "\nA = 2\n"}, SAYS))
    workshop.start("another soul")
    assert tony.built.get(30).data["ok"]
    assert seen == [(["voice"], True), (["voice"], False), (["voice"], True)] and tony.started == ["tonypi-voice"] * 3
    assert "breaks off again and again" in tony.told[1][0] and tony.git("rev-parse", "HEAD~1") == before


def test_somebody_can_try_it_while_its_tests_still_run(tony):
    test = "def test_it():\n    from tonypi.workshop.parts import {0}\n    assert QUIET_S == {1}\n"
    code = (tony.his / "src/tonypi/workshop/parts.py").read_text()
    tony.agent(({"src/tonypi/workshop/parts.py": code + "\nLOUD = 1\n", "tests/test_parts.py": test.format("QUIET_S", 7)}, SAYS),
               ({"tests/test_parts.py": test.format("QUIET_S", "6.0")}, SAYS))
    workshop.start("something with a test")
    assert tony.built.get(20).data["ok"] and len(tony.told) == 1  # it is there, and the test has not even begun
    until(lambda: shop.load("something-test")["state"] == "kept")
    assert "its tests do not pass" in tony.told[1][0] and "assert 6.0 == 7" in tony.told[1][0]
    assert tony.built.get(0.1) is None and "== 6.0" in tony.public("tests/test_parts.py")  # and nobody has to hear about it


def test_a_part_that_breaks_off_is_seen_at_once(tony, monkeypatch):
    monkeypatch.setattr(parts, "UP_S", 20)
    monkeypatch.setattr(parts, "systemctl", lambda *a, **_: "activating\n1" if a[0] == "show" else "")
    t0 = time.monotonic()
    assert "tonypi-voice does not come up with this code" in parts.started(["voice"], dict(tony.up)) and time.monotonic() - t0 < 2


def test_nobody_is_working_on_his_body_while_it_starts_anew(tony, monkeypatch, tmp_path):
    monkeypatch.setenv("TONYPI_ROBOT_LOCK", str(tmp_path / "robot.lock"))
    with parts.alone(["tonyd"]) as mine, parts.alone(["tonyd"], wait_s=0) as again, parts.alone(["voice"], wait_s=0) as other:
        assert mine and not again and other
    with parts.alone(["tonyd"], wait_s=0) as mine:
        assert mine


def test_undo_at_once_and_when_everybody_has_it(tony, monkeypatch):
    monkeypatch.setattr(builder, "KEEP_S", 1.0)
    before = tony.git("rev-parse", "HEAD")
    tony.agent(*[({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS)] * 2)
    workshop.start("whistle")
    tony.built.get(20)
    assert workshop.undo() == "I take it back."
    ev = tony.built.get(20).data
    assert ev["undone"] and ev["ok"] and tony.git("rev-parse", "HEAD") == before and "taken my whistle back" in workshop.status()
    workshop.start("whistle again")
    tony.built.get(20)
    workshop.keep()  # and not a little later
    until(lambda: shop.load("whistle-again")["state"] == "kept")
    assert tony.public("src/tonypi/abilities/whistle.py")
    workshop.undo()
    assert tony.built.get(20).data["undone"] and not tony.has("src/tonypi/abilities/whistle.py")
    until(lambda: tony.public("src/tonypi/abilities/whistle.py") is None)


def test_a_change_of_what_everybody_has_gets_there_too(tony):
    where, state = "src/tonypi/abilities/whistle.py", lambda: shop.file("whistle").exists() and shop.load("whistle")["state"]
    tony.agent(({where: WHISTLE}, SAYS), ({where: WHISTLE.replace("happy", "sad")}, SAYS), ({}, {"ok": False, "why": "I have one mouth"}))
    workshop.start("whistle")
    until(lambda: state() == "kept")
    workshop.more("a sad one")
    until(lambda: "sad" in tony.public(where) and state() == "kept")
    workshop.more("in four parts")
    until(lambda: len(tony.told) == 3 and state() == "kept")  # what is in him of it stays, and everybody has that
    assert shop.load("whistle")["why"] == "I have one mouth" and "sad" in tony.public(where)
    workshop.undo()
    until(lambda: "happy" in tony.public(where) and state() == "kept")
    workshop.undo()
    until(lambda: tony.public(where) is None and state() == "undone")
    assert not tony.has(where)


def test_what_is_live_gets_to_everybody_although_a_change_of_it_failed(tony, monkeypatch):
    monkeypatch.setattr(builder, "KEEP_S", 0.5)
    tony.agent(({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS), (lambda *_: time.sleep(1.2), {"ok": False, "why": "I have one mouth"}))
    workshop.start("whistle")
    assert tony.built.get(20).data["ok"]
    workshop.more("in four parts")  # and he is still at that when it would have gone to GitHub
    assert not tony.built.get(20).data["ok"]
    until(lambda: shop.load("whistle")["state"] == "kept")
    assert tony.public("src/tonypi/abilities/whistle.py")


def test_what_protects_him_waits_for_a_yes(tony):
    guard = (tony.his / "src/tonypi/tonyd/leash.py").read_text()
    tony.agent(({"src/tonypi/tonyd/leash.py": guard + "\nFAR = 1\n"}, SAYS))
    workshop.start("longer cables")
    ev = tony.built.get(20).data
    assert ev["asks"] and "Shall I use it?" in ev["says"] and "FAR" not in (tony.his / "src/tonypi/tonyd/leash.py").read_text()
    with pytest.raises(ValueError, match="nobody has answered yet"):
        workshop.keep()
    bus.publish("heard", {"text": "what a day", "to_me": False})
    with pytest.raises(ValueError, match="nobody has answered yet"):
        workshop.keep()
    time.sleep(0.35)
    bus.publish("heard", {"text": "yes, do it"})
    assert workshop.keep() == "Then I use it from now on."
    assert tony.built.get(20).data["ok"] and "FAR" in (tony.his / "src/tonypi/tonyd/leash.py").read_text()


def test_he_asks_about_how_he_stops_in_particular(tony):
    engine = (tony.his / "src/tonypi/companion/engine.py").read_text()
    tony.agent(({"src/tonypi/companion/engine.py": engine + "\nSTOP_LATER_S = 1\n"}, SAYS))
    workshop.start("stop later")
    assert "changes how I stop" in tony.built.get(20).data["says"]


def test_another_word_while_he_is_at_it_and_after(tony):
    def waits(folder, how):
        assert how["stop"].wait(10)
        return False
    tony.agent((waits, ""), ({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS),
               ({"src/tonypi/abilities/whistle.py": WHISTLE.replace("happy", "sad")}, SAYS))
    workshop.start("whistle")
    until(lambda: tony.told)
    assert workshop.more("a bit louder") == "Good, I build it like that."
    assert tony.built.get(20).data["ok"] and "a bit louder" in tony.told[1][0] and tony.told[1][1]["resume"].session == "s1"
    assert workshop.more("and a sad one", "my whistle") == "Good, I change that."
    assert tony.built.get(20).data["ok"] and "and a sad one" in tony.told[2][0] and "a bit louder" not in tony.told[2][0]
    assert "sad" in (tony.his / "src/tonypi/abilities/whistle.py").read_text() and len(shop.load("whistle")["live"]) == 2
    workshop.undo()  # only the last change
    tony.built.get(20)
    assert "happy" in (tony.his / "src/tonypi/abilities/whistle.py").read_text()


def test_which_one_they_mean(tony, monkeypatch):
    monkeypatch.setattr(builder, "KEEP_S", 9)
    go = threading.Event()
    tony.agent((lambda folder, how: go.wait(10), SAYS), ({"src/tonypi/abilities/hum.py": WHISTLE.replace("whistle", "hum")},
                                                       {**SAYS, "title": "my hum"}))
    workshop.start("whistle")
    until(lambda: tony.told)
    workshop.start("hum")
    assert tony.built.get(20).data["what"] == "my hum" and "at work on \"whistle\"" in workshop.status()
    assert workshop.undo() == "I take it back."  # what they have just seen, and not what he is at
    assert tony.built.get(20).data["says"] == "I have taken my hum back." and not tony.has("src/tonypi/abilities/hum.py")
    assert workshop.undo() == "I have stopped, and I am as I was."
    go.set()
    until(lambda: shop.load("whistle")["state"] == "stopped")
    with pytest.raises(ValueError, match="nothing of that kind"):
        workshop.undo()


def test_stop(tony):
    tony.agent((lambda folder, how: not how["stop"].wait(10), ""))
    workshop.start("whistle")
    until(lambda: tony.told)
    tony.told[0][1]["on_step"]("NOW: I am making the tune.")
    assert "I am making the tune." in workshop.status()
    assert workshop.undo() == "I have stopped, and I am as I was."
    until(lambda: shop.load("whistle")["state"] == "stopped")
    assert not tony.has("src/tonypi/abilities/whistle.py")


def test_two_at_a_time(tony):
    go = threading.Event()
    tony.agent(*[(lambda folder, how: go.wait(10), SAYS)] * 3)
    names = [workshop.start(f"whistle number {n}")["name"] for n in ("one", "two")]
    until(lambda: len(tony.told) == 2)
    third = workshop.start("whistle number three")
    assert "as soon as I am through with" in third["says"]
    time.sleep(0.2)
    assert len(tony.told) == 2 and shop.load(third["name"])["state"] == "waiting" and names[0] != names[1]
    go.set()
    for _ in range(3):
        assert tony.built.get(20).data["ok"]  # nothing has changed, and that may be right: a setting did it


def test_one_that_waits_for_a_quiet_moment_does_not_keep_the_others(tony, monkeypatch):
    tony.uses["voice"], neck = {"motion.neck"}, "src/tonypi/motion/neck.py"
    talks = [True]
    monkeypatch.setattr(parts, "_free", lambda part: part != "voice" or not talks)
    monkeypatch.setattr(parts, "started", lambda who, before: "")
    monkeypatch.setattr(builder, "AT_ONCE", 1)
    code = (tony.his / neck).read_text()
    tony.agent(({neck: code + "\nLONG = 1\n"}, {**SAYS, "title": "my neck"}), ({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("a longer neck")
    until(lambda: shop.file("longer-neck").exists() and shop.load("longer-neck").get("waits_for"))
    assert workshop.wait("longer-neck") == "My neck works. I am just putting it into me. It is only waiting for my voice to be free."
    workshop.start("whistle")
    assert tony.built.get(20).data["what"] == "my whistle" and (tony.his / neck).read_text() == code
    talks.clear()
    assert tony.built.get(20).data["what"] == "my neck" and "LONG" in (tony.his / neck).read_text()
    assert tony.has("src/tonypi/abilities/whistle.py") and tony.started == ["tonypi-voice"]


def test_he_has_gone_on_meanwhile(tony):
    def writes(folder, how):
        tony.commit("something else", **{"src/tonypi/abilities/hum.py": WHISTLE.replace("whistle", "hum")})
        (folder / "src/tonypi/abilities/whistle.py").write_text(WHISTLE)
    tony.agent((writes, SAYS))
    workshop.start("whistle")
    assert tony.built.get(20).data["ok"] and tony.has("src/tonypi/abilities/hum.py") and tony.has("src/tonypi/abilities/whistle.py")
    until(lambda: shop.load("whistle")["state"] == "kept")
    assert tony.public("src/tonypi/abilities/whistle.py") and not tony.public("src/tonypi/abilities/hum.py")  # that is not his to publish


def test_the_same_place_was_changed_by_somebody_else(tony):
    def writes(folder, how):
        tony.commit("first", **{"src/tonypi/abilities/whistle.py": WHISTLE.replace("happy", "gay")})
        (folder / "src/tonypi/abilities/whistle.py").write_text(WHISTLE)

    def joins(folder, how):
        with pytest.raises(RuntimeError):
            tony.git("rebase", re.search(r"git rebase (\w+)", tony.told[1][0])[1], cwd=folder)
        (folder / "src/tonypi/abilities/whistle.py").write_text(WHISTLE.replace("happy", "gay or happy"))
        tony.git("add", "-A", cwd=folder)
        tony.git("-c", "core.editor=true", "rebase", "--continue", cwd=folder)
    tony.agent((writes, SAYS), (joins, SAYS), (lambda folder, how: False, ""))
    workshop.start("whistle")
    assert tony.built.get(20).data["ok"] and "gay or happy" in (tony.his / "src/tonypi/abilities/whistle.py").read_text()
    until(lambda: "did not work out" in shop.load("whistle").get("unpublished", ""))  # GitHub does not have the first one
    assert tony.public("src/tonypi/abilities/whistle.py") is None and shop.load("whistle")["state"] == "live"


def test_what_one_of_his_minds_has_changed_by_hand(tony):
    (tony.his / "src/tonypi/abilities/whistle.py").write_text(WHISTLE)
    (tony.his / "notes.txt").write_text("not a part of it")
    name = workshop.start("Whistles", by_hand=True)["name"]
    assert workshop.wait(name, 20) == "\"Whistles\" is in me: it works." and not tony.told
    assert tony.git("log", "-1", "--format=%s") == "Whistles" and tony.git("status", "--porcelain") == "?? notes.txt"
    (tony.his / "src/tonypi/abilities/whistle.py").write_text("import nothing_of_that_name\n")
    assert "No module named 'nothing_of_that_name'" in workshop.wait(workshop.start("Whistles better", by_hand=True)["name"], 20)
    assert "nothing_of_that_name" in (tony.his / "src/tonypi/abilities/whistle.py").read_text()  # it is still there to go on with
    assert tony.built.get(0.1) is None  # whoever has changed it knows how it went


def test_what_was_changed_by_hand_and_breaks_him_waits_on_its_branch(tony, monkeypatch):
    tony.uses["voice"] = {"motion.neck"}
    monkeypatch.setattr(parts, "started", lambda who, before: "tonypi-voice does not come up with this code." if len(tony.started) == 1 else "")
    code = (tony.his / "src/tonypi/motion/neck.py").read_text()
    (tony.his / "src/tonypi/motion/neck.py").write_text(code + "\nLONG = 1\n")
    name = workshop.start("A longer neck", by_hand=True)["name"]
    said = workshop.wait(name, 20)
    assert "does not come up" in said and f"git cherry-pick -n teddy/{name}" in said
    assert (tony.his / "src/tonypi/motion/neck.py").read_text() == code and tony.started == ["tonypi-voice"] * 2
    tony.git("cherry-pick", "-n", f"teddy/{name}")
    assert "LONG" in (tony.his / "src/tonypi/motion/neck.py").read_text()


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_he_goes_on_after_he_was_switched_off(tony, monkeypatch):
    def off(folder, how):
        sys.exit()  # his process is gone in the middle of it
    tony.agent((off, ""), ({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    until(lambda: tony.told)
    shop.update("whistle", spawned=0)
    until(lambda: not shop.alive(shop.load("whistle")))
    assert "broke off" in workshop.status("whistle")
    shop.catch_up()
    assert tony.built.get(20).data["ok"] and until(lambda: tony.public("src/tonypi/abilities/whistle.py"))

    tony.commit("He hums", **{"src/tonypi/abilities/hum.py": WHISTLE.replace("whistle", "hum")})  # half in: nobody knows of it yet
    head, before = tony.git("rev-parse", "HEAD"), tony.git("rev-parse", "HEAD^")
    tony.git("branch", "teddy/hum")
    shop.write(shop.file("hum"), shop.load("whistle") | {"name": "hum", "state": "starting", "live": [], "merging": [before, head],
                                                         "published": False, "spawned": 0, "by_hand": True, "wish": "He hums"})
    shop.catch_up()
    until(lambda: shop.load("hum")["state"] == "kept")
    assert shop.load("hum")["live"][0][0] == before and tony.public("src/tonypi/abilities/hum.py") and tony.git("status", "--porcelain") == ""


def test_main_has_changed_in_the_same_places(tony, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tony.github), str(other)], check=True)
    tony.commit("somebody else", cwd=other, **{"src/tonypi/abilities/whistle.py": WHISTLE.replace("happy", "sad")})
    tony.git("push", "-q", "origin", "main", cwd=other)

    def joins(folder, how):
        (folder / "src/tonypi/abilities/whistle.py").write_text(WHISTLE.replace("happy", "sad or happy"))
        tony.git("add", "-A", cwd=folder)
        tony.git("-c", "core.editor=true", "cherry-pick", "--continue", cwd=folder)
    tony.agent(({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS), (joins, "done"))
    workshop.start("whistle")
    until(lambda: shop.file("whistle").exists() and shop.load("whistle")["state"] == "kept")
    assert "sad or happy" in tony.public("src/tonypi/abilities/whistle.py") and "What the commit is for: Whistles" in tony.told[1][0]


def test_no_key_and_nothing_huge_gets_into_a_public_repository(tony):
    (tony.his / ".env").write_text("NAME=x\nELEVENLABS_API_KEY='abcdef0123456789'\n")
    assert builder.leaks("+key = 'abcdef0123456789'") == "the value of ELEVENLABS_API_KEY"
    assert builder.leaks("+token = 'ghp_" + "a" * 36 + "'") and not builder.leaks("-key = 'abcdef0123456789'\n+x = 1")
    tony.agent(({"src/tonypi/abilities/whistle.py": WHISTLE + "KEY = 'abcdef0123456789'\n"}, SAYS),
               ({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    assert tony.built.get(20).data["ok"] and "The repository is public" in tony.told[1][0] and "abcdef" not in tony.told[1][0]


def test_main_has_gone_on_and_he_publishes_on_top_of_it(tony, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tony.github), str(other)], check=True)
    tony.commit("somebody else", cwd=other, README="hello")
    tony.git("push", "-q", "origin", "main", cwd=other)
    tony.agent(({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    until(lambda: shop.file("whistle").exists() and shop.load("whistle")["state"] == "kept")
    assert tony.public("README") == "hello" and tony.public("src/tonypi/abilities/whistle.py") and not tony.has("README")


def test_without_github_it_stays_with_him(tony):
    tony.git("remote", "set-url", "origin", str(tony.his / "nowhere"))
    tony.agent(({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    workshop.start("whistle")
    assert tony.built.get(20).data["ok"]
    assert "nowhere" in until(lambda: shop.load("whistle").get("unpublished")) and shop.load("whistle")["state"] == "live"


def test_a_github_that_does_not_know_him(tony):
    (tony.github / "hooks").mkdir(exist_ok=True)
    hook = tony.github / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\necho 'Permission denied to this key' >&2\nexit 1\n")
    hook.chmod(0o755)
    tony.agent(({"src/tonypi/abilities/whistle.py": WHISTLE}, SAYS))
    with bus.subscribe("warn") as warns:
        workshop.start("whistle")
        assert "sign me in there again" in warns.get(20).data["text"]
        builder.publish("whistle")
        assert warns.get(0.2) is None and shop.load("whistle")["state"] == "live"  # once a day is enough


def test_the_lock_of_a_git_that_was_switched_off_and_of_one_that_is_at_work(tony):
    lock = tony.his / ".git/index.lock"
    lock.touch()
    os.utime(lock, (1e9, 1e9))  # from before he was switched on
    tony.commit("goes on", **{"a.txt": "a"})
    lock.touch()
    threading.Timer(0.6, lock.unlink).start()
    t0 = time.monotonic()
    tony.commit("waits", **{"a.txt": "b"})
    assert time.monotonic() - t0 > 0.5 and tony.git("log", "-2", "--format=%s").split() == ["waits", "goes", "on"]
    assert builder.git("no-such-thing", check=False) == ""
    with pytest.raises(RuntimeError, match="no-such-thing"):
        builder.git("no-such-thing")


def test_which_tests_are_about_a_file():
    got = builder.tests_about(HERE, ["src/tonypi/motion/neck.py", "tests/test_proto.py", "src/tonypi/abilities/whistle.py", "soul.md"])
    assert got[0] == "tests/test_proto.py" and "tests/test_neck.py" in got and len(got) <= 3
    assert {"tests/test_tonyd.py", "tests/test_emulator.py"} <= set(builder.tests_about(HERE, ["src/tonypi/tonyd/leash.py"]))


def test_a_branch_by_a_few_words(tony):
    for name in ("claude/voice-wip", "claude/new-walk"):
        tony.git("branch", name)
    assert builder.which_branch("the new walk") == "claude/new-walk" and builder.which_branch("main") == "main"
    with pytest.raises(RuntimeError, match="there is no branch flying"):
        builder.which_branch("flying")


OTHER_VERSION = """#!/bin/sh
[ ! -e moving ] || { echo "Not now: he is moving or his motors are on." >&2; exit 1; }
before=$(git rev-parse --short HEAD)
git switch -q "$1" 2> /dev/null || git switch -q --detach "$1"
[ ! -e no-network ] || { echo "uv: no network" >&2; exit 1; }
echo "$before -> $(git rev-parse --short HEAD). To go back: tools/update.sh $before"
sleep 60
"""
HEALTH = """import os
print("WRONG camera     nothing comes from it")
print("WRONG lab        nobody answers" if os.path.exists("lame") else "ok    lab")
print("WRONG voice      breaks off again and again" if os.path.exists("dumb") else "ok    voice")
"""


def test_he_runs_another_branch_and_comes_back(tony, monkeypatch):
    monkeypatch.setattr(parts, "answers", lambda part, wait_s=0: part != "voice" or not tony.has("deaf"))
    (tony.his / "tools").mkdir()
    (tony.his / "tools/update.sh").write_text(OTHER_VERSION)
    (tony.his / "tools/update.sh").chmod(0o755)
    main = tony.commit("The way there", **{"tools/health.py": HEALTH})
    for branch, file in {"new-walk": "walk", "new-lab": "lame", "new-voice": "deaf", "newer-voice": "dumb", "no-network": "no-network"}.items():
        tony.git("switch", "-q", "-c", f"teddy/{branch}", "main")
        tony.commit(branch, **{file: ""})
    tony.git("switch", "-q", "-c", "teddy/older", "main")
    tony.git("rm", "-qr", "src/tonypi/workshop")
    tony.commit("from before he could change himself")
    tony.git("switch", "-q", "main")

    def goes(where: str) -> dict:
        assert "gone for a moment" in workshop.branch(where)["says"]
        return tony.built.get(20).data
    ev = goes("the new walk")
    assert ev["ok"] and ev["says"] == "I run the branch new-walk now." and tony.has("walk")  # his camera was out before
    assert tony.git("branch", "--show-current") == "teddy/new-walk" and "I run the branch new-walk now" in workshop.status()
    workshop.undo()
    ev = tony.built.get(20).data
    assert ev["undone"] and "back to what I was" in ev["says"] and not tony.has("walk")
    assert tony.git("branch", "--show-current") == "main" and tony.git("rev-parse", "HEAD") == main

    assert goes("new lab")["says"] == "I run the branch new-lab now, but something is wrong with my lab."
    assert goes("main")["says"] == "I run my newest version now."
    assert "tell me to update myself" in goes("older")["says"] and goes("main")["ok"]
    for branch, why in (("new voice", "my voice does not come up with it"), ("newer voice", "my voice does not come up with it"),
                        ("no network", "uv: no network"), ("flying", "there is no branch")):
        ev = goes(branch)
        assert not ev["ok"] and why in ev["why"] and tony.git("branch", "--show-current") == "main", ev
        assert tony.git("rev-parse", "HEAD") == main and "did not work out" in ev["says"]
    (tony.his / "moving").touch()
    assert "Not now" in goes("new walk")["why"]


def test_what_did_not_fit_a_new_version_comes_back_by_itself(tony):
    where = "src/tonypi/tonyd/leash.py"
    code = (tony.his / where).read_text()
    tony.git("switch", "-q", "-c", "own/abc", "main")
    tony.commit("He goes further", **{where: code + "\nFAR = 1\n"})
    tony.git("switch", "-q", "main")
    tony.commit("the new version", **{where: code + "\nNEAR = 1\n"})
    tony.git("push", "-q", "origin", "main")
    tony.agent(({where: code + "\nNEAR = 1\nFAR = 1\n"}, SAYS))
    name = workshop.bring_back("own/abc")["name"]
    until(lambda: shop.load(name)["state"] == "kept")
    assert "He goes further" in tony.told[0][0] and "own/abc" in tony.told[0][0] and "Build this" not in tony.told[0][0]
    ev = tony.built.get(1).data
    assert ev["ok"] and not ev["asks"] and "FAR" in tony.public(where) and "NEAR" in tony.public(where)  # they have said yes to it before
    with pytest.raises(ValueError, match="nothing on own/abc"):
        tony.git("branch", "-f", "own/abc", "main")
        workshop.bring_back("own/abc")


def test_a_service_of_his_own(tony, monkeypatch, tmp_path):
    (units := tmp_path / "units").mkdir()
    monkeypatch.setenv("TONYPI_UNITS", str(units))
    did = []
    monkeypatch.setattr(parts, "systemctl", lambda *a, check=True: did.append(" ".join(a)))
    monkeypatch.setattr(parts, "run", lambda sudo, *cmd: subprocess.run(cmd, check=True))
    (units / "tonypi-llm.service").symlink_to("/dev/null")
    names = [f"provision/systemd/tonypi-{n}.service" for n in ("map", "once", "llm")]
    tony.commit("services", **dict(zip(names, ("[Service]\n[Install]\n", "[Service]\n", "[Install]\n"), strict=True)))
    parts.prepare(names)
    assert did == ["daemon-reload", "enable --now tonypi-map.service"] and (units / "tonypi-llm.service").is_symlink()
    did.clear()
    parts.prepare(names)  # changed, and it runs already
    (tony.his / names[0]).unlink()
    parts.prepare(names[:1])
    assert did == ["daemon-reload", "disable --now tonypi-map.service", "daemon-reload"] and not (units / "tonypi-map.service").exists()


def test_which_programs_start_anew(tony):
    tony.uses |= {"voice": {"motion.neck", "voice.talk"}, "tonyd": {"motion.neck"}}
    assert parts.who(["src/tonypi/motion/neck.py"]) == ["tonyd", "voice"] and parts.who(["src/tonypi/voice/talk.py"]) == ["voice"]
    assert parts.who(["src/tonypi/voice/prompts/codex_developer.md"]) == ["voice"]
    assert parts.who(["src/tonypi/abilities/whistle.py", "data/moves/wave.json", "soul.md", "docs/CORE.md"]) == []
    assert parts.is_ability("src/tonypi/abilities/rooms/__init__.py") and not parts.is_ability("src/tonypi/abilities/__main__.py")
