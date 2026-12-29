"""The tunes he dances to, made from notes when somebody needs one: `tune("dance_disco")`. To the dances that he makes up
himself (lab/dance.py) the dance is the score: `tune_to(move)`. `Tunes` has them all ready, also those to a dance that
somebody wanted a bit slower or bigger (lab/vary.py).

Every beat of a tune is a pose of its move (`data/moves/`). He is in the first pose one beat after the move has begun, so
each tune begins with one beat that leads up to it. Whoever has the loudspeaker plays it from where the move is:

    began = ev.mono                        # event `moving` for that move, on the clock of time.monotonic()
    late = time.monotonic() + SPEAKER_S - began
    speaker.play(tune(ev.data["move"])[round(late * RATE):])
"""

from __future__ import annotations

import json
import math
import zlib
from functools import cache
from pathlib import Path

import numpy as np

from teddypi.core.files import kept

RATE = 48_000
LOUDEST = 0.55  # of what fits into 16 bits: he should be heard above it when he talks
BEATS = {"dance_disco": 0.5, "macarena": 0.56, "ymca": 0.5, "chicken_dance": 0.44}  # seconds


def _hz(note: float) -> float:
    return 440.0 * 2 ** ((note - 69) / 12)


class _Song:
    """Sounds laid over each other. Times in beats: beat 1 is the first pose, beat 0 where the move begins. higher: than
    written, in semitones."""

    def __init__(self, beats: float, beat_s: float, higher: int = 0) -> None:
        self.beat_s, self.mix, self.rng = beat_s, np.zeros(round(beats * beat_s * RATE)), np.random.default_rng(3)
        self.higher = higher

    def add(self, beat: float, sound: np.ndarray, loud: float) -> None:
        at = round(beat * self.beat_s * RATE)
        self.mix[at:at + len(sound)] += loud * sound[:max(0, len(self.mix) - at)]

    @staticmethod
    def _t(seconds: float) -> np.ndarray:
        return np.arange(round(seconds * RATE)) / RATE

    def note(self, beat: float, note: float, loud: float, tones: dict[float, float], fades_s: float,
             until: float | None = None) -> None:
        """One note, from overtones {times its pitch: how loud}. It glides to the note `until`."""
        t, hz = self._t(5 * fades_s), _hz(note + self.higher)
        f = np.full(len(t), hz) if until is None else hz * 2 ** ((until - note) / 12 * t / t[-1])
        turns = 2 * np.pi * np.cumsum(f) / RATE
        wave = sum(a * np.sin(n * turns) for n, a in tones.items() if n * hz < RATE / 3)
        self.add(beat, wave * np.exp(-t / fades_s) * np.minimum(1, t / 0.003) * np.minimum(1, (t[-1] - t) / 0.01), loud)

    def bell(self, beat: float, note: float, loud: float = 0.5) -> None:  # of a music box
        self.note(beat, note, loud, {1: 1.0, 2: 0.25, 3: 0.3, 5.4: 0.12}, 0.22)

    def flute(self, beat: float, note: float, loud: float = 0.5) -> None:
        self.note(beat, note, 0.8 * loud, {1: 1.0, 2: 0.12, 3: 0.05}, 0.3)

    def bass(self, beat: float, note: float) -> None:
        self.note(beat, note, 0.42, {n: 1 / n for n in range(1, 8)}, 0.11)

    def stab(self, beat: float, chord: tuple[int, ...]) -> None:
        for note in chord:
            self.note(beat, note, 0.13, {n: 1 / n for n in (1, 2, 3, 4, 5)}, 0.06)

    def noise(self, beat: float, loud: float, fades_s: float, dull: int = 1) -> None:
        """A hi-hat, a clap (duller) or a cymbal (longer)."""
        x = np.diff(self.rng.standard_normal(round(5 * fades_s * RATE) + 1))
        x = np.convolve(x, np.ones(dull) / dull, "same") * dull**0.5
        self.add(beat, x * np.exp(-np.arange(len(x)) / RATE / fades_s), loud)

    def drum(self, beat: float) -> None:
        self.note(beat, 57, 0.75, {1: 1.0, 2: 0.3}, 0.05, until=33)

    def groove(self, bar: int, root: int, chord: tuple[int, ...]) -> None:
        """Four beats of drums and bass."""
        for i in range(4):
            beat = 1 + 4 * bar + i
            self.drum(beat)
            self.bass(beat, root)
            self.bass(beat + 0.5, root + 12)
            self.stab(beat + 0.5, chord)
            self.noise(beat + 0.5, 0.07, 0.02)
            if i % 2:
                self.noise(beat, 0.28, 0.05, dull=6)

    def oompah(self, bar: int, root: int, chord: tuple[int, ...]) -> None:
        """Four beats as a brass band plays them: the bass on them, the others between them."""
        for i in range(4):
            beat = 1 + 4 * bar + i
            self.drum(beat)
            self.bass(beat, root + 7 * (i % 2))
            self.stab(beat + 0.5, chord)
            self.noise(beat + 0.5, 0.1, 0.02)

    def brass(self, beat: float, chord: tuple[int, ...]) -> None:
        for note in chord:
            self.note(beat, note, 0.22, {n: 1 / n for n in range(1, 8)}, 0.16)

    def leads_up(self) -> None:
        """One beat before his first pose."""
        for i in range(4):
            self.noise(i / 4, 0.05 + 0.05 * i, 0.03, dull=6)

    def ends(self, beat: float) -> None:
        """There he is, with his arms up."""
        self.drum(beat)
        self.noise(beat, 0.2, 0.35)
        self.bass(beat, 36)
        for note in (60, 64, 67, 72, 76, 84):
            self.note(beat, note, 0.3, {1: 1.0, 2: 0.3, 3: 0.3}, 0.6)

    def pcm(self) -> np.ndarray:
        soft = np.tanh(1.2 * self.mix / np.abs(self.mix).max())
        return np.round(32767 * LOUDEST * soft / np.abs(soft).max()).astype(np.int16)


