"""Somebody shows him a move with their hands (abilities/teaching.py): what they say about it, and what his voice is told of it.
Left to itself it called for a second lesson in the middle of the first, stopped the lesson for good when they wanted to begin
anew, 2 of 3 times, and gave their name for the move to another one, 2 of 7 times (2027-01-01)."""

import difflib
import re

_I_WILL = (r"(?:let me|i|i['’](?:ll|m going to|d like to)|(?:can|may|could|shall) i)(?: (?!not\b|never\b)\w+){0,3}?"
           r" (?:show|teach) you")
# "I'll show you a move." "Alright. Go ahead.", and his arms were as stiff as before, 1 of 5 times
TEACHES = re.compile(rf"\b(?:{_I_WILL}(?:(?: \w+){{0,3}}? (?:move|wave|gesture|greeting|salute)"
                     r"|(?<=teach you) (?:another|one more|something))|i(?:['’]ll| will)? move your arms?\b.*\b(?:remember"
                     r"|learn|repeat)|learn (?:this|that|it|something|(?:\w+ ){0,3}(?:move|wave|gesture|greeting|salute|one))"
                     r" from me)\b|^\W*(?:(?:teddy|tony|now|and|so|please|okay|(?:can|could|will|would) you|i want you to)\W+)*"
                     r"learn (?:this|that)(?: (?:one|move|wave|gesture))?\W*$", re.I)
# ... or "Learn this." "I'll be still. Move my arms as you like.", 1 of 2 times. But "Take my arm.", because it is slippery, and
# "My arms are free.", when they ask whether they are stuck
LEARNS = re.compile(r"\b(?:learn|teach|remember|repeat|show you|i(?:['’]ll| \w+)? (?:move|take|guide|hold) your (?:\w+ )?arms?"
                    r"|(?:new|another|own|more) (?:move|wave|gesture|greeting|salute))\b", re.I)
ARMS_FREE = re.compile(r"\bmy arms? (?:are|is) (?:all )?(?:loose|limp|free|ready|yours)\b"
                       r"|(?:(?:^|[.!?,;:])\s*|\b(?:now|just|ahead and|then|you (?:can|may))\s+)"
                       r"(?:move|hold|take|guide|lift|raise) my (?:(?:left|right) )?arms?\b", re.I)
MY_ARMS = re.compile(r"(?:^|[.!?])\W*my (?:(?:left|right) )?arms?\b", re.I)  # "My a...", and then the same from his program
LET_THEM = ("<senses>You do not notice yet where anybody moves your arms. If they want to show you a move with their hands, "
            "that is `ability` with `learn_move`, now and without a word. If not, end your turn without a word.</senses>")
# "I move your arm, and you remember it.", while they did: he called for it once more, and his arms would have become stiff in
# their hands, 1 of 7 times
STILL_IN_IT, LESSON_S = "You are at that already, and go on with it. End your turn without a word.", 90
# Told that he is in the middle of a move which goes on while he talks, he took "No, wrong." for the end of it, and stopped
SHOWN = ("<senses>They hold your arms and show you a move. Your arms are loose, and you feel where they go. That goes on while "
         "you talk, and when they begin anew, so do you, by yourself.</senses>")
ANEW_S = 5  # so long after it has begun anew, whatever they say of it is about the same beginning
# "Let me show you another one." That was learned in the place of the one before it, which was a good one, 2 of 3 times
# (2027-01-02)
ANOTHER = re.compile(rf"\b(?:{_I_WILL} (?:\w+ )??(?:another|one more|(?:a|the) (?:new|different|second|third|next)"
                     r"|something (?:else|new|different))|(?:i have|i['’]ve got|here(?:['’]s| is| comes)) (?:another|one more))"
                     r"\b(?! time\b)", re.I)
AFTER_ONE_S = 600  # so long after a lesson that is about moves
CORRECTS = re.compile(r"\b(?:correct|fix|redo|replace|instead|better(?! one)|properly|the right way|right this time)\b", re.I)

_ANEW = r"(?:over(?! t?here\b)|anew|again|once more|one more time|from (?:scratch|the (?:beginning|start|top)(?! (?:to|of)\b)))"
_I_DO = r"(?:let me|let['’]?s|let us|i['’]ll|i will|i want to|i have to|i need to|i['’]d like to)"
OVER_AGAIN = re.compile(rf"\b(?:start|begin)(?:ing)? (?:(?:it|this|that|all|right|the \w+) ){{0,2}}{_ANEW}"
                        rf"|\b{_I_DO} (?:\w+ ){{0,2}}?(?:show|try|redo|repeat|do)\b.*\b{_ANEW}"
                        rf"|\b(?:i|may i|can i|shall i) (?:\w+ )?show you\b.*\b{_ANEW}", re.I)
_OH = r"^(?:(?:no|nope|oh|oops|ah|sorry|well|okay|teddy|tony|wait|hm+|ugh|argh) )*"
WRONG = re.compile(_OH + r"(?:(?:(?:that|this|it)(?:['’]s| is| was)? )?(?:(?:all|just|completely|totally|still) )?wrong"
                   r"(?: arm)?"
                   r"|(?:that|this|it)(?:['’]s| is| was)? not (?:quite |really )?(?:right|it|correct|how it goes)"
                   r"|(?:that|this|it) (?:is|was)n['’]?t (?:quite |really )?(?:right|it|correct|how it goes)"
                   r"|not (?:right|like (?:that|this))|scratch that|i (?:did|got) (?:it|that|this) (?:all )?wrong"
                   r"|i (?:messed|screwed) (?:it |that |this )?up)$", re.I)
