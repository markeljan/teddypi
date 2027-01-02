"""What his arms do while he talks: which word brings which small gesture, how soon the words behind a sign are known, and
which wave fits them. Real conversations held as text, no loudspeaker or body.

    uv run python wip/arms.py FILE [TALKS]     FILE: a signed address (wss://...), good for 15 minutes
"""
import asyncio
import collections
import json
import statistics
import sys
import time
from pathlib import Path

sys.path[:0] = ["tools"]
import voice_check as vc  # noqa: E402

from teddypi.mind import models  # noqa: E402
from teddypi.mind.memory import memory  # noqa: E402
from teddypi.teddyd.movebook import SHIPPED  # noqa: E402
from teddypi.voice.hands import RATHER, SIGNS  # noqa: E402

LINES = ["Tell me a short story about a very small kettle.", "Goodnight, Teddy.", "I'm back home.",
         "Everybody is here now, the whole family. Say hello to them.", "I am so nervous, I can hardly breathe.",
         "How do I boil an egg, step by step?", "See you tomorrow, Teddy.", "Tell me about the sea, in five sentences.",
         "Do you ever get bored with me?", "Tell me why the sky is blue.", "Hello, Teddy.", "What would you do on a rainy day?"]
NAMES = sorted(p.stem for p in SHIPPED.glob("talk_*.json"))
file = Path(sys.argv[1])
url = file.read_text().split()[0]
talks = int(sys.argv[2]) if len(sys.argv) > 2 else 3


async def one(rows):
    brain = vc.Brain()
    talk = vc.make(brain, next(r for r in models.routes("voice") if r.via == "eleven"), url, None)
    speaker, spells, now = brain.audio.speaker, talk._spells, {}

    def noted(letters):
        now["pieces"].append([round(time.monotonic() - now["t"], 2), "".join((letters or {}).get("chars", []))])
        spells(letters)

    def aside(move):
        at, words = time.monotonic(), talk.words
        n = min(range(len(words)), key=lambda i: abs(words[i][1] - at - 0.4)) if words else 0
        around = " ".join([w for w, _ in words[max(0, n - 1):n]] + [f"*{w}*" for w, _ in words[n:n + 1]] + [w for w, _ in words[n + 1:n + 2]])
        now["arms"].append([round(at - now["t"], 1), move, around, round(words[n][1] - at, 1) if words else None])
        return 2.3
    talk._spells, talk.body.aside, talk.body.asides = noted, aside, lambda: NAMES
    talk.body.act = lambda move, **kw: aside(move)
    mic = asyncio.create_task(vc.microphone(brain.audio))
    try:
        await talk.start()
        for line in LINES:
            now.clear()
            now.update(line=line, t=time.monotonic(), pieces=[], arms=[])
            t = now["t"]
            await talk.tell(line)
            while not talk.over.is_set():
                await asyncio.sleep(0.02)
                if not talk.calls and time.monotonic() > (speaker.until + 1.5 if speaker.until > t else t + 7):
                    break
            rows.append(dict(now, s=round(speaker.until - t, 1)))
            talk.row = (None, "", [])
    except Exception as e:
        rows.append({"error": f"{type(e).__name__}: {str(e)[:200]}"})
    mic.cancel()
    await asyncio.gather(mic, return_exceptions=True)
    await talk.close()


async def main():
    for note in vc.NOTES:
        memory().note(note)
    rows, t0 = [], time.monotonic()
    await asyncio.gather(*(one(rows) for _ in range(talks)))
    good = [r for r in rows if "error" not in r]
    print(f"{len(good)} answers in {time.monotonic() - t0:.0f} s; errors {[r['error'] for r in rows if 'error' in r]}")
    file.with_name("arms.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    soon = []
    for r in good:
        if (first := next((i for i, (_, s) in enumerate(r["pieces"]) if any(c in RATHER for c in s)), None)) is not None:
            t, piece = r["pieces"][first]
            soon.append([piece] + [(round(at - t, 2), len(s)) for at, s in r["pieces"][first + 1:first + 4]])
    print("the piece with a sign, and after how many seconds the next ones came with how many letters:", soon)
    gaps = [r["pieces"][1][0] - r["pieces"][0][0] for r in good if len(r["pieces"]) > 1]
    if gaps:
        print(f"second piece after the first: median {statistics.median(gaps):.2f} s, most {max(gaps):.2f}; letters in the first "
              f"three: {[[len(s) for _, s in r['pieces'][:3]] for r in good[:8]]}")
    small = collections.Counter(m.removeprefix("talk_") for r in good for _, m, *_ in r["arms"] if m.startswith("talk_"))
    print("small ones:", dict(small.most_common()))
    print("signs:", dict(collections.Counter(m for r in good for _, m, *_ in r["arms"] if not m.startswith("talk_"))))
    for line in LINES:
        print(line)
        for r in (r for r in good if r["line"] == line):
            text = "".join(s for _, s in r["pieces"])
            sign = next((c for c in text if c in SIGNS), "")
            print(f"   {r['s']} s {sign}{text[:60 if r['arms'] else 90]!r}: " + "; ".join(
                f"{at} {move.removeprefix('talk_')} ({around}, {lead})" for at, move, around, lead in r["arms"]))


if __name__ == "__main__":
    asyncio.run(main())
