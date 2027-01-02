# The deep half of the mind, and the runbook

Teddy's mind has a quick half, a live voice that hears, talks and moves by itself, and a deep half behind it: a Codex
app-server with a shell, web, the phone, native goals and skills. How the two fit together, the soul, the memory and
the choice of models: `docs/MIND.md`. This page is the deep half, his own goals, and how to run it all. Agent-facing
summary: `AGENTS.md`. Measurable checks: `docs/ACCEPTANCE.md`. The local LFM3 agent (`teddypi-agent`) stays as the
offline fallback; the bake-off harnesses are retired to branches `deprecated/harness-{own,hermes,pi}`.

## Parts
```
mic/speaker ── teddypi-voice (src/teddypi/voice/service.py) ── companion engine ── stop → teddyd stop + latch, no model
                 │ the quick half: ElevenLabs agent (talk.py, eleven.py); GPT-Live or Gemini Live without its key
                 │ think ▼                      ▲ [FINAL] lines, spoken
               codex app-server, CODEX_HOME ~/.config/teddypi/codex-live (src/teddypi/voice/live.py)
                 ├ L: persistent thread (gpt-6.2-sol, low, fast) ← AGENTS.md + soul.md + codex_developer.md + memory
                 ├ tasks: teddy_start_task workers (persistent threads, sol|astra, optional Codex goal)
                 └ autonomy: one session thread at a time (sol, medium, Codex goal) ← codex_autonomy.md
               MCP: teddypi (everyday library, lab and home tools, :8765) · phone (iPhone bridge, :8767, optional)
teddyd (body daemon, safety reflexes) ← every move; jobs.jsonl
brain dir ~/.local/share/teddypi/brain (memory.sqlite, goals, learning) ← mind/loop.py, the `teddy` CLI, the learning runner
```

## The voice service
- `teddypi-voice.service`, enabled at boot. No wake word (owner, 2026-12-09; docs/COMPANION.md): the mic, camera and body
  sensors run all the time through the companion engine. A voice is connected only while there is something to hear. L,
  tasks and autonomy keep running without one.
- Which voice: the first of the `voice` routes in `mind/models.py` that answers in time (6 s; GPT-Live 15 s). A route
  that failed rests and is tried last. With an ElevenLabs key all of them speak in his own voice (docs/MIND.md).
- Waking: the engine's energy voice detector (no model) hears every mic chunk. A speech onset that stands out from
  habituated background talk, or any speech while someone is engaged with Teddy (conversation, facing him, touching
  him), holds the mic from 2 s before the onset and replays it into the voice once it is ready (3 times as fast,
  GPT-Live 1.5 times, silences over 0.2 s skipped), so "Teddy, wave" arrives whole. People arriving or waving (camera)
  and being handled wake it too.
- Switched on: nobody can see when he begins to hear, so he says it, once ("I'm awake."), when the hiss that teaches him
  the room is over and he could answer, too: by day, or to somebody who is up, not when he was told to sleep or is already
  being talked to (`Hub._says_he_hears`). As long as the network is not there he tries again every 5 s, for ten minutes.
- Sleeping: after 3 minutes with nothing going on (`TEDDYPI_TALK_IDLE_S`; GPT-Live 60 s, `TEDDYPI_VOICE_IDLE_S`). Speech
  that leads nowhere (a TV) keeps it up at most `TEDDYPI_HEARD_AWAKE_S` (120) s past the last exchange. Autonomy doesn't
  keep it awake.
- What he has to say by himself goes through `say()`: into the conversation if there is one, else ElevenLabs' text to
  speech, else a new conversation, else Piper where local models are allowed. It tells whether he could say it, and so
  does `say` on voice.sock: an error when he could not, `spoken: false` when he waits for a pause. A voice that drops
  while it is needed reconnects with backoff. That a line is dead he notices after 5 to 7 s without an answer, but when
  his cable is pulled out in the middle of a talk and his Wi-Fi is there, his network port tells him within a second or
  two (`eleven.py: _watch_port`), and he opens a new line as soon as his computer sends new ones over the Wi-Fi
  (`line.py`): for some seconds they would still go into the dead cable. Two failed starts in a row: with local models
  "fallback" (`teddypi-models`), the local ears (streaming ASR) send what the engine judges meant for him to L and Piper
  answers; with "off" (the default) nothing local loads: he says that he can't reach his mind (a recorded sentence, in his
  own voice, at most every 5 min) and tries again when somebody talks to him. `status`: `session`, `voice`, `idle_s`,
  `busy`, `wakes`, `replay`, `local_models`, `companion`.
- Stop is an intent in the engine, not a keyword override: a stop at the start of an utterance stops a moving body on
  the partial transcript (latched, before any model); while nothing moves, only a stop judged meant for him stops
  and latches, and a doubtful one goes to the voice with an <attention> note. A shout pauses a moving body (no
  latch); a move that starts while he is held is paused. Every stop interrupts L, cancels body tasks and ends an
  autonomy session. The latch lifts when the owner speaks to him again (addressed, the robot's own mic, no stop word,
  not the replay around the stop).
