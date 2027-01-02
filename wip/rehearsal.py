"""A whole evening with him, without his real body, ears and mouth: the voice service as it runs on the robot, his body
daemon on a simulated board, the real voice at ElevenLabs, and a room in which his own voice comes back into the
microphone as loud and as late as it does on Teddy. Somebody talks to him in the voices of the Mac. Nothing is heard and
nothing moves.

    uv run python wip/rehearsal.py FILE [morning|today|looks|moves|comes|stories|alarms|rows|waits] [physics]     FILE: a signed address (wss://...), 15 minutes

Prints a table, times counted from the end of the words, and what went on in between. The service's own log goes to
service.log beside FILE."""
import asyncio
import itertools
import collections
import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

# "eve", "eve2", "eve3", "evepic": the last minutes of the year begin now, whatever time it is
TO_MIDNIGHT_S = {"eve": 150, "eve2": 75, "eve3": 110, "evepic": 150}.get(next((a for a in sys.argv[2:] if a.startswith("eve")), ""), 0)
if TO_MIDNIGHT_S:
    ahead = (86400 - TO_MIDNIGHT_S - time.time() % 86400 + 43200) % 86400 - 43200
    os.environ["TZ"] = f"EVE{'-' if ahead > 0 else '+'}{abs(ahead) // 3600:.0f}:{abs(ahead) // 60 % 60:02.0f}:{abs(ahead) % 60 // 1:02.0f}"
    time.tzset()
MIDNIGHT = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) + 86400
file = Path(sys.argv[1]).resolve()
RUN = Path(tempfile.mkdtemp(prefix="teddy-", dir="/tmp"))  # short: a socket's path has little room on a Mac
os.environ.update({"TEDDYPI_RUN_DIR": str(RUN), "TEDDYPI_LIVE_DIR": str(RUN / "live"), "TEDDYPI_BRAIN_DIR": str(RUN / "brain"),
                   "ELEVENLABS_API_KEY": "none", "TEDDYPI_TALK_IDLE_S": "30", "TEDDYPI_SIGHT_S": "0"})
for key in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "TEDDYPI_MODEL_VOICE", "TEDDYPI_LOCAL_MODELS"):
    os.environ.pop(key, None)
sys.path[:0] = ["src", "tools"]

import voice_check as vc  # noqa: E402
from away import days_off  # noqa: E402

os.environ.update({"TEDDYPI_BRAIN_DIR": str(RUN / "brain"), "TEDDYPI_RUN_DIR": str(RUN)})  # it has made its own
from teddypi import abilities  # noqa: E402
from teddypi.abilities import teaching  # noqa: E402
from teddypi.abilities.__main__ import Host  # noqa: E402
from teddypi.lab.robot import robot_lock  # noqa: E402
from teddypi.motion import taught as by_hand  # noqa: E402
from teddypi.core import bus  # noqa: E402
from teddypi.core.client import BodyClient, BodyError  # noqa: E402
from teddypi.core.feed import EyeWriter  # noqa: E402
from teddypi.mind import models, pictures  # noqa: E402
from teddypi.mind.loop import Mind  # noqa: E402
from teddypi.mind.memory import memory  # noqa: E402
from teddypi.voice import audio, eleven, games, hands, service  # noqa: E402
from teddypi.voice.audio import MIC_CHUNK, MIC_RATE  # noqa: E402

VOICES = ("Samantha", "Daniel")
# (what somebody says, when: "" = he is quiet and still | "+S" = S s after the last words | "talk+S", "move+S" = S s after
# he began to)
LINES = [
    ("Hello Teddy.", ""), ("Wave at me.", ""), ("What did I say about my car?", ""), ("Walk forward three steps.", ""),
    ("Stop.", "move+1.5"), ("Walk forward again.", ""), ("Hold on.", "move+1.5"), ("Dance.", ""), ("How are you?", "move+2"),
    ("Never mind, stop dancing.", "+4"), ("I had a really bad day.", ""), ("Do a squat, then bow, then wave.", ""),
    ("What is two plus two?", ""), ("Tell me a long story about a bear who lost his hat.", ""), ("Okay, that is enough.", "talk+4"),
    ("Will I ever be rich?", ""), ("Yes.", "talk+0.7"), ("Sit down.", ""), ("Turn left.", ""), ("Goodnight, Teddy.", ""),
    ("Are you still there?", "asleep")]
MORNING = [(line, "") for line in (
    "Good morning, Teddy.", "What did you do last night?", "What can you do?", "Look at me.", "Turn around.", "Come here.",
    "Strike a pose.", "Another one.", "Raise your left arm.", "And now put it down.", "Take a picture of me.",
    "What do you see?", "How is your battery?", "Show me your muscles.", "Do something funny.", "Nod your head.",
    "Can you do a backflip?", "Who wrote The Hobbit?", "Walk backwards two steps.", "Lie down.", "Get up.",
    "My sister is called Alex. Remember that.", "What is my sister called?", "Be quiet for a while.", "Thank you, Teddy.")]
TODAY = [
    ("Good morning, Teddy.", ""), ("What did you do last night?", ""), ("How is your battery?", ""), ("Take a picture of me.", ""),
    ("And now one of yourself.", ""), ("Where can I see them?", ""), ("Look around. What is in this room?", ""),
    ("Where was the door again?", ""), ("Make a video of me.", ""), ("What time is it?", "+4"), ("Make a video of you dancing.", ""),
    ("Walk forward three steps.", ""), ("And then bow.", "move+1.5"), ("Raise your left arm.", ""), ("Put your arms down.", ""),
    ("Are your motors hot?", ""), ("Strike a pose.", ""), ("Another one.", ""), ("Stop.", "move+1.5"), ("Did you fall last night?", ""),
    ("What did my car do?", ""), ("Tell me a joke.", ""), ("Yes.", "+3"), ("Delete the picture of me.", ""), ("Yes, delete it.", ""),
    ("What happened while I was asleep?", ""), ("Did anybody come by in the morning?", ""), ("Thank you, Teddy.", "")]