C, AM, F, G = (48, (60, 64, 67)), (45, (57, 60, 64)), (41, (57, 60, 65)), (43, (59, 62, 67))


def _disco(beat_s: float) -> np.ndarray:
    s = _Song(39.6, beat_s)
    s.leads_up()
    for bar, (root, chord) in {0: C, 1: AM, 2: F, 3: G, 6: F, 7: G}.items():
        s.groove(bar, root, chord)
    # from side to side
    for beat, note in ((1, 76), (1.5, 79), (2.5, 76), (3, 72), (4, 74), (4.5, 76),
                       (5, 72), (5.5, 76), (6.5, 72), (7, 69), (8, 71), (8.5, 72)):
        s.bell(beat, note)
    # pointing: up there, down here
    for beat, up, down, then in ((9, 81, 72, 77), (11, 84, 72, 69), (13, 83, 74, 79), (15, 86, 74, 71)):
        for k, note in enumerate((up, up, down, then)):
            s.bell(beat + k / 2, note, 0.3 if k % 2 else 0.6)
    # the robot: every jerk of his arms is one of these, and nothing else plays
    buzz, was = {n: 1 / n for n in (1, 3, 5, 7, 9)}, 60
    s.note(17, 48, 0.5, buzz, 0.2, until=60)
    for beat, note in ((19, 67), (20, 64), (21, 60), (22, 64), (23, 67), (24, 72)):
        s.note(beat - 0.5, was, 0.35, buzz, 0.05, until=note)
        s.note(beat, note, 0.8, buzz, 0.07)
        s.noise(beat, 0.2, 0.02, dull=3)
        was = note
    # wings: down, up
    for i, notes in enumerate(((65, 69, 72, 74, 77), (69, 72, 74, 77, 81), (67, 71, 74, 76, 79), (71, 74, 76, 79, 83))):
        for k, note in enumerate(notes):
            s.bell(25 + 2 * i + k / 4, note, 0.35 if k % 4 else 0.6)
    # up go the arms, and there he is
    for k in range(8):
        s.bell(33 + k / 4, (60, 64, 67, 72, 76, 79, 84, 88)[k], 0.3 + 0.04 * k)
        s.noise(33 + k / 4, 0.03 + 0.025 * k, 0.04, dull=6)
    s.ends(35)
    return s.pcm()


# The next three are dances that everybody knows. The tunes to them are his own.
def _macarena(beat_s: float) -> np.ndarray:
    s = _Song(35.6, beat_s)
    s.leads_up()
    for bar in range(8):
        s.groove(bar, *(AM, F, C, G)[bar % 4])
        for beat in (2, 3) if bar % 2 else (1, 2.5, 4):  # two sticks
            s.noise(4 * bar + beat, 0.16, 0.012, dull=2)
    phrase = ((1, 76), (1.5, 76), (2.5, 74), (3, 72), (4, 69), (5, 72), (5.5, 74), (6.5, 72), (7, 69), (8, 65),
              (9, 67), (9.5, 72), (10.5, 72), (11, 76), (12, 79), (13, 79), (13.5, 77), (14.5, 76), (15, 74))
    for beat, note in phrase:
        s.bell(beat, note, 0.6)
        s.bell(16 + beat, note, 0.6)  # the second time a flute plays along, above it
        s.flute(16 + beat, note + 12, 0.3)
    for beat in (16, 32):  # his clap
        s.noise(beat, 0.5, 0.07, dull=6)
    s.ends(33)
    return s.pcm()


