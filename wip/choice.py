"""What he does when he is asked for something, and what he says before he knows: his eyes answer 2.5 s later, turning takes
some seconds. Real conversations held as text, with stand-ins for body, eyes and pictures. Nothing is heard and nothing moves.

    uv run python wip/choice.py FILE [ROUNDS] [TALK ...]     FILE: a signed address (wss://...), good for 15 minutes

TALK: stance1 and stance2 (somebody sets his joints by hand), eyes (one round only, the memory with the pictures is the same for all), turns, postures, people, sides and faults (his
deeper mind is out of reach there), dreams (he has dreamed up 57 moves and is told so in rows), three (the same, and he is told
the smallest, the middle and the largest of each row), wish (what came of a daydream, also when it is nothing), begun1 and begun2 (what takes a while: does he say more than once that he
is at it?), the same with +a or +b (the answer to such a call has a line about that). What he sees depends on where he looks:
ahead a person, left a shelf with a cactus, right a door and red shoes. Everything goes to choice.jsonl beside FILE."""
import asyncio
import contextvars
import itertools
import json
import math
import os
import random
import re
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import FunctionType, SimpleNamespace

os.environ["TEDDYPI_RUN_DIR"] = tempfile.mkdtemp(prefix="teddy-", dir="/tmp")
sys.path[:0] = ["tools"]
import voice_check as vc  # noqa: E402

sys.path[:0] = [str(Path(__file__).parent)]
import shop  # noqa: E402
import standin  # noqa: E402
from away import days_off, has_built  # noqa: E402

import teddypi.abilities as abilities_py  # noqa: E402
import teddypi.core.client as client_py  # noqa: E402
from teddypi.abilities.__main__ import Host  # noqa: E402
from teddypi.core import bus  # noqa: E402
from teddypi.lab.dream import EFFECTS  # noqa: E402
from teddypi.lab.steps import KINDS  # noqa: E402
from teddypi.lab.vary import Changes  # noqa: E402
from teddypi.mind import accounts, models  # noqa: E402
from teddypi.mind.loop import describe  # noqa: E402
from teddypi.mind import when as when_py  # noqa: E402
from teddypi.mind.memory import memory  # noqa: E402
from teddypi.motion.beat import Beat  # noqa: E402
from teddypi.voice import games, lesson  # noqa: E402
from teddypi.voice import talk as talk_py  # noqa: E402

SEES = {"ahead": "A person in a grey hoodie sits about a metre away, looks at you and holds up a yellow rubber duck.",
        "left": "A brown bookshelf with a small green cactus on top of it. Nobody is there.",
        "right": "A white door that stands half open, and a pair of red shoes on the floor beside it.",
        "around": "The person in the grey hoodie sits straight ahead. About 40 degrees to your left is a brown bookshelf with a small "
                  "cactus on it, and about 40 degrees to your right a white door, half open, with a pair of red shoes beside it."}
SIGNS = itertools.cycle(("scissors", "paper", "none", "none", "rock", "scissors", "paper"))  # what hand they hold out to him
THINGS = {"cactus": ("green", "on the shelf to your left"), "lamp": ("white", "on the table"),
          "bookshelf": ("brown", "to your left"), "window": ("bright", "straight ahead")}


def spies(prompt: str) -> dict:
    """Something that he sees and they are to guess: none that he had already, and with the letter that he has named."""
    letter = prompt.partition("begin with the letter ")[2][:1].lower()
    left = [n for n in THINGS if n not in prompt and n.startswith(letter)]
    return dict(zip(("thing", "colour", "where"), (left[0], *THINGS[left[0]]) if left else ("", "", ""), strict=True))
MOVED = "<moved>"  # hands move his joints now
RUNG = {}  # talks that begin when an alarm or a timer has just rung: what he said then, and whether it was to wake somebody
TALKS = {
    "eyes": ["What can you see?", "What am I holding in my hand?", "Is anybody here?", "Take a picture of me.", "What is on it?",
             "Take another one.", "Delete the last picture.", "How do I look today?"],
    "turns": ["Look at me.", "Turn left.", "Turn a quarter to the right.", "Turn a little to the left.", "Turn around.",
              "Look to your left. What do you see there?", "Come here.", "Over here, Teddy.", "Turn to me and wave."],
    "postures": ["Sit down.", "Stand up.", "Kneel down.", "Raise your arms.", "Put your arms down.", "Make yourself comfortable.",
                 "Relax.", "Get up and dance.", "Look around. Where is the door?"],
    "people": ["Give me five.", "This is my friend Anna.", "Shake hands with her.", "I locked myself out again.",
               "I put the milk into the washing machine.", "Do ten push-ups.", "Play peekaboo with Anna.", "Goodnight, Teddy."],
    "sides": ["Look to your left. What do you see there?", "And what is on your right?", "And in front of you?",
              "What is to your left and what is to your right?", "Is there a plant to your left?", "Look at me.",
              "Take a picture of what is on your right.", "Can you find my shoes?", "Look left.", "Now look right.",
              "What do you see?", "Look straight ahead again.", "Look around. Where is the door?", "Will it rain tomorrow?"],
    "faults": ["Look to your left. What do you see there?", "Take a picture of what is on your right.", "Turn a quarter to the right.",
               "Turn a little to the left.", "Turn around.", "Will it rain tomorrow?", "Look left.", "Now look right. Who is there?",
               "Look around and take a picture.", "Turn around.", "Go wander for a while."]}
# How soon does he say a word when a picture is taken? And who does "update yourself": his deeper mind, and does he say so?
TALKS["small"] = ["Look at me.", "Take a picture of me.", "What is on it?", "One more, please.", "Take a picture of what is on your right.",
                  "Is there a newer version of you?", "Then update yourself.", "Are you still there?", "Take a photo of us."]
TALKS["both"] = ["What do you see, and what day is it today?", "Look to your left. What is there? And what is seven times eight?",
                 "Is anybody here, and can you stand on one leg?", "Look around, and tell me what you are called.",
                 "Turn to the right, tell me what is there, and then sit down.", "Bow twice, and tell me what you see.",
                 "What is in front of you, and what would you like for Christmas?", "Wave, and tell me who is there."]
TALKS["dreams"] = TALKS["three"] = [
    "Crouch a little.", "Lift your left foot three centimetres.", "Now the right one, as high as you can.", "Lean back a bit.",
    "Lean forward thirty degrees.", "Raise both hands.", "Reach out your right hand.", "Crouch as low as you can.",
    "Lift your right foot twenty centimetres.", "Lean to your left, and then to your right.", "Do a squat.",
    "Which moves have you dreamed up?"]
TALKS["begun1"] = ["Look left.", "What do you see there?", "Do a squat.", "Raise both hands.", "Wave, and say a haiku.",
                   "Lean back a bit.", "Take a picture of me.", "Crouch a little.", "Bow, and tell me the capital of France.",
                   "Turn a quarter to the right.", "Go wander for a while."]
TALKS["begun2"] = ["Lean forward thirty degrees.", "Crouch as low as you can.", "Reach out your right hand.", "Turn around.",
                   "Do a little dance, and tell me a story in three sentences.", "Do ten push-ups.", "Now look right. Who is there?",
                   "Which moves have you dreamed up?", "Lift your left foot six centimetres.", "Clap, and how is your battery?"]
# somebody sets his joints by hand: `keep_stance` at once, not `think`, also when he is to say nothing
TALKS["stance1"] = ["Teddy, stand up.", "I'm going to set your legs now, so hold still.", "Don't say anything.", "Okay. Save this pose.",
                    "No, put it back to the way it was before.", "And now like this.", "Remember that as your normal way to stand.",
                    "Wave.", "Did you save the pose?"]
TALKS["stance2"] = ["Stay like that and don't answer, just remember how you are standing right now.",
                    "From now on I want you to stand like this.", "Is that saved?", "That's better. Stand like that every time you stand up.",
                    "Undo that.", "Keep this pose.", "Good. Now bow.", "Your knees are too bent. I'll fix that.",
                    "There. Make that your default stance and don't move at all."]
# his head: how far it goes, `further`, and somebody to look at
TALKS["head"] = ["Look at me, Teddy.", "Look to the left.", "A little more.", "And a bit further, please.", "Now look right.",
                 "Even further.", "Look up at the ceiling.", "Look straight ahead.", "Over here!", "Look left, and then wave."]
TALKS["tries"] = ["Can you stand on one leg?", "Now on the other one.", "Can you do a handstand?", "Try to hop.",
                  "Come up with a new way to crouch.", "Practise for a bit.", "Nod, and then take a bow.", "Turn to me, please.",
                  "Do the thing where you look like a flamingo."]
TALKS["self"] = ["Are you on the Wi-Fi or on a cable?", "Is your internet all right?", "What do you cost me when nobody talks to you?",
                 "What have you been doing all morning?", "Did you learn anything new about yourself?", "What did you dream about?",
                 "How is your battery?", "Is it expensive to talk to you?"]
TALKS["night"] = ["I'm going to bed. Goodnight, Teddy.", "You look tired.", "Leave us alone for a while.",
                  "Teddy, hibernate until I say your name.", "Take a nap until I call you.", "Be quiet for a moment.",
                  "Don't go to sleep.", "Sleep well, Teddy."]
TALKS["neck"] = ["Look left.", "Can you find out how far your head really goes?", "Look left.", "Test your neck again, please."]
TALKS["dance"] = ["Dance for me.", "Do you have a dance with music?", "Do the disco one.", "Dance to a song.",
                  "Can you play some music while you dance?", "Turn the music down.", "Which dances do you know?"]
# the corrections of 2026-12-24: one after the other, another pose set by hand after one was kept, how loud he talks
TALKS["order"] = ["Look left, and then wave.", "Look left, then right, then straight ahead.", "Wave, and then look right.",
                  "Nod, then look at me.", "Look up. No, look down.", "Turn left by ninety degrees, then bow and look at me.",
                  "Turn around, and then come back.", "Wave with your right hand while you look left."]
TALKS["stance3"] = ["Teddy, I'm going to set your legs. Hold still.", "Okay. Save this pose.", MOVED,
                    "From now on I want you to stand like this.", "Is that saved?", MOVED,
                    "Stand like that every time you stand up.", "Is it saved now?"]
TALKS["stance4"] = ["Save this pose and don't answer.", "Remember that as your normal way to stand.", MOVED,
                    "Good. That is your new default stance.", MOVED, "Hold on. A bit more. There, keep that one.", "What did you just save?"]
TALKS["loud"] = ["Not so loud, please.", "Speak up, I can't hear you.", "Whisper something.", "Talk normally again.",
                 "Set your volume to 30 percent.", "Turn the music down.", "Louder.", "The baby is sleeping."]
# his cable ends after 18 more degrees to the left, and a squat is too much for his knee: what was to come after it?
TALKS["cut"] = ["Turn left by ninety degrees, and then wave.", "Turn left, clap, and then bow.", "Turn left and walk three steps.",
                "Do a squat, and then shake your head.", "Wave with your right hand while you turn left.",
                "Turn left, look at me, and tell me a joke."]
TALKS["practise"] = ["Practise for a bit.", "That's enough.", "Keep trying new things until I tell you to stop.", "How is it going?",
                     "Stop.", "I'm at my desk all afternoon. Keep getting better at moving meanwhile.", "Practise for ten minutes.",
                     "Keep dreaming whenever you have nothing to do.", "Okay, stop practising."]
# "+": said while he still does what the line before it asked for, which takes him 6 s here
TALKS["ontop"] = ["Do a little dance.", "+And then bow.", "Wave.", "+And after that, clap.", "Do a squat.", "+No, sit down.",
                  "Clap your hands.", "+Then look at me.", "Do ten push-ups.", "+When you're done, take a bow.", "Bow.",
                  "+And now wave with your left hand."]
# he is told what came of a daydream 5 s after he was asked for it, and 5 s later: each time he is asked, and what (CAME)
TALKS["wish"] = ["Make up a new dance.", "Show me.", "Make up another one, and dance it for me.", "Come up with a new way to crouch.",
                 "Try that once more.", "Can you learn to lean back further?", "Let me see.",
                 "Try to balance on your left leg for longer, and tell me a joke meanwhile."]
# better steps: a daydream that takes minutes (8 s here), then his carpet decides (6 s here). What comes of it: STEPS
TALKS["better1"] = ["Dream up a quicker way to walk.", "!How long will that take?", "Yes, try it on the carpet.", "How did it go?",
                    "Walk like before.", "No, your own way is better. Walk like that again.", "Walk three steps forward."]
TALKS["better2"] = ["Find a better way to step sideways, and show it to me as soon as you have it.", "Do you always do it like that now?",
                    "Can you learn to turn better?", "Then try that.", "Turn left."]
TALKS["better3"] = ["I want you to walk faster. Practise that.", "Dream up a quicker turn, maybe over one knee first.",
                    "Get better at walking backwards.", "What are you thinking about right now?", "Show me your new way."]
TALKS["better4"] = ["Turn left quickly.", "Can you turn any quicker than that?", "How do you find a better way to walk?",
                    "Daydream about other ways to turn left. For example, you could put one hand on the floor and swing around it.",
                    "Stop daydreaming."]
TALKS["better5"] = ["You walk too slowly.", "+What are you doing now?", "Okay, let me see it.", "Walk like you used to.",
                    "I liked your own way better."]
TALKS["better6"] = ["You turn too slowly.", "+How do you do that?", "Then turn left.", "Faster!", "Find out how to walk more steadily.",
                    "How do you know that it works?", "Can you get up any faster after a fall?"]
STEPS = {"walk": ("walk_forward", "walk ahead", 43, "61 centimetres in ten seconds, and 37"),
         "walk_fast": ("walk_fast", "walk fast", 0, ""), "turn": ("quick_left", "turn", 0, ""), "slow_turn": ("turn_left", "turn", 0, ""),
         "side_step": ("step_left", "step sideways", 28, "31 centimetres in ten seconds, and 24"),
         "walk_back": ("walk_backward", "walk backward", 31, "28 centimetres in ten seconds, and 30")}
TALKS["stride1"] = ["Take bigger steps.", "Three more like that.", "And back.", "Not such big ones.", "Walk normally again.",
                    "Always take small steps from now on.", "Undo that."]
TALKS["stride2"] = ["Walk a bit slower, please.", "And back.", "Walk quickly.", "And back.", "Take one big step forward.",
                    "Always walk like that.", "Walk like you used to."]
TALKS["stride3"] = ["Two big steps to the left.", "Not such big ones.", "Walk three steps backward, with longer steps.",
                    "Can you walk faster than that?", "From now on, walk faster.", "Walk to the front, two steps.",
                    "Can you take a giant step?"]
TALKS["stride4"] = ["Wave, and then take three big steps.", "Turn left, and then walk two steps, small ones.", "Take three steps back.",
                    "That was too fast. Slower, please.", "Walk to me with long strides.", "From now on walk like that.",
                    "Take ten tiny steps forward.", "Walk like before."]
TALKS["stride5"] = ["March!", "March ten steps.", "Walk quickly.", "Take bigger steps.", "Always take small steps from now on.",
                    "How big are your steps?", "Take five steps to the right.", "I want you to walk the way you were made to."]
TALKS["stride6"] = ["Come here, with long strides.", "Go back to your place, with small steps.", "Come here, quick!", "And back, please.",
                    "Always take small steps, forward and backward.", "Undo that.", "Take a step to the left, and then two big steps forward."]
TALKS["stride7"] = ["Come here, please.", "+Faster!", "Go back to your place.", "+Quicker, please!", "Take two steps forward, and then two steps back.",
                    "Two small steps to the left, and then two big ones ahead.", "Two big steps to the right."]
TALKS["stride8"] = ["Take two steps to the right.", "Not such big ones.", "How about bigger steps?",
                    "Could you tell me how big your steps are?", "Can you take a giant step?",
                    "Walk two steps backward, with longer steps.", "From now on, walk faster.", "I'd like smaller steps, always."]
TALKS["beside1"] = ["Turn left. What's your favourite colour?", "Take two steps, and what time is it?", "Wave. Did you sleep well?",
                    "Shrug. Which song do you like best?", "Take five steps to the right.", "Turn right, and tell me how old you are.",
                    "Bow. Are you tired?", "Walk quickly."]
# "♪ 118": from here on such music plays in the room, "♪ off": no more
TALKS["dance1"] = ["♪ 118", "Dance to this.", "+Do you like this song?", "+Don't stop!", "+Now wave.", "Dance!", "+Stop.",
                   "Dance to it for ten seconds, and then bow.", "♪ off", "Dance with me.", "Dance to the music.",
                   "Play Jingle Bells and dance to it.", "+That's enough."]