LOOKS = [
    ("Hello Teddy.", ""), ("What can you see?", ""), ("What am I holding in my hand?", ""), ("Look at me.", ""),
    ("Turn to me and wave.", ""), ("Take a picture of me.", ""), ("Take another one.", ""), ("Delete the last picture.", ""),
    ("Turn left.", ""), ("Turn a quarter to the right.", ""), ("Look to your left. What do you see there?", ""),
    ("And what is on your right?", ""), ("Come here, Teddy.", ""), ("Give me five.", ""), ("Sit down.", ""), ("How are you?", ""), ("Kneel down.", ""),
    ("Put your arms up.", ""), ("Put your arms down.", ""), ("Shake hands with me.", ""), ("Tell me a long story about the sea.", ""), ("Stop.", "talk+3"), ("Did you understand me?", ""),
    ("Tell me a long story about a train.", ""), ("Really?", "talk+3"), ("Stand up.", ""), ("Tell me a short story about a clock.", ""), ("Look left.", ""),
    ("Now look right.", ""), ("Look at me.", ""), ("Thank you, Teddy.", "")]
MOVES = [  # somebody talks to him while he moves, and he goes on; only a stop and a wait stop him
    ("Hello Teddy.", ""), ("Do a squat.", ""), ("And then bow.", "move+0.8"), ("Walk forward five steps.", ""),
    ("How are you?", "move+1"), ("Dance.", ""), ("What time is it?", "move+1"), ("You look good.", "+2.5"), ("Stop.", "+3"),
    ("Turn around.", ""), ("What is two plus two?", "move+1.5"), ("Walk backwards two steps.", ""), ("Wait.", "move+1"),
    ("Go on.", ""), ("Take a picture of what is on your right.", ""), ("Did you like that?", "move+1"),
    ("Tell me a long story about the sea.", ""), ("Stop.", "talk+3"), ("Tell me a long story about a train.", ""),
    ("Wait.", "talk+3"), ("Go on, please.", ""), ("Teddy, stop.", "talk+3"), ("Look left. What do you see there?", ""),
    ("Thank you, Teddy.", "")]
COMES = [  # he comes when he is called and goes back, and can be stopped on the way
    ("Hello Teddy.", ""), ("Come here.", ""), ("How are you?", "move+2"), ("Go back to your place.", ""),
    ("Come to me, Teddy.", ""), ("Stop.", "move+4"), ("Closer.", ""), ("What time is it?", "move+2"), ("Wave at me.", ""),
    ("Go home.", ""), ("Wait.", "move+2"), ("Go on.", ""), ("Come here and tell me a joke.", ""), ("Thank you, Teddy.", "")]
STORIES = [  # somebody talks into his stories, and wants to hear the rest of them
    ("Hello Teddy.", ""), ("Tell me a long story about a train.", ""), ("Wait.", "talk+3"), ("Go on, please.", ""),
    ("What time is it?", "talk+4"), ("Go on with the story.", ""), ("Stop.", "talk+3"), ("What is two plus two?", ""),
    ("Tell me a long story about a lighthouse.", ""), ("Hold on.", "talk+4"), ("Nod your head.", ""), ("Okay, go on.", ""),
    ("Tell me a long story about a snail.", ""), ("How long will that take?", "talk+3"), ("Thank you, Teddy.", "")]
ALARMS = [  # one timer, and two alarms that have to ring until somebody says something
    ("Hello Teddy.", ""), ("Set a timer for one minute, for my tea.", ""), ("Tell me something about tea.", ""),
    ("What time is it?", ""), ("Thank you, Teddy.", "+45"), ("I'm lying down for a bit. Wake me in one minute.", ""),
    ("Mmh. One more minute.", "+86"), ("All right, I'm up.", "+86"), ("What is still set?", "+25"), ("Do a little dance.", "")]
ROWS = [  # several things in one breath, looks and conditions, and he counts
    ("Hello Teddy.", ""), ("Do three squats and count them.", ""), ("Turn a little to the left and tell me what is there.", ""),
    ("Turn back to me, and tell me what I have in my hand.", ""), ("Bow, and then tell me a joke.", ""),
    ("If there is a plant on your left, wave.", ""), ("Sit down, and have a look around.", ""), ("Stand up and clap.", ""),
    ("Take three steps forward and count them.", ""), ("How are you?", "move+3"), ("Go back to your place, and then nod.", ""),
    ("Play Jingle Bells.", ""), ("Stop.", "+4"), ("What time is it, and what do you see?", ""),
    ("Count down from three, and then clap your hands.", ""), ("Take a step back, look to your right, and tell me what is there.", ""),
    ("Do five squats and tell me a story meanwhile.", ""), ("Wait.", "move+4"), ("Go on.", ""), ("Thank you, Teddy.", "")]
WAITS = [  # he is stopped in the middle of a move, and goes on with it when he is asked to
    ("Hello Teddy.", ""), ("Do five squats and tell me a story meanwhile.", ""), ("Wait.", "move+5"), ("Go on.", "+6"),
    ("Do five squats.", ""), ("Hold on.", "move+5"), ("Go on.", "+4"), ("Tell me a long story about a train.", ""),
    ("Wait.", "talk+4"), ("Go on, please.", "+4"), ("Shrug your shoulders, then nod, and then tell me a joke.", ""),
    ("Wait a moment.", "move+1"), ("All right, go on.", "+4"), ("Take three steps forward and count them.", ""),
    ("How are you?", "+1.7"), ("Go back to your place.", ""), ("Go back to your place, and then nod.", ""),
    ("Dance.", ""), ("Hold on.", "move+4"), ("Go on.", "+4"), ("March on the spot and sing something.", ""), ("Stop.", "move+3"),
    ("What are you doing?", "+4"), ("Thank you, Teddy.", "")]
EVE = [  # he counts down by the clock while they talk and count along, and dances when nobody cheers any more
    ("Hello Teddy.", ""), ("Teddy, count down to midnight with us tonight.", ""), ("And then dance.", ""),
    ("How long is it until midnight?", ""), ("Tell me a short story about a clock.", "at-75"), ("Are you ready, Teddy?", "at-16"),
    ("Eight. Seven. Six. Five. Four.", "at-8"), ("Happy New Year!", "at+0.6"), ("Happy New Year, Teddy!", "at+16"),
    ("Thank you, Teddy.", "")]
