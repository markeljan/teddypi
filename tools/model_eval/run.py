"""Which model does which of Teddy's jobs best? All of them get the same questions, of which the answers are known.

    uv run python tools/model_eval/run.py draw FOLDER [--sets floor,find] [--coco DIR]     # the questions; needs the simulator
    uv run python tools/model_eval/run.py ask FOLDER claude:claude-sonnet-5-6:low gemini:gemini-helium:low@floor,find [--first 5]
    uv run python tools/model_eval/run.py table FOLDER                                     # what has come out so far

A route is via:model:effort as in mind/models.py, which also asks them, so a time is the one that Teddy would wait. Each route
has its questions one after the other, and the routes run side by side. What is answered already is not asked again. Whoever
runs this pays: a question to a plan uses it up a little, one to a key costs what the table says (--most 2 stops these at two
dollars). The questions can be drawn on one computer and asked on another: FOLDER has everything. Google's key is on Teddy
alone: on_him.sh asks its models there, and as long as somebody talks with him it waits.

Sets: floor (floor) · people (look) · find, alike, native, photo (point) · watch (decide) · desk (ask) · move (judge) · whom · note · search.
questions.py says what each of them is. `photo` and `people` are photographs: they need COCO's annotations_trainval2017.zip
unpacked in DIR. Whole jobs, with tools and an app around the model: jobs.py.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
from collections import defaultdict
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from teddypi.mind import accounts, models  # noqa: E402

THE_NEXT_S = 3.0  # between two questions to a `claude` that waits for them: he does not look all the time either
WAIT_S = 90
# dollars per million tokens read and written, where it is less than what accounts.py counts with
UNTIL_NEW_YEAR = {"gemini-robotics": (1, 5), "gemini-3.8-flash": (0.75, 3.75), "gemini-3.6-flash": (0.75, 3.75), "gemini-3.5-flash-lite": (0.3, 2.5)}
_mine = threading.local()  # what the answer that this thread waits for has cost


def price(model: str, read: float, wrote: float) -> float:
    per = next((p for name, p in (*UNTIL_NEW_YEAR.items(), *accounts.USD.items()) if model.startswith(name)), (0, 0))
    return ((read or 0) * per[0] + (wrote or 0) * per[1]) / 1e6


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def draw(folder: Path, sets: list[str], coco: Path | None) -> None:
    from teddypi.lab.sim import ensure_gl

    ensure_gl()  # before anything imports mujoco
    import questions

    questions.COCO = coco
    folder.mkdir(parents=True, exist_ok=True)
    kept = [r for r in rows(folder / "questions.jsonl") if r["set"] not in sets]
    for name in sets:
        make, job = questions.SETS[name]
        for k, q in enumerate(make()):
            files = []
            for i, picture in enumerate(q.images):
                files.append(f"{name}-{k:03}{'abc'[i] if len(q.images) > 1 else ''}.jpg")
                (folder / files[-1]).write_bytes(picture)
            if mask := q.truth.pop("mask", None):
                (folder / f"{name}-{k:03}.png").write_bytes(mask)
            kept.append({"set": name, "id": k, "job": job, "prompt": q.prompt, "system": q.system, "schema": q.schema, "images": files,
                         "about": q.about, "asks": q.asks, "truth": q.truth, "mask": bool(mask)})
        print(f"{name}: {sum(r['set'] == name for r in kept)} questions", flush=True)
    (folder / "questions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in kept))


# ---- asking ---------------------------------------------------------------------------------------------------------

def _count() -> None:
    """Note what each answer costs, and let Teddy's own books go on beside it."""
    spend, heard = accounts.spend, accounts.heard

    def spent(account: str, model: str, read: float, wrote: float, usd: float = 0.0) -> None:
        _mine.usd = getattr(_mine, "usd", 0.0) + usd + price(model, read, wrote)
        _mine.tokens = [a + int(b or 0) for a, b in zip(getattr(_mine, "tokens", (0, 0)), (read, wrote), strict=True)]
        spend(account, model, read, wrote, usd)

    def hears(line) -> None:
        if (b"total_cost_usd" if isinstance(line, bytes) else "total_cost_usd") in line:
            _mine.usd = getattr(_mine, "usd", 0.0) + (json.loads(line).get("total_cost_usd") or 0.0)
        heard(line)
    accounts.spend, accounts.heard = spent, hears