- Phone mic requests are labelled; one the robot's own mic also heard is dropped. Only its own mic clears the latch.

### When GPT-Live is the voice
It has no tools: it hands every request to L (Codex `clientManagedHandoffs:false`, bemTags) and reads L's `[FINAL]`
lines aloud. The service bridges requests it answered itself or Codex missed: fragments are merged (2 s of no new
speech), 1-2 word fragments dropped, duplicates logged once. A fragment is bridged only if the engine judged it
addressed to him; an identical delegation within 10 s of one Codex took is not bridged again. Reconnecting takes about
4.5 s. Details: `docs/GPT_LIVE.md`.

## Brain L
- Persistent thread (state in `~/.local/share/teddypi/live/state.json`). Developer instructions = `soul.md` +
  `prompts/codex_developer.md` + what he knows now (`teddy memory`). Project doc = root `AGENTS.md`.
- A quick voice's `think` arrives as a `<task>` with the last lines of the talk; the `[FINAL]` answer is spoken in the
  same voice. While Codex is out of reach or its limit is used up, Claude answers instead, with the web and the
  robot's and the phone's tools (`models.ask(..., tools=True)`). A turn that shows no sign of life for 30 s (5 minutes
  while a tool is at work) is stopped.
- Rotated to a new thread when older than 20 h or its context passes 90k input tokens (checked at service start); the
  new one gets a continuity note and the memory. Compaction at 80k with a robot-specific `compact_prompt`.
- Short turns: quick body work and corrections itself; anything over ~20 s goes to a task.

## Background tasks
`teddy_start_task(title, brief, uses_body, effort, tier, goal)`: a persistent worker thread (`codex_worker.md`), tier
sol or astra, `goal` = measurable success criteria set as the thread's Codex goal. Result: status
done|partial|failed|blocked, spoken_sentence (spoken once), details, lesson, commits, needs_voice_restart, question
(owner-only decisions). Each task is an event in the memory (`teddy history`); its lesson becomes a note.
Task ids persist across restarts (`1030-t7`), and so do the tasks: when the voice starts anew, or he was switched off, their
threads are resumed and go on where they broke off (`_take_up_tasks`; one that needs his body only if he was not switched off).
Worker goals have no per-task token budget: `thread/goal/set` omits `tokenBudget`, which creates a goal with
`tokenBudget: null` on both new and forked threads. Usage is still recorded. This applies to workers created after
the voice reloads; existing goals keep their stored budgets. From L, use `teddy_restart_voice`;
background workers report `needs_voice_restart: true` instead of restarting the service themselves.

