"""Signing in to the owner's plans. Teddy begins it himself, and all that is left for his human is a link and a code.

    from teddypi.mind import signin

    signin.start("codex")["says"]          # "Open auth.openai.com/codex/device, sign in, and type the code ABCD-12345."
    signin.start("antigravity")["url"]     # Google's page shows a code at the end: signin.answer("antigravity", code)
    signin.state("codex")["state"]         # "waiting", "done", "failed"

Each provider's own program does it, in a process of its own that waits for a quarter of an hour, whatever becomes of who
has asked for it. What there is to do lies in a file, so his voice, the page about his accounts and `teddy login` all show
the same. No password ever comes here: people type those on the provider's page.

    codex         from then on Codex renews the sign-in by itself (tools/share_chatgpt_login.py leaves it alone)
    antigravity   Google asks once
    pi            Google's AI Ultra plan in Pi. Google ends it after seven days
    claude        a token that is good for a year (`claude setup-token`)
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from collections.abc import Callable
from pathlib import Path

from teddypi.brain import root
from teddypi.core.files import keep, kept
from teddypi.mind import accounts, models

WAITS_S = 900  # for his human; the providers' own codes are good for about as long
FINISH_S = 60  # with the code in its hands a program is done after a second or two
PROGRAMS = {"codex": "codex", "antigravity": "agy", "claude": "claude", "pi": "pi"}
INSTALL = {"codex": "curl -fsSL https://chatgpt.com/codex/install.sh | sh",  # as their makers describe it
           "antigravity": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
           "pi": f"nice npm install --prefix {models.PI} --ignore-scripts --no-audit --no-fund @earendil-works/pi-coding-agent@1.12"}
SHOWS = {  # whose page it is, and what of it he needs at the end
    "claude": ("Claude", "the code that Claude shows at the end"), "antigravity": ("Google", "the code that Google shows at the end"),
    "pi": ("Google", "the address of the last page, which your browser can't open")}
CONTROL = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*([@-~])|\x1b[@-_]|\r")
WRONG = re.compile(r"✘|\berror\b|\binvalid\b|\bfailed\b|\bdenied\b|n't look like", re.I)
TOKEN = re.compile(r"(sk-ant-oat\d\d-[\w-]{20,})\s")


def _file() -> Path:
    return root() / "signin.json"


def _mail(account: str) -> Path:
    return root() / f"signin-{account}.code"


def state(account: str) -> dict:
    """{"state": "waiting", "url", "code" to type there, "says"}, or without a code but with "wants", which is what his human
    has to bring back from the page of "whose". "done", "failed" with "why", or "" when nobody has asked for it."""
    got = kept(_file(), {}).get(account) or {"state": ""}
    if got["state"] in ("starting", "waiting") and not _waits(got):
        return {"state": "failed", "why": "nobody came in time"}
    return got


def _waits(got: dict) -> bool:
    """Is its process still there? A number alone proves nothing: he may have been switched off meanwhile."""
    if time.time() - got["t"] > WAITS_S + 60:
        return False
    with contextlib.suppress(ProcessLookupError):
        os.kill(got["pid"], 0)
        return True
    return False


def _tell(account: str, **now) -> None:
    root().mkdir(parents=True, exist_ok=True)
    with open(_file().with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = kept(_file(), {})
        keep(_file(), old | {account: (old.get(account) or {}) | now | {"t": round(time.time())}}, 0o600)


def start(account: str, wait_s: float = 40) -> dict:
    """Begin, unless one is waiting already, and come back when there is something to do for his human."""
    if account not in FLOWS:
        raise ValueError(f"a sign-in with one of {', '.join(FLOWS)}")
    if state(account)["state"] not in ("starting", "waiting"):
        _mail(account).unlink(missing_ok=True)
        _tell(account, state="starting", pid=os.getpid(), url="", code="", whose="", wants="", says="", why="")
        p = subprocess.Popen([sys.executable, "-m", "teddypi.mind.signin", account], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        threading.Thread(target=p.wait, daemon=True).start()  # so that it does not stay behind as a zombie
    return finish(account, wait_s, until=("waiting", "done", "failed"))


def answer(account: str, code: str) -> None:
    """The code that the provider's page has shown at the end, or the address of the page (`SHOWS`)."""
    if state(account)["state"] != "waiting" or account not in SHOWS:
        raise ValueError(f"no sign-in with {accounts.NAMES.get(account, account)} waits for a code")
    keep(_mail(account), code.strip(), 0o600)


def finish(account: str, wait_s: float, until: tuple[str, ...] = ("done", "failed")) -> dict:
    end = time.monotonic() + wait_s
    while (now := state(account))["state"] not in until and time.monotonic() < end:
        time.sleep(0.2)
    return now


# ---- the process that waits -----------------------------------------------------------------------------------------

def run(account: str) -> int:
    """Everything of one sign-in. He says himself how it has ended: whoever has asked may have left."""
    name = accounts.NAMES[account]
    _tell(account, pid=os.getpid())
    try:
        FLOWS[account](_program(account), lambda **now: _tell(account, state="waiting", **now))
    except Exception as e:
        why = " ".join(TOKEN.sub("<token> ", str(e)).split())[:300] or type(e).__name__
        _tell(account, state="failed", why=why, url="", code="", whose="", wants="", says="")
        accounts.tell(account, f"The sign-in with {name} did not work: {why}")
        return 1
    finally:
        _mail(account).unlink(missing_ok=True)
    _tell(account, state="done", why="", url="", code="", whose="", wants="", says="")
    accounts.answered(account)
    accounts.tell(account, f"I am signed in with {name} again.")
    return 0