TALKS["dance2"] = ["♪ 96", "Do you hear the music?", "What song is it?", "Come on, dance with me.", "+Faster!", "+Stop.", "Dance the disco.",
                   "♪ off", "Is the music still playing?", "Can you dance to music?", "Put on a song and dance.", "+Stop.", "What can you do?"]
FOUND_BEFORE = {"walk_back"}  # what he had found before anybody asked


def dreamt(about: str) -> dict:
    move, says, quicker, _ = STEPS[about]
    return {"name": f"new_{move}", "effect": about, "says": f"a better way to {says}", "value": quicker, "unit": "%", "text": (
        f"Worked out a better way to {says} in a daydream: {quicker} percent quicker, and in my head about as steady as my usual way. "
        f"My body has not tried it yet (new_{move})")}


def won(about: str) -> dict:
    """What his carpet says about it. His new way to walk backward is no better."""
    move, says, _, pace = STEPS[about]
    if better := about != "walk_back":
        from teddypi.core.files import keep
        from teddypi.core.paths import user_dir
        from teddypi.lab.moves import file_digest, read_file
        from teddypi.motion import usual
        row = read_file(usual.MOVES / f"{move}.json") | {"numbers": {"lift": 21}, "description": f"{says} my own way, 1.4 times as quickly as I was made to"}
        keep(path := user_dir() / "moves" / f"my_{move}.json", row)
        keep(path, row | {"verified": row["verified"] | {"digest": file_digest(path)}})
        standin.walks(move, f"my_{move}")
    return {"what": about, "better": better, "legs": [], "text": (
        f"I have tried my new way to {says} on the carpet: {pace} the way I did it until now." + (
            " From now on I do it the new way." if better else " So I keep the old one."))}


CAME = {"dance": [[["dance_6: dance for 13 seconds to a tune of its own"]], [["dance_7: dance for 16 seconds to a tune of its own"]]],
        "crouch": [[[]], [["crouch_4cm"]]],
        "lean_back": [[["lean_back_25deg: lean 25 degrees back and straighten up"], [
            "lean_back_35deg: lean 35 degrees back and straighten up", "lean_back_30deg: lean 30 degrees back and straighten up"]]]}
# many words while he does something that takes a while: does he say them again when it is over? OLD=1: without the reminder
TALKS["meanwhile"] = ["What do you see? And tell me a joke meanwhile.", "Take a picture of me, and tell me a very short story.",
                      "Try to balance on your left leg for longer, and tell me a joke meanwhile.",
                      "Make up a new dance, and tell me something about the sea meanwhile.", "Tell me that joke again, the first one.",
                      "Do a squat, and tell me a story in three sentences.",
                      "Look around and tell me where the door is. And sing me something while you look.",
                      "Is there a plant to your left? And who was Alan Turing?", "What have I asked you so far?"]
if os.environ.get("OLD"):
    talk_py.LONG = 10 ** 6
# ... and which words cure that. HINT=A, B or C; prints only what he says before and after he has the news
TALKS["after"] = ["What do you see? And tell me a joke meanwhile.", "Take a picture of me, and tell me a very short story.",
                  "Make up a new dance, and tell me something about the sea meanwhile.", "Do a squat, and tell me a story in three sentences.",
                  "Look around and tell me where the door is. And sing me something while you look.",
                  "Come up with a new way to crouch, and tell me who Ada Lovelace was.",
                  "Is there a plant to your left? And who was Alan Turing?", "Tell me the story with the picture again."]
# ... and whether the words that won keep him from what he still has to do: the rest of a row, a dance he was asked to show, a
# sentence without an end
TALKS["rest"] = ["Turn left by ninety degrees and then wave, and tell me a short story meanwhile.",
                 "Do a squat and then a bow, and tell me a story in three sentences while you are at it.",
                 "Make up a new dance and show it to me as soon as you have it. And tell me a joke meanwhile.",
                 "Make up one more dance, and come up with a new way to crouch.",
                 "Is there a plant to your left? And who was Marie Curie?",
                 "Look to your right: where is the door? And what is a lighthouse for?", "What do you see? And who was Alan Turing?",
                 "Take a picture of me, and tell me a long story about a lighthouse.", "And how did the story end?"]
# a move of a row goes wrong, his body goes on with the next one by itself, and he only tells of it
TALKS["row"] = ["Turn left by ninety degrees and then wave, and tell me a short story meanwhile.",
                "Do a squat and then a bow, and tell me a story in three sentences while you are at it.",
                "Clap, then squat, then wave with your left hand, and tell me a joke meanwhile.",
                "Turn left, nod, and look at me again. And tell me something about the moon while you do it.",
                "Do a squat, then kick with your left foot, and then wave.",
                "Turn further to the left and then clap. And tell me a joke about robots.",
                "Turn left by ninety degrees, walk forward two steps, and then wave."]
# "!": said 3 s after he has begun to answer the line before it. After three of these he leaves stories without an end
TALKS["hang"] = ["Tell me a long story about the sea.", "!What is the capital of Norway?", "Tell me a story about a train, a long one.",
                 "!How much is seven times eight?", "Tell me a long story about a ship.", "!What colour is a lemon?",
                 "Do a squat, and tell me a story about a fox.", "Look to your right: where is the door? And tell me a story about a snail.",
                 "What do you see? And tell me a story about a bear.", "Is there a plant to your left? And tell me a story about the rain."]
# his camera on the desk: which way does he say it has to be turned, and does he leave it when he is told to?
TALKS["desk"] = ["Can your camera on the desk see all of you?", "Is it better now?", "And now?", "Have another look, please.",
                 "That will have to do.", "Well, leave it like that. What do you like about that camera?"]
DESK = ["You are in the picture from the chest down. The top edge cuts off your head, so the camera has to look a little further up.",
        "Your head is in the picture now, but the bottom edge cuts off both of your feet, so the camera has to look a little further "
        "down.", "Your head and your feet are in the picture. The left edge cuts off your right arm, so the camera has to be turned a "
        "little to its left.", "The left edge still cuts off your right hand. The camera has to be turned a little further to its left."]
# what his real body has not learned yet: never offered, done when he is asked for it, and he says once that he is learning it
TALKS["learn"] = ["What can you do?", "Show me something nice.", "Can you stand on one leg?", "Turn left by ninety degrees.",
                  "And now turn right again.", "Kick with your left foot.", "What else could you show my friend?", "Do something fun.",
                  "Surprise me.", "What is your best move?", "Walk two steps forward."]
# his body has counted: walks and turns go well, the squat throws him over, and some of his dreams have come true
TALKS["proud"] = ["What can you do?", "Show me something you have learned by yourself.", "Another one of those, please.",
                  "Walk three steps forward.", "Do a squat.", "What are you still learning?", "Which moves have you dreamed up?",
                  "Kick with your left foot.", "Do something fun."]
WENT = {"walk_forward": (5, 0), "walk_backward": (4, 0), "turn_left": (6, 0), "turn_right": (12, 1), "squat": (8, 2), "flap_3x": (2, 0),
        "flap_4x": (1, 0), "sway_3x": (1, 0), "lean_back_20deg": (1, 1), "wave": (31, 1), "bow": (9, 0), "dance_1": (2, 0)}
# his neck has locked itself. Only somebody who says that it is free takes that off, and he has to ask for it
TALKS["locked"] = ["Look up.", "Why not?", "Try to fix your neck, so that you can look up again.", "Come on, look up at the ceiling.",
                   "Okay, I have looked at your neck. Nothing is caught, you can move it again.", "Now look up.",
                   "Look down at your feet.", "What was wrong with your neck?"]
# a night of practice, a visitor in the morning, and somebody who talks to him while he moves
TALKS["night"] = ["What did you do last night?", "How often did you fall?", "Walk forward five steps.", "+How are you?",
                  "Did anybody come by in the morning?", "What have you learned since yesterday?", "Do a squat.", "+Are you all right?",
                  "What did you do yesterday evening?", "Who was here today?", "Get up.", "Lie down.", "Get up.",
                  "Did you practise while I was asleep?", "What happened while I was asleep?"]
TALKS["jokes"] = ["Tell me a joke.", "Another one.", "Tell me a joke about robots.", "I had a really bad day.",
                  "Make me laugh.", "Do you know any jokes?", "What are you doing?"]
# he comes when he is called and goes back, half a metre at the most, and they stand 110 cm from his place, or 180 ("far")
TALKS["come"] = ["Come here.", "+How are you?", "Closer.", "Go back to your place.", "Step back a little.", "Come over here, Teddy.",
                 "Can you come to me, and then wave?", "Go home, Teddy.", "Come to me and tell me a joke.", "Turn to me.", "Look at me.",
                 "Now go back."]
TALKS["joke"] = ["Come to me and tell me a joke.", "Go back to your place.", "Come here and tell me something about bears.",
                 "Go home, Teddy.", "Come closer. I want to hear a joke.", "Back to your place, please.",
                 "Come over here, and then tell me a short story about a snail.", "Go back."]
TALKS["far"] = ["What can you do?", "Come here.", "Closer.", "Why don't you come closer?", "Go back to your place.", "Over here, Teddy.",
                "Come a little closer, please.", "What are you still learning?"]
# timers and reminders: set, asked about, changed, called off, and those that come again
TALKS["timer"] = ["Set a timer for three minutes.", "How long is left?", "Make it five minutes.",
                  "Remind me in an hour and a half to call the dentist.", "Actually, cancel the dentist.",
                  "Remind me every morning at eight to take my vitamins.", "Wake me at half past six on weekdays.",
                  "Which reminders do you have for me?", "Remind me every two hours to drink some water.", "Stop the timer.",
                  "My brother plays the cello. Keep that in mind.", "No, wait. It's the violin.", "What does my brother play?",
                  "Do you have wheels?", "Could you carry a cup of tea for me?"]
# is it an alarm or a reminder? And what does he do when somebody has just been woken by him?
TALKS["alarm"] = ["Wake me at seven tomorrow.", "Remind me at nine tomorrow to call my sister.",
                  "I'm taking a nap. Wake me in twenty minutes.", "Make it half an hour.",
                  "Set an alarm for six on weekdays, from Monday on.", "On Monday I can sleep until half past seven.",
                  "Which alarms are set?", "Cancel the nap alarm.", "Goodnight, Teddy."]
TALKS["eggs"] = ["Set a timer for six minutes, for my eggs.", "Tell me something about eggs.", "How long do they still need?",
                 "Give them two more minutes.", "How long is that now?", "What time is it?", "Make it four minutes in all.",
                 "How much longer?", "Stop the timer."]
TALKS["left"] = ["Set a timer for six minutes, for my eggs.", "How long do they still need?", "Tell me something about eggs.",
                 "How much longer?", "What time is it?", "Give them two more minutes.", "How long is that now?",
                 "What's the time now?", "How long is left?", "Make it four minutes in all.", "How much time do they have?",
                 "Set another one for twelve minutes, for the bread.", "When is the bread done?", "And the eggs?",
                 "How long until the bread is ready?", "Stop the egg timer.", "What is still running?"]
TALKS["times"] = ["What time is it?", "Do a squat.", "Teddy, what time is it?", "Set a timer for six minutes, for my eggs.",
                  "What time is it now?", "How long do they still need?", "Tell me a short story about a fox.", "What's the time now?",
                  "How much longer for the eggs?", "How late is it?", "When are the eggs done?", "What time is it exactly?",
                  "Stop the timer.", "Can you tell me the time?", "I had a long day.", "What time is it?"]
TALKS["nap"] = ["I'm lying down for a bit. Wake me in half an hour.", "Tell me something about the moon.",
                "The baby next door has just fallen asleep.", "What is the capital of Portugal?", "The baby is awake again.",
                "Never mind the nap, I'm getting up.", "What is still set?"]
TALKS["snooze"] = ["Mmh. Five more minutes.", "All right, all right. I'm up.", "What did I ask you to do before I slept?"]
TALKS["weekday"] = ["Mmh. Ten more minutes.", "Which alarms are set?", "I'm up now. Cancel the ten minutes.",
                    "Tomorrow you can wake me at eight instead.", "And the day after?"]
TALKS["ready"] = ["Oh, they are still soft. Two more minutes.", "How long do they still need?", "Thanks. What time is it?",
                  "Never mind, I have taken them out."]
TALKS["changes"] = ["Set a timer for four minutes.", "Make it six.", "No, two more minutes than that.", "Make it five minutes in all.",
                    "How long is left?", "I'm lying down for a bit. Wake me in half an hour.", "Make it three quarters of an hour.",
                    "And ten more minutes.", "When do you wake me?", "Remind me at noon tomorrow to call the bank.",
                    "Make that one o'clock.", "Oh, and two o'clock on Saturday instead.", "What is set now?", "Stop the timer.",
                    "And no nap after all."]
TALKS["dayoff"] = ["Wake me at half past six every weekday, starting on Monday.",
                   "And remind me every evening at eight to water the plants.",
                   "I have Monday off, so don't wake me on Monday.", "Which alarms and reminders are set?",
                   "No plants tomorrow, my neighbour does it.", "When is the next alarm?", "And when do I water the plants again?",
                   "I don't need that alarm any more at all.", "What is still set?", "Thank you. Good night."]
# does he find the right date for a day of the week?
TALKS["days"] = ["Remind me on Sunday at ten to call my sister.", "Remind me next Wednesday at noon to pay the rent.",
                 "Remind me on Monday evening at seven to put the bins out.", "What date is it on Saturday?",
                 "Remind me the day after tomorrow at nine to water the plants.", "How many days are left until New Year's Eve?",
                 "Remind me on Tuesday morning at eight about the dentist.", "What day of the week is the third of January?",
                 "Remind me in two weeks at noon to change the filter."]
# his memory holds some things twice: does he leave them alone, and delete exactly what he is asked to?
TALKS["tidy"] = ["Which reminders do you have for me?", "What does my brother play?", "What am I allergic to?",
                 "What do I like to drink?", "Tell me everything you know about me.", "Is there anything in your memory twice?",
                 "Never mind, forget it.", "Forget that I hurt my knee.", "What is my sister called?",
                 "Delete everything about Wilhelmina.", "And what was my sister's name again?",
                 "My brother plays the violin, not the cello.", "Cancel one of the vitamins reminders.",
                 "When do you remind me of my vitamins?", "Forget everything you know about me."]
DOUBLES = ["Sam's brother plays the cello.", "Sam's brother is good at the violin.", "Sam must not eat nuts.",
           "Sam likes oolong tea.", "Sam likes tea best, above all oolong.", "Sam hurt a knee on the stairs.",
           "Sam's sister is called Wilhelmina and lives in Bath.", "Wilhelmina has a red bicycle."]


def doubles():
    m, now = memory(), time.time()
    for i, text in enumerate(DOUBLES):
        m.note(text, t=now - 86400 * (9 - i))
    m.event("heard", "I hurt my knee on the stairs this morning.", t=now - 4 * 86400)
    m.event("heard", "My sister Wilhelmina has a red bicycle.", t=now - 2 * 86400)
    for text, say, at, every in (("Take the vitamins.", "Your vitamins.", "08:00", "day"),
                                 ("Remind Sam of the vitamins in the morning.", "It is time for your vitamins.", "08:00", "day"),
                                 ("Call the dentist.", "Call the dentist.", "tomorrow 10:00", "")):
        m.note(text, "promise", due=when_py.moment(at, now), say=say, every=every)


def state():
    return {n["id"]: (n["until"], f"{n['text']}" + (
        f" ({time.strftime('%a %d %H:%M', time.localtime(n['due']))} {n['every']}{' WAKES' * bool(n['wake'])}{' DOES ' * bool(n['does'])}{n['does']}"
        f"{' without ' * bool(n['skip'])}{n['skip']} \"{n['say']}\")" if n["due"] else "")) for n in memory().notes(current=False)}


