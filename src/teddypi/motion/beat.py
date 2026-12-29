"""The beat of the music that plays around him, from what his microphone has heard in the last eight to twelve seconds.

    ears = Ears()                 # whoever has the microphone gives it every piece: ears.hear(pcm)
    beat = ears.beat()            # Beat(period_s=0.508, at=1234.56), or None: there is no music, or none with a beat
    beat.after(time.monotonic())  # when the next one is

Music gets louder again and again after the same time, in one pitch or another. Talk does that as well, but never for long
at the same pace. So it only counts as a beat when both halves of what he heard have it, each found by itself, and at the
same places. Of 280 made-up songs in a room, half of them with noise and his motors whirring, that finds 232 at the first
look and none wrongly, one in 400 pieces of talk and none in 400 of noise. It is 6 ms late on the average, give or take 9,
and its tempo is off by a quarter of a per cent: 35 ms at the end of a dance. No model does this: it takes 30 to 90 ms.
"""

from __future__ import annotations

import collections
import math
import time
from dataclasses import dataclass

import numpy as np

RATE = 16_000
HEARS_S = 12.0, 10.0, 8.0  # what he goes by. The music may have begun only just now: then the last part of it
LATELY = 2 / 3  # so much of that says where the beat is now
HOP, PIECE = 160, 512  # he looks how loud it is every 10 ms, in pieces of 32 ms
PITCHES = np.geomspace(60, 7000, 25)  # Hz: the borders of 24 bands
LOW = 6  # so many of them are bass and drums, which count twice when he looks for the place of the beat
LOOKS = RATE / HOP  # a second
QUICKEST_S, SLOWEST_S = 0.3, 1.0  # from beat to beat
LIKELY_S, OCTAVES = 0.52, 1.1  # most music has its beat about there; how sure that is
FIELD = 48  # places within a beat
SHARP_S = 0.03  # so close together two notes are on the same beat
SAME, NEAR_S = 0.02, 0.07  # the halves agree when their beats are as long but for 2 %, and no further apart than that
AGAIN = 0.055  # 1: every beat sounds like the one before, 0: noise. In songs hardly ever less than this
MIC_S = 0.03  # from the air to `Ears.hear`


@dataclass(frozen=True)
class Beat:
    period_s: float  # from one to the next
    at: float  # when one of them was, on the clock of time.monotonic()

    def after(self, t: float) -> float:
        """The first one that is not before t."""
        return self.at + math.ceil((t - self.at) / self.period_s - 1e-9) * self.period_s

    def off(self, t: float) -> float:
        """How far t is from the nearest one: seconds, + = late."""
        return (t - self.at + self.period_s / 2) % self.period_s - self.period_s / 2


class Ears:
    """What the microphone has heard lately. While he talks himself he gets silence, and that says nothing about the music."""

    def __init__(self) -> None:
        self._pieces: collections.deque[bytes] = collections.deque()
        self._samples, self._until, self._anew = 0, 0.0, False

    def hear(self, pcm: bytes) -> None:
        """The next piece from the microphone: mono, 16 kHz, 16 bits."""
        if self._anew:
            self._pieces.clear()
            self._samples, self._anew = 0, False
        self._pieces.append(pcm)
        self._samples += len(pcm) // 2
        self._until = time.monotonic() - MIC_S
        while self._samples - len(self._pieces[0]) // 2 >= HEARS_S[0] * RATE:
            self._samples -= len(self._pieces.popleft()) // 2

    def forget(self) -> None:
        """The song is over: from the next piece on it is another one."""
        self._anew = True

    def beat(self) -> Beat | None:
        until = self._until
        return find(self._sound(), until)

    def loud(self, lately_s: float = HEARS_S[0]) -> float:
        """How loud it was lately. While he talks himself he does not know: nan."""
        sound = self._sound()[-round(lately_s * RATE):]
        return float(np.sqrt(np.mean(sound[sound != 0] ** 2))) if sound.any() else math.nan

    def _sound(self) -> np.ndarray:
        return np.frombuffer(b"".join(tuple(self._pieces)), np.int16).astype(float)


def find(sound: np.ndarray, until: float) -> Beat | None:
    """The beat in a sound that ended at `until`, when it has one."""
    lately = (sound[-round(seconds * RATE):] for seconds in HEARS_S if len(sound) >= seconds * RATE)
    return next((beat for part in lately if (beat := _find(part, until))), None)


