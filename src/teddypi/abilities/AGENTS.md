# What he has taught himself: one file each

A file `NAME.py` in this folder is something he can do the moment it is saved (within a second; again after every change). A big
one can be a folder with an `__init__.py`. They run in a process of their own, so nothing here can hold up his body or his voice.

```python
"""Whistling when somebody comes in."""
import numpy as np
from teddypi.abilities import AbilityError, ability, every, folder, on, page, play, say, stopped, wait

@ability
def whistle(tune: str = "happy") -> str:
    """Whistle a short tune aloud. tune: happy or sad."""      # all that his mind knows of it: what it does, when, which words
    play(_tune(tune), rate=24000)                              # samples from -1 to 1 or a WAV
    return f"That was the {tune} one."                         # what his mind gets to know: words, numbers, a small dict

@on("seen")                                                    # each event of that topic (docs/CORE.md has them all)
def greet(event):
    if event.data.get("what") == "arrival":
        whistle()

@every(60)                                                     # again and again, 60 s after it was last through
def look(): ...
```

- **Of a docstring his voice reads the first 600 characters**, to the end of a sentence: what it does, the words that ask for it, each
  argument, and how long it takes when that is more than some seconds. What stands behind them only his slower mind gets to know.
- Arguments are plain types with defaults, so that a voice can fill them in: `str`, `int`, `float`, `bool`, `Literal[...]`.
- What does not work is an `AbilityError` with a sentence he can say. Everything else that breaks is told too, and harms nobody.
- Something that takes long waits with `wait(seconds)`, which is False as soon as somebody says stop, or asks `stopped()` in its
  loop. Both hear "that's enough", too, when his voice ends only this one (`abilities.end`). He talks and moves meanwhile, and
  what it returns he tells when it is over. What has only begun by then (a watch) says so with `"goes_on": True` in the dict that
  it returns, and what they have to know about it at once is `"but"`, a sentence or two as he would say it: "I can't see the door
  from here. When the lamp is out I turn back to it." A watcher that comes round again after a stop has to remember that they did
  not want it, until tomorrow for example.
- `play` only begins a sound and returns how many seconds it lasts: `wait(play(sound))` is until it is over. He talks and
  hears beside it. "Stop" ends it, and so does the next one, but not something short that is heard over it: `play(bell,
  over=True)`. What has to be steady (a metronome) is one sound of the whole length, up to ten minutes. What just goes on
  (rain) is `while wait(play(rain)): pass`. Without a line to ElevenLabs he would not hear a "stop" and refuses more than
  3 s (`AbilityError`).
- Any sound there is, made by ElevenLabs in a few seconds and kept: `from teddypi.abilities.sounds import made`, then
  `play(made("a door bell"))`, or `made("steady rain on a window", 600)`.
- `folder()` is where it keeps what it has to know tomorrow (`teddypi.core.files.keep(path, data)` and `kept(path, default)`).
  What it learns about people and their home goes there and never into the repository.
- `say(text)` only from a watcher, and before something long that nobody expects ("I have to look around for that, a minute or two"):
  what an ability returns is said by his mind anyway. Does it tell people what to do by itself, its docstring says so with
  "he says himself" (`learn_move`: "until he says himself that they are loose"), and his voice adds nothing until somebody
  speaks or the ability is through. Is it only to be heard, it says so with "play ... aloud" (`sound`), and begins at once
  beside a funny walk, a dance or a gesture, not after it.
- **Something to look at** (a map, a gallery, a chart) goes into `page()`, a folder that people see at once on their phone, on
  his dashboard under "What he built": `/made/of/NAME/`. Pictures, clips and sounds are shown as they are. An `index.html` takes
  their place: one file without a build, for a small screen, light and dark. It reads what lies beside it (`fetch("map.json")`,
  again every few seconds when it changes) and may ask him for something:
  `fetch("do", {method: "POST", body: JSON.stringify({name: "FUNCTION", given: {move: "wave_big"}})})` answers `{"ok", "says"}`. Say
  where it is: "The map is on my page, under Room map."
