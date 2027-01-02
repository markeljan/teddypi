"""His workshop and what he has taught himself, for trials: nothing is really built, and all of it belongs to one conversation.
It answers word for word like teddypi/workshop/shop.py and teddypi/abilities."""
import math
import re
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar, copy_context
from types import SimpleNamespace

import standin
import taught
from teddypi.abilities import (
    AbilityError,  # noqa: F401
    sounds,
)

ME: ContextVar[dict] = ContextVar("shop")
BUILD_S = 14
TAUGHT = {"whistle": ("Whistle a tune. tune: happy, sad, or what it is to sound like.", ["tune"]),
          "roll_a_die": ("Roll a die, and say what it shows. sides: how many it has.", ["sides"]),
          "headlines": ("Look up what is new in the world. about: only what has to do with that.", ["about"]),
          "metronome": ("Be a metronome: click aloud at a steady tempo, for music, dancing or exercises. bpm: beats per minute, 20 to "
                        "300. seconds: how long, 30 if they don't say, at most 600 (two minutes are 120). For another tempo call it "
                        "again, that takes the place of the one that runs. \"Stop\" ends it.", ["bpm", "seconds"]),
          "sound": (" ".join(sounds.sound.__doc__.split()), ["of", "seconds"])}
# of which wish: what he calls it, what he says when it is there, what he shows, how the ability reads, and does he have to ask
MADE = [("wash|laundry|machine", "My ear for the washing machine", "ChatGPT needs a sign-in.", "waits", None, False),
        ("rain", "My rain", "I can make the sound of rain now.", {"ability": "rain", "given": {"seconds": 600}},
         ("Make the sound of rain. seconds: how long, 60 if they don't say, at most 600. \"Stop\" ends it.", ["seconds"]), False),
        ("purr|cat", "My purr", "I can purr now.", {"ability": "purr", "given": {"seconds": 4}},
         ("Purr like a cat. seconds: how long. loud: from 0 to 100.", ["seconds", "loud"]), False),
        ("door|visitor|guest", "My doorbell", "I notice now when somebody comes to the door, and I say so.", None, None, False),
        (r"\blight|blink|\bleds?\b", "My blinking lights", "My lights blink now when somebody says my name.", None, None, False),
        ("fall|safet|stop", "How I get up",
         "I get up twice as quickly after a fall now. That is one of my safeties. Shall I use it?", None, None, True),
        ("map|room", "My map", "I can make a map of a room now.", {"ability": "map_the_room", "given": {}},
         ("Make a map of the room he is in, and say what is where.", []), False),
        ("moan|groan|growl|loudspeaker", "My new sound", "I can make that sound now.", None, None, False),
        ("strid|step", "How I walk", "I walk with the steps you wanted now, also when I come to you.", None, None, False),
        ("one go|smooth", "How I turn my head", "I turn my head in one go now.", None, None, False)]
BESIDE = ("Beside main there are 3, the newest first: quiet-steps, 2 hours old, I set my feet down softly. other-ears, from yesterday, "
          "I hear better when music plays. long-walk, 3 days old, I walk with longer steps.")


def fresh(built: Callable, did: Callable, note: Callable) -> None:
    ME.set({"builds": [], "taught": dict(TAUGHT) | {k: (says, takes) for k, (says, takes) in taught.REAL.items()}, "built": built,
            "did": did, "note": note, "world": taught.fresh()})


def _later(seconds: float, what: Callable, *given) -> None:
    timer = threading.Timer(seconds, copy_context().run, (what, *given))
    timer.daemon = True
    timer.start()


def start(what: str, said: str = "") -> dict:
    me = ME.get()
    made = next((m for m in MADE if re.search(m[0], what, re.I)), ("", what[:40], "It is there, and it works.", None, None, False))
    busy = [b for b in me["builds"] if b["state"] == "building"]
    b = {"wish": what, "title": made[1], "says": made[2], "show": made[3], "reads": made[4], "risky": made[5], "state": "building",
         "t": time.monotonic(), "words": []}
    me["builds"].append(b)
    _later(BUILD_S, _through, b)
    return {"name": "it", "says": "I am on it, and I tell you when it works." if len(busy) < 2 else
            f"I begin with that as soon as I am through with {busy[-1]['title']}."}


