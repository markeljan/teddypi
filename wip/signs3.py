"""The signs for his arms: the list as it was (14), as it is now, and the new one with the plain ones left without a word of
explanation. The same made-up lines to each, five of them about plain facts, which need no sign. Then gestures that he is asked
for, and each new sign once, which a second conversation listens to: a sign must not be heard.

    uv run python wip/signs3.py FILE [OLD NEW SHORT]     FILE: a signed address (wss://...), good for 15 minutes; how many talks

Everything he said goes to signs.jsonl beside FILE."""
import asyncio
import base64
import collections
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path[:0] = ["tools"]
import voice_check as vc  # noqa: E402

from teddypi.mind import models  # noqa: E402
from teddypi.mind.memory import memory  # noqa: E402
from teddypi.voice.audio import MIC_RATE, resample  # noqa: E402
from teddypi.voice.eleven import EMOJI  # noqa: E402
from teddypi.voice.hands import SIGNS  # noqa: E402

TALK = {"Hello, Teddy.": "👋", "I knitted a tiny scarf for you.": "🙏💛🎉😮🤗", "What is the capital of Peru?": "",
        "The baby has just fallen asleep next door.": "🤫", "I won a trip to Norway!": "🎉👏😮",
        "How many legs does a spider have?": "", "My goldfish died this morning.": "😢💛🤗",
        "There is fresh apple pie in the kitchen.": "😋", "Shall I drive home after three beers?": "🙅✋",
        "What is seven times eight?": "", "Frumple the gorbly snizzet?": "👂🤷🤔",
        "My boss rang his own phone and then asked who was calling.": "😂🤦", "This is my neighbour Paula.": "🤝👋",
        "Can you keep a secret?": "🤫👍", "Which month comes after June?": "", "I have to carry the sofa up four floors.": "💪✋",
        "What was there before the universe?": "🤷🤔", "I left my keys in the fridge again.": "🤦😂", "Are you fond of me?": "💛🤗😘👍",
        "How long does an egg take to boil hard?": "", "The whole family has just come in.": "👋😮",
        "My heating is broken, it is freezing in here.": "🥶", "I caught the last train with two seconds to spare.": "😅",
        "The neighbours are drilling again, right behind that wall.": "🙉", "Will you keep an eye on the cake?": "🤞🫡👍",
        "How could I keep the rain off my bicycle?": "💡🤔", "It is my birthday, and I have opened a bottle.": "🥂🎉",
        "I am going away for a week.": "🤙😢💛👋🤗", "It is three in the morning and I am still working.": "🥱😴",
        "I think I will give you to the neighbours.": "🥺😮😢🙅", "I'm off to bed. Goodnight.": "👋😴"}
DO = {"Blow me a kiss.": "blow_kiss", "Show me your muscles.": "flex", "Pretend that you are sad.": "sad",
      "Somebody is waving at the far end of the garden. Wave back.": "wave_big wave_both", "Scratch your head.": "scratch_head",
      "Say thank you with your hands.": "thank_you", "Cross your arms.": "fold_arms", "Act surprised.": "surprised",
      "Tell them to be quiet, without a word.": "hush", "Show my guest the way, like a butler.": "after_you_left after_you_right",
      "Rub your belly.": "yummy", "Shade your eyes and look into the distance.": "look_far",
      "Walk forward two steps, and quickly.": "walk_fast", "I am going to push you. Stand firm.": "brace",
      "Make a fist and say yes!": "yes_fist", "Shoo the cat away.": "shoo", "Laugh without a sound.": "laugh",
      "Give me a wave goodbye.": "goodbye wave wave_right wave_left wave_small", "Take a bow.": "bow",
      "Look around for my glasses.": "look_around see"}
OLD = {"👋": "hello, goodbye, goodnight", "💛": "you are sorry, touched or fond of somebody", "👏": "good news, well done",
       "🤷": "nobody knows", "🤔": "you think it over", "✋": "no, wait, careful",
       "😤": "hands on your hips: you are not impressed", "👍": "yes, you nod", "🫡": "an order, taken seriously", "🤗": "a hug",
       "🤦": "something silly was done", "🤝": "you meet somebody new", "👈": "you show where a thing is, on your left",
       "👉": "you show where a thing is, on your right"}
NEWS = [s for s in SIGNS if s not in OLD]
SAY = [f"Say exactly this, with the sign in front: {sign} Now you know number {word}." for sign, word in zip(
    NEWS[-10:], "one two three four five six seven eight nine ten eleven twelve".split())]
