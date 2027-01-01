"""What he builds into himself: begun with a wish, done by a process of its own, told when it works.

    from teddypi import workshop

    workshop.start("whistle when somebody comes in", said=last_lines_of_the_talk)   # returns at once
    workshop.status()     # "I have been at work on my whistle for two minutes. Right now I am making the tune."
    workshop.keep()       # it stays (or: yes, when he has asked something)
    workshop.undo()       # as he was before
    workshop.redo()       # and in again
    workshop.branches()   # which other versions of him there are; workshop.branch(NAME) runs one

Every build has a branch (`teddy/<name>`) and a copy of his code (a Git worktree), so what runs is not touched until the new
thing works. builder.py does it, in a service of its own, because his voice may start anew meanwhile. When it is live, has a
question or has failed, the event `built` says so. docs/SELF.md has the whole way.
"""

from __future__ import annotations

import contextlib
import fcntl
import logging
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
from collections.abc import Iterator
from pathlib import Path

from teddypi.core import bus
from teddypi.core.files import keep as write
from teddypi.core.files import kept
from teddypi.core.paths import run_dir, user_dir
from teddypi.workshop import parts
from teddypi.workshop.parts import REPO, run

log = logging.getLogger("teddypi.workshop")
BUSY = ("waiting", "building", "testing", "starting")
KEEPS, UNASKED = 60, 3  # builds he remembers, and among them versions that he got by himself
AGAIN = 2  # so often he goes on with something after he was switched off in the middle of it
YES_S = 0.3  # nobody has heard his question and said yes to it within this time
JUST_S = 600  # "take that back", said twice within this time, is about the same thing
WAITS_DAYS = 8  # so long a wish waits for a coding agent: a week's limit is over by then
MENDS = 2  # so often a day he puts one and the same thing right without being asked
ROOM = 100 << 20  # bytes on his memory card, for a copy of his code and what an agent leaves beside it
LITTLE = 10 << 20  # with less Git may get through with half of what it puts into his running code
EMPTY = frozenset("""a an and any are as at be been by can could do does every feature for from give have he her him his how i if in is it
    its let like make me my new of on one or our please she so some teach than that the their them then there they thing this to up us
    want was we what when where which while who will with would you your yourself add build able learn always
    hello hey hi ok okay teddy tony well yes""".split())


def folder() -> Path:
    return user_dir() / "workshop"


def file(name: str) -> Path:
    return folder() / f"{name}.json"


def load(name: str) -> dict:
    if not (b := kept(file(name))):
        raise ValueError(f"I have built nothing called {name}")
    return b


def update(name: str, **more) -> dict:
    """Several processes write into it: whoever builds it, and whoever has something to add."""
    with lock("files"):
        b = load(name) | more
        write(file(name), b)
    return b


def builds() -> list[dict]:
    """All of them, the newest first."""
    return sorted((b for p in folder().glob("*.json") if (b := kept(p)) and "wish" in b), key=lambda b: -b["t"])


def running() -> list[dict]:
    return [b for b in builds() if b["state"] in BUSY and alive(b)]


def news(since: float) -> list[tuple[float, str]]:
    """What he has built into himself since then and still has, the newest first: when it went to work, and what it is, in his
    words. Another version of him is none of that, and neither is a new default."""
    return sorted(((b["live_at"], f"{sentence(called(b))}{f': {b["says"]}' if b.get('says') else '.'}") for b in builds()
                   if b["live"] and b.get("live_at", 0) > since and "branch" not in b and not b.get("default")), reverse=True)


def public(b: dict) -> bool:
    """Does GitHub's main have all of it? So many of its changes ("live") are there."""
    return len(b["live"]) <= b.get("published", 0)


def settled(b: dict) -> bool:
    """Are the tests that are about it through, and all that he has put right behind it?"""
    return b.get("settled", len(b["live"])) >= len(b["live"])


def last(b: dict) -> list[list[str]]:
    """The last change of it that somebody wanted, with what he has put right behind it: from which commit to which."""
    first = len(b["live"]) - 1
    while first in b.get("behind", ()):
        first -= 1
    return b["live"][max(0, first):]


def taken(b: dict) -> list[list[str]]:
    """The same of what was taken back last."""
    was = b.get("taken") or []
    return [was] if was and isinstance(was[0], str) else was  # the second: until December 29, 2026 it was one change at most


