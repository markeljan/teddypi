"""Where Teddy's mind lives on disk, his goals (store.py) and the `teddy` command (cli.py). docs/BRAIN.md

Paths are shared by the voice service, the autonomy scheduler, the learning runner and the `teddy` CLI. They lie in the
folder with Teddy's own data (core/paths.py), so a simulated Teddy with a folder of his own remembers his own evenings.
Tests point TEDDYPI_BRAIN_DIR at a temporary directory.
"""

from __future__ import annotations

import os
from pathlib import Path

from teddypi.core.files import keep
from teddypi.core.paths import user_dir


def root() -> Path:
    """The brain dir, read each time: tests set TEDDYPI_BRAIN_DIR after import."""
    return Path(os.environ.get("TEDDYPI_BRAIN_DIR") or user_dir() / "brain")


def live_dir() -> Path:
    """What the voice service keeps between two starts (thread ids, the ElevenLabs agent). Tests set TEDDYPI_LIVE_DIR."""
    return Path(os.environ.get("TEDDYPI_LIVE_DIR") or user_dir() / "live")


LEARN_DIR = root() / "learning"
JOBS_LOG = Path(os.environ.get("TEDDYPI_JOBS_LOG") or user_dir() / "jobs.jsonl")


def preempt_file() -> Path:
    """Holds the wall-clock time the voice service last ended an autonomy session that could use the body (owner spoke,
    pause, time cap, stop). The learning runner (teddypi.learn.runner.Lab) stops a batch that started before it, and
    skips its closing get_up / settle, so a session's trials don't outlive the session."""
    return live_dir() / "autonomy-preempt"


def mark_preempt(t: float | None = None) -> None:
    import time

    keep(preempt_file(), f"{time.time() if t is None else t:.3f}\n")
