# The core: senses, body and imagination with as little as possible in between

Few processes, no broker. Reading never asks anybody: the newest sample is in shared memory. Acting is one message to
one process.

```
            /dev/ttyAMA0, camera                       /run/teddypi (RAM)
 servos ──┐                                 ┌─ body.feed  ring of 100 Hz body samples  ─> BodyFeed
 IMU ─────┼─> teddyd ────────────────────────┼─ eyes/head  the last camera frames        ─> Eye("head")
 camera ──┘   reflexes, moves, jobs         └─ bus/       moved, fell, felt.lifted ...  ─> bus.subscribe
               ^ teddyd.sock
               ├── voice, mind, MCP, companion, phone        (core.client.BodyClient)
               └── the lab: one simulator for everybody      (lab.sock, LabClient, dashboard :8770)
                     ├─ gate      every self-made move is simulated from where he is now before it may run
                     ├─ twin      runs ahead of every real move in 32 likely worlds, warns, and learns from the result
                     └─ dreamer   a process of its own on idle time: tries out moves and keeps what works
```

`src/teddypi/core/` is what every part plugs into:

| Module | What it gives you | Cost |
|---|---|---|
| `core.feed` `BodyFeed` | Every 100 Hz body sample (tilt, gyro, heading, his place on the floor, all joints, temperatures, battery, what he is doing) | ~5 us per read |
| `core.feed` `Eye("head")`, `Eye("desk")` | The newest camera frame of any eye, with the time when it came (`mono`) and when it was taken (`taken`) | ~0.1 ms per 640x480 frame |
| `core.bus` | Events between processes: `publish(topic, data)`, `subscribe(prefix)`, `recent(topic)` | ~50 us per event |
| `core.client` `BodyClient` | Act, stop, look, one sentence about the body for a model, and ready function definitions for a live voice model | ~3 ms to the first servo |
| `core.settings` | Every limit, safety and habit of his: find, change while he runs, take back (docs/SELF.md) | ~5 ms |
| `abilities`, `workshop` | What he has taught himself, and how he builds more into himself while he runs (docs/SELF.md) | ~2 ms |
| `core.client` `LabClient` | Try a move in the simulator, save it, run it, ask him to dream about something | ~0.25 s per try |

```python
from teddypi.core import bus
from teddypi.core.client import BodyClient
from teddypi.core.feed import BodyFeed, Eye

s = BodyFeed().latest()                       # s.tilt, s.joints, s.busy, s.held, s.mode, s.idle_s ...
frame = Eye("head").latest()                  # frame.bgr, frame.t, frame.meta, frame.jpeg()
for ev in bus.subscribe("felt", "moved"):     # ev.topic, ev.data, ev.t, ev.src
    ...
teddy = BodyClient()
teddy.act("wave")                              # also moves he made up; those are simulated first
teddy.act("walk_forward", 20)                  # he looks where he goes, and stops before a cable: failed, "error" says why
teddy.act("walk_forward", 3, over=True)        # so few he takes blindly, but for what he remembers lies there. over: even so
teddy.tool_schemas("openai")                   # act, stop, look, see, feel, daydream, practise; or "gemini", "anthropic"
teddy.call_tool("act", {"move": "bow"})        # {"ok": true, "takes_about_s": 3.4, ...} or {"ok": false, "why": "..."}
teddy.moves()                                  # each with "ok" or "why" not, and how it goes: {"went": {"done": 9, "fell": 1}}
teddy.aside("talk_open_left")                  # a gesture by the way, while he talks; BodyError = not now
teddy.look_around()                            # his head turns left, right and back (10 s): the room as one wide picture
teddy.turn(-45); teddy.face()                   # to the right by his gyro; to whoever looks at him ("look at me")
teddy.steer(turn=20)                            # "a bit to the left" in the middle of a walk: he goes on, in a curve
teddy.steer(heading, count=5)                   # the same: this direction, and five steps from now on, 0 = stop
teddy.steer(count=20)["looks"]                  # "twenty more steps": from now on he looks where he goes, as with `act`
teddy.steer(count=2)                            # in the middle of a turn: 30 degrees more from where he faces by then, 0 = enough
teddy.come(); teddy.go_back()                   # "come here" and "go back to your place"; "why" says what kept him from it
teddy.follow()                                  # "follow me": after somebody through the room, until they stand still for a minute
teddy.come(walks={"walk_forward": "walk_forward_140"})  # "walk to me with long strides", which `vary` has made
teddy.come(over=True)                           # "then just step over it": across a thin cable that lies flat (docs/MOVES.md)
teddy.go_to(0.3, -0.1)                          # a spot on the floor: metres ahead of his place and left of it, as `now().place`
teddy.dance(ears)                               # to the music that whoever has the microphone hears (motion/beat.py)
teddy.keep_stance(); teddy.forget_stance()      # "stand like this", with him as somebody has put him; and back again
teddy.own_stance(False)                         # he stands around in the plain `stand`; True: as he was shown last
```

A gesture by the way is one that was made for it (tag `talk`; `asides()` lists them) or an everyday one that his arms can
do alone (tag `arms` without `legs`). It is played only when his body has nothing else to do and he stands or kneels free:
not told to stop, not held, not sitting or lying, no warm servo, nobody holding the robot lock, no other gesture
running. It is no job: no events, not `busy`, and whatever he is asked for takes over from it at once. `aside("stand")`
ends one early. `voice/hands.py` uses them.

