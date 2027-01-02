"""What do his sounds sound like? Made with his key. ElevenLabs' ears say what they hear, and Google's app on the plan, if it
can listen, says how well that fits. On Teddy, without a sound, and nothing goes over Google's key:

    cd /tmp/whom5 && set -a && . /home/pi/teddypi/.env && set +a
    PYTHONPATH=/tmp/whom5/src nice -n 10 /home/pi/teddypi/.venv/bin/python hear2.py [again]"""
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx2
import numpy as np

from teddypi.abilities import AbilityError, sounds
from teddypi.mind import models

HERE = Path("/tmp/whom5/user/abilities/sounds")
HERE.mkdir(parents=True, exist_ok=True)
sounds.folder = lambda: HERE  # his own folder stays as it is
ASK = ("This is a sound effect, played by a small robot. Do not use any tool. Answer in one line: first what is to be heard, in at "
       "most fifteen words, in the order in which it comes. Then a number from 0 (something else altogether) to 10 (exactly that): "
       "how well it fits this description: ")
MORE = {"a crackling fire": 0, "a dog barking": 0, "a cat meowing": 0, "a rooster crowing": 0, "a door bell": 0, "a scary noise": 0}


def wav(x: np.ndarray) -> bytes:
    with wave.open(to := io.BytesIO(), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sounds.RATE)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return to.getvalue()


def ears(x: np.ndarray) -> str:
    r = httpx2.post("https://api.elevenlabs.io/v1/speech-to-text", timeout=30, headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
                    data={"model_id": "scribe_v2", "tag_audio_events": "true", "language_code": "en"},
                    files={"file": ("sound.wav", wav(x), "audio/wav")})
    return repr(r.json()["text"]) if r.is_success else f"{r.status_code} {r.text[:120]}"


class App:
    """Google's app on the plan, one question each."""

    def __init__(self) -> None:
        self.p = subprocess.Popen([models.binary("agy"), "acp", "--disable-telemetry"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, cwd=tempfile.mkdtemp(prefix="hear-"), env=models.on_the_plan())
        self.n, self.said = 0, []
        threading.Timer(200, self.p.kill).start()
        can = self.call("initialize", protocolVersion=1, clientCapabilities={}, clientInfo={"name": "teddypi", "version": "1"})
        self.can = (can.get("agentCapabilities") or {}).get("promptCapabilities") or {}

    def tell(self, **line) -> None:
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0"} | line) + "\n")
        self.p.stdin.flush()

    def call(self, method: str, **params) -> dict:
        self.n += 1
        self.tell(id=self.n, method=method, params=params)
        for line in self.p.stdout:
            got = json.loads(line)
            if got.get("method") == "session/update":
                now = got["params"]["update"]
                if now["sessionUpdate"] == "agent_message_chunk":
                    self.said.append(now["content"].get("text") or "")
            elif "method" in got and "id" in got:  # it may do nothing but listen
                self.tell(id=got["id"], error={"code": -32601, "message": "there is no such thing here"})
            elif got.get("id") == self.n:
                if got.get("error"):
                    raise RuntimeError(str(got["error"])[:200])
                return got["result"]
        raise RuntimeError("it stopped")

    def hears(self, x: np.ndarray, of: str) -> str:
        self.said.clear()
        session = self.call("session/new", cwd=os.path.realpath(self.p.args and tempfile.mkdtemp(prefix="hear-")), mcpServers=[])["sessionId"]
        self.call("session/set_config_option", sessionId=session, configId="model", value="gemini-helium-low")
        self.call("session/prompt", sessionId=session, prompt=[
            {"type": "audio", "mimeType": "audio/wav", "data": base64.b64encode(wav(x)).decode()}, {"type": "text", "text": ASK + of}])
        return " ".join("".join(self.said).split())[:200]


def one(item: tuple[str, str, float]) -> tuple:
    name, of, seconds = item
    t0 = time.monotonic()
    try:
        x = sounds.made(of, seconds)
    except AbilityError as e:
        return name, of, None, str(e)
    took = time.monotonic() - t0
    quarters = [np.sqrt((b ** 2).mean()) for b in np.array_split(x, max(1, len(x) // 6000))]
    try:
        heard = ears(x)
    except Exception as e:
        heard = f"{type(e).__name__}: {str(e)[:120]}"
    return name, of, x, (f"made in {took:.2f} s, lasts {len(x) / sounds.RATE:.1f} of {seconds:g} s, loudness each quarter of a second "
                         f"{' '.join(f'{100 * q:.0f}' for q in quarters[:30])}; ears: {heard}")


# other words for those that did not fit: each twice, and what it is to be taken for
AGAIN = {"air_guitar a": ("a fast rock solo on a distorted electric guitar, many quick notes, no drums", 6, GUITAR := "a wild rock solo on an "
                          "electric guitar, going on for several seconds"),
         "air_guitar b": ("somebody shredding on an electric guitar, and one long ringing note at the end", 6, GUITAR),
         "drive a": ("a car is driven fast: the engine revs, shifts up through the gears, and the tires squeal in a bend", 6, CAR := "a car "
                     "being driven, with bends"),
         "drive b": ("a small car speeds along a winding road, the engine going up and down", 6, CAR),
         "swim a": ("front crawl in a swimming pool: steady splashing strokes, one after the other, close by", 6.5, POOL := "somebody "
                    "swimming, with several strokes one after the other"),
         "swim b": ("arms splashing into water again and again, a swimmer in a pool", 6.5, POOL)}
FITS = {name: what for name, (_, _, what) in AGAIN.items()} if "again" in sys.argv else {}
todo = [(n, *g[:2]) for n, g in AGAIN.items()] if FITS else [*((n, *g) for n, g in sounds.GESTURES.items()),
                                                            *((of, of, s) for of, s in MORE.items())]
with ThreadPoolExecutor(3) as pool:
    rows = list(pool.map(one, todo))
for name, _, _, text in rows:
    print(f"{name}: {text}", flush=True)
try:
    app = App()
    print("Google's app on the plan takes:", app.can, flush=True)
    if app.can.get("audio"):
        for name, of, x, _ in rows:
            if x is not None:
                t0 = time.monotonic()
                try:
                    print(f"{name}: {app.hears(x, FITS.get(name, of))} ({time.monotonic() - t0:.1f} s)", flush=True)
                except RuntimeError as e:
                    print(f"{name}: {e}", flush=True)
                    break
    app.p.kill()
except Exception as e:
    print("Google's app on the plan:", type(e).__name__, str(e)[:200])
