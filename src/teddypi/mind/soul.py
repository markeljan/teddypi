"""Who he is, in front of every prompt: soul.md first, then the role he plays right now (roles/<role>.md)."""

from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path

from teddypi.mind import accounts, models

ROLES = Path(__file__).parent / "roles"
SOUL = Path(__file__).resolve().parents[3] / "soul.md"  # the root of the repository, where the owner edits it
WOKE = date(2026, 10, 28)  # until that day his body was a kit with another mind


def soul() -> str:
    """The character, read each time: an edit counts from the next conversation on."""
    return Path(os.environ.get("TEDDYPI_SOUL") or SOUL).read_text().strip()


def role(name: str) -> str:
    return (ROLES / f"{name}.md").read_text().strip()


def age(now: float | None = None) -> str:
    """"I was made about a year ago", he said, and "a few years, I think" (2026-12-29)."""
    months = int((date.fromtimestamp(time.time() if now is None else now) - WOKE).days / 30.44)
    if months < 1:
        return ""  # his clock is wrong
    so_old = f"{months} months" if months < 24 else f"{months // 12} years"
    return f"You are {so_old} old: on {WOKE:%d %B %Y} you woke up for the first time."


def minds(talks: models.Route) -> str:
    """"Which model are you?" "I can look that up. Shall I?", 2 of 4 times, and before that "Claude Opus" (2026-12-29)."""
    now, *deep = [f"{r.model} ({accounts.NAMES.get(r.via, r.via)})" for r in (talks, *models.routes("deep")[:2])]
    return f"The quick half of your mind, which talks, is the model {now}, the deep half is {' or '.join(deep) or 'off'}."


def prompt(name: str, *blocks: str) -> str:
    """The whole system prompt for a role. What changes often (memory, the body, the time) goes last, in `blocks`, so
    a provider can keep the rest in its cache."""
    return "\n\n".join(x.strip() for x in (soul(), role(name), *blocks) if x and x.strip())
