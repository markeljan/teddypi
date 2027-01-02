"""The judge of whom something was said to (voice/whom.py), as it is in his voice, but without his voice and his body: Google's quick
model on his key, Claude on his plan. With the made-up talks of whom3.json, on Teddy's own computer:

    cd /tmp/whom5 && set -a && . /home/pi/teddypi/.env && . /etc/teddypi/gemini.env && set +a
    PYTHONPATH=/tmp/whom5/src nice -n 10 /home/pi/teddypi/.venv/bin/python whom5.py lines
    ... whom5.py talks new whom2,others,fresh      at the speed of speech. "old": Claude alone, as before

"!" is for him, "-" for somebody else, "T" is what he says himself."""
import asyncio
import collections
import json
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from teddypi.mind import models
from teddypi.voice import whom
from teddypi.voice.audio import NEVER

DATA = json.loads(Path(__file__).with_name("whom3.json").read_text())
QUICK = models.Route("gemini", "gemini-decision-2")
WORD_S, PAUSE_S = 0.33, 0.3
BEGINS_S = 0.35  # so long after he has the words he has begun to answer, if nothing keeps him from it


def talks(name: str) -> list[tuple[str, list[tuple[str, str]]]]:
    out = []
    for scene, text in DATA[name].items():
        out.append((scene, []))
        for line in text.strip().splitlines():
            if line[:1] == "[":
                out.append((scene, []))
            elif line[:1] in "!-T" and line[1:2] == " ":
                out[-1][1].append((line[0], line[2:]))
    return [t for t in out if t[1]]


class Talk:
    """As much of a conversation as the judge needs."""

    def __init__(self) -> None:
        self.cut_t, self.told, self.verdicts, self.tasks, self.t1 = NEVER, [], [], set(), NEVER
        self.brain = SimpleNamespace(lately_said=lambda: [])
        self.hub = SimpleNamespace(engine=SimpleNamespace(others_t=NEVER, seems_for_him=lambda *_: True), counts_until=NEVER)

    @property
    def came(self) -> bool:
        return time.monotonic() - self.t1 > BEGINS_S

    def go(self, work) -> None:
        t = asyncio.create_task(work)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    def doubt(self, yes) -> bool:
        self.told.append((time.monotonic(), yes))
        return True

    def whose(self, mine) -> None:
        self.verdicts.append((time.monotonic(), mine))

    def after_all(self) -> None:
        pass


async def lines() -> None:
    """Every line by itself, whole and as it is two words before its end: what does the quick one say?"""
    whom.round = float  # and not in whole percent
    sem, rows = asyncio.Semaphore(6), []

    async def one(name, mark, text, before) -> None:
        async with sem:
            got, words = [], text.split()
            for said in (text, " ".join(words[:-2]) + " ..." if len(words) >= 7 else ""):
                w = whom.Whom(Talk())
                w.quick = QUICK
                w.record.extend(before[-12:])
                got.append(await w._quickly(f"Heard: {said}") if said else None)
            rows.append((name, mark, text, *got))
    jobs = []
    for name in ("whom2", "others", "fresh"):
        for _, talk in talks(name):
            before: list[str] = []
            for mark, text in talk:
                if mark != "T":
                    jobs.append(one(name, mark, text, list(before)))
                before.append(f"{'Teddy' if mark == 'T' else 'Heard'}: {text}")
    await asyncio.gather(*jobs)
    limits = (2, 2.5, 3, 3.5, 4, 4.5, 5, 6, 8, 12, 20, 35, 50, 70)
    for k, what in ((3, "whole"), (4, "two words before the end")):
        for name in ("whom2", "others", "fresh", ""):
            him, them = ([r[k] for r in rows if r[1] == m and r[k] is not None and name in r[0]] for m in "!-")
            print(f"{what}, {name or 'all'}: {len(him)} for him, {len(them)} for others. Below N, for others/for him: " + ", ".join(
                f"{n}: {sum(x < n for x in them)}/{sum(x < n for x in him)}" for n in limits))
        print("  lowest for him: " + "; ".join(f"{r[k]:.1f} {r[2]!r}" for r in sorted(
            (r for r in rows if r[1] == "!" and r[k] is not None), key=lambda r: r[k])[:10]))
        print("  highest for others: " + "; ".join(f"{r[k]:.0f} {r[2]!r}" for r in sorted(
            (r for r in rows if r[1] == "-" and r[k] is not None), key=lambda r: -r[k])[:10]))


