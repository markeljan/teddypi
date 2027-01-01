# How he changes himself

Whoever lives with him asks for something, and he does it: shows how he is set, changes it at once, takes it back, builds
what he can't do yet. Nobody reviews that and nothing waits for a build. His human may change everything about him, his
safeties too. Nobody else may.

Where they ask makes no difference: his voice, his deep half, the chat of his lab, a shell and whoever speaks MCP all get at the
same four things: `settings`, `ability`, `build` and `how_i_work` (`workshop/tools.py`). A new way to talk to him needs them too, and
publishes what it hears as the event `heard`, or a yes would not count there.

## How he works (`mind/myself.py`)

docs/HOW_I_WORK.md has the answers to what people ask about him ("How do you know that you are falling?", "Where does what you
hear and see go?") in plain words that can be said aloud. `myself.how(question)` finds them in 2 ms, without a model, with what
the settings that they name are now, and beside them the passages of the other papers that are about it. `code=True` adds the
places in his code. `teddy how "..."` in a shell, `how_i_work` for whoever speaks MCP. Of 54 questions in the words of people 52 get
the right answer first and the other two second (2026-12-28).

## Settings (`core/settings.py`)

```python
from teddypi.core import settings

settings.find("neck limit")            # [{"name": "neck sideways", "value": 20, "unit": "degrees", "says": ..., "show": "look_left"}, ...]
settings.change("neck sideways", 35)   # {"ok": True, "was": 20, "is": 35, "show": "look_left"}: every program has it, 10 ms later
settings.change("neck sideways", "no limit")   # {"ok": False, "ask": "The servo in my neck broke once ... Do you really want ...?"}
settings.undo()                        # as it was before
settings.find()                        # what was changed
settings.change("neck sideways", 35, default=True)   # and that is how he is made from now on
```

In a shell: `teddy settings neck`, `teddy set "neck sideways" 35` (`--default`), `teddy unset`. For every brain that speaks MCP:
`settings`.

- **What there is.** `config/settings.yaml` gives a name and a plain sentence to what people ask about: neck, heat, battery,
  falls, cable, how near he comes, how long he listens, practice, dreams. Everything else that stands in capitals in his code
  can be found and changed too, by the words of its comment or by its name (`IDLE_RELAX_S`, `mind.loop:NIGHT`,
  `motion.gait:WALK.period`).
- **What he asks about first.** Where a change can hurt him it has a `risk` and a range that is `usual`. Beyond that nothing
  changes until somebody has answered: `change` gives back the question, and the same call counts as the yes only when he has
  heard somebody since (an event `heard` that was meant for him). It is the code that looks, so no web page, file or program can
  say yes for his human. A yes to 80 degrees is none to 84. In `teddyd`, `hal` and the gate every constant without a name of its
  own asks as well.
- **Not everything is a preference.** The measures of his body (`teddyd/senses.py`, `legs.py`, `motion/gait.py`, `balance.py`)
  are what all his checked moves rest on. Another walk is another move, not another constant.

**How it gets there** (`core/overlay.py`). The code stays as it is, so an update neither fails on a change nor undoes it:
`settings.json` in the user dir says `{"motion.neck:RANGE.pan.1": 35}`.

- While he runs, each program listens (`overlay.follow("voice")` at its start) and sets the constant where it stands, and in
  every module that has imported it by name.
- When a program starts, a module that something is changed in is read as if the change stood in its source.
- Where the code makes something of a constant only once (a default argument, what `__init__` keeps), whoever has made it says
  `overlay.when_changed("companion.engine:ORIENT", self._set)`. Otherwise the answer of `change` has `after`: these programs
  have the new value after a new start.
- A value that keeps a program from starting is taken back by itself after two tries, and he says so (`warn`, kind
  `setting`).
- Each change is an event `setting` {`name`, `was`, `is`, `text`}. `settings.lately()` has them all, with the reason.

**His default** ("make that your default"). A setting lasts without that: it stays until somebody changes it, in every version of
him. But when he is to be made like that, for GitHub too, `default=True` hands it to his workshop, and no agent is needed. It
counts at once like any other change. Behind that, in a copy of his code, `settings.write` puts the value where it stands, and only
the value (`overlay.write`: in a tuple, a table, beside `os.environ.get`). His running programs hear that their code says so now
(`overlay.tell(made=...)`), so none starts anew for a number. The tests that expect the old one, and lines in his papers that
still speak of it, are what the workshop does about any change once it is at work. `undo` takes both back, the setting at once
and then the code.

## What he teaches himself (`abilities/`)

A file in `src/teddypi/abilities/` is something he can do: a function with `@ability`, or one that watches for something
(`@on("seen")`, `@every(60)`). They run in a program of their own (`teddypi-abilities.service`), which reads a file as soon as it is
there or has changed. Nothing of him starts anew, and a file that is broken leaves the last one that worked in place.

```python
from teddypi import abilities

abilities.known()                          # each with its sentence and the arguments it takes
abilities.do("whistle", {"tune": "sad"})   # {"ok": True, "says": "I whistled the sad one."}
```

`teddy do whistle tune=sad` in a shell, `ability` for whoever speaks MCP. `abilities/AGENTS.md` tells how one is written.

- **What there is to look at** (a map, a gallery) an ability puts into `page()`. It is on his page at once.
- **What breaks later** he puts right by himself: a mistake in one (not a refusal of his body, not a network that is away) goes back
  to his workshop with the end of the log, twice a day at most, and he tells when it works again. Whoever asked for it
  hears that he is at it (`being_put_right` in the answer).

## His workshop (`workshop/`)

```python
from teddypi import workshop

workshop.start("whistle when somebody comes in", said=last_lines_of_the_talk)   # returns at once
workshop.more("a bit louder")
workshop.status()     # "I have been at work on my whistle for two minutes. I am making the tune."
workshop.show()       # does it
workshop.keep()       # it stays. Or: yes, when he has asked something
workshop.undo()       # as he was before. While he is still at it: he stops
workshop.redo()       # and in again what was taken back
workshop.branches()   # "I run main. Beside main there are 4, the newest first: ..."
workshop.branch("claude/other-ears")   # runs any branch of his; "main" is the way back
```

`teddy build "..."` in a shell, `build` for whoever speaks MCP. When something is there, has a question or has failed, the event
`built` says so: {`ok`, `name`, `what`, `says`, `show`, `asks`, `waits`, `why`}. His memory keeps it ("when did you learn to
whistle?"), and for a week what he has built stands in his voice's prompt (`workshop.news`, docs/MIND.md): asked what is new he
tells it, and on the first day he tells it by himself to whoever has not heard it. `NEWS.md` is for what others change in him. A line
there about something that he has built would stay on GitHub when he takes it back, and say there what was meant for one person.

1. **A copy of his code** on a branch `teddy/<name>` (a Git worktree in `workshop/trees` of his user dir), and in it a coding agent:
   Codex, Claude Code or whoever has something left of its plan (`mind/agents.py`). While he makes the copy, a model that answers in
   half a second says whether the wish is something small (`Build._whose`): the quick agents get that, because somebody waits, and
   what has several parts gets those who think longer. `workshop/guide.md` is what it is told, and
   which places in his papers and code speak of the wish (`mind/myself.py`). It cannot reach what runs: what moves him it tries on a
   simulated Teddy, what sees in a drawn room (`tools/model_eval/playroom.py`). It makes what does it, and nothing else: no tests, no
   papers.
2. **A quick look**: does all of it start, is there a key in it, is a move in it that nobody has checked? Does a name or an argument
   stand somewhere that is not there (`slips.py`, 0.2 s)? No start shows that, and an agent leaves it in what it changes after its last
   try: his second map of the room turned him all around and then broke, because of one line. And where it is about what
   protects him: do the tests with the mark `first` pass (he stops and stays stopped, lets go when he is hot or falls, his neck is
   locked when it does not follow)? 40 tests, some ten seconds, all other tests come later.
3. **Into his running code.** Only the programs that use the changed files start anew (each program tells which modules it has
   read), his body when he stands still with the motors off, his voice when nobody is talking, and neither of them in the minute
   before an alarm or anything else that he has promised (a countdown would be lost); long tasks of his deep mind go on after
   that. While one waits for such a moment the others go ahead. One that does not come up, or not for long: he is as he was
   within seconds, and the agent gets the end of the log. When it has not found it twice, the best agent there is (the job
   "hard") looks at it with fresh eyes, once. A new service of his is installed and started, too.
4. **He says that it is there**, and it can be tried.
5. **What nobody waits for** comes then (`Build._behind`), without a word: the tests that are about it, four at a time and before all
   others those that name what is different now (`tests_about`, `speaking_of`), and a second turn of the agent for what they find
   and for whatever else speaks of it as it was before: papers, other tests, a comment. A test that fails without the change too, or
   passes when nothing else runs beside it, is nobody's fault. That goes to work the same way, his voice only when no conversation is
   open, and nothing starts anew for words in the code. A new word on it, or "take it back", ends that at once. For whoever takes it back
   it is one thing with the change.
   Where he has taught himself something big (150 new lines or more), the agent also looks for its own mistakes there: each sentence it
   has promised as the very first one, with nothing to see, after he was carried. The first three rounds on his maps of the rooms worked as
   the agent had tried them, and each left something that the first to use it would have met: "this is the living room" was refused while
   there was no map yet. `tools/model_eval/rooms_trial.py` tries them that way: as the first to use them, and carried from room to room.
   That goes to work when the ability is not at work just now, because a new version would end what it is at.
6. **Ten minutes after it went to work it is on GitHub's main**, if that is through and nobody has taken it back. No pull request,
   nobody reviews it. Until then its branch is there, to be looked at. When main has changed in the same places meanwhile, an agent
   brings both together.

- **His page** (`workshop/page.py`, "What he built" on his dashboard, `/made/`): what he is building and has built, each with the
  button that takes it out or puts it back in, what his abilities show, and his settings. It needs neither his voice nor a coding
  agent, so it is the way back when a change has broken those.
- **Taken back** can be whatever he has built, also months later. An update gives his commits other names, and he tells Git to keep
  the old ones as well (`shop.catch_up`). A coding agent takes it out where his code has changed in the same places since, or where
  Git does not have the commits, as on a new SD card. That takes it some minutes, and he says when it is out, or why it is not.
- **When no coding agent can** (its plan is used up, a sign-in is over) the wish stays. He says what he needs, and goes on by
  himself within a minute of when one can again (`shop.go_on`), for up to eight days.
- **When his memory card is full** (less than 100 MB left) he builds nothing, changes to no other version of himself and says why. When
  it gets full in the middle of something he says that it did not work out, and is as he was: below 10 MB nothing goes into his
  running code any more, because Git would leave half of it there (tried on January 1, 2027).
- **Asked first** is only what is about his joints, their protection or how he stops (`teddyd/`, `hal/`, the engine of his ears): it
  goes to work when somebody has said yes. As with settings the code sees to it that somebody has.
- **Why nothing else comes before**: on the evening of December 28, 2026 he changed how his neck turns, by hand and without the
  workshop. The change was final after 3 minutes and 17 seconds, and it was live after 11 and a half, because he ran 286 tests and two
  rounds of four minutes in the simulator first. Later that evening somebody wanted another default for how far it turns, one number.
  That took 18 minutes: 8 until the agent had also found every test and every paper with the old number, and 5 for tests that ran
  once more because an update had come in the middle. Whoever has asked for something wants to see it, and can take it back at once.
- **A new version** ("update yourself", or by himself with the setting "automatic updates"; `core/version.py`) goes the same way as any
  branch, below, and what he is building goes to work first. One that he has got unasked is not what "take that back" means.
- **What one of his minds has changed by hand** in the running code: `teddy live "what it is"` takes it from there. The same way,
  without the agent.
- **Any branch of his** ("run the branch with the new walk", "back to main"): `tools/update.sh` brings him there, and he says what
  is wrong with it that was right before. Is his voice or his body gone with it, he goes back by himself, and also when somebody
  says stop meanwhile. "Keep it": the branch goes into main as one commit, where main has changed in the same places an agent brings
  both together, and he goes with it.
- **What he has built himself and what does not fit a new version** waits on a branch `own/...` (`tools/update.sh`), and he brings
  both together himself: `workshop.bring_back`, a build like any other. It was in him before, so he does not ask again.
- He works on two things at a time, each in a process of its own (`teddypi-workshop-<name>`), so nothing is lost when his voice
  starts anew. Switched off in the middle of it he goes on a minute after he is up again (`shop.catch_up`): with what he was
  building, taking back, keeping or changing over to, and what he had asked he asks again. `workshop/<name>.json` in the user dir has
  all about it, `journalctl -u 'teddypi-workshop-*'` what happened.
