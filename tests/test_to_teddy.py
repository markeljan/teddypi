"""His new name (tools/to_teddy.py): nothing keeps the old one by mistake, and work begun under it comes over."""

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).parents[1]
SCRIPT = REPO / "tools/to_teddy.py"
spec = importlib.util.spec_from_file_location("to_teddy", SCRIPT)
to_teddy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(to_teddy)
renamed = to_teddy.renamed


def test_nothing_here_has_the_old_name_by_mistake():
    """Something on purpose? Then KEEP in tools/to_teddy.py should know it."""
    if not (REPO / ".git").exists() or not shutil.which("git"):
        pytest.skip("needs the Git checkout")
    wrong = []
    for path in to_teddy.files(REPO):
        name = str(path.relative_to(REPO))
        try:
            text = path.read_text()
        except UnicodeDecodeError:  # a picture, a film
            text = ""
        wrong += [name] * (renamed(name) != name)
        wrong += [f"{name}: {a.strip()[:120]}" for a, b in zip(text.splitlines(), renamed(text).splitlines()) if a != b]
    assert not wrong


@pytest.mark.parametrize("old, new", [
    ("from tonypi.tonyd.client import TonydClient", "from teddypi.teddyd.client import TeddydClient"),
    ("TONYPI_PAN=1 /run/tonypi/tonyd.sock", "TEDDYPI_PAN=1 /run/teddypi/teddyd.sock"),
    ("Tony's hands. TonyPi's hands.", "Teddy's hands. TeddyPi's hands."),
    ('_MAGIC = b"TONYFED2"', '_MAGIC = b"TEDDYFD2"'),  # eight bytes, or nobody can read his senses
    ("https://github.com/Hiwonder/TonyPi and PAB47's TonyPi Pro", None),
    ('"Tony", as people say it to him: say "Tony"', '"Teddy", as people say it to him: say "Tony"'),
    ('WORDS = ["HEY TONY", "OK TONY"]', None),
])
def test_what_it_changes_and_what_it_leaves(old, new):
    assert renamed(old) == (new or old) and renamed(renamed(old)) == renamed(old)


def test_work_begun_under_the_old_name_comes_over(tmp_path):
    """Two people branch off. One changes a file and adds another while the main version gets its new name and goes on."""
    if not shutil.which("git"):
        pytest.skip("needs git")
    env = {**os.environ, "HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1"}
    (tmp_path / ".gitconfig").write_text("[user]\nname = Teddy\nemail = teddy@example.org\n[init]\ndefaultBranch = main\n")

    def git(where: Path, *args: str) -> str:
        return subprocess.run(["git", "-C", str(where), *args], env=env, check=True, capture_output=True, text=True).stdout.strip()

    def write(where: Path, message: str, files: dict[str, str]) -> None:
        for name, text in files.items():
            (where / name).parent.mkdir(parents=True, exist_ok=True)
            (where / name).write_text(text)
        git(where, "add", "-A")
        git(where, "commit", "-q", "-m", message)

    def script(where: Path, *args: str) -> str:
        got = subprocess.run(["python3", str(SCRIPT), *args], env=env, cwd=where, capture_output=True, text=True)
        return got.stdout + got.stderr

    main, mine = tmp_path / "main", tmp_path / "mine"
    lines = [f"tony line {i}\n" for i in range(20)]
    git(tmp_path, "init", "-q", str(main))
    write(main, "old", {"src/tonypi/tonyd/body.py": "".join(lines), "docs/a.md": "Hiwonder TonyPi is not Tony.\n"})
    git(tmp_path, "clone", "-q", str(main), str(mine))
    write(mine, "mine", {"src/tonypi/tonyd/body.py": "".join([*lines[:3], "Tony waves\n", *lines[3:]]), "src/tonypi/new.py": "import tonypi\n"})
    assert "still has the old name" in script(mine, "carry")

    write(main, "the last one with the old name", {"src/tonypi/tonyd/body.py": "".join([*lines, "tony the last\n"])})
    (main / "tools").mkdir()
    shutil.copy(SCRIPT, main / "tools")
    assert ".: 2 files" in script(main, "rename", ".")
    write(main, "R", {})
    write(main, "F", {"docs/a.md": "Hiwonder TonyPi is not Teddy. He is.\n", "provision/systemd/tonypi-tonyd.service": "to_teddy.py him\n"})

    (mine / "half").write_text("done")
    assert "Commit everything first" in script(mine, "carry")
    (mine / "half").unlink()
    said = script(mine, "carry")
    assert "Done: this branch has the new name" in said and not git(mine, "status", "--porcelain")
    assert git(mine, "ls-files").split() == ["docs/a.md", "provision/systemd/tonypi-tonyd.service", "src/teddypi/new.py",
                                             "src/teddypi/teddyd/body.py", "tools/to_teddy.py"]
    body = (mine / "src/teddypi/teddyd/body.py").read_text().splitlines()
    assert body[3] == "Teddy waves" and body[-1] == "teddy the last" and "tony" not in "".join(body)
    assert git(mine, "diff", "--name-only", "origin/main").split() == ["src/teddypi/new.py", "src/teddypi/teddyd/body.py"]
    assert "has the new name already" in script(mine, "carry")


def test_an_update_from_the_old_name_finds_what_it_restarts():
    """tools/update.sh of a version with the old name restarts tonypi-tonyd and then tonypi-mcp, and starts tonypi-voice."""
    units = REPO / "provision/systemd"
    old = sorted(p.name for p in units.glob("tonypi-*"))
    assert old == ["tonypi-mcp.service", "tonypi-tonyd.service", "tonypi-voice.service"]
    assert all(to_teddy.signpost(units / name) and "Type=oneshot" in (units / name).read_text() for name in old)
    assert "tools/to_teddy.py him" in (units / "tonypi-tonyd.service").read_text()