def _through(b: dict) -> None:
    me = ME.get()
    if b["state"] != "building":
        return
    if b["show"] == "waits":
        b["state"] = "waits"
        me["built"](SimpleNamespace(topic="built", data={
            "ok": False, "waits": True, "name": "it", "what": b["title"], "says": f"{b['title']} has to wait.", "why": b["says"]}))
        return
    b["state"], b["asked"] = "asks" if b["risky"] else "live", time.monotonic()
    if b["reads"]:
        me["taught"][b["show"]["ability"]] = b["reads"]
    me["built"](SimpleNamespace(topic="built", data={
        "ok": True, "name": "it", "what": b["title"], "says": b["says"], "show": b["show"], "asks": b["risky"], "why": ""}))


def _which(*states: str) -> dict:
    for b in reversed(ME.get()["builds"]):
        if not states or b["state"] in states:
            return b
    raise ValueError("there is nothing of that kind")


def more(what: str, name: str = "") -> str:
    if name and not any((b["show"] or {}).get("ability") == name for b in ME.get()["builds"]):
        raise ValueError(f"I have built nothing called {name}")
    b = _which()
    b["words"].append(what)
    if b["state"] == "building":
        return "Good, I build it like that."
    b["state"] = "building"
    _later(BUILD_S, _through, b)
    return "Good, I change that."


def running() -> list[dict]:
    return [b for b in ME.get()["builds"] if b["state"] == "building"]


def status(name: str = "") -> str:
    now = [b for b in ME.get()["builds"] if b["state"] == "building"] or ME.get()["builds"][-1:]
    return " ".join({"building": f"I have been at work on {b['title']} since a moment ago. I am writing the part that makes the sound.",
                     "asks": b["says"], "live": f"{b['title']} is in me: {b['says']}", "waits": f"{b['title']} has to wait. {b['says']}",
                     "undone": f"{b['title']} is out."}[b["state"]] for b in now) or "I am building nothing right now."


def keep(name: str = "", sure: bool = False) -> str:
    b = _which("asks", "live")
    if b["state"] == "asks" and standin.MINE.get()["spoken_t"] <= b["asked"]:
        raise ValueError(f"nobody has answered yet: {b['says']}")
    said = "Then I use it from now on." if b["state"] == "asks" else "It stays."
    b["state"] = "live"
    return said


def _named(name: str, *states: str) -> dict:
    if not name:
        return _which(*states)
    words = set(re.findall(r"[a-z0-9]+", name.lower())) - {"the", "a", "my", "it", "up", "of", "to", "that", "thing"}
    for b in reversed(ME.get()["builds"]):
        if words and words <= set(re.findall(r"[a-z0-9]+", f"{b['title']} {b['wish']}".lower())):
            return b
    there = ", ".join(b["title"].lower().replace("my ", "").replace(" ", "-") for b in ME.get()["builds"])
    raise ValueError(f"I have built nothing called {name}" + (f", but {there}" if there else ""))


def branches(n: int = 5) -> str:
    runs = next((b["wish"] for b in reversed(ME.get()["builds"]) if "branch" in b["title"] and b["state"] == "live"), "main")
    return f"I run {runs}. {BESIDE}"


def redo(name: str = "") -> str:
    b = _named(name, "undone")
    b["state"] = "building"
    _later(4, _through, b)
    ME.get()["note"]("own", f"redo {b['title']}")
    return "I put it back in."


def undo(name: str = "") -> str:
    if not name and any(b["state"] == "undone" for b in ME.get()["builds"][-1:]):
        raise ValueError(f"{ME.get()['builds'][-1]['title']} is out already.")
    b = _named(name, "building", "asks", "live")
    was, b["state"] = b["state"], "undone"
    ME.get()["note"]("own", f"undo {b['title']}")
    if b["reads"]:
        ME.get()["taught"].pop(b["show"]["ability"], None)
    return {"building": "I have stopped, and I am as I was.", "asks": "Then I leave it, and I am as I was."}.get(was, "I take it back.")


