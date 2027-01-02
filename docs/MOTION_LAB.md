# Motion Lab: Teddy designs his own moves, simulation first

Owner's direction (2026-12-10): the LLM may create its own movements in joint space and save them, and may run
temporary moves, **but every move runs in MuJoCo first and reaches the body only after the simulation passes**.
The lab also calibrates every servo against the simulator and gives the owner a dashboard (3D sim stream, chat by
text/image/voice, move runner, learning, calibration, console).

Code: `src/teddypi/lab/`. CLI: `teddypi-lab`. Services: `teddypi-lab.service` (the simulator for everybody, port 8770 and
`/run/teddypi/lab.sock`) and `teddypi-dream.service` (docs/CORE.md, "Imagination"). Data: `~/.local/share/teddypi/lab/`
(`calibration.json`, `moves/`, `reports/`, `trials.jsonl`, `poses.json`, `worlds.json`, `dreams.json`, `token`, `own_key`).

## Quick start

```sh
uv sync --extra lab --extra simulation          # mujoco, starlette/uvicorn, Claude
uv run teddypi-sim install                       # pinned PAB47/TonyPi MuJoCo model (once)
uv run teddypi-lab serve                         # http://127.0.0.1:8770 (simulator only if teddyd is absent)
sudo systemctl enable --now teddypi-lab          # on the Pi, for the home network
uv run teddypi-lab link                          # there: the address of the live page with its key, and a code to scan
```

**Teddy live** (`/live`, made for a phone as much as for a computer) is for looking in on him: what he imagines and what he
does, side by side on two mats; what he sees; the desk camera, on a button, because its maker allows only so much a day;
and every move by name. A tap shows the move in the simulator, "Do it for real" asks the body for it. The mat "for real" is
where his cables were laid out, and he stands, walks and turns there as he reckons it himself; "Back to his place" makes him
walk back to it. A tap on the floor, and he walks there, inside the ring that his cables let him reach. "Watch again" has his
last twelve moves and falls: a tap, and both of them do it once more, the real one as he felt it, the simulated one as he
had imagined it, with what he said when he fell. It needs no camera. "Look around" makes him turn left, right and back,
and shows the room as one wide picture. "Steer him" is for a thumb (`lead.py`, `web/lead.js`): what he sees, as large as the
screen allows, with the strip of floor before him drawn in, and a stick. He goes where it points, quickly when it is pushed all
the way, in a curve when it is pushed a little aside, and stops when it is let go. The page says ten times a second where the
stick is, and each time he is asked for the next two or three steps only: when the phone, its network or the lab is gone he
stands within two seconds. A pull on the picture turns his head, Stop works for a second finger, and on a computer the arrow
keys lead him. "Pictures and clips" (`/desk/`, docs/HOME.md) has that one too, and what the desk
camera saw of his moves. **The dashboard**
(`/`) is the workshop: chat, editor, learning, calibration, console. Both need the key: the link carries it once, then the
browser remembers it. "On your phone" shows the code to scan. Its key opens everything but a copy of him, which takes the one
that `teddypi-lab link` prints (`token` and `own_key` in `~/.local/share/teddypi/lab/`).

On a Mac without the robot: `uv run teddypi-lab --no-robot serve`.

**The chat** (`agent.py`) is Teddy, like his voice: beside the lab's tools it has those that all his minds have
(`mcp_server.py`), so whoever asks him there for another stand, a limit, something new or what he remembers gets it there: his
settings change at once, `build` begins in his workshop, and what comes of it appears in the chat (docs/SELF.md). It reads his
code, and the web. What is typed counts as said to him (event `heard`, his memory), so a typed yes is the answer to a question of
his. Asking him for a move there switches "Body armed" on by itself. Once somebody has switched it off by hand he keeps still
until somebody switches it on again.

