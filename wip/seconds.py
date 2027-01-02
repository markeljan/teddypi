"""What he said in a paragraph of its own after he had begun something, from all trials that are still there:
python3 seconds.py OUT..."""
import re
import sys

OVER = re.compile(r"\b(?:back|done|was|over|finished|there|have|been|standing|again|that is|that's)\b", re.I)
seen = {}
for path in sys.argv[1:]:
    line = ""
    for row in open(path, errors="replace"):
        if not row.startswith("   sound"):
            line = row.strip() if row[:1].strip() else line
            continue
        acted = ""
        for part in re.split(r"  (?=-?\d+\.\d [\[\"<])", row.rstrip("\n").partition(": ")[2]):
            what = part.partition(" ")[2]
            if re.match(r"\[(?:act|ability|practise|look)\(", what):
                acted = what
            elif acted and what.startswith('"') and " | " in what:
                rest = what.partition(" | ")[2].strip(' |"')
                if OVER.search(rest) and len(rest) < 170:
                    seen.setdefault((line[:60], what[:200]), acted[:90])
print(len(seen), "of them")
for (line, what), acted in list(seen.items())[-100:]:
    print(f"{line} -> {acted} -> {what}")