def branch(name: str = "main") -> dict:
    title = "my newest version" if name == "main" else f"the branch {name}"
    b = {"wish": name, "title": title, "says": f"I run {title} now.", "show": None, "reads": None, "risky": False,
         "state": "building", "t": time.monotonic(), "words": []}
    ME.get()["builds"].append(b)
    ME.get()["note"]("own", f"branch {name}")
    _later(BUILD_S, _through, b)
    return {"name": "it", "says": "I change over, and I am gone for a moment."}


def known() -> list[dict]:
    return [{"name": name, "says": says, "about": name, "moves": name in taught.MOVES,
             "takes": takes if isinstance(takes, dict) else {"type": "object", "properties": {t: {} for t in takes}}}
            for name, (says, takes) in ME.get()["taught"].items()]


def do(name: str, given: dict | str | None = None, wait_s: float = 5.0, **more) -> dict:
    me = ME.get()
    if name not in me["taught"]:
        return {"ok": False, "why": f"I have not taught myself {name}. I can {', '.join(sorted(me['taught']))}"}
    takes = me["taught"][name][1]
    takes = [*takes["properties"]] if isinstance(takes, dict) else takes
    given = given if isinstance(given, dict) else {takes[0]: given} if takes and given else {}
    me["note"]("own", f"{name} {' '.join(f'{k}={v}' for k, v in given.items())}".strip())
    if strange := set(given) - set(takes):
        return {"ok": False, "why": f"{', '.join(strange)}: Unexpected keyword argument"}
    if name == me.get("broken"):  # a mistake in it, and his workshop puts it right by itself
        if not me.get("mending"):
            me["mending"] = True
            _later(MENDED_S, _mended, me, name)
        return {"ok": False, "why": "KeyError: 'tune' (whistle.py, line 12)", "being_put_right": True}
    if name in taught.REAL:
        if missing := [k for k in taught.REAL[name][1].get("required", ()) if k not in given]:
            return {"ok": False, "why": f"{', '.join(missing)}: Missing required argument"}
        if name == "learn_move" and time.monotonic() < (before := me.get("lesson", (0, None)))[0]:  # he begins anew
            _ends(me, name, math.inf, before[1] | {"ok": False, "why": "I was given something else to do"})
            before[1]["ability"] = ""
            me["world"]["shown"].pop()
        s, came, why = taught.do(me["world"], name, given, lambda: "")
        if name == "learn_move" and came:
            # at first he has stood still, and his motors are off. Later he takes his stand first, and lets go of his arms
            _later(0.4 if len(me["world"]["shown"]) == 1 else 3.0, lambda: got["ability"] and me["aloud"](taught.teaching.BEGIN))
            _later(10.5, lambda: got["ability"] and me["aloud"](taught.teaching.MINE))
        if name == "name_move" and str(came).startswith("It is called"):
            old, new = me["world"]["renamed"]
            for m in me["talk"].body.moves():
                if m["name"] == old:
                    m["name"] = new
        if name == "forget_move" and came:
            its = me["talk"].body.moves()
            its[:] = [m for m in its if m["name"] != me["world"]["forgotten"]]
        got = {"ability": name, "s": s, "ok": not why, **({"why": why} if why else {"says": came})}
        if name == "learn_move" and came:
            me["lesson"] = time.monotonic() + s, got
            threading.Thread(target=_until_told, args=(me, name, time.monotonic(), s, got), daemon=True).start()
        if s < wait_s:
            time.sleep(s)
            return {k: v for k, v in got.items() if k in ("ok", "why", "says")}
        _later(s, _ends, me, name, time.monotonic(), got)
        time.sleep(wait_s)
        return {"ok": True, "still": True, "says": "I am still at it."}
    if name == "roll_a_die":
        return {"ok": True, "says": f"It is a {max(1, int(given.get('sides') or 6) - 2)}."}
    if name == "map_the_room":
        return {"ok": True, "says": "The desk is in front, the door is to the left, and the shelf is behind me."}
    if name in ("metronome", "rain"):
        if wrong := [k for k, v in given.items() if not re.fullmatch(r"\d+(\.\d+)?", str(v))]:
            return {"ok": False, "why": f"{wrong[0]}: Input should be a valid number, unable to parse string as a number"}
        bpm, seconds = float(given.get("bpm") or 100), float(given.get("seconds") or (30 if name == "metronome" else 60))
        if not 20 <= bpm <= 300 or not 1 <= seconds <= 600:
            return {"ok": False, "why": "I can click from 20 to 300 beats a minute, for up to ten minutes at a time"}
        mine = object()
        threading.Thread(target=_sounds, args=(me, name, mine, seconds, f"Those were {seconds:g} seconds at {bpm:g} beats a minute."
                                               if name == "metronome" else "The rain is over."), daemon=True).start()
        time.sleep(wait_s)
        return {"ok": True, "still": True, "says": "I am still at it."}
    if name == "sound":
        of, seconds = str(given.get("of") or ""), str(given.get("seconds") or 0)
        if not of or not re.fullmatch(r"\d+(\.\d+)?", seconds) or float(seconds) > 600:
            return {"ok": False, "why": "they have to say which sound" if not of else "I can play a sound for up to 10 minutes at a time"}
        mine = object()
        _later(0 if of in me.setdefault("made", set()) else 1.2, _sounds, me, name, mine, float(seconds) or 4, f"That was the sound: {of}.")
        me["made"].add(of)
        time.sleep(wait_s)
        return {"ok": True, "still": True, "says": "I am still at it."}
    says = "The harbour bridge is open again, and the library has a new roof." if name == "headlines" else None
    _later(5, lambda: me["did"](SimpleNamespace(topic="did", mono=time.monotonic(), data={
        "ability": name, "s": 5.0, "ok": True, "says": says})))
    time.sleep(min(wait_s, 5))
    return {"ok": True, "still": True, "says": "I am still at it."}