- A mistake that shows only later (`KeyError`, `TypeError` ...) goes to his workshop by itself, and he puts it right. So let it
  break rather than catch everything, and use `AbilityError` for what can happen any day.
- Try it here: `python -c "from teddypi.abilities import NAME; print(NAME.FUNCTION())"`, or all of it with
  `python -m teddypi.abilities &` and `teddy do FUNCTION arg=value`. For his eyes and feet there is a drawn room, in a run dir of
  its own: `python tools/model_eval/playroom.py 3 &` says what stands where in it. Whether his maps of the rooms are right says
  `python tools/model_eval/rooms_trial.py`, which carries him through some of them.

## What there is to build with
```python
from teddypi.core import bus                    # bus.publish("topic", {...}); for ev in bus.subscribe("felt"): ...; bus.recent("moved")
from teddypi.core.client import BodyClient      # him = BodyClient()
him.act("wave")                                # any of his moves; wait=True returns when it is over; BodyError says why he may not
him.look(pan=15, tilt=-10)                     # degrees, + = left and up. 0, 0: his camera looks straight ahead, -32: at the floor before him
him.turn(45); him.face(); him.come(); him.go_back(); him.stop()
him.go_to(0.3, -0.1)                           # walks to a spot on the floor, in the metres of now().place: {"there", "why"}
him.look_around()                              # {"jpeg": the room in one wide picture with degrees, "shows", "why"}
him.now()                                      # tilt, joints, battery, busy ... from shared memory, 100 times a second
him.now().place                                # where he stands: metres ahead of where his cable was laid out, to the left, degrees turned
from teddypi.motion.around import look_around, sight   # look_around(him).views: the single pictures, each with .bgr, .heading, .tilt
                                               # look_around(him, (0, 60, 110, -60, -110)): he turns as a whole and sees nearly all of the room
bearing, above = sight(x, y, view)             # of a point in one (0 to 1 from the left, the top): degrees to the left of .heading, and
                                               # above the horizon. His eye is 0.35 m up: what stands on the floor is 0.35 / tan(-above) away
from teddypi.motion.around import last_seen, spot_from   # spot_from(him.now().place, (0.8, 20)): what is 0.8 m away, 20 degrees to his
                                               # left, as go_to wants it. last_seen(him): where he saw somebody last, in the same degrees
from teddypi.core.feed import Eye               # Eye("head").latest().bgr (640x480), .jpeg(), .meta["head_deg"]; also Eye("desk")
from teddypi.mind.models import ask, decide, search   # ask("Where is the door?", [jpeg], schema={...}, job="look"); search("weather in Rome?")
decide("What Teddy sees.", {"open": "Is the door open?"}, [jpeg])   # {"open": 0.97}: how likely. Half a second and nearly free, so also
                                               # every few seconds; two questions or a choice at once: its docstring
from teddypi.mind.memory import Memory          # Memory().note("..."), .recall("birthday")
from teddypi.home import desk                   # his desk camera, sparingly; home devices: src/teddypi/home/AGENTS.md
```
`ask` jobs: `look` (quick eyes), `judge` (careful eyes), `point` (points and boxes in a picture), `ask` (one good answer). They
run on plans with limits, so not in a loop every second: notice a change cheaply (numpy, OpenCV), then ask. What he can already:
find a thing, point at it and walk up to it (`things.py`), kick a ball (`kicking.py`), learn a move from somebody who moves his
arms (`teaching.py`), and tell when something happens (`watching.py`). One more sense when a phone is with him:
`from teddypi.learn.phone import Phone, PhoneError`, `Phone().call("phone_obstacles")` (depth by its LiDAR), also
`phone_depth_at`, `phone_pose`, `phone_detect`, `phone_snapshot`.

Moving him is safe: his body refuses, stops, catches and gets up by itself. An ability that moves him while nobody has asked for
it (`@on`, `@every`) keeps to gestures on the spot, and leaves him alone while `him.now().busy`.
