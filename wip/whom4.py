"""How to ask gemini-decision-2 whom something was said to: several ways, on the made-up talks of whom3.json. On Teddy, like whom3.py:

    cd /tmp/whom3 && set -a && . /etc/teddypi/gemini.env && set +a && nice /home/pi/teddypi/.venv/bin/python whom4.py

For each way: how many of the lines for others ("-") get less than so many of 100, and how many of those for him ("!") would get lost."""
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = json.loads(Path(__file__).with_name("whom3.json").read_text())
MODEL = "gemini-decision-2"
HEARD = "\nThis is what he heard, line by line, and what he said and did himself:\n\n{}"
SHORT = ("In a room stands Teddy, a small robot who hears, talks and moves. His microphone is always open, so he also hears what people "
         "say to each other, into a phone or in a video call, and what a television says." + HEARD)
RULES = DATA["rules"].replace("Answer with one number from 0 to 100 and nothing else.\n", "").replace(
    "Answer each time for the last line alone: how likely was\nit said to Teddy?",
    "Only the last line counts: how likely was it said to Teddy?") + HEARD
CASES = """
Two people cook. "Where is the salt?" is for the other cook. "Teddy, where is the salt?" and then "And the pepper?" are for him.
Somebody hangs up and says "Finally. That took an hour." When nobody else is there, that is for him.
"He can even dance." is about him. "Can you even dance?" is for him.
Somebody asks a question about something that Teddy has just said: for him. An answer to what another person has just asked: not.
"""
HIM = "Was the last line said to Teddy, and not to somebody else, into a phone or on television?"
WAYS = {
    "him": HIM,
    "it": 'Was the last line, "{}", said to Teddy himself?',
    "wants": "Does whoever says the last line want Teddy to answer it, or to do something?",
    "rude": "Would Teddy interrupt a talk between other people, a call or a television programme if he answered the last line?",
    "two": {"teddy": "The last line is said to Teddy.", "others": "The last line is said to somebody else, into a phone, or on television. "
                                                                  "Or it is about Teddy."},
    "alone": "Is Teddy the one that this person is talking with at the moment?",
}


def lines(text: str) -> list[tuple[str, str, list[str]]]:
    out, before = [], []
    for line in text.strip().splitlines():
        mark, line = line[:1], line[2:]
        if mark == "[":
            before = []
        elif mark:
            if mark in "!-":
                out.append((mark, line, before[-12:]))
            before.append(f"{'Teddy' if mark == 'T' else 'Heard'}: {line}")
    return out


def main() -> None:
    from google import genai

    google = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options={"api_version": "v1beta"})
    tokens = []

    def ask(about: str, said: str) -> dict:
        for wait in (1, 4, 0):
            try:
                got = google.decisions.create(model=MODEL, timeout=10, input=[{"type": "text", "text": about}], questions={
                    name: {"type": "noul", "instructions": q.format(said)} if isinstance(q, str) else
                    {"type": "choice", "instructions": "Which of these fits best?", "criteria": q} for name, q in WAYS.items()})
                tokens.append(got.usage.total_input_tokens or 0)
                out = {name: 100 * (a.noul if a.type == "noul" else a.probabilities["teddy"]) for name, a in got.answers.items()}
                return out | {"rude": 100 - out["rude"]}
            except Exception as e:
                if not wait:
                    print("failed:", type(e).__name__, str(e)[:150])
                    return dict.fromkeys(WAYS, 50.0)
                time.sleep(wait)

    def one(row) -> tuple:
        mark, text, before = row
        words, out = text.split(), []
        for said in (" ".join(words[:-2]) + " ..." if len(words) >= 5 else "", text):
            got = {}
            for name, about in (("short", SHORT), ("rules", RULES), ("cases", RULES.replace(HEARD, CASES + HEARD))):
                for k, v in (ask(about.format("\n".join([*before, f"Heard: {said}"])), said).items() if said else ()):
                    got[f"{name} {k}"] = v
            for name in ("short", "rules", "cases"):
                if got:
                    got[f"{name} mean of all"] = statistics.fmean(got[f"{name} {k}"] for k in WAYS)
                    got[f"{name} him+it+wants"] = statistics.fmean(got[f"{name} {k}"] for k in ("him", "it", "wants"))
            out.append(got)
        return mark, text, *out

    sets = {name: [r for t in DATA[name].values() for r in lines(t)] for name in ("whom2", "others", "fresh")}
    marks = (2, 3, 5, 8, 12, 20, 35, 50)
    with ThreadPoolExecutor(6) as pool:
        rows = {name: list(pool.map(one, some)) for name, some in sets.items()}
    Path(__file__).with_name("whom4.out.json").write_text(json.dumps(rows))
    for name, some in rows.items():
        him, them = [r for r in some if r[0] == "!"], [r for r in some if r[0] == "-"]
        print(f"## {name}: {len(him)} for him, {len(them)} for others. Below {marks}: for others/lost")
        for way in him[0][3]:
            print(f"{way:22}", " ".join(f"{sum(r[3][way] < t for r in them):3}/{sum(r[3][way] < t for r in him):<2}" for t in marks))
    print("## with the rules, and with the rules and cases (him+it+wants): lost, or not told apart")
    for name, some in rows.items():
        for mark, text, _, got in some:
            a, b = got["rules him+it+wants"], got["cases him+it+wants"]
            if (min(a, b) < 20) if mark == "!" else (max(a, b) >= 20):
                print(f"{name[0]} {mark} {a:3.0f} {b:3.0f} {text[:58]}")
    print(f"{len(tokens)} answers, {sum(tokens)} tokens")
    try:
        from teddypi.mind import accounts

        accounts.spend("gemini", MODEL, 0, 0, usd=sum(tokens) / 1e7)
    except Exception as e:
        print("not counted:", e)


if __name__ == "__main__":
    main()
