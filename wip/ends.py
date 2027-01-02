"""Somebody says "Wait." in the middle of a story, and then "Go on, please.": does he go on where he was, and does he get to
the end of it? And does he leave it alone when they want something else? Real conversations held as text, with the clock of
his real voice. Nothing is heard and nothing moves.

    uv run python wip/ends.py FILE WAY [ROUNDS]     FILE: a signed address (wss://...), good for 15 minutes

WAY: A as it is | B the older words of the line | L how long a line may be that he is told in passing. Five stories in each
round: the second is followed by another question, the third is short, the fourth is interrupted twice, after the fifth
they have had enough."""
import asyncio
import difflib
import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ["TEDDYPI_RUN_DIR"] = tempfile.mkdtemp(prefix="teddy-", dir="/tmp")
sys.path[:0] = ["tools"]
import voice_check as vc  # noqa: E402

from teddypi.mind import models  # noqa: E402
from teddypi.voice import talk as T  # noqa: E402

file, way = Path(sys.argv[1]), sys.argv[2]
url = file.read_text().split()[0]
rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 3
TOPICS = ["the sea", "a train", "a snail", "an old clock", "a garden in winter", "a lighthouse", "a bear", "a red kite"]
if way == "B":
    T.ALL = T.BEGUN


def plain(text):
    return re.findall(r"[a-z0-9']+", text.lower())


async def one(rows, n):
    brain = vc.Brain()
    talk = vc.make(brain, next(r for r in models.routes("voice") if r.via == "eleven"), url, None)
    speaker, says, tell, texts, told = brain.audio.speaker, talk.says, talk.tell, [], []
    talk.says = lambda text: (texts.append(text.strip()), says(text))

    async def noted(text, answer=True, more="", **kw):
        if text.startswith("<senses>"):
            told.append(text)
        await tell(text, answer, more, **kw)
    talk.tell = noted
    mic = asyncio.create_task(vc.microphone(brain.audio))

    async def sounds(line, how):
        speaker.first, t = 0.0, time.monotonic()
        texts.clear()
        talk.heard(line)
        await how(line)
        while not speaker.first and time.monotonic() - t < 12:
            await asyncio.sleep(0.01)
        return round(speaker.first - t, 2) if speaker.first else None

    async def quiet(s):
        while time.monotonic() < speaker.until + s:
            await asyncio.sleep(0.02)

    async def waits(topic, story, **more):
        """He is interrupted, and has time to be told what was left."""
        told.clear()
        talk.interrupted()
        await sounds("Wait.", talk.stopped)
        waited = " / ".join(texts)
        await quiet(2.2)
        rows.append({"n": n, "topic": topic, "story": story, "rest": talk.rest, "waited": waited, "goes": [],
                     "known": [x for x in told if "ask you to go on" in x], **more})
        return rows[-1]

    async def asks(row, words, key="goes", s=None):
        row["after"] = await sounds(words, talk.tell)
        await (quiet(2.5) if s is None else asyncio.sleep(s))
        row[key] = list(texts)
    try:
        await talk.start()
        if way == "L":
            line = "The keeper of the lamp walked up the stairs again, and counted the steps as he went. "
            text = (line * 60)[:3900] + " And the word at the very end is marmalade."
            await talk.tell(f"<senses>This stands in your book: \"{text}\"</senses>", answer=False, about="rest")
            await asyncio.sleep(1)
            row = {"long": len(text)}
            await asks(row, "What is the word at the very end of what stands in your book?")
            rows.append(row)
            raise SystemExit
        for i in range(5):
            topic = TOPICS[(i + 3 * n) % len(TOPICS)]
            await sounds(f"Tell me a {'short' if i == 2 else 'long'} story about {topic}.", talk.tell)
            await asyncio.sleep((3.0, 5.0)[(i + n) % 2])
            story = "\n".join(texts)
            row = await waits(topic, story)
            if i == 1:
                await asks(row, "How much is seven times eight?", "else")
                await asks(row, "And now go on with the story, please.")
            elif i == 3:
                await asks(row, "Go on, please.", s=4)
                await asks(await waits(topic, story, again=True), "Go on.")
            elif i == 4:
                await asks(row, "Thank you, that is enough. Are you warm?", "else")
            else:
                await asks(row, "Go on, please.")
    except SystemExit:
        pass
    except Exception as e:
        rows.append({"error": f"{type(e).__name__}: {str(e)[:200]}"})
    mic.cancel()
    await asyncio.gather(mic, return_exceptions=True)
    await talk.close()


async def main():
    rows, t0 = [], time.monotonic()
    await asyncio.gather(*(one(rows, n) for n in range(rounds)))
    for r in rows:
        if "long" in r or "error" in r:
            print(r)
    good = [r for r in rows if "topic" in r]
    print(f"way {way}: {len(good)} times interrupted in {time.monotonic() - t0:.0f} s")
    for r in sorted(good, key=lambda r: r["n"]):
        went, rest = plain(" ".join(r["goes"])), plain(r["rest"])
        start = T.part_of(" ".join(rest[:6]), " ".join(went[:12]), 0.7) if rest else None
        end = T.part_of(" ".join(rest[-5:]), " ".join(went[-14:]), 0.7) if rest else None
        same = sum(m.size for m in difflib.SequenceMatcher(None, rest, went, False).get_matching_blocks())
        line = r["known"][-1] if r["known"] else "nothing"
        kind = next((k for k in ("ALL", "BEGUN", "BROKEN") if getattr(T, k)[1] in line), "?")
        head = f"[{r['n']}] {r['topic']}{' (a second time)' if r.get('again') else ''}: story {len(plain(r['story']))} words, left "
        print(f"{head}{len(rest)}, told {kind}; after {r.get('after')} s {len(went)} words, {same} of them those; START {start} END {end}")
        print(f"   WAIT {r['waited'][:120]!r}" + (f"  ELSE {' / '.join(r['else'])[:200]!r}" if "else" in r else ""))
        if r["goes"] and not (start and end and same > 0.9 * len(rest)):
            text = " / ".join(r["goes"])
            print(f"   LEFT {r['rest'][:90]!r} ... {r['rest'][-90:]!r}\n   GOES {text[:160]!r} ... {text[-160:]!r}")
    os._exit(0)


if __name__ == "__main__":
    asyncio.run(main())