MENDED_S = 25.0


def _mended(me: dict, name: str) -> None:
    me["broken"] = me["mending"] = None
    me["note"]("own", f"{name} works again")
    me["built"](SimpleNamespace(topic="built", mono=time.monotonic(), data={
        "ok": True, "says": f"My {name} works again.", "show": {"ability": name, "given": {"tune": "happy"}}}))


def _until_told(me: dict, name: str, began: float, s: float, got: dict) -> None:
    """A "stop" ends a lesson at once, and nothing is learned."""
    while got["ability"] and time.monotonic() < began + s:
        if me["talk"].quit_t > began:
            _ends(me, name, began, got)
            got["ability"] = ""
            me["world"]["shown"].pop()
        time.sleep(0.1)


def _ends(me: dict, name: str, began: float, got: dict) -> None:
    if not got["ability"]:
        return  # another one has taken its place
    if me["talk"].quit_t > began:
        got = {**got, "ok": False, "why": "I was told to stop"}
    if name == "learn_move" and got["ok"]:
        me["talk"].body.moves().append({
            "name": got["says"]["learned"], "description": "somebody has shown it to you by moving your right arm", "ok": True,
            "source": "self-made", "tags": ["shown"]})
    me["note"]("own", f"{name} is over: {got.get('why') or got.get('says')}"[:300])
    me["did"](SimpleNamespace(topic="did", mono=time.monotonic(), data=got))


def _sounds(me: dict, name: str, mine: object, seconds: float, says: str) -> None:
    """Until it is over, another one takes its place or he stops."""
    began, talk = time.monotonic(), me["talk"]
    if takes_place := name != "sound" or seconds > sounds.OVER_S:  # a door bell is heard over the rain
        me["plays"], talk.audio.speaker.tune_until = mine, began + seconds
    if seconds > 15:
        talk.in_the_background(name)
    while time.monotonic() < began + seconds and not talk.over.is_set():
        if talk.quit_t > began or takes_place and me["plays"] is not mine:
            says = (says.replace("That was the sound", "The sound has ended") if name == "sound" else
                    "It was stopped." if talk.quit_t > began else "Another tempo took its place.")
            break
        time.sleep(0.05)
    if me.get("plays") is mine:
        talk.audio.speaker.tune_until = time.monotonic()
    me["note"]("own", f"{name} ends after {time.monotonic() - began:.0f} s: {says}")
    me["did"](SimpleNamespace(topic="did", mono=time.monotonic(), data={
        "ability": name, "s": round(time.monotonic() - began, 1), "ok": True, "says": says}))
