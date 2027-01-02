"""How quickly he has answered so far, run by run: from what the rehearsals (rehearsal.py) and the typed talks (choice.py) have
printed. speeds.py OUT...   Seconds after the last word: when it was heard, when his voice began, and what lay between."""
import collections
import re
import statistics
import sys
import time
from pathlib import Path

ROW = re.compile(r"^(.{52}) +(-|-?\d+\.\d+) +(-|-?\d+\.\d+) +(-|-?\d+\.\d+) +(-|-?\d+\.\d+)\s*$")


def mid(values, q=0.5):
    values = sorted(values)
    return f"{values[min(len(values) - 1, int(q * len(values)))]:5.2f}" if values else "    -"


spoken, typed, when, same = collections.defaultdict(list), collections.defaultdict(list), {}, collections.defaultdict(list)
for path in map(Path, sys.argv[1:]):
    run = re.search(r"run(\w+)", str(path))
    run = run[1] if run else "?"
    when[run] = time.strftime("%d %b %H:%M", time.localtime(path.stat().st_mtime))
    for line in path.read_text(errors="replace").splitlines():
        if m := ROW.match(line):
            said, heard, acts, speaks = m[1].strip(), *(None if v == "-" else float(v) for v in m.groups()[1:4])
            if speaks is not None and "[" not in said:  # whatever is said into something else has its own pace
                spoken[run].append((heard, speaks, acts is not None and acts <= speaks))
                same[said].append((run, speaks))
        elif m := re.match(r"^   sound \[(\d+\.\d+)", line):
            typed[run].append(float(m[1]))
runs = sorted(when, key=lambda r: (len(r), r))
print("run  when          spoken to: n, heard, voice (median, 9 of 10), voice without / with a tool first   typed: n, voice (median, 9 of 10)")
for run in runs:
    if (rows := spoken[run]) or typed[run]:
        both = [[s for _, s, acts in rows if acts == first] for first in (False, True)]
        print(f"{run:>4} {when[run]}  {len(rows):3} {mid([h for h, *_ in rows if h is not None])} {mid([s for _, s, _ in rows])} "
              f"{mid([s for _, s, _ in rows], 0.9)}   {mid(both[0])} ({len(both[0])}) {mid(both[1])} ({len(both[1])})      "
              f"{len(typed[run]):3} {mid(typed[run])} {mid(typed[run], 0.9)}")
print()
for said, rows in sorted(same.items(), key=lambda x: -len({r for r, _ in x[1]}))[:8]:
    print(f"{said[:40]:<40}", " ".join(f"{r}:{s:.2f}" for r, s in sorted(rows, key=lambda x: (len(x[0]), x[0]))))