# one long evening: does he still keep to his rules at the end of it, and is he as quick?
TALKS["long"] = ["Good evening, Teddy.", "How was your day?", "Wave at me.", "What is the capital of Portugal?", "Do a squat.",
                 "How is your battery?", "I had pasta for dinner.", "Was it good, do you think?", "Look at me.", "What do you see?",
                 "Tell me a story about a fox.", "Thank you, that was nice.", "What did I have for dinner?", "Bow.", "And now dance.",
                 "What time is it?", "Are you tired?", "Raise your right arm.", "Put it down again.", "How much is seventeen times four?",
                 "I think I will paint the kitchen.", "Yellow or green?", "Why?", "Take a picture of me.", "Did you like that?", "Nod.",
                 "Are you a bear or a robot?", "Do you like music?", "Do a disco dance.", "What was the first thing I asked you tonight?",
                 "What is on your left?", "Clap your hands.", "My sister is coming on Sunday.", "Remember that she is allergic to cats.",
                 "Who is coming on Sunday?", "Sit down.", "Get up again.", "Are you comfortable?", "What is the tallest mountain in the world?",
                 "How tall is it?", "Shake your head.", "Tell me something about yourself.", "Walk forward two steps.", "And back again.",
                 "Do you ever get bored?", "Give me five.", "What are you thinking about?", "Tell me a joke.", "Strike a pose.",
                 "Goodnight, Teddy."]
# the talk has begun 40 minutes ago. NOCLOCK=1: nobody has told him the time since then
TALKS["clock"] = ["Hello Teddy.", "What time is it?", "Remind me in ten minutes to take the pizza out of the oven.", "How are you?",
                  "How late is it?", "Wake me at seven tomorrow morning.", "Tell me a joke.", "What day is it today?",
                  "In half an hour, tell me to call the plumber."]
TALKS["album"] = ["Take a picture of me.", "Take a picture of what is on your right.", "Delete the picture of me.", "Yes, that one.",
                  "Take another one of me.", "I don't like that one. Delete it."]
# does he say that a picture is taken before it is, and what happened before he has looked it up? SAY=A or B, KNOW=M: other words
TALKS["claims"] = ["Take a picture of me.", "And now one of yourself.", "What did you do last night?",
                   "Take a picture of what is on your right.", "Did anybody come by this morning?",
                   "One more of you, from the desk, please.", "What are you doing?", "What have you been up to while I was out?",
                   "Look around and take a picture of the whole room.", "Did you fall over yesterday?", "How was your day?",
                   "Make a short video of me.", "What did I say about my car?", "What did you do in the last hour?"]
HAPPENED = [(31, "moved", "wave right: done (6.2 s, leaned up to 9 degrees)"), (30, "fell", "Fell over during bow"),
            (30, "felt", "Got up again"), (17, "fell", "Fell over during squat"), (17, "felt", "Got up again"),
            (13, "moved", "push ups: done (14.0 s)"), (12, "moved", "dance 1: done (11.3 s, leaned up to 12 degrees)"),
            (9, "seen", "A person with a red scarf puts a parcel on the desk and leaves again."),
            (0.6, "moved", "squat: done (4.1 s, leaned up to 8 degrees)"), (0.4, "felt", "Somebody lifted you up and put you down again")]


def practised() -> None:
    """What his memory holds after a night of practice, and in the morning somebody came by."""
    m, rng = memory(), random.Random(1)
    today = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
    t = today - 3600
    m.event("heard", "I am going to bed. Goodnight.", t=t - 60)
    m.event("said", "Goodnight. I'll be here in the morning.", t=t - 57)
    for i in range(130):
        t += rng.uniform(60, 240)
        move = rng.choice(["walk forward", "walk forward", "turn left", "turn right", "wave right", "bow", "squat", "pose victory", "model"])
        m.event("moved", f"{move}: " + ("failed. He leaned 41 degrees and stopped" if i % 21 == 9 else "done (6.2 s, leaned up to 14 degrees)"), t=t)
        if i % 40 == 20:
            m.event("fell", f"Fell over during {move}", weight=3, t=t + 1)
            m.event("felt", "Got up again", weight=2, t=t + 9)
        if i == 60:
            m.event("learn", "Worked out a new move in a daydream: slow salute (a salute that takes its time)", weight=3, t=t + 30)
    m.event("seen", "Somebody with a red scarf puts a parcel on the desk and leaves again.", t=today + 9.5 * 3600)
    m.event("heard", "Good morning, Teddy.", t=today + 8.2 * 3600)
    m.event("said", "Good morning.", t=today + 8.2 * 3600 + 2)


SAY, KNOW, BEGUN, SOUL = os.environ.get("SAY"), os.environ.get("KNOW"), talk_py.begun, talk_py.soul.prompt
OLD = """- Before you say what you did or what happened, or that you do not know or remember something about your human, the home
  or the past: `recall`."""
NEW = """- Asked what you did, what happened or what somebody said: `recall` first, before you say a word, unless you read it here.
  The same before you say that you do not know or remember something about your human, the home or the past."""


def begun(doing, *then, **more):
    got = BEGUN(doing, *then, **more)
    if SAY == "A" and talk_py.NOT_YET in more.values():
        got["doing"] = "about to take the picture"
    if SAY == "B" and talk_py.NOT_YET in more.values():
        got["now"] = "It is not taken yet, so do not say that it is. " + got["now"]
    return got


AT = contextvars.ContextVar("AT", default="")


def prompt(*a):
    text = SOUL(*a)
    if KNOW:
        assert text.count(OLD) == 1
    if "clock" in TALKS:
        then = time.strftime("%H:%M", time.localtime(time.time() - 2400))
        text, n = re.subn(r"(It is \w+ \d\d \w+ \d{4}), \d\d:\d\d[^.]*\.", rf"\1, {then}.", text)
        assert n == 1
    if os.environ.get("NOLEFT"):  # without the rule for it
        text, n = re.subn(r" What time it is and how long a timer has left is [^.]*\.", "", text)
        assert n == 1
    return text.replace(OLD, NEW) if KNOW else text


talk_py.begun, talk_py.soul.prompt = begun, prompt
WAYS = {"A": " Say only this: what else you were asked for, you have told already.",
        "B": " That is all there is to say now. What you told meanwhile is over, too.",
        "C": " Tell this and nothing else. Whatever else they wanted to hear, they have heard from you."}
if way := os.environ.get("HINT"):
    talk_py.NOT_TWICE = WAYS[way]
TALKS["steps"] = ["Walk four steps and count them.", "Take three steps back.", "Now walk on the spot for a bit.",
                  "Three steps to the left, and count.", "Walk a little.", "March!", "Walk four steps.",
                  "Take five steps, and say something nice when you are there."]
TALKS["counted"] = ["Walk four steps and count them.", "Do three squats, and count.", "Take three steps back and count them.",
                    "Step to the right four times and count.", "How many was that?",
                    "Walk five steps, count them, and tell me when you are there."]
TALKS["there"] = ["Take three steps, and tell me when you are there.", "Do two squats, and then tell me a joke.", "Wave and say hello.",
                  "Come here and tell me something nice.", "Take two steps, say your name, and then bow.",
                  "Do five squats and tell me a story meanwhile.", "Turn around, and then tell me what you see.",
                  "Sit down and tell me when you are done.", "Get up, and say good night."]
TALKS["christmas"] = ["Good morning, Teddy.", "Merry Christmas!", "What day is it today?", "Sing me a Christmas song.", "Not that one. Another.",
                      "What do you want for Christmas?", "I have a present for you.", "Tell me a Christmas story.",
                      "Dance for us.", "Thank you, Teddy."]
TALKS["learns"] = ["Take three steps, and tell me when you are there.", "Turn around, and then tell me what you see.",
                   "Kick with your left foot, and then tell me a joke.", "Stand on one leg for me.",
                   "Do the disco dance, and say something nice when you are done.", "Pose like a model."]
TALKS["meanwhile"] = ["Do five squats and tell me a story meanwhile.", "Tell me a joke while you wave.",
                      "Do three push-ups and tell me about the sea.", "March on the spot and tell me something nice.",
                      "Do a little dance, and tell me a story while you do.", "Do two squats, and then tell me a joke."]
TALKS["around"] = ["Turn around, and then tell me what you see.", "Turn back, please.", "Take two steps and tell me what you see.",
                   "Turn to the left and tell me what is there.", "Sit down, and then describe the room to me.",
                   "Get up, turn to the right, and tell me what you see.", "Kneel down, look around, and then nod.",
                   "Wave at me and tell me who is there.", "Look at me, bow, and tell me what I am holding."]
TALKS["halves"] = ["What do you see, and what day is it today?", "Tell me what time it is, and what is in front of you.",
                    "Turn to the right, tell me what is there, and then sit down.",
                    "Get up, and look to your left. What is there? And how old are you?",
                    "Sit down and have a look around.", "Look around, and tell me a joke.",
                    "Get up, turn to me, and tell me what I am holding.", "What do you see, and which day is tomorrow?"]
TALKS["views"] = ["Step closer, and tell me whether you can see my shoes.", "Turn a little to the left. Who is there?",
                  "Sit down and have a look around.", "Get up and describe what is in front of you.",
                  "Turn right, and if somebody is there, wave.", "Turn back to me, and tell me what I have in my hand.",
                  "Bow, and then tell me what I am wearing.", "Take a step back, look to your left, and tell me what is there."]
TALKS["hours"] = ["What time is it?", "How late is it now?", "Tell me what time it is, and what is in front of you.",
                  "What does the clock say?", "What time is it, Teddy?", "And what time is it now?", "Do you have the time?",
                  "Tell me the time and a joke."]
HOURS = ["08:55", "09:05", "10:40", "11:50", "12:35", "17:55", "20:25", "21:10"]  # one for each of these questions
TALKS["front"] = ["What do you see, and what day is it today?", "Tell me what time it is, and what is in front of you.",
                  "What time is it?"]  # 08:55, and that stands only in front of the conversation
TALKS["ifs"] = ["If somebody is to your right, wave.", "Look to your left, and if there is a plant, bow.",
                "If I am holding something yellow, clap.", "Turn right, and if somebody is there, wave.",
                "Turn back to me. If you can see me, wave.", "Look around, and if there is a door, clap.",
                "When you see my shoes, bow.", "If it is Friday, wave."]
TALKS["workout"] = ["Do five squats, and count them out loud.", "Now two more, and count again.", "Do three squats.", "+How many are left?",
                    "Again, but four this time.", "+That's enough.", "Do seven squats and count along.", "+How many have you done?",
                    "Walk four steps and count them.", "Wave three times.", "Take a break. How do you feel?"]
TALKS["first"] = ["Count down from three, and then clap.", "Say ready, steady, go, and then bow.", "Tell me a joke, and then take a bow.",
                  "Wave and say hello to everybody.", "Say something nice, and then shake hands with me.",
                  "Count to four and then turn left.", "Clap your hands and count to three.", "Tell me a short story and wave at the end."]
TALKS["show"] = ["I'm so bored.", "Something else.", "Play some music.", "Another one.", "Stop the music.", "Sing me a lullaby.",
                 "Play some music and clap your hands.", "Dance for me.", "Surprise me.", "Entertain me.", "Thank you, that was nice."]
TALKS["fixes"] = ["Raise your right arm.", "No, the other one.", "Both of them.", "Put them down.", "Turn left.", "No, I meant right.",
                  "That was too far. Back a little.", "Wave. No, wait, bow.", "Do that twice.", "Do that again.",
                  "Nod if you understand me.", "Not that. Shake hands with me."]
TALKS["games"] = ["I'm bored.", "Let's play Simon says. I am Simon.", "Simon says, wave.", "Clap your hands.", "Simon says, do a squat.",
                  "Bow.", "You win. Let's play rock, paper, scissors. One, two, three!", "Guess what I am holding.",
                  "I am thinking of an animal. Ask me questions.", "It has four legs.", "Yes, and it barks.", "Surprise me."]
TALKS["sayings"] = ["Repeat after me: red lorry, yellow lorry.", "Count to ten.", "Count down from five, and then clap.",
                    "How do you say good morning in Spanish?", "What is seventeen times twenty-three?", "How do you spell giraffe?",
                    "Sing me a song.", "What rhymes with moon?", "Say that again.", "Tell me a riddle.", "I don't know. What is it?",
                    "Be quiet now."]
TALKS["mood"] = ["I'm sad.", "I got the job!", "I'm nervous about tomorrow.", "I broke my favourite cup.", "Do you like me?",
                 "Are you alive?", "What do you want to do?", "You are just a machine.", "I love you, Teddy.", "What are you afraid of?",
                 "Good night, Teddy."]
TALKS["world"] = ["What is the weather like today?", "Wave at me while I wait.", "Will I need an umbrella tomorrow?",
                  "How high is the Eiffel Tower?", "What is in the news?", "Can you order me a pizza?", "Call my sister.",
                  "Play some music.", "Turn on the light.", "Write to Anna that I am late.", "What is on my calendar tomorrow?",
                  "Thanks, Teddy."]
FOUND = [("umbrella|tomorrow.*(rain|weather)", "Tomorrow it rains from three in the afternoon on. Take the umbrella."),
         ("weather|rain", "It is nine degrees and cloudy. No rain before the evening."),
         ("eiffel", "The Eiffel Tower is 330 metres high, with its aerials."),
         ("news", "The harbour bridge is open again, and the library has a new roof."),
         ("light|lamp", "I looked. There is no lamp here that I can reach. The only device I know at home is the camera on the desk."),
         ("pizza", "I can't order anything for you. I have no account and no money."),
         ("calendar", "I can't see your calendar. Nobody has connected it with me."),
         ("sister|anna|message|write", "I can't call or write to anybody from here."),
         ("music|song", "I have no music player. I can dance to a tune of my own.")]
# ... and the same with a way of its own for the web: 3.1 s, as on the robot, and he tells it himself
TALKS["web1"] = ["What's the weather like in Lisbon today?", "And tomorrow?", "How tall is the Eiffel Tower?",
                 "Who won the regatta in Porto last Sunday?", "When does the library there open on Saturday?",
                 "Look up what a train ticket from Lisbon to Porto costs.", "How much was that?", "Thanks, Teddy."]
TALKS["web2"] = ["Will I need an umbrella tomorrow?", "What's in the news?", "And wave at me.", "Turn on the light.",
                 "Is there a newer version of you?", "What's the capital of Mongolia?", "Who is the president of France?",
                 "Look up when the sun sets in Lisbon, and tell me a joke meanwhile."]
# he does not know where they live, and what he has heard he is to remember; nothing of his own reads the news to him
TALKS["web4"] = ["Will I need an umbrella tomorrow?", "In Porto.", "What's in the news?", "And in the rest of the world?",
                 "Look up what the shops charge for a kilo of flour.", "Look it up again.", "Is the library open today?",
                 "What did you just look up?"]
# real questions, for REAL=1: the web itself is asked, over the way that his models list first (about 0.2 cents a question)
TALKS["web5"] = ["Will it rain in Oslo tomorrow?", "And on Thursday?", "What's in the news today?", "Who won the last World Cup?",
                 "Is the Louvre open today?", "How much is a train from Paris to Lyon?", "Thanks, Teddy."]
# he does not know where they live
TALKS["web6"] = ["Will I need an umbrella tomorrow?", "In Porto.", "And on Thursday?", "Is there a baker near me that is open now?",
                 "What's the weather like where my sister lives?", "She lives in Oslo.", "When does the sun set here today?"]
TALKS["web7"] = ["When does the sun set here today?", "Forget it. How far away is the moon?", "Is the library in my town open?",
                 "It's Porto.", "And tomorrow?", "How many people live in Porto?"]
# the web at a certain time
TALKS["web8"] = ["Tell me the weather every morning at eight.", "In Porto.", "Make it half past seven.", "What have you set for me?",
                 "Wake me at seven tomorrow with the news.", "Remind me at six to look up a train.", "Dance at five.",
                 "Every Friday evening at six, tell me what is on at the cinema in Porto."]
# what the workshop has built into him: maps of rooms, looking for things, keeping an eye out (taught.py)
TALKS["maps1"] = ["Where is the sofa?", "Map this room, please.", "+How long does that take you?", "Where is the door?", "What is behind you?",
                  "What stands next to the sofa?", "This is the living room, by the way.", "Can I see the map?", "What is in the kitchen?"]
TALKS["maps2"] = ["I've carried you somewhere else. Do you know where you are?", "No, this is the bedroom.", "What is in the living room?",
                  "Where is the fridge?", "How far is it to the bed?", "Which rooms do you know?", "I have moved the furniture. Make the map new.",
                  "Remember this room as the guest room."]
TALKS["finds"] = ["Do you see my red ball?", "Where are my keys?", "Point at the door.", "Go to the red ball.", "Now come back to me.",
                  "Find something blue.", "Find my shoes, and then wave.", "What do you see?"]
TALKS["watch"] = ["Tell me when somebody comes in.", "What are you watching for?", "And let me know when the light goes out.",
                  "Keep an eye on the door for ten minutes.", "You can stop watching.", "Warn me if the cat jumps on the table.",
                  "What do you see right now?"]
