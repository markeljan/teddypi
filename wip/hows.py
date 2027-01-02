"""Where he wanted a move otherwise than he does it, and nobody had said so: from what typed trials (choice.py) have printed.
hows.py OUT...: per line the words, his move, how he wanted it. Words that `how` shares with theirs do not count."""
import collections
import re
import sys

from teddypi.voice.talk import changes, stems

calls, made_up = 0, collections.Counter()
for path in sys.argv[1:]:
    line = ""
    for row in open(path, errors="replace"):
        if not row.startswith((" ", "#")):
            line = row.strip()
            continue
        for call in re.findall(r"\[act\(([^\]]*)\)\]", row):
            calls += 1
            how, move = (re.search(rf"\b{k}=((?:[^,=\]]|,(?! \w+=))*)", call) for k in ("how", "move"))
            if how and how[1].strip() and not stems(how[1]) & stems(line) and not changes(line):
                made_up[line, move[1] if move else "", how[1].strip()] += 1
print(f"{calls} calls of act, {sum(made_up.values())} of them changed by himself")
for (line, move, how), n in made_up.most_common(70):
    print(f"{n:3}  {line[:70]} | {move} | {how[:60]}")
