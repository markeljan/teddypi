"""tools/update.sh with a repository of its own: what becomes of the changes he made to his own code."""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from teddypi.core import bus, version
from teddypi.workshop import parts, shop

UPDATE = Path(__file__).parents[1] / "tools/update.sh"
HEALTH = UPDATE.with_name("health.py")
STANDINS = {"systemctl": '[ "$1" != is-active ]', "sudo": 'exec "$@"', "uv": "", "sync": ""}


def program(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{text}\n")
    path.chmod(0o755)


class Robot:
    """GitHub, his checkout of it, and a computer on which nothing but git is real."""

    def __init__(self, root: Path) -> None:
        self.root, self.source, self.his = root, root / "source", root / "teddypi"
        for name, text in STANDINS.items():
            program(root / "bin" / name, text)
        self.env = {**os.environ, "HOME": str(root), "PATH": f"{root / 'bin'}:{os.environ['PATH']}", "GIT_CONFIG_NOSYSTEM": "1",
                    "TEDDYPI_REPO": str(self.his), "TEDDYPI_UNITS": str(root / "units"), "TEDDYPI_LIB": str(root / "lib")}
        (root / "units").mkdir()
        (root / ".gitconfig").write_text("[user]\nname = Teddy\nemail = teddy@example.org\n[init]\ndefaultBranch = main\n")
        self.git(root, "init", "-q", str(self.source))
        (self.source / "provision/systemd").mkdir(parents=True)
        (self.source / "provision/systemd/teddypi-teddyd.service").write_text("[Service]\n")
        (self.source / "src/teddypi").mkdir(parents=True)
        (self.source / "src/teddypi/__init__.py").write_text("")
        (self.source / ".gitignore").write_text(".venv\n")
        self.commit(self.source, "first", walk="slow\n", talk="hello\n")
        self.git(root, "clone", "-q", str(self.source), str(self.his))
        program(self.his / ".venv/bin/teddypi-sim", "exit 0")
        program(self.his / ".venv/bin/python", f'[ "$2" != teddypi.workshop ] || echo "$3 $4" >> {root}/did')

    def git(self, where: Path, *args: str) -> str:
        got = subprocess.run(["git", "-C", str(where), *args], env=self.env, check=True, capture_output=True, text=True)
        return got.stdout.strip()

    def commit(self, where: Path, message: str, **files: str) -> str:
        for name, text in files.items():
            (where / name).write_text(text)
        self.git(where, "add", "-A")
        self.git(where, "commit", "-q", "-m", message)
        return self.git(where, "rev-parse", "--short", "HEAD")

    def update(self, *args: str) -> tuple[int, str]:
        got = subprocess.run(["bash", str(UPDATE), *args], env=self.env, capture_output=True, text=True, timeout=30)
        return got.returncode, got.stdout + got.stderr

    def has(self, name: str) -> str:
        return (self.his / name).read_text()

    def on(self) -> str:
        return self.git(self.his, "branch", "--show-current")

    def brings_back(self) -> list[str]:
        """What he has set about to bring together with the new version by himself since the last look."""
        did = self.root / "did"
        got = did.read_text().split("\n")[:-1] if did.exists() else []
        did.unlink(missing_ok=True)
        return got


@pytest.fixture
def teddy(tmp_path):
    if not shutil.which("git"):
        pytest.skip("needs git")
    return Robot(tmp_path)


def test_he_gets_the_new_version_and_the_way_back(teddy):
    first, new = teddy.git(teddy.his, "rev-parse", "--short", "HEAD"), teddy.commit(teddy.source, "faster", walk="fast\n")
    code, said = teddy.update()
    assert code == 0 and teddy.has("walk") == "fast\n" and f"{first} -> {new}" in said and "own changes" not in said
    assert teddy.update(first)[0] == 0 and teddy.has("walk") == "slow\n"
    assert teddy.update()[0] == 0 and teddy.has("walk") == "fast\n" and teddy.on() == "main"


def test_what_he_changed_himself_stays_on_top_of_the_new_version(teddy):
    teddy.commit(teddy.his, "live: says good morning", talk="good morning\n")
    teddy.commit(teddy.source, "faster", walk="fast\n")
    code, said = teddy.update()
    assert code == 0 and (teddy.has("walk"), teddy.has("talk")) == ("fast\n", "good morning\n")
    his = teddy.git(teddy.his, "rev-parse", "--short", "HEAD")
    assert "on top of the new version" in said and f"{his} live: says good morning" in said
    teddy.git(teddy.source, "pull", "-q", str(teddy.his), "main")  # once it is in everybody's version there is nothing to tell
    assert "own changes" not in teddy.update()[1] and not teddy.git(teddy.his, "log", "origin/main..main")


def test_what_he_has_put_on_github_himself_does_not_come_twice(teddy):
    """A paragraph of his stood in his notes twice (2026-12-29): on GitHub it had got other lines above it."""
    notes = "a\nb\nc\nd\n"
    teddy.commit(teddy.source, "notes", notes=notes)
    assert teddy.update()[0] == 0
    teddy.commit(teddy.his, "A harder kick", notes=notes + "\nkick\n")
    made = teddy.git(teddy.his, "log", "-1", "--format=%aI")
    teddy.commit(teddy.source, "more notes", notes=notes + "e\nf\ng\nh\n")
    teddy.env["GIT_AUTHOR_DATE"] = made
    teddy.commit(teddy.source, "A harder kick", notes=notes + "e\nf\ng\nh\n\nkick\n")
    code, said = teddy.update()
    assert code == 0 and teddy.has("notes").count("kick") == 1 and "own changes" not in said
    assert teddy.git(teddy.his, "rev-parse", "HEAD") == teddy.git(teddy.source, "rev-parse", "HEAD") and teddy.on() == "main"
    teddy.commit(teddy.his, "A harder kick", notes=teddy.has("notes") + "\nkick\n")  # an update before this one has left it twice
    del teddy.env["GIT_AUTHOR_DATE"]
    teddy.commit(teddy.source, "turns further", walk="round\n")
    code, said = teddy.update()
    assert code == 0 and teddy.has("notes").count("kick") == 1 and "own changes" not in said and teddy.has("walk") == "round\n"
    teddy.commit(teddy.his, "live: says good morning", talk="good morning\n")  # and what is not there yet stays his
    teddy.commit(teddy.source, "faster", walk="fast\n")
    assert "live: says good morning" in teddy.update()[1] and teddy.has("talk") == "good morning\n"


def test_what_does_not_fit_the_new_version_waits_on_a_branch(teddy):
    own = teddy.commit(teddy.his, "auto: walks slower", walk="very slow\n")
    teddy.commit(teddy.source, "faster", walk="fast\n")
    code, said = teddy.update()
    assert code == 0 and teddy.has("walk") == "fast\n" and f"on the branch own/{own}" in said and "auto: walks slower" in said
    assert teddy.git(teddy.his, "show", f"own/{own}:walk") == "very slow" and not teddy.git(teddy.his, "status", "--porcelain")
    assert teddy.brings_back() == [f"bring_back own/{own}"]  # he brings both together himself
    assert teddy.update(own)[0] == 0 and teddy.has("walk") == "very slow\n" and not teddy.brings_back()  # the way back


def test_a_commit_is_main_as_far_as_that_one_when_it_is_newer(teddy):
    """A version that somebody has tried goes to him by its commit, while main may go on. Nothing of his own stays behind."""
    old = teddy.git(teddy.his, "rev-parse", "--short", "HEAD")
    teddy.commit(teddy.his, "live: says good morning", talk="good morning\n")
    tried = teddy.commit(teddy.source, "faster", walk="fast\n")
    teddy.commit(teddy.source, "faster still", walk="very fast\n")
    code, said = teddy.update(tried)
    assert code == 0 and (teddy.has("walk"), teddy.has("talk")) == ("fast\n", "good morning\n") and "live: says" in said
    assert teddy.git(teddy.his, "branch", "--format=%(refname:short)") == teddy.on() == "main"
    assert teddy.update(old)[0] == 0 and (teddy.has("walk"), teddy.has("talk")) == ("slow\n", "hello\n")  # exactly that one
    assert teddy.update()[0] == 0 and (teddy.has("walk"), teddy.has("talk")) == ("very fast\n", "good morning\n")


def test_what_he_changed_while_a_commit_was_checked_out_is_not_left_behind(teddy):
    """An older commit, or one that an older tools/update.sh was told, leaves him on no branch."""
    old = teddy.git(teddy.his, "rev-parse", "--short", "HEAD")
    teddy.git(teddy.his, "switch", "-q", "--detach", old)
    own = teddy.commit(teddy.his, "live: says good morning", talk="good morning\n")
    teddy.git(teddy.his, "push", "-q", "origin", f"{own}:refs/heads/teddy/good-morning")  # to be seen while it is tried
    teddy.commit(teddy.source, "faster", walk="fast\n")
    code, said = teddy.update()
    assert code == 0 and (teddy.has("walk"), teddy.has("talk")) == ("fast\n", "good morning\n")
    assert "live: says good morning" in said and teddy.git(teddy.his, "branch", "--format=%(refname:short)") == "main"
    # and now his main has gone on already while he runs the old version once more, with something new of his own
    assert teddy.update(old)[0] == 0
    teddy.commit(teddy.his, "live: nods", nod="twice\n")
    code, said = teddy.update()
    assert code == 0 and (teddy.has("walk"), teddy.has("talk"), teddy.has("nod")) == ("fast\n", "good morning\n", "twice\n")
    assert "live: nods" in said and not teddy.brings_back()
    assert teddy.update(old)[0] == 0
    own = teddy.commit(teddy.his, "auto: walks slower", walk="very slow\n")
    for where in ("main", old):
        code, said = teddy.update(where)
        assert code == 0 and teddy.git(teddy.his, "show", f"own/{own}:walk") == "very slow", said
        assert (f"wait on the branch own/{own}" in said and "auto: walks slower" in said) == (where == "main")
        assert teddy.brings_back() == ([f"bring_back own/{own}"] if where == "main" else [])


def test_nothing_of_a_branch_that_he_tried_out_gets_into_his_main(teddy):
    teddy.git(teddy.source, "switch", "-q", "-c", "claude/other-walk")
    other = teddy.commit(teddy.source, "another walk", walk="on tiptoe\n")
    teddy.git(teddy.source, "switch", "-q", "main")
    assert teddy.update(other)[0] == 0 and teddy.has("walk") == "on tiptoe\n"
    own = teddy.commit(teddy.his, "live: says good morning", talk="good morning\n")
    code, said = teddy.update()
    assert code == 0 and (teddy.has("walk"), teddy.has("talk")) == ("slow\n", "hello\n") and not teddy.brings_back()
    assert f"wait on the branch own/{own}" in said and "another walk" not in said


def test_locks_that_git_left_when_he_was_switched_off(teddy):
    lock = teddy.his / ".git/index.lock"
    lock.touch()
    assert teddy.update()[0] and lock.exists()  # somebody is at it just now
    os.utime(lock, (0, 0))
    assert teddy.update()[0] == 0 and not lock.exists()


def test_switched_off_while_he_got_his_new_name(teddy):
    """The new version is there, and his folder still has the old name: that comes first."""
    old = teddy.his.with_name("tonypi")
    (teddy.source / "tools").mkdir()
    teddy.commit(teddy.source, "his new name", **{"tools/to_teddy.py": "moves him\n"})
    teddy.git(teddy.his, "pull", "-q")
    teddy.his.rename(old)
    moves_him = f"mv {old} {teddy.his} && ln -s {teddy.his} {old}"
    program(teddy.root / "bin/python3", f'[ "$1 $2" = "{old}/tools/to_teddy.py him" ] && {moves_him}')
    for _ in range(2):  # and only once
        code, said = teddy.update()
        assert code == 0 and old.is_symlink(), said


def test_a_robot_that_still_has_his_old_name_is_updated_by_his_own_script(teddy):
    """Whoever sends him this one from another computer gets the same: the version that it brings moves him over."""
    old = teddy.his.with_name("tonypi")
    teddy.his.rename(old)
    program(old / "tools/update.sh", f'echo his own "$@" in "$PWD" >> {teddy.root}/did')
    assert teddy.update("abc")[0] == 0
    assert (teddy.root / "did").read_text() == f"his own abc in {old}\n"


def test_back_to_a_version_from_before_he_had_this_name(teddy):
    """tools/to_teddy.py of the version he has now moves him back, and the older version's own script does the rest."""
    did = teddy.root / "did"
    for name in ("uv", "python3"):
        program(teddy.root / "bin" / name, f'echo {name} "$@" >> {did}; case "$2" in him) cat "$1" >> {did};; esac')
    teddy.git(teddy.source, "mv", "src/teddypi", "src/other")
    program(teddy.source / "tools/update.sh", f'echo older "$@" in "$PWD" >> {did}')
    older = teddy.commit(teddy.source, "before")
    teddy.git(teddy.source, "mv", "src/other", "src/teddypi")
    teddy.commit(teddy.source, "his new name", **{"tools/to_teddy.py": "moves him\n"})
    assert teddy.update()[0] == 0
    left = teddy.his / "src/teddypi/__pycache__/body.pyc"  # Git leaves what Python has put there, and the folder with it
    left.parent.mkdir()
    left.touch()
    did.unlink()
    code, said = teddy.update(older)
    synced, moved, script, end = did.read_text().splitlines()
    assert code == 0, said
    assert synced.startswith("uv sync") and moved.endswith("/to_teddy.py him --back") and script == "moves him"
    assert end == f"older {older} in {teddy.his}"


def test_half_done_work_is_never_touched(teddy):
    teddy.commit(teddy.source, "faster", walk="fast\n")
    (teddy.his / "talk").write_text("in the middle of a sen")
    code, said = teddy.update()
    assert code == 1 and "Commit them on a branch first" in said and teddy.has("walk") == "slow\n"


def test_update_yourself_says_what_is_new_and_begins_a_moment_later(teddy, monkeypatch):
    began = teddy.root / "began"
    program(teddy.root / "bin/systemd-run", f'echo "$@" >> {began}')
    monkeypatch.setattr(version, "REPO", teddy.his)
    for name, value in teddy.env.items():
        monkeypatch.setenv(name, value)
    assert version.update() == [] and not began.exists()
    teddy.commit(teddy.source, "faster", walk="fast\n")
    teddy.commit(teddy.source, "Speaks more softly", talk="hello, hello\n")
    assert version.update() == ["Speaks more softly", "faster"]
    *how, what = began.read_text().split()
    assert {f"--on-active={version.IN_S}", "--unit=teddypi-update"} <= set(how) and what == str(teddy.his / "tools/update.sh")
    (teddy.his / "talk").write_text("in the middle of a sen")
    with pytest.raises(ValueError, match="at work on my code"):
        version.update()
    assert len(began.read_text().splitlines()) == 1


def test_what_he_is_building_goes_to_work_before_a_new_version(teddy, monkeypatch):
    began, did = teddy.root / "began", teddy.root / "did"
    program(teddy.root / "bin/systemd-run", f'for last; do echo "$last" >> {began}; done')
    monkeypatch.setattr(version, "REPO", teddy.his)
    for name, value in teddy.env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(shop, "running", lambda: [{"name": "whistle", "title": "my whistle"}])
    program(teddy.his / "tools/update.sh", f"echo the new version >> {did}")
    teddy.commit(teddy.his, "his script")
    teddy.commit(teddy.source, "faster", walk="fast\n")
    assert version.building() == ["my whistle"] and version.update() == ["faster"]
    *_, bash, c, what, name, python, script = began.read_text().splitlines()
    program(teddy.root / "python", f'echo "$@" >> {did}; exit 1')
    assert (bash, c, python) == ("bash", "-c", sys.executable) and script == str(teddy.his / "tools/update.sh")
    subprocess.run([bash, c, what, name, str(teddy.root / "python"), script], check=True)
    assert did.read_text() == "-m teddypi.core.version\nthe new version\n"  # whatever becomes of the first
    program(teddy.root / "bin/systemctl", "exit 0")
    with pytest.raises(ValueError, match="as soon as I am through with my whistle"):
        version.update()


def test_it_waits_until_he_has_built_it_and_nobody_needs_him(monkeypatch):
    at_work, free = [[{"name": "whistle", "wish": "whistle"}], []], []
    monkeypatch.setattr(shop, "running", lambda: at_work.pop(0))
    monkeypatch.setattr(parts, "wait_until_free", free.append)
    version.wait(told_s=0)
    assert not at_work and free == [["teddyd", "voice"]]


def the_check():
    spec = importlib.util.spec_from_file_location("health", HEALTH)
    health = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(health)
    return health


def test_only_what_he_has_written_himself_can_be_damaged(tmp_path, monkeypatch):
    health = the_check()
    monkeypatch.setattr(health, "user_dir", lambda: tmp_path)
    for name, text in {"brain/goals.json": "[]", "simulation/old.json": "{",
                       "pi/node_modules/openai/src/tsconfig.json": "{ // npm lets them write what they like here\n}"}.items():
        (tmp_path / name).parent.mkdir(parents=True)
        (tmp_path / name).write_text(text)
    assert health.files() == "all 1 can be read"
    (tmp_path / "brain/goals.json").write_text('[{"te')  # the power went
    with pytest.raises(health.Wrong, match="without: brain/goals.json$"):
        health.files()


def test_he_says_how_it_went_when_his_human_asked_him_for_it(teddy, monkeypatch):
    said = teddy.root / "said"
    program(teddy.his / ".venv/bin/python", f'echo "$@" >> {said}')
    (teddy.source / "tools").mkdir()
    teddy.commit(teddy.source, "he can look after himself", **{"tools/health.py": "\n"})
    (teddy.his / "talk").write_text("in the middle of a sen")
    assert teddy.update()[0] == 1 and not said.exists()  # somebody at the keyboard reads it there
    teddy.env["TEDDYPI_TELL"] = "1"
    assert teddy.update()[0] == 1 and "warn My update broke off" in said.read_text()
    teddy.git(teddy.his, "checkout", "-q", "talk")
    said.unlink()
    assert teddy.update()[0] == 0 and "health.py --wait 90 --tell" in said.read_text() and "broke off" not in said.read_text()

    health = the_check()

    def body() -> str:
        return "fine"

    def camera() -> str:
        raise health.Wrong("nothing comes from it")

    told = []
    monkeypatch.setattr(bus, "publish", lambda topic, data, src: told.append(data["text"]))
    monkeypatch.setattr(sys, "argv", ["health.py", "--tell"])
    moves = [{"name": name, "ok": True, "source": "basic moves"} for name in ("bow", "wave_right")]
    monkeypatch.setattr(health, "TeddydClient", lambda: SimpleNamespace(call=lambda op: {"moves": moves}))
    for parts, ends, says in (((body,), 0, "every part of me works. There are 2 moves that my body has never done."),
                              ((body, camera), 1, "something is wrong with my camera.")):
        monkeypatch.setattr(health, "PARTS", parts)
        with pytest.raises(SystemExit) as end:
            health.main()
        assert end.value.code == ends and says in told.pop()
