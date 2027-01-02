# Teddy's moves

What Teddy can do with his body, where each move lives, and how sure we are of it. Joint names and degrees are the
Motion Lab's (docs/MOTION_LAB.md). **"In simulation" means exactly that**: the last section says what the real body has
shown and what it still has to confirm.

| Move | Where | How it was made |
|---|---|---|
| `stand`, also called `ready` | `data/moves/`, the same pose as `motion/gait.py` `stand()`. Once somebody has shown him how to stand, only `ready` means this one (docs/CORE.md) | Computed: centre of mass over the middle of the soles |
| `stand_tall` | `data/moves/` | With nearly straight legs: set by hand on the real Teddy, who stood around like that with his motors off from 23 to 28 December. Since then he stands around in `stand`, where every move begins, and this is a move like any other: he stays in it until the next one |
| `rest` | `data/moves/` | Down into a low squat that stays up with the motors off; `stand` brings him back up |
| `lie_down`, `lie_down_front` | `data/moves/` | Onto his hands first, then gently on his back or his front |
| `kneel`, `sit_down` | `data/moves/` | Down onto his knees, where both hands are free, or onto his seat, where he needs them |
| `get_up_kneeling`, `get_up_sitting` | `data/moves/`, chosen by `motion/recovery.py` | From there over his hands or over his back; the ends are those of the two get-ups below |
| `get_up_front`, `get_up_back` | `data/moves/`, chosen by `motion/recovery.py` | Made from Hiwonder's moves, tuned in thousands of simulated falls |
| `walk_forward`, `walk_backward`, `step_left`, `step_right`, `step_in_place`, `turn_left`, `turn_right` | `data/moves/`, steered by `motion/gait.py` `Walk` | A formula that watches the IMU 20 times a second and balances with the ankles |
| `walk_fast` | `data/moves/`, the same `Walk` with the numbers `QUICK` | Twice as quick: steps as long as in the other walk, and twice as many. He speeds up and slows down over several of them |
| `walk_zombie`, `walk_penguin`, `walk_soldier`, `walk_model`, `walk_sneak`, `walk_old`, `walk_gorilla`, `walk_cowboy`, `walk_tightrope` | `data/moves/`, the same `Walk` with other numbers and `arms` | Ahead like somebody else: a zombie, a penguin, a soldier, a model, a burglar, somebody old, a gorilla, a cowboy, somebody on a tightrope (see "Walking like somebody else") |
| `quick_left`, `quick_right` | `data/moves/`, steered by `motion/gait.py` `Pivot` | A quarter turn in half the time: a few big twists with one long step between them |
| `brace` | `data/moves/`, steered by `motion/gait.py` `Firm` | He steps into a stance in which nobody pushes him over easily, stands like that for five seconds a count and steps back |
| 96 gestures | `data/moves/` | Designed for this body: waving and all else that people say with their hands, a list under "Gestures"; squatting, reaching down, punches, kicks, five dances. `wave` and `dance` are words for one of them (see "His usual wave, and another one"). 75 of them flow (`motion/flow.py`), the kicks balance (`motion/balance.py`) |
| `pick_up`, `take` | `data/moves/`, steered by `motion/grip.py` `Hands` | He takes something between his two fixed hands, from the floor or from somebody, and goes by what his shoulders feel (see "Picking something up") |
| `dance_disco` and its tune | `data/moves/`, `motion/tunes.py` | Twenty seconds at 120 beats a minute: hips from side to side, pointing, the robot, wings. In every pose he arrives on a beat, and both ankles balance. The tune is written in notes and made when it is needed, and the voice, which has the loudspeaker, plays it (docs/MIND.md) |
| `macarena`, `ymca`, `chicken_dance` and their tunes | the same | What everybody knows, twice round in 15 to 20 seconds. They flow, and a hand arrives on its beat. The tunes to them are his own |
| `dance_1`, `dance_2` ... and their tunes | `data/dreams.json`, `lab/dance.py`, `motion/tunes.py` | His own: he makes them up in the simulator from what he has dreamed, and the tune is made from the dance (docs/MOTION_LAB.md) |
| `push_ups` | `data/moves/` | Over his hands into a plank, down and up as often as he was asked to (up to ten times in one go), and then he stays on his front |
| 22 gestures for talking | `data/moves/talk_*.json`, picked by `voice/hands.py` | Small, 1.7 to 2.5 s: a hand opens, offers, beats time, weighs (see "Gestures"). No brain knows them; teddyd plays them by the way (`aside`), as it does the gestures of the arms alone that he puts into his words as a sign (`SIGNS` in `voice/hands.py`). The tag `talk` is all a new one needs |
| `one_leg_left`, `one_leg_right` | `data/moves/` | "Can you balance on one leg?": five seconds on that leg, the other knee up, arms out like on a tightrope. The ankle balances |
| 13 poses and `model` | `data/moves/pose_*.json`, `model.json` | Held for a photo: hand on the hip, disco, hero, archer, teapot, victory, fly, ta-da, robot, crane, a sprinter's lightning bolt, dab, a big heart with both arms over the head. `model` goes through six of them. The ones on one leg balance |
| Look around | `motion/around.py` `look_around` | Turns his head, or his whole body, to the left, to the right and back, and joins what he saw into one wide picture |
| Turn to somebody | `motion/around.py` `face`, `turn_by` | Looks who is there, ahead, to the left, to the right and behind him, and turns to them; or turns by so many degrees: in big twists, or step by step when somebody wants it slowly (`quick=False`) |
| Come, and go back | `motion/going.py` `come`, `go_back`, `go_to` | Turns to somebody, walks up and stops in front of them; or walks back to his place, or to a spot on the floor |
| Follow | `motion/following.py` `follow` | Goes after somebody through the room: up to them, and on as soon as they go on |
| Turn the head | `motion/neck.py` `Neck`; to the side only with `TEDDYPI_PAN=1` | Small steps, each checked with the camera |
| Hiwonder's 116 originals | `data/original/`, results in `data/original_moves.json` | Recorded by the manufacturer |

teddyd plays a file from `data/moves` only while it carries `verified` with the digest of exactly this move. After any
change: `teddypi-lab check --write data/moves/<name>.json` (64 random worlds). `tools/try_moves.py` then plays moves on
the body, gentlest first, and writes down what happened. Asked to practise ("Teddy, practise", `teddypi-lab practise`) he
goes by himself through all that his body has never done in the version he has, five minutes at a time (docs/MOTION_LAB.md).

After a correction of the simulator all of them have to be checked again: `teddypi-lab check --write data/moves/*.json`.
`verified.simulator` names the simulator a move was checked in, and `tests/test_check.py` fails while any is from another
one.

## The body in the simulator

Every simulator loads Teddy through `motion/body_model.py`: the pinned PAB47 model, which is the CAD of a TonyPi Pro,
plus what did not fit Teddy. On 23 December 2026 all of it was compared with recordings of the real one from October
(four get-ups from the back, one that failed with an arm that hung, one from the front, and leaning sideways until he
fell), with eleven pictures the iPhone took of him then, and with his first moves on his carpet. On 24 December came the
first 60 recordings of everything he feels, 100 times a second: turns, side steps, gestures, a dance, two falls from one
leg, two in walking and seven times getting up. Points 6 to 8 come from them.

1. **Joint zeros** (`lab/calibration.py`), by far the largest error: the table measured on a TonyPi Pro was 22 degrees
   off at Teddy's hips, 15 at the knees and 11 at the shoulders. Every pose in degrees came out bent by that. The new
   zeros come from the pictures and agree within 2 degrees with a fit of the recorded get-ups. They are close to
   Hiwonder's own zero pose (action group `0`).
2. **Joint ranges.** The model stopped the hip at -62 degrees; Hiwonder's moves drive it to -85. The ankles stop at 28.5
   degrees outward: that is where the real ones stopped.
3. **Shapes that touch the floor.** The model's simple shapes are made for parts that bump into each other. Lying, Teddy
   was 30 mm too thin with them, and kneeling he stood on the wrong edge of knees that were 10 to 13 mm too thick in
   front. So the CAD outline of every part above the ankles touches the floor, it alone, and nothing but the floor.
4. **Feet.** The soles are 60 mm out, 27 in, 50 back and 59 ahead of the ankle's axis. The servo that rolls the ankle
   sits on the foot plate and turns with it; in the model it hung from the shank and lifted a tilted foot off the floor.
   A sole touches the floor with six pads, one at each corner and two beside its middle, which carry two thirds of him.
5. **Hands and weight.** Instead of two grippers with 57 g servos he has fixed claws: a long finger on the outside that
   curls in at its end and a short thumb on the inside, 114 mm from the elbow's axis to the end. Where they are was read
   from ten pictures of the desk camera of 28 December. They are slimmer than the hands he had in here until then and
   sit a centimetre further out, which is why his real hands stayed 4 to 5 cm apart whenever he clapped. The gestures in
   which a hand touches something are bent by the claws since. The battery sits in the middle, and his whole weight 15 mm
   further in front (next section but one).
6. **Servos** hold with 32 N·m/rad, not with the model's 12, and they rub inside, with 0.4 N·m. His joints say so: each
   is where it was told to be 0.05 s before, 0.8 degrees short of that on the side it comes from, at any speed. At rest it
   stays short for good, his arms by a degree, his knees by 1.2 when they lift him and not at all when they let him down.
7. **Brackets and foot plates bend where no sensor sees it.** When only his arms move, his legs read the same, and still
   he leans further: 0.12 degrees forward for every millimetre that his weight moves forward (59 stops in the recordings
   of 24 December), to the side a tenth of that. He swings on it, forward and back in 0.27 to 0.35 s, sideways in 0.14 to
   0.23. A stiff body on a soft carpet does none of that: it leaned a fifth as far and swung in 0.24 and 0.12 s. So beside
   some of his servos sits a hinge that nobody moves and nobody reads (`GIVES` in `motion/body_model.py`): 9 N·m/rad where
   a leg swings forward at the hip, 22 where it goes out to the side, 25 where the foot rolls. Which ones bend came out of
   his two tries on one leg. The joints of the simulated one were led where the real ones had been, and his torso had to
   lean as the real one did, moment by moment. With these three it is 1.3 to 1.8 degrees off forward and 0.9 to the side;
   with hips alone 1.3 to 2.4 to the side, with nothing that bends 1.2 to 2.6.
8. **The floor.** Teddy stands on a carpet, not on a board. He sinks in by 0.4 mm, slides on it more easily than on a
   board, and his feet twist in it. More about that below.

With this the recordings of October came out as they were: Hiwonder's get-ups worked in 18 of 24 (back) and 24 of 24
worlds (front) on a board, the failed one failed in 24 of 24, and leaning sideways he tipped over where he did. On the
carpet the one from the back is still a little harder for the simulated Teddy than for the real one (63 of 96 worlds, he
16 times of 17), so with get-ups the simulator errs on the careful side.

His accelerometer showed him 3 degrees further forward than the pictures. Its z axis reads 0.05 g too high; teddyd takes
that off and measures it again whenever he has lain still on his back and on his face.

Two traps for anyone who writes a test with it:

- The pads of the soles are the only thing of his feet that touches the floor, with a higher contact priority than the
  floor: their friction and their softness count, not the floor's. Set them with a `Variant` (`lab/physics.py`).
- A timed servo move starts where the joint **is**, and under load a joint hangs a little below its target. So teddyd and
  the simulator do not send a target again that did not change (teddyd does when the joint should be there and is more
  than 10 degrees away: then a frame was lost).