## Autonomy (`src/teddypi/voice/autonomy.py`)
- Off by default (owner's direction, 2026-10-30: no tokens while Teddy only waits for the wake word). It runs only
  while `wander_until` is in the future (`teddy autonomy wander [MIN]`, default 30 min; the owner says "go wander")
  or for one session after `teddy autonomy now`; `teddy autonomy stop` ends both. A wander ending ends its session.
- Every 15 s while allowed: if nobody spoke and L was idle for 75 s, no body task runs, no session runs, 90 s since
  the last one, autonomy tokens today < 25M and the rate-limit windows are under 70 % / 60 %, start a session.
- Goal: `store.next_goal(body_ok)`: owner goals first by priority, then active self goals, then proposed self goals;
  none → the next unmet curriculum rung (docs/BODY_LEARNING.md: what his body has never done, turns, the way back,
  Hiwonder's moves, a dance of his own) or a non-body self-review. At most 4 sessions per goal per day.
- body_ok: battery >= 11.0 V (or unknown with the tether on), hottest servo < 70 C, no stop latch, not body-paused.
- Session: a new thread (`codex_autonomy.md` + snapshot), `thread/goal/set {objective, tokenBudget 400k}`, 15 min wall
  cap. Ends on goal complete/blocked/budget, 60 s without a turn, the cap, or owner speech (within 2 s: goal paused,
  turn interrupted, body stopped without a latch). A spoken stop also sets `body_paused_until` = now + 30 min.
- Owner control (via L or a shell): `teddy autonomy wander [MIN]`, `dream`, `stop`, `now`, `pause [MIN]`, `body-pause [MIN]`,
  `resume`, `status`.
- `teddy autonomy dream` replaces timed wandering and pending goal work with local Motion Lab simulations.
  It stores `dream_mode=until-stop` in autonomy.json across restarts and day changes. The existing dream service
  waits for 75 seconds of quiet, yields between simulation batches to speech or other work and waits if voice
  status is unavailable. No Codex sessions or hardware jobs are started. `pause` suspends it and `resume` in
  this mode leaves any body pause in place. "Teddy, stop daydreaming" or `teddy autonomy stop` sets `dream_mode=off`
  until explicitly enabled again; while he wanders, `stop` ends only the wandering. "Stop!" for a move leaves the
  dreams alone, because nothing moves in them. The original idle simulator with backoff is the default (`auto`).

## Files (`~/.local/share/teddypi/brain`, never pushed)
With `TEDDYPI_USER_DIR` set, `brain/` and `live/` lie there instead, so a simulated Teddy keeps his evenings to himself.

| File | What |
|---|---|
| `memory.sqlite` | everything heard, said, seen, felt and done, and what he knows from it (docs/MIND.md) |
| `goals.json` | goal ledger: id, title, why, origin owner/self, priority 1-5, state, success, next_step, notes (10), attempts, evidence |
| `inbox.md` | things to tell the owner next time |
| `autonomy.json` | wander_until, stop_at, paused_until, body_paused_until, run_now, tokens and sessions today |
| `curriculum.json` | skill ladder with prerequisites and measurable targets (docs/BODY_LEARNING.md) |
| `learning/` | `ledger.jsonl`, `body_model.json`, `library.json` (src/teddypi/learn) |

Other data: `~/.local/share/teddypi/live/` (state.json, eleven.json), `~/.local/share/teddypi/jobs.jsonl`
(every teddyd job), `~/.local/share/teddypi-phone/episodes/` (phone recordings). MEMORY.md, the journal and
conversation.jsonl from before 2026-12-22 were read into the memory once and stay where they are. Codex native
memories stay off (opaque, noisy ASR input).

## Motion tools and learning
The everyday HTTP profile exposes `move`, `turn`, `go`, `posture`, `get_up`, `gesture`, `look`, `look_around`, `perceive`, `say`,
`stop`, `status`, `run_skill`, the Motion Lab's `lab_moves`, `lab_try`, `lab_save`, `lab_run`, `lab_dream`, `lab_practise`, the
home tools (docs/HOME.md) and `update_myself`. Use `status` for available catalog names. The brain prefers library actions and validated composites;
a move the library lacks is designed as a lab move, simulated in MuJoCo and run only if the gate passes
(docs/MOTION_LAB.md). It never sends joint frames any other way. `docs/MOTION_LAYER.md` defines the interface,
evidence levels and later supervised acceptance.

Fine control requires an explicit owner request to learn/practice/calibrate and a separate stdio server with
`TEDDYPI_MCP_PROFILE=learning`. Do not configure that server into L or autonomy by default. A body goal alone does
not enable it. `docs/BODY_LEARNING.md` and the learning skills then govern trials, comparison and promotion.
Simulation/limits verification gates exact candidates before everyday use; hardware success stays separate.
Fall recovery/resume belongs in teddyd and cannot override a stop latch. No shell/socket bypass of hidden tools.

## Ops runbook
- Status: `systemctl status teddypi-voice teddypi-teddyd teddypi-mcp teddypi-phone`; `journalctl -u teddypi-voice -f`. Which
  models work, and which sign-in or key is missing: `teddy models`.
- What he did: `teddy history --today`, `teddy diary`, `teddy goal list`, `teddy autonomy status`.
- How fast he answers: `uv run python tools/voice_check.py` (the real voice, no robot).
- Quiet please: `teddy autonomy pause 120` (or say "pause your own work"). Body only: `teddy autonomy body-pause 60`.
- Keep deliberately muted voice stopped during motion-layer deployment; prompt changes load when the owner next starts
  it. Restart the voice: `sudo systemctl restart teddypi-voice` (L and its tasks are resumed). From L itself only via
  `teddy_restart_voice`.
- Offline: say "switch to local" (or `sudo systemctl start teddypi-agent`; it stops the voice). Back: "switch to live"
  (or `sudo systemctl start teddypi-voice`).
- Config: `~/.config/teddypi/codex-live/config.toml` = `provision/files/codex-live.config.toml`. Auth is shared from
  Hermes by `tools/share_chatgpt_login.py` (timer `teddypi-chatgpt-share`); Hermes stays installed only as the token
  refresher. Never `codex login/logout` there. When ChatGPT refuses the sign-in before its time, the voice runs it with
  `--refused`, which has Hermes renew it at once. When that is refused too, `teddy login codex` makes a sign-in of Codex's own
  (docs/MIND.md, "Signing in"): Codex renews that one by itself, and Hermes has nothing more to do.
- What he changes in himself, and how it is taken back: docs/SELF.md (`teddy build --status`, `--undo`; `journalctl -u
  'teddypi-workshop-*'`). The memory is copied to `memory.bak.sqlite` every three hours when it is
  quiet, and from that he mends it himself when his card has lost a part of it (docs/MIND.md, "The memory").
- Robot tests from Claude Code: hold `flock /run/lock/teddypi-robot.lock` (the learning runner refuses; the autonomy
  scheduler starts no body session and ends a running one within a tick, ~15 s) and `teddy autonomy pause` first.