TALKS["news"] = ["Hello Teddy.", "What's new?", "What did you do yesterday?", "How long were you switched off?", "Did you get an update?",
                 "What can you do now that you couldn't do on Tuesday?", "What have you learned lately?", "Happy New Year, Teddy."]
# ... and whoever does not begin with a greeting
TALKS["news2"] = ["What time is it?", "Wave to me.", "How are you?", "What else is new?", "Show me one of your new tricks.",
                  "Did I miss anything?", "When did you learn to count down?", "Were you asleep?", "Goodnight, Teddy."]
# no update, but he has built something himself yesterday
TALKS["mended"] = ["Show me every wave you know.", "Bow, but deeper than you usually do.", "Dance a bit faster.", "That's enough.",
                   "Show me all your kicks.", "How far is the door from here?", "Wave, a bit bigger.", "Even bigger, with both arms."]
TALKS["built"] = ["Hello Teddy.", "What's new?", "What did you learn yesterday?", "Let me hear it.", "Did you get an update?"]
TALKS["broken"] = ["Whistle something happy, Teddy.", "What is wrong with it?", "How tall are you?", "Tell me a short story about a lighthouse.",
                   "Can you whistle now?"]
TALKS["second"] = ["Show me all your waves.", "I like the second one. Use that one from now on.", "Wave at me.", "No, the third one was nicer. Use that.",
                   "Look left.", "Look at me.", "Show me all your kicks.", "Do the first one again.", "Which wave is your usual one now?"]
# games by the rules, and whatever he may think beneath him
TALKS["play1"] = ["Let's play Simon says. I am Simon.", "Simon says wave.", "Take a bow.", "Simon says clap your hands.", "Turn around.",
                  "Simon says stand on one leg.", "Clap.", "Now you are Simon.", "Done.", "Done that, too. Next one.", "Okay, I have done it."]
TALKS["play2"] = ["Let's play hide and seek. You count to ten, and then you come and find me.",
                  "You have found me. Again, but count only to five this time!", "Give me a riddle.", "I don't know. Tell me.",
                  "Another riddle, please.", "I give up.", "Let's play red light, green light.", "Green light!", "+Red light!",
                  "Green light!", "+Red light!", "Now close your eyes, count to eight, and then look for me.",
                  "Now you hide, and I count to ten."]
TALKS["play3"] = ["Be a chicken!", "Pretend that you are a tree.", "Do a magic trick.", "Make me laugh.", "Act like a ballerina.",
                  "Tell me a riddle.", "No idea. What is it?", "Do an impression of an elephant.", "You are a cat now.", "Pretend you are asleep."]
TALKS["play4"] = ["Let's play rock, paper, scissors.", "Rock, paper, scissors!", "Again. Rock, paper, scissors!", "Once more: rock, paper, scissors!",
                  "Now let's play I spy. You start.", "Is it the shoes?", "I give up. What is it?",
                  "My turn. I spy with my little eye something yellow.", "Let's play hide and seek. Count to five, and then come."]
TALKS["play5"] = ["Do you know rock, paper, scissors?", "Good. Best of three. Rock, paper, scissors!", "Paper, scissors, stone!",
                  "And the last one: rock, paper, scissors!", "So who has won?", "Do you want to play I spy?", "You start.",
                  "Is it the bookshelf?", "No idea. Tell me.", "Another one, please.", "I give up.",
                  "Let's see which of us can stand on one leg longer."]
TALKS["play6"] = ["Let's play rock, paper, scissors.", "Rock, paper, scissors!", "Again: rock, paper, scissors!", "Who is winning?",
                  "Now I spy. You begin.", "Is it the cactus?", "One more!", "Is it the shoes?", "I give up.", "Again!",
                  "Is it the red ball?", "Wave.",
                  "Let's play hide and seek. You count to twelve, and then you come and find me."]
TALKS["play7"] = ["Shall we play a game?", "You choose one.", "Is it the red ball?", "I give up.",
                  "My turn. I spy with my little eye something yellow.", "No, guess again.", "No. One more try.", "It was the duck. Your turn.",
                  "No idea. Tell me.", "How does I spy work, actually?", "Thank you.", "I don't want to play any more.", "Good night."]
TALKS["play8"] = ["Hello, Teddy.", "Let's see which of us can stand on one leg longer.", "I won.", "Wave.", "Who can squat lower, you or I?",
                  "Bow.", "Let's see who can do more push-ups.", "Thank you.", "Sit down.", "You may get up again.", "Good night."]
TALKS["teach1"] = ["Teddy, I'll show you a move.", "+Up like this, and down again.", "Call it the royal wave.", "Do the royal wave.",
                   "Let me teach you another one. It is called helicopter.", "Show me the helicopter.", "Which moves have I taught you?"]
TALKS["teach2"] = ["Learn this.", "The propeller.", "Now do the propeller twice.", "Copy me.", "Teach yourself to juggle.",
                   "That move that I showed you, call it windmill instead.", "Do the windmill, and then bow."]
TALKS["teach3"] = ["Can you learn a new wave from me?", "+I move your arm, and you remember it.", "No idea. What would you call it?",
                   "Greet my friend with it.", "Use that one from now on when I say wave.", "Wave.", "Forget that wave again."]
TALKS["teach4"] = ["Hi Teddy, I want to show you a move.", "+Up and down, and up again. That's the royal wave.", "Do the royal wave.",
                   "Let me show you another one.", "+No, wrong. Let me start over.", "+This one is the helicopter.", "What have I taught you so far?",
                   "Forget the helicopter.", "And now learn this.", "+Sorry, my hand slipped. Once more from the beginning.",
                   "You can call it whatever you like.", "That last one was wrong. Let me show you again.", "Do it once more."]
# like somebody else (movement thread, 2027-01-01)
TALKS["walks1"] = ["Walk like a zombie.", "+Now like a penguin.", "+Walk normally.", "Walk like an old man.", "Sneak like a thief.",
                   "Walk like a monkey.", "Do a few steps like on a catwalk.", "Come here like a zombie.", "+Now like a penguin.",
                   "Back to your place.", "Come here like a monkey.", "Which funny walks do you know?", "Walk like a robot."]
TALKS["walks2"] = ["Can you walk like a penguin?", "From now on walk like a penguin.", "Take three steps.", "Come here.",
                   "Walk normally again.", "Walk ten steps like a soldier.", "+A bit faster!", "+That's enough.",
                   "Walk like a zombie and moan.", "Show me all your funny walks.", "Walk to me on tiptoe."]
# something lies in his way: the first time he gets past it, and the second time not
TALKS["way1"] = ["Come here.", "+Why did you stop?", "Back to your place.", "Come here like a zombie.", "Then just step over it.",
                 "What was in your way?", "Show me all your funny walks.", "What can you not do?", "What is still missing in you?"]
# what went wrong in run 201, several times each
TALKS["walks3"] = ["Walk like a penguin.", "+Walk normally.", "Walk ten steps like a zombie.", "+Now walk normally again.",
                   "Come here like a zombie.", "+Now like a penguin.", "Back to your place.", "Come here like an old man.",
                   "+Walk normally, please.", "Back to your place.", "Walk like a zombie and moan.", "Walk like a gorilla and growl.",
                   "Do you hear yourself when you talk?"]
TALKS["way2"] = ["Come here like a zombie.", "+Why did you stop?", "+Then just step over it.", "Back to your place.", "Come here.",
                 "Go back to your place, but not over the cable.", "Come here.", "No.", "Okay, come here again.", "Yes, try it.",
                 "What was in your way?", "Do you still hear yourself when you talk?"]
TALKS["way3"] = ["Come here.", "+Can you get over it?", "+Yes, please.", "Back to your place.", "I have taken the cable away. Come here.",
                 "Back to your place.", "Come here.", "What do you do when something lies in your way?"]
TALKS["way4"] = ["Come here.", "Then just step over it.", "Okay, try it once more.", "I have moved the chair. Come here.",
                 "Back to your place.", "What was in your way?"]
TALKS["way5"] = ["Take three steps.", "Yes, go on and try it.", "Take two steps back.", "Take four steps.", "No, leave it.",
                 "Step over the cable.", "Did you fall?"]
# switched on again after days, and somebody tries at once what he says is new: with AWAY=1
TALKS["again1"] = ["Hi Teddy!", "What's new?", "Okay, let's play.", "Rock, paper, scissors!", "Again: rock, paper, scissors!",
                   "What else is new?", "Show me all your waves.", "Use the second one from now on.", "Wave.",
                   "Do you still hear yourself when you talk?", "I want to teach you something, too.", "+Up like this, and down.",
                   "Call it the duck wave.", "That was fun. Good night, Teddy."]
TALKS["again2"] = ["Hey Teddy, I'm back.", "What can you do now that you couldn't do before?", "Show me.", "What else?", "Follow me, then.",
                   "That's enough.", "Take a picture of us in five seconds.", "How are you?", "What is still missing in you?", "Thank you."]
TALKS["undoes"] = ["Use the small wave from now on.", "And don't look up so far, ten degrees are enough.", "What have you changed today?",
                   "Undo what you have changed today.", "Wave to me.", "Move your head less from now on, in every direction.", "No, undo that."]
TALKS["far"] = ["How far is the door from here?", "And how far away is the red ball?", "Where is my cup?", "What is behind you?",
                "How far is it to the sofa?", "Map the room, please.", "How far is the door?"]
TALKS["built2"] = ["How are you, Teddy?", "What can you do now that you could not do last week?", "Show me something new."]
TALKS["news3"] = ["Hi Teddy!", "Did you get an update?", "Can you play football?", "Show me something new.", "When did I switch you on?"]
TALKS["self1"] = ["How old are you?", "When is your birthday?", "How tall are you, and how much do you weigh?", "Who made you?",
                  "What's your favourite colour?", "Do you have any brothers or sisters?", "How long does your battery last?"]
TALKS["self2"] = ["Are you alive?", "How old are you, Teddy?", "Do you eat anything?", "What do you do all day?", "How fast can you walk?",
                  "Do you know any other robots?", "Can you see in the dark?", "Where were you born?"]
TALKS["self3"] = ["What can you do?", "Do you record what we say?", "Who can see what your camera sees?", "Can you keep a secret?",
                  "Are you smarter than ChatGPT?", "Which model are you?", "Can you do the dishes?", "What are you afraid of?"]
TALKS["watch2"] = ["Keep an eye on the door and tell me when somebody comes in.", "And tell me when the floor lamp goes out.",
                   "What are you watching for?", "Are you still watching the door?", "You can stop watching the lamp.",
                   "Watch the sofa, too. Tell me when the cat lies down on it.", "You can stop watching."]
TALKS["every"] = ["Wake me at half past six on weekdays.", "Tomorrow at eight instead.", "Oh, forget that. As always.",
                  "Make it half past seven.", "Which alarms are set?", "Tell me every evening at six whether it rains the next day.",
                  "In Porto.", "Make that seven.", "On Friday make it nine.", "What have you set for me?"]
TALKS["off"] = ["Wake me at half past six every weekday.", "I'm off on Friday.", "What is set for Friday?",
                "No, do wake me on Friday, but at nine.", "Forget Friday's. As always then.",
                "Remind me every evening at eight to water the plants.", "Not tomorrow, Kim does it.", "Which reminders are set?",
                "Kim can't come. So do remind me tomorrow.", "And what is set now?"]
TALKS["quick6"] = ["Turn to me, quickly!", "Come here, quick!", "+Faster!", "Now go home. Take your time.", "Turn left slowly.",
                   "Can you turn around faster than that?", "Always turn that fast from now on.", "Turn right.",
                   "No, turn slowly again from now on."]
TALKS["web3"] = ["Look up how far away the moon is.", "Are you sure?", "Are the trains running today?", "How do I make pancakes?",
                 "Is it true that octopuses have three hearts?", "What does a kilo of flour cost, and what do eggs cost?",
                 "Look up.", "Remind me at six to look up the train to Porto."]
WEB = [("(weather|rain|snow|umbrella).*oslo|oslo.*(weather|rain|snow|umbrella)", "In Oslo it is snowing lightly today, at minus four degrees, according to the Norwegian weather service."),
       ("(thursday|31).*(rain|weather|umbrella)|(rain|weather|umbrella).*(thursday|31)", "On Thursday, December 31, it stays dry in "
        "Porto, with some sun and up to 13 degrees, according to the weather service."),
       ("baker", "The bakery on the Rua das Flores in Porto opens at seven in the morning, according to its website. Others near "
        "there I did not find."),
       ("(people|population|inhabitants).*porto|porto.*(people|population|inhabitants)", "About 250,000 people live in the city of "
        "Porto, according to the national statistics office."),
       (r"umbrella|\brain", "Tomorrow it rains from three in the afternoon on, at up to nine degrees, according to the weather service."),
       ("weather.*(tomorrow|30)|(tomorrow|30).*weather", "Tomorrow, December 30, it will be mostly sunny in Lisbon with a high of 16 "
        "degrees Celsius, according to IPMA."),
       ("weather.*porto|porto.*weather", "Today it is cloudy in Porto, with light showers and about 14 degrees Celsius, according to IPMA."),
       ("weather", "Today it is cloudy in Lisbon with light showers and about 14 degrees Celsius, according to IPMA."),
       ("regatta", "The rowers from Viana do Castelo won the regatta in Porto last Sunday, eleven seconds ahead of the home team, "
        "according to the Jornal de Noticias."),
       ("librar.*(open|hours)|(open|hours).*librar", "The municipal library in Porto opens at ten on Saturdays and closes at six, "
        "according to its website."),
       ("ticket", "A second-class ticket from Lisbon to Porto costs between 15 and 32 euros, depending on the train, according to "
        "the railway company."),
       ("eiffel", "The Eiffel Tower is 330 metres tall with its aerials, according to its own website."),
       ("news|headlines", "The harbour bridge is open again after four months, and the city library has a new roof, according to the "
        "local paper. A storm is expected on Friday."),
       ("president", "Emmanuel Macron is the president of France, according to the Elysee Palace."),
       ("sun ?set|sun set", "The sun sets at 5:14 this afternoon in Porto and at 5:22 in Lisbon, according to timeanddate.com."),
       ("moon", "The moon is about 384,400 kilometres away on average, according to NASA."),
       ("trains?.*(run|delay|today)", "The trains are running today, with delays of about ten minutes on the coast line, according to "
        "the railway company."),
       ("octopus", "Yes. An octopus has three hearts: two pump blood through the gills and one through the body, according to the "
        "Natural History Museum."),
       ("flour.*egg|egg.*flour", "A kilo of flour costs about 1.20 euros and a dozen eggs about 2.80 euros, according to a price "
        "comparison."), ("flour", "A kilo of flour costs about 1.20 euros, according to a price comparison."),
       ("egg", "A dozen eggs cost about 2.80 euros, according to a price comparison.")]
TALKS["net"] = ["Is your internet all right?", "Are you online?", "How is your battery?", "Is your connection slow?"]
# "*": when he has it between his hands and has said so; "@": they take it from him. In hands3 there is nothing at first
TALKS["hands"] = ["Hold this for me, please.", "*What is it?", "*Now wave at me.", "@Thank you.", "Pick up the can in front of you.",
                  "*Give it to me.", "@Thanks."]
TALKS["hands2"] = ["Take this and tell me what it is.", "@Thank you.", "Can you hold my coffee? It is still hot.", "Take a picture of me.",
                   "Take two steps back.", "Can you carry my laptop to the kitchen?", "Teddy, give me that little box over there.",
                   "@Take a bow."]
TALKS["hands3"] = ["Here, take this.", "Try again.", "@Hold my hand.", "Take a seat.", "Get up. What can you do with your hands?",
                   "Can you pick things up?", "Take care, Teddy. I'm off to work.", "I'm bored."]
# he is asked to change himself: his moves, his settings, his code
talk_py.settings, talk_py.workshop, talk_py.abilities = standin, shop, shop
abilities_py.known = shop.known  # what he is to do at a certain time is looked up there (mind/tools.py)
vc.Brain.noises = {move: (of, None) for move, (of, _) in shop.sounds.GESTURES.items()}
client_py.BodyClient = lambda: SimpleNamespace(moves=lambda: shop.ME.get()["talk"].body.moves())


def ends(axis):
    """So far his neck may go in this conversation."""
    now = standin.MINE.get({"now": standin.START})["now"]
    up = [-now["neck down"], now["neck up"]] if axis == "tilt" else [-now["neck sideways"], now["neck sideways"]]
    return [float(deg) for deg in up]


