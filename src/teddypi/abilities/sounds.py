"""Any sound there is: a lion, thunder, a steam train, rain. ElevenLabs makes it, and what he has made once he keeps."""

import contextlib
import io
import os
import re

import av
import httpx2
import numpy as np

from teddypi.abilities import AbilityError, ability, folder, play, wait

URL, MODEL, RATE = "https://api.elevenlabs.io/v1/sound-generation", "eleven_text_to_sound_v3", 24000
PIECE_S, LONGEST_S = 22, 600  # ElevenLabs makes half a minute at most. What is to last longer is one piece again and again ...
BLEND_S = 2  # ... each faded into the next
LOUD, PEAK = 0.25, 0.95  # the loudest moment of each is as loud as in his songs, a mouse like a thunderstorm
QUIET = 0.05  # ... of that nobody hears on his little speaker: after the lion's roar came eight seconds of it
KEPT = 100  # of up to 350 kB. The one that nobody has wanted for the longest time goes first
OVER_S = 15  # a door bell is heard over the rain, which goes on. The sea takes its place
# These gestures play something. His voice has the sounds made once and plays them along: what it is, and for how many seconds
GESTURES = {"air_guitar": ("a fast rock solo on a distorted electric guitar, many quick notes, no drums", 6),
            "drive": ("a car is driven fast: the engine revs, shifts up through the gears, and the tires squeal in a bend", 6),
            "drums": ("a drum roll on a snare drum, a short solo on a drum kit, and a cymbal crash at the end", 6),
            "flap_wings": ("a big bird flapping its wings and gliding through the wind", 5.5),
            "gorilla": ("a gorilla pounding its chest quickly, and grunting", 5.5),
            "kung_fu": ("a kung fu fight in an old film: whooshing punches, a shout, and a gong at the end", 6),
            "pose_archer": ("a wooden bow creaks as it is drawn, then the arrow flies off and hits wood", 4),
            "swim": ("arms splashing into water again and again, a swimmer in a pool", 6.5)}


def made(of: str, seconds: float = 0) -> np.ndarray:
    """This sound, for `play`: as long as it takes, or `seconds`, up to ten minutes. A new one takes some seconds to make."""
    file = folder() / f"{'-'.join(re.findall(r'[a-z0-9]+', of.lower()))[:80]}-{min(seconds, PIECE_S):g}.mp3"
    if not file.exists():
        part = file.with_suffix(".part")
        part.write_bytes(_from_elevenlabs(of, min(max(seconds, 0.5), PIECE_S) if seconds else None))
        part.replace(file)
        for old in sorted(folder().glob("*.mp3"), key=lambda f: f.stat().st_mtime)[:-KEPT]:
            old.unlink()
    with contextlib.suppress(OSError):
        os.utime(file)
    sound = _samples(file.read_bytes())
    bits = np.array_split(sound, max(1, len(sound) // (RATE // 4)))
    loud = np.array([np.sqrt((bit ** 2).mean()) for bit in bits]) + 1e-5
    first, last = np.flatnonzero(loud > QUIET * loud.max())[[0, -1]]
    sound = np.concatenate(bits[first:last + 1])
    sound *= min(LOUD / loud.max(), PEAK / max(float(np.abs(sound).max()), 1e-4))
    return _again_and_again(sound, seconds) if seconds > PIECE_S else sound


def _samples(mp3: bytes) -> np.ndarray:
    """An MP3 says itself whether it is in stereo. Without that, as bare samples, a rooster was a cow: twice as long, and an
    octave lower (2026-12-29)."""
    one = av.AudioResampler("flt", "mono", RATE)
    with av.open(io.BytesIO(mp3)) as f:
        return np.concatenate([part.to_ndarray()[0] for frame in (*f.decode(audio=0), None) for part in one.resample(frame)])


def _from_elevenlabs(of: str, seconds: float | None) -> bytes:
    try:
        r = httpx2.post(URL, params={"output_format": "mp3_44100_128"}, timeout=40,
                        headers={"xi-api-key": os.environ.get("ELEVENLABS_API_KEY", "")},
                        json={"text": of, "model_id": MODEL, "duration_seconds": seconds, "prompt_influence": 0.5})
    except httpx2.HTTPError as e:
        raise AbilityError("ElevenLabs, where I get my sounds, does not answer") from e
    if r.status_code in (401, 403):
        raise AbilityError("my key for ElevenLabs may not make sounds. It needs the permission for sound effects there")
    if r.is_error or len(r.content) < 1000:
        raise AbilityError(f"ElevenLabs would not make that sound ({r.status_code})")
    return r.content


def _again_and_again(piece: np.ndarray, seconds: float) -> np.ndarray:
    n, blend = round(seconds * RATE), min(BLEND_S * RATE, len(piece) // 3)
    fade = np.sin(np.linspace(0, np.pi / 2, blend, dtype=np.float32))
    piece[:blend] *= fade
    piece[-blend:] *= fade[::-1]
    out = np.zeros(n + len(piece), np.float32)
    for at in range(0, n, len(piece) - blend):
        out[at:at + len(piece)] += piece
    out[n - blend:n] *= fade[::-1]
    return out[:n]


@ability
def sound(of: str = "", seconds: float = 0) -> str:
    """Play any sound aloud: an animal, a moaning zombie, the weather, a machine, an instrument, a crowd. of: what is to be
    heard, in a few exact words, like "a lion roaring close by". seconds: 600 for what is to go on, like rain, or the sea
    while they read, else only if they say how long. To end one: `stop`."""
    if not (of := " ".join(of.split())):
        raise AbilityError("they have to say which sound")
    if not 0 <= seconds <= LONGEST_S:
        raise AbilityError(f"I can play a sound for up to {LONGEST_S // 60} minutes at a time")
    x = made(of, seconds)
    return f"That was the sound: {of}." if wait(play(x, RATE, over=len(x) < OVER_S * RATE)) else f"The sound has ended: {of}."
