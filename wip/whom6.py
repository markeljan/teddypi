"""Is a verdict from several questions at once better than from one? Google's quick model gets them in one request, about every
line of whom3.json, whole and as it is two words before its end. On Teddy, like whom5.py:

    ... whom6.py ask        asks (440 requests, some cents) and keeps the answers in whom6.out.json
    ... whom6.py [look]     what they are worth, one by one and together

"!" is for him, "-" for somebody else."""
import asyncio
import itertools
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from teddypi.mind import models, soul  # noqa: E402
from teddypi.voice import whom  # noqa: E402
from whom5 import QUICK, talks  # noqa: E402

OUT = Path(__file__).with_name("whom6.out.json")
HIM, OTHERS = whom.WHOSE["teddy"], whom.WHOSE["others"]
WAYS = {
    "two": {"teddy": HIM, "others": OTHERS},
    "turned": {"others": OTHERS, "teddy": HIM},
    "three": {"teddy": HIM, "person": "The last line is said to another person in the room, or it is about Teddy.",
              "far": "The last line is said into a phone or in a video call, or a television says it."},
    "turned3": {"far": "The last line is said into a phone or in a video call, or a television says it.",
                "person": "The last line is said to another person in the room, or it is about Teddy.", "teddy": HIM},
    "him": "Was the last line said to Teddy, and not to somebody else, into a phone or on television?",
    "alone": "Is Teddy the one that this person is talking with at the moment?",
    "not": "Was the last line said to somebody else than Teddy?",
}
SETS = ("whom2", "others", "fresh")


async def ask() -> None:
    sem, rows = asyncio.Semaphore(8), []
    rules = soul.role("whom").rpartition("\n")[0]

    async def one(name, mark, text, before) -> None:
        words = text.split()
        async with sem:
            for k, said in enumerate((text, " ".join(words[:-2]) + " ..." if len(words) >= 7 else "")):
                if said:
                    about = "\n".join([rules, "", whom.LINES, "", *before[-12:], f"Heard: {said}"])
                    got = await asyncio.to_thread(models.decide, about, WAYS, timeout=6, by=QUICK)
                    row = {n: got[n] if isinstance(got[n], float) else got[n]["teddy"] for n in WAYS}
                    rows.append([name, mark, text, k, {**row, "not": 1 - row["not"]}])
    jobs = []
    for name in SETS:
        for _, talk in talks(name):
            before: list[str] = []
            for mark, text in talk:
                if mark != "T":
                    jobs.append(one(name, mark, text, list(before)))
                before.append(f"{'Teddy' if mark == 'T' else 'Heard'}: {text}")
    await asyncio.gather(*jobs)
    OUT.write_text(json.dumps(rows))
    print(len(rows), "answers")


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def fit(x: np.ndarray, y: np.ndarray, pull: float = 1.0) -> np.ndarray:
    """Logistic regression, its weights pulled to 0."""
    x, w = np.c_[x, np.ones(len(x))], np.zeros(x.shape[1] + 1)
    for _ in range(50):
        p = 1 / (1 + np.exp(-x @ w))
        reg = np.diag([pull] * (x.shape[1] - 1) + [0.0])
        w -= np.linalg.solve(x.T @ (x * (p * (1 - p))[:, None]) + reg + 1e-9 * np.eye(len(w)), x.T @ (p - y) + reg @ w)
    return w


def worth(score: np.ndarray, him: np.ndarray) -> str:
    """For others below the one for him that is the lowest, the second lowest, ...: the more the better. And the whole order."""
    a, b = np.sort(score[him]), score[~him]
    auc = np.mean([(b < s).mean() + (b == s).mean() / 2 for s in a])
    return f"{auc:.4f}  " + " ".join(f"{(b < a[k]).sum():4}" for k in (0, 1, 2, 4, 7)) + f"  of {len(b)}; for him above the highest for others but 0, 2, 5: " + (
        " ".join(f"{(a > np.sort(b)[-1 - k]).sum():4}" for k in (0, 2, 5))) + f"  of {len(a)}"


def look() -> None:
    rows = json.loads(OUT.read_text())
    for k, what in ((0, "whole lines"), (1, "two words before the end")):
        some = [r for r in rows if r[3] == k]
        him, sets = np.array([r[1] == "!" for r in some]), np.array([r[0] for r in some])
        x = {n: logit(np.array([r[4][n] for r in some])) for n in WAYS}
        print(f"## {what}: right order; for others below the lowest for him but 0, 1, 2, 4, 7")
        for n in WAYS:
            print(f"{n:28}", worth(x[n], him))
        together = [c for m in (2, 3, 4) for c in itertools.combinations(WAYS, m)] + [tuple(WAYS)]
        ranked = sorted(together, key=lambda c: -np.mean([(np.mean([x[n] for n in c], 0)[~him] < s).mean() for s in np.mean([x[n] for n in c], 0)[him]]))
        for c in [*ranked[:8], ("two", "turned"), ("two", "turned", "him")]:
            print(f"{'+'.join(c):28}", worth(np.mean([x[n] for n in c], 0), him))
        for c in (("two",), ("two", "turned"), ranked[0], tuple(WAYS)):  # weights from two of the sets, for the third
            out, xx = np.zeros(len(some)), np.stack([x[n] for n in c], 1)
            for s in SETS:
                w = fit(xx[sets != s], him[sets != s].astype(float))
                out[sets == s] = np.c_[xx[sets == s], np.ones((sets == s).sum())] @ w
            p = 1 / (1 + np.exp(-out))
            print(f"weighed, {'+'.join(c)}: loss {-np.mean(np.log(np.where(him, p, 1 - p))):.3f}; ", worth(out, him))
            print("    below 5 / 10 / 20 / 50 %, for others/for him: " + ", ".join(f"{(p[~him] < t).sum()}/{(p[him] < t).sum()}" for t in (0.05, 0.1, 0.2, 0.5)))
        two = np.array([100 * r[4]["two"] for r in some])
        print("two alone, below 5/20/50: " + ", ".join(f"{(two[~him] < t).sum()}/{(two[him] < t).sum()}" for t in (5, 20, 50)))


if __name__ == "__main__":
    if sys.argv[1:] == ["ask"]:
        asyncio.run(ask())
    look()
