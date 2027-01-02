"""The first thing somebody says to him, before the line is open: how soon does he answer? He opens it 0.35 s after they begin, and
what they have said by then goes in at once. "read before": as soon as it is open the agent gets a line to be silent about, and so its
model has read the long instructions before it needs them. A second sentence shows whether he goes on as ever.
Real conversations with a test copy of the agent, his own code, the words from macOS' `say`. Nothing is heard and nothing moves.

    uv run python wip/warm.py FILE [N]       FILE: a signed address (wss://...), good for 15 minutes"""
import asyncio
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import numpy as np

sys.path[:0] = ["tools"]
import voice_check as vc  # noqa: E402

from teddypi.mind import models  # noqa: E402
from teddypi.voice.audio import MIC_RATE  # noqa: E402

N = int(sys.argv[2]) if len(sys.argv) > 2 else 10
URL = Path(sys.argv[1]).read_text().split()[0]
WARM = "<senses>Somebody has just begun to talk to you, and what they say has not reached you yet. Call `skip_turn`.</senses>"
LINES = ["Teddy, wave at me, please.", "Good morning, Teddy.", "Teddy, what do you think of rain?", "I had a long day at work.",
         "Teddy, take a bow.", "Teddy, how old are you?", "Hey Teddy, turn around.", "Teddy, tell me something nice.",
         "Are you still awake?", "Teddy, look to the left."]
VOICES = ("Samantha", "Daniel")
rows: list[dict] = []


def recorded(line: str, voice: str) -> np.ndarray:
    if sys.platform != "darwin":
        return (np.sin(np.arange(24000) / 8) * 3000).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        subprocess.run(["say", "-v", voice, "-o", f.name, "--file-format=WAVE", f"--data-format=LEI16@{MIC_RATE}", line], check=True)
        raw = Path(f.name).read_bytes()
    x = np.frombuffer(raw[raw.index(b"data") + 8:][:len(raw) // 2 * 2], np.int16)
    loud = np.flatnonzero(np.abs(x) > 500)
    return x[max(0, loud[0] - MIC_RATE // 20):loud[-1]]


async def one(way: str, i: int, sounds: dict) -> None:
    brain = vc.Brain()
    audio, speaker = brain.audio, brain.audio.speaker
    talk = vc.make(brain, next(r for r in models.routes("voice") if r.via == "eleven"), URL, None)
    prompt, opens, opened = talk.prompt, talk._open, []
    talk.prompt = lambda why="": f"({uuid.uuid4().hex})\n\n{prompt(why)}"  # nobody has asked this model the same just before

    async def _open(text: str) -> None:
        await opens(text)
        if way == "read before":
            await talk._send(type="user_message", text=WARM)
        opened.append(time.monotonic())
    talk._open = _open
    mic, voice = asyncio.create_task(vc.microphone(audio)), VOICES[i % 2]
    try:
        await asyncio.sleep(0.3)
        for nth, line in enumerate((LINES[i % len(LINES)], LINES[(i + 3) % len(LINES)])):
            brain.now, speaker.first, began = {}, 0.0, time.monotonic()
            audio.inject += sounds[voice, line].tobytes()
            if not nth:
                await asyncio.sleep(0.35)
                await talk.start()
            while audio.inject:
                await asyncio.sleep(0.005)
            end, now = time.monotonic(), brain.now
            while not talk.over.is_set():
                await asyncio.sleep(0.005)
                if not talk.calls and time.monotonic() > (speaker.until + 1.2 if speaker.first or "acts_t" in now else end + 9):
                    break
            signs = [t for t in (speaker.first, now.get("acts_t")) if t]
            rows.append({"way": way, "nth": nth, "line": line, "says": " ".join(now.get("said", ["(nothing)"])), "acts": now.get("acts"),
                         "sign": min(signs) - end if signs else None, "heard": now.get("heard"), "lasts": end - began,
                         "ready": opened[0] - end if opened else None})
            if talk.over.is_set():
                break
            await asyncio.sleep(0.3)
    except Exception as e:
        print(f"{way}, {i}: {type(e).__name__}: {str(e)[:200]}")
    mic.cancel()
    await asyncio.gather(mic, return_exceptions=True)
    await talk.close()


async def main() -> None:
    sounds = {(v, line): recorded(line, v) for v in VOICES for line in LINES}
    gate = asyncio.Semaphore(5)

    async def run(way: str, i: int) -> None:
        async with gate:
            await one(way, i, sounds)
    await asyncio.gather(*(run(way, i) for i in range(N) for way in ("as now", "read before")))
    for nth in (0, 1):
        for way in ("as now", "read before"):
            mine = [r for r in rows if (r["way"], r["nth"]) == (way, nth)]
            s = sorted(r["sign"] for r in mine if r["sign"] is not None)
            print(f"## {way}, {'first' if not nth else 'second'} sentence: {statistics.median(s):.2f} s (median of {len(s)} of {len(mine)}), "
                  f"{s[0]:.2f} to {s[-1]:.2f}" if s else f"## {way}: nothing")
            for r in mine:
                print(f"  {-1 if r['sign'] is None else r['sign']:5.2f} | {r['line']} | heard: {r['heard']} | {r['acts'] or ''} {r['says']}"
                      + (f" | open {r['ready']:+.2f} s from the end, they talk {r['lasts']:.2f} s" if not nth and r["ready"] else ""))


if __name__ == "__main__":
    asyncio.run(main())