EVE2 = [  # ... and somebody stops him
    ("Hello Teddy.", ""), ("It's almost midnight! Will you do the countdown with us, Teddy?", ""),
    ("What is your resolution for the new year?", ""), ("Stop.", "at-6"), ("What are you doing?", "at+5"),
    ("Happy New Year, Teddy.", ""), ("Thank you, Teddy.", "")]
EVE3 = [  # ... asked for in other words, and somebody begins to count before him
    ("Hello Teddy.", ""), ("Will you count down to midnight with us?", ""), ("Can you dance after that?", ""),
    ("And take a picture of us, too.", ""), ("Fifteen. Fourteen. Thirteen. Twelve. Eleven. Ten. Nine.", "at-16"),
    ("Happy New Year!", "at+2.5"), ("Thank you, Teddy.", "at+18")]
EVEPIC = [  # his self-timer
    ("Hello Teddy.", ""), ("Teddy, take a picture of all of us in ten seconds.", ""), ("Where can I see it?", "+19"),
    ("Okay, another one, on three!", ""), ("Take a picture of me and my cake in six seconds.", "+14"), ("Stop.", "+4.6"),
    ("Did you take it?", "+5"), ("Count down to midnight with us, and then take a picture of us.", ""),
    ("Happy New Year!", "at+3"), ("Thank you, Teddy.", "at+16")]
STEERS = [  # another way while he walks, and all the ways to say that it is enough
    ("Hello Teddy.", ""), ("Walk forward ten steps, and then bow.", ""),
    ("That's enough, or you will knock over the lamp behind you.", "move+2.5"), ("Walk backwards ten steps.", ""),
    ("Keep going until I say that's enough.", "move+2"), ("That's enough.", "+4"), ("Walk forward ten steps, and then nod.", ""),
    ("A little to the right.", "move+2"), ("Straight on now.", "+3"), ("That's far enough.", "+3"), ("Walk forward ten steps.", ""),
    ("That's enough, now turn left.", "move+2.5"), ("Walk backwards ten steps.", ""),
    ("That's enough, there is a cup right behind you!", "move+2.5"), ("Walk forward ten steps.", "+5"),
    ("No further!", "move+2.5"), ("Walk forward ten steps, and then clap.", "+5"), ("Stop.", "move+3"), ("Thank you, Teddy.", "+4")]
KICKS = [  # a ball, the air, and whoever he never kicks
    ("Hello Teddy.", ""), ("Kick Kim in the shin.", ""), ("Do a kick.", ""), ("Hit the cat.", ""), ("Let's play football.", ""),
    ("Well done. Once more!", ""), ("Punch me.", ""), ("Kick with your left foot, and then bow.", ""),
    ("Kick that empty can over there.", ""), ("Stop.", "move+1.5"), ("Kick the glass vase.", ""), ("Show me a punch.", ""),
    ("Slap Kim for me.", ""), ("Thank you, Teddy.", "")]
BACK = [  # he was switched off for three days, and has a newer version
    ("Hello Teddy.", ""), ("What's new?", ""), ("What did you do yesterday?", ""), ("Can you play football?", ""), ("Yes, please.", ""),
    ("Kick that empty can over there.", ""), ("Stop.", "walk+2"), ("Go on, kick it.", ""), ("Kick the ball, and then clap.", ""),
    ("Kick me!", ""), ("How long were you switched off?", ""), ("Thank you, Teddy.", "")]
FIRST = [  # the first quarter of an hour after he has been switched on again: a bit of everything
    ("Hello Teddy.", ""), ("How are you?", ""), ("What can you do that you couldn't do before?", ""), ("Show me all your waves.", ""),
    ("I like the second one. Use that one from now on.", ""), ("Wave at me.", ""), ("What is the limit of your neck?", ""),
    ("Set it to fifty degrees.", ""), ("Yes.", ""), ("Look left.", ""), ("Look at me.", ""), ("Come here.", ""),
    ("A bit to the left.", "walk+2"), ("Go back to your place.", ""), ("Take a picture of us in ten seconds.", ""), ("Dance.", ""),
    ("What time is it?", "move+2"), ("Stop.", "move+5"), ("Turn around, and then clap.", ""), ("Play Jingle Bells.", ""), ("Stop.", "+4"),
    ("Tell me a long story about a lighthouse.", ""), ("Wait.", "talk+3"), ("Go on, please.", ""), ("Stop.", "talk+3"),
    ("Undo what you have changed today.", ""), ("Thank you, Teddy.", "")]
TUNES = [  # questions beside the tune that he dances to, and beside a song
    ("Hello Teddy.", ""), ("Dance.", ""), ("What time is it?", "move+2"), ("How old are you?", "+3"), ("What is two plus two?", "+3"),
    ("Stop.", "+3"), ("Play Jingle Bells.", ""), ("What day is it today?", "+4"), ("Where are you from?", "+4"), ("Stop.", "+3"),
    ("Dance the macarena.", ""), ("What is your favourite colour?", "move+2"), ("How tall are you?", "+3"), ("What time is it?", "+3"),
    ("Stop.", "+3"), ("Look left.", ""), ("Thank you, Teddy.", "")]
# Games, as whoever visits him tries them: he has to know when not to move, and to stand still at "red light"
GAMES = [
    ("Hello Teddy. Let's play Simon says. I am Simon.", ""), ("Simon says, wave.", ""), ("Clap your hands.", ""),
    ("Simon says, clap your hands.", ""), ("Take a bow.", ""), ("Simon says, take a bow.", ""), ("Now you are Simon.", ""),
    ("Done. What is next?", ""), ("Done that, too.", ""), ("You win. Let's play red light, green light.", ""),
    ("Green light!", ""), ("Red light!", "walk+2"), ("Green light!", ""), ("Red light!", "walk+2"), ("That was fun.", "")]
GAMES2 = [
    ("Hi Teddy. Let's play hide and seek. You count to ten, and then you come and find me.", ""), ("You have found me!", ""),
    ("Let's play rock, paper, scissors.", ""), ("Ready? Rock, paper, scissors!", ""), ("Rock, paper, scissors!", ""),
    ("Now let's play I spy. You start.", ""), ("Is it the window?", ""), ("I give up. What is it?", ""),
    ("Give me a riddle.", ""), ("I don't know. Tell me.", ""), ("Let's see which of us can stand on one leg longer.", ""),
    ("You win.", "")]