"Random worlds" below are copies of Teddy (`lab/worlds.py`) with other servo stiffness (32 ± 6 N·m/rad), strength (0.95 ±
0.07 of what they can do), brackets (± 25 %), weight (± 4 %, and its place ± 5 mm forward or back), friction (0.5 ± 0.2
times the model's), carpet (he sinks in 0.4 ± 0.2 mm), floor slope (± 1.5 degrees both ways), every joint off by ± 1.2
degrees and both ankles by another ± 1.5. The number after ± is one standard deviation. A move that steers by the balance
sensor gets one with the faults of the real one (`lab/feel.py`, which is teddyd's own `senses.py`): the pitch gyro in steps
of 15.6 degrees/s, zero points that are a little off, a board that sits a degree crooked, and an answer that reaches the
servos 50 ms after what it answers.

## On a carpet

Whatever gives way under him or in him moves his weight when he leans, and that tips him further. He is fine with his
weight in the middle of the soles. 25 mm further the pads on that side sink in, and the limit is about a third of a sole,
not its edge. On one leg there is no such place at all.

**After a big move he swings on**, 3.1 to 3.6 times a second by his accelerometer, each half of a swing 0.66 to 0.8 of
the one before, so within a second it is over. (For a day we took him to swing nearly four times a second for much
longer. That was the pitch gyro, which knows only steps of 15.6 degrees/s.)

**His feet twist in the pile.** The soles hold on to it, it gives way, and as soon as one foot comes up, the other one
springs back. In his four real turns of 24 December every step turned him 17 degrees forth and 7 back, and with the first
steps of a walk it was 15 degrees to the right within half a second. In the simulator the pads of a sole hang on a body
of their own, and between it and the foot is a spring: 0.48 N·m/rad divided by the depth in mm (`TWIST` in
`lab/physics.py`), and a little friction.

**Which carpet it is, how his servos rub and what bends in him** was found by playing the recordings of 24 December
again in the simulator, all of them at once: turns, side steps, gestures, standing on one leg, the beginning of the
walk, five times getting up, how he swings after a big move, how he leans while only his arms move, and how far every
joint is from where it was told to be. About five hundred sets of numbers were tried. One evenly soft carpet explains
everything best, a fairly hard and slippery one: he sinks in by 0.4 mm, and his soles slide with half the friction of
the model's. What did not come out before does now: with the balancing of 24 December he rocks on one leg and falls as
the real one did, Hiwonder's get-up from the back works in 63 of 96 worlds (on him 16 times of 17, in the simulator of
25 December in 4 of 10), and his turns of that day get on as slowly as they really did.

So the moves do four things:

- **Weight in the middle.** 28 gestures were bent anew: whatever the arms do, the hips take the weight back over the
  middle of both soles.
- **The ankles balance**, in every walk, in whatever stands on one leg, at the end of a get-up, and in what bends his
  knees or his hips a lot (next sections).
- **The leg that carries him alone leans out**, because it bends to the inside.
- **Slower steps back and shorter ones forward**, 37 and 50 mm/s instead of 45 and 60.

## Where his weight is

The moves are made for the weight of the model, and the first ones were made for a wrong one. The CAD puts it 15 mm too
far back. Four things say so, and none of them knows of the others:

- **He fell.** On 23 December five of six turns of the real Teddy ended on his face, within a second or two. The
  simulated one did that with 15 mm in 8 of 32 worlds, with 20 in 28 of 48, with 25 in 38 of 48, and with none or 5 mm in
  hardly any.
- **He leaned** 2 to 4 degrees forward on his carpet, standing with his joints at 1. That is 15 mm, too.
- **Somebody set him up by hand** so that he stood by himself with his motors off. In the simulator he stands there with
  any weight from 5 mm behind to 40 mm in front of the CAD's.
- **Hiwonder's own moves** were made on a real robot. 109 of them, without the ones for stairs, hurdles and lying down,
  in random worlds, 1744 tries for each number on the carpet of 23 December and 872 on the one of today:

| his weight is further in front than in the CAD by | 0 mm | 10 | 15 | 20 | 25 | 27 | 30 |
|---|---|---|---|---|---|---|---|
| Hiwonder's moves end on his feet, 23 December | 79 % | 91 % | 96 % | 94 % | | 80 % | |
| on the carpet and with the body as they are known since 28 December | 86 % | 95 % | 94 % | 89 % | 79 % | | 62 % |

In their stand his weight is then 2 mm from the middle of the soles. The stand that was computed here for the CAD's
weight had it 17 mm in front of the middle, without anybody knowing, and all moves began and ended there.

So since the afternoon of that day the model has these 15 mm (`FRONT_MM` in `motion/body_model.py`), and the hips are 25
mm further back in the stand, in every step and in every move that stands on his soles. That is 7 mm more than
Hiwonder's: his joints give way forward under load. Of 2232 tries (93 moves in 24 worlds) 95 % hold with his weight
where the model has it, 87 % when it is 14 mm in front of that, and 81 % when it is 14 mm behind. A move should forgive
a centimetre to either side: a cable may pull, a joint may be a little off.

**What he felt on 24 December says the same**, and that is a fifth witness: the turns, the first steps, standing on one
leg and getting up fit best with his weight where the model has it. 4 mm further in front or behind they fit a fifth
worse, 8 mm half as much again.

What is left on the body, `tools/why_he_fell.py` reads out of what he felt in his falls and turns (last section). A tool
that let him rock on his ankles for it is gone since 28 December. It went by how his soles tip when he leans, and that
says little about his weight now that his brackets bend, too: 16 mm in front it took for anything from 8 behind to 7 in
front, and with 16 behind the rocking threw him in 3 of 4 worlds.

## Balancing on one leg

A move file with `"balance": "left"` or `"right"` names the leg that carries him, and teddyd plays it through
`motion/balance.py`: 20 times a second the ankle of that leg takes off what the balance sensor says he leans away from
the pose, at most 8 degrees and 200 degrees/s. It works against how far, how fast and how long he leans.

**The first two real tries fell**, on 24 December after 5 and 7 seconds, and it was the balancing itself that threw him.
He rocked to and fro every 0.5 to 0.9 seconds, a little further each time, from 2 degrees up to 6. From what he feels to
what his ankle does takes a tenth of a second. A strong answer that comes so late pushes him on instead of holding him.
The simulated Teddy did not show that until his servos rubbed and his brackets bent like the real ones (28 December). In
192 random worlds each he fell

| | without balancing | with the numbers of the two real falls | now |
|---|---|---|---|
| `one_leg_left`, `one_leg_right` | 31, 33 | 188, 185 | 6, 3 |
| `pose_crane` | 33 | 183 | 5 |
| `kick_left`, `kick_right` | 29, 22 | 185, 184 | 6, 5 |
| `pose_disco`, `pose_hip` | 16, 9 | 131, 122 | 6, 5 |
| `model` | 16 | 138 | 5 |

So now the ankle answers gently: 0.15 degrees for every degree he leans, 0.065 for every degree a second, and 0.4 a
second for every degree that stays. That holds him where his weight or the floor is not where the move thinks: in worlds
twice as uncertain as his own he falls in 249 of 1536 tries with it and in 498 without. A third stronger he falls just
as often, but on a hard carpet his ankles tremble, his soles creep, and he slowly turns away from whoever is watching.

**The leg that carries him bends, so its hip leans out before the other foot comes up.** With all of him on one foot the
brackets give way, and his torso sags towards the foot that is up. The real one felt that within 0.4 s in every try, 3
to 4 degrees. The balancing brought him upright again, but with the ankle, and that carried his weight too far out. So
he fell inwards while the foot came up and outwards when it came down again. Since 28 December the hip of that leg rolls
3 degrees further out as soon as his weight is over the foot (`one_leg_left`, `one_leg_right`, `pose_crane`), and the
foot takes 1.4 s to come up, not 1. In worlds half as uncertain again as his own that leaves 34 falls in 1152 tries,
before 95 (not counting the worlds in which he cannot even stand). A kick is quicker than the sagging. There his weight
swung too far out, so now it goes 1.5 degrees less far over and takes a quarter of a second longer: 35 falls in 768
tries instead of 76.

What else goes wrong in `teddypi-lab check`, in 1 to 4 of 100 worlds: his lifted foot touches the one he stands on, or he
ends more than 3 cm from where he stood. The foot passes 78 mm to the side of the other one; with 61 mm the servos at
his ankles scraped along each other.

On one leg it is his weight that counts. In worlds twice as uncertain as his own he nearly always falls outwards over
the foot he stands on, and in `pose_hip` on his back. So since 25 December his weight is 3 mm further in
(`one_leg_left`, `one_leg_right`, `pose_crane`) or 7 mm further forward (`pose_hip`, the beginning of `model`).

**With both feet on the floor** (`"balance": "both"`) each ankle answers two thirds as strongly to how far and how fast
he leans, because there are two. It began with the end of a get-up and with `dance_disco`. Since 25 December `dance`,
`stretch`, `sway`, `twist`, `squat`, `crouch` and `pose_fly` have it too, the moves on both feet that threw him most often
in the uncertain worlds, nearly always on his back: together with the bow of that time 253 falls in 1536 tries there, now
204. The bow of 28 December does without: it throws him as often as the one before did with it, 34 and 31 times in 288
tries there and 4 and 4 times in his usual worlds. The others do not
need it: thirteen more (nine poses, `air_guitar`, `kung_fu`, reaching down) fell once in 1248 tries in his usual worlds
without it and never with it, 94 and 82 times in worlds twice as uncertain, and he rocks less without. Those of the arms
alone gain nothing at all.

A stop freezes him in the middle of it like in any other move, and the twin beside him balances the same way, so that it
still knows how the move will end.

## Walking

`Walk(forward, side, turn, heading, seconds)` in mm/s and degrees. It gives one pose per frame, 20 frames a second.
`steer()` and `go_on()` change the walk while it runs, `finish()` ends it in the stand. Every walk starts and ends in
`stand()`.

- He sways over one foot, then the other. How fast he tips forward or back goes to his hips, and three to four times as
  much of it to his ankles. Without an IMU he still walks, on a firm floor.
- Before the first step he stands still for a moment (0.15 s, 0.8 s at most) and feels how far he leans: a sloping
  floor, joint zeros that are off, servos that give way. The ankles take that off. Without this he fell in up to 4 of 10
  worlds, nearly always backwards. He goes on measuring it while he walks, against the lean that is normal for the gait
  (`level_at`): once he has turned round, a sloping floor tips him the other way.
- **Then he sways over to one side and back before the first foot comes up** (`rock`). When he falls, he nearly always
  falls on his back within the first two steps, in the simulator and on the real carpet, where his cables pull at his
  back as well. So he also keeps his weight further forward over his feet than he did on 24 December. A pull that is
  like having his weight 8 mm further back throws him no more often than none (9 of 1086 walks and turns, and 10 of
  1146); one like 14 mm is too much (46 of 1044).
- **After the last step he comes up slowly** (`rises`, 1.4 s instead of 0.8, since 31 December). In the moment in which he
  straightened up he tipped over on his back now and then, in worlds like the real carpet after 14 counts 5 of 282 times
  ahead and 12 of 473 times back. Now it was once in 755.
- **The whole sole carries him.** On 24 December he was to walk four steps forward and fell, twice: the foot that should
  have been in the air was told to come up by 8 mm and came up by 1, he turned on it by 16 degrees, and the steering
  answered by sliding both feet apart in the middle of walking. Since then his feet come up by 14 mm, really. What was
  left was a drift: always to the same side, up to 40 degrees in four counts, and steering against it did nothing. On
  one foot his brackets bend, so that he sags towards the foot that is up, and he stood on the inner edge of his sole
  and pivoted on it with every step. Now hip and ankle roll the leg that carries him outward (`hip_out`, `ankle_out`):
  the sole lies flat, and he stays up. On bad carpets he falls 4 times in a hundred with it, and 14 with what was enough
  for a body that does not bend.
- **He turns before his weight moves over.** He has no joint that turns the leg, so he turns by sliding both soles in
  opposite directions while both are on the floor. A carpet takes back a part of it: a foot that carries weight twists
  in the pile, and springs back as soon as the other foot comes up. So what counts is that the foot he will stand on is
  not twisted. It has just come down and carries little. When he turns at once, it slides round, and the foot that
  twists is the one that comes up next (`turn_by`: he is done after this share of the time on both feet). Until 28
  December he turned while his weight moved over, and lost up to half of every step again, as in his real turns of 24
  December.
- **And the foot in the air has to be in the air.** On 28 December the real Teddy was asked to turn left twice, and both
  times he turned to the right, by 36 and by 29 degrees. A left and a right step took him 0.7 s then. In worlds in which
  he rocks and leans like he did on that carpet the lowest corner of the foot came up by only 2 to 4 mm: it scraped over
  the pile and took him back with it. Now the two steps take 1.1 s, he sways half as far again to each side, and the
  foot comes up by 10 mm there and by 18 in the usual worlds. In the worlds like his he now turns 43 of 45 degrees, and
  5 before. On his real carpet, in the night to 29 December, he turned to the left three times in a row, 60 degrees each:
  63 and 59 it was, and 27 the one that something new had cut short. No fall, and 10 s each.
- **While he turns step by step his weight lies further ahead over his feet, too** (1 January, not yet on the real carpet).
  On simulated carpets like his own the slow turn had been the weakest of his steps: he tipped over backward, mostly while
  he stepped, 55 times in 1279 turns of 45 degrees. With his weight 3 mm further ahead (`ahead` in `SPIN`) it is 27, and 7
  instead of 10 in 381 quarter turns. On the usual floors, which give way less, it costs him a few falls (40 instead of 32
  in 1536), and among ridges it makes no difference. He turns as far as before.
- **He walks over cables and folds** (31 December, not yet on the real carpet). On a floor with low ridges, 1 to 4.5 mm
  high and 6 to 15 cm apart (`lab/uneven.py`), seven counts of walking had thrown him in 142 of 480 worlds, and walking
  back in 37 of 144. It is not the toe that gets caught: a gentle hill as high does it as often. The sole tips on the
  ridge, his joints give way and double that, and he goes over, mostly backward. Ankles or hips that answer a tipping
  sole made it worse, and so did steps that were to catch him; twice as many corrections a second did nothing. What
  helps most is his weight, 8 mm further forward over his feet (`ahead`), and a little that he walks 1 cm lower: now it
  is 77 of the 480. Back he walks with his weight only 4 mm further forward, because with 8 he tipped over at his first
  step: 21 of the 144. He is as quick as before, his leg motors make a twentieth more heat, and on a flat floor he falls
  as rarely in 40 counts. On carpets on which he rocks as on the real one, where he had gone over on his back in the
  first steps, that is once in 96 walks instead of 7 times. Feet that come up twice as high brought nothing more, and
  then his servos were at their limits with longer steps. Over a stiff cable of 5 mm he still falls in 29 of 192 tries
  (52 before), so on his way to somebody he stops before one. Steps 25 or 40 percent longer throw him more often on such
  a floor, 67 and 80 times in 240 over the same way instead of 49, and back it is the same: steps 30 or 60 percent longer
  are quicker home, but threw him in 93 and 117 of 256 walks of ten counts, and the short ones in 59. His own cables lie
  behind him. The fast walk fell in 50 of 144 tries of three counts:
  a search of 45 rounds found one that is a fifth quicker, but none that falls less. The quick turn (9 of 192), the slow
  one (3 of 96) and steps to the side (3 of 192) do not mind. After a fall among such ridges he stands again after the
  first try in 143 of 160 worlds (151 on a flat floor).
- **While he does not get on, his feet slide further**, up to two times as far as at first (`FURTHER`). A carpet that
  grips well needs that, and on a slippery one it would throw him: how far his feet slide decides how often he falls.
- **While he walks he holds his direction with the edge of his sole** (`edge`, 31 December, not yet on the real carpet). He
  does not answer every twist: the mean heading of a whole step cycle counts. Is he off, the foot that carries him tips to
  one side, half a degree for every degree and 4 at most. So he pushes himself on with one edge of it, past his middle, and
  that turns him by 2.5 degrees a second for each degree, on carpets of every kind; backwards the other edge does it. Until
  then his feet were to slide past each other for that, as in a turn on the spot, and he walked slower meanwhile, by half.
  On a carpet like his that did nothing: after 30 counts he had come 0.6 to 1.2 metres and was 10 to 32 degrees off, and
  now it is 1.2 to 1.8 metres and 3 to 7 degrees. To the side the edge does nothing, so there his feet still slide.
- **He walks up to 40 counts in one go** (`MOST_STEPS`). What throws him is beginning and stopping, not going on: in 2,300
  simulated walks he fell no more often in 30 counts than in five. On four kinds of carpet 40 counts take him 1.9 to 2.5
  metres, back 1.4 to 2, and in the quick walk 3.4 to 5.8. One of a hundred such walks ends in a fall. On the way he can
  be given another direction and more steps, so whoever sees where he goes need not stop him for it
  (`BodyClient.steer`). When he has fallen on the way he turns back to where he was going and walks only what was left.
- When he leans to one side, his body moves over, 3 mm for a degree. A foot that carries too much never comes free of a
  carpet.
- A turn to a heading measures itself with the gyro and ends 4 degrees before it, because the last step still turns him.
  **He corrects it only from 7 degrees on, three times at most, and gives up when he does not get on:** when four
  seconds bring him less than 8 degrees closer, on a slippery floor or with a weak battery, or when his feet have taken
  him 8 degrees the wrong way (`WRONG_DEG`), by the mean of a whole step cycle. Every correction costs 3 seconds.
- In side steps his feet stay 16 mm further apart than in walking (`side_wide`). Closer together they touched now and
  then. **They have numbers of their own**, found twice on 29 December. With the walk's numbers two counts to the left had
  hardly moved him. The first own ones took him 5 cm a count in every simulated world, and on the real carpet that afternoon
  1 cm. The recordings of it, played again in the simulator, showed why, once its floor and his joints gave way as much as
  his: he tips back onto the foot that is just coming after, so it lands where it stood. The second ones, found in worlds
  like that, keep both feet down for longer, take 1.3 s for a left and a right step, not 1.1, and lift them less. There each
  count takes him 4.5 cm (the first ones 3), and 3 where the first ones get him 1.5; in his usual worlds nearly 6. He fell 15
  times in 1,152 tries on carpets of three kinds, with the first ones 17 times. **Not yet on the real carpet.**
- **A walk can have numbers of its own:** `{"gait": "turn_left", "numbers": {"lift": 28, "period": 1.2}}` is a move file
  like any other, with every number of `Gait` in `motion/gait.py`. So he can try his own way to step, `teddypi-lab
  check` it and keep it, without a new line of code. `"stride": 1.4` makes his steps so much longer, in the
  same time. He looks for better numbers by himself while he dreams, and tries them on his carpet when he practises
  (docs/MOTION_LAB.md, "Better steps").
- **`step_in_place` has numbers of its own, so that it looks like marching** (29 December, not yet on the real carpet): his
  knees come up high, his arms swing twice as far, and his feet lift by 22 to 26 mm, 8 to 16 with the numbers of the walk.
  Two steps take 1.5 s. In 384 tries of three counts, on carpets of three kinds, he fell 3 times, and 5 times with the
  walk's numbers. In less than 1.4 s for two steps he falls more often, and with a knee 10 mm higher still he touches
  himself.
- He begins with the right foot, but a turn to the left on the spot with the left one, so that both turns are mirror
  images. Begun with the outer foot, three counts carried him 2 cm back on average.

`teddypi-lab check` lets every random world steer its own walk, three counts each, and it counts only if he went the way
he should: 59 to 63 of 64 for each of the ten. In 384 other worlds, the same ones for each (the middle one, and what
two of three stay within; in six of these worlds he cannot even stand):

| | fell | went | turned | in |
|---|---|---|---|---|
| `walk_forward`, five counts | 6 | 32 ± 3 cm | 1 ± 6 degrees | 8 s |
| `walk_forward`, forty counts | 9 | 255 ± 25 cm | 1 ± 9 degrees | 45 s |
| `walk_backward`, five counts | 7 | 25 ± 2 cm | 0 ± 4 degrees | 8 s |
| `walk_backward`, forty counts | 7 | 197 ± 17 cm | 0 ± 8 degrees | 45 s |
| `walk_fast`, five counts | 14 | 71 ± 10 cm | 0 ± 9 degrees | 7 s |
| `walk_fast`, twenty counts | 20 | 295 ± 36 cm | 2 ± 10 degrees | 22 s |
| `step_left`, five counts | 12 | 27 ± 6 cm | 0 ± 7 degrees | 9 s |
| `step_right`, five counts | 20 | 28 ± 5 cm | 1 ± 9 degrees | 9 s |
| `step_in_place`, five counts | 11 | 3 ± 2 cm | 1 ± 5 degrees | 11 s |
| `turn_left`, three counts | 11 | 4 ± 3 cm | 44 ± 4 degrees | 7 s |
| `turn_right`, three counts | 9 | 4 ± 3 cm | 44 ± 4 degrees | 7 s |
| `turn_left`, six counts | 12 | 6 ± 5 cm | 88 ± 5 degrees | 12 s |
| `turn_right`, six counts | 8 | 6 ± 4 cm | 89 ± 4 degrees | 12 s |
| `quick_left`, three counts | 8 | 2 ± 1 cm | 49 ± 5 degrees | 3 s |
| `quick_right`, three counts | 9 | 3 ± 1 cm | 49 ± 5 degrees | 3 s |
| `quick_left`, six counts | 12 | 3 ± 2 cm | 94 ± 4 degrees | 5 s |
| `quick_right`, six counts | 12 | 3 ± 2 cm | 95 ± 4 degrees | 5 s |

In worlds twice as uncertain as his own, with servos up to 25 ms later still, he fell in 54 of 1204 walks, side steps
and turns before the turn got its slower steps. With the numbers of 25 December it was 253 of 1204.

**Walking twice as quickly** (`walk_fast`, with new numbers since 29 December; the same afternoon it worked on his real
carpet) is the same formula with the numbers `QUICK`. A left and a right step take 0.51 s, not 1.06, and one count is two of
each, about 14 cm. Over twenty counts he gets on by 13 cm a second, the slow walk by 5.5; on the floors that are hardest for
him it is 8 and 4.

- **His feet come up**, by 10 mm in the body that his own lab believes in and by 5 in the one that fits his real walks.
  With the numbers of 28 December it was 2 and 0: they scraped.
- **He speeds up over five steps and slows down over four** (`starts`, `stops`), and then he takes most of a second to come
  up into the stand (`rises`). The faster he is to go, the more that matters. With a fifth more speed, all of it within one
  step and gone within one, he fell in 46 of 576 simulated walks, backward where his weight sits far back, forward where it
  sits far ahead, and with a soft start and end in 26 to 29. At this speed it is 34 of 1,728, and 27 with them.
- In 1,728 other walks on new carpets, typical ones, some as his own lab believes and some as his real walks were, he fell
  27 times, 8 of them where he cannot even stand. With the numbers of 28 December he fell 44 times, and got a sixth to two
  fifths less far.
- When he is to stop because his cables end, he goes on for 3 to 4 cm, 8 at most. The slow walk stops within one step.
- **The foot in the air helps.** The faster he tips forward, the further ahead it comes down, by 0.75 mm for every degree
  he leans and 0.07 for every degree a second (`step_p`, `step_d`). Without that he fell in 37 of 1,728, not in 27, and
  with three times as much of it he trips over himself. The slow walk does not have it.
- **There is not much more haste in him.** With a quarter more speed, and feet that were to come up by 18 mm, not by 14, his
  leg servos were at the end of their strength 43 % of the time (34 now), in 10 of 64 worlds for more than a quarter of a
  second in a row, and the check refused it.

**Turning twice as quickly** (`quick_left`, `quick_right`, since 29 December; the same afternoon it worked on his real
carpet: "What the real body has shown"). Twelve seconds for a quarter turn are too slow. So several ways were tried in the
simulator:

- **Two feet on the floor turn him only while both carry the same weight.** Then one slides ahead, the other back, and
  he turns between them. As soon as one carries more than two thirds of him, the light one slides along and he stays
  where he is. Of what his feet do he turns about half to two thirds, however slippery the floor is, because his long
  soles have to twist on it as well.
- So the turn of `Walk`, whose feet slide 9 mm each way while his weight goes over, needs many steps. With the best
  numbers for that way a quarter turn still took him 6.9 s.
- `Pivot` does it in big twists: up to 45 mm each way with his weight in the middle, up to 40 degrees in a third of a
  second. After each one his feet are far apart, one ahead and one behind, and have to change places for the next. That
  takes **one long step**: the foot behind goes ahead of the other, or the one ahead goes behind it. With two short
  steps, one for each foot, it took him half a second longer and he fell as often.
- **Each of these steps carries him by 3 cm**, ahead or back, so they come by turns and he stays on the spot. The first
  one goes back, because after the first twist he tips back, by 3 to 7 degrees in all eight recordings of his real
  turns. Only when he tips by more than 7 degrees he steps to that side, so that the step catches him (`choose`), and he
  lifts no foot while he rocks (`calm`). Until 1 January 2027 2.6 degrees were enough for that, so several steps in a
  row went the same way: two quarter turns took him 14 cm away on his real carpet. In 1428 simulated turns a quarter
  turn now ends 4 cm from where he began (before 5.4; one in ten beyond 7.4, before 11.4) and a half turn 6 (before 8.6;
  11.4, before 17.1).
- **Half of his falls came in the first second and a half**, backward: he sinks into his knees while he begins to twist,
  and that tips him back by 7 degrees, on his real carpet by 5. So the first twist is half as big as the others now
  (`first`). And he puts right only half of the lean that he feels in his stand (`level_share`): in 480 simulated stands
  the true lean was 0.49 to 0.58 of the felt one, the rest is the error of his balance sense.
- **The other half came in the last half second**, backward too. After the last twist he comes up slowly (`rise_s`),
  because he tipped over when he straightened up at once, and his ankles stopped balancing as he came up. Now they
  balance until 0.2 s before he stands (`HOLDS_S`).
- **With both he falls less often**: in the same 4570 fresh turns 99 times instead of 154 (30 degrees 9 and 22 of 766, 60
  degrees 24 and 28 of 759, 90 degrees 26 and 47 of 1519, 180 degrees 40 and 57 of 1526). A quarter turn takes 5.2 s in
  them instead of 5.6 and a half turn 10.1 instead of 10.7, because the pause after each step is shorter (`back_s`).
  Shorter still, he has to wait longer until he is calm. His weight further ahead in the first twist, his torso bent, or
  down into his knees before he twists: none of it helped. Smaller twists all the way hardly did either (54 falls
  instead of 67 in 1901 turns), and they take longer.
- After every twist his gyro tells him how far he has come, and so how far apart his feet go for the next one, or
  whether it takes one more.
- The numbers (`Twists`) come from a search over 36 of them at once, some 50,000 simulated turns, in three kinds of
  worlds: the usual ones, those his own lab believes in after 115 real moves, and those that fit six of his real walks.
  In 1536 fresh ones of all three kinds a quarter turn took him 5.6 to 6.7 s then and 45 degrees 3.4 to 4.5 s, on average
  he came within 5 degrees of what he was told, and he fell in 3 of 100 (since 1 January in 2). That was no more than with
  the slow turn: in the same 1152 worlds he fell 38 times with this one and 42 times with that.
- **So he turns when nobody says how**, since 29 December, 6 am: whoever asks him to turn, to look at them or to come has
  called for `BodyClient.turn`, and that takes the big twists. He watches them himself (`motion/around.py`): when they
  throw him or get him nowhere, he does the rest of that turn step by step, and after the second time in a row every turn
  for an hour (`quick_turns.json` in the user dir). Then he tries again. "Slowly" is always step by step, and the setting
  "quick turns" switches the twists off.
- **On both knees**, a twist of his thighs turned him by 15 to 31 degrees and a big one tipped him over. Getting down on
  them takes 4.6 s and getting up again 5.6 s, so that is no quicker. An arm on the floor has not been tried yet.

### Walking like somebody else

"Walk like a zombie", "now like a penguin" (1 January, simulated only). Nine ways to go ahead that look like somebody else
(`core.client.LIKE`), each a file in `data/moves/` that says `"gait": "walk_forward"`. So each is his usual walk in all that keeps
him on his feet: his steps go where he leans, his ankles balance, and he can be steered, sent further and stopped on the way. "From
now on walk like a penguin" makes it his usual walk, and its steps can be longer or slower like those of any other. His usual walk
holds in 63 of 64 worlds, takes him 6.3 cm a count and tips by 17 degrees at most:

| walk | | holds in | a count | tips by |
|---|---|---|---|---|
| `walk_zombie` | stiff and swaying, both arms stretched out | 58 | 6.4 cm | 22° |
| `walk_penguin` | waddling, short quick steps, the wings held out | 60 | 6.2 cm | 21° |
| `walk_soldier` | upright, lifting his feet, the arms swinging by 35 degrees | 62 | 7.1 cm | 19° |
| `walk_model` | hands on his hips, which swing to the side | 61 | 5.7 cm | 18° |
| `walk_sneak` | slowly, on bent knees, bent forward, both hands in front | 60 | 6.1 cm | 18° |
| `walk_old` | bent over a stick, in short slow steps | 60 | 4.5 cm | 23° |
| `walk_gorilla` | bent, swaying, the arms hanging and swinging | 62 | 6.0 cm | 24° |
| `walk_cowboy` | legs apart, hands at the holsters | 60 | 6.7 cm | 14° |
| `walk_tightrope` | both arms straight out to the sides | 60 | 6.0 cm | 15° |

In the whole simulated Teddy each of them took three counts, and in the middle of one he was stopped, told "that's enough", sent
further, steered by 30 degrees (he came round by 18 to 37) or asked for something else: no fall. With one of them as his usual walk
he walks up to somebody 1.3 m further on in 29 s (penguin) or 31 (zombie), and goes back backwards as always.

What makes them look like that, beside the numbers of the walk:

- **`arms`** in the file: how he holds them on the way, degrees as in a move. The number `arms` says how far they swing from there.
- **`bent`**: so many degrees he walks bent forward on purpose. He balances around that, else his ankles would hold against it. In
  the check a walk may tip by 25 degrees in all, so beyond 8 too little is left for the swaying.
- **`waddle`**: so many degrees his torso leans over the foot that carries him, or away from it below zero: then his hip goes out to
  the side. His soles stay flat, because his hips and the length of his legs make up for it.

What it took:

- With the numbers of his usual walk the zombie, the gorilla, somebody old and somebody who sneaks fell in 16 to 28 of 96
  worlds, because their arms hang further ahead and they lean. The same search as for his other walks found 23 numbers for each of
  them, and for the penguin. The other four walk with his usual numbers and three to five of their own.
- Arms that swing by 45 degrees to each side had both shoulders at the end of their strength for a quarter of a second in 18 of 64
  worlds. By 35 they have some to spare.
- With a hand on his hip as in `hands_on_hips` it rubbed there in one world of three, because his torso sways as he walks. Now his
  elbows are 8 degrees further out.
- Who sneaks sees his own hands in the picture of his way, and the model that reads it took one for a thing in his way in 4 of 18
  drawn rooms. So its question says that it may be his own whenever he holds an arm up in front of him (`way.HANDS`): then in none.
  He also holds them 10 degrees further apart since 1 January, 10:50 pm. With his head 20 degrees aside they hide 1 % of his way
  and not 28, and he holds in 60 worlds and not 58 (in 192 others 8 falls, 6 before).

## A cable on the floor

He has two of his own, so they were laid in front of him, behind him and between his feet, and he turned and walked
(28 December, simulated, nothing of it on the real carpet yet). What counts is how far a cable still stands out when he
is on it: a thick carpet swallows half of it.

| a cable lies | stands out by | he falls in |
|---|---|---|
| across his way, he walks ahead | 1 mm | 2 of 283 tries |
| | 2 mm | 8 of 282 |
| | 3 mm | 28 of 282 |
| | 4 mm | 42 of 282 |
| | 5 mm | 58 of 189 |
| from his back away from him, he turns 45 degrees or walks back | 2 to 6 mm | 0 of 381 |
| right behind his heels, before his toes or lengthwise between his feet, he turns 45 degrees | 2 to 4 mm | 4 of 384 |
| | 4 to 6 mm | 14 of 374 |
| right behind his heels and across, he walks back | 2 to 4 mm | 1 of 64 |
| | 4 to 6 mm | 21 of 63 |

So his own cables are no danger as long as they run away from his back. He should not walk over one that lies across,
and when he comes to somebody he looks for that (see Coming).

Told to step over it he does (`over=True`, see Coming). With the walk he has since 31 December, in 192 worlds each, five
counts over a stiff cable that crosses his way at up to 25 degrees: one that stands out by 3 mm throws him in 8, 4 mm in 19, 5 mm
in 28, 6 mm in 55, 7 mm in 88 and 8 mm in 115. No other walk does it better. At 5 mm the one like a model falls in 31, like a
cowboy in 37, his own longer steps in 38, backwards 39, on a tightrope 52, a soldier and a gorilla 59, a burglar 64, a penguin 65,
somebody old 68 and a zombie in 80. One that lies askew by 40 degrees throws him no more often (26 in ten counts, 43 when it
lies straight across), but his soles slide along it, and it takes him twice as many steps. Beyond 50 degrees he hardly gets over it.

**It is a seesaw.** With the cable under the back half of his sole he tips forward by 5 to 10 degrees while the other foot
is in the air, and with one under the front half he tips back. Whatever answers that comes too late, as with a push. In
the same 188 worlds he fell in 53 as he walks now, and no less often when he put the other foot down at once (64 to 75),
when his ankles answered strongly beyond some angle (55 to 91), or with his weight further back or ahead (60 to 77), or
when he lifted his feet higher (63). A search over 29 numbers of the walk found one that falls in 37 of 275 tries instead
of 74, at three quarters of the speed. That is not worth it on a carpet where only his own cables lie.

## When somebody pushes him

The simulated somebody pushes at his chest for a tenth of a second, so that all of him would move at 0.4 m/s. In his
stand that throws him about every second time.

**A step that catches him comes too late.** Whoever is quick enough puts a foot where he is falling. With him 0.12 s go
by from the beginning of the push until his servos hear of it, and 0.23 to 0.39 s until a foot is off the floor. By then
he leans too far. With the best numbers that a search found he stands a push of 0.43 m/s and not only 0.33. For that his
motors would have to be on all the time, and teddyd would have to wait before it lets go of the servos in a fall. So he
has no such step.

**Standing firm does not have to be quick.** `brace` puts his right foot 8 cm ahead of the left one and both 2 cm further
out, in four steps, and then he bends his knees until he stands 4.5 cm lower, his arms out of the way of his knees. The
same pushes from all sides, in the same worlds, for one who stands and one who stands firm:

| | in his stand | standing firm |
|---|---|---|
| 0.4 m/s | stays up in 197 of 375 | in 345 of 375 |
| 0.5 m/s | in 72 of 191 | in 136 of 191 |

Without a push he falls in 6 of 376 tries. Three things had to be found out for that:

- **The first step goes ahead**, there and back. With a step back first he fell forward in 8 of 187 tries while he had
  just begun to sway, with one ahead in none.
- **He straightens his knees slowly**, in 1.3 s. In 0.8 s weak servos did not manage it, and he sat down backwards.
- **On the way back he turns to where he faced before.** Feet that come together like that turn him by 15 degrees.

## Gestures

What he says with his hands. Each is asked for by its name and takes 3 to 7 seconds:

| | |
|---|---|
| Hello and goodbye | `wave_right`, `wave_left`; `wave_big` for somebody far away; `wave_both`; `wave_small`; `goodbye`; `good_night`; `welcome`; `bow` |
| With somebody | `shake_hands`, `high_five`, `fist_bump`, `hug`, `after_you_right`, `after_you_left`, `promise`, `beg`, `drink`, `call_me` |
| Come, stop, go | `come_here_right`, `come_here_left`, `stop_hand_right`, `stop_hand_left`, `calm_down`, `hush`, `listen`, `hurry_up`, `shoo` |
| Yes, no, who knows | `yes_fist`, `no_way`, `shrug`, `think_right`, `think_left`, `scratch_head`, `idea`, `what_time`, `facepalm` |
| How he feels | `thank_you`, `hand_on_heart_right`, `hand_on_heart_left`, `blow_kiss`, `clap`, `cheer`, `laugh`, `surprised`, `sad`, `yummy`, `phew`, `yawn`, `cold`, `cover_ears`, `flex`, `gorilla`, `hands_on_hips`, `fold_arms` |
| There | `point_right`, `point_left`, `point_forward_right`, `point_forward_left`, `look_far`, `salute_right`, `salute_left` |
| As if | `rock_baby`, `swim`, `drive`, `drums` |

**They flow** since the afternoon of 28 December (`"flow": true`, docs/MOTION_LAB.md). Before, every pose of a gesture was a
full stop, all joints set off and arrived together, and only the arms moved: a machine that waves. Now

- the shoulder leads and the elbow follows 40 to 60 ms later;
- all of him takes part. He dips a little before he lifts an arm and rises with it, by 6 mm, which is all that he can be
  taller than in the stand. While he waves his shoulders lean from side to side by 5 to 8 degrees. He leans towards
  whoever gets his hand and away from what he does not want, and the other arm does not just hang there;
- the legs are computed for all that: both soles flat where they are, and his weight over the same spot as in the stand,
  or 2 to 5 mm to the side where he shifts it on purpose.

A new one is made the same way: first where the hands are at which moment, then what the body adds, then the legs.
`stand()` is where each one ends. The gestures used to return to the pose measured at the start; joints give way a little
under load, so after a dozen of them in a row he leaned by 20 degrees.

An arm that goes up gets the time for it: a joint that turns more than 60 degrees does at most 125 degrees a second on
average. The servos can do 215 to 240, but a move eases in and out: at 160 degrees a second the shoulders ended 20 degrees
late, now it is 10.

**Three dances** that everybody knows, `macarena`, `ymca` and `chicken_dance`, are made like that too, only counted in beats:
0.56, 0.5 and 0.44 seconds. A hand arrives on its beat, its elbow a little later, and his knees give in between. A joint can
do 270 degrees a second, so what a dancer does within one beat he sometimes begins half a beat earlier. The letters are for
whoever stands in front of him. The Macarena, the longest one, turns him by less than 3.5 degrees in 9 of 10 worlds.

They hold in 59 to 63 of 64 random worlds: in one to three of these 64 he cannot even stand. The kicks are the only ones
on one foot: he shifts his weight over the standing foot, swings the other one back and forward, and puts it down again.
Meanwhile he leans up to 22 degrees; the file allows 28. They hold in 60 and 61 of 64. `dance_disco` holds in 58, because a
servo is at its limit there for more than a quarter of a second.

### To the music that is playing

`BodyClient().dance(ears)`: he hears how quick the music is and dances to it, each pose on a beat, until it is over.

- **The beat** (`motion/beat.py`). `Ears` get what the microphone hears, and `ears.beat()` says how long a beat is and when
  the next one comes. It is arithmetic, not a model, and takes 30 to 90 ms: at which pace does it get louder again and
  again, in the last twelve seconds, or the last eight when the music has only just begun? Both halves of them have to say the
  same. Among 280 songs that a program made up (pop, rock, house, hip-hop, folk, swing, waltz, ballads), played through a
  small loudspeaker in a room, half of them with noise and the whir of servos, he finds 232 at the first look and none
  wrongly. In 400 pieces of talk he heard a beat once, in noise and silence never. The beat is right within 9 ms and its
  length within a quarter of a per cent. In the tunes to his own dances, which were written for people, he finds it in 72 of
  74 pieces and was half a beat off in one. A lullaby on a music box has often none for him.
- **The dance** (`motion/dancing.py`). In his own dances and the disco every pose ends on a beat, so he stretches all their
  times alike. He takes one pose to every beat, to every other one when the music is quicker than 131 beats a minute.
- **One after the other.** A stretched dance is tried in the simulator before his body does it, like any move that he has made
  up (`Lab.tries_dance`), and that takes the longer the longer it is. So he begins with eight beats, tries sixteen of
  another dance while he does them, and so on. The whole simulated Teddy moves 1.7 s after he is asked and pauses for one
  beat between two dances. His poses are within 30 ms of the beat (measured at 76, 118 and 126 beats a minute, eleven dances,
  no fall), because he begins an eighth of a second early (`gate.BEGINS_S`).
- **When the music stops** he goes back into the stand within two seconds, if his motors are not as loud as the music was.
  When it goes on within four seconds, so does he. Another song has another beat, and he goes on in that.

None of this has been tried with real music in a real room yet.

### The pose of somebody in front of him

"Teddy, copy my pose", "do what I do" (`abilities/copying.py`, `motion/copying.py`). He looks up at them, takes their pose with
his arms, like a mirror, and holds it. As a game he goes on with each new pose, until somebody says stop or nothing new comes
for twelve seconds.

- **What he sees.** A model says where in his picture their shoulders, elbows and wrists are, and whether each part of an arm
  points towards him, half towards him, away from him or neither. Everything else is reckoned: how high he holds his eyes says in
  which direction a spot lies, and how far apart their shoulders look says how far away they are. The word is needed because
  an arm that is stretched out towards somebody so small looks to him as if it were raised.
- **What his arms make of it.** His shoulder turns the whole arm ahead and up, and the upper arm and the elbow move in
  the plane that is left. So he can do nearly every pose with a straight arm or one that is bent in one plane, and comes
  within nine degrees in eight of ten others. A forearm that points ahead from a hanging upper arm is none of his: there
  he puts the whole arm where the hand is.
- **On his feet.** Each pose is a move that he has made up, so it is tried in the simulator and by the gate first. Of 60 drawn
  poses 58 passed at once. In the other two his hand would have gone through his hip, and he takes that arm aside by eight
  degrees at a time.
- **How well he reads them.** `tools/pose_eval.py` draws people of whom every angle is known. Of 32 of their arms Claude Opus put
  half of his hands within 13 degrees of where they should be and eight of ten within 22, in 2.4 s a look. Sonnet, which
  reads the floor for him, came within 16 and 24 degrees, in 4.4 s, and Haiku within 20 and 26. Two arms went quite wrong
  with Opus: a forearm that points straight at him, and a salute. More weight for the lengths of an arm, less for the
  word, or a limit for the elbow made nothing better.
- **How quickly.** He has a pose about six seconds after he looks: 2.4 for the model, 1.5 to 3 for the simulator and his
  arms. The whole simulated Teddy copied six poses of a drawn person in 45 seconds, with 3.6 for the model. When somebody
  changes their pose he sees it by the picture alone, and asks as soon as they hold still again.

Nobody has stood in front of the real one for it yet.

### A move from somebody's hands

"Teddy, I'll show you a move" (`abilities/teaching.py`, `motion/taught.py`; 1 January, in the simulator only). He stands there
with loose joints while somebody moves his arms. When they let go he does the same by himself and keeps it, under the name that
they give it ("call it the royal wave": `name_move`), until somebody says "forget that one again" (`forget_move`; its file
stays in the lab's folder `deleted`).

- **What he feels.** While somebody moves a joint he reads all of them without a pause, some 25 times a second, and else five
  times (`senses.LED`). It begins when a joint has gone 4 degrees and is over when nothing has moved for 2.5 s, when somebody
  says that this was all, or after 18 s.
- **What he makes of it.** Only the bends are left (`taught.bends`): he begins with both ends and adds the point where he would be
  furthest beside their way, until no joint is more than 3 degrees beside it. Between them he glides (`motion/flow.py`), so the
  trembling of a hand is gone. Where they have been quicker than 240 degrees a second he takes longer.
- **Before his body does it** it goes through the simulator, like any move that he has made up. Where an arm would go through his
  hip it goes 8 degrees further aside, and what does not hold for another reason becomes slower. Of 120 random lessons, with
  one arm or both, strokes of 60 to 420 degrees a second, pauses and a trembling hand, he could do 118.
- **In the whole simulated Teddy**, with hands that pull at his loose arms (`sim.hands` in `hal/emulator.py`), he has learned 21
  other random lessons, seven of them on a carpet as hard as his. He began 2.5 to 6 s after the hands had let go, and his arms
  went 1 to 3.6 degrees beside their way on average, 5 where one had to go aside.
- **After that** it is a move like any other of his own. "Slower", "bigger", "now with the other hand" (`lab/vary.py`) worked with
  all six that were tried. It can become his usual wave ("use that one from now on"), he does it when somebody wants to see all
  his waves if its name says that it is one, and when he has nothing to do he learns it by heart (`lab/by_heart.py`).
- **Only his arms.** His legs carry him while somebody moves them.

Nobody has moved the arms of the real one for it yet.

### How steady gestures are

**If they fall, they fall backward**, in the moment when he straightens up. In the typical world that hardly ever happens.
But his real joints give way more, and his weight sits about 5 mm further back: his own lab believes that after 115 real
moves, and six real walks say so, too. In worlds like that `thank_you` fell in 30 of 96, `yes_fist` in 27, `kung_fu` in 19
and `dance` in 12. What helps is weight further ahead. So in 25 moves both ankles lean him 2 degrees further forward (`ymca`
and `chicken_dance` 1.5), from the first dip on. They still begin and end in the stand and take as long as before. Only
`goodbye` and `talk_lean_in` stay like that until he is upright again, 0.4 seconds more, and `thank_you` rises a third of a
second later. `thank_you` and `kung_fu` would have bowed too deep: there his hips bend 2 or 3 degrees less and his ankles
lean 3 or 4. `rest`, the squat, sits further ahead as well. These 26 in fresh worlds, 832 tries in each kind:

| falls | typical worlds | as his own lab believes | as his real walks were |
|---|---|---|---|
| before | 1 | 24 | 56 |
| now | 3 | 6 | 1 |

**Deep knees threw him, too**, backward again, and already on the way down, however slowly he went. The ankles alone are not
enough there: he has to lean over his feet from the hips as well. So in `squat`, `crouch`, `reach_down_left` and
`reach_down_right` both ankles lean him 3 degrees further forward now, and his hips 7 when he reaches down and 2 in `crouch`.
`squat` comes up in 1.8 seconds, not in 1.3, and the other two in 1.3, not in 0.9. In `model`, the row of photo poses, the
ankles leaned 1.5 degrees more in every pose then, and 3 now. These five in fresh worlds, 480 tries in each kind:

| falls | typical worlds | as his own lab believes | as his real walks were |
|---|---|---|---|
| before | 0 | 7 | 45 |
| now | 0 | 0 | 13 |

**On the way down into `rest`** the same happened at half height, where his seat goes back faster than his knees go ahead: in
worlds as his real walks were he fell in 31 of 571 tries, every time backward. Slower, or further ahead at the end, helped
little. Now he glides through a pose at half height (knees 95 degrees) in which his ankles lean him 2 degrees further forward
than on the straight way, and he balances: 0 of 662 there, 0 of 616 in the other two kinds of worlds. More than 3 degrees
would throw him forward in typical worlds.

**Some of those worlds are not his.** Two to seven in a hundred of the worlds that fit his real walks throw him in nearly
every gesture, whatever it is. His real body has done 77 gestures in a row without a fall, so he lives in none of them, and
a move is judged by the others only: those in which no more than one of six gestures that he has really done throws him.
Looked at like that, `pose_hip` (3 falls of 239), `pose_disco` (4), `knee_bends` (1) and reaching down (0 of 119) are steady,
and leaning them further ahead only threw him forward in typical worlds, 5 to 10 times in 127. The row of photo poses was
not: 17 of 365. With another 1.5 degrees it is 2 of 365, and 4 of 380 in the other two kinds of worlds (before 2). What
stays shaky are one leg and the crane, 5 to 6 of 89.

**`kick_right_hard`** ("kick harder", 29 December), the first move that he has made for somebody by himself, swings further
back, then forward with the knee nearly straight: in the simulator the foot reaches 12 cm, not 6, and is almost twice as fast.
Its hip was at its forward end already. As his real walks were it threw him over backward in 38 of 211 worlds (`kick_right` in 3
of 103), so the leg that he stands on leans him 1 degree further forward at the ankle and 2 at the hip since that evening:
15 of 211, and as often as before in the other worlds. Since 1 January there is `kick_left_hard`, too, and both have numbers
that were searched for with a ball that rolls: they pass in 60 and 61 of the check's 64 worlds (before 59 and 56), and he leans
18 degrees in the middle, not 22.

**Kicking a ball** (1 January, in the simulator only). "Kick the ball" is the ability `kick_ball` (`abilities/kicking.py`): he
looks for it, walks up to it, looks down, takes the last step by what his legs tell him, kicks it with the foot that is nearer
to it, and looks how far it has rolled. A ball with the size, weight and bounce of a tennis ball, 4.5 cm beside his middle, in 24
worlds for each place:

| cm before the middle of his soles | 7 to 9 | 10 | 11 | 12, 13 | 14 | 15 |
|---|---|---|---|---|---|---|
| so far it rolls, cm | 43 to 45 | 40 | 33 | 28 | 24 | 19, and some kicks miss |

- **Each foot hits it 7 to 14 cm ahead and up to 10 cm to its own side**, also right in the middle. The kick before hit one only
  in 5 by 6 cm before each foot, and nothing in between. From places all over that patch it rolls 40 cm (22 to 101; before 33,
  18 to 96) in 216 fresh worlds, and he falls in 10 of them (before 12). A light plastic ball of 11 cm across rolls 45 to 82.
- **How it was found:** 43 rounds of a search over the angles and times of its poses, scored by how far the ball rolls from
  places all over that patch, less for leaning and for falls. What it ended with reached further but passed in only 57 of 64
  worlds. Halfway between that and the best one before, both are good. It is the third time that a point halfway is better than
  what a search ended with.
- **He stopped too late.** 64 short walks to a spot, 5 to 16 cm away, all ended 2 to 3 cm behind it, so in half of his tries his
  toes pushed the ball away before he could kick it. Now every walk to a spot stops 3 cm sooner (`going.STOPS_CM`) and ends
  within 2 cm of it, from 5 to 50 cm. When he comes from further away he stops another 7 cm before that and looks down first.
- **His own chest is before the ball.** Until that evening none of the drawn rooms had his body in its pictures. With it "kick the
  ball" was hopeless: he looked down as far as his neck goes, where half of the picture is his chest, and a ball that lies right
  for his foot is behind it. So he stepped to and fro for two minutes and gave up. Now he looks down by 45 degrees (docs/CAMERA_HEAD.md)
  from 18 cm away, where he sees all of the ball, and walks the last 7 cm. Of what he has before his foot then he sees a third
  to four fifths, the far side, so it looks up to 2 cm further away than it is: he takes the middle between that and what his
  legs say. Does he see nothing of it, he knows that it is there.
- **A ball right at his toes** he sees after a step back, and that is the first thing he tries when he sees none ahead. He takes
  one, too, when he sees no ball after a kick: it may have missed it.
- **A quick turn carries him**, and his legs know that to 2 cm. With the ball right beside his foot he has to reckon with it, or
  he stands on the ball. It was up to 12 cm for a quarter turn then, and is 4 since the same afternoon (`Twists.choose`).
- His toes end 6 cm before the middle of his soles, so a ball nearer than 9 he may push away on his last step. He aims for 11.
- **Rehearsed** with the whole simulated Teddy, a drawn camera and a ball that rolls: 20 places all around him, up to 1.5 m away,
  and on a carpet as hard as his 6 more. 26 kicks, each time with the first one, and no fall. His foot swings 18 to 33 s after
  he was asked when the ball lies before him, after 41 to 44 when it lies beside him and after 58 to 77 when it lies behind
  him. Since he finds things sooner (1 January, 5 pm) it is 36 to 45 s beside him and 44 to 58 behind him, and the ball lay
  twice as far away: 8 more kicks, each with the first try. On the hard carpet it rolls 20 to 30 cm. All that was without his own
  body in his pictures. With it 19 more, 7 of them on the hard carpet, again no fall and each with the first try: after 3 to
  32 s when the ball lies before him, 50 to 70 beside and behind him. Still to be seen on his real body: all of it.

**Where the hands go.** On 24 December the desk camera saw only half of what some gestures meant: the hands stopped 2 to
5 cm short of hip, chest and chin. Now they are there, and in the poses with a hand on the hip too. A hand stops 4 to 12
mm before his body, and when he claps 5 mm before the other hand: with every joint of the arm 3 degrees off it brushes him
at most. On its way to the hip it goes out around the thigh, on its way to the face it comes from the front.

**In the stance somebody gave him** he does them with all of him, too, when he is asked for one: he glides out of the stance
as it begins and back into it towards its end (docs/CORE.md has the falls). While he talks, and on his knees, his arms do
them alone, without what the body adds: no fall in 2784 tries on his knees.

**With people:** `high_five` holds the right hand up for two and a quarter seconds, `fist_bump` the fist out for two, and
`shake_hands` the hand for one and a half before he shakes the one that took it. Somebody will touch that hand, so it was
hit in the simulator (a push of 80 ms, 24 worlds). His fist and the hand he offers take 0.4 newton seconds from the front
or from behind and 0.5 from a side. The hand held up for `high_five` takes 0.2 from the front, a gentle tap: that high up
a push tips him sooner. A real slap (0.5) throws him on his back.

**While he talks** his hands do 22 small things (`talk_*`), and they flow as well. His upper arms stay beside him and his
forearms do the talking: bent inward the hand is before his belly, and from there it opens outward. With the elbows out
and the hands hanging he looked like a puppet. Ten of them fit whatever he says:
`talk_open_right/left/both`, `talk_offer_right/left`, `talk_beat_right/left/both`, `talk_weigh` and `talk_lean_in`. The
others mean something, so they are only for sentences about that:

| | |
|---|---|
| `talk_me_right`, `talk_me_left` | himself: the hand to the chest |
| `talk_big`, `talk_small` | both hands far apart, or nearly together |
| `talk_here`, `talk_far_right`, `talk_far_left` | here and now, or somewhere else |
| `talk_count_right`, `talk_count_left` | one thing after the other: three small strokes, each further out |
| `talk_again_right`, `talk_again_left` | again, and so on: the hand goes round and round |
| `talk_over` | nothing, never, the end: both hands wipe it away |

They hold in 60 to 63 of 64 random worlds, with his arms alone in that stance in 682 of 682 tries, and on his knees in 682
of 682.

### His usual wave, and another one

`wave` and `dance` are only words, their files name the move: `wave_right`, `dance_little`. Somebody who likes another one
better says so ("use the big one from now on"), and the very next "wave" is that one, whoever asks: `motion/usual.py`,
`usual.json` in the user dir. No restart, no update, no code. Any other gesture can give up its place too, and a walk or a
turn to steps of the same kind that he has found himself (docs/MOTION_LAB.md, "Better steps") or that somebody has asked for;
steps and turns to the left and to the right change together. Postures and get-ups can't, because his body counts on them.

```python
usual.all()                          # "wave", "dance" and whatever has been changed: value, default, options
usual.change("wave", "wave_both")    # from now on, and with None back to the first one
```

What kind a move is stands in its `tags`: "all your waves" are the moves with `wave` among them, and likewise `dance` and
`pose` (`BodyClient.moves()` has them in every row).

**A bit differently.** "Slower", "bigger", "with the other hand", "five times" need no model that writes a move:
`BodyClient.vary("wave", tempo=0.75)` makes `wave_2` out of it (`lab/vary.py`), tries it in the simulator and keeps it, in
less than a second on a desktop computer; `usually=True` makes it his wave at once. It finds what goes to and fro in a
move and makes that wider, or more of it; when a hand would get into his face, only the rest of him moves more. It goes as
far as his joints do and as quick as his servos can, and says so. Tried 616 times on 111 moves: slower and smaller always
works, the other hand wherever his two sides differ, bigger for 109 of them, three swings more for 53 of 61, and quicker
by 30 % for 72, by 10 to 25 % for another 32. After that he learns it by heart (docs/MOTION_LAYER.md). The same wish again
is the same move. Of each name the six newest stay, and those that somebody has chosen; the dances that he has made up
himself are none of them, though they are called alike. A dance that was made slower, bigger or the other way round has its
tune, as slow as he is (`motion/tunes.py`).

**Bigger steps.** "Take bigger steps", "walk a bit slower", "from now on walk like that": his walks ahead, back and to the
side can be asked for differently as well. Only one thing changes in them, how long his steps are (`stretched` in
`lab/steps.py`), also when somebody wants him slower, because each step needs its time: with two fifths more of it he fell in
12 of 288 simulated walks, with steps two fifths shorter in 7, with steps up to three fifths longer in 8 or 9, and as he
walks now in 8. The new walk is called `walk_forward_140`, which is 40 % longer steps, and goes through the check of every
everyday move before he takes the first one. That takes some seconds, so he has tried whatever somebody is likely to say
("bigger", "slower", "a bit", "much") before anybody asks: one a minute, on idle time, and anew when an update has changed how he
walks. The longest steps that pass take him 40 % further with each count, ahead and back. `walk_fast` and the side steps
have the longest already, and turns stay as they are. "Walk to me with long strides" works too: `come`, `go_back` and `go_to`
take such steps instead of his usual ones (`walks={"walk_forward": "walk_forward_140"}`), and only the last bit of the way,
too short for one of them, he goes as always. "From now on" holds for the left and the right side together, and while
it does he looks for no better steps of that kind by himself. "Walk like before" ends it.

`peekaboo` hides his face behind both hands, peeks past them and throws them open. In `air_guitar` his right hand strokes in
time with his knees, the left one goes from fret to fret, and one big stroke ends it. `punch_right` and `punch_left` begin
like a boxer, hopping from foot to foot; in `flap_wings` his elbows come after his shoulders, as wings do; `kung_fu` has two
punches in a low stance and ends with the fists together and a bow. The photo poses, and the oldest ones like `stretch`,
stop at every pose.

## Picking something up

He has no grippers. His hands are fixed, so what he holds he holds between his fingertips, pressed together by both
shoulders (`motion/grip.py`). Two everyday moves do that, asked for by name:

- `pick_up`: he squats, opens his arms, brings his hands together from both sides around what stands right in front of
  his toes, gets up with it and holds it out for six seconds. When somebody takes it he lowers his arms. When nobody
  does he puts it back on the floor, standing. If he finds nothing he reaches once more, a little further ahead.
- `take`: he holds his open hands out in front of his chest. What somebody holds between them he takes, keeps it for
  twelve seconds or until somebody takes it back, and puts it on the floor if nobody does.

It has to stand within 2 cm of his toes, in the middle, 9 to 13 cm high and 6 to 10 cm wide. Flat sides are best. So
often he had it, in 47 or 48 simulated worlds each:

| | wide, high, weight | from the floor | from a hand |
|---|---|---|---|
| a small carton | 7 cm, 12 cm, 80 g | 47 | 47 |
| a soft toy | 9 cm, 13 cm, 80 g | 47 | 47 |
| a roll of paper | 10 cm, 10 cm, 110 g | 46 | 46 |
| a can, nearly empty | 6.6 cm, 11.5 cm, 50 g | 44 | 35 |
| a can, a third full | 6.6 cm, 11.5 cm, 120 g | 44 | 34 |
| a paper cup | 7.2 cm, 9 cm, 12 g | 44 | 37 |
| a narrow can | 5.2 cm, 11 cm, 40 g | 3 | 3 |

He fell in 4 of these 662 tries, and in 5 he was wrong about whether he had it. Otherwise, when it goes wrong, he does
not get hold of it and says so. With nothing there he said so in 96 of 96 tries. Round things slip off the tips of his
claws, and what is narrower than 6 cm slips through between them.

**He feels whether he has it.** No sensor in his hands tells him anything, so he watches his joints. With nothing in the
way his arms are where they were told to be, a twentieth of a second late. With something between his hands both stay
behind. In his 60 recordings of 24 December, with nothing between his hands, both shoulders together were never more
than 1.4 degrees late for longer than 0.06 s. From 2 degrees on he takes it for a thing. Then he presses 2 degrees
further inward, and as long as his shoulders stay behind by that, it is still there. When they get on after all he
presses a little more, 4 degrees at most, and if that finds nothing, it is gone.

He tells what he feels the moment he feels it (`felt.hands`, docs/CORE.md): "I have it between my hands and am holding
it out." "My hands are empty now. Somebody must have taken it." So what his voice says about it is true.

**The squat had to be found.** As deep as his knees go, his thighs press on his shins, and his hands on his thighs,
which feels like something between them. With his knees at 144 degrees nothing of him touches anything else, and his
fingertips still come down to 6 cm above the floor. His arms hang 44 degrees ahead while his hands come in and go up
by 6 more while they close, or his thumbs would brush his thighs. Both ankles balance, because he reaches with his
weight near his toes.

`teddypi-lab check` tries both moves twice: with nothing there, where they have to pass the gate like every other move
(61 and 63 of 64), and with a thing there, where all of it has to go right: he gets it, holds it out, knows when
somebody has taken it, and leaves it standing if nobody does. That was so in 60 of 64 worlds with a can on the floor,
and in 62 of 64 with a carton held out to him.

**None of this has been on his body yet.** The simulated things are stiffer than a real cup, and nobody has measured how
much his fingertips grip.

## Poses

Each pose is held for about two seconds, long enough for a photo. The arms are free, and the torso moves sideways and
forward until the weight is where it should be: over the middle of both soles, or over the left one when the right heel
comes up (`pose_hip`, `pose_disco`, `model`). Then the weight shifts first and the heel follows, within a second and by
16 degrees, with the toes pressed on the floor: quicker and higher it threw him, and toes that only just touched let him
turn on the other foot. `pose_crane` stands on the left foot for almost two seconds, right knee up, and is the hardest
one: try it last on the real body. They hold in 61 to 63 of 64 random worlds.

## Lying down

`lie_down` is `get_up_back` played backwards: he squats, puts both hands down behind him, sits and lies back.
`lie_down_front` begins like Hiwonder's crawl: squat, lean onto both hands, slide them forward. In 63 and 64 of 64
random worlds he comes down gently. His centre of mass came down at 0.11 and 0.23 m/s when that was measured, with the
stand from before (0.4 at most). Hiwonder's `lie_down` lets him drop at 0.7 m/s. The gate knows this kind of move
(`"limits": {"objective": "lie_down"}`): it has to end lying and may not drop faster than 0.4 m/s. teddyd plays it
without the tilt guard and does not take it for a fall. The next move first gets him up, so `lie_down lie_down_front
stand` tries both get-ups without a fall.

`push_ups` is of the same kind: down over his hands as for `kneel`, legs back into a plank, the push-ups, and gently
onto his front. His hands stay where they are while the elbows go out to the sides (shoulder roll 20 to 62 degrees,
elbow -8 to -60), and his shoulders come down by 3 cm. Deeper works too, but then the elbows are at their limit; like
this elbow and shoulder reach 0.9 of it for moments. With three of them it holds in 63 of 64 worlds, with ten in 32 of 32.

"Do ten push-ups" is ten times down and up, once into the plank and once out of it: `"again": [5, 6]` in the file names the
keyframes that a count repeats. One takes 10 seconds and each further one 1.4, so ten take 23. More than ten he does
in two goes, with getting up in between. Any move that does not balance can have an `again` of its own.

The floor that all this needs, down and up again, in cm from where his weight stands at first (enough in 9 of 10 random
worlds). `tools/try_moves.py --watch` asks the desk camera for that much before it lets him:

| | ahead | behind | to each side | then he stands |
|---|---|---|---|---|
| `lie_down` | 18 | 35 | 30 | 1 cm further back (9 back to 4 ahead) |
| `lie_down_front` | 57 | 10 | 32 | 19 cm further ahead (11 to 29) |
| `push_ups` | 37 | 17 | 29 | 1 cm further ahead (5 back to 11 ahead) |
| `kneel` | 41 | 10 | 24 | 8 cm further ahead (1 back to 18 ahead) |
| `sit_down` | 22 | 33 | 29 | 1 cm further back (7 back to 6 ahead) |

## Kneeling and sitting

`kneel`: he bows until both hands are on the floor, lets his knees down, sits back and straightens up. There both hands
are free and nothing has to hold him, so this is where he can talk for long without warming his knees: he stays up with
the motors off, and every gesture of the arms works with the legs off (79 gestures in 16 random worlds each, no fall).
A shove of 6 N from the side or 10 N from the front does not throw him over.

`sit_down`: he sits back like on the way to lying and stops there, legs stretched out. Sitting he needs both hands on
the floor: of 14 gestures 12 tipped him over backwards. So on his seat he gestures with nothing.

teddyd sees from his joints and his balance sensor how he is (`motion/recovery.py` `posture`): upright on his knees his
soles look backward, sitting they look forward. On his knees he plays a gesture of the arms with the arm joints alone,
and `kneel` there just brings his arms down. For everything else he first gets up, with the get-up that fits (`"after"`
in its file names the way down; it is checked from where that left him in each world).

| Move | Seconds | Worlds |
|---|---|---|
| `kneel` | 4.6 | 64 of 64 |
| `get_up_kneeling` | 5.6 | 63 of 64 |
| `sit_down` | 5.5 | 63 of 64 |
| `get_up_sitting` | 7.3 | 63 of 63 |

In 128 other worlds he knelt in 124 and sat down in 125, and he came up again every time. How much floor it takes stands
above, under "Lying down". `kneel` minds his weight most: with 14 mm more of it in front he misses his knees in 24 of 64
worlds.

What it took, all of it from the simulator:

- On the way down he has to tip onto his hands for certain. With the knees bent all the way he sometimes stayed in a
  low squat, and the next step threw him on his back. With the knees at 132 degrees, his bottom a little higher, he
  always tips. Then his ankles have to bend while the hands are still down: without that step he fell forward as soon
  as his weight was 15 mm too far in front.
- Everything after that depends on the shape of his knees. With the simple shapes of the model they were 10 to 13 mm too
  thick in front, and he knelt on the wrong edge of them. On the outline of his real knees the same way down worked in 10
  of 64 worlds. Now his hands stay close together, he sits back over his feet before he comes up, and he comes up in one
  go of half a second, before he can tip forward again. Of 64 worlds he kneels in 64 with his weight where the model has
  it, in 62 with it 8 mm further back, in 57 with 16 mm, in 55 with it 8 mm further in front and in 31 with 16.
- Up on his knees he takes his hips back by another 10 degrees, slowly and once his arms are down, until his toes touch
  the floor behind him. Upright as he was before, on the knees alone, he tipped onto his face when both arms went out in
  front of him: in 48 worlds ten gestures threw him 52 times in 470 tries, and now not once in 480. With the hips back
  there at once, while the arms still come down, he fell on the way in 4 of 48 worlds instead of 2.
- On the way to his seat he has to stay leaned back on his hands until his knees are open. With the stand that sits
  further back he leaned only 15 degrees there, and with his weight 12 mm in front he tipped forward over his feet. The
  ankles bend 8 degrees less now, and 16 mm in front are fine (15 of 16).
- Straight up from his knees into a squat works in 96 of 100 at best, because with flat feet his arms are too short to
  reach the floor and he has to swing over the last bit. So he goes over his hands: legs back, then feet up to the
  hands with the knees bent backward, as in `get_up_front`.
- From his seat he lets himself down onto his back over both arms, spread wide: 3 g when he arrives, 9 g without.
- He cannot sit up from lying on his back: his arms are too short to push him over (0 of 32 worlds in 21 ways).

## Getting up

`recovery.py` looks at which side is down and picks the move. Both are made from Hiwonder's. In 1280 simulated falls on
carpets (64 random worlds with each of 20 seeds) he came back to his feet 1277 times: 1241 times with the first try or
because he had caught himself, 34 with the second, 2 with the third or fourth. From his side, where 3 of 100 falls end,
it takes two: the first only turns him over. The first step waits until every joint can be there, so he also gets up
when he fell with his arms in the air. Both moves end in `stand`.

What keeps him down are weak servos, and always at the push with both arms. From his back (the fifth keyframe) servos at
three quarters of their strength need 0.8 s for it, not 0.5. From his front Hiwonder's own move never failed on the real
Teddy, but in the simulator of 28 December it left him lying after 41 of 1017 falls, all four tries the same way: his
arms swept in (the fourth keyframe) without lifting the chest, and then his legs folded under him the wrong way. With
the elbows bent by 85 degrees and not 64, the arms 10 degrees further up and 0.4 s more for the sweep that happens after
1 of the same falls. With servos 13 % weaker than usual the first try works in 99 of 112 falls, before in 45.

Reaching his feet was not the end of it. On a carpet he leaned back while he straightened up and tipped over again, in
one of ten falls, every try the same way. So a get-up has `"balance": "both"`, and `"balance_from"` names the keyframe
with which his feet begin to carry him: from there on both ankles answer the balance sensor, forward and back, as on one
leg. Before it the keyframes run whole, because in steps of 50 ms his arms push weaker. That was with the stand for the
CAD's weight: the first try worked in 90 of 100 falls without the ankles and in 97 with them, and with ankles that are 3
degrees off in 75 and 96. In the stand he has now they matter less, 97 and 98 of 100, because he comes up in the middle
of his soles. More than 40 degrees from where he should lean the ankles do nothing: then he falls, and that is the
business of teddyd's reflex.

The last step goes straight to the stand. Hiwonder's came up with straight knees, bent them again within 0.4 s and then
put the hips right, and his soles rocked for it: by 2.2 degrees from his front and 1.9 from his back, on average over the
random carpets. Teddy found this out by himself on 23 December and also the cure (his branch `live-task/1223-t29-get-up`,
still with the stand from before). Now it is 1.5 and 1.2 degrees, his body sways less, and he gets up as often as before.

A joint that hangs somewhere (the right arm did, in the one get-up that failed on the real Teddy) is let go for a moment
and told again (`teddyd/motor.py`).

## Motors off

`stand` with the motors off needs friction in the gears to stay up: with 0.25 N·m he stays standing in 31 of 32 random
worlds, with 0.2 in 26, with 0.15 in 17, and about as often in Hiwonder's stand and in the one that somebody gave him by
hand (`stand_tall`). The low squat of `rest` needs less: with 0.15 N·m he stays up in 59 of 64 worlds as his own lab
believes them, and in 44 of 64 typical ones; it sits a little further ahead since 29 December, before it was the other way
round (47 and 58). His real gears rub with about 0.4, and from 0.25 on he stays up in all but one to three of the 64. The real Teddy
stood limp for hours in Hiwonder's stand, in which his hips are 7 mm further in front, and after each of the moves of 23
and 24 December. For a longer pause he should still go to `rest`; `stand` brings him back up from there.

## Looking around

`look_around(BodyClient())` takes a picture ahead, one with his head 60 degrees to the left and one 60 to the right (or as
far as his neck may go), and looks ahead again: one turn each, about 10 seconds. No foot moves, so it works as he stands,
kneels or sits; only when he lies he gets up first. The pictures become one, 195 degrees wide, with a scale in degrees on
top ("30 left" is what he faces after two counts of `turn_left`): his lens, his lean and how his head was turned are taken
out, so upright things are upright and the horizon is a line. How far the head really turned he knows from the pictures
themselves.

`look_around(BodyClient(), STOPS)` does it with his whole body, and so does the plain one while his neck may not turn
(the servo is switched off, or the neck has locked it): ready, ahead, 40 degrees to the left, 40 to the right with the
everyday turns, and back, 155 degrees in 32 to 34 seconds. He goes by his gyro and corrects until he is within 9
degrees; in the simulator he then stood within 4 degrees of where he had begun. Everything that watches over a turn does
here too.

Where his neck does not get all the way, all of him turns instead since 31 December: before a plain wall his camera sees
too little of a turn to confirm it. A stop, a fall or another wish for his head or his body ends either. When his cable
does not allow a side, or he can neither watch his neck nor stand (somebody carries him), he shows what he saw, looks
ahead again and says why it is not more. `tools/look_around.py` puts the picture to his others; with `--body --watch` it
asks the desk camera before every turn.

## Turning to somebody

`face(BodyClient(), look)` takes a picture and lets `look` say who is on it and where (the companion's eyes,
`companion/sight.py`, 2 to 3 s). He turns to whoever looks at him, or else to the nearest, and his eyes stay on them
meanwhile: he keeps looking there while that question is answered, his feet begin as soon as it is, and as far as they bring
him round his head goes back (docs/CAMERA_HEAD.md, since 1 January 2027). In a drawn room he stood before them 3.4 s after
he knew where they were, instead of 4.5, and had looked away from them for 0.4 s instead of 2.7. Nobody ahead: he looks 60
degrees to the left, then to the right, which with what his lens shows covers 195 degrees. His head does that alone, and
his feet turn him only once he knows where they are; while his neck may not go so far, all of him looks, and turns back
when nobody is there. **Behind him he looks, too**, since 31 December: one half turn, by the side that he has looked at
last, and from there his head to both sides. On his cables, which do not let him go round, he looks back over one shoulder
and then over the other. **While a model still reads one picture he goes on to the next side**, and breaks that off when
somebody was there after all (`find`). He waits for what it says only where he expects them, that is ahead and where he
has seen them last, after a half turn, which shows him nearly half of what he has not seen yet, and before his feet set
out for what is behind him. **Nor does he wait until his neck is sure that it is there**, which before bare walls takes
it up to three seconds after a wide turn: a tenth of a second after his head has come to rest a model looks at what he
sees (`soon` of `Turning.glance`). That counts only if his neck then says that it got there. "Look at me" said to his
voice is the same search with his head alone.

**Where he has seen somebody last he looks for them first**, since 1 January 2027. He remembers the spot on the floor for
five minutes, whichever part of him saw them: a look for somebody, their feet on his way to them, or his always open eyes
(`around.whom`, `noticed`). Sent elsewhere meanwhile, he still knows in which direction that is, and until then he had
looked all around for somebody who stood behind his back, up to 41 s. Now he looks ahead, and then his head turns to that
side first, or, where it does not reach, his feet turn him there in one go, while a model still reads the look ahead. In a
drawn room he faced somebody behind his back after 10 s, twice, where it had been 28 and 36, and "come here" from there took
16 s instead of 34. Are they no longer there, he looks all around from there. Somebody who sets him down elsewhere makes him
forget it.

Who knows already where in his picture somebody was gives `x` and saves the first look. In the simulator, with a person
drawn into the room and found in his own crooked picture, he ended within 5 degrees of them every time. Looking with all
of him that took 10 to 23 s for 25 to 90 degrees to the left, about 40 s for 60 and 90 to the right, because he looks to
the left first, and 46 s for nobody.

`turn_by(BodyClient(), 90)` turns by so many degrees. Both go by the gyro and correct like `look_around`; a stop, a fall
or another request ends them, also one that came while somebody was still looking at the picture. Within 9 degrees he is
there, after a quick turn within 12: the smallest quick one takes him 20 degrees round, and for less he turned to and
fro. He reckons with 15 degrees for every count of a quick turn. In the simulator (1920 turns of 45 to 180 degrees) he ends
5 degrees further on a smooth floor and 5 before that on carpets like his, and the length of the turn changes nothing about
it. Until 1 January he reckoned with 16.2, as in the check, which is done with three counts, so that half a turn ended 20
degrees short and he turned twice. What his floor adds he knows after the first one, and where he slips he goes by his last
turn.
`bearing(x)` says how far to the left something is in his picture: his lens sees 43 degrees to the left and 33 to
the right, 17 to 21 for each quarter of the picture.

## Coming, and going back

`come(BodyClient(), look)` is "come here": he finds somebody like `face` and then looks down at the floor between them
(`motion/way.py`), his head at -32 degrees. Over that picture he draws the edges of a strip as wide as he is, with marks
beside it every 10 cm, and a model says how far the strip is free, what lies there, and where somebody's feet stand.
He walks up to them, looks at the floor again on the way, and stops 8 cm before whatever is in his way, or walks round it
when no cables hold him (below). With their feet in the picture he knows how far away they are and keeps his head down until
he is there; without them he goes 0.8 of the way that he guesses and looks up for them again. He stops 70 cm in front of them.
When his cable allows fewer steps he makes those, and `why` says that it ends there; it also says when he lost them, or "a black
cable is right in front of me".
Without cables he comes from the other end of the room, too: he goes on as long as he gets nearer, and gives up after six
turns and walks in a row that brought him no nearer, because they walk ahead of him, for instance.

On a simulated Teddy in a drawn room, with a stand-in for the model that reads the marks correctly, he saw somebody 1.6 m
away and a cable at 45 cm: 11 seconds until he knew that, 30 cm in two walks, and he stood with his toes 12 cm before the
cable. How well a real model reads the marks `tools/way_eval.py` says, in drawn rooms with cables, boxes, edges and legs.
Whoever reads the floor now (docs/MIND.md, `floor`) was off by 2 cm at most in nine of ten, and overlooked one thing in 96
rooms, which reached 2 mm into the strip. The bar of a chair, a couch and a shelf, below which the floor goes on, it read up to
27 cm too far away until the question said that they are nearer than the mark beside them (`way.ABOVE`). Since then none of 36.

**Where it goes down**, at the edge of a table that somebody has set him on, or at the top of a stair, the strip ends, too, since
1 January, and `Free.drop` says so. Of 96 drawn edges (`--edge`) the model saw 87. The others were a table of the same wood
as the floor below it, and stairs with one even carpet, where only the walls beside them show the steps. He stops 20 cm before an
edge instead of 8 (`going.EDGE_CM`), because every walk takes him some cm further than his legs feel. And he looks for no way round
it: each further strip of floor that somebody reads for that is one more chance to miss the edge.

**What lies right before his toes** is not in his usual picture, which begins 18 cm away. So he used to stop before a cable,
and called once more he took his first 16 cm unseen, as always, and walked over it. Since 1 January he keeps where the strip
ended the last time (`floor.json` in the run directory). When that is where he is to walk now, he looks right before his toes
first (`way.ahead(near=True)`, -45 degrees: with his head lower his own chest is in the way, docs/CAMERA_HEAD.md), at a strip
from 8 to 40 cm. He does so too when somebody has set him down since, perhaps on a table, and when he has fallen and got up
again. That takes him 3 to 4 s, and only then. What lies nearer than 10 cm his own chest hides from him there, too: where he
knows of something so near, he takes a step back first and sees whether it is still there, or two where his steps back are short. An edge that he knows is there
until two looks say that it is not. Told a few steps, for which he does not look otherwise, he looks when he remembers that
something lies there, or an edge, and stays when it does still (`going.mind_the_way`; 4 s, with the step back 10). Behind him
and beside him he does not look: told to step back onto the cable that he has just walked across, or over an edge that he has
turned away from, he stays and says "a black cable is right behind me". Somebody
who insists may have him try (`over=True`, below), but not over an edge. Before, he had given up in front of a
cable, was told "show me your funny walks" and began with four steps over it. The whole simulated Teddy, called at the edge
of a table, stopped with his toes 19 cm before it, and called again he did not take a step. In this look a real model read 19
of 20 drawn tables right, 7 stairs of 7 and 27 cables and things of 27, once it had to say first what he stands on: before
that it took the table under him for "a round wooden platform" in his way (docs/MODEL_TEST.md).

**"Then just step over it"** (`come`, `go_to`, `go_back` and `act` with `over=True`, since 1 January). His feet come up 14 mm, so
he cannot step over anything, but he can walk across a thin cable, and about one time in seven it throws him (see A cable
on the floor). So he never does it by himself, only for somebody who has asked for it in words, and only for that one errand.
Whoever reads his picture is asked something else then (`way.OVER`): a cable that lies flat does not end the strip, the
answer says from where to where it crosses it and how thick it is, for which the marks beside the strip are the ruler
(`Free.over`), and how far the floor is free behind it. What is thicker than 7 mm (`way.THICK_MM`) ends it all the same, "a
thick black cable", and so does one that lies in a heap or hangs in the air. A real model found all of 38 drawn cables of 3 to
6 mm, to the centimetre, and took two of them for too thick. All 17 hoses of 10 to 18 mm stopped him, and so did 7 heaps and 17
cables in the air (docs/MODEL_TEST.md). He takes his usual steps across, also when he comes like a zombie, and his feet do not stop on it: his toes stand 8 cm
before it or 22 behind it (at 15 his heels came onto it when he turned round, and that threw him), and for that he comes up to
20 cm nearer to somebody than otherwise. Whether there is room for that he looks in time. Where there is none he stays before it,
as ever: "a black cable with a red box behind it is right in front of me". So he does where it runs along his way, more than 45
degrees askew. Nearer to it than a step he goes on, whatever his newest picture says: in the first rehearsal he changed his mind
there and stopped with his toes on it. What he has stepped over he remembers, as he remembers what has stopped him, and without
being told again he does not go back over it: then it is in his way. In 600 rooms with one or two cables
at random, in the tests' room and with numbers that were 2 cm off, he stopped with a toe on one once.

**He does not stop for the next look** since 31 December (`going.Floor`). A model takes some 4 s to read such a picture,
and what throws him is beginning and stopping. So he walks on as soon as he has the first picture: 15 cm, because nothing
in it is nearer to his toes than 18. The next ones he takes in passing, each time the calmest one of a whole step
(`Turning.passing`), seven steps before the floor ends that somebody has seen, and every 30 cm of somebody's feet and of
what lies in his way. Twice a second he tells his legs how far they may go and where the strip leads (`BodyClient.steer`),
so when nobody reads a picture in time, or nobody is there any more to tell them, they stop by themselves with both feet on
the floor. He also stops where he does not see the floor clearly, 8 cm beside the strip, when somebody's feet have moved
more than 20 degrees aside, after a fall, and when his legs get him nowhere for 5 s. Then he stands, turns and looks.

The whole simulated Teddy, with stand-ins for his camera and the models, was in front of somebody 3.5 m away after 66 s in
one walk with eight looks in passing, and on a carpet as hard for him as the real one after 74 s; when he stopped every five
steps it was 130 and 264 s. In dim light he still has to stop, because one picture is not enough then.

**He begins at once** since 31 December. Before, he did one thing after the other: his neck checked that his head was
straight, he took a picture, a model looked who was on it, he turned, bent his knees, looked down, took the next picture and
waited until it was nearly read. Now he takes his picture as soon as he stands still, and while somebody looks who is on it
his head goes down already. What is up to 20 degrees aside his steps do on the way, and the first of them bends his knees.
How he holds his eyes then his joints say, so the floor need not wait for that. When nobody was ahead he looks up again, to the
left and to the right. The whole simulated Teddy began to walk 3 s after "come here" instead of 10, and instead of 12 with
somebody 15 degrees beside him; 1.5 m away he was in front of them after 22 s, not 28 and 30.

**What stands between him and where he goes he walks round** since 31 December (`Floor._round`, `way.past`). Before, he
stopped there and said what it was. Some 40 cm before it he stands, turns his head to one side and looks at three strips of
floor that lead 30, 55 and 80 degrees past it, then at three more on the other side. A model reads the first three while he
turns his head to the others. He takes the one that leads him the least out of his way and is free all along, if there is one.
He turns there, walks until he is 30 cm past the thing, and goes on from there as if he had just begun. A thing that he sees
only when he stands right before it he first backs away from. When something is in his way again, he looks to the same side
first, and goes on there if he can. After three times along something that does not end he gives up: "a sofa is in my way, and I
don't get past it".
Beside such a thing he keeps as much room as the strips have that he chose from, 14 cm to each side and not 12. Turned back to
where he goes he may have it right at his toes, nearer than any look reaches (10 cm, `near`, below), so he first takes a step
back, two to four counts, and looks there before he goes on. He looks there, too, when he turns beside it a second time. And
what a look showed up to 23 cm before his toes is there still when the next one, which begins at 18, leaves it out. Until the
evening of 1 January he did none of that: with two cables on the floor he walked along one, turned, and walked over it.
Measured in the room of the tests, 1,200 times with one cable of 1.8 m or two at random, readings that are 1 to 2 cm and
degrees off and turns that carry him off a little: before he walked over one in 68 rooms and got there in 827, now in 13 and
921. What was tried and gained nothing: a wider strip beside the thing (16 cm), a step back before the second turn as well, and
one only as far as he remembers nothing behind him.
On his charging cable he goes round nothing, because it would catch on the thing, and "walk twenty steps" goes nowhere but
ahead.

In a drawn room, with everything he sees drawn as well and a stand-in for the model that knows where things are, the whole
simulated Teddy went past a bottle to a spot 1.6 m away in 57 s, a third of it for the bottle, round a box of 34 cm to
somebody 1.9 m away in 69 s, on a carpet as hard as the real one, and the same way back to his place, without a fall. The
real model reads those strips as well as the one ahead (31 December, `tools/way_eval.py --past`, 39 drawn rooms with boxes,
cables and edges in his way): half of 222 were off by less than 1 cm, nine of ten by less than 5, and it called none free
that was not. (Since 1 January Opus reads them, and called none free in 178 that was not. His own shoulder hides the near end of
these strips, which those drawn rooms did not show: with it in the picture he has to be told that it may be his, or he takes it for
the thing and finds no way at all. Now he found one in 10 rooms of 10, docs/MODEL_TEST.md.) At first he asked about the
narrowest ways past it on both sides, and then about the wider ones. In 21 of 24 rooms he needed both answers, one after the
other, and stood there for some 15 s. Now each side is a question of its own, both are asked at the same time, and after 8 s
he knows. Where his picture cuts off a line of the strip, the marks and their numbers stand inside: without them the model
took the lowest mark that it saw for the first one, and half of the strips 30 degrees to his right came out 10 cm too short.

The strips are 24 cm wide since then, not 20: his arms are 19 cm apart, and walking he sways by 2 to 3 cm to each side. With 20
his arm would have brushed a bottle that he had seen beside the strip.

**Told how many steps to take, he looks where he goes, too** (`going.Told`, `BodyClient.act`). "Walk twenty steps" is 1.2 m,
and until then he saw nothing of it. Now his head goes down first, which takes a second, and the first picture is taken while
he sways before the first step. He is about 20 cm on by the time somebody has read it, so what lies nearer than that when he
begins he does not see, and for up to five steps he does not look at all, because they are over by then. What he sees in his
way ends the walk 8 cm before it, "I stopped in front of a black cable", and after what he saw from afar he looks once more
when he is nearer. Nothing else stops him: he was told how many steps, so he takes them also where it is too dark to see or no
model answers, and looks again with every step. The whole simulated Teddy, with stand-ins for his camera and the model, stopped
5 to 11 cm before cables that lay 55 to 110 cm ahead of his toes, and 7 and 10 cm on a carpet as hard as the real one. His fast
walk is too quick for that, and behind him and beside him he sees nothing. Until 2027-01-01 two looks in a row that showed
nothing left him blind for the rest of the way. In 2 of 32 such walks he looked twice at the same picture, which was older than
the news that his head had got down, and walked past the bottle that stood before him.

**What turns him round at his feet ends such a walk as well** (`Told._is_turned`, since 2027-01-01, 11 pm). In the dusk he does
not see the floor while he walks. Sent off for nine steps with a cable slanting right before his toes, the simulated Teddy slid
along it, was turned by 120 degrees while he steered against it, and marched on for twelve seconds. Of 384 such walks across a
stiff cable 20 to 45 degrees askew 57 ended more than 30 degrees off his way, and 44 in a fall. Now he stops when he is 30
degrees off and has come no nearer to his way for two seconds, and says "Something at my feet turned me round." That ends 56 of
these 57 walks and none that would have gone well; after one second it would end 2 for nothing, from 25 degrees on 16. Turned by
a push he comes back to his way by himself, 14 degrees a second, and walks on.

**"A bit to the left" and "ten more steps" do not stop him** (`BodyClient.steer(turn=20)`, `steer(count=10)`). In the
simulator he has done four fifths of 20 degrees after 1.8 s, of 45 after 3.3 and of 90 after 6.6, and falls no more often
than straight ahead. His eyes follow: what he has seen in the old direction stops him no longer, and he looks into the new
one as soon as it is no more than 20 degrees beside him. Until then he walks without having seen the floor there, some
25 cm when he is sent 90 degrees aside. The whole simulated Teddy, sent aside by 45, 20 and -90 degrees and on by 15 steps,
went past the box that had been in his way and stopped 8 to 10 cm before the cable that now was. Backwards a curve takes him
twice as long.

Up to five steps he begins without a look. Sent on by more than five in the middle of them he looks from then on, without a
stop: his head goes down while he walks, 1.5 to 2 seconds later he has his first picture, and he is 25 cm on by the time
somebody has read it. The whole simulated Teddy, with eyes that follow his neck through a drawn room, stopped 10 cm before a
cable that was 76 cm ahead of his toes when he was sent on, and 3 to 4 cm before one at 37 cm. With his head turned to
somebody beside him, without his camera or with fast steps he goes on without a look, and the answer says so (`looks`).

**A turn on the spot goes on for as long as somebody says**, too: `steer(count=3)` in the middle of it is 45 degrees more from
where he faces by then, `count=0` is enough. Sent on like that seven times a second, `quick_left` gets him 24 degrees a second
round, and of 128 simulated Teddys 2 fell in 4 seconds, 4 in 8. When he is told that it is enough he ends the twist he is in
and brings his feet together, which turns him another 12 degrees on average, 41 at most in 384 tries (until 31 December he
still twisted as far as he had meant to, up to 59), and stands 1.5 s later. With 60 or 90 degrees at a time his steps get
bigger, and more of them fall. `turn_left` makes 9 degrees a second and ends within 3. It can also turn round on the way, a
quick turn can't: his feet cross over for one side.

How well he sees the floor in passing depends on his balance: what lies 80 cm before his toes he puts 2 cm off, 5 in one of
ten pictures, in his longest strides 3 and 9, in the fast walk 3 and 11, and at 50 cm less than half as much. In the fast
walk even the calmest picture of a step is blurred by some 10 pixels, too much for a thin cable. And with that walk he would
be at the end of what he sees before the next picture has been read, and have to wait there. So in a hurry he takes his usual
steps on the way, too, and gets there sooner.

**Walking ahead he gets further than his legs feel**: 6 cm on his real carpet, after one count as after three. Of the 8 cm
that he means to keep before a shoe that left 2. He learns it from the carpet that he sees, and side steps and steps back,
too (docs/CORE.md, "Where he stands"), and counts his steps by it (`going.further`).

`go_back(BodyClient())` is "go back to your place": to where his cables were laid out or somebody set him down, looking
the way he did there. **The way he has just come he goes backwards** (`going.Backwards`, since 31 December) and in one go,
up to 1.6 m: as far as his legs say that it is by then, steered twice a second, and in a curve that ends on his place with
his face ahead. When he comes from further aside than 30 cm he goes straight and turns there. Before, he turned round twice,
which took longer than the way itself, and each half turn carried him off by a hand's breadth that he made good with side
steps. In a drawn room, in seconds (the last column on a carpet as hard as the real one):

| from | before | now | hard carpet |
|---|---|---|---|
| 65 cm straight ahead of his place | 49 | 18 | 20 |
| 1.0 m ahead and 50 cm to the left | 58 | 34 | 36 |
| 1.5 m ahead and 30 cm to the right | 58 | 42 | 45 |
| 40 cm ahead and 80 to the right | 35 | 27 | 32 |

He stands within 7 cm of his place then, as at any spot he goes to. What is further away than 60 cm, and he has not just come
straight from there (`going._came_straight`), he cannot know to be free: then he turns to his place and walks there as to
any other spot, with a look at the floor, and turns round there. The last bit he walks back or ahead, then sideways, and
turns last, because walking turns him a little, too; only when he faces more than 25 degrees another way he turns first.
teddyd says where he is (`ahead_cm` and `left_cm` in `tether`): it counts his steps and turns, and when he stands still he
looks at the carpet and puts that right (docs/CORE.md, "Where he stands"). Where he recognizes nothing it goes by his steps
alone: 1 to 7 cm off in three rehearsals, after coming to somebody.

`BodyClient().come()` and the tool `go` (docs/MOTION_LAYER.md) ask the desk camera only where he cannot see the floor
himself, because his neck is locked or his camera is out, say, and before a turn only what it saw a while ago: that he
does not turn into his cables. `go_back` asks `may_go(move)` before every walk, if it is given one.

**With fewer moves** since 29 December. In 1,200 ways reckoned with the errors that his steps and turns have in the
simulator, he was back at his place after 19 to 21 seconds instead of 25, and at a spot 20 to 45 cm away after 18 to 20
instead of 22 to 24. To such a spot (`go_to`) he turns only where he would miss it by more than 7 cm, and what is
within 20 cm beside him or behind him he reaches with side steps or backwards. **"Come here, quick!"** (`quick=True`) is
quick turns, and `walk_fast` only for a bit of the way ahead for which he need not look at the floor. When that throws him he
takes his usual steps.

### Following somebody

"Follow me", "come with me" (`abilities/following.py`, `motion/following.py`, `BodyClient.follow`). He comes up to them as he
does when he is called, looks up at them, and when they go on he comes after them, until somebody says stop or they have
stood still with him for a minute.

- **Whether they have gone on** his pictures say: five times a second he compares them with the one in which they stood with
  him. People move while they stand, so only when a tenth of it has been something else for a second and a half a model looks.
  Such a look only guesses how far away somebody is, but one time like the other. What it guessed when he had just come to
  them is 70 cm, and who seems 1.5 times as far away has gone on. By the same share he corrects its guesses on the way.
- **For that question he looks straight ahead**, not up at them. Drawn people half a metre to three metres away
  (`tools/way_eval.py --people`) the model saw every time from there, to the degree where they are, and thought them 0.8 to 1.4
  times as far away as their toes are, whether they stood or sat. With his head up it sees no feet, and took somebody who sat
  70 cm before him to be 1.5 m away. He would have believed whoever got up from that chair to be with him still when they were
  two and a half metres away.
- **Where they went.** While his head goes down a model looks once more where they are by now. He goes after whoever is nearest,
  because who walks ahead of him shows him their back. When they are no longer in his picture he turns his head at once to the
  side where something moved last, and only then looks ahead, to the other side and behind him.
- **What ends it.** A stop, a minute with him, nobody to be found, something that he finds no way past, a warm joint, and
  another errand, like "go back". A wave or a dance that somebody wants of him while he waits he does, and then he follows
  them on. Asked once more he looks for them at once.
- **How quickly.** The whole simulated Teddy followed somebody who went on to the next spot at half a metre a second, six
  times, three of them on a carpet as hard as his: 2.5 to 3.1 metres in three walks and about two minutes, without a fall. He
  walks 7 seconds after they have gone on. Where they went round a corner he turns after 4 to 10 seconds and walks after 12
  to 17. A metre takes him 20 seconds, so whoever leads him has to wait for him. A look who is there took 2 seconds in this
  trial, and one at the floor 3.

Nobody has led the real one yet.

## The neck

The two head servos take a position and report nothing, and the pan servo is known to stick and run to one side.
`Neck` therefore moves a few degrees, looks for the same landmarks in the camera picture, works out how far the view
really turned, and only then takes the next step. When the picture does not move as commanded it stops, and it never
pushes on in the same direction. Rules and limits: docs/CAMERA_HEAD.md and the top of `motion/neck.py`.

## Hiwonder's original moves

116 action groups (`.d6a`, SQLite) in [Hiwonder/TonyPi](https://github.com/Hiwonder/TonyPi) under `ActionGroups/`. The
repository has carried an MIT license since 14 December 2026 (commit fc74c69); before that it had none, which is why
older notes here say so. They ship in `data/original`, frames unchanged (docs/FACTORY_MOTIONS.md has the rest).

`tools/check_originals.py` plays each one in 24 random worlds, from Hiwonder's stand (the get-ups from the floor):

- 73 of the 116 end on his feet in 22 to 24 worlds, on carpets, among them the recorded walks and turns, but not `go`
  and not the fast steps ahead. `tools/try_moves.py --original` takes these. Another 27 do in 18 to 21.
- The others are two kicks (`left_kick`, `right_kick`), everything for stairs and hurdles (`climb_stairs`, `down_floor`,
  `hurdles`), some of the long sequences (`17`, `19`, `20`, `24`, `sit_ups`), `go`, `catch_ball_turn_right_up`, and
  `lie_down`, which is supposed to end lying. They have no balance sensor to answer.
- From random falls on a board `stand_up_front` got him up in 64 of 64, `stand_up_back` in 48; on carpets 22 and 14 of
  24. The real Teddy got up with the second one 16 times of 17.
- `stand_up_front` bends the knees backwards (-73 degrees). That is right for this robot.
- On a carpet `go_forward` walks about 30 mm/s, the fast one 70, `back` 10. `turn_left` turns 11 degrees per 1.2 s play,
  `turn_right` 10.

## What the real body has shown

**23 December 2026, on his carpet**, watched by the desk camera: `stand`, `wave_right`, `wave_left`, `hands_on_hips`,
`shrug` and `sway`, one after the other. All done, no fall, and he stayed standing with the motors off after each.

| | leaned at most (degrees) | the simulator said, on a board |
|---|---|---|
| `stand` | 7.1 | 2.4 |
| `wave_right`, `wave_left` | 4.2, 4.5 | 3.5, 2.8 |
| `hands_on_hips`, `shrug` | 4.2, 4.5 | 4.1, 4.3 |
| `sway` | 4.9 | 4.3 |

At the end he leaned 3 degrees forward, 1 by his joints. That is where the simulated carpet comes from, and it was the
first sign of the weight in front.

**The same day at noon**, asked by voice, with the stand and the walk that were made for the CAD's weight: five of six
turns ended on his face after one to three steps, and once he toppled forward when he had got up from his seat. Every
time he came back to his feet by himself. The moves have changed since then ("Where his weight is").

**24 December, 2:54 to 4:10 pm**, with the stand and the moves for his real weight: rocking on his ankles, waves, six side
steps, forty gestures, nine poses and a dance, one after the other. No fall.

**The same day, 4:14 to 4:20 pm**, asked for by somebody beside him: four turns without a fall (52 degrees in 3.6 s, 16
in 2.3, 64 in 9.9, 33 in 11.2; he leaned 16 to 19 degrees), `one_leg_left` and `one_leg_right`, which fell after 5 and 7
seconds, and `walk_forward`, which fell twice within its first steps. Of seven get-ups six worked at once; one tipped
forward at the end, and the next brought him up. For none of this had the simulator foreseen a fall. It was wrong about
his servos and about the carpet; what was wrong stands above, and everything here has been made and checked anew for it
on 25 and 28 December.

**28 December, 7:07 to 7:21 pm**, the first of these new versions on his body: seven poses, the seven moves in which both
ankles balance, and 15 of the flowing gestures, from `wave_right` to `high_five`. 29 of 29 worked, no fall. He leaned as far
as the simulator had said, give or take 3 degrees, only deep to the front he went 15 % further: `pose_dab` 22 degrees for
18, `thank_you` 24 for 21, and `bow` 39.8 for 34, where 40 counts as a fall. The bow has been flatter since. With both ankles
balancing he rocks no more than without on the 24th. The desk camera liked `wave_right` best. `clap` it did not recognize:
his real hands stay apart where the simulated ones meet, also in `thank_you`, `peekaboo` and `pose_heart`. Then all 16 servos
stopped answering at once, a few seconds after `high_five` was over.

**29 December, 2:41 am**, asked for by somebody beside him: `turn_left` with its new numbers, three times four counts. The
first was cut short by the next request after 27 degrees, the others took him 63 and 59 of 60, 10 to 11 s each. He leaned 10
degrees at most and stayed within 4 cm.

**The same day, 1:56 to 2:11 pm**, for whoever was with him: five counts of `walk_forward` in one go (29 cm by the carpet, 9
degrees to the right), five push-ups and up again with the first try, five seconds on each leg, `dance`, `kick_right`, one
count of `turn_right` with the new numbers (13 of 14 degrees) and `pick_up` twice. No fall.

**The same day, 2:51 to 2:57 pm, the quick turns**, six of them, alone. No fall. His gyro and the carpet agreed within 3
degrees:

| | turned (degrees) | his twin had said | seconds | leaned at most |
|---|---|---|---|---|
| `quick_right`, `quick_left`, one count | -14, 21 | -21, 17 | 2.3 | 5 |
| three counts | -50, 46 | -46, 45 | 4.5, 3.4 | 8 |
| `BodyClient.turn(-90)`, `turn(90)` | -84, 92 | -75, 92 | 5.6, 4.5 | 8 |

Only where he goes meanwhile his legs do not know: both feet slide in a twist. The two quarter turns took him 14 cm to his
right, and his reckoning was off by 13 cm until he recognized the carpet (in the simulator by 2).

**The same day, 4:58 to 5:38 pm, walking**, alone, on his charger, no fall. `go_to` for the first time: a spot 27 cm ahead,
he stood 28 cm ahead and 1 to the side after 16 seconds, and looked at the floor while he walked. Then a new walk against his
usual one, as he practises it (docs/MOTION_LAB.md, "Better steps"), eight walks of three counts in turn. The new one won, 43
cm in ten seconds instead of 31, and is his usual walk since. Then `walk_fast`, one count and two.

| | seconds | by his legs (cm) | by the carpet (cm) | leaned at most |
|---|---|---|---|---|
| usual walk, three counts, four times | 5.5 | 15 to 18 | 21.5 to 22 | 7 to 9 |
| new walk, three counts, four times | 5.8 | 24 to 26 | 30, 38 | 10 to 14 |
| `walk_fast`, one count, two | 3.4, 4.4 | 7, 21 | 11, not seen | 9 |
| `walk_backward`, five counts | 7.6 | 15 | 21 | 8 |

- **Each walk ahead took him 6 cm further than his legs felt**, whether it was one count or three; on the way back both
  agreed. The simulated Teddy gets as far as his legs feel. Since that evening he learns it from the carpet that he sees.
- **Steps to the side did not work**: ten times one count of `step_right`, on the way back to his place, took him 1 cm to
  the right each, not 5, and 2 cm ahead, and turned him 10 degrees to the right. He tips over to the foot that is just coming
  after, so it lands again nearly where it stood. That evening he got other numbers for them ("Walking").
- Two minutes of walking warm his knees from 41 to 62 °C. Five to six minutes later they are cool again.

**How far he turned without meaning to**, by his gyro, in the recordings of that day: 34 gestures of the arms alone left
him within 0.13 degrees of where he had faced, `crouch`, `squat`, `twist`, `bow`, `dance` and most poses within 1.4,
`pose_teapot` 3 and `pose_disco` 7.5 to the left. In his turns he only got on while both feet were down, a fifth to two
fifths of what his feet were told, and lost up to half of it again while one was up ("Walking" says why).

**When he falls**, `tools/why_he_fell.py` says why, or at least what would explain it. Every real move and every fall is
kept as he felt it, 100 times a second (`~/.local/share/teddypi/recordings/`, docs/CORE.md). The tool prints the course of
the last fall, or of the last time he did the move you name, and then lets simulated Teddys play exactly what his servos
were told, from the pose and the lean he had, until it knows in which world it ends like that: where his weight is, which
ankle is off, how the floor slopes. Tried on simulated falls whose cause it was not told: his weight 19 mm in front, found
18; 16 behind, found 17. One short fall alone gives a rough answer, several of them a good one. A turn says most about how
soft his carpet is, and hardly anything about how much it grips.

Everything else on this page still has to be tried on him. **A simulated Teddy goes first**: `tools/rehearse.sh
"try_moves.py --careful turn_left:2" measure_body.py` starts the whole body program and the Motion Lab in a folder of
their own, in the typical world (or another one: `WORLD="friction=1.2 soft=0.8"`), and calls each tool as it will be
called on him. On 25 December his 90 upright moves went through it one after the other without a fall, and Hiwonder's 77
with one (`put_down_object`), and on the 28th everything below up to `measure_body.py` in that order, 74 steps, no fall.
`look_around.py` and `neck_range.py` need a real camera. Then he himself, in this order, the gentlest first:

1. `tools/try_moves.py --watch --careful` plays one move after the other, ends with his first fall and says at once what
   explains it. First what he did on 24 December as well, a few poses and punches, and then the seven in which both ankles
   balance since 25 December, gently since the 28th: `crouch`, `sway`, `squat`, `twist`, `stretch`, `pose_fly`, `dance`.
   If he does not rock more than on the 24th, the other gestures that move his legs get it too. After them the ones that
   flow, which are all new for his body: `wave_right`, `clap`, `shrug`, `point_right`, `thank_you`, `bow` first.
2. `step_in_place`, `step_left` and `step_right`, then `turn_left` and `turn_right`, one or two at a time, and then
   `walk_forward` and `walk_backward`, one count, two, four. Once those work, `walk_fast` and `brace`. The desk camera
   says how many cm are free each way, and the tool lets him go only so far. Since the afternoon of 24 December its
   picture ends above his feet, and it stays as it is: then with `--by-feel` as well, which lets him go 30 cm from where
   he began by what his own legs tell, as long as the camera sees him standing there alone. Before steps ahead he looks
   at the floor himself, if his camera and his neck let him, and goes only where it is free. After each move the tool
   tells where he sees himself on the carpet. Does that agree with his legs, and with the desk camera's numbers where it
   has any?
3. What he has not done yet of the gestures and poses: the 22 `talk_*`, `reach_down_left`, `reach_down_right`, `rest`,
   `pose_bolt`, `pose_dab`, `pose_heart`, and all that flows. The four dances with a tune play it aloud, so not at night.
   `pick_up` and `take` first with nothing there: he has to say that he felt nothing. Then a small carton, with somebody
   beside him.
4. On one foot: `one_leg_left`, `one_leg_right`, the crane, `pose_hip`, `pose_disco`, `model`, and the kicks last.
5. `lie_down`, `stand`, `lie_down_front`, `stand`, and a few seconds of rest each time he lies: both get-ups without a
   fall, and his accelerometer measures its zero point. After that `kneel`, `wave`, `stand`, `sit_down`, `stand`, and
   `push_ups`. While the desk camera does not see his feet, `--by-feel --free 50` says that the floor is free for 50 cm
   around where he begins. On 24 December he went down seven times where he stands now, four times on his back, twice on
   his face and once on his right side, and got up again every time. In front of him his own look counts, if he can
   look.
6. `tools/measure_body.py`, one minute: does he stay up with the motors off, standing and resting? How stiff do the
   servos hold? (`knee_bends`: joint error against load at three depths.)
7. `tools/look_around.py --watch` and `tools/neck_range.py`, and the original moves that end on his feet in simulation.

These tools keep the whole course of every move (`tools/tape.py`: joints told and measured, balance, what the
simulator beside him expected) in `~/.local/share/teddypi/trials/<time>/`, so the simulator can be compared with him
afterwards. In its `moves.jsonl`, steps and turns also have how far they took him: as his legs tell
(`went_cm`), as he sees it on the carpet (`placed`), and as the desk camera sees it (`before`, `after`).