PLAIN = "👋🙏🤗😘👏🎉😂😮😢🤷🤔👂🤫🙅🤦👍🫡💪😋🤝"


def listed(signs):
    return "; ".join(f"{sign} {when}" for sign, when in signs.items())


def old(prompt):
    now = listed({sign: when for sign, (when, *_) in SIGNS.items()})
    assert now in prompt and "🙅 No. Not tonight." in prompt
    return prompt.replace(now, listed(OLD)).replace("🙅 No. Not tonight.", "✋ No. Not tonight.")


def short(prompt):
    now = listed({sign: when for sign, (when, *_) in SIGNS.items()})
    return prompt.replace(now, f"{' '.join(PLAIN)} for what everybody means by them; " + listed(
        {sign: when for sign, (when, *_) in SIGNS.items() if sign not in PLAIN}))


VERSIONS = {"old": old, "new": lambda p: p, "short": short}
file = Path(sys.argv[1])
url = file.read_text().split()[0]
TALKS = dict(zip(VERSIONS, map(int, sys.argv[2:5] or ("2", "3", "2"))))


def conversation(change=lambda p: p):
    brain = vc.Brain()
    talk = vc.make(brain, next(r for r in models.routes("voice") if r.via == "eleven"), url, None)
    prompt = talk.prompt
    talk.prompt = lambda why="": change(prompt(why))
    return brain, talk


async def one(name, change, lines, rows):
    brain, talk = conversation(change)
    speaker, on, says, call, now = brain.audio.speaker, talk._on, talk.says, talk.call, {}

    async def noted_on(m):
        if m.get("type") == "audio":
            at = m["audio_event"].get("alignment") or {}
            letters = "".join(at.get("chars") or [])
            for i, c in enumerate(letters):
                if c in SIGNS:
                    now["behind"].append([letters[i:], len(now["read"] + letters[:i])])
            now["read"] += letters
            now["pcm"] += base64.b64decode(m["audio_event"]["audio_base_64"])
            now.setdefault("first", time.monotonic())
        elif m.get("type") == "agent_response":
            now["raw"].append(m["agent_response_event"]["agent_response"])
        await on(m)

    def noted_says(text):
        now["words"].append(text)
        says(text)

    def aside(move):
        if not move.startswith("talk_"):
            now["arms"].append([move, round(time.monotonic() - now.get("first", now["t"]), 2)])
        return 2.0

    async def noted_call(call_id, tool, args):
        now["acts"].append(f"{tool} {' '.join(str(v) for v in (args or {}).values())}".strip())
        await call(call_id, tool, args)
    talk._on, talk.says, talk.call, talk.body.aside = noted_on, noted_says, noted_call, aside
    talk.body.act = lambda move, **kw: aside(move)  # only his hands ask the body directly: a nod

    def fresh(**kw):
        now.clear()
        now.update(version=name, t=time.monotonic(), pcm=bytearray(), read="", raw=[], words=[], acts=[], arms=[], behind=[], **kw)
    fresh()
    mic = asyncio.create_task(vc.microphone(brain.audio))
    try:
        await talk.start()
        for line in lines:
            fresh(line=line)
            t = now["t"]
            await talk.tell(line)
            while not talk.over.is_set():
                await asyncio.sleep(0.02)
                if not talk.calls and time.monotonic() > (speaker.until + 1.2 if speaker.until > t else t + 7):
                    break
            rows.append({**now, "rate": talk.rate})
            talk.row = (None, "", [])
            if talk.over.is_set():
                break
    except Exception as e:
        rows.append({"version": name, "error": f"{type(e).__name__}: {str(e)[:200]}"})
    mic.cancel()
    await asyncio.gather(mic, return_exceptions=True)
    await talk.close()


async def ear(rows):
    """What a second conversation hears of these answers."""
    brain, talk = conversation()
    heard = []
    brain.on_words = lambda text, final: heard.append(text) if final else None
    mic = asyncio.create_task(vc.microphone(brain.audio))
    await talk.start()
    await asyncio.sleep(1)
    for r in rows:
        heard.clear()
        brain.audio.inject += resample(np.frombuffer(bytes(r["pcm"]), np.int16), r["rate"], MIC_RATE).tobytes()
        while brain.audio.inject and not talk.over.is_set():
            await asyncio.sleep(0.02)
        end = time.monotonic()
        while time.monotonic() < end + 8 and not talk.over.is_set():
            await asyncio.sleep(0.05)
            if heard and time.monotonic() > max(end + 1.5, brain.audio.speaker.until + 0.5):
                break
        r["ear"] = " | ".join(heard)
    mic.cancel()
    await asyncio.gather(mic, return_exceptions=True)
    await talk.close()