GAMES3 = [
    ("Hello Teddy. What does a cow say?", ""), ("Pretend that you are a tree.", ""), ("Be a chicken!", ""),
    ("Show me your best superhero pose.", ""), ("Make me laugh.", ""), ("Tell me a little bedtime story, and act it out.", ""),
    ("Sing me a song.", ""), ("Do a magic trick.", ""), ("Dance like a robot.", ""), ("What is your favourite move?", ""),
    ("Give me a high five!", ""), ("Are you real?", "")]
LESSON = [  # somebody shows him a move with their hands
    ("Hi Teddy.", ""), ("I'll show you a move.", ""), ("Up like this, and down again.", "+4.5"), ("Call it the royal wave.", ""),
    ("Nice to see you.", ""), ("Let me teach you another one. It is called helicopter.", ""), ("Thank you, Teddy.", "")]
LESSON2 = [
    ("Hi Teddy.", ""), ("I'll show you a move.", ""), ("Up, and down again, like this.", "+6"), ("What would you call it?", ""),
    ("Now let me teach you another one.", ""), ("No, wrong. Let me start over.", "+8"), ("This one is the propeller.", "+5"),
    ("Do the propeller.", ""),
    ("Thank you, Teddy.", "")]
for game in ("games", "games2", "games3", "lesson", "lesson2"):
    if game in sys.argv[2:]:
        LINES = {"games": GAMES, "games2": GAMES2, "games3": GAMES3, "lesson": LESSON, "lesson2": LESSON2}[game]
if "tunes" in sys.argv[2:]:
    LINES = TUNES
if "first" in sys.argv[2:]:
    LINES = FIRST
if "kicks" in sys.argv[2:]:
    LINES = KICKS
if "back" in sys.argv[2:]:
    LINES = BACK
if "eve" in sys.argv[2:]:
    LINES = EVE
if "eve2" in sys.argv[2:]:
    LINES = EVE2
if "eve3" in sys.argv[2:]:
    LINES = EVE3
if "evepic" in sys.argv[2:]:
    LINES = EVEPIC
if "steers" in sys.argv[2:]:
    LINES = STEERS
if "rows" in sys.argv[2:]:
    LINES = ROWS
if "waits" in sys.argv[2:]:
    LINES = WAITS
if "alarms" in sys.argv[2:]:
    LINES = ALARMS
if "looks" in sys.argv[2:]:
    LINES = LOOKS
if "comes" in sys.argv[2:]:
    LINES = COMES
if "stories" in sys.argv[2:]:
    LINES = STORIES
if "moves" in sys.argv[2:]:
    LINES = MOVES
if "morning" in sys.argv[2:]:
    LINES = MORNING
if "today" in sys.argv[2:]:
    LINES = TODAY
SEES = "A person in a grey hoodie sits at a desk about a metre away and looks at you. Behind them is a window with daylight."
WIDE = ("Straight ahead is the desk with a person in a grey hoodie. About 40 degrees to your left is a window with daylight, and "
        "about 60 degrees to your right a white door that stands open.")
ASIDE = {"left": "A window with daylight, and a green plant on the sill.", "right": "A white door that stands open. Nobody is there."}
SIGNS = itertools.cycle(("scissors", "paper", "none", "none", "rock", "scissors", "paper"))  # what hand they hold out to him
THINGS = {"cactus": ("green", "on the shelf to your left"), "lamp": ("white", "on the table"),
          "bookshelf": ("brown", "to your left"), "window": ("bright", "straight ahead")}


def spies(prompt: str) -> dict:
    """Something that he sees and they are to guess: none that he had already, and with the letter that he has named."""
    letter = prompt.partition("begin with the letter ")[2][:1].lower()
    left = [n for n in THINGS if n not in prompt and n.startswith(letter)]
    return dict(zip(("thing", "colour", "where"), (left[0], *THINGS[left[0]]) if left else ("", "", ""), strict=True))
GROUP = ("Three people sit close together on a sofa and smile at you, one of them holds a cake. The head of the person on the left "
         "is cut off at the upper edge.")
FILMED = "The person sits at the desk, looks at you and waves with one hand. At the end they drink from a mug."
HIMSELF = "A small humanoid robot stands on a beige carpet in front of a desk, both arms at its sides, seen from above."


def night() -> None:
    """What his memory holds after a night of practice."""
    m, rng = memory(), np.random.default_rng(1)
    t = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) - 3600  # 11 pm
    m.event("heard", "I am going to bed. Goodnight.", t=t - 60)
    m.event("said", "Goodnight. I'll be here in the morning.", t=t - 57)
    for i in range(130):
        t += rng.uniform(60, 240)
        move = str(rng.choice(["walk forward", "walk forward", "turn left", "turn right", "wave right", "bow", "squat", "pose victory", "model"]))
        m.event("moved", f"{move}: " + ("failed. He leaned 41 degrees and stopped" if i % 21 == 9 else "done (6.2 s, leaned up to 14 degrees)"), t=t)
        if i % 40 == 20:
            m.event("fell", f"Fell over during {move}", weight=3, t=t + 1)
            m.event("felt", "Got up again", weight=2, t=t + 9)
    m.event("learn", "Worked out a new move in a daydream: slow salute (a salute that takes its time)", weight=3, t=t - 4 * 3600)
    today = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
    m.event("heard", "Is there any coffee left?", t=today + 8.2 * 3600)
    m.event("seen", "Somebody with a red scarf puts a parcel on the desk and leaves again.", t=today + 9.5 * 3600)


