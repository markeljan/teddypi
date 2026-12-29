"""A metronome: clicks that keep the time for somebody who makes music, dances or does exercises."""

import time

import numpy as np

from teddypi.abilities import AbilityError, ability, play, stopped

RATE = 48000  # his speaker's own, so the clicks stay where they are put
SLOWEST, FASTEST, LONGEST_S = 20, 300, 600  # it is all one sound, so that no beat comes late: ten minutes are 58 MB
_latest = 0  # a new one takes the place of the one that runs


def clicks(bpm: float, seconds: float) -> np.ndarray:
    """One on every beat, the first at once. Each is put where it belongs, so nothing adds up over the minutes."""
    t = np.arange(int(0.03 * RATE)) / RATE
    click = (0.9 * np.sin(2 * np.pi * 1600 * t) * np.exp(-t / 0.006)).astype(np.float32)
    out = np.zeros(round(seconds * RATE), np.float32)
    for beat in range(int(np.ceil(seconds * bpm / 60 - 1e-6))):
        at = round(beat * 60 / bpm * RATE)
        out[at:at + len(click)] = click[:len(out) - at]
    return out


@ability
def metronome(bpm: float = 100, seconds: float = 30) -> str:
    """Be a metronome: click aloud at a steady tempo, for music, dancing or exercises. bpm: beats per minute, 20 to 300.
    seconds: how long, 30 if they don't say, at most 600 (two minutes are 120). For another tempo call it again, that takes
    the place of the one that runs. "Stop" ends it."""
    global _latest
    if not SLOWEST <= bpm <= FASTEST:
        raise AbilityError(f"I can click from {SLOWEST} to {FASTEST} beats a minute")
    if not 1 <= seconds <= LONGEST_S:
        raise AbilityError(f"I can click for one second up to {LONGEST_S // 60} minutes at a time")
    _latest = mine = _latest + 1
    try:
        end = play(clicks(bpm, seconds), rate=RATE) + time.monotonic()
    except (OSError, RuntimeError) as e:  # no voice, or nobody would hear a "stop"
        raise AbilityError(f"I can't click now: {e}") from e
    while time.monotonic() < end:
        if stopped():
            return "The metronome was stopped."
        if mine != _latest:
            return "Another tempo took its place."
        time.sleep(0.05)
    return f"Those were {seconds:g} seconds at {bpm:g} beats a minute."