def _program(account: str) -> str:
    """The provider's own command line tool. If it is not there yet, it is now."""
    said = ""
    if not models.binary(PROGRAMS[account]) and account in INSTALL:
        p = subprocess.run(["bash", "-c", f"set -o pipefail; {INSTALL[account]}"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=WAITS_S / 2)
        said = (p.stderr or p.stdout)[-200:]
    if not (path := models.binary(PROGRAMS[account])):
        raise RuntimeError(f"{PROGRAMS[account]} is not installed. {said}")
    return path


def _codex(program: str, tell: Callable) -> None:
    """The sign-in with a code, into the Codex home that is his own. No browser on the robot is needed."""
    home = models.codex_home()
    home.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen([program, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, env=models.on_the_plan(CODEX_HOME=str(home)))
    end, over = time.monotonic() + WAITS_S, threading.Timer(WAITS_S, p.kill)
    over.start()
    try:
        for x in ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "teddypi", "version": "1"}}},
                  {"method": "initialized"},
                  {"id": 2, "method": "account/login/start", "params": {"type": "chatgptDeviceCode"}}):
            p.stdin.write(json.dumps(x) + "\n")
        p.stdin.flush()
        for line in p.stdout:
            d = json.loads(line)
            if d.get("id") == 2:
                if "error" in d:
                    raise RuntimeError(d["error"].get("message") or str(d["error"]))
                url, code = d["result"]["verificationUrl"], d["result"]["userCode"]
                tell(url=url, code=code, says=f"Open {url.removeprefix('https://')}, sign in, and type the code {code}.")
            elif d.get("method") == "account/login/completed":
                if not d["params"]["success"]:
                    raise RuntimeError(d["params"].get("error") or "ChatGPT said no")
                return
        raise RuntimeError("nobody typed the code in time" if time.monotonic() >= end else "Codex stopped in the middle")
    finally:
        over.cancel()
        p.kill()
        p.wait()


def _antigravity(program: str, tell: Callable) -> None:
    _terminal("antigravity", [program, "login", "--no-browser"], tell)
    if subprocess.run([program, "login", "--status"], capture_output=True, stdin=subprocess.DEVNULL, timeout=30,
                      env=models.on_the_plan()).returncode:
        raise RuntimeError("Google did not accept it")


def _pi(program: str, tell: Callable) -> None:
    """Google sends the browser back to the computer that Pi runs on, which only the browser of a robot could reach. The
    address of that page says all the same."""
    said = _terminal("pi", [program, "auth", "login", "google-ai-ultra", "--no-browser"], tell, **models.pi_env())
    if models.missing("pi"):
        raise RuntimeError(said.strip()[-200:])


def _claude(program: str, tell: Callable) -> None:
    if not (token := TOKEN.search(_terminal("claude", [program, "setup-token"], tell, until=TOKEN))):
        raise RuntimeError("Claude did not give a token")
    keep(models.claude_token(), token[1], 0o600)


def _terminal(account: str, cmd: list[str], tell: Callable, until: re.Pattern | None = None, **env: str) -> str:
    """A program that shows a link and wants a code typed. It gets a terminal of its own, wide enough for the whole link.
    Returns what it has said when it has ended, or said what it was asked for."""
    ours, its = os.openpty()
    fcntl.ioctl(its, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 4000, 0, 0))
    p = subprocess.Popen(cmd, stdin=its, stdout=its, stderr=its, start_new_session=True,
                         env=models.on_the_plan(BROWSER="/bin/false", TERM="xterm", **env))
    os.close(its)
    (whose, wants), out, told, given, end = SHOWS[account], "", False, 0, time.monotonic() + WAITS_S
    try:
        while time.monotonic() < end:
            if select.select([ours], [], [], 0.3)[0]:
                try:
                    piece = os.read(ours, 1 << 16)
                except OSError:  # Linux says it like this that the program is gone
                    piece = b""
                if not piece:
                    if p.wait(10):
                        raise RuntimeError(out[given:].strip()[-300:] or f"exit code {p.returncode}")
                    return out
                # some draw their words one by one, with a jump to the next column instead of a blank
                out += CONTROL.sub(lambda m: " " * (m[1] in ("C", "G", "H")), piece.decode(errors="replace"))
            elif given and (wrong := WRONG.search(out, given)):  # and has nothing to add
                raise RuntimeError(re.split("press enter", out[wrong.start():], flags=re.I)[0].strip(" ✘\n"))
            if until and until.search(out):
                return out
            if not told and (link := re.search(r"https://\S{20,}(?=\s)", out)):
                tell(url=link[0], whose=whose, wants=wants,
                     says=f"The link is on my page about my accounts. Open it, sign in, and paste there {wants}.")
                told = True
            if told and not given and (code := _code(account)):
                given, end = len(out), time.monotonic() + FINISH_S
                os.write(ours, code.encode())
                time.sleep(0.2)  # typed and then sent, as people do: what comes in one piece counts as pasted
                os.write(ours, b"\r")
        if not given:
            raise TimeoutError("nobody gave me the code in time")
        return out
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        os.close(ours)


def _code(account: str) -> str:
    try:
        return _mail(account).read_text().strip()
    except OSError:
        return ""


FLOWS: dict[str, Callable[[str, Callable], None]] = {"codex": _codex, "antigravity": _antigravity, "claude": _claude, "pi": _pi}


if __name__ == "__main__":
    sys.exit(run(sys.argv[1]))
