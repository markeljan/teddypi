"""Signing in with a link and a code (src/teddypi/mind/signin.py), with stand-ins for the providers' programs."""

import os
import stat
import sys
import time

import pytest

from teddypi.brain import cli
from teddypi.core import bus
from teddypi.mind import accounts, models, signin, tools

CODEX = """
import json, os, sys, time
for line in sys.stdin:
    d = json.loads(line)
    if d["method"] == "initialize":
        print(json.dumps({"id": 1, "result": {}}), flush=True)
    elif d["method"] == "account/login/start":
        assert d["params"] == {"type": "chatgptDeviceCode"}
        print(json.dumps({"id": 2, "result": {"type": "chatgptDeviceCode", "loginId": "x", "userCode": "ABCD-12345",
                                              "verificationUrl": "https://auth.openai.com/codex/device"}}), flush=True)
        end = time.monotonic() + 20
        while not os.path.exists(HERE + "/typed"):
            time.sleep(0.02)
            assert time.monotonic() < end
        ok = open(HERE + "/typed").read() == "ABCD-12345"
        if ok:
            open(os.environ["CODEX_HOME"] + "/auth.json", "w").write("{}")
        print(json.dumps({"method": "account/login/completed", "params": {"success": ok, "error": None if ok else "it was declined"}}), flush=True)
"""
# in a terminal, with colours, and the link longer than a line
AGY = """
import os, sys
in_a_file = os.environ.get("AGY_CLI_FORCE_FILE_TOKEN_STORAGE") == "true"  # as on a computer without a keyring
if "--status" in sys.argv:
    sys.exit(0 if in_a_file and os.path.exists(HERE + "/google") else 1)
assert sys.argv[1:] == ["login", "--no-browser"] and sys.stdin.isatty() and os.get_terminal_size().columns > 1000
print("\\x1b[1mOpen this link:\\x1b[0m\\n\\n  https://accounts.google.com/o/oauth2/auth?" + "x" * 400 + "\\n", flush=True)
if input("Code: ") == "4/0Ab-c" and in_a_file:
    open(HERE + "/google", "w").close()
"""
# Google sends the browser to this computer, which is not where the browser is
PI = """
import json, os, sys
assert sys.argv[1:] == ["auth", "login", "google-ai-ultra", "--no-browser"] and sys.stdin.isatty()
print("Open this URL to sign in:\\r\\n  https://accounts.google.com/o/oauth2/v2/auth?state=s1&" + "x" * 400 + "\\r\\n"
      "Google may log and review prompts.\\r\\n  Unpaid Services terms: https://ai.google.dev/gemini-api/terms#unpaid-services", flush=True)
if "state=s1&" not in input("Paste the final URL from its address bar here: "):
    sys.exit("Failed to log in to Google AI Ultra plan: State mismatch")
open(os.environ["PI_CODING_AGENT_DIR"] + "/auth.json", "w").write(json.dumps({"google-ai-ultra": {"type": "oauth"}}))
print("Logged in to Google AI Ultra plan")
"""
# it draws its words one by one, and stays when it is done
CLAUDE = """
import sys, time
assert sys.argv[1:] == ["setup-token"]
print("\\x1b[2J\\x1b[HBrowser\\x1b[9Gdidn't\\x1b[16Gopen?\\r\\n\\r\\n\\x1b]8;id=1;https://x.y/not-this-one-but-the-other\\x07"
      "https://claude.ai/oauth/authorize?code=true&x=1\\x1b]8;;\\x07\\r\\n", flush=True)
code = input("Paste code here if prompted > ")
if "#" not in code:
    print("\\r\\n\\x1b[2G\\u2718 That\\x1b[9Gdoesn't\\x1b[17Glook like the full code.\\r\\n Press Enter to retry", flush=True)
else:
    print("Your OAuth token (valid for 1 year):\\r\\n\\x1b[33msk-ant-oat01-" + "a" * 60 + "\\x1b[0m\\r\\n", flush=True)
time.sleep(20)
"""


