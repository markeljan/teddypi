# What he has taught himself: one file each

A file `NAME.py` in this folder is something he can do the moment it is saved (within a second; again after every change). A big
one can be a folder with an `__init__.py`. They run in a process of their own, so nothing here can hold up his body or his voice.

```python
"""Whistling when somebody comes in."""
import numpy as np
from teddypi.abilities import AbilityError, ability, every, folder, on, play, say, stopped

@ability
def whistle(tune: str = "happy") -> str:
    """Whistle a short tune aloud. tune: happy or sad."""      # all that his mind knows of it: what it does, when, which words
    play(_tune(tune), rate=24000)                              # samples from -1 to 1 or a WAV; returns seconds, plays beside talk
    return f"That was the {tune} one."                         # what his mind gets to know: words, numbers, a small dict

@on("seen")                                                    # each event of that topic (docs/CORE.md has them all)
def greet(event):
    if event.data.get("what") == "arrival":
        whistle()

@every(60)                                                     # again and again, 60 s after it was last through
def look(): ...
```

- Arguments are plain types with defaults, so that a voice can fill them in: `str`, `int`, `float`, `bool`, `Literal[...]`.
- What does not work is an `AbilityError` with a sentence he can say. Everything else that breaks is told too, and harms nobody.
- Something that takes long asks `stopped()` in its loop: somebody has said stop. After 20 s he answers that he is still at it,
  and tells how it went when it is over.
- `folder()` is where it keeps what it has to know tomorrow (`teddypi.core.files.keep(path, data)` and `kept(path, default)`).
  What it learns about people and their home goes there and never into the repository.
- `say(text)` only from a watcher: what an ability returns is said by his mind anyway.
- Try it here: `python -c "from teddypi.abilities import NAME; print(NAME.FUNCTION())"`, or all of it with
  `python -m teddypi.abilities &` and `teddy do FUNCTION arg=value`.

## What there is to build with
```python
from teddypi.core import bus                    # bus.publish("topic", {...}); for ev in bus.subscribe("felt"): ...; bus.recent("moved")
from teddypi.core.client import BodyClient      # him = BodyClient()
him.act("wave")                                # any of his moves; wait=True returns when it is over; BodyError says why he may not
him.look(pan=15, tilt=-10); him.turn(45); him.face(); him.come(); him.go_back(); him.stop()
him.look_around()                              # {"jpeg": the room in one wide picture with degrees, "shows", "why"}
him.now()                                      # tilt, joints, battery, busy ... from shared memory, 100 times a second
from teddypi.core.feed import Eye               # Eye("head").latest().bgr (640x480), .jpeg(), .meta["head_deg"]; also Eye("desk")
from teddypi.mind.models import ask, search     # ask("Where is the door?", [jpeg], schema={...}, job="look"); search("weather in Rome?")
from teddypi.mind.memory import Memory          # Memory().note("..."), .recall("birthday")
from teddypi.home import desk                   # his desk camera, sparingly; home devices: src/teddypi/home/AGENTS.md
```
`ask` jobs: `look` (quick eyes), `judge` (careful eyes), `point` (points and boxes in a picture), `ask` (one good answer). They
run on plans with limits, so not in a loop every second: notice a change cheaply (numpy, OpenCV), then ask. Two more senses
if they are there: the phone's depth and position (MCP `phone`), and his microphone's level (`felt`, `heard`).

Moving him is safe: his body refuses, stops, catches and gets up by itself. An ability that moves him while nobody has asked for
it (`@on`, `@every`) keeps to gestures on the spot, and leaves him alone while `him.now().busy`.
