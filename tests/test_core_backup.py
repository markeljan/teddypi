"""Everything he remembers and has learned as one file, and back again."""

import io
import json
import subprocess
import time
import zipfile

import pytest

from teddypi.core import backup
from teddypi.core.files import keep
from teddypi.core.paths import user_dir
from teddypi.mind.memory import Memory

KEYS = {"lab/token": "the key of his page", "brain/claude-token": "a sign-in"}
STAYS = "simulation/model.json", "home/moves/a.jpg", "lab/reports/1.json", "workshop/trees/hum/a.py", "recordings/1.npz"


def git(folder, *args):
    return subprocess.run(["git", "-C", folder, "-c", "user.name=Teddy", "-c", "user.email=teddy@robot.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def his(tmp_path, monkeypatch):
    """Two robots, or one with an old card and a new one: `his("old")` is the one that everything is about from now on."""
    for name in "TEDDYPI_BRAIN_DIR", "TEDDYPI_LIVE_DIR":
        monkeypatch.delenv(name)
    git(tmp_path, "init", "-q", "-b", "main", "github")
    git(tmp_path / "github", "commit", "-q", "--allow-empty", "-m", "all of him")

    def his(name):
        monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / name))
        monkeypatch.setattr(backup, "REPO", tmp_path / f"{name}-code")
        if not backup.REPO.exists():
            git(tmp_path, "clone", "-q", "github", backup.REPO)
        return tmp_path / name

    his("old")
    memory = Memory()
    memory.note("They like walnut cake.")
    memory.close()
    keep(user_dir() / "settings.json", {"volume": 40})
    keep(user_dir() / "lab/moves/my_wave.json", {"name": "my_wave"})
    keep(user_dir() / "abilities/room_map/home/1.jpg", "a picture")  # what people call a room can be anything
    for name, text in KEYS.items():
        keep(user_dir() / name, text, 0o600)
    for name in STAYS:
        keep(user_dir() / name, "")
    return his


def test_on_a_new_card_he_has_all_of_it_again(his, tmp_path):
    git(backup.REPO, "branch", "own/hum")
    (backup.REPO / "hum.py").write_text("hm")
    git(backup.REPO, "add", "hum.py")
    git(backup.REPO, "commit", "-q", "-m", "live: hums")
    (backup.REPO / ".env").write_text("# his voice\nVOICE_KEY=his-voice\nOTHER_KEY=\n")
    made = b"".join(backup.pack())
    with zipfile.ZipFile(io.BytesIO(made)) as z:
        says, names = z.read("READ ME.txt").decode(), set(z.namelist())
    assert names == {"READ ME.txt", "code.bundle", "brain/memory.sqlite", "settings.json", "lab/moves/my_wave.json",
                     "abilities/room_map/home/1.jpg"}
    assert all(name in says and text.encode() not in made for name, text in KEYS.items())
    assert ".env: VOICE_KEY\n" in says and "his-voice" not in says and "OTHER_KEY" not in says
    (tmp_path / backup.name()).write_bytes(made)

    new = his("new")
    Memory().note("He has just been set up.")  # and is switched off in the middle of it
    Memory().backup()
    keep(user_dir() / "settings.json", {"volume": 90})
    keep(user_dir() / "lab/token", "the key of the new page", 0o600)
    aside = backup.put_back(tmp_path / backup.name())
    assert sorted(p.name for p in new.iterdir()) == ["abilities", "brain", "lab", "settings.json"]
    assert {p.name for p in (new / "brain").iterdir()} == {"memory.sqlite"}
    assert [n["text"] for n in Memory().notes()] == ["They like walnut cake."]
    assert json.loads((new / "settings.json").read_text()) == {"volume": 40}
    assert (new / "abilities/room_map/home/1.jpg").read_text() == "a picture"
    assert (new / "lab/token").read_text() == "the key of the new page"
    assert json.loads((aside / "settings.json").read_text()) == {"volume": 90}
    assert [n["text"] for n in Memory(aside / "brain/memory.sqlite").notes()] == ["He has just been set up."]
    assert git(backup.REPO, "log", "-1", "--format=%s", "refs/copy/main") == "live: hums"