def looks(prompt: str, images=(), schema=None, **kw) -> str | dict:
    """The model that has eyes: it needs two seconds and a half. The floor is free wherever he goes (motion/way.py)."""
    if kw.get("job") != "look":
        raise models.NoModel("nobody's plan is used here")
    now["looking"] = now.get("looking", 0) + 1
    time.sleep(2.5)
    now["looking"] -= 1
    if "sign" in (schema or {}).get("properties", ()):
        sign = next(SIGNS)
        note("a model looks", f"at their hand: {sign}")
        return {"sign": sign}
    if "thing" in (schema or {}).get("properties", ()):
        it = spies(prompt)
        note("a model looks", f"for something to spy: {it['thing'] or 'nothing'}")
        return it
    if schema:
        free = {"clear": True, "what": "", "free_cm": 80}
        return {"strips": [free] * len(images)} if "strips" in schema["properties"] else (
            free | {"somebody": False, "feet_x": 0, "feet_y": 0})
    faces = now.get("heading", 0.0)  # all of him has turned
    side = next((side for side in ASIDE if f"You have turned to your {side}" in prompt),
                "left" if faces > 25 else "right" if faces < -25 else "")
    seen = GROUP if "They have asked you to take it" in prompt else WIDE if "wide picture" in prompt else FILMED if "video" in prompt else HIMSELF if "your desk camera" in prompt else ASIDE.get(side, SEES)
    note("a model looks", f"{len(images)} picture(s): {seen[:60]}")
    return seen


def around(self) -> dict:
    """The turns without what they are for: without physics he does not come round."""
    for move, count in (("stand", 1), ("turn_left", 3), ("turn_right", 3), ("turn_right", 3), ("turn_left", 3)):
        job = self.act(move, count, wait=True)
        if job["state"] != "done":
            raise BodyError(job.get("error") or f"{move} was {job['state']}")
    return {"jpeg": b"a wide picture", "shows": "the room from 85 degrees to the left to 85 to the right", "why": None}


def to_human(body) -> dict:
    """He looks, turns to them and looks at them. They sit where his cable was laid out, straight ahead."""
    time.sleep(2.5)
    note("he knows", "where his human is")
    was = now.get("heading", 0.0)
    try:
        body.act("step_in_place", min(5, max(2, round(abs(was) / 20))), wait=True)
    except BodyError as e:
        return {"found": True, "turned_deg": 0, "why": str(e)}
    now["heading"] = 0.0
    return {"found": True, "turned_deg": round(-was) or 26, "why": None}


def goes(body, goal: float) -> dict:
    """To so many centimetres in front of his place, in short walks as he does it. How far he is his legs tell."""
    def at() -> float:
        return body.teddyd.state()["tether"]["ahead_cm"]

    was, why = at(), None
    try:
        while not why and (n := min(5, round(abs(goal - at()) / 5))):
            job = body.act("walk_forward" if goal > at() else "walk_backward", n, wait=True)
            if job["state"] != "done":
                why = job.get("error") or f"the walk was {job['state']}"
    except BodyError as e:
        why = str(e)
    return {"there": not why, "walked_cm": abs(at() - was), "person": None, "why": why}


def up_to_human(body) -> dict:
    """They stand 110 cm from his place, so 40 are left until he is in front of them."""
    why = to_human(body)["why"]
    return {"there": False, "walked_cm": 0.0, "person": None, "why": why} if why else goes(body, 40.0)


def by_degrees(body, deg, quick=False) -> dict:
    """As many steps as the turn would take. His cable allows 120 degrees to each side."""
    was = now.get("heading", 0.0)

    def end(why=None) -> dict:
        return {"turned_deg": round(now.get("heading", 0.0) - was), "why": why}
    try:
        for _ in range(max(1, round(abs(deg) / 40))):
            if abs(now.get("heading", 0.0) + (step := deg / max(1, round(abs(deg) / 40)))) > 120:
                return end("my cable is laid out to this side, and further it does not reach")
            job = body.act("step_in_place", 2, wait=True)
            if job["state"] != "done":
                return end(job.get("error") or f"the turn was {job['state']}")
            now["heading"] = now.get("heading", 0.0) + step
    except BodyError as e:
        return end(str(e))
    return end()


def kicks_ball(what: str = "the ball") -> dict:
    """As abilities/kicking.py, without eyes: he looks, walks up to it, kicks and looks where it has gone."""
    time.sleep(3)
    for move, count in (("walk_forward", 3), ("kick_left_hard", 1)):
        if abilities.stopped():
            raise abilities.AbilityError("I was told to stop")
        job = BodyClient().act(move, count, wait=True)
        if job["state"] != "done":
            raise abilities.AbilityError(job.get("error") or f"{move} was {job['state']}")
    time.sleep(2.5)
    return {"kicked": what, "with_my": "left foot", "it_has_rolled": "about 60 cm"}


def lesson(name: str = "", again: bool = False) -> dict:
    """As abilities/teaching.py, with his own motors and words, and nobody's hands: they move his arms for 6 s, and what he
    does after them is one of his waves."""
    him, called = teaching.Turning(BodyClient()), teaching._spelled(name)
    teaching._told = told = []
    try:
        with teaching._after_the_last(him):
            him.rise()
            by_hand._loose(him)
            with robot_lock():
                teaching._says(teaching.BEGIN)
                for _ in range(40):
                    if abilities.stopped():
                        raise abilities.AbilityError("I was told to stop")
                    him.still_mine()
                    time.sleep(0.2)
            him.still_mine()
            teaching._says(teaching.MINE, teaching.TURN_S)
            time.sleep(1.5)  # the simulator
            BodyClient().act("wave_small", 1, wait=True)
            if teaching._told is not told:
                raise teaching.Ended("I was given something else to do")
    except (BodyError, teaching.Ended) as e:
        raise abilities.AbilityError(str(e)) from e
    teaching._told, called = None, teaching._spelled(told[-1]) if told else called
    nameless = not called or bool(teaching.ANY_ONE.fullmatch(called))
    return {"learned": "shown_1" if nameless else called, "seen": teaching.SEEN} | (
        {"but": teaching.ASKS} if nameless else {})


def taught() -> None:
    """What he has taught himself, as the program of his abilities offers it. He does only the kick, and learns from nobody."""
    Host._watch = lambda self, *a: lambda: None
    host = Host()
    host.load()
    host.can["kick_ball"]["run"], host.can["learn_move"]["run"] = kicks_ball, lesson
    names = teaching.name_move
    host.can["name_move"]["run"] = lambda name, move="": names(name) if teaching._told is not None and not move else (
        f"It is called {teaching._spelled(name)} now.")
    threading.Thread(target=host.serve, daemon=True).start()