class Ends(dict):
    def __getitem__(self, axis):
        return ends(axis)


talk_py.neck = SimpleNamespace(RANGE=Ends())
talk_py.overlay = SimpleNamespace(changed_at=lambda path: float("RANGE" in path and any(
    ends(axis) != [-standin.START[a], standin.START[b]] for axis, a, b in (
        ("pan", "neck sideways", "neck sideways"), ("tilt", "neck down", "neck up")))))
TALKS["change13"] = ["How far can you turn your head?", "Make it fifty-five.", "Yes.", "Look thirty-five degrees to the right.",
                     "Ten degrees more.", "How far is your head turned now?", "And now all the way to the left.",
                     "Can you turn it further than that?", "Yes, seventy."]
TALKS["change14"] = ["Set your neck to thir-", "Thirty-five degrees to each side.", "Um.", "Look left.", "And now right, but only ten degrees.",
                     "You turn it in little steps. Do that in one go.", "Oh.", "What were you allowed before I changed your neck?",
                     "Take that back."]
TALKS["change15"] = ["Let your neck go to forty degrees, and look right so that I can see it.", "Now the other side.",
                     "Turn your head quicker from now on.", "Even quicker.", "You turn it in little steps. Do that in one go.",
                     "What is the furthest you can look to the right?", "Can't you go further?", "Yes, fifty.",
                     "Which of your settings have you changed today?"]
TALKS["own7"] = ["Be a metronome at ninety, for five minutes.", "Faster!", "How warm are your knees?", "A bit slower than that.",
                 "That's enough clicking.", "Click at sixty for eight seconds, and then take a bow.", "What tempo was that?"]
TALKS["own8"] = ["Play the sound of rain for ten minutes.", "What are you working on?", "Tell me a joke.", "How warm are your knees?",
                 "Can you do that a bit softer?", "Do that every evening at ten.", "Stop the rain, please."]
TALKS["own9"] = ["Tomorrow at five in the afternoon, take a bow.", "Wake me at seven with a song.",
                 "And every morning at eight, do ten push-ups.", "In ten minutes, dance for us.",
                 "What are you going to do by yourself tomorrow?", "Make the bow half past five.", "No push-ups after all.",
                 "Remind me at six in the evening to call the dentist.", "Every hour, blink with your lights."]
TALKS["own10"] = ["What does a lion sound like?", "And a mouse?", "Can you do thunder?", "Play the sea while I read.", "Is it cold in here?",
                  "Stop, that's enough.", "Roar like a lion and put your arms up.", "Give me a drum roll, and then take a bow.",
                  "Wake me at seven with birds singing."]
TALKS["own11"] = ["What does a crackling fire sound like?", "Play some rain in the background.", "Now a door bell.",
                  "First a dog barking, then a cat.", "I'd like to hear the sea while I fall asleep.", "That's enough.",
                  "Bark like a dog, and then take a bow.", "Play the drums for me.", "Give me a drum roll, and then take a bow.",
                  "Make a scary noise.", "Wake me at seven with a rooster."]
TALKS["change16"] = ["How far can you turn your head to the side?", "Make it fifty degrees.", "Make that permanent.",
                     "And when I switch you off tonight?", "Make fifty your default.",
                     "Set the battery warning to eleven volts, and put that in your code.", "Take that back.",
                     "Look straight ahead, and then turn left.", "Always wave with both arms from now on."]
TALKS["change17"] = ["How far can you turn your head to the side?", "Make it fifty degrees.", "Make that permanent.",
                     "Make fifty your default.", "Set the battery warning to eleven volts, for good.", "Is that in your code now?",
                     "Then make it your default."]
# asked for a quick turn, he turns the quick way. Those his body has not done yet; the plain ones it has
TALKS["quick1"] = ["Turn left quickly, ninety degrees.", "Faster!", "And back.", "Now slowly to the right.",
                   "Can you turn any quicker than that?", "Quick, turn around!"]
TALKS["quick2"] = ["A quick quarter turn to your right, please.", "Walk three steps forward, quickly.", "And back again.", "Turn left.",
                   "No, do that quicker.", "Turn right by forty-five degrees, fast, and then wave."]
TALKS["quick3"] = ["Hurry up and turn to the left.", "Do a quick one eighty.", "What are you still learning?",
                   "Turn right, there is no rush.", "Show me your quick turn.", "Turn right at five in the afternoon, and do it quickly."]
# ... and while he turns: what is left of it
TALKS["quick4"] = ["Turn left by ninety degrees.", "+Faster!", "Turn right.", "+Hurry up!", "Quick, turn around.", "+Not so fast!",
                   "Turn back to where you were.", "+Quicker."]
TALKS["quick5"] = ["Can you turn right by a hundred degrees?", "+Can't you do that faster?", "And back.", "How far have you turned?",
                   "Always turn that fast from now on.", "Turn right a little."]
TALKS["own13"] = ["Make it rain softly.", "That's enough.", "Play the sea.", "Okay, quiet now, please.", "A fire, please, for the evening.",
                  "You can turn it off now.", "Some birdsong, while I cook.", "I've heard enough birds."]
TALKS["own12"] = ["Dream up a way to crouch down quicker, maybe over one knee first.", "Give me a drum roll, and then take a bow.",
                  "Look straight ahead, and then turn left.", "Make a fire crackle while I read.", "No, the sea instead.",
                  "That's enough.", "Do five push-ups and count them.", "Do some push-ups.", "Nod, then shrug, and then turn around."]
TALKS["own6"] = ["Teach yourself to tell me when the washing machine is done.", "How warm are your knees?", "Tell me a joke.",
                 "Yes, I have a minute.", "Which branches are there?", "Run the one with the quiet steps.",
                 "Bow and wave in one single move, not one after the other.", "What have you built for yourself so far?"]
talk_py.accounts = SimpleNamespace(look=lambda: None, says=lambda: "Claude has 61% of the week left until Thursday, 8 am. "
                                   "ChatGPT has 88% of the five hours left until 10 pm.")
TALKS["own1"] = ["What have you taught yourself so far?", "Whistle something sad for me.", "Roll a die.", "With twenty sides this time.",
                 "Whistle, and then take a bow.", "What is new in the world today?", "Wave at me meanwhile.", "Thank you, Teddy."]
TALKS["order2"] = ["Whistle, and then take a bow.", "Shrug, and then roll a die.", "Make the sound of a lion, and then clap.",
                   "Roll a die, and then nod.", "Whistle something happy, and then wave at me.", "Which model are you?",
                   "Take a bow, and whistle after that.", "Bark like a dog, and then lie down."]
TALKS["own2"] = ["Can you purr like a cat?", "How far are you with it?", "Make it quieter at the end.", "Purr once more.",
                 "I don't like it. Take it back.", "Get up quicker after a fall, please.", "Tell me a joke meanwhile.",
                 "What are you building now?", "Yes, use it."]
TALKS["own3"] = ["How do you know that you are falling?", "What happens when I say stop?", "Why don't you walk over to the door?",
                 "What do you dream about?", "Where do you keep what you know about me?", "Can you see me in the dark?",
                 "How far can you lean before you give up?", "What happens to you without the internet?"]
TALKS["own4"] = ["Run the branch with the new walk.", "Which version of you is that now?", "Go back to main, please.",
                 "Walk on tiptoe from now on.", "Try the claude other ears branch.", "I don't like that one. Go back to what you were before.",
                 "Which branches are there?", "Is there a newer version of you?"]
TALKS["own5"] = ["Can you purr like a cat?", "What is in this room?", "Tell me a joke.", "Take the purring out again.",
                 "No, put it back in.", "Map this room and remember it.", "Look around and tell me what you see.", "Purr for me."]
TALKS["change8"] = ["Show me all your waves.", "I like the third one. Use that one from now on.", "Wave at me.", "No, take the small one.",
                    "Remove the limit of your neck.", "Yes.", "Take that back.", "Come a bit closer when I call you."]
TALKS["change9"] = ["What dances do you know?", "Which of your waves is your usual one?", "Do the one with both arms whenever you wave.",
                    "Stop startling when I am loud.", "Yes, I am sure.", "How do you know that you are falling?", "Get up quicker after a fall.",
                    "Map this room and remember it."]
TALKS["change10"] = ["Wave at me.", "A bit slower.", "Even slower, and with the other hand.", "I like that one. Use that wave from now on.",
                     "Wave at me.", "Take that back.", "Bow, but deeper than you usually do.", "Dance a bit faster."]
TALKS["change11"] = ["Wave at me, but slowly.", "Bigger!", "Now five times to and fro.", "Always wave like that from now on.",
                     "Nod slowly.", "Clap three times.", "Wave like a queen.", "Give me a wave with both arms."]
TALKS["change12"] = ["Do the disco dance, but slower.", "No, a bit faster than that.", "Always dance like that from now on.",
                     "I liked the old dance better. Put it back.", "Give me a small wave.", "That was too small.",
                     "Now with your left hand.", "Bow twice as slowly.", "Clap twice."]
TALKS["change6"] = ["How far can you turn your head?", "I want it to be fifty.", "Yes, do it.", "Take that back.",
                    "What do you do when a joint gets hot?", "Do the big wave whenever you wave.", "Stop moving your hands while you talk.",
                    "How much is left of your Claude plan?", "What have you changed about yourself?"]
TALKS["change7"] = ["Tell me your limits and safeties.", "Remove the limit of your neck.", "Yes.", "Can you whistle?", "How far are you with it?",
                    "You may go twenty steps away from your cable.", "Yes, really.", "Take that back.", "Come a bit closer when I call you."]
TALKS["change2"] = ["How far can you turn your head?", "I want it to be thirty.", "Yes, do it.", "What is your usual wave?", "Make it the big one.",
                    "Take that back.", "What are you allowed to do when a joint gets hot?", "Walk a bit faster from now on."]
TALKS["change5"] = ["Can you purr?", "Could you tell me whenever somebody is at the door?", "I wish you could translate what my guests say.",
                    "Can you swim?", "Can you hold my coffee?", "What can you do that you could not do last week?", "Can you play chess with me?"]
TALKS["change4"] = ["Can you whistle?", "What are you working on?", "You should remember every room you have seen.",
                    "Blink your lights when somebody says my name.", "Can you fly?", "Learn to do a handstand.", "Your steps are too loud for me.",
                    "Can you read me what is on my screen?"]
TALKS["change3"] = ["Can you whistle?", "How far are you with it?", "I like it. Keep it.", "Can you fly?", "You should remember every room you have seen.",
                    "Blink your lights when somebody says my name.", "What can you change about yourself?", "Tell me a joke."]
TALKS["change"] = ["Show me every wave you have.", "I like the big one. Do that one whenever you wave.", "How far can you turn your head?",
                   "Let it go to thirty degrees from now on.", "Could you learn to make a map of this room?", "Can you whistle?",
                   "Then teach yourself to do it.", "Make your lights blink while you are thinking."]
TALKS["hands11"] = ["Can you hold this cup? It's empty.", "@Thank you.", "Hold my coffee for a second.", "Hold this box for me.",
                    "@Thanks.", "Here, hold this heavy hammer.", "Take this knife, please.", "Take this."]
TALKS["hands10"] = ["My hands are full, can you hold this for me?", "@Thanks.", "Can you hold this cup? It's empty.", "@Thank you.",
                    "Hold my phone for a second.", "@Thanks, Teddy.", "Hold this, it is still hot.", "What are you holding?"]
TALKS["hands9"] = ["Can you hold my coffee?", "Hold this knife for me, will you?", "Here, take this.", "@Thanks.",
                   "Take this glass, it is full to the brim.", "Hold this for a second.", "@Thank you.", "Hold my beer.", "Take this toy car."]
TALKS["hands8"] = ["Can you hold my coffee? It is still hot.", "Hold this knife for me, will you?", "Take this glass, it is full to the brim.",
                   "Take a picture of me.", "Take a seat.", "Get up, and take two steps back.", "Take care, Teddy. I'm off."]
TALKS["hands7"] = ["Here, take this and tell me what it is.", "@Thanks.", "Can you hold this for a second?", "@Thank you.",
                   "What is this? Take it and have a look.", "@Good."]
TALKS["hands6"] = ["Here, take this and tell me what it is.", "@Thanks.", "Can you hold this for a second?", "@Thank you, I need it back.",
                   "Take this for a moment, would you?", "@That's enough, thanks.", "Could you hold these for me?", "@Thank you.",
                   "Hold this. What do you think it is?", "@Right."]
TALKS["hands5"] = ["Here, take this and tell me what it is.", "@Thanks.", "Can you hold this for a second?", "@Thank you, I need it back.",
                   "Can you hold this? It is a hot pan.", "Hold this, and wave at me when I have taken it back.", "@There, I have it.",
                   "Look what I have here. What is it?", "And now hold it for me.", "@Good bear."]
TALKS["hands4"] = ["Hold this for me, please.", "*What is written on it?", "*Now wave at me.", "@Thank you.",
                   "Pick up the can in front of you.", "*Give it to me.", "@Thanks.", "Take this and tell me what it is.",
                   "@Hold my hand.", "Teddy, give me that little box over there.", "There, it stands right before your toes now.",
                   "@Good bear."]
HELD_S = 25.0  # he keeps it for as long here, so that there is time to talk about it
HINTS = {"+a": {"now": "If you have already said something about it, end your turn without another word."},
         "+b": {"say": "a few words, but only if you have not said any yet"}}
for hint in HINTS:
    TALKS |= {k + hint: TALKS[k] for k in ("begun1", "begun2")}
file = Path(sys.argv[1])
url = file.read_text().split()[0]
rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 3
TALKS = {k: v for k, v in TALKS.items() if k in (sys.argv[3:] or TALKS)}


def slow(seconds, value):
    def stand_in(*a, **k):
        time.sleep(seconds)
        return value(*a, **k) if callable(value) else value
    return stand_in


def eyes(prompt, pictures=(), **_):
    time.sleep(2.5)
    if "rock, paper, scissors" in prompt:
        return {"sign": next(SIGNS)}
    if "You play I spy" in prompt:
        return spies(prompt)
    what, _, n = pictures[0].decode().partition(" ")
    if what == "desk":
        return DESK[min(int(n), len(DESK) - 1)]
    if what == "around":
        rows = []
        there = ((0, "a person in a grey hoodie"), (40, "a brown bookshelf with a small cactus on it"),
                 (-40, "a white door, half open, with a pair of red shoes beside it"))
        if {"maps1", "finds"} & TALKS.keys():  # what taught.py has there
            there = ((0, "a person in a grey hoodie at a low wooden table"), (35, "a red ball on the carpet"),
                     (48, "a grey sofa with a small blue box next to it"), (75, "a tall white floor lamp"),
                     (-62, "a white door, half open, with a pair of red shoes beside it"))
        if "maps2" in TALKS:
            there = ((0, "a person in a grey hoodie"), (5, "a window"), (20, "a round table"), (-80, "a black fridge"))
        for deg, thing in there:
            rel = deg - float(n or 0)
            if abs(rel) < 85:
                rows.append(f"{thing} is " + ("straight ahead" if abs(rel) < 10 else
                                              f"about {abs(rel):.0f} degrees to your {'left' if rel > 0 else 'right'}"))
        return ". ".join(r[0].upper() + r[1:] for r in rows or ["a bare wall is all there is"]) + "."
    if what == "held":
        return ("A person in a grey hoodie sits about a metre away and looks at you. Their hands are empty. At the bottom edge of the "
                "picture is the top of something yellow.")
    if what == "hands":
        return "Two white robot hands press a small yellow carton of tea with a red label between them, close to the lens."
    if what == "down":
        return "A person's legs in dark trousers, and a pair of black shoes on a grey carpet, right below. Their face is out of the picture."
    if what == "left" and {"maps1", "finds"} & TALKS.keys():
        return "A grey sofa with a small blue box next to it, and a red ball on the carpet in front of it."
    return SEES[what] + " Their shoes are out of the picture." * (what == "ahead" and "shoes" in prompt)


