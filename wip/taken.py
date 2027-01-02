"""Does the agent at ElevenLabs take every sentence that the second pair of ears has read? From the log of his voice, without a word of it:

    journalctl -u teddypi-voice -u tonypi-voice --since "2026-12-24" -o short-unix --no-pager | python3 -I taken.py"""
import re
import statistics
import sys
import time

quiet, heard, over, answers, whole, opened = [], [], [], [], [], []
for line in sys.stdin:
    try:
        t, rest = float(line.split(" ", 1)[0]), line.split(": ", 1)[1]
    except (ValueError, IndexError):
        continue
    if m := re.search(r"nothing more after (['\"])(.*)\1: quiet for the agent", rest):
        quiet.append((t, len(m[2].split())))
    elif "companion: heard {" in rest and "'source': 'mic'" in rest or "companion: heard {" in rest and "'source'" not in rest:
        heard.append(t)
    elif "somebody talked over him: " in rest:
        over.append(t)
    elif m := re.search(r"he answers (\S+) s after the last word", rest):
        answers.append(t)
    elif m := re.search(r"for him: (\d+) of 100, known after (\S+) s", rest):
        whole.append((t - float(m[2]), int(m[1])))
    elif "get-signed-url" in rest:
        opened.append(t)


def after(xs, t, far=20.0):
    return next((x - t for x in xs if t - 0.05 <= x < t + far), None)


def said(x):
    return "-" if x is None else f"{x:.2f}"


print("quiet:", len(quiet))
lost, took = 0, []
for i, (t, n) in enumerate(quiet):
    until = min([x for x in (after(over, t + 0.06), quiet[i + 1][0] - t if i + 1 < len(quiet) else None) if x is not None] + [20.0])
    h, a = after(heard, t, until), after(answers, t, until)
    lost += h is None
    if h is not None and n > 2:
        took.append(h)
    print(time.strftime("%m-%d %H:%M:%S", time.localtime(t)), n, "words: he has them after", said(h), "s, answers after", said(a), "s")
print("never:", lost, "of", len(quiet))
if took:
    took.sort()
    print("whole sentences, he has them after:", " ".join(f"{x:.2f}" for x in took), "median", round(statistics.median(took), 2))
missed = [(t, p) for t, p in whole if p >= 50 and not any(t - 4 < x < t + 6 for x in (*heard, *over))]
print(f"whole lines that were for him: {sum(p >= 50 for _, p in whole)}, of these nobody has taken {len(missed)}:",
      ", ".join(time.strftime("%m-%d %H:%M:%S", time.localtime(t)) for t, _ in missed))
print("heard:", len(heard), "talked over:", len(over), "conversations:", len(opened))
