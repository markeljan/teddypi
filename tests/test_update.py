"""tools/update.sh with a repository of its own: what becomes of the changes he made to his own code."""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from teddypi.core import bus, version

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
        for name in ("python", "teddypi-sim"):
            program(self.his / ".venv/bin" / name, "exit 0")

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
    assert teddy.update()[0] == 0 and teddy.has("walk") == "fast\n" and teddy.git(teddy.his, "branch", "--show-current") == "main"


def test_what_he_changed_himself_stays_on_top_of_the_new_version(teddy):
    own = teddy.commit(teddy.his, "live: says good morning", talk="good morning\n")
    teddy.commit(teddy.source, "faster", walk="fast\n")
    code, said = teddy.update()
    assert code == 0 and (teddy.has("walk"), teddy.has("talk")) == ("fast\n", "good morning\n")
    assert "on top of the new version" in said and f"{own} live: says good morning" in said
    teddy.git(teddy.source, "pull", "-q", str(teddy.his), "main")  # and once it is in everybody's version there is nothing to tell
    assert "own changes" not in teddy.update()[1] and not teddy.git(teddy.his, "log", "origin/main..main")


def test_what_does_not_fit_the_new_version_waits_on_a_branch(teddy):
    own = teddy.commit(teddy.his, "auto: walks slower", walk="very slow\n")
    teddy.commit(teddy.source, "faster", walk="fast\n")
    code, said = teddy.update()
    assert code == 0 and teddy.has("walk") == "fast\n" and f"on the branch own/{own}" in said and "auto: walks slower" in said
    assert teddy.git(teddy.his, "show", f"own/{own}:walk") == "very slow" and not teddy.git(teddy.his, "status", "--porcelain")
    assert teddy.update(own)[0] == 0 and teddy.has("walk") == "very slow\n"  # the way back


def test_what_he_changed_while_a_commit_was_checked_out_is_not_left_behind(teddy):
    """An update to a commit leaves him on no branch, as on 2026-12-24. The next one goes back to main."""
    old = teddy.git(teddy.his, "rev-parse", "--short", "HEAD")
    assert teddy.update(teddy.commit(teddy.source, "faster", walk="fast\n"))[0] == 0
    own = teddy.commit(teddy.his, "live: says good morning", talk="good morning\n")
    teddy.commit(teddy.source, "faster still", walk="very fast\n")
    code, said = teddy.update()
    assert code == 0 and (teddy.has("walk"), teddy.has("talk")) == ("very fast\n", "good morning\n")
    assert f"{own} live: says good morning" in said and teddy.git(teddy.his, "branch", "--format=%(refname:short)") == "main"
    teddy.git(teddy.his, "reset", "-q", "--hard", "origin/main")
    assert teddy.update(old)[0] == 0
    own = teddy.commit(teddy.his, "auto: walks slower", walk="very slow\n")  # on the old version, and main has gone on
    for where in ("main", old):
        code, said = teddy.update(where)
        assert code == 0 and teddy.git(teddy.his, "show", f"own/{own}:walk") == "very slow", said
        assert (f"wait on the branch own/{own}" in said and "auto: walks slower" in said) == (where == "main")


def test_switched_off_while_he_got_his_new_name(teddy):
    """The new version is there, and his folder still has the old name: that comes first."""
    old = teddy.his.with_name("tonypi")
    (teddy.source / "tools").mkdir()
    teddy.commit(teddy.source, "his new name", **{"tools/to_teddy.py": "moves him\n"})
    teddy.git(teddy.his, "pull", "-q")
    teddy.his.rename(old)
    program(teddy.root / "bin/python3", f'[ "$1 $2" = "{old}/tools/to_teddy.py him" ] && mv {old} {teddy.his} && ln -s {teddy.his} {old}')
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

    spec = importlib.util.spec_from_file_location("health", HEALTH)
    health = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(health)

    def body() -> str:
        return "fine"

    def camera() -> str:
        raise health.Wrong("nothing comes from it")

    told = []
    monkeypatch.setattr(bus, "publish", lambda topic, data, src: told.append(data["text"]))
    monkeypatch.setattr(sys, "argv", ["health.py", "--tell"])
    for parts, ends, says in (((body,), 0, "every part of me works"), ((body, camera), 1, "something is wrong with my camera")):
        monkeypatch.setattr(health, "PARTS", parts)
        with pytest.raises(SystemExit) as end:
            health.main()
        assert end.value.code == ends and says in told.pop()
