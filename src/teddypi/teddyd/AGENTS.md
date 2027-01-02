# teddyd: the body daemon (safety code)

teddyd is the only process on `/dev/ttyAMA0` (servo board, IMU, battery) and the camera. Reading him needs no request:
body samples, camera frames and events are in shared memory (docs/CORE.md). Acting goes through its socket
`/run/teddypi/teddyd.sock` (JSON lines; `client.TeddydClient`, or `core.client.BodyClient` for a brain).

## Rules for changing this directory
- This is safety code. Limits are settings (`teddy settings`), and the owner may change every one of them. New code here goes
  through the workshop (docs/SELF.md): `teddy build "..."`, or `teddy live "..."` for what was changed by hand. It tries what
  protects him first (the tests with the mark `first`, some ten seconds), asks the owner, waits until Teddy is idle, and runs all
  other tests while the owner tries it. So on Teddy nobody runs them before: the owner waits. A new test of what must never
  break here gets that mark, and is quick.
- Who changes it on a computer, for good, runs `uv run pytest -q -n 4 tests/test_teddyd.py tests/test_motion_runtime.py
  tests/test_emulator.py` (a simulated board, no robot, a minute and a half) and `uv run python tools/endurance.py` (a simulated
  Teddy lives through four rough minutes, which finds what no test asks for) before it goes to main.
- Keep the reflexes no brain can bypass: `stop` freezes the servos at once, and its latch refuses every move until the
  owner speaks again; the temperature guard (skip a motion at >= 81 C, stop and unload at 83 C); torque off 1.5 s after
  the last job (broken off with his legs away from the stand he holds on, `_holds_on`: letting go he would tip over); the 20 s idle watchdog; how far his cables let him go (`leash.py`), before a move and in
  the middle of it; a silent IMU ends a guarded move.
- Falling: when the tilt is heading past the guard the move is given up and the servos let go. One recovery per
  everyday job (up to four tries of the get-up that fits how he lies), then the interrupted part once more, of steps what was
  left of them, and before that he turns to where he was going (`MoveBook.again`). Never after a
  cancellation, a latch, heat, an empty battery or while somebody moves him. Still and leaning 20 to 60 degrees counts as
  lying, unless his own pose bends him that far on a flat foot (a bow) or somebody holds him. Raw learning jobs have the
  opt-in `guard_tilt_deg` and no recovery.
- Kneeling and sitting are told from the joints as they are, never from the last move (`motion/recovery.py` `posture`,
  `Body.posture`). On his knees a gesture of the arms moves the arm servos alone and the legs stay off; everything else
  first gets him up. Half way down (a stop, a push) he is simply somewhere on the floor, and the usual get-ups fit.
- The newest request takes over at once, only from a get-up it does not: half way up nothing else can begin (`Body.recover`).
  Nor from a way down to the floor once he leans, nor from the twist of a quick turn: cut off there he fell (`Body.cancel`).
  A stop ends all of them at once.
- After a fall outside a job he gets up by himself, five times in ten minutes at most (`TEDDYPI_SELF_RIGHT=0` turns this
  off): only after a fast fall with a hit that ends within 3 s, never in somebody's hands, and never after any `stop` or
  `torque` request until somebody asks for a move (`stay_down`). When he can't, `warn` says why. Has his reflex let go of his
  joints in a move, a soft fall counts as well, and when he has kept his feet he straightens up by the way (`_straightens_up`).
- A failed job always carries its reason in `error`.
- Everyday moves come from `data/moves` and the owner's library, only with a `verified` digest of exactly this content
  (`movebook.py`), and begin in the stand with bent knees, `ready`. What he made up himself comes through the Motion Lab as
  a `play` job.
- `stance.py` how he stands around: `stand`, unless somebody gave him another pose with their hands and told him to keep it
  (none is on since 2026-12-28; `own_stance`). A gesture that flows, asked for by name, goes out of such a pose and back
  into it with all of him; by the way only his arms move.
- The head: the pan servo is off unless `TEDDYPI_PAN=1` (it broke). A look is one smooth turn that the camera checks
  (`motion/neck.py`); where something is in its way the head eases off, and a neck that does not follow is locked until his
  human says that it is free. A stop or a newer look holds the head where it is by then.