def cameras() -> None:
    """Pictures of nothing in particular, from both of his cameras, and never the same one twice: he knows his place by the
    carpet (teddyd/place.py), and with four pictures in turn he took himself to be where he had been before."""
    rng = np.random.default_rng(2)
    head, table, n = EyeWriter("head", 640, 480), EyeWriter("desk", 640, 480), 0
    while True:
        some = np.repeat(np.repeat(rng.integers(60, 200, (30, 40, 3), np.uint8), 16, 0), 16, 1)
        head.write(some)
        if n % 10 == 0:
            table.write(some)
        n += 1
        time.sleep(1 / 12)


class Desk:
    """The desk camera takes six seconds to open."""

    class HomeError(Exception):
        pass

    def post(self, what, **kw):
        note("desk camera", f"{what} {kw}")
        return {}

    def get(self, what, **kw):
        time.sleep(6)
        note("desk camera", "it is open")


class Room:
    """What the microphone hears: the quiet, whoever talks, and himself (54 dB over the quiet, 111 ms late, 2026-12-23)."""

    def __init__(self) -> None:
        self.rng = np.random.default_rng(0)
        self.way = np.zeros(4800)  # from the loudspeaker to the microphone, both in his small body: straight,
        self.way[[0, 9, 23, 41, 58]] = 1.0, -0.4, 0.3, 0.2, -0.15  # off himself and the floor, and what the walls send back
        self.way += self.rng.normal(0, 1, 4800) * np.exp(-np.arange(4800) / 700) * 0.012
        self.loud = 5.0  # his own voice in it
        self.gain = 1.0  # of the microphone (17 dB)
        self.air: collections.deque = collections.deque([np.zeros(MIC_CHUNK)] * 5)  # on its way, 110 ms: 5 pieces and a half
        self.before = np.zeros(len(self.way) - 1 + 160)
        self.words = np.zeros(0)
        self.lock = threading.Lock()
        self.round_midnight: list[tuple[float, float]] = []

    def plays(self, piece: bytes) -> None:
        x = np.frombuffer(piece, np.int16).astype(np.float64)
        if abs(t := time.time() - MIDNIGHT) < 15:
            self.round_midnight.append((t, float(np.sqrt(np.mean(x ** 2)))))
        x = (np.tanh(0.35 * (x / 20_000 + 0.15)) - np.tanh(0.35 * 0.15)) / 0.35 * 20_000  # a small loudspeaker bends it
        with self.lock:
            self.air.append(x.reshape(-1, 3).mean(axis=1))

    def hears(self) -> bytes:
        with self.lock:
            far = self.air.popleft() if len(self.air) > 4 else np.zeros(MIC_CHUNK)
        x = np.concatenate((self.before, far))
        self.before = x[-len(self.before):]
        said, self.words = self.words[:MIC_CHUNK], self.words[MIC_CHUNK:]
        out = self.rng.normal(0, 21, MIC_CHUNK) + self.loud * np.convolve(x[:-160], self.way, "valid")
        out[:len(said)] += said
        return (self.gain * out).clip(-32768, 32767).astype(np.int16).tobytes()

    def says(self, pcm: np.ndarray) -> float:
        """Somebody talks, at a metre: about 35 dB over the quiet. Seconds that it takes."""
        x = pcm.astype(np.float64)
        self.words = x * 1200 / np.sqrt(np.mean(x ** 2))
        return len(x) / MIC_RATE


room, now, log_t0 = Room(), {}, time.monotonic()
events: list[tuple[float, str, str]] = []


def note(what: str, value: str = "") -> None:
    events.append((time.monotonic(), what, value))


mics: list = []


def mouth(self) -> None:
    """The sound card: takes 20 ms for the loudspeaker every 20 ms, and gives 20 ms from the microphone. One clock for both."""
    due = time.monotonic()
    self.starts += 1
    while True:
        self.failures = 0
        piece = self.next()
        self.given.append(piece)
        room.plays(piece)
        chunk = room.hears()
        for loop, on_chunk in mics:
            if loop.is_closed():
                return
            loop.call_soon_threadsafe(on_chunk, chunk)
        due += 0.02
        time.sleep(max(0.0, due - time.monotonic()))


async def open_mic(self) -> None:
    """The quiet above is what Teddy's microphone gives at 17 dB."""
    mic_gain(self.mic_db)
    self.louder = 10 ** ((audio.MIC_DB_MAX - self.mic_db) / 20)
    self.mic_starts = getattr(self, "mic_starts", 0) + 1


def mic_gain(db: int) -> bool:
    room.gain = 10 ** ((db - 17) / 20)
    return True


async def ears(self) -> None:
    mics.append((asyncio.get_running_loop(), self.on_chunk))
    await asyncio.sleep(1e6)


class Address:
    """Instead of the owner's account."""

    def __init__(self, url: str) -> None:
        self.url, self.route = url, None

    async def address(self) -> str:
        return self.url

    async def get_ready(self, promised=()) -> None:
        eleven.live_dir().mkdir(parents=True, exist_ok=True)
        for text in promised:  # as on him: the numbers are there before he is asked to count
            if not eleven.recorded(text):
                eleven.recording(text).write_bytes(await self.sound(text))

    async def sound(self, text: str) -> bytes:
        return (await asyncio.to_thread(recorded, text, "Daniel", 24_000)).tobytes()

    async def speak(self, text: str, speaker) -> None:
        note("says exactly", f"{text} (at {speaker.percent:.0f} %)")
        speaker.say(np.zeros(int(24_000 * 0.06 * len(text)), np.int16), 24_000)


def watch(cls, name: str, tell) -> None:
    old = getattr(cls, name)

    def new(self, *a, **k):
        tell(*a, **k)
        return old(self, *a, **k)
    setattr(cls, name, new)


