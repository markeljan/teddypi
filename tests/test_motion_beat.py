"""The beat of the music around him (motion/beat.py): found in made-up music through a room, and in nothing else."""

import numpy as np
import pytest

from teddypi.motion.beat import HEARS_S, MIC_S, RATE, Beat, Ears, find
from teddypi.motion.tunes import BEATS, TUNES, tune
from teddypi.motion.tunes import RATE as TUNE_RATE

LONG_S = HEARS_S[0]


def music(a_minute: float, seconds: float, begins: float = 0.2, noise: float = 0.1, seed: int = 0) -> np.ndarray:
    """A drum on every beat, a rattle twice as often and a bass that changes its note, in a noisy room."""
    rng, n = np.random.default_rng(seed), round(seconds * RATE)
    sound, beat_s = rng.normal(0, noise, n + RATE), 60 / a_minute
    t = np.arange(round(0.3 * RATE)) / RATE
    drum, rattle = np.sin(2 * np.pi * 60 * t) * np.exp(-t / 0.07), rng.normal(0, 1, len(t)) * np.exp(-t / 0.02)
    for k in range(int((seconds - begins) / beat_s) + 1):
        at = begins + k * beat_s
        bass = np.sin(2 * np.pi * (110, 130, 98, 146)[k // 4 % 4] * t) * np.exp(-t / 0.2)
        for when, what in ((at, drum + 0.5 * bass), (at, 0.3 * rattle), (at + beat_s / 2, 0.3 * rattle)):
            i = round(when * RATE)
            sound[i:i + len(t)] += what[:max(0, len(sound) - i)]
    return (sound[:n] * 6000).astype(np.int16)


def test_when_the_next_beat_is():
    beat = Beat(0.5, 10.0)
    assert [beat.after(t) for t in (10.0, 10.1, 10.5, 9.2)] == pytest.approx([10.0, 10.5, 10.5, 9.5])
    assert [beat.off(t) for t in (10.1, 10.4, 12.0)] == pytest.approx([0.1, -0.1, 0.0])


@pytest.mark.parametrize("a_minute", [92, 118, 140])
def test_he_finds_the_beat_and_where_it_is(a_minute):
    begins = 0.2
    beat = find(music(a_minute, LONG_S, begins).astype(float), until=100.0)
    times = beat.period_s * a_minute / 60
    assert min(abs(times / n - 1) for n in (0.5, 1, 2)) < 0.005  # every beat, every other one or twice as many
    assert abs(Beat(60 / a_minute, 100 - LONG_S + begins).off(beat.at)) < 0.03


def test_he_need_not_wait_long_when_the_music_has_just_begun():
    quiet = np.random.default_rng(3).normal(0, 200, 4 * RATE)
    beat = find(np.concatenate([quiet, music(118, 8)]).astype(float), until=100.0)
    assert abs(beat.period_s * 118 / 60 - 1) < 0.01 and abs(Beat(60 / 118, 92.2).off(beat.at)) < 0.03


@pytest.mark.parametrize("dance", sorted(TUNES))
def test_he_finds_it_in_real_tunes(dance):
    """The ones that he plays to his own dances were written for people. They begin on a beat."""
    beat_s = BEATS[dance]
    sound = tune(dance)[:round(LONG_S * TUNE_RATE)].astype(float).reshape(-1, TUNE_RATE // RATE).mean(1)
    beat = find(sound + np.random.default_rng(0).normal(0, sound.std() / 3, len(sound)), until=LONG_S)
    assert abs(beat.period_s / beat_s - 1) < 0.005 and abs(Beat(beat_s, 0.0).off(beat.at)) < 0.03


def test_noise_talk_and_silence_have_none():
    rng = np.random.default_rng(1)
    n = round(LONG_S * RATE)
    assert not any(find(rng.normal(0, 1000, n), 0.0) for _ in range(20))
    assert find(np.zeros(n), 0.0) is None
    for _ in range(10):  # syllables of a voice: as long as they like, and a breath now and then
        talk, i = rng.normal(0, 100, n), 0
        while i < n:
            k = np.arange(round(rng.uniform(0.08, 0.3) * RATE))
            hz = rng.uniform(100, 220)
            said = rng.uniform(500, 3000) * sum(np.sin(2 * np.pi * h * hz * k / RATE) / h for h in (1, 2, 3))
            talk[i:i + len(k)] += said[:n - i]
            i += len(k) + round((rng.uniform(0.3, 1.2) if rng.random() < 0.15 else rng.uniform(0, 0.08)) * RATE)
        assert find(talk, 0.0) is None


def test_his_ears_keep_what_they_heard_lately(monkeypatch):
    """Piece by piece, as the microphone brings it. He knows when each beat was, and how loud it is, also while he talks
    now and then, when the microphone brings nothing but zeros."""
    now, sound, ears = [0.0], music(120, 20), Ears()
    monkeypatch.setattr("teddypi.motion.beat.time.monotonic", lambda: now[0])
    piece = RATE // 50
    for i in range(0, len(sound) - piece + 1, piece):
        if i == 7 * RATE:
            assert ears.beat() is None  # not yet
        now[0] = 50 + (i + piece) / RATE + MIC_S
        talks = 14 * RATE <= i < 15 * RATE
        ears.hear(bytes(2 * piece) if talks else sound[i:i + piece].tobytes())
    beat = ears.beat()
    assert abs(beat.period_s - 0.5) < 0.003 and abs(Beat(0.5, 50.2).off(beat.at)) < 0.03
    heard = sound[-round(LONG_S * RATE):].astype(float)
    assert ears.loud() == pytest.approx(heard.std(), rel=0.05)
    ears.hear(np.full(RATE, 10, np.int16).tobytes())  # the music is off
    assert ears.loud(0.4) == pytest.approx(10) and ears.loud() > 500
    ears.forget()
    ears.hear(np.full(RATE, 10, np.int16).tobytes())
    assert ears.loud() == pytest.approx(10) and ears.beat() is None
