"""Which words does his agent at ElevenLabs never take, although his second pair of ears reads them? The same words, softer and
softer over the hum of his fan, with the quiet that `no_more` sends. And what comes of it when he gets them in writing as well: does
he answer twice? Real conversations with the lab's copy of the agent, on Teddy, where the key is. Nothing is played, nothing moves:

    LAB=<that agent> PYTHONPATH=src python written.py soft:9:1 soft:5:4 written:5:1 both:9:1 ...

way (soft: only the quiet, written: 0.5 s later in writing, both: at the same time, forced: as soon as it is read), dB over the
noise, and how many times louder his agent gets it (0: both ears as his microphone brings a soft voice closer, `Closer`)."""
import asyncio
import base64
import collections
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx2
import numpy as np
from websockets.asyncio.client import connect

from teddypi.voice.audio import MIC_RATE, Closer
from teddypi.voice.eleven import API, EARS, EVENTS, HELD_S, QUIET_S, SPEECH

KEY = {"xi-api-key": os.environ.get("ELEVENLABS_API_KEY", "")}
VOICES = {"Roger": "CwhRBWXzGAHq8TQ4Fs17", "Jessica": "cgSgspJ2msm6clMCkdW9"}
LINES = ["Hello.", "Turn left.", "Play some drums.", "Yes.", "Turn ninety degrees to your left.", "Nice.", "Tell me how you are.",
         "No.", "I'm over here, on your left.", "Can you hear me?"]
NOISE = 105  # RMS of his quiet room, as his ears get it
PROMPT = "You are Teddy, a small robot bear. Whatever you hear, answer in two to five words. Use no tool."
PIECE_S, OUT_RATE = 0.06, 24000
TODO = [(way, float(snr), float(gain)) for way, snr, gain in (x.split(":") for x in sys.argv[1:])]
MORE = ["vad_score", "tentative_user_transcript"]  # what else it is to tell


def noise(seed: int, n: int) -> np.ndarray:
    x = np.fft.rfft(np.random.default_rng(seed).normal(0, 1, n))
    x *= 1 / (1 + np.linspace(0, 8, len(x)))
    x = np.fft.irfft(x, n)
    return x * NOISE / x.std()


def far(x: np.ndarray, snr: float) -> np.ndarray:
    """From across the room: with its echo, and so many dB over the noise."""
    n = int(0.4 * MIC_RATE)
    h = np.random.default_rng(7).standard_normal(n) * 10 ** (-3 * np.arange(n) / n)
    h *= (0.4 / (h ** 2).sum()) ** 0.5
    h[0] += 1
    m = len(x) + n
    y = np.fft.irfft(np.fft.rfft(x.astype(float), 2 * m) * np.fft.rfft(h, 2 * m))[:m]
    return y * NOISE * 10 ** (snr / 20) / (x[np.abs(x) > 300].astype(float) ** 2).mean() ** 0.5