_looked, _look = [0.0], threading.Lock()


def quiet() -> None:
    """On Teddy himself: wait as long as somebody talks with him."""
    from teddypi.voice.client import VoiceClient

    with _look:
        while time.monotonic() - _looked[0] > 2:
            try:
                now = VoiceClient(timeout=3).status()
            except Exception:  # not on him, or his voice is off
                now = {"session": "off"}
            if now["session"] != "on" or (now["idle_s"] or 0) > 90:
                _looked[0] = time.monotonic()
            else:
                time.sleep(5)


def one(r: models.Route, q: dict, images: list[bytes]):
    """The answer, by the way in that Teddy would take."""
    if r.model.startswith("gemini-decision"):
        return models._decision(r, q["about"], q["asks"], images, WAIT_S)
    if not q["prompt"]:
        return models._guess(r, q["about"], q["asks"], images, WAIT_S)
    web = "web" if q["set"] == "search" else False
    quick = q["job"] in models.AT_ONCE and r.via == "claude" and not web  # the same rule as his own, in models.ask
    run = partial(models._at_once, q["job"]) if quick else models.RUNNERS[r.via]
    return run(r, q["prompt"], q["system"] or models.PLAIN, q["schema"], images, WAIT_S, web)


def ask(folder: Path, routes: list[tuple[models.Route, list[str]]], first: int, again: int, most: float) -> None:
    asked, done = rows(folder / "questions.jsonl"), defaultdict(int)
    for a in rows(folder / "answers.jsonl"):
        if "error" not in a:
            done[a["route"], a["set"], a["id"]] += 1
    lock, models._slots = threading.Lock(), threading.BoundedSemaphore(99)  # nobody has to wait for another route here
    models.ready, paid = (lambda job="look": None), [0.0]  # with the key
    _count()

    def go(r: models.Route, sets: list[str]) -> None:
        wrong = 0
        for q in asked:
            if q["set"] not in sets or q["id"] >= first or (r.model.startswith("gemini-decision") and not q["asks"]):
                continue
            images = [(folder / f).read_bytes() for f in q["images"]]
            for _ in range(again - done[str(r), q["set"], q["id"]]):
                quiet()
                if warm := q["job"] in models.AT_ONCE and r.via == "claude":
                    with models._Next.lock:
                        models._Next.waiting.setdefault(r, models._Next(r))
                    time.sleep(THE_NEXT_S)
                _mine.usd, _mine.tokens, row = 0.0, [0, 0], {"route": str(r), "set": q["set"], "id": q["id"]}
                t0 = time.monotonic()
                try:
                    said = one(r, q, images)
                    row |= {"said": said, "s": round(time.monotonic() - t0, 2)}
                    wrong = 0
                except Exception as e:
                    row |= {"error": f"{type(e).__name__}: {' '.join(str(e).split())[:300]}", "s": round(time.monotonic() - t0, 2)}
                    wrong += 1
                row |= {"usd": round(_mine.usd, 6), "tokens": _mine.tokens, "warm": warm}
                with lock, open(folder / "answers.jsonl", "a") as f:
                    f.write(json.dumps(row) + "\n")
                    paid[0] += _mine.usd * (r.via == "gemini")
                if wrong >= 4 or (r.via == "gemini" and paid[0] >= most):
                    print(f"{r}: given up at {q['set']} {q['id']}: {row.get('error') or f'${paid[0]:.2f} spent'}", flush=True)
                    return
                time.sleep(10 * wrong)  # it may only have been too many in a minute
        print(f"{r}: through", flush=True)

    them = [threading.Thread(target=go, args=(r, sets)) for r, sets in routes if not (why := models.missing(r.via)) or print(f"{r}: {why}")]
    for t in them:
        t.start()
    for t in them:
        t.join()
    for waiting in models._Next.waiting.values():
        waiting.close()


# ---- what came out --------------------------------------------------------------------------------------------------

