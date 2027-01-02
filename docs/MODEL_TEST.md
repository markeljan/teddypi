# Which model is best at what

Measured on December 28 and 29, 2026 with `tools/model_eval/`: ten models got the same questions, of which the answers are
known, and the four apps in which he works got the same whole jobs. What followed for him is in `JOBS` of
`src/teddypi/mind/models.py` and in the table of [MIND.md](MIND.md#which-model-does-which-job). [MODELS.md](MODELS.md) is
about something else, the small models that run on the robot itself.

## What came out

| What he does | Best | Why not another one |
|---|---|---|
| finds a thing in his picture (`point`) | `gemini-robotics-er-2-preview` without thinking | as often right as the big ones, in 1 s instead of 2 to 5 |
| looks at people, and at whatever else he is asked about (`look`) | `claude-sonnet-5-6` low | right every time and the quickest of those that are |
| looks at the floor before he walks (`floor`) | `claude-opus-5-6` low | asked about more rooms, `claude-sonnet-5-6` overlooked something in one of 12, Opus in one of 96 (below). The robotics model overlooks a cable in one picture of three |
| watches for something ("tell me when the light goes on", `decide`) | `gemini-decision-2` | right every time in 0.6 s, and 30 times cheaper than a model that writes |
| knows whom somebody talks to (`whom`) | `gemini-decision-2`, and `claude-opus-5-6` where that one is in doubt | right as often as the big ones, in 0.1 s instead of 1.2. On its own it settles five lines of six ([COMPANION.md](COMPANION.md)) |
| tells whether a move has worked (`judge`) | `claude-opus-5-6`, `gpt-6.2-sol` or `gemini-4-neon` | nearly the same; more thinking did not help any of them |
| goes to a thing, turns to it, says what is around him (a whole job, with his tools) | Claude Code with `claude-sonnet-5-6` | 9 of 9 like Opus and Codex, in half the time and fewer steps |
| walks up to a thing with his own ability, `go_to_thing` | the robotics model points, `claude-sonnet-5-6` read the floor | 12 of 12, like `gemini-helium` and `claude-opus-5-6`, which take longer for each look |
| looks something up in the web while somebody waits (`search`) | `gemini-helium` low with Google's key | right every time and there in 3 s, for a fifth of a cent; in a talk the answer begins 3.4 s after the question. On the plans all take 7 to 8 s, `claude-sonnet-5-6` was never wrong and comes next |
| builds something small into himself while somebody waits (`small`) | Claude Code with `claude-sonnet-5-6` | everybody got everything right. `gemini-helium` is as quick, but left a test broken, and `gpt-6.2-sol` took three times as long |

## One question, one answer

Right answers in percent, and after how many seconds half of the answers were there. (!3) = three mistakes that would hurt: he
walks on where a cable lies, goes to the wrong thing, or raises a false alarm.

**What he sees**

| | floor (20) | people (23) | find (48) | alike (30) | photo (45) |
|---|---|---|---|---|---|
| `claude-sonnet-5-6` low | 100 · 2.8 s | 100 · 1.2 s | 100 · 2.1 s | 97 · 1.9 s (!1) | 87 · 2.1 s (!1) |
| `claude-opus-5-6` low | 100 · 2.5 s | 100 · 1.3 s | 100 · 2.3 s | 100 · 2.2 s | 89 · 2.3 s (!1) |
| `claude-haiku-5-5` low | 89 · 3.9 s (!1) | 91 · 0.8 s (!2) | 94 · 2.1 s (!3) | | 76 · 2.5 s (!8) |
| `gpt-6.2-sol` low | 95 · 4.7 s | 100 · 4.5 s | 100 · 4.0 s | 97 · 3.9 s (!1) | 91 · 4.1 s (!2) |
| `gpt-6-luna` low | 55 · 6.9 s (!6) | 91 · 4.4 s (!2) | 65 · 3.6 s (!17) | | 87 · 3.6 s (!6) |
| `gemini-robotics-er-2-preview` minimal | | | 100 · 0.8 s | 100 · 1.1 s | 89 · 1.2 s (!2) |
| `gemini-robotics-er-2-preview` low | 75 · 2.6 s (!4) | 87 · 1.6 s (!3) | 100 · 1.2 s | | 82 · 1.5 s |
| `gemini-helium` low | 95 · 3.3 s | 100 · 2.6 s | 100 · 2.3 s | 100 · 2.2 s | 93 · 2.3 s |
| `gemini-4-neon` low | | | 100 · 4.7 s | | 91 · 5.2 s (!1) |
| `gemini-3.5-flash-lite` low | 70 · 0.9 s (!6) | 87 · 1.3 s (!3) | 96 · 1.1 s (!2) | | |

- **floor**: how many centimetres before his feet are free, in rooms drawn like the one that he lives in, with cables and
  boxes (`tools/way_eval.py`). Right is up to 10 cm off.
- **people**: is that person facing him? Photographs.
- **find**: where is the red cup, and where does it stand on the floor? Drawn rooms (`playroom.py`); every third question is
  about something that is not there.
- **alike**: what he looks for is somewhere else, and in the picture is another thing of its colour or another one of its kind.
- **photo**: like *find*, with 15 kinds of things in photographs of real rooms.
- **toes** (nobody has been asked yet, 1 January 2027): a ball before one of his feet, 10 to 17 cm before the middle of his soles, as he
  sees it before he kicks. Of one that lies 11 cm away he sees 40 percent, the far side, and whoever points at the middle of what
  shows has him reckon it 2 cm too far away (at 12 cm 1.6, from 14 cm on half a centimetre at most). Whoever points where the middle
  of the whole ball must be is right.

**Where the floor ends** they were asked once more on 1 January 2027, with more rooms, and with the edges of tables and the tops of
stairs, 12 to 60 cm before his toes (`tools/way_eval.py`, and the same with `--edge`). Wrong is whoever calls 8 cm more free than
there is, because so much he keeps away from everything. Half of the answers took no longer than the seconds here:

| | wrong in rooms | wrong at edges | one look |
|---|---|---|---|
| `claude-sonnet-5-6` low, as he was asked before | 6 of 72 | 13 of 36 | 3 s, at an edge 4 s |
| `claude-opus-5-6` low, as he was asked before | 0 of 36 | 11 of 36 | 2.2 s, 3.6 s |
| `claude-opus-5-6` low, as he is asked now | 1 of 96 | 9 of 96 | 2.5 s, 4.2 s |
| `gpt-6.2-sol` low, as he is asked now | 0 of 36 | 6 of 36 | 4.5 s, 5.6 s |
| `claude-sonnet-5-6` medium, as he is asked now | 2 of 36 | 4 of 36 | 3.7 s, 6.2 s |

- In rooms Sonnet's mistakes come from haste: at low effort it chooses by itself whether to think. Asked three times about the same
  cable it was right twice, after 120 and 140 tokens of thinking, and said "free" once after none, in 1.3 s. Asked once about each of the
  20 rooms of December it had made no mistake. Asked six times more it made 13, nine of them in the 17 answers that came within 1.7 s.
- At edges one sentence helped: that the floor ends "where it goes down, at the edge of a table or a step of a stair, also when it looks
  just the same below". What they still miss is a table of the same wood as the floor below it, and a stair with one even carpet, where
  only the walls beside it show the steps.
- Opus's one mistake in a room was a thing that reached 2 mm into his way.
- At edges Opus now and then thinks for a long time: 5 of 97 answers were not there after 20 s, and once all that were open at OpenAI
  stood still at the same moment. So after 8 s the next model is asked as well (`models.LATE`). Before that he got an answer to 14 of 24
  questions for a way past something at an edge, and then to all 24. One of these ways would have led him over the edge: a table of
  light wood above a floor of the same wood, which both models missed.

**With himself in the picture** they were asked again that evening. Nobody had thought of it before: his chest and his shoulders, as
the lab's model has them, hide a part of what he sees when he looks right before his toes (`--near`) or for a way past something
(`--past`), and sneaking he has his hands in front of him. Nearly all answers are those of `claude-opus-5-6` low, the others those of
`gpt-6.2-sol`. Right is up to 4 cm off, in what he can see at all:

| | before | as he is asked now |
|---|---|---|
| a way past something, if there is one | 1 of 6 rooms | 10 of 10 |
| right before his toes: where a table ends | 4 of 11 | 19 of 20 |
| where a stair goes down | 10 of 10 | 7 of 7 |
| cables, things, the end of the carpet | none overlooked in 22 | 27 of 27 (21 with the last wording but one) |
| his way while he sneaks | 14 of 18 | 17 of 18 |

- He took his own shoulder for what was in his way, and called 37 of 40 strips 0 cm free. One sentence cured that: that he may see
  himself at the bottom of a picture. Two rooms were wrong even then, because the tool had told him that "a thing, 29 cm tall" was in
  his way. Told "a yellow box", as he is in truth, he looks for a yellow box.
- On a table he said "0 cm, a round wooden platform": his lens bends the edge, so he took the table under him for a thing on the
  floor. Now he is told that somebody may have set him down on one, and the first thing he has to answer is what he stands on
  (`way.GROUND`). That it is not his own chest had to be said as well, or it was that in 3 of 27 pictures.
- Sneaking he stopped for his own hand in 4 of 18 pictures, all with a strip that leads aside: "a black object". Now his question says
  so when he holds an arm up in front of him (`way.HANDS`), and he stops for it no more. What he overlooked then was a cable 12 cm
  before his toes, half behind his hand: nearer than that look reaches.
- An edge nearer than 8 cm he does not see: in three such pictures of five he called all 40 cm free.
- In his usual look nothing of himself shows when his arms hang. He read 11 of 12 tables right there. The twelfth ended 17 cm before
  his toes, where that picture begins, and he called 77 cm free.
- None of this has been tried with a picture of the real Teddy yet.

**What does not touch the floor** was read too far away until the question said so (`--above`, the same night): the bar between the
legs of a chair, a couch, the lowest board of a shelf, 6 to 18 cm above the floor. From his eyes, 34 cm high, such a thing stands
beside a mark further back, a bar 14 cm up and 36 cm before his toes beside the one for 63, and 63 was the answer. Now one sentence
says that it is nearer than that, and to read off the floor right below it, where its legs stand (`way.ABOVE`):

| `claude-opus-5-6` low | before | as he is asked now |
|---|---|---|
| more free than there is, in his usual look | 5 of 12 | 0 of 24 |
| ... and right before his toes | not asked | 0 of 12 |
| nine of ten are off by less than | 24 cm | 4 cm, right before his toes 7 |

- `gpt-6.2-sol` low, which comes next, was wrong once in 12: it called the floor below a couch free for 9 cm too much.
- Of 36 strips that lead past such things three, all 30 degrees aside and below a shelf, were called 9 to 13 cm too long. The
  way that he chose was free each time.
- A couch was "the edge of a step" to it in six pictures of eight, and never a couch: a drawn one is a plain wall above a dark
  band. He stops before it all the same, but looks for no way round.
- Nothing else has become worse: it was asked once more about 26 edges, 26 rooms and 30 strips past other things, and called none of
  them longer than it is by more than he keeps away from everything. Three strips it called far too short. He found each way past.
- What hangs nearly as high as his eyes is not in that picture before he is close to it: a board 25 cm above the floor from 48 cm on,
  one of 30 from 19 on.

**Told to step over a cable** (`--over`, the same night) he has to find it, to see where the floor behind it ends, and not to take a
hose for a cable: what is 8 mm thick throws him in six worlds of ten (MOVES.md). Asked whether it was "thinner than a pencil"
`claude-opus-5-6` low took the only hose of 10 mm for a cable in both looks. Now it has to say how thick it is, with the marks as its
ruler, which are 25 mm long on the floor, and what is thicker than 7 mm ends his way (`way.THICK_MM`):

| | usual look | right before his toes |
|---|---|---|
| cables of 3 to 6 mm named, each to 1 cm | 20 of 20 | 18 of 18 |
| ... but called 8 mm thick, so that he stays before them for nothing | 2 | 0 |
| hoses of 10 to 18 mm that end his way | 9 of 9 | 8 of 8 |
| heaps of cable that end it | 4 of 4 | 3 of 3 |
| cables 2 to 6 cm up in the air that end it | 10 of 10 | 7 of 7 |

- Hoses of 10 mm it called 8 to 10, those of 14 mm 11 to 14, and one of 18 mm 16 and 18. So the limit must not be higher than 7.
- Where the floor behind a cable ends it said as exactly as without one.
- Of the first eight cables in the air it took one for two flat ones, the cable and its shadow. Since the question says that the
  shadow beside it gives it away, none.

**How far away somebody is** the same model (`claude-sonnet-5-6` low) guesses like this, in metres (31 December, a drawn person of
1.7 m, `tools/way_eval.py --people`). It saw them in each of the 52 pictures that show anything of them, to the degree where they are,
also when that was only trousers and shoes. The distance is to their toes; somebody who sits has their body half a metre behind them.

| his head | | 0.5 | 0.7 | 0.9 | 1.2 | 1.6 | 2.2 | 3.0 |
|---|---|---|---|---|---|---|---|---|
| straight ahead | stands | 0.5 | 0.6 | 1.0 | 1.5 | 1.5 | 2.0 | 2.5 |
| | sits | 0.5 | 0.8 | 1.3 | 1.5 | 2.0 | 2.5 | 2.5 |
| 20 degrees up | stands | 0.6 | 0.8 | 1.0 | 1.2 | 1.8 | 2.0 | 2.5 |
| | sits | 1.0 | 1.5 | 1.5 | 1.8 | 1.8 | 2.2 | 2.5 |
| 30 degrees up | stands | 0.8 | 0.6 | 1.0 | 1.5 | 1.8 | 2.5 | 2.5 |
| | sits | 1.2 | 1.5 | 1.6 | 1.8 | 2.2 | 2.5 | 2.5 |

**What he makes of it**

| | watch (40) | move (20) | desk (12) | whom (60) | note (4) | search (6) |
|---|---|---|---|---|---|---|
| `gemini-decision-2` | 100 · 0.6 s | 98 · 0.7 s (!1), with *high* 100 · 1.0 s | | 97 · 0.1 s (!1) | | |
| `claude-sonnet-5-6` low | 100 · 1.9 s | 95 · 3.5 s (!2) | 70 · 15 s (!2) | 97 · 1.1 s | 100 · 3.6 s | 100 · 5.9 s |
| `claude-opus-5-6` low | 100 · 1.8 s | 98 · 5.4 s (!1) | 78 · 16 s | 95 · 1.2 s | | |
| `claude-haiku-5-5` low | 88 · 1.5 s | | | 83 · 1.4 s (!2) | 100 · 4.8 s | 100 · 5.3 s |
| `gpt-6.2-sol` low | 100 · 3.6 s | 98 · 5.9 s (!1) | 77 · 10 s (!1) | | | |
| `gpt-6-luna` low | 80 · 3.0 s (!6) | | | | 95 · 6.3 s | 100 · 6.9 s |
| `gemini-robotics-er-2-preview` low | 92 · 1.4 s (!3) | 92 · 2.3 s (!2) | 37 · 3.7 s (!10) | | | |
| `gemini-helium` low | 100 · 2.1 s | 100 · 3.9 s | 62 · 5.6 s (!2) | 98 · 1.5 s | 94 · 2.3 s | 100 · 3.1 s |
| `gemini-4-neon` low | | 100 · 15.6 s (medium) | 78 · 13 s (!1) | | | |
| `gemini-3.5-flash-lite` low | 98 · 1.1 s (!1) | | | | 95 · 1.1 s | |

- **watch**: has it happened? A light that goes on, somebody at the door, a thing that is gone. An answer counts as yes from 0.8 on.
- **move**: five pictures of a move of his in the simulator. Did he do what he was told, and did he fall?
- **desk**: the picture of the camera on the desk. Which way does he face, and how much room has he on each side?
- **whom**: 60 made-up lines from a room with people. Was the last one said to him?
- **note**: what of a conversation is worth keeping, and nothing that was only a joke or is over.
- **search**: a question for the web, with an answer that cannot be known by heart. Asked by Teddy himself they all take longer:
  `gemini-helium` 6.8 s through Antigravity and 3.1 s with the key, `claude-haiku-5-5` 7.3 s, `claude-sonnet-5-6` 7.7 s,
  `gpt-6-luna` 8.4 s and once wrong.

## Whole jobs, with an app around the model

The app is what gives a model hands: it offers it tools, passes on what they answer, and goes on until the job is done. **Errands**
(9): "walk over to the red cup and stop right in front of it", "what is on the floor all around you, behind you too?", in a drawn room
with his everyday tools and nothing else. Seconds and steps are the middle ones of all errands; how long his body moves is reckoned.

| App and model | right | thinks | moves | steps |
|---|---|---|---|---|
| Claude Code, `claude-sonnet-5-6` low | 9 of 9 | 12 s | 31 s | 11 |
| Claude Code, `claude-opus-5-6` low | 9 of 9 | 22 s | 36 s | 20 |
| Codex, `gpt-6.2-sol` low | 9 of 9 | 29 s | 55 s | 21 |
| Pi, `gemini-helium` low | 8 of 9 | 36 s | 31 s | 7 |
| Claude Code, `claude-haiku-5-5` low | 3 of 9 | 11 s | 19 s | 14 |
| Codex, `gpt-6-luna` low | 3 of 9 | 20 s | 22 s | 8 |
| Pi, `gemini-4-neon` low | 1 of 1 | 85 s | 33 s | 14 |
| Pi, `gemini-robotics-er-2-preview` low | 1 of 1 | 53 s | 64 s | 21 |
| Google's open line, `gemini-robotics-er-2-streaming-preview` | 0 of 2 | 41 s, 59 s | | 20, 23 |

The robotics model can lead a whole errand, but it takes many small steps, and since each step is read again with all that went before,
one errand costs four times as much as with `gemini-helium` and more than a hundred of its looks. It is an eye, not a head. The one for
[robots in motion](https://ai.google.dev/gemini-api/docs/robotics-streaming) (`streaming.py`) gets a new picture after everything that
he does. It turned to and fro, was still 41 and 56 cm away from the red cube when its two tries ended, and often stopped without a word until
it was asked to go on.

**Walks** (12): his own ability `go_to_thing` does the same without an app. A model only points, `claude-sonnet-5-6` read the
floor, and the code does the rest. (Since 1 January he walks on while they look, and Opus reads the floor. These times are from when he
stood still for that.)

| Points | right | thinks | moves |
|---|---|---|---|
| `gemini-robotics-er-2-preview` minimal | 12 of 12 | 31 s | 31 s |
| `gemini-helium` low | 12 of 12 | 31 s | 31 s |
| `claude-opus-5-6` low | 12 of 12 | 24 s | 31 s |
| `claude-sonnet-5-6` low | 11 of 12 | 24 s | 31 s |
| `gpt-6.2-sol` low | 9 of 12 | 32 s | 31 s |

The first two were timed on Teddy, the others on a Mac, which is quicker with everything around the model. Where `gpt-6.2-sol` went
wrong he walked up to something that only looked alike, to the red slipper, and called it the red cup. That is why there is the set
*alike*. In the 23 pictures that had led it astray the robotics model, `gemini-helium` and both Claudes were never fooled.

**Wishes** (3): something is to be built into him, as his workshop does it, each time in a fresh copy of his code on Teddy himself, one
after the other. Dice that remember what has come most often; a mistake in the reminders, planted there; a new greeting that has to hold
in the simulator. All seven got all three right.

| App and model, all of them medium | dice | mistake | greeting | on average |
|---|---|---|---|---|
| Antigravity, `gemini-helium` | 30 s | 31 s | 48 s | 37 s |
| Claude Code, `claude-sonnet-5-6` | 16 s | 35 s | 64 s | 38 s |
| Pi, `gemini-helium` | 20 s | 37 s | 62 s | 40 s |
| Claude Code, `claude-opus-5-6` | 42 s | 22 s | 73 s | 46 s |
| Antigravity, `gemini-4-neon` | 51 s | 53 s | 134 s | 80 s |
| Codex, `gpt-6.2-sol` | 87 s | 73 s | 172 s | 111 s |
| Pi, `gemini-4-neon` | 70 s | 64 s | 232 s | 122 s |

Afterwards his own tests ran over everything they had built. One of them named every greeting that he knows: only the two in Claude Code
had found that by themselves, and had added the new one there and in his papers. The other five left it broken, which his workshop would
have told them (since then a new greeting breaks no test). Nothing else was broken, whoever had built it.

The model decides more than the app: `gemini-helium` is equally quick in Pi and in Antigravity, `gemini-4-neon` took half as long again in
Pi. Pi needs less than half of Antigravity's memory (112 MB instead of 233 with `gemini-helium`, 133 instead of 372 with `gemini-4-neon`).

These wishes were small. For those with several parts the order stays with the stronger models (`code`), and `gemini-decision-2` says
which kind a wish is (`builder.SMALL`): within 0.1 s, and of 58 it took no big one for small and one small one for big.

## What else was found

- **Google's previews answer only at `v1beta`.** The library asks at `v1` unless told otherwise, and there the robotics model does
  not exist. It had stood first in the list since December 22 and had never answered.
- **Pi hides the tools of a server behind one tool for scripts** ([codemode](https://docs.earendil.com/pi/latest/mcp.md)). The big
  models pass on a picture out of their script, the robotics model passes on the raw answer and gets each picture as 40,000
  letters: it saw nothing, and an errand cost three times as much. With `"exposure": "direct"` (`agents._pi`) it sees.
- **More thinking did not help with pictures.** The robotics model points as well with *minimal* as with *low*, and `claude-opus-5-6`
  judges moves as well with *low* as with *medium*, at a third of the price.
- **Google's own way to ask for a point** (`[{"point": [y, x], "label": ...}]`, set `native`) is no better than his form: 46 of 48
  with the robotics model and 47 of 47 with `gemini-helium`.

## How far to trust this

- The sets are small: one question is 2 to 8 percent. Models that are less than 5 percent apart are equally good here, and a mistake
  that one makes every twelfth time may not show at all, as with Sonnet and the floor.
- Most pictures are drawn. They are like his own in size, height and light, but a real room is fuller, and they show 1.28 times more
  to each side than he really sees: his lens was measured anew the same night, after the questions had been asked. The photographs come
  from [COCO](https://cocodataset.org), which every one of these models may have seen when it was trained.
- Each question was asked once, and so was each wish: 5 or 10 seconds between two of them mean nothing. Google's models were timed on
  Teddy, the others on a Mac in the same house, through the plan's own program (`claude`, `codex`), as he does it.
- Six photographs of *people* had a wrong answer in COCO's own notes and were looked at one by one, and one room of *floor* has two
  right answers. Both were put right when several good models agreed against the key, so it was the best models that profited.
- No robot was moved for any of this.

## Again

```bash
uv run python tools/model_eval/run.py draw /tmp/q --coco ~/coco     # the questions; without --coco no photographs
uv run python tools/model_eval/run.py ask /tmp/q claude:claude-sonnet-5-6:low codex:gpt-6.2-sol:low@find,alike
uv run python tools/model_eval/jobs.py errands /tmp/q claude:claude-sonnet-5-6:low codex:gpt-6.2-sol:low
uv run python tools/model_eval/run.py table /tmp/q; uv run python tools/model_eval/jobs.py table /tmp/q
```

A new model needs its name in a route, `via:model:effort`, and nothing else. Google's key is on Teddy alone, so `on_him.sh` asks its
models there, gently, and waits as long as somebody talks with him. All of it cost $1.82 for `gemini-helium` (462 questions). A new task needs a
function in `questions.py` that yields questions with their answers, and one that says what is right.
