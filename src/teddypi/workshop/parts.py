"""Which of his programs run what, and how new code gets into them while nobody is in the way.

A file that no running program has read counts at once, and so does everything that is read each time it is used (moves,
abilities, prompts of the voice). For the rest the programs that use it start anew: his body when he stands still with his
motors off, his voice when nobody is talking. That takes each of them a few seconds.
"""

from __future__ import annotations

import contextlib
import fcntl
import fnmatch
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from teddypi import abilities
from teddypi.core import overlay
from teddypi.core.paths import robot_lock

log = logging.getLogger("teddypi.workshop")
REPO = Path(os.environ.get("TEDDYPI_REPO") or Path(__file__).resolve().parents[3])  # his running code
PARTS = ("teddyd", "lab", "dream", "mcp", "home", "abilities", "voice")  # each its own service, in the order they start anew
ONCE = {  # files that are read when a program starts
    "src/teddypi/config/robot.yaml": ("teddyd", "lab", "dream", "mcp", "voice"),
    "src/teddypi/voice/prompts/*.md": ("voice",), "data/camera_calibration.npz": ("teddyd",),
    "provision/files/codex-live.config.toml": ("voice",)}
FREE_S = 6 * 3600  # so long he waits for a moment in which nobody needs that part
QUIET_S = 6.0  # nobody has said anything for so long
SOON_S, RINGS_S = 60, 15  # what he has promised for so soon comes first, and so long he may be at it
UP_S, STEADY_S = 45.0, 6.0  # a part answers so soon after a new start, and is still the same process so long after that


class NotNow(RuntimeError):
    """In a sentence he can say."""


def run(*cmd: str, cwd: Path | None = None, timeout: float = 120, check: bool = True, env: dict | None = None) -> str:
    """What it prints. RuntimeError with its last words when it fails."""
    p = subprocess.run(cmd, cwd=cwd or REPO, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                       env=None if env is None else os.environ | env)
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(cmd[:3])}: " + ((p.stderr.strip() or p.stdout.strip())[-1500:] or f"exit code {p.returncode}"))
    return p.stdout.strip()


def python() -> str:
    """The one that has all that he needs."""
    return str(venv) if (venv := REPO / ".venv/bin/python").exists() else sys.executable


def systemctl(*args: str, check: bool = True) -> str:
    return run(*os.environ.get("TEDDYPI_SYSTEMCTL", "sudo systemctl").split(), *args, check=check)


def service(part: str) -> str:
    return f"teddypi-{part}"


def module_of(file: str) -> str | None:
    """"src/teddypi/motion/neck.py" -> "motion.neck"."""
    path = Path(file)
    if path.suffix != ".py" or path.parts[:2] != ("src", overlay.PACKAGE):
        return None
    return ".".join(path.with_suffix("").parts[2:]).removesuffix(".__init__") or None


def is_ability(file: str) -> bool:
    """Something he has taught himself, and not the program that it runs in."""
    parts = Path(file).parts
    return parts[:3] == ("src", overlay.PACKAGE, "abilities") and (len(parts) > 4 or not parts[-1].startswith("__"))


def abilities_in(files: list[str]) -> set[str]:
    """What he has taught himself that these files are a part of, by name."""
    return {Path(f).parts[3].removesuffix(".py") for f in files if is_ability(f)}


def who(files: list[str]) -> list[str]:
    """The programs that need a new start before these files count."""
    modules = [m for f in files if not is_ability(f) and (m := module_of(f))]
    out = {a["part"] for a in (overlay.tell(uses=modules) if modules else ()) if a.get("uses")}
    for f in files:
        for pattern, parts in ONCE.items():
            if fnmatch.fnmatch(f, pattern):
                out |= set(parts)
        if f.startswith("provision/systemd/teddypi-"):
            out.add(Path(f).stem.removeprefix("teddypi-"))
    running = pids()
    return [p for p in PARTS if p in out and p in running]


def pids() -> dict[str, int]:
    """The programs that run now, each with its process."""
    return {a["part"]: a["pid"] for a in overlay.tell()}


def prepare(files: list[str]) -> None:
    """What new code may need beside itself: packages, a service file, the settings of his deep mind."""
    if {"pyproject.toml", "uv.lock"} & set(files) and shutil.which("uv"):
        run("uv", "sync", "-q", "--all-extras", timeout=900)
    if units := [REPO / f for f in files if f.startswith("provision/systemd/")]:
        _services(units)
    config = Path.home() / ".config/teddypi/codex-live/config.toml"
    if "provision/files/codex-live.config.toml" in files and config.exists():
        shutil.copyfile(REPO / "provision/files/codex-live.config.toml", config)


def _services(units: list[Path]) -> None:
    """A new service of his starts now and whenever he is switched on, if it has an [Install]. One that is gone stops."""
    new, where = [], Path(os.environ.get("TEDDYPI_UNITS", "/etc/systemd/system"))
    for unit in units:
        at = where / unit.name
        if at.is_symlink():
            continue  # masked: somebody wants it to stay off
        if unit.exists():
            if not at.exists() and "[Install]" in unit.read_text():
                new.append(unit.name)
            run("sudo", "install", "-m", "0644", str(unit), str(at))
        elif at.exists():
            systemctl("disable", "--now", unit.name, check=False)
            run("sudo", "rm", "-f", str(at))
    systemctl("daemon-reload")
    if new:
        systemctl("enable", "--now", *new)