NO_AGAIN = re.compile(r"\b(?:no|sorry|oops|wrong)\W+(?:and |now |so )?(?:again|once more|one more time)\W*(?:$|[.!?,])"
                      r"|\b(?:again|once more|one more time)\W+(?:all )?from the (?:start|top)\b(?! (?:to|of|down)\b)"
                      r"|(?:^|[.!?,]|\bagain|\bmore|\btime|\bnow|\ball|\band)\W*from (?:scratch|the (?:very )?beginning)\b",
                      re.I)
NOT_NOW = re.compile(r"\b(?:not|never|no need|without|cannot|later|tomorrow|next time|another day)\b|n['’]t\b", re.I)

# "What do you call that?" "What would you call it?" "The duck wave. It seems to fit.", and it stayed "shown 1", 2 of 2 times
NAME_IT = re.compile(r"\b(?:call|names?|no idea|(?:do not|don['’]?t) (?:know|mind|care)|you (?:choose|pick|decide|say)"
                     r"|up to you|whatever|anything|surprise me)\b", re.I)
NAMES_S = 90  # so long he may still be thinking of one
KEEPS_NAME = ("<senses>The move that they have shown you last has no name yet. If it has got one just now, from them or from "
              "you, keep it: `ability` with `name_move`, now and without a word. If not, end your turn without a word."
              "</senses>")
ALIKE, READ_S = 0.75, 1.0  # so long after their last word that one is through with it
# "Up and down, and up again. That's the royal wave.", while he felt where his arms went: "Up. Down.", and the name was lost,
# 1 of 2 times (2027-01-02)
_IT = r"(?:it|that|this)(?: one| move| wave| dance)?"
_IS = r"(?:['’]s| is| will be)"
CALLED = re.compile(rf"(?:^|\s)(?:(?:call|name) {_IT}|{_IT}{_IS} (?:called|named)|(?:its|the) name is)"
                    r" (?:the |my |our |an? )?(.+)$"
                    rf"|(?:^|\s){_IT}{_IS} (?:the|my|our) (.+ (?:wave|salute|greeting|dance|bow|move|gesture|handshake))$"
                    rf"|(?:^|\s)(?:that|this) (?:one|move|wave|dance){_IS} (?:the|my|our) (.+)$", re.I)
OF_ANY = frozenset("one way idea end part bit trick thing point position spot arm arms hand hands elbow shoulder start"
                   " beginning whole all first second third last next right left wrong same best worst only hard hardest easy"
                   " tricky difficult important top bottom middle move wave gesture greeting dance day night it that this up"
                   " down other over under round around again back high low slow fast quick favorite favourite usual real new"
                   " old good nice little big own and".split())  # of what they show him, whatever it is called
NO_NAME = re.compile(r"(?:what|how|as|if|when|because|not|any|some|more|most|so|too|very)", re.I)


def starts_over(heard: str) -> bool:
    """What he has felt so far was wrong, and they begin anew. What people say while they show it is none of that: "Up, and up
    again, like this." Nor is "Start from the left"."""
    for clause, end in re.findall(r"([^,.;:!?…]+)([,.;:!?…]*)", heard):
        words = " ".join(clause.split())
        if (m := OVER_AGAIN.search(words)) and not NOT_NOW.search(words[:m.start()]) or "?" not in end and WRONG.search(words):
            return True
    return bool(NO_AGAIN.search(heard))


def its_name(heard: str) -> str:
    """What they call the move that they are showing him: "That's the royal wave." But "That's the hard part." is no name."""
    name = ""
    for clause, end in re.findall(r"([^,.;:!?…]+)([,.;:!?…]*)", heard):
        words = " ".join(clause.split())
        if "?" not in end and (m := CALLED.search(words)) and not NOT_NOW.search(words) and says_more(
                new := next(filter(None, m.groups()))):
            name = new
    return name


def says_more(name: str) -> bool:
    """Is that a name, or only what could be said of any move?"""
    words = re.findall(r"[^\W_]+(?:['’][^\W_]+)*", name.lower())
    return 0 < len(words) <= 4 and not (NO_NAME.match(words[0]) or {*words} <= OF_ANY)


def as_read(name: str, heard: str, read: str) -> str:
    """"Call it the royal wave.": the ears of his voice took it for the "royal way", 5 of 5 times, and the second pair was right
    each time. So a name of theirs goes as that one has it, when it is nearly the same there."""
    plain, words = " ".join(name.replace("_", " ").split()).lower(), re.findall(r"[\w'’-]+", read)
    n = len(plain.split())
    if not n or plain not in " ".join(re.findall(r"[\w'’-]+", heard.lower())):
        return name  # he has thought of it himself

    def like(piece: str) -> float:
        return difflib.SequenceMatcher(None, piece.lower(), plain).ratio()
    best = max((" ".join(words[i:i + n]) for i in range(len(words) - n + 1)), key=like, default="")
    return best if ALIKE <= like(best) < 1 and best.lower().rstrip("s") != plain.rstrip("s") else name
