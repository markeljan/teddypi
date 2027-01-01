# Voice and brain harness (teddypi-voice)

This directory is my ears, my mouth and the quick half of my mind, and the harness around the deep half. Docs:
`docs/MIND.md` (soul, memory, models, voice), `docs/BRAIN.md` (the deep half and its runbook), `docs/COMPANION.md` (who
is speech for), `docs/GPT_LIVE.md` (the ChatGPT voice).

- `service.py`: the hub. It owns the USB mic and speaker and the voice socket, wakes a voice when someone starts
  talking, looks up at them, lets the voice sleep again, and stops the body.
- `talk.py`: what every fast voice shares: its prompt (soul, role, moves, memory, now) and the 18 tools it acts with
  (`TOOLS`). `eleven.py` is my own voice at
  ElevenLabs, and with its key nobody else speaks for me. `gemini_live.py` (Google) and `codex.py` (ChatGPT) are for a Teddy
  without one, or when the owner puts them into `TEDDYPI_MODEL_VOICE`. The list: `mind/models.py`, job `voice`, first one
  that works.
  `eleven.read_along` is a second pair of ears: ElevenLabs tells what it heard only when the turn is over, and "stop"
  cannot wait for that. A soft voice goes louder to both (`audio.Closer`), and what the agent does not take all the same I
  get from there in writing (`Hub._not_taken`).
- `changes.py`: "a bit slower, and with the other hand" in numbers, for a new move out of one that I have.
- `whom.py`: who was that said to? Google's quick model is asked while people are still talking, and Claude where that one
  is in doubt. What was for somebody else I neither answer nor do. It never touches a stop or the latch.
- `live.py`: the deep half: Codex thread L, the `teddy_*` tools, background workers, the autonomy host. `think` in a fast
  voice ends up here. `autonomy.py` is the scheduler for my own goals.
- `audio.py`: microphone, speaker, the replay of what was said before a voice was up or while I talked. `echo.py` takes my
  own voice out of what I hear while I talk, and tells whether a scrap that got through all the same was me
  (`Echo.himself`); the soft hiss when I start is how it learns the room. `line.py`: does my line go through the cable or
  over the Wi-Fi? `client.py`: the voice.sock client.
- `songs.py`: my music box, eight old songs in notes. I do not sing. Any other sound there is: `../abilities/sounds.py`.
- `countdown.py`: "count down to midnight with us", "take a picture of us in ten seconds": each number on its second,
  whoever is talking.
- `games.py`: rock, paper, scissors and I spy: what I draw or pick out of my picture, who has won, the score. `lesson.py`:
  somebody shows me a move with their hands: what they call it, and when they begin anew.
- `hands.py`: my arms while I talk: small gestures without a model, each with the word that it belongs to ("tiny", "over
  there"), and the ones with a meaning, which my own voice writes into its words as a sign ("👋 Goodnight.") and does not
  say. A new gesture gets its words in `FITS` or its sign in `SIGNS`. My body plays them only when it has nothing else to
  do. `TEDDYPI_HANDS=0` turns them off.

## Prompts
- `soul.md` (root of the repository) comes first in every prompt except `live_voice.md`. The character is there and
  nowhere else.
- `../mind/roles/voice.md`: how the fast voices speak and use their tools.
- `prompts/live_voice.md`: GPT-Live's prompt. Short. It must keep "delegate every request" and never answer from its own
  knowledge. Leave the soul and its examples out: with examples in front of it, it repeats them and stops delegating.
- `prompts/codex_developer.md`: L's instructions (<= 8 KB; sent with every request, so every byte costs latency). What I
  know now (the memory) is appended at thread start.
- `prompts/codex_realtime_start.md` / `codex_realtime_end.md`: the voice protocol for L ([COMMENTARY] / [FINAL] tags).
- `prompts/codex_worker.md`: background workers. `prompts/codex_autonomy.md`: autonomy sessions.
- Procedures belong in skills (`.agents/skills/`), not in prompts.

## Changing it safely
- Edits to `soul.md` and `roles/voice.md` count from the next conversation. Everything else needs a new start of the voice:
  `teddy live "what it is"` sees to that when nobody is talking, and takes the change back when the voice does not come up
  (docs/SELF.md). `teddy_restart_voice(reason)` only starts it anew. Never `systemctl restart teddypi-voice` from inside it.
- Changing a `teddy_*` tool definition (DYNAMIC_TOOLS) starts a new L thread at the next restart, seeded with a
  continuity note. Changing a tool in `talk.py` changes the agent at ElevenLabs at the next start by itself.
- Stop handling is safety code: the companion engine (`src/teddypi/companion/engine.py`, `attention.py`) and
  `stop_body` / `unlatch` in `service.py`. Changing it needs the owner's yes, and the workshop asks for it. Stop never waits
  for a model.
- No wake word: the companion engine hears every mic chunk and wakes the voice when someone starts talking; it sleeps
  after 3 min of quiet (GPT-Live: 60 s; docs/COMPANION.md). What must be heard while it sleeps goes through `say()`,
  which wakes it and tells whether he could say it: claim, remember or report nothing as said without that.
  Keep the never-unlatch-on-stop-words rule and `release_hold`'s wake-up chunk (without it the mic track to
  GPT-Live deadlocks and it hears nothing). `{"op":"record"}` saves what the mic hears, for debugging.
- Keep these hard rules: the phone_mic echo drop (a phone request Teddy's own mic also heard is dropped), only Teddy's
  own mic clears the stop latch, a worker result is spoken once, no relay of quiet [COMMENTARY].
- Logs: `journalctl -u teddypi-voice`, `teddy history` (all that was heard, said and done), `~/.local/share/teddypi/live/`.
- Codex config: `~/.config/teddypi/codex-live/config.toml`, identical to `provision/files/codex-live.config.toml`.
  Never run `codex login/logout`; auth is shared by `tools/share_chatgpt_login.py`, or made by `teddy login codex`.