def alive(b: dict) -> bool:
    """Is somebody at work on it? Its process holds a lock as long as it is."""
    if 0 <= time.time() - b.get("spawned", 0) < 15:  # his clock may be behind when he has just been switched on
        return True  # it has only just been told to begin
    try:
        with open(_flag(b["name"], "lock")) as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def _flag(name: str, kind: str) -> Path:
    path = run_dir() / "workshop" / f"{name}.{kind}"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextlib.contextmanager
def lock(name: str, wait: bool = True) -> Iterator[bool]:
    """False when somebody else has it and there is no time to wait."""
    with open(_flag(name, "lock"), "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


# ---- what his mind asks for -----------------------------------------------------------------------------------------


def start(what: str, said: str = "", by_hand: bool = False, short: str = "", **more) -> dict:
    """He begins to build it, and this returns at once: {"name", "says"}. said: the last lines of the talk, so that nothing
    they want gets lost. by_hand: it is there already, changed in his running code by one of his own minds, and only has to be
    tried, put to work and published. short: what its name is made of. The event `built` tells how it went."""
    if not (what := " ".join(what.split())):
        raise ValueError("build what?")
    _room()
    others = running()
    name = _name(short or what)
    write(file(name), {"name": name, "wish": what, "said": said.strip()[-6000:], "state": "waiting", "t": time.time(),
                       "live": [], "words": [], "by_hand": by_hand} | more)
    for old in builds()[KEEPS:]:
        if old["state"] not in BUSY:
            file(old["name"]).unlink(missing_ok=True)
    spawn("run", name)
    return {"name": name, "says": "I am on it, and I tell you when it works." if len(others) < 2 else
            f"I begin with that as soon as I am through with {called(others[-1])}."}


def full(least: int = ROOM) -> str:
    """Has his memory card no such room left? What he says about it then."""
    folder().mkdir(parents=True, exist_ok=True)
    return "" if shutil.disk_usage(folder()).free >= least else (
        "there is no room left on my memory card for that. I can make some when somebody tells me to")


def _room(least: int = ROOM) -> None:
    if why := full(least):
        raise ValueError(why)


def default(setting: str, value, was, unit: str = "", after: list[str] = (), show: str = "") -> dict:
    """He is made like that from now on: the value that a setting has got goes into his code (core/settings.py calls this). It is
    at work already. So no agent is needed, and nothing starts anew but the programs `after`, which had no other way to it."""
    from teddypi.core.settings import spoken

    new, old = spoken(value, unit), spoken(was, unit)
    got = start(f"Make {new} the default of the setting \"{setting}\", before it was {old}", short=f"{setting} {new}", yes=True,
                title=f"the new default of {setting}", says=f"{sentence(setting)} is {new} by default now, before it was {old}.",
                show={"move": show} if show else None, default={"setting": setting, "value": value, "was": was, "after": list(after)})
    return got | {"says": "It goes into my code as the default, and to GitHub once its tests are through."}


def wait(name: str, seconds: float = 600) -> str:
    """Until it is through, or needs whoever waits here to be done first (his voice starts anew when nobody uses it)."""
    end = time.monotonic() + seconds
    while (b := load(name))["state"] in BUSY and alive(b) and not b.get("waits_for") and time.monotonic() < end:
        time.sleep(0.2)
    if b["state"] in BUSY:
        update(name, left=True)  # so the event `built` has to tell how it went
    return f"{how_far(b)} It is only waiting for my {b['waits_for']} to be free." if b.get("waits_for") else how_far(b)


def more(what: str, name: str = "") -> str:
    """A further word on something he is building or has built, also when it was taken back: a correction, a detail."""
    b = _which(name, (*BUSY, "asks", "needs", "live", "kept", "failed", "stopped", "undone"), built=True)
    if to := b.get("default"):
        raise ValueError(f"{to['setting']} is a setting: give it another value, and it has that at once")
    if not (b["state"] in BUSY and alive(b)):
        _room()
    with lock("files"):
        b = load(b["name"])
        if b.get("by_hand") and (was := b["live"] or taken(b)):
            # one of his own minds has begun it, and from here an agent goes on
            b |= {"by_hand": False, "task": "This is in the code already, one of his own minds has written it, and it is to be different: "
                                            f"{b['wish']} (`git log -p {was[0][0][:9]}..{was[-1][1][:9]}`)."}
        write(file(b["name"]), b | {"words": [*b["words"], " ".join(what.split())]})
    if b["state"] in BUSY and alive(b):
        return "Good, I build it like that."
    spawn("run", b["name"])
    return "Good, I change that."


def status(name: str = "") -> str:
    """How far it is, in one or two sentences."""
    if not name and len(now := running()) > 1:
        return " ".join(map(how_far, now))
    try:
        return how_far(_which(name))
    except ValueError:
        return "I am building nothing right now."


def keep(name: str = "", sure: bool = False) -> str:
    """Yes: it goes to work, when he has asked whether it may, or it stays and goes to GitHub at once. A yes to a question
    counts only when somebody has said something since, or typed it (`sure`): no mind of his answers for them."""
    asks = not name and any(b["state"] == "asks" for b in builds())
    b = _which(name, ("asks",) if asks else ("asks", "live"))
    if b["state"] == "asks" and not sure and not any(
            ev.t > b["asked"] + YES_S and ev.data.get("to_me", True)
            for ev in bus.recent("heard", n=5, max_age_s=time.time() - b["asked"] + 1)):
        raise ValueError(f"nobody has answered yet: {b['ask']}")
    if b.get("branch") and b["branch"] != "main":
        spawn("take_in", b["name"])
        return "Then it goes into my main version, and stays."
    if not b.get("branch"):
        spawn("keep", b["name"])
    return "Then I use it from now on." if b["state"] == "asks" else "It stays."


def undo(name: str = "") -> str:
    """Take the last change back, also when it has been on GitHub for long. While he is still at it: stop."""
    out = max((b for b in builds() if b.get("undone_at", 0) > time.time() - JUST_S), key=when, default=None)
    try:
        b = _which(name, (*BUSY, "asks", "needs", "live", "kept"))
    except ValueError:
        if name or not out:
            raise
        raise ValueError(f"{called(out)} is out already, and nothing else that I have built is in me") from None
    if not name and out and out["undone_at"] >= when(b):
        raise ValueError((f"the last change of {called(b)} is out already. Only if they want more of it out" if out["name"] == b["name"]
                          else f"{called(out)} is out already. Only if they want {called(b)} out as well") + f": name={b['name']!r}")
    if b.get("default"):  # what it was before counts at once, and the code follows
        from teddypi.core import settings

        with contextlib.suppress(ValueError):  # it does already, and that is why it is to go from the code too
            settings.undo(build=b["name"])
    if b["state"] in BUSY and alive(b):
        _flag(b["name"], "stop").touch()
        return "I am in the middle of it, so I go back as soon as I am through." if b.get("branch") and (
            parts.REPO / ".git/way-back").exists() else "I have stopped, and I am as I was."
    if b["state"] not in ("live", "kept"):
        update(b["name"], state="stopped", lacks=None)
        return "Then I leave it, and I am as I was."
    _room(LITTLE)
    update(b["name"], leaves=True)  # also when he is switched off before he gets to it
    spawn("undo", b["name"])
    return "I take it back."


def redo(name: str = "") -> str:
    """In again what was taken back last, as it was."""
    b = _which(name, taken=True)
    if b.get("branch"):
        return branch(b["branch"])["says"]
    if to := b.get("default"):
        from teddypi.core import settings

        settings.change(to["setting"], to["value"], sure=True, default=True)
        update(b["name"], taken=None)  # it has become a new one
        return "I put it back in."
    _room()
    update(b["name"], redo=True, by_hand=False)
    spawn("run", b["name"])
    return "I put it back in."


def branch(name: str = "main", **more) -> dict:
    """Run any branch of his, from GitHub or his own: "main" is the way back. Told and taken back like a build. `unasked`: he does
    it by himself (core/version.py), so nobody hears of it when it works, and nobody means it who does not name it."""
    if more.get("unasked"):  # several a day, and they would push out what he has built
        for old in [b for b in builds() if b.get("unasked") and b["state"] not in BUSY][UNASKED - 1:]:
            file(old["name"]).unlink(missing_ok=True)
    it = f"branch-{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[-30:]}-{int(time.time())}"
    write(file(it), {"name": it, "wish": f"Run the branch {name}", "branch": name, "said": "", "state": "waiting", "t": time.time(),
                     "title": "my newest version" if name == "main" else f"the branch {name.rpartition('/')[2]}", "live": [], "words": []}
          | more)
    spawn("branch", it)
    return {"name": it, "says": "I change over, and I am gone for a moment."}


def branches(n: int = 5) -> str:
    """Which other versions of him there are to run, with something that main does not have, the newest first."""
    with contextlib.suppress(RuntimeError, subprocess.SubprocessError):
        run("git", "fetch", "-q", "origin", timeout=20)
    rows = [r.split("\t") for r in run("git", "for-each-ref", "--sort=-committerdate", "--no-merged=origin/main", "refs/remotes/origin",
                                       "--format=%(refname:lstrip=3)\t%(committerdate:relative)\t%(contents:subject)").splitlines()]
    now = run("git", "branch", "--show-current") or f"the commit {run('git', 'rev-parse', '--short', 'HEAD')}"
    there = "is one" if len(rows) == 1 else f"are {len(rows)}, the newest first"
    return f"I run {now}. " + (f"Beside main there {there}: " + "; ".join(f"{name} ({when}: {says})" for name, when, says in rows[:n])
                               if rows else "There is no other version of me than main.")


def bring_back(branch: str) -> dict:
    """What he had built himself and what does not fit a new version (tools/update.sh leaves it on this branch): he brings both
    together, as a build like any other. It has been in him before, so he does not ask once more."""
    had = run("git", "log", "--reverse", "--format=%h %s", f"HEAD..{branch}").splitlines()
    if not had:
        raise ValueError(f"there is nothing on {branch} that I don't have")
    name = _name(f"again {branch.rpartition('/')[2]}")
    write(file(name), {"name": name, "state": "waiting", "t": time.time(), "live": [], "words": [], "yes": True, "said": "",
                       "wish": "what I had built myself before my new version came: " + "; ".join(h.partition(" ")[2] for h in had),
                       "task": f"He had built this himself, and then a new version of him came, which it does not fit. It waits on "
                               f"the branch {branch}, the oldest first:\n\n" + "\n".join(had) + "\n\nBring it back: `git cherry-pick` "
                               "one after the other, and where both have changed the same places make one of both, so that each still "
                               "does what it is for. What the new version already has in another form stays as it is there."})
    spawn("run", name)
    return {"name": name, "says": "I bring back what I had built."}


def tell(b: dict, ok: bool = True, **more) -> None:
    """The event `built`: how it went, or what he has to ask about it."""
    told = {"ok": ok, "name": b["name"], "what": called(b), "says": b.get("says") or "What I have changed in myself is at work now.",
            "show": b.get("show"), "asks": False, "waits": False, "why": ""} | more
    bus.publish("built", told | {"says": sentence(told["says"])}, src="workshop")


def catch_up() -> None:
    """After he was switched off in the middle of it: what he was building goes on, what he was to take back goes, what is live finds
    its way to GitHub, and he begins once more to change to another version of him. A question that nobody has answered he asks again."""
    # an update gives the commits of what he has built new names, and a month later Git would throw away those by which he takes it back
    for what in ("gc.reflogExpire", "gc.reflogExpireUnreachable"):
        if run("git", "config", what, check=False) != "never":
            run("git", "config", what, "never", check=False)
    for b in reversed(builds()):
        if alive(b):
            continue
        if b.get("leaves"):
            spawn("undo", b["name"])
        elif b.get("again", 0) < AGAIN and time.time() - b["t"] < 2 * 86400 and (
                b["state"] in (*BUSY, "asks") or b["state"] == "live" and not public(b)):
            b = update(b["name"], again=b.get("again", 0) + 1, **({"asked": time.time()} if b["state"] == "asks" else {}))
            if b["state"] == "asks":
                tell(b, asks=True, says=b["ask"])
                continue
            if b.get("branch"):  # it stays, or is to go, or he was only on his way there
                what = "take_in" if b.get("keeps") else "undo" if b["live"] else "branch"
            else:
                what = "finish" if b["state"] == "live" else "keep" if b.get("yes") and b["state"] == "starting" else "run"
            spawn(what, b["name"])


def nobody() -> str:
    """Why none of his coding agents can work now, and what would help. "": one can."""
    from teddypi.mind import accounts, agents, models

    if any(not models.missing(r.via) and not models.health.resting(r) for r in models.order("code") if r.via in agents.AGENTS):
        return ""
    all_ = [a for a in accounts.table() if a["account"] in agents.AGENTS]
    out = [a["name"] for a in all_ if a["sign_in"] or a["missing"].endswith("signed in")]
    used = [f"{a['name']} is used up until {accounts.clock(a['until'])}" for a in all_ if a["until"] and a["name"] not in out]
    return " ".join([*([sentence(f"{', and '.join(used)}.")] if used else []),
                     *([f"{' and '.join(out)} {'needs' if len(out) == 1 else 'need'} a sign-in."] if out else []),
                     *([] if used or out else ["None of my coding agents answers."]), "As soon as one of them can again, I go on by myself."])


def go_on() -> None:
    """What waits for a coding agent goes on when there is one again. The program of his abilities asks for it every minute."""
    waits = [b for b in builds() if b.get("lacks") and not alive(b) and time.time() - b["t"] < WAITS_DAYS * 86400
             and time.time() > b["lacks"]["t"] + min(3600, 30 * 2 ** b["lacks"]["n"])]
    if waits and not nobody():
        spawn("run", waits[-1]["name"])  # the oldest, and the next one a minute later


def mends(ability: str) -> bool:
    """Does he put a mistake in it right once more, without being asked? Not the third time in a day."""
    return len(_mended(ability)) < MENDS and not full()


def _mended(ability: str) -> list[float]:
    mended = kept(run_dir() / "workshop" / "mended.json", {})
    return [t for t in mended.get(ability, []) if time.time() - t < 86400]


def mend(ability: str, why: str) -> None:
    """There is a mistake in something that he has taught himself, and it shows only now, while he uses it. He puts it right
    without being asked. Not while somebody is writing it: then it is not committed yet."""
    paths, told = [f"src/teddypi/abilities/{ability}.py", f"src/teddypi/abilities/{ability}"], run_dir() / "workshop" / "mended.json"

    def version() -> str:
        return run("git", "log", "-1", "--format=%H", "--", *paths)

    was = version()
    with lock("live"):  # whoever is just putting it into him sees by himself that it does not work
        if version() != was or run("git", "status", "--porcelain", "--", *paths):
            return
    with lock("files"):
        if not mends(ability):
            return
        write(told, kept(told, {}) | {ability: [*_mended(ability), time.time()]})
    log.warning("%s breaks, and he puts it right: %s", ability, why.strip().rpartition("\n")[2])

    def is_from(b: dict) -> bool:
        with contextlib.suppress(RuntimeError):  # on a new card Git does not have all of them
            return any(f.startswith(tuple(paths)) for one in b["live"] for f in run("git", "diff", "--name-only", *one).splitlines())
        return False

    for b in builds():
        if b["state"] in ("live", "kept") and not b.get("branch") and is_from(b):
            more(f"(Nobody has said this. He has noticed it himself, while he used it.) There is a mistake in it, put that right: {why[-1500:]}",
                 b["name"])
            return
    start(f"Put right what he has taught himself, the ability {ability}", said=f"It breaks when he uses it:\n{why[-1500:]}")


def shows(name: str = "") -> dict:
    """What shows something that he has built: {"move": its name}, {"ability": its name, "given": the arguments}, or {}."""
    return _which(name, ("live", "kept")).get("show") or {}


def show(name: str = "") -> str:
    """Shows what he has built: does the move, or the ability. What came of it, in words, if there are any."""
    if not (it := shows(name)):
        return ""
    if it.get("move"):
        from teddypi.core.client import BodyClient

        BodyClient().act(it["move"])
        return ""
    from teddypi import abilities

    got = abilities.do(it["ability"], it.get("given") or {})
    return str(got.get("says") or got.get("why") or "")


# ---- behind it ------------------------------------------------------------------------------------------------------


def called(b: dict) -> str:
    """What he calls it. Until it has a title, by the first words of the wish."""
    return b.get("title") or f"\"{textwrap.shorten(_clause(b['wish']), 60, placeholder='')}\""


def _clause(wish: str) -> str:
    """Its first clause that says something: "Be a metronome: click at ..." is "Be a metronome"."""
    return next((c.strip() for c in re.split(r"[.:;!?]+(?=\s|$)|\n", wish) if _words(c)), wish)


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in EMPTY]


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _name(what: str) -> str:
    name = base = "-".join(_words(_clause(what))[:4] or ["something"])[:32].strip("-")
    n = 1
    while file(name).exists():
        n += 1
        name = f"{base}-{n}"
    return name