async def speech(http, voice: str, line: str, few=asyncio.Semaphore(3)) -> np.ndarray:
    file = Path(tempfile.gettempdir()) / f"said-{hashlib.sha256(f'{voice} {line}'.encode()).hexdigest()[:16]}.npy"
    if not file.exists():
        async with few:
            r = await http.post(f"/v1/text-to-speech/{voice}", params={"output_format": f"pcm_{MIC_RATE}"},
                                json={"text": line, "model_id": SPEECH})
        r.raise_for_status()
        np.save(file, np.frombuffer(r.content[:len(r.content) & ~1], np.int16))
    x = np.load(file)
    loud = np.flatnonzero(np.abs(x) > 500)
    return x[max(0, loud[0] - MIC_RATE // 20):loud[-1]]


async def talk(http, name: str, way: str, snr: float, gain: float, lines: list[str], sounds: dict) -> list[str]:
    url = (await http.get("/v1/convai/conversation/get-signed-url", params={"agent_id": os.environ["LAB"]})).json()["signed_url"]
    how = urlencode({"model_id": EARS, "audio_format": f"pcm_{MIC_RATE}", "language_code": "en",
                     "commit_strategy": "vad", "vad_silence_threshold_secs": 0.3})
    got, told, until = [], [], 0.0
    says: collections.deque = collections.deque()
    async with connect(url, max_size=None, compression=None) as ws, connect(
            f"{API.replace('http', 'ws', 1)}/v1/speech-to-text/realtime?{how}", additional_headers=KEY, compression=None) as ears:
        await ws.send(json.dumps({"type": "conversation_initiation_client_data",
                                  "conversation_config_override": {"agent": {"prompt": {"prompt": PROMPT}}}}))

        async def reads() -> None:
            async for raw in ears:
                m = json.loads(raw)
                if m.get("error"):
                    got.append((time.monotonic(), "error", str(m["error"])[:80]))
                if text := (m.get("text") or "").strip():
                    got.append((time.monotonic(), "paused" if m["message_type"].startswith("committed") else "read", text))

        async def events() -> None:
            nonlocal until
            async for raw in ws:
                m = json.loads(raw)
                kind, ev = m.get("type"), next((v for k, v in m.items() if k != "type" and isinstance(v, dict)), {})
                now = time.monotonic()
                if kind == "ping":
                    await ws.send(json.dumps({"type": "pong", "event_id": ev["event_id"]}))
                elif kind == "audio":
                    until = max(until, now) + len(base64.b64decode(ev["audio_base_64"])) / 2 / OUT_RATE
                    got.append((now, kind, ev.get("event_id")))
                elif kind == "vad_score":
                    got.append((now, kind, float(ev["vad_score"])))
                else:
                    got.append((now, kind, ev.get("user_transcript") or ev.get("agent_response") or ev.get("tool_name") or str(ev)[:80]))

        async def microphone() -> None:
            n, hum, i, due = int(PIECE_S * MIC_RATE), noise(1, 20 * MIC_RATE), 0, time.monotonic()
            closer, for_ears = Closer(), Closer()
            while True:
                x = hum[i:i + n].copy()
                i = (i + n) % (len(hum) - n)
                if says:
                    piece = says.popleft()
                    x[:len(piece)] += piece
                open_, louder = (y.clip(-32768, 32767).astype(np.int16).tobytes() for y in (x, gain * x))
                if not gain:
                    louder = open_
                mine = bytes(2 * n) if time.monotonic() < until + 0.45 else louder  # he does not hear himself
                if not gain:
                    mine, open_ = closer(mine), for_ears(open_)
                await ws.send(json.dumps({"user_audio_chunk": base64.b64encode(mine).decode()}))
                await ears.send(json.dumps({"message_type": "input_audio_chunk", "commit": False, "sample_rate": MIC_RATE,
                                            "audio_base_64": base64.b64encode(open_).decode()}))
                due += PIECE_S
                await asyncio.sleep(max(0, due - time.monotonic()))

        tasks = [asyncio.create_task(t()) for t in (reads, events, microphone)]
        await asyncio.sleep(1.5)
        try:
            for line in lines:
                x, n = far(sounds[name, line], snr), int(PIECE_S * MIC_RATE)
                t0 = time.monotonic()
                says.extend(x[i:i + n] for i in range(0, len(x), n))
                end = t0 + len(sounds[name, line]) / MIC_RATE
                first = {}
                pushed = wrote = None
                while (now := time.monotonic()) < end + 7:
                    await asyncio.sleep(0.01)
                    for t, kind, _ in got:
                        if t > t0:
                            first.setdefault(kind, t)
                    taken, whole = first.get("user_transcript"), first.get("paused")
                    short = len(line.split()) < 3
                    if whole and not taken and not pushed and way != "forced" and now > whole + (0.6 if short else 0.4):
                        pushed = now
                        for _ in range(round((QUIET_S if short else HELD_S) * 2)):
                            await ws.send(json.dumps({"user_audio_chunk": base64.b64encode(bytes(MIC_RATE)).decode()}))
                    late = {"forced": whole, "both": pushed, "written": pushed and now > pushed + 0.5}.get(way)
                    if late and not taken and not wrote:
                        wrote = now
                        await ws.send(json.dumps({"type": "user_message", "text": line}))
                    if taken and not wrote and "audio" in first and now > max(until, first["audio"]) + 1.2:
                        break
                seen = [(t, k, v) for t, k, v in got if t > t0]

                def at(t):
                    return "-" if t is None else f"{t - end:.2f}"
                vad = max((v for t, k, v in seen if k == "vad_score"), default=None)
                rest = [f"{t - end:.1f} {k}{f' {v!r}' if isinstance(v, str) else ''}" for t, k, v in seen
                        if k in ("agent_response", "interruption", "agent_response_correction", "client_error", "error",
                                 "client_tool_call")]
                guess = [(t, v) for t, k, v in seen if k == "tentative_user_transcript"]
                taken, answers = [t for t, k, v in seen if k == "user_transcript"], {v for t, k, v in seen if k == "audio"}
                told.append(f"{way:<8}{snr:>3.0f} dB x{gain:<3.0f}{name:<8}{line:<36} read {at(first.get('paused')):>5}  quiet "
                            f"{at(pushed):>5}  in writing {at(wrote):>5}  he has it {' and '.join(map(at, taken)) or '-':>5}  "
                            f"answers {at(first.get('audio')):>5}{'' if len(answers) < 2 else f' {len(answers)} TIMES'}  "
                            f"vad {0 if vad is None else vad:.2f}  so far {at(guess[0][0]) if guess else '-'} "
                            f"{guess[-1][1] if guess else ''}\n         {'; '.join(rest)[:300]}")
                got.clear()
        except Exception as e:
            told.append(f"{way} {snr} dB {name}: {type(e).__name__}: {str(e)[:200]}")
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return told


async def main() -> None:
    async with httpx2.AsyncClient(base_url=API, headers=KEY, timeout=30) as http:
        for more in (["what else is there"], MORE, MORE[:1]):  # the first is refused, and that tells which there are
            r = await http.patch(f"/v1/convai/agents/{os.environ['LAB']}", json={
                "conversation_config": {"conversation": {"client_events": [*EVENTS, *more]}}})
            print("the lab's agent is to tell", *more, r.status_code, "" if r.is_success else r.text[:1500], flush=True)
            if r.is_success:
                break
        lines = LINES[:7]
        todo = [(name, *what) for what in TODO for name in VOICES]
        made = await asyncio.gather(*(speech(http, v, line) for v in VOICES.values() for line in lines))
        sounds = dict(zip(((name, line) for name in VOICES for line in lines), made))
        t0 = time.monotonic()
        for some in await asyncio.gather(*(talk(http, *what, lines, sounds) for what in todo), return_exceptions=True):
            print("\n".join(some) if isinstance(some, list) else f"{type(some).__name__}: {str(some)[:300]}", flush=True)
        print(f"{len(todo)} conversations in {time.monotonic() - t0:.0f} s")


if __name__ == "__main__":
    asyncio.run(main())