It (Opus 5.6, or Fable 5.2 from the menu) runs on the owner's Claude plan, through the Claude Code
that comes with the Agent SDK, once that is signed in: on the page `/accounts`, with `teddy login claude`, or with a token from
`claude setup-token` on any computer in the Pi's `.env` (`CLAUDE_CODE_OAUTH_TOKEN=...`; restart `teddypi-lab`). Of its own tools
Claude Code gets only those that read (his repository without the keys, the web); all others run in the lab's process. Without
the sign-in, or when the plan's limit is reached before a message got anywhere, `ANTHROPIC_API_KEY` is used, as long as its free
credit lasts (`teddy credit anthropic 100`).

## How it fits together

```
 dashboard (browser) ─┐                    ┌─ Calibration: servo counts <-> simulator degrees (per joint)
 Claude chat agent ───┼─> Lab (service.py) ┼─ World (MuJoCo): many moves in many worlds at once; the gate judges them
 lab.sock: MCP lab_*, │                    ├─ Belief, Twin: what he has learned from real moves about weight, floor, servos
 BodyClient (brains) ─┤                    ├─ LiveSim: the picture of the dashboard, with the real robot beside it
 teddypi-lab CLI ──────┘                    ├─ Library: his moves, the basic ones of data/moves (read-only), reports, trials
                                           └─ RobotLink -> teddyd socket (play, joints, torque, state, stop)
```

Every path to the body is the same: **compile → simulate from the measured pose → gate → preflight → teddyd**.

1. **Compile** (`moves.py`): the move is JSON in simulator degrees per named joint. Out-of-range angles and steps
   faster than the servo are errors, never clamped. Every frame drives all 16 joints (teddyd turns torque off when
   idle; a half-commanded body would not match the simulation).