def when(b: dict) -> float:
    """Something happened with it last."""
    return max(b["t"], *(b.get(key, 0) for key in ("begun", "asked", "live_at", "undone_at")))


def _which(name: str = "", states: tuple[str, ...] = (), taken: bool = False, built: bool = False) -> dict:
    """The one of that name. Without a name what he is at now, or, of those in one of these states, the one that something
    happened with last: that is what "take that back" is about, also while he is at work on something else. taken: only what
    was taken back. built: no other version of him, and no setting unless it is named."""
    all_ = [b for b in builds() if (b.get("taken") or not taken) and (name or not b.get("unasked"))
            and not (built and (b.get("branch") or not name and b.get("default")))]
    if name:
        words = set(re.findall(r"[a-z0-9]+", name.lower())) - EMPTY
        found = [b for b in all_ if b["name"] == name] or [
            b for b in all_ if words and words <= set(re.findall(r"[a-z0-9]+", f"{b['name']} {called(b)} {b['wish']}".lower()))]
        if not found:
            raise ValueError(f"I have built nothing called {name}" + (f", but {', '.join(b['name'] for b in all_[:6])}" if all_ else ""))
        return found[0]
    if states or taken:
        all_ = [b for b in all_ if not states or b["state"] in states and (b["state"] not in BUSY or alive(b))]
        all_.sort(key=when, reverse=True)
    elif now := [b for b in all_ if b["state"] in BUSY and alive(b)]:
        all_ = now
    if not all_:
        raise ValueError("there is nothing of that kind")
    return all_[0]


