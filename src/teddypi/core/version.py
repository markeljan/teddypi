"""The newest version of him, when his human asks for it ("update yourself"). tools/update.sh does the work, in a unit of
its own, because it restarts whoever asked: `journalctl -u teddypi-update -o cat` has what it did and the way back.

What he is building just now goes to work before that: a new version in the middle of it made one change that somebody was
waiting for five minutes longer (December 28, 2026)."""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
IN_S = 8  # so long he has to say that he is gone for a moment
WAITS_S = 3600  # and the longest that it waits for what he is building
UNIT = "teddypi-update"
FIRST = '"$1" -m teddypi.core.version; exec "$2"'  # whatever becomes of the first: the new version has to come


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

    return [shop.called(b) for b in shop.running()]


def update() -> list[str]:
    """Begins it if there is a newer version, and says what is new in it, the latest first. What he is `building` goes to work
    before it does. ValueError: not now."""
    _run("git", "fetch", "-q", "origin")
    new = _run("git", "log", "--no-merges", "--format=%s", "HEAD..origin/main").splitlines()
    if new:
        if changed := _run("git", "status", "--porcelain", "--untracked-files=no"):
            raise ValueError(f"somebody is at work on my code: {changed[:200]}")
        script = [str(REPO / "tools/update.sh")]
        if first := building():
            if not subprocess.run(["systemctl", "is-active", "-q", UNIT], stdin=subprocess.DEVNULL).returncode:
                raise ValueError(f"it is on its way already, and comes as soon as I am through with {first[0]}")
            script = ["bash", "-c", FIRST, "update", sys.executable, *script]
        _run("sudo", "systemd-run", "--collect", f"--unit={UNIT}", "--uid=pi", "--setenv=TEDDYPI_TELL=1",
             f"--on-active={IN_S}", "--timer-property=AccuracySec=1", *script)
    return new


def wait(told_s: float = 15) -> None:
    """In that unit, until he is through with what he is building, has said so and shown it."""
    from teddypi.workshop import parts

    end = time.monotonic() + WAITS_S
    while building() and time.monotonic() < end:
        time.sleep(1)
    time.sleep(told_s)
    try:
        parts.wait_until_free(["teddyd", "voice"])
    except parts.NotNow as e:
        logging.warning("%s", e)


if __name__ == "__main__":
    wait()