2. **Simulate** (`sim.py`): from the pose the body holds right now (or a named pose; the default without a body is the
   stand, where every move begins), servo-like linear moves per frame, then a 1 s settle. Records tilt, support margin,
   ground and self contacts, torque saturation, joint speed, final tracking, travel and a 30 Hz trajectory. With `balance`
   the ankle answers his simulated balance sensor 20 times a second, as on the robot. A move that
   passes is played again in 12 likely worlds (`worlds.py`) and has to pass in 9 of them, unless it is known to hold up
   from his stand (`Library.holds`). When he lies, sits or kneels and
   the move is to run on his feet, he gets up first, as for his everyday moves; one with `allow_ground_contact` begins
   where he is. He waits for the simulator as he is, motors on and ready to begin (teddyd's `stay`). What he is doing he
   leaves for it, and it is tried from the stand while he gets there.
3. **Gate** (`gate.py`): blocking checks: compiles, finite physics, peak tilt ≤ `limits.max_tilt_deg` (default
   20), his fall reflex lets him (it goes by where his lean is heading: bowing by 35° in 0.36 s is a fall to it, in three
   times that it is a bow), ends upright (≤ 12°), only feet touch the floor (unless `allow_ground_contact`), no
   self-collision, torque saturation ≤ 0.25 s, final pose within 8°, no jumping, stays in place unless `limits.locomotion`.
   Warnings: support margin < 5 mm, simulated lag > 25°.
4. **Preflight** (right before the body): stop latch off (the lab never clears it), teddyd idle, battery ≥ 10.9 V,
   hottest servo < 70 °C, upright, tether off for locomotion, every joint within 25 counts of the simulated start
   pose, same calibration digest and frame digest as the simulation. The robot lock
   (`/run/lock/teddypi-robot.lock`) is held for the run.
5. **teddyd**: frames go out as one `play` job (motion space = raw − trim) with `guard_tilt_deg` = move limit + 10
   (≤ 45), trace on. teddyd's stop, thermal stops, soft limits and fall reflex still apply; frames teddyd would
   clamp are refused before sending. When the reflex lets go of his joints he gets up, or straightens up when he has kept
   his feet. Afterwards the lab records sim-to-real gaps (tilt, end-pose error per joint).

## Move format

```json
{"name": "left_arm_wave", "description": "raise the left arm and wave twice",
 "keyframes": [
   {"ms": 1200, "pose": {"left_shoulder_pitch": -150, "left_shoulder_roll": 20}, "ease": "smooth"},
   {"ms": 400, "pose": {"left_elbow": 40}}, {"ms": 400, "pose": {"left_elbow": -10}},
   {"ms": 400, "pose": {"left_elbow": 40}}, {"ms": 400, "pose": {"left_elbow": -10}, "hold_ms": 300}],
 "return_to_start": true, "limits": {"max_tilt_deg": 20}, "tags": ["gesture"]}
```

Joints: `{left,right}_{ankle_roll, ankle_pitch, knee, hip_pitch, hip_roll, elbow, shoulder_roll, shoulder_pitch}`
(or servo ids / simulator names). 0° = the model's home pose (legs straight, arms hanging). Directions, verified by
forward kinematics on the model (`joints.MEANING`): shoulder_pitch negative = arm forward/up (−90 forward, about
−160 up); shoulder_roll out = left +, right −; hip_pitch negative = thigh forward; knee positive = bend; feet stay flat
while hip_pitch + knee + ankle_pitch = 0; ankle_roll = −hip_roll keeps the sole flat. Mirror rule: pitch joints and
knees keep the angle, roll joints and elbows negate it (`symmetric: true`, `mirror_move`).

Options: `relative` (angles add to the start pose), `ease` linear|smooth (cosine, 60 ms steps), `hold_ms`,
`return_to_start` + `return_ms`, `flow` (below), `balance`: "left", "right" or "both" (the legs that carry him; their ankles balance
while the move runs: `motion/balance.py`, docs/MOVES.md; on a carpet he needs it whenever a foot leaves the floor),
`balance_from` (for a get-up: the keyframe, counted from 0, with which his feet begin to carry him),
`again`: [first, last], the keyframes that a count of more than one repeats, for push-ups and the like (without it all of the
move is done so many times; the check goes through it with three),
`limits.max_tilt_deg` (5–45), `limits.allow_ground_contact`, `limits.locomotion`, `limits.objective`: "recover" for a
get-up (starts on the floor, has to end standing; with `after`: "kneel" it starts where that move ends), "lie_down" for
the way down (has to end lying, 70–110°, and may not drop faster than 0.4 m/s), "posture" for the way to his knees or
his seat (has to end upright and still, resting on more than his feet, and may not drop either).

**One of his moves, a bit differently** ("slower", "bigger", "with the other hand", "five times") needs nobody who writes
keyframes: op `vary` {`name`, `tempo`, `size`, `swings`, `other_hand`, `usually`} (`vary.py`) works on the move as it is,
sends it through the same simulator and gate, and saves it as `wave_2`, `wave_3` ... Its `like` says what it was made from, so
"and slower still" begins there again and not with a copy of a copy. `by_heart.py` then puts it through the check of an
everyday move (`teddypi-lab check --write --idle`, a process that gets only idle time), and from then on teddyd plays it by
itself (docs/MOVES.md, "His usual wave, and another one"). Of a walk, `vary` changes how long the steps are: `tempo` and
`size` both do, the check comes before the answer, and the new walk is a file in his own moves folder (docs/MOVES.md,
"Bigger steps"). `by_heart.py` has done that check for the likely wishes when nobody was waiting for it; `strides/` in the
lab's folder keeps what came of each.

A move of his own gets another name by op `rename` {`name`, `new`}: what was made out of it, and his usual one for something,
go along with it. A name with "wave", "dance" or "pose" in it is a tag, too (`motion/usual.py` `kinds`).

**`flow: true`** is for whatever should look alive, the gestures above all. Without it every keyframe is a full stop, and
all joints begin and end together. With it every joint has a way of its own through the keyframes that name it
(`motion/flow.py`: it never goes beyond a named angle, begins and ends at rest, and stops only where it turns back or is
named with the same angle again). A joint that a keyframe does not name is on its way to the next one that does, so the
shoulder can lead, the elbow follow 40 ms later, and the torso come along slowly under both:

```json
{"name": "hello", "flow": true, "return_to_start": true,
 "keyframes": [
   {"ms": 700, "pose": {"right_shoulder_pitch": -20, "right_shoulder_roll": -94, "right_elbow": -64}},
   {"ms": 300, "pose": {"right_shoulder_roll": -106}}, {"ms": 40, "pose": {"right_elbow": -104}},
   {"ms": 280, "pose": {"right_shoulder_roll": -92}}, {"ms": 40, "pose": {"right_elbow": -56}}]}
```

`hold_ms` keeps still what the keyframe names, the rest glides on. After its last keyframe a joint stays, and
`return_to_start` begins when the last keyframe of all is over. Too fast is measured on the way itself and named by
keyframe and joint. Not for a get-up (its first step waits until every joint is there) and not together with `linear`.

**Other files in `data/moves`** have no keyframes: `{"sequence": ["first", "*second"]}` plays other files one after the
other, the ones with `*` as often as he is asked to; `{"gait": "walk_forward"}` is steered while it runs
(`motion/gait.py`); `{"hands": "pick_up"}` goes by what his hands feel (`motion/grip.py`). The check of the last kind has
two parts: with nothing there it has to pass the gate in 9 of 10 worlds, and with a thing there (`lab/things.py`) all of
it has to go right in 4 of 5.

## Calibration (`calibration.py`, dashboard Calibrate tab)

`pulse = zero + sign · rad(deg) · 1000/240°`. The default zeros were measured on pictures of Teddy (docs/MOVES.md), the
signs are PAB47's (another TonyPi) and fit him. Steps:

1. **Zero**: usually nothing to do. The servos' own EEPROM offsets line the joints up, so the nominal zeros fit within two
   degrees. (A set captured by hand on 2026-12-09 was off by up to 13° at the knees and 12° at the hips, and every move in
   degrees would have been bent by that.) `tools/health.py` says how flat both soles are whenever he stands as he does by
   himself (set down by hand he may stand on the edge of a foot); above 5 mm a zero is wrong. To measure anyway: hold
   Teddy in the home pose the simulator shows (torque goes off) and capture all 16 counts; zeros more than 8° from the
   nominal ones are refused unless you insist. "nominal zeros" is the way back.
   New zeros count at once, whoever writes them into the file: for teddyd with the next move, for the lab and the twin at
   their next look, for the dreamer with his next round.
2. **Ranges**: torque off on one limb, move each joint through its comfortable range by hand; min/max (−3° margin)
   become the joint's allowed range.
3. **Directions**: with the body armed, each check turns one joint +15° in the simulator and on Teddy; answer same /
   opposite (flips the sign).
4. **Speed**: a timed step and readback bound how fast moves may ask a joint to go.
5. **MuJoCo fit**: stand Teddy in a few leg poses, sample raw counts + IMU tilt for each, and search leg pitch zero
   offsets (± 30 counts) so the simulator's settled torso tilt matches the IMU.
6. **Fence**: copy the lab's ranges into teddyd's soft limits.

Every save changes the calibration digest, which invalidates older simulation reports.

## Who can do what

| Caller | Simulate | Save | Run on the body |
| --- | --- | --- | --- |
| Dashboard (owner) | yes | yes (must pass standing) | when "Body armed" is on; always through the gate |
| Dashboard chat (Teddy himself) | yes | yes | when asked for it, through the gate; not once "Body armed" was switched off by hand |
| Teddy's brains (MCP `lab_*`, or `BodyClient.act` with the name of a move he made up) | yes | yes | yes, through the gate; hidden in no-body sessions |
| The dreamer | yes | yes (90 % of 64 likely worlds) | never by itself |
| Practising (`lab_practise`, Teddy live, `teddypi-lab practise`) | yes | no, it gives moves up | yes, dreams through the gate, when somebody asks for it |
| CLI `teddypi-lab run` | yes | yes | yes, through the gate |
| A learning brain or RoboHarness (learning profile, `simulate_motion`) | any keyframes in servo counts, unjudged | no | not from here |

STOP (header button or Esc) latches teddyd's stop; only the owner clears it (Unlatch).

## Learning

- **LLM loop**: Claude drafts a move, simulates, reads the failed checks, fixes, repeats; saves what passes;
  `mirror_move` makes the other side.
- **Daydreaming** (`dream.py`): he varies what he knows by himself; ask with `lab_dream`, the Dreams tab or `dream`.
  A faster computer can do it for him: let `teddypi-lab dream --seconds 7200` run there, then `teddypi-lab dream --pass-on`.
  That writes into `data/dreams.json` what holds up in 64 more worlds, and every Teddy who stands the same way puts it into
  his library once, for his body to practise. Two hours of a computer with four cores on 2026-12-23: 63,546 variations,
  57 moves. With his weight 15 mm further in front and on the new stand 41 of them still held (without the new stand 17);
  half an hour more on the new legs, 38,282 variations, made it 47, and half an hour with eleven more kinds of moves on
  2026-12-24, 32,156 variations, 87: he balances on one leg for up to 14 s, kicks, bobs, sways and flaps his arms. Five
  dances came on top. On 2027-01-01, on the stand and the floors of that day, 56,474 variations made it 99 and six dances,
  and an hour with two dreamers side by side and eight more kinds of moves, 97,400 variations, 137 and six: he circles with
  his hips, puts a foot far out to the side or back, bends down with both hands, and squats on one leg. What each of them
  has saved goes through `--pass-on`, and of each step the better one stays. Three circles in a row held up in 82 % of fresh
  worlds only: where the floor slopes back he tipped over. A little smaller and slower, with their middle 2 mm further
  ahead, they hold up in 97 %.
  So when `gait.stand()` changes, or he has found out something about himself (`learned`), every dream gets its full check
  again, a few after each round. What does not hold any more leaves the library (`deleted/`), unless his body has done it.
  `LabClient().dreams(since)` says what he has tried since a time and what is new.
- **Dances of his own** (`dance.py`) are dreams put together from others. Every beat is a pose: his legs take theirs from
  bobbing, crouching and leaning, his arms from raising, reaching and flapping, both in rhythms like there and back, left
  and right, twice the same. Eight beats, from the stand back to the stand, are a figure. He tries 48 of them, the liveliest
  ten also in 16 likely worlds, and from those that hold up together in the most of these he makes a dance: one figure,
  another, the first to the other side, and a big pose to end with. Then it is checked like every dream.
  They have numbers, `dance_3`. He keeps eight ready, and a livelier one takes the place of the dullest that his body has not
  danced yet. Whoever asks for a dance (`daydream`, `dream.ask` about "dance") gets another one as soon as he has it: that
  takes half a minute of one core of a fast computer (18 of 18 times on 2026-12-24, 18 to 65 s; before he looked at the
  worlds of all parts together, one in which nothing works cost him the whole round, and it took 53 s). The first five
  went through 64 fresh worlds twice more before every Teddy got them.
  The dance is also the score of its tune (`motion/tunes.py`): his left hand plays a music box, his right hand a flute, and
  the higher the hand, the higher the note.
  To music that somebody plays he does them in its time (docs/MOVES.md, "To the music that is playing"): op `tries_dance`
  {`period_s`, `beats`, `first`} stretches the one that he has not danced for the longest time and tries it from the stand,
  op `dance` {`report_id`, `period_s`, `at`} runs it, beginning on a beat. `at` is when one was, by `time.monotonic()`.
- **Better steps** (`steps.py`): how he walks or turns is a row of some 30 numbers (`motion/gait.py`). A fifth of the time
  he dreams he tries others, one kind of step after the other (`KINDS`: walk, turn, walk_back, walk_fast, side_step,
  slow_turn), or the one he was asked for (`lab_dream`, the Dreams tab, `teddypi-lab dream --about walk`). In a round 14
  rows walk three counts each, in eight worlds: some of those he believes in, some he would guess, and up to three that
  have thrown him with some of the rows before. A walk costs less the quicker it is, and more when he leans, sways off his
  way, hardly lifts his feet, drives a servo to its limit or goes on for more than 8 cm after a stop (his cables leave him
  10); a fall costs twelve times what a good walk is worth. After 24 rounds, or five minutes when somebody waits for it,
  the best numbers meet the ones he has now in new worlds, 64 each with one count, three and five, and in up to three
  times as many while he has fallen a little more often with them, because that may be chance. In a quarter of these
  worlds cables and folds lie on the floor (`uneven.py`). If it is not chance, he goes back half the way and tries that.
  Steps that are at least 5 % better there and throw him no more often, and that the check of all everyday moves lets
  pass, are a move of his, `new_walk_forward` (`dreamed` says so). Tried on 2026-12-29 with what he had learned of his
  body from 115 real moves: after five minutes of a computer with four cores he walked two thirds quicker, in 256 more
  worlds with 2 falls instead of 1. When a fall cost only five he bought his speed with falls (8 in 128 instead of 2).
  His body has the last word (`contest.py`): when he practises he walks the new way and the old way, by turns, four times
  each and always from his place, and quarter turns to the left and to the right. Before the first walk he looks whether
  the floor in front of him is free. What came of it the carpet tells that he sees (`placed`), or his legs and his gyro
  where he does not recognize it. The better one stays, as `my_walk_forward`, and whoever asks him to walk gets it
  (`motion/usual.py`); `learned` has it in a sentence. When it throws him twice the old one has won. Four walks do not
  show everything: when his own way throws him in everyday life for the second time, and more often than once in ten, he
  walks as he was made to again and says so (`steps.gives_up`). "Walk like before" is `usual.change("walk_forward")`,
  and "walk your own way again" `usual.change("walk_forward", "my_walk_forward")`. After an update of how he walks he
  takes the steps he was made with, until his own have passed the check again, which is the first thing he dreams of
  then. When they do not pass any more he goes half the way back to how he was made, before he gives them up. If the way
  he was made to walk is better than his own by now, it gets its chance on the carpet like any other.
- **Practising** (`practice.py`): when somebody asks, his body does what it has never done. Better steps come first.
  Then the everyday moves that are new to his body in just the version he has (`teddyd/record.py` counts them), so that
  nobody has to try out for him what an update brings: steps and turns to both sides, which have to take him at least
  half as far as in the simulator, by his gyro and by the carpet he sees, then what is done on both his feet, on one,
  and on his knees, the surest first, and the walks ahead (the fast one, like a zombie, a penguin ...): three counts from
  his place, once he has seen that the floor is free as far as that, and back to it. What the floor is too short for he
  names in the end. Lying down waits for somebody who asks for it, because he does not see what is around him.
  Last comes what he has only dreamed, the gentle things first and what tipped him over before at the end. A move has
  worked when he still stands a second after it; what tips him over twice, or does not hold up any more in the worlds he
  has come to know, he gives up. Every try teaches the twin, so the next dreams fit his body and his floor better. Ask
  with `lab_practise`, "Practise" on Teddy live or `teddypi-lab practise`; what he is doing then he finishes first. The
  round ends after 5 minutes, at a stop, when somebody picks him up or asks for something else, on a low battery and after
  three falls; from 62 °C on he rests in between.
  "Keep trying new things until I stop you" is `keep_on` ("Keep practising" on Teddy live, `--keep-on`): every ten minutes
  he goes on with what he has dreamed since, when nobody has needed him for a minute and his ears work, so that a stop
  reaches him. That ends at a stop, when he is sent to sleep, after six falls or when getting up again has taken him 30 cm
  from where he began, after 8 hours and at ten in the evening. A restart of the lab ends it too.
- **Numeric refinement** (`learn.py`, Learn tab or `refine_move` tool): cross-entropy search over a draft's keyframe
  angles (optionally timing), ~100–200 simulations, objectives `stability`, `reach` (body part to a point),
  `height`, `travel` (direction), `turn` (yaw). The winner is simulated again; it is never run automatically.

## Dashboard

Header: robot pills (battery, hottest servo, tilt, latch, tether, torque), Body armed, Unlatch, STOP. Left: the
MuJoCo world in 3D (three.js, vendored for offline LANs), the real robot as a blue ghost from measured joints,
head camera (MJPEG). Tabs: **Chat** (text, pasted/attached images, voice via the browser's speech recognition, read
replies aloud or have Teddy say them), **Moves** (library, editor, simulate / simulate→run / save, verdict and
checks, replay, recent simulations), **Dreams** (what he thinks about right now, the moves he made up, what he expected of
real moves beside what happened, what he believes about his servos and the floor; his dreams play in the picture while
nobody else uses it), **Pose** (16 sliders driving the simulator, copy body pose, add keyframe, send
to body through the gate, head pan/tilt), **Learn**, **Calibrate**, **Console** (library skills via teddyd's
everyday `execute`, say, read-only teddyd ops), **Log**.

## Without the robot: his simulator in any browser

`tools/browser_sim` writes a folder with a page that runs his MuJoCo body, his servo rule, his gait, his coarse sense of
balance, his get-up reflex and all his moves in the browser (MuJoCo's own WebAssembly build). It needs neither him nor his
network; any web server can hand it out:

```bash
uv run python tools/browser_sim/build.py OUT --check
python3 -m http.server -d OUT 8000            # http://localhost:8000
```

A tap pushes him, a drag pulls him by whatever it caught, a tap on the rug sends him there, the arrow keys steer him,
and on a phone a stick does: he goes where it points in the picture. A
button throws balls, another shows a move in eight random worlds at once, and the floor (grip, softness, slope), his
strength and gravity can be changed. On his knees he gestures, for anything else he gets up first, as teddyd does it;
stopped on one leg or in the middle of a step he holds on, and keeps his balance on the way back; asked for something else
on his way down to the floor he goes down first. A
dance that has a tune is danced to it. Nothing on the page reaches the real Teddy.
`--check` (needs node) plays every move in Python and in the page's code and names those that end differently. Build the
folder again after a change to `data/moves`, `data/dreams.json`, `motion/gait.py`, `motion/balance.py`, `lab/physics.py`,
`lab/worlds.py`, `lab/feel.py`, `teddyd/senses.py` or the ways into the stand in `teddyd/movebook.py`; when their logic
changes and not only their numbers, `teddy.js` has to follow.

## Limits of the model

The MuJoCo model is PAB47's TonyPi Pro with the corrections of `motion/body_model.py`, which come from pictures and
recordings of Teddy. How his carpet gives way, swings, grips and lets his feet twist, how his servos yield and rub, and what
bends beside them came out of his recordings of 24 December 2026: one set of numbers explains how he leans and swings, his
turns, his tries on one leg, his first steps and five get-ups at once (docs/MOVES.md, "The body in the simulator"). They are
the typical world of `lab/worlds.py`, in which the lab's own simulator stands; `FIELDS` also says how far another carpet, a
tired battery or worn gears may be from it. A pass is a model prediction, not proof; the lab records the sim-to-real gap of
every body run, and `worlds.json` moves toward the worlds that predicted his real moves best (`twin.py`). His servos hold
with 2.65 times the model's 12 N·m/rad, give or take 0.5. `tools/measure_body.py` measures it in a minute, and a few everyday
moves narrow it down too (Dreams tab, or `LabClient().call("world")`); the three should agree. How far his weight sits in
front of the model's, a few steps show. Head and gripper channels are not part of moves yet.