def _ymca(beat_s: float) -> np.ndarray:
    s = _Song(29.2, beat_s)
    s.leads_up()
    for bar in range(6):
        s.groove(bar, *(C, F, G)[bar % 3])
    for at in (0, 12):
        for beat, note in ((1, 72), (1.5, 74), (2, 76), (2.5, 74), (3, 72), (3.5, 74), (11.5, 79), (12, 77), (12.5, 74)):
            s.bell(at + beat, note)
        for beat, chord in ((4, (67, 72, 76)), (6, (69, 72, 77)), (8, (72, 77, 81)), (10, (74, 79, 83))):  # the letters
            s.brass(at + beat, chord)
            s.bell(at + beat + 0.75, chord[1], 0.3)
            s.bell(at + beat + 1, chord[2], 0.4)
    s.ends(26)
    return s.pcm()


def _chicken_dance(beat_s: float) -> np.ndarray:
    s = _Song(37.2, beat_s)
    s.leads_up()
    for bar in range(8):
        s.oompah(bar, *(C, F, G, C)[bar % 4])
    buzz = {n: 1 / n for n in (1, 3, 5, 7)}
    for at in (0, 16):
        for i in range(4):
            beat = at + 1 + i
            for k, note in ((0, 84), (0.25, 84), (0.5, 79)):  # the beaks peck
                s.bell(beat + k, note, 0.4 if k else 0.6)
            s.note(beat + 4, 65, 0.4, {1: 1.0, 2: 0.3}, 0.06, until=77)  # the wings go up and down
            s.note(beat + 4.5, 77, 0.4, {1: 1.0, 2: 0.3}, 0.06, until=65)
            s.note(beat + 8, 62 - 2 * i, 0.4, buzz, 0.08, until=59 - 2 * i)  # the tail wags, lower and lower
            s.bell(beat + 8.5, 74 - 2 * i, 0.4)
            s.noise(beat + 12, 0.4, 0.06, dull=6)  # and he claps
            s.bell(beat + 12, (72, 76, 79, 84)[i], 0.6)
    s.ends(34)
    return s.pcm()


TUNES = {"dance_disco": _disco, "macarena": _macarena, "ymca": _ymca, "chicken_dance": _chicken_dance}
ROUNDS = ((C, AM, F, G), (AM, F, C, G), (C, F, AM, G), (F, G, AM, C))  # what most songs go round in, a bar each
LADDER = (62, 64, 67, 69, 72, 74, 76, 79, 81, 84, 86, 88)  # notes that sound well with every one of these chords


def _rungs(pose: dict[str, float]) -> list[int | None]:
    """How far up the ladder his left and his right hand are. None for one that hangs."""
    up = [-math.cos(math.radians(pose.get(f"{side}_shoulder_pitch", 0)))
          * math.cos(math.radians(pose.get(f"{side}_shoulder_roll", 0))) for side in ("left", "right")]
    return [round((h + 1) / 2 * (len(LADDER) - 1)) if h > -0.8 else None for h in up]


def _nearest(note: int, chord: tuple[int, ...]) -> int:
    """A note of this chord, in any octave."""
    return min((c + 12 * k for c in chord for k in range(-1, 4)), key=lambda n: abs(n - note))


def beat_s(dance: dict) -> float:
    """From beat to beat, in a dance of TUNES or in one that he has made up, which gives him two on his way down at the end."""
    return BEATS.get(dance["name"]) or dance["keyframes"][-3]["ms"] / 2000