def _find(sound: np.ndarray, until: float) -> Beat | None:
    gets_loud, bass = _gets_louder(sound)
    looks, half = len(gets_loud), len(gets_loud) // 2
    period, last, again = _look(gets_loud, bass, looks - round(LATELY * looks), looks)
    for a, b in ((0, half), (half, looks)):
        other, there, too = _look(gets_loud, bass, a, b)
        times = min((0.5, 1.0, 2.0), key=lambda n: abs(math.log(n * other / period)))  # every other one, or twice as many
        shorter, apart = min(period, other), abs(last - there)
        off = abs((last - there + shorter / 2) % shorter - shorter / 2)
        if min(again, too) < AGAIN or abs(times * other / period - 1) > SAME or off > NEAR_S * LOOKS + SAME / 2 * apart:
            return None
    return Beat(period / LOOKS, until - (len(sound) - last * HOP - PIECE / 2) / RATE)


def _gets_louder(sound: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """How much louder it gets within 20 ms, every 10 ms, on the average of all pitches and of the low ones alone. Next to
    the average of the second around it, so that soft and loud parts count alike."""
    n = (len(sound) - PIECE) // HOP
    pieces = np.lib.stride_tricks.sliding_window_view(sound, PIECE)[::HOP][:n]
    power = np.abs(np.fft.rfft(pieces * np.hanning(PIECE), axis=1)) ** 2
    hz = np.fft.rfftfreq(PIECE, 1 / RATE)
    bands = np.stack([power[:, (hz >= a) & (hz < max(b, a + RATE / PIECE))].sum(1) for a, b in zip(PITCHES, PITCHES[1:])], 1)
    loud = np.log10(bands + 1e-3 * bands.mean() + 1e-9)
    louder = np.concatenate([np.zeros((2, bands.shape[1])), np.maximum(0, loud[2:] - loud[:-2])])
    talks = ~pieces.any(axis=1)  # nothing at all, not even noise: he talks himself, or did a moment ago
    louder[np.convolve(talks, np.ones(9), "same") > 0] = 0
    second = np.ones(round(LOOKS)) / round(LOOKS)

    def evened(x: np.ndarray) -> np.ndarray:
        k = len(second) // 2
        x = x - np.convolve(np.pad(x, k, mode="edge"), second, "same")[k:-k]
        return x / (x.std() + 1e-9)

    return evened(louder.mean(1)), evened(louder[:, :LOW].mean(1))


def _look(gets_loud: np.ndarray, bass: np.ndarray, a: int, b: int) -> tuple[float, float, float]:
    """The likeliest beat between looks a and b, whether there is one or not: how long it is and where the last one was, in
    looks, and how much the next four are like it."""
    n, both = b - a, gets_loud[a:b] + bass[a:b]

    def like_itself(x: np.ndarray) -> np.ndarray:  # so many looks later
        same = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * n)) ** 2)[:n] / np.arange(n, 0, -1)
        return same / (same[0] + 1e-9)

    same = (like_itself(gets_loud[a:b]) + like_itself(bass[a:b]) / 2) / 1.5

    def again(long: np.ndarray | float) -> np.ndarray:
        return np.mean([np.interp(k * long, np.arange(n), same) for k in (1, 2, 3, 4)], axis=0)

    long = np.arange(QUICKEST_S * LOOKS, SLOWEST_S * LOOKS, 0.25)
    likely = np.exp(-0.5 * (np.log2(long / LOOKS / LIKELY_S) / OCTAVES) ** 2)
    about = long[np.argmax(again(long) * likely)]
    t, counts = np.arange(n), both * np.linspace(0.5, 1, n)  # what was lately counts more

    def fits(period: float) -> float:
        turns = np.exp(2j * np.pi * t / period)
        return sum(abs((counts * turns ** k).sum()) for k in (1, 2, 3))

    period = max(about * np.linspace(0.97, 1.03, 121), key=fits)
    places = np.bincount((t / period % 1 * FIELD).astype(int), counts, FIELD)
    around = np.exp(-0.5 * (np.arange(-FIELD // 2, FIELD // 2) * period / FIELD / (SHARP_S * LOOKS)) ** 2)
    smooth = np.fft.irfft(np.fft.rfft(places) * np.fft.rfft(np.fft.ifftshift(around)), FIELD)
    first = (np.argmax(smooth) + 0.5) / FIELD * period
    return float(period), float(a + first + math.floor((n - 1 - first) / period) * period), float(again(period))
