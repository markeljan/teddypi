---
name: gait-tuning
description: 'Make an existing gait or move better (steadier, faster, straighter, higher steps, turns more): walk, turn, side step, or any recorded move. A walk of my own is a small file of numbers. One change per round, compare, keep with evidence. Also small calibration trims.'
---

# Gait tuning

Only use this procedure after the owner explicitly asks to learn/practice/calibrate, through the separate
`TEDDYPI_MCP_PROFILE=learning` stdio server (`docs/MOTION_LAYER.md`). Everyday requests use the ten high-level
library tools. A missing motion or body goal alone does not enable fine control; say what is missing instead.
Do not invoke hidden controls through shell/socket. New/changed candidates need calibrated-limit checks,
simulation and the library verification gate before everyday promotion; a save or hardware completion alone
is insufficient. Preserve model evidence separately from measured physical success.

## Review existing options first
Follow [the inventory and evidence review](../../../docs/BODY_LEARNING.md#existing-motions-first) before
creating frames or tuning parameters. Reuse an adequate measured or factory motion first; author/tune only when
the owner has requested learning and an identified shortfall calls for it.

## The short way to better steps: no file at all
I look for them by myself while I dream, and my carpet decides when I practise (docs/MOTION_LAB.md, "Better steps"). Both are everyday
tools and need no learning profile:

- `lab_dream({about: "walk"})`, or `turn`, `walk_back`, `walk_fast`, `side_step`, `slow_turn` (in a shell
  `uv run teddypi-lab dream --about walk`): some five minutes in my own simulator, without moving. If something better comes of it, that
  is `new_walk_forward`.
- `lab_practise({})`, when I am asked to practise: I walk the new way and my usual way by turns, four times each. The better one stays,
  as `my_walk_forward`, and is how I walk from then on.
- Numbers that I have thought up join in, too: a checked file (below) with the name `new_walk_forward.json`. Turns and side steps need
  both sides, `new_quick_left.json` and `new_quick_right.json`.

## A walk or a turn is a set of numbers
My everyday walks and turns are steered from the balance sensor while they run (`src/teddypi/motion/gait.py`). They have no frames, so
`time_scale` and the like do nothing for them: that stretches Hiwonder's old recordings. A way of my own to walk or turn is a file, no code:

1. Write `~/.local/share/teddypi/moves/my_walk.json`:
   `{"gait": "walk_forward", "numbers": {"lift": 24, "period": 1.2}, "description": "my own walk, higher steps"}`.
   "gait" is `walk_forward`, `walk_fast`, `walk_backward`, `step_left`, `step_right`, `turn_left` or `turn_right` (the numbers are those of
   the class `Gait`), or `quick_left`, `quick_right` (those of `Twists`). gait.py says what each of them is, and docs/MOVES.md, "Walking",
   what was tried and why it helped. What I leave out stays as I was made: `WALK`, `SPIN`, `QUICK` and `Twists` there.
2. `uv run teddypi-lab check --write ~/.local/share/teddypi/moves/my_walk.json`: 64 simulated worlds, some seconds. It says whether it holds
   up, how far it takes me and how far I lean. Without its "ok" my body does not play it.
3. On the carpet, by its name: `uv run python tools/try_moves.py --careful my_walk:2`, or beside the usual one with
   `compare(base="walk_forward", candidate="my_walk", trials=5, objective="walk")`.
4. Better there too? `uv run teddy set "usual walk_forward" my_walk`: whoever asks me to walk gets it from now on, for walks and turns
   alike. `uv run teddy unset "usual walk_forward"` takes it back ("walk like before"). No code. Whoever changes gait.py itself has to check
   every file in data/moves with a "gait" in it again.

What helped so far, and what the check says:
- Feet that really come up by 10 mm (lift 24, period 1.1). Quicker steps scraped on my carpet and took me the wrong way;
  `walk_fast` has had numbers against that since 29 December 2026.
- Longer steps in the same time: `stride`, 1.4 is two fifths longer, as far as `max_forward` and `max_side` let them.
- A fast walk needs a soft start and a soft stop: `starts` and `stops` (steps in which I speed up and slow down), `rises`
  (how long I take to come up into the stand afterwards). docs/MOVES.md, "Walking twice as quickly".
- "servo torque headroom": a servo was at the end of its strength for more than a quarter of a second in a row. First less
  speed, a lower lift or a longer period, before anything else.
- 64 worlds say whether a walk holds up, not which of two good ones falls less. For 1 fall in 100 against 3 each needs
  `--worlds 1700` (some minutes) and the same `--seed`: with 576 it once said the opposite of the truth.
All below is for these trials and for recorded moves.

## Baseline
1. `library()` and `ledger(skill=...)`: maybe it's already measured.
2. `trial(skill="<skill>", count=1, trials=3, objective=...)` plus `trial(skill, count=3, trials=1)` from a settled
   stand. Walk: phone in companion mode (`phone-observer`), `objective="walk"`; check `tether()` first: half a
   metre from where his cables were laid out and 120 degrees to one side is the end.
3. Note mean and std of the score, yaw per step, max tilt, falls. Known on my carpet: `turn_left:4`, which is to be 60
   degrees, turned me by 63 and 59, in 10 s each and without a fall (2026-12-29).

## One hypothesis per round (recorded moves, as gait params)
- Frames too fast, I swing past balance: `{"time_scale": 1.2..1.5}`.
- Too much hip roll (5/13) or ankle roll (1/9) swing: `{"offset": ...}` 10-20 counts nearer the stand pose, or
  `{"amplitude": 0.8..0.9}`.
- The foot lifts before the weight shifted: add or lengthen a lean frame (own frames).
- The step ends away from the stand pose: make the last frame match the first.
- Left/right asymmetry: `{"mirror": true}` of the good side as the candidate for the bad side.
At most ~20-30 counts per servo per round.

## Decide
- `compare(base="<skill>", candidate={"base": "<motion>", "gait": {...}}, trials=5, objective=...)`.
- Promote only on "promote" (> 1 pooled std over >= 5 trials, 0 falls). A turn must keep >= 90 % of the default yaw.
- Long searches (10-30 trials) belong in a background task or autonomy session; from the shell use
  `uv run python tools/learn.py compare ... --trials 10 --budget-s 900`.
- Heading by gyro `yaw_deg`, distance by phone. Never judge a turn or walk from photos.

## Save (recorded moves)
- Winner: `save_motion("<skill>_v<N>", frames, "<params>: <numbers> vs <baseline>, n, falls, exp ids")`; with
  `save_skill("<skill>_v<N>", ["*<skill>_v<N>"], "...")` `practice_skill` repeats it `count` times. It becomes an everyday
  move only when the simulator says so: `uv run teddypi-lab convert <skill>_v<N> --travels`, then
  `uv run teddypi-lab check --write <that file>` (docs/MOTION_LAYER.md).
- Losers stay in the ledger; don't save them as motions.
- `teddy goal note`, `teddy journal --kind learn`, and one lesson line if it generalises.

## Calibration
Standing crooked (idle upright tilt > 5 deg): `calibration(trim={"<servo>": +-5..10})`, `run_skill("stand")`,
`get_state`, compare tilt. Soft `limits` keep a servo in range for every motion. `servo_calibrate` (EEPROM) only with
a measured reason and the owner's yes.
