"""teddypi-voice: his ears, his mouth, and the life of his mind.

One process owns the USB microphone and loudspeaker (audio.py). There is no wake word: the companion engine
(teddypi.companion, docs/COMPANION.md) follows every 20 ms of sound, the camera and the body all the time and wakes a live
voice when somebody talks. live.py picks that voice and holds the deep brain. The mind (teddypi.mind.loop) remembers,
reminds and sleeps on the day in a thread of its own. While no cloud voice can be had, and only when local models are
allowed (teddypi.local_models: "fallback"), on-device speech recognition and Piper stand in.

Socket /run/teddypi/voice.sock, JSON lines ({"op", "rid"?, ...} -> {"ok", "rid", ...}):
  {"op":"say","text":"..."}                          speak unprompted. "spoken": false = not yet; an error = he can't
  {"op":"text","text":"...","source":"typed"}        a typed request (phone bridge: phone_mic)
  {"op":"volume","to":"softer"}                      or louder, whisper, normal; or "percent":30 (50 is normal); or neither
  {"op":"play","wav":"/path.wav","by":"rain"}          a sound of his own, beside what he says, and what he calls it. An error
                                                       when it is long and nobody would hear a "stop". "over":true: what
                                                       plays already goes on behind it
  {"op":"status"} / {"op":"models"} / {"op":"tasks"} / {"op":"ping"}
  {"op":"inject","wav":"/path.wav"}                  tests: play a WAV into the mic as if somebody said it
  {"op":"record","seconds":5,"path":"/path.wav"}     debugging: record the mic (as the voice hears it) to a WAV
"Stop" never depends on a model: the engine stops teddyd itself, with a latch, when a stop is meant for him or anything
moves.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import math
import os
import queue
import random
import re
import threading
import time
import wave
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

import numpy as np

from teddypi import abilities, local_models, switch
from teddypi.brain import live_dir, store
from teddypi.companion import CompanionEngine
from teddypi.companion.attention import (
    FINISHED,
    SENTENCE,
    STOP_ANY,
    STOP_WORDS,
    WAIT_WORDS,
    Verdict,
    called,
)
from teddypi.companion.engine import EARLY_S
from teddypi.companion.sight import look
from teddypi.core import bus, overlay
from teddypi.core.client import BodyClient, BodyError, LabClient
from teddypi.core.feed import BodyFeed, BodyState, Eye
from teddypi.core.files import jot, kept
from teddypi.core.paths import user_dir
from teddypi.mind import accounts, models, when
from teddypi.mind.loop import Mind
from teddypi.mind.memory import memory
from teddypi.mind.tools import LOOKS_UP, PICTURE, for_the_web
from teddypi.motion import around, usual
from teddypi.motion.beat import Beat, Ears
from teddypi.motion.tunes import TUNES, Tunes
from teddypi.teddyd.client import TeddydClient, TeddydError
from teddypi.teddyd.pulse import cut_off, ports
from teddypi.voice import countdown, eleven, sock, songs
from teddypi.voice.audio import (
    CHUNK_S,
    ECHO_TAIL_S,
    LOUDEST,
    MIC_RATE,
    NEVER,
    NORMAL,
    OUT_RATE,
    SOFTEST,
    SPEAKER_S,
    Audio,
    resample,
)
from teddypi.voice.echo import CLEARLY_DB, his_own
from teddypi.voice.line import way_out
from teddypi.voice.live import SHUT_OUT, LiveBrain, aloud
from teddypi.voice.talk import (
    A_FEW,
    ABILITY_S,
    NO_MORE_COUNT,
    OF_HIS,
    ON_IT,
    SONG,
    TUNE,
    TURNS,
    WAY_TO,
    Dream,
    degrees,
    has_counted,
    has_done,
    has_rung,
    keeps_picture,
    part_of,
    turned,
    values,
    why_not,
)

log = logging.getLogger("teddypi.voice")

# The live voice is only connected while there is something to hear. It goes after this long with nothing going on: no
# speech, no work, nothing said. A conversation with a voice of his own costs next to nothing while it is quiet.
VOICE_IDLE_S = float(os.environ.get("TEDDYPI_VOICE_IDLE_S", "60"))  # GPT-Live; 0 = never disconnect
TALK_IDLE_S = float(os.environ.get("TEDDYPI_TALK_IDLE_S", "180"))
# Speech that never leads anywhere (a TV, people talking among themselves) keeps it at most this long after the last
# real exchange.
HEARD_AWAKE_S = float(os.environ.get("TEDDYPI_HEARD_AWAKE_S", "120"))
VOICE_START_TIMEOUT_S = 28.0  # below the 30 s the microphone is held: what was said is not lost
READY_EVERY_S, READY_SOON_S = 60, 5
NEW_S, WAITS_S = 120, 600  # his computer has been on for less than that when he starts, so somebody has switched him on ...
AWAKE = "I'm awake.", "I'm up. I can hear you now.", "There. I'm awake.", "Awake again. I'm listening."  # ... and wants to know
RETRY_S = 120  # the deep brain, or the cloud voice while the local ears stand in
SOFTER, WHISPER = 0.6, 10  # one step of his loudness, and how many percent are a whisper
WAKE_FAILS_LOCAL = 2  # failed starts in a row before the local ears take over
CANNOT_EVERY_S = 300  # somebody who goes on talking to him hears only this often that he can't answer
UNHEARD_S = 15  # the line to his voice broke: what was said this long ago he hears once more
OTHER_WAY_S = 8  # ... because his cable came out: by then his computer sends everything over his Wi-Fi
BODY_POLL_S = 0.05
EARS_STAY_S = 10  # the second pair of ears goes this long after it was last needed
EARS_COME_S = 2.0  # ... and is there within this time, when a conversation begins
SHORT_S = 3.0  # a sound that long he plays whoever listens
LONG_S = 15.0  # ... and beside one that is longer he goes on with whatever he was to do after it
WORD_READ_S, READ_LATE_S = 0.35, 0.6  # ... and has read most words so long after they were said, and the others then
WORD_ALONE_S = 0.6  # after "Wait." and nothing new from the second pair of ears for so long, nobody says more
SAID_ALL_S = 0.4  # ... and so long after the pause behind a whole sentence, 0.9 s after its last word
TO_ALL, BEFORE_IT_S = 80, 2.0  # so loud he counts down to midnight, and he begins no answer so long before it
NOT_TAKEN_S, NOT_TOLD_S = 0.7, 2.5  # ... and so long after it was told so (or not) his agent has it, or never will
GIVE_UP_S = 10  # what has not reached him by then nobody waits for any more
PAUSED_S = 0.15  # ... and so long after a pause whoever talks over him has finished, if the engine does not hear them go on
HALFWAY_S = 1.0  # ... or in the middle of a sentence
SILENT_S = 1.5  # ... or after their last word, when nobody notices a pause
LITTLE_S = 0.35  # of a sentence he may have heard as sound before he is told all of it in words instead
READ_TWICE_S = 0.3  # what may be a scrap of his own voice counts when it is still being read so long after the first time
LOST_S = 1.5  # when nothing more has come of a sentence for so long, whatever is read now is a new one
GOODNIGHT_S = 4  # told to sleep, he goes after so much silence: somebody may have one more thing to say
NAME_S = 1.5  # asleep, he listens for his name until nobody has talked for this long
WISHES = re.compile(r"\b(good ?(?:night|bye)|night,? night|sleep (?:well|tight)|sweet dreams|bye)\b", re.I)
DREAMS_S, DREAMS_EVERY_S = 3 * 3600, 600  # so far back he knows what he dreamed; how often he asks the lab
TUNES_EVERY_S = 600  # a livelier dance takes the place of an old one without any news
LOOK_UP_DEG = 30  # whoever talks to him is far above him: their face, when they stand, from a metre and a half away
UPRIGHT_DEG = 20  # he stands when he leans less than that
SIGHT_EVERY_S = float(os.environ.get("TEDDYPI_SIGHT_S", "1.0"))  # camera motion check (0 = off)
LOOK_GAP_S = {"gemini": 8, "anthropic": 8, "claude": 20}  # between two looks by a model; any other route gets a minute
HEARD_S = 60  # whoever is noticed this shortly before or after a reminder has heard it
SET_S = 10  # what is said this soon after an alarm was set belongs to that: "One more minute. Thanks.", and they sleep on
UP_S, DAY = 900, range(7, 22)  # at any other hour whoever was noticed this long ago is still up
CALLED_S = 1800  # so long after an alarm or a reminder "ten more minutes" may mean that one
LATE_S = 60  # whom he wakes later than this he tells the time anew
WAKE_S, LOUDER = 20, 15  # to wake somebody: the second call comes after this long, and each is this many percent louder
HERE_S = 150  # whoever he saw, heard or felt this long ago is still here: after 120 s without any motion he looks again
SWITCH_LABEL = {"local": "the local agent", "live": "live mode"}


def models_ready() -> None:
    """The model that sees for him is running before he looks: then a look takes one second, not four. So is the one that reads
    the floor before he walks. And the one that tells whom people talk to (whom.py) is there before they do."""
    for job in ("look", "floor", "decide"):
        threading.Thread(target=models.ready, args=(job,), daemon=True).start()


def wakes(text: str) -> bool:
    """Do these words end his sleep? His name does, but not in "goodnight, Teddy"."""
    return any(called(s) and not WISHES.search(s) for s in SENTENCE.split(text))


def parse_switch(text: str) -> str | None:
    """Target of "switch to local" / "switch to live", else None (teddypi.switch matches loosely: ASR mangles both)."""
    target = switch.parse_switch(text)
    target = {"off": "local"}.get(target, target)
    return target if target in SWITCH_LABEL else None


class Piper:
    """The on-device voice."""

    def __init__(self) -> None:
        from piper import PiperVoice

        from teddypi.agent.speech import VOICE

        self.voice = PiperVoice.load(str(VOICE))
        self.rate = self.voice.config.sample_rate

    def synth(self, text: str) -> bytes:
        return b"".join(c.audio_int16_bytes for c in self.voice.synthesize(text))


def stops(text: str) -> bool:
    """Is that all that these words are for?"""
    asks = "?" in text and " " in text  # "Wait, why?" wants an answer
    return not asks and len(text.split()) < 5 and bool(STOP_WORDS.match(text) or WAIT_WORDS.match(text))


def switched_on() -> bool:
    """Has his computer been on for a moment only?"""
    try:
        return float(Path("/proc/uptime").read_text().split()[0]) < NEW_S
    except OSError:  # a Mac
        return False


class Hub:
    def __init__(self) -> None:
        self.audio = Audio()
        self.feed = BodyFeed()
        self.engine = CompanionEngine(self)
        self.live = LiveBrain(self)
        self.mode = "live"  # or "local": the local ears stand in
        self.voice = "off"  # the live voice: off (asleep) | starting | on
        self.senses = False  # the engine hears the microphone: a voice may go to sleep, somebody talking wakes it
        self.wakes = 0  # times the engine woke the voice (status, tests)
        self.last_heard_t = self.last_wake_t = self.last_stop_t = self.last_switch_t = self.last_cannot_t = NEVER
        self.answering = ""  # the last words he got to answer
        self.unanswered = False  # ... and he has not said anything since then
        self.word_over, self.word_over_t = [], NEVER  # somebody said a word while he talked
        self.read_t = 0.0  # when the second pair of ears had the first word of what is being said, 0: nothing is
        self.words_t = self.word_t = NEVER  # ... and its newest one, and the newest one of all
        self.begun_t = self.text_t = NEVER  # its first and its newest one, his own words too, so far as nothing got lost
        self.once_t = NEVER  # when it had read some that may be his own: they have to be read twice
        self.read: list[tuple[float, str]] = []  # ... and all that it has read since he was last told what somebody said
        self.opened_t = NEVER  # when his own were opened later than usual
        self.over: list[str] = []  # somebody talks over him: what they have said so far, pause by pause
        self.alone = False  # ... beside what he plays, while no conversation is open
        self._next: asyncio.TimerHandle | None = None  # what comes unless somebody says more
        self.looks_up = False  # at whoever talks to him
        self.reading = False  # the second pair of ears hears
        self.fell = False  # ... and has not stood upright since
        self.untold: dict[str, str] = {}  # what is wrong with his body, until somebody is there to hear it
        self.asleep = 0.0  # since when (epoch): nothing wakes him but his name. Lasts over a restart
        self.new_until = time.monotonic() + WAITS_S if switched_on() else NEVER  # so long he may say that he can hear now
        self._listens: asyncio.Task | None = None  # ... for it
        self.tunes = Tunes(user_dir() / "lab/moves")  # to his dances
        # ... and to the drums, the guitar and the like that he plays in the air: what is heard then, and the sound
        self.noises: dict[str, tuple[str, np.ndarray]] = {}
        self.played = 0  # so many without the dance
        self.sound: tuple[np.ndarray, float, str] | None = None  # what he played last without a dance, since when, its name
        self.ears_until = NEVER  # ... and so long the second pair of ears is needed for it
        self.counts_until = NEVER  # he counts down to midnight, and only a "stop" or a "wait" keeps him from it
        self.count_cut = False  # one of them just has
        self.music = Ears()  # what plays in the room, for its beat
        self.box: songs.Box | None = None  # ... or he plays himself
        self.new_dance = asyncio.Event()  # he has made one up
        self.in_silence: bus.Event | None = None  # the move that he is at, when it has no tune, or none yet
        self.dreamed = ""  # what he tried out in his head lately
        self.dream = Dream()  # what somebody has asked him to think about
        self.news: list[str] = []  # what he found out and what came to an end while nobody talked to him: for the next talk
        self.broken: set[str] = set()  # what he has taught himself and does not work any more
        self.last_stop_latched = False
        self.unlatching: threading.Thread | None = None
        self.wake_failures = self.brain_failures = 0  # in a row
        self.next_retry_t = NEVER
        self.reconnect = False  # the session dropped while he was needed: bring it back (not after a sleep)
        self.unheard_t = math.inf  # ... and what was said since then got no answer
        self.local_fallback = False  # the local ears stand in (announced once)
        self.ears = None  # the local ones, loaded on first use
        self.piper: Piper | None = None
        self.calls: dict[str, tuple[int, float]] = {}  # reminders nobody seems to have heard: how often said, and when last
        self.rang: tuple[float, str] = (NEVER, "")  # when he last woke or reminded somebody, and what he has to know of it
        self.found = ("", NEVER, "")  # what he has looked up for a reminder: for which, when, and what
        self.no_voice_until = NEVER  # no reminder before then
        self._parts: list[str] = []  # of an utterance, from GPT-Live
        self._pause_timer: asyncio.TimerHandle | None = None
        self._voice_lock = asyncio.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    # ---- his body --------------------------------------------------------------------------------------------------

    @staticmethod
    def _teddyd(what: str, ask: Callable[[TeddydClient], object]) -> threading.Thread:
        """One request to the body, on a connection of its own: nothing waits for it and nothing is in its way."""
        def run() -> None:
            c = TeddydClient()
            try:
                ask(c)
            except (TeddydError, OSError) as e:
                log.error("%s: %s", what, e)
            finally:
                c.close()
        t = threading.Thread(target=run, name=what, daemon=True)
        t.start()
        return t

    def body_now(self) -> BodyState | None:
        return self.feed.latest(max_age=1.0)

    # what the companion engine can do (teddypi.companion.engine.Effects)

    def body(self) -> dict:
        s = self.body_now()
        pan = s.head[0] if s else 0.0
        return {"busy": bool(s and s.busy), "latched": bool(s and s.latched), "body_work": self.live.body_work_active(),
                "lying": bool(s and s.lying), "head_pan": 0.0 if math.isnan(pan) else pan,
                "gets_up": bool(s and (s.move == "get_up" or self.fell and s.tilt > UPRIGHT_DEG))}

    def reads_along(self) -> bool:
        return self.reading

    def look_at(self, pan_deg: float) -> None:
        self._teddyd("turning the head", lambda c: c.call("head", pan_deg=pan_deg, tilt_deg=None))

    def look_up(self, up: bool = True) -> None:
        """He looks up at whoever talks to him, and ahead again when the conversation is over: each of it once, and a head
        that was turned for something else meanwhile stays where it is."""
        s = self.body_now()
        if up == self.looks_up or s is None or s.busy or s.latched or s.lying or s.asleep or self.engine.handled():
            return
        if self.live.talk and self.live.talk.turning:
            return  # he looks at the floor where he walks, or for somebody
        self.looks_up = up
        if -18 < s.head[1] < 12 if up else s.head[1] > 4:
            self._teddyd("looking up" if up else "looking ahead",
                        lambda c: c.call("head", pan_deg=None, tilt_deg=LOOK_UP_DEG if up else 0))

    def stop_body(self, why: str, latch: bool = True) -> None:
        if time.monotonic() - self.last_stop_t < 3 and (self.last_stop_latched or not latch):
            return
        self.last_stop_t, self.last_stop_latched = time.monotonic(), latch
        log.warning("stop (%s): stopping teddyd directly%s", why, " with a latch" if latch else "")
        self._teddyd("stop", lambda c: c.stop(latch=latch))
        self.audio.speaker.end_tune()
        asyncio.create_task(self.live.interrupt_all(body_only=True, knows=latch and bool(self.over)))  # no brain moves on

    def unlatch(self, why: str) -> None:
        """The owner asked him for something again after a stop: moving is allowed again (the engine decides)."""
        if STOP_ANY.search(why):
            log.info("no unlatch: %r has a stop word", why)
            return
        self.unlatching = self._teddyd("unlatch", lambda c: c.unlatch())

    def wait_unlatched(self) -> None:
        """Before a move: the words that ask for it may have lifted the latch only this moment."""
        if self.unlatching:
            self.unlatching.join(1.5)

    # ---- what he hears ---------------------------------------------------------------------------------------------

    def _hear(self, chunk: bytes) -> None:
        """Every 20 ms: the engine's ears. While he talks or plays, only a shout counts of what his filters leave of it."""
        audio, now = self.audio, time.monotonic()
        self.engine.on_mic(chunk, deaf=audio.sounds or not any(chunk[:64]))
        if self.unanswered and audio.voice_t > self.last_heard_t:
            self.unanswered = False
            if now - self.last_heard_t < 5:  # else it is no answer
                over_t, read_t = self.engine.hearing.speech_t, self.word_t - WORD_READ_S
                if read_t > self.last_heard_t - 3:  # what is loud after that is his motors, the television or the street
                    over_t = min(over_t, read_t)
                log.info("he answers %.2f s after the last word", now - over_t)
        if not audio.sounds or self.over or not self.live.talk:
            return
        audio.whirrs = self._whirrs()
        if now < audio.sounds_until or audio.let_in_t > audio.began_t:
            return
        # He has said his last word. Has somebody begun to talk before the microphone is open again, a quick answer, or said
        # "yes" while he talked?
        stopped, ago = now - self.engine.stop_t < 30, now - self.word_over_t
        if self.reading and not (stopped and audio.began_t < self.engine.stop_t):
            # He is told it in words. In the sound there can be a rest of his own last sentence, and he answers himself. In
            # words he recognises it.
            if ago < 1 or audio.others_s():
                self.over, audio.shut = list(self.word_over) if ago < 1 else [""], True
                # as long as no pause was read, the word can be the first of a sentence, or is still being read
                self._then(PAUSED_S if len(self.over) > 1 else SILENT_S, self._pass_on, now)
            elif audio.whirrs:
                # Nobody can hear whether somebody else is talking. If they are, the end of a word would reach him, and he waits
                # 7 s for the rest of it, whatever he is told (3 of 8 short answers got nothing back, 2026-12-23). So he
                # hears nothing before that word would have been read.
                self.over, audio.shut = [""], True
                self._then(audio.sounds_until + ECHO_TAIL_S + READ_LATE_S - now, self._pass_on, now)
            return
        since = 0 if stopped else audio.others_s()  # what was said before a stop must not come after it
        if ago < 1:
            since = max(since, ago + 1)
        if since:
            self.let_in(since)

    def reads(self, text: str, paused: bool = False) -> None:
        """What the second pair of ears makes out so far, until somebody pauses. It hears on while he talks; his own words
        do not count."""
        now, audio = time.monotonic(), self.audio
        first_t, self.read_t = self.read_t or now, 0.0 if paused else self.read_t or now
        if now - self.text_t > LOST_S:
            self.begun_t, self.once_t = now, NEVER
        self.text_t = NEVER if paused else now
        if self.live.own_words(text, paused) or self._himself(text, now - self.begun_t, paused):
            return
        self.read = [*(r for r in self.read[-9:] if r[0] != first_t), (first_t, text)]
        self.words_t, self.word_t = (NEVER, self.word_t) if paused else (now, now)
        whole = FINISHED.search(text)
        short = whole and len(text.split()) < 3
        if self.over:
            self.over[-1] = text
        elif self.live.talk and audio.let_in_t < audio.began_t:
            open_t, whirrs = max(audio.sounds_until + ECHO_TAIL_S, self.opened_t), self._whirrs()
            talks = None if whirrs else self.engine.hearing.segment or self.engine.hearing.last
            missed_s = SILENT_S if short and not whirrs else LITTLE_S
            if audio.sounds:
                self._over_him(text, paused)
            elif first_t - open_t < missed_s and not (talks and talks.start > open_t + 0.1):
                self.over, audio.shut = [text], True  # it was begun before the microphone was open again
        elif not self.live.talk and now < max(audio.speaker.tune_until + ECHO_TAIL_S, self.counts_until):
            self._over_him(text, paused)  # no conversation, but he plays
        self.engine.on_partial(text)
        if self.live.talk:
            self.live.talk.reads(text, paused)
        self._then(0, None)
        if self.over:
            if self.live.talk:
                self.live.talk.hush()
            if paused:
                self.over.append("")
            self._then(SILENT_S if not paused else PAUSED_S if whole else HALFWAY_S, self._pass_on, now)
        elif self.live.talk and (short or whole and paused):
            self._then(WORD_ALONE_S if short else SAID_ALL_S, self._no_more, now, text)

    def _himself(self, text: str, for_s: float, paused: bool) -> bool:
        """The noise of his hands lets a scrap of his own voice through to his ears, and they make other words of it: "It has
        seven hills" was "It is heavy". He took that for somebody who talks over him, broke off and answered it (2026-12-30).
        What was hardly louder than what he always leaves behind has to be read twice. A "stop" or a "wait" counts, whoever it
        was."""
        if STOP_WORDS.match(text) or WAIT_WORDS.match(text) or re.search(r"\bstop\b", text, re.I):
            return False
        now, (step, over_db) = time.monotonic(), self.audio.echo.himself(for_s)
        his = his_own(step, over_db)
        if his or self.once_t == NEVER:
            self.once_t = NEVER if his else now
        once = not (his or paused or over_db > CLEARLY_DB or now - self.once_t > READ_TWICE_S)
        if over_db < math.inf and (paused or once and self.once_t == now):
            whose = "perhaps " if once else "" if his else "not "
            log.info("%shis own voice, by %.2f, %.0f dB: %r", whose, step, over_db, text)
        return his or once

    def _then(self, seconds: float, what: Callable | None, *args) -> None:
        """What comes next unless somebody says more. Only one thing at a time: with two of these, he was told the first half
        of a quick answer while the other half was still being said, and answered both."""
        if self._next:
            self._next.cancel()
        self._next = asyncio.get_running_loop().call_later(seconds, what, *args) if what else None

    def _no_more(self, since: float, words: str) -> None:
        if not self.live.talk:
            return
        # the word is still on its way to him, or waits until he has finished; or somebody goes on
        if self.audio.sounds or self.audio.replaying or self.engine.hearing.speaking and not self._whirrs():
            self._then(0.1, self._no_more, since, words)
        else:
            self._then(NOT_TAKEN_S if self.live.talk.no_more(since, words) else NOT_TOLD_S, self._not_taken, since)

    def _not_taken(self, since: float) -> None:
        """Of a soft voice, as from across the room, his agent takes hardly a sentence, and the second pair of ears reads all of
        it: he was asked three times in ten minutes and did nothing (2026-12-28). So what has been said to him and has not
        reached him he gets in writing. What stops him has done so already."""
        if not self.live.talk or time.monotonic() - since > GIVE_UP_S:
            return
        lines = self.live.talk.not_taken()
        if lines is None or self.audio.sounds or self.audio.replaying or self.engine.hearing.speaking and not self._whirrs():
            self._then(0.1, self._not_taken, since)
        elif text := " ".join(line for line in lines if not stops(line)):
            self._told(text, "his agent has not taken")

    def _pass_on(self, since: float) -> None:
        """Whoever talked over him has finished. He is told in words what they said: he would have to hear it cut out of his
        own voice, and made "Talk." or "Door." of every tenth "Stop."."""
        if self.engine.hearing.speaking and not self._whirrs() and time.monotonic() - since < SILENT_S:
            self._then(0.1, self._pass_on, since)
            return
        text, now = " ".join(filter(None, self.over)), time.monotonic()
        self.audio.shut, self.opened_t = False, now  # from now on he hears for himself again
        if (text or not self._whirrs()) and now > self.audio.speaker.tune_until:  # else he goes on hearing his own tune
            self.audio.let_in_t = now
        if not text:
            if (talks := self.engine.hearing.segment) and not self._whirrs():  # somebody has begun just now
                self.let_in(now - talks.start + 0.2)
            self._then(NOT_TAKEN_S, self._not_taken, now)  # what was said before he began to talk
        elif self.live.talk:
            self._told(text)
        elif self.alone and STOP_WORDS.match(text):
            self.engine.on_utterance(text)
        elif self.alone:
            asyncio.create_task(self._begins_with(text))
        self.over, self.alone = [], False

    def _told(self, text: str, why: str = "") -> None:
        log.info("%s: %r", why or "somebody talked over him", text)
        talk = self.live.talk
        talk.hush()
        talk.heard(text)
        self.unanswered = self.unanswered and bool(why)  # nobody can tell when something was said over him
        over, self.count_cut = NO_MORE_COUNT * self.count_cut, False
        if stops(text):
            talk.go(talk.stopped(text, over))
        else:  # with a "wait" he has stopped counting, too
            talk.go(talk.tell(f"{text} <senses>{over.strip()}</senses>" if over else text))

    async def _begins_with(self, text: str) -> None:
        """Somebody talks to him beside what he plays, while no conversation is open: now there is one, and it begins with
        their words."""
        if self.asleep and wakes(text):
            self.wake_up(repr(text))
        if not self.asleep and await self.wake("somebody talks beside what he plays", hold=0) and self.live.talk:
            self._told(text)

    def _whirrs(self) -> bool:
        """His servos are at work, which sounds like somebody talking."""
        return bool(self.live.talk and self.live.talk.hands.moving or (s := self.body_now()) and s.busy)

    def _over_him(self, text: str, paused: bool) -> None:
        """Somebody talks while he does. At a stop, a "wait", or more than a word, he is quiet and listens. Any other
        single word ("yes") waits until he has finished (`_hear`)."""
        stop, wait, words, now = STOP_WORDS.match(text), WAIT_WORDS.match(text), len(text.split()), time.monotonic()
        if now - self.audio.began_t < READ_LATE_S or now - self.last_heard_t < 2 and part_of(text, self.answering):
            return  # it was said before he began
        if now < self.counts_until and not (stop or wait) or not stop and not self.engine.talked_over(text):
            return
        if stop and (self.sound and now < self.audio.speaker.tune_until or now < self.counts_until):
            # as with a move, whoever says it. After a minute without a word the engine takes a lone "Stop." for doubtful, and
            # his clicks went on (2026-12-29)
            log.info("%r ends what he plays", text)
            self.last_stop_t, self.last_stop_latched = now, False
            self._end_sound()
            bus.publish("stopped", {"latched": False}, src="voice")  # for what he has taught himself
        if not (stop or wait) and words == 1 and now < self.audio.voice_until:
            self.word_over, self.word_over_t = [text, ""] if paused else [text], now
            return
        if self.live.talk:
            self.live.talk.interrupted()
        elif now < self.counts_until:
            self.audio.speaker.cut()
        self.count_cut, self.counts_until = self.count_cut or now < self.counts_until, NEVER
        self.over, self.alone, self.audio.shut = [text], not self.live.talk, True

    def let_in(self, seconds: float) -> None:
        self.audio.let_in(min(seconds, 2.0), self.live.replay()["speed"])

    def hearing(self, so_far: str) -> None:
        """The words of somebody who is still talking: "stop" counts at once."""
        self.last_heard_t = time.monotonic()
        self.engine.on_partial(so_far)

    def heard(self, text: str) -> Verdict | None:
        """A whole utterance. Returns whether it was for him (None: it was for this service)."""
        self.last_heard_t = time.monotonic()
        self.answering = text = " ".join(text.split())
        if (target := parse_switch(text)) is not None:
            self.switch_brain(target)
            return None
        if not text:
            return None
        self.unanswered = True
        for part in self._as_read(text):
            verdict = self.engine.on_utterance(part, "mic", replayed_stop=self._replayed_stop())
        if not verdict.stop:
            self.live.utterance_done(text, verdict)
            if verdict.addressed != "no":
                self.look_up()
        return verdict

    def _as_read(self, text: str) -> list[str]:
        """After a "Hold on." or a "Stop." that stopped his body, ElevenLabs can wait for more, 2 of 5 times. Then it takes the
        next words, 4 s later, for the rest of that sentence: "Hold on. Go on." As his body had been stopped by just that
        sentence it stayed locked, and he had to be asked once more (2026-12-25). What the second pair of ears has read so
        long after the stop is a sentence of its own, as it is when ElevenLabs is quicker."""
        read, self.read, words = self.read, [], text.split()
        if len(read) > 1 and read[0][0] <= self.engine.stop_t < read[1][0] - SILENT_S:
            n = len(read[0][1].split())
            if len(words) > n and part_of(read[0][1], " ".join(words[:n])):
                known = time.monotonic() - self.engine.stop_t < EARLY_S - 0.1  # else it would stop him a second time for that
                return [" ".join(words[:n])] * known + [" ".join(words[n:])]
        return [text]

    def on_transcript(self, piece: str) -> None:
        """GPT-Live tells what it hears piece by piece and never says when an utterance is over: a second of silence."""
        self._parts.append(piece)
        self.hearing("".join(self._parts))
        if self._pause_timer:
            self._pause_timer.cancel()
        self._pause_timer = asyncio.get_running_loop().call_later(1.0, self._utterance_done)
        log.info("transcript %r", piece)

    def _utterance_done(self) -> None:
        text, self._parts = "".join(self._parts), []
        self.heard(text)

    def on_live_delegation(self, text: str) -> None:
        """GPT-Live: Codex handles the request; we only run the switch reflex on it."""
        if (target := parse_switch(text)) is not None:
            self.switch_brain(target)

    def _replayed_stop(self) -> bool:
        """Are these words the held mic replayed around a stop the engine already acted on?"""
        now = time.monotonic()
        return now - self.engine.stop_t < 30 and (self.audio.replaying or now - self.audio.replay_done_t < 3)

    def switch_brain(self, target: str) -> None:
        if time.monotonic() - self.last_switch_t < 15:  # transcript and delegation of the same words
            return
        self.last_switch_t = time.monotonic()
        if target == "live":  # this service is live mode
            self.say("I am already here.")
            return
        log.info("switching brain to %s", target)
        self.say(f"Switching to {SWITCH_LABEL[target]}.")
        asyncio.get_running_loop().call_later(3.0, switch.request_switch, target)  # let it say so first

    def notice(self, text: str = "", aside: bool = False) -> None:
        """What he notices, for the voice. What is wrong with him goes along once somebody is there who can help."""
        if self.asleep and self.voice == "off":
            return
        if self.engine.someone_near(HERE_S):
            text, self.untold = "\n".join(filter(None, [text, *self.untold.values()])), {}
        if text:
            asyncio.create_task(self.live.notice(text, aside))

    def attention(self, verdict: Verdict, early: bool = False) -> None:
        asyncio.create_task(self.live.attention(verdict, early))

    # ---- what he says ----------------------------------------------------------------------------------------------

    def say(self, text: str) -> None:
        """Exactly this, in the best voice there is."""
        self.live.speak(text)

    def talks(self) -> bool:
        """Is anybody in the middle of a sentence, he or somebody else? While his servos are at work only words tell that."""
        speaks = time.monotonic() - self.words_t < SILENT_S if self._whirrs() else self.engine.hearing.speaking
        return self.audio.talking or self.audio.replaying or speaks

    async def pause(self, longest: float = 8.0, unless: Callable[[], bool] = lambda: False) -> bool:
        """Wait until nobody is in the middle of a sentence. He himself comes to an end, however long his story is: news that
        waited for 8 s cut off 10 of 28 (2026-12-24). False: somebody else talks on and on."""
        end = time.monotonic() + longest
        while self.talks() and time.monotonic() < end and not unless():
            await asyncio.sleep(0.05)
            if self.audio.talking:
                end = time.monotonic() + longest
        return not self.talks()

    async def say_when_up(self, text: str) -> bool:
        """For a voice that can only speak in a conversation: start one, and say it there."""
        if await self.wake("he has something to say", hold=False):
            await self.pause(15)  # held words first: GPT-Live would take them for somebody talking over it
            try:
                if await self.live.say_in_talk(text):
                    return True
            except Exception as e:
                log.warning("could not say %r: %s", text, e)
        return await self.say_local(text)

    async def say_local(self, text: str) -> bool:
        """Without the cloud: what he has recorded, or Piper."""
        if pcm := eleven.recorded(text):
            self.audio.speaker.say(pcm, eleven.OUT_RATE)
            return True
        if not local_models.allowed():  # Piper never loads
            log.warning("can't say %r: no cloud voice, and local models are off", text)
            return False
        if self.piper is None:
            self.piper = await asyncio.to_thread(Piper)
        self.audio.speaker.say(await asyncio.to_thread(self.piper.synth, text), self.piper.rate)
        return True

    def remind(self, promise: dict) -> bool:
        """For the mind (its own thread): say what he has promised to say. True when that is done: somebody has heard it.
        Nobody to be noticed: they are asleep or next door, and he calls again after 1, 3, 7, 15 and 31 minutes, as long as
        the mind asks him to. What comes again within the day he says once, and at night only to somebody who is up. Whom he
        is to wake he calls three times as often, and louder, until they do something: seeing them is no sign of that."""
        if countdown.ahead(promise):
            if promise["due"] > time.time():
                asyncio.run_coroutine_threadsafe(self._on_the_stroke(promise), self._loop).result()
                return True
            promise = {**promise, "does": countdown.parts(promise["does"])[1]}  # he was switched off then, or asked too late
        text, wake, which = promise["say"] or promise["text"], promise["wake"], promise["id"]
        often, does, found = 0 < when.step(promise["every"]) < 86400, promise["does"], ""
        if often and time.localtime().tm_hour not in DAY and not self.engine.someone_near(UP_S):
            return True
        if does.startswith(LOOKS_UP):  # "Tell me the weather every morning at eight"
            text, does, found = promise["say"], "", self._looks_up(which, does.removeprefix(LOOKS_UP))
        if does and not wake:
            return self._keeps(does, promise["say"], time.time() - promise["due"])
        if often:
            return self._call(f"{text} {found}".strip())
        now, (calls, said_t) = time.monotonic(), self.calls.get(which, (0, NEVER))
        if now - said_t > 3600:  # that was yesterday's
            calls = 0
        awake_s = min(max(HEARD_S, now - said_t if calls else 0), time.time() - promise["t"] - SET_S)
        here = self.engine.stirred(awake_s) if wake else self.engine.someone_near(HEARD_S)
        if here and calls and (wake or now - said_t < HEARD_S):
            del self.calls[which]
            return True
        if wake and self.asleep:  # whoever answers need not call him by his name
            self._loop.call_soon_threadsafe(self.wake_up, "he is to wake somebody")
        late = when.with_time(text, time.time()) if wake and time.time() - promise["due"] > LATE_S else ""
        if (calls and not here and now - said_t < (WAKE_S if wake else HEARD_S) * 2 ** (calls - 1)
                or not self._call(f"{late or text} {found}".strip(), min(LOUDEST, NORMAL + LOUDER * calls) if wake else 0,
                                  late and text)):
            return False
        if here:
            self.calls.pop(which, None)
        else:
            self.calls[which] = calls + 1, time.monotonic()
        if does and not (self.sound or (s := self.body_now()) and s.busy):  # "wake me with a song", and not twice at once
            self.does(does)
        self.rang = time.monotonic(), has_rung(f"{text} {found}".strip(), wake)
        if self.live.talk:
            self._loop.call_soon_threadsafe(self.notice, self.rang[1], True)
        return here

    def _looks_up(self, which: str, question: str) -> str:
        """What the web says to that now. While nobody seems to hear him he says the same again."""
        was, t, found = self.found
        if was != which or time.monotonic() - t > 3600:
            try:
                found = models.search(for_the_web(question) or question)
            except models.NoModel as e:
                log.warning("%s", e)
                found = f"I was to look something up for you now, but I can't reach the web. The question was: {question}"
            self.found = which, time.monotonic(), found
        return found

    def _keeps(self, does: str, say: str, late_s: float) -> bool:
        """ "Play the rain every evening at ten", "dance at five": he does it then, once, whoever is there. An hour late nobody
        wants it any more."""
        if late_s > (60 if PICTURE in does else 3600):
            return False
        began = time.monotonic()
        if say:
            self._call(say)
        if self.last_stop_t > began:
            return True
        why = self.does(does)
        self.rang = time.monotonic(), has_done(does, say, why)
        if self.live.talk:
            self._loop.call_soon_threadsafe(self.notice, self.rang[1], not why)
        return True

    async def _on_the_stroke(self, promise: dict) -> None:
        """He counts down to it, or has a wish for midnight, and does what comes after that. His mind has given it to him some
        seconds early."""
        (first, then), say, due = countdown.parts(promise["does"]), aloud(promise["say"]), promise["due"]
        self.look_up()  # nobody may have talked to him for hours, and with his head level his picture shows their legs
        if not await self._counts_down(first, say, due, lambda: any(
                n["id"] == promise["id"] for n in memory().notes(("promise",)))):
            return
        cuts, went, move = self.audio.speaker.cuts, {}, then.removeprefix(PICTURE).removeprefix(" then ")
        if then.startswith(PICTURE):
            await asyncio.sleep(max(0, self.counts_until - time.monotonic()))
            went[PICTURE] = await asyncio.to_thread(self._takes_picture)
        if move:
            await self.pause()  # a shout stops his body, and now everybody cheers
        elif countdown.WISH.search(say) and self.audio.speaker.cuts == cuts:
            with suppress(BodyError, OSError):  # his arms go up, if he stands there with nothing else to do
                await asyncio.to_thread(BodyClient().aside, "cheer")
        if self.audio.speaker.cuts > cuts:
            return
        if move:
            went[move] = await asyncio.to_thread(self.does, move)
        self.rang = time.monotonic(), has_counted(first, say, due, went)
        if self.live.talk:
            self.notice(self.rang[1], not any(went.values()))

    async def _counts_down(self, first: int, say: str, due: float, wanted: Callable[[], bool]) -> bool:
        """By the clock, whoever is talking or counts along: `say` comes at `due`, and "One." a second before it. False:
        somebody has stopped him, or it is not `wanted` any more when he is to begin."""
        live, audio, speaker = self.live, self.audio, self.audio.speaker

        def left() -> float:
            return due - time.time()
        self.ears_until, self.count_cut = max(self.ears_until, time.monotonic() + left()), False  # for a "stop"
        words = {n: f"{when.number(n).capitalize()}." for n in countdown.numbers(first)} | ({0: say} if say else {})
        few = asyncio.Semaphore(3)  # at once: ElevenLabs refuses twenty
        made = dict(zip(words, await asyncio.gather(*(self._sound(text, few) for text in words.values()))))
        words = {n: words[n] for n, pcm in made.items() if pcm and n < left() - 2 * SPEAKER_S}
        if not words:  # another voice than his own, or no network, and not recorded
            await asyncio.sleep(max(0, left()))
            if say:
                await live.say(say)
            return True
        await asyncio.sleep(max(0, left() - max(words) - BEFORE_IT_S))
        if not await asyncio.to_thread(wanted):  # "Wait, make it twenty seconds!"
            return False
        if live.talk and not audio.talking:
            live.talk.hush()  # what he answers now would be cut off at once
        await asyncio.sleep(max(0, left() - max(words) - 2 * SPEAKER_S))
        if audio.talking:
            if live.talk:
                live.talk.interrupted()
            speaker.cut()
        await asyncio.sleep(max(0, left() - max(words) - SPEAKER_S))
        text, sound = " ".join(words.values()), countdown.sound({max(words) - n: made[n] for n in words}, eleven.OUT_RATE)
        percent = speaker.percent if speaker.percent < NORMAL else max(speaker.percent, TO_ALL)
        self._then(0, None)
        self.over, audio.shut, cuts = [], False, speaker.cuts
        self.counts_until = time.monotonic() + len(sound) / eleven.OUT_RATE + SPEAKER_S
        if isinstance(live.talk, eleven.ElevenTalk):
            await live.talk.say(text, sound, percent)
        else:
            speaker.say(sound, eleven.OUT_RATE, percent)
            live.on_said(text)
        while left() > 0 and speaker.cuts == cuts:
            await asyncio.sleep(0.02)
        return speaker.cuts == cuts

    async def _sound(self, text: str, few: asyncio.Semaphore) -> bytes:
        """These words in his own voice, recorded or made now. Nothing when that is not to be had."""
        pcm, r = eleven.recorded(text), models.pick("voice")
        try:
            async with few:
                if not pcm and r and r.via == "eleven":
                    pcm = await asyncio.wait_for(self.live.account(r).sound(text), 3)
        except Exception as e:
            log.warning("no sound of %r: %s: %s", text, type(e).__name__, e)
        return pcm

    def does(self, what: str) -> str:
        """Begin something without a conversation, from another thread: a move, a song, or what he has taught himself, and what
        it takes ("rain seconds=600"). Why it does not work, or nothing."""
        name, _, how = what.partition(" ")
        if name == PICTURE:
            why = self._takes_picture()
            return self.does(then) or why if (then := how.removeprefix("then ")) else why
        try:
            if name == TUNE or name in SONG:
                got = {"ok": self.play_music(SONG.get(name, ""))[0] > 0, "why": "nobody would hear a \"stop\" beside it"}
            elif can := next((a for a in abilities.known() if a["name"] == name), None):
                got = abilities.do(name, values(how, can), wait_s=ABILITY_S)
            elif name in TURNS:
                got = dict(zip(("ok", "why"), turned(BodyClient(), name, degrees(int(how or 0)))))
            else:
                got = BodyClient().call_tool("act", {"move": name, "count": int(how or A_FEW.get(name, 1))})
        except (abilities.AbilityError, BodyError, OSError, ValueError) as e:
            got = {"ok": False, "why": str(e)}
        log.info("by himself: %s: %s", what, got)
        return "" if got["ok"] else why_not(got)

    def _takes_picture(self) -> str:
        """The one that he was to take now, with a click. What is on it he is told in a moment, if somebody talks with him. Why
        there is none, or nothing."""
        got = BodyClient().call_tool("see", {"eye": "head"})
        if got["ok"]:
            self.audio.speaker.say(countdown.click(eleven.OUT_RATE), eleven.OUT_RATE)
            if talk := self.live.talk:
                self._loop.call_soon_threadsafe(talk.has_taken, got)
            else:
                threading.Thread(target=keeps_picture, args=(got, ON_IT), daemon=True).start()
        return "" if got["ok"] else got["why"]

    def _call(self, text: str, percent: float = 0, or_else: str = "") -> bool:
        """Say it, from another thread, and at least this loud, or else what he has recorded. Without a voice not every two
        seconds anew."""
        if time.monotonic() < self.no_voice_until:
            return False
        speaker, was = self.audio.speaker, self.audio.speaker.percent
        speaker.percent = loud = max(was, percent)
        said = any(asyncio.run_coroutine_threadsafe(self.live.say(line), self._loop).result()
                   for line in (text, or_else) if line)
        if not said:
            self.no_voice_until = time.monotonic() + 60
        if speaker.percent == loud:
            speaker.percent = was
        return said

    # ---- the live voice: somebody talks and it is there, nobody does and it goes -------------------------------------

    def voice_awake(self) -> bool:
        return self.voice != "off" and self.mode == "live"

    def wake_voice(self, why: str) -> None:
        """The engine noticed somebody."""
        if self.mode != "live":
            return
        if self.asleep:
            if self._listens is None or self._listens.done():
                self._listens = asyncio.create_task(self._listen_for_name())
            return
        self.wakes += 1
        self.last_wake_t = time.monotonic()
        self.live._user_activity()  # someone is here: an autonomy session ends
        if self.voice == "starting":
            self.audio.start_hold()  # the start in progress replays it
        elif self.voice == "off":
            asyncio.create_task(self.wake(why))

    async def wake(self, why: str, hold: float = 2) -> bool:
        """Start a live voice (no-op if one is up). hold: replay the mic into it from so many seconds ago on, which is just
        before the speech onset, so "Teddy, wave" arrives whole. True once it hears the mic."""
        live = self.live
        if self.mode != "live":
            return False
        if self.voice == "on" and live.voice_on:
            return True
        if hold:
            self.audio.start_hold(hold)
        async with self._voice_lock:
            if self.voice == "on" and live.voice_on:
                self.audio.release_hold(**live.replay())
                return True
            if self.mode != "live":  # the local ears took over while we waited
                self.audio.drop_hold()
                return False
            self.voice, live.wake_reason, t0 = "starting", why, time.monotonic()
            log.info("waking the voice (%s)", why)
            models_ready()
            try:
                await asyncio.wait_for(live.start_voice(), VOICE_START_TIMEOUT_S)
            except Exception as e:
                log.warning("no live voice (%s): %s", why, e or type(e).__name__)
                self.voice = "off"
                await live.stop_voice()  # drops the hold too
                self.wake_failures += 1
                self.next_retry_t = time.monotonic() + min(60.0, 5.0 * 2 ** (self.wake_failures - 1))
                if self.wake_failures >= WAKE_FAILS_LOCAL and local_models.mode() == "fallback":
                    await self._go_local()
                elif (hold or self.last_wake_t >= t0 - 1.0) and time.monotonic() - self.last_cannot_t > CANNOT_EVERY_S:
                    self.last_cannot_t = time.monotonic()  # someone is talking to him: say why nothing comes
                    mend = await asyncio.to_thread(cut_off)  # it may be his own cable, and then they can help him
                    if not (mend and await self.say_local(mend)):
                        await self.say_local(eleven.CANNOT)
                return False
            if self.wake_failures:
                models.health.forget(t0)
            self.voice, self.wake_failures, self.new_until = "on", 0, NEVER
            self.news.clear()  # he knows it now
            if self.local_fallback:
                self.local_fallback = False
                log.info("the cloud voice is back: the local ears stand down")
            self.audio.release_hold(**live.replay())
            return True

    def volume(self, to: str = "", percent: float | None = None) -> dict:
        """How loud he talks and plays from now on, in percent. It lasts until somebody changes it, over a restart too."""
        was = self.audio.speaker.percent
        if percent is None:
            percent = {"softer": was * SOFTER, "louder": was / SOFTER, "whisper": WHISPER, "normal": NORMAL}.get(to, was)
        now = round(min(LOUDEST, max(SOFTEST, float(percent))))
        if now != was:
            log.info("he talks at %d percent now, before at %d", now, was)
            self.audio.speaker.percent = now
            jot(live_dir() / "volume.json", {"percent": now})
        return {"percent": now, "was": was}

    def fall_asleep(self) -> bool:
        """Until somebody calls him by his name, or writes to him, he does not listen, look, wander or speak up, unless he was
        asked to remind somebody. It costs nothing but some seconds of the second pair of ears whenever somebody talks.
        False: he has none, and would not hear his name."""
        if models.missing("eleven"):
            return False
        self.asleep = time.time()
        jot(live_dir() / "asleep.json", {"since": self.asleep})
        store.set_autonomy(run_now=False, wander_until=0, stop_at=self.asleep)
        bus.publish("errand", {"by": "sleep"}, src="voice")  # nor does he walk on after whoever he was following
        log.info("he sleeps until he is called")
        return True

    def wake_up(self, why: str) -> None:
        log.info("awake: %s", why)
        self.asleep = 0.0
        jot(live_dir() / "asleep.json", {})

    async def _listen_for_name(self) -> None:
        """He sleeps, and somebody talks. "Tony is asleep" does not wake him, so a name alone counts only before a pause."""
        t0, hearing, since = time.monotonic(), self.engine.hearing, time.strftime("%H:%M", time.localtime(self.asleep))

        def words(text: str, paused: bool) -> None:
            if self.asleep and wakes(text) and (paused or len(text.split()) > 3):
                self.wake_up(repr(text))
                self.wake_voice(f"somebody called you by your name. You slept since {since}")
        try:
            await eleven.read_along(self.audio, words, lambda: self.asleep and (
                hearing.speaking or time.monotonic() - max(t0, hearing.speech_t) < NAME_S))
        except Exception as e:
            log.warning("asleep, and nobody reads along (%s: %s)", type(e).__name__, e)

    def lately(self) -> str:
        """What he did and found out while nobody talked to him, for the beginning of a conversation."""
        away = self.live.shut_out and (f"{SHUT_OUT}. Claude does your deep thinking meanwhile. Wandering about and long tasks "
                                       "in the background have to wait.")
        rang = time.monotonic() - self.rang[0] < CALLED_S and self.rang[1]
        plays = self.sound and time.monotonic() < self.audio.speaker.tune_until and (
            f"What sounds in the room just now is you: you are playing {self.sound[2]}. \"Stop\" ends it.")
        looks = self.dream.about in WAY_TO and time.monotonic() < self.dream.until and (
            f"In your head you are looking for better steps ({self.dream.about}), because they have asked you to. When you "
            "are through with it you tell them by yourself.")
        found = {w["says"] for name, w in usual.walks().items() if name.startswith("new_")}
        to_try = found and f"In your head you have found how to {', and how to '.join(sorted(found))}. `practise` tries that."
        return " ".join(filter(None, [self.dreamed, to_try, looks, *self.news[-5:], away, rang, plays]))

    async def sleep_voice(self, why: str) -> None:
        async with self._voice_lock:
            if self.voice != "on":
                return
            self.voice = "off"
            log.info("voice disconnected (%s); the senses keep listening", why)
            await self.live.stop_voice()

    def voice_idle_s(self) -> float:
        """Seconds without a real exchange; speech that leads nowhere counts for at most HEARD_AWAKE_S."""
        core = self.live.last_activity()
        heard = max(self.live.heard_t(), self.engine.sound_t)
        return time.monotonic() - max(core, min(heard, core + HEARD_AWAKE_S))

    def _unheard_since(self) -> float:
        """The line to his voice has just broken. Has somebody talked since his last word, and he has not answered them, or done
        what they asked for? Then they need not say it twice."""
        ears, quiet_t, talk = self.engine.hearing, self.audio.voice_until, self.live.talk
        said = ears.segment or ears.last
        if not said or said.start < quiet_t or self.last_heard_t > said.start and not (talk and talk.to_somebody):
            return math.inf
        return max(quiet_t, time.monotonic() - UNHEARD_S)

    async def keep_voice(self) -> None:
        """Once a second: end a conversation nobody has, bring back one that dropped in the middle, prepare the next one,
        and try the cloud again while the local ears stand in."""
        ready_t, ready, dropped_t = NEVER, False, NEVER
        while True:
            await asyncio.sleep(1.0)
            live, now = self.live, time.monotonic()
            try:
                if ready and now < self.new_until:
                    self._says_he_hears()
                if self.voice == "starting":
                    continue
                if self.mode == "local":
                    if now >= self.next_retry_t:
                        self.next_retry_t, self.mode = now + RETRY_S, "live"
                        if not await self.wake("retry after the local fallback", hold=False):
                            self.mode = "local"
                    continue
                if self.voice == "on" and not live.voice_on:
                    self.voice, self.next_retry_t, self.reconnect, dropped_t = "off", NEVER, not self.asleep, now
                    self.unheard_t = self._unheard_since()
                    log.warning("the voice dropped%s", ", and somebody waits for an answer" * (self.unheard_t < now))
                    await live.stop_voice()
                if self.voice == "on" or not (live.busy() or self.voice_idle_s() < 20):
                    self.reconnect = False  # back, or not needed any more
                limit = TALK_IDLE_S if live.talk else VOICE_IDLE_S
                if self.voice == "off" and not self.reconnect and now - 1 > max(self.ears_until, self.counts_until):
                    self.look_up(False)  # not while he counts, nor when he takes the picture after it
                if (self.asleep and self.voice == "on" and min(time.time() - self.asleep, self.voice_idle_s()) > GOODNIGHT_S
                        and not self.talks() and not live.answering()):
                    await self.sleep_voice("he sleeps until he is called")
                if self.voice == "off":
                    if self.reconnect and now >= self.next_retry_t:
                        if now - dropped_t < OTHER_WAY_S and ports() and not way_out():
                            continue  # his cable is out, and his computer has not noticed it yet
                        ago = now - self.unheard_t
                        await self.wake("it dropped in the middle", hold=ago if 0 < ago < UNHEARD_S else 0)
                    elif now - ready_t > (READY_SOON_S if now < self.new_until and not ready else READY_EVERY_S):
                        was, ready_t, ready = ready, now, await live.get_ready()
                        if ready and not was and models.health.forget(now):
                            ready_t = NEVER  # and at once he finds out who fails for another reason
                elif (limit > 0 and self.senses and not live.busy() and not self.audio.sounds  # "faster", five minutes later
                      and not self.audio.replaying and self.voice_idle_s() > limit):
                    await self.sleep_voice(f"idle {limit:.0f} s")
            except Exception as e:
                log.warning("keeping the voice: %s: %s", type(e).__name__, e)

    def _says_he_hears(self) -> None:
        """Somebody has switched him on, and nobody can see when he begins to hear. So he says it, once, when he can answer,
        too: by day, or to whoever is up. Told to sleep, or in a conversation by then, he does not."""
        if self.audio.learned[0] and not self.audio.sounds:  # the hiss that teaches him the room is over
            self.new_until = NEVER
            if not self.asleep and (time.localtime().tm_hour in DAY or self.engine.someone_near(UP_S)):
                self.say(random.choice(AWAKE))

    async def keep_brain(self) -> None:
        """Codex, the deep brain: started again whenever it goes away. A voice of his own does not wait for it."""
        live = self.live
        while True:
            helpers: list[asyncio.Task] = []
            try:
                await live.start_brain()
                self.brain_failures = 0
                helpers = [asyncio.create_task(live.watchdog()), asyncio.create_task(live.watch_login()),
                           *([a] if (a := live.start_autonomy()) else [])]
                await live.closed.wait()
                log.warning("Codex went away: starting it again in %d s", RETRY_S)
            except Exception as e:
                self.brain_failures += 1
                log.warning("no deep brain (%s, %d in a row): next try in %d s", e, self.brain_failures, RETRY_S)
                if self.brain_failures >= 2 and local_models.mode() == "fallback" and not models.pick("voice"):
                    await self.say_local("I can't reach any of my minds, so I'm switching to the one I carry with me.")
                    switch.request_switch("local")
            for t in helpers:
                t.cancel()
            await live.shutdown()
            await live.close()
            await asyncio.sleep(RETRY_S)

    # ---- the senses --------------------------------------------------------------------------------------------------

    def start_senses(self) -> None:
        """Ears, touch and sight, all the time."""
        self.audio.open_listeners.append(self._hear)
        self.audio.mic_listeners.append(self.music.hear)
        self.senses = True
        loop = self._loop = asyncio.get_running_loop()
        bus.subscribe("felt", "moving", "moved", "stopped", "fell", "recovered", "dreamed", "dreaming", "practised",
                      "practising", "learned", "warn", "home", "seen", "built", "did", "broke", "skill_saved", "blocked",
                      on_event=lambda ev: loop.call_soon_threadsafe(self.on_event, ev))

    def on_event(self, ev: bus.Event) -> None:
        """What the body, the eyes and the house report."""
        text = str(ev.data.get("text") or "")
        if ev.src == "eyes":
            return  # our own look; the engine has seen to it
        if ev.topic in ("moving", "moved", "stopped", "fell"):
            self.play_along(ev)
            if self.live.talk:
                self.live.talk.body_says(ev)
        if ev.topic == "blocked" and self.live.talk:
            self.live.talk.blocked(str(ev.data.get("what") or "something"))
        if ev.topic in ("moving", "stopped", "blocked"):
            return
        if ev.topic == "skill_saved" or ev.topic == "dreamed" and ev.data.get("effect") == "dance":
            self.new_dance.set()
        if ev.topic == "skill_saved":
            return
        if ev.topic in ("built", "did", "broke"):
            self.about_himself(ev)
            return
        if ev.topic == "felt.hands":  # what he does himself, and nobody has touched him
            if self.live.talk:
                self.live.talk.feels(text)
            return
        if ev.topic == "felt.limb_moved" and self.live.talk:
            self.live.talk.touched()
        self.fell |= ev.topic == "fell"
        if ev.topic.startswith("felt.") and self.engine.on_felt(ev.topic.partition(".")[2], text):
            return
        if ev.topic in ("dreamed", "dreaming") and not self.live.talk:
            return self.about_dreams(ev)
        if ev.topic == "learned" and not self.live.talk:
            self.news.append(f'At {time.strftime("%H:%M")} you found out about yourself: "{text}"')
        if ev.topic == "warn":  # teddyd does not repeat itself often; watch_body tells it
            noticed = f'Noticed at {time.strftime("%H:%M")}, tell your human: "{text}"'
            self.untold[str(ev.data.get("kind") or text[:12])] = noticed
        else:
            self.live.happened(ev)

    def about_himself(self, ev: bus.Event, ended: object = None) -> None:
        """What has become of what he builds, and of what he has taught himself (docs/SELF.md). While nobody talks with him it
        waits for the next talk. That something is built he says at once to whoever is still there, and at night to nobody who
        lies still. ended: a talk that was over before he could tell it there."""
        name, talk = str(ev.data.get("ability") or ""), self.live.talk if self.live.talk is not ended else None
        says, why = str(ev.data.get("says") or ""), str(ev.data.get("why") or "")
        if ev.topic == "broke":  # one that watches for something breaks again and again
            if name in self.broken:
                return
            self.broken.add(name)
            says = f"What you have taught yourself, `{name}`, does not work just now: {why_not(ev.data)}."
            if talk:
                return talk.go(talk.tell(f"<senses>{says}</senses>", answer=False))
        elif talk:
            return talk.did(ev) if ev.topic == "did" else talk.built(ev)
        elif ev.topic == "did":
            says = f"You are through with `{name}`: {says or why or 'it is done'}"
        else:
            says, asks = says if ev.data.get("ok") else f"{says} {why}".strip(), ev.data.get("asks")
            return self._tells_later(f'What you were building, {ev.data.get("what")}', says,
                                     'When they say yes, call `build` with about_it "keep".' if asks else "")
        self.news.append(f'At {time.strftime("%H:%M")}: {says}')

    def about_dreams(self, ev: bus.Event) -> None:
        """Better steps take him longer than most talks do. When that is over by then, whoever has asked for them hears it all
        the same."""
        if not (self.dream.news(ev) and (way := WAY_TO.keys() & {ev.data.get("effect"), ev.data.get("about")})):
            return
        if ev.topic == "dreamed":
            quicker = f"{more:.0f} percent quicker" if (more := float(ev.data.get("value") or 0)) > 2 else "steadier"
            says = f"In my head I have found {ev.data.get('says')}. It is {quicker}. Shall I try it on the carpet?"
        else:
            says = "In my head I have found no better way yet. I will keep looking."
        self._tells_later(f"What you were looking for in your head, better steps ({way.pop()})", says,
                          "When they say yes, call `practise`." if ev.topic == "dreamed" else "")

    def _tells_later(self, what: str, says: str, then: str = "") -> None:
        """Nobody talks with him just now: he says it to whoever is still there, and has it for the next talk."""
        here = self.engine.someone_near if time.localtime().tm_hour in DAY else self.engine.stirred
        if near := here(HERE_S) and not self.asleep:
            asyncio.create_task(self.live.say(says))
        told = "You have told them." if near else "Nobody was there to hear it, so tell them."
        self.news.append(f'At {time.strftime("%H:%M")}: {what}: "{says}" {told} {then}'.strip())

    def play_along(self, ev: bus.Event) -> None:
        """Some dances have a tune, and some gestures a sound, and he plays it from where he is in the move until that is over.
        The microphone is as good as closed meanwhile, so he does it only while the second pair of ears hears a "stop"."""
        notes, move = None, str(ev.data.get("move"))
        if ev.topic == "moving" and self.reading:
            tune = self.tunes.get(move)
            notes = self.noises.get(re.sub(r"_[0-9]+$", "", move), ("", None))[1] if tune is None else tune  # drums_2, too
        self.in_silence = ev if ev.topic == "moving" and notes is None else None
        if notes is not None:
            notes = notes[round((time.monotonic() + SPEAKER_S - ev.mono) * OUT_RATE):]
            if tune is None and len(self._still_plays()):  # he drums in the rain
                self._plays(notes, self.sound[2], over=True)
            else:
                self.sound = None
                self.audio.speaker.play(notes)
        elif ev.topic in ("stopped", "fell"):
            self._end_sound()
        elif not self.sound:
            self.audio.speaker.end_tune()

    def _plays(self, sound: np.ndarray, what: str, over: bool = False) -> None:
        """Beside whatever he says and does, until it is over or somebody says stop. `over`: what plays already goes on."""
        if over and len(behind := self._still_plays()):
            both = np.zeros(max(len(sound), len(behind)), np.int32)
            both[:len(behind)] = behind
            both[:len(sound)] = both[:len(sound)] // 2 + sound
            what = self.sound[2] if len(behind) > len(sound) else what
            sound = both.clip(-32768, 32767).astype(np.int16)
            self.ears_until = max(self.ears_until, time.monotonic() + len(sound) / OUT_RATE)
        self.sound = sound, time.monotonic(), what
        self.audio.speaker.play(sound)

    def _still_plays(self) -> np.ndarray:
        """What is still to come of it."""
        return self.sound[0][round((time.monotonic() - self.sound[1]) * OUT_RATE):] if self.sound else np.zeros(0, np.int16)

    def _plays_on(self) -> None:
        """The line to the second pair of ears had broken, and he had fallen silent. A metronome is in time when it is back."""
        if len(rest := self._still_plays()):
            self.audio.speaker.play(rest)

    def _end_sound(self) -> None:
        self.sound, self.ears_until = None, NEVER
        self.audio.speaker.end_tune()

    def _second_ears(self, seconds: float) -> bool:
        """Would he hear a "stop" beside a sound that long? They come for it, also when nobody talks with him."""
        end = time.monotonic() + EARS_COME_S
        self.ears_until = end + seconds
        while not self.reading and time.monotonic() < end:
            time.sleep(0.05)
        if not self.reading:
            self.ears_until = NEVER
        return bool(self.reading)

    def play_sound(self, wav: str, by: str = "", over: bool = False) -> float:
        """What he has made himself (`abilities.play`), and how many seconds it lasts. Only something short while nobody
        would hear a "stop" beside it. `over`: heard over what plays already, which goes on."""
        with wave.open(wav) as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, w.getnchannels())[:, 0]
            sound = resample(pcm, w.getframerate(), OUT_RATE)
        if (seconds := len(sound) / OUT_RATE) > SHORT_S and not self._second_ears(seconds):
            raise RuntimeError("I play nothing that long while I would not hear anybody say stop")
        self._plays(sound, f"`{by}`" if by else "something", over)
        if seconds > LONG_S and (talk := self.live.talk):
            talk.in_the_background(by)
        return seconds

    def play_music(self, name: str = "") -> tuple[float, str]:
        """This song, or of all that he has the next one. How many seconds it takes and what it is: none if nobody would hear a
        "stop" beside it."""
        if not name:
            dances = [d for d in (*TUNES, *sorted(p.stem for p in self.tunes.folder.glob("dance_*.json")))
                      if self.tunes.get(d) is not None]
            names = [name for pair in itertools.zip_longest(songs.lately(), dances) for name in pair if name]
            name = names[self.played % len(names)]
            self.played += 1
        notes, what = (songs.song(name), f'"{songs.SONGS[name].says}"') if name in songs.SONGS else (
            self.tunes.get(name), "the tune of a dance of yours")
        if not self._second_ears(len(notes) / OUT_RATE):
            return 0.0, ""
        self._plays(notes, what)
        if name in songs.SONGS:
            sound, began, _ = self.sound
            self.box = songs.Box(Beat(60 / songs.SONGS[name].a_minute, began + SPEAKER_S),
                                 lambda: bool(self.sound) and self.sound[0] is sound and len(self._still_plays()) > 0)
        return len(notes) / OUT_RATE, what

    def what_plays(self) -> Ears | songs.Box:
        """For him to dance to: the song of his own music box, or whatever is to be heard in the room."""
        return self.box if self.box and self.box.plays() else self.music

    def _make_noises(self) -> None:
        from teddypi.abilities import sounds  # he may change that file while he talks, and his voice has to do without it then

        for move, (of, seconds) in sounds.GESTURES.items():
            if move not in self.noises:
                sound = resample((sounds.made(of, seconds) * 32767).astype(np.int16), sounds.RATE, OUT_RATE)
                self.noises[move] = of, sound

    async def write_tunes(self) -> None:
        """One takes a second, and by then its dance would have begun: so all of them now, and whatever is missing when he has
        made up another."""
        while True:
            self.new_dance.clear()
            t0 = time.monotonic()
            try:
                await asyncio.to_thread(self.tunes.write)
            except Exception:  # he dances that one in silence
                log.exception("a tune")
            if (took := time.monotonic() - t0) > 0.2:  # else there was nothing new
                log.info("tunes written in %.1f s", took)
                if self.in_silence:  # he dances already
                    self.play_along(self.in_silence)
            try:
                await asyncio.to_thread(self._make_noises)
            except Exception as e:  # until then he drums in silence
                log.info("no sounds for his gestures yet: %s", e)
            with suppress(TimeoutError):
                await asyncio.wait_for(self.new_dance.wait(), TUNES_EVERY_S)

    async def watch_body(self) -> None:
        head = ""
        while True:
            await asyncio.sleep(BODY_POLL_S)
            if s := self.body_now():
                self.fell &= s.tilt > UPRIGHT_DEG
                # asleep he listens for his name whenever there is a sound, and that opens nothing
                self.engine.on_body(s.busy, s.held, whirrs=not self.asleep and (not s.limp or str(s.head) != head))
                head = str(s.head)
            if self.untold and self.voice != "starting" and self.voice_idle_s() > 2:  # not into somebody's sentence
                self.notice()

    async def read_along(self) -> None:
        """A second pair of ears for the engine, while his body moves, while he plays and as long as an ElevenLabs conversation
        goes on. It has the words while they are still being said: "stop" counts at once, and words for somebody else are
        doubted before he answers them. The agent itself tells them only when the turn is over (GPT-Live and Google's voice
        do not wait), and a body that moves by itself may have no conversation at all."""
        needed_t, broke = NEVER, 0

        def needed() -> bool:
            nonlocal needed_t
            talk, now = self.live.talk, time.monotonic()
            if (self.engine.body_active() or self.engine.unsure_t > NEVER or (talk and talk.route.via == "eleven")
                    or now < self.ears_until):
                needed_t = now
            return now - needed_t < EARS_STAY_S

        def ready(yes: bool) -> None:
            # as long as it does, the engine lets words decide whether he goes on moving
            self.reading, self.read_t = yes, 0.0
            if yes:
                self._plays_on()
            else:
                self.audio.speaker.end_tune()

        while not models.missing("eleven"):
            await asyncio.sleep(BODY_POLL_S)
            if not needed():
                continue
            t0 = time.monotonic()
            try:
                await eleven.read_along(self.audio, self.reads, needed, ready)
            except Exception as e:
                broke = 1 if time.monotonic() - t0 > 10 else min(broke + 1, 7)
                log.warning("nobody reads along (%s: %s)", type(e).__name__, e)
                await asyncio.sleep(0.25 * 2 ** broke)  # 0.5 s, 1 s ... 32 s

    async def watch_dreams(self) -> None:
        """He dreams whenever nobody needs him, and does not notice it: asked what he had been doing, he said nothing."""
        lab = LabClient()
        while True:
            try:
                got = (await asyncio.to_thread(lab.dreams, time.time() - DREAMS_S))["lately"]
                new = [m for m in got["new"] if not OF_HIS.fullmatch(m["name"])]  # steps are not his before he has tried them
                last = "; ".join(f"{m['name']} ({m['says']})" for m in new[-3:])
                new = f"{len(new)} became moves of yours, the last: {last}." if last else "Nothing new came of it."
                self.dreamed = got["tried"] and (
                    f"In the last {DREAMS_S // 3600} hours you tried out {got['tried']:,} movements in your head, in the "
                    f"simulator. {new}")
            except Exception as e:
                log.debug("no word about his dreams: %s", e)
            await asyncio.sleep(DREAMS_EVERY_S)

    async def watch_eyes(self) -> None:
        """What changes in front of him costs nothing to notice; then a model looks what it is."""
        eye = Eye("head")
        while SIGHT_EVERY_S > 0:
            await asyncio.sleep(SIGHT_EVERY_S)
            if self.asleep:
                continue
            try:
                if not (frame := eye.latest()):
                    continue
                gray = frame.bgr[4::8, 4::8].mean(axis=2)
                why = self.engine.on_frame(gray, bool(frame.meta.get("head_moving")))
                route = models.pick("look")
                self.engine.look_gap_s = LOOK_GAP_S.get(route.via, 60) if route else 60
                if why and route:
                    stands = self.body_now()
                    seen = await asyncio.to_thread(look, frame.jpeg(), why)
                    seen.head_pan = float((frame.meta.get("head_deg") or {}).get("pan") or 0.0)
                    if self.engine.on_percept(seen):
                        what = max(self.engine.notices, key=self.engine.notices.get, default="")
                        bus.publish("seen", {"text": seen.summary, "what": what, "people": len(seen.people),
                                             "gesture": seen.gesture}, src="eyes")
                    around.noticed(stands, seen.people)
            except Exception as e:
                log.info("looking: %s: %s", type(e).__name__, e)

    # ---- the local ears (local models "fallback") ----------------------------------------------------------------------

    async def _go_local(self) -> None:
        """No cloud voice: on-device recognition (continuous, no wake word) and Piper take requests to the brain;
        keep_voice tries the cloud again every RETRY_S."""
        try:
            await self.start_local()
        except Exception as e:
            log.warning("local ears unavailable (%s): waiting for the cloud", e)
            return
        self.mode = "local"
        self.next_retry_t = time.monotonic() + RETRY_S
        if not self.local_fallback:  # a retry that failed again is no news
            self.local_fallback = True
            log.warning("no cloud voice after %d tries: local ears until there is one", self.wake_failures)
            await self.say_local("I can't reach my voice. I'm listening with my own ears for now.")

    async def start_local(self) -> None:
        if self.ears is not None:
            return
        if not local_models.allowed():
            raise RuntimeError("local models are off")
        from teddypi.companion.local_ears import LocalEars

        loop = asyncio.get_running_loop()
        self.ears = ears = await asyncio.to_thread(
            LocalEars, lambda text: loop.call_soon_threadsafe(self.heard_locally, text))
        todo: queue.Queue[np.ndarray] = queue.Queue(maxsize=100)
        buf = bytearray()

        def feed(chunk: bytes) -> None:  # in the event loop: batch to 0.1 s, recognise in a thread
            buf.extend(chunk)
            if len(buf) >= 3200:
                x = np.frombuffer(bytes(buf), np.int16).astype(np.float32) / 32768
                buf.clear()
                if (self.mode == "local" or self.local_fallback and self.voice != "on") and not todo.full():
                    todo.put_nowait(x)

        def recognise() -> None:
            while True:
                ears.feed(todo.get())

        threading.Thread(target=recognise, name="local-asr", daemon=True).start()
        self.audio.mic_listeners.append(feed)
        log.info("local ears ready")

    def heard_locally(self, text: str) -> None:
        """The engine judges it; the brain gets what was meant for him."""
        log.info("heard by the local ears: %r", text)
        if (target := parse_switch(text)) is not None:
            return self.switch_brain(target)
        verdict = self.engine.on_utterance(text, "local_asr")
        if verdict.stop:
            return
        if verdict.addressed == "no":
            log.info("not for him (%s): %r", verdict.note(), text)
        elif self.live.up:
            asyncio.create_task(self._ask_brain(text))
        else:
            self.say("I cannot reach my mind right now. Say, switch to local, for the small brain I carry with me.")

    async def _ask_brain(self, text: str) -> None:
        try:
            await self.live.send_text(text, "local_asr")
        except Exception as e:
            log.warning("local request %r failed: %s", text, e)
            await self.say_local("Sorry, my brain didn't get that.")

    # ---- the socket ----------------------------------------------------------------------------------------------------

    async def handle(self, msg: dict) -> dict:
        op = msg.get("op")
        if op == "say":
            return {"spoken": await self.live.say_soon(str(msg.get("text") or ""))}
        if op == "text":
            if self.asleep and (msg.get("source") != "phone_mic" or called(str(msg.get("text", "")))):
                self.wake_up("somebody wrote to him")
            return await self.live.send_text(str(msg.get("text", "")), str(msg.get("source", "typed")))
        if op == "volume":
            return self.volume(str(msg.get("to") or ""), msg.get("percent"))
        if op == "play":
            return {"seconds": round(await asyncio.to_thread(self.play_sound, str(msg["wav"]), str(msg.get("by") or ""),
                                                             bool(msg.get("over"))), 2)}
        if op == "tasks":
            return {"tasks": {k: {kk: vv for kk, vv in w.items() if kk not in ("started", "brief")}
                              for k, w in self.live.workers.items()}}
        if op == "status":
            return self.status()
        if op == "models":
            await asyncio.to_thread(accounts.look)
            return {"jobs": models.status(), "accounts": accounts.table()}
        if op == "ping":
            return {"pong": True}
        if op == "record":
            return await self._record(min(float(msg.get("seconds", 5)), 60.0), str(msg["path"]))
        if op == "inject":
            with wave.open(str(msg["wav"])) as w:
                pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, w.getnchannels())[:, 0]
                pcm = resample(pcm, w.getframerate(), MIC_RATE)
            self.audio.inject.extend(pcm.tobytes() + bytes(MIC_RATE))  # + 0.5 s of silence after it
            return {"seconds": round(len(pcm) / MIC_RATE, 2)}
        raise ValueError(f"unknown op {op!r}")

    async def _record(self, seconds: float, path: str) -> dict:
        got: list[bytes] = []
        self.audio.mic_listeners.append(got.append)
        try:
            await asyncio.sleep(seconds)
        finally:
            self.audio.mic_listeners.remove(got.append)
        pcm = np.frombuffer(b"".join(got), np.int16)
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(MIC_RATE)
            w.writeframes(pcm.tobytes())
        return {"seconds": round(len(pcm) / MIC_RATE, 2), "path": path,
                "rms": round(float(np.sqrt(np.mean(pcm.astype(np.float32) ** 2))) if len(pcm) else 0.0, 1)}

    def status(self) -> dict:
        a, live = self.audio, self.live
        return {"mode": self.mode, "session": self.voice, "asleep_since": self.asleep or None, "voice": live.voice_name,
                "deep_brain": live.up,
                "idle_s": round(self.voice_idle_s(), 1) if self.voice == "on" else None, "busy": live.busy(),
                "engaged": live.engaged(),  # his workshop waits for that alone: background tasks go on after a new start
                "wakes": self.wakes, "held_s": round(len(a.hold or ()) * CHUNK_S, 1),
                "replay": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in a.replay.items()},
                "mic_peaks": [int(np.abs(np.frombuffer(b, np.int16)).max(initial=0)) for b in list(a.ring)[-50::5]],
                "autonomy": live.autonomy.status() if live.autonomy else None, "local_models": local_models.mode(),
                "senses": self.senses, "companion": self.engine.status(), "spoken_s": round(a.speaker.spoken_s, 1),
                "mic_s": round(a.mic_chunks * CHUNK_S, 1), "sent_s": round(a.sent_chunks * CHUNK_S, 1)}

    async def client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async def answer(msg: dict) -> None:
            try:
                out = {"ok": True, **(await self.handle(msg))}
            except Exception as e:
                out = {"ok": False, "error": str(e)}
            if msg.get("rid") is not None:
                out["rid"] = msg["rid"]
            writer.write((json.dumps(out) + "\n").encode())

        async for line in reader:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            asyncio.create_task(answer(msg))  # a slow `text` (phone echo check) must not block other requests

    async def serve(self, path: str = "") -> None:
        path = path or str(sock())
        Path(path).unlink(missing_ok=True)
        server = await asyncio.start_unix_server(self.client, path=path)
        os.chmod(path, 0o666)
        log.info("listening on %s", path)
        async with server:
            await server.serve_forever()

    async def main(self) -> None:
        if local_models.local_only():  # local models "on": the offline agent is his brain, not this service
            log.warning("local models are 'on' (local only): starting the local agent instead of live mode")
            switch.request_switch("local")
            await asyncio.Event().wait()
        await self.audio.start()
        self.asleep = kept(live_dir() / "asleep.json", {}).get("since", 0.0)
        self.audio.speaker.percent = kept(live_dir() / "volume.json", {}).get("percent", NORMAL)
        self.start_senses()
        models_ready()
        Mind(self.remind).start()
        if self.live.was_restarted() and not self.asleep:
            self.say("I'm back.")
        await asyncio.gather(self.serve(), self.keep_brain(), self.keep_voice(), self.watch_body(), self.watch_eyes(),
                             self.watch_dreams(), self.read_along(), self.write_tunes())


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    overlay.follow("voice")
    asyncio.run(Hub().main())


if __name__ == "__main__":
    main()
