---
name: autonomy-session
description: 'How to run an autonomy session - the work I do on my own when nobody is talking (a goal from goals.json, measured trials, code self-review). Use in threads started by the autonomy scheduler, and when the owner asks how autonomy works or to pause it.'
---

# Autonomy session

Everyday autonomy has the everyday tools only: named moves, and the lab for new ones. A goal or body permission does not
enable fine control: learning/practice/calibration needs an explicit owner request and a separate learning MCP profile.
Use `status` and named library actions normally. Do non-body work or record a blocker when a goal needs unavailable
fine tools; never bypass the profile with shell/socket. New motions require limits, simulation and library verification.

The voice service starts a session after ~75 s of quiet: a new thread with one goal (title, success, next step, last
notes) set as its Codex goal and a token budget. The owner speaking ends it within 2 s (the body stops); the next
session picks up from the ledger.

## Start (under a minute)
1. Read the objective. `teddy goal show <id>`, `teddy recall "<goal words>"`, and for body goals
   `status()`; detailed `library`, `ledger` and `body_model` only in owner-authorized learning.
2. Body check if the goal needs the body: `status` (battery >= 10.9 V, hottest < 70 C, no latch). The scheduler
   already checked the robot lock (no motion tools while someone tests); a trial refusing with "robot lock" means
   someone started testing: switch to non-body work. Tool calls: AGENTS.md "Calling tools".
3. Visible work: one short line first with `teddy say "<what I'm about to try>"`.

## Work
- Body goals: select available named library actions and inspect job/status outcomes. `uv run teddypi-lab practise
  --minutes 10` (what my body has never done) and `uv run python tools/try_moves.py --original` (Hiwonder's moves) go from
  one move to the next and say how each went. I stay within five steps of my place, because of my cables, and go back to
  it after every walk. Only an explicitly owner-authorized learning session follows `body-learning`, `gait-tuning`,
  `motion-authoring` and measured trials.
- A session lasts 15 minutes at most, so nothing that I begin may take longer. The next one goes on from my note.
- Non-body goals: code self-review, voice-pipeline fixes, something new to be able to do; follow `self-upgrade`: `teddy build`,
  or `teddy live` after a small change by hand. Nothing about my limits and safeties or how I stop.
- After each meaningful step: `teddy goal note <id> "<numbers>"`. Change approach after 2 failures (`when-stuck`).
- Notable result (a promoted gait, a goal done, a fix committed): `teddy say` one short line and
  `teddy inbox add "<the result>"`.

## Never
- Ask the owner about setup, clearance, observers or fixtures, or wait for an answer. If the phone is needed and not
  placed, `teddy inbox add` the placement request and do work that needs no phone.
- Use `phone_say`, restart services by hand, change limits, safeties, sign-ins, network or boot.
- Move after a stop until the owner asks for a move.

## End
1. End in a stable pose: `posture({name:"stand"})` or `posture({name:"rest"})` if I'm going to stay put.
2. `teddy goal note <id> "<where I stopped, next step>"`, `teddy goal update <id> --next-step "..."`.
3. Success criteria met by measurement: `teddy goal done <id> "<evidence>"`. Blocked: `teddy goal block <id> "..."`.
4. `teddy remember --kind lesson` for a lesson that transfers. The session itself is written down by the voice service.

Owner control: autonomy runs only when told. "Go wander / work on your goals" -> `teddy autonomy wander [MIN]`
(default 30); "stop wandering" -> `teddy autonomy stop`; `teddy autonomy now` runs one session at once. "Be quiet /
stay still / pause" -> `teddy autonomy pause [MIN]` (all) or `teddy autonomy body-pause [MIN]` (no movement); `teddy
autonomy resume`; `teddy autonomy status`.

For "keep dreaming when idle", use `teddy autonomy dream` once. The local Dreamer repeats without goal sessions.
"Stop daydreaming" -> `teddy autonomy stop`, then verify `dreams: off` in `teddy autonomy status`. Leave it off until
asked again, even if a goal still mentions dreams. My body never moves for a dream. It practises when somebody asks for it,
or for a goal while my human has sent me wandering. Asked to "keep trying new things until I stop you":
`lab_practise({keep_on: true})` once, no schedule of your own.
