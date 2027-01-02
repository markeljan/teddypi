"""Who was that said to, asked of Google's gemini-decision-2: it writes nothing, it only says how likely. On Teddy, where the key is:

    cd /tmp/whom3 && set -a && . /etc/teddypi/gemini.env && set +a && nice /home/pi/teddypi/.venv/bin/python whom3.py

Made-up scenes of whom2.py and others.py. For each line, still being said and then whole, five numbers from 0 to 99: with a short
story before it: for him? for others? which of four? With the rules of roles/whom.md before it: for him? which of four?"""
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = json.loads(Path(__file__).with_name("whom3.json").read_text())
SHORT = ("In a room stands Teddy, a small robot who hears, talks and moves. His microphone is always open, so he also hears what people "
         "say to each other, into a phone or in a video call, and what a television says. This is what he heard, line by line, and what "
         "he said and did himself:\n\n{}")
RULES = DATA["rules"].replace("Answer with one number from 0 to 100 and nothing else.", "").replace(
    "Answer each time for the last line alone: how likely was\nit said to Teddy?", "Only the last line counts: how likely was it said to "
    "Teddy?") + "\nThis is what he heard, line by line, and what he said and did himself:\n\n{}"
HIM = "Was the last line said to Teddy, and not to somebody else, into a phone or on television?"
OTHERS = "Is the last line part of a phone or video call, of a talk between other people, or of a television programme?"
FOUR = {"teddy": "The last line is said to Teddy, the robot.",
        "person": "The last line is said to another person in the room. It may be about Teddy.",
        "phone": "The last line is said to somebody at the other end of a phone or video call.",
        "television": "The last line comes from a television or a radio."}
MODEL = "gemini-decision-2"


def lines(scenes: dict) -> list[tuple[str, str, list[str]]]:
    out = []
    for text in scenes.values():
        before = []
        for line in text.strip().splitlines():
            mark, line = line[0], line[2:]
            if mark in "!-":
                out.append((mark, line, before[-12:]))
            before.append(f"{'Teddy' if mark == 'T' else 'Heard'}: {line}")
    return out


def main() -> None:
    from google import genai

    google = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options={"api_version": "v1beta"})
    tokens = []

    def ask(about: str, questions: dict) -> dict:
        for wait in (1, 4, 0):
            try:
                got = google.decisions.create(model=MODEL, timeout=10, input=[{"type": "text", "text": about}], questions={
                    name: {"type": "noul", "instructions": q} if isinstance(q, str) else
                    {"type": "choice", "instructions": "Which of these fits best?", "criteria": q} for name, q in questions.items()})
                tokens.append(got.usage.total_input_tokens or 0)
                return {name: a.noul if a.type == "noul" else a.probabilities["teddy"] for name, a in got.answers.items()}
            except Exception as e:
                if not wait:
                    print("failed:", type(e).__name__, str(e)[:150])
                    return dict.fromkeys(questions, -0.01)
                time.sleep(wait)

    def one(row) -> str:
        mark, text, before = row
        words, out = text.split(), []
        for said in ([" ".join(words[:-2]) + " ..."] if len(words) >= 5 else []) + [text]:
            heard = "\n".join([*before, f"Heard: {said}"])
            a = ask(SHORT.format(heard), {"him": HIM, "others": OTHERS, "four": FOUR})
            b = ask(RULES.format(heard), {"him": HIM, "four": FOUR})
            out.append(" ".join(str(min(99, round(100 * p))) for p in (a["him"], a["others"], a["four"], b["him"], b["four"])))
        return f"{mark} " + " | ".join(out if len(out) > 1 else ["-", *out])

    t0, hard = time.monotonic(), lines(DATA["whom2"])
    with ThreadPoolExecutor(6) as pool:
        for name, rows in (("whom2", hard), ("others", lines(DATA["others"]))):
            print(f"## {name}")
            print("\n".join(pool.map(one, rows)))
    took = time.monotonic() - t0
    for name, about, questions in (("short, one question", SHORT, {"him": HIM}), ("rules, two questions", RULES, {"him": HIM, "four": FOUR})):
        times = []
        for mark, text, before in hard[::4]:
            t = time.monotonic()
            ask(about.format("\n".join([*before, f"Heard: {text}"])), questions)
            times.append(time.monotonic() - t)
        print(f"{name}, one after the other: median {statistics.median(times):.2f} s, 9 of 10 within "
              f"{statistics.quantiles(times, n=10)[-1]:.2f}, worst {max(times):.2f}")
    print(f"{len(tokens)} answers, {sum(tokens)} tokens, {took:.0f} s for the first part")
    try:
        from teddypi.mind import accounts

        accounts.spend("gemini", MODEL, 0, 0, usd=sum(tokens) / 1e7)
    except Exception as e:
        print("not counted:", e)


if __name__ == "__main__":
    main()
