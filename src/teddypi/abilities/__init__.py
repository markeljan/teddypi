"""What he has taught himself: a file in this folder is something he can do, and he can do it the moment it is saved.

    # src/teddypi/abilities/whistle.py
    \"\"\"Whistling.\"\"\"
    from teddypi.abilities import ability, play

    @ability
    def whistle(tune: str = "happy") -> str:
        \"\"\"Whistle a short tune aloud. tune: happy or sad.\"\"\"
        play(sound_of(tune), rate=24000)
        return f"That was the {tune} one."

Every brain of his has it as a tool from then on: `abilities.do("whistle", tune="sad")`, the MCP tool `ability`, `teddy do
whistle tune=sad`. The docstring tells them when to use it, the arguments come from the signature, and what it returns is
what they get to know. Beside that a file can have

    @on("felt.lifted")      # called with each such event on the bus (docs/CORE.md lists them)
    @every(60)              # called again and again, so many seconds after it was through

All of it runs in one process of its own (`python -m teddypi.abilities`, teddypi-abilities.service), where nothing can hold up
his body or his voice, and a file that breaks breaks alone. AGENTS.md in here has what to build with.
"""

from __future__ import annotations

import contextvars
import json
import socket
import sys
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from teddypi.core.paths import run_dir, user_dir

WAIT_S = 20.0  # whoever asks him to do something waits so long. What takes longer goes on, and he tells it when it is done
_new: list[tuple[str, str, object, Callable]] = []  # (module, what, with what, function), until the host has taken them over
_call: contextvars.ContextVar[Call | None] = contextvars.ContextVar("call", default=None)
_sound = ("", 0.0, threading.Event())  # of which file the last sound is, when it is over, and what ends whoever plays it


class AbilityError(RuntimeError):
    """It did not work, in words he can say."""


@dataclass(eq=False)
class Call:
    """Something of his at work, because somebody wants it or by itself."""

    name: str
    file: str = ""
    began: float = field(default_factory=time.monotonic)
    stop: threading.Event = field(default_factory=threading.Event)


# ---- to build one ---------------------------------------------------------------------------------------------------


def ability(fn: Callable) -> Callable:
    """This is something he can do. Needs a docstring: that is all his mind knows of it."""
    if not (fn.__doc__ or "").strip():
        raise TypeError(f"{fn.__name__} needs a docstring that says what it does and when")
    _new.append((fn.__module__, "ability", fn.__name__, fn))
    return fn


def on(*topics: str) -> Callable[[Callable], Callable]:
    """Call it with every event of these topics: `event.topic`, `event.data`, `event.t`."""
    def take(fn: Callable) -> Callable:
        _new.append((fn.__module__, "on", topics, fn))
        return fn
    return take


def every(seconds: float) -> Callable[[Callable], Callable]:
    """Call it so many seconds after it was last through, from the start on."""
    def take(fn: Callable) -> Callable:
        _new.append((fn.__module__, "every", float(seconds), fn))
        return fn
    return take


def stopped() -> bool:
    """Somebody has said stop, or that it is enough, since this began: whatever takes long asks this in its loop, and ends."""
    return (now := _call.get()) is not None and now.stop.is_set()


def wait(seconds: float) -> bool:
    """Wait so long. False, and at once: somebody has said stop."""
    if (now := _call.get()) is None:
        time.sleep(seconds)
        return True
    return not now.stop.wait(seconds)


def folder() -> Path:
    """Where this ability keeps what it has to know tomorrow. `core.files.keep` and `kept` write and read it safely."""
    return _own(sys._getframe(1))


def page() -> Path:
    """What people see of it: a folder that is a page of his dashboard, `/made/of/NAME/`. Pictures, clips and sounds in it are
    shown as they are; an index.html takes their place, and may ask him to do something (AGENTS.md)."""
    path = _own(sys._getframe(1)) / "page"
    path.mkdir(exist_ok=True)
    return path


def _own(caller) -> Path:
    name = caller.f_globals["__name__"].partition(f"{__name__}.")[2].partition(".")[0] or "other"
    path = user_dir() / "abilities" / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def say(text: str) -> bool:
    """Say it aloud. False: he will, as soon as nobody is talking."""
    from teddypi.voice.client import VoiceClient

    return VoiceClient().say(text)


def play(sound, rate: int = 24000, over: bool = False) -> float:
    """Begin to play it on his speaker, beside whatever he says: samples from -1 to 1, or a WAV file. How many seconds it lasts.
    It takes the place of the one before, for which `wait` is over then too. `over`: that one goes on behind something short.
    "Stop" ends it all. AbilityError: too long while he would not hear a "stop" beside it."""
    global _sound
    from teddypi.voice.client import VoiceClient

    now, made = _call.get() or Call(""), None
    if not isinstance(sound, (str, Path)):
        import numpy as np

        pcm = (np.clip(np.asarray(sound, np.float32), -1, 1) * 32767).astype("<i2")
        sound = made = run_dir() / f"sound-{time.monotonic_ns()}.wav"
        with wave.open(str(made), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
            w.writeframes(pcm.tobytes())
    try:
        seconds = VoiceClient().call("play", wav=str(sound), by=now.name, over=over, timeout=20)["seconds"]
    except (RuntimeError, OSError) as e:
        raise AbilityError(str(e)) from e
    finally:
        if made:  # he has read it, and there it takes his memory
            made.unlink(missing_ok=True)
    _, end, stop = _sound
    if not over and stop is not now.stop and time.monotonic() < end:
        stop.set()
    if not over or time.monotonic() + seconds > end:
        _sound = now.file, time.monotonic() + seconds, now.stop
    return seconds


# ---- to use them ----------------------------------------------------------------------------------------------------


def ask(op: str, timeout: float = 5.0, **more) -> dict:
    """One question to the process they run in."""
    path = run_dir() / "abilities.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as line:
        line.settimeout(timeout)
        try:
            line.connect(str(path))
            line.sendall((json.dumps({"op": op, **more}) + "\n").encode())
            answer = json.loads(line.makefile("r", encoding="utf-8").readline() or "null")
        except (OSError, ValueError) as e:
            raise AbilityError(f"the part of me with what I have taught myself does not answer ({type(e).__name__})") from e
    if not answer:
        raise AbilityError("the part of me with what I have taught myself has just gone")
    return answer


def known() -> list[dict]:
    """All of them: name, says, takes (a JSON schema of the arguments), about (the file), moves (it may move him). Nothing
    while they don't run."""
    try:
        return ask("list")["abilities"]
    except AbilityError:
        return []


def do(name: str, given: dict | str | None = None, wait_s: float = WAIT_S, **more) -> dict:
    """Do it: {"ok": True, "says": what it returned}, {"ok": False, "why": ...}, or "still" when it takes longer than
    `wait_s`; then an event `did` comes at the end. given: the arguments, or just the value of the first one."""
    given = (given if isinstance(given, str) and not more else {**(json.loads(given) if isinstance(given, str) else given or {}),
                                                                **more})
    return ask("do", timeout=wait_s + 5, name=name, given=given, wait_s=wait_s)


def end(name: str) -> bool:
    """That's enough of it: for this one `stopped()` is true now, and whatever else he does goes on. False: he is not at it."""
    return ask("end", name=name)["ok"]