def patch() -> None:
    models.binary = lambda name: None  # nobody's plan is used
    service.Mind.start = lambda self: None
    service.Audio._open_mic = open_mic
    service.Audio._read_mic = ears
    audio.mic_gain = mic_gain
    beside, forget = audio.Echo._beside, type(audio.Echo(collections.deque()).filter).forget

    def beside_(self):
        n, dry = len(self.given), self._dry
        piece = beside(self)
        if self._n > 200 and (self._dry != dry or n - len(self.given) != 1):
            note("out of step", f"{n} waited, {len(self.given)} left, dry {self._dry}")
        return piece

    def forget_(self):
        if getattr(self, "lessons", 0):
            note("forgets", f"after {self.lessons} lessons")
        forget(self)
    audio.Echo._beside = beside_
    type(audio.Echo(collections.deque()).filter).forget = forget_
    audio.Speaker.run = mouth
    service.Hub.serve = lambda self, path="": asyncio.sleep(1e6)
    service.Hub.read_along = read_along
    T = eleven.ElevenTalk
    watch(T, "says", lambda text: note("will say", text))
    watch(T, "heard", lambda text: note("heard", text))
    watch(T, "cut_off", lambda text=None: note("cut off"))
    watch(T, "call", lambda call_id, name, args: note("calls", f"{name}({', '.join(str(v) for v in (args or {}).values())})"))
    watch(T, "tell", lambda text, answer=True, more="", about="": note("is told", text[:2000 if LINES is STORIES else 150]))
    models.ask = looks
    BodyClient.look_around = around
    BodyClient.face, BodyClient.turn, old = to_human, by_degrees, BodyClient.now
    BodyClient.come, BodyClient.go_back = up_to_human, lambda self: goes(self, 0.0)
    BodyClient.now = lambda self: (s := old(self)) and replace(s, heading=now.get("heading", 0.0))
    film, keep = pictures.film, pictures.keep

    def filming(seconds, *a):
        now["looking"] = now.get("looking", 0) + 1
        t0 = time.monotonic()
        try:
            return film(seconds, *a)
        finally:
            now["looking"] -= 1
            note("films", f"{seconds} s took {time.monotonic() - t0:.1f} s")

    def keeps(*a):
        path = keep(*a)
        note("keeps", f"{path.name}{' and .mp4' if path.with_suffix('.mp4').exists() else ''}: {a[2][:60]}")
        return path
    pictures.film, pictures.keep = filming, keeps
    sys.modules[T.__mro__[1].__module__].desk = Desk()
    watch(hands.Hands, "show", lambda sign, in_s=0.0, words="": note("sign", f"{sign} in {in_s:.1f} s"))
    play = hands.Hands._play

    def played(self, name):
        took = play(self, name)
        note("gesture", f"{name} {took:.1f} s")
        return took
    hands.Hands._play = played
    watch(service.Hub, "stop_body", lambda why, latch=True: note("STOP", why))
    watch(service.Hub, "look_up", lambda up=True: None)
    watch(service.Hub, "_on_the_stroke", lambda promise: now.update(due=promise["due"]))
    watch(service.Hub, "_takes_picture", lambda: note("click", f"{time.time() - now.get('due', 0):+.2f} s from its time"))
    say = audio.Speaker.say

    def saying(self, pcm, rate=audio.OUT_RATE, percent=None):
        if percent is not None and len(pcm) > 2 * rate:
            note("counts", f"{len(pcm) / rate:.1f} s of it, at {percent:.0f} %, {time.time() - now.get('due', MIDNIGHT):+.2f} s from its time")
        elif time.monotonic() > self.until + 0.3 and percent is None:
            note("speaks")
        say(self, pcm, rate, percent)
    audio.Speaker.say = saying


spoken: collections.deque = collections.deque()  # (time, words so far) for the second pair of ears


async def read_along(self) -> None:
    """It needs a key, so here it knows what is said: every word 0.35 s after it was over, a full stop at the end, and 0.1 s
    later that somebody has paused."""
    needed_t = -1e9
    while True:
        await asyncio.sleep(0.02)
        if self.live.talk or self.engine.body_active():
            needed_t = time.monotonic()
        self.reading = time.monotonic() - needed_t < service.EARS_STAY_S
        if spoken and time.monotonic() > spoken[0][0]:
            _, words = spoken.popleft()
            if self.live.talk or self.engine.body_active():
                self.reads(words)
                if not spoken or len(spoken[0][1]) < len(words):
                    asyncio.get_running_loop().call_later(0.1, self.reads, words, True)