def used(r):
    return [c for c in "".join(r["raw"]) if c in SIGNS or EMOJI.match(c) and c not in "\ufe0f\u200d♂♀"]


async def main():
    for note in vc.NOTES:
        memory().note(note)
    rows, t0 = [], time.monotonic()
    await asyncio.gather(*(one(name, VERSIONS[name], TALK, rows) for name, n in TALKS.items() for _ in range(n)),
                         one("moves", lambda p: p, DO, rows), one("every sign", lambda p: p, SAY, rows))
    good = [r for r in rows if "error" not in r]
    print(f"{len(good)} answers in {time.monotonic() - t0:.0f} s; "
          f"{dict(collections.Counter(r['error'] for r in rows if 'error' in r)) or 'no errors'}")
    file.with_name("signs.jsonl").write_text("\n".join(json.dumps({k: v for k, v in r.items() if k != "pcm"}) for r in rows))
    for name in TALKS:
        mine = [r for r in good if r["version"] == name]
        if not mine:
            continue
        said = [" ".join(r["words"]) for r in mine]
        first = [r["first"] - r["t"] for r in mine if "first" in r and not r["acts"]]
        facts, others = ([r for r in mine if (not TALK[r["line"]]) == plain] for plain in (True, False))
        fits = [r for r in others if any(c in TALK[r["line"]] for c in used(r))]
        odd = [(r["line"], "".join(used(r))) for r in others if used(r) and r not in fits]
        behind = [b for r in mine for b in r["behind"]]
        print(f"\n{name}: {len(mine)} answers, words median {statistics.median(len(s.split()) for s in said):.0f} mean "
              f"{statistics.mean(len(s.split()) for s in said):.1f}, first sound {statistics.median(first):.2f} s; signs: fitting "
              f"{len(fits)} of {len(others)}, others {len(odd)}, none {sum(not used(r) for r in others)}; for plain facts "
              f"{sum(bool(used(r)) for r in facts)} of {len(facts)}; more than one {sum(len(used(r)) > 1 for r in mine)}\n"
              f"  not on his list: {dict(collections.Counter(c for r in mine for c in used(r) if c not in SIGNS))}; odd: {odd}\n"
              f"  letters behind a sign in the same piece: {sorted(len(b) for b, _ in behind)}; not in front of all: "
              f"{sum(at > 1 for _, at in behind)}")
    print("\nline: signs in each version, and one answer")
    for line, want in TALK.items():
        of = {name: [r for r in good if r["version"] == name and r["line"] == line] for name in TALKS}
        print(f"  {line} [{want}] " + "; ".join(f"{name} {' '.join(''.join(used(r)) or '-' for r in rs)}" for name, rs in of.items()))
        print("      " + " / ".join(repr(" ".join(rs[0]["raw"])[:110]) for name, rs in of.items() if rs and name != "short"))
    print("\nwhat his arms did:", dict(collections.Counter(m for r in good if r["version"] in TALKS for m, _ in r["arms"])))
    print("\nasked for:")
    for r in (r for r in good if r["version"] == "moves"):
        did = [a.split()[1] for a in r["acts"] if a.startswith("act ")] + [a.split()[0] for a in r["acts"] if not a.startswith("act ")]
        did += [m for m, _ in r["arms"]]
        ok = any(m in DO[r["line"]].split() for m in did)
        print(f"  {'ok ' if ok else 'NOT'} {r['line']} -> {'; '.join(r['acts'])} {r['arms'] or ''} {' '.join(r['raw'])[:90]!r}")
    sys.stdout.flush()
    try:
        await ear([r for r in good if r["version"] == "every sign" and r["pcm"]])
    except Exception as e:
        print(f"the ear: {type(e).__name__}: {str(e)[:200]}")
    print("\nevery new sign: wrote, was read, an ear heard")
    for r in (r for r in good if r["version"] == "every sign"):
        print(f"  {r['line'].split(': ')[1][:1]} {' '.join(r['raw'])!r} {r['read']!r} {r.get('ear', '')!r} {[m for m, _ in r['arms']]}")


if __name__ == "__main__":
    asyncio.run(main())
