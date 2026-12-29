# How he changes himself

Whoever lives with him asks for something, and he does it: shows how he is set, changes it at once, takes it back, builds
what he can't do yet. Nobody reviews that and nothing waits for a build. His human may change everything about him, his
safeties too. Nobody else may.

## Settings (`core/settings.py`)

```python
from tonypi.core import settings

settings.find("neck limit")            # [{"name": "neck sideways", "value": 20, "unit": "degrees", "says": ..., "show": "look_left"}, ...]
settings.change("neck sideways", 35)   # {"ok": True, "was": 20, "is": 35, "show": "look_left"}: every program has it, 10 ms later
settings.change("neck sideways", "no limit")   # {"ok": False, "ask": "The servo in my neck broke once ... Do you really want ...?"}
settings.undo()                        # as it was before
settings.find()                        # what was changed
```

In a shell: `tony settings neck`, `tony set "neck sideways" 35`, `tony unset`. For every brain that speaks MCP: `settings`.

- **What there is.** `config/settings.yaml` gives a name and a plain sentence to what people ask about: neck, heat, battery,
  falls, cable, how near he comes, how long he listens, practice, dreams. Everything else that stands in capitals in his code
  can be found and changed too, by the words of its comment or by its name (`IDLE_RELAX_S`, `mind.loop:NIGHT`,
  `motion.gait:WALK.period`).
- **What he asks about first.** Where a change can hurt him it has a `risk` and a range that is `usual`. Beyond that nothing
  changes until somebody has answered: `change` gives back the question, and the same call counts as the yes only when he has
  heard somebody since (an event `heard` that was meant for him). It is the code that looks, so no web page, file or program can
  say yes for his human. A yes to 80 degrees is none to 84. In `tonyd`, `hal` and the gate every constant without a name of its
  own asks as well.
- **Not everything is a preference.** The measures of his body (`tonyd/senses.py`, `legs.py`, `motion/gait.py`, `balance.py`)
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