**The newest wish wins.** Coming, following, turning to somebody, going to a spot, finding something: that is an errand of
looks, thoughts and moves (`motion/around.py` `Turning`), and two of them at once would pull him to and fro. Whoever sends him
on one says so (`errand`), and the one before it is over: "I was given something else to do". That also holds while he only
waits for what a model makes of his picture, and out of a walk he stops with the next step, because before he stands he sees
nothing clearly. A move that he is told to do ends an errand as well, and so does somebody who wants him to look elsewhere.
Moves go by their numbers there: `newest_job` in teddyd's state is the last one he was asked for (gestures by the way and
his own get-ups do not count), also while it still waits for the one before it to end. So a move that comes while an errand
is only just ending the walk before it is the newer wish of the two, and does not get lost. A move of his own is tried in
the simulator first and has no number yet, so the lab says `errand` for whoever asks for it (`by`), and leaves it as well
when he is asked for something else before it begins.
What his head went down for is over then, too, so it comes up again as soon as nothing moves him.
"Practise" is such a wish as well: what he was sent for before is over, a move he does to its end first, and while he
practises every errand ends the round at once (`lab/practice.py`). Until 2027-01-01 it went on with its next move while he
still looked for the bottle that he was to find, and the bottle was forgotten.
Sent somewhere while he lies, sits or kneels he gets up first and then looks where to go (`Turning.rise`), and so he does
while a move from before this is only taking him there: "lie down. No, come here". Until 2027-01-01 he lay down first, and
then he said that he had fallen over.

