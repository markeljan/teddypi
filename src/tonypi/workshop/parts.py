"""Which of his programs run what, and how new code gets into them while nobody is in the way.

A file that no running program has read counts at once, and so does everything that is read each time it is used (moves,
abilities, prompts of the voice). For the rest the programs that use it start anew: his body when he stands still with his
motors off, his voice when nobody is talking. That takes each of them a few seconds.
"""

from __future__ import annotations

import contextlib
import fnmatch
import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from tonypi import abilities
from tonypi.core import overlay

log = logging.getLogger("tonypi.workshop")
REPO = Path(os.environ.get("TONYPI_REPO") or Path(__file__).resolve().parents[3])  # his running code
PARTS = ("tonyd", "lab", "dream", "mcp", "home", "abilities", "voice")  # each its own service, in the order they start anew
ONCE = {  # files that are read when a program starts
    "src/tonypi/config/robot.yaml": ("tonyd", "lab", "dream", "mcp", "voice"),
    "src/tonypi/voice/prompts/*.md": ("voice",), "data/camera_calibration.npz": ("tonyd",),
    "provision/files/codex-live.config.toml": ("voice",)}
FREE_S = 600  # so long he waits for a moment in which nobody needs that part
QUIET_S = 6.0  # nobody has said anything for so long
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


def systemctl(*args: str, check: bool = True) -> str:
    return run(*os.environ.get("TONYPI_SYSTEMCTL", "sudo systemctl").split(), *args, check=check)


def service(part: str) -> str:
    return f"tonypi-{part}"


def module_of(file: str) -> str | None:
    """"src/tonypi/motion/neck.py" -> "motion.neck"."""
    path = Path(file)
    if path.suffix != ".py" or path.parts[:2] != ("src", overlay.PACKAGE):
        return None
    return ".".join(path.with_suffix("").parts[2:]).removesuffix(".__init__") or None


def is_ability(file: str) -> bool:
    """Something he has taught himself, and not the program that it runs in."""
    parts = Path(file).parts
    return parts[:3] == ("src", overlay.PACKAGE, "abilities") and (len(parts) > 4 or not parts[-1].startswith("__"))


def who(files: list[str]) -> list[str]:
    """The programs that need a new start before these files count."""
    modules = [m for f in files if not is_ability(f) and (m := module_of(f))]
    out = {a["part"] for a in (overlay.tell(uses=modules) if modules else ()) if a.get("uses")}
    for f in files:
        for pattern, parts in ONCE.items():
            if fnmatch.fnmatch(f, pattern):
                out |= set(parts)
        if f.startswith("provision/systemd/tonypi-"):
            out.add(Path(f).stem.removeprefix("tonypi-"))
    running = pids()
    return [p for p in PARTS if p in out and p in running]


def pids() -> dict[str, int]:
    """The programs that run now, each with its process."""
    return {a["part"]: a["pid"] for a in overlay.tell()}


def prepare(files: list[str]) -> None:
    """What new code may need beside itself: packages, a service file, the settings of his deep mind."""
    if {"pyproject.toml", "uv.lock"} & set(files) and shutil.which("uv"):
        run("uv", "sync", "-q", "--all-extras", timeout=900)
    units = [REPO / f for f in files if f.startswith("provision/systemd/") and (REPO / f).exists()]
    for unit in units:
        run("sudo", "install", "-m", "0644", str(unit), f"{os.environ.get('TONYPI_UNITS', '/etc/systemd/system')}/{unit.name}")
    if units:
        systemctl("daemon-reload")
    config = Path.home() / ".config/tonypi/codex-live/config.toml"
    if "provision/files/codex-live.config.toml" in files and config.exists():
        shutil.copyfile(REPO / "provision/files/codex-live.config.toml", config)


def _free(part: str) -> bool:
    """Would nobody miss it for a few seconds?"""
    with contextlib.suppress(Exception):  # it does not even answer: then nobody has anything of it now
        if part == "tonyd":
            from tonypi.tonyd.client import TonydClient

            s = TonydClient().state()
            return not s["busy"] and not s["torque_on"]
        if part == "voice":
            from tonypi.voice.client import VoiceClient

            s = VoiceClient(timeout=3).status()
            return not s["busy"] and (s["session"] != "on" or (s["idle_s"] or 0) >= QUIET_S)
    return True


def busy(parts: list[str]) -> list[str]:
    """Those that somebody would miss right now."""
    return [p for p in parts if not _free(p)]


def wait_until_free(parts: list[str], stop: threading.Event | None = None) -> None:
    """NotNow when that takes too long."""
    end = time.monotonic() + FREE_S
    while at_work := busy(parts):
        if stop and stop.is_set():
            return
        if time.monotonic() > end:
            raise NotNow("it is ready, but my body has been busy all the time" if at_work == ["tonyd"] else
                         "it is ready, but somebody has been talking to me all the time")
        time.sleep(0.3)


def restart(parts: list[str]) -> None:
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
        from tonypi.voice.client import VoiceClient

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