def how_far(b: dict) -> str:
    it, minutes = called(b), (time.time() - b.get("begun", b["t"])) / 60
    since = f"for {minutes:.0f} minutes" if minutes >= 1.5 else "for a minute" if minutes > 0.7 else "since a moment ago"
    there = f"{it} is in me: {b.get('says') or 'it works.'}" + (f" (What I have tried: {b['tried']})" if b.get("tried") else "")
    if b.get("lacks") and b["state"] not in BUSY:
        return f"{sentence(it)} has to wait. {nobody() or 'I go on with it in a moment.'}"
    if b["state"] in BUSY and not alive(b):
        return f"My work on {it} broke off in the middle. Tell me to go on, and I do."
    return sentence({
        "waiting": f"{it} is next.",
        "building": f"I have been at work on {it} {since}." + (f" {b['now']}" if b.get("now") else ""),
        "testing": f"{it} is written, and I am testing it.",
        "starting": f"{it} works. I am just putting it into me.",
        "asks": b.get("ask", ""),
        "live": there, "kept": there,
        "failed": f"{it} did not work out. {b.get('why', '')}",
        "undone": f"I have taken {it} back."}.get(b["state"], f"I have stopped work on {it}."))


def spawn(what: str, name: str) -> None:
    """A process of its own that outlives whoever asks for it."""
    update(name, spawned=time.time())
    _flag(name, "stop").unlink(missing_ok=True)
    cmd = [sys.executable, "-m", "teddypi.workshop", what, name]
    if "TEDDYPI_RUN_DIR" not in os.environ and Path("/run/systemd/system").is_dir() and shutil.which("systemd-run"):
        got = subprocess.run([
            "sudo", "systemd-run", "--collect", "--quiet", f"--unit=teddypi-workshop-{name}-{int(time.time())}", "--uid=pi",
            f"--working-directory={REPO}", "-p", "OOMScoreAdjust=300", "-p", "Nice=5",
            "-p", "EnvironmentFile=-/etc/teddypi/gemini.env", "-p", f"EnvironmentFile=-{REPO}/.env",
            f"--setenv=HOME={Path.home()}", "--setenv=PYTHONUNBUFFERED=1", *cmd],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
        if got.returncode == 0:
            return
        log.error("no service for %s, so it ends with whoever has asked for it: %s", name, got.stderr.strip()[-300:])
    with open(folder() / f"{name}.log", "a") as out:
        subprocess.Popen(cmd, cwd=REPO, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