@pytest.fixture
def here(tmp_path, monkeypatch):
    his_pi = tmp_path / ".local/share/teddypi/pi/node_modules/.bin"
    for folder in (tmp_path / "bin", tmp_path / "codex-home", tmp_path / ".config/teddypi/pi", his_pi):
        folder.mkdir(parents=True)
    for name, code in (("codex", CODEX), ("agy", AGY), ("claude", CLAUDE), ("pi", PI)):
        p = (his_pi if name == "pi" else tmp_path / "bin") / name
        p.write_text(f"#!{sys.executable}\nHERE = {str(tmp_path)!r}\n{code}")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("TEDDYPI_LIVE_CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setenv("HOME", str(tmp_path))  # for the process that waits
    monkeypatch.setattr(models, "CODEX_HOME", tmp_path / "codex-home")
    monkeypatch.setattr(models, "PI_HOME", tmp_path / ".config/teddypi/pi")
    monkeypatch.setattr(models, "PI", tmp_path / ".local/share/teddypi/pi")
    return tmp_path


def test_chatgpt_with_a_code_that_he_can_say(here):
    accounts.refused("codex", "401 Unauthorized", until=9e9)
    now = signin.start("codex")
    assert now["state"] == "waiting" and now["code"] == "ABCD-12345"
    assert now["says"] == "Open auth.openai.com/codex/device, sign in, and type the code ABCD-12345."
    assert signin.start("codex")["t"] == now["t"]  # asked again, it is the same one
    (here / "typed").write_text("ABCD-12345")
    done = signin.finish("codex", 5)
    assert done["state"] == "done" and not done["code"] and (here / "codex-home/auth.json").exists()
    assert not accounts.resting("codex")
    assert "I am signed in with ChatGPT again." in [e.data["text"] for e in bus.recent() if e.topic == "warn"]


def test_any_brain_can_begin_it(here):
    assert tools.sign_in("codex") == "Open auth.openai.com/codex/device, sign in, and type the code ABCD-12345."
    (here / "typed").write_text("ABCD-12345")
    signin.finish("codex", 5)
    assert "no sign-in with ChatGPT waits" in tools.sign_in("codex", code="x")
    assert tools.sign_in("antigravity").endswith(" The link: https://accounts.google.com/o/oauth2/auth?" + "x" * 400)
    assert tools.sign_in("antigravity", code="4/0Ab-c") == "Signed in."
    assert tools.sign_in("claude") and tools.sign_in("claude", code="abc") == "It did not work: That doesn't look like the full code."


def test_he_says_so_when_it_did_not_work(here):
    signin.start("codex")
    (here / "typed").write_text("no")
    assert signin.finish("codex", 5)["why"] == "it was declined"
    (here / "typed").unlink()
    assert signin.start("codex")["state"] == "waiting"  # and once more
    (here / "typed").write_text("no")
    signin.finish("codex", 5)


def test_google_gives_a_code_back(here, capsys):
    assert cli.main(["login", "antigravity"]) == 0
    said = capsys.readouterr().out
    assert "https://accounts.google.com/o/oauth2/auth?" + "x" * 400 + "\n" in said and "teddy login antigravity" in said
    assert cli.main(["login", "antigravity", " 4/0Ab-c "]) == 0
    assert "signed in" in capsys.readouterr().out and (here / "google").exists()


def test_pi_needs_the_address_of_the_last_page(here):
    now = signin.start("pi")
    assert now["url"] == "https://accounts.google.com/o/oauth2/v2/auth?state=s1&" + "x" * 400 and now["whose"] == "Google"
    assert now["says"].endswith("and paste there the address of the last page, which your browser can't open.")
    assert models.missing("pi") == "Pi is not signed in with Google"
    signin.answer("pi", "http://127.0.0.1:4/oauth2callback?state=old&code=4/x")
    assert signin.finish("pi", 5)["why"].endswith("State mismatch")
    signin.start("pi")
    signin.answer("pi", "http://127.0.0.1:5/oauth2callback?state=s1&code=4/x")
    assert signin.finish("pi", 5)["state"] == "done" and not models.missing("pi")


def test_a_token_for_a_year(here):
    assert signin.start("claude")["url"] == "https://claude.ai/oauth/authorize?code=true&x=1"
    signin.answer("claude", "abc")
    assert signin.finish("claude", 5)["why"] == "That doesn't look like the full code."
    signin.start("claude")
    signin.answer("claude", "abc#def")
    assert signin.finish("claude", 5)["state"] == "done"
    file = models.claude_token()
    assert file.read_text().strip() == "sk-ant-oat01-" + "a" * 60 and stat.S_IMODE(file.stat().st_mode) == 0o600


def test_a_program_that_is_not_there_yet_is_fetched(here):
    (here / "bin/agy").rename(here / "agy")
    curl = here / "bin/curl"
    curl.write_text(f"#!/bin/sh\necho mv {here}/agy {here}/bin/agy\n")
    curl.chmod(0o755)
    assert signin.start("antigravity")["url"].startswith("https://accounts.google.com/")
    signin.answer("antigravity", "4/0Ab-c")
    assert signin.finish("antigravity", 5)["state"] == "done"
    (here / "bin/agy").unlink()
    curl.write_text("#!/bin/sh\necho 'no network' >&2\nexit 6\n")
    assert signin.start("antigravity")["why"] == "agy is not installed. no network"
    with pytest.raises(ValueError):
        signin.start("gemini")


def test_one_that_was_interrupted_does_not_wait_for_ever(here, monkeypatch):
    first = signin.start("codex")
    assert first["state"] == "waiting"
    os.kill(first["pid"], 9)
    end = time.monotonic() + 5
    while signin.state("codex")["state"] == "waiting" and time.monotonic() < end:
        time.sleep(0.02)
    assert signin.state("codex")["state"] == "failed"
    again = signin.start("codex")
    assert again["state"] == "waiting" and again["pid"] != first["pid"]
    monkeypatch.setattr(signin, "WAITS_S", -61)  # after a night without power that number may be anybody's
    assert signin.state("codex")["state"] == "failed"
    os.kill(again["pid"], 9)
