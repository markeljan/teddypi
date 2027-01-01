"""The newest version of him: when his human asks for it ("update yourself"), and by himself where somebody has switched that on
(the setting "automatic updates"). His workshop changes him over as to any other branch of his (`change_over` in
workshop/builder.py, with tools/update.sh): what somebody waits for goes to work first, and a version that leaves him without his
voice or his body he leaves again by himself."""

from __future__ import annotations

import contextlib
import logging
import subprocess
import time
from pathlib import Path

from teddypi.core import bus

log = logging.getLogger("teddypi.version")
REPO = Path(__file__).resolve().parents[3]
IN_S = 8  # it begins about so long after the last word: by then he has said what is new
BY_HIMSELF = False  # he gets his newest version without being asked, as soon as nobody needs him
LOOKS_S, AGAIN_S = 1800, 300  # so often he looks whether there is one, and so soon again when GitHub did not answer
RIPE_S = 3600  # nobody has added anything to it for so long: most of what is wrong with it is found and put right by then
ALONE_S = 180  # nobody has talked with him or touched him for so long
SOON_S = 600  # what he has to ring or to do within this time might come too late: he may need that long if it does not work
TRIES = 2  # one that does not work he tries once more, and then he waits for the next
LOW_MV = 11_000  # below that he might go off in the middle of it

_next = time.monotonic() + ALONE_S  # whoever has just switched him on wants something of him


def _run(*args: str) -> str:
    """What it prints. ValueError with its last words when it fails."""
    try:
        got = subprocess.run(args, cwd=REPO, capture_output=True, text=True, timeout=45, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"{args[0]}: {e}") from None
    if got.returncode:
        raise ValueError((got.stderr or got.stdout).strip()[-300:] or f"{' '.join(args[:2])} failed")
    return got.stdout.strip()


def building() -> list[str]:
    """What he is building just now, and somebody waits for."""
    from teddypi.workshop import shop

    return [shop.called(b) for b in shop.running() if not b.get("branch")]


def newer() -> list[str]:
    """What GitHub has that he does not have, the latest first. What he has built himself is there as a copy, and nothing new."""
    _run("git", "fetch", "-q", "origin")
    return _run("git", "log", "--no-merges", "--cherry-pick", "--right-only", "--format=%s", "HEAD...origin/main").splitlines()


def _news(ref: str) -> list[str]:
    """What is new in that version of him for whoever lives with him, in his own words."""
    from teddypi.mind import since

    try:
        return since.lines(_run("git", "show", f"{ref}:NEWS.md"))
    except ValueError:  # he had none yet
        return []


def update(**how) -> list[str]:
    """Begins it if there is a newer version, and says what is new in it: what anybody will notice, and where nothing is, what
    has been changed. ValueError: not now."""
    from teddypi.workshop import shop

    if new := newer():
        had = _news("HEAD")
        new = [line for line in _news("origin/main") if line not in had] or new
        if changed := _run("git", "status", "--porcelain", "--untracked-files=no"):
            raise ValueError(f"somebody is at work on my code: {changed[:200]}")
        if at := [b["name"] for b in shop.running() if b.get("branch") == "main"]:
            if not how:  # he has begun by himself, and now somebody wants to hear how it goes
                shop.update(at[0], unasked=False)
            first = building()
            raise ValueError("it is on its way already" + (f", and comes as soon as I am through with {first[0]}" if first else ""))
        shop.branch("main", to=_run("git", "rev-parse", "origin/main"), new=new, **how)
    return new


# ---- by himself -----------------------------------------------------------------------------------------------------


def by_himself() -> bool:
    """The program of his abilities asks every minute. True: his newest version is on its way, because he may get it unasked and
    nobody needs him. Not when somebody has put him on another branch or an older version: they want him there."""
    global _next
    if not BY_HIMSELF or time.monotonic() < _next:
        return False
    if why := needed():
        log.debug("no new version now: %s", why)
        return False
    _next = time.monotonic() + LOOKS_S
    try:
        if _run("git", "branch", "--show-current") != "main" or not newer():
            return False
        commit, when = _run("git", "log", "-1", "--format=%H %ct", "origin/main").split()
        return time.time() - int(when) > RIPE_S and not in_vain(commit) and bool(update(unasked=True))
    except ValueError as e:
        log.info("no new version now: %s", e)
        _next = time.monotonic() + AGAIN_S
        return False


def in_vain(commit: str) -> bool:
    """Has he tried this one, and it did not work, or somebody did not want it?"""
    from teddypi.workshop import shop

    went = [b["state"] for b in shop.builds() if b.get("to") == commit]
    return went.count("failed") >= TRIES or bool({"stopped", "undone"} & {*went})


def needed() -> str:
    """Who would miss him if he started anew now. "": nobody."""
    from teddypi import abilities
    from teddypi.core.client import BodyError, LabClient
    from teddypi.mind import signin
    from teddypi.teddyd.client import TeddydClient, TeddydError
    from teddypi.voice.client import VoiceClient
    from teddypi.workshop import builder, parts, shop

    if first := building():
        return f"I am building {first[0]}"
    if any(b["state"] == "live" and not shop.public(b) and time.time() - b.get("live_at", 0) < 1.5 * builder.KEEP_S for b in shop.builds()):
        return "what I have just built is on its way to GitHub"
    if any(signin.state(account)["state"] in ("starting", "waiting") for account in signin.FLOWS):
        return "somebody signs me in"
    if parts.promised(SOON_S):
        return "I have promised something for the next minutes"
    with contextlib.suppress(abilities.AbilityError):
        if at := abilities.ask("list")["at"]:
            return f"I am at {at[0]}"
    with contextlib.suppress(BodyError):
        if LabClient().call("world", timeout=5).get("practises"):
            return "I practise"
    if parts.busy(["teddyd", "voice"], quiet=True):
        return "I move, or somebody talks with me"
    ago = [time.time() - ev.t for ev in bus.recent("heard", "said", "moved", n=1)]  # a voice that has just started knows nothing of it
    with contextlib.suppress(OSError, RuntimeError):
        voice = VoiceClient(timeout=3).status()
        ago += [s for who, s in ((voice.get("companion") or {}).get("ago_s") or {}).items() if s is not None and who != "person"]
        if voice["busy"] or (voice.get("autonomy") or {}).get("session"):
            return "I am at work on something"
    if min(ago, default=ALONE_S) < ALONE_S:
        return "somebody was with me a moment ago"
    with contextlib.suppress(OSError, TeddydError):
        body = TeddydClient().state(fresh=True)
        if body.get("held"):
            return "somebody holds me"
        if 0 < (body.get("battery_mv") or 0) < LOW_MV:
            return "my battery is low"
    return ""