def test_what_his_card_cannot_read_any_more_comes_from_his_own_last_copy(his, tmp_path):
    memory = Memory()
    memory.backup()
    memory.close()
    memory.path.write_bytes(bytes(99999))
    (tmp_path / "copy.zip").write_bytes(b"".join(backup.pack()))
    his("new")
    Memory().note("He has just been set up.")
    backup.put_back(tmp_path / "copy.zip")
    assert Memory().mend() and [n["text"] for n in Memory().notes()] == ["They like walnut cake."]


def test_a_mac_unpacks_it_and_compresses_it_again(his, tmp_path):
    with zipfile.ZipFile(io.BytesIO(b"".join(backup.pack()))) as z, zipfile.ZipFile(tmp_path / "mac.zip", "w") as mac:
        mac.mkdir("teddy-2027-01-01")
        for name in z.namelist():
            mac.writestr(f"teddy-2027-01-01/{name}", z.read(name))
            mac.writestr(f"__MACOSX/teddy-2027-01-01/{name.rpartition('/')[0]}/._{name.rpartition('/')[2]}", "a Mac's")
        mac.writestr("teddy-2027-01-01/lab/.DS_Store", "a Mac's")
    new = his("new")
    backup.put_back(tmp_path / "mac.zip")
    assert [n["text"] for n in Memory().notes()] == ["They like walnut cake."]
    assert sorted(p.name for p in new.iterdir()) == ["abilities", "brain", "lab", "settings.json"]
    assert not [p for p in new.rglob("*") if p.name[0] in "._"]


def test_anything_else_changes_nothing(his, tmp_path):
    with zipfile.ZipFile(tmp_path / "holiday.zip", "w") as z:
        z.writestr("settings.json", "{}")
    with pytest.raises(ValueError, match="no copy of Teddy"):
        backup.put_back(tmp_path / "holiday.zip")
    made = bytearray(b"".join(backup.pack()))
    made[made.index(b"settings.json") + 20] ^= 0xFF  # one byte has gone wrong on its way
    (tmp_path / "damaged.zip").write_bytes(made)
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        backup.put_back(tmp_path / "damaged.zip")
    assert json.loads((user_dir() / "settings.json").read_text()) == {"volume": 40} and not list(tmp_path.glob("old.before*"))


def test_his_page_gives_it_to_whoever_has_his_own_key(his):
    """The code on the page is there for a guest's phone too, which keeps the key that it has read there. Before, that was his
    own."""
    from types import SimpleNamespace

    import segno
    from starlette.testclient import TestClient

    from teddypi.lab.server import WEB, code_key, create_app

    page = TestClient(create_app(SimpleNamespace(listeners=[], live=None), None, token="secret"))
    assert page.get("/copy").status_code == 401
    got = page.get("/copy?token=secret")
    assert got.headers["content-disposition"] == f'attachment; filename="teddy-{time.strftime("%Y-%m-%d")}.zip"'
    assert "brain/memory.sqlite" in zipfile.ZipFile(io.BytesIO(got.content)).namelist()
    assert 'href="/copy"' in (WEB / "live.html").read_text()
    guest, code, drawn, html = TestClient(page.app), f"/live?token={code_key('secret')}", io.BytesIO(), {"accept": "text/html"}
    segno.make(f"http://testserver{code}", error="m").save(drawn, kind="svg", scale=6, border=2)
    assert page.get("/api/phone.svg").content == drawn.getvalue()
    assert guest.get(code).status_code == guest.get("/made/", headers=html).status_code == 200
    refused = guest.get("/copy", headers=html)
    assert refused.status_code == 403 and "with his own link" in refused.text and "secret" not in str(guest.cookies)
    for phone in ("iPhone; CPU iPhone OS 20_1 like Mac OS X) Mobile/15E148 Safari/604.1", "Linux; Android 16; K) Chrome/144.0"):
        assert page.get("/copy", headers={"user-agent": f"Mozilla/5.0 ({phone}"}).status_code == 403
    assert page.get(code).status_code == page.get("/copy").status_code == 200  # whoever had his own key keeps it
