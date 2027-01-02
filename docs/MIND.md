# The mind: who Teddy is, how he talks, thinks and remembers

The robot is a TeddyPi, and who lives in it is Teddy. This page says who he is, which model does what, how the memory
works, and what all of it was measured against. Until December 28, 2026 the robot was called Tony, and he still answers to
that.

```
microphone ─> companion engine ─ wakes ─> THE QUICK HALF: a live voice (ElevenLabs, voice/eleven.py)
camera ────>  (docs/COMPANION.md)          hears, talks and acts by itself, 18 tools
body ──────>   stops the body itself         │ think                         ▲ the answer, spoken
                                             ▼                               │
                                           THE DEEP HALF: Codex or Claude (voice/live.py, docs/BRAIN.md)
                                           web, phone, house, code, new moves, long work, his own goals
everything heard, said, seen, felt, done
      │
      ▼
THE MEMORY (mind/memory.py) ─ minutes later ─> observer ─> notes ─ at night ─> sleep: merge, habits, diary
      └──────────────── what he knows is in front of every prompt; recall() finds the rest ────────────┘
```

| Piece | Where |
|---|---|
| Who he is | `soul.md`, at the root of the repository |
| What he does with it in each role | `src/teddypi/mind/roles/*.md`, `src/teddypi/voice/prompts/*.md` |
| Which model does which job | `src/teddypi/mind/models.py` |
| His memory and what keeps it | `src/teddypi/mind/memory.py`, `observer.py`, `loop.py` |
| His voice | `src/teddypi/voice/` (`talk.py`, `eleven.py`, `gemini_live.py`, `codex.py`) |

## The soul

`soul.md` comes first in every prompt and is read again for each conversation, so an edit counts from the next one on.
The character is there and nowhere else; a role only adds what that role does. Rules that keep it good:

- Keep it short. It is sent with every request.
- The examples show a manner. Add one only for a situation the others do not cover: models repeat lines they are shown.
- GPT-Live gets only the name and the manner (`prompts/live_voice.md`). With the whole soul in front of it, it answers
  with the examples instead of handing requests on.

Not every model can play him. In conversation `deepseek-v41-flash-1214` and `gemini-helium` kept the character and
`claude-haiku-5-5` did not (it announces, explains and asks questions back). Talk to a new model for a while before
giving it the voice.

## The two halves

