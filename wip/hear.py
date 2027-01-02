"""What do his sounds sound like? Made with his key, and Google's quick model listens. On Teddy, without a sound:

    cd /tmp/whom5 && set -a && . /home/pi/teddypi/.env && . /etc/teddypi/gemini.env && set +a
    PYTHONPATH=/tmp/whom5/src nice -n 10 /home/pi/teddypi/.venv/bin/python hear.py"""
import io
import json
import os
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from google.genai import types

from teddypi.abilities import AbilityError, sounds
from teddypi.mind import accounts, models

HERE = Path("/tmp/whom5/user/abilities/sounds")
HERE.mkdir(parents=True, exist_ok=True)
sounds.folder = lambda: HERE  # his own folder stays as it is, his books for Google are the real ones
MODEL = "gemini-helium"
ASK = ("This is a sound effect, played by a small robot. Say in at most fifteen words what is to be heard, in the order in which it "
       "comes. Then say how well it fits each of these descriptions, from 0 (something else altogether) to 10 (exactly that): ")
MORE = {"a crackling fire": 0, "a dog barking": 0, "a cat meowing": 0, "a rooster crowing": 0, "a door bell": 0, "a scary noise": 0}


def wav(x: np.ndarray) -> bytes:
    with wave.open(to := io.BytesIO(), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sounds.RATE)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return to.getvalue()


def heard(x: np.ndarray, of: str) -> dict:
    schema = {"type": "object", "properties": {"heard": {"type": "string"}, "fits": {"type": "integer"}, "missing": {"type": "string"}},
              "required": ["heard", "fits", "missing"]}
    got = models._google(os.environ["GEMINI_API_KEY"]).models.generate_content(
        model=MODEL, contents=[types.Part.from_bytes(data=wav(x), mime_type="audio/wav"), ASK + of],
        config=types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=schema,
                                           http_options=types.HttpOptions(timeout=30000)))
    used = got.usage_metadata
    accounts.spend("gemini", MODEL, used.prompt_token_count, (used.candidates_token_count or 0) + (used.thoughts_token_count or 0))
    return json.loads(got.text)


def one(item: tuple[str, str, float]) -> str:
    name, of, seconds = item
    t0 = time.monotonic()
    try:
        x = sounds.made(of, seconds)
        took = time.monotonic() - t0
        quarters = [np.sqrt((b ** 2).mean()) for b in np.array_split(x, max(1, len(x) // 6000))]
        return (f"{name}: made in {took:.2f} s, lasts {len(x) / sounds.RATE:.1f} of {seconds:g} s, loudness each quarter of a second "
                f"{' '.join(f'{100 * q:.0f}' for q in quarters[:30])}; {heard(x, of)}")
    except AbilityError as e:
        return f"{name}: {e}"
    except Exception as e:
        return f"{name}: {type(e).__name__}: {str(e)[:200]}"


with ThreadPoolExecutor(3) as pool:
    for row in pool.map(one, [*((n, *g) for n, g in sounds.GESTURES.items()), *((of, of, s) for of, s in MORE.items())]):
        print(row, flush=True)
