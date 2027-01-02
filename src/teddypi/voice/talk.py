"""A voice with a head of its own: one live model that hears the room, answers in his voice and moves his body.

`Talk` is everything such a conversation needs whatever the provider is: who he is and what he knows (the prompt), what
he can do (the tools and their answers) and what is said going into the memory. eleven.py and gemini_live.py add the wire.

The model answers at once and by itself. What needs more thought it hands to the deep brain (`think`, live.py) and goes on
talking; the answer is spoken when it comes. Two things never depend on it: "stop" (the companion engine reads along and
stops the body itself) and the words he has to say exactly (`say`).
"""

from __future__ import annotations

import asyncio
import difflib
import itertools
import json
import logging
import math
import os
import re
import threading
import time
from collections import Counter, deque
from collections.abc import Callable, Container, Coroutine, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import Future, wait
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from functools import partial
from operator import itemgetter
from types import SimpleNamespace

import numpy as np

from teddypi import abilities, workshop
from teddypi.companion import sight
from teddypi.companion.attention import NAME_FIRST, SO, STOP_ANY, commands
from teddypi.companion.sight import MODEST
from teddypi.core import bus, overlay, settings
from teddypi.core.client import BLINDLY, LIKE, LOOKS, WAYS, BodyClient, BodyError
from teddypi.core.feed import BodyState, Eye
from teddypi.core.files import kept
from teddypi.core.paths import run_dir, user_dir
from teddypi.home import desk
from teddypi.mind import accounts, models, myself, pictures, since, soul, when
from teddypi.mind import tools as memory_tools
from teddypi.mind.memory import alike, memory, working_memory
from teddypi.mind.tools import PICTURE, WHICH_TOWN, Tool, for_the_web
from teddypi.motion import gait, neck, usual
from teddypi.motion.beat import HEARS_S, Beat, Ears
from teddypi.motion.around import (
    NEAR_DEG,
    QUIET_S,
    SIDE_DEG,
    Ended,
    Turning,
    find,
    measured,
    pixels,
    sides,
    turns_quickly,
)
from teddypi.motion.grip import TOLD, Numbers
from teddypi.motion.tunes import TUNES
from teddypi.teddyd.pulse import ports
from teddypi.voice import countdown, games, lesson
from teddypi.voice.audio import LOUDEST, MIC_RATE, NEVER, NORMAL, SOFTEST
from teddypi.voice.changes import (
    ANGLE,
    AS_EVER,
    BIGGER,
    COMPARED,
    FURTHER,
    LONGER,
    MANY_STEPS,
    PACES,
    PARTS,
    QUICK,
    SMALLER,
    TO_ITS_END,
    WAY,
    angle,
    as_who,
    changes,
    enough_so_far,
    further,
    how_many,
    on_his_way,
    quicker,
    round_to,
    strides,
    which_ones,
)
from teddypi.voice.hands import Hands
from teddypi.voice.lesson import (
    ARMS_FREE,
    KEEPS_NAME,
    LEARNS,
    LESSON_S,
    LET_THEM,
    MY_ARMS,
    NAME_IT,
    NAMES_S,
    STILL_IN_IT,
    TEACHES,
)
from teddypi.voice.songs import SONGS, named_in, to_dance_to

log = logging.getLogger("teddypi.voice.talk")

MEMORY_CHARS = 8000  # of memory in the prompt; `recall` finds the rest
LESSONS = 4  # of what he has learned about himself: the deep half needs all of it, a conversation hardly any
TAUGHT_CHARS = 600  # of what he has written about each thing that he has taught himself, to the end of a sentence
LOOK_S = 15  # a look may take this long
CAMERA = "opening the desk camera"  # what he does before a film, in the place of a move
SAYING = "saying that first"  # ... or before a move for which his own words are no company: "Three. Two. One." and a clap
FIRST_WORDS, FIRST_LINES = 5, 3  # so many of them he has said that for, or so many sentences. "Very well." comes before that
WORD_S, SOUND_S = 0.4, 2.0  # his last word takes so long, and the next piece of his voice may be so late
WORDS_COME_S = 1.5  # after a call he goes on writing within this time, or he has nothing to say
FEELS_S = 0.2  # before he walks he stands still and feels how he leans (motion/gait.py)
BEGINS_S = 3.0  # until his first step, when he has to look at the floor before it
AT_ONCE, MOST = 5, 20  # so often his body does a move at one go, and so often he may be asked to
# "Show me all your waves", "every kick you know", "all the ways you can wave". But not "all your waves except the small one"
ALL_OF = re.compile(r"\b(?:(?:every|each)(?: (?:single|different|one|kind|of|the|your|funny|silly))* "
                    r"|all(?: (?:of|the|your|different|kinds|ways|you|can|know|how|to|funny|silly|strange|new|special))+ )"
                    r"(\w+)", re.I)
BUT_ONE = re.compile(r"\b(?:except|but|without|apart|other than|besides|aside|not|no|never|only|left|right|hands?|arms?)\b"
                     r"|n['’]t\b", re.I)
# ... and not "which of all your waves is the best?", or "I have seen all your waves, now do a small one"
SHOWS_ALL = re.compile(r"\b(?:show|do|see|give|try|perform|through)(?: (?!(?:of|one|like|know)\b)\w+){0,3} (?:all|every"
                       r"|each)\b", re.I)
MARCH = "step_in_place"  # two steps of it are one for his body, and nobody else counts like that
# ... but of these so many, once down to the floor for all of them (`again` in its file)
IN_ONE_PIECE = {"push_ups": 10, MARCH: 2 * AT_ONCE}
# "Do push-ups": one would be a joke. "March!", "Walk like a penguin.": two steps are over before anybody has seen them
A_FEW, ONLY_ONE = {"push_ups": 3, MARCH: 8, **dict.fromkeys(LIKE, 5)}, re.compile(r"\b(?:an?|one|single) (?:push|step)", re.I)
# "Show me all your funny walks." That were thirty steps ahead, almost two metres, and for so few at a time he does not look at
# the floor first (2027-01-02). So from three of them on he takes so many steps of each, and walks back
OF_EACH, MANY_WALKS = 4, 3
WALKS_BACK = "You walk back to your place after each of them. That needs no words."
AHEAD = ("walk_forward", "walk_fast", *LIKE)
NUMBERS = [f"{when.number(n).capitalize()}." for n in range(1, MOST + 1)]  # what he says when he counts
AROUND, ASIDE = "looking around", "looking to your"  # his head goes to both sides and back, or to one of them
FACE, FACING = "face_human", "turning to your human"  # a move for `act`: he turns until he looks at whoever is there
COME, COMING = "walk_to_human", "walking to your human"  # another one, up to 70 cm in front of them
HOME, GOING = "go_back", "walking back to your place"
# One more: his own dances in time with what plays in the room, or on his music box (motion/dancing.py)
TO_MUSIC, DANCING = "dance_to_music", "dancing to the music"
LISTENING = "listening for the beat of the music, and as soon as you have it you dance to it"
LISTENS_FIRST = "Say in a few words that you listen for the beat. Then be quiet, or you do not hear it."
LISTENS_STILL = ("Say in a few words that you listen for the beat, and that you are still learning {}. Then be quiet, or "
                 "you do not hear it.")
THIS_MUSIC = re.compile(r"\b(?:to|with) (?:this|that|it|the (?:music|song|beat|tune|rhythm|radio))\b|\balong\b|\bin time\b"
                        r"|\b(?:this|that|my|our) (?:music|song|beat|tune|track|rhythm|record)\b", re.I)
YOUR_MUSIC = re.compile(r"\byour (?:own )?(?:music|song|tune)", re.I)
# "Play Jingle Bells and dance to it": he played it and stood still, danced without a song, or danced first and played it then,
# 4 of 12 times (2026-12-29)
AND_DANCE = re.compile(r"\b(?:play|put (?:\w+ ){0,3}on)\b[^.!?]*\bdanc(?:e|ing)\b", re.I)
TO_A_BEAT = re.compile(r"\bdanc(?:e|ing)\b.*\b(?:music|beat|songs?|rhythm)\b"
                       r"|\b(?:music|beat|songs?|rhythm)\b.*\bdanc(?:e|ing)\b", re.I)
A_NEW_ONE = re.compile(r"\b(?:new|make up|invent)\b", re.I)
OUT_OF_TIME = re.compile(r"\bnot\b|n['’]t\b|\b(?:off|wrong|better|more|less)\b", re.I)  # he has danced, but not as they like it
DANCE_S, MOST_DANCE_S = 45, 600  # so long he goes on when nobody says how long, and at most
LEAST_DANCE_S = 5
WITHOUT_END = re.compile(r"\b(?:until|till|keep|all (?:night|day|evening)|whole|as long as|for ?ever|don['’]t stop)\b", re.I)
NO_BEAT = ("You have listened for a while and hear no music with a beat, so you have not danced to any. What plays has to be "
           "louder, or nearer to you. A tune of your own you can always dance to")
LONG_ENOUGH = "that was long enough"
ENOUGH_NOW = {"the music is over": " Then the music was over.",
              LONG_ENOUGH: " Then you had danced enough for one go. For more of it they only have to say so."}
WHEN_OVER = re.compile(r"\b(?:then|after\w*|when|once|finish\w*|done|over|ends?)\b", re.I)
AS_NEXT = re.compile(rf"\W*(?:(?:and|ok|okay|yes|teddy|tony)\W+)*{WHEN_OVER.pattern}", re.I)  # "And then turn some more"
# "Now like a penguin.", in the middle of his zombie walk, came when that was over, 2 of 4 times (2027-01-02). "And like a
# penguin?" may do that
AFTER_THIS = re.compile(rf"{WHEN_OVER.pattern}|\bnext\b|^\W*and\b(?!\W+now\b)", re.I)
DANCE_ENDS = "you do it at once, so your dance is over now. Tell them so"  # "Waving, when the dancing is done."
IN_THE_ROOM = "You hear music in the room, about {} beats a minute. Which song it is you cannot tell."
OTHER_BEAT = 1.1  # it is another song when it is so many times as quick
MUSIC_S, GONE = 2.0, 0.25  # so often he listens whether music plays. It is over when no more than this share of it is left
# "Dance with me." "But I'll dance alongside you.", and he stood there (2026-12-29)
WILL_DANCE = re.compile(r"\bi(?:['’]ll| will|(?:['’]m| am) going to) dance\b"
                        r"(?!.*\b(?:if|when\w*|once|after|later|until|unless)\b)", re.I)
TO_DANCE = re.compile(r"^(?!.*(?:\b(?:not|never|stop|enough)\b|n['’]t\b)).*\bdance\b", re.I)
ARMS_DOWN = "arms_down"  # one more: back into the pose he is in. Asked to stand he would get up from his knees
LOOK_AT = "look_human"  # another one: his head alone finds them
NECK, TESTING = "test_neck", "finding out how far your head goes"
NECK_S, NECK_REST_S = 60, 15  # one side may take so long, and then his neck rests: a servo of it broke once
FREE_NECK, FREEING = "free_neck", "trying your neck, one small step"  # after it has locked itself
TUNE = "play_tune"  # beside whatever else he does: any of his tunes, or one of these songs
SONG = {f"play_{name}": name for name in SONGS}
LOCKED = ("your neck has locked itself and goes neither up nor down ({}). Only your human can take that off: they have to "
          "look at your neck, and then tell you that it is free. Ask them for that")
# "I am looking left. Though my head is still switched off from turning sideways, so I am not actually looking there."
ALL_OF_YOU = "all of you turns, because your neck may not. That is how you look there"
# Names that the body's own list does not have
ANOTHER = "another_way"  # one of his moves, but slower, bigger ...: he has yet to make it
THEIR_WAY = "that move, the way they want it"
MADE_HERE = {FACE, COME, HOME, TO_MUSIC, LOOK_AT, ARMS_DOWN, NECK, FREE_NECK, TUNE, *SONG, ANOTHER, "get_up"}
MEASURES = {"knee_bends"}  # moves for tools/. Asked for squats he took this one, 2 of 3 times, 20 s each (2026-12-25)
TO_THE_FLOOR = ("lie_down", "sit_down", "kneel", "push_ups", "get_up")  # out of these he may want to get up at once
LEANING_DEG = 20  # from there on he does not stand any more
# Asked how he was while he walked, he once made up a fall, and getting up broke off his walk (2026-12-24)
ON_FEET, GOES_ON = "you are on your feet, there is nothing to get up from", ". What you are doing goes on"
BACK = "turn_back"  # and what comes after a look aside
SEES = "see"  # a look, as one of a row: from where the moves before it have taken him
QUICK_TURNS = "quick_left", "quick_right"
QUICKLY = {FACE: " You have turned quickly.", COME: " You have turned and walked as quickly as you can.",
           HOME: " Where you had to turn, you turned quickly. Walking there you can do only as you always do."}
STILL = re.compile(r"\b(?:(?:fast|quick|slow)er|even|still|too|much)\b", re.I)  # than he has just gone
TURNS_HIMSELF = re.compile(r"\b(?:turn|face|rotate)", re.I)  # walking back, "a bit to the left" is about his way
WHERE_HE_WAS = re.compile(r"(?<!\byour )\bback\b(?!.*(?:\d|\b(?:degrees|half|quarter|little|bit|steps?|slightly)\b))", re.I)
TURNS = {"turn_left": "turning left", "turn_right": "turning right", BACK: "turning back",  # by degrees, not by steps
         "quick_left": "turning left quickly", "quick_right": "turning right quickly"}
ROUND = {TURNS[move]: move for move in TURNS if move != BACK}
TURN_DEG, LOOK_DEG, STEP_DEG = 45, 40, 15  # if nobody says how far; to look aside; of one step
ROUND_IT = 4  # steps to one side of where he was going, and from there on
ALL_OF_HIM = {FACE: FACING, COME: COMING, HOME: GOING} | TURNS
# On his way to them he stands before it for 10 to 15 s, looks to both sides and turns away from whoever has called him
IN_MY_WAY, LOOKS_PAST_S = "I see {} in my way. Let me find a way past.", 8
# "My body stops itself where the cable ends.", about the one that lay before his feet: to him it was his own, 3 of 4 times,
# and when he had given up he was still "looking for a way round it" (2027-01-02)
BEFORE_IT = " On the way you have seen {} on the floor in front of you. You stand before it and look for a way round."
OF_SUCH = {True: " When they tell you to step over it, do: you can walk across it.",
           False: " You cannot step over such things."}
# He walks across it, and in the simulator a stiff cable has thrown him one time in seven (docs/MOVES.md). He says so once: of
# "in your simulator that has thrown you over" he had made "I have fallen over one before" (2027-01-02)
ONE_IN_SEVEN = "It may throw you over: one time in seven it does, in your simulator. Say so"
OR_ACROSS = (f"You can walk across what lies flat, such as a cable. {ONE_IN_SEVEN}, and ask whether they take it out of your "
             "way or want you to try it all the same")
ASK_AGAIN = "Ask whether they take it out of your way or want you to walk across it"  # the rest they know
ACROSS_IT = f"your feet do not come up high enough to step over it, so you walk across it. {ONE_IN_SEVEN}, in a few words"
# "I do not step over cables. I would fall.", and no more (2027-01-02)
DO_CROSS = ("<senses>You can walk across what lies flat, such as a cable, and they want you to: call `act` with `{}` now."
            "</senses>")
GIVEN_UP = ". You have given up for now"
LIES_THERE = re.compile(r"\bis (?:in my way|right in front of me)\b")  # what his body says of it
# A yes had counted for whatever lay there: five steps straight at the leg of a chair, without a look (2027-01-02)
FLAT = re.compile(r"^(?!.*\b(?:bundle|coil\w*|pile|roll|reel|stack|tangle\w*|ball|heap|spool|bunch)\b).*"
                  r"\b(?:cable|cord|wire|lead|rope|string|ribbon|strap|(?:sheet|piece)s? of paper)s?\b"
                  r"(?=\W*$|[,.;!?]| (?:on|across|lying|from|running|along|near|by|at|in|of|and|with|that|which|there|here"
                  r"|now|please|again|for|to|before|behind)\b)", re.I)
# "Then just step over it.": five steps straight at the cable, and only then that his legs cannot do that
# "Can you get over it?" was none, and he looked for a way round it once more, three times in a row (2027-01-02)
OVER_IT = re.compile(
    r"\b(?:step(?:ping)?|climb(?:ing)?|jump(?:ing)?|hop(?:ping)?|strid(?:e|ing)|walk(?:ing)?|go(?:ing)?|march(?:ing)?"
    r"|run(?:ning)?|get(?:ting)?|com(?:e|ing))(?: \w+| to \w+)? (?:over|onto|across) (?:(?:it|them)\b"
    r"|(?:that|those|this|these)(?=\W*$|[,.;!?])"
    r"|(?:an?|the|my|your|his|her|their|that|those|this|these) (?!(?:\w+ )?(?:carpet|rug|floor|room|kitchen|hall\w*|garden"
    r"|table|desk|street|road|bridge|line|way|side|direction|afternoon|evening|morning|night|week\w*|time)\b)\w+)"
    r"|\bcross(?:ing)? (?:(?:it|them)\b(?! (?:off|out)\b)|(?:that|this)(?=\W*$|[,.;!?]))"
    r"|\b(?:cross(?:ing)?|ignor(?:e|ing)) (?:the|my|your|that|those|this|these) (?:\w+ )?(?:cable|cord|wire|rope|string|ribbon"
    r"|strap)s?\b", re.I)
# "I have to step over it every morning.", and he would have set off himself, ten steps, 10 of 12 such times (2027-01-02)
OTHERS_STEP = re.compile(r"\b(?:i(?! (?:said|say|mean[ts]?)\b)|we|they|he|she|people|(?:every|some|any|no)(?:one|body)"
                         r"|ha[ds] to|used to|(?:watch|let|help) (?:me|us|him|her|them))\b(?:(?!\byou\b)[^,.;:!?])*$", re.I)
NOT_ACROSS = re.compile(r"(?<!\bwhy )\b(?:not|never|without|instead of|rather than|don['’]?t)\b(?! (?:worry|be|mind|stop"
                        r"|hesitate|wait|think)\b)[^.!?;,]*\b(?:over|onto|across|cross(?:ing)?)\b", re.I)
AROUND_IT = re.compile(r"\b(?:a?round|past) (?:it|them|that|those|this|these|the|my|your)\b", re.I)
NOT_AGAIN = re.compile(r"\b(?:don['’]?t|not|never) (?:\w+ )?(?:do|try|like) (?:it|that|this)\b|\bnot again\b", re.I)
NAMES_IT = re.compile(r"\b(?:over|onto|across) (?:an?|the|my|your|his|her|their|that|this|those|these) "
                      r"(?!(?:and|then|now|please|too|again|for|to|with|if|when)\b)\w", re.I)
TOO_HIGH = "your feet do not come up high enough to step over {}. You walk across flat things, like a cable, and nothing else"
# His look calls one of more than 7 mm "a thick black cable" (motion/way.py), and one of 8 has thrown him 115 times of 192. He
# does not offer that, and told to he says why, once. Whoever wants it all the same gets it: his look may be wrong (2027-01-02)
TOO_THICK = ("{} is too thick to walk across: one like it throws you over more often than not, in your simulator. Say so, and "
             "ask whether they take it out of your way")
NOT_THAT_WAY = r"\b(?:not|don['’]?t) (?:try|do|go|walk|step|risk|bother)\b"
NO_TO_IT = re.compile(rf"{NOT_THAT_WAY}|\b(?:no|nope|nah|stop|wait|leave it|never ?mind|forget it|(?:rather|better) not)\b",
                       re.I)
OTHERWISE = re.compile(  # neither is this a yes, whatever else they say with it
    rf"{NOT_THAT_WAY}|\b(?:away|gone|moved|removed|took|taken|free|clear|a?round|past|beside|side|left|(?<!all )right|stop|wait"
    r"|leave it|never ?mind|forget it|(?:rather|better) not)\b", re.I)
RISK_IT = re.compile(
    r"\b(?:try|any ?way|all the same|regardless|even so|nevertheless|do it|go (?:on|ahead)|come on|risk|dare)\b", re.I)
A_YES = re.compile(r"\b(?:yes|yeah|yep|sure|ok(?:ay)?|al(?:l )?right|of course)\b", re.I)
ACROSS, SPARE_CM = 10, 12  # so many steps when he does not know how far away it is, and so many cm more than it takes
ALSO_CALLED = {FACE: "turn", BACK: "turn", COME: "walk come", HOME: "walk"} | dict.fromkeys(QUICK_TURNS, "turn")
ASTRAY = {*ALL_OF_HIM.values(), *WAYS}  # when one of these goes wrong, he is not where the next way was to begin
LEADS = {*WAYS, *TURNS} - {BACK}  # the next way: one of these
HEAD = {"left": "turning your head to the left", "right": "turning your head to the right", "up": "looking up",
        "down": "looking down", "ahead": "looking ahead", "human": "looking for your human, not found yet"}
HEAD_MOVES = {f"look_{way}": way for way in HEAD} | {"look_center": "ahead"}  # the same as moves for `act`
EYES = (*HEAD_MOVES, "look_around")  # "look_far" is a gesture
ELSEWHERE = (*ALL_OF_HIM, *WAYS, *TO_THE_FLOOR, "stand", "rest", *EYES)  # after these he sees something else than before
TO_SEE = "turn_", "quick_", "face_", "get_up", *EYES  # with these he comes to see something
TO_SEE_MORE = "look_up", "look_down"  # ... and with these he looks for what was not in the picture
# With these his feet slip, or his carpet gives way (2026-12-24): his body has to do them so often before he offers them
LEARNING = {*QUICK, *QUICK.values(), "walk_backward", "brace", "kick_left", "kick_right", "kick_left_hard", "kick_right_hard",
            "one_leg_left", "one_leg_right", "pose_crane", "pose_disco", "dance_disco", "model", "take", "pick_up", *LIKE}
TAKES = {FACE: {"turn_left", "turn_right"}, COME: QUICK.keys(), HOME: {*QUICK, *WAYS} - {"walk_fast", *LIKE},  # made of these
         TO_MUSIC: {"dance_disco"}}
OFTEN, SELDOM = 3, 10  # ... and whatever throws him over more than once in so many times he is still learning
POINTS = {*ALL_OF_HIM, *WAYS, *HEAD_MOVES}  # after these something else is ahead of him
THERE = "your head is there already"
# "60 degrees to the right, and it goes 30 further right": he looked 30, and they believed that their new limit had not counted.
# And of "57, and it goes 3 further" he made that he was still turning (2026-12-28)
MOST_DEG = 90  # as far as any neck of his may be set to go. His voice says it for "all the way"
NECKS = {"left": "neck sideways", "right": "neck sideways", "up": "neck up", "down": "neck down"}  # settings
GO_FURTHER = ("They want it further than your neck is set to go. That is for you to change: call `settings` now, with about "
              "\"{}\" and to \"{}\".")
# "Can you turn it further than that?" was "no, that is where it stops" 3 of 3 times, and he did not even try (2026-12-28)
FOR_MORE = "yes, you can: call `settings` with about \"{}\" and to \"{}\""
# With such a line in the answer to his look it was still a no, 8 of 9 times, and once a question for his deeper mind. So
# whatever he does about it instead, he hears what it takes
ITS_END = "that is only how far your neck is set to go, and you can change it yourself"
SWINGS = {"nod": "nodding", "shake_head": "shaking your head"}
HEAD_ALONE = {*HEAD.values(), *SWINGS.values()}  # beside whatever the rest of him is doing
BY_NUMBER = {*MADE_HERE, *TURNS, *HEAD_MOVES, *SWINGS}  # what their number says is not how often
# His hands are fixed: what he holds he presses between them, and with any other move it would fall (motion/grip.py).
# When he begins they have two seconds to put it there, so that is what he has to say first
HANDS = {"take": "Your open hands come up in front of you, and there is nothing in them yet. Tell them to hold it between your "
                 "hands.",
         "pick_up": "You reach for what stands right before your toes, and you have nothing yet. If it stands anywhere else, "
                    "tell them to put it there."}
TO_DO = {"take": "to take things", "pick_up": "to pick things up", TO_MUSIC: "to dance to music",
         COME: "to walk to your human"} | dict.fromkeys(
    QUICK_TURNS, "to turn that quickly")
HANDS_DEG = -46  # his head goes down so far to see what he holds: ahead there is only the top of it
IT = re.compile(r"\b(?:it|this|that|these|those|hands?|hold(?:ing)?)\b", re.I)  # ... when they ask about that
WITH_FULL_HANDS = {*HEAD_MOVES, *SWINGS, TUNE, *SONG}
HANDS_FULL = ("Your hands are full, and it would fall. You do that as soon as they have taken it, or you have put it down: "
              "say so in a few words.")
HOLDS_IT = ("you have it between your hands and hold it out to them. They only have to take it, and if nobody does you put "
            "it on the floor by yourself in a moment")
# "Hold this for me": he looked first what it is, 6 of 15 times. That takes 3 s, and 3 times he told them and never took it
GIVEN = re.compile(r"\b(?:hold|take|grab) (?:this|that|it|these|those)\b"
                   r"|\bhere[,.]? (?:you (?:go|are)|(?:this|that|it)(?: is|['’]s) for you)\b", re.I)
# "Put it between my hands", and they never came up: 2 of 18 times
READY = re.compile(r"\bbetween (?:my hands|them)\b|\bhands are (?:up|out|open|ready)\b", re.I)
# Asked what it is, he had it and made up that it feels like a stone, 2 of 6 times: then the code looks for him
WHAT_IS_IT = re.compile(r"\bwhat\b[^.?!]*\b(?:it|this|that|these|those)\b", re.I)
TAKE_FIRST = {"ok": False, "why": "you see it best when you have it: `act` with `take` first, and what they want to know about "
                                  "it goes into `then`"}
# Hot coffee, a knife and a glass that was full to the brim he took, 6 of 12 times, when his rule named them as an exception.
# Since they come first in it he has refused them, 15 of 15 times, but not every beer
RISKY = re.compile(r"(?<!not )(?<!n['’]t )(?<!longer )(?<!empty )\b(?:hot|boiling|steaming|burning|lit|candle|sharp|knife"
                   r"|knives|scissors|razor|blade|(?<!hands )(?<!hands are )full|brim|coffee|beer|wine|soup)\b", re.I)
NOT_IN_HANDS = {"ok": False, "why": "nothing hot, sharp or full comes into your hands, because they are right in front of you. "
                                    "Say no, and where they can put it"}
# "Let it go to thirty degrees": he refused, 4 of 4 times, and sent himself daydreaming to learn to whistle (2026-12-28)
IS_SET = "Tell them the one that they mean, in one short sentence."
A_QUESTION = re.compile(r"\?|^\W*(?:(?:teddy|tony|and|so|please)\W+)*(?:what|how|why|which|where|when|who|whose|is|are|does|did"
                        r"|do (?:you|i|we|they)|have you|can|could|will|would|tell|show|explain|list|read"
                        r"|i (?:want|would like|like) to know)\b", re.I)
# "Get up quicker after a fall": he looked it up, and that there was no setting for it was the end of it, 3 of 4 times
SET_OR_BUILD = ("If they want something otherwise, do it now: `settings` once more, with `to`, or `build` when none of these "
                "can do it. Else tell them the one that they mean, in one short sentence.")
# "Which model are you?" "Claude, an Opus model": so the first of his settings says that has a model in it (2026-12-29)
HOW_HE_WORKS = re.compile(r"\b(?:why|explain|how (?:do|does|did|come|are)|what (?:are|do|else|happens|makes)"
                          r"|missing|what can(?:not|['’]?t| you not)|you can(?:not|['’]?t| not)|hear your(?:self| own)"
                          r"|(?:which|what) (?:\w+ )?(?:models?|ai|llm|brain|mind))\b", re.I)
IN_HIS_WORDS = "Answer what they have asked from that, in a sentence or two of your own."
WHICH = ("Nothing has changed yet. Call `settings` again with the exact name of the one they mean. If it is none of these, "
         "`build` it.")
NOW_SET = "Tell them what it is now, in one short sentence."
# "Turn your head quicker": of milliseconds he made ten times more, 2 of 6 times (2026-12-28)
LESS_IS_QUICKER = re.compile(r"\bless is quicker\b", re.I)  # what such a setting says of itself
BACK_AGAIN = re.compile(r"\b(?:default|normal(?:ly)?|usual(?:ly)?|reset|original|standard|back|undo|again|before|was|were)\b",
                        re.I)
# "Make it permanent" he took for something to build (2026-12-28)
KEEP_IT = re.compile(r"\b(?:permanent(?:ly)?|for good|for ?ever|(?:keep|leave|save|store) (?:it|that|this)"
                     r"|(?:it|that|this)(?: \w+)?(?: to)? stays?)\b", re.I)
STAYS = ("It stays like that until somebody changes it, also when you have been switched off. Tell them so in one short "
         "sentence.")
# "Make 80 degrees your default": his workshop was at that one number for 18 minutes. Back to the default is something else
AS_DEFAULT = re.compile(r"^(?!.*\bto (?:(?:your|the|its|my) )?(?:old |original )?default\b)(?!.*\bdefault (?:\w+ )?again\b)"
                        r"(?=.*\b(?:make|be|as|let|save|change|set|raise|lower|put|write)\b)"
                        r".*\b(?:default|(?:in|into|to) your (?:own )?(?:code|programs?))\b", re.I | re.S)
# "Make that permanent", "eleven volts, for good": the value lasts without that, but he calls for a new default then, and
# believes that it is in his code now, 9 of 9 times, whatever the answer says (2026-12-29). So that is what he gets
LASTS = re.compile(r"\b(?:permanent(?:ly)?|for good|for ?ever|(?<!you )always|from (?:now|here) on|in (?:the )?future)\b", re.I)
LIKE_THAT = re.compile(r"^(?!.*(?:n['’]t|\b(?:not|never|stop|before))\b).*"  # but not "I like that"
                       r"(?:(?<!\bi )(?<!['’]d )(?<!would )\blike (?:that|this)|\bthat way)\b", re.I | re.S)
MADE_SO = "Tell them what it is now, and what you know about your default, in one or two short sentences."
NOT_LIKE_THAT = "If they want something that this setting cannot do, `build` it now, with all they have said about it."
AS_BEFORE = "It was that already, so nothing is different now. " + NOT_LIKE_THAT
# "It asks me to check whether you really want that" (2026-12-28)
ASK_THEM = ("That is a question of your own. Ask it in one short sentence: what can happen to you, and whether they really "
            "want it. Nothing has changed yet: when they say yes, call `settings` again with about \"{}\" and to \"{}\".")
# He made a number of the first sound of a word, and set it (2026-12-28)
BROKEN_OFF = re.compile(r"\w(?:-|–|—)\W*$")
NOT_FINISHED = {"ok": False, "why": "they have not finished their sentence, so nothing has changed",
                "now": "Not a word now: call `skip_turn`. The rest of it is coming."}
LEFT = re.compile(r"\b(?:credits?|plans?|subscriptions?|quota|usage|tokens?|allowance)\b", re.I)
LEFT_S = 4.0  # so long he waits for the newest of it, and then he tells what he knew before
TALK_LINES = 12  # so much of what was said last goes with a wish into his workshop
BUILDS = "Say in a few words that you are building it, and go on with them. When it is there you notice it by yourself."
# "Teach yourself to juggle.": his call of `build` had nothing in it, and he was told how far he is (2027-01-01)
TO_BUILD = re.compile(r"\b(?:teach yourself|learn (?:to|how)|(?:build|write|make|program) yourself|build (?:me|us|it|that|an?"
                      r"|something))\b", re.I)
ASKS_HOW_FAR = re.compile(r"\b(?:how (?:far|is|are|long)|have|has|had|did|already|so far|yet|ready|done)\b|\bhow['’]s\b", re.I)
CHANGES_OVER = ("Tell them so in a few words. You begin when nobody has said anything for some seconds, and you are back a "
                "minute after that.")
# Of a new turn he said that it was quicker, 4 of 4 times, and nobody had told him that (2026-12-29)
IS_BUILT = "What you have been building is there: \"{}\" Tell them just that, in a few words."
SHOWS_IT = " You show it right after these words."
# "The purr is ready. Listen. That was the purr." And he was still looking around, 2 of 2 times (2026-12-28)
SHOWS_LATER = (" You show it by yourself when you are through with what you are doing now. Until then nobody has seen or "
               "heard it.")
# Asked for his new purr a minute later, he looked up whether he had one, 1 of 3 times
IS_CALLED = " When they want it again: `{}` with {}."
ASKS_FIRST = ("What you have been building is ready, and you have to ask them one thing first: \"{}\" Ask them just that. "
              "When they say yes, call `build` with about_it \"keep\", and when they say no, with about_it \"undo\".")
NOT_BUILT = "What you have been building has come to nothing: \"{}\" Tell them so."
HAS_TO_WAIT = ("What you are building has to wait: \"{}\" Tell them so. When it is a sign-in that is missing, ask whether they "
               "have a minute for it, and when they say yes give `think` the task to begin that sign-in.")
WHICH_THERE_ARE = "Tell them in a sentence or two: which one you run, and what is new in the newest others."
ALL_HE_BUILT = "on your page, under \"What he built\""
# "The fire has finished. The rain is still going": they had asked for the rain in its place (2026-12-29)
HAS_ENDED = "The sound has ended"  # so begins what abilities/sounds.py says then
OVERTAKEN = "given something else to do"  # so say motion/around.py and following.py: a newer wish has taken its place
ABILITY_S = 0.3  # what comes of it so soon is the answer to his call. Until then he does not say a word
SHORTLY_S = 0.5  # "Bark, and then take a bow": he asked for the bow first, 1 of 3 times, and 0.2 s later for the bark
CAME_OF_IT = "You are through with `{}`, and this has come of it: {}"
# "Watching the door." And when he had turned to it: "Someone has come in.", 4 of 12 times, and nobody had (2026-12-29)
GOES_ALONG = "`{}` goes on by itself from now on, and nothing has happened yet: {}"
# ... but where he looks now he does not see what he watches for them already: he has not said that yet
GOES_BUT = "`{}` goes on by itself from now on, and nothing has happened yet. Tell them only this, and all of it: {}"
GAVE_UP = "`{}`, which you have taught yourself, can't go on, so tell them: {}"
# "The whistle refused to start. I will have a look at it.", and his workshop was at it already (2027-01-01)
PUTS_RIGHT = ("there is a mistake in what you have written for it, and you are putting that right already, in your workshop. "
              "You notice when it works again")
NOT_TAUGHT = "you have not taught yourself that. What there is: {}. If it is something new, `build` it"
SAYS_IT = "Tell them what has come of it."
NO_DREAM = "that is not something you can dream about, only ways to move. If you cannot do it yet, `build` it"
LATELY_S = 180  # "even slower": than what he has made out of the move so lately
MADE = ("What you do now is a new move of yours, `{0}`: {1}. If they want it always like that, call `settings` with about "
        "\"usual {2}\" and to \"{0}\".")
NO_FURTHER = "It is no different from before: your joints go no further than that, and no quicker. Say so"
NO_WAY = ("in a moment you can make a move slower, quicker, bigger or smaller, go to and fro so many times, or take the other "
          "hand. If another move of yours is like that, `act` with it, and if none is, `build` it")
# Of a walk only how long his steps are can change, and with such steps he goes on
WALKS_SO = ("So you walk now, until they want it otherwise: {}. If they want it always like that, call `settings` with "
            "about \"usual {}\" and to \"{}\".")
ALWAYS_SO = "So you always walk from now on: {}."
FIRST_TRIES = ("You try {} steps in your head first, for some seconds, and then you walk. Say so in a few words, and "
               "nothing else.")
AS_ALWAYS = re.compile(r"\b(?:normal(?:ly)?|usual(?:ly)?|regular(?:ly)?|(?:like|as) (?:before|always)|used to"
                       r"|(?:was|were) made)\b", re.I)
EVEN = re.compile(r"\b(?:even|still)\b", re.I)  # bigger than those that he has just taken
# ... and "three more big steps" are not
THAN_THESE = re.compile(r"\b(?:bigg|larg|long|wid|high|small|short|tini|slow|fast|quick)er\b|\b(?:even|still|too|less)\b"
                        r"|(?:\bnot|n['’]t)\b.*\b(?:so|such|that|as)\b", re.I)
SHOWS_STEPS = 3  # when nobody says how many
MOST_STRIDE = dict.fromkeys(WAYS, 1.0) | dict.fromkeys(("walk_forward", *LIKE), 1.6) | {"walk_backward": 1.8}  # lab/steps.py
THERE_AND_BACK = {"forward", "back"}, {"left", "right"}
ON_THE_SPOT = re.compile(r"\b(?:march\w*|on the spot|in place|knees?)\b", re.I)
THIS_WAY = re.compile(r"\b(?:left|right|side\w*|aside|over|way|room|back\w*|forwards?|ahead|front)\b", re.I)
IN_STEPS = {COME: "walk_forward", HOME: "walk_backward"}  # of these he makes the way to somebody, and to his place
NOT_SO = "On your way there you take the steps that you have: {}."
# "Can you take a giant step?" "I am working on it in my head now", and he was walking already (2026-12-29)
# ... and "I stopped. Did you want a giant step?", when he was told only that he takes such steps now
NO_NEED = "They want such steps, and you have them already: so you are taking them now, and there is nothing to build. "
HE_CAN = "<senses>You can do that: call `act` now with {}. Say so in a few words.</senses>"
THAT_WALK = "that walk, and with how big they want your steps as `how`"
NOT_TAKEN = re.compile(r"\b(?:build|program|code|settings?|how (?!about\b)\w+)\b", re.I)  # "Tell me how big your steps are"
FAST_WALK = re.compile(r"\b(?:fast|quick) (?:walk|steps?|one)\b|\bwhen you (?:walk|go) (?:fast|quick)", re.I)
# "Undo what you have changed today", "take all of it back". But not "all right, undo that", and not "that's all I wanted"
ALL_HE_SET = re.compile(
    r"\b(?:(?<!that['’]s )(?<!that is )everything|whatever|every (?:change|setting)|all of (?:it|them|that|those|these|this"
    r"|your|the|what)|all (?:your|the|those|these|my|our) (?:changes|settings|limits)|all that(?! (?:you|I|we)\b)"
    r"|(?:what|all)(?: that)? (?:you|I|we)(?:['’]ve| have)?(?: just| all)? (?:changed?|set|did|done))\b", re.I)
SO_MANY = re.compile(r"\bboth\b|\b(two|three|four|five) (?:changes|settings|things|limits|of them|ones)\b"
                     r"|\blast (two|three|four|five)\b", re.I)
ONE_BREATH_S = 5.0  # what he sets for one wish comes within this time
ONE_WAY = "this one you can do only as you always do. Tell them so"
AS_IT_PLAYS = "how quick you dance is up to the music. Tell them so"
LONGEST = "longer steps than these you do not have. Tell them so"
AT_HIS_BEST = "that is as quick as you go. Tell them so"
SAME_DEG = 2.0  # nobody sees a difference
ASIDE_S = 120  # after so long, where he looks is ahead
REFUSED_S = 0.15  # so soon his body says that it may not
FILM_S = 120  # the desk camera stays open for a film
VIDEO_S = 3, 60  # a video through his own eyes: at least and at most
PAGE = "on your page, under Pictures and clips"  # the lab's dashboard, /desk/
NOT_YET = f"not taken yet, it will be {PAGE}"  # he has to turn first, or the desk camera to open
SAID = "If you have already said something about it, end your turn without another word."
TAKEN_BACK = "You have taken it back already. " + SAID
TAKES_IT = "You have noted that picture already, and you take it by yourself when it is time. " + SAID
# "Play the sound of rain" he gave to his workshop, and in the same breath to his deeper mind, 1 of 3 times (2026-12-29)
BUILDING_IT = "You are building just that already. " + SAID
SEEN_LATER = "What you see comes to you by itself, without another call. " + SAID
FOUND_LATER = "What you find comes to you by itself in some seconds, without another call. " + SAID
LOOKED_UP = "You have looked up on the web: \"{}\" What you have found there: \"{}\""
# In 2 of 9 conversations he began to do such things without a word, and then he did so each time: 3 to 18 s of silence
# (2026-12-25)
NOT_A_WORD = "They have not heard a word from you yet. Say something now, if only {}, unless you are to be silent."
IF_SILENT = {SAID: NOT_A_WORD.format("what you are doing"),
             SEEN_LATER: SEEN_LATER.removesuffix(SAID) + NOT_A_WORD.format("that you are looking"),
             FOUND_LATER: FOUND_LATER.removesuffix(SAID) + NOT_A_WORD.format("that you are looking it up")}
PATIENCE_S = 20  # so long a call may wait for its answer: ElevenLabs gives up after 30
IN_TURN = {"act", "ability", "look", "see"}  # one after the other, in the order in which he asks for them
STOPPED = {"ok": False, "why": "you have been stopped"}
CHANGES = 4  # of what is noted, in one breath. When an answer led him astray he changed the same alarm 43 times (2026-12-29)
CHANGED_ENOUGH = "Nothing has changed now, that is enough for one breath. Say how it stands, and ask what they want. Set: {}"
GOODNIGHT = "Say a word of goodnight, if you have not said it yet. Then you are asleep."
LONG = 15  # words: a joke, and not "Looking."
# When he has told a story or a joke meanwhile. "What you have said already, do not say again" did not keep him from telling
# another one. Of two more ways to put it 12 of 32 answers were the news alone, of this one 16 of 16 (2026-12-24).
# "I will save the joke for when I am standing in front of you" (2026-12-25)
NOT_TWICE = (" Tell this and nothing else. Whatever else they wanted to hear, they have heard from you, unless you have put it "
             "off until now.")
FINISH = " Then finish what you had begun to say."  # "Let me look. The lighthouse was built by a man who..."
# Asked for the weather he said "A moment. I am looking at tomorrow", and nobody was looking (2 of 27 times, 2026-12-25)
PROMISE = re.compile(r"(?:\b(?:let me|i(?:'ll| will| am going to|'m going to)) (?:(?:just|quickly|have a|take a|go and) )*"
                     r"(?:look|check|find out|ask|show|see (?:what|whether|if|about))\b"
                     r"|\b(?:i am|i'm) (?:just |already )?(?:looking|checking|finding out|asking)\b|^(?:looking|checking)\b)"
                     r"(?! (?:after|forward|at you|for you|like|good|fine|well|me)\b)"
                     r"|^(?:just )?(?:a|one) (?:moment|second)$"
                     # "Nothing new came of it. I will try more", and that was all he did (2026-12-28)
                     r"|\bi(?:['’]ll| will| am going to|['’]m going to) (?:keep (?:on )?|go on )?(?:try|dream)(?:ing)? (?:more"
                     r"|on|again|others?|another|something else)\b(?!.*\b(?:if|when\w*|once|after|unless|later)\b)"
                     # "What would you call it?" "The sideways one. I will call it that.", and it kept its number (2027-01-01)
                     r"|\bi(?:['’]ll| will| am going to|['’]m going to) call (?:it|that)\b(?! (?:an?|even|quits)\b)", re.I)
# Hide and seek: "Five. Ready or not, here I come.", and he stayed where he was. Told so he took five steps ahead and looked all
# around. So his body sets out by itself (2027-01-01)
HERE_I_COME = re.compile(r"^(?:(?:yes|okay|all right|ready(?: or not)?|and|now)\b\W*)*(?:here i come|(?:i(?:['’]m| am) )?coming"
                         r"(?: (?:to (?:you|(?:find|get) you)|over|now|closer))*)$", re.I)
ASKS_TO_TURN = re.compile(r"\b(?:turn|spin|face|left|right|around|back to)\b", re.I)
TO_SEEK = re.compile(r"(?<!n['’]t )(?<!not )(?<!never )\b(?:find|look for|search for|seek|catch|come (?:and )?get) (?:me|us)"
                     r"(?=\W*$|[.,!?;]| (?:and|then|when|after|once|if|while|as|now|again|please|in|behind|every\w*)\b)", re.I)
# "Who can stand on one leg longer?" "I can try, but not for long.", and that was all, 2 of 3 times (2027-01-01)
TRIES = re.compile(r"\bi(?: can| could|['’]ll| will) (?:only )?try\b", re.I)
UNTIL_THEN = re.compile(r"\b(?:tell|give|show) me\b|\b(?:if|when|once|as soon as) you\b|\bsay (?:so|the word)\b"
                        r"|\blater\b", re.I)  # "Tell me, and I'll look."
WILL_BUILD = re.compile(r"\bi(?:['’]ll| will|(?:['’]m| am) going to) (?:build|work on|teach myself|put that in)\b", re.I)
AM_BUILDING = re.compile(r"\bi(?:['’]m| am) (?:now )?building (?:it|that|this|one)\b", re.I)  # and nothing was in work
# "Can you whistle?" was a plain no, 10 of 14 times, although a program can (2026-12-28). So he is told once
WISH = re.compile(r"\b(?:can|could|will) you\b(?! (?:see|hear|feel|remember|recall|guess|imagine|believe|be|still"
                  r"|keep a secret)\b)"
                  r"|\bwould you\b(?! (?:like|mind|rather|prefer|say|ever|be)\b)|\byou (?:should|could|ought to)\b"
                  r"|\bteach yourself\b|\blearn (?:to|how)\b|\bi(?:['’]d| would)? (?:wish|want|like) you\b"
                  r"|\bdo you know how\b", re.I)
# "How fast can you walk?" is none: told that he had said no, he said that he has it built, and had not (2026-12-29)
ASKS_HOW = re.compile(r"\b(?:how|what|which|where|when|why|who)\b(?! (?:about|if)\b)[^.!?,;]*\b(?:can|could|will|would) you\b",
                      re.I)
CANNOT = re.compile(r"^\W*no\b|\bnot (?:yet|something i)\b|\bcan(?:['’]?t|not| not)\b|\b(?:don['’]t|do not) (?:know how|have)\b"
                    r"|\bi (?:could|can) (?:try|learn|build|practi[sc]e)\b|\bthere(?:['’]s| is) no(?:thing)?\b", re.I)
RATHER_NOT = re.compile(r"^\W*no\b|\bcan(?:['’]?t|not| not)\b|\brather not\b"  # so he answers what he does not want to do
                        r"|\bi (?:(?:will|would|do) not|(?:won|wouldn|don)['’]t)\b(?! forget)", re.I)
# "Can you do the dishes?" "No. My hands don't close." And 7 to 10 s later his no once more, 2 of 2 times (2026-12-29)
BY_NATURE = re.compile(r"\bhands (?:that )?(?:do not|don['’]t) close\b|\bno (?:wings|nose|mouth|stomach|fingers)\b"
                       r"|\btoo (?:heavy|small|hot)\b|\bcan(?:['’]?t|not) (?:lift|carry)\b", re.I)
# ... unless it is in work: "Not yet. I am still building it."
IN_WORK = re.compile(r"\b(?:still(?! learning)|already|building|working on)\b", re.I)
NOT_NO = ("<senses>You have said that you cannot do that. If it is only a limit that is set for you, change it now with "
          "`settings`. If a program could do it, `build` it now, and say so in a few words. If neither is so, end your turn "
          "without a word.</senses>")
# Asked to do it in one go he told why it could not be, and whether he should try (2026-12-28). And "Go to the red ball." "I can
# go and look for it, if you like." So did "Where is the sofa?" (2026-12-29)
OFFERS = re.compile(r"\b(?:(?:shall|should) i|(?:do you want|would you like) me to|i (?:could|can)|say (?:so|the word),? and "
                    r"i(?:['’]ll| will)) (?:(?:just|quickly) )?(?:try|build|change|work on|teach myself|make|set|test"
                    r"|(?P<goes>go (?:and|over|to|there|closer|look)|walk|find|search|map|point"
                    r"|look(?! (?:after|at you|forward|into|up|(?:it|that|this) up)\b)))\b", re.I)
# ... but "Hi Teddy!" "Hello. I can walk like a zombie now." He was told that they had asked for it, and walked off, 2 of 3
# times after days off (2027-01-01). So he is told that only when it was an order
AN_ORDER = re.compile(
    rf"{SO}(?:(?:quickly|also|again|first|next|let['’]?s|let us|i (?:want|need) you to|i['’]d like you to"
    r"|you (?:should|must|have to))\W+)*(?:come(?! on\b)|look(?= (?!who)\w)|take(?! (?:care|it easy|your time)\b)|let(?! me\b)"
    r"|be(?= (?:an?|like|my|our|the)\b)|walk|go|run|step|move|turn|spin|check|find|search|seek|map|learn|remember|point|follow"
    r"|bring|get|fetch|grab|pick|put|give|hold|drop|carry|push|pull|kick|throw|catch|hit|punch|wave|bow|dance|nod|shake|clap"
    r"|jump|hop|sit|stand|lie|kneel|squat|stretch|lift|raise|lower|bend|lean|balance|play|sing|hum|whistle|count|say|speak|talk"
    r"|write|draw|record|film|photograph|make|build|change|set|try|use|keep|do|act|pretend|practi[sc]e|repeat|start|begin"
    r"|switch|teach|test|open|close|touch|press|hide|help|guide|lead|chase|surprise|entertain|amuse|add|remove|delete|undo"
    r"|reset|update|fix|repair|mend|clean|improve|rename|call|greet|hug|tickle)\b", re.I)
# "Can you see in the dark?" "I could look, if you turned the lights off." So he was told to do it now, and waved (2026-12-29)
THEY_FIRST = re.compile(r"\b(?:if|when|once|after|as soon as|unless) you\b(?!(?: would|['’]d)? (?:like|want|wish|prefer|ask"
                        r"|say (?:so|the word)|tell me to|(?:do not|don['’]t) mind)\b)|\bneed you to\b", re.I)
SOUGHT = re.compile(r"\bwhere(?:['’]s| is| are)\b|\b(?:do|can) you see\b(?! (?:in the dark|at night|well|far|without)\b)"
                    r"|\bfind\b", re.I)
A_THING = re.compile(r"\bwhere(?:['’]s| is| are| did i (?:put|leave))\b(?! (?:you|we|i)\b)"
                     r"|\b(?:find(?! out\b)|look for)\b(?! (?:(?:me|us)\b(?! (?:an?|the|my|our|your|some\w*|another)\b)|him\b"
                     r"|her(?= and\b|[.,!?]|$)|(?:some|any)(?:one|body)\b))"  # "... and then look for me": hide and seek
                     r"|(?<!what )(?<!who )(?<!which )\b(?:do|can) you see (?!(?:any|some)(?:body|one|thing)\b|(?:me|us|it"
                     r"|that|this|now|well|from|in|what|who|how|if|whether)\b)", re.I)
# "Tell me when somebody comes in" went to his workshop, 3 of 4 times in one of 4 talks, although he has `watch_for`. And for a
# red ball he looked all around, 12 s, where `find_thing` takes 4 and knows how far away it is, 4 of 12 times (2026-12-29)
HAS_THAT = ("for that you have taught yourself `{}`: call `ability` with that name now. Only if it is not what they want, call "
            "`{}` once more")
# "Walk like a zombie and moan." "I'm building the moan. One moment.", and not a step, 1 of 2 times (2027-01-02)
HAS_BOTH = ("you can do both already: call `act` with `{}` now, and with it `ability` with the name `sound` for what they are "
            "to hear. Only if that is not what they want, call `{}` once more")
IS_HEARD = re.compile(r"\b(?:aloud|loudspeaker)\b", re.I)
# "Can you turn any quicker than that?" "No. That is my limit." And "You walk too slowly" got a question back, or he set his
# fast walk in the place of the other one. But he can look for a better way (2026-12-29)
TOO_SLOW = re.compile(r"\b(?:too|so) slow(?:ly)?\b|(?<!can )(?<!could )(?<!would )(?<!should )\byou(?:['’]re| are| walk| turn"
                      r"| step| go| move) (?:\w+ ){0,2}slow(?:ly)?\b|(?:\bnot|n['’]t) (?:\w+ )?(?:fast|quick(?:ly)?) enough\b",
                      re.I)
BETTER = re.compile(r"\b(?:quicker|faster|better|steadier|smoother|speed up|more (?:quick|stead|smooth|safe)\w*)\b|"
                    + TOO_SLOW.pattern, re.I)
IN_HIS_HEAD = "call `daydream` about \"{}\" now: you look for a better way in your head, and say so in a few words"
IN_YOUR_HEAD = f"<senses>They want you to be better at that than you are. So {IN_HIS_HEAD}.</senses>"
# ... and once it went to his deep half as an order to change his programs
FIRST_IN_HEAD = f"for that, {IN_HIS_HEAD}. Only if it is not what they want, call `{{}}` once more"
OFFERED = ("<senses>You have asked whether you shall do it, but they have asked you for it already. Do it now, with the tool "
           "for it, and say so in a few words. If they have asked you for nothing, end your turn without a word.</senses>")
PROMISED = ("<senses>You have said \"{}\", but you have used no tool for it, so nothing has begun. Do it now. If there is "
            "nothing to do, end your turn without a word.</senses>")
# "Walk like a zombie and moan.": he had said "Moaning included.", and it came when he stood again, 2 of 2 times (2027-01-02)
PLAYS_ALOUD = re.compile(r"\b(?:play|click)s? (?:\w+ ){0,3}aloud\b", re.I)  # so it says in what he has written about it
WAS_HEARD = "That was the sound"  # abilities/sounds.py, of a short one
# "Walk like a zombie and moan.": nobody had said how long, and he took 20 s, 4 of 4 times, and stood there moaning (2027-01-02)
NOT_SO_LONG, ALONG_A_WALK_S = re.compile(r"(?:[7-9]|[1-5]\d)(?:\.\d+)?"), 6
HOW_LONG = re.compile(r"\b(?:seconds?|minutes?|until|till|keep|for (?:ever|good|long|a (?:long )?(?:while|time|bit)))\b", re.I)
HE_SAYS = re.compile(r"\bhe says himself\b")  # in what he has written about an ability: it tells them what to do
HE_TELLS_THEM = "End your turn without a word. What they have to know now you tell them by yourself, in a moment."
# "Go ahead. My arms are yours." he said all the same, 2 to 5 s before they were loose, 6 of 6 times, and with the sign for a
# handshake in front of it, his motors on. And behind the program's own words he said it once more, 7 of 7 times. So nobody
# hears or sees what he makes of it until they say something, or it is over (eleven.py, 2027-01-01)
FIRST_WORD_S = 12
# "Count to eight, and then look for me": he counted, and that was all, 3 of 14 times (2027-01-01)
COUNT_FIRST = re.compile(r"\bcount\b(?:(?!\bcount\b).)*?\b(?:and|then)\b(?! (?:then )?(?:back|down|up|out|again)\b)",
                         re.I | re.S)
COUNT_TO = re.compile(r"\bcount\b[^.!?]*?\b(?:to|till|until)\b\D{0,12}(\d+)", re.I)
_NUMBER = f"(?:{'|'.join(n.rstrip('.') for n in NUMBERS)})"
FOUND = "You stand in front of your human: you have found them, and that is done. Say so in a few words."
COUNTED, COUNTING_NOW = (re.compile(p.format(_NUMBER), re.I) for p in (r"(?:^|\b{0}\W+){0}$", r"\b{0}\W+{0}\b"))
THEN_DO = ("<senses>They have heard you count. They had said: \"", "\". What comes after the counting you have not done yet: "
           "do it now, without another word. If there is nothing more to do, end your turn without a word.</senses>")
# "I'm off on Friday." "I'll leave Friday out of it, then." And the alarm stayed as it was, 2 of 3 times (2026-12-29)
STILL_SET = ("<senses>You have said \"{}\", but nothing has changed, and it still comes that day.", " If they do not want it "
             "then, do that now, and say no more than a word. If they do, end your turn without a word.</senses>")
# "That's enough." "The sea has stopped." And it went on, because he had used no tool (2026-12-29)
IS_QUIET = re.compile(r"^(?:all )?(?:quiet|silence|silent|off|stopped)(?: now| again)?$|(?:\b(?:is|are|has|have)|['’](?:s|ve)) "
                      r"(?:all |now |gone )?(?:quiet|silent|off|stopped|gone|over|ended|out)\b", re.I)
PLAYS_ON = ("<senses>You have said \"{}\", but what you play goes on: only `stop` ends it. If they want it quiet, call it now, "
            "without a word. If they do not, end your turn without a word.</senses>")
# "Looking straight. Now the turn." And there was no turn: he had called for the look alone (2026-12-28)
ANNOUNCED = re.compile(r"^(?:and |but )?(?:now|then|next)\b\W*(?!.*\b(?:you|he|she|they|we)\b)((?:[\w'’-]+\W*){1,5})$", re.I)
# "Simon says wave." "Waving.", and that was all, all three times in 1 of 7 talks. Or "I would fall." (2027-01-01)
SAYS_DOING = re.compile(r"^(?:(?:and|now|then|i(?:['’]m| am))\b\W*)*(?!.*\b(?:still|is|was|would|could"
                        r"|listening)\b)([a-z]+ing\b(?:[^\w.!?]+[\w'’-]+){0,7})[.!…]*$", re.I)
WOULD_FALL = re.compile(r"\bi(?:['’]d| would| might|['’]ll| will) (?:(?:only|just|probably) )*(?:fall|tip|topple)\b", re.I)
# "Wave." "There. The duck wave, as agreed.", and no more. But "Sit down." "The floor is cold." (2027-01-01)
AGREES = re.compile(r"\b(?:there|here|as you (?:wish|like|say)|very well|all ?right|okay|done|of course|like (?:this|that|so)"
                    r"|yes|watch|agreed|if you (?:like|insist|must)|certainly|gladly|at once)\b"
                    r"(?!.*(?:\b(?:not?|never)\b|n['’]t\b))", re.I | re.S)
# "Let's see which of us can stand on one leg longer." "That seems fair. You will probably win.", and he stood on both. And
# when it was over: "I won, and I only fell twice.", 1 of 10 times
CONTEST = re.compile(r"\b(?:(?:see|find out|test|try) (?:\w+ )?(?:who|which of us|if i|whether i)|bet (?:you )?(?:that )?i can"
                     r")\b[^.!?]*\b(?:long\w*|better|best|more|most|fast\w*|quick\w*|high\w*|deep\w*|low\w*)\b", re.I)
SMALL_WORDS = frozenset("a an and as at do for i in it just like my of on one or please so some that the then this to up with"
                        " you your left right".split())
# After a look, when he has said hardly anything yet: asked what he saw and for a story, 6 of 12 times he told no story
AND_THEN = " If they asked you for something else besides, do that now, too."
# Asked for what he sees and for the day he told them the day at once, and with what he saw once more, 4 of 4 times. And where
# nobody was to be waved at he kept quiet about it, 1 of 3 times (2026-12-25)
ELSE_TOO = " If they asked you for something else that you have not done or said yet, do that now, too."
TELL = " Tell them." + ELSE_TOO
# ... and with that line once more, 4 of 4 times, so he is told in his own words what they have heard. With NOT_TWICE he left
# out what he was to do afterwards, too: "tell me what is there, and then sit down"
HEARD = (" Tell them. This they have heard from you already, so leave it out: \"{}\" If they asked you to do something else "
         "that you have not done yet, do that now, too.")
# What his hands tell him while he takes something, and what he is to do about it. When they take it back, nothing
FELT = {TOLD["nothing"]: " Tell them. I try again only when they ask me to.",
        TOLD["lost"]: " Tell them. I try again only when they ask me to.", TOLD["put down"]: " Tell them."}
# They want to know what it is, too. Told only that he would see it by himself he asked for that look, and said nothing for
# 10 s, 5 of 8 times
TELL_AND_SEE = (" You look down at it right now, and what you see comes to you in a moment, without another call. Say now "
                "that you have it, and no more.")
# "If nobody takes it, I put it on the floor in 12 seconds" became "Take it, or it goes on the floor", 3 of 3 times
SO_LONG = f" I can hold it for {Numbers().keeps_ms / 1000:.0f} seconds, and then I put it on the floor."
# "Take a step back, and tell me what is there": told what he sees he took that step once more, 7 of 160 times, and up to
# three times over. Or he turned further, away from whom he was to wave at (2026-12-25)
DID = " You have done this already, so leave it out: {}."
# ... but to find something, or to get somewhere, he may have to
SEEKS = re.compile(r"\b(?:find|search|where|till|(?:to|towards?|at|for) (?:me|him|her|them|us|(?:the|your|my|an?) "
                   r"(?!left\b|right\b|side\b)\w+))\b", re.I)
WHATEVER = {*("a ahead am an and are at can do does for front here i in is it look looking me my now of on or right see tell "
              "that the there this to what where which who with you your").split()}
LATER = re.compile(r"\b(?:i['’]ll|i will|(?:i am|i['’]m) going to)\b", re.I)  # he says what he is about to do
SEEN_NOW = "{} That was just now, so look no further. Tell them."
IF_SO = " If that is what they meant, do now what you were to do then."
# "Turn right, and if somebody is there, wave": both calls came in one breath. He waved before he had looked, and said that
# somebody was there. And "If somebody is to your right, wave" he did without any look: 2 of 32 times (2026-12-25)
IF_SEEN = re.compile(r"\b(?:(?:if|unless|in case)\b[^.?!]*\b(?:see|holding|wearing|(?:is|are) there|there (?:is|are)|behind"
                     r"|in front|(?:some|any)(?:body|one)|(?:on|to) (?:your|the) (?:left|right))"
                     r"|when(?:ever)? (?:you (?:can )?see|(?:some|any)(?:body|one)))\b", re.I)
UNSEEN = {"ok": False, "why": "you do not know yet whether you are to. What you see comes to you by itself: after that do it, "
                              "or leave it"}
LOOK_FIRST = {"ok": False, "why": "you have not looked yet, so you do not know whether you are to. `see` first, and then do it "
                                  "or leave it"}
SILENT_S = 4  # he has mostly begun to answer 2 s after he was told something
WAITING = "<senses>They are still waiting to hear from you what you have seen. Tell them, also when nobody is there.</senses>"
# Told so in his instructions he said it of waving and bowing, 4 of 9 times, and of walking never. Told as well that he may
# fall, he thought a moment later that he had, 1 of 3 times (2026-12-24)
OWN_UP = "You are still learning {}: say so in a few words"
OWNS_UP_S = 180  # "Still learning this one.", "This one too.", "I am still learning this too.": three within 25 s (2027-01-01)
# "So I have not taken the steps, and I am not there", he added while he took them, 2 of 4 times (2026-12-25)
STILL_LEARNING = "You are still learning {}, and you are doing it all the same: say so in a few words." + AND_THEN
# With SAID alone he counted down twice, or said "You are good company" twice, 5 of 24 times (2026-12-25)
# Told that it is not done yet, because they have still to hear him out, he said all of it once more, 15 of 20 times, and
# with this never in 24 (2026-12-25)
SAID_IT = "They have heard what was to come before it. End your turn without another word."
THEN_YOU_DO = f"They have heard what was to come before it, and then you do it. {OWN_UP}, and nothing else."
SAY_IT = ("If they are to hear something from you before it, a countdown or a joke, say it now: your body waits until they "
          "have heard it.")
REST_OF_IT = "You have done that. Now do the rest of what they asked you for: {}."
# "Dancing. There once was a robot...": what he said too early was cut off, and later his story had no beginning (2026-12-25)
ANEW = " They have not heard a word of it yet, so begin at the beginning."
AT_IT = "<senses>You are in the middle of a move{}: {}.{} It goes on while you talk.</senses>"
# Asked how he was when his body was just about to begin, he said that his three steps had gone well (2026-12-25)
ABOUT_TO = "<senses>Your body is just about to begin: {}. It does that while you talk.</senses>"
# "I'm still learning to walk, so I may wobble" lasted as long as the walk: not one of his four steps was counted (2026-12-25)
YOU_COUNT = "Your body waits until they have heard you, and then you go and count."
THEN_YOU_COUNT = f"{OWN_UP}, and nothing else. {YOU_COUNT}"
JUST_COUNT = f"Say in a word or two that you are going. {YOU_COUNT}"
STEPS = "walk_", "step_"
A_SIDE_WAY = re.compile(r"(?:turn|quick|step)_(left|right)")
MOST_CURVE, CURVE_DPS = 90, 14  # degrees that he turns while he walks on, and so many of them in a second
# Without the last sentence he used `stop` as well for "that's far enough", which freezes him in the middle of a step and
# forgets what was to come, 3 of 3 times. That his body does "it": 3 of 10 at "that's enough". Do not call `stop`: 6 of 6.
# That his body does `stand`, the very thing that he is told to use for it: 0 of 26 (2026-12-31)
AS_THEY_SAY = ("<senses>Your body has heard what they have just said about your way, and does {} by itself: {}. There is "
               "nothing left to do about it.</senses>")
FEET_TOGETHER = "you are stopping already, one more step and you stand"
AFTER_THAT = ", and after that comes: {}"  # or he said "No bow, then.", and bowed
ABOUT_HIS_WAY = re.compile(r"\b(?:left|right|straight|ahead|forwards?|onwards|far|further|farther|steps?|degrees?"
                           r"|(?:walk|turn)\w*)\b", re.I)
HAD_S, READ_TOO_S = 5.0, 1.5  # so much later his voice may get words that his body has done, or his body those of his voice
ALONG_S = 8.0  # so long after a countdown he may hear how others counted along
THEREAFTER = re.compile(r"\band then\b|\bafter|\bat midnight\b", re.I)  # "Okay, then dance!" is for now
OF_HIS_HEAD = re.compile(r"\b(?:look|head|neck|eyes?|face|see|glance|watch|what|who|where)", re.I)
# Squats beside a story he wants to count, too, 4 of 5 times. When the story was over "Four." came out of nowhere (2026-12-25)
COUNTING = re.compile(r"\bcount|\ba?loud\b|\bnumbers?\b", re.I)
COUNTS = "aloud, as your body goes, without doing anything more for it: do not say the numbers yourself"
# They want to hear what he sees when he is there: in what they have said, or in a wish of his row
SIGHT = re.compile(r"\b(?:describe|(?:look|see) around|(?:have|take) a look)\b|\b(?:what|who|whether|if|how many)\b[^.?!]*"
                   r"(?:\b(?:see|holding|wearing|behind|in front|in my hands?|(?:is|are) there|there (?:is|are)"
                   r"|(?:on|to) your (?:left|right))\b"
                   r"|['’]s there\b)|\b(?:some|any)(?:body|one)(?: else)? (?:there|here|around)\b"
                   r"|\bwhen(?:ever)? you (?:can )?see\b", re.I)
ROOM = re.compile(r"\b(?:(?:look|see) around|room)\b", re.I)  # ... and that is more than what is ahead
A_SIDE = re.compile(r"\b(?:on|to) your (left|right)\b", re.I)
LOOKS_ASIDE = re.compile(r"\blook\b[^.?!,]*?\b(left|right)\b", re.I)  # "Look to your left. What is there?"
# "When you see my shoes, bow": for that he opened the camera on the desk, which shows him, 1 of 410 times (2026-12-25)
OF_THEIRS = re.compile(r"\b(?:i|i['’]m|me|my|mine|we|us|our)\b", re.I)
FROM_OUTSIDE = re.compile(r"\b(?:desk|cameras?|outside|behind|yourself|pictures?|photos?|videos?)\b", re.I)
# "Turn back to me" he did by degrees, 5 of 11 times, and his human may be somewhere else by now (2026-12-25)
THAT_WAY = re.compile(r"\b(?:left|right|(?:for|back)wards?|ahead|around|steps?)\b", re.I)
TO_ME = re.compile(r"\bturn(?: (?:back|a?round|again|yourself|a (?:little|bit)|now|please))* (?:to|towards?) (?:me|us)\b", re.I)
# "Now come back to me", from the red ball: he went to his own place, 2 of 2 times (2026-12-29)
UP_TO_ME = re.compile(r"\b(?:come|walk|go|get|run|step)(?: (?:back|over|again|now|please|right|straight|quickly|slowly))* "
                      r"(?:(?:up |over )?(?:to|towards?) (?:me|us)|(?:over )?here)\b", re.I)
# ... and "walk like a zombie over to me", for which he took five steps ahead like one
TO_US = re.compile(r"\b(?:come|walk|go|get|run|step|sneak|creep|tiptoe|march|stride|strut|waddle|stagger|shuffle|stomp)\b"
                   r"(?:(?: [\w'’]+){0,6}? (?:to|towards?) (?:me|us)|(?: [\w'’]+){0,5}? over here)\b"
                   r"|\b(?:come|get)(?: \w+){0,2} here\b", re.I)
LIKENED = re.compile(r"\blike (?:an?|the|some\w+|my|your|our)\b|\bas if\b|\btip-?toes?\b|\bsneak|\bmarch", re.I)
WALKING = re.compile(r"\b(?:walk|go|come|move|run|sneak|creep|tiptoe|march|stride|strut|waddle|stagger|shuffle|stomp)"
                     r"(?:ing|s)?\b", re.I)
ON_A_SIGN = re.compile(r"\b(?:when(?:ever)?|(?<!as )if|unless|until|till|(?:every|each) time|as soon as)\b", re.I)
NORMALLY = re.compile(r"(?:^|[,.;:!?])(?:(?!\b(?:not|never)\b|n['’]t\b)[^,.;:!?])*\b(?:normal(?:ly)?|properly|as usual"
                      r"|(?:like|as) (?:before|always)|used to)\b", re.I)
STANDING = re.compile(r"\bstand", re.I)
AS_NOBODY = ("none of your walks is called that. You have {}. If one of them comes close, call `act` again with it as `how`, "
             "else without any `how`")
TO_HIS_PLACE = re.compile(r"\b(?:home|place|spot|cables?|charger|where you (?:were|stood|began|started|belong))\b", re.I)
# "Do five squats and tell me a story meanwhile": the story he put behind the squats, 3 of 6 times (2026-12-25)
MEANWHILE = re.compile(r"\b(?:meanwhile|at the same time|(?<!\ba )while (?!i\b|we\b))", re.I)
TO_SAY = re.compile(r"\b(?:tell|say|sing|talk|recite|explain|answer)\b", re.I)
# "Turn left. What's your favourite colour?", but not "How about a joke and a bow?"
ASKS_BESIDES = re.compile(r"(?:^|[.,;!?]|\band\b)\s*(?:(?:what|how)(?! about)|who|whose|which|where|why|is|does|has"
                          r"|(?:do|did|are|have|were) you)\b[^.!]*\?|\btell (?:me|us) (?:how|what|who|where|why|which|your)\b",
                          re.I)
AFTER_IT = re.compile(r"\b(?:then|after\w*|when|once|until|before|first|there|that|was|went|go|took|feel|done|far|long|many)\b",
                      re.I)
SAY_NOW = "They want to hear this while you do that, so begin with it now: {}."
COUNTS_NOT = "nothing: for your body this is one move"
TALES = re.compile(r"\b(?:jokes?|stor(?:y|ies)|poem|rhyme|riddle|song|sing|while|meanwhile)\b", re.I)  # he has something to say
MORE = re.compile(r"\b(?:again|more|another|until|keep|every|go on)\b", re.I)  # the same move, and not in one go
BY_THE_WAY = re.compile(r"^\W*(?:and )?(?!\w+thing\b)\w+ing\b"  # "Turning."
                        r"|\b(?:look(?:s|ing)?|see|moment|still|learning|new to m[ey]|wobble|fall|neck)\b", re.I)
# "Sitting. And looking around now.", or "I am up.": what he sees he has not told them with that
AT_THAT = re.compile(r"^\W*(?:(?:and|now|still|i am|i['’]m|i have|i['’]ve) )*(?:"
                     r"(?!\w*thing\b|holding\b|wearing\b|looking at (?!you\b|it\b))\w+ing\b(?: (?!is\b|are\b)[\w'’-]+){0,5}"
                     r"|(?:up|down|there|here|back|done|closer|ready)(?: (?:now|again|here|there|on my feet))*"
                     r"|(?:turned|stepped|moved|bowed|waved|nodded|sat|got up)(?: [\w'’-]+){0,3})\W*$", re.I)
SOON_S = 5  # what he was told of the time may be so old when he is to remind them within the hour
PROMISE_S = 0.5  # what he does he mostly begins before he talks about it, and else at once
SENTENCE_S = 1.5  # what is read after so long is another sentence. The end of the one before was not listened to any more
REST_S = 1.5  # nobody has said a word for so long: whoever talked over him has his answer
ANSWERS_S = 0.7  # after a call he mostly says something within that time
REST = "<senses>When they talked over you, {}{} Only when they ask you to go on: {}{}</senses>"
# Told only the next sentences, about 30 words, he ended his story where these did, 3 of 12 times. Told all that was left he
# told it to its end, 18 of 18 times. With "go on with exactly that" he said once that he had been quiet (2026-12-27)
ALL = "you were about to say this, and nobody has heard it: \"{}\"", "tell them exactly that, from its first word to its last."
BEGUN = ALL[0], "go on with exactly that, and tell all the rest."  # he was still writing it
# "A bear once..." was all that he had written himself, and asked to go on he only ended that sentence, 2 of 5 times
BROKEN = ("your story was not over. The last they heard of it was \"{}\".",
          "go on right after that, and tell all the rest in one go, to its last sentence.")
# "Do five squats and tell me a story meanwhile." "Wait." "Go on.": he went on with the story alone (2026-12-25)
UNDONE = " And your body had not done this yet: {}.", "call `act` for it, and "
ENOUGH = "A word, or none. What you were telling is over, too, until your human asks you to go on."
MOVED_SINCE = ("<senses>Hands have moved your joints since you kept how you stand. This is another pose, and it is not "
               "saved.</senses>")

_S = {"type": "string"}
# His own tools. The moves are named in the prompt, not here: they change, and some providers keep a tool as it was
# registered. teddyd refuses what he cannot do and says why. What goes without saying is not `required`: a call that lacks
# something is refused by ElevenLabs before anybody here sees it, and another model answers 2 s later (3 of 3 "two more
# minutes", 2026-12-25).
TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("act", "Do something with your body, now. It starts at once and takes over from what you were doing. It answers "
         "when the move has started, not when it is over.",
         {"move": {**_S, "description": "The name of one of your moves, exactly as listed in your instructions."},
          "count": {"type": "integer", "description": f"How many steps or repeats, 1 to {MOST}; nothing for a move that says "
                                                      "itself how many. For turning: how many degrees, 10 to 180. "
                                                      "For looking somewhere: how many degrees to that side."},
          "how": {**_S, "description": "Only when they want it otherwise than you do it, in their words: \"a bit slower\", "
                                       "\"bigger, and with the other hand\", \"five times to and fro\", \"like a queen\". "
                                       "Also for the move that they have just seen."},
          "aloud": {"type": "boolean", "description": "true: when you are asked to count them. Then you say one, two, three "
                                                      "by yourself while your body goes."},
          "then": {"type": "array", "description": "What to do after it, when you are asked for more than one thing, in "
                                                   "that order, each one when the one before it is over.",
                   "items": {**_S, "description": "The name of a move, for walking with the number of steps and for "
                                                  "turning with the degrees: \"turn_left 90\". Or what they want to hear "
                                                  "from you at that point, like \"say something nice\", \"tell them what "
                                                  "you see\" or \"tell them that you are there\": then you hear when it is "
                                                  "time for that. A story to tell meanwhile does not belong here: you just "
                                                  "tell it."}},
          "after": {"type": "boolean", "description": "true: not now but when the move that you are doing is over, for \"and "
                                                      "then ...\" while you still move, or when they have heard from you what "
                                                      "is to come before it: a countdown, a joke, a story."},
          "film": {"type": "boolean", "description": "true: when you are asked for a video of it. The desk camera opens "
                                                     "first, which takes up to half a minute, and then you begin."}},
         (), None),
    # "Stand still at once" was what he took for "that's enough", too, 17 of 17 times, whatever his rules said (2026-12-31)
    Tool("stop", "For \"stop\", \"freeze\", \"don't\", \"no further\", and for any warning (\"careful\", \"you will fall\", "
         "\"there are stairs\"), with \"that's enough\" in front of it or without: you freeze in the middle of the step, and "
         "do not move again until your human asks you to. A calm \"that's enough\" by itself is `act` with `stand` instead: "
         "you finish the step and stand.", {}, (), None),
    Tool("look", "Turn your head. It answers with how far it goes, and says so when it goes no further. Turned to one "
         "side it comes back by itself after a while. Not to find out what is there: for that is `see`, which turns "
         "you by itself.",
         {"to": {**_S, "enum": list(HEAD), "description": "Which way. human: at whoever is there, wherever they are."},
          "degrees": {"type": "integer", "description": "When they say how far: 45 for \"forty-five degrees\", "
                                                        f"{MOST_DEG} for \"all the way\" and \"as far as you can\"."},
          "further": {"type": "integer", "description": "For \"a little more\": how many degrees further than now, 5 or so."}},
         (), None),
    Tool("see", "Look through one of your eyes. Always do this before you say what you see. It answers when you have begun "
         "to look; what is there you notice a moment later.",
         {"question": {**_S, "description": "What you want to know about the picture."},
          "eye": {**_S, "enum": ["head", "left", "right", "around", "desk"],
                  "description": "head: what is in front of you (the usual one). left, right: what is on that side of you; "
                                 "you turn there for it, and back. around: the whole room, when you are asked to look "
                                 "around, for both sides or to find something. You look to both sides for it, which takes "
                                 "a while, and you will notice when it is over. desk: yourself and the room, seen "
                                 "from the desk camera."},
          "keep": {"type": "boolean", "description": "true: when you are asked to take a picture now. Your human gets it. One "
                                                     "in ten seconds, on three or at midnight is `remember`, with "
                                                     "\"picture\" as `do`."},
          "film": {"type": "integer", "description": "When you are asked for a video of your human, or of anything else in "
                                                     "front of you: how many seconds, 10 if nobody says. It runs from now "
                                                     "on while you go on talking, and you will notice when it is over."}},
         (), None),
    Tool("feel", "How your body is right now: posture, where your head points, battery, heat, what just happened to it, and "
         "whether you are on Wi-Fi or on a network cable.", {}, (), None),
    Tool("keep_stance", "Stand from now on the way you stand at this moment: for when your human has set your joints with their "
         "hands and says \"save this\", \"remember this\" or \"stand like that\". Again each time they say so: their hands may "
         "have moved you since. It moves nothing and is done at once.",
         {"undo": {"type": "boolean", "description": "true: stand the way you stood before after all."}}, (), None),
    Tool("volume", "How loud you talk and play music, from now on and until you are told otherwise. Only when they ask you to "
         "be louder or softer, or when somebody else is asleep nearby.",
         {"to": {**_S, "enum": ["softer", "louder", "whisper", "normal"]},
          "percent": {"type": "integer", "description": "Only when they name a number. 50 is normal, 100 as loud as you can."}},
         (), None),
    *memory_tools.TOOLS.values(),
    Tool("daydream", "Try out ways to move in your head while your body rests: a new move, or a better way to walk or to turn "
         "than you have now. You will notice what comes of it.",
         {"about": {**_S, "description": "What kind of move, exactly as listed in your instructions."}}, ("about",), None),
    Tool("practise", "Do with your real body what it has never done: better steps that you have found, your new moves, what "
         "you have only dreamed so far, the gentle things first. It goes on by itself for some minutes, and anything else "
         "that you do ends it. You will notice when it is over.",
         {"minutes": {"type": "integer", "description": "Only when they say how long."},
          "keep_on": {"type": "boolean", "description": "true: for \"keep trying new things\" and \"until I stop you\". Then you "
                      "also try what you dream meanwhile, about every ten minutes, until ten in the evening or a stop."}},
         (), None),
    Tool("sleep", "Sleep until somebody calls you by your name. You do not look, answer or speak up meanwhile, except for "
         "what you were asked to remind somebody of. For \"go to sleep until I call you\", \"hibernate\", \"leave me alone for "
         "a while\". Not for a goodnight, and not for \"be quiet\": then you only say nothing.",
         {}, (), None),
    Tool("settings", "How you are set, and how you work: your limits and safeties, what you do by yourself, how much is left "
         "of the plans and credits you think with. Look it up when they ask how something is set or how you do it, and "
         "change it when they ask you to: it counts at once, and it stays like that, also when you have been switched off.",
         {"about": {**_S, "description": f"Its name: {', '.join(settings.names())}. Or in two or three words what it is about, "
                                         "for anything else in your programs. Empty: what has been changed. Or one of these "
                                         f"questions, when they want to know how you work: {' '.join(myself.questions())}"},
          "to": {**_S, "description": "Only to change it: the new value. A number, a name, on or off, \"no limit\", or "
                                      "\"default\" to go back to how it was made."},
          "default": {"type": "boolean", "description": "true: you are made like that from now on, in your code. Only when "
                                                        "they say \"your default\" or \"in your code\"."},
          "undo": {"type": "boolean", "description": "true: take back what you have changed last."}}, (), None),
    Tool("build", "Change your own programs, for what you cannot do yet, or not the way they want it. You write it, try it out "
         "and use it at once. That takes some minutes, you go on talking meanwhile, and you notice when it is there.",
         {"what": {**_S, "description": "What you will be able to do then, with everything that they have said about it."},
          "about_it": {**_S, "enum": ["how_far", "more", "keep", "undo", "redo", "branch", "branches"],
                       "description": "Only for what you are building or have built. how_far: how far you are, and what you "
                                      "have built so far. more: they want something about it otherwise, and that stands in "
                                      "`what`. keep: it is to stay, or they say yes to what you have asked them about it. "
                                      "undo: take it back, or stop. redo: put in again what you have taken back. For these "
                                      "two, `what` is its name when it is not the latest. branch: run another branch of your "
                                      "programs. `what` names it, and \"main\" is the way back. branches: which ones there "
                                      "are."}},
         (), None),
    Tool("ability", "Do something that you have taught yourself. All of it stands under \"What you have taught yourself\". "
         "When nothing does, there is nothing yet.",
         {"name": {**_S, "description": "Which one, as it is called there."},
          "given": {**_S, "description": "What it takes, as `name=value`, with commas between them. Only what is to be "
                                         "otherwise than by itself."}}, (), None),
    Tool("search", "Look something up on the web and go on talking: the news, the weather, a score, a price, when something "
         "opens or is on, who holds an office now, and any other fact that may have changed or that you are not sure of. What "
         "you find you notice some seconds later.",
         {"what": {**_S, "description": "The whole question, for a stranger who has not heard you talk, with the day, and "
                                        "without the names of the people you live with. The town where they live is "
                                        "\"here\": \"Will it rain here on Thursday afternoon?\""}},
         (), None),
    Tool("think", "Give something to your slower, deeper mind and go on talking: what has to be worked out or compared, plans, "
         "a newer version of you, your phone, the house, learning a new move, long work. Not a joke or a story, however "
         "long: you tell it yourself. You will hear yourself say the answer when it is ready.",
         {"task": {**_S, "description": "The whole task in plain words, with what your human said and wants to have at "
                                        "the end."}}, ("task",), None),
)}
SEE = "This is what your {eye} camera shows, {age:.0f} s ago.{side} {question} Answer in one or two plain sentences. Say " \
      "only what can really be seen, and say so when it cannot be told." + MODEST
SIDE = " You have turned to your {side} for it: all of this is there, and its {other} edge is straight ahead of you."
# The voice alone told them the wrong way round how to turn that camera, 3 of 3 times (2026-12-24)
AIM = " This camera is on the desk and looks at you. When you are asked whether all of you is in its picture and an edge " \
      "cuts you off, say at which edge, and which way somebody has to turn the desk camera a little: at the top, up; at " \
      "the bottom, down; at the left, to its left; at the right, to its right. At two edges across from each other it has " \
      "to stand further away."
# Told that they were cut off in a photo of the two of them, he moved his own head up, down and to the left (2026-12-25)
NOT_HIS_HEAD = "that was the picture of the desk camera, and your head does not move it. Leave it at that"
FILMED = "You have just taken a video of {seconds} s with the camera in your head. These are three pictures of it, from its " \
         "beginning, middle and end. {question} Answer in one or two plain sentences. Say only what can really be seen." + MODEST
WIDE = "You have just turned your head left and right to take this one wide picture: {shows}. The scale on top says how far " \
       "to your left or right a thing is, in degrees from where you look now. {question} Answer in two or three plain " \
       "sentences and say where things are, like \"about 30 degrees to your left\". Say only what can really be seen, and " \
       "say so when it cannot be told." + MODEST
BLIND = "nobody could tell you what is on it"
ON_IT = "They have asked you to take it. Who and what is on it? If a head is cut off, say whose, and at which edge."
LAST = " The last they heard of you was \"{}\"."
# "Still counting.", he said, and "the numbers are still mine to finish", 1 of 2 times (2026-12-31)
NO_MORE_COUNT = " With that your countdown is over: you do not count on, and what was to come after it does not come either."
GO_ON = "<senses>You have stopped in the middle, and nobody talked over you."
# "Go on from there" brought another piece that ended in dots, six times in a row once, or began the sentence anew. With his
# last words the whole rest came at once, 13 of 13 times (2026-12-25)
FROM_THERE = GO_ON + LAST + " Go on right after that, and tell all the rest in one go, to its last sentence.</senses>"
OFFER = ". Show it if your human has asked to see it, else only offer to"  # his body has never done it
# "Dream up a quicker way, maybe over one knee": what takes a new idea never comes of a daydream (2026-12-28)
NOT_IN_A_DREAM = (". A daydream only changes what you can do already, so `build` it now, with all that they have said about "
                  "how it might go, and tell them that you work on it")
DREAM_S = 360  # he thinks about a new move for a minute, about a dance for five at most, and then looks what holds up
# Better steps are found in the same way (lab/steps.py), but that takes longer than most talks do. The kinds of them, and how
# people call each: the first that fits. "turn" is how he turns when nobody says how
WAY_TO = {"slow_turn": r"\bslow turn|\bturn(?:ing)? (?!too |so )(?:\w+ )?slowly|step by step",
          "walk_back": r"\bbackwards?\b|\b(?:walk|step|go)(?:ing)? back\b", "side_step": r"\bside|\bstep (?:left|right)\b",
          "walk_fast": r"\bfast (?:walk|step)|\bwalk(?:ing)? fast\b", "turn": r"\b(?:turn|spin|quick (?:left|right)\b)",
          "walk": r"\b(?:walk|step|gait)"}
SHOWN_BY = {"slow_turn": "turn_left", "walk_back": "walk_backward", "side_step": "step_left", "turn": "turn_left",
            "walk": "walk_forward"}
STEPS_S, TAKES_LONG = 900, "five to ten minutes, and you tell them by yourself"
TRY_THEM = ("`practise` does it with your real body: the new way and your usual one by turns, for two minutes, and then you "
            "know which is better. ")
# Told to do it only if they had asked for that, he walked off without a question, 1 of 2 times (2026-12-29)
THEN_TRY = {True: TRY_THEM + "They have asked for that, so do it now", False: TRY_THEM + "Ask them whether you shall"}
TRY_IT = re.compile(r"\b(?:show|see(?! (?:if|whether|what|how)\b)|test|practi[sc]e|carpet|body|learn"
                    r"|get(?:ting)? (?:\w+ )?better|tr(?:y|ies|ying)(?! to (?:find|think|come|dream|work|figure)\b))\b", re.I)
LOOK_FOR = re.compile(r"\b(?:(?:day)?dream|find|figure|invent|think|work(?:ing)? out|look(?:ing)? for|come up)\b", re.I)
LOOKS_ON = ". In your head you go on looking for better steps whenever nobody needs you"
# "Over the knee was no better than what I do already", and he was still building that (2026-12-29)
NOT_THEIRS = ". What they have told you about how it might go was no part of it: that is what you build"
# "Show me your new way", when it was his usual one already: he took his fast walk, 1 of 2 times (2026-12-29)
IS_THAT_NOW = " When they want to see it, `act` with {}: that is the new way now"
ASK_FIRST = "ask them first whether you shall do that now: it is two minutes of walking"
# Told of a better walk that he had found, he turned right round, 1 of 6 times (2026-12-29)
NOT_ASKED = "nobody has asked for that. Tell them what you have found, and ask whether you shall try it"
UP_AGAIN = re.compile(r"\b(?:get|getting|stand|standing) (?:back )?up\b", re.I)  # "faster": he dreamed about walking then
# "Dream up a quicker turn, maybe over one knee": he said that he would do it that way, and nobody did, 2 of 2 times
# (2026-12-29)
AN_IDEA = re.compile(r"\b(?:knees?|arms?|hands?|elbows?|heels?|toes?|hips?|waist|floor|ground|foot|feet|legs?|lean(?:ing)?"
                     r"|crouch(?:ing)?|jump(?:ing)?|hop(?:ping)?|roll(?:ing)?|slid(?:e|ing)|shuffl(?:e|ing)|swing(?:ing)?"
                     r"|crawl(?:ing)?|pivot(?:ing)?|like an?)\b", re.I)
THEIR_IDEA = ("they have told you how it might go, and in a daydream you only try your own steps in other measures. So call "
              "`build` as well, now, with all that they have said about it, and tell them that you do both")
ON_CARPET = "your new way to {} and your usual one, by turns, four times each"
STRETCHED = re.compile(rf"({'|'.join(WAYS)})_(\d+)")  # walk_forward_140: the same walk with longer steps
STEPS_OF_HIS = re.compile(r"\b(?:steps?|strides?|paces?)\b", re.I)
OF_HIS = re.compile(r"(my|new)_((?:walk|step|turn|quick)_\w+)")  # steps that he has found himself: his by now, or on trial
GO_ONS = 6  # so often for one story: whatever else he says is over when it is over, and more he would have to make up
MAKERS_NOTE = re.compile(r"\s*(\((?:[^()]|\([^()]*\))*\)|;.*|\.$)")  # in a move's description, not for him


def dream_of(about: str, kinds: Iterable[str]) -> str:
    """The kind of dream that somebody means: "a new dance", "a quicker way to turn left". Nothing: none, or more than one."""
    if about in kinds:
        return about
    words = f"_{re.sub(r'[^a-z]+', '_', about.lower())}_"
    named = [k for k in kinds if f"_{k}_" in words and k not in WAY_TO]
    if not named:
        named = [k for k, way in WAY_TO.items() if k in kinds and re.search(way, words.replace("_", " "))][:1]
    return named[0] if len(named) == 1 else ""


def offer(text: str) -> re.Match | None:
    """What he could do now, if they said so, and not what they would have to do something for first: "I can find a ball and
    kick it. If you put one down, I will." (2027-01-01)."""
    return None if THEY_FIRST.search(text) else OFFERS.search(text)


def all_the_same(words: str, at_once: bool = True) -> bool:
    """He has asked whether he is to walk across it. Do they want that? "Okay" alone is a yes only as the answer to that
    question. "No, just try it." is one, and "Okay, no, leave it." is none: that had sent him across (2027-01-02)."""
    return not OTHERWISE.search(words) and bool(
        RISK_IT.search(words) or at_once and A_YES.search(words) and not NO_TO_IT.search(words))


def tells_him_to(text: str) -> bool:
    """Have they told him to do something, whatever it is? A greeting is no order, nor is "Look who's back!"."""
    return any(AN_ORDER.match(NAME_FIRST.sub("", part)) for part in (text, *re.split(PARTS, text)))


def clock() -> str:
    """With the words for it: of 21:32 he made "nearly half past nine" and "twenty thirty-two", 2 of 2 times (2026-12-24)."""
    now = time.time()
    return f"It is {time.strftime('%A %d %B %Y, %H:%M')}: {when.clock(now, now).removeprefix('at ')}."


def minute_s() -> float:
    """So many seconds ago the clock has changed."""
    return time.time() % 60


def timers(now: float) -> str:
    """What he will say within the hour, when, and how long that still is. Of "in about 6 minutes you will say ..." he made
    "about four minutes": he took off once more what had been taken off (8 of 14 times), and when the bread is done he worked
    out wrong, 7 of 9 times (2026-12-25)."""
    return "".join(f' Left until you say "{p["say"] or p["text"]}" [{p["id"]}] {when.clock(p["due"], now)}: '
                   f'{when.left(p["due"], now)}.'
                   for p in memory().due(now + 3600) if p["due"] > now)


def has_rung(text: str, wake: bool) -> str:
    """For when somebody answers an alarm or a reminder. Asked for ten more minutes he said "Go on, then" and set nothing, or
    that it was time to get up, 4 of 4 times (2026-12-24)."""
    done, does, how = ("woke", "wakes", " and wake=true") if wake else ("reminded", "reminds", "")
    return (f'At {time.strftime("%H:%M")} you {done} them: "{text}" That is over now. If they want more time, give it to them: '
            f'set a new one with `remember`{how} before you say a word, or nobody {does} them.')


def has_done(does: str, say: str, why: str) -> str:
    """What he was to do at this time, he has begun by himself, or could not."""
    what = "take a picture" if does == PICTURE else f"do `{does}`"
    return (f'At {time.strftime("%H:%M")} you were to {what}, as promised. ' + (
        f"It did not work: {why}." if why else "You have begun it by yourself, so do not do it again.") +
        f' You said: "{say}"' * bool(say))


def has_counted(first: int, say: str, due: float, went: dict[str, str]) -> str:
    """The same, when it was to come on the stroke of midnight. went: what came after it, and why that did not work."""
    did = [f"counted down from {when.number(first)}"] * bool(first) + [f'said "{say}"'] * bool(say)
    did += ["taken the picture" if what == PICTURE else f"begun `{what}`" for what, why in went.items() if not why]
    begun = next((what for what, why in went.items() if not why and what != PICTURE), "")  # "The dancing is done", he said
    return (f"{when.clock(due, due).capitalize()} you have {' and '.join(did)}, by yourself, as promised. " + (
        f"`{begun}` goes on until it is done, all else is over: do none of it again." if begun else
        "That is over now: do not do it again.") + "".join(
        f" `{what}` did not work: {why}." for what, why in went.items() if why))


def seen_on(got: dict, question: str, side: str = "") -> str:
    """What is on this picture of his, in a sentence or two. models.NoModel when nobody can tell."""
    where = SIDE.format(side=side, other=mirrored(side)) if side else ""
    return models.ask(SEE.format(eye=got["eye"], age=got["age_s"], side=where, question=question or "What is there?") +
                      AIM * (got["eye"] == "desk"), [got["jpeg"]], job="look", timeout=LOOK_S)


def keeps_picture(got: dict, question: str, side: str = "") -> str:
    """On his page, with what is on it, which this returns. Nobody can take it a second time, so it is kept in any case."""
    try:
        seen = seen_on(got, question, side)
    except Exception as e:
        log.warning("nobody can tell what is on the picture (%s: %s)", type(e).__name__, e)
        seen = BLIND
    pictures.keep(got["jpeg"], got["eye"], seen)
    return seen


def stretch(walk: str) -> float:
    """1.4 for "walk_forward_140", and 1 when he walks with the steps that he was made with."""
    return int(m[2]) / 100 if (m := STRETCHED.fullmatch(walk)) else 1.0


def about_steps(text: str) -> str:
    """"Not such big ones.", right after he has walked, is about his steps, and does not say so."""
    if len(text.split()) > 4 or re.search(rf"{STEPS_OF_HIS.pattern}|\b(?:walk|go|keep)\b", text, re.I):
        return text
    return f"{re.sub(r'[,.!?]', ' ', text)} steps"


def move_of(step: str) -> str:
    """The move of a row, without how often. Nothing for what is not a move: "say something nice"."""
    name, _, number = step.partition(" ")
    return name if not number or number.lstrip("-").isdigit() else ""


def looks_next(steps: Iterable[str]) -> bool:
    """Is a look the next thing that he does?"""
    return next(filter(None, map(move_of, steps)), "") == SEES


def to_him(why: str) -> str:
    """What his body says of itself, as somebody tells it him."""
    for i, you in (("I was", "you were"), ("I am", "you are"), ("I", "you"), ("my", "your"), ("me", "you")):
        why = re.sub(rf"\b{i}\b", you, why)
    return why


def stems(text: str) -> set[str]:
    """Its words without their endings, and without the small ones: "Now the push-ups." is about push and up."""
    words = re.findall(r"[a-z]+", text.lower().replace("_", " "))
    return {re.sub(r"(?<=..)(?:ing|es|s|e)$", "", w) for w in words if w not in SMALL_WORDS}


AS_HE_WENT = stems("faster quicker quick quickly fast slow slowly speed any can could was too bit little lot much more even "
                   "still than but not now again go come teddy tony turn walk enough s re are")  # another: something else
# ... and of what they say to him while he walks. "Keep left of the chair" is more than that, and for his own mind
HIS_WAY = stems(" ".join(when.number(n) for n in range(1, 100))) | stems(
    "teddy tony no yes ok okay all now again still just can could would will ll s t is don not do stop say tell until till"
    " straight forward forwards ahead onwards further farther longer far long enough bit little touch tad slightly more keep go"
    " walk carry move continue stay turn bear head steer veer curve step steps degree degrees hundred another close near good"
    " half quarter full whole circle only by thank thanks any anymore never take too")


def in_goes(step: str, own: set[str]) -> list[str]:
    """As often as it says, in as many goes as his body takes for it. A move that he has dreamed up himself (`own`) it does
    once at a time, and one that ends on the floor only once."""
    name, _, number = step.partition(" ")
    n = 1 if name in BY_NUMBER or not move_of(step) else int(number or A_FEW.get(name, 1))
    if n < 2:
        return [step]
    if name in own or name.startswith(TO_THE_FLOOR) and name not in IN_ONE_PIECE:
        return [name] * (n if name in own else 1)
    most = MOST if "walk_" in name else IN_ONE_PIECE.get(name, AT_ONCE)  # he falls as he begins and stops, not on the way
    return [f"{name} {min(most, n - done)}" for done in range(0, n, most)]


def beat(move: str) -> tuple[float, float]:
    """Of a move that his body does several times in one piece: when the first of them begins, and how long each one takes."""
    keys, (first, last) = itemgetter("keyframes", "again")(json.loads((usual.MOVES / f"{move}.json").read_text()))
    took = [(k["ms"] + k.get("hold_ms", 0)) / 1000 for k in keys]
    return sum(took[:first]), sum(took[first:last + 1])


def faces(steps: Iterable[str], side: str = "") -> str:
    """The side to which such steps turn him, or his head: from then on that is straight ahead of him."""
    for s in steps:
        if s.startswith((*EYES, *ALL_OF_HIM)):
            side = m[1] if (m := re.match(r"(?:turn|quick|look)_(left|right)\b", s)) else ""
    return side


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s]


def asks_more(question: str, than: str, words: str) -> bool:
    """Is there anything in this question that was not in the one before, and that they have asked for? "Are their shoes in the
    picture?" asks for nothing more than "Can I see their shoes?" did, but he looked three times (2026-12-25)."""
    more, before, theirs = ({*re.findall(r"\w+", t.lower())} for t in (question, than, words))
    return bool(more & theirs - before - WHATEVER)


def together(steps: Iterable[str]) -> list[str]:
    """The same moves as he is told of them: "squat 5", "squat 5" are ten squats."""
    steps = [SEES if move_of(s) == SEES else THEIR_WAY if move_of(s) == ANOTHER else s for s in steps]
    rows = [(name, list(same)) for name, same in itertools.groupby(steps, key=lambda s: move_of(s) or s)]
    return [step for name, same in rows for step in (same if len(same) == 1 or name in BY_NUMBER or not move_of(name) else [
        f"{name} {sum(int(s.partition(' ')[2] or 1) for s in same)}"])]


def degrees(count: int) -> int:
    """Of a turn. Up to five are steps."""
    return (count * STEP_DEG if count <= 5 else count) or TURN_DEG


def turned(body: BodyClient, move: str, deg: float, came: float = 0.0, slowly: bool = False) -> tuple[bool, str]:
    """He turns so far, and that takes as many turns as it takes: whether he got there, and what he notices. came: so far he
    had turned before they wanted it at another pace, + = left. When nobody says how, his setting "quick turns" decides."""
    off = deg if move.endswith("left") else -deg
    got = body.turn(off, **({"quick": move in QUICK_TURNS} if slowly or move in QUICK_TURNS else {}))
    went, why = came + got["turned_deg"], got["why"]
    # "quickly", or he believes that he was as slow as ever, 1 of 3 times (2026-12-29)
    side, pace = "left" if went > 0 else "right", ", quickly" * (move in QUICK_TURNS)
    text = f"You have turned {abs(went):.0f} degrees to the {side}{pace}"
    if not why or abs(went) > 0.8 * abs(came + off):  # told that his cable ended a few degrees short of it, he turned back
        return True, text + "."
    if abs(went) <= 3:
        return False, f"You have not turned: {why}"
    return False, f"{text}: {why.removesuffix('. I can turn the other way')}"  # it leads nowhere near there, and he tried


def turned_on(body: BodyClient, job: int, move: str, began: float, end: float | None, slowly: bool) -> tuple[bool, str]:
    """The same when somebody has changed that turn on its way: his body has been told so and ends the part of it that it is
    in, and then comes what is left. began, end: which way he faced, and is to face. None: that is enough, wherever it is."""
    me, asked = f"{os.getpid()}-{threading.get_ident()}", time.monotonic()
    bus.publish("errand", {"by": me})  # who has led him until now would turn him back
    while (s := body.now()) and s.job == job or (did := body.teddyd.job(job))["state"] in ("queued", "running"):
        time.sleep(0.05)
    newest = bus.recent("errand", n=1, max_age_s=time.monotonic() - asked)
    if did["state"] != "done" or newest and newest[0].data["by"] != me:  # "a bit further", and once more: that one leads him
        raise BodyError(did.get("error") or "I was given something else to do")
    at = s.heading if s else began
    off = 0.0 if end is None else end - at
    return turned(body, f"{move.partition('_')[0]}_{'left' if off > 0 else 'right'}", abs(off), at - began, slowly)


def begun(doing: str, then: Iterable[str] = (), now: str = SAID, **more) -> dict:
    """The answer to a call that will take a while. Some models say "Done." when it has only begun, and what they are doing
    a second time."""
    more = {"then": together(then), **more}
    return {"ok": True, "doing": doing, "finished": False, **{k: v for k, v in more.items() if v}, "now": now}


def part_of(text: str, line: str, close: float = 0.85) -> bool:
    """Is `text` a piece of `line`, give or take what speech recognition makes of it?"""
    a, b = (re.findall(r"[a-z0-9']+", t.lower()) for t in (text, line))
    n, close = len(a), close if len(text) > 4 else 1.0

    def like(piece: list[str]) -> bool:  # "for 40 years" is "for forty years"
        heard = [y if x.isdigit() else x for x, y in itertools.zip_longest(a, piece, fillvalue="")]
        return difflib.SequenceMatcher(None, " ".join(heard), " ".join(piece)).ratio() >= close
    return any(like(b[i:i + n]) for i in range(max(1, len(b) - n + 1)))


def _jpeg(bgr: np.ndarray) -> bytes:
    import cv2

    return cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def network() -> str:
    """How he reaches the world."""
    by = {word for port in ports() for start, word in (("wl", "Wi-Fi"), ("e", "a network cable")) if port.startswith(start)}
    return " and ".join(sorted(by)) or "nobody knows how"


def spelled(step: str, known: set[str]) -> str | None:
    """One of his moves, and a number if there is one. Some models write it as words: "look left", "turn left by 90"."""
    words = step.lower().replace("_", " ").split()
    for name in (step.split(" ")[0], *("_".join(words[:n]) for n in range(len(words), 0, -1))):
        rest = " ".join(words[name.count("_") + 1:])
        number = re.search(r"-?\d+", rest)
        if name in known and (number or not rest):
            return f"{name} {number[0]}" if number else name
    return None


def mirrored(text: str) -> str:
    return re.sub(r"(?<![a-z])(left|right)(?![a-z])", lambda m: "right" if m[0] == "left" else "left", text)


def own_step(step: str, taught: Container[str]) -> tuple[str, str]:
    """"sound of a lion": what he has taught himself, and with what he does it."""
    words = step.split()
    return next(((name, " ".join(words[n:])) for n in range(len(words), 0, -1)
                 if (name := "_".join(words[:n]).lower()) in taught), ("", ""))


def values(text: str, can: dict | None = None) -> dict[str, str] | str:
    """"tune=sad, loud=yes" as he writes it, or "tune sad". Anything else is for the first thing that the ability takes."""
    takes = "|".join(((can or {}).get("takes") or {}).get("properties") or ())
    text = re.sub(rf"^\s*({takes})\s+(?!=)", r"\1=", text) if takes else text
    if not re.match(r"\s*\w+\s*=", text):
        return text.strip()
    pairs = (part.partition("=") for part in re.split(r"[,\s]\s*(?=\w+\s*=)", text))
    return {name.strip(): value.strip(" \"'`") for name, _, value in pairs}


def why_not(got: dict) -> str:
    """Why something that he has taught himself has not worked, and whether he is putting it right."""
    return PUTS_RIGHT if got.get("being_put_right") else str(got.get("why"))


def taught_text(can: Iterable[dict]) -> str:
    """What he has taught himself, as he reads it."""
    def briefly(says: str) -> str:
        """"Keep an eye on the door for ten minutes": what `minutes` is stood behind the cut, and it became an hour, 1 of 2
        times (2026-12-29)."""
        cut = says[:TAUGHT_CHARS]
        return says if cut == says else f"{cut.rpartition('. ')[0] or cut}."

    rows = [f"- `{a['name']}`" + (f" ({', '.join(takes)})" if (takes := (a.get("takes") or {}).get("properties")) else "") +
            f": {briefly(' '.join(a['says'].split()))}" for a in can]
    return "\n".join(["# What you have taught yourself\n\nFor `ability`, and what you can do, show and offer like your moves:",
                      *rows]) if rows else ""


def dreamed_up(m: dict) -> bool:
    """He has made this one up himself: neither out of another one nor from somebody's hands (abilities/teaching.py)."""
    return m.get("source") == "self-made" and not m.get("like") and "shown" not in (m.get("tags") or ())


def learning(rows: list[dict]) -> set[str]:
    """What he is still learning. His body counts how often it has done each move, in the version that he has, and how often it
    fell. A dream has to have come true once. Of anything else one fall says little: somebody may have pushed him."""
    names = set()
    for m in rows:
        done, fell = (m.get("went") or {}).get("done", 0), (m.get("went") or {}).get("fell", 0)
        his = OF_HIS.fullmatch(m.get("usual", m["name"]))
        first = 1 if dreamed_up(m) else OFTEN if m["name"] in LEARNING else 0
        first = 0 if his and his[1] == "my" else first  # it has won on his carpet before it was called that
        if done < first or fell * SELDOM > done + fell and (first or fell > 1):
            names.add(m["name"])
    return names | {go for go, takes in TAKES.items() if names & takes}


def in_rows(rows: list[dict]) -> list[dict]:
    """The moves without the recordings from the factory, of which nobody has written down what they look like. What he
    dreamed up differs in one number, so crouch_2cm to crouch_5cm are one row, crouch_2cm/3cm/4cm/5cm."""
    rows, series = [m for m in rows if not m["name"].startswith("factory_")], {}
    for m in rows:
        if n := re.fullmatch(r"(\w+_)(\d+)(cm|deg|s|x)", m["name"]):
            series.setdefault((n[1], n[3], m.get("ok"), m.get("learns")), {})[int(n[2])] = m
    for (does, unit, *_), row in series.items():
        if len(row) > 1:
            first = row[min(row)]
            rows[rows.index(first)] = {**first, "name": does + "/".join(f"{n}{unit}" for n in sorted(row))}
            rows = [m for m in rows if m not in row.values()]
    return rows


def moves_text(body: BodyClient, noises: Mapping[str, tuple[str, np.ndarray]]) -> str:
    """noises: what is to be heard with some of them, and what that is."""
    try:
        rows, dream = body.moves(), body.tools().get("daydream")
    except (BodyError, OSError):
        return "# Your moves\n\nYour body does not answer right now, so you cannot move."
    # there is one way up for each side he can lie on, and the body knows best which one it is
    up = {"name": "get_up", "description": "from lying to standing",
          "ok": any(m.get("ok") for m in rows if m["name"].startswith("get_up"))}
    learns = learning(rows)
    now = {m["usual"] for m in rows if "usual" in m}  # his own way to walk is there as "walk_forward". A new one he practises
    rows = [m | {"learns": m["name"] in learns} for m in rows
            if not STRETCHED.fullmatch(m["name"]) and (
                not (his := OF_HIS.fullmatch(m["name"])) or his[1] == "my" and m["name"] not in now)]
    # "I can't yet, my body is still learning that. I can build it": to music, which he can dance to, 3 of 6 times (2026-12-29)
    goes = [{"name": go, "description": text, "learns": go in learns - {TO_MUSIC},
             "ok": all(m.get("ok") for m in rows if m["name"] in TAKES[go])} for go, text in (
                 (FACE, "turn to whoever is there"), (COME, "walk up to whoever is there and stop in front of them"),
                 (HOME, "walk back to your place, where your cables are laid out"),
                 (TO_MUSIC, "dance in time with the music that is playing in the room, which is new to you. When you hear any "
                            "you are told"))]
    at_you = {"name": LOOK_AT, "description": "look at whoever is there", "ok": True}
    ends = {"name": NECK, "description": "find out how far your head goes to each side, for a minute, only when you are "
                                         "asked to", "ok": True}
    free = {"name": FREE_NECK, "description": "your neck may move again after it has locked itself, only when your human has "
                                              "just told you that they have looked at it and that it is free, so ask them "
                                              "for that first when you are to fix it", "ok": True}
    tune = {"name": TUNE, "description": "play a tune of your own, each time another one, while you go on with whatever you do",
            "ok": True}
    down = {"name": ARMS_DOWN, "description": "let both arms hang",
            "ok": any(m.get("ok") for m in rows if m["name"] == "stand")}
    box = [{"name": move, "description": f"{SONGS[name].says}, on your music box", "ok": True} for move, name in SONG.items()]
    rows = [up, *goes, at_you, ends, free, tune, *box, down,
            *(m for m in in_rows(rows) if not m["name"].startswith("get_up") and m["name"] not in MEASURES)]
    lists = can, not_yet, own, dreams = [], [], [], []
    told: dict[tuple[int, str], str] = {}
    for m in (m for m in rows if m.get("ok")):
        name, text = m["name"], MAKERS_NOTE.sub("", m.get("description") or "")
        text = f"turn{TURNS[name].removeprefix('turning')} on the spot by `count` degrees" if name in TURNS else (
            text + ", to a tune that you play" * (name in TUNES) + (
                f", and what they hear is {noises[name][0]}" if name in noises else ""))
        which = 2 * dreamed_up(m) + bool(m.get("learns"))
        told[which, name], twin = text, mirrored(name)
        if text and twin != name and told.get((which, twin)) == mirrored(text):  # said just before, in the same list
            text = "the other side"
        lists[which].append(name + (f" ({text})" if text and text != name.replace("_", " ") else ""))
    cannot = [m["name"] for m in rows if not m.get("ok")]
    return ("# Your moves\n\nFor `act`, and what you can do, show and offer: " + (", ".join(can) or "none") + "." +
            (f"\nThe same goes for these. You have dreamed them up yourself, and then your real body has done them: "
             f"{', '.join(own)}." if own else "") +
            (f"\nNot yet: your body is still learning these and falls with them. For `act` only when you are told to do that "
             f"very thing, never to show something. Asked what you can do, you are still learning them: "
             f"{', '.join(not_yet)}." if not_yet else "") +
            (f"\nDreamed up by yourself, and your real body has not done them yet, or falls with them. For `act` only when you "
             f"are asked for one of them, and then the smallest number first: {', '.join(dreams)}." if dreams else "") +
            (f"\nNot possible right now: {', '.join(cannot)}." if cannot else "") +
            dreams_text(dream.properties["about"]["enum"] if dream else ()))


def dreams_text(kinds: Iterable[str]) -> str:
    """What he can think about in his head. "slow_turn" is what "turn" means when he does not turn quickly. And for "a quicker
    way to walk" he took "walk_fast" when he saw it here, 5 of 5 times (2026-12-29)."""
    steps = ", ".join(k for k in kinds if k in WAY_TO and k not in ("slow_turn", "walk_fast"))
    return (f"\n\nFor `daydream`: {', '.join(k for k in kinds if k not in WAY_TO)}." if kinds else "") + (
        f" And to go better or quicker than you do now: {steps}." if steps else "")


def on_his_feet(s: BodyState | None) -> bool:
    """In the middle of a move he may lean as he likes: should he fall, his body gets up by itself and goes on."""
    return s is not None and not (s.lying or s.kneeling or s.sitting or s.asleep or s.falling) and (
        not s.move.startswith(TO_THE_FLOOR) if s.busy else s.tilt < LEANING_DEG)


@dataclass
class Repeats:
    """A move that he does several times, as far as his body has told."""
    move: str
    n: int  # so often in all
    aloud: bool  # he was asked to count
    done: int = 0  # ... so often he has done it
    until: int = 1  # ... and so often when the job that his body is at is over
    before: int = 0  # ... and when it began, or went on after a fall
    goes: int = 1  # so often it is to do it in this one
    job: int | None = None
    part: str = ""  # its name for the move
    fell: bool = False  # he begins the last one anew
    said: list[str] = field(default_factory=list)  # the numbers

    @property
    def steps(self) -> bool:
        return self.move.startswith(STEPS)


@dataclass
class Stroll:
    """The walk ahead or back that he is in, as far as his body has told."""
    job: int
    part: str  # its name for this walk
    t: float  # when his first step began
    each: float  # so long one takes
    steps: int  # in all, since he began or got up from a fall

    @property
    def done(self) -> float:
        return max(0.0, time.monotonic() - self.t) / self.each


@dataclass
class Dream:
    """What somebody has asked him to try out in his head. The service has it, because better steps may take longer than the
    talk in which they were asked for."""
    about: str = ""  # until he is through with it
    until: float = NEVER  # at the latest
    best: float | None = None  # how far the best move goes that has come of it, if one has
    begins: bool = False  # what he had found before he was asked is a part of the answer, and no news
    tries: bool = False  # they have asked for it on the carpet, too
    idea: bool = False  # they have told him how it might go

    def news(self, ev: bus.Event) -> bool | None:
        """Something has come of it, or he is through with it. Is that worth a word? None: not even worth knowing. He dreams
        all night, and only what he was asked for is news: the first move that comes of it, one that goes further, or that
        there is none. Of the others he just knows."""
        if not self.about or self.about not in (ev.data.get("effect"), ev.data.get("about")) or self.begins:
            return None
        if ev.topic == "dreamed":
            far = float(ev.data.get("value") or 0)
            if further := self.best is None or far > self.best:
                self.best = far
            return further
        if ev.data.get("state") != "over":
            return None
        self.about, self.until = "", NEVER
        return True if self.best is None else None


@dataclass
class Pace:
    """How he has just turned or walked."""
    turns: bool = False  # or he walks
    quick: bool = False
    wanted: bool | None = None  # quickly or slowly, when they have said how
    moves: Iterable[str] = ()  # the quick ones among his moves
    t: float = NEVER


@dataclass
class Other:
    """One of his moves, slower, bigger ..., which he has yet to make. In a row it is "another_way 3"."""
    move: str
    how: str  # as they want it
    what: dict  # ... and that in numbers, for `BodyClient.vary`
    count: int = 0
    always: bool = False  # from now on
    goes: str = ""  # with such steps he walks to somebody, or to his place
    back_m: float = 0.0  # as far as he has come, and "and back" is no further

    def __str__(self) -> str:
        """For him: "walk forward 2, small steps"."""
        plain = re.sub(r"_[0-9]+$", "", self.goes or self.move).replace("_", " ")
        return f"{plain} {self.count or ''}".strip() + f", {self.how}"


class Talk:
    """One conversation. Subclasses give it a wire: _open, _close, _send_audio, _tell, _answer, say."""

    REPLAY = {"lead": 0, "speed": 3.0}  # how the held microphone goes in (audio.release_hold)
    BATCH = 2  # 20 ms chunks sent together
    MORE = ""  # what only this voice has to be told
    TELLS_TIMES = False  # it says when each of its words is to be heard
    WAITS = False  # it hears and answers everybody while one of its calls has no answer yet

    def __init__(self, brain, route: models.Route) -> None:
        self.brain, self.hub, self.audio, self.route = brain, brain.hub, brain.audio, route
        self.body = BodyClient()
        self.hands = Hands(self.body, lambda: self.audio.voice_until - time.monotonic(),
                           lambda: self.turning or self.hub.engine.handled(), lambda: self.learns)
        self.over = asyncio.Event()  # it ended, whoever ended it
        self.calls = 0  # tools at work: so long the conversation is not closed for quiet
        self.jobs: set[int] = set()  # moves this conversation started
        self.refused: set[int] = set()  # ... and those that his body gave up at once
        self.row: tuple[int | None, str, list[str]] = (None, "", [])  # the move he is doing: job, name, what comes after it
        self.comes_after: list[str] = []  # what he has asked for as "and then", with nothing yet that it could come after
        self.asking: list[str] = []  # moves his body is just being asked for: their numbers are not known yet
        self.repeats: Repeats | None = None  # how far he is with the move that he does more than once
        self.aloud = False  # ... and he counts them
        self.stroll: Stroll | None = None
        self.set_out = ""  # with which words he began his walk
        self.sent = "", NEVER  # words that have sent him another way since then, and when, as long as his voice lacks them
        self.enough_by = ""  # of the sentence that somebody is just saying: so much of it he was to go no further by
        self.sent_to = self.sent_so = ""  # ... and to which side, and what his body does for it
        self.steers = threading.Lock()
        self.wrong: list[str] = []  # what went wrong just now, until he is told
        self.goes_on: list[str] = []  # ... and what he has gone on with
        self.by_itself: set[str] = set()  # moves that his body has gone on with since somebody last spoke
        self.gestures: set[str] = set()  # ... and those that he has asked for himself, and that are done with that
        self.wholes = 0  # moves made of many: their jobs count down from here
        self.sights: list[tuple[dict, str, bool]] = []  # looks of a row: with which eye, what he is to see, is it to be kept
        self.whole_t = NEVER  # when the last one of them was over
        self.taught: dict[str, dict] = {}  # what he has taught himself (abilities/), by name
        self.given: dict[str, list[dict | str]] = {}  # ... and what he does each of them with, the next time and after that
        self.at_work: dict[str, float] = {}  # those that he has begun and that take a while, and since when
        self.led_by: dict[str, object] = {}  # ... and with what: "the red ball"
        self.others: list[Other] = []
        self.made: dict[str, tuple[dict, float]] = {}  # what he has made last out of "wave", and when
        self.strides: dict[str, str] = {}  # the walk that he takes for "walk_forward" because they wanted other steps
        # with which words they did, what he was doing while he tried them in his head, for which walk, and that in numbers
        self.strided: tuple[str, str, str, dict] = "", "", "", {}
        self.comes_as, self.asked_who = "", ""  # the walk in which he is to come to them, and where he was asked which one
        self.coming = "", ""  # with which words he was sent to them last, and in which walk he comes
        # on which way something has lain before him, what, and where he was going
        self.before_it: tuple[int | None, str, str] = None, "", ""
        self.told_over = False  # they know that he can only walk across it, and what may come of it
        self.asks_over = ""  # what they had said last when he spoke of that without doing it
        self.warned = ""  # what they know to be too thick for him
        self.risks_it = False  # they want it, and he is about to do it
        self.crosses = ""  # with which words. So he does from then on, on his way to them and back
        self.walked = "", "", 0  # his last walk, what it is for his body, and how many steps
        self.back_m = 0.0  # so far that has brought him, when they want him back from there
        self.took_back: tuple[str, set[str]] = "", set()  # with which words they wanted that, and what
        self.undoing = threading.Lock()
        self.shown = ""  # ... and one of his walks to be another one from now on. He has shown it
        self.ahead = NEVER, 0.0  # when he last looked aside, and which way he faced before
        # at the latest: he practises, and will tell how it went. Until then the conversation is not closed for quiet
        self.practises_until = self.films_until = NEVER
        self.self_timer = None  # the words in which they asked for a picture that he has noted for later
        self.counts_later = False  # he has just noted that he counts down then, or has just done it: no number now
        self.to_count = False  # ... and his body has done nothing else since then: "And then dance." belongs to it
        self.contests = 0  # so many new ways to walk he has tried since he began to practise, and he was told of each
        # He has found better steps, and nobody has asked to see them: "begun" with the answer to his call, "told" since then
        self.unasked = ""
        self.clock_t = time.monotonic()  # when he was last told what time it is
        self.asked_t = NEVER  # when it last got words to answer
        self.saying = ""  # his answer, on its way through the loudspeaker
        self.gone_on = 0  # how often he was told to go on with his story
        self.called = False  # he has used a tool since somebody said something: "Let me look..." is no story
        self.used: set[str] = set()  # ... namely these. "set": not only looked at a setting, but tried to change it
        self.promised: str | bool = False  # ... or what he was told when he had not, although he said that he would
        self.n_said = 0  # words of his, since somebody last said something to him
        self.n_changed = 0  # how many notes and reminders he has changed since then
        self.times: list[float] = []  # when each of them is to be heard, as far as their sound has come and tells it
        self.unfinished = False  # his last sentence has no end, and nobody has talked over him
        self.unheard = False  # some of what he said since somebody spoke came too early, and was cut off
        self.has_news = False  # since then he has been told something that he is to answer
        self.last_heard = ""  # the last words of the answer that somebody talked over
        self.undone: tuple[float, list[str]] = NEVER, []  # when his body was stopped, and what it still had to do
        self.was_cut = False  # somebody has talked over him in this conversation
        self.cut_t = NEVER  # ... for the last time
        self.rest = ""  # ... and that was still to come
        self.cut = NEVER, ""  # when he was talked over last, and the end of that sentence, which nobody has heard
        self.heard_t = NEVER  # when they had last said something to him
        self.has_sign = ""  # rock, paper, scissors: his own
        self.their_hand = "", ""  # ... for which words of theirs he has looked at it, and what came of it
        self.round = ""  # ... and the words with which a round has begun that his program plays for him
        self.tally: Counter[str] = Counter()  # ... who has won how many rounds of this game ...
        self.tallied = ""  # ... and the words of the last one
        self.first_word_t = NEVER  # until then an ability tells them by itself what they have to know, and he keeps quiet
        self.ended_t = NEVER  # when one of them was through
        self.nameless_t = NEVER  # when somebody has shown him a move that has no name yet
        self.lesson_t = NEVER  # when the last lesson was over ...
        self.another = False  # ... and since then they have spoken of another move that they want to show him
        self.also_read = ""  # what the second pair of ears has read last
        self.spied: list[str] = []  # I spy: everything that he has had in this talk ...
        self.riddle = ""  # ... what they are guessing at ...
        self.to_spy: str | None = None  # ... the words of theirs for which he looks for the next one ...
        self.has_spied: str | None = None  # ... and those since which he may say it ...
        self.plays_spy = False  # ... and they have turned to nothing else since then
        self.only_a_word = False  # ... and it was to stop him: more than a word nobody is to hear
        self.at_it: dict[str, dict] = {}  # calls that will take a while, since he last got words to answer
        self.again: dict[str, int] = {}  # how often he has asked for one of them again
        self.in_turn = asyncio.Lock()
        self.owed: set[str] = set()  # calls that he answers when it is over
        self.quit_t = self.called_t = NEVER  # when he has stopped himself, and when he last asked for a tool
        self.set_t = self.built_t = NEVER  # when he has last changed a setting, or built something
        self.last_set = ""  # ... and which one that was
        self.building = ""  # the wish that went into his workshop last
        self.searching: list[str] = []  # what he is looking up on the web
        self.felt = ""  # what his hands have told him last, since his last move began
        self.sent_back = ""  # the words after which he has been told to take it first
        self.knows_how_long = False  # he can hold something, and has said so
        self.went = ""  # how the last move of a row ended: done, failed or cancelled
        self.has_seen = False  # he has used his eyes, or is about to, since somebody last spoke
        self.will_see = False  # in this very answer he has asked for a look, and he does not know yet what is there
        self.eyes: dict[str, str] = {}  # with which of them he has looked since somebody last spoke, and for what
        self.views: dict[str, str] = {}  # ... and what he saw there
        self.view, self.view_at = "", 0  # what he was told of that last, and how much he had said by then
        self.looking = ""  # somebody has the picture that he has taken with this eye, and will tell him what is on it
        self.side = ""  # which way he has turned since somebody last spoke: what is on that side is ahead of him now
        self.has_said = ""  # all that he has said since somebody last spoke
        self.mid_t = NEVER  # when the second pair of ears last read something, and it was not a whole sentence
        self.reminded: tuple | None = None  # the move that he was last reminded of, which one of several, and what stops him
        self.acted = False  # these words are what became of a move
        self.their_word = False  # somebody has said something since he last felt something, or found his neck locked
        self.of_desk = False  # ... and that was a picture of the desk camera
        self.looked = ""  # which way he turned his head last
        self.at_end = ("", 0, "")  # ... to its end: the setting for that, a value that lets it go further, and at which words
        self.to_somebody = False  # what he says or does next answers what somebody said
        self.they_said: deque[str] = deque(maxlen=6)  # and that is what they said last
        self.all_there = "", ""  # the wish for "all your waves" that has them all in his row, and how many they are
        self.showing: tuple[str, list[str]] = "", []  # what they have last asked to see, and his gestures in it, one by one
        self.saw: list[str] = []  # ... and of the last time that he showed them more than one, they choose "the second one"
        self.kept = False  # he has kept how he stands, and nobody has moved his joints since
        self.learns = {*TAKES, *LEARNING}  # what he is still learning, as far as his body has told
        self.owned_up, self.owned_t = set[str](), NEVER  # ... and what he has said so of, turning, walking ..., and when
        self.pace = Pace()  # of what he has just begun
        self.hurries: bool | None = None  # whether they want it quickly or slowly, if they have said so
        self.at_his_best = False  # ... and he has just been as quick as he can be
        # what he was doing, so many degrees, + = left, which way he faces then, when that was, and its number in `row`
        self.last_turn = "", 0, 0.0, NEVER, 0
        self.faced = 0.0  # ... and which way before that
        self.astray = False  # he has left out a walk or a turn, and nobody has said anything to him since
        self.hears_beat = 0.0  # how many a minute, as he was told last. 0: there is no music
        self.music_loud, self.whirred_t = 0.0, NEVER  # how loud it was then, and when he was seen moving last
        self.dances_until, self.dances_to = NEVER, None
        self._tasks: set[asyncio.Task] = set()

    # ---- the wire ------------------------------------------------------------------------------------------------

    async def _open(self, prompt: str) -> None:
        raise NotImplementedError

    async def _close(self) -> None:
        raise NotImplementedError

    async def _send_audio(self, pcm: bytes) -> None:
        raise NotImplementedError

    async def _tell(self, text: str, answer: bool, about: str = "") -> None:
        raise NotImplementedError

    async def _answer(self, call_id: str, name: str, result: dict) -> None:
        raise NotImplementedError

    async def say(self, text: str) -> None:
        """Exactly these words, aloud."""
        raise NotImplementedError

    async def word(self, text: str) -> None:
        """The same without delay, and he is not told about it."""
        await self.say(text)

    # ---- its life ------------------------------------------------------------------------------------------------

    async def start(self, why: str = "") -> None:
        """Returns when it hears the microphone; raises when it cannot be had."""
        self.loop = asyncio.get_running_loop()
        await self._open(await asyncio.to_thread(self.prompt, why))
        self.go(self._listen_to_mic())
        self.go(self._listens_for_music())

    async def close(self) -> None:
        self.over.set()
        self._was_said()
        self.hands.end()
        for t in list(self._tasks):
            t.cancel()
        try:
            await self._close()
        except Exception as e:
            log.info("closing the voice: %s", e)
        self.body.close()

    def touched(self) -> None:
        """Somebody moves his joints. Without a word about it he takes "from now on stand like this" for what he has just kept,
        and the new pose is lost."""
        if self.kept:
            self.kept = False
            self.go(self.tell(MOVED_SINCE, answer=False))

    def go(self, work: Coroutine) -> None:
        """Do something next to the conversation, and end with it."""
        t = asyncio.create_task(work)
        self._tasks.add(t)
        t.add_done_callback(self._done)

    def _done(self, t: asyncio.Task) -> None:
        self._tasks.discard(t)
        if not t.cancelled() and (e := t.exception()) is not None and not self.over.is_set():
            log.warning("the voice broke off: %s: %s", type(e).__name__, e)
            self.over.set()

    async def _listen_to_mic(self) -> None:
        while not self.over.is_set():
            await self._send_audio(b"".join([await self.audio.next_chunk() for _ in range(self.BATCH)]))

    def prompt(self, why: str = "") -> str:
        """What hardly changes comes first: providers keep the beginning of a prompt in a cache."""
        self.clock_t = time.monotonic()
        now = " ".join(filter(None, [
            clock(), when.calendar(), soul.age(), soul.minds(self.route), self.body.context(), self._music(),
            memory().lately(off=since.off()), self.hub.lately(), since.unasked(memory())]))
        know = working_memory(MEMORY_CHARS, ids=True, own=LESSONS)
        with suppress(BodyError, OSError):
            self.learns = learning(self.body.moves())
        self.taught = self._can()
        return soul.prompt("voice", self.MORE, moves_text(self.body, self.hub.noises), taught_text(self.taught.values()),
                           since.news(memory()), f"# What you know now\n\n{know}" if know else "",
                           f"# Now\n\n{now}" + (f" You are listening because: {why}." if why else ""))

    async def tell(self, text: str, answer: bool = True, more: str = "", about: str = "") -> None:
        """Words that did not come through the microphone. answer: he may react to them; else he just knows. more: how to go
        on after that, if he has said hardly anything yet. about: of what he just knows about this, only the last counts."""
        if answer:
            await self._keep_time()
            self.asked_t, self.only_a_word = time.monotonic(), False
            self.to_somebody = self.to_somebody and not text.startswith("<")
            self.acted = self.acts and text.startswith("<")
            self.their_word, self.of_desk = not text.startswith("<senses>"), False
            self.at_it.clear()
            self.again.clear()
            self.will_see = False
            looked = more == TELL
            if looked and "ou could not" not in text:
                self.view, self.view_at = text.removeprefix("<senses>").removesuffix("</senses>"), len(self.has_said)
            owed = set(self.owed)
            while owed & self.owed:  # their answers come before the news, and nothing is said to them
                await asyncio.sleep(0.01)
            did = ""
            if more == TELL and not MORE.search(self.request):
                self.by_itself |= self.gestures  # told what he saw he bowed once more, 2 of 20 times (2026-12-25)
                to_come = {BACK, self.row[1], *map(move_of, self.row[2])}  # nor that he turns back after a look aside
                did = ", ".join(f"`{name}`" for name in sorted(self.by_itself - TOOLS.keys())
                                if not to_come & {name, ALL_OF_HIM.get(name)})
            if not text.startswith("<senses>"):
                self.they_said.append(text)
                self.n_said, self.times, self.unfinished, self.astray, self.heard_t = 0, [], False, False, time.monotonic()
                self.called = self.promised = self.has_seen = False
                self.used.clear()
                self._begin_anew()
                self._from_the_top(text)
                self._about_a_lesson(text)
            self.unasked = "told" if THEN_TRY[False] in text else self.unasked
            goes_on = text.startswith(GO_ON)
            self.gone_on = self.gone_on + 1 if goes_on else GO_ONS if text.startswith("<senses>") else 0
            # asked for a look and a joke, he told the joke while he looked, and once more with what he had seen
            if more == TELL and not self.tells and (heard := self._besides()):
                more = HEARD.format(heard)
            elif self.n_said >= LONG and (more != TELL or self.tells):
                more = NOT_TWICE
            if did:
                more = more.replace(" If they asked", f"{DID.format(did)} If they asked", 1)
            more = "" if goes_on else FINISH if self.unfinished else more
            if more:
                text = f"{text.removesuffix('</senses>')}{more}</senses>"
            self.has_news = text.startswith("<senses>")
        await self._tell(text, answer, about)
        if answer and looked and SIGHT.search(self.request):
            self.go(self._keeps_it_to_himself())

    async def _keeps_it_to_himself(self) -> None:
        """"Turn right, and if somebody is there, wave": nobody was there, and he said nothing, 2 of 9 times. Or only "Sitting.
        And looking around now." (2026-12-25)."""
        view, called_t = self.view, self.called_t
        await asyncio.sleep(SILENT_S)
        await self.hub.pause()
        if view and self.view == view and called_t == self.called_t and not (self.has_told or self.brain.busy()):
            await self.tell(WAITING)

    async def _keep_time(self) -> None:
        """A conversation lasts for up to two hours, and he would go on giving the time at which it began. How long a timer
        still has he guessed or read wrong from the clock, 3 of 4 times (2026-12-24): that is counted for him as well."""
        soon, t = timers(time.time()), time.monotonic()
        if t - self.clock_t > min(minute_s(), SOON_S if soon else 60):
            self.clock_t = t
            # told as something that he notices, "it is three in the morning" was in every fifth answer (2026-12-25)
            await self._tell(f"<clock>{clock()}{soon}</clock>", False, "clock")

    def _music(self) -> str:
        """What has changed: whether music plays, and how quick it is. While he talks, plays or moves, that he hears none says
        nothing, and his steps have a beat as well. After them he listens anew."""
        ears, speaker, now, s = self.hub.music, self.audio.speaker, time.monotonic(), self.body.now()
        if self.row[1] or self.hands.moving or s and s.busy:
            self.whirred_t = now
        still_s = now - self.whirred_t
        quiet_s = min(still_s, now - max(speaker.until, speaker.tune_until))
        if quiet_s < MUSIC_S:
            return ""
        over = self.hears_beat and ears.loud(MUSIC_S) < GONE * self.music_loud  # what he heard before it still has a beat
        if not over and still_s >= min(HEARS_S) and (beat := ears.beat()):
            was, self.hears_beat, self.music_loud = self.hears_beat, 60 / beat.period_s, ears.loud()
            same = was and max(was, self.hears_beat) < OTHER_BEAT * min(was, self.hears_beat)
            return "" if same else IN_THE_ROOM.format(round(self.hears_beat))
        if not self.hears_beat or not over and quiet_s < max(HEARS_S):
            return ""
        if over:
            ears.forget()
        self.hears_beat = 0.0
        return "You hear no music any more."

    async def _listens_for_music(self) -> None:
        """All that the voice gets is words. "Do you hear the music?" He looked for it with his eyes, for up to 11 s, and said
        that there is none, 3 of 3 times. When it was over he said that he still hears it (2026-12-29)."""
        while True:
            await asyncio.sleep(MUSIC_S)
            if text := await asyncio.to_thread(self._music):
                await self._tell(f"<senses>{text}</senses>", False, "music")

    # ---- what is said --------------------------------------------------------------------------------------------

    def reads(self, text: str, paused: bool) -> None:
        """The words so far, from the second pair of ears. When somebody begins to talk to him in the middle of a move, he is
        reminded of it before he answers: asked how he was he made up a fall, 1 of 3 times. Told here as well what `act` and
        `after` do with that move, he did it twice or broke it off, 2 of 14 times (2026-12-24)."""
        now, s = time.monotonic(), self.body.now()
        begins, self.mid_t = now - self.mid_t > SENTENCE_S, NEVER if paused else now
        if begins:
            self.go(self._keep_time())
        doing, again = self.row[1] or (s.move if s and s.busy else ""), self.repeats
        at = min(again.done + 1, again.n) if again and doing == again.move else 0
        before = self.before_it[1] if self.row[0] and self.before_it[0] == self.row[0] else ""
        which, stopped = (self.row[0] or (s.job if s else 0), at, before), now - self.hub.engine.stop_t < 1
        if begins and doing == SAYING and not stopped and (to_come := [s for s in self.row[2] if move_of(s) not in ("", SEES)]):
            self.go(self.tell(ABOUT_TO.format(together(to_come)[0].replace("_", " ")), answer=False, about="move"))
        elif begins and doing == "learn_move" and not stopped:
            self.go(self.tell(lesson.SHOWN, answer=False, about="move"))
        elif begins and doing and doing != SAYING and which != self.reminded and not stopped:
            self.reminded = which
            feet = ", on your feet" if on_his_feet(s) else ""
            part = "step" if again and again.steps else "number"
            of = f", {part} {at} of {again.n}, and {again.n - at or 'none'} more after it" if at else ""
            before = before and BEFORE_IT.format(before) + OF_SUCH[bool(FLAT.search(before)) and "thick" not in before]
            self.go(self.tell(AT_IT.format(feet, doing.replace("_", " ") + of, before), answer=False, about="move"))
        words = text if paused else enough_so_far(text)
        if words and words != self.enough_by and self.goes_somewhere:
            self.go(self._goes_as_they_say(words))
        self.enough_by = "" if paused else words or self.enough_by
        self.also_read = text
        self._from_the_top(text)

    def doubted(self) -> None:
        """He is just being told that they are probably not for him."""

    def hearing(self, text: str) -> None:
        """The words so far, while someone is still talking."""
        if text := text.strip():
            self.brain.on_words(text, final=False)

    def heard(self, text: str) -> None:
        self._was_said()  # whoever answers has heard him
        self.gone_on, self.n_said, self.astray, self.unfinished, self.acted = 0, 0, False, False, False
        self.only_a_word = self.called = self.promised = self.has_seen = self.will_see = self.counts_later = False
        self.used.clear()
        self.times, self.heard_t = [], time.monotonic()
        self.at_it.clear()
        self.again.clear()
        self._begin_anew()
        if text := text.strip():
            self.to_somebody = self.their_word = True
            self.they_said.append(text)
            # They have counted along. He heard it when it was over, and went on: "Three. Two. One. Happy New Year, Sam."
            self.counts_later = countdown.begins(text.split()) is not None and (
                time.monotonic() - self.hub.counts_until < ALONG_S)
            if time.monotonic() - self.sent[1] < HAD_S and part_of(self.sent[0], text):
                self.sent = text, NEVER
            self._from_the_top(text)
            self._about_a_lesson(text)
            self.brain.on_words(text, final=True)

    def _begin_anew(self) -> None:
        """Somebody has said something: what he has done, seen and said before that does not count any more."""
        self.has_sign = self.has_sign or games.sign(self.has_said)
        self.by_itself.clear()
        self.gestures.clear()
        self.eyes.clear()
        self.views.clear()
        self.view = self.has_said = self.side = ""
        self.unasked, self.first_word_t = "", NEVER
        self.unheard = self.has_news = self.risks_it = False
        self.n_changed = 0

    def _besides(self) -> str:
        """What he has said since they spoke, but not that he looks, turns or comes. With "Up." or "My neck goes no further." as
        what they have heard, he left out how old he is, 1 of 2 times (2026-12-25)."""
        said = " ".join(s for s in sentences(self.has_said) if not BY_THE_WAY.search(s))
        return said if len(said.split()) > 2 else ""

    def _answers(self) -> None:
        """He says or does something. When it is about what somebody said, that was meant for him."""
        if self.to_somebody:
            self.to_somebody = False
            self.brain.on_answered()

    def says(self, text: str) -> None:
        """His answer. It counts as said when it has been heard."""
        self._was_said()
        self.last_heard = ""
        if text := text.strip():
            self._answers()
            self.saying = text
            if self.goes_somewhere and not (self.called or self.n_said):
                self.go(self._goes_as_they_say(self.request, text))
            self.n_said += len(text.split())
            self.has_said += f" {text}"
            if stems(self.riddle) & stems(f"{self.request} {text}"):
                self.riddle = ""  # they have guessed it, or he has told them
            self.unfinished = text.endswith(("...", "…"))
            self.go(self._until_heard(text))
            if self._agrees(text):
                self.go(self._at_their_word(self.request, text))

    async def _at_their_word(self, asked: str, text: str) -> None:
        """ "Wave." "That was the slow one. It is how I wave now.", and his arm came 4 s later, when he had said all of it
        (2027-01-01). His call may still be on its way, or a sign in his words that stands for it."""
        await asyncio.sleep(PROMISE_S)
        if self.request is asked and not self.hands.has_a_sign and (move := self._agrees(text)):
            self.row = None, move, []
            await self._next()

    def _n_heard(self) -> int:
        """So many words of it have been heard, as far as the clock can tell."""
        began, end = self.audio.voice_t, self.audio.voice_until
        return int(len(self.saying.split()) * (time.monotonic() - began) / max(0.1, end - began))

    def near(self) -> str:
        """The words that he is saying just now, and a few before and after them."""
        words, at = self.saying.split(), self._n_heard()
        return " ".join(words[max(0, at - 9):at + 5])

    def no_more(self, since: float, words: str) -> bool:
        """Somebody has said a word or a whole sentence, and nothing else since then. A voice that still waits need not. True:
        it knows that now."""
        return False

    def not_taken(self) -> list[str] | None:
        """What was said to him and has not reached him. None: nobody knows yet whom it was for."""
        return []

    def hush(self) -> None:
        """Somebody talks over him, and the voice does not know it yet: what it still sends is not to be heard."""

    def cut_off(self, text: str | None = None) -> None:
        """Somebody talked over him: stop, and only `text` of the answer was heard (None: nobody knows how much)."""
        self.audio.speaker.cut()
        self.hands.end()
        if self.saying:
            self.was_cut, self.cut_t = True, time.monotonic()
        if text is not None:
            words, self.saying = self.saying.split(), text.strip()
            self._was_said()
            self._is_left(words, len(text.split()) - text.endswith("..."))

    def _is_left(self, words: list[str], heard: int) -> None:
        """Only so many words of what he was telling have been heard."""
        broken = len(words) > 7 and words[-1].endswith(("...", "…"))
        if broken or len(words) >= LONG:
            self.rest = ""  # of an older story, which he may just be about to be told
        if rest := words[heard:]:
            self.cut = time.monotonic(), " ".join(words[max(0, heard - 2):])
        if len(rest) >= LONG or broken:
            self.go(self._keep_the_rest(" ".join(rest), " ".join(words[:heard][-8:])))

    async def _keep_the_rest(self, rest: str, heard: str) -> None:
        """His voice forgets what nobody has heard. Asked to go on after a "wait", it added one sentence to its story, or began
        it anew (2026-12-24). He is told when they have his answer, and before they say more: "Go on" came at once, and the
        rest of the story only behind another one (2026-12-25)."""
        self.rest, began, answered = rest, time.monotonic(), False
        talked_t = began
        while time.monotonic() - talked_t < REST_S:
            await asyncio.sleep(0.05)
            his = self.audio.talking
            answered = answered or his and (self.heard_t > began or self.only_a_word)
            if self.hub.talks():
                if answered and not his:
                    break
                talked_t = time.monotonic()
        if self.rest is rest:  # else more of it is known by now
            known = rest[:MEMORY_CHARS // 2]
            was, go_on = (BROKEN if heard and len(rest.split()) < LONG else ALL if re.search(r"\w[.!?][\"”’']?$", known)
                          else BEGUN)
            t, undone = self.undone  # not when another move took its place
            what, how = UNDONE if undone and t > began - 1 and self._stopped_since(t - 2) else ("", "")
            await self.tell(REST.format(was.format(heard if was == BROKEN[0] else known),
                                        what.format(", ".join(together(undone))), how, go_on), answer=False, about="rest")

    def interrupted(self) -> None:
        """The second pair of ears noticed that somebody talks over him: he stops."""
        words = self.saying.split()
        if time.monotonic() < self.audio.voice_until:
            words = words[:self._n_heard()]
            self.last_heard = " ".join(words[-8:])
            words += ["..."] * bool(words)
        self.cut_off(" ".join(words))
        self.hush()

    async def stopped(self, word: str, over: str = "") -> None:
        """He was told to stop while he talked. With the word alone he called `stop` 8 of 30 times and began the story anew
        when he was asked to go on; told first that his body is still, he talked on, 8 of 60 times. Like this he did
        neither (0 of 30), and "go on" took him to where he had been (2026-12-23)."""
        heard = LAST.format(self.last_heard) if self.last_heard else ""
        await self.tell(f"{word} <senses>You are quiet now: a word, or none.{heard}{over}</senses>")
        self.only_a_word = True

    def timed(self, text: str) -> Sequence:
        """Each word of what he is saying, and when it is heard, where a voice tells."""
        return [(word, None) for word in text.split()]

    async def _until_heard(self, text: str) -> None:
        """What he was talked over with ends in "..." in its history, and after a few of those the model leaves its own
        stories like that, some after three words. No instruction kept it from it. Asked to go on with one of these, it only
        ends the sentence: "...by its sound, before it came into view." (2026-12-25)."""
        self.hands.begin(self.timed(text))
        await asyncio.sleep(0.3)  # the sound may come a moment after the words
        while self.audio.talking:
            await asyncio.sleep(0.05)
        if self.saying is text:
            self._was_said()
            if (self._to_cross() or self.before_it[1] and OVER_IT.search(text)) and not self.called and self._is_flat():
                self.asks_over = self.request  # "Shall I step over it?" "Yes."
            if self.to_count and not (self.called or RATHER_NOT.search(text)) and (
                    noted := await asyncio.to_thread(memory_tools.then_too, self.request)):
                self.called, self.clock_t = True, NEVER
                await self.tell(f"<senses>{noted}</senses>", answer=False, about="then")
            enough = 0 if self.gone_on else 20 if self.called else 1 if self.was_cut else 10
            dots, n = ("...", "…"), len(text.split())
            ends = self.rest and part_of(*(" ".join(t.split()[-5:]) for t in (self.rest, text)))  # that was all of it
            unfinished = text.endswith(dots) or (
                text.startswith(dots) and self.was_cut and not (self.gone_on or ends) and n < 2 * LONG)
            if unfinished and n > enough and self.gone_on < GO_ONS and not self.only_a_word:
                await asyncio.sleep(0.2)
                if not (self.saying or self.hub.talks()):  # nobody asks him what happened then
                    await self.tell(FROM_THERE.format(" ".join(text.rstrip(". …").split()[-8:])))
            elif games.ROUND.search(self.request) and games.sign(text) and self.their_hand[0] is not self.request:
                await self._sees_their_hand()  # he forgot it, 8 of 29 times
            elif self.to_spy is self.request or not self.has_seen and (
                    games.spies(text) is not None and self._is_to_spy(begins=True) or games.invites(self.request) and (
                        self._is_to_spy() and not (A_QUESTION.search(self.request) or games.THEY_BEGIN.search(text)))):
                self._begins_to_spy()  # "Look around first.", and nothing came of it, 1 of 5 times
            elif self._is_to_come(text) or self._leaves_it(text):
                await asyncio.sleep(PROMISE_S)
                if self.saying or self.hub.talks():
                    return
                if move := COME if self._is_to_come(text) else self._agrees(text):
                    self.row = None, move, []
                    await self._next()
                elif told := self._leaves_it(text):
                    self.promised = told
                    await self.tell(told.replace("{}", text))

    def _is_to_come(self, text: str) -> bool:
        """He says that he comes, or has counted and is to look for them then, and has not asked his body for it."""
        last = re.split(r"(?<=[.!?…])\s+", text)[-1].rstrip(".!…")
        if self.only_a_word or self.tells or self._is_at_that() or self.at_work or self._stopped_since(self.heard_t):
            return False  # "Here I come!" can be the end of a story
        return not any(n.startswith("walk") or n in (FACE, HOME) for n in self.gestures | self.by_itself) and bool(
            HERE_I_COME.search(last) or COUNTED.search(last) and self._is_to_seek())

    def _is_to_seek(self) -> bool:
        """They want to be found, and he has neither gone to them nor looked for them."""
        asks = TO_SEEK.search(self.request) and (WISH.search(self.request) or not A_QUESTION.search(self.request))
        return bool(asks) and not (self.used & {"see", "ability"} or (self.gestures | self.by_itself) & {FACE, COME})

    def _seeks_after_a_count(self) -> bool:
        return bool(COUNT_FIRST.search(self.request)) and (self._is_to_seek() or COME in map(move_of, self.row[2]))

    def _has_counted(self) -> bool:
        """He has counted aloud, and as far as they have said. "You count to ten": "One. Two. Three.", and he set out, and what
        he counted on his way was not heard (2027-01-01)."""
        numbers = [int(n) for n in re.findall(r"\d+", when.digits(self.has_said))]
        on, goal = [b for a, b in itertools.pairwise(numbers) if abs(a - b) == 1], COUNT_TO.search(when.digits(self.request))
        return bool(on) and (not goal or int(goal[1]) in (*on, numbers[-1]))

    def _leaves_it(self, text: str) -> str:
        """He says that he looks, that he builds it, that it is quiet now, or that his hands are ready to take it, and does
        nothing. Or he cannot do what they wish for, and that is all. What he is told about it then."""
        orders = not A_QUESTION.search(self.request)
        wish = WISH.search(self.request) and not ASKS_HOW.search(self.request)
        builds = not self.used & {"build", "think", "daydream", "practise"} and (any(
            WILL_BUILD.search(part) and not THEY_FIRST.search(part) and not UNTIL_THEN.search(part)
            for part in re.split(r"(?<=[.!?…])\s+", text)) or (wish or orders) and AM_BUILDING.search(text)
            and not workshop.running())
        again = builds and self.promised == NOT_NO  # "I will build a quicker turn, then", and nothing followed (2026-12-29)
        if self.promised and not again or self.only_a_word or self._is_at_that() or self.searching or self.brain.answering():
            return ""
        if not self.used - {"recall", "feel", "settings"} and (sets := self._sets_it_further()):
            return f"<senses>{sets}</senses>"
        since = time.monotonic() - self.lesson_t
        again = since < NAMES_S and lesson.starts_over(self.request) or since < lesson.AFTER_ONE_S and lesson.ANOTHER.search(
            self.request)
        if (again or TEACHES.search(self.request)) and self._may_learn() or self._frees_arms(text) is not None:
            return LET_THEM
        if not self.called and self._to_cross() and self._is_flat() and (
                self.before_it[1] and (wish or orders) or orders and FLAT.search(self.request) and tells_him_to(self.request)):
            return DO_CROSS.format(self.before_it[2] or "walk_forward")
        # "The royal wave." "The royal wave. Noted.", and it was called "shown 1" (2027-01-01)
        if time.monotonic() - self.nameless_t < NAMES_S and not (self.called or text.rstrip().endswith("?")) and (
                NAME_IT.search(self.request) or stems(text) & stems(self.request)):
            return KEEPS_NAME
        last = re.split(r"(?<=[.!?…])\s+", text)[-1].rstrip(".!…")
        if builds or not self.called and (
                PROMISE.search(last) and not UNTIL_THEN.search(last) or GIVEN.search(self.request) and READY.search(text)
                or orders and TO_DANCE.search(self.request) and WILL_DANCE.search(last)):
            return PROMISED
        doing = not self.called and (wish or orders) and SAYS_DOING.match((sentences(text) or [""])[0])
        for says in (doing, ANNOUNCED.match(last)):
            if says and self._only_announced(says[1]):
                return PROMISED.format(says[0].rstrip(".!…"))
        if not self.called and (wish or orders) and COUNTED.search(last) and COUNT_FIRST.search(self.request):
            return self.request.join(THEN_DO)
        if not self.called and orders and len(text.split()) > 3 and part_of(text, self.request) and not TO_SAY.search(
                self.request) and (self._seeks_after_a_count() or self._named()):
            return PROMISED  # "Close your eyes, count to eight, and then look for me.", and that was all
        if not (text.rstrip().endswith("?") or self.used & {"remember", "forget"}) and (
                left := memory_tools.day_off(self.request)):
            return left.join(STILL_SET)
        offers = offer(text)
        asked = orders and tells_him_to(self.request)
        if offers and offers["goes"] and not self.called and (asked or SOUGHT.search(self.request)):
            return OFFERED
        if (wish or orders) and "stop" not in self.used and IS_QUIET.search(last) and self._plays():
            return PLAYS_ON
        if self.used - {"recall", "feel", "settings"} or RISKY.search(self.request):
            return ""
        if (no := CANNOT.search(text)) and TO_A_BEAT.search(self.request):  # "I can try", he said, and nothing played
            return "" if no[0].lower().endswith("try") and not self.hears_beat else HE_CAN.format(f"`{TO_MUSIC}`")
        if CANNOT.search(text) and self._such_steps(text):
            return HE_CAN.format(THAT_WALK)
        contest = CONTEST.search(self.request) and not (text.rstrip().endswith("?") or RATHER_NOT.search(text))
        if ((TRIES.search(text) or WOULD_FALL.search(text)) and (wish or asked) or contest and (wish or orders)) and not (
                self.called or THEY_FIRST.search(text)) and self._named() or self._only_says(text):
            return HE_CAN.format("the move that they have named")
        if (TOO_SLOW.search(self.request) or CANNOT.search(text)) and (steps := self._wants_better()):
            dream = self.hub.dream  # is he looking for just that already?
            return "" if steps == dream.about and time.monotonic() < dream.until else IN_YOUR_HEAD.format(steps)
        if not (wish or orders and "settings" in self.used or asked and offers) or IN_WORK.search(text):
            return ""
        if CANNOT.search(text):
            return "" if BY_NATURE.search(text) else NOT_NO
        return OFFERED if offers and not self.called else ""

    def _wants_better(self) -> str:
        """The kind of steps that they want quicker or better than he does them, if there is one. A bare "faster!" is about how
        he has just gone."""
        asks = self.request
        if "daydream" in self.used or not BETTER.search(asks) or A_QUESTION.search(asks) and (
                ASKS_HOW.search(asks) or not WISH.search(asks)):  # "why are you so slow?"
            return ""
        so = time.monotonic() - self.pace.t < LATELY_S and self._once_more()
        return dream_of(asks, WAY_TO) or ("turn" if self.pace.turns else "walk") * so

    def _once_more(self) -> bool:
        """ "Faster!", "again", "a bit more": is it about what he has just done, and nothing else?"""
        return not (stems(self.request) - AS_HE_WENT or re.search(r"\b(?:left|right)\b", self.request, re.I))

    def _plays(self) -> bool:
        """Is there music, a metronome or rain?"""
        return time.monotonic() < self.audio.speaker.tune_until

    def _only_announced(self, what: str) -> bool:
        """They have asked for a move, he says that it comes now, or that he is doing it, and has not asked his body for it."""
        if self._stopped_since(self.heard_t) or "remember" in self.used:
            return False  # "And then I dance.": after the countdown, as he has just noted
        its = stems(what)
        done, named = self.gestures | self.by_itself, {n for n in self._named() if any(s.startswith(n) for s in its)}
        did = stems(" ".join([*done, *self.used, *(ALSO_CALLED.get(name, "") for name in done), *map(str, self.others)]))
        # "Then two big ones.", "Then back.": he had taken bigger steps, and gone backward (2026-12-29)
        return bool(named) and not any(d.startswith(n) for n in named for d in did)

    def _named(self) -> set[str]:
        """The words in their request that are names of moves. What he has dreamed up has half the language in its names: "Let's
        see" shares an s with `on_left_leg_3s`, and "out" and "hands" are in many."""
        return stems(self.request) & stems(" ".join(m["name"] for m in self.body.moves() if not dreamed_up(m)))

    def _is_at_that(self) -> bool:
        """His body is at something, and it is more than a move of before that is not over yet: when he still waves and they
        say "Bow.", then "Bowing.", and no more, is as good as nothing (2027-01-01)."""
        before = not (self.called or self.by_itself or self.row[2] or self.at_work or self.goes_somewhere)
        return bool(self.row[1]) and not (before and self.row[1] in {m["name"] for m in self.body.moves()})

    def _only_says(self, text: str) -> str:
        """ "Wave." "There. The duck wave, as agreed.", and no more (2027-01-01). The move, when that is all they have said, and
        Simon has nothing to say here. "Thank you." and "Listen." are names of moves, too, and no orders to move."""
        said = NAME_FIRST.sub("", self.request)
        if not commands(said) or self.called or self.promised or self.only_a_word or self._is_at_that() or self._stopped_since(
                self.heard_t) or any(p.search(text) for p in (RATHER_NOT, THEY_FIRST)) or text.rstrip().endswith("?") or any(
                "simon" in line.lower() for line in self.they_said):
            return ""
        its, (showed, t) = stems(said), self.hands.showed
        if t > self.heard_t and its & stems(showed):
            return ""  # "👋 There.": his arm has done it with that
        able = [name for m in self.body.moves() if stems(name := m["name"]) == its and name != "listen"]
        return max(able, key=lambda name: len(name) * (name.replace("_", " ") in said.lower()), default="")

    def _agrees(self, text: str) -> str:
        """That move, when he has nothing against it: it begins without asking his mind again. How far he walks or turns, to
        what he dances, and whether somebody stands where he kicks, his mind has to say. "Sit down." "The floor is cold." it
        has to think over as well."""
        move = self._only_says(text)
        said = AGREES.search(text) or SAYS_DOING.match((sentences(text) or [""])[0]) or stems(text) & stems(move)
        return "" if not said or move.startswith((
            "walk_", "turn_", "quick_", "step_", "dance", "come_", "kick_", "punch_")) else move

    def _may_learn(self) -> bool:
        """They may want to show him a move now, and he has not begun with it, nor is it just over."""
        return "learn_move" in self.taught and not (self.used & {"act", "ability"} or self._is_in("learn_move")) and (
            self.ended_t < self.heard_t)

    def _is_in(self, name: str) -> bool:
        """He is at that thing that he has taught himself."""
        return time.monotonic() - self.at_work.get(name, NEVER) < LESSON_S

    def _frees_arms(self, text: str) -> int | None:
        """After how many of these words he tells them to move his arms, which are as stiff as before."""
        if not (self._may_learn() and LEARNS.search(self.request)):
            return None
        free = ARMS_FREE.search(text) or TEACHES.search(self.request) and MY_ARMS.search(text)
        return len(text[:free.start()].split()) if free else None

    def _was_said(self) -> None:
        text, self.saying = self.saying, ""
        if text:
            self.brain.on_said(text)

    # ---- what he does --------------------------------------------------------------------------------------------

    async def call(self, call_id: str, name: str, args: dict | None) -> None:
        """Answer one tool call. Whatever goes wrong comes back as words."""
        self._answers()
        t0, args, asked = time.monotonic(), dict(args or {}), name
        if has := self._can_already(name, args):
            name, args = "act", has
        same = f"{name} {json.dumps({k: v for k, v in args.items() if k != 'question'}, sort_keys=True)}"
        self.calls += 1
        self.called, self.called_t, self.will_see = True, t0, self.will_see or name == "see"
        self.used.add("set" if name == "settings" and (args.get("undo") or args.get("to") not in (None, "")) else name)
        self.plays_spy = self.plays_spy and name in ("see", "recall", "act")
        try:
            if name == "act" and args.get("after") and not self.row[1]:  # after what? That may be yet to come
                await asyncio.sleep(SHORTLY_S)
            # "Take a step back, look to your left, and tell me what is there" came as two calls at once: he looked while he
            # walked, and never told what he saw, 2 of 7 times (2026-12-25)
            async with self.in_turn if name in IN_TURN or name == "settings" and args.get("to") else nullcontext():
                again = same in self.at_it and bool(self.row[1] or self.calls > 1)  # some models ask again while he is at it
                if again:
                    result = self.at_it[same]
                elif name in IN_TURN and self._stopped_since(t0):  # while it waited for its turn
                    result = STOPPED
                elif self.to_count and name in ("ability", "act", "build", "see", "think") and (
                        noted := await asyncio.to_thread(self._after_the_count, name)):
                    result = {"ok": True, "result": noted}
                elif name == "act" and (self.will_see or not self.has_seen) and IF_SEEN.search(self.request) and (
                        not str(args.get("move")).startswith(TO_SEE)):
                    result = UNSEEN if self.will_see else LOOK_FIRST
                    if self.will_see:
                        self.at_it[same] = result
                elif name == "see" and GIVEN.search(self.request) and not RISKY.search(self.request) and not (
                        self.acts or self.holds or args.get("keep") or args.get("film") or self.sent_back is self.request) and (
                        args.get("eye") or "head") == "head":
                    result, self.sent_back = TAKE_FIRST, self.request
                elif self.sent_back is not self.request and (why := self._has_that(name, args)):
                    result = {"ok": False, "why": why}
                    self.sent_back, self.will_see = self.request, False
                elif name in ("think", "build") and self.sent_back is not self.request and not args.get("about_it") and (
                        steps := self._wants_better()) and not AN_IDEA.search(self.request):
                    result = {"ok": False, "why": FIRST_IN_HEAD.format(steps, name)}
                    self.sent_back = self.request
                elif name == "think" and (sets := self._sets_it_further()):
                    result = {"ok": False, "why": ITS_END, "now": sets}
                elif name == "think" and "build" in self.used and alike(self.building, str(args.get("task"))) >= 0.5:
                    result = {"ok": True, "now": BUILDING_IT}
                else:
                    result = (NOT_FINISHED if name in ("settings", "build") and BROKEN_OFF.search(self.request)
                              else await self.brain.think(str(args.get("task") or "")) if name == "think"
                              else self._search(str(args.get("what") or self.request)) if name == "search"
                              else await self._build(**{k: str(v) for k, v in args.items()}) if name == "build"
                              else await asyncio.to_thread(self._do, name, args))
                    if result.get("finished") is False or "and_then" in result:
                        self.at_it[same] = result
                    if name == "see":
                        self.will_see = result.get("now") == SEEN_LATER
            if self.WAITS and (again or result is UNSEEN or
                               result.get("now") in (SEEN_LATER, FOUND_LATER) and self.n_said and not self.tells):
                self.owed.add(call_id)
                result = await self._in_the_end(same, result, again)
        except Exception as e:
            log.exception("tool %s", name)
            result = {"ok": False, "why": f"{type(e).__name__}: {e}"}
        finally:
            self.calls -= 1
        log.info("%s(%s): %s in %.2f s", name, json.dumps(args)[:200], str(result)[:200], time.monotonic() - t0)
        if name != asked and result.get("now") == SAID and has["move"] != TO_MUSIC:
            result = result | {"now": NO_NEED + SAID}
        now, walks = str(result.get("now") or "").removeprefix(NO_NEED), name == "settings" and "doing" in result
        if self.TELLS_TIMES and not (self.n_said or self.times) and now in IF_SILENT and (
                name in ("look", "see", "search") or (name == "act" or walks) and not self.tells):
            result = result | {"now": result["now"].replace(now, IF_SILENT[now])}
        try:
            await self._answer(call_id, asked, result)
        finally:
            self.owed.discard(call_id)

    def _stopped_since(self, t: float) -> bool:
        return max(self.hub.last_stop_t, self.quit_t) > t

    async def _in_the_end(self, same: str, result: dict, again: bool) -> dict:
        """He has said that he looks, or asks again for what he is at. Answered at once he filled the time with "Still looking.
        One moment.", 25 of 85 times, and in 1 of 8 conversations he asked three times a second, up to 150 times, whether it
        was over, and said that he could not sit down (2026-12-25). So he is answered when it is over, or when there is
        something else for him to answer: he hears whoever talks to him meanwhile, and the late answer makes him say nothing
        (10 of 10 times)."""
        began = time.monotonic()
        if again:
            self.again[same] = self.again.get(same, 0) + 1
            if not self.n_said and self.again[same] < 2:
                return result
        while self.at_it.get(same) is result and time.monotonic() < began + PATIENCE_S:
            if self._stopped_since(began):
                return STOPPED
            if self.went == "done" and not self.row[1] and self.calls <= len(self.owed):
                return result | {"finished": True}  # what has gone wrong he is told
            await asyncio.sleep(0.02)
        # told now that it is not finished, he sat down and looked around a second time, 1 of 3 times (2026-12-25)
        return result | {"finished": True} if self.view and not self.row[1] and result is not UNSEEN else result

    def _after_the_count(self, name: str) -> str:
        """"The dance comes after the countdown.", he said, and danced at once, or he wanted to think about it (2026-12-31).
        That it is noted now, when they wish for something after the countdown that he has just noted."""
        noted = memory_tools.then_too(self.request) if THEREAFTER.search(self.request) else ""
        if noted:
            self.clock_t = NEVER
            self.used.add("remember")
        elif name in ("ability", "act"):
            self.to_count = False
        return noted

    def _do(self, name: str, args: dict) -> dict:
        if name in memory_tools.TOOLS:
            if name != "recall":
                self.clock_t = NEVER  # asked right after it when that is, he does not know the new time yet
            self.n_changed += bool(args.get("changes"))
            if args.get("changes") and self.n_changed > CHANGES:
                return {"ok": False, "why": CHANGED_ENOUGH.format(memory_tools.whats_set() or "nothing")}
            told = memory_tools.call(name, args)
            if name == "remember":
                self.counts_later = "count down aloud" in told
                self.to_count = self.to_count or self.counts_later
                if "take the picture" in told:  # and the same with `see`, in one breath
                    self.self_timer = self.request
            return {"ok": True, "result": told}
        if name == "ability":
            if (own := "_".join(str(args.get("name") or "").lower().split())) not in self.taught:
                self.taught = self._can()  # it can be quite new
            if own not in self.taught.keys() | {m["name"] for m in self.body.moves()} | MADE_HERE | HEAD_MOVES.keys():
                return {"ok": False, "why": NOT_TAUGHT.format(", ".join(self.taught) or "nothing yet")}
            name, args = "act", {"move": f"{own} {args.get('given') or ''}".strip() if own in self.taught else own}
        if name == "act":
            if his := OF_HIS.fullmatch(str(args.get("move"))):
                if his[1] == "new":  # his body has never done it
                    return self._do("practise", {})
                args["move"] = his[2] if usual.of(his[2]) == his[0] else his[0]
            if ends := args.get("after") and self.row[1] in (DANCING, LISTENING) and not WHEN_OVER.search(self.request):
                args["after"] = False  # "Now wave." He wanted to do that when the dance was over, 45 s later
            # "Shrug, and then roll a die": between them he was to "say something", and the die came 13 s later (2026-12-29)
            steps = [str(s) for s in (args.get("move"), *(args.get("then") or [])) if s and (
                s != "say something" or TO_SAY.search(self.request))] or [""]
            move, *then = self._to_what([self._walk(spelled(s, POINTS) or s) for s in self._gives(
                steps, bool(args.get("after")))])
            move, *then = self._that_one([move, *then])
            if args.get("after") and move_of(move) in AHEAD and self.row[1] in (*AHEAD, COMING) and not AFTER_THIS.search(
                    self.request):
                args["after"] = False
            if move in ("stand", *AHEAD[:2]) and self._walks_as_ever():
                if usual.of("walk_forward") in LIKE:
                    return self._settings("usual walk_forward", "default", False)
                move = "walk_forward" if move == "stand" else move
            if move in LIKE and not then and self._always_as():
                return self._settings("usual walk_forward", move, False)
            if move == "stop":  # as a move, once: he has none of that name, and what was to come was lost
                if not (then or self._ends_already() or self.goes_somewhere and self._plainly(self.request) == "stand"):
                    return self._do("stop", {})
                move = "stand"
            if self.unasked == "told" and move_of(move) in LEADS:
                return {"ok": False, "why": NOT_ASKED}
            if COME not in (move, *then) and UP_TO_ME.search(self.request) and not TO_HIS_PLACE.search(self.request):
                move, *then = [COME if s == HOME else s for s in (move, *then)]
            if not (steps := self._as_somebody([move, *then], args)):
                return {"ok": False, "why": AS_NOBODY.format(", ".join(LIKE))}
            move, *then = steps
            if move in TURNS and TO_ME.search(self.request) and FACE not in then and (
                    move == BACK or move.partition("_")[2] not in self.request.lower()):
                move, args["count"] = FACE, 0
            elif (goal := next((m for m in QUICKLY if self.row[1] == ALL_OF_HIM[m]), "")) and move not in QUICKLY and (
                    move in TURNS or move.startswith(STEPS)) and quicker(self.request) and not THAT_WAY.search(self.request):
                move, args["count"] = goal, 0  # "Faster!", while he comes to them
            if self.astray and (lost := [s for s in (move, *then) if spelled(s, LEADS)]):
                return {"ok": False, "why": f"you have left that out: {', '.join(lost)}. From where you are now it would lead "
                                            "somewhere else. Do it only when your human asks for it again", "now": SAID}
            if RISKY.search(self.request) and HANDS.keys() & map(move_of, (move, *then)):
                return NOT_IN_HANDS
            over = self._to_cross()
            since = itertools.takewhile(lambda s: s != self.crosses, reversed(self.they_said))
            if self.crosses and not over and any(re.search(p, s) for s in since for p in (NOT_ACROSS, AROUND_IT, NOT_AGAIN)):
                self.crosses = ""
            if {COME, HOME, *WAYS} & {*map(move_of, (move, *then))}:
                if over and not self._is_flat():
                    return {"ok": False, "why": TOO_HIGH.format(self.before_it[1] or "that")}
                if over and "thick" in (what := self.before_it[1]) and what != self.warned:
                    self.warned, self.asks_over = what, self.request
                    return {"ok": False, "why": TOO_THICK.format(what)}
                if move in (COME, HOME, *WAYS) and WAYS.get(move, "forward") == "forward" and (
                        over or self._wants_it_tried(move) and not (
                            move in LIKE and move.partition("_")[2] in self.request.lower())):
                    move, *then = self._on_across(move, then)
                    args.update(how="", count=0)
            if self._seeks_after_a_count() and (move in (COME, FACE, LOOK_AT) or move in TURNS and not ASKS_TO_TURN.search(
                    self.request)):
                move, then, args["count"] = COME, [s for s in then if s != COME], 0  # he had turned half round, and stood there
                args["after"] = args.get("after") or not self._has_counted()
            if move in (FACE, COME, HOME) and self.row[1] == SAYING and move in map(move_of, self.row[2]):
                return begun(SAYING, then=self.row[2], now=SAID_IT if self._has_counted() else SAY_IT)
            if not self.risks_it and (goes := self._on_the_way(move, then, args)):
                return goes
            if not then and not args.get("after") and (then := self._round_it(move, int(args.get("count") or 0))):
                args.pop("how", None)  # "while still walking to them": that it does anyway
            if not (steps := [move, *then] if args.get("how") else self._all_of_them([move, *then], args)):
                return begun(*self.row[1:])
            # he had said "six of them", with one of them twice in it, and five came (2027-01-01)
            in_all = {"in_all": self.all_there[1]} if steps != [move, *then] else {}
            move, *then = steps
            if move in WAYS and not THIS_WAY.search(self.request):
                bare, last, size = about_steps(self.request), self.walked[0], strides("", self.request).get("size", 0)
                if last and move != last and bare != self.request and strides("", bare):  # "Not such big ones."
                    move = last  # to the left they had been, and he walked back and to the right (2026-12-29)
                elif move in ("step_left", "step_right") and (size > 1.5 or size and move != last):
                    move = "walk_forward"  # "Can you take a giant step?" He took it to the left, 1 of 2 times (2026-12-29)
            if move == MARCH and not ON_THE_SPOT.search(self.request) and (
                    strides("", self.request) or re.search(r"\bwalk", self.request, re.I)):
                move, args["count"] = "walk_forward", 0  # "Walk quickly." He went on marching for three requests (2026-12-29)
            if not self._walks_fast() and not quicker(self.request) and "size" in strides("", self.request):
                move, *then = [re.sub("^walk_fast", "walk_forward", s) for s in (move, *then)]  # "three big steps"
            args["count"], then = self._as_many(move, int(args.get("count") or 0), then)
            if self.risks_it and move in WAYS:
                args["count"] = max(args["count"], self._steps_across())
            elif not args["count"] and not ONLY_ONE.search(self.request):
                args["count"] = A_FEW.get(move) or self._some_steps(move)
            args["count"], then, backs = self._back_each_time(move, args["count"], then)
            how, as_ever, always = str(args.get("how") or ""), False, args.get("always")
            if move in TURNS and not args["count"] and 0 < (deg := angle(how)[0]) <= 360:
                args["count"], how = deg, ANGLE.sub("", how).strip(" ,")  # "ninety degrees" was how he turned, not how far
            if always is None and move in WAYS and not then and LASTS.search(self.request):  # that is to be his usual walk
                plain, fast = ("walk_forward", "faster") if move == QUICK["walk_forward"] else (move, "")
                if how := how or fast or "like that" * bool(LIKE_THAT.search(self.request)):
                    return self._settings(f"usual {plain}", how, False)
            if not always:
                (move, *then), how = self._at_their_pace([move, *then], how)
            if move == "clap" and args.get("count") and not how and not args.get("aloud"):  # three claps, not all of it thrice
                how = f"{args['count']} times"
            if IN_STEPS.get(move, move) in WAYS and self.strided[:2] == (self.request, self.row[1]):
                return begun(self.row[1], self.row[2])  # he is just trying that in his head
            (move, *then), how = self._at_their_stride([move, *then], how, int(args.get("count") or 0), bool(always))
            if changes(how).keys() == {"swings"} and self._was_shown(move):  # all of it twice, and not two of its three swings
                how, args["count"] = "", args.get("count") or changes(how)["swings"]
            if move_of(move) == ANOTHER:
                move, args["count"] = ANOTHER, int(move.partition(" ")[2])
            elif how and not AS_EVER.search(how) and not (as_ever := move not in {*usual.WORDS, *usual.gestures()}):
                again = COMPARED.search(f"{how} {self.request}") or "swings" in changes(how)
                (base, made), count = self._lately(move) if again else (move, ""), int(args.get("count") or 0)
                what = changes(how, made or usual.gestures().get(usual.stands_for(move), {}).get("says", ""))
                if made and (new := changes(self.request, made)):  # "Bigger!" was "slower and bigger" to him, slow as it was
                    what = {k: new[k] for k in what if k in new} or what
                elif what and not made and EVEN.search(self.request):
                    what = self._even_more(move, what)
                if not what and not self._is_that_anyway(move, how):
                    return {"ok": False, "why": NO_WAY} | ({"and_all_the_same": ", ".join(then)} if then else {})
                if what:
                    self.others.append(Other(base, how, what, 0 if count == what.get("swings") else count))
                    move, args["count"] = ANOTHER, len(self.others)
            # turned to them he looks at them, and once more takes 3 s
            then = [s for before, s in itertools.pairwise((move, *then)) if s != LOOK_AT or move_of(before) not in (FACE, COME)]
            todo = [s for s in (move, *then) if not self._has_looked(s)]
            left = [s for s in todo if not spelled(s, self.by_itself)]
            if not left and (self.by_itself or not todo):
                # it is under way, or over: told so he still asked for it 4 of 16 times, and bowed twice
                _, doing, to_come = self.row
                if move in map(move_of, to_come) and move != doing:
                    return begun(doing, to_come)
                return begun(move, then=then) | {"finished": not self.row[1]} | self._seen_now()
            if self.view and len(left) < len(todo):
                args["count"], (move, *then) = args.get("count") if left[0] == move else 0, left
            if not (then or args.get("after") or WHEN_OVER.search(self.request)) and self._only_plays(move):
                return self._does(move, [])
            instead = move == COME and self.row[1] == COMING and self.began and not (args.get("after") or then or self.row[2])
            if instead and self.coming == (self.request, self.comes_as):
                self.comes_as = ""
                return begun(COMING)  # two calls for the same words: he was there, and then right in front of them already
            self.hub.wait_unlatched()
            now = [s for s in then if self.beside and (t := s.replace("_", " ")).count(" ") and TO_SAY.search(t) and (
                not SIGHT.search(t))]
            then = [s for s in then if s not in now]
            film, after = bool(args.get("film")), bool(args.get("after"))
            doing, waiting = self.row[1], self.row[2] if self.row[1] == SAYING and self.row[2] is self.comes_after else []
            learns = {n.split("_")[0]: TO_DO.get(n) or n.replace("_", " ") for s in (move, *then)
                      if (n := (spelled(s, self.learns) or "").partition(" ")[0])}
            new, counts = learns.keys() - self.owned_up if time.monotonic() - self.owned_t > OWNS_UP_S else (), bool(
                args.get("aloud")) and (self._may_count() or move == MARCH and how_many(self.request) > 1)
            # his steps come one a second, and what he says to them would be louder than his first numbers
            waits = counts and (bool(new) or move.startswith(STEPS))
            if self.request is not self.showing[0] and not (after and doing):
                self.showing = self.request, []
            queues = after or self.began and not (film or instead)
            got = self._act(move, int(args.get("count") or 0), then, queues, film, counts,
                            (after or waits) and not self.began) | in_all
            if not got["ok"]:
                self.all_there = "", ""  # with a wave in it that he does not have: none of them comes, and he asks once more
            elif backs:
                got["then"] = [s for s in got.get("then", ()) if move_of(s) != "walk_backward"]
                got["between_them"] = WALKS_BACK
            if after and not doing and self.row[1] == SAYING:
                self.comes_after = self.row[2]
            elif waiting and not after and self.row[1] == SAYING and self.row[2][:len(waiting)] == waiting:
                # "Whistle, and then take a bow": he asked for the bow first, and 0.8 s later for the whistle (2026-12-29)
                self.row = (*self.row[:2], self.row[2][len(waiting):] + waiting)
                got["then"] = together(self.row[2])
            if n := got.get("then", []).count(THEIR_WAY):  # else he made up which steps those are (2026-12-29)
                those = [s for s in (f"{move} {args['count']}", *then) if move_of(s) == ANOTHER][-n:]
                names = iter([str(self.others[int(s.partition(" ")[2]) - 1]) for s in those])
                got["then"] = [next(names, s) if s == THEIR_WAY else s for s in got["then"]]
            if got["ok"]:  # on his way he may have to take the same steps once more
                self.has_seen = self.has_seen and not self._wants_more(move)
                self._goes_on_to(move, *then)
                self.side = faces((move, *then), self.side)
                self._has_asked_for(move, *then)
            if got["ok"] and waits and got["now"] == SAY_IT:
                got["now"] = JUST_COUNT
            # Else "I am still learning to walk to you" stood between "Ten" and "Ready or not" (2027-01-01)
            if got["ok"] and new and got["now"] != SAY_IT and not (after and doing == SAYING):
                self.owned_up, self.owned_t = self.owned_up | new, time.monotonic()
                own_up = {SAID_IT: THEN_YOU_DO, LISTENS_FIRST: LISTENS_STILL}.get(got["now"], STILL_LEARNING)
                if waits and got["doing"] == SAYING:
                    own_up = THEN_YOU_COUNT
                elif any(not move_of(s) for s in got.get("then", ())):  # or he says that now, too
                    own_up = own_up.removesuffix(AND_THEN)
                got["now"] = own_up.format(" and ".join(n for kind, n in learns.items() if kind in new))
            if got["ok"] and move in HANDS and self.row[1] == move:
                got["now"] = f"{HANDS[move]} {got['now']}"
            if got["ok"] and as_ever and (move != TO_MUSIC or changes(how)):  # "for ten seconds" was no way of dancing
                got["but"] = got.get("but", AT_HIS_BEST if self.at_his_best else LONGEST if (
                    MOST_STRIDE.get(move) == 1 and "size" in strides(how, self.request)) else (
                    AS_IT_PLAYS if move == TO_MUSIC else ONE_WAY))
            if got["ok"] and ends and self.row[1] not in (DANCING, LISTENING):
                got["but"] = DANCE_ENDS
            if got["ok"] and now and self.n_said < LONG:
                got["now"] = f"{got['now'].removesuffix(SAID).removesuffix(AND_THEN)} {SAY_NOW.format(', '.join(now))}".strip()
            return got
        if name == "stop":
            self.row, self.quit_t = (None, "", []), time.monotonic()
            return {**self.body.call_tool(name, args), "now": ENOUGH}
        if name == "see" and args.get("eye") != "desk" and (
                at := memory_tools.picture_at(self.request, bool(args.get("keep") and not args.get("film")))):
            if self.self_timer is self.request:
                return {"ok": True, "now": TAKES_IT}
            return self._do("remember", {**at, "text": "Take the picture that they have asked for."})
        question, keep = (str(args.pop("question", "")), args.pop("keep", False)) if name == "see" else ("", False)
        self.has_seen = self.has_seen or name == "see"
        if name == "see" and not (keep or args.get("film") or args.get("eye") == "desk"):
            asked, outcome = self.their_hand
            if games.ROUND.search(self.request) or outcome == games.NO_HAND and games.SHOWS.search(self.request):
                if asked is not self.request:
                    self.later(self._sees_their_hand())
                return {"ok": True, "finished": True, "what_came_of_it": outcome} if (
                    asked is self.request and outcome) else begun("looking", now=SEEN_LATER)
            if games.only_named(self.request) and not SIGHT.search(self.request):
                return {"ok": True, "finished": True, "what_came_of_it": games.NOT_YET}
            if self._is_to_spy(asks=question or "see"):
                self._begins_to_spy()
                return begun("looking", now=SEEN_LATER)
        if name == "see" and args.get("eye") == "desk" and SIGHT.search(self.request) and (
                OF_THEIRS.search(self.request) and not FROM_OUTSIDE.search(self.request)):
            args["eye"] = "head"
        if name == "see" and self.side and args.get("eye") == self.side:
            args["eye"] = "head"  # "turn to the left, and tell me what is there": by then that is ahead of him
        if name == "see" and not keep and not args.get("film"):
            eye = args.get("eye") or "head"
            asked = None if MORE.search(self.request) else self.eyes.get(eye)
            # the same look once more, 9 of 223 times (2026-12-25): that takes 3 to 11 s
            if asked is not None and (eye != "head" or not asked or not asks_more(question, asked, self.request)):
                if self._is_to_look(eye):
                    return begun("looking", now=SEEN_LATER)
                if self.view and eye in self.views:
                    return {"ok": True, "finished": True} | self._seen_now(self.views[eye])
            self.eyes[eye] = question or "What is there?"
        if name == "see" and (film := args.pop("film", None)):
            if args.get("eye") == "desk":
                return {"ok": False, "why": "the desk camera films you when you move: that is `act` with `film`"}
            seconds = max(VIDEO_S[0], min(VIDEO_S[1], int(film)))
            if (left := self.films_until - time.monotonic()) > 0:  # asked for the time meanwhile, he began the same film anew
                seconds = max(1, round(left))
            else:
                self.films_until = time.monotonic() + seconds
                self.later(self._film(seconds, question))
            return begun(f"filming the next {seconds} seconds", the_video_will_be=PAGE)
        args = {k: v for k, v in args.items() if v not in (None, "")}
        if name == "see" and args.get("eye") == "desk":
            self.later(self._look(args, question, keep))
            # told that the camera opens he said "Opening.", 5 of 5 times
            return begun("looking", now=SEEN_LATER, the_picture=keep and NOT_YET)
        if name == "see" and self.row[1] in HANDS and not self.felt and self._at_hands(args, question):
            job, doing, row = self.row  # he took it and looked in one breath, and saw his empty hands
            self.row = job, doing, [look := self._sight(args, question, keep), *row]
            return begun(doing, then=[look], now=SEEN_LATER, the_picture=keep and NOT_YET)
        if name == "see" and (self.turning and self.row[1] not in (DANCING, LISTENING) or self.began and (
                args.get("eye", "head") != "head" or any(s.startswith(ELSEWHERE) for s in (self.row[1], *self.row[2])))):
            return self._sees_then(args, question, keep)
        if name == "see":  # for a wish of his row, maybe: what comes after it is still to come, also when his head is to move
            rest = self.row[2] if self.row[1] == SAYING and args.get("eye", "head") != "head" else []
            return self._sees(args, question, keep, rest)
        if name == "sleep":
            return {"ok": True, "now": GOODNIGHT} if self.hub.fall_asleep() else {
                "ok": False, "why": "you would not hear your name: only the voice from ElevenLabs can listen for it"}
        if name == "volume":
            to = str(args.get("to") or "")
            now, was = itemgetter("percent", "was")(self.hub.volume(to, args.get("percent")))
            if now == was and to != "normal":
                return {"ok": False, "why": f"you talk at {now} percent already" + (
                    ", louder you cannot" if now == LOUDEST else ", softer nobody would hear you" if now == SOFTEST else "")}
            ever = ", as loud as usual" if now == NORMAL else ""
            return {"ok": True, "you_talk_at": f"{now} percent{ever}", "now": "A word, so that they hear it."} | (
                {"music": "gets no louder than usual, so that you still hear \"stop\""} if now > NORMAL else {})
        if name == "settings":
            return self._settings(str(args.get("about") or ""), args.get("to"), *map(bool, map(args.get, ("undo", "default"))))
        if name == "keep_stance":
            try:
                if args.get("undo"):
                    return {"ok": True, **self.body.forget_stance(), "you_stand": "the way you stood before"}
                got, self.kept = self.body.keep_stance(), True
                return {"ok": True, **got, "you_stand": "like this from now on, after every move",
                        "now": "If they want no answer, end your turn without a word. Else one word. When they say it again, "
                               "save it again: their hands may have moved you by then."}
            except BodyError as e:
                return {"ok": False, "why": str(e)}
        if name == "daydream" and (dream := self.body.tools().get(name)):
            about, kinds = str(args.get("about")), dream.properties["about"]["enum"]
            kind, means = dream_of(about, kinds), dream_of(self.request, WAY_TO)
            gets_up = kind in WAY_TO and not means and UP_AGAIN.search(self.request)
            if kind and not gets_up:
                if kind == "walk_fast" and means != kind:
                    kind = "walk"  # how he always walks shall be quicker, not only his fast walk
                return self._dreams("slow_turn" if kind == "turn" and not turns_quickly() else kind)
            if about in {m["name"] for m in self.body.moves()}:
                return {"ok": False, "why": "you have that move already, so there is nothing to dream about: it is for `act`"}
            if gets_up or not any(k in about.lower() for k in kinds):
                self.used.discard(name)  # "I could build a quicker way, if you want it", and that was all, 2 of 3 times
                return {"ok": False, "why": NO_DREAM}
        if name == "look" and (way := args.get("to")) in ("left", "right") and not OF_HIS_HEAD.search(self.request) and (
                goes := self._on_the_way(f"turn_{way}", [], {"count": args.get("degrees")})):
            return goes  # "A bit to the left.", while he walks
        deg = int(args.get("degrees") or args.get("further") or 0) if name == "look" else 0
        if name == "look" and (way := str(args.get("to") or deg and self.looked or "")) in HEAD:
            # he glanced to the left, was told what is there, and turned his head to look once more: 6 s (2026-12-25)
            if self.view and not (deg or MORE.search(self.request)) and (
                    (seen := self._seen_there(way)) or way == "human" and self.by_itself & {FACE, COME}):
                return {"ok": True, "finished": True} | self._seen_now(seen)
            self.hub.wait_unlatched()
            self.has_seen = self.has_seen and not self._wants_more(f"look_{way}")
            self._goes_on_to(f"look_{way}")
            self.side = faces([f"look_{way}"])
            if self.began and self.row[1] in HEAD_ALONE:
                return self._act(f"look_{way}", deg, [], after=True)
            return self._look_to(way, deg, [], more=not args.get("degrees") and bool(args.get("further")) or None)
        if name == "practise" and self.unasked:  # he had walked off, 1 of 7 times (2026-12-29)
            return {"ok": False, "why": ASK_FIRST}
        got = self.body.call_tool(name, args)
        if name == "feel":
            got["internet"] = f"over {network()}. It works, or you would have no voice"
            got["your_head"] = self._head_is()
        if name == "practise" and got["ok"]:
            if got["will_try"]:  # the last one may take longer
                self.practises_until = time.monotonic() + 60 * min(30, got["for_minutes_at_most"]) + 60
                got["will_try"] = [ON_CARPET.format(m.replace("_", " ")) if m in WAY_TO else m for m in got["will_try"]]
            elif not args.get("keep_on"):
                return {"ok": False, "why": "there is nothing that your body has not done already: `daydream` first"}
            return got | begun("practising")
        return got

    def _dreams(self, about: str) -> dict:
        """He tries it out in his head, one kind of thing at a time, and goes on talking."""
        before, t = self.hub.dream, time.monotonic()
        self.hub.dream = mine = Dream(about, t + (STEPS_S if about in WAY_TO else DREAM_S), begins=True, tries=bool(
            TRY_IT.search(self.request)), idea=bool(AN_IDEA.search(self.request)))
        got = self.body.call_tool("daydream", {"about": about})
        if not got["ok"]:
            self.hub.dream = before
            return got
        doing, had = "trying it out in your head", None
        if about in WAY_TO:
            got["it_takes"] = got.pop("for_about_s", "") and TAKES_LONG
            if mine.idea:
                got["now"] = THEIR_IDEA
            had = next((ev.data for ev in bus.recent("dreamed", n=9, max_age_s=time.monotonic() - t + 0.1)
                        if ev.data.get("effect") == about), None)
        if had:
            mine.best = float(had["value"])
            got["you_have_found_already"], doing = had["text"], "looking for an even better one"
            got.setdefault("now", THEN_TRY[mine.tries])
            self.unasked = "" if mine.tries else "begun"
        mine.begins = False
        dropped = before.about if before.about != about and t < before.until else ""
        return begun(doing, instead_of=dropped) | got

    def _settings(self, about: str, to: object, undo: bool, default: bool = False) -> dict:
        """How he is set, or another value for it at once. What shows the difference he does in the same breath. default: he
        is to be made like that from now on. For his usual wave that is no different from "always like that"."""
        about = re.sub(r"\s*\(.*", "", about)  # "neck sideways (degrees)"
        if not (about or undo or to in (None, "")):  # "Walk like you used to", and he left out which one, 4 times in a row
            steps = dream_of(self.request, WAY_TO)
            about = next((f"usual {w}" for w in usual.walks() if steps and dream_of(w, WAY_TO) == steps and usual.of(w) != w),
                         self.last_set)
        lasts = default and LASTS.search(self.request) and not settings.AS_MADE.match(str(to)) and (
            WISH.search(self.request) or not A_QUESTION.search(self.request))
        if default := bool(lasts or AS_DEFAULT.search(self.request) and (default or to not in (None, ""))):
            about = about or self.last_set
            if to in (None, "") or settings.AS_MADE.match(str(to)):  # his "default" for it is the one that he has had so far
                to = self._as_it_is(about)
        if to in (None, "") and not undo and LEFT.search(about or self.request):
            looks = threading.Thread(target=accounts.look, daemon=True)
            looks.start()
            looks.join(LEFT_S)
            return {"ok": True, "is_left": accounts.says(), "now": IS_SET}
        if not undo and (who := self._always_as()) and stems(f"{about} {to}") & {"walk", *stems(who)}:
            about, to = "usual walk_forward", who
        its = about.lower().partition("usual ")[2].replace(" ", "_")
        if its in (COME, HOME, "walk", "steps") or its == QUICK["walk_forward"] and not FAST_WALK.search(self.request) and (
                usual.of(its) == its or not settings.AS_MADE.match(str(to))):
            about = "usual walk_forward"  # there he walks as always. Told that he has no such setting he wanted to build one
        elif its and its not in WAYS and "size" in strides("", self.request) and not stems(its) & stems(self.request):
            about, to = "usual walk_forward", "default"  # for "always take small steps" he made his usual dance smaller
        with self.undoing:  # two such calls come in one breath
            done = self.took_back[1] if self.took_back[0] is self.request else None
            back = self._to_take_back(about, done) if undo else []
            if undo and not back and done is not None:
                return {"ok": True, "now": TAKEN_BACK}  # "Undo that." The second time would be something else of theirs
            self.took_back = (self.request, {*back, *(done or ())}) if undo else self.took_back
        seen, too = False, {}  # seen: what they want from now on he has just done
        try:
            if undo:
                got = settings.undo(*back[:1])
                for name in back[1:]:
                    one = settings.undo(name)
                    if name == got["name"]:
                        got["is"] = one["is"]
                    else:
                        too[name] = settings.spoken(one["is"], one.get("unit", ""))
                if any(name.partition("usual ")[2] in WAYS for name in too):
                    self.strides, self.pace = {}, Pace()
            else:
                found = settings.find(about) or about and settings.find(self.request)
                rows = [{"name": s["name"], "is": settings.spoken(s["value"], s.get("unit", "")), "what": s["says"]}
                        | ({"can_be": s["options"]} if s.get("options") else {}) for s in found]
                sets = self._sets_it_further()
                if to in (None, "") or sets and settings.AS_MADE.match(str(to)):  # and he set it back to how it was made
                    if s := next((s for s in found if s["name"] in NECKS.values()), None):
                        self.at_end = (s["name"], min(round(s["value"]) + STEP_DEG, MOST_DEG), self.request)
                    asks = about if HOW_HE_WORKS.search(about) else self.request
                    works = re.sub(r"^\[.*?\] ", "", myself.how(asks, 1)) if HOW_HE_WORKS.search(asks) else ""
                    return {"ok": True, **({"how_you_work": works} if works else {}),
                            "settings": rows or "nothing has been changed, you are as you were made",
                            "now": sets or (IN_HIS_WORDS if works else STAYS if KEEP_IT.search(self.request) else
                                            IS_SET if A_QUESTION.search(self.request) else SET_OR_BUILD)}
                if word := about.lower().partition("usual ")[2]:
                    to = self._that_one([str(to)])[0]
                if not (name := next((s["name"] for s in found if s["name"].lower() == about.lower()), word and about)):
                    return {"ok": False, "why": "none of your settings has exactly this name", "settings": rows, "now": WHICH}
                known = {*usual.WORDS, *usual.gestures(), *usual.walks()}
                its = word.replace(" ", "_")
                if its in WAYS:
                    to, how = self._usual_walk(its, str(to), known)
                    for_good, (words, _, other, what) = bool(LASTS.search(self.request)), self.strided
                    if how and for_good and words is self.request and other != its:  # small steps, and he set it for both of
                        to, how, seen = self.body.vary(its, **what)["move"], "", True  # his walks. He shows one of them
                    self.shown = self.request if how and for_good else self.shown
                    if how:  # "a bit slower, please" is not for good
                        return self._do("act", {"move": its, "how": how, "always": for_good})
                    seen = seen or to in self.strides.values()
                if str(to).startswith("new_") and OF_HIS.fullmatch(str(to)):  # his carpet decides that
                    return self._do("practise", {})
                if word and not settings.AS_MADE.match(str(to)) and not spelled(str(to), known):
                    to = f"my_{its}" if f"my_{its}" in known else to  # "your own way"
                if word and not settings.AS_MADE.match(str(to)) and not spelled(str(to), known):
                    base, made = self._lately(its)
                    what = changes(str(to), made)  # "a bit slower", "like that"
                    to = self.body.vary(base, **what)["move"] if what else to if base == its else base
                to = next((self._as_quick(s, to) for s in found if s["name"] == name), to)
                got = settings.change(name, to, why=self.request, by="voice", default=default and not word)
        except (ValueError, BodyError) as e:
            its = about.lower().partition("usual ")[2].replace(" ", "_")
            steps = its in usual.walks() and dream_of(its, WAY_TO)
            return {"ok": False, "why": str(e)} | (
                {} if undo else {"now": f"To be better at it, {IN_HIS_HEAD}".format(steps) if steps else NOT_LIKE_THAT})
        if ask := got.get("ask"):
            return {"ok": False, "why": ask, "now": ASK_THEM.format(name, to)}
        self.set_t, self.last_set = time.monotonic(), got["name"]
        walk, walked = got["name"].partition("usual ")[2], False
        if walk in WAYS:  # and other steps, or a quick walk, are over with that
            walked, self.strides, self.pace = bool(self.strides or self._walks_fast()), {}, Pace()
            if what := strides("", self.request):
                self.strided = self.request, got["name"], walk, what  # else he shows it with steps that are smaller still
            seen, self.shown = seen or self.shown is self.request, self.request  # of two in one breath he shows only one
        now, was = (settings.spoken(got[k], got.get("unit", "")) for k in ("is", "was"))
        shows, show = {}, "" if seen else str(got.get("show") or "") if now != was else walk * walked
        if show in HEAD_MOVES and (why := self._neck_is_locked(HEAD_MOVES[show])):
            shows = {"not": f"your neck does not turn there just now: {why}"}  # all of him would, and that shows no limit
        elif show in HEAD_MOVES:  # to its new end, on the side where they want to see it. And if it is there, back
            side = [self.looked, *WAY.findall(self.request.lower())][-1]
            shows = self._do("act", {"move": mirrored(show) if side == "right" else show, "count": MOST_DEG})
            shows = shows if shows["ok"] else self._do("act", {"move": "look_ahead"})
        elif show:
            shows = self._do("act", {"move": show, "always": False})  # "walk like that from now on": that is set by now
            self.by_itself.add(show)  # "Walk like before." He walked, and then he asked for it himself, 1 of 4 times
        made_so = {"about_your_default": got["default"]} if got.get("default") else {}
        return {"ok": True, got["name"]: now, "it_was": was, **({"also_taken_back": too} if too else {}), **made_so,
                "now": MADE_SO if made_so else STAYS if KEEP_IT.search(
                    self.request) else NOW_SET if now != was or walked or too else AS_BEFORE} | (
            {"you_show_it": ", ".join(filter(None, map(shows.get, ("doing", "how_far"))))} if shows.get("doing") else
            {"you_cannot_show_it": shows["not"]} if "not" in shows else {}) | (
            {"but_only_after_a_new_start_of": got["after"]} if got.get("after") else {})

    def _to_take_back(self, about: str, done: set[str] | None) -> list[str]:
        """Which of his changes "undo that" is about, the newest first: all that he has set in one breath, be it three limits.
        "Undo what you have changed today" had taken back the last one, and he never said that the other had stayed
        (2027-01-01). done: what he has taken back already for these words of theirs. Nothing when there is no more of it."""
        log = [e for e in settings.lately(settings.KEEP) if not e.get("undone") and e["name"] not in (done or ())]
        its, asks = [e for e in log if e["name"].lower() == about.lower()], self.request
        if not log or done is not None and not its:
            return []
        first, today = (its or log)[0], time.mktime((*time.localtime()[:3], 0, 0, 0, 0, 0, -1))
        named = stems(first["name"]) & stems(asks) if its else set()  # "all that you have changed about your neck"
        log = [e for e in log if named <= stems(e["name"])]
        if ALL_HE_SET.search(asks):
            back = [e for e in log if e["t"] >= today]
        elif m := SO_MANY.search(asks):
            back = log[:int(when.digits(m[1] or m[2] or "two"))]
        else:
            back = [e for e in log if not named and e.get("why") and e["why"] == first.get("why") and (
                abs(e["t"] - first["t"]) < ONE_BREATH_S)]
        return [e["name"] for e in back or [first]]

    def _walks_fast(self) -> bool:
        return self.pace.quick and not self.pace.turns and time.monotonic() - self.pace.t < LATELY_S

    def _always_as(self) -> str:
        """"From now on walk like a penguin." For his usual penguin he set the penguin, or he looked for a "walking place", said
        "From now on, penguin it is.", and walked as before, 2 of 2 times (2027-01-02). Which of his walks that is."""
        asks = self.request
        return "" if not (LASTS.search(asks) and WALKING.search(asks)) or ON_A_SIGN.search(asks) else self._walks_like()

    def _walks_like(self) -> str:
        """Which of the walks like somebody else they have named."""
        return as_who(self.request, {m["name"]: m["description"] for m in self.body.moves() if m["name"] in LIKE}, heard=True)

    def _walks_as_ever(self) -> bool:
        """"Walk normally." For that he stood still, 1 of 2 times (2027-01-02)."""
        asks = self.request
        return bool(WALKING.search(asks) and NORMALLY.search(asks)) and not (STOP_ANY.search(asks) or STANDING.search(asks))

    def _usual_walk(self, its: str, to: str, known: set[str]) -> tuple[str, str]:
        """Which walk is to be his usual one, when it is one that he has. Else how they want it, in words. "Always take small
        steps": he wrote "default" for it, or a walk with longer ones, 4 of 4 times (2026-12-29), so their words come first."""
        walk, theirs = self.strides.get(its, its), not AS_ALWAYS.search(self.request) and strides("", self.request)
        if not theirs and (to == "like that" or LIKE_THAT.search(self.request) and (to == its or to not in known)):
            if walk == its == "walk_forward" and self._walks_fast():
                return "", "faster"
            return (walk if walk != its else usual.of(its)), ""
        if to == QUICK.get(its):  # that is another walk, and cannot take its place
            to = "faster"
        steps = STRETCHED.fullmatch(to)
        how = "" if steps or theirs and settings.AS_MADE.match(to) else to
        by = next(iter((theirs or strides(how, self.request)).values()), quicker(how))

        def fits(name: str) -> bool:
            return bool(m := STRETCHED.fullmatch(name)) and (by > 1) == (stretch(name) > 1) and m[1] == its

        if not theirs and (settings.AS_MADE.match(to) or not steps and spelled(to, known)) or steps and to in known and (
                not theirs or fits(to)):
            return to, ""
        if not by:
            return to, ""  # "your own way"
        if fits(walk) and not EVEN.search(self.request):
            return walk, ""  # such steps he has just taken
        return "", how or ("bigger" if by > 1 else "smaller") + " steps"

    def _as_it_is(self, about: str) -> object:
        """"Make eighty your default": the number that they have said. "Make that your default": what it is now."""
        if len(said := re.findall(r"\d+(?:\.\d+)?", when.digits(self.request))) == 1:
            return said[0]
        if about.lower().startswith("usual "):
            return "like that"
        return next((s["value"] for s in settings.find(about) if s["name"].lower() == about.lower()), None)

    def _as_quick(self, setting: dict, to: object) -> object:
        """"Quicker" is less of a setting that counts the time, and how much less follows from their words, too. What he makes
        of it counts when they name a number and it goes the right way."""
        times = LESS_IS_QUICKER.search(setting["says"]) and not BACK_AGAIN.search(self.request) and quicker(self.request)
        if not times:
            return to
        with suppress(ValueError):
            if re.search(r"\d", when.digits(self.request)) and (float(str(to)) < setting["value"]) == (times > 1):
                return to
        return round(setting["value"] / times)

    def _sets_it_further(self) -> str:
        """They want his head to go further than his neck is set to: what he is to do about it. Else nothing."""
        name, to, said = self.at_end
        return GO_FURTHER.format(name, to) if name and said in list(self.they_said)[-1 - further(self.request):-1] else ""

    def _has_that(self, name: str, args: dict) -> str:
        """What he has taught himself for it, when he is about to build it, or to look all around for something."""
        what, its = str(args.get("what")), HAS_THAT.format("{}", name)
        if name == "see" and args.get("eye") == "around" and not args.get("keep") and "around" not in self.request.lower():
            if "find_thing" in self.taught and A_THING.search(self.request):
                return its.format("find_thing")
        elif name != "build" or args.get("about_it"):
            return ""
        elif "sound" in self.taught and IS_HEARD.search(what) and not any(
                p.search(self.request) for p in (ON_A_SIGN, LASTS, TO_BUILD)):
            shows = next((m["name"] for m in self.body.moves() if "_" in m["name"] and m["name"] in what), "")
            return HAS_BOTH.format(shows, name) if shows and shows != self.row[1] else its.format("sound")
        asks = re.split(r"(?<=[.!?])\s+", self.request)
        return next((its.format(own) for own, a in self.taught.items() if name == "build" and "_" in own and own in what
                     or any(alike(words, ask) >= 0.6 for words in re.findall(r'"([^"]+)"', a["says"]) for ask in asks)), "")

    async def _build(self, what: str = "", about_it: str = "", **_more: str) -> dict:
        """What he cannot do yet he builds in his workshop (docs/SELF.md), and goes on talking."""
        if self.set_t > self.built_t:  # it is about what he has set, and not about anything that he has built
            if about_it == "undo":
                return await asyncio.to_thread(self._settings, "", None, True)
            if about_it in ("", "more", "keep") and (AS_DEFAULT.search(self.request) or KEEP_IT.search(self.request) and len(
                    self.request.split()) <= 12):
                return await asyncio.to_thread(self._settings, self.last_set, None, False, True)
        if not (what or about_it) and TO_BUILD.search(self.request) and not ASKS_HOW_FAR.search(self.request):
            what = self.request
        try:
            if about_it == "how_far" or not (what or about_it):
                return {"ok": True, "you_work_on": await asyncio.to_thread(workshop.status),
                        **({"you_have_taught_yourself": ", ".join(self.taught)} if self.taught else {}),
                        "they_see_it": ALL_HE_BUILT}
            if about_it == "branches":
                return {"ok": True, "there_are": await asyncio.to_thread(workshop.branches), "now": WHICH_THERE_ARE}
            if about_it == "keep":  # what he has asked them about last, however he calls it
                says = await asyncio.to_thread(workshop.keep)
            elif about_it in ("undo", "redo"):
                says = await asyncio.to_thread(getattr(workshop, about_it), what)
            elif about_it == "branch":
                says = (await asyncio.to_thread(workshop.branch, what or "main"))["says"]
            else:
                says = await asyncio.to_thread(self._more if about_it else self._starts, what)
        except ValueError as e:
            return {"ok": False, "why": str(e).replace("name=", "what=")}
        self.built_t = time.monotonic()
        return {"ok": True, "says": says, "now": {"keep": SAID, "undo": SAID, "redo": SAID, "branch": CHANGES_OVER}.get(
            about_it, BUILDS)}

    def _starts(self, what: str) -> str:
        self.building = what
        return workshop.start(what, self._said_lately())["says"]

    def _more(self, what: str) -> str:
        """ "It should be softer" is about what he is building or has built last, or about the one that they name. If there is
        nothing of that kind it is a new wish: "Play the sound of rain" was "more" to him, and he gave up, 1 of 3 times
        (2026-12-29)."""
        words = set(re.findall(r"[a-z0-9]+", self.request.lower()))
        for name in [n for n in self.taught if set(n.split("_")) <= words] or [""]:
            with suppress(ValueError):
                return workshop.more(what or self.request, name)
        return self._starts(what or self.request)

    def _said_lately(self) -> str:
        """So that nothing they want gets lost on the way into his workshop."""
        lines = self.brain.convo.tail(TALK_LINES)
        return "\n".join(f"{'You' if line['role'] == 'assistant' else 'They'}: {line['text']}" for line in lines)

    def built(self, ev: bus.Event) -> None:
        """What he has been building is there, or it did not work, or he has to ask them first. He shows it at once."""
        self.built_t, says, ok = time.monotonic(), str(ev.data.get("says") or ""), bool(ev.data.get("ok"))
        show = (ok and not ev.data.get("asks") and ev.data.get("show")) or {}

        async def news(text: str) -> None:
            try:
                await self.news(text)
            except BaseException:
                if self.over.is_set():  # this conversation has ended before he could tell it
                    self.hub.about_himself(ev, self)
                raise

        async def tells() -> None:
            self.taught = await asyncio.to_thread(self._can)
            if ok and ev.data.get("undone"):
                return await self.tell(f"<senses>{says}</senses>", answer=False)
            if not ok:
                return await news((HAS_TO_WAIT if ev.data.get("waits") else NOT_BUILT).format(
                    f"{says} {ev.data.get('why') or ''}".strip()))
            if ev.data.get("asks"):
                return await news(ASKS_FIRST.format(says))
            step = str(show.get("move") or show.get("ability") or "")
            if step in self.taught:
                self.given[step] = [show.get("given") or ""]
            self.by_itself |= {step} - {""}  # told of his new purr he purred at once, and then he showed it
            _, doing, then = self.row
            if step:  # after what he is doing now, and after his words
                self.row = (*self.row[:2], [*then, step]) if doing else (None, SAYING, [step])
            called = IS_CALLED.format("ability", f'the name "{step}"') if step in self.taught else IS_CALLED.format("act", step)
            await news(IS_BUILT.format(says) + ((SHOWS_LATER if doing else SHOWS_IT) + called) * bool(step))
            if step and not doing:
                await self._when_said(0)
        self.later(tells())

    # ---- what he has taught himself -----------------------------------------------------------------------------

    def _can(self) -> dict[str, dict]:
        """All of it by name (docs/SELF.md). What is called like one of his moves is that move."""
        can = {a["name"]: a for a in abilities.known()}
        with suppress(BodyError, OSError):
            can = {name: a for name, a in can.items() if name not in {m["name"] for m in self.body.moves()}} if can else can
        return can

    def _gives(self, steps: list[str], after: bool) -> list[str]:
        """Of "sound of a lion" only the name stays in the row, and what it takes waits here until it is its turn."""
        waits = self.row[2] if after else []
        given = {name: self.given.get(name, [])[-n:] if (n := waits.count(name)) else [] for name in self.taught}
        for i, step in enumerate(steps):
            name, how = own_step(step, self.taught)
            steps[i] = name or step
            if name and name not in self.by_itself:  # else it is about to begin, with what belongs to it
                given[name].append(values(how, self.taught[name]))
                self.given[name] = given[name]
        return steps

    def _from_the_top(self, words: str) -> None:
        """"No, wrong. Let me start over.": his program begins the lesson anew by the first of these words, or he would do
        after them what was wrong. His voice stopped it for good, 2 of 3 times, and nobody noticed any more where his arms
        went."""
        name = "learn_move"
        if not self._is_in(name) or STOP_ANY.search(words) or not lesson.starts_over(words) or (
                not self.hub.engine.seems_for_him(words)):
            return
        now = time.monotonic()
        if now - self.at_work[name] > lesson.ANEW_S:  # else he has begun by the first of these words already
            log.info("the lesson begins anew: %r", words)
            self.given[name], self.at_work[name] = [self.led_by.get(name) or ""], now
            self.later(self._learns_anew(name))
        self.first_word_t = now + FIRST_WORD_S  # "My arms are loose." comes from his program

    async def _learns_anew(self, name: str) -> None:
        if not (got := await asyncio.to_thread(self._does, name, [], True))["ok"]:
            await self.news(f"{name.replace('_', ' ')} did not work: {got['why']}")

    def _about_a_lesson(self, words: str) -> None:
        """All that they have said. Is it another move that they want to show him? And when they say while they show it what it
        is called, his program notes that, whatever his voice makes of it."""
        self.another = self.another or bool(lesson.ANOTHER.search(words))
        if self._is_in("learn_move") and "name_move" in self.taught and not lesson.starts_over(words) and (
                name := lesson.its_name(words)):
            self.later(self._keeps_their_name(name, words))

    async def _keeps_their_name(self, name: str, words: str) -> None:
        """Unless his voice has done it, and not before the second pair of ears has read it."""
        await asyncio.sleep(lesson.READ_S)
        name = lesson.as_read(name, words, self.also_read)
        if stems((self.led_by.get("learn_move") or {}).get("name") or "") != stems(name) and (
                self._is_in("learn_move") or time.monotonic() - self.nameless_t < NAMES_S):
            self.led_by["learn_move"], self.given["name_move"] = {"name": name}, [{"name": name}]
            await asyncio.to_thread(self._does, "name_move", [], True)

    def _in_a_lesson(self, name: str, given: dict | str) -> tuple[str, dict | str]:
        """Which of the two it is to be, and with what. In the middle of a lesson there is no second one. "This one is the
        helicopter" was one more lesson, 1 of 3 times, or it went to the move of the lesson before (2027-01-01)."""
        its, asks = {**given} if isinstance(given, dict) else {"name": given} if given else {}, self.request
        anew, within = lesson.starts_over(asks), self._is_in("learn_move")
        nameless = time.monotonic() - self.nameless_t < NAMES_S
        if its.get("name"):
            its["name"] = lesson.as_read(str(its["name"]), asks, self.also_read)
            # "Up like this, and down." He called it "arms up and down", 1 of 2 times (2027-01-02)
            if within and not NAME_IT.search(asks) and not (
                    lesson.says_more(its["name"]) and stems(its["name"]) <= stems(f"{asks} {self.also_read}")):
                return "", {}
        if "again" in its and (self.another or not (anew or lesson.CORRECTS.search(asks))):
            its.pop("again")  # a good one is not to make room for the next one
        if name == "name_move":
            if (within or nameless) and not stems(str(its.get("move") or "")) <= stems(asks):
                its.pop("move")
        elif within and (not anew or time.monotonic() - self.at_work[name] < lesson.ANEW_S):
            name = "name_move" if its.get("name") else ""  # they have said meanwhile what it is called
        elif within:
            its = its or self.led_by.get(name) or {}
        elif nameless and its.get("name") and not (anew or TEACHES.search(asks) or LEARNS.search(asks)):
            name = "name_move"
        elif anew and time.monotonic() - self.lesson_t < NAMES_S and not (its.get("name") or self.another):
            its = {"again": True}  # the one that was wrong is not to stay as well
        return name, its

    def _only_plays(self, name: str) -> bool:
        """It is only to be heard, and his body shows something meanwhile that goes with it: a walk like a zombie, a dance, a
        squat. "Turn round and honk": that comes after the turn."""
        doing = self.row[1]
        return bool(doing and PLAYS_ALOUD.search(str(self.taught.get(name, {}).get("says")))) and (
            doing in LIKE or doing not in {SAYING, CAMERA, *WAYS, *ALL_OF_HIM.values(), *HEAD.values(), *self.at_work})

    def _does(self, name: str, then: list[str], anew: bool = False) -> dict:
        """What comes of it at once is the answer to his call. Of the rest the event `did` tells (`did`). A walk goes on.
        anew: his program begins a lesson once more, or notes a name, by itself."""
        given = given.pop(0) if (given := self.given.get(name)) else ""
        # "Quiet now, please": he played one second of the sea over the sea, which went on, 3 of 12 times (2026-12-29)
        if isinstance(given, dict) and re.fullmatch(r"[12](?:\.0)?", str(given.get("seconds"))) and self._plays() and not (
                stems(str(given.get("of"))) & stems(self.request)):
            return self._do("stop", {})
        if isinstance(given, dict) and NOT_SO_LONG.fullmatch(str(given.get("seconds"))) and not (
                HOW_LONG.search(self.request)) and self._walks_like() and (
                PLAYS_ALOUD.search(str(self.taught.get(name, {}).get("says")))):
            given = given | {"seconds": ALONG_A_WALK_S}
        if name in ("learn_move", "name_move") and not anew:
            name, given = self._in_a_lesson(name, given)
            if not name:
                return begun("learn move", now=STILL_IN_IT)
            if name == "name_move" and self._is_in("learn_move"):
                self.led_by["learn_move"] = {"name": given.get("name") or ""}  # should they begin anew
        beside, began = self.row[1] and not then, time.monotonic()
        himself = bool(HE_SAYS.search(str((self.taught.get(name) or {}).get("says"))))
        self.at_work[name], self.led_by[name], self.first_word_t = began, given, began + FIRST_WORD_S if himself else NEVER
        if name in ("learn_move", "name_move"):
            self.nameless_t = NEVER
        job = None if beside else self._whole(name, then)  # before it begins, or it could be over before that
        try:
            got = abilities.do(name, given, wait_s=ABILITY_S)
        except abilities.AbilityError as e:
            got = {"ok": False, "why": str(e)}
        if got["ok"] and got.get("still"):
            return begun(name.replace("_", " "), then, HE_TELLS_THEM if himself else SAID)
        self.first_word_t = NEVER
        self.at_work.pop(name, None)
        if job and self.row[0] == job:
            then = self.row[2]
            goes_on = then and got["ok"] and not self._stopped_since(began)
            self.row = (None, then[0], then[1:]) if goes_on else (None, "", [])
            if goes_on:
                self.later(self._next())
        if not got["ok"]:
            return {"ok": False, "why": why_not(got)}
        says = json.loads(when.metres(json.dumps(got.get("says"))))
        return {"ok": True, "you_did": name.replace("_", " "), **({"then": together(then)} if then else {}),
                **({"came_of_it": says, "now": SAYS_IT} if says else {"now": SAID})}

    def in_the_background(self, name: str) -> None:
        """It will play for a while. "Make it rain, and then lie down": he does not wait ten minutes for the end of the rain."""
        _, doing, then = self.row
        if doing == name:
            self.row = (None, then[0], then[1:]) if then else (None, "", [])
            if then:
                self.later(self._next())

    def did(self, ev: bus.Event) -> None:
        """Something that he has taught himself took a while, and it is over."""
        name, ok, (job, doing, _) = str(ev.data.get("ability")), bool(ev.data.get("ok")), self.row
        mine, says = (began := self.at_work.get(name)) is not None, when.metres(str(ev.data.get("says") or ""))
        if mine and ev.mono - float(ev.data.get("s") or 0) < began - ABILITY_S / 2:  # he has begun it once more since then
            if ev.mono - began < 1:
                return  # and that one has taken its place: "Faster!" to his metronome
            job = None
        else:
            self.at_work.pop(name, None)
            self.first_word_t, self.ended_t = NEVER, time.monotonic()
            if name == "learn_move":
                self.lesson_t, self.another = self.ended_t, self.another and not ok
        if mine and (self._stopped_since(began) or OVERTAKEN in f"{ev.data.get('why')} {says}"):
            ok, mine, result = True, False, "cancelled"  # nothing more comes after it, and he is quiet
        else:
            result = "done" if ok else "failed"
        wrong, left = self.moved(job, "", result) if job and doing == name else ("", [])
        if mine and not ok:
            self.went_wrong(f"{name.replace('_', ' ')} did not work: {why_not(ev.data)}", wrong or name, left)
        elif ok and says:
            only_begun = isinstance(got := ev.data["says"], dict) and got.get("goes_on")
            but = only_begun and self.n_said and got.get("but")  # all the rest he has told them himself
            text = GOES_BUT.format(name, but) if but else (GOES_ALONG if only_begun else CAME_OF_IT).format(name, says)
            told = mine and not (says.startswith(HAS_ENDED) or self.n_said and (
                says.startswith(WAS_HEARD) or only_begun and not but))  # "The moaning has stopped.", in the next answer
            asks = str(got.get("but") or "") if name == "learn_move" and isinstance(got, dict) else ""
            if asks:
                self.nameless_t = time.monotonic()
            self.later(self._asks_its_name(text, asks) if asks and told else self.news(text) if told else
                       self.tell(f"<senses>{text}</senses>", answer=False))
        elif not (ok or mine or "s" in ev.data):  # it is no call that has failed: he can't watch for it any longer
            self.later(self.news(GAVE_UP.format(name, ev.data.get("why"))))

    async def _asks_its_name(self, news: str, asks: str) -> None:
        """"What do you call that?" comes from his program. His voice did not ask at all, 1 of 15 times, or said "My turn." once
        more, 3 of 12 times (2027-01-01)."""
        words = self.request
        await self.tell(f"<senses>{news}</senses>", answer=False)
        while not self.n_said and time.monotonic() < self.heard_t + 2 * ANSWERS_S:
            await asyncio.sleep(0.02)  # "Bravo!" He answers that first
        await self.hub.pause()
        if self.request is words:  # else they may have said it
            await self.say(asks)

    def blocked(self, what: str) -> None:
        """Something lies in his way. Whoever waits for him hears what it is, and not only 15 s later that he is not there."""
        if self.goes_somewhere:
            goal = next((to for to in (COME, HOME) if ALL_OF_HIM[to] == self.row[1]), "")
            self.before_it = self.row[0], what, goal
            self.later(self._tells_why_he_waits(what, time.monotonic()))

    async def _tells_why_he_waits(self, what: str, since: float) -> None:
        await self.hub.pause()
        if self.goes_somewhere and time.monotonic() - since < LOOKS_PAST_S:
            await self.say(IN_MY_WAY.format(what))

    def _sees(self, args: dict, question: str, keep: bool, then: list[str]) -> dict:
        """He looks, from where he is now."""
        if (eye := args.get("eye")) in ("around", "left", "right"):
            self.hub.wait_unlatched()
        if eye == "around":
            self.later(self._look_around(self._whole(AROUND, then), question, keep))
            return begun(AROUND, now=SEEN_LATER, the_picture=keep and NOT_YET)
        if eye in ("left", "right"):
            return self._turns(f"{ASIDE} {eye}", [BACK, *then], partial(self._glance, eye, question, keep),
                               now=SEEN_LATER, the_picture=keep and NOT_YET)
        if self.holds and self._at_hands(args, question):
            self.later(self._look(args, question, keep, self._see_his_hands))
            return begun("looking", now=SEEN_LATER, the_picture_will_be=keep and PAGE)
        if not (got := self.body.call_tool("see", args))["ok"]:
            return got
        self.later(self._look(args, question, keep, got))
        if then:
            self.row = (None, then[0], then[1:])
            self.later(self._next())
        return begun("looking at the picture you have just taken" if keep else "looking", now=SEEN_LATER,
                     the_picture_will_be=keep and PAGE)

    def _at_hands(self, args: dict, question: str) -> bool:
        """Is that a look at what he holds?"""
        return (args.get("eye") or "head") == "head" and bool(IT.search(f"{question} {self.request}"))

    def _see_his_hands(self) -> dict:
        """Ahead of him there is only the top of what he holds, so his head goes down for the picture."""
        s = self.body.now()
        with suppress(BodyError):  # a locked neck stays where it is
            self._head_goes(None, HANDS_DEG)
        got = self.body.call_tool("see", {"eye": "head"})
        with suppress(BodyError):
            self.body.look(None, s.head[1] if s and s.head[1] > HANDS_DEG else 0)
        return got

    def _sees_then(self, args: dict, question: str, keep: bool) -> dict:
        """He looks when he is through with what he has begun in this answer, or with the turn that he is at. "Sit down, and
        describe the room": looking around at once, he would have stood up again before he sat (2026-12-25)."""
        job, doing, row = self.row
        at = int(row[:1] == [BACK])
        if self.began:
            wish = next((n for n, s in enumerate(row, 1) if not move_of(s) and SIGHT.search(s)), 0)
            # nobody sees him take a picture of what is ahead, so that need not wait for a bow
            at = wish or (len(row) if args.get("eye", "head") != "head" else
                          max((n for n, s in enumerate(row, 1) if s.startswith(ELSEWHERE)), default=0))
            at += sum(1 for _ in itertools.takewhile(lambda s: not move_of(s), row[at:]))
        look = self._sight(args, question, keep)
        self.row = (job, doing, [*row[:at], look, *row[at:]])
        return begun(doing, then=[look], now=SEEN_LATER, the_picture=keep and NOT_YET)

    def _seen_now(self, view: str = "") -> dict:
        """For whoever asks for it once more, right after he was told what he sees."""
        so = IF_SO if IF_SEEN.search(self.request) else ""
        return {"now": SAID if self.has_told else SEEN_NOW.format(view or self.view) + so} if self.view else {}

    @property
    def has_told(self) -> bool:
        """Has he said anything about what he was told that he sees?"""
        return not all(map(AT_THAT.search, sentences(self.has_said[self.view_at:])))

    def _seen_there(self, way: str | None) -> str:
        """What he has seen on that side since they spoke, and from where he is: with a glance, or his head is still there."""
        return self.views.get(way or "", "") or (self.views.get("head", "") if way and way == self.side else "")

    def _has_looked(self, step: str) -> bool:
        """Is that a look, or a word about it, and he knows already what is there?"""
        side = HEAD_MOVES.get(spelled(step, {*HEAD_MOVES}) or "")
        return bool(self.view and (
            move_of(step) in (*TOOLS, "look_around") or SIGHT.search(step) or self._seen_there(side)))

    def _wants_more(self, move: str) -> bool:
        """He moves his head to see what was not in the picture: up or down, or before he has said a word about it."""
        return move.startswith(TO_SEE_MORE) or move in HEAD_MOVES and bool(self.view) and not self.has_told

    def _has_asked_for(self, *steps: str) -> None:
        on = {*WAYS, *TURNS} if SEEKS.search(self.request) else set()
        self.gestures |= {n for s in steps if (n := move_of(s)) and not spelled(n, on)}

    def _goes_on_to(self, *steps: str) -> None:
        """After some moves he sees something else than before."""
        if any(s.startswith(ELSEWHERE) for s in steps):
            self.view = self.looking = ""
            self.views.clear()

    def _is_told(self, wish: str) -> bool:
        """They want to hear what he sees, and they know that already, or somebody is looking at the picture for them."""
        side = re.search(r"\b(?:left|right)\b", wish, re.I)
        eye = "around" if ROOM.search(wish) else side[0].lower() if side else ""
        told = self.view and self.has_told and (not eye or eye in self.views)
        return bool(SIGHT.search(wish) and (told or (self.looking == eye if eye else self.looking)))

    def _has_told(self, wish: str) -> bool:
        """Is it word for word what he has just said?"""
        words = re.sub(r"^\W*(?:say|tell (?:them|him|her))\b\W*", "", wish, flags=re.I)
        return len(words.split()) > 2 and part_of(words, self.has_said)

    def _is_to_look(self, eye: str) -> bool:
        """He is looking there already, or will when his row has come to it, and from the same place."""
        looks = self.looking == eye or self.row[1] == (AROUND if eye == "around" else f"{ASIDE} {eye}")
        for s in self.row[2]:
            if move_of(s) == SEES:
                looks = looks or (self.sights[int(s.split()[1]) - 1][0].get("eye") or "head") == eye
            elif s != BACK and move_of(s).startswith(ELSEWHERE):
                looks = False
        return looks

    def _sight(self, args: dict, question: str, keep: bool) -> str:
        """A look, as a step of a row."""
        self.sights.append((args, question, keep))
        return f"{SEES} {len(self.sights)}"

    def _forgotten(self) -> list[str]:
        """The look that they have asked him for, if he has only done what comes before it: "take two steps and tell me what
        you see", and he took them, 6 of 35 times, or "bow, and tell me what I am wearing", 2 of 12 times (2026-12-25)."""
        asked = not self.has_seen and SIGHT.search(said := self.request)
        moves = [call for call in self.at_it if call.startswith(("act ", "look "))]
        away = any(way in call for call in moves for way in ("look ", *ELSEWHERE))
        if not asked or not moves or not away and self.n_said >= FIRST_WORDS and not LATER.search(self.has_said):
            return []  # what he sees from where he was he may have told them already
        self.has_seen = self.will_see = True
        what = re.split(r"[.?!]", said[asked.start():])[0]
        side = A_SIDE.search(what) or LOOKS_ASIDE.search(said)
        eye = "around" if ROOM.search(what) else side[1].lower() if side and side[1].lower() != self.side else "head"
        self.eyes[eye] = ""  # whatever they want to know
        return [self._sight({"eye": eye}, f'You have just been asked: "{what}".', False)]

    @property
    def began(self) -> bool:
        """He is at something that he has begun in this very answer. "Look left, and then wave" are two calls for some models,
        and the wave began 0.3 s after the look, before his eyes had seen that his head turns (3 of 3 times, 2026-12-24). What
        he has taught himself is mostly something to hear, and he can do it beside his moves."""
        return bool(self.at_it and self.row[1] and self.row[1] not in self.at_work)

    @property
    def request(self) -> str:
        """What they have said last."""
        return self.they_said[-1] if self.they_said else ""

    @property
    def tells(self) -> bool:
        """They have asked for a joke or a story as well: there is something to say while he looks."""
        return bool(TALES.search(self.request))

    @property
    def beside(self) -> bool:
        """What they want to hear they want to hear while his body moves. "Turn left. What's your favourite colour?" That he
        put behind the turn, 3 of 8 times, and they waited 6 s for it (2026-12-29)."""
        asks = self.request
        return bool(MEANWHILE.search(asks) or ASKS_BESIDES.search(asks) and not (AFTER_IT.search(asks) or SIGHT.search(asks)))

    @property
    def comes_later(self) -> bool:
        """He has begun something in this very answer, and there is more that they want to hear, but only when it is over."""
        # looking up how far it is to the moon he told them what he knew, and then once more, 1 of 29 times (2026-12-29)
        return bool(self.at_it) and any(not move_of(s) for s in self.row[2]) or not self.tells and bool(
            self.will_see or self.searching)

    @property
    def acts(self) -> bool:
        """His body was asked for a move since he last got words to answer, and it did not refuse, or he hears of its end."""
        return self.acted or any(call.startswith("act ") for call in self.at_it)

    def later(self, work: Coroutine) -> None:
        """What takes longer than the answer to a tool call. When something goes wrong with it, the conversation goes on."""
        async def whole() -> None:
            self.calls += 1
            try:
                await work
            except Exception as e:
                if self.over.is_set():
                    return log.info("the conversation ended while he was at something: %s", e)
                log.exception("what he was at")
                await self.news(f"What you were at went wrong: {type(e).__name__}: {e}")
            finally:
                self.calls -= 1
        self.loop.call_soon_threadsafe(self.go, whole())

    async def news(self, text: str, more: str = "", still: Callable[[], bool] = lambda: True) -> None:
        """What has become of it, but not in the middle of a sentence. still: is it news even then?"""
        await self._answers_first()
        await self.hub.pause()
        if still():
            await self.tell(f"<senses>{text}</senses>", more=more)

    async def _answers_first(self) -> None:
        """He is at his place already: told so in the very moment in which he called for it, before he had said a word, he got
        what they had asked him once more, in front of their next words: "Go home. Wait.", 2 of 707 times (2026-12-25)."""
        while not (self.n_said or self.times) and time.monotonic() < self.called_t + ANSWERS_S:
            await asyncio.sleep(0.02)

    def _on_the_way(self, move: str, then: list[str], args: dict, heard: str = "") -> dict | None:
        """"A bit to the left", "straight on now", "ten more steps", "that's far enough", while he walks ahead or back: he does
        that without a stop, and what is to come after his walk still comes. None: it is something else, or he has to stop for
        it, as for a turn by more than 90 degrees. `heard`: words that his voice has done nothing about yet."""
        if not self.goes_somewhere:  # a second `stand` would cut off what comes after it
            ends = move == "stand" and not heard and self._ends_already()
            return begun(self.row[1] or move, self.row[2], without_a_stop=self.sent_so) if ends else None
        words, does = heard or self.request, self._steered if self.row[1] in WAYS else self._turns_on
        with self.steers:  # the second pair of ears and his voice bring the same words, one a moment after the other
            before, new, known = self.sent, words is not self.sent[0], words is self.request
            if heard and not new:
                return None
            if new:
                self.sent = words, NEVER if known else time.monotonic()
            got = does(move, then, args, words, new, known)
            if new and not (got and "without_a_stop" in got):
                self.sent = before
        return got

    def _ends_already(self) -> bool:
        """He has put his feet together for what they have said last, or is about to."""
        return self.request is self.sent[0] and self.sent_so.endswith(FEET_TOGETHER)

    def _steered(self, move: str, then: list[str], args: dict, heard: str, new: bool, known: bool) -> dict | None:
        (job, doing, row), (name, _, number) = self.row, move.partition(" ")
        side, back = A_SIDE_WAY.fullmatch(name), WAYS.get(doing) == "back"
        on = WAYS.get(name) == WAYS.get(doing) or back and WAYS.get(name) == "forward" and not THIS_WAY.search(heard)
        if (job or 0) < 1 or not (side or on or name == "stand") or (
                known and self.began and new or args.get("film") or args.get("always")):
            return None
        says, how = (on_his_way(text) for text in (heard, str(args.get("how") or "")))
        later = bool(WHEN_OVER.search(heard)) and (self.began or bool(args.get("after")))
        if says is None or how is None or later and (row or not on) or (
                name.startswith("step_") and STEPS_OF_HIS.search(heard)):
            return None
        if name != doing and (name in LIKE or doing in LIKE and on and not how | says):  # "now like a penguin", "walk normally"
            return None
        says = how | says if new and heard is not self.set_out else {}  # else he has seen to all of it already
        n, rest = int(args.get("count") or number or 0), [*then]
        way = side[1] if side else says.get("side", "") if on and not WHEN_OVER.search(heard) else ""
        deg = says.get("deg") or degrees(n if side and not name.startswith("step_") else 0)
        if way and not side and faces(rest[:1]) == way:
            del rest[0]  # that is the same turn
        asked = n * on
        if name != "stand" and rest and WAYS.get(move_of(rest[0])) == WAYS[doing]:  # "and then ten more steps"
            asked = int(rest.pop(0).partition(" ")[2] or asked)
        if side and any(faces([s]) or move_of(s) in WAYS for s in rest) or (  # "turn left, wave and turn right": another way
                way and deg > MOST_CURVE) or not (walk := self._strolls(job)):
            return None
        if not new and way == self.sent_to:
            way = ""
        left, straight = max(0.0, walk.steps - walk.done), "straight" in says and not way
        ends = name == "stand" and not straight and (new or not self.sent_so.endswith(FEET_TOGETHER))  # else he does already
        steps = 0 if ends else None if name == "stand" else says.get("steps", asked if asked > left else None)
        if later and new and steps:
            steps = round(steps + left)
        curve = math.ceil((deg / CURVE_DPS + 1) / walk.each) if way else 0  # so many steps it takes
        if curve > (left if steps is None else steps):
            steps = curve
        steps, more = steps and min(steps, MANY_STEPS), 0
        turn = (deg if (way == "left") is not (back and not TURNS_HIMSELF.search(heard)) else -deg) if way else 0
        last = ends and left <= 1  # his last step: his body is about to stop, and takes no more wishes
        if (got := (0, True) if last else self._goes_on(job, turn, straight, steps)) is None:
            return None
        total, looks = got
        if doing in ("walk_forward", *LIKE) and not looks and (steps or 0) > BLINDLY and Eye("head").latest():
            steps, more = BLINDLY, min(steps, MOST) - BLINDLY  # his head is turned aside. On the next walk he looks ahead
            total, _ = self._goes_on(job, 0, False, steps) or got
            if curve > BLINDLY:
                return None
        walk.steps, self.sent_to = total or walk.steps, way or self.sent_to * (not new)
        aloud = bool(args.get("aloud")) and self._may_count()
        if steps is not None:
            row = [f"{doing} {more}"] * bool(more) + [*itertools.dropwhile(lambda s: move_of(s) == doing, row)]
            self.row = job, doing, row
        if steps is not None or aloud:
            self._counts_on(walk, doing, aloud, row)
        if way or straight:
            self.walked = *self.walked[:2], 0  # as many steps back would lead him elsewhere
            self._goes_on_to("turn_")
            self.side = way
        self._has_asked_for(move, *then)
        wrong = self._adds(doing, rest) if self.row[0] == job else {}
        goes = [f"{deg} degrees further to the {way}"] if way else ["straight on from here"] * straight
        goes += [f"{steps + more} steps from now on" if steps else FEET_TOGETHER] * (steps is not None)
        self.sent_so = ", ".join(goes) or self.sent_so * (not new)
        counts = self.repeats and self.repeats.job == job and self.repeats.aloud
        return begun(doing, self.row[2], without_a_stop=self.sent_so, you_count=counts and COUNTS) | wrong

    def _turns_on(self, move: str, then: list[str], args: dict, heard: str, new: bool, known: bool) -> dict | None:
        """"A bit further", "keep turning", "only ninety degrees", while he turns on the spot, and "that's enough", also when
        he comes to somebody. `Turning` measures how far he has come and would turn him back to where he was to go."""
        (job, doing, row), (_, deg, end, _, number), s = self.row, self.last_turn, self.body.now()
        turn, side = ROUND.get(doing, "") if job == number else "", A_SIDE_WAY.fullmatch(move_of(move))
        if not s or not (side and side[1] in turn or move == "stand") or (
                known and self.began and new or args.get("film") or args.get("always")) or (
                row and args.get("after") and AS_NEXT.match(heard)):
            return None
        if new:
            to = round_to(heard, deg)
            to = round_to(str(args.get("how") or ""), deg) if to is None else to
            if to is None or to and not turn:
                return None
            began, slowly = end - deg, self.hurries is False
            self.sent_so = FEET_TOGETHER if not to else "you turn on, " + (
                "once all the way round, or until they say that it is enough" if abs(to - deg) == 360 else
                f"{abs(to)} degrees in all instead of {abs(deg)}")
            goes = partial(turned_on, self.body, s.job, turn, began, began + to if to else None, slowly) if turn else None
            try:
                self.body.teddyd.call("steer", job=s.job, **({"turn": to - deg} if to else {"count": 0}))
            except BodyError:  # he has not taken the first step yet, or is about to stop
                left = began + to - s.heading
                goes = partial(turned, self.body, f"{turn.partition('_')[0]}_{'left' if left > 0 else 'right'}", abs(left),
                               s.heading - began, slowly) if to else None
            if to:
                self.last_turn = doing, to, began + to, time.monotonic(), self.wholes - 1
            got = self._turns(doing, row, goes) if goes else self._begin("stand", 0, row)
            if not got["ok"]:
                return got
        return begun(self.row[1] or doing, self.row[2], without_a_stop=self.sent_so) | self._adds(turn or "stand", then)

    def _adds(self, move: str, rest: list[str]) -> dict:
        """What comes after `move`, which he is at, as well. Says why not, if so."""
        rest, n = [s for s in rest if s not in self.row[2]], len(self.row[2])
        if not rest:
            return {}
        if (got := self._act(move, 0, rest, after=True))["ok"]:
            del self.row[2][n]  # the move itself
            return {"then": together(self.row[2])}
        return got

    def _round_it(self, move: str, deg: int) -> list[str]:
        """"A bit to the left", while he comes to them or to a thing: his eyes lead him there, and they see something that he
        does not. He takes a few steps that way, and from there he goes on to where he was going. He had turned on the spot and
        stayed there, without a word about it, 2 of 2 times (2027-01-01)."""
        if not A_SIDE_WAY.fullmatch(move) or deg > TURN_DEG or "side" not in (on_his_way(self.request) or {}):
            return []
        to = next((go for go in (COME, HOME) if self.row[1] == ALL_OF_HIM[go]), "")
        if not to and (s := self.body.now()) and s.move in WAYS and (to := next(iter(self._led()), "")):
            self.given[to] = [self.led_by.get(to, ""), *self.given.get(to, [])]
        return [*[f"walk_forward {ROUND_IT}"] * (not move.startswith("step_")), to, *self.row[2]] if to else []

    @property
    def goes_somewhere(self) -> bool:
        """He walks, turns on the spot, comes to somebody or follows them: what they say now may be about that."""
        return WAYS.get(self.row[1]) in ("forward", "back") or self.row[1] in ALL_OF_HIM.values() or bool(self._led())

    def _led(self) -> list[str]:
        """What he has taught himself, is at just now, and moves him: he follows them, copies their poses, maps the room."""
        return [name for name in list(self.at_work) if self.taught.get(name, {}).get("moves")]

    def _plainly(self, heard: str) -> str:
        """The move that this is about his way, when that is clear without his voice."""
        doing = self.row[1]
        if doing not in WAYS:
            to = round_to(heard, self.last_turn[1])
            return "stand" if to == 0 else ROUND.get(doing, "") if to else ""
        clear = on_his_way(heard) or {}
        if not clear.keys() - {"deg"}:
            return ""
        return f"turn_{clear['side']}" if "side" in clear else doing if clear.get("steps") != 0 else "stand"

    async def _goes_as_they_say(self, heard: str, says: str = "") -> None:
        """"Keep going." "Two more steps.", he said, because his body goes on anyway, and asked it for nothing. So it was with
        "straight on now", too, 17 of 18 times (2026-12-31). What is clear without him his body has from the second pair of
        ears, and he is told so before he answers, or else when he has answered (`says`) and done nothing."""
        if time.monotonic() - self.heard_t < READ_TOO_S and part_of(heard, self.request):
            heard = self.request  # his voice was quicker
        if self.sent_so.endswith(FEET_TOGETHER) and time.monotonic() - self.sent[1] < HAD_S and part_of(self.sent[0], heard):
            return  # "That's enough, or you will knock over the lamp.": by the first two words of it
        move, telling = self._plainly(heard), max(self.has_said, says, self.rest, key=len)
        if any(heard is words for words in (self.set_out, self.sent[0])) or not move or (
                stems(heard) - HIS_WAY or A_QUESTION.search(heard) and not WISH.search(heard)) or (
                len(telling.split()) >= LONG and not ABOUT_HIS_WAY.search(heard)):  # "go on" is about his story
            return
        if says:
            await asyncio.sleep(PROMISE_S)
            if self.called or self.request is not heard or says.endswith("?") or CANNOT.search(says):
                return
        elif not self.hub.engine.seems_for_him(heard):
            return
        got = await asyncio.to_thread(self._on_the_way, move, [], {"after": bool(WHEN_OVER.search(heard))}, heard)
        if got and "without_a_stop" in got:
            log.info("he goes as they say%s: %s", ", and had not asked his body" * bool(says), got["without_a_stop"])
            does, rest = got["without_a_stop"], AFTER_THAT.format(", ".join(got["then"])) if got.get("then") else ""
            what = "`stand`" if does.endswith(FEET_TOGETHER) else "it"
            await self.tell(AS_THEY_SAY.format(what, does + rest), answer=False, about="move")

    def _strolls(self, job: int) -> Stroll | None:
        """His walk, as soon as he takes the first step of it."""
        end = time.monotonic() + BEGINS_S
        while not (self.stroll and self.stroll.job == job):
            if self.row[0] != job or time.monotonic() > end:
                return None
            time.sleep(0.02)
        return self.stroll

    def _goes_on(self, job: int, turn: int, straight: bool, steps: int | None) -> tuple[int, bool] | None:
        """His body does it. So many steps he takes in all then, 0 = as before, and whether he looks where he goes. None: he is
        about to stop, or has fallen."""
        end = time.monotonic() + 0.5
        while turn or straight or steps is not None:
            with suppress(BodyError):
                goes, now = (self.body.teddyd.job(job).get("params") or {}).get("heading"), self.body.now()
                # "No, to the right!", while he still turns to the left: from where he faces by now
                here = now and (straight or turn and goes is not None and math.remainder(goes - now.heading, 360) * turn < 0)
                got = self.body.steer(now.heading + turn if here else None, steps, job, turn=0 if here else turn)
                return got["count"], got["looks"]
            if self.row[0] != job or time.monotonic() > end:
                return None
            time.sleep(0.05)
        return 0, True

    def _may_count(self) -> bool:
        """They want to hear him count, or to see who can do more of them: "Counting them.", and no number came (2027-01-01)."""
        return any(COUNTING.search(line) or CONTEST.search(line) for line in self.they_said)

    def _counts_on(self, walk: Stroll, move: str, aloud: bool, row: list[str]) -> None:
        """He takes more steps than he was to take, or fewer, or is to count them from now on."""
        again, n = self.repeats, int(walk.done) if aloud else 0  # "ten more, and count them": the next one is the first
        if fresh := not again or again.job != walk.job or aloud and not again.aloud:
            again = Repeats(move, 0, aloud, job=walk.job, part=walk.part)
        again.goes = walk.steps - n * fresh
        again.until = again.before + again.goes
        again.n = again.until + sum(int(s.partition(" ")[2] or 1) for s in itertools.takewhile(
            lambda s: move_of(s) == move, row))
        self.walked = *self.walked[:2], again.n
        if fresh:
            self.repeats, self.aloud = again, aloud
            self.loop.call_soon_threadsafe(self.go, self._counts_along(
                again, walk.job, again.goes, walk.t + n * walk.each - time.monotonic(), walk.each))

    def _act(self, move: str, count: int, then: list[str], after: bool = False, film: bool = False,
             aloud: bool = False, talks_first: bool = False) -> dict:
        """The first move begins now, after the one that he is doing, when he has said what comes before it, or when the camera
        is open that is to film it; the others when the one before them is over."""
        job, doing, row = self.row
        if self.holds and move in (*HANDS, ARMS_DOWN, "stand", "rest"):
            return {"ok": False, "why": HOLDS_IT}
        full = self.holds and move not in WITH_FULL_HANDS
        after = after or full
        steps, words = [f"{move} {count}" if count else move, *then], self.says_first(talks_first)
        if then or film or after and doing or words or count > 1 or " " in move:
            rows = self.body.moves()
            known = {m["name"] for m in rows} | MADE_HERE | HEAD_MOVES.keys() | self.taught.keys()
            if strange := [s for i, s in enumerate(steps)
                           if not spelled(s, known) and (not i or move_of(s) and s not in (*TOOLS, "look_around"))]:
                return {"ok": False, "why": f"no such move: {', '.join(strange)}"}
            steps = [spelled(s, known) or (f"use `{s}`" if s in TOOLS else s.replace("_", " ")) for s in steps]
            own = {m["name"] for m in rows if m.get("source") == "self-made"}
            if any(int(s.partition(" ")[2] or 1) > MOST for s in steps if (name := move_of(s)) and name not in BY_NUMBER):
                return {"ok": False, "why": f"that is too often: {MOST} times at one go is the most you do"}
            steps = [go for s in steps for go in in_goes(s, own)]
        self.aloud = aloud or self.aloud and after and bool(doing)
        if after and doing:
            self.row = (job, doing, row + steps)
            return begun(doing, then=row + steps, now=HANDS_FULL if full else SAID)
        if self.repeats and self.repeats.move == steps[0].partition(" ")[0]:
            self.repeats = None  # he begins it anew
        if film:
            self.row = (None, CAMERA, steps)
            self.later(self._open_camera())
            return begun(CAMERA, then=steps, the_film_will_be=PAGE)
        if words or talks_first and self.TELLS_TIMES:
            self.row = (None, SAYING, steps)
            self.later(self._when_said(words))
            return begun(SAYING, then=steps, you_count=aloud and count > 1 and COUNTS) | {
                "now": SAID_IT if words else SAY_IT}
        move, _, number = steps[0].partition(" ")
        got = self._begin(move, int(number or 0), steps[1:])
        if not got["ok"] and steps[1:]:
            left, rest = self._what_is_left(ALL_OF_HIM.get(move, move), steps[1:])
            if rest:
                self.row = (None, rest[0], rest[1:])
                self.later(self._next())
                left += f" You have gone on with: {', '.join(together(rest))}."
            got["and_then"] = left.strip()
        return got

    def _begin(self, move: str, count: int, then: list[str]) -> dict:
        if move == SEES:
            self.row, began, got = (None, SEES, then), time.monotonic(), {"ok": True}
            self.looking = eye = self.sights[count - 1][0].get("eye") or "head"  # asked for once more now, it is the same look
            time.sleep(QUIET_S)  # he still sways
            _, doing, then = self.row
            if doing == SEES:  # else he was told something else meanwhile
                self.row = (None, "", [])
                if self.hub.last_stop_t <= began and (got := self._sees(*self.sights[count - 1], then))["ok"] and (
                        eye in ("head", "desk")):
                    return got  # whoever looks at the picture for him ends that
            self.looking = "" if self.looking == eye else self.looking
            return got
        if move == ANOTHER:
            return self._make(self.others[count - 1], then)
        if move in self.taught:
            return self._does(move, then)
        if move != BACK and move in {*ALL_OF_HIM, *WAYS}:
            self.ahead = NEVER, 0.0
        if move in ALL_OF_HIM:
            return self._turn(move, count, then)
        if move == TUNE or move in SONG:
            seconds, what = self.hub.play_music(SONG.get(move, ""))
            if not seconds:
                return {"ok": False, "why": "you cannot play anything right now: nobody would hear a \"stop\" beside it"}
            if then:
                self.row = (None, then[0], then[1:])
                self.later(self._next())
            return begun(f"playing {what}", then, takes_about_s=round(seconds))
        if move in HEAD_MOVES:
            return self._look_to(HEAD_MOVES[move], count, then)
        if move == "get_up" and on_his_feet(s := self.body.now()):
            return {"ok": False, "why": ON_FEET + GOES_ON * (s.busy and not then)}
        if move == TO_MUSIC and ((ears := self.hub.what_plays()) is not self.hub.music or not self._plays()):
            self.dances_until = time.monotonic() + self._so_long()
            if self.row[1] in (DANCING, LISTENING) and self.dances_to is ears:  # "Don't stop!"
                self.row = (*self.row[:2], then)
                return begun(self.row[1], then)
            first, self.dances_to = {} if ears.beat() else {"now": LISTENS_FIRST}, ears
            return self._turns(LISTENING if first else DANCING, then, partial(self._dances_to, ears), **first)
        move = "dance" if move == TO_MUSIC else move  # to the tune of that one, instead of what he plays
        if move == NECK:
            return self._turns(TESTING, then, self._test_neck)
        if move == FREE_NECK:
            return self._turns(FREEING, then, self._free_neck) if self.their_word else {
                "ok": False, "why": "nobody has told you that your neck is free. Ask your human to look at it, and to say so"}
        if move in SWINGS:
            return self._turns(SWINGS[move], then, partial(self._head_swings, move, count))
        if self.row[1] and move not in MADE_HERE | {m["name"] for m in self.body.moves()}:
            return {"ok": False, "why": f"no such move: {move}{GOES_ON}"}  # and so does what was to come after it
        for name in self._led() * (move == "stand"):  # "stay here": or he would go on following them after it
            self.at_work.pop(name)  # and he need not tell them that it is over
            with suppress(abilities.AbilityError):
                abilities.end(name)
        self.row, self.felt = (None, "", []), ""
        s = self.body.now()
        name = self.strides.get(move, move) if move != ARMS_DOWN else (
            "kneel" if s and s.kneeling else "sit_down" if s and s.sitting else "stand")
        again = self._again(move, max(1, count), then)
        self.set_out = self.request
        self.asking.append(name)
        try:
            over, self.risks_it = self.risks_it and move in WAYS, False
            got = self._across(move, count) if over else self.body.call_tool(
                "act", {"move": name, **({"count": -(-count // (1 + (move == MARCH)))} if count else {})})
            if got["ok"] and (why := self._gives_up(got.get("job"), s and s.goals)):
                got = {"ok": False, "why": why}
            elif LIES_THERE.search(got.get("why", "")):
                got["why"] = self._by_what(got["why"], over=over)
            if got["ok"]:
                self.jobs.add(got.get("job"))
                self.row = (got.get("job"), move, then)
                self.walked = (move, name, again.n if again else 1) if move in WAYS else self.walked
                if move in LIKE:  # his body tells only that he walks
                    self._is_seen(move)
            else:
                self.repeats = None
        finally:
            self.asking.remove(name)
        if got["ok"]:
            doing = "letting both arms hang" if move == ARMS_DOWN else move
            if s and (s.lying and not name.startswith("lie_down") or s.sitting and name != "sit_down"):
                # that takes him 5 to 16 s, and he said "Up." when he had only begun (2026-12-23)
                got.pop("takes_about_s", None)
                up = "getting up from the floor"
                doing = up if name in ("stand", "ready", "get_up") else f"{up}, and then {doing}"
            if again and "takes_about_s" in got:
                got["takes_about_s"] = round(got["takes_about_s"] * again.n / again.goes, 1)
            return got | begun(doing, itertools.dropwhile(lambda s: move_of(s) == move, then), times=again and again.n,
                               you_count=self.aloud and (COUNTS if again else "" if then else COUNTS_NOT))
        return got

    def _by_what(self, why: str, goal: str = "", over: bool = False) -> str:
        """What has kept him from it, on his way there. When something flat lies before him they decide what he does about it,
        but not at the edge of a table. over: he was to walk across it, and there is no room for his feet behind it."""
        text, lies = to_him(why), LIES_THERE.search(why)
        if not lies:
            return text
        self.before_it = None, why[:lies.start()].strip(), goal
        text += GIVEN_UP * (over or "in your way" in text)
        if over or kept(run_dir() / "floor.json", {}).get("drop") or not FLAT.search(self.before_it[1]) or (
                "thick" in self.before_it[1]):
            self.asks_over = ""
            return text
        knew, self.told_over, self.asks_over = self.told_over, True, self.request
        return f"{text}. {ASK_AGAIN if knew else OR_ACROSS}"

    def _to_cross(self) -> bool:
        """They tell him to step over something, and do not speak of somebody else who does."""
        return any((over := OVER_IT.search(s)) and not (OTHERS_STEP.search(s[:over.start()]) or NOT_ACROSS.search(s))
                   for s in sentences(self.request))

    def _is_flat(self) -> bool:
        """Can he walk across what they want him to step over? It is what has stopped him last, or what they call it."""
        before = self.before_it[1]
        return bool(FLAT.search(before) or FLAT.search(self.request)) or not (before or NAMES_IT.search(self.request))

    def _wants_it_tried(self, move: str) -> bool:
        """He has asked whether he is to walk across it, and they say yes, at once or a little later. A no ends that, and so
        does whatever lies there next. "No." "Okay, come here again." was a yes (2027-01-02). Nor is it one when they send him
        somewhere else."""
        *lines, last = [s for s, _ in itertools.groupby(self.they_said)] or [""]
        since = [*itertools.takewhile(lambda s: s != self.asks_over, reversed(lines))]
        return self.asks_over in lines and len(since) < 3 and not any(map(NO_TO_IT.search, since)) and (
            move in WAYS or move == (self.before_it[2] or COME)) and all_the_same(
                last, at_once=not since and "thick" not in self.before_it[1])  # "Yes, I'll take it."

    def _on_across(self, move: str, then: list[str]) -> list[str]:
        """He goes on to where he was going, and what lies flat does not stop him any more."""
        goal = "" if move == HOME or UP_TO_ME.search(self.request) or TO_HIS_PLACE.search(self.request) else self.before_it[2]
        goal = goal or move * (move in (COME, HOME))
        self.comes_as = self.comes_as or self.coming[1] * (self.before_it[2] == COME) if goal == COME else ""
        self.risks_it, self.crosses, self.asks_over = True, self.request, ""
        return [goal or "walk_forward", *(s for s in then if s != goal)]

    def _steps_across(self) -> int:
        """So many bring both his feet behind what he has seen before him. For more than five he looks where he goes, and then
        he does not stop with a foot on it (motion/going.py)."""
        from teddypi.motion.going import OVER_CM
        from teddypi.motion.way import TOES

        last, s = kept(run_dir() / "floor.json", {}), self.body.now()
        if not (s and last.get("what")):
            return ACROSS
        far_m = math.dist(last["ends"][:2], s.place[:2]) - TOES + (OVER_CM + SPARE_CM) / 100
        return max(BLINDLY + 1, min(ACROSS, math.ceil(far_m / measured("walk_forward"))))

    def _across(self, walk: str, count: int) -> dict:
        """He walks across what lies before him. Only where the floor ends he looks all the same."""
        try:
            got = {"ok": True, "doing": walk, "job": self.body.act(walk, count, over=True).get("id")}
        except (BodyError, OSError) as e:
            return {"ok": False, "why": str(e)}
        return got | self._says_the_risk()

    def _says_the_risk(self) -> dict:
        """What may come of it, the first time."""
        knew, self.told_over = self.told_over, True
        return {} if knew else {"but": ACROSS_IT}

    def _at_their_pace(self, steps: list[str], how: str) -> tuple[list[str], str]:
        """"Turn left quickly", "a quick ninety", "faster": there is another way to go for that, and "and back" after it is as
        quick. Nothing is left of `how` then, unless he has just gone that way and they want it quicker still. When nobody says
        how, he turns quickly by himself, where that works (motion/around.py)."""
        names, last, self.at_his_best = [move_of(s) for s in steps], self.pace, False
        if not (goes := {*names} & {*QUICK, *QUICK.values(), *QUICKLY}):
            return steps, how
        there = self._without({*names} - goes)  # "wave quickly, and then turn left"
        pace, first = names[0] in goes and quicker(how) or quicker(there), next(i for i, m in enumerate(names) if m in goes)
        turns = names[first] in {*QUICKLY, *TURNS}
        lately, by_himself = last.turns == turns and time.monotonic() - last.t < LATELY_S, turns and turns_quickly()
        if not pace and "size" in strides(how, there) and not THAN_THESE.search(f"{how} {there}"):
            lately = False  # "Take one big step": he took one more of his quick ones and said that he could not
        self.hurries = pace > 1 if pace else None
        self.at_his_best = bool(self.hurries) and lately and last.quick
        if goes <= QUICKLY.keys():
            as_ever = by_himself and self.hurries is None and COME not in goes  # to them he walks faster only when they say so
            self.pace = Pace(turns, bool(self.hurries) or as_ever, t=time.monotonic())
            return steps, "" if pace and names[0] in goes else how
        ways = {quick: go for go, quick in QUICK.items()} if 0 < pace < 1 else {
            go: quick for go, quick in QUICK.items() if pace or lately and any(quick[:4] == w[:4] for w in last.moves)}
        able = {m["name"] for m in self.body.moves() if m.get("ok")} if ways else set()
        steps = [s.replace(n, ways[n], 1) if ways.get(n) in able else s for s, n in zip(steps, names)]
        if lately and last.wanted is False and not pace and goes <= TURNS.keys():
            self.hurries = False  # "Slowly, please." "And back."
        moves = {move_of(s) for s in steps} & {*QUICK.values()}
        quick = move_of(steps[first]) in moves or by_himself and self.hurries is not False
        self.pace = Pace(turns, quick, self.hurries, moves, time.monotonic())
        if pace and names[0] in goes:
            still = lately and quick == last.quick and STILL.search(there)
            if not (turns or quick or lately and last.quick):  # he walks slowly as it is, but not "a bit slower"
                still = still or strides(how, there)
            how = how or PACES[pace] if still or quick != (pace > 1) else ""
        return steps, how

    def _without(self, moves: set[str]) -> str:
        """What they have said, but for the parts about these moves."""
        others = stems(" ".join(moves))
        return ", ".join(part for part in re.split(PARTS, self.request) if not stems(part) & others)

    def _all_of_them(self, steps: list[str], args: dict) -> list[str]:
        """"Show me all your waves": he had left one of them out, 1 of 3 times, and whoever is to choose one of them never
        learns of it (2027-01-01). It comes behind his last one, and not once more when he asks for it in a second call: he had
        also begun with one alone, three times over, and then gone on call by call. And `wave` is one of the others: of these
        two the later one goes, so that his second is still the second they see."""
        named, his = stems(m[1]) if (m := ALL_OF.search(self.request)) else set(), [usual.stands_for(move_of(s)) for s in steps]
        known = {n: of["tags"] for n, of in usual.gestures().items() if not n[-1].isdigit() and "dreamed" not in of["tags"]}
        kin = [n for n in known if named & stems(n.partition("_")[0])]
        kin += [n for n in known if n not in kin and named & stems(" ".join(usual.WORDS.keys() & {*known[n]}))]  # the Macarena
        kin += [n for n in LIKE if "walk" in named and n in usual.walks()]
        if self.all_there[0] is self.request:
            return [s for s, name in zip(steps, his) if name not in kin]
        mine = [s for i, s in enumerate(steps) if all(
            move_of(s) == move_of(before) for before, name in zip(steps[:i], his) if name == his[i])]
        there = [i for i, s in enumerate(mine, 1) if usual.stands_for(move_of(s)) in kin]
        if not there or BUT_ONE.search(self.request) or 2 * len(there) < len(kin) and not SHOWS_ALL.search(self.request):
            return steps
        if there[0] == 1 and not re.search(r"\b(?:twice|times)\b", self.request):
            args["count"] = 0
        self.all_there, last = (self.request, when.number(len(kin))), there[-1]
        return [*mine[:last], *(n for n in kin if n not in his), *mine[last:]]

    def _back_each_time(self, move: str, count: int, then: list[str]) -> tuple[int, list[str], bool]:
        """When he shows many of his walks one after the other, he begins each where he began the first. Whether he does."""
        steps = [f"{move} {count}" if count else move, *then]
        at = [i for i, s in enumerate(steps) if move_of(s) in LIKE]
        if len(at) < MANY_WALKS or {*map(move_of, steps)} & ({*WAYS, *TURNS, *ALL_OF_HIM} - {*LIKE}):
            return count, then, False  # or he has thought of that himself
        each, row = min(how_many(self.request) or OF_EACH, BLINDLY), []
        for i, s in enumerate(steps):
            name = move_of(s)
            row.append(f"{name} {each}" if i in at else s)
            if i in at[:-1]:
                with suppress(OSError, KeyError):
                    row.append(f"walk_backward {self._back_in('walk_backward', each * measured(name)) or each}")
        return (each if at[0] == 0 else count), row[1:], True

    def _that_one(self, steps: list[str]) -> list[str]:
        """"I like the second one. Use that one from now on." He took the second of the list that he had asked for, and they
        had seen another one (2027-01-01). Which one it was is known here."""
        ones, at = which_ones(self.request), [i for i, s in enumerate(steps) if usual.stands_for(move_of(s)) in self.saw]
        if len(ones) == len(at) and all(n <= len(self.saw) for n in ones):
            for i, n in zip(at, ones):
                steps[i] = self.saw[n - 1] + steps[i].removeprefix(move_of(steps[i]))
        return steps

    def _as_many(self, move: str, count: int, then: list[str]) -> tuple[int, list[str]]:
        """As many steps as they have named: "two big steps" were ten to him, "three" six and "one" two, 3 of 22 times
        (2026-12-29). And for "and back" as many as take him to where he has come from, where he asked for one, or for 30."""
        then, theirs = [*then], self._each_by_itself([move, *then], {*WAYS, MARCH})
        while not theirs and then and move in WAYS and move_of(then[0]) == move:  # one step back, another one, and one more
            count = max(1, count) + int(then.pop(0).partition(" ")[2] or 1)
        steps, self.back_m = [f"{move} {count}" if count else move, *then], 0.0
        for i, n in ((i, how_many(part)) for i, part in theirs):
            if n and i:
                then[i - 1] = f"{move_of(steps[i])} {n}"
            elif n:
                count = n
        walks = [i for i, s in enumerate(steps) if move_of(s) in {*WAYS, MARCH}]
        if len(walks) != 1:
            return count, then
        its, (there, was, gone) = move_of(steps[walks[0]]), self.walked
        n = how_many(self.request)
        if not n and gone and its != MARCH and {WAYS[there], WAYS[its]} in THERE_AND_BACK and (
                WHERE_HE_WAS.search(self.request) and not re.search(r"\bsteps?\b", self.request, re.I)):
            with suppress(OSError, KeyError):
                self.back_m = gone * measured(was)
            n = self._back_in(self.strides.get(its, its), self.back_m) or min(gone, MOST)
        if n and not walks[0]:
            return n, then
        return count, [f"{its} {n}" if n and i == walks[0] else s for i, s in enumerate(steps)][1:]

    def _some_steps(self, move: str) -> int:
        """Nobody says how many steps ahead or back: as many as were left of this walk, or three. "Walk normally.", said to a
        zombie on its way, was a single step, and there he stood, 3 of 4 times (2027-01-02)."""
        if WAYS.get(move) not in ("forward", "back") or not WALKING.search(self.request):
            return 0
        again = self.repeats
        on = again and self.row[1] == again.move and WAYS.get(again.move) == WAYS[move]
        return max(SHOWS_STEPS, again.n - again.done if on else 0)

    def _each_by_itself(self, steps: list[str], walks: set[str]) -> list[tuple[int, str]]:
        """"A step to the left, and then two big ones ahead" is one walk after the other, each with its own part of what they
        have said. Nothing when he walks only once, or when it is not clear which part belongs to which."""
        at = [i for i, s in enumerate(steps) if move_of(s) in walks]
        parts = re.split(PARTS, re.sub(r"\bones\b", "steps", self.request))
        theirs = [part for part in parts if STEPS_OF_HIS.search(part)]
        ways = [(WAYS.get(move_of(steps[i])), re.findall(r"\b(left|right|back|forward)", part.lower())) for i, part in zip(
            at, theirs)]
        return [*zip(at, theirs)] if len(at) == len(theirs) > 1 and all(
            way in said for way, said in ways if way and said) else []

    def _back_in(self, walk: str, far_m: float) -> int:
        """With so many of these steps he is back from there. 0: nobody has measured that."""
        with suppress(OSError, KeyError):
            return min(max(1, round(far_m / measured(walk))), MOST) if far_m else 0
        return 0

    def _as_somebody(self, steps: list[str], args: dict) -> list[str]:
        """"Come here like a zombie" is up to them, and in that walk (`comes_as`), whichever of the two he calls for. "Now like
        a penguin", while he comes, is about the rest of the way. Nothing when he has no such walk, "like a monkey": which of
        his own comes closest he has to say himself."""
        names, took = [*map(move_of, steps)], next((s for s in map(move_of, steps) if s in LIKE), "")
        part = next((p for p in re.split(PARTS, self.request) if TO_US.search(p)), "")
        on = self.row[1] == COMING and not (args.get("after") or how_many(self.request))
        if on and names == ["walk_forward"] and NORMALLY.search(self.request):
            self.comes_as, args["count"] = "", 0
            return [COME]  # "Walk normally.", while he comes like a zombie
        if COME not in names and not (took and (part or on)):
            return steps
        how = str(args.get("how") or "") if names[0] in (COME, took) else ""
        his = {m["name"]: m["description"] for m in self.body.moves() if m["name"] in LIKE and m.get("ok")}
        likened = LIKENED.search(f"{how} {part}")
        # on his zombie way he called for "walk_zombie, like a penguin", and came all the way as a zombie (2027-01-02)
        who = as_who(how, his) or as_who(part or self.request * on, his, heard=True) or (
            took if took and (COME not in names or likened) else "")
        if his and likened and not who and self.asked_who is not self.request:
            self.asked_who = self.request
            return []
        self.comes_as = who
        if who and names[0] in (COME, took):
            args["count"] = 0
            if not quicker(str(args.get("how") or "")):
                args.pop("how", None)
        if who and took and (who == took or COME not in names):
            steps = [COME if s == took else t for s, t in zip(names, steps) if s != took or COME not in names]
        return steps

    def _at_their_stride(self, steps: list[str], how: str, count: int, always: bool) -> tuple[list[str], str]:
        """"Take bigger steps", "wave, and then take three big steps", "walk to me with long strides": that walk with such
        steps, and what is left of `how`. When they want any other pace, or that he walks as always, he forgets the steps that
        they have wanted before."""
        walks = {*WAYS, *IN_STEPS}
        theirs = self._each_by_itself(steps, walks)
        if any("size" in strides("", part) for _, part in theirs):
            how = "" if "size" in strides(how) else how
            for i, part in theirs:
                steps, left = self._with_such(steps, i, part, "", count, always)
                how = how or left
            return steps, how
        there, at = self._without({*map(move_of, steps)} - walks), [i for i, s in enumerate(steps) if move_of(s) in walks]
        return self._with_such(steps, at[0], there, how, count, always) if at else (steps, how)

    def _can_already(self, name: str, args: dict) -> dict:
        """What `act` is to do instead of building, dreaming of or looking up something that he can do already."""
        if name == "see" and args.get("eye") == "around" and self._seeks_after_a_count():
            return {"move": COME, "after": True}  # he had looked for them while he counted
        his = str(args.get("what") or args.get("about") or args.get("task") or "")
        if any(map(args.get, ("about_it", "undo", "to"))) or name not in ("build", "daydream", "settings", "think") or (
                name == "think" and len(self.request.split()) > 8):
            return {}
        if name != "settings" and TO_A_BEAT.search(his.replace("_", " ")) and not A_NEW_ONE.search(asks := self.request) and (
                self.dances_until == NEVER or TO_A_BEAT.search(asks) and not OUT_OF_TIME.search(asks)):
            return {"move": TO_MUSIC}
        return self._such_steps(his)

    def _such_steps(self, his: str) -> dict:
        """"Can you take a giant step?" He can, some seconds later, but he dreamed of a quicker walk, or began to build longer
        steps, 4 of 5 times. "Not such big ones." he looked up in his settings, and said that he cannot (2026-12-29). So what
        `act` is to do instead. his: his own words. When those are not about steps he is at something else that they want."""
        asks = about_steps(self.request)
        size = strides("", asks).get("size")
        if asks != self.request and not (
                self.walked[0] and re.search(rf"\b(?:{BIGGER}|{SMALLER})", asks, re.I)):  # "Happy New Year!"
            return {}
        if not (size and (STEPS_OF_HIS.search(his) or "walk" in his.lower())) or any(
                no.search(asks) for no in (LOOK_FOR, AN_IDEA, NOT_TAKEN)) or A_QUESTION.search(asks) and not WISH.search(asks):
            return {}
        if size > 1 and self.walked[0] == QUICK["walk_forward"]:  # longer than those he has none
            return {}
        side = re.search(r"\b(?:left|right)\b", asks, re.I)
        move = f"step_{side[0].lower()}" if side else "walk_backward" if dream_of(asks, WAY_TO) == "walk_back" else (
            asks != self.request and self.walked[0] or "walk_forward")
        return {"move": move, "how": f"{'bigger' if size > 1 else 'smaller'} steps"}

    def _with_such(self, steps: list[str], at: int, there: str, how: str, count: int, always: bool) -> tuple[list[str], str]:
        """The same for one of them, the walk at this place in the row. there: what they have said about it."""
        goes, _, many = steps[at].partition(" ")
        move, somewhere = IN_STEPS.get(goes, goes), goes in IN_STEPS
        there = there if somewhere else about_steps(there)  # "Not such big ones." To him they were longer than before
        rest, how = ("", how) if not at or "size" in strides(how) else (how, "")  # for the wave, or for these steps?
        what = strides(how, there) or ({"tempo": quicker(how)} if always else {})
        if "tempo" in what and (at or somewhere or not how and move in {*QUICK, *QUICK.values()}) or (
                somewhere and not STEPS_OF_HIS.search(f"{how} {there}")):  # "come here with a big smile"
            what = {}  # `_at_their_pace` has seen to that
        taken, pace = stretch(self.strides.get(move, "")), quicker(there)
        if not what and (AS_ALWAYS.search(f"{how}, {there}") or pace and not (goes == HOME and min(pace, taken) > 1)):
            self.strides.clear()
            how = "" if AS_ALWAYS.search(how) else how  # "normally, like you were made to" is no way that he does not know
        elif self.strided[0] is self.request and self.strided[2] == move or what and move in self.strides and not (
                always or EVEN.search(how)) and (not strides(there) or LONGER.search(there)) and (
                max(what.values()) > 1) == (taken > 1):
            return steps, rest  # "Three more like that." He goes on so, and says once more what they had wanted before
        elif what and MOST_STRIDE[move] == 1 and move not in self.strides and max(what.values()) > 1:
            what, how = {}, how or "bigger steps"  # of these he has the longest already, and says so
        if not what:
            return steps, rest or how * (not at)
        by, words = max(what.values()), there if strides("", there) else f"{how} {there}"
        base = self.strides.get(move, move) if THAN_THESE.search(words) else move
        how = how or (PACES[by] if "tempo" in what else ("bigger" if by > 1 else "smaller") + " steps")
        self.others.append(Other(base, how, what, int(many or 0) if at else count, always, goes * somewhere, self.back_m))
        return [*steps[:at], f"{ANOTHER} {len(self.others)}", *steps[at + 1:]], rest

    def _walk(self, step: str) -> str:
        """"walk_forward_140 3" is walk_forward, three times and with such steps (`_act`), if he has ever taken any."""
        name, _, count = step.partition(" ")
        if not (walk := STRETCHED.fullmatch(name)):
            return step
        if name in usual.walks():
            self.strides[walk[1]] = name
        return f"{walk[1]} {count}".strip()

    def _is_that_anyway(self, move: str, how: str) -> bool:
        """His drums, but "a drum roll": there is one in it. He refused, built one, and left out the bow that was to come after
        it, 1 of 3 times (2026-12-29)."""
        noise = self.hub.noises.get(move, ("",))[0]
        return stems(how) <= stems(f"{move} {usual.gestures().get(usual.stands_for(move), {}).get('says', '')} {noise}")

    def _was_shown(self, move: str) -> bool:
        """Has somebody shown it to him with their hands (abilities/teaching.py)?"""
        its = usual.stands_for(move)
        return any(m["name"] == its and "shown" in (m.get("tags") or ()) for m in self.body.moves())

    def _lately(self, move: str) -> tuple[str, str]:
        """What he has just made out of that move, for "even slower", and what it looks like. Else the move itself."""
        does = usual.stands_for(move)
        like = next((m.get("like") for m in self.body.moves() if m["name"] == does), None) or {"move": does}
        made, t = self.made.get(like["move"], ({}, NEVER))
        return (made["move"], made["description"]) if time.monotonic() - t < LATELY_S else (move, "")

    def _even_more(self, move: str, what: dict) -> dict:
        """"Even slower, and with the other hand": he names his wave with that hand, which he has not made any slower yet, so
        it was as slow as the one before (2027-01-01). It is to be slower than what they have just seen of its kind."""
        kind, now = usual.stands_for(move).partition("_")[0], time.monotonic()
        lately = [(t, its["like"]) for of, (its, t) in self.made.items() if of.partition("_")[0] == kind and now - t < LATELY_S]
        was = max(lately, key=itemgetter(0), default=(0, {}))[1]
        return what | {k: round(what[k] * was[k], 2) for k in ("tempo", "size") if k in what and k in was}

    def _make(self, its: Other, then: list[str]) -> dict:
        """He makes a new move out of one that he has, in about a second, and does it. For a walk he tries many worlds."""
        move, what, times, always = its.move, its.what, its.count, its.always
        plain, words = re.sub(r"_[0-9]+$", "", move), self.request
        doing = f"{ALL_OF_HIM.get(its.goes) or plain.replace('_', ' ')}, {its.how}"

        def make() -> tuple[bool, str]:
            before = next((m for m in self.body.moves() if m["name"] == usual.stands_for(move)), {}).get("like") or {}
            try:
                got = self.body.vary(move, **what)
                if always and (other := mirrored(move)) != move:
                    self.body.vary(other, **what)  # to the other side he is to go like that, too
            except BodyError as e:
                why = re.sub(r"\bhe\b", "you", re.sub(r"\bhis\b", "your", str(e)))
                if its.goes:
                    new, text = [its.goes], NOT_SO.format(why)
                elif what.keys() != {"swings"}:
                    if plain in WAYS and what.get("tempo", 1) > 1 and "long" in why:  # but there are other ways to be quicker
                        why += f". To be quicker than that, {IN_HIS_HEAD}".format(dream_of(plain, WAY_TO))
                    return False, why
                else:
                    new, text = in_goes(f"{move} {what['swings']}", set()), ""  # nothing goes to and fro in it: all of it
            else:
                like, new = got["like"], [got["move"]] * max(1, times)
                if what.keys() <= {"tempo", "size"} and all(abs(like.get(k, 1) - before.get(k, 1)) < 0.03 for k in what):
                    return False, NO_FURTHER
                self.made[like["move"]] = got, time.monotonic()
                kinds = usual.gestures().get(like["move"], {}).get("tags", ())
                word = next((w for w in usual.WORDS if w in kinds), like["move"])  # "always wave like that": any wave
                text = MADE.format(got["move"], got["description"], word.replace("_", " "))
                if plain in WAYS:
                    n = self._back_in(got["move"], its.back_m) or times or SHOWS_STEPS
                    self.strides[plain], new = got["move"], [its.goes] if its.goes else in_goes(f"{plain} {n}", set())
                    if its.goes == HOME:  # he goes there backwards, or he turns round first
                        with suppress(BodyError):
                            self.strides["walk_forward"] = self.body.vary("walk_forward", **what)["move"]
                    text = (ALWAYS_SO if always else WALKS_SO).format(got["description"].rstrip("."), plain, got["move"])
                    if always:
                        self.last_set = settings.change(f"usual {plain}", got["move"], why=words, by="voice")["name"]
                        self.pace = Pace()  # or "walk two steps" are quick ones, as before
            if self.row[1] == doing:
                self.row = (*self.row[:2], [*new, *self.row[2]])
            return True, text
        self.strided = (words, doing, plain, what) if plain in WAYS else self.strided
        kind = ("shorter" if what["tempo"] < 1 else "longer") if "tempo" in what else "such"
        waits = {"now": FIRST_TRIES.format(kind)} if plain in WAYS and not self._has_made(move, what) else {}
        return self._turns(doing, then, make, **waits, **({"from_now_on": "always"} if always else {}))

    def _has_made(self, move: str, what: dict) -> bool:
        """Does he know such steps already? The likely ones he tries on idle time (lab/by_heart.py)."""
        sizes = {m["name"]: (m.get("like") or {}).get("size", 1.0) for m in self.body.moves()}
        was, plain = sizes.get(usual.stands_for(move), 1.0), re.sub(r"_[0-9]+$", "", move)
        goal = round(min(max(was, MOST_STRIDE.get(plain, was)), max(0.5, was * next(iter(what.values())))), 1)  # lab/steps.py
        name = f"{plain}_{100 * goal:.0f}"
        return goal == 1 or name in sizes or (user_dir() / "lab" / "strides" / f"{name}.json").exists()

    def says_first(self, after: bool) -> int:
        """He has written so much before he asked for a move that so many words of his are to be heard first: a joke and then a
        bow, or "Three. Two. One." and a clap, which came with the first number, 3 of 3 times (2026-12-25). "Down with the
        right one, then. Left arm going up." he says while he does it, unless he has asked for it `after` that."""
        if after and COUNT_FIRST.search(self.request) and not self._has_counted():
            return 0  # "I'll count, and then I'll come looking." He set out after these words, and counted on his way
        words, now = max(self.n_said, len(self.times)), time.monotonic()
        left, lines = words - sum(t < now for t in self.times), len(re.findall(r"[.!?…]+(?=\s|$)", self.saying))
        return words if self.TELLS_TIMES and not self.beside and (
            left >= (FIRST_WORDS if after else LONG) or left > 1 and lines >= FIRST_LINES) else 0

    async def _when_said(self, words: int) -> None:
        """The move begins when so many words have been heard, or when somebody has talked over them, but not after a stop.
        None: he has yet to write them. The sound of a long story comes first, and all that he has written only later."""
        times, cuts, wrote, began = self.times, self.audio.speaker.cuts, self.n_said, time.monotonic()
        heard, end = len(times), began + WORDS_COME_S
        while not words and self.n_said == wrote and self.times is times and time.monotonic() < end:
            await asyncio.sleep(0.02)
            end = times[-1] + SOUND_S if len(times) > heard else end
        words, end = words or max(self.n_said, len(times)), time.monotonic() + SOUND_S
        while words and time.monotonic() < end and self.times is times and self.audio.speaker.cuts == cuts:
            await asyncio.sleep(0.05)
            end = times[words - 1] + WORD_S if len(times) >= words else max(end, times[-1] + SOUND_S) if times else end
        if self.audio.speaker.cuts != cuts:
            await self.hub.pause()  # they may want something else
        # He had counted to ten before he came, and in front of them he did it once more (2027-01-01)
        self.row = *self.row[:2], [s for s in self.row[2] if move_of(s) or not self._has_told(s)]
        self.moved(None, SAYING, "cancelled" if self.hub.last_stop_t > began else "done")

    @property
    def holds(self) -> bool:
        """He has something between his hands."""
        return self.row[1] in HANDS and self.felt == TOLD["offered"]

    def feels(self, text: str) -> None:
        """What his hands tell him. Whoever has given him something waits to hear that he has it, and what they want to know
        about it they want to know now, not when it is gone. When they take it back, a word is too much."""
        self.felt, (job, move, then), more = text, self.row, FELT.get(text, "")
        if self.holds:
            looks = [sight for s in then[:1] if move_of(s) == SEES and (
                sight := self.sights[int(s.split()[1]) - 1])[0].get("eye") in (None, "head")]
            wishes = list(itertools.takewhile(lambda s: not move_of(s), then[len(looks):]))
            self.row = job, move, then[len(looks) + len(wishes):]
            if looks or WHAT_IS_IT.search(self.request):
                looks = looks or [({}, f'You have just been asked: "{self.request}"', False)]
                wishes = [s for s in wishes if not WHAT_IS_IT.search(s)]
                self.eyes["head"] = ""  # asked for by himself as well now, it is the same look
            more = f" {REST_OF_IT.format(', '.join(wishes))}" if wishes else TELL_AND_SEE if looks else TELL
            if move == "take" and not self.knows_how_long:
                self.knows_how_long, more = True, SO_LONG + more
            for look in looks:
                self.later(self._look(*look, self._see_his_hands))
        self.go(self._feels(text, more, move in HANDS and bool(more)))

    async def _feels(self, text: str, more: str, answer: bool) -> None:
        if answer:
            await self.hub.pause()
        if self.felt == text:  # of two such things only the newer one is still true
            await self.tell(f"<senses>{text}{more}</senses>", answer=answer)

    def _again(self, move: str, count: int, then: list[str]) -> Repeats | None:
        """He is about to begin a move, maybe for more than one time, and maybe the first ones are done already."""
        more = [int(s.partition(" ")[2] or 1) for s in itertools.takewhile(lambda s: move_of(s) == move, then)]
        again = self.repeats
        if not (again and again.move == move and 0 < again.done < again.n):
            n = count + sum(more)
            again = Repeats(move, n, self.aloud) if n > 1 else None
        if again:
            again.goes, again.until, again.job = count, again.done + count, None
        self.repeats = again
        return again

    def body_says(self, ev: bus.Event) -> None:
        """A part of a move begins, or all of it is over. Of a move that he does several times each one is a part: now one more
        is done, and he says so if he was asked to count them. With a sentence for it he had counted to five before his first
        squat was over, 3 of 3 times (2026-12-25)."""
        again, job, part = self.repeats, ev.data.get("job"), str(ev.data.get("move"))
        if ev.topic == "moving" and (name := usual.stands_for(part)) in usual.gestures():
            self._is_seen(name)
        if ev.topic == "moving" and "gait" in ev.data and isinstance(legs := gait.made(ev.data), gait.Walk):
            how, steps = legs.walking, 1 + (part == MARCH)  # he may have found a quicker way
            first, each, goes = FEELS_S + how.rock * how.period, how.period / steps, steps * ev.data["count"]
            if legs.want[0]:
                self.stroll = Stroll(job, part, time.monotonic() + first, each, goes)
        if not again:
            return
        if ev.topic == "fell":
            again.fell = True
        elif ev.topic == "moved" and job == again.job and ev.data.get("result") == "done":
            self._counts(again, again.until)
        elif ev.topic == "moving" and part != "stand" and not part.startswith("get_up"):
            if job != again.job:
                again.job, again.part = job, part
            elif part == again.part and not again.fell:
                self._counts(again, again.done + 1)
            if part == again.part:
                again.fell = False
                if "gait" in ev.data:
                    again.before = again.until - (goes := min(again.goes, goes))
                    self.go(self._counts_along(again, job, goes, first, each))
                elif part in IN_ONE_PIECE:
                    with suppress(OSError, KeyError):  # he has made that move otherwise
                        self.go(self._counts_along(again, job, again.goes, *beat(part)))

    def _is_seen(self, name: str) -> None:
        if name not in self.showing[1]:
            self.showing[1].append(name)
            if len(self.showing[1]) > 1 and not which_ones(self.showing[0]):  # else it is one of the older ones again
                self.saw = self.showing[1]

    def _counts(self, again: Repeats, n: int) -> None:
        """He has done it so often. While he or somebody else talks he leaves the number out."""
        if n <= again.done:
            return
        again.done = n
        if again.aloud and n < 100 and not self.hub.talks():
            again.said.append(number := f"{when.number(n).capitalize()}.")
            self.brain.last_lines.append(number)  # or his own ears take it for somebody else's word
            self.go(self._number(number))
        if n == again.n and again.said:
            self.brain.on_said(" ".join(again.said))

    async def _number(self, text: str) -> None:
        try:
            await self.word(text)
        except Exception as e:  # that is no reason to end the conversation
            log.warning("he does not count aloud: %s", e)

    async def _counts_along(self, again: Repeats, job: int | None, goes: int, first: float, each: float) -> None:
        """For his body a walk is one part, and it begins and ends with swaying from side to side, and so are ten push-ups. Here
        he goes by the clock: the first of them begins after so many seconds. After a fall he walks what is left (`goes`), and
        does his push-ups once more. On the way he may be told to go further, or not so far."""
        n = before = again.done = again.until - goes
        began = time.monotonic() + first
        while (n := n + 1) <= again.until:
            await asyncio.sleep(began + (n - before) * each - time.monotonic())
            if self.repeats is not again or again.job != job or again.fell or n > again.until:
                return  # he does something else by now
            self._counts(again, n)

    def how_often(self, ev: bus.Event) -> str:
        """For what he is told of a move that is over. "I may fall over", he had said of a kick that he is still learning, and
        when it was done: "I fell over, but only a little", 1 of 6 times (2026-12-25)."""
        again, went_well = self.repeats, ev.data.get("result") == "done"
        stood = went_well and not ev.data.get("recoveries") and spelled(str(ev.data.get("move")), self.learns)
        stood = ", without a fall" * bool(stood)
        if not again or ev.data.get("job") != again.job:
            return stood
        if not went_well or again.done >= again.n:
            self.repeats = None
        if again.done < again.n:
            if ev.data.get("result") == "cancelled":
                self.undone = time.monotonic(), [f"{again.move} {again.n - again.done}"]
            if not went_well and again.said:
                self.brain.on_said(" ".join(again.said))
            return f" ({again.done} of {again.n} done)"
        aloud = ", and you have counted them aloud" * bool(again.said)
        return f", {again.done} {'steps' if again.steps else 'times'}{stood}{aloud}"

    def _gives_up(self, job: int | None, goals: tuple | None) -> str:
        """His body says yes before it has asked every joint how hot it is. If it gives up before his motors begin, this says
        why, and that is the answer to the call: as news it came when he was just about to speak, and he forgot the story he
        was asked for beside the move, 3 of 4 times (2026-12-24)."""
        end = time.monotonic() + REFUSED_S
        while job and time.monotonic() < end:
            time.sleep(0.01)
            got = self.body.teddyd.job(job)
            if got["state"] == "failed":
                self.refused.add(job)
                return got["error"] or "it did not work"
            if got["state"] not in ("queued", "running") or (s := self.body.now()) and s.goals != goals:
                break
        return ""

    def _whole(self, doing: str, then: list[str]) -> int:
        """He begins something that is made of many moves. Only its end is news."""
        self.wholes -= 1
        self.row = (self.wholes, doing, then)
        return self.wholes

    @property
    def turning(self) -> bool:
        """He is at one of those, or about to turn back: what he sees now is not yet what he is to look at."""
        return (self.row[0] or 0) < 0 and self.row[1] not in self.at_work or self.row[1] == BACK

    def _turn(self, move: str, count: int, then: list[str]) -> dict:
        """To somebody, to his place, or by so many degrees."""
        self.set_out = self.request
        if go := {FACE: self._to_human, COME: self._up_to_human, HOME: self._to_his_place, BACK: self._back}.get(move):
            if self.at_his_best and self.row[1] == ALL_OF_HIM[move] != TURNS[BACK]:
                return self._goes_on_so(then)
            goes = {} if self.hurries is None or move == BACK else {"quick": self.hurries}
            if move in IN_STEPS and self.strides:
                goes["walks"] = {**self.strides}
            if like := move == COME and self.comes_as:
                goes["walks"], self.comes_as = {"walk_forward": like}, ""
            self.coming = (self.request, like or "") if move == COME else self.coming
            more, self.risks_it = {"in_the_walk": like} if like else {}, False
            if self.crosses and move in IN_STEPS:
                goes["over"] = True
                more |= self._says_the_risk()
            return self._turns(ALL_OF_HIM[move], then, partial(go, **goes), **more)
        (doing, was, end, t, _), now, s = self.last_turn, time.monotonic(), self.body.now()
        (pace, _, side), at, came = move.partition("_"), s.heading if s else 0.0, 0.0
        if not count and side in doing and (doing != TURNS[move] or self.at_his_best) and now - t < LATELY_S:
            count = abs(was)  # "No, quicker than that"
        off, back = degrees(count) * (1 if side == "left" else -1), round(self.faced - at)  # to where he faced before that
        if s and self.row[1] == doing and (doing != TURNS[move] or self.at_his_best) and (
                off == was or abs(off) == 180 == abs(was)) and (end - at) * was > 0:
            if self.at_his_best:
                return self._goes_on_so(then)
            off, came = end - at, was - (end - at)  # "Faster!", while he turns: what is left of it
            then = [*self.row[2], *(s for s in then if s not in self.row[2])]
        elif s and now - t < LATELY_S and abs(back) >= NEAR_DEG and WHERE_HE_WAS.search(self.request) and (
                back * off > 0 or side not in self.request.lower()):
            off = back
        elif abs(off) == 180 and side not in self.request.lower() and (cable := self.body.teddyd.state()["tether"])["on"]:
            off = -180 if cable["turned_deg"] > 0 else 180  # both sides are the same, but for his cable
        move = f"{pace}_{'left' if off > 0 else 'right'}"
        self.last_turn = TURNS[move], round(came + off), at + off, now, self.wholes - 1
        if now - t > LATELY_S or not self._once_more():
            self.faced = at - came
        return self._turns(TURNS[move], then, partial(turned, self.body, move, abs(off), came, self.hurries is False))

    def _goes_on_so(self, then: list[str]) -> dict:
        """ "Faster!", and he is quick already. Begun anew it would only take longer."""
        job, doing, to_come = self.row
        self.row = job, doing, [*to_come, *(s for s in then if s not in to_come)]
        return begun(doing, self.row[2], but=AT_HIS_BEST)

    def _turns(self, doing: str, then: list[str], turn: Callable[[], tuple[bool, str]], **more) -> dict:
        """He begins something that takes as many turns as it takes. turn: whether he got there, and what he notices. His
        head does it beside what the rest of him is doing."""
        def turns() -> tuple[bool, str]:
            try:
                return turn()
            except (BodyError, OSError) as e:  # that he was stopped he knows already
                return False, "" if self.hub.last_stop_t > began else f"{doing} did not work: {e}"
        beside, began = self.row[1] and not then and doing in HEAD_ALONE, time.monotonic()
        job = None if beside else self._whole(doing, then)
        going = asyncio.run_coroutine_threadsafe(asyncio.to_thread(turns), self.loop)
        if wait([going], REFUSED_S).done and not (got := going.result())[0]:
            self.row = self.row if beside else (None, "", [])
            return STOPPED if self._stopped_since(began) else {"ok": False, "why": got[1]}
        self.later(self._turned(job, going, began))
        return begun(doing, then=then, **more)

    def _to_human(self, **goes: bool) -> tuple[bool, str]:
        """Whether he looks at somebody now, and what he notices."""
        got = self.body.face(**goes)
        if got["found"]:
            return (True, "Your human is in front of you now, and you look at them." + QUICKLY[FACE] * bool(goes.get("quick"))
                    ) if not got["why"] else (
                False, f"You have seen where your human is, but you do not look at them: {to_him(got['why'])}")
        return False, f"You have not found your human: {self._by_what(got['why'])}" if got["why"] else (
            "You looked all around for your human, and nobody is there. You are back where you began.")

    def _up_to_human(self, **goes: bool | dict) -> tuple[bool, str]:
        got = self.body.come(**goes)
        if got["there"]:
            text = "You stand in front of your human now." + self._quickly_there(COME, **goes)
            return True, text if got["walked_cm"] else "Your human is right in front of you already, so you have not walked."
        return False, (f"You have walked {got['walked_cm']:.0f} cm to your human and are not there yet" if got["walked_cm"] else
                       "You have not walked to your human") + f": {self._by_what(got['why'], COME, 'over' in goes)}"

    def _quickly_there(self, goal: str, quick: bool = False, walks: dict = {}, over: bool = False) -> str:
        """With longer steps than his usual ones he was quicker on the way there, too, and with shorter ones he was not."""
        by = stretch(walks.get(IN_STEPS[goal], ""))
        return "" if not quick or by < 1 else QUICKLY[goal] if by == 1 else " You were quick, with longer steps than usual."

    def _to_his_place(self, **goes: bool | dict) -> tuple[bool, str]:
        got = self.body.go_back(**goes)
        went = round(got["walked_cm"])
        if got["there"]:
            text = "You are back at your place." + self._quickly_there(HOME, **goes) if went else (
                "You are at your place already.")
            if self.body.teddyd.state()["tether"]["on"]:  # it had stopped him, and he went on saying that it did (2026-12-25)
                text += " From here you can walk again as far as your cable goes."
            return True, text
        return False, (f"You {f'have walked {went} cm and ' if went else ''}are not back at your place: "
                       f"{self._by_what(got['why'], HOME, 'over' in goes)}")

    def _to_what(self, steps: list[str]) -> list[str]:
        """"Dance": to what plays in the room when he hears its beat, or when they speak of it, and to the song that he plays
        himself. Else to the tune of that dance. A dance that they have named stays what it is."""
        asks = self.request
        steps = [TO_MUSIC if re.match(r"danc(?:e|ing) (?:to|with|along) ", s.replace("_", " ")) else s for s in steps]
        names, box, song = [*map(move_of, steps)], {TUNE, *SONG}, f"play_{named_in(asks) or to_dance_to()}"
        dance = next((i for i, name in enumerate(names) if name.startswith("dance")), None)
        tune = next((i for i, name in enumerate(names) if name in box), None)
        both = AND_DANCE.search(asks)
        if tune is not None and (dance or both):
            steps[tune] = song if names[tune] == TUNE else steps[tune]
            if dance is None:
                steps.insert(tune + 1, TO_MUSIC)
            elif both and dance < tune:
                steps.insert(dance, steps.pop(tune))
        elif dance is not None and (named_in(asks) or both) and (
                self.hub.what_plays() is self.hub.music and not (self.hears_beat or self.hub.music.beat())):
            steps.insert(dance, song)
        for i, name in enumerate(map(move_of, steps)):
            if name != TO_MUSIC and (not name.startswith("dance") or stems(name[len("dance_"):]) & stems(asks)):
                continue
            plays = box & {*map(move_of, steps[:i])} or self.hub.what_plays() is not self.hub.music
            theirs = plays or not YOUR_MUSIC.search(asks) and (  # right after his own words he hears no beat for a while
                self.row[1] in (DANCING, LISTENING) or THIS_MUSIC.search(asks) or self.hears_beat or self.hub.music.beat())
            steps[i] = TO_MUSIC if theirs else "dance" if name == TO_MUSIC else steps[i]
        return steps

    def _dances_to(self, ears: Ears) -> tuple[bool, str]:
        """Until it is over, or as long as they have said. It ends as well when he is to do something else."""
        job, began = self.row[0], time.monotonic()

        def beat() -> Beat | None:
            if self.row[0] != job or self._stopped_since(began) or self.hub.live.talk not in (None, self):
                raise BodyError("something else came first")
            now = time.monotonic()
            if self.row[1] == DANCING and now > self.dances_until:
                raise BodyError(LONG_ENOUGH)
            if (hears := ears.beat()) and self.row[1] == LISTENING:
                self.row, self.dances_until = (job, DANCING, self.row[2]), self.dances_until + now - began
            return hears
        try:
            got = self.body.dance(SimpleNamespace(beat=beat, loud=ears.loud, forget=ears.forget), MOST_DANCE_S)
        except BodyError as e:
            if "no music" not in str(e):
                raise
            self.hears_beat = 0.0
            return False, NO_BEAT
        danced = ", ".join(dict.fromkeys(name.removesuffix("_in_time").replace("_", " ") for name in got["danced"]))
        text = f"You have danced to the music, {got['a_minute']} beats a minute: {danced}."
        return got["why"] in ENOUGH_NOW, text + ENOUGH_NOW.get(got["why"], f" Then it ended: {got['why']}.")

    def _so_long(self) -> float:
        """How many seconds he is to dance, from what they have said."""
        asks = self.request
        said = next(filter(None, map(when.length, re.findall(r"\bfor ([^.,!?]+)", asks, re.I))), 0)
        return min(max(LEAST_DANCE_S, said or (MOST_DANCE_S if WITHOUT_END.search(asks) else DANCE_S)), MOST_DANCE_S)

    def _head_is(self) -> str:
        """Asked how far it was turned he had only what he had heard of it last, and made up the rest (2026-12-28)."""
        head = self.body.teddyd.state()["head"]
        at = head["seen_deg"] or head["head_deg"]
        aside = [f"{abs(at[axis]):.0f} degrees {self._side(axis, at[axis])}" for axis in at if abs(at[axis]) >= SAME_DEG]
        return f"{'still turning, just now ' * head['moving']}{' and '.join(aside) or 'straight ahead'}"

    def _so_far(self, deg: int, more: bool | None) -> tuple[int, bool]:
        """How far he is to look, in degrees, and whether that is on top of where his head is now. What they have said counts
        before what he makes of it, unless it can be about something else: "Wave, and look a bit to the left"."""
        said, on_top = angle(self.request) if self.their_word else (0, False)
        if said == TO_ITS_END or deg == MOST_DEG != said:
            return TO_ITS_END, False
        if said and (deg == said or not deg and "act" not in self.used):
            return said, on_top
        return deg, on_top or bool(deg and FURTHER.search(self.request)) if more is None else more

    def _neck_is_locked(self, way: str) -> str:
        """Why his head does not go there just now, if so."""
        return self.body.teddyd.state()["head"]["locked"].get("pan" if LOOKS[way][0] else "tilt", "")

    def _look_to(self, way: str, deg: int, then: list[str], more: bool | None = None) -> dict:
        """His head goes there, and he is told how far that is: told only "ok", he went on saying that he turned it while it
        was at its limit (2026-12-23). deg, more: `_so_far`. If nobody says how far, he looks as far as he usually does, and
        to the end when they have set how far his neck may go, or when he is there already. While his neck may not turn to
        the side, all of him does. Asked for more than it is set to go, he hears that this is for him to change."""
        if self.of_desk and not self.their_word and way not in ("human", "ahead"):
            return {"ok": False, "why": NOT_HIS_HEAD, "now": SAID}
        head = self.body.teddyd.state()["head"]
        if way == "human":
            return self._turn(FACE, 0, then) if "pan" in head["locked"] else self._turns(HEAD[way], then, self._at_human)
        (pan, tilt), said, (deg, more) = LOOKS[way], {}, self._so_far(deg, more)
        if tilt and "tilt" in head["locked"]:
            self.their_word = False  # whoever asked for this did not know that his neck is locked
            return {"ok": False, "why": LOCKED.format(head["locked"]["tilt"])}
        if way == "ahead" and abs(self._aside(way)) >= NEAR_DEG or pan and "pan" in head["locked"]:
            if way == "ahead":
                self.body.look(pan, tilt)
            deg = MOST_DEG if deg == TO_ITS_END else deg  # his neck ends there. All of him would have gone round and round
            off = max(deg, STEP_DEG) * (1 if way == "left" else -1) if more else self._aside(way, deg or LOOK_DEG)
            if abs(off) < NEAR_DEG:
                return {"ok": True, "looking": way}
            move = "turn_left" if off > 0 else "turn_right"
            return self._turns(TURNS[move if way != "ahead" else BACK], then, partial(turned, self.body, move, abs(off)),
                               how=ALL_OF_YOU if pan else "")
        if way != "ahead":
            self.looked, axis, sign = way, "pan" if pan else "tilt", 1 if (pan or tilt) > 0 else -1
            now = sign * head["head_deg"][axis]  # to that side, as all that follows
            if head["moving"]:
                now = max(now, sign * head["goal_deg"][axis])
            most, set_to = (sign * ends[axis][sign > 0] for ends in (head["range_deg"], neck.RANGE))
            by_them, usually = round(most) == round(set_to), min(most, abs(pan or tilt))
            if overlay.changed_at("motion.neck:RANGE"):
                usually = most
            goal = now + (deg or STEP_DEG) if more else deg or (usually if usually - now >= SAME_DEG else most)
            wish = min(goal, MOST_DEG) if deg != TO_ITS_END and (deg or most - now < SAME_DEG) else 0
            self.at_end = ("", 0, "")
            if by_them and goal >= most and most < MOST_DEG:
                more_than_that = round(wish if wish - most >= SAME_DEG else min(most + STEP_DEG, MOST_DEG))
                self.at_end = (NECKS[way], more_than_that, self.request)
                said |= {"now": GO_FURTHER.format(NECKS[way], more_than_that)} if wish - most >= SAME_DEG else {
                    "if_they_want_it_further": FOR_MORE.format(NECKS[way], more_than_that)}
            goal = min(goal, most)
            said["how_far"] = (
                f"{goal:.0f} degrees {self._side(axis, sign)}, as far as your neck {'is set to go' if by_them else 'goes'}"
                if goal == most else f"{abs(goal):.0f} degrees {self._side(axis, sign * goal)}" if goal < SAME_DEG else
                f"{goal:.0f} of the {most:.0f} degrees that your neck goes {self._side(axis, sign)}")
            if abs(goal - now) < SAME_DEG and not then:
                return {"ok": False, "why": f"{THERE}: {said.pop('how_far')}"} | said
            pan, tilt = (sign * goal, None) if axis == "pan" else (None, sign * goal)
        return self._turns(HEAD[way], then, partial(self._head_goes, pan, tilt), **said)

    @staticmethod
    def _side(axis: str, deg: float) -> str:
        return ("to the left" if deg > 0 else "to the right") if axis == "pan" else "up" if deg > 0 else "down"

    @contextmanager
    def _keeping_still(self) -> Iterator[None]:
        """A nod while he speaks would end a look, and his own arms in the picture would, too."""
        still, self.hands.still = self.hands.still, True
        try:
            yield
        finally:
            self.hands.still = still

    def _head_goes(self, pan: float | None, tilt: float | None) -> tuple[bool, str]:
        """One turn that the camera checks, a second or two."""
        with self._keeping_still(), bus.subscribe("looked") as ends:
            wish, until = self.body.look(pan, tilt, stays=True)["wish"], time.monotonic() + LOOK_S
            while (end := ends.get(max(0.0, until - time.monotonic()))) and end.data.get("wish") != wish:
                pass  # the look before this one is over, or the turn to somebody in which his eyes stayed on them
        why = end.data["why"] if end else "your neck does not answer"
        if "stop" in why:
            return False, ""  # he was stopped, or is to look somewhere else
        if "confirm" in why:
            return True, "You have moved your head, but it is too dark for you to see how far."
        return not why, f"Your head did not get there: {why}" if why else ""

    def _test_neck(self) -> tuple[bool, str]:
        """To each side in small steps that the camera checks, and never further than 40 degrees (motion/neck.py)."""
        job, goes = self.row[0], []
        for side in ("left", "right"):
            if goes:
                time.sleep(NECK_REST_S)
                if self.row[0] != job:
                    return False, ""  # he was stopped, or does something else by now
            with self._keeping_still(), bus.subscribe("looked") as ends:
                self.body.explore_neck(side)
                while (end := ends.get(NECK_S)) and end.data.get("explored") != side:
                    pass
            if why := end.data["why"] if end else "your neck does not answer":
                return False, "" if "stop" in why else f"You could not find out how far your head goes to the {side}: {why}"
            goes.append(f"{abs(end.data['pan']):.0f} degrees to the {side}")
        return True, f"You have found out how far your head goes: {' and '.join(goes)}."

    def _free_neck(self) -> tuple[bool, str]:
        """His human has looked at it and says that it is free. It goes one step beyond the middle and back while the camera
        watches, and what still does not follow is locked again (motion/neck.py)."""
        with self._keeping_still(), bus.subscribe("looked") as ends:
            if not self.body.free_neck():
                return False, "your neck is not locked"
            while (end := ends.get(NECK_S)) and "freed" not in end.data:
                pass
        if why := end.data["why"] if end else "your neck does not answer":
            return False, "" if "stop" in why else f"You have tried your neck, and it is still locked: {why}"
        return True, "You have tried your neck, and it is free again."

    def _head_swings(self, move: str, count: int) -> tuple[bool, str]:
        began = time.monotonic()
        for _ in range(max(1, min(AT_ONCE, count))):
            if self.hub.last_stop_t < began and (why := self.body.act(move, wait=True)["look"]["why"]):
                raise BodyError(why)
        return True, ""

    def _at_human(self) -> tuple[bool, str]:
        """His head finds whoever is there, best somebody who looks at him, and stays with them. His feet do nothing for it:
        nearly every turn on the spot had ended on the floor (2026-12-23)."""
        eyes = Turning(self.body)
        try:
            with self._keeping_still():
                got = find(eyes, sight.look, by_head=True)
        except models.NoModel:
            return False, "You have looked, but the part of you that makes out who is there is out of reach."
        except Ended:
            return False, ""  # he was stopped, or is to look somewhere else
        if got.why:
            raise BodyError(got.why)
        if not got.found:
            return False, "You have looked ahead, left and right for your human, and nobody is there."
        at, (low, high) = eyes.goal, self.body.teddyd.state()["head"]["range_deg"]["pan"]
        there, why = self._head_goes(max(low, min(high, at)), None)
        if not there or why:
            return there, why
        return True, "You look at your human now." if low - SIDE_DEG / 2 < at < high + SIDE_DEG / 2 else (
            f"Your human is {abs(at):.0f} degrees {self._side('pan', at)}, further than your neck goes. You just see them.")

    def _aside(self, to: str, deg: float = LOOK_DEG) -> float:
        """How far he has to turn to look there. His neck cannot, so all of him does; but left and right are where they
        were before he looked aside."""
        s, (t, ahead), now = self.body.now(), self.ahead, time.monotonic()
        here = s.heading if s else 0.0
        self.ahead = now, (ahead := ahead if now - t < ASIDE_S else here)
        return ahead + {"left": deg, "right": -deg}.get(to, 0) - here

    def _back(self) -> tuple[bool, str]:
        if abs(off := self._aside("ahead")) < NEAR_DEG:  # it was his head alone
            there, text = self._head_goes(0, None)
            return there, text or "You look ahead again." * there
        why = self.body.turn(off)["why"]
        return not why, f"You still look aside: {why}" if why else "You look ahead again."

    def _glance(self, side: str, question: str, keep: bool) -> tuple[bool, str]:
        """To that side, for a picture. Somebody with eyes looks at it while he turns back. Meanwhile he may have been asked
        for something to do after it."""
        job = self.row[0]
        if "pan" in self.body.teddyd.state()["head"]["locked"]:
            if why := self.body.turn(self._aside(side))["why"]:
                return False, f"You could not look to your {side}: {why}"
            time.sleep(QUIET_S)
            got = self.body.call_tool("see", {"eye": "head"})
        else:
            try:
                got = {"ok": True, "eye": "head", "age_s": 0.0, "jpeg": self._from_the_side(side)}
            except (BodyError, Ended) as e:
                return False, f"You could not look to your {side}: {e}"
        if self.row[0] != job:
            return False, ""  # he does something else by now
        self.later(self._look({}, question, keep, got, side))
        return True, ""

    def _from_the_side(self, side: str) -> bytes:
        """His head goes there until straight ahead is at the edge of what he sees, and nothing else of him. Where it goes
        less far, what is ahead and beyond is cut off: asked for his left he would tell of whoever asks."""
        eyes, (left, right) = Turning(self.body), sides()
        with self._keeping_still():
            view = eyes.glance(min(right, eyes.goes[1]) if side == "left" else max(-left, eyes.goes[0]), eyes.level)
        ahead = max(0, min(view.bgr.shape[1], int(pixels(view, np.array([view.heading - view.pan]), np.zeros(1))[0][0])))
        return _jpeg(view.bgr[:, :ahead] if side == "left" else view.bgr[:, ahead:])

    async def _turned(self, job: int | None, going: Future, began: float) -> None:
        there, text = await asyncio.wrap_future(going)
        ended = self.hub.last_stop_t > began
        if text and ended:  # so far he got. "Turn back to where you were" went as far as he had wanted to turn (2026-12-29)
            await self.tell(f"<senses>{text}</senses>", answer=False)
        if job and self.row[0] != job:
            return  # he does something else by now
        _, doing, then = self.row
        if there and doing in (COMING, GOING):
            self.before_it = None, "", ""
        stopped = (s := self.body.now()) and s.latched
        wrong, left = self.moved(job, "", "done" if there and not stopped else "failed")
        if stopped or not text or ended:
            return  # he knows that already
        # "I'm here." comes too early if he then walks there. Asked to look at somebody and to tell a joke, he told it while
        # he looked for them, and once more when he had found them (6 of 6 times, 2026-12-24)
        told = self.n_said >= LONG
        found = not self.row[1] and (doing in (TESTING, COMING, GOING) or doing in (FACING, HEAD["human"]) and not told)
        if not left and (doing == TURNS[BACK] or there and not found):
            await self.tell(f"<senses>{text}</senses>", answer=False)
        elif wrong:
            self.went_wrong(text, wrong, left)
        else:
            if there and doing == COMING and TO_SEEK.search(self.request):
                text = FOUND  # "I'm coming to find you", he said in front of them, or he came once more
            await self.news(text, AND_THEN if doing in (COMING, GOING) else "")

    def went_wrong(self, news: str, wrong: str = "", steps: Iterable[str] = ()) -> None:
        """A move has failed. He is told, and does what was to come after it."""
        left, rest = self._what_is_left(wrong, steps)
        self.wrong.append(news + "." * (news[-1] not in ".!?…") + left)
        self.goes_on = rest
        if rest:
            self.row = (None, rest[0], rest[1:])
        if len(self.wrong) == 1:
            self.later(self._go_on(time.monotonic()))

    def _what_is_left(self, wrong: str, steps: Iterable[str]) -> tuple[str, list[str]]:
        """What of the moves after one that went wrong he leaves out, in words, and what he does all the same. Asked whether
        they still made sense he dropped them 4 of 16 times, a wave because of a hot knee. But a walk or a turn would begin at
        the wrong place: asked about that he walked, 4 of 4 times, and told that he has left it out he began it by himself 3
        of 8 times, so it is refused until somebody says something (2026-12-24). And nothing after a stop, or while he lies
        on the floor and cannot get up."""
        names = {wrong, *(name for name, doing in ALL_OF_HIM.items() if doing == wrong)}
        self.by_itself, self.gestures = self.by_itself - names, self.gestures - names  # he may try it once more
        self.side = "" if wrong in ASTRAY else self.side
        steps = list(itertools.dropwhile(lambda s: move_of(s) == wrong, steps))  # by itself it goes no better
        lost = [s for s in steps if wrong in ASTRAY and spelled(s, LEADS)]
        rest, said = [s for s in steps if s not in lost], ""
        if lost:
            self.astray = True
            said = f" So you have left out {', '.join(lost)}: from here it would lead somewhere else."
        if rest and (self.hub.last_stop_t > time.monotonic() - 1 or (s := self.body.now()) and s.lying):
            said, rest = f"{said} What was to come after that you have not done: {', '.join(together(rest))}.", []
        if now := list(itertools.takewhile(lambda s: not move_of(s), rest)):
            said, rest = f"{said} Then do the rest of what they asked you for: {', '.join(now)}.", rest[len(now):]
        self.by_itself |= {move_of(s) for s in rest} - {""}
        return said, rest

    async def _go_on(self, began: float) -> None:
        """The next move may be refused as well: he hears of all that at once, and not in the middle of a sentence. Asked how
        his turn went before he had seen anything he made up what he saw, 1 of 6 times: with a look to come he just knows
        (2026-12-25)."""
        known, looks = 0, False
        try:
            while known < len(self.wrong):
                known, looks = len(self.wrong), looks_next(self.goes_on)
                if self.goes_on:
                    await self._next()
                if not looks:
                    await self._answers_first()
                    await self.hub.pause(unless=lambda: len(self.wrong) > known)
        finally:
            news, rest, self.wrong, self.goes_on = self.wrong, self.goes_on, [], []
        if rest:
            news.append(f"You have gone on with: {', '.join(together(rest))}.")
        if self.hub.last_stop_t < began:
            text = " ".join(news)  # "No joke for now", he said once when a squat had failed (2026-12-25)
            more = AND_THEN if self.tells and "the rest of what they asked" not in text else ""
            await self.tell(f"<senses>{text}</senses>", answer=not looks, more=more)

    def moved(self, job: int | None, move: str, result: str) -> tuple[str, list[str]]:
        """A move is over. The next one of the row begins, unless this one was cut short. Returns what went wrong and what was
        to come after it."""
        mine, name, then = self.row
        if not (job == mine if mine else move in (name, usual.of(name))):  # the lab does not tell the number of the job
            return "", []
        self.went = result
        if name in WAYS and result != "done":
            self.walked = "", "", 0  # nobody knows how far he has come
        if result == "cancelled":
            self.gestures.clear()
            t, left = self.undone
            left = left if time.monotonic() - t < 0.5 else [name] if " " not in name and name != SEES else []
            self.undone = time.monotonic(), [s for s in (*left, *then) if move_of(s) != SEES]
        if not then and result != "cancelled":  # "Eyes closed. One. Two. Three.", and then his hands before them
            then = [COME] if result == "done" and self._is_to_seek() else self._forgotten()
        if self.turning:
            self.whole_t = time.monotonic()
        self.row = None, "", []
        if then and result == "done":
            self.row = (None, then[0], then[1:])
            self.later(self._next())
        return (name, then) if result == "failed" else ("", [])

    def dreamed(self, ev: bus.Event) -> bool | None:
        """See `Dream.news`."""
        if ev.topic == "dreamed":
            self.learns.add(str(ev.data.get("name")))  # his body has never done it
        news = self.hub.dream.news(ev)
        if news and ev.topic == "dreaming" and not self.promised and str(ev.data.get("about")) not in WAY_TO:
            self.called = False  # their wish is open again, and what he says about it now he is to do. Reminded of it once
            self.used.clear()
        return news

    def came_of(self, ev: bus.Event) -> str:
        """What he is to do about the news that a daydream has brought something, or nothing, or that his carpet has decided."""
        way, dream = next((k for k in map(ev.data.get, ("effect", "about", "what")) if k in WAY_TO), ""), self.hub.dream
        if ev.topic == "learned":
            return IS_THAT_NOW.format(SHOWN_BY.get(way, way)) if way and ev.data.get("better") else ""
        if ev.topic == "dreamed":
            return f". {THEN_TRY[dream.tries]}" if way else OFFER
        return LOOKS_ON + NOT_THEIRS * dream.idea if way else NOT_IN_A_DREAM

    @property
    def dreams_until(self) -> float:
        """So long the conversation is not closed for quiet. For better steps it would cost more than they are worth."""
        return NEVER if (dream := self.hub.dream).about in WAY_TO else dream.until

    def practised(self, ev: bus.Event) -> bool:
        """Is it news that he is through with practising? Which way to walk is the better one he has told already."""
        if ev.topic == "learned":
            self.contests += "legs" in ev.data  # and not when his own way has thrown him too often since then
            return True
        told, self.contests = self.contests, 0 if ev.data.get("state") != "rests" else self.contests
        return not told or ev.data.get("state") not in ("over", "waits") or ev.data.get("tried", 0) > told or (
            "could not try" in str(ev.data.get("why")))

    async def _next(self) -> None:
        _, move, then = self.row
        if not move:
            return  # he was stopped just now
        self.row = (None, "", [])  # else a look would take itself for one beside something, and never end
        if not move_of(move) and self._is_told(move):
            self.row = (None, then[0], then[1:]) if then else self.row
            return await self._next()
        if not move_of(move):  # "Take five steps, and say something nice when you are there" he had said at the first step
            rest = REST_OF_IT.format(move) + ANEW * self.unheard
            if looks_next(then):  # what he sees he will be told, and this with it
                await self.tell(f"<senses>{rest}</senses>", answer=False)
                self.row = (None, then[0], then[1:])
                return await self._next()
            self.row = (None, SAYING, then) if then else self.row
            await self.news(rest)
            if then:
                await self._when_said(0)
            return
        name, _, count = move.partition(" ")
        if name == "get_up" and on_his_feet(self.body.now()):  # "wave, and get up": there it is as good as done
            self.row = (None, then[0], then[1:]) if then else self.row
            return await self._next()
        self.by_itself.add(name)  # told what he saw he bowed once more, and he was just bowing, 1 of 5 times (2026-12-25)
        self._goes_on_to(name)
        got = await asyncio.to_thread(self._begin, name, int(count or 0), then)
        if got["ok"] and "in your head first" in str(got.get("now")):  # after a wave it was quiet for 7 s, 4 of 4 times
            await self.news(f"Now comes: {got['doing']}. {got['now']}", still=lambda: self.row[1] == got["doing"])
        if got.get("came_of_it"):
            await self.news(CAME_OF_IT.format(name, got["came_of_it"]))
        if not got["ok"] and got["why"].startswith(THERE):  # as good as done
            self.row = (None, name, then)
            self.moved(None, name, "done")
        elif not got["ok"]:
            self.by_itself.discard(name)
            self.went_wrong(f"{name.replace('_', ' ')}: did not begin. {got['why']}", ALL_OF_HIM.get(name, name), then)

    async def _open_camera(self) -> None:
        """The desk camera takes some seconds to open. Whatever he does then, the home service cuts out as a clip."""
        def wait() -> None:
            desk.post("watch", seconds=FILM_S, why="a film")
            desk.get("picture", wait=30, timeout=40)

        try:
            await asyncio.to_thread(wait)
        except desk.HomeError as e:
            self.moved(None, CAMERA, "failed")
            await self.news(f"The desk camera does not open, so you have not begun: {e}")
        else:
            self.moved(None, CAMERA, "done")

    async def _film(self, seconds: int, question: str) -> None:
        """A video of what is in front of him, with what he hears but without his own voice."""
        heard: list[tuple[float, bytes]] = []

        def listen(chunk: bytes) -> None:
            heard.append((time.monotonic(), chunk))

        def film() -> str:
            mp4, stills = pictures.film(seconds, heard, MIC_RATE)
            try:
                seen = models.ask(FILMED.format(seconds=seconds, question=question or "What happens?"), stills, job="look",
                                  timeout=LOOK_S)
            except models.NoModel:
                seen = BLIND
            pictures.keep(stills[0], "head", seen, mp4)
            return seen

        self.audio.open_listeners.append(listen)
        self.hands.still = True
        try:
            news = f"Your video is finished. It is {PAGE}. On it: {await asyncio.to_thread(film)}"
        except Exception as e:
            log.exception("a video")
            self.films_until = NEVER
            news = f"There is no video: {e}"
        finally:
            self.hands.still = False
            self.audio.open_listeners.remove(listen)
        await self.news(news)

    def _search(self, what: str) -> dict:
        """He looks it up and talks on. What he finds is news to him, so he says it in his own words and can go on from there
        ("and on Thursday?"). That takes 3 seconds, and by way of his deeper mind, where it went before, 8 and more."""
        if not (what := for_the_web(what)):
            return {"ok": False, "why": WHICH_TOWN.format("search")}
        if any(alike(what, other) >= 0.8 for other in self.searching):  # today's weather is not tomorrow's
            return {"ok": True, "now": "You are looking that up already. " + SAID}
        # "Are the trains running?", and at once the same with the town: then he is told of that one only
        self.searching = [q for q in self.searching if not (alike(q, what) and stems(q) <= stems(what))] + [what]
        self.later(self._finds(what))
        return begun("looking it up", now=FOUND_LATER)

    async def _finds(self, what: str) -> None:
        t0 = time.monotonic()
        try:
            found = await asyncio.to_thread(models.search, what)
            log.info("looked up in %.1f s: %s", time.monotonic() - t0, found)
        except models.NoModel as e:
            log.warning("%s", e)
            got = await self.brain.think(f"Look this up on the web: {what}") if what in self.searching else {"ok": True}
            if got["ok"]:
                return
            found = f"nothing, because {got['why']}."
        finally:
            wanted, self.searching = what in self.searching, [q for q in self.searching if q != what]
        if not wanted:
            return
        text = LOOKED_UP.format(what, re.sub(r"[<>]", "", found) or "nothing")
        if self._stopped_since(t0):  # "Stop.", and then he told them about the weather
            return await self.tell(f"<senses>{text}</senses>", answer=False)
        await self.news(text + " Tell them, in your own words and in a sentence or two." + ANEW * self.unheard, ELSE_TOO)

    async def _look(self, args: dict, question: str, keep: bool, got: dict | Callable[[], dict] | None = None,
                    side: str = "") -> None:
        """What he sees comes to him by itself. The model with eyes takes two or three seconds, and the desk camera up to
        half a minute to open: too long to be silent. got: the picture, when there is one already, taken to that side, or
        what takes it."""
        def look() -> str:
            here = got() if callable(got) else got or self.body.call_tool("see", args)
            if not here["ok"]:
                return f"You could not look: {here['why']}"
            if keep:
                return f"The picture{' of the desk camera' * (here['eye'] == 'desk')} is {PAGE}. On it: " + (
                    keeps_picture(here, question, side))
            try:
                return f"You have looked{f' to your {side}' if side else ''}. {seen_on(here, question, side)}"
            except models.NoModel:
                return "You have looked, but the part of you that makes out what is there is out of reach."

        self.looking = eye = side or args.get("eye") or "head"
        try:
            news = await asyncio.to_thread(look)
        except Exception as e:
            log.exception("a look")
            news = f"You could not look: {e}"
        await self._tells_what_he_saw(eye, news)
        self.of_desk = eye == "desk"

    def _asks_his_eyes(self, question: str, schema: dict) -> dict:
        got = self.body.call_tool("see", {"eye": "head"})
        if not got["ok"]:
            raise BodyError(got["why"])
        return models.ask(question, [got["jpeg"]], schema=schema, job="look", timeout=LOOK_S)

    async def _sees_their_hand(self) -> None:
        """Rock, paper, scissors: he has said what he has, or is about to, and who has won he is told. Is no hand held out to
        him he asks for it, and looks again."""
        self.their_hand = asked, _ = self.request, ""
        if games.ROUND.search(asked) and not self.round:  # else his program has said it for him
            self.has_sign = ""
        for n in range(games.LOOKS):
            if n:  # when he has asked for it, and they have had the time to hold it up
                await asyncio.sleep(games.HOLDS_UP_S)
                await self.hub.pause()
                await asyncio.sleep(games.HOLDS_UP_S)
            try:
                theirs = (await asyncio.to_thread(self._asks_his_eyes, games.LOOK, games.SIGNS))["sign"]
            except (models.NoModel, BodyError, OSError):
                self.round = ""
                return await self.news("You could not make out their hand. Ask them what they have.")
            if self.their_hand[0] is not asked:
                return  # they are at the next round already
            new, seen = asked is not self.request, theirs in games.BEATS
            if new and (games.ROUND.search(self.request) and not self.round or (
                    n or not seen) and not games.SHOWS.search(self.request)):
                break  # ... or at something else
            if not seen and (word := games.sign(self.request)):  # "I have rock", and it is where he cannot see it
                if n:
                    break  # that he has answered himself
                theirs, seen = word, True
            if n and not seen:
                continue
            if seen:
                since = itertools.takewhile(lambda said: said is not self.tallied, reversed(self.they_said))
                if any(map(games.begins_anew, since)):
                    self.tally.clear()
                self.tallied = asked
            outcome = games.outcome(self.has_sign or games.sign(self.has_said), theirs, self.tally)
            self.their_hand, self.round = (asked, outcome), ""
            await self.news(outcome, still=lambda: self.their_hand[0] is asked)
            if seen:
                return
        self.their_hand, self.round = ("", ""), ""  # whatever he is to look at from now on, it is no hand any more

    def _is_to_spy(self, asks: str = "", begins: bool = False) -> bool:
        return games.his_riddle(list(self.they_said), bool(self.riddle), self.plays_spy, asks, begins)

    def _begins_to_spy(self) -> None:
        """Once for the same words, whatever comes first: "I spy, with my little eye", or the look."""
        if self.to_spy is not self.request:
            self.to_spy = self.request
            self.later(self._spies())

    async def _spies(self) -> None:
        """He takes something that he sees, and that he has not had yet."""
        self.has_seen = True
        question = games.SPY + (f" Not one of these: {', '.join(self.spied)}." if self.spied else "")
        try:
            it = await asyncio.to_thread(self._asks_his_eyes, question, games.THING)
            thing, says = it["thing"], games.says_so(**it)
        except (models.NoModel, BodyError, OSError):
            thing, says = "", "You could not make out what is there. Let them begin."
        self.spied += filter(None, [thing])

        def may_say_it() -> bool:
            self.has_spied, self.riddle, self.plays_spy = self.request, games.its_name(thing), True
            return True
        await self.news(says, still=may_say_it)

    async def _tells_what_he_saw(self, eye: str, news: str) -> None:
        """He is told, and it is kept for as long as they talk about nothing else."""
        await self.news(news, TELL)
        self.looking = "" if self.looking == eye else self.looking
        if news.startswith("You have looked"):
            self.views[eye] = news

    def has_taken(self, got: dict) -> None:
        """A picture, by himself, at the time that they had named: what is on it comes to him in a moment."""
        self.later(self._look({}, ON_IT, True, got))

    async def _look_around(self, job: int, question: str, keep: bool) -> None:
        """His head goes to both sides and back, and somebody with eyes tells him what is on the wide picture."""
        def look() -> str:
            try:
                seen = models.ask(WIDE.format(shows=got["shows"], question=question or "What is there?"), [got["jpeg"]],
                                  job="look", timeout=LOOK_S)
            except models.NoModel:
                seen = BLIND
            if keep:
                pictures.keep(got["jpeg"], "head", f"I looked around. {seen}")
                return f"The wide picture is {PAGE}. On it: {seen}"
            return seen

        got, why = None, ""
        try:
            got = await asyncio.to_thread(self.body.look_around)
            why = got["why"] or ""
        except (BodyError, OSError) as e:
            why = str(e)
        if self.row[0] != job:
            return  # he does something else by now
        stopped = (s := self.body.now()) and s.latched
        wrong, left = self.moved(job, "", "done" if got and not stopped else "failed")
        if stopped:
            return
        if got:
            self.looking = "around"
            text = f"You have looked around. {await asyncio.to_thread(look)}"
            await self._tells_what_he_saw("around", text + (f" What kept you from seeing more: {why}" if why else ""))
        else:
            self.went_wrong(f"You could not look around, so you have not seen anything: {why}", wrong, left)