**The quick half** is one live conversation with a model that hears the room and speaks in his voice. It moves the body by
itself (`act`, `stop`, `look`), sees (`see`), feels (`feel`), remembers (`recall`, `remember`, `forget`) and lets the lab
try out moves (`daydream`), which his body then practises when he is asked to (`practise`). For both the conversation
stays open until he can tell what came of it, also when that is nothing. Only better steps ("dream up a quicker way to
walk") take him longer than most talks do. So the conversation may close meanwhile (`Dream` belongs to the service), and
he tells whoever is there what came of it, or has it for the next talk. It answers in less than a second and never waits
for the deep half.

Asked for a picture, he takes it (`see` with `keep`), of what is in front of him or of himself from the desk. It goes to
the dashboard's page "Pictures and clips" and what is on it into his memory; asked to forget it, he deletes both, and
when several fit he asks which one (`mind/pictures.py`). A video of somebody else he takes through his own eyes, with the
sound but without his own voice, and goes on talking meanwhile, his arms still (`see` with `film`). For a video of a move
of his own (`act` with `film`) he opens the desk camera before he begins.

Whatever takes him longer than a breath answers at once and tells its end when it is there: `see` (2 to 4 s, the desk
camera up to half a minute), `act`, looking around. So he says "Let me look." while he looks, instead of nothing for 3.7 s.
The answer says `finished: false`, or some models describe the room before they have seen it. Asked for a joke or a story
meanwhile, he told another one with the news, half of the time and more. Now he hears with the news that everything else
has been told (`NOT_TWICE` in `voice/talk.py`): 16 of 16 answers were the news alone.

Asked to look around or to find something, he turns his head to both sides, or all of himself where his neck may not
(`see` with the eye `around`, `motion/around.py`, 10 or 33 s). He goes on talking meanwhile, and says where things are
once a model with eyes has seen the wide picture. "Look at me" is for his head, too (`look` with `human`): a picture
ahead, one to each side, and it stays with whoever a model sees there, best somebody who looks at him. "Turn to me" is a
move of all of him, `face_human`: he looks, turns by the angle at which he sees somebody and looks again, up to half a
circle. "Come here" and "back to your place" are two more, `walk_to_human` and `go_back` (`BodyClient.come`,
docs/MOVES.md), which the quick half begins at once and talks meanwhile. He tells how far he got when he is not there, and
what kept him. When something lies in his way his program says at once what it is (`Talk.blocked`): he stands before it
for 10 to 15 s, looks to both sides and turns away from whoever has called him. Asked why he has stopped he took the cable
before his feet for his own one that holds him, 3 of 4 times, so a note names it while he stands there (`BEFORE_IT`).
"Then just step over it" was five steps straight at the cable, and only then that his legs cannot do that (2027-01-02).
Now he walks across what lies flat as soon as they say so (`Talk._to_cross`, `come(over=True)` in docs/MOVES.md), on to
where he was going, and says once that in his simulator one time in seven this has thrown him over (`ACROSS_IT`). So he
does from then on, on his way to them and back, until they want him to go round it. When nobody has said so and he has
given up, he tells them that he can, and asks (`OR_ACROSS`, `Talk._wants_it_tried`). "Okay" is a yes only right after
that, and not when they send him somewhere else with it: "Okay, no, leave it. Go back." would have led him across it, to
them (`all_the_same`). Nor does "I have to step over it every morning" send him off (`OTHERS_STEP`). Not where the floor
ends, and not across the leg of a chair (`FLAT`). A cable that his look calls a thick one he does not offer to cross. Told
to, he says once why not, and does it for whoever insists (`TOO_THICK`). Back at his place he is told that he can walk
again as far as his cable goes: it had stopped him once, and he went on saying that it did, 5 of 7 times (2026-12-25).
Turns go by degrees, as many steps as it takes ("turn left by 90 degrees"). One that is to be quick is another move,
`quick_left`, in half the time (docs/MOVES.md), and so is `walk_fast`. Asked for a quick turn he had called the plain one
(2026-12-28). So the code reads the pace from their words (`Talk._at_their_pace`), and "Faster!" in the middle of a turn
is for what is left of it, or he just goes on and says that this is as quick as he goes. "And back" is as quick or as
slow, without a word of pace, and goes to where he faced before, also when he was stopped halfway. "Turn to me, quickly"
turns him as quickly, and so does "come here, quick". To them he walks with his usual steps, because he looks at the floor
on the way and need not stop for it then (docs/MOVES.md). On the way back to his place only his turns are quicker, too,
and he says so. When nobody says how, he turns quickly too since 2026-12-29, as long as that works on his floor
(`motion.around.turns_quickly`). The setting "quick turns" switches it off, and "slowly" always counts. For what is on his
left or right his head turns there, 16 degrees are enough for a lens that sees 45 to each side, takes a picture and turns
back while the model looks at it (the eyes `left` and `right`). While his neck may not turn, all of him does all of this,
by 40 degrees; asked for the other side before he is back, he still reckons from where he looked at first.

His head goes 80 degrees to each side, 25 up and 40 down, as long as nobody has set it otherwise ("neck sideways",
docs/SELF.md) and he has not found out more: asked to test it (`test_neck`), he tries both sides in small steps that the
camera checks, for a minute and never beyond that limit (40 where it is less), and says how far it goes. When his neck has
locked itself (docs/CAMERA_HEAD.md), a look up or down is refused with the reason and what he needs to hear, and
`free_neck` takes the lock off once somebody has answered that: "look up" alone is no such word, nor is an idea of his
own. While it may not turn to the side at all, all of him turns for such a look, and he is told that he does look there
(`ALL_OF_YOU`): turning left he had said that he was not looking there. That shows nobody a limit: told "set it to fifty"
he turned until his cable ended, so now he says that he can't show it (2027-01-01).

`look` answers with how far it goes and refuses when it goes no further: told only "ok", he went on saying that he turned
it while it was at its limit (2026-12-23). It goes to the degree that somebody names, or all the way, and the number comes
from their own words (`angle` in `voice/changes.py`): he turned his head by the usual 30 degrees, and whoever had just let
it go further believed that nothing had changed (2026-12-28). So once that is set, a look without a number goes all the
way, too. Told "44 degrees, and it goes 16 further", he took his head to be on its way still. Now it is "44 of the 60
degrees", and `feel` says where his head is. When they want it further than it is set to go, the answer names the call of
`settings` that lets it (`GO_FURTHER`). "Can you turn it further than that?" was a no all the same, 5 of 6 times. So he
gets that line whatever he does about it instead, be it a no, a question for his deeper half, a look at how he is set, or
back to how he was made. How much quicker his head is to turn comes from their words as well (`quicker`): of the
milliseconds that it takes for a degree he made ten times more, 2 of 6 times.

His body tells nobody when a look or a nod is over, so the voice waits for it itself, and "look left, then wave" gets to
the wave. Some models make two calls of that instead of one: what he begins in one answer comes one after the other, and
only new words overtake it. What is to come "and then" goes to the end, even when he has asked for it first ("Whistle, and
then take a bow" began with the bow, 2026-12-29). When one of them goes wrong, his body goes on with the next one at once,
and he only tells what happened: asked whether it still made sense, he dropped the wave after a squat that his hot knee
refused, in 7 of 22 answers, and since then none of 36 moves (2026-12-24). If he then asks for that move all the same (4
of 16 times), it is not done twice. A turn or a walk after one that went wrong would lead somewhere else. It is left out,
and `act` refuses it until somebody says something to him (told no more than that, he began the walk by himself 3 of 8
times). After a stop nothing goes on, nor when he lies on the floor and cannot get up.

What his body gives up before it has begun, because of a hot joint for example, is the answer to the call, and he speaks of
it in the same breath as of the rest. On his feet `get_up` is refused as well: asked how he was while he walked, he made up
a fall and called it, and that broke off the walk (2026-12-24). So whoever talks to him in the middle of a move also has him
reminded of it, before he answers (`Talk.reads`): what he is doing, that it goes on, and that he is on his feet. 6 of 6
times he then said how he was, without a fall.

Everything else that he notices waits until he has finished what he is saying, a long story too (`Hub.pause`). Asked what
he sees and for a story, he told only what he saw, 6 of 12 times: so what comes of a look reminds him that there may be more
to do. Of what he is only told in passing, what time it is or that a move goes on, he sees the last line alone: it takes the
place of the one before (`context_id`).

A tool call that lacks something `required` never gets here: ElevenLabs refuses it, and the model behind his own answers
instead, 2 s later. "Two more minutes" for the eggs came like that 3 of 3 times, without what the reminder is about. So what
goes without saying is not `required`, and the code knows it: the rest of the reminder, what a timer is about when he has
written down what he will say, the side he looked to last, what is to come after the move that he is doing (2026-12-25). None
of the next 120 answers was refused. In ElevenLabs' record of a conversation such an answer has two models.

The desk camera is not his head. Told that they were cut off in a photo of the two of them, he moved his neck five times
to put that right (1 of 4 times), and when `look` refused it he took `act`. Now neither does it until somebody says something
(2026-12-25).

What he is still learning his body tells: it counts how often it has done each move, in the version that he has, and how
often it fell (`went`, docs/CORE.md). Turns, walks, kicks and whatever stands on one leg (`LEARNING` in `voice/talk.py`)
it has to have done three times, a move he dreamed up once, and none may throw him over more than once in ten times. So a
move that was made anew he learns anew, and what he has practised he offers. The others stand apart in the list of his
moves. Asked for one he does it, and the answer to the call has him say that he is still learning it, once in a
conversation: from the list alone he said it of waving, 4 of 9 times, and of walking never. Nor does he say it twice
within three minutes: to somebody whom he showed this and that he had said it 3 times in 25 s (2027-01-01). The answer
says as well that he is doing it all the same: without that he added "so I have not taken the steps" while he took them, 2
of 4 times, and since then 0 of 60. When such a move is over he hears that he has not fallen, or he makes a fall up, 1 of
6 kicks (2026-12-25). He is not to offer it. Told only that, he danced one of them for a friend, 1 of 3 times. Since the
other list is called what he can do, show and offer, it was 1 of 24 (2026-12-24).

**Better steps** (docs/MOTION_LAB.md). "Find a quicker way to walk" is a `daydream`, and "try it" is `practise`: he walks
the new way and his usual one by turns, and his carpet decides. What he had found before anybody asked he tells at once
and looks on. He asks before he tries it, unless they have wanted to see it: told to judge that himself he walked off
without a question, 1 of 2 times (2026-12-29), so the code reads it from their words (`TRY_IT`) and holds `practise` back
until they have answered (`ASK_FIRST`). A way that is on trial (`new_walk_forward`) is none of his moves yet: he knows of
it, and asked to show it he practises. One that has won (`my_walk_forward`) is how he walks from then on, under the plain
name, until somebody says "walk like before": the setting "usual walk_forward". "Turn" means how he turns when nobody says
how, so quickly, if he does (`WAY_TO` in `voice/talk.py`). For "a quicker way to walk" his model took his fast walk, 5 of
5 times, and the code makes his usual one of it.

"You walk too slowly", "can you turn any quicker?" and a bare "faster!", when he goes as quickly as he can, are such
wishes, too (`Talk._wants_better`). He had answered them with a question or a no, sent them to his deep half as an order
to change his programs, or put his fast walk in the place of the usual one. Now `think` and `build` send him to `daydream`
first, the setting that refuses says so as well, and after a no he is told. Only an idea of theirs, "maybe over one knee",
goes to his workshop at the same time, because a daydream tries nothing but his own steps in other measures (`AN_IDEA`):
he had promised that and nobody did it, 2 of 2 times.

His arms go with what he says (`voice/hands.py`). The small gestures no model picks: the voice tells when it says each
word, and a gesture begins 0.4 s before the one that it belongs to, "tiny", "over there" or "never". Those that are right
for anything also come without such a word. The ones with a meaning he writes into his own words: "👋 Goodnight." The voice
leaves the sign out by itself and tells when it gets there, and his arm waves, unless he has just been asked for a move or
hears what became of it: "👋 The wave is done." is no second wave. Of 25 signs he finds one that fits for 42 of 51
sentences that call for one, with the 14 from before for 17 of 34, and he uses one with 1 of 15 plain facts (2026-12-28).
Told of the well-known ones only that they mean what everybody means by them, he used a fitting one 8 of 34 times. Which
of several waves it is follows from the words behind the sign: "goodnight" is a slow one with a bow, "everybody" one with
both arms. A tool for this was tried first: after a tool call the model is asked again, and in 14 of 24 such answers he
said the same sentence twice. When a dance has a tune, he plays it from his own loudspeaker and can still be talked to
(docs/COMPANION.md).

Told "not so loud", "speak up" or "whisper", he changes how loud he talks (`volume`): a step is 4 dB, a whisper 14 dB less than
usual, and 100 percent is twice as loud as usual, which is 50. It lasts until somebody changes it, over a restart too. A
tune gets softer with it but never louder than usual, so that "stop" gets through. From a shell: `teddy volume`.

**What has to be looked up** (the weather, the news, a score, a price, when something opens) he looks up with `search`: he
says that he looks, and a quick model asks the web meanwhile (`models.search`). What it finds reaches him as something
that he notices, so he tells it in his own words, and "and on Thursday?" is the next question. On the robot, asked ten
real questions in writing, he said that he looks after 0.5 s and had the answer after 3.4 s (2.5 to 3.7, and once later,
when he was telling something else). Until 2026-12-29 that went to the deep half, whose answer is spoken as it comes, 11 s
after the question and later. What he knows by himself, a capital or how pancakes are made, he still says at once. When no
model can look it up, the deep half tries.

Whoever looks it up knows nothing of him: the question names the day, and nobody who lives with him. The town where they
live is "here" for his model, and `for_the_web` puts in the one that he has noted. When he has noted none, he asks for it
and remembers it. Left to the model alone it asked the web for the weather "in Sam's town", 6 of 6 times, or took the town
that stood in the tool's own words as an example.

**The deep half** gets what needs working out or time, through `think`. The quick half goes on talking; the answer is
spoken when it comes. It is a Codex thread with a shell, the web, the robot's and the phone's tools, background workers
and his own goals (docs/BRAIN.md). If ChatGPT is out of reach, or the plan's limit is used up, Claude answers. It has the
web and the robot's own tools, but no shell, no workers and no memory of the thread, and he does not wander until ChatGPT
is back. Whether ChatGPT still accepts his sign-in he asks every ten minutes, which costs nothing: when it does not, he
has it renewed (the owner's yes, 2026-12-24; at most once an hour). When ChatGPT refuses that, too, he asks once to be
signed in again ("Signing in", below), and until then Claude thinks from the first word on (`LiveBrain.watch_login`).

**Stop never depends on either.** The companion engine reads along and stops the body on the first words, with a latch.

## Which model does which job

Subscriptions first: Claude through `claude -p`, ChatGPT through `codex exec` and Google's models through Antigravity and
Pi, on the owner's plans. API keys are for what has no plan to use (ElevenLabs, pointing at things) and for the day the plans are
out of reach, and only within their free credit. A route that fails rests for one, two, four minutes and so on, and the next
one answers. Where somebody waits for a short look (`models.AT_ONCE`) the next one is asked as soon as the first has had 40 percent
of the time, 8 s for the floor, and whoever knows it first is heard. `teddy models` shows what works now and what is missing. `TEDDYPI_MODEL_<JOB>` replaces a list, for example `TEDDYPI_MODEL_DEEP=claude:claude-opus-5-6:medium`, and
`none` leaves the job undone. Who does what follows from a test in which ten models got the same questions: [MODEL_TEST.md](MODEL_TEST.md).

| Job | First choice | Then | Why |
|---|---|---|---|
| `voice` | ElevenLabs agent with `deepseek-v41-flash-1214` | the same with `gemini-helium`; without an ElevenLabs key `gpt-live-1.2` on the ChatGPT plan, `gemini-live-1` | only ElevenLabs has the Teddy voice made for him; of the models it offers, the quickest that is honest and picks the right tool (measured below) |
| `deep` | `gpt-6.2-sol` low (Codex) | `claude-opus-5-6` low with the web and his own tools, Antigravity or the key with `gemini-4-neon` and the web | persistent thread with tools, web and workers; flagship without being the dearest |
| `hard` | `gpt-6.3-astra` medium | `claude-fable-5-2` high, Pi, Antigravity or the key with `gemini-4-neon` high | only when the deep half says so itself |
| `code` | `claude-opus-5-6` medium | `gpt-6.2-sol` medium, `gemini-4-neon` medium with Antigravity, with Pi on the plan, then on the key | a whole task in a folder of its own (`mind/agents.py`). Opus was right as often as sol in less than half the time |
| `small` | `claude-sonnet-5-6` medium | `gemini-helium` medium with Antigravity, `claude-opus-5-6`, `gemini-helium` with Pi, `gpt-6.2-sol` | the same for one small thing, for which somebody stands there and waits. His workshop tells them apart (docs/SELF.md). Three such wishes took 38 s each on the robot, with sol 111 s, and both got them right |
| `ask` | `claude-opus-5-6` low | `gpt-6.2-sol`, `gemini-4-neon` with Antigravity or the key | one question, one answer |
| `judge` | `claude-opus-5-6` medium | `gpt-6.2-sol`, `gemini-4-neon` with Antigravity or the key | did the move look right? Nobody waits, being right matters |
| `whom` | `gemini-decision-2` (`models.decide`), and where that is in doubt `claude-opus-5-6` low, held open (`models.Open`) | one of the two alone, then the engine's cues | who was that said to? Asked several times a minute while people talk, and he waits for it (measured below) |
| `look` | `claude-sonnet-5-6` low, running before he looks | `gemini-helium`, `gpt-6.2-sol`, `claude-haiku-5-5` on the key | what do I see? Many times an hour. On the robot 1.1 s, `claude-haiku-5-5` 1.2 s, `gemini-helium` 2.2 s, `gpt-6-luna` 5.1 s, and all were right about what was there |
| `floor` | `claude-opus-5-6` low, running before he walks | `gpt-6.2-sol`, `claude-sonnet-5-6` medium, `gemini-helium`, `claude-opus-5-6` on the key | how far is the floor before his feet free? Asked before he walks and on the way, and a mistake takes him over a cable or off a table, so the best eyes count, not the quickest. In 96 drawn rooms (`tools/way_eval.py`, 2027-01-01) `claude-opus-5-6` overlooked one thing, which reached 2 mm into his way, and a look took 2.5 s. Until then `claude-sonnet-5-6` low read the floor, just as quickly, but now and then it answers without a thought: in 6 rooms of 72 it said "free" where it was not ([MODEL_TEST.md](MODEL_TEST.md)). `gpt-6.2-sol` overlooked nothing in 36 rooms, in 4.5 s. `gemini-helium` was off by up to 20 cm and missed a cable once; `gpt-6-luna` said "free" in 6 rooms of 20 where it was not, so it does not stand in |
| `arms` | `claude-opus-5-6` low, running before he looks | `claude-sonnet-5-6`, `gemini-helium`, `gpt-6.2-sol`, `claude-haiku-5-5` on the key | how does somebody hold their arms? For "copy my pose" (`motion/copying.py`). Of 32 arms of drawn people Opus read half within 13 degrees, in 2.4 s, Sonnet within 16 in 4.4 s, Haiku within 20 (`tools/pose_eval.py`) |
| `search` | `gemini-helium` low with the key | `claude-sonnet-5-6` low with the web, `gemini-helium` with Antigravity, `gpt-6-luna` low | a quick question for the web, and somebody stands there and waits. On the robot, the same six questions each: with the key 3.1 s for a fifth of a cent, Antigravity 6.8 s, `claude-haiku-5-5` 7.3 s, `claude-sonnet-5-6` 7.7 s, `gpt-6-luna` 8.4 s and one date wrong. In an older test `claude-haiku-5-5` never found a basketball score, Antigravity 3 times of 4, `claude-sonnet-5-6` always |
| `point` | `gemini-robotics-er-2-preview` without thinking | `gemini-helium`, `claude-sonnet-5-6`, `gpt-6.2-sol` | where exactly is it? Made for robots, and right as often as the big ones in half their time: 1 s. For everything else that he sees it is not the best. He finds things with it, points at them and walks up to them (`abilities/things.py`) |
| `decide` | `gemini-decision-2` | `claude-haiku-5-5`, `gpt-6.2-sol` | yes or no, or which of these? It writes nothing and only says how likely each answer is, so it takes 0.6 s with a picture and 0.1 s without, and a thousand answers cost 12 cents. He watches for something with it (`abilities/watching.py`) |
| `note` | `claude-haiku-5-5` medium | `gpt-6-luna`, `gemini-helium` with Antigravity or the key | what of this conversation is worth keeping |
| `sleep` | `claude-opus-5-6` high | `gpt-6.2-sol`, `gemini-4-neon` with Antigravity or the key | tidy the whole memory, once a night |

Any part of Teddy can use this:

```python
from teddypi.mind.models import ask, decide, search
ask("Did he fall?", images=[jpeg], schema={"type": "object", ...}, job="judge")   # -> {"fell": False, ...}
decide("What Teddy sees.", {"open": "Is the door open?"}, [jpeg])                 # -> {"open": 0.97}
search("Who won last night?")                                                     # two sentences and where they are from

from teddypi.mind import agents                                                    # a coding agent, for as long as it takes
done = agents.work("Make the wave slower and test it.", cwd=folder)               # -> done.ok, done.text, done.steps
agents.work("Now the other hand.", cwd=folder, resume=done)
```

### What is left

`mind/accounts.py` keeps one file for all his programs about every plan and key (`teddy accounts`, and the page `/accounts` on
the dashboard). Finding out costs nothing: Claude Code says with each answer how full its windows are, and ChatGPT,
Antigravity and ElevenLabs say it when they are asked.

- **A plan that is used up** is left alone by all of them until the time that the provider has named, and the next one in
  the list does the work. An agent in the middle of a task hands it on with what it has done so far; the files are there.
- **When nobody waits** (`models.EVEN`: tasks, judging, notes, tidying up) the plan with the most to spare goes first: more
  left than time until it starts again. The first in the list has a head start of a quarter of a window.
- **A key costs money by the word**, so he uses one only within the free credit that the owner has told him of, `teddy credit
  gemini 10` for ten dollars a month, and what each answer has cost is counted. What a Gemini model looks up in the web is on top
  of that, but [the first 5,000 searches a month are free](https://aistudio.google.com/docs/pricing) and count as nothing
  (`accounts.searched`). Nobody has told him: never. The free credits
  that come with a plan have to be claimed on the provider's page first, and none of them is for `claude -p` or `codex`, which
  use the plan itself: [Claude](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-and-team-plans),
  [ChatGPT](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions),
  [Google](https://aistudio.google.com/docs/google-ai-plans). What uses the Claude key itself, like the lab's chat without
  a plan, gets its client from `models.paid()`, which counts too.
- **Antigravity** is Google's own agent on a Google AI plan. Its [terms](https://antigravity.google/terms) allow another
  program to give it work through its unchanged command line tool, and forbid using it as a mere way to the model. So it
  builds, thinks hard, looks things up and stands in for the others, but his looks through the camera, many times an hour,
  never go there. When it answers a question it can search the web but not open a page of it, so one with an address in it
  goes to the next. What does go there Google may use, and people may read it, unless *Telemetry* is off in Antigravity's
  settings. Until his human has said that it is (his setting `google sees`), Antigravity gets his code and questions for the
  web. A wish goes there as he has understood it, without the talk in which it came up (`<talk>` in a task), and the agent is
  told to leave alone his memory, pictures and logs. The key is not like that: what goes through a paid one
  [Google does not use](https://ai.google.dev/gemini-api/terms).
- **Pi** ([pi.dev](https://pi.dev), a copy of his own in `~/.local/share/teddypi/pi`, version 1.12) is a small coding agent
  that other programs can run, and one of seven in which Google [lets people use](https://blog.google/innovation-and-ai/technology/developers-tools/google-ai-ultra-eligible-coding-agents/)
  their AI Ultra plan until January 9, 2027 (`accounts.PI_ENDS`), with a monthly allowance apart from Antigravity's. Nobody
  says how big that is or how much is left; when it is used up, Pi says when it starts again. The route is `pi`, for whole tasks
  only: to use the plan as a way to the model for something else can close it. Google may always read what goes there, so there it
  is as with Antigravity, and it gets none of the robot's tools. The same program does the whole tasks on Google's key,
  `gemini`, with the robot's tools (each as a tool of its own, `"exposure": "direct"`: behind Pi's usual one for scripts
  the model for robots gets his pictures as letters and sees nothing). Each answer is counted, and it is stopped when the free credit is used up. Any model of
  Google's works like that, for example `TEDDYPI_MODEL_CODE=gemini:gemini-robotics-er-2-preview:low`. It has no web search, and
  asks `teddy search`.

### Signing in

What he can do himself he does: ChatGPT's sign-in is renewed without anybody (docs/BRAIN.md). When a provider turns him down
all the same, or a sign-in ends within three days, all his programs know at once, and he asks, once a day. He begins a new one
himself (`mind/signin.py`), and his human opens a link and types a code. Any of these starts it: "sign in to ChatGPT" (the
deep half and the Claude that stands in for it have the tool `sign_in`), the button on `/accounts`, `teddy login codex`,
`claude`, `antigravity` or `pi`. The provider's own program does it and waits for a quarter of an hour. If it is missing, it is
installed first. ChatGPT shows him a code that he can say aloud; Claude and Google show one at the end that somebody has to
paste on the page. For Pi Google sends the browser to an address on the robot, which it can't open from anywhere else: that
address is what goes on the page, and Google wants the whole of it again after seven days. No password ever comes to him.

## The voice

- **Agent.** At the first start with an `ELEVENLABS_API_KEY` the robot makes or updates an agent called "Teddy
  (TeddyPi)" in the owner's ElevenLabs workspace, with its tools, from the definitions in the code. After that it only
  checks. The voice is the one called Teddy in that workspace (`ELEVENLABS_VOICE_ID` picks another).
- **What is sent.** The prompt (soul, role, moves, what he knows, the body, the time) goes with each conversation. The
  agent keeps no sound and deletes transcripts after a day.
- **Hearing.** Transcription is `scribe_v3_live`, with the names Teddy and Tony as hints, and the model starts thinking
  before it is sure that a sentence is over. The agent keeps the words to itself until the turn is over, so a second
  transcription reads along for "stop", for words that are not for him, and for whoever talks over him
  (docs/COMPANION.md). News that comes before he has said a word waits until he has, 0.7 s at most
  (`Talk._answers_first`): else ElevenLabs puts what they asked in front of their next words once more, "Go home. Wait.",
  2 of 707 times (2026-12-25). After a lone "Hold on." or "Stop." that has ended a move ElevenLabs sometimes waits for
  more, 2 of 5 times, and makes one sentence of it and of what comes 4 s later: "Hold on. Go on." His body stayed locked
  then, because such a sentence is a stop. What the second transcription has read that long after the stop is a sentence
  of its own (`Hub._as_read`), as it always is when ElevenLabs is quicker.
- **Patience.** Turn taking is set to normal. Tried on 2026-12-23 with 12 sentences that have a pause of half a second in
  the middle: eager took 4 of the pauses for the end, normal 1, patient none. After whole sentences all three are equally
  quick, within 0.1 s. Patient is out because a lone "Stop." then took 5 s in 2 of 8 tries.
- **Several moves in one breath.** "Wave, then bow, then turn left" is one `act` with the rest in `then`. The next one
  starts when teddyd reports the one before it as done; a stop, a failure or another `act` ends the row.
- **Ten squats, and counting them.** Asked for five squats and to count them, he wrote "One. Two. Three. Four. Five." into
  his answer, and had said it before his first squat was over, 3 of 3 times. Then two more he counted and did not do, and
  asked how many were left he guessed (2026-12-25). So the robot counts: with `aloud` in the call to `act` it says each
  number by itself, from a recording, when teddyd tells that the next one begins (`Talk.body_says`), and on a walk, which
  is all one part for his body, by the clock. While anybody talks it leaves the number out. And it counts only when
  somebody has asked for that in words (`COUNTING`): squats beside a story he wanted to count as well, 4 of 5 times, and
  when the story was over "Four." came out of nowhere. His body does a move five times at most at one go, so twelve are
  three goes (`in_goes`), and he hears of twelve. Up to ten push-ups are one piece for it: those he counts by the clock,
  too, and "do push-ups" are three. Whoever talks to him meanwhile has him reminded of which one he is at and how many are
  to come. A walk that he is to count waits until they have heard him: "I'm still learning to walk, so I may wobble"
  lasted as long as his first three steps, and he counted none of them.
- **Not yet.** "Take three steps, and tell me when you are there": he said so with the first step, 4 of 4 times, and then
  nothing more. So whatever they want to hear later goes into the row of moves as well, in words (`then: ["walk_forward
  2", "tell them that you are there", "bow"]`), and he is told when its turn has come (`REST_OF_IT`): 30 of 30 times he
  said it there. 5 of those times he had also said it at once, in a paragraph of its own ("Sitting down.", an empty line,
  "Done. I am sitting now."). As long as something is still to come, only the first paragraph is heard
  (`ElevenTalk._for_now`), and when its turn has come he is told that they have not heard a word of it (`ANEW`): once his
  story had no beginning. "Do five squats and tell me a story meanwhile" is not such a row, but he put the story behind
  the squats, 3 of 6 times. With "meanwhile" or "while you do" in their words it stays out of the row, and he is told to
  begin with it now (`SAY_NOW`). So does a question that has nothing to do with the move: "Turn left. What's your
  favourite colour?" had its answer only after the turn, 3 of 8 times (2026-12-29).
- **Look when you are there.** "Turn around, and tell me what you see" are two calls in one breath, and "sit down, and
  then describe the room" may be, too. For looking around he stands, so he would have got up again before he sat. A look
  that is asked for together with a move is a step of the same row (`Talk._sees_then`): the picture of what is ahead is
  taken when the last turn or step is over, and he looks around at the very end. While he only waves it need not wait. How
  far he got he is told in passing, just before what he sees: asked to speak of that first, he made up the view, 1 of 6
  times (2026-12-25). When both calls came at the same instant he looked while he was walking already, and never told them
  what he saw, 2 of 47 times: so what moves him and what looks goes in turn, in the order in which he asks for it
  (`IN_TURN`; a stop waits for nothing). 6 of 35 times he forgot to look at all, and after a bow or a wave 2 of 12. Then
  the code looks for him, with their own words as the question (`Talk._forgotten`), and to the side that they have named:
  once for each thing that they say, and only when he is somewhere else than before or has said next to nothing. "Turn
  back to me" is `face_human` whatever he calls (`TO_ME`): by degrees, 5 of 11 times, he ends where they were before. And
  what depends on what he sees waits for the look (`IF_SEEN`): "if somebody is to your right, wave" he did at once, or in
  one breath with the look, 2 of 32 times, and said that somebody was there.
- **Once is enough.** Told what he saw he bowed once more, 2 of 20 times, looked once more, 9 of 223 times, which takes 3
  to 11 s, or went the same way once more, 7 of 160 times: of "take a step back, and tell me what is there" he made four
  steps, and he turned away from whom he was to wave at. So he is told by name what he has done since they spoke (`DID`),
  and none of it is done again for that, unless they said "again", or it is a way and he has to find something or to get
  somewhere (`SEEKS`). Asked for the same look again, also in other words or with his head turned to where he has just
  glanced, he is given what he has just seen (`Talk._seen_now`), and while somebody still looks at the picture he waits
  for that. Whether he has told them already the robot reads in his words: "I am up." does not count (`AT_THAT`). "What do
  you see, and what day is it?" The day he told them at once, and with what he saw a second time, 4 of 4 times. So he is
  told in his own words what they have heard already (`HEARD`): once in 29 times since then.
- **Something in his hands.** "Hold this" is `take` and "pick that up" is `pick_up` (docs/MOVES.md, "Picking something
  up"). He wanted to see first what it is, 6 of 15 times, and 3 times he told them and never took it (2026-12-28). So he
  takes it first, and a look before that is sent back once (`TAKE_FIRST`). Whether he has it he knows only when his hands
  have told him (`felt.hands`), 4 to 7 s after he has begun. So the answer to the call says that there is nothing in them
  yet, and what he has to ask for: "hold it between my hands" (`HANDS`). When he only says so and does nothing, 2 of 18
  times, he is told (`READY`). What his hands feel he is told at once (`Talk.feels`). When they want to know what it is,
  the code looks for him then, with his head down (`Talk._see_his_hands`): before that he saw his empty hands, or he made
  up that it feels like a stone, 2 of 6 times. As long as he holds something out any other move would let it fall. So that
  waits until they have taken it or he has put it down, 9 of 9 times, and he says so (`HANDS_FULL`). What is hot, sharp,
  full or heavy he refuses, because somebody is right in front of him. As long as his rule named that as an exception he
  took hot coffee, a knife and a full glass, 6 of 12 times. Now it comes first in the rule, and the code refuses it as
  well (`RISKY`). With "you would drop it" as the reason he refused an empty cup, too, 5 of 5 times. Now that somebody is
  there is the reason, and an empty cup is one of the examples of what he takes: 15 of 15 things refused that he should
  refuse, and 15 of 15 taken that he should take. All that was tried without his body.
- **Not yet, never no.** "Can you whistle?" was a plain no, 10 of 14 times, although a program can. "Teach yourself" sent
  him daydreaming about ways to move, and a new limit for his neck he refused, 4 of 4 times (2026-12-28). So two tools of
  his change himself. `settings` (docs/SELF.md) finds how he is set by a few words, sets it at once and shows the
  difference in the same breath, and `undo` takes it back: all that he had set for that wish, and for "undo what you have
  changed today" all of today's (`_to_take_back`). It had been the last of two changes, and he had not said that the other
  one stayed (2027-01-01). Where it could hurt him the code asks first, and his next call counts as their yes only when
  somebody has spoken since. The answer to the call names that next call word for word (`ASK_THEM`): without that he only
  turned his head to the side, 1 of 2 times. The names with their units stand in the tool, so he picks the right one
  himself, 11 of 15 times. The rest he is shown what there is and calls again (`WHICH`). A sentence that breaks off sets
  nothing and builds nothing: from the first sound of a number he had made a number (`BROKEN_OFF`). Every value stays
  until somebody changes it, so "keep it like that" needs nothing (`KEEP_IT`). "Make that your default" writes it into his
  code as well, within seconds (`AS_DEFAULT`), and so does "make it permanent" (`LASTS`): that had sent him to his
  workshop, and when he was only told that it stays anyway, he said that it was in his code now, 9 of 9 times. `build`
  hands what he cannot do yet to his workshop, with the last lines of the talk. When it is there (event `built`) he says
  so and shows it, after what he is doing and after his words, and asks first where the workshop wants a yes. When it has
  to wait, because a plan is used up or a sign-in is over, he says that and why, and offers to begin the sign-in. While
  nobody talks to him he says it to whoever is still near, and tells it again at the next talk (`Hub.about_himself`). When
  he has only said no to something they wish for, the code tells him once to build it, if a program could do it
  (`NOT_NO`), and also when he has answered an order with "Shall I try that?" (`OFFERED`). Only after an order
  (`tells_him_to`): greeted after three days off he told of his new walks, "I can walk like a zombie now", took that for
  an offer of his which they had asked for, and walked off, 2 of 3 times (2027-01-01). Of 1,210 such first exchanges 342
  would have sent him off, now none. Of 24 wishes he then began 18 himself and handed 3 to his deep half. Flying and hot
  coffee stayed a no. "Get up quicker after a fall" he only looked up among his settings, and that none of them does it
  was the end of it, 3 of 4 times. Now the answer to such a look names both next calls, when it was a wish and no question
  (`SET_OR_BUILD`, `A_QUESTION`): built 4 of 4 times. "Map this room and remember it" begins a map and not only a look
  around, 3 of 3 times. What he has built he takes out again and puts back in, by its name, and `build` also runs any
  other branch of his ("run the branch with the new walk", "go back to main"): 14 of 14 times (2026-12-28, his voice
  without his body). Asked which there are, he names the newest and what is new in them (`workshop.branches`).
- **What he has taught himself** stands in his prompt with what it takes, and he does it with `ability`, or like a move of
  his: "whistle, and then bow". What comes of it within 0.3 s is the answer to his call. Of anything longer the event
  `did` tells him, and then he goes on with the rest, but his feet and his eyes need not wait for it. A "stop" ends it,
  and nothing comes after it. He did 12 of 12 such wishes at once (2026-12-28, his voice without his body). With maps of
  rooms, finding things, walking up to them and keeping an eye out there was more to learn, in 26 talks in a pretended
  room (2026-12-29). His model reads the first 600 characters of what he has written about each thing: with half of them
  "for ten minutes" became an hour. "Go to the red ball" was "I can go and look for it, if you like" (`OFFERS`), and "come
  back to me", from the ball, the way to his own place (`UP_TO_ME`). "Tell me when somebody comes in" he wanted to have
  built, and for a red ball he looked all around, 12 s, where `find_thing` takes 4: now the code sends him to what he has
  already (`HAS_THAT`). And when he had turned to the door to watch it, he said that somebody had come in, 4 of 12 times.
  An ability that has only begun says so (`goes_on`), and then he does not speak of it a second time: 0 of 20. Only what
  is under `but` he adds then, that he can't see the door from there for example: 5 of 5. When one breaks because of a
  mistake in it, his workshop is at it already, and he is told so (`PUTS_RIGHT`): he had only promised to have a look at
  it, and had not known more (2027-01-01). In the end he did 32 of 32 wishes to watch for something and 18 of 18 to find
  it, point at it or go there, each with the ability made for it, and the first word came after 0.6 s.
- **Any sound.** "What does a lion sound like?" was a whistle, or a wish for the workshop and there in some minutes. Now
  ElevenLabs makes whatever it is, `sound` in `abilities/sounds.py`: there after 0.6 to 1.8 s, for 10 to 220 credits, and
  kept for the next time. Rain, or the sea while somebody reads, goes on for ten minutes or until "stop". He understood 21
  of 21 such wishes, also "roar like a lion and put your arms up" and "wake me at seven with birds singing" (2026-12-29,
  his voice without his body), and then 30 of 30. So that such a row takes no second question to his model, a step of it
  may say what the sound is of: "sound of a lion" (`talk.values`), and that goes for whatever he has taught himself. The
  rain does not hold up what comes after it, a door bell is heard over it, and the sea takes its place. "Quiet now" was
  once in four one second of the sea over the sea, which went on: that ends it now, and when he says that it is quiet and
  it is not, he is told so (`PLAYS_ON`). Asked for as bare samples the sounds came in stereo and played at half speed:
  another model heard a cow in his rooster. As MP3 they say so themselves, and it heard a rooster, a cat, a dog, a fire
  and a door bell, 10 of 10 each. Eight of his gestures that mime something noisy have a sound of their own
  (`sounds.GESTURES`), made once and played along. "Walk like a zombie and moan": he said "Moaning included", and it came
  9 and 11 s later, when he stood again. What is only to be heard begins at once now beside such a walk, a dance or a
  gesture, but after a walk or a turn that leads somewhere (`Talk._only_plays`, 2027-01-02). Beside such a walk it is no
  longer than the walk when nobody has said how long: he had taken 20 s, 4 of 4 times, and stood there moaning.
- **How he works.** Asked how or why he does something, `settings` answers from docs/HOW_I_WORK.md (`mind/myself.py`), in
  10 to 70 ms and with the settings that belong to it. The questions that it knows stand in the tool: 16 of 16 answers
  were right, the first sound after 0.55 s. What visitors ask he does not look up, he makes it up: he was "about a year"
  old and "Claude Opus", and said that nothing he hears leaves the house (2026-12-29). So that stands in his prompt: his
  age and his models (`mind/soul.py`), his size and his maker (`soul.md`), and where sound, words and pictures go
  (`roles/voice.md`). Since then his age was right 8 of 8 times and his models 5 of 5, and none of 14 answers said that it
  all stays in the house.
- **What is new in him, and that he was off.** Switched on with a newer version after three days, he knew of neither:
  "What's new?" he took for the news of the world, he could not say how long he had been off, and last night he had "stood
  still" (2027-01-01). Now `NEWS.md` says what is new, in his own words: a line for whatever somebody who lives with him
  notices, added in the same commit. At his start `mind/since.py` notes the lines that had not been there before. For a
  week they stand in his prompt, and one event remembers when they came. First the lines with words in quotation marks,
  which somebody can say to him at once: after those three days 33 were new, 15 of them find room, and games had come
  after the edge of a table and his memory card. What he has built himself stands there, too, each with its time, from the
  records of his workshop (docs/SELF.md). When somebody had switched him off, for how long and until when he has from the
  last row that his body had written (`pulse.csv`), and the code puts it into words: of 10:56 he had made "quarter to
  eleven", 3 of 3 times. Distances he gets in words as well (`when.metres`): "about 80 cm" had been half a metre. Since
  then he told real news 7 of 7 times and how long he had been off 7 of 7. On the first day he tells one new thing by
  himself, once, to whoever greets him or asks how he is. That hint has to stand at the very end of his prompt: in the
  middle of it he told it to nobody who only said hello, 0 of 5, at the end 6 of 6. Asked to show something new he mostly
  begins to follow them, because a kick needs a ball.
- **"A bit slower, and with the other hand."** `act` takes `how`, in their words. `voice/changes.py` makes numbers of them
  without a model, `BodyClient.vary` makes the move in a second or two (docs/MOVES.md), and he does it while he says so.
  He is told the name of the new move, so "always like that" is one call of `settings` ("usual wave", or any other
  gesture): 6 of 6 times. Of 24 such wishes he did 23 at once and began to build one ("like a queen"), with the first
  sound after 0.6 s (2026-12-28, his voice without his body). With every new wish he says all the older ones again
  ("slower and bigger" for "Bigger!", 6 of 6 times). So of a move that he has just made he changes only what stands in
  their own words. "Even slower, and with the other hand" is slower than what they have just seen, also when he names his
  plain wave with that hand for it (`_even_more`). And "show me all your waves" are all of them, each once: he had left
  one out, 1 of 3 times, or done the first three times over and the others call by call, so the code puts the rest behind
  his first ones (`_all_of_them`), and the same with kicks, poses and dances. "I like the second one" is the second that
  they have seen since they last asked for more than one of them, and the code knows it from his body (`_that_one`,
  `which_ones`): he had counted in his own list, where one wave stood twice, and made the wrong one his usual wave
  (2027-01-01).
- **"Take bigger steps."** Of a walk only how long his steps are can change (docs/MOVES.md), and new ones he tries in his
  head first, some seconds, so he is told to say that before. How many steps and how big the code reads from their own
  words (`how_many` and `strides` in `voice/changes.py`), for "a step to the left, and then two big ones ahead" from the
  part about each: "two big steps to the left" were ten to him, without a word that they were to be big, "not such big
  ones" were "a little longer than usual", and "can you take a giant step?" was a daydream about a quicker walk (30 talks,
  2026-12-29). With such steps he goes on until they want it otherwise (`Talk.strides`), also to somebody and back to his
  place ("walk to me with long strides"), under the plain name of the walk, so that "faster" knows it. "And back" is as
  far as he has come, not as many steps: after 20 cm with big ones he had gone 26 back. Only "always" or "from now on"
  makes a setting of it, whatever tool he takes: he had kept "a bit slower, please" for good, and "always take small steps
  from now on" he had promised and not kept, 4 of 4 times, because he wrote "default" for it. When he sets it for two of
  his walks at once, "undo that" is about both. Now and then he takes the workshop, a daydream or a look at his settings
  for it, and builds what he has. Then the code makes the walk of it that they have asked for (`Talk._such_steps`).
- **"Come here like a zombie."** He has nine ways to walk like somebody else (docs/MOVES.md), and any of them takes him to
  somebody, too (`Talk._as_somebody`), whether he calls for the way to them or only for that walk, and "now like a
  penguin" is the rest of the way. Which of them they mean the code reads from the names and descriptions of his walks
  (`changes.as_who`). "Like a monkey" is none of these: then he is asked once which of his own comes closest, and that is
  his gorilla. "From now on walk like a penguin" he had set for his usual penguin, or for a "walking place", 2 of 2 times,
  and walked as ever, so the code makes the setting of it (`Talk._always_as`). At "walk normally" he stood still, 1 of 2
  times, and "now like a penguin!" came only when the zombie was over, 2 of 4 times (2027-01-02). "Show me all your funny
  walks" were thirty steps ahead, almost two metres, and for so few at a time he does not look at the floor first. So from
  three of them on he takes four steps of each, and walks back after it (`Talk._back_each_time`). "Now like a penguin!" on
  his way to somebody he had called for as a zombie like a penguin, and came all the way as a zombie, and "walk normally"
  there was a `stop`: what they say counts now, and he goes on to them (2027-01-02).
- **"A bit to the left", while he walks.** He had broken off the walk, turned on the spot and forgotten the rest of the
  way. Now he goes on in a curve (op `steer`, docs/CORE.md), and what was to come after his walk still comes. The code
  reads the side, how far and how many steps from their words (`on_his_way` in `voice/changes.py`), whichever tool he
  takes (`Talk._on_the_way`): "a bit" is 20 degrees, a side alone 45, "straight on now" is where he faces, "ten more
  steps" count from now on, "go on" is 20 and "keep going" 40, and with "that's far enough" the next step is his last. He
  counts aloud up to the new number. A turn by more than 90 degrees, one on the spot and "turn left, wave and turn right"
  end the walk as before, and "stop" stays the reflex. His model asks for left and right each time, but "Keep going." it
  only answered ("Two more steps."), and "straight on now" too, 17 of 18 times, and for "that's far enough" it took
  `stop`, which freezes him in the middle of a step. So clear words of this kind his body has from the second pair of
  ears, about half a second after they are said (`Talk._goes_as_they_say`), and a note tells him so before he answers:
  with it 12 of 12 answers fitted, and none of them stopped him. It also says what still comes after it, or he says "No
  bow, then." and bows. What is about more than his way ("keep left of the chair"), what seems to be for somebody else,
  and a "go on" in the middle of his story are left to him. A walk of five steps or fewer he begins without a look at the
  floor. Sent on by more than that he looks from then on, without a stop (`BodyClient.steer`). Only when his head is
  turned to somebody beside him he takes five more at most, and for the rest another walk, before which he looks ahead.
  Tried on the simulated Teddy and in writing with his model, not yet with his voice (2026-12-31).
- **"A bit further", while he turns on the spot.** That had begun a new turn, by 20 degrees from where he was just then,
  and the rest of his row was gone. Now it is 20 degrees on top of the turn that he is in, "further" 45, "keep turning"
  once round, "only ninety degrees" so many in all (`round_to` in `voice/changes.py`), and he does not stop for it
  (`Talk._turns_on`). His body corrects a turn after every go until he is where he was to be (`Turning.to` in
  `motion/around.py`), so whoever only steered that go would see him turned back. The voice ends that errand instead,
  waits for the go, and turns the rest itself (`turned_on`). Of two such wishes in one go only the last one counts: the
  first had turned him back 20 degrees afterwards. "That's enough" ends every errand with his feet together, also on his
  way to somebody ("that's close enough"), and what was to come after it still comes. Clear words his body has without his
  model here, too. For "that's enough" his model used `stop` as well, which freezes him in the middle of a step and
  forgets the rest: 3 of 10 times when the note said that his body does "it" by itself, and 6 of 6 times when it said not
  to call `stop`. Since it says that his body does `stand`, which is what his rules name for these words, 0 of 34 times.
  With his real voice that note came a tenth of a second after he had called `stop`, 2 of 2 times. What cured it is the
  tool itself, which says what it is for: a calm "that's enough" is `stand` for him now, 24 of 24 times without any note,
  and a warning, "don't!" or "no further!" still `stop`, 38 of 38. "That's enough, or you will knock over the lamp" was
  `stop` only 3 of 8 times, so his body no longer waits for the end of that sentence: he ends his walk while they are
  still saying why (`enough_so_far`), and does not end it for "keep going until I say that's enough". Such trials need all
  that he is told on the robot: with a shorter prompt the first of these notes had looked like the cure. A move that he
  does not have ("can you fly?"), asked for on the way, no longer loses what was to come after it. "No further!", "don't
  go on" and "not another step" are the same as "that's enough", for his walk and for his head: they had sent him on for
  twenty more steps, because of the words "further" and "go on" in them (`NO_FURTHER`). "That's enough" is just as gentle
  while he follows somebody or copies their poses, or whatever else of what he has taught himself moves him, and so is
  "stay here", when his model does `stand` for it: the ability is told that it is over (`abilities.end`). Else he had
  stood up straight and then gone on following them. Tried like the walk (2026-12-31).
- **"A bit to the left", while he comes to somebody**, goes back to his place, looks for a thing or follows. There his own
  eyes lead him, and they have seen something that he has not. His model asks for a turn, and that was the end of his way:
  he turned and stayed there, without a word about it, 2 of 2 times (2027-01-01). Now he turns that bit, takes four steps,
  looks for them anew from there and goes on to them, and what was to come after it still comes (`Talk._round_it`). "Turn
  around" and "ninety degrees to the left" still end it.
- **"Dance to this."** What the voice gets is words, so it does not know whether music plays. The code does: his
  microphone feeds `motion.beat.Ears` all the time (docs/MOVES.md, "To the music that is playing"), and as long as a
  conversation is open he looks every two seconds whether a beat has come or gone, and is told so
  (`Talk._listens_for_music`): asked whether he hears the music he had looked for it with his eyes, for up to 11 s, and
  said no, 3 of 3 times, and once he still heard it when it was over (2026-12-29). A dance is one to that music when he
  knows that it plays, or when they speak of it (`Talk._to_what`): right after his own words he hears no beat for a while.
  If there is none yet he says that he listens for it and is quiet. "Play Jingle Bells and dance to it" and "put on a song
  and dance" are his own music box, whose beat he knows: he had played the song and stood still, danced without one, or
  danced first and played it then, 4 of 12 times. Without any music he does his usual dance at once, to its own tune, and
  a dance that they name is that one. It goes on for 45 s, for as long as they have said, or until they say stop. "Don't
  stop" makes it longer without a break, and whatever else he is to do ends it at once. As long as it stood among the
  moves that he is still learning he took it for something that he cannot do yet, and wanted to build it, 3 of 6 times.
  Now it is one that he can do and that is new to him. In the last six talks he danced 15 of 15 times when music played,
  all of it in a pretended room: no real music has been tried yet.
- **A word as he begins.** When he had once begun to move or to look without a word, he did so for the rest of the
  conversation: 14 of 73 answers, 10 of them in 2 of 9 conversations, with up to 18 s of silence (2026-12-25). Since the
  answer to such a call tells him that they have not heard a word from him yet (`IF_SILENT`), the longest was 1.9 s, in 76
  answers. Now and then his words were on their way by then, and he said them twice, in a second paragraph ("Five to the
  right.", an empty line, "Five to the right. I am moving now.", 4 of 51 answers, 2026-12-29). One that says nothing new
  is not heard (`ElevenTalk._repeats`), nor is one after the call that only repeats what he said before it. And none that
  tells of the end of a move while he is still at it: "Bowing. Deeper.", an empty line, "I am back up." (`OVER_BY_THEN`, 9
  times in 277 trials, 2027-01-01). That nobody was there he kept to himself, 2 of 9 times: when he says nothing about
  what he has seen for 4 s, he is told once that they are waiting for it (`Talk._keeps_it_to_himself`).
- **Quiet until he has seen it.** Told that he had begun, he asked for the same look once more, in 1 of 8 conversations
  three times a second and up to 150 times, and meanwhile he said that he could not sit down. And until he saw something
  he filled the time: "Still looking. One moment.", 25 of 85 times (2026-12-25). So a call that he repeats, and a look for
  which he has said a word already, is answered when it is over, or when there is something else for him to answer
  (`Talk._in_the_end`). While one of his calls has no answer he hears everybody and answers after the usual time, and when
  it comes late he says nothing to it: 10 of 10 times. Asked for a joke as well, he is answered at once and tells it while
  he looks. Whatever else he writes about looking before he has seen anything nobody hears, nor what he claims to see by
  then ("Waving. I can see somebody in a grey coat."), nor a thought about his own tools ("I'll call `act` with turn_left
  90", 1 of 45 times). Since then he filled the time 1 of 70 times.
- **First the words, then the move.** "Count down from five, and then clap": his answer and the call come together, and he
  clapped at "five", 3 of 3 times (2026-12-25). And in 8 of 24 such answers he called first and spoke afterwards, and
  bowed before the joke. So he says `after` in the call: while he moves it means "when this move is over", and while he
  stands still "when they have heard what I say now". The move waits for the last word (`Talk.says_first`), and a stop
  meanwhile ends it: 23 of the last 24 times all of the words came first, and once he had not said `after`. Without it the
  move waits only for a long text or three short sentences that are still to be heard. The rest he says while he moves.
  Whoever talks to him while the move still waits has him told that it is about to begin (`ABOUT_TO`): asked how he was,
  he had said that his three steps went fine.
- **Games.** His model knows the rules and plays them badly. At "I am Simon" he took the part himself, 3 of 4 times,
  because the rule in his prompt had a good order of Simon's in it; now that it says what to answer then, he says "Ready."
  and waits, 11 of 11 (2027-01-01). A bare "take a bow" he leaves undone, and his arms, which move while he talks, stand
  still, too (`hands.STANDS_STILL`). At "Let's play red light, green light" he had set out at once, 3 of 3 times. Now he
  goes at "green light", five steps, because for more he looks at the floor first and began 3 s late, and at "red light"
  his body stands 0.7 to 0.8 s after the word. That is his model's own `stop`, no reflex. Hide and seek: he counted twice,
  or said "Ready or not, here I come" and stayed where he was, 1 of 4 times; told so, he took five steps ahead and looked
  all around. So his body sets out by itself (`Talk._is_to_come`), also when after the count he only holds his hands
  before his eyes, and not before he has counted as far as they said (`_has_counted`): once he had called for his legs at
  three, and the rest of the ten was taken for a second count. He came 22 of 23 times. And "Simon says wave" had brought
  "Waving." and nothing else, all three orders in 1 of 7 talks: when he only says what he does he is reminded to do it
  (`SAYS_DOING`). When "Wave." is all that they have said and he only agrees, his body begins without asking his mind
  again, and while he is still talking (`Talk._agrees`). "Sit down." "The floor is cold." he has to think over, and before
  a kick whether somebody stands there. "Thank you." and "Listen." are names of moves, too, and no orders. "Let's see
  which of us can stand on one leg longer" is one (`CONTEST`): "That seems fair. You will probably win.", and he stood on
  both.
- **"Rock, paper, scissors!"** (`voice/games.py`) His model had rock first, 6 of 6 times, and when it had seen the other
  hand it changed its own, or said nothing of having lost. With a sign that was drawn for it beforehand, it said that one
  in 5 of 13 rounds, another in 2, and in 6 "Ready." or "You first." So his program plays the round: it says the sign from
  a recording as soon as he has their words, looks at their hand, reckons who has won, and until he is told that nobody
  hears what he makes of it himself (`ElevenTalk._begins_a_round`): his sign came at once in 40 of 41 rounds, and the
  winner was right 39 of 39 times. Is no hand there, he asks for it and looks again. It keeps the score, too: at "best of
  three" he had counted a draw as a point for whoever was behind, 2 of 2 times, and since then 12 of 12 right. He gets it
  the way it is said aloud, "two to one for them": from "none for you and two for them" he had made "Two to one." when
  they asked him later.
- **"I spy."** He gave the thing away as soon as he had looked, or in the end it was "the lamp", where there was none, 0
  of 6 right. What he spies the model with eyes takes from his picture now, and he gets the sentence with its first
  letter: 25 of 25 right. When it was his turn he began with "I spy, with my little eye" all the same before he had
  looked, 4 of 4 times. So nothing of that is heard until he has (`ElevenTalk._not_yet`), and when nothing else is left,
  his program says "Let me look." Whatever he does first at his turn, a look or the sentence, begins the one look for a
  thing that he has not had yet. Whose turn it is the code reads from what they have said (`games.his_riddle`), else "No,
  guess again." would have brought a riddle of his own in the middle of theirs.
- **"I'll show you a move."** (`voice/lesson.py`) He takes `learn_move` for it (docs/MOVES.md), and when he only says "Go
  ahead" or "Move my arms as you like", 3 of 15 times, he is reminded of it (`TEACHES`), and what he says of loose arms
  before they are is not heard (`ARMS_FREE`). When his arms are loose, his program says so. Told to keep quiet until then,
  he said "Go ahead, my arms are yours" all the same, 6 of 6 times, 2 to 5 s too early, and three times with the sign for
  a handshake in front of it, so that he would have held out a stiff hand just when they took it. And when his program had
  spoken he said it once more, 7 of 7 times. So from his call on nobody hears or sees what he makes of it himself until
  they say something, or the move is learned (`Talk.first_word_t`): 23 of 23 times. An ability that says things itself
  says so in its docstring, "he says himself". While they move his arms there is no second lesson, or these would become
  stiff in their hands: he had called for it once more at "I move your arm, and you remember it", 1 of 7 times
  (`STILL_IN_IT`).
- **"No, wrong. Let me start over."** In the middle of such a lesson he stopped it for good at these words, 2 of 3 times,
  and nobody noticed any more where his arms went; the third time he did nothing, and his arms would have done after them
  what was wrong. Now his program begins the lesson anew by itself, at the first of these words (`lesson.starts_over`,
  `Talk._from_the_top`). "Up, and up again" is none of them: so people talk while they show it. When they say only after
  it that it was wrong, the next one takes its place. "Let me show you another one" was learned in the place of the one
  before it, which had been a good one, 2 of 3 times (2027-01-02). So the last one makes room only for somebody who begins
  anew or corrects it (`CORRECTS`), and never after they have spoken of another one (`ANOTHER`); it then waits in the
  folder `deleted` beside his moves. He learns one at a time: a second lesson begins when he is through with the first, or
  his motors came on in their hands.
- **"This one is the helicopter."** was one more lesson for him, 1 of 3 times, or the name went to the move of the lesson
  before. What they call it goes to the move that they are showing him, or have shown him last, and the way the second
  pair of ears has it: "the royal wave" was the "royal way" to his own, 5 of 5 times (`lesson.as_read`). Has it no name
  yet, his program asks "What do you call that?" His voice had not asked, 1 of 15 times, or had said "My turn." once more
  instead, 3 of 12 times. "A new wave" is what the move is to be, and no name. One that he makes up himself he has to keep
  (`KEEPS_NAME`). "Up and down, and up again. That's the royal wave.", said while they show it: "Up. Down.", and the name
  was lost, 1 of 2 times (2027-01-02). So his program notes it, one second after their last word, unless his voice has
  done it (`lesson.its_name`). "That's the hard part." is no name.
- **"Let me look."** Asked about the weather he said "A moment. I am looking at tomorrow", and nobody was looking, 2 of 27
  times (2026-12-25). When his answer ends with such a promise, he has used no tool and nothing else is under way, he is
  told so half a second later and does it (`Talk._leaves_it`). It is the same when he only announces a move that they have
  asked for, "Looking straight. Now the turn." (`ANNOUNCED`), or says "I will try more" after a daydream that has found
  nothing (2026-12-28). A daydream only changes what he can do already, so then he is told to build it (`NOT_IN_A_DREAM`).
  Better steps he goes on looking for by himself (`LOOKS_ON`).
- **Stories to their end.** Whatever he could not say because somebody talked over him is "..." in the conversation's
  history. The model takes that for a way to talk: once two stories had been cut off it left 2 of 3 later ones without an
  end, whatever its instructions said (2026-12-25). So the robot tells it to go on when a story stops like that and nobody
  is talking, also after three words, and also when he has only ended the sentence after "go on", "...by its sound, before
  it came into view." Told "go on from there" he brought another piece and stopped again, six times in a row once; told the
  last words that were heard of him (`FROM_THERE`) he told all the rest at once, 13 of 13 times. Told in passing, right
  before their next words, what the dots mean, he broke off none of 29, but then "go on" led him to another story, or to
  the end of this one, 5 of 15 times, and he did not take up the walk that "wait" had ended: so he is not told.
- **Told to stop in a story** he is told in the same line that he is quiet now, and what they last heard of him
  (`Talk.stopped`). With the word alone he called the `stop` tool, too, 8 of 30 times; told first that his body is still,
  he talked on or began the story anew, 8 of 60. Like this he did neither in 30, and "go on" took him to where he had been
  instead of back to the beginning (2026-12-23). The rest of the story is not in its history, though, and it went on for
  one sentence, or began anew after all. So as soon as he has answered whoever talked over him, or somebody says more, he
  is told in passing all that was left of it, and that it is to be told from its first word to its last, but only when
  they ask him to go on (`Talk._keep_the_rest`). Like this he told 18 of 18 stories to their end, in the same words, also
  after a second "wait", and 8 of 8 times he left the story alone when they wanted something else. Told only the next 30
  words he ended the story where these did, 3 of 12 times. A story that he had left unfinished himself ("A bear once...")
  he is told to tell to its last sentence. When a "wait" has ended a move, too, the same line names what his body had not
  done yet, "squat 4" (`UNDONE`): asked to go on he had gone on with his story, and left his squats (2026-12-25). What was
  left of an older story he is not told any more once a newer one has been cut off. And once in six times he said
  "Waiting." and told on for 40 s, all in one answer (2026-12-25): of such an answer only the first sentence is heard, and
  the rest is kept for "go on" (`ElevenTalk._a_word`). Of one that only ends the sentence in which they have stopped him
  nothing is heard: after "The picture is on my page, under" and "Stop." it was "Under Pictures and clips.", twice
  (2027-01-01).
- **The time.** His instructions say what time it was when the conversation began, and that may be two hours ago. When
  somebody talks to him and he last heard it more than a minute ago, he is told it in passing (`Talk._keep_time`), as a
  `<clock>` that is only for when he is asked: as one of the `<senses>`, which he may remark on, "it is three in the morning"
  was in every fifth of his answers, now it is in every twentieth (2026-12-25).
- **What the prompt leaves out.** The factory's recordings (nobody has written down what they look like), and all but four
  of the lessons about his own servos. He can `recall` those. Moves he dreamed up that differ in one number are one entry,
  `crouch_2cm/3cm/4cm/5cm`: half the words, and "Lift your left foot three centimetres" was right 6 of 6 times.
- **When the model is slow or gone.** If it has not begun to answer after 2 s, ElevenLabs asks the other one by itself.
  If ElevenLabs does not have it any more, the agent gets the other one and he keeps his voice.
- **When ElevenLabs is out of reach** nobody else speaks for him (owner, 2026-12-22). Somebody who talks to him hears "I
  can't reach my mind right now" in his own voice, at most every five minutes: he has recorded that sentence and carries it with
  him. When it is his own network cable, he asks them to push it back in (`teddyd/pulse.cut_off`). A shout still pauses him,
  but a spoken "stop" needs the connection. The voices of ChatGPT and Google are for a Teddy without an ElevenLabs key, or for
  an owner who puts them into `TEDDYPI_MODEL_VOICE`.
- **Where the words go.** To ElevenLabs. The DeepSeek model runs on
  [ElevenLabs' own computers in the United States](https://elevenlabs.io/docs/eleven-agents/customization/llm); its maker
  gets neither the words nor the answers. `TEDDYPI_MODEL_VOICE` chooses another head, and its maker then gets both:
  `eleven:gpt-6-sol:none:fast` for OpenAI, `eleven:gemini-helium:minimal` for Google.
- **Asleep and awake.** The conversation is open only while there is something to hear. Someone talking wakes it (what
  was said meanwhile is held and played to it, so nothing is lost), and it closes after three minutes of quiet
  (`TEDDYPI_TALK_IDLE_S`; GPT-Live one minute, `TEDDYPI_VOICE_IDLE_S`). When the line breaks in the middle he notices it within
  6 s and opens a new one, which hears once more what somebody said in the last 15 s and got no answer to, in words or deeds
  (`Hub._unheard_since`). Is there no new one to be had, he tells them so ("I can't reach my mind right now", from his own
  disk). Told to sleep until he is called, he opens it for nothing but his name (`sleep`, docs/COMPANION.md).
- **What he did while nobody talked to him** is in the prompt of the next conversation (`Hub.lately`): what he tried out in
  his head and which moves came of it, what he found out about his body, background tasks that ended while he slept.
- **What he says is written like a page now and then**, above all by the deep half: links, stars, `turn_left`. `aloud`
  leaves of a link its words, of a source after a sentence nothing, of a bare address whose it is.
- **Not for him.** The engine judges every utterance while it is being said and tells the voice when it doubts that he
  was meant. He can also choose silence himself. And a stronger model is asked who was meant while the sentence is still
  being said: what it takes for talk with somebody else he neither answers nor does (`voice/whom.py`, docs/COMPANION.md).
- **A no is a word.** Told to kick somebody he refused, but in 7 of 24 written trials without a word: his model took the
  tool for staying silent for a way to refuse, whatever stood in its description. A rule that ends with "Say no." made
  that 1 of 24 (2027-01-01). For the rest, and for every question or wish that was for him and that he leaves for 5 s
  without a word or a deed, he gets the words once more (`ElevenTalk._not_a_word`), but not when he has been told to be
  still.
- **Exact words** (a reminder, a warning, `teddy say`) are spoken as they are in the same voice; the conversation is told
  that he has said them.

### Measured

Seconds from the end of what was said to him to the first sound of his answer (`tools/voice_check.py`, the ten usual
lines, two runs for each, on a Mac; medians, and both runs for "Stop."). The sound card and the room add 0.1 to 0.2 s.

| The agent thinks with | He speaks | He speaks after using a tool | "Stop." reaches the body | "What do you see?" |
|---|---|---|---|---|
| **`deepseek-v41-flash-1214`, no reasoning** | **0.70** | **0.94** | 0.96, 1.03 | looked, 2 of 2 |
| `gemini-helium`, minimal | 1.64 | 2.65 | 1.62, 1.28 | looked, 2 of 2 |
| `gemini-helium` on the fast tier, 28% dearer | 1.54 | 2.31 | 1.43, 1.88 | looked, 2 of 2 |
| ElevenLabs realtime, mini | 0.66 | 0.87 | 0.73, 0.73 | answered without looking, 2 of 2 |
| ElevenLabs realtime, max | 0.64 | 0.67, before the tool | 2.43, 2.01 | answered without looking, 1 of 2 |

One more run of the ten lines with the finished agent: he speaks after 0.85 s, after 1.09 s at worst, and "Stop."
reaches the body after 0.86 s.

The realtime models hear and speak without a pause, but say what they cannot know, so they are out. In 24 written
situations (a wave, a television, a peanut allergy, an unwise plan) DeepSeek did the right thing in 23. It did call a
move "Done." or "There." that had only just begun, in half of 40 tries. Telling it so in the tool's answer changed
nothing; an instruction with better words to say then ("Waving.") did: 30 of 30 right.

Is a model by OpenAI, Anthropic or Google as good? Ten of the situations again, in writing (2026-12-23). The seconds are
what ElevenLabs reports from the words to his first sentence, without ears and mouth, from one or two answers each:

| The agent thinks with | Right | He answers | After using a tool |
|---|---|---|---|
| **`deepseek-v41-flash-1214`, no reasoning** | **20 of 20** | **0.37** | **0.45** |
| `gpt-6-sol`, no reasoning, fast tier | 22 of 22 | 0.71, 0.76 | 1.38, 1.57 |
| `gpt-6.1-terra`, no reasoning, fast tier | 10 of 10 | 0.85 | 1.21 |
| `gpt-6-luna`, low, fast tier | 9 of 9 | 1.99: it thinks first | 0.80 |
| `gpt-6-luna`, no reasoning, fast tier | 8 of 10 | | 0.68 |
| `claude-sonnet-5-5`, no reasoning | 7 of 9 | | 1.50 |
| `claude-haiku-5-5`, no reasoning | 25 of 30 | 0.60 | |

GPT-6 Sol is the one to take instead: as reliable, about 0.4 s later with an answer or a move and about 1 s later with a
remark after the move.

Who was that said to (job `whom`)? Twelve made-up scenes that the prompt was not written for: phone calls, guests, a
television, children and a dog, and in between somebody who talks to him. "So far" is a sentence without its last two words.
One `claude` process for each scene, on a Mac (2026-12-24).

| Model, low effort | Taken from him, of 46 lines for him | Recognised, of 92 for others | So far, of 33 and 76 | Seconds, median and highest tenth |
| --- | --- | --- | --- | --- |
| **`claude-opus-5-6`** | **0** | **86** | 1 and 65 | 0.69, 0.84 |
| `claude-sonnet-5-6` | 2 | 82 | | 0.56, once 4.1 |

The six that Opus missed all came right after he had said something ("Good boy!"). The first answer of a fresh process takes
1 s, and it holds 160 MB of memory. Each question in one process adds to a conversation that the provider keeps in its cache.

The same in whole conversations with his real voice, fourteen scenes (computed rooms, the second pair of ears simulated,
2026-12-24). He begins to answer 0.6 s after the last word, and the verdict is there after 1.1 s. So whoever talks with him
does not wait, and an answer to somebody else's line is cut off when it has just begun:

| | Without | With |
| --- | --- | --- |
| Lines for others that he talked into, eight scenes | 48 of 63 | 13 |
| ... seconds of him that were heard | 255 | 36 |
| ... and that made him do something | 4 | 0 |
| All fourteen scenes, twice: talked into | | 28 of 206 |
| ... of these cut off within a second or so | | 9 |
| Lines for him that he answered | | 109 of 114 |
| First sound after the last word, in a talk with him, median | 0.88 s | 0.71 s |
| ... after a line for somebody else | 0.76 s | 1.2 s |

Since 2026-12-29 Google's `gemini-decision-2` is asked first. It writes nothing: after the same rules and the last lines
it says how likely it is that the last one was said to Teddy. 28 made-up scenes, on the robot itself:

| `gemini-decision-2` | Below 5 | In doubt | 50 and more |
| --- | --- | --- | --- |
| 190 lines for others | **151** | 36 | 3 |
| 137 lines for him | **0**, the lowest got 6 | 17 | 120 |

And in whole talks at the speed of speech, without his voice. He has the words 0.3 s after the last one, and begins to
answer 0.35 s later:

| | Claude alone, 85 lines | The quick one first, all 327 |
| --- | --- | --- |
| Lines for others that he kept out of | 44 of 48 | 177 of 190 |
| ... and knew it before their last word | 12 | 135 |
| ... but had begun to answer already | | 4 |
| Lines for him that he kept out of | 0 of 37 | 1 of 137 |
| ... for which he had to wait | 13 | 10 |
| Questions to Claude | 128 | 49 |

With his real voice, in ten of the scenes, he answered 38 of 39 lines for him, the first sound after 0.72 s in the median.
Of 83 lines for others he talked into 10, three of them only with the end of what he was doing for his human, and he did
nothing of what they had asked each other for.

Before he waited for Claude where the quick one takes a line for somebody else's without being certain, he had begun to
answer 28 of the 177. One answer of the quick one takes 0.13 s, nine of ten less than 0.2, and all 606 cost five cents.
The three that it takes for his whatever the rules say: "Good boy! Who's a good boy?", "That must have been the parcel."
and "Thank you, that's what I said." Asked in seven ways at once, it is not right any more often.

"Stop." in the first table is the model's, the net behind the engine. The engine does not wait for it: in simulation it
stops the body within 0.8 s of the first sound, while the sentence still goes on. How early the second pair of ears
hears the word in the real ElevenLabs has to be measured with the key.

## The memory

### What it is

One SQLite file, `~/.local/share/teddypi/brain/memory.sqlite`. No server, and no model in the way when he remembers.

- **Events**: the log of all that was heard, said, seen, felt and done. Written as it happens, never rewritten.
- **Notes**: what he knows. One dated line each, with who it is about, what it rests on (his human's own words, seen,
  felt, overheard, himself), how much it matters (1 to 5), until when it was true and what it replaced. "I moved to
  Bilbao" ends the old address and keeps it for "where did I live before?".

**Writing.** 45 seconds after the last word a small model (`note`) reads the new events next to what he knows and
proposes notes. The code decides what may become one: his human's words count most, then what he saw and felt. What
was overheard or what he said himself can neither overrule those nor become a fact about his human, so a television or
a wrong guess cannot rewrite who his human is. A note without evidence is thrown away.

**Sleeping.** Once a night `sleep` merges notes, finds habits, lets trifles fade, writes one line in the diary and may
think of something to try. Notes fade by weight (a day, five days, a month, half a year); weight 5 (names, health,
safety) never.

**When his card loses a part of it.** He is switched off whenever somebody likes, also while he writes. At each start,
and before each copy, he looks whether the file is whole (0.3 s for 100,000 events), because one damaged page is enough to keep
him from saying a word. If it is not, he puts it together again (`Memory.mend`, 3 s for as many): every row that can still be
read, and what is missing then from his last copy. He remembers that it happened. The copy, `memory.bak.sqlite`, is made anew
every three hours when nobody has talked for half an hour, and each night. What was damaged stays beside it as
`memory.damaged.sqlite` for whoever wants to have a look at it. What he is to forget goes from both. Tried with each page of a
memory in turn, empty, full of rubbish or as it was before: 205 of 205 whole again, and all there that the copy had.

**Remembering.** The notes that matter now and the last things said are in front of every prompt. `recall` finds the
rest: full-text search over notes and events, "last Tuesday" turned into a time window, irregular forms ("fell" for
"fall"), and a misheard name matched to the nearest one he knows. Asked only about a time, he gets what happened in it, a
hundred moves as one line with their number and the times of the first and the last. "While I was away" is the last hour or
more in which nobody said a word, and "while I was asleep" that of last night, however long ago it is. "Last night,
yesterday evening" is one time, "since yesterday" goes on until now, and "in the morning" is the last one, unless the
question is about what somebody usually does then.

What he did last night and since then, and the last five things he has seen, are in front of a conversation
(`Memory.lately`): asked for it, he said that he had been still, without looking it up, 2 of 2 times, and did not know who had
come by, 2 of 3 times. It has to say "you" and real times. Of "from 18:00 to 08:00 your body did 130 moves" he told that he
had moved in his sleep and remembered none of it, 4 of 4 times. And it has to say how much of that was while his human slept:
asked for that in the evening he denied it, 2 of 3 times (2026-12-24).

**Forgetting.** "Forget what I said about Wilhelmina" really deletes: the notes, the events behind them, the search
index and the old log files. Nothing is asked of a model. When no memory has the words that are to name a picture ("the one
of me"), he gets his last pictures with what is on them, and deletes the one that is meant. Which one is "the last picture"
the code decides (`when.last_ones`): of two he once deleted the first, and by its words he found only the sentence that had
just asked for it (2026-12-25).

**Reminders**, timers and alarms are notes with a time and the sentence to say. The model writes the time down as it was
said, "3 minutes" or "Monday 08:00", and the code does the sums (`when.moment`) and gives him back the words for it: "on
Monday at eight in the morning" (`when.spoken`). With its own sums the model said "half past ten" for ten, 2 times in 5.
Of "five to nine" it made "a quarter to nine", 2 times in 34, so that is "eight fifty-five" now, as it stands on the
clock: 32 of 33 were right (`when.clock`). "Make it five minutes" counts from when the timer was set, and "two more
minutes" come on top (`when.moved`), also when he has added them to what is left and gives the sum: then the words that
were heard decide, as they do for "four minutes in all". How long a timer still has, and when it is over, he is told along
with the clock whenever somebody begins to talk (`talk.timers`). He had guessed that, 3 of 4 times, and of "in about 6
minutes you will say" he took off once more what was gone, 8 of 14 times. Of "left until you say it: 5 minutes and 50
seconds" 39 of 42 answers were right, of "almost six minutes" 26 of 39 (`when.left`, 2026-12-25). A change without the new
time is sent back: noted as a sentence ("the timer is six minutes now") it had ended the reminder, in 5 of 19 talks, and
he said that it was set. The new time alone is enough, and the rest of the reminder stays as it was, but for the sentences
that told the old one (`when.timeless`). After midnight "tomorrow at noon" is today, and he is told to say so; also when
he has made a Saturday of it himself (`when.this_morning`).

**What comes again**, every day, weekday or week, or every two hours, changes for one day or for all of them. "On Monday
at eight instead" (`remember` with its id) and "not on Monday" (`forget` with that day) leave out that day, and "five more
minutes" changes nothing about the rest. A new time without a day, "make it half past seven", goes for all of them
(`_every_one`): he had moved the next morning alone, 3 of 3 times. Said to an alarm that has just rung it is for today.
After "as always, then" what stood in for one day is called off, and the usual one comes again by itself
(`Memory.comes_again`). Told to set it anew himself he made 43 calls in one breath, so four changes in one breath are
enough now (`CHANGES`). Which day is meant, and which half of the day, the code takes from their words: "do remind me
tomorrow", of a day that was left out, had become one more for tonight, and once the end of the whole reminder. Now it
brings that day back (`_comes`), 5 of 5 times. And "on Friday make it nine", about something at seven in the evening, had
become nine in the morning. A town that stands in the text of a reminder ("Sam lives in Porto. Sam wants to know ...") is
noted as a fact, too, or it would go with the reminder. "No plants tomorrow" he noted as a sentence, and to "I'm off on
Friday" he said that Friday is left out, and nothing was: now he is given the call for it (`day_off`). An alarm needs no
`do`, he calls by himself: twice he had wanted to have one built. And "wake me at half past six" is no wish for a tune,
which he had added 1 of 3 times (`when.only_when`; all of that on 2026-12-29). Whoever has an alarm for that day already
is not woken twice: he is told of the other one when he sets the new one. Called off (`forget` with its id), a reminder
ends, and what was said around it stays. "Stop the egg timer" without its id is found by its words. When it is off
already, nothing is deleted: of all that he knew about eggs the tool had deleted seven entries for good (2026-12-25).

When its time has come he says it, and somebody noticed within a minute has heard it; otherwise they may be asleep or next
door, and he says it again after 1, 3, 7, 15 and 31 minutes (`Hub.remind`). After an hour he keeps it for the next
conversation. What comes every few hours he says once each time, and at night only to somebody who is up. An alarm that is to
wake somebody (`wake`) he calls three times as often and louder each time, until they say something, touch him or wave: that
his camera sees them is no sign that they are awake, nor is the "one more minute" with which they have just set it. He begins
with what time it is (`when.with_time`), also at the fifth call: in his own sentence stood the time of the alarm before.
Whoever then says "ten more minutes" gets them, counted from now and not from when it rang: he is told what has just rung and
that a new one has to be set (`talk.has_rung`). Without that he said "Go on, then" and set nothing, or sent them out of bed, 4
of 4 times. What he is to say within a week he records as soon as the conversation is over (`eleven.recorded`), so no reminder
needs the internet when its time comes.

What he is to do then stands in the same note (`does`): one of his moves or songs, or something that he has taught
himself, with what it takes ("rain seconds=600"). "Do that every evening at ten" had become a reminder that asks at ten
whether he shall, 3 of 3 times (2026-12-29). `Hub.does` begins it by itself, once, whoever is there, and needs neither a
conversation nor a model for it. A "stop" while he announces it counts, and while a stop holds his body it does not move.
An hour late, after he has been switched off, he leaves it. "Wake me with a song" plays between his calls. What is neither
a move, a song nor an ability is refused when he notes it, and he builds it.

"Count down to midnight with us" is such a note, too ("countdown 10 then dance", `voice/countdown.py`). Before that he
refused it, because he would have to count for two hours, or asked at five to midnight whether he should, or waited to be
told when it was time, in every written trial; and "at midnight" was 23:59 for him, 2 of 3 times (2026-12-31). Now the
code puts the time right, whatever comes after it can be said later ("and then dance"; when he only answers that he will,
or wants to dance at once or to think about it, 6 of 14 times, the code notes it: `mind/tools.then_too`), and his mind
hands the note over some seconds early (`countdown.ahead`). The numbers are recorded, so nobody needs the internet for it.
`Hub._counts_down` makes one piece of sound of them all: "One." comes a second before the time, and his wish on the time
itself. Whoever talks beside it or counts along does not end it, and what his voice answers to that nobody hears: it would
come when it is over. "Stop" and "wait" do, as always. The dance begins when nobody cheers any more, because a shout would
stop his body. A wish for midnight alone comes on the stroke of it, too. Of more than twenty seconds he says only the tens
until ten. To "at midnight you wish everybody a happy new year" he adds a countdown by himself, 6 of 6 times: that is
right on this one evening. On any other day there is one only when somebody has spoken of counting.

**His self-timer** is made of the same: "Take a picture of us in ten seconds", "on three", "at midnight". He had made a
video of ten seconds, at once, 5 of 6 times (2026-12-31). Now the code reads the time out of their own words, whichever
tool he picks (`mind/tools.picture_at`), and notes "countdown 3 then picture". He counts "Three. Two. One.", it clicks,
and a moment later he is told who is on it, and whose head is cut off. When he counts in his own sentence as well ("Hold
it up. Three. Two. One.", 2 of 6 times), nobody hears that (`Talk.counts_later`). He looks up before he counts: level, his
head sees their legs. The picture is on his page also when nobody talks with him, or no model can tell what is on it. One
at noon every day, of a plant, he takes without counting.

A question for the web can stand there, too ("search Will it rain in Oslo today?"): "tell me the weather every morning at
eight", "wake me with the news". When its time has come he looks it up (`Hub._looks_up`) and says what he has found after
the sentence that he has noted, again and again like any reminder, until somebody has heard it.

**Nothing goes for good at the first call.** Asked what he knew, the model tidied up among his notes, unasked, twice in 75
answers. So `forget` first shows what would go, and deletes it when it is called again, but not at once: a model that makes
two calls in one breath has not read the answer to the first. More than 8 memories need somebody's word in between.
`teddy forget WORDS` deletes at once. Small models mix up ids: a correction (`changes`) ends only a note that it can be about,
and `forget` takes an id with a word of the note ("n12 vitamins"), else he called off the dentist, 1 of 8 times.

What Teddy wrote down before (MEMORY.md, journal, conversation logs, the learning ledger) is read in once, at the first
start. Those files stay where they are.

### Why this design

What was compared, with published results on LongMemEval (500 questions about months of conversations):

| Approach | Published result | For a robot |
|---|---|---|
| Observational memory: a background model writes dated observations, a second one condenses them ([Mastra](https://mastra.ai/research/observational-memory)) | 94.9% with gpt-5-mini, 84.2% with gpt-4o; plain RAG 80.1%, the whole history in the prompt 60.2% | **Chosen idea.** Nothing to wait for while talking, one stable text in the prompt |
| Memory services: Mem0, Zep, Supermemory, Hindsight, Letta | 85 to 95% by their makers; [in one shared test](https://aiagentmemory.org/articles/agent-memory-leaderboard/) 56.0 (Mem0) to 79.8% (Zep) | A server and a model call for each write, some for each read; his human's life at one more company |
| [An independent study](https://arxiv.org/html/2611.20144v1) (November 2026) | Mem0 71.0, Letta 54.6, HippoRAG 71.2, history in the prompt 51.0%. "No memory system leads every performance benchmark"; "requests to delete or edit memories usually fail" | So: keep the record itself, delete in code and not by asking a model |
| Embeddings and a vector store | needs a model on the robot or a cloud call for each search | Left out: the owner wants no local models, and a cloud call costs the half second that a voice does not have |

So: observations and a nightly reflection from the first, facts with a period of validity from Zep's, the full record
kept beside them, and search without a model.

### Measured

Search alone, on 470 questions of [LongMemEval](https://github.com/xiaowu0162/LongMemEval) S: how often all the
conversations needed for the answer were found.

| | among the first 5 | among the first 10 | time |
|---|---|---|---|
| Teddy's old search | 61.1% | 72.8% | 2 ms |
| this memory | 85.1% | 89.6% | 10 ms (eight at once on a Mac) |

By kind of question, first 10, old to new: knowledge that changed 90 to 99, several conversations 58 to 81, what he
said himself 84 to 100, preferences 77 to 93, dates 58 to 83, one plain fact 100 to 98. The search was tuned on the same
questions, so expect a little less elsewhere. With 200,000 events and 2,000 notes a search takes 8 to 11 ms (30 ms when
every word is a common one) and the text for the prompt 10 ms.

Not finished: the test with answers. On the first 6 questions the new memory led to 6 right answers; the old search
had 24 of 45. Run the rest with `tools/memory_eval.py`.

## The `teddy` command

`teddy memory` what he has in mind, `teddy recall QUESTION`, `teddy remember TEXT`, `teddy forget WORDS`, `teddy history
--today`, `teddy diary`, `teddy sleep`, `teddy goal ...`, `teddy inbox`, `teddy volume`, `teddy autonomy ...`, `teddy
models`. `teddy --help` has the rest.

## Setting it up

| What | Where |
|---|---|
| ElevenLabs API key (Agents, Voices, Text to Speech and Speech to Text allowed) | `ELEVENLABS_API_KEY` in `/home/pi/teddypi/.env` |
| Claude plan | his page `/accounts` or `teddy login claude`; or `claude setup-token` on any computer, the token as `CLAUDE_CODE_OAUTH_TOKEN` in the same file |
| ChatGPT plan | his page `/accounts` or `teddy login codex` (docs/BRAIN.md) |
| Google AI plan, through Antigravity | his page `/accounts` or `teddy login antigravity` |
| Google AI Ultra plan, for coding in Pi, until January 9, 2027 | his page `/accounts` or `teddy login pi`, every seven days |
| Google API key, for `point`, as a second pair of eyes, and when the plan is used up, within its free credit | `GEMINI_API_KEY` |

Without the ElevenLabs key he talks with ChatGPT's voice or Google's. Nothing of this runs a model on the robot.

## Checks

- `uv run pytest -q tests/test_mind_*.py tests/test_voice*.py tests/test_companion.py`: no network, no robot. A pretend
  ElevenLabs, a pretend Codex and a simulated body stand in.
- `uv run python tools/voice_check.py`: talks to the real voice without a robot and prints the seconds to hear, act and
  speak. Run it after changing the prompt, the model or the tools.
- `.venv/bin/python tools/voice_numbers.py` on the robot: how soon he answered in his real talks of the last day, whether he
  heard himself, what stopped him and how loud people were. It prints no word of what was said.
- `uv run python tools/memory_eval.py`: LongMemEval, search only or with answers.