def tune_to(move: dict, tempo: float = 1.0) -> np.ndarray:
    """The tune to a dance of his own, like `tune`. Drums and bass go through, slower where he does. Each hand plays an
    instrument, the left one a music box and the right one a flute: the higher the hand, the higher the note, and a hand that
    hangs is silent. Which chords, and in which key, is up to the dance too. tempo: how quickly he does it."""
    *danced, down, top = move["keyframes"][:-1]  # the last one is his way back
    dice, beat = zlib.crc32(json.dumps(move["keyframes"]).encode()), down["ms"] // 2
    poses, at = [], 0  # (in which beat he is in it, how many he had for it, how high his hands are)
    for k in danced:
        for n in [k["ms"] // beat] + [1] * (k["hold_ms"] // beat):  # in time he stays in a pose too
            poses.append((at := at + n, n, _rungs(k["pose"])))
    bars, down, top, chords = at // 4, at + 2, at + 4, ROUNDS[dice % 4]
    s = _Song(top + move["keyframes"][-2]["hold_ms"] / beat + 4, beat / 1000 / tempo, higher=dice // 4 % 7 - 3)
    s.leads_up()
    for (at, _, now), (then_at, _, then) in zip(poses, [*poses[1:], (at + 0.5, 1, (None, None))]):
        halves = round(2 * (then_at - at))  # beats, until he is in the next one
        for play, a, b in zip((s.bell, s.flute), now, then):
            if a is not None:
                play(at, _nearest(LADDER[a], chords[(at - 1) // 4 % 4][1]), 0.6)
                for i in range(1, halves if b is not None else max(2, halves - 1)):
                    play(at + i / 2, LADDER[round(a + ((b or 0) - a) * i / halves)], 0.3)
    for bar in range(bars):
        root, chord = chords[bar % 4]
        if any(4 * bar < a <= 4 * bar + 4 and n > 1 for a, n, _ in poses):
            for i in (1, 3):
                s.drum(4 * bar + i)
                s.bass(4 * bar + i, root)
                s.noise(4 * bar + i + 1, 0.2, 0.05, dull=6)
            for note in chord:
                s.note(4 * bar + 1, note, 0.1, {1: 1.0, 2: 0.3, 3: 0.2}, 0.8)
        else:
            s.groove(bar, root, chord)
    # down he goes, up go the arms, and there he is
    for i in range(4):
        s.bell(down - 2 + (i + 1) / 2, LADDER[6 - 2 * i], 0.4)
    s.drum(down)
    s.bass(down, 43)
    for i in range(8):
        s.bell(down + i / 4, LADDER[i + 2], 0.3 + 0.04 * i)
        s.noise(down + i / 4, 0.03 + 0.025 * i, 0.04, dull=6)
    s.ends(top)
    return s.pcm()


@cache
def tune(move: str) -> np.ndarray | None:
    """int16 at 48 kHz, one channel, from the moment the move begins. None for a move without a tune."""
    return TUNES[move](BEATS[move]) if move in TUNES else None


def _is(move: dict, dance: dict, tempo: float) -> bool:
    """Whether this move goes from pose to pose as that dance does, so much quicker."""
    ms, danced = ([t for k in m["keyframes"] for t in (k["ms"], k["hold_ms"])] for m in (move, dance))
    return len(ms) == len(danced) and all(abs(a - b / tempo) < 3 for a, b in zip(ms, danced))


class Tunes:
    """The tune to everything he dances, written before he needs it: that takes a second, and by then he would have begun.
    folder: where his own moves are (`user_dir()/lab/moves`), the dances that he has made up among them."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self._written: dict[str, tuple[tuple, np.ndarray]] = {}  # move: (what it is the tune to, the sound)

    def write(self) -> None:
        """Those that are missing. Again after a while: he makes up new dances, and livelier ones under the same name."""
        for name in (*TUNES, *sorted(p.stem for p in self.folder.glob("*.json"))):
            if self.get(name) is None and (score := self._score(name)):
                dance, tempo = score
                self._written[name] = score, tune_to(dance, tempo) if isinstance(dance, dict) else (
                    tune(dance) if tempo == 1 else TUNES[dance](BEATS[dance] / tempo))

    def get(self, move: str) -> np.ndarray | None:
        """None for a move that has no tune, or none yet."""
        score, sound = self._written.get(move, (None, None))
        return sound if score and score == self._score(move) else None

    def _score(self, name: str) -> tuple[str | dict, float] | None:
        """The dance that he does when he does this move, one of TUNES or one of his own, and how quickly he does it."""
        if name in TUNES:
            return name, 1.0
        move = (kept(self.folder / f"{name}.json") or {}).get("move", {})
        if (like := move.get("like")) is None:
            return (move, 1.0) if name.startswith("dance_") and move.get("author") == "dream" else None
        if "swings" in like or (score := self._score(like["move"])) is None:  # with other swings it is another dance
            return None
        dance, tempo = score[0], score[1] * like.get("tempo", 1.0)
        if isinstance(dance, dict) and not _is(move, dance, tempo):  # he has made up another one under that name since
            return None
        return dance, tempo