- Nothing slow in the control loop: log files, events and replies are written by the postman thread. Nor does anything in it
  ask a servo (`Senses.positions` does, 0.15 s for one that stays silent): it goes by the last reading (`Senses.lately`).
- Never open the board or camera from another process. `tools/bench.py` needs `sudo systemctl stop teddypi-teddyd` first.

## Files
- `server.py` socket, jobs, latch, self-righting, job log. `body.py` guards around every move, recovery.
- `motor.py` keyframes and gaits to servo packets, on time. `movebook.py` which moves he may do and how they compile.
- `senses.py` balance (tilt, heading, where a lean is heading), joints, temperatures, read in the background.
- `touch.py` being lifted, tilted, turned, a limb moved. `head.py` looks and head gestures. `look.py` snapshot, scan, burst.
- `camera.py` frames into shared memory. `studio.py` user motions, skills, calibration (`~/.local/share/teddypi/`).
- `leash.py` how far his cables let him go. `legs.py` how far his legs have carried him. `place.py` where he stands, seen on the carpet in front of him
  (it only puts the leash's reckoning right and never moves his body), also when somebody has pushed him. With his head up
  `server.py` lowers it for that for a moment. `client.py` the socket client.
- `pulse.py` one row a minute about battery, heat and the computer in `~/.local/share/teddypi/pulse.csv` (what came before
  he fell silent?), the word that his charger does not charge, and how many minutes he can still walk on his battery.

## Ops
`act {move, count, wait, tilt_deg}` (5 times at once, a walk 40 steps, turns 12, push-ups 10; his head goes to `tilt_deg`
first, straight ahead, and up again afterwards), `steer {heading, turn, count, why, job, tilt_deg}` (in the middle of a walk:
another direction, so many degrees further to the left, so many steps from now on, or he stops for this reason; in the middle
of a turn a count is 15 degrees more; no further round than his cables allow; `looks` in the answer: somebody watches where
he goes, and with `tilt_deg` whoever asks will, so his head goes down now), `moves, stop {latch}, unlatch, state`
(`newest_job`: the number of the last move he was asked for, also while it waits for the one before it; `stays_down`: should
he fall now he lies there until somebody asks him for a move), `job {id},
head {pan_deg, tilt_deg, after}` (answers the number of this `wish`, which `looked` tells, too; `after` such a number: once
nothing moves him, and only when nobody has had another wish for his head since), `snapshot, scan, burst, relax, tether,
ping, subscribe, aside {move}` (a gesture of the arms while he talks: no job, no event, and only when nothing else is going
on), `stay {seconds}` (he waits, ready, for a move that somebody still tries in the simulator).
`execute` and `catalog` are the older names of `act` and `moves`. Learning: `run {skill,
count, wait, guard_tilt_deg, trace}, play {frames, hold_s, guard_tilt_deg, balance, balance_from}, pose, torque, joints,
skills, motions, motion_get/save/delete, skill_save/delete, calibration, servo_calibration, servo_calibrate {id, offset,
limits, save, reason}`. `run` knows no library move: only `sleep`, `settle`, the head's gestures and the sequences saved with
`skill_save`. `balance` is "left", "right" or "both", the legs that carry him from frame `balance_from` on: their
ankles answer the balance sensor meanwhile (`motion/balance.py`).
- Every finished job is appended to `~/.local/share/teddypi/jobs.jsonl` (wall-clock t_start/t_end, max_tilt_deg,
  yaw_deg, rot_deg, end tilt, lying_after, hottest servo before/after, battery). The last 200 stay in memory for `job`.
  `trace: true` writes an IMU trace to `~/.local/share/teddypi/traces/<id>.jsonl`.
- `servo_calibrate` writes servo EEPROM: owner's yes plus a reason; every call is logged to
  `servo-calibration-log.jsonl`.
- Try things on a simulated Teddy first: `TEDDYPI_RUN_DIR=/tmp/teddypi-sim uv run python -m teddypi.teddyd.server --sim`.