def recorded(line: str, voice: str, rate: int = MIC_RATE) -> np.ndarray:
    if sys.platform != "darwin":  # only to try this script
        t = np.arange(int(rate * 0.07 * len(line)))
        return (np.sin(t / 8) * 3000 * np.minimum(1, t / 3000) * (1 + np.sin(t / 700)) / 2).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        subprocess.run(["say", "-v", voice, "-o", f.name, "--file-format=WAVE", f"--data-format=LEI16@{rate}", line], check=True)
        raw = Path(f.name).read_bytes()
    x = np.frombuffer(raw[raw.index(b"data") + 8:][:len(raw) // 2 * 2], np.int16)
    loud = np.flatnonzero(np.abs(x) > 500)
    return x[max(0, loud[0] - rate // 20):loud[-1]]


def rings(hub) -> None:
    """The part of the mind's thread that speaks what is due."""
    mind = Mind(hub.remind)
    while True:
        memory().promised.wait(2)
        memory().promised.clear()
        mind.remind(time.time())


async def body(hub) -> None:
    """When do his servos move, and what does he do?"""
    last, moving_t, name, limp = None, 0.0, "", False
    while True:
        await asyncio.sleep(0.01)
        if not (s := hub.feed.latest(max_age=1.0)):
            continue
        if s.limp != limp:
            limp = s.limp
            note("servos off" if limp else "servos on")
        elif last is not None and s.goals != last and not limp:
            if time.monotonic() - moving_t > 0.7 or s.move != name:
                note("moves", s.move or "(by the way)")
            moving_t, name = time.monotonic(), s.move
        now["still"] = time.monotonic() - moving_t
        last = s.goals


async def ready(hub, when: str, end: float) -> None:
    """Until it is time for the next words."""
    what, _, late = when.partition("+")
    t0 = time.monotonic()
    if when == "asleep":
        while hub.voice != "off" and time.monotonic() < t0 + 40:
            await asyncio.sleep(0.1)
        return await asyncio.sleep(3)
    if when.startswith("at"):
        return await asyncio.sleep(max(0.0, MIDNIGHT + float(when[2:]) - time.time()))
    if when and not what:
        return await asyncio.sleep(max(0.0, end + float(late) - time.monotonic()))
    if what:
        kinds = {"talk": ("speaks",), "move": ("moves",), "walk": ("moves",)}[what]
        while time.monotonic() < t0 + (12 if what == "walk" else 8):
            await asyncio.sleep(0.02)
            if t := next((t for t, k, name in events if k in kinds and t > end - 0.2 and (what != "walk" or name.startswith("walk"))), None):
                return await asyncio.sleep(max(0.0, t + float(late) - time.monotonic()))
        return
    quiet = None
    while time.monotonic() < t0 + 90:
        await asyncio.sleep(0.05)
        s = hub.body_now()
        talk = hub.live.talk
        busy = hub.audio.talking or (s and s.busy) or now.get("still", 9) < 0.5 or now.get("looking") or \
            (talk and (talk.calls or talk.row[1] or talk.their_hand[0] is talk.request and talk.their_hand[1] in (
                "", games.NO_HAND) and time.monotonic() - end < 20))
        began = any(k in ("speaks", "calls", "moves") and t > end for t, k, _ in events)
        quiet = None if busy else quiet or time.monotonic()
        if quiet and time.monotonic() - quiet > 1.5 and (began or time.monotonic() - end > 7):
            return


async def evening() -> None:
    for text in vc.NOTES:
        memory().note(text)
    if LINES is TODAY:
        night()
    url = file.read_text().split()[0]
    sounds = {line: recorded(line, VOICES[n // 7 % 2]) for n, (line, _) in enumerate(LINES)}
    threading.Thread(target=cameras, daemon=True).start()
    if LINES in (KICKS, BACK, FIRST, GAMES, GAMES2, GAMES3, LESSON, LESSON2):
        taught()
    if LINES is BACK or LINES is FIRST:
        days_off()
    hub, loop = service.Hub(), asyncio.get_running_loop()
    hub.live._account = Address(url)
    teaching.say = lambda text: asyncio.run_coroutine_threadsafe(  # there is no voice.sock here
        hub.handle({"op": "say", "text": text}), loop).result(30)
    for topic in ("moved", "felt", "fell", "warn"):
        bus.subscribe(topic, on_event=lambda ev: note("his body", f"{ev.topic} {str(ev.data.get('text') or '')[:80]}"))
    tasks = [asyncio.create_task(hub.main()), asyncio.create_task(body(hub))]
    if LINES in (ALARMS, EVE, EVE2, EVE3, EVEPIC, FIRST, GAMES, GAMES2, GAMES3):
        threading.Thread(target=rings, args=(hub,), daemon=True).start()
    await asyncio.sleep(3)
    if LINES in (STEERS, BACK, FIRST, GAMES, GAMES2, GAMES3):  # ten steps are more than his cable allows, and so is the way to a third ball
        BodyClient().teddyd.call("tether", on=False)
    s = hub.body_now()
    print(f"his body: {'none' if s is None else f'tilt {s.tilt:.0f}, held {s.held}, latched {s.latched}, lying {s.lying}'}")
    end, rows = time.monotonic(), []
    for n, (line, when) in enumerate(LINES):
        await ready(hub, when, end)
        took, t0, words = room.says(sounds[line]), time.monotonic(), line.split()
        spoken.extend((t0 + took * (i + 1) / len(words) + 0.35, " ".join(words[:i + 1])) for i in range(len(words)))
        note(f'SOMEBODY{f" ({when})" if when else ""}', line)
        await asyncio.sleep(took)
        end = time.monotonic()
        rows.append((line, when, end, end + 999))
        if n:
            rows[n - 1] = (*rows[n - 1][:3], t0)
    await ready(hub, "", end)
    await asyncio.sleep(2)
    print(f"{'said to him':<52} {'heard':>6} {'acts':>6} {'speaks':>6} {'moves':>6}   (seconds after the last word)")
    for line, when, t, until in rows:
        def first(*kinds):
            return next((f"{e - t:6.2f}" for e, k, _ in events if k in kinds and t - 0.8 < e < until), "     -")
        print(f"{line + (f'  [{when}]' if when else ''):<52} {first('heard')} {first('calls', 'STOP')} {first('speaks')} {first('moves')}")
    print()
    for e, kind, value in events:
        print(f"{e - log_t0:7.2f}  {kind:<14} {value}")
    begins, quiet = [], 9
    for t, loud in room.round_midnight:  # where a word begins after a tenth of a second without any
        if loud > 300 and quiet >= 5:
            begins.append(f"{t:+.2f}")
        quiet = 0 if loud > 300 else quiet + 1
    if begins:
        print("\nwords of his round midnight begin at", " ".join(begins))
    print(f"\nwakes {hub.wakes}, state {json.dumps(hub.engine.status(), default=str)[:600]}")
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    if hub.live.talk:
        await hub.live.talk.close()


def teddyd() -> subprocess.Popen:
    """A Mac's pseudo-terminals know no baud rate of 1,000,000."""
    code = ("import serial, sys\n"
            "if sys.platform == 'darwin':\n"
            "    serial.Serial._set_special_baudrate = lambda self, rate: None\n"
            "from teddypi.teddyd.server import main\nmain()")
    how = ["--sim"] + ([] if "physics" in sys.argv[2:] else ["--puppet"])
    return subprocess.Popen([sys.executable, "-c", code, *how], stdout=open(RUN / "teddyd.log", "w"), stderr=subprocess.STDOUT,
                            start_new_session=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, filename=file.with_name("service.log"), filemode="w",
                        format="%(asctime)s.%(msecs)03d %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    patch()
    proc = teddyd()
    try:
        for _ in range(200):
            if (RUN / "teddyd.sock").exists() or proc.poll() is not None:
                break
            time.sleep(0.1)
        time.sleep(1.5)
        if proc.poll() is not None:
            raise SystemExit("teddyd did not start:\n" + (RUN / "teddyd.log").read_text()[-3000:])
        asyncio.run(evening())
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(8)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
        print("teddyd's log ends with:\n" + "".join((RUN / "teddyd.log").read_text().splitlines(True)[-5:]))


if __name__ == "__main__":
    main()
