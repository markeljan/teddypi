"""What he knows about how he works: his own papers, what his code says about itself, and how he is set now.

    from teddypi.mind import myself
    myself.how(question)             # the passages that say it, in a few ms
    myself.how(question, code=True)  # also the places in his code

No model is asked: whoever talks for him reads the passages and says it in his own words. docs/HOW_I_WORK.md has the
answers to what people ask, in words that can be said aloud, so it comes first.
"""

from __future__ import annotations

import bisect
import functools
import math
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from teddypi.core import settings
from teddypi.mind.memory import _forms, _stem, words

ROOT = Path(__file__).parents[3]  # his repository
PLAIN = "docs/HOW_I_WORK.md"
PAPERS = ("docs/*.md", "CLAUDE.md", "AGENTS.md", "src/teddypi/*/AGENTS.md")
NOT_HIM = {"LIVE_MODE_SPEC.md", "ROADMAP.md", "ACCEPTANCE.md", "CORTEX.md", "BODY_EXPERIMENTS.md"}  # what was, or is to come
PIECE = 700  # characters: so much of a passage says what it says
FITS = 0.45  # of the question has to be in a plain answer, or it is not the answer
ASLEEP = tuple(f"src/teddypi/{part.replace('.', '/')}" for part in settings.ASLEEP)  # what hardly ever runs is hardly ever meant
# Words that say nothing about what is asked
EMPTY = frozenset("""a about all am an and any are as at be been being but by can could did do does doing done either
ever explain for from had happen has have he her him himself his how i if in into is it its just kind like may me mean
might my myself not of on or our please really robot say shall should so some somebody someone something teddy tell
than that the their them then there these they thing this those to teddy teddypi us use very was way we were what when
where which while who whom why will with work would you your yours yourself""".split())
# ... and these say a little, which counts where a question has hardly anything else: "How do you know where you are?"
WEAK = {"know": 0.3, "when": 0.3, "why": 0.3, "where": 0.5, "who": 0.5}
CALLED = {"hey", "teddy", "tony", "please"}  # "Teddy, where are you?"


@dataclass(frozen=True)
class Passage:
    where: str  # "docs/CORE.md: Reflexes", or "src/teddypi/teddyd/senses.py:120 Senses.falling"
    text: str
    counts: Counter
    size: int
    head: frozenset[str]  # what its heading is about
    also: str = ""  # other words that people ask it with, and whole questions


def _measured(cells: list[str]) -> bool:
    """A row of numbers: it says how well something went, not how it works."""
    return sum(any(c.isdigit() for c in cell) for cell in cells) > len(cells) / 2


def _pieces(text: str) -> Iterator[tuple[str, str]]:
    """A paper in pieces with the headings above each: a paragraph, a point of a list, a row of a table."""
    heads: list[str] = []
    piece: list[str] = []
    columns: list[str] = []
    fence = False

    def done() -> Iterator[tuple[str, str]]:
        if piece:
            yield " / ".join(heads), " ".join(" ".join(piece).split())
            piece.clear()
    for line in [*text.splitlines(), ""]:
        if line.lstrip().startswith("```"):
            fence = not fence
            yield from done()
        elif fence:
            continue
        elif m := re.match(r"(#+) +(.*)", line):
            yield from done()
            heads[len(m[1]) - 1:] = [m[2].strip(" #")]
        elif line.startswith("|"):
            yield from done()
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not columns:
                columns = cells
            elif any(set(c) - set("-: ") for c in cells) and not _measured(cells[1:]):
                yield " / ".join(heads), "; ".join(f"{c}: {v}" if c else v for c, v in zip(columns, cells, strict=False) if v)
        elif not line.strip():
            yield from done()
            columns = []
        else:
            if re.match(r"(?:[-*]|\d+\.) ", line) or len(" ".join(piece)) > PIECE and re.match(r"\s*(?:[-*]|\d+\.) ", line):
                yield from done()
            piece.append(line)


_DOC = re.compile(r'^([ \t]*)(?:async )?(?:def|class) (\w+)(?:[^"\n]|\n(?!\s*\n))*?:\n[ \t]+r?"""(.+?)"""', re.S | re.M)
_OUTSIDE = re.compile(r"^(?:async )?(?:def|class) (\w+)", re.M)
_ALSO = re.compile(r"<!-- also: (.*?) -->")
_NOTHING = frozenset(map(_stem, EMPTY))
_LITTLE = {_stem(w): weight for w, weight in WEAK.items()}


def _sayings(path: str, code: str) -> Iterator[tuple[str, str]]:
    """What a module, its classes and functions say about themselves."""
    if m := re.match(r'\s*r?"""(.+?)"""', code, re.S):
        for part in re.split(r"\n\s*\n", m[1]):
            yield f"{path}:1", " ".join(part.split())
    outside = [(m.start(), m[1]) for m in _OUTSIDE.finditer(code)]
    for m in _DOC.finditer(code):
        name = f"{outside[bisect.bisect(outside, (m.start(),)) - 1][1]}.{m[2]}" if m[1] and outside else m[2]
        yield f"{path}:{code.count(chr(10), 0, m.start()) + 1} {name}", " ".join(m[3].split())


def _about(text: str) -> list[str]:
    return [w for w in words(text) if _stem(w) not in _NOTHING]