A `stop` ends an errand for good, also while he only thinks and nothing moves him, and so does "go to sleep" (then his voice
says `errand`), else he would walk on after whoever he was following. Until 2027-01-01 he walked on as soon as
somebody spoke to him a second later and so lifted the latch. Pushed over he gets up and goes on with his errand, also when
that happened between two of its moves (`Turning.fell`), or right after a stop and before its first one: then his body only
waits for somebody to ask for a move (`stays_down` in teddyd's state), and whoever sent him on the errand has. Somebody who
lays him down by hand ends it. But pushed over he lies up to half a metre further on then and has rolled over,
so he looks anew for whoever he was coming to, first where they should be, seen from there. Before that he had turned to
where they had been, seen from the old spot, and looked 33 and 62 degrees past them.

`went` counts what his body has done with a move and how often it has thrown him over (`teddyd/record.py`), from the first
time on that he has this very version of it. So a move that was made anew begins at nothing, and one without `went` he has
never tried. What was stopped halfway is not counted, nor a fall when he felt that somebody had pushed him (`pushed` in the
job's `params`). The simulator says what ought to hold up; this says what does. Gestures by the way are counted apart,
because there his arms move alone. One that has thrown him over twice, and more often than once in ten times, he leaves
out from then on. After such a fall he gets up and does not begin it again.

How he is right now: `state()["posture"]` is standing, kneeling, sitting, lying, leaning or, half way between two of
them, nothing. The feed carries `kneeling` and `sitting` as flags, and `context()` says it in words. On his knees
(`act("kneel")`) his legs are off and his arms do every gesture; whatever needs his feet gets him up first.

**How he stands around** (`teddyd/stance.py`). Every checked move begins and ends with bent knees, because from there he can
walk, squat and catch himself: that pose is called `ready`, and it is `stand`. He stays in it with his motors off. So it has
been again since 2026-12-28 (owner's direction): the pose he was shown on 23 December, with nearly straight legs, is a move
of its own now, `stand_tall`, and his own stand is off (`own_stance(False)`).

Who puts him on his feet as they like it and says "stand like this" (`keep_stance()`) gives him a *stance*: the 16 servo
counts he stands there with, limp, in `stance.json`. From then on `stand` means the stance. He goes into it by the way (no job, no event) when he is done and before his motors let go. Out
of it

- a gesture that flows (docs/MOTION_LAB.md) and that somebody asks him for begins at once, with all of him. What the stance
  is away from the stand fades out in its first 0.7 s and comes back in its last second (`MoveBook._out_and_back`); in
  between it is the move that was checked. 49 gestures on 24 random floors: 3 falls in 1127 on 23 of them, as many as out of
  the stand. On the last one, very soft and slippery, he fell in 33 of 49, and out of the stand in 11;
- the other gestures of the arms, and whatever he does by the way, leave his legs in it (1 fall in 1176);
- for everything else he gets `ready` first.

A program that needs bent knees asks for `act("ready")`, with `hold_s` to keep them bent until its next move;
`state()["in_stance"]` says where he is.
Who first works out what he does next, as the lab does with every self-made move, asks teddyd to `stay {seconds}`: he gets
ready if he is not, and waits like that. Otherwise his motors let go after 1.5 s and he goes back into his stance, while on
his own computer one try in the simulator takes longer.

- Nothing moves when he is told, so it also works after a stop. "Like this" means the pose before his own gestures of the
  last minute, unless hands have moved him since: on 2026-12-23 he talked with his hands while he said yes, and his legs
  went back to the old stand.
- He does not go into it after a stop, in somebody's hands, or while somebody holds the robot lock.
- When he falls out of it twice in ten minutes, as soon as he has taken it, it is put aside and he says so (`warn`, kind
  `stance`). Not when somebody pushes him over: whoever falls by himself begins slowly (`Senses.pushed`).
  The file lists every stance he was ever shown, and one that is not wanted any more says why in `off`.

## How long things take

`tools/latency.py` measures this on the simulated board (`hal/emulator.py`: the real protocol and the real timing of the
servo bus). The same numbers come out while the dreamer uses all four cores. **On the robot they still have to be
measured:** `tools/latency.py --him -n 10` lets the Teddy that runs there shrug ten times, stops every second shrug halfway
and reads the times from his own joints. It takes a minute, and both his feet stay on the floor.

| | before 2026-12-22 | now |
|---|---|---|
| Everyday move: command to first servo | 236 ms | 3 ms |
| `stop` to all servos still | 563 ms | 10 ms |
| Raw frames: command to first servo | 41 ms | 3 ms |
| Reading all joints | 39 ms | 0.2 ms |
| Falling (0.6 s to the floor): start to servos letting go | 842 ms | 390 ms |
| One move through the simulator | 351 to 567 ms | 31 to 61 ms |
| A voice asks for a move after a full day: until his body hears of it | 141 ms (until 2026-12-24) | under 1 ms |

## Events

A topic is dot-separated words; subscribing to `felt` also gets `felt.lifted`. Data is a small JSON object.
`bus.recent("moved", n=5)` returns events from before you subscribed, some days of them (not `dream.scene`).

| Topic | From | Data |
|---|---|---|
| `felt.lifted`, `felt.tilted`, `felt.turned`, `felt.limb_moved`, `felt.set_down` | teddyd | `text` (a sentence), `deg`, `parts`. `set_down`: he is still again, and may be somewhere else, so not when somebody has only moved his arms. `limb_moved`: not while somebody has the robot lock, for example to show him a move with their hands (`motion/taught.py`) |
| `felt.slid` | teddyd | Somebody has pushed him over the carpet, 5 cm or more: `text` ("Someone moved me 12 cm back."), `cm` |
| `felt.hands` | teddyd | What he feels between his hands while he picks something up or takes it (`motion/grip.py`): `text` ("I have it between my hands and am holding it out.", "My hands are empty now. Somebody must have taken it."), `job` |
| `moving` | teddyd | A part of a move begins: `job`, `move`, its `frames` ([ms, servo positions]), with `balance` if the ankles of that leg (or both) balance on top of them, or `gait` and `count`, or `hands` (what they do goes by what they feel); `to_floor` (it takes him down to the floor or up from it, so leaning far is no fall) |
| `moved` | teddyd | A job is over: `move`, `job`, `result` (done, failed, cancelled), `error` (why, whenever it failed), `t_start`, `t_end`, `max_tilt_deg`, `turn_deg` (+ = left), `went_cm` ([ahead, to his left] of where it began, as his legs say and the carpet has taught him; none for a brain's own frames), `lying`, `recoveries` (falls on the way that he got up from), `got_up_first` (he was lying when it began; lean and turn count from his feet on), `steered` (a walk that got another direction on the way), `guard` (what broke it off: tilt, hot, warm, low_battery, no_imu, cables or in_the_way), `label` |
| `placed` | teddyd | After steps, a turn or a fall he has recognized the carpet: where he stands (`ahead_cm`, `left_cm`, `turned_deg` from where his cables were laid out), `off_cm` (so far off was what he had reckoned), `points` (places on the carpet that say so), `job` (the last one) |
| `falling` | teddyd | He gave a move up because he falls: `tilt`, `ahead` (where the tilt is heading), `move` |
| `fell`, `recovered` | teddyd | He lies there and neither lay down himself nor was stopped on his way down, told once: `text` (which way and during which move, or that somebody pushed him over), `tilt`, `up`; he stands again: `tries`, `moves` |
| `caught` | teddyd | A joint hung on something and was let go for a moment: `servo`, `joint`, `at`, `goal`, `times` (in this job) |
| `stopped` | teddyd | `latched` |
| `errand` | `motion/around.py`, the lab | Somebody sends him to do something for which he looks and thinks in between, or asks him for a move of his own, or has him practise, and the errand before it is over: `by` |
| `blocked` | `motion/going.py` | On an errand he stands before something that is in his way and looks to both sides for a way past it, once for each thing: `what` ("a black cable") |
| `looked` | teddyd | A look has arrived: `ok`, `pan`, `tilt`, `seen` (the camera agrees), `why`, `turn_body_deg`, and `wish`, the number that `BodyClient.look` answered. After a test of how far his head goes (`BodyClient.explore_neck`) also `explored` (left or right), `range_deg` and the `steps`; after his human has freed his neck (`free_neck`) also `freed` (the axes that move again) |
| `mode` | teddyd | `mode` (active, awake, resting), `idle_s` |
| `warn` | teddyd, shell | `text` (a sentence he can say: battery, charger, heat, camera, neck, falls, his computer froze, his network was stuck, how his update went), sometimes `kind` and `why`. From a shell script: `python -m teddypi.core.bus warn "a sentence" kind` |
| `foreseen` | the twin | He will probably fall in a moment: `job`, `move`, `p_fall`, `in_s`, `turn_deg`, `tilt_deg` |
| `compared` | the twin | A second after a job, or when the next one begins: `job`, `move`, `expected` and `real` (`turn_deg`, `tilt_deg`, fall), `surprise` (above 3: none of his worlds explains it), `late_ms` |
| `learned` | the twin | His moves showed that he, or his floor, is not as he thought: `what` (`ahead`, `stiffness`, `friction`, `soft`, `lean`), `text` (a sentence), `believes`, `give_or_take`, `before`, `unit` |
| `learned` | practice, the dreamer, the lab | Which steps are the better ones on his carpet: `what` (`walk`, `turn` ...: `lab/steps.py`), `text` (a sentence), `better` (the new ones), `by` (`seen`: the carpet told, or `felt`: his legs), `legs` (every walk). Or that his own steps do not hold up any more, or have thrown him too often: only `what`, `text` and perhaps `better` (false) |
| `dreaming` | the dreamer | `state` (thinking, or why not), `about`, `tried`, `knows`. When he is through with what somebody asked him to think about, `state` is over and `found` has the names of what came of it, new or better, maybe none |
| `usual` | `motion/usual.py` | Somebody has chosen what he does when he is asked for a name from now on: `name`, `move`, `was` |
| `dreamed`, `skill_saved`, `skill_forgotten` | the dreamer, the lab (`skill_...`) | A new move: `name`, `says`, `effect`, `value`, `unit`, `holds_up`, for better steps also `text` (a sentence), and `effect` is their kind (`walk` ...); `name`, `description`, `source`. Or one of his own is gone: `name` |
| `dream.ask`, `dream.scene` | lab, dreamer | A wish for the dreamer; something of a dream to look at |
| `dream.control` | teddy autonomy | Wake the dreamer to reread the saved schedule |
| `practising` | the lab | His body does what it has never done, or he has only dreamed: `state` begins (`moves`: how many), rests (`why`) or over (`worked`, `tried`, `why`, and `left`: how many he has not come to). When he keeps on until somebody stops him, a round ends with waits (the same three, of that round) |
| `practised` | the lab | One of them is through: `name`, `says`, `worked`, `why` not, `gone` (he gives it up), `n`, `of`, and `first` for an everyday move that his body had never done |
| `setting` | whoever changed it | A setting has another value now: `name`, `was`, `is`, `text` (a sentence), `after` (programs that have it only after a new start) |
| `built` | his workshop | What he builds into himself is there (`ok`), waits for a yes (`asks`), waits until a coding agent can work again (`waits`, not `ok`) or did not work (`why`): `name`, `what` (he calls it that), `says` (a sentence), `show` ({"ability", "given"} or {"move"}; `workshop.show(name)` does it), `undone` |
| `did`, `broke` | his abilities | One that went on after its answer is through: `ability`, `s` (how long it took), `ok`, `says`, `why`; one that watches for something fails: `ability`, `why`. `being_put_right`: that was a mistake in it, and his workshop is at it |
| `heard`, `said` | voice, mind, the lab's chat | What he heard and said: `text`, `via` |
| `seen` | voice | Something new in front of him: `text`, `what` (arrival, gesture, or what is remarkable), `people` (how many), `gesture` |
| `home.*`, `seen.*`, `eval.desk` | home | Devices, the desk camera, and its score of a finished job (by `job` id) |

## Where he stands (teddyd)

His cables let him go half a metre, so teddyd has to know where he is (`tether` in the state: `ahead_cm`, `left_cm`,
`turned_deg`, `teddyd/leash.py`). Turns count as the gyro has them: which way he would face if somebody stood him up by
the shortest way (`Senses._face`), not how fast he turns round the vertical. With every step he rolls and nods, the one
a little after the other, and that alone added up to 12 degrees in 30 simulated steps, 25 at worst, and in his quick
walk to 60, although he faced the same way as before. It holds through a fall, too: pushed over 30 times, standing or in
the middle of a quick turn, he was 4 degrees off once he was up again, 19 at worst (the whole simulated Teddy,
2027-01-01). Before that he counted how far his front had turned, which says nothing while he lies, and was off by 90
(median of 15 falls), 155 at worst. How far his steps take him his legs tell (`teddyd/legs.py`): the foot that carries
him stays where it is, so his joints and his balance say how the rest of him moves over it. When a servo was silent for
half a second meanwhile, his usual step counts, as it was measured in the simulator. The foot that carries him is the lower
one, reckoned from how they were when he last stood on both. Until 1 January 2027 that could be the middle of a step where a
newer wish had cut him off. Then he counted the wrong foot for the whole next walk, 10 cm of 50 once. And a walk that began
right after a get-up counted in the direction he had faced before his fall (both together: 3 of 651 simulated walks).
In 24 simulated worlds, with his joints and his balance 2 degrees off, that was off by (2026-12-28)

| | his usual step | his legs |
|---|---|---|
| five steps forward | 5.7 cm, at worst 16 | 2.9 cm, at worst 6 |
| five counts of the quick walk of that day, 45 cm (64 worlds) | 13.3, at worst 42 | 4.9, at worst 14 |
| five steps backward | 5.2, at worst 12 | 2.6, at worst 6 |
| five steps to a side | 4.3, at worst 12 | 2.9, at worst 8 |
| four turns | 5.9, at worst 17 | 6.1, at worst 16 |

A foot that slides they do not notice, and so it goes wrong in the end, most of all when he turns. So every step makes him
less sure (`walked`), a count of the quick walk as much as two.

His cables end in the middle of a move, too. A turn of 60 degrees on the spot takes him off by 5 cm in half of 64 simulated
worlds, by 14 to 17 in one of ten, and by 40 in the worst. So while he walks and turns his place counts on, and where it is
further out than his cables are good for he puts his feet together and stops: "My cables don't reach any further, so I
stopped" (the job has failed, `params.guard` is `cables`). Near their end he has 10 cm more, or he could not turn round there
to go home. In 20 simulated worlds he stood at most 3 cm beyond the line after `walk_forward` and 6 after `walk_fast`, and
never fell over it; on one slippery floor his feet slid 13 cm beyond it in the quick walk. Since 29 December that one slows
down over four steps, which takes him 3 to 4 cm further than before, 8 at most. Of the way his feet slide his legs tell 60
to 90 %. Whoever turns him by his gyro (`motion/around.py`) gives up after a turn the wrong way or three that got him nowhere.
Whoever steers him on the way (`steer`) turns him only as far as 120 degrees in all allow, and should he get 15 further than
that all the same, the move ends like where his cables end.

So he looks. Once he stands still for 0.3 s after steps, a turn or a fall, he takes the floor out of the picture of his own
camera, as if seen from straight above, and compares it with how it looked from places he knows (`teddyd/place.py`). The
first of them is where his cables were laid out. That takes 20 to 60 ms on a PC, and `tether.looking` is true until it is done.
Where a pattern repeats, more than one place fits: of all that at least 30 % as many points speak for as for the best one he
takes the one nearest to what he has reckoned. On a drawn carpet that repeats every 33 cm he is right in 34 of 40 looks with
that, and was in 14 before; where nothing repeats it changes nothing (2026-12-31).
With his head up, in front of somebody's face, he sees no carpet: a few seconds later he looks down for a moment
(docs/CAMERA_HEAD.md).
Where his lens is, he reckons from his legs: with straight knees it is a centimetre higher and 2.5 further back.
On the simulated Teddy, with a drawn room in front of his eyes (three kinds of carpet, the whole daemon each time):

| | reckoned only | with a look |
|---|---|---|
| After three looks around, or four turns: what he thinks is off by | up to 16 cm | 1 cm |
| The same after a fall that he got up from | 10 cm | 1 cm |
| "Go back to your place" ends so far from it | up to 13 cm | 1 to 6 cm |

On a carpet without any pattern he recognizes two of three places and is 2 cm off on average, 10 at worst. In the dark one
picture is mostly noise: there he lays up to twelve on top of each other, for two seconds. When it is quite dark, or with
somebody's feet in front of him, he recognizes nothing and the reckoning goes on alone.

On the real carpet he recognized it after 45 of 54 moves (2026-12-29), and so it came out that his legs are wrong there: each
walk ahead takes him 5 or 6 cm further than they say, one step as much as five, steps to the side 5 cm less far, steps back 1
or 2. His recorded joints and his balance show nothing of it, neither on the way nor after it: both his feet must slide. So
he learns from the carpet how much each way to walk adds, from his last nine walks that way between two looks (`walks.json`
in the user dir; `tether.further_cm`), and all who ask how far he is or how many steps to take count with it. What he has
learned with a move that has other steps now (another `verified.digest`) counts no more when teddyd starts. On the walks of
that day, taken one after the other, it leaves 4 cm of 6.9 ahead, 2.8 of 5.3 to the side and 2.4 of 3.1 back. Not known yet:
whether he slides the same way when he faces the other way, or always where the carpet's pile points.

Hands that push him over the carpet are too soft for his sense of touch, and his cables would lie differently from what he
thinks. So he looks again when something has shaken him and he has been still for 2 s since. When he has done nothing
himself since the last look, the carpet decides however far away it says he is, as long as at least 80 places on it agree.
Then his reckoning is right again and the event `felt.slid` says where to he was moved.

## Reflexes (teddyd)

No brain is needed for these and none can switch them off:

- **stop** freezes the servos where they are, at once; its latch refuses every move until the owner asks for one.
- **Falling**: a move is given up when the tilt is heading past its guard (`senses.ahead`), and the servos let go before
  he hits the floor. In the simulator as corrected on 24 December 2026 it caught all 59 falls of his everyday moves, 0.2 s
  before he lay. In 1,981 other runs it let go twice, when he leaned by more than 40° and would just have stayed up. With
  the gentler moves of 25 December it had nothing to do in 2,816 runs (88 moves in 32 worlds each), and did nothing.
- **Getting up**: from the floor with the get-up that fits how he lies (`motion/recovery.py`), up to four tries, then the
  interrupted part of the move once more, and of steps only what was left of them. First he turns to where he was going, or
  to whom he had in front of him, when he is more than 25 degrees off: who falls on his side rolls over to get up. Pushed over
  in eight simulated walks and turns he had faced up to 178 degrees the other way then, walked back to where he had come from,
  or done a whole turn once more. Now, in 18 of them, he ended 6 degrees from where he should face on average, 20 at worst
  (2027-01-01). He takes the shorter way round, unless his cables would wind around him. Was he about to stop when he fell,
  because of something in his way for example, then he says so and takes no further step.
  As soon as his feet carry him both ankles balance (docs/MOVES.md). A newer
  request ends any other move at once, but a get-up is finished first: half way up nothing else can begin. So is the way
  down, to sit, kneel or lie, as soon as he leans or is about to: turning back there he fell in 19 of 48 simulated tries,
  going on in none of 64, and he stands about a second later (2026-12-31). And so is the twist of a quick turn that he is
  in: cut off in his first second of turning he fell in 33 of 764 simulated tries, with it in 3, and the next thing begins
  half a second later. Out of a walk he goes straight into the stand, which threw him in none of 567.
- **Getting up by himself**, after a fall while he had nothing to do: five times in ten minutes at most, and only after a real
  fall (fast, with a hit, then still within 3 s), also when he leans on something and is not flat on the floor. Not when he
  slowly sagged down, not in somebody's hands, and not after any `stop`, latched or not, or after joints were switched off by
  hand, until somebody asks him for a move. If he cannot, he says why (`warn`). `TEDDYPI_SELF_RIGHT=0` turns it off.
- **After a move of his own that the reflex has ended** (`play`, the lab's moves) a soft fall counts as well. And when he has
  kept his feet, he does not stay bent over as his joints have sunk, but straightens up by the way, a second after he has come
  to rest: 36 of 36 times in the simulator, 1.9 to 3.7 s after he let go. Before, he stayed like that until somebody asked him
  for something, 17 of 17 times (2027-01-01).
- **A joint that is caught**: more than 15° from where it should have arrived a while ago (three readings in a row), it goes
  limp for 0.2 s and is told again, at most twice in a job. Arms at any time, legs only while he lies. The job's record
  counts it (`params.caught`).
- **An arm at rest pushes no more** (`Motor.rests`): its own friction keeps it 3 to 5 counts short of its goal, and pushing
  against that warms its servo by 9.5 °C a minute for each degree. 0.3 s after it has arrived it is told to be where it is.
  Not his legs, nor while he lies, holds something between his hands or somebody measures him (raw jobs). `goals` and every
  comparison with them stay as the move wants them.
- **Limits**: hot servos, an empty battery, a silent IMU, changed servo settings, the charger's cable. A refusal is the
  reason in his own words, for a voice to pass on: "my battery is down to 10.80 V, and below 10.9 V I don't move". One that
  began with "tethered:" had him tell people that his cable had stopped him, whatever came after it. A step draws the battery
  down by 0.2 V, so in the end it is a walk that reaches its limit first: he puts his feet together with one more step, as
  where his cables end. (Until 2026-12-29 he went limp with one foot in the air.) A joint that gets to 70 °C on the way ends
  a walk like that, too: forty steps take him 45 s, and he would not begin them any more.
- **Something in his way** ends a walk with both feet on the floor as well: op `steer {why: "I stopped in front of a black
  cable."}` is for whoever watches his way, and the job has failed with these words (`guard` is `in_the_way`). For that his
  head has to look down, and only while he stands can his camera check that it does. So `act` takes a `tilt_deg`: his head
  goes there first (about a second, he waits 3 s at most), and straight ahead if it was turned to somebody beside him. Then
  he walks, and when he has seen on the carpet where he stands it comes up again as far as it was, unless somebody has asked
  it for something else since, and after a `stop` only when the latch is lifted. In the simulator it makes no difference to a
  walk or a get-up where his head looks meanwhile (2026-12-31).
  Sent further in the middle of a walk that he had begun without a look, he can do it on the way: `steer {tilt_deg}`. His
  head goes down at once, in 0.6 s, unchecked and only where it has always gone. One that is turned aside by more than 10
  degrees stays so, and the answer's `looks` says whether he looks where he goes. In 384 simulated walks with such a nod in
  the middle of a step he fell 12 times, in the same without it 14 times.
  `BodyClient.act` and `BodyClient.steer` do all that by themselves for more than five usual steps ahead (docs/MOVES.md,
  "Coming, and going back").
- **His eyes in a turn**: `act` takes `eyes`, on whom they stay while his feet turn him (docs/CAMERA_HEAD.md): `{heading}`,
  where that is, as `heading` in the feed (None: nobody is there, and he looks ahead meanwhile), and `tilt_deg`, so high he
  looks at them, `then_deg`, so high he looks straight ahead in the end, `after`, only if nobody has asked him to look
  elsewhere since that wish. His head begins when the turn does. The job's `wish` is the number of this look, and `looked`
  says how it has ended, mostly within half a second of the turn. Without it his head stays as it is on his neck, and turns
  away from them with him.
- **Silent joints**: a servo that has not answered for 2 s is `numb` in the state, he refuses to move, and says so once
  (`warn`, kind `joints`), as he does when they are back. On 2026-12-28 all 16 fell silent at once, in the moment their motors
  got power for a high five, which he still did: the board asked each of them and heard nothing for 4 ms (`ff` in its reply),
  while battery, balance and head went on. Then only switching him off and on helps, and whether the motors are on nobody
  knows. Since then nobody asks a servo while the motors get power, for 60 ms (`hal/board.py`).
- **Pulse** (`teddyd/pulse.py`): one row a minute in `~/.local/share/teddypi/pulse.csv` (battery and how fast it changes
  at rest, hottest servo, the computer's heat, load and free memory, which networks are up and whether one is stuck),
  written through to the card: when he falls silent, the last rows say what came before. If he is plugged in and the
  battery goes down all the same, he says so (`warn`, kind `charger`), at the earliest after 25 minutes. The board tells
  only the voltage; from how that goes at rest he knows within some minutes that nothing charges him (`on_battery` in the
  feed), and for how long he can still walk on his battery (`battery_left_min` in teddyd's `state`; about an hour in all,
  measured on 2026-12-29 while somebody played with him). He asks for his charger 15 minutes before he no longer can
  (setting "battery notice"), again when it is too low, and once he is charged, whether to mind his cables (`warn`, kind
  `battery`); switched on with his charger in he asks that too, but only once until he has minded them again. On his battery
  he does not dream. When nobody answers him over the network, `cut_off()` tells whether it is his own cable: out, or stuck
  (see Network port).
- **Switched off at any moment**: nobody has to shut him down first. A file he keeps is written beside the old one and then
  takes its place, a new one is on the card before it gets its name (`keep` in `core/files.py`; use it for whatever has to
  last). One that is damaged all the same counts as missing (`kept`): he starts without it, and the log and
  `tools/health.py` name it. `tools/update.sh` ends when everything is on the card. How his memory mends itself: docs/MIND.md.
- **When the card is full or at its end** (`teddyd/pulse.py`): with each row of his pulse he looks whether it got there. With less
  than 500 MB left, or when the card takes nothing any more, he says so, once after a start and then once a day (`warn`, kind
  `card`; `card` in teddyd's state, and `tools/health.py`). Some cards at their end say yes to everything and keep nothing, so he
  reads the row back past the computer's own memory, and believes it after three minutes. He goes on moving, talking and thinking:
  what nobody has asked him to write down he puts down with `files.jot`, which doesn't mind, and what he knows he can still read
  (`Memory._read_only`). Whoever asks him to remember or change something hears that it can't be written.
- **When the card itself breaks**: "Save a copy of him" on his page (`/copy`, `core/backup.py`) is a ZIP file with all that
  lies in his folder: memory, goals, moves, dreams, settings, calibration, maps, pictures, and the branches of his code that are
  not on GitHub. It is made while it is sent and needs no room on his card, so it also comes from one that is full or takes
  nothing any more. Not in it: keys and sign-ins (whatever only he may read, mode 0600), the films and measurements of his last
  moves, the simulator's model. He sends it nowhere by himself, because it says all that he has heard, and it takes his own
  key, which is in the address that `teddypi-lab link` prints: the code on his page holds another one that opens everything
  else, because guests scan it too (`lab.server.lab_keys`).
  `tools/put_back.sh FILE` gives it back to him, those branches as `refs/copy/NAME`, and keeps what it takes the place of.
- **Switched on**, he hears and answers as soon as there is a way out of the house, by cable or by Wi-Fi, and hears 40 s
  after the switch in any case (`teddypi-voice.service`). `network-online.target` waits for both of them, for a weak Wi-Fi
  up to a minute. As soon as he could answer he says so, once ("I'm awake.", docs/BRAIN.md).
- **"Update yourself"** (MCP `update_myself`, `core/version.py`): he says what is new, and his workshop changes him over as to
  any other branch (docs/SELF.md; `tools/update.sh` in a unit of its own) as soon as he has said it, after what he is
  building just now. Then he says how it went, and offers to try out the moves that his body has never done
  (`lab/practice.py`, `untried`). Without his voice or his body he goes back by himself. It needs no key to him, and works
  while ChatGPT refuses his sign-in, because the Claude that stands in has the tool too.
- **Automatic updates** (setting, off unless his human wants it; `version.by_himself`): the program of his abilities looks for
  a new version every half an hour. One that nobody has added to for an hour he gets as soon as nobody has talked with him or
  touched him for three minutes, he does nothing and builds nothing. Nobody hears of it: he remembers what is new (`felt`).
  When any part of him is worse off with it he goes back, tries once more, then waits for the next version and says why
  (`warn`, kind `update`). Not while he runs another branch or an older version: whoever has put him there wants him there.
- **Switched off in the middle of an update**, he starts as what he was before, whatever had not got to the card: until a new
  version has shown that it works, `.git/way-back` is there, a script that leads back, and `teddypi-teddyd.service` runs it
  before anything of him starts. A minute later his workshop begins once more (`shop.catch_up`). An update that breaks off by
  itself, without network for example, also leaves his code as it was.
- **His own changes to his code** (docs/SELF.md) are commits on the `main` of his checkout, and ten minutes after they are at
  work on GitHub's as well. `tools/update.sh` puts those that are not there yet on top of the new version, also when it is told
  a commit of main that is newer than all he has. What does not fit waits on a branch `own/<commit>`, and he sets about to
  bring both together himself. An older commit is exactly that one, without them. Work that is not committed stops the update.
- **Network port**: a Raspberry Pi 5's can stop sending from one moment to the next, with the link up and nothing in the
  log, and it stays like that ([7339](https://github.com/raspberrypi/linux/issues/7339),
  [7661](https://github.com/raspberrypi/linux/issues/7661)). `teddypi-net.service` (`provision/files/teddypi-net-check`,
  root) sees that nothing leaves, switches the port off and on, starts its driver anew if that does not help, and tells
  him (`warn`, kind `network`). `tools/update.sh` keeps it up to date but never turns it on: that is up to the owner.
- **Wi-Fi**: when it is weak it throws him out now and then, and NetworkManager does not always go back to it. On 2026-12-29
  it did not try once in ten minutes while his cable was out, so he had no voice. The same service joins it again: after 10
  to 20 seconds, then every two minutes at the latest, only a network that he joins by himself, and never one that somebody
  has left on purpose (`nmcli device disconnect`). When his cable comes out, new connections go over the Wi-Fi at once with it
  (`ignore_routes_with_linkdown`), and else only when NetworkManager has noticed some seconds later. His human switches the
  service on by telling him to stay on his Wi-Fi (setting "stay on wi-fi"; he asks back once).
- **Torque off** 1.5 s after the last job. Every move of the library begins and ends with bent knees (`ready`), which stays
  up limp; if he has a stance, he goes into it first. Out of any other pose, the low squat of `rest` too, he gets ready
  before a move (`movebook._from_here`).
  Also when the daemon is told to end (`systemctl stop`): a move in progress is cancelled and he goes limp, because from
  then on nobody watches his servos.
- **Broken off in the middle of a move**, by a stop too, he stays as he is with his motors on when his legs are away from the
  stand (`Teddyd._holds_on`): on one leg or in the middle of a step he would tip over without them. Until the next request, a
  second stop some seconds after the first, somebody's hands, a joint of 70 °C, or two minutes (setting "frozen after a stop").
- **From one leg, or out of the middle of a step**, into the stand (`movebook.steadily`): whatever interrupts a move, the next
  one begins with that, slower than out of a squat (30 ms a degree instead of 21), and the ankles that carry him answer his
  lean meanwhile. Straight back he fell on the way in 88 of 543 simulated tries in worlds like his carpet, so in 33
  (2026-12-31; out of a walk or a turn in 25 of 319 and 8, off one leg in 63 of 224 and 25).

## Imagination (the lab)

- **Physics** (`lab/physics.py`): MuJoCo rollouts on all cores, many worlds at once. A core of a PC is 140 times faster than
  real time while he stands and 55 times while he walks, on his soft carpet (2026-12-25).
- **Worlds** (`lab/worlds.py`): nobody knows Teddy's exact weight, his servos' stiffness or how soft and slippery his carpet
  is, so a move has to hold up in many likely worlds. `Belief` weighs 64 of them by how well they predicted his real moves.
  `ahead` is how many millimetres all of his weight sits further in front than the model has it.
- **A move he made up** (`Lab.run_move`) is tried from where he is before his body gets it: in the likeliest world and in a
  dozen others, a second for 14 seconds of dancing. In his stance he has to bend his knees first, and it is tried from the
  stand meanwhile, so he begins 1.3 to 1.8 s after he was asked (simulated Teddy, 2026-12-24). What he is doing, or
  practises, he leaves for it like that as well, as for every other move: then it takes 1.4 to 3.7 s, for out of a step he
  goes back slowly. Until 2027-01-01 it was tried from the middle of the step and refused in 8 of 16 tries. Whatever he is
  asked for while it is still being tried is the newer wish, and wins. The dozen others take three quarters of that time, so
  what has held up in them from his stand (`holds` in the library: a dream from the beginning, in 64 worlds) he tries in the
  likeliest one only, until his stand, what he takes himself for or the simulator is another, or his body has failed at it.
- **Feeler** (`lab/feel.py`): teddyd's own senses, fed with what his balance sensor would say in such a world: in coarse
  steps, a little off and a little late. Whatever steers by it is tried with that.
- **Something for his hands** (`lab/things.py`): a can before his toes, or a carton that somebody holds out to him and
  takes back. That is how `pick_up` and `take` are checked.
- **A floor that is not flat** (`lab/uneven.py`): low ridges on all sides of where he stands, up to 4.5 mm high and in
  every world somewhere else, as cables and folds in a carpet lie. His usual walk was found on it (docs/MOVES.md), and
  better steps that he finds himself have to hold there too.
- **Twin** (`lab/twin.py`): at every `moving` it plays the same frames ahead of him in the 32 likeliest worlds (not when
  he picks something up: nobody knows here what there is). It knows
  0.25 to 0.5 s after a move starts how it will probably end. It only tells (`foreseen`, `compared`); it stops nothing.
  Afterwards it compares every joint and his balance with each of those worlds, moment by moment, at the delay that
  suits each world best: a command and a reading take their time on the servo bus, and a late joint looks like a soft
  one. A walk has a rhythm of its own in every world, so there it compares the turn, how he leaned and how far each
  joint gave way under him on average. When he falls, what counts is what he felt until his servos let go. The second
  after a move counts too: with weak servos or on a deep carpet he tips over slowly, when the last pose is long reached.
  Not when something else began in it, or somebody took him. That is how he learns his own body. In three hidden worlds
  of the simulator of 25 December 2026 he knew after 24 gestures how stiffly his servos hold to within 9 %, how strong
  they are to within 3 %, and where his weight sits (`ahead`) to within a millimetre. How deep he sinks in he knew to within
  0.05 mm on two carpets; a board he took for a firm carpet. How heavy he is and how slippery the floor is hardly show in
  such moves: there the guess stays a guess, as wide as before. A few steps show his weight too, to 3 to 5 mm, and without
  a scale. `worlds.json` keeps where the model had its weight then (`centre`), so this stays true when somebody corrects
  that. It also keeps the first guess (`FIELDS`): when somebody has corrected the simulator and fitted that anew to his
  recordings, he begins to learn from there again. `compared` also says how late his servos were (`late_ms`).
- **Recorder** (`lab/recorder.py`): the body feed of every move, from half a second before it until he has stood still for
  eight seconds, with the frames he was given: `~/.local/share/teddypi/recordings/<time>-<move>.npz`, and `-fell` when he
  fell. The last 60 stay and 400 falls, about 100 KB each. `rows, about = recorder.read(path)`: which way he tipped first,
  and which joint gave way. "Watch again" on Teddy live shows one of them (`lab/again.py`), without any camera: the real
  one as his joints, the way up and his heading say, and beside him, in step, the simulated one with the same frames in
  the world he takes for his own. How far he went nobody measures: his lower foot stays where it is. On the simulated
  board that found his way again to within 1 cm in ten of thirteen moves and 2 cm in the others.
- **Dreamer** (`lab/dream.py`, `teddypi-dream.service`): varies the moves he knows, keeps the best one for every step of
  40 effects (crouch 1 cm, 2 cm ..., reach, balance on one leg, kick, bob up and down 2 times, 3 times ...), and builds
  the next ones on those. What he finds to the left he tries to the right at once, and a kind that is new to him he begins
  with whatever he knows that comes closest to it. From all of them together he makes up dances (`lab/dance.py`). Where a foot leaves the floor he
  also tries out which ankle should keep his balance meanwhile (`motion/balance.py`). In between he looks for better steps
  to walk and to turn (`lab/steps.py`; docs/MOTION_LAB.md, "Better steps"). What passes the gate in 90 % of 64
  likely worlds becomes a move of the library (`crouch_5cm`, `lean_forward_30deg`). It waits while he moves, below 11.1 V,
  while his charger does not charge him, and above 75 C, rests more and more from 58 C on, and thinks less and less when
  nothing new turns up. With `teddy autonomy dream` it
  skips that last delay and thinks about one effect after the other, except the six that take him somewhere: after 680
  rounds they got him 2 cm and 20 degrees far, and his steered walks do it better. All battery and thermal checks still apply. It only saves simulated moves. On a separate request for physical practice,
  check the body pause, lock, stop latch, battery and servo heat before starting the lab's guarded practice. It
  excludes travel moves and simulates each move again from the measured pose. The library records hardware results
  separately.
- **Practice** (`lab/practice.py`, `LabClient().practise()`): when somebody asks for it, his body does what it has never
  done, everyday moves that an update has brought and what he has only dreamed, one move after the other, and with
  `keep_on` also what he dreams meanwhile, until somebody stops him (docs/MOTION_LAB.md, "Learning").
- **Check** (`teddypi-lab check FILE`): the same worlds for the moves in `data/moves`; teddyd plays only what has passed.
  `teddypi-lab check --his` tries all of them in the worlds that he takes for his own by now, and names those that he should
  be careful with: after somebody has given him something to carry, or when a move goes wrong again and again.

## A simulated Teddy

```sh
TEDDYPI_RUN_DIR=/tmp/teddypi-sim uv run python -m teddypi.teddyd.server --sim     # --start on_back | face_down | on_side
TEDDYPI_RUN_DIR=/tmp/teddypi-sim uv run teddypi-lab serve                        # http://127.0.0.1:8770
TEDDYPI_RUN_DIR=/tmp/teddypi-sim uv run teddypi-lab dream
```

This is the real daemon on a simulated board with a body in MuJoCo: he sways, falls, gets up, gets warm. With `--world
friction=0.6 strength=0.8 lean=2` his floor and his servos are not what he expects (the names are in `lab/worlds.py`),
and nobody tells him: a test of whether he finds out and stays on his feet meanwhile. `--puppet` leaves out the physics.
Everything of his lives in `TEDDYPI_RUN_DIR`, also what the real one keeps in `~/.local/share/teddypi` (`user/`: job log,
self-made moves, what he learned about his body), so the two never meet. To give him the real one's moves and
calibration, copy them there, or point `TEDDYPI_USER_DIR` at a copy.

`uv run python tools/endurance.py --minutes 4 --seed 1` lets such a Teddy live through rough minutes by himself: moves cut
short, storms of requests, stops, shoves, being laid down, his own moves, practice, a killed teddyd or lab. It ends with
what was wrong, for example a joint that moved after a stop, or a program that needs more and more memory. Run it after a
change in `core/`, `teddyd/` or `lab/`, best with three seeds side by side. Its first runs (2026-12-24) found what no test
had asked for: every client left its connection to teddyd open, the lab grew to twice its size, and a move began with
"too fast for the servo" when his arms were up.