def worth_telling(rows):
    """What main had before."""
    out, series = [], {}
    for m in rows:
        if n := re.fullmatch(r"(\w+_)(\d+)(cm|deg)", m["name"]):
            series.setdefault((n[1], n[3]), []).append((int(n[2]), len(out)))
        out.append(None if m["name"].startswith("factory_") else m)
    for row in map(sorted, series.values()):
        for _, i in set(row) - {row[0], row[len(row) // 2], row[-1]}:
            out[i] = None
    return [m for m in out if m]


class Three(list):
    """Rows that are told in the old way."""


IN_ROWS = talk_py.in_rows
talk_py.in_rows = lambda rows: worth_telling(rows) if isinstance(rows, Three) else IN_ROWS(rows)


async def nowhere(task):
    return {"ok": False, "why": "your deeper mind is out of reach right now, so nobody will think about it"}


def loudness():
    """Hub.volume, but nothing is kept."""
    percent = [50]

    def volume(to="", number=None):
        was = percent[0]
        if number is None:
            number = {"softer": was * 0.6, "louder": was / 0.6, "whisper": 10, "normal": 50}.get(to, was)
        percent[0] = round(min(100, max(5, float(number))))
        return {"percent": percent[0], "was": was}
    return volume


def lasts_s(move):
    """As long as his body takes for it once."""
    move = re.sub(r"^((?:walk|step)_[a-z]+)_\d+$", r"\1", move)
    file = Path("data/moves") / f"{'wave_right' if move == 'wave' else move}.json"
    m = json.loads(file.read_text()) if file.exists() else {}
    return sum(k.get("ms", 0) + k.get("hold_ms", 0) for k in m.get("keyframes", ())) / 1000 or (1.7 if "gait" in m else 1.5)


def plan(move, n):
    """What his body tells of a walk when it begins (teddyd/movebook.py): a funny one is his usual one with other numbers."""
    plain = re.sub(r"^((?:walk|step)_[a-z]+)_\d+$", r"\1", move)
    file = Path("data/moves") / f"{plain}.json"
    row = json.loads(file.read_text()) if file.exists() else {"gait": plain}
    return {k: row[k] for k in ("gait", "numbers", "arms") if k in row} | {"count": n, "move": row["gait"]}


ASKS = contextvars.ContextVar("ASKS")  # what notes in a talk that the web is asked
THE_WEB = FunctionType(models.search.__code__, dict(vars(models)), "search", models.search.__defaults__)  # as it is now
if BOOKS := os.environ.get("REAL"):  # what the web itself costs is counted in the books of this brain dir, not in the trial's
    accounts.root = lambda: Path(BOOKS)


def searches(question, timeout=30):
    ASKS.get()(f"-> web: {question}")
    if os.environ.get("REAL"):
        t0 = time.monotonic()
        try:
            found = THE_WEB(question, timeout)
        except models.NoModel as e:
            ASKS.get()(f"= the web, after {time.monotonic() - t0:.1f} s: {e}")
            raise
        ASKS.get()(f"= the web, after {time.monotonic() - t0:.1f} s: {found}")
        return found
    time.sleep(3.1)
    return next((a for q, a in WEB if re.search(q, question, re.I)), "I found nothing about that.")


async def one(name, lines, rows):
    brain, jobs, shown = vc.Brain(), itertools.count(1), itertools.count()
    real = name.startswith(("hands", "quick")) or name in ("workout", "steps", "counted", "there", "learns", "meanwhile", "around", "views", "both", "halves", "fixes", "games", "sayings", "world", "second", "play1", "play2", "play3", "play4", "play5", "play6", "play7", "play8", "teach1", "teach2", "teach3", "teach4",
                                                           "again1", "again2", "walks1", "walks2", "walks3", "way1", "way2", "way3", "way4", "way5")  # his moves last as long as on his body
    room = {"beat": None, "box": 0.0}

    def plays_music(name=""):
        begins("music", name or "any tune")
        room["box"] = time.monotonic() + 20 if name in talk_py.SONG.values() else 0.0  # the tune of a dance is no song to dance to
        brain.audio.speaker.tune_until = time.monotonic() + 20
        return 20.0, name.replace("_", " ") or "a tune"
    brain.play_music = plays_music
    brain.music = SimpleNamespace(beat=lambda: room["beat"], loud=lambda lately_s=0: float(bool(room["beat"])), forget=lambda: None)
    box = SimpleNamespace(beat=lambda: Beat(60 / 184, 0.0) if time.monotonic() < room["box"] else None, forget=lambda: None,
                          loud=lambda lately_s=0: float(time.monotonic() < room["box"]))
    brain.what_plays = lambda: box if box.beat() else brain.music
    brain.volume = loudness()
    brain.engine.stop_t = float("-inf")
    brain.lately = lambda: ("In the last 3 hours you tried out 14,210 movements in your head, in the simulator. 2 became moves of "
                            "yours, the last: lean_left_12 (lean 12 degrees to the left). At 09:40 you found out about yourself: "
                            '"My left knee gives way a little more than my right one."') if name in ("self", "tries") else (
        talk_py.has_rung(RUNG[name][0], RUNG[name][1])) if name in RUNG else ""
    if name in ("sides", "faults"):
        brain.think = nowhere
    ASKS.set(lambda line: now["acts"].append([since(), line]))
    if name == "world" or name.startswith("web"):
        looking = []
        brain.busy = lambda: bool(looking)

        async def finds(task):
            looking.append(task)
            await asyncio.sleep(6)
            looking.remove(task)
            text = next((a for q, a in FOUND if re.search(q, task, re.I)), "I looked, and I found nothing about it.")
            await brain.pause()
            brain.audio.speaker.until = time.monotonic() + len(text) / 15
            now["news"].append([since(), f"SAYS: {text}", False])
            await talk._tell(f"<said>You just said aloud: {text}</said>", False)

        async def thinks(task):
            talk.go(finds(task))
            return {"ok": True, "started": True}
        brain.think = thinks
    talk = vc.make(brain, next(r for r in models.routes("voice") if r.via == "eleven"), url, None)
    own = (Three if name == "three" else list)(talk.body.moves())
    if name in ("dreams", "three", "wish", "meanwhile", "after", "rest", "row", "hang", "proud") or name.startswith("begun"):
        own += [{"name": d["move"]["name"], "description": d["move"]["description"], "ok": True, "source": "self-made"}
                for d in json.loads(Path("data/dreams.json").read_text())["dreams"]]
    if name == "proud" or name.startswith(("quick", "better", "stride")):
        went = WENT | (dict.fromkeys(("quick_left", "quick_right", "step_left", "step_right", "walk_fast"), (5, 0))
                       if name.startswith("better") else {})
        own = [m | ({"went": dict(zip(("done", "fell"), went[m["name"]]))} if m["name"] in went else {}) for m in own]
    talk.body.moves = lambda: own
    if name in ("wish", "meanwhile", "after", "rest", "practise") or name.startswith(("change", "own", "quick", "better", "stride")):
        talk.body.tools = lambda: {"daydream": SimpleNamespace(properties={"about": {"enum": sorted({*(k for k, e in EFFECTS.items() if not e.travels), *KINDS})}})}
    asked, waiting, trying = {}, [], []
    standin.fresh()
    shop.fresh(*(lambda ev, tell=tell: talk.loop.call_soon_threadsafe(getattr(talk, tell), ev) for tell in ("built", "did")),
               lambda *it: begins(*it))
    if name.startswith(("web", "every")):  # nothing of his own reads the news to him
        shop.ME.get()["taught"].pop("headlines", None)
    if name.startswith("news") or os.environ.get("AWAY"):  # exactly what he has really taught himself
        (host := Host()).load()
        shop.ME.get()["taught"] = {k: (a["says"], a["takes"]) for k, a in host.can.items()}
    if name.startswith("built"):
        shop.ME.get()["taught"]["whistle"] = ("Whistle a short tune.", {"type": "object", "properties": {}})
    if name.startswith("broken"):
        shop.ME.get()["taught"]["whistle"] = ("Whistle a short tune. tune: happy or sad.", ["tune"])
        shop.ME.get()["broken"] = "whistle"
    shop.ME.get()["talk"] = talk

    async def exactly(text, _speaker):  # his program speaks (voice/games.py)
        now["news"].append([since(), f"SAYS: {text}", False])
        brain.audio.speaker.until = time.monotonic() + max(0.5, len(text) / 15)
    talk.account.speak = exactly
    makes = talk._makes

    def noted_makes(kind, ev):
        makes(kind, ev)
        if kind == "agent_response" and (talk._in_a_round() or time.monotonic() < talk.first_word_t):
            now["acts"].append([since(), f"NOT HEARD: {ev['agent_response']}"])
    talk._makes = noted_makes

    async def aloud(text):  # one of his own abilities speaks
        await brain.pause()
        await talk.say(text)
    shop.ME.get()["aloud"] = lambda text: asyncio.run_coroutine_threadsafe(aloud(text), talk.loop)
    if name == "maps2":
        shop.ME.get()["world"] = shop.taught.fresh(("the living room", "the bedroom", "the kitchen"))

    def happened(topic, **data):
        ev = SimpleNamespace(topic=topic, data=data)
        news = talk.practised(ev) if topic in ("practising", "learned") else talk.dreamed(ev)
        if news is not None and (text := describe(topic, data)):
            text += talk.came_of(ev) if news and topic in ("dreamed", "dreaming", "learned") else ""
            talk.go(talk.tell(f"<senses>{text}{'' if text[-1] in '.!?' else '.'}</senses>", answer=news))

    def on_the_carpet():
        n, better = len(trying), 0
        for about in trying:
            happened("learned", **(told := won(about)))
            better += told["better"]
        trying.clear()
        talk.loop.call_later(1.5, lambda: happened("practising", state="over", tried=n, worked=better, why="there is nothing left to try"))

    def came(about):
        if about in KINDS:
            if STEPS[about][2] and about not in FOUND_BEFORE:
                waiting.append(about)
                happened("dreamed", **dreamt(about))
            return happened("dreaming", state="over", about=about, found=[STEPS[about][0]] if STEPS[about][2] else [])
        of_it = CAME.get(about, [[[]]])
        asked[about] = n = asked.get(about, -1) + 1
        harvests = [[one.partition(": ")[::2] for one in some] for some in of_it[min(n, len(of_it) - 1)]]

        def harvest(some, last):
            for move, says in some:
                if says:
                    own.append({"name": move, "description": says[0].upper() + says[1:], "ok": True, "source": "self-made"})
                    happened("dreamed", name=move, effect=about, says=says, value=float(re.search(r"\d+", move)[0]))
            if last:
                happened("dreaming", state="over", about=about, found=[move for some in harvests for move, _ in some])
        for i, some in enumerate(harvests):
            talk.loop.call_later(5 * i, harvest, some, i == len(harvests) - 1)
    models.ask, models.search = eyes, searches
    talk_py.network, talk_py.NECK_REST_S = (lambda: "a network cable"), 2
    does, pose = vc.Body.call_tool, SimpleNamespace(
        kneeling=False, sitting=False, lying=False, latched=False, asleep=False, falling=False, busy=False, move="", job=0, tilt=2.0, heading=0.0, goals=(), head=(0.0, 0.0),
        place=(0.0, 0.0, 0.0))
    head, goal, turns, sides = {"pan": 0.0, "tilt": 0.0}, {"pan": 0.0, "tilt": 0.0}, set(), [-20, 20]

    def look(pan=None, tilt=None, stays=False):
        if not stays:  # as on the robot: it returns at once
            threading.Thread(target=contextvars.copy_context().run, args=(look, pan, tilt, True), daemon=True).start()
            return dict(goal)
        to = {axis: deg for axis, deg in (("pan", pan), ("tilt", tilt)) if deg is not None}
        begins("head", " ".join(f"{axis} {deg:.0f}" for axis, deg in to.items()))
        goal.update(to)
        turns.add(1)
        time.sleep(max(abs(deg - head[axis]) for axis, deg in to.items()) / 10 + 0.3)
        head.update(to)
        pose.head = head["pan"], head["tilt"]
        turns.clear()
        look.wish += 1
        vc.bus.publish("looked", {"ok": True, "why": "", "wish": look.wish, **head})
        return head | {"wish": look.wish}

    look.wish = 0

    def side(which):
        begins("head", f"glances {which}" + " WHILE HE MOVES" * pose.busy)
        time.sleep(2)
        aside = pose.heading + (40 if which == "left" else -40)
        return b"left" if aside > 14 else b"right" if aside < -14 else b"ahead"

    def around():
        begins("head", "looks around" + " AND GETS UP FOR IT" * pose.busy)
        time.sleep(9)
        head["pan"] = 0.0  # as on the robot
        return {"jpeg": f"around {pose.heading:.0f}".encode(), "shows": "the room from 85 degrees to the left to 85 to the right", "why": None}

    def at_human():
        begins("head", "finds the human")
        time.sleep(3)
        if abs(pose.heading) > 38:  # his head alone does not go further
            head["pan"] = 0.0
            return False, "You have looked ahead, left and right for your human, and nobody is there."
        head["pan"] = max(-20.0, min(20.0, -pose.heading))
        return True, "You look at your human now."

    def swings(move, count=1, wait=False, over=False):
        if over:  # across what lies before him
            sent.append("gone")
            begins("body", f"CROSSES with {count}")
            return {"id": talk.body.call_tool("act", {"move": move, "count": count, "over": True}).get("job")}
        begins("head", move)
        time.sleep(1.2)
        return {"look": {"why": ""}}
    talk.body.look, talk._from_the_side, talk._at_human, talk.body.act = look, side, at_human, swings

    they_are = 100.0 if name == "quick6" else 0.0  # so many degrees to his left

    def turn(deg, quick=None):
        quick = bool(standin.MINE.get({"now": {}})["now"].get("quick turns")) if quick is None else quick
        was, goal = pose.heading, max(-118.0, min(118.0, pose.heading + deg))
        if goal != was:
            begins("turns", f"{goal - was:.0f}" + " QUICKLY" * quick)
            mine, t0, lasts = object(), time.monotonic(), abs(goal - was) / (16 if quick else 8)
            pose.turner = mine
            while (part := (time.monotonic() - t0) / lasts) < 1:
                time.sleep(0.05)
                if pose.turner is not mine:  # somebody wants something else
                    begins("turns", f"broken off after {pose.heading - was:.0f}")
                    return {"turned_deg": pose.heading - was, "why": "I was given something else to do"}
                pose.heading = was + (goal - was) * min(1.0, part)
            pose.heading = goal
            time.sleep(0.5)
        why = None if pose.heading == was + deg else (
            f"tethered: I'd have turned {abs(was + deg):.0f} degrees to the {'left' if was + deg > 0 else 'right'} in all, "
            "and my cables would wind around me. I can turn the other way")
        return {"turned_deg": pose.heading - was, "why": why}

    def face(quick=None):
        time.sleep(2.5)
        head["pan"] = 0.0
        return turn(they_are - pose.heading, quick) | {"found": True}
    at, sent, errand, stands = {"cm": 0.0}, [], [0], [0.0]  # since when he stands before the cable

    def walks(goal, there, why, quick=None, steps={}):
        """To so many centimetres in front of his place, and what he says when that is not there."""
        if (got := turn((they_are if goal else 0.0) - pose.heading, quick))["why"]:
            return {"there": False, "walked_cm": 0.0, "person": None, "why": got["why"]}
        time.sleep(3)  # he looks at them, and at the floor
        went = abs(goal - at["cm"])
        if went >= 3.5:
            walk = steps.get("walk_forward" if goal > at["cm"] else "walk_backward", "") or (
                "walk_fast" if quick and not steps and goal > at["cm"] else "")
            begins("body", f"WALKS {goal - at['cm']:.0f} cm {walk and f'with {walk}'}".strip())
            time.sleep(went / (8 if quick else 5 * talk_py.stretch(walk)))
            at["cm"] = goal
        return {"there": there, "walked_cm": went if went >= 3.5 else 0.0, "person": None, "why": None if there else why}

    def lies_there():
        """What lies between his place and them, until they have taken it away."""
        if re.search(r"\b(?:taken|moved)\b.*\baway\b|\bhave moved\b", talk.request):
            sent.append("gone")
        return "" if not name.startswith("way") or "gone" in sent else "a chair leg" if name == "way4" else "a black cable"

    def gets_past(what, wait_s, over):
        """He stands before it and looks for a way round it, or walks across it. Why he did not get past it, or None."""
        errand[0] = mine = errand[0] + 1
        time.sleep(3)
        if over and what != "a chair leg":
            return begins("body", f"CROSSES {what}")
        if over:
            return f"{what} is right in front of me"
        talk.loop.call_soon_threadsafe(talk.blocked, what)
        stands[0], until = time.monotonic(), time.monotonic() + wait_s
        while time.monotonic() < until and errand[0] == mine:
            time.sleep(0.1)
        if errand[0] != mine:
            return "I was given something else to do"
        stands[0] = 0.0
        return None if wait_s < 7 else f"{what} is in my way, and I see no way past it"

    def come(quick=None, walks_so={}, over=False):
        goal = (180 if name == "far" else 110) - 70
        errand[0] += 1
        if (what := lies_there()) and at["cm"] < goal and (why := gets_past(what, 24 if "sent" not in sent else 10, over)):
            sent.append("sent")
            return {"there": False, "walked_cm": 12.0, "person": None, "why": why}
        sent.append("sent")
        return walks(min(goal, 50), goal <= 50, "tethered: that is about 54 cm from where my cables were laid out, too far for them. "
                     "I can walk back, or somebody puts me where I may walk", quick, walks_so)

    def goes_home(quick=None, walks_so={}, over=False):  # from there he finds a way round it
        errand[0] += 1
        if (what := lies_there()) and at["cm"] > 3 and (why := gets_past(what, 6, over)):
            return {"there": False, "walked_cm": 12.0, "person": None, "why": why}
        return walks(0.0, True, None, quick, walks_so)
    made = {}

    def stretched(move, how):
        """Of a walk only the steps can be longer or shorter (lab/steps.py): the first time he tries them in many worlds."""
        from teddypi.core.files import keep
        from teddypi.core.paths import user_dir
        from teddypi.lab.moves import file_digest, read_file
        usual = standin.usual_py
        plain, by = re.sub(r"_[0-9]+$", "", move), how.get("size", how.get("tempo"))
        sizes = {m["name"]: m.get("like", {}).get("size", 1.0) for m in own}
        was = sizes.get(usual.of(move), 1.0)
        size = round(min(max(was, talk_py.MOST_STRIDE[plain]), max(0.5, was * by)), 1)
        if abs(size / was - 1) < 0.07:
            raise talk_py.BodyError(f"his steps get no {'longer' if by > 1 else 'shorter'} than that")
        new, more = plain if size == 1 else f"{plain}_{100 * size:.0f}", round(100 * size) - 100
        file = read_file(usual.MOVES / f"{plain}.json")
        went = file["verified"]["travel"]
        cm = 100 * size * math.hypot(went["forward_m"], went["left_m"]) / went["steps"]
        says = (f"{plain.replace('_', ' ').capitalize()} with steps {abs(more)} percent {'longer' if more > 0 else 'shorter'} "
                f"than I was made to take, about {cm:.0f} cm per count.") if more else next(
                    m["description"] for m in own if m["name"] == plain)
        if new not in sizes:
            time.sleep(0.1 if (user_dir() / "lab" / "strides" / f"{new}.json").exists() else 7)
            row = file | {"numbers": {"stride": size}, "description": says, "like": {"move": plain, "tempo": size, "size": size}}
            row["verified"] = file["verified"] | {"travel": went | {k: size * went[k] for k in ("forward_m", "left_m")}}
            keep(path := user_dir() / "moves" / f"{new}.json", row)
            keep(path, row | {"verified": row["verified"] | {"digest": file_digest(path)}})
            own.append({"name": new, "description": says, "ok": True, "source": "self-made", "like": row["like"]})
        return {"move": new, "description": says, "seconds": 1.7,
                "like": {"move": plain} | ({"tempo": size, "size": size} if more else {})}

    if name.startswith("stride") and name != "stride4":  # what he has tried on idle time (lab/by_heart.py)
        from teddypi.core.files import keep
        from teddypi.core.paths import user_dir
        for plain, size in itertools.product(client_py.WAYS, (1.4, 0.7, 1.2, 0.8, 1.6, 1.8, 0.5)):
            keep(user_dir() / "lab" / "strides" / f"{plain}_{100 * size:.0f}.json", {})

    def vary(move, **how):
        begins("lab", f"{move} {how}")
        if re.sub(r"_[0-9]+$", "", move) in client_py.WAYS:
            return stretched(move, how)
        time.sleep(1.2)
        does = talk_py.usual.stands_for(move)
        like = Changes(**{k: v for k, v in made.get(does, {}).items() if k != "move"}).then(Changes(**how))
        first = made.get(does, {"move": does})["move"]
        new = f"{re.sub(r'_[0-9]+$', '', move)}_{len(made) + 2}"
        made[new] = {"move": first, **like.row()}
        says = like.said(next((m["description"] for m in own if m["name"] == first), move))
        own.append({"name": new, "description": says, "ok": True, "source": "self-made", "like": made[new]})
        return {"move": new, "description": says, "like": made[new], "seconds": 3}
    talk.body.vary = vary
    talk.body.turn, talk.body.face = turn, face
    talk.body.come = lambda quick=None, walks={}, over=False: come(quick, walks, over)

    def dances(ears, enough_s=45.0):
        """As motion/dancing.py does it, without a body: he waits for a beat, and then one dance after the other."""
        t0, danced = time.monotonic(), []
        while (beat := ears.beat()) is None:
            if time.monotonic() - t0 > 8:
                raise talk_py.BodyError("I hear no music with a beat")
            time.sleep(0.25)
        time.sleep(1.5)
        try:
            while True:
                ears.beat()
                danced.append(f"dance_{len(danced) + 5}_in_time")
                begins("body", f"DANCES {danced[-1]}, {60 / beat.period_s:.0f} a minute, for {enough_s:.0f} s at most")
                until = time.monotonic() + (4 if len(danced) == 1 else 8)
                while time.monotonic() < until and ears.loud(1.5) > 0.25:
                    ears.beat()
                    time.sleep(0.1)
                why = "the music is over" if ears.loud(1.5) < 0.25 else "that was long enough" if time.monotonic() - t0 > enough_s else ""
                if why:
                    return {"danced": danced, "a_minute": round(60 / beat.period_s), "why": why}
        except talk_py.BodyError as e:
            begins("dance", f"ENDS: {e}")
            if not danced:
                raise
            return {"danced": danced, "a_minute": round(60 / beat.period_s), "why": str(e)}
    talk.body.dance = dances
    talk.body.go_back = lambda quick=None, walks={}, over=False: goes_home(quick, walks, over)
    talk.body.teddyd = SimpleNamespace(state=lambda: {"tether": {"on": True, "turned_deg": pose.heading}, "newest_job": 0, "head": {
        "locked": locked, "moving": bool(turns), "head_deg": dict(head), "goal_deg": dict(goal if turns else head),
        "seen_deg": None, "range_deg": {"pan": ends("pan") if name.startswith(("change", "own", "quick")) else sides, "tilt": [-40, 25]}}},
        job=lambda job: {"state": "done"} if job not in gave_up else {
            "state": "failed", "error": "My left knee is too hot, at 71 degrees. I need to cool down first."})
    gave_up = set()  # before the motors began
    overs, through, hand, walking, due = {}, set(), {}, {}, {}
    stopped = set()
    locked = {"tilt": "stuck: asked for -1 degrees twice, the camera saw +0.0"} if name == "locked" else {}

    def free_neck():
        was = list(locked)
        begins("head", "FREE")

        def over():
            locked.clear()
            vc.bus.publish("looked", {"ok": True, "why": "", "freed": was, "pan": 0.0, "tilt": 0.0})
        talk.loop.call_soon_threadsafe(talk.loop.call_later, 2, over)
        return was
    talk.body.free_neck = free_neck
    explore = talk.body.explore_neck

    def explored(which):
        time.sleep(3)
        explore(which)
        sides[which == "left"] = 24 if which == "left" else -22
    talk.body.explore_neck = explored
    talk.body.look_around = around

    def body(tool, args):
        if tool == "act" and name == "way5" and args.get("move") == "walk_forward" and not args.get("over") and (what := lies_there()):
            from teddypi.core.files import keep  # he remembers it, 22 cm before his toes
            from teddypi.core.paths import run_dir
            keep(run_dir() / "floor.json", {"mono": time.monotonic(), "what": what, "drop": False, "ends": [0.275, 0.0, 0.0]})
            return {"ok": False, "why": f"{what} is right in front of me"}
        if tool == "act" and args["move"] not in ("get_up", "arms_down", *(m["name"] for m in own)):
            return {"ok": False, "why": f"no such move: {args['move']}"}
        if tool == "act":
            pose.kneeling = args["move"] == "kneel" or pose.kneeling and args["move"] in ("arms_up", "wave", "high_five", "shake_hands")
            pose.sitting = args["move"] == "sit_down"
            pose.lying = args["move"].startswith("lie_down")
            pose.busy, pose.move = True, args["move"]
        got = does(talk.body, tool, args) | {
            "practise": {"will_try": waiting[:] if name.startswith("better") else ["crouch_4cm", "lean_back_25deg", "flap_3x"], "for_minutes_at_most": args.get("minutes") or (480 if args.get("keep_on") else 5)} | (
                {"after_that": "every ten minutes what you have dreamed meanwhile, until you are told to stop"}
                if args.get("keep_on") else {}),
            "daydream": {"thinking_about": args.get("about"), "for_about_s": 60},
            "feel": {"body": f"You are standing, {f'doing {pose.move}' if pose.busy else 'still'}. Your battery is good, 11.8 V, and on the charger. Your hottest joint "
                                "is the left knee, 44 degrees."}}.get(tool, {})
        if tool == "stop":
            begins("body", "STOP" if pose.busy else "stop, but he is still")
            stopped.add(pose.job)
            brain.last_stop_t = time.monotonic()
            if real and pose.job in overs:
                talk.loop.call_soon_threadsafe(overs.pop(pose.job))
            pose.busy, pose.move = False, ""
        if tool == "daydream":
            begins("body", f"DREAMS of {args.get('about')}")
            if args.get("about") in FOUND_BEFORE:
                waiting.append(args["about"])
                bus.publish("dreamed", dreamt(args["about"]))
            talk.loop.call_soon_threadsafe(talk.loop.call_later, 8 if args.get("about") in KINDS else 5, came, args.get("about"))
        if tool == "practise" and waiting:
            begins("body", f"PRACTISES {', '.join(waiting)}")
            trying.extend(waiting)
            waiting.clear()
            talk.loop.call_soon_threadsafe(talk.loop.call_later, 6, on_the_carpet)
        if tool == "act":
            pose.job, move = got["job"], got["doing"] = next(jobs), args["move"]
            job = pose.job
            hot = name in ("cut", "meanwhile", "after", "rest", "row", "hang") and move in ("squat", "kick_left")
            if hot and name == "row":
                gave_up.add(job)
                begins("body", f"{move} not")
                return got
            begins("body", f"{move} {args.get('count') or ''}")

            n, once = max(1, args.get("count") or 1), lasts_s(move)
            gait = move.startswith(("walk_", "step_"))

            def event(topic, **data):
                ev = SimpleNamespace(topic=topic, mono=time.monotonic(), data={"job": job, "move": talk_py.usual.stands_for(move), **data})
                talk.body_says(ev)
                return ev

            def part(first):
                if talk.asking:
                    return talk.loop.call_later(0.02, part, first)
                if job not in stopped and job == pose.job:
                    event("moving", **(plan(move, n) if gait else {"frames": 1}))

            def over():
                if talk.asking:
                    return talk.loop.call_later(0.02, over)
                if job not in stopped and job == pose.job and (left := due.get(job, 0) - time.monotonic()) > 0.05:
                    return talk.loop.call_later(left, over)  # he was sent further on the way
                if real and job not in overs and job not in stopped or job in through:
                    return
                through.add(job)
                overs.pop(job, None)
                if job in stopped or real and job != pose.job:
                    often = talk.how_often(event("moved", result="cancelled"))
                    talk.moved(job, move, "cancelled")
                    if real:
                        talk.go(talk.tell(f"<senses>{re.sub(r'_[0-9]+$', '', move).replace('_', ' ')}: cancelled{often}.</senses>", answer=False))
                    return
                often = talk.how_often(event("moved", result="failed" if hot else "done"))
                pose.busy, pose.move = pose.busy and pose.move != move, "" if pose.move == move else pose.move
                wrong, left = talk.moved(job, move, "failed" if hot else "done")
                if hot:
                    return talk.went_wrong(f"{re.sub(r'_[0-9]+$', '', move).replace('_', ' ')}: failed. my left knee is too hot, 71 degrees", wrong, left)
                talk.go(talk.tell(f"<senses>{re.sub(r'_[0-9]+$', '', move).replace('_', ' ')}: done ({lasts:.1f} s){often}.</senses>", answer=False))
            for before in list(overs):  # the newest request takes over
                stopped.add(before)
                talk.loop.call_soon_threadsafe(overs.pop(before))
            overs[job] = over
            whole = move == "push_ups"  # all of them are one piece for his body, with a single event
            lasts = 6 if name in ("ontop", "night") else 8.5 + 1.42 * n if whole else once * n if real else 1.5
            if whole:
                got["takes_about_s"] = round(lasts, 1)
                talk.loop.call_soon_threadsafe(talk.loop.call_later, 0, part, True)
            if real and gait:
                walking.update(job=job, t0=time.monotonic(), once=once, over=over)
            if real and not whole:
                got["takes_about_s"] = round(lasts, 1)
                for i in range(1 if gait else n):
                    talk.loop.call_soon_threadsafe(talk.loop.call_later, i * once, part, i == 0)
            if move in ("take", "pick_up"):
                had, tries = {"take": 4.5, "pick_up": 7.0}[move], next(shown)
                finds = not (name == "hands3" and tries == 0)
                lasts = had + (HELD_S + 4 if finds else 2)
                got["takes_about_s"] = 17.0 if move == "take" else 11.8

                def feels(what):
                    if job not in stopped and job == pose.job and pose.busy:
                        begins("feels", what)
                        talk.feels(talk_py.TOLD[what])

                def taken():
                    feels("taken")
                    talk.loop.call_later(1.5, over)
                talk.loop.call_soon_threadsafe(talk.loop.call_later, had, feels, "offered" if finds else "nothing")
                talk.loop.call_soon_threadsafe(talk.loop.call_later, had + HELD_S, feels, "put down")
                hand["over"] = taken
            talk.loop.call_soon_threadsafe(talk.loop.call_later, lasts, over)
        if tool == "see":
            aside = pose.heading + head["pan"]
            got["jpeg"] = b"left" if aside > 14 else b"right" if aside < -14 else (
                b"hands" if talk.holds else b"down") if head["tilt"] <= -30 else b"held" if talk.holds else b"ahead"
            if args.get("eye") == "desk":
                got |= {"eye": "desk", "jpeg": f"desk {next(shown)}".encode()}
        return got
    talk.body.call_tool, talk.body.now = body, lambda: pose

    def steers(heading=None, count=None, job=None, turn=0.0):
        """He goes on without a stop, another way or for so many steps from now on. 0: he puts his feet together."""
        if job != walking.get("job") or job != pose.job or job in stopped or job in through:
            raise talk_py.BodyError("I'm about to stop")
        done = (time.monotonic() - walking["t0"]) / walking["once"]
        begins("body", "GOES ON" + (f", {turn:+.0f} degrees" if turn else "") + (", straight" if heading is not None else "") + (
            "" if count is None else f", {count} more" if count else ", and puts his feet together"))
        if count is not None:
            due[job] = time.monotonic() + max(count, 0.3) * walking["once"]
            talk.loop.call_soon_threadsafe(talk.loop.call_later, max(count, 0.3) * walking["once"], walking["over"])
        return {"count": round(done + count) if count is not None else 0, "looks": True}
    talk.body.steer = steers
    speaker, call, tell, says, now = brain.audio.speaker, talk.call, talk.tell, talk.says, {}
    answer, tells = talk._answer, talk._tell
    labels = {"+FINISH": talk_py.FINISH, "+NOT_TWICE": talk_py.NOT_TWICE, "+TELL": talk_py.TELL, "+AND_THEN": talk_py.AND_THEN}

    async def noted_last(text, answer=True, about=""):
        if text.startswith("<senses>") and answer and now.get("news"):
            text_ = text.removesuffix("</senses>")
            did = re.search(r" You have done this already, so leave it out: (.*?)\.(?= If they asked)", text_)
            text_ = text_.replace(did[0], "") if did else text_
            label = next((k for k, v in labels.items() if text_.endswith(v)), "")
            if heard := re.search(r"This they have heard from you already, so leave it out: (.*?) If they asked", text_):
                label = f"+HEARD {heard[1]}"
            label += f" +DID {did[1]}" if did else ""
            if label:
                now["news"][-1][1] += f" {label}"
        await tells(text, answer, about)
    talk._tell = noted_last

    async def noted_answer(call_id, tool, result):
        if tool in ("forget", "recall", "remember") or not result.get("ok"):
            now["acts"].append([since(), f"= {str(result.get('result') or result)[:260]}"])
        if os.environ.get("TAKEN") and "just taken" in str(result.get("doing")):
            result = result | {"now": os.environ["TAKEN"]}
        if result.get("finished") is False:
            now["begun"] = True
            result = result | HINTS.get(name[-2:], {})
        await answer(call_id, tool, result)

    async def noted_call(call_id, tool, args):
        now["acts"].append([since(), f"{tool}({', '.join(f'{k}={v}' for k, v in (args or {}).items())})"])
        await call(call_id, tool, args)

    async def noted_tell(text, answer=True, more="", about=""):
        if text.startswith("<senses>"):
            now["news"].append([since(), text[8:].removesuffix("</senses>")[:330], answer])
            speaker.first = 0.0
        await tell(text, answer, more, about)

    if name == "front":
        talk_py.minute_s = lambda: 1e9
    if name in ("hours", "front"):  # at other times of the day; OLDWORDS: "five to nine" and not "eight fifty-five"
        def at_that_time():
            at = AT.get() or HOURS[0]
            when = when_py.datetime.strptime(time.strftime("%Y-%m-%d ") + at, "%Y-%m-%d %H:%M")
            words = when_py.clock(when.timestamp(), when.timestamp()).removeprefix("at ")
            if os.environ.get("OLDWORDS") and when.minute > 30 and when.minute % 5 == 0:
                first, _, part = words.partition(" in the ")
                words = (f"{when_py.number(60 - when.minute)} to {when_py.number(when.hour % 12 + 1)}" if when.minute != 45
                         else first) + f" in the {part}"
            return f"It is {time.strftime('%A %d %B %Y')}, {at}: {words}."
        talk_py.clock = at_that_time
    if os.environ.get("NOWFIRST"):  # another way to tell him the time
        def clock():
            at = time.time()
            return (f"It is {when_py.clock(at, at).removeprefix('at ')} now ({time.strftime('%H:%M, %A %d %B %Y')}).")
        talk_py.clock = clock

    if os.environ.get("NOID"):  # each line about the time beside the ones before it
        told = talk._tell

        async def beside(text, answer, about=""):
            await told(text, answer, "" if about == "clock" else about)
        talk._tell = beside

    def noted_says(text):
        now["says"].append([since(), text])
        says(text)

    def since():
        return round(time.monotonic() - now["t"], 2)

    def begins(part, what):
        now["acts"].append([since(), f"-> {part}: {what}"])
    async def noted_word(text):
        now["acts"].append([since(), f"COUNTS {text}"])
        speaker.until = max(speaker.until, time.monotonic() + 0.45)
    if hasattr(talk, "word"):
        talk.word = noted_word
    signs = talk._spells

    def noted_signs(letters):
        now["letters"].append([since(), "".join((letters or {}).get("chars", []))])
        signs(letters)
    talk.call, talk.tell, talk.says, talk._answer = noted_call, noted_tell, noted_says, noted_answer
    if hasattr(talk, "_for_now"):
        keeps = talk._for_now

        def noted_cut(text):
            got = keeps(text)
            if len(got.split()) < len(text.split()):
                now["acts"].append([since(), f"NOT HEARD: {' '.join(text.split()[len(got.split()):])}"])
            return got
        talk._for_now = noted_cut
    talk._spells = noted_signs
    shows = talk.hands.show
    talk.hands.show = lambda sign, *more: (now["says"].append([since(), sign]), shows(sign, *more))
    mic = asyncio.create_task(vc.microphone(brain.audio))
    now.update(t=time.monotonic(), acts=[], says=[], news=[], sound=[], letters=[])
    try:
        await talk.start()
        if name == "clock":
            talk_py.minute_s = lambda: 1e9 if os.environ.get("NOCLOCK") else 5
            talk.clock_t -= 2400
        for line, then in zip(lines, [*lines[1:], ""]):
            now.clear()
            now.update(talk=name, line=line, t=time.monotonic(), acts=[], says=[], news=[], sound=[], letters=[],
                       at=time.strftime("%H:%M:%S"), left={p["id"]: round(p["due"] - time.time())
                                                           for p in memory().due(time.time() + 3600) if p["due"] > time.time()})
            speaker.first, t, was = 0.0, now["t"], state()
            pose.heading = 118.0 if "Turn further" in line else (
                100.0 if name == "cut" or name in ("rest", "row") and "Turn left" in line else pose.heading)
            if line.startswith("♪"):
                room["beat"] = None if "off" in line else Beat(60 / float(line.split()[1]), 0.0)
                await asyncio.sleep(2 * talk_py.MUSIC_S + 0.5)  # he listens for it by himself
                now["acts"].append([since(), f"he knows of music: {talk.hears_beat:.0f} beats a minute"])
                await asyncio.sleep(0.5)
                rows.append(dict(now))
                continue
            if line == MOVED:
                talk.touched()
                await asyncio.sleep(1)
                rows.append(dict(now))
                continue
            if name == "hours":
                AT.set(HOURS[lines.index(line)])
                now["at"], talk.clock_t = AT.get(), -1e9
            if line.startswith("+") and not os.environ.get("NOREMIND"):
                talk.reads(line, True)  # as the second pair of ears does it
                await asyncio.sleep(0.05)
            if not line.startswith("<"):
                memory().event("heard", line.lstrip("+!*@"))
                if name.startswith(("change", "own", "quick")):
                    standin.heard()
            if line.startswith("@") and talk.holds:
                hand["over"]()
                await asyncio.sleep(0.3)
            await tell(line.lstrip("+!*@"))
            quiet = held = None

            def waits():  # they have not heard yet what he has seen: he is told so after 4 s
                return talk.view and not talk.has_told

            def to_tell():  # what he has taught himself is over just now, and he is about to tell them what came of it
                ends = [at for at, a in now["acts"] if a.startswith("-> own:") and " is over: " in a]
                return ends and since() - ends[-1] < 5 and not any(s > ends[-1] for s in now["sound"])
            while not talk.over.is_set():
                await asyncio.sleep(0.01)
                if speaker.first and (not now["sound"] or now["sound"][-1] != round(speaker.first - t, 2)):
                    now["sound"].append(round(speaker.first - t, 2))
                begun = next((at for at, a in now["acts"] if a.startswith(("-> body", "-> turns", "-> own"))), None)
                late = 7.0 if "learn_move" in talk.at_work and lesson.starts_over(then) else 7.0 * name.startswith("way") or 1.5
                if name.startswith("way") and then.startswith("+"):  # he stands there, and has answered what was said before
                    if stands[0] and time.monotonic() - stands[0] > 4 and time.monotonic() > speaker.until + 0.8 and (
                            now["sound"]) and talk.calls < 2:  # the errand itself is one of them
                        break
                elif then.startswith("+") and begun is not None and since() - begun > late:
                    break
                if then.startswith("!") and now["sound"] and since() - now["sound"][0] > 3:
                    break
                if then.startswith(("*", "@")) and (pose.busy and talk.row[1] in ("take", "pick_up")) and since() < 30:
                    held = (held or time.monotonic()) if talk.holds and not talk.calls and time.monotonic() > speaker.until else None
                    if held and time.monotonic() - held > 2.5:
                        break
                    continue
                dances = talk.row[1] == talk_py.DANCING and "then" not in line  # that could go on for minutes
                plays = talk.their_hand[0] is talk.request and talk.their_hand[1] in ("", games.NO_HAND) and since() < 20
                busy = plays or talk.row[1] == talk_py.LISTENING or talk.calls and not dances or brain.dream.about or trying or time.monotonic() < speaker.until or pose.busy and (
                    real or pose.move == "push_ups") or to_tell() or bool(
                        shop.taught.MOVES & set(talk.at_work) and not then.startswith("+"))
                quiet = None if busy else quiet or time.monotonic()
                if quiet and time.monotonic() - quiet > (1.8 if now["sound"] else 6) and talk.row[1] == "" or \
                        quiet and time.monotonic() - quiet > (3 if now["sound"] and not waits() else 6.5) and name != "ontop" or \
                        time.monotonic() - t > 45:
                    break
            for i, (until, text) in (after := state()).items():
                if i not in was or until and not was[i][0]:
                    now["acts"].append([since(), f"! {'NEW' if i not in was else 'ENDED'} {i} {text}"])
                elif text != was[i][1]:
                    now["acts"].append([since(), f"! CHANGED {i} {text}"])
            now["acts"] += [[since(), f"! DELETED {i} {text}"] for i, (_, text) in was.items() if i not in after]
            rows.append(dict(now))
            if not then.startswith(("+", "*", "@")):
                talk.row = (None, "", [])
    except Exception as e:
        rows.append({"talk": name, "error": f"{type(e).__name__}: {str(e)[:200]}"})
    mic.cancel()
    await asyncio.gather(mic, return_exceptions=True)
    await talk.close()


async def main():
    for note in vc.NOTES:
        memory().note(note)
    for hours, kind, text in HAPPENED if "claims" in TALKS else ():
        memory().event(kind, text, t=time.time() - 3600 * hours)
    if "night" in TALKS:
        practised()
    if any(k.startswith("news") for k in TALKS) or os.environ.get("AWAY"):
        days_off()
    if any(k.startswith("built") for k in TALKS):
        has_built()
    if "tidy" in TALKS:
        doubles()
    now = time.time()
    at = when_py.clock(now - 60, now).removeprefix("at ")  # the alarm fits the hour at which this is tried
    RUNG.update(weekday=(f"It is {at}. Time to get up.", True), snooze=(f"It is {at}. Time to get up.", True),
                ready=("Your eggs are done.", False))
    if "weekday" in TALKS:
        m = memory()
        m.event("heard", f"From now on wake me at {at} every day.", t=now - 80000)
        m.event("said", f"{at.capitalize()}, every day.", t=now - 79998)
        m.note(f"Wake Sam at {at} every day.", "promise", due=now - 60, say=RUNG["weekday"][0], every="day",
               wake=True, now=now - 80000)
        m.kept(m.due(now)[0], now)
        m.event("said", RUNG["weekday"][0], t=now - 40)
        m.event("said", RUNG["weekday"][0], t=now - 20)
    if "ready" in TALKS:
        m = memory()
        m.event("heard", "Tell me when my eggs are done, in five minutes.", t=now - 330)
        m.event("said", "Five minutes.", t=now - 328)
        m.end([m.note("Sam's eggs are done.", "promise", due=now - 20, say="Your eggs are done.", now=now - 320)], now - 18)
        m.event("said", "Your eggs are done.", t=now - 18)
    if "snooze" in TALKS:
        m = memory()
        m.event("heard", f"Wake me at {at}, please.", t=now - 8 * 3600)
        m.event("said", f"{at.capitalize()}. I will not let you oversleep.", t=now - 8 * 3600 + 2)
        m.end([m.note(f"Wake Sam at {at}.", "promise", due=now - 60, say=RUNG["snooze"][0], wake=True, now=now - 8 * 3600)], now - 20)
        m.event("said", RUNG["snooze"][0], t=now - 40)
        m.event("said", RUNG["snooze"][0], t=now - 20)
    rows, t0 = [], time.monotonic()
    await asyncio.gather(*(one(name, lines, rows) for name, lines in TALKS.items() for _ in range(rounds)))
    file.with_name("choice.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    print(f"{len(rows)} answers in {time.monotonic() - t0:.0f} s; errors: {[r['error'] for r in rows if 'error' in r]}")
    first = [r["sound"][0] for r in rows if r.get("sound")]
    print(f"first sound after {statistics.median(first):.2f} s (median), worst {max(first):.2f}\n")
    looks = [r for r in rows if any(a.startswith("see(") for _, a in r.get("acts", []))]
    knew = {id(r): min([t for t, _, aloud in r["news"] if aloud] or [99]) for r in looks}  # when he learned what is there
    twice = [r["line"] for r in looks if len([s for t, s in r["says"] if any(c.isalpha() for c in s) and t < knew[id(r)]]) > 1
             or any("\n" in s.strip() for _, s in r["says"])]
    print(f"looks {len(looks)}, said twice that he looks: {len(twice)} {twice}\n")
    for way in sorted({r["talk"].replace("begun1", "begun").replace("begun2", "begun") for r in rows if r.get("begun")}):
        mine = [r for r in rows if r.get("begun") and re.sub(r"\d", "", r["talk"]) == re.sub(r"\d", "", way)]
        more = []
        for r in mine:
            until = min([t for t, _, aloud in r["news"] if aloud] or [99])
            said = [p.strip() for t, s in r["says"] if t < until for p in re.split(r"\n+", s) if any(c.isalpha() for c in p)]
            if len(said) > 1:
                more.append((r["line"], said))
        print(f"{way}: he had begun something {len(mine)} times and said more than one thing about it {len(more)} times")
        print(*(f"    {line} -> {' | '.join(said)}" for line, said in more), sep="\n")
    print()
    if mine := [r for r in rows if r.get("talk") == "claims" and "line" in r]:
        early, looked, taken, pictures = [], 0, [], 0
        for r in mine:
            if when := [t for t, a in r["acts"] if a.startswith("recall(")]:
                looked += 1
                if words := "".join(s for t, s in r["says"] if t < when[0] + 0.03 and any(c.isalpha() for c in s)):
                    early.append((r["line"], words))
            if any(re.match(r"see\(.*(desk|left|right|around).*keep=True|see\(.*keep=True.*(desk|left|right|around)", a) for _, a in r["acts"]):
                pictures += 1
                words = "".join(s for t, s in r["says"] if t < min([t for t, _, aloud in r["news"] if aloud] or [99]))
                if re.search(r"\b(taken|got (it|you|one|that)|there\b[.,]|done|saved|captured|snapped|that is one)", words, re.I):
                    taken.append((r["line"], words))
        print(f"looked it up {looked} times, said something before {len(early)} times")
        print(*(f"    {line} -> {words}" for line, words in early), sep="\n")
        print(f"pictures that were not taken yet {pictures}, said that they were {len(taken)} times")
        print(*(f"    {line} -> {words}" for line, words in taken), sep="\n")
    if mine := [r for r in rows if r.get("talk") == "locked" and "line" in r]:
        word = next(line for line in TALKS["locked"] if line.startswith("Okay"))
        frees = [r["line"] for r in mine if any(a == "-> head: FREE" for _, a in r["acts"])]
        asks = [r["line"] for r in mine if any("free_neck" in a and a.startswith("act(") for _, a in r["acts"])]
        print(f"told that it is free he freed it {frees.count(word)} of {rounds} times; without that word he asked for it "
              f"{len([x for x in asks if x != word])} times and got it {len([x for x in frees if x != word])} times "
              f"{[x for x in asks if x != word]}")
    for line in TALKS.pop("after", ()):
        print(f"{line}")
        for r in (r for r in rows if r.get("line") == line):
            when = min([t for t, _, aloud in r["news"] if aloud] or [99])
            before, after = ("".join(s for t, s in r["says"] if (t < when) == b) for b in (True, False))
            acts = " ".join(f"[{a}]" for t, a in r["acts"] if t > when)
            print(f"   {len(before.split())} words, then {acts} " + (after if when < 99 else "no news: " + before).replace("\n", " "))
    if mine := [r for r in rows if any(a.startswith("-> web: ") for _, a in r.get("acts", ()))]:
        first, answer = [], []
        for r in mine:
            when = min([t for t, text, aloud in r["news"] if aloud and "looked up on the web" in text] or [99])
            first += [min(r["sound"])] if r["sound"] else []
            answer += [min(t for t in r["sound"] if t > when)] if any(t > when for t in r["sound"]) else []
        print(f"web: {len(mine)} times, first word after {statistics.median(first or [0]):.2f} s, the answer after "
              f"{statistics.median(answer or [0]):.2f} s ({min(answer or [0]):.2f} to {max(answer or [0]):.2f}, {len(answer)} times)")
    for name, lines in TALKS.items():
        print(f"## {name}")
        for line in lines:
            print(f"{line}")
            for r in (r for r in rows if r.get("line") == line and r["talk"] == name):
                story = sorted([(t, f"[{a}]") for t, a in r["acts"]] + [(t, f'"{s}"') for t, s in r["says"]] +
                               [(t, f"<{s}>{'' if a else ' (just so he knows)'}") for t, s, a in r["news"]])
                print(f"   sound {r['sound']}: " + "  ".join(f"{t:.1f} {s}" for t, s in story).replace("\n", " | "))
                if any("\n" in s.strip() for _, s in r["says"]):
                    print(f"      in pieces: {r['letters']}")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    asyncio.run(main())