def _passage(where: str, text: str) -> Passage:
    head = re.sub(r"^\S+?(?:\.md|\.py:\d+)", "", where).rpartition(" / ")[2]
    head = re.sub(r"([a-z])([A-Z])", r"\1 \2", head).replace("_", " ")
    also = words(" ".join(_ALSO.findall(text)))
    counts = Counter({_stem(w): 2 for w in also}) | Counter({_stem(w): 3 for w in words(head)})
    text = " ".join(_ALSO.sub("", text).split())
    counts.update(_stem(w) for w in words(text))
    return Passage(where, re.sub(r"\*\*|`", "", text), counts, sum(counts.values()),
                   frozenset(s for s in map(_stem, words(head)) if s in _LITTLE or s not in _NOTHING), f" {' '.join(also)} ")


@functools.lru_cache(2)
def _read(files: tuple[tuple[str, float], ...]) -> tuple[list[Passage], dict[str, float], float]:
    """All passages of these files, how rare each word is, and how long a passage usually is."""
    out = []
    for name, _ in files:
        text = (ROOT / name).read_text(errors="replace")
        if name.endswith(".py"):
            out += [_passage(where, said) for where, said in _sayings(name, text) if len(said) > 30]
        else:
            out += [_passage(f"{name}: {head}" if head else name, said) for head, said in _pieces(text)
                    if len(said) > 30 and (name != PLAIN or " / " in head)]
    seen = Counter(w for p in out for w in p.counts)
    rare = {w: math.log(1 + (len(out) - n + 0.5) / (n + 0.5)) for w, n in seen.items()}
    return out, rare, sum(p.size for p in out) / max(1, len(out))


def _files(code: bool) -> tuple[tuple[str, float], ...]:
    paths = [p for glob in PAPERS for p in ROOT.glob(glob) if p.name not in NOT_HIM]
    if code:
        paths += [p for p in (ROOT / "src/teddypi").rglob("*.py") if "vendor" not in p.parts]
    return tuple((str(p.relative_to(ROOT)), p.stat().st_mtime) for p in sorted(paths))


def find(question: str, k: int = 3, code: bool = False) -> list[Passage]:
    """The passages that are most about it, the best first: a plain answer, if there is one, before the rest. With `code` the
    second half of them are places in his code."""
    rows, rare, usual = _read(_files(code))
    plain = [p for p in rows if p.where.startswith(PLAIN)]
    whole = [w for w in words(question) if w not in CALLED]
    same = [p for p in plain if words(p.where.rpartition(" / ")[2]) == whole or len(whole) > 2 and f" {' '.join(whole)} " in p.also]
    about = dict.fromkeys(_about(question))
    if sum(w not in WEAK for w in about) < 2:
        about |= dict.fromkeys(w for w in whole if w in WEAK)
    if not about:  # "How do you work?"
        return (same or [p for p in plain if not p.head])[:1]
    if not (known := [(w, WEAK.get(v, 1.0)) for v in about if (w := {_stem(f) for f in _forms(v)} & rare.keys())]):
        return []
    asked, most = [w for w, _ in known], [weight * max(rare[s] for s in w) for w, weight in known]

    def score(p: Passage) -> tuple[float, float]:
        """How well it fits, and how much of the question is in it."""
        got = have = 0.0
        for w, top in zip(asked, most, strict=True):
            if n := sum(p.counts[s] for s in w):
                got += top * n * 2.2 / (n + 1.2 * (0.4 + 0.6 * p.size / usual))
                have += top
        share = have / sum(most)
        named = 2 * sum(weight for w, weight in known if w & p.head) / (  # 1: the heading asks just that
            sum(weight for _, weight in known) + sum(_LITTLE.get(h, 1.0) for h in p.head))
        return got * share ** 1.5 * (1 + named) * (0.6 if p.where.startswith(ASLEEP) else 1), share

    def best(some: list[Passage]) -> list[tuple[float, float, Passage]]:
        return [(*s, p) for s, p in sorted(((score(p), p) for p in some), key=lambda x: x[0], reverse=True) if s[0] > 0]
    answers = [(s, p) for s, share, p in best(plain) if share >= FITS]
    answers = [*same, *(p for s, p in answers[:2] if s >= 0.5 * answers[0][0] and p not in same)][:2]
    of_code = [p for _, _, p in best([p for p in rows if ".py:" in p.where])][:k // 2] if code else []
    papers = [p for _, _, p in best([p for p in rows if ".py:" not in p.where and p not in plain])]
    return [*answers, *papers][:k - len(of_code)] + of_code


def questions() -> list[str]:
    """What the plain paper has an answer to. Asked in these words, `how` finds exactly that."""
    return [p.where.rpartition(" / ")[2] for p in _read(_files(False))[0] if p.where.startswith(PLAIN)]


def _set_now(text: str) -> str:
    """The settings that a plain answer names, with what they are now."""
    out = []
    for name in dict.fromkeys(re.findall(r'"([a-z][a-z ]+)"', text)):
        if (row := next(iter(settings.find(name, 1)), None)) and row["name"] == name:
            out.append(f"{name}: {settings.spoken(row['value'], row.get('unit', ''))}")
    return f" (My settings now: {'; '.join(out)}.)" if out else ""


def how(question: str, k: int = 3, code: bool = False) -> str:
    """What his papers say about it, for whoever talks for him. "": nothing."""
    out = []
    for p in find(question, k, code):
        text = p.text if len(p.text) <= PIECE else p.text[:PIECE].rsplit(". ", 1)[0] + "."
        out.append(f"[{p.where}] {text}{_set_now(text) if p.where.startswith(PLAIN) else ''}")
    return "\n\n".join(out)