def promised(within_s: float = SOON_S) -> bool:
    """Is he to ring, to count down or to do something so soon? Starting anew just then he would be late, and a countdown is lost.
    What comes again every few minutes may be late: it would never let him."""
    from teddypi.mind import when
    from teddypi.mind.memory import memory

    with contextlib.suppress(sqlite3.Error, OSError):
        return any(-RINGS_S < (n["due"] or 0) - time.time() < within_s for n in memory().notes(("promise",))
                   if not 0 < when.step(n["every"]) < 3 * within_s)
    return False


def _free(part: str, quiet: bool = False) -> bool:
    """Would nobody miss it for a few seconds? quiet: nobody knows that something happens, so his voice waits until the talk is over."""
    if part in ("teddyd", "voice") and promised():
        return False
    with contextlib.suppress(Exception):  # it does not even answer: then nobody has anything of it now
        if part == "teddyd":
            from teddypi.teddyd.client import TeddydClient

            with alone(["teddyd"], wait_s=0) as mine:  # between two moves somebody may be at work on him all the same
                s = TeddydClient().state()
                return mine and not s["busy"] and not s["torque_on"]
        if part == "voice":
            from teddypi.voice.client import VoiceClient

            s = VoiceClient(timeout=3).status()
            return not s.get("engaged", s["busy"]) and (s["session"] != "on" or not quiet and (s["idle_s"] or 0) >= QUIET_S)
        if part.startswith("abilities/"):
            return part.partition("/")[2] not in abilities.ask("list")["at"]
    return True


def answers(part: str, wait_s: float = 0) -> bool:
    """Is his body, or his voice, there?"""
    from teddypi.teddyd.client import TeddydClient
    from teddypi.voice.client import VoiceClient

    end = time.monotonic() + wait_s
    while True:
        with contextlib.suppress(OSError, RuntimeError):
            if part == "voice":
                VoiceClient(timeout=5).call("ping")
            else:
                TeddydClient().state()
            return True
        if time.monotonic() > end:
            return False
        time.sleep(0.5)


@contextlib.contextmanager
def alone(parts: list[str], wait_s: float = 20) -> Iterator[bool]:
    """Nobody makes him move meanwhile: whoever works on his body holds this lock (tests, the lab, a round of trials)."""
    try:
        f = open(robot_lock(), "a") if "teddyd" in parts else None  # noqa: SIM115
    except OSError:
        f = None
    if f is None:
        yield True
        return
    with f:
        end, mine = time.monotonic() + wait_s, False
        while not mine:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                mine = True
            except BlockingIOError:
                if time.monotonic() >= end:
                    break
                time.sleep(0.1)
        yield mine


def busy(parts: list[str], quiet: bool = False) -> list[str]:
    """Those that somebody would miss right now."""
    return [p for p in parts if not _free(p, quiet)]


def wait_until_free(parts: list[str], stop: threading.Event | None = None, quiet: bool = False) -> None:
    """NotNow when that takes too long."""
    end = time.monotonic() + FREE_S
    while at_work := busy(parts, quiet):
        if stop and stop.is_set():
            return
        if time.monotonic() > end:
            raise NotNow(f"it is ready, but {'my body' if at_work == ['teddyd'] else 'I'} did not have a quiet moment for it")
        time.sleep(0.3)


def restart(parts: list[str]) -> None:
    if "voice" in parts:  # whoever is with him shall not wonder why he falls silent
        from teddypi.voice.client import VoiceClient

        with contextlib.suppress(Exception):
            voice = VoiceClient(timeout=8)
            if voice.status()["session"] == "on" and voice.say("One moment, I am putting something new into my head."):
                time.sleep(0.5)
    for part in parts:
        log.info("%s starts anew", part)
        systemctl("reset-failed", service(part), check=False)
        systemctl("restart", service(part))


def started(parts: list[str], before: dict[str, int]) -> str:
    """Waits until each of them runs again and goes on running. What is wrong, with the end of its log. "": nothing."""
    end = time.monotonic() + UP_S
    while missing := [p for p in parts if not (now := pids()).get(p) or now[p] == before.get(p)]:
        if time.monotonic() > end or any(map(_down, missing)):
            return _why(missing[0], "does not come up")
        time.sleep(0.3)
    if not parts:
        return ""
    time.sleep(STEADY_S)
    after = pids()
    for part in parts:
        if after.get(part) != now[part]:
            return _why(part, "breaks off again and again")
    if "voice" in parts:
        from teddypi.voice.client import VoiceClient

        try:
            VoiceClient(timeout=5).call("ping")
        except (OSError, RuntimeError) as e:
            return _why("voice", f"does not answer: {e}")
    return ""


def _down(part: str) -> bool:
    """Has it broken off since it was started?"""
    said = systemctl("show", "-p", "ActiveState,NRestarts", "--value", service(part), check=False).split()
    return bool({"failed", "inactive"} & set(said)) or any(x.isdigit() and int(x) > 0 for x in said)


def _why(part: str, what: str) -> str:
    try:
        said = run("journalctl", "-u", service(part), "-n", "60", "-o", "cat", "--no-pager", check=False)
    except OSError:
        said = ""
    return f"{service(part)} {what} with this code. The end of its log:\n{said[-4000:]}"


def load_abilities() -> dict[str, str]:
    """His abilities as they are in the folder now. What can't be used, and why."""
    try:
        return abilities.ask("reload", timeout=20)["wrong"]
    except abilities.AbilityError:
        return {}  # that part does not run: when it starts, it reads them