async def one_talk(way: str, name: str, scene: str, talk: list, count: collections.Counter) -> list[dict]:
    t = Talk()
    w, rows = whom.Whom(t), []
    if way == "old":
        async def nobody(*more):
            return None
        w._quickly = nobody
    t.go(w.open())
    await asyncio.sleep(1.5 if way == "new" else 4)
    for mark, text in talk:
        words = text.split()
        if mark == "T":
            w.note(f"Teddy: {text}")
            await asyncio.sleep(0.2 * len(words))
            continue
        t.told.clear(), t.verdicts.clear()
        for n in range(1, len(words) + 1):
            await asyncio.sleep(WORD_S)
            w.reads(" ".join(words[:n]).rstrip(".?!,"), False)
        end = time.monotonic()
        await asyncio.sleep(0.15)
        w.reads(text, True)
        await asyncio.sleep(PAUSE_S - 0.15)  # so soon ElevenLabs thinks that they have finished
        others, t.t1, began = w.others, time.monotonic(), None
        t1 = t.t1
        w.heard(text)
        while time.monotonic() < t1 + 3 and (w.mine is None or began is None or any(line.score is None for line in w.turn)):
            await asyncio.sleep(0.01)
            if began is None and t.came:
                began = w.mine is True
        known = time.monotonic()
        yes = next((x for x, mine in reversed(t.verdicts) if mine), t1)
        rows.append({"way": way, "set": name, "scene": scene, "mark": mark, "line": text, "others": others,
                     "mine": w.mine, "score": [line.score for line in w.turn], "known": round(known - end, 2),
                     "waited": 0 if began else round(yes - t1 - BEGINS_S, 2), "began": began and not w.mine,
                     "doubt": round(end - t.told[0][0], 2) if t.told and t.told[0][1] else None})
        await asyncio.sleep(0.5)
    count[f"{way} asked Claude"] += w.judge.asked if w.judge else 0
    count[f"{way} had Claude"] += bool(w.judge)
    count[f"{way} talks"] += 1
    w.close()
    for x in list(t.tasks):
        x.cancel()
    return rows


def spread(xs: list[float]) -> str:
    xs = sorted(xs)
    return f"{statistics.median(xs):.2f}, 9 of 10 below {xs[int(0.9 * len(xs))]:.2f}, worst {xs[-1]:.2f}" if xs else "-"


async def conversations(way: str, names: list[str], at_once: int = 4) -> None:
    count, sem, t0 = collections.Counter(), asyncio.Semaphore(at_once), time.monotonic()
    decide = models.decide

    def counted(*a, **k):
        t = time.monotonic()
        try:
            return decide(*a, **k)
        finally:
            took.append(time.monotonic() - t)
    took: list[float] = []
    models.decide = counted

    async def one(name, scene, talk):
        async with sem:
            return await one_talk(way, name, scene, talk, count)
    rows = sum(await asyncio.gather(*(one(name, scene, talk) for name in names for scene, talk in talks(name))), [])
    Path(__file__).with_name(f"talks-{way}.json").write_text(json.dumps(rows, indent=1))
    him, them = ([r for r in rows if r["mark"] == m] for m in "!-")
    print(f"## {way}, {'+'.join(names)}: {len(rows)} lines in {time.monotonic() - t0:.0f} s; {dict(count)}; the quick one asked "
          f"{len(took)} times: {spread(took)}")
    print(f"for him {len(him)}: taken for others {sum(not r['mine'] for r in him)}; his answer waited: "
          f"{spread([r['waited'] for r in him])}; more than 0.1 s: {sum(r['waited'] > 0.1 for r in him)}")
    print(f"for others {len(them)}: silent {sum(not r['mine'] for r in them)}, of these before he could begin "
          f"{sum(not r['mine'] and not r['began'] for r in them)}, knew it before their last word {sum(r['doubt'] is not None for r in them)}")
    for title, some in (("known after the last word, for him", him), ("... for others", them)):
        print(f"{title}: {spread([r['known'] for r in some])}")
    print("taken away from him:", [(r["scene"], r["line"], r["score"]) for r in him if not r["mine"]])
    print("taken for his:", [(r["scene"], r["line"], r["score"]) for r in them if r["mine"]])


if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
    if sys.argv[1] == "lines":
        asyncio.run(lines())
    else:
        asyncio.run(conversations(sys.argv[2], sys.argv[3].split(",")))