def judged(folder: Path) -> list[dict]:
    """One row for each set and route."""
    import cv2
    import questions

    asked = {(q["set"], q["id"]): q for q in rows(folder / "questions.jsonl")}
    got, strange, masks = defaultdict(list), defaultdict(list), {}
    for a in rows(folder / "answers.jsonl"):
        q = asked.get((a["set"], a["id"]))
        if not q:
            continue
        if "error" in a:
            got[a["set"], a["route"]].append((a, None))
            continue
        if q["mask"] and (a["set"], a["id"]) not in masks:
            masks[a["set"], a["id"]] = (cv2.imread(str(folder / f"{a['set']}-{a['id']:03}.png"), cv2.IMREAD_GRAYSCALE) > 0).astype("uint8")
        try:
            mark = questions.right(a["set"], q["truth"], a["said"], masks.get((a["set"], a["id"])))
        except (KeyError, ValueError, TypeError, IndexError, AttributeError) as e:  # not what was asked for
            mark = questions.Mark(0)
            strange[a["set"], a["route"]].append(f"{type(e).__name__}: {e} in {str(a['said'])[:120]}")
        got[a["set"], a["route"]].append((a, mark))
    for (name, route), what in strange.items():
        print(f"{route}, {name}: {len(what)} answers that nobody can use, such as {what[0]}", file=sys.stderr)
    out = []
    for (name, route), them in got.items():
        good = [(a, m) for a, m in them if m]
        if not good:
            out.append({"set": name, "route": route, "n": 0, "errors": len(them)})
            continue
        took, offs = sorted(a["s"] for a, _ in good), [m.off for _, m in good if m.off is not None]
        out.append({"set": name, "route": route, "n": len(good), "errors": len({a["id"] for a, m in them if not m} - {a["id"] for a, _ in good}),
                    "right": round(100 * sum(m.ok for _, m in good) / len(good)), "bad": sum(m.bad for _, m in good),
                    "off": round(statistics.median(offs), 1) if offs else None, "s": round(statistics.median(took), 2),
                    "s90": took[int(0.9 * (len(took) - 1))], "usd_1000": round(1000 * sum(a["usd"] for a, _ in good) / len(good), 2)})
    order = list(questions.SETS)
    return sorted(out, key=lambda r: (order.index(r["set"]), -r.get("right", -1), r.get("s", 0)))


def table(folder: Path, as_json: bool) -> None:
    name = ""
    for r in judged(folder):
        if as_json:
            print(json.dumps(r))
            continue
        if r["set"] != name:
            name = r["set"]
            print(f"\n## {name}\n{'route':52} {'n':>4} {'right':>6} {'bad':>4} {'off':>6} {'median':>7} {'9 of 10':>8} {'$/1000':>7}  errors")
        if not r["n"]:
            print(f"{r['route']:52}    0{'':47}{r['errors']}")
            continue
        off = "" if r["off"] is None else r["off"]
        print(f"{r['route']:52} {r['n']:4} {r['right']:5}% {r['bad']:4} {off:>6} {r['s']:6.2f}s {r['s90']:7.2f}s {r['usd_1000']:7.2f}  {r['errors'] or ''}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["draw", "ask", "table"])
    p.add_argument("folder", type=Path)
    p.add_argument("routes", nargs="*")
    p.add_argument("--sets", default="")
    p.add_argument("--first", type=int, default=10_000, help="only so many questions of each set")
    p.add_argument("--again", type=int, default=1, help="each question so many times")
    p.add_argument("--most", type=float, default=2.0, help="dollars that the routes with a key may spend")
    p.add_argument("--coco", type=Path)
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    every = "floor,find,alike,native,watch,desk,move,whom,note,search" + (",photo,people" if args.coco or args.what != "draw" else "")
    sets = (args.sets or every).split(",")
    if args.what == "draw":
        draw(args.folder, sets, args.coco)
    elif args.what == "ask":
        them = [r.partition("@") for r in args.routes]
        ask(args.folder, [(models._routes(r)[0], its.split(",") if its else sets) for r, _, its in them], args.first, args.again, args.most)
    else:
        table(args.folder, args.json)


if __name__ == "__main__":
    main()
