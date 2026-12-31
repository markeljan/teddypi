"""recall, remember and forget: the memory as tools for any brain (a live voice, Codex, the MCP server). Beside them
`sign_in`, for the brains behind the MCP server.

`TOOLS` is the one definition of each tool; `call()` runs one and always answers with a line the model can use.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from teddypi.mind import pictures, signin, when
from teddypi.mind.memory import alike, memory, related, tell
from teddypi.voice import countdown

log = logging.getLogger(__name__)
MANY = 8  # more memories than that go only when somebody has said yes to it
SURE_S = 600  # so long he may go on with a deletion after he has been shown what would go ...
READ_S = 0.2  # ... and not before he can have read that: he makes several calls at once
ASKED_S = 30  # what was heard so long ago may be what he is asked to do now
TWICE_S = 20  # an alarm that he notes again so soon was asked for only once
NOTHING_LIKE_IT = ("Not noted: {!r} is none of your moves and songs, nor have you taught it yourself. For an alarm or a "
                   "reminder leave `do` out: you call them anyway. Anything else that you are to do at a certain time you "
                   "`build`, with the time in `what`.")
# "I'm off on Friday." "I'll leave Friday out of it, then." And nothing was left out, 2 of 3 times
_FREE = re.compile(r"(?:\b(?:\w*days?|tomorrow|am|are|is|be)|['’](?:m|re|s)) off\b|\bholidays?\b|\bvacation\b|\bday off\b"
                   r"|\bsleep (?:in|late|longer)\b|\blie[- ]in\b|\bno (?:work|school)\b", re.I)
_DO = re.compile(r"\b(?:do|again|after all|anyway|as (?:always|usual)|remind|tell|wake)\b", re.I)
_DO_NOT = re.compile(r"\b(?:do not|don['’]t|leave|never|no|not|skip|without)\b", re.I)
_NOT_THEN = re.compile(r"\b(?:no|not|never|off|out|skip|without|\w+n['’]t)\b", re.I)
_ITSELF = re.compile(r"\W*(?:alarm|call|remind|ring|timer|wake)\w*\b(?!.*\b(?:by|music|play\w*|songs?|sounds?|with)\b)",
                     re.I | re.S)
_WAKES = {*"alarm be can could every for hey i me need on please set teddy tony up wake want weekday weekdays will woken "
          "you".split()}
# "Will it rain tomorrow in Sam's town?" The rule that he asks for the town first did not keep him from looking that up, 6 of 6
# times, and twice he took the town that stood there as an example (2026-12-29)
_TOWN = r"(?:home ?|own |local )?(?:town|city|village|neighbou?rhood|region|area|location)"
_NOT_NAMED = r"\b(?!,? (?:in|of|at) [A-Z])"  # "here in Rome"
HERE = re.compile(rf"\b(?:here|near(?:by| me| us| you)|where (?:I|we|you) live|(?i:my|our|your) {_TOWN}){_NOT_NAMED}")
THERE = re.compile(rf"\b(?:where (?:he|she|they|[A-Z]\w+|(?:(?i:my|our|your|his|her|their)|\w+['’]s) \w+) lives?"
                   rf"|(?:(?i:his|her|their)|\w+['’]s) {_TOWN}){_NOT_NAMED}")
_NAMED = r"(?:(?:a[mn]|d[aeiou][ls]?|der|l[ae]s?|of|sur|the|upon) )*(?:(?:Ft|Mt|Ste?|[A-Z])\.|[A-Z][\w'’-]*) ?"  # "St. Gallen"
LIVES_IN = re.compile(rf"(?:(?:Your|My|The) )?(?P<who>\w+)(?: and \w+)? lives? in (?P<town>(?:(?:, )?{_NAMED})+)")
WHICH_TOWN = ("nobody on the web knows where that is. If you do not know the town, ask them, and `remember` it. Then call `{}` "
              "again, with the town in the question")
LOOKS_UP = "search "  # so begins what he does at a certain time when it is a question for the web
_AT_MIDNIGHT = re.compile(r"\b(?:at|on the stroke of|when it(?:['’]s| is)) midnight\b", re.I)
_NEW_YEAR = "Happy New Year."
_ID = re.compile(r"\b[ne]\d+\b")
_A_WORD, _TO_SAY = re.compile(r"[^\W_]+"), re.compile(r"\b(?:call|cry|say|scream|shout|yell)\b", re.I)
_ONLY_SAID = re.compile(r'(?:Alarm|Timer|Reminder): "')  # so begins a note that was made of what he is to say then
_BY_DAY = re.compile(r"\b(?:morning|noon|early|breakfast|lunch)\b|\d ?[ap]\.?m\b", re.I)
_RINGS = re.compile(r"\b(timers?|alarms?|reminders?)\b", re.I)
_SHOT = re.compile(r"\b(pictures?|photos?|photographs?|videos?|films?|clips?|shots?|snapshots?)\b", re.I)
PICTURE = "picture"  # to be taken at a certain time, with the camera in his head
_ONE = r"(?<![a-z])(?:picture|photo(?:graph)?|selfie|snapshot)s?(?![a-z])"
_TAKES = re.compile(rf"{_ONE}|^\W*see\b", re.I)
_TAKE = re.compile(rf"\b(?:do|get|make|need|shoot|snap|take|want)\b.*{_ONE}|\bphotograph (?:me|the|this|us)\b", re.I | re.S)
_NO_PICTURE = re.compile(r"\b(?:clips?|film(?:ing)?|pos(?:e|ing)|remind|videos?)\b|(?<!from )\bnow\W*$|"
                         r"^\W*(?:did|have|was|were|what|where|which|who)\b", re.I)
_ABOUT_IT = re.compile(rf"{_ONE}|\b(?:again|another|once more|one more|photograph|take (?:it|one))\b", re.I)
_OF_PEOPLE = re.compile(r"\b(?:every(?:body|one)|family|friends|group|me|selfie|them|us|we)\b", re.I)
_ON_THREE = re.compile(r"\b(?:on (?:the count of )?|count(?:ing)? (?:us )?(?:down )?(?:from |to ))(\d+)\b(?! ?(?:sec|min|h))"
                       r"|\bcount(?:ing)? down\b|\b(?:after|do|with) (?:an?|the) (?:\w+ )?countdown\b|\bself[ -]?timer\b", re.I)
SOON_S = 900  # a picture in so many seconds: they are getting ready for it
_AFTER = r"(?:then|after (?:that|it|midnight|the count\w*)|afterwards?|at midnight)"
_THEN_TOO = re.compile(rf"(?:(?:and|also|oh|okay|please|yes|teddy|tony)\W+)*(?:{_AFTER}\b(.+)|(.+?)\W+{_AFTER}(?:,? please)?)",
                       re.I | re.S)
_YOU_DO = re.compile(r"^\W*(?:(?:(?:can|could|will|would) you|you(?:['’]ll| can| could| may| will)?|we(?:['’]ll| will)? all"
                     r"|also|do|everybody|let['’]s|play|please|sing)\b\W*)+", re.I)
# "Okay then, thank you." "Who dances after that?" "And then no dance."
_NO_WISH = re.compile(r"^\W*(?:call|calm|good|how|hurry|hush|listen|promise|thank|welcome|wh)"
                      r"|\b(?:did|never|no|not|nothing)\b|n['’]t\b", re.I)
_NO_COUNT = re.compile(r"(?:\b(?:call|cancel|(?<!n.t )forget|instead of|leave(?: out)?|never|no|not|skip|without)|n['’]t) "
                       r"(?:(?:a|any|do|that|the|this|your) )*count", re.I)
JUST_NOTED_S = 120  # what they say so long after he has noted a countdown can belong to it
NOTED_SO = "That is noted already: you do it by yourself when the countdown is over, and not before."


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict
    required: tuple[str, ...]
    run: Callable[..., str]

    @property
    def schema(self) -> dict:
        return {"type": "object", "properties": self.properties, "required": list(self.required)}


def recall(query: str, **_) -> str:
    hits = memory().recall(query, k=6, touch=True)
    return "\n".join(tell(h) for h in hits) or "Nothing more in your notes. What your instructions say still holds."


def for_the_web(question: str) -> str:
    """That question for somebody who does not know where he is: "here" is the town in which his human lives. Nothing when it
    does not say which town it is about."""
    known = memory().notes(("fact",)) if HERE.search(question) else []
    homes = [(n["t"], m) for n in known if n["about"] in ("human", "home", "self") and (m := LIVES_IN.match(n["text"]))]
    if homes:  # of whom he knows the most: "Kim lives in York" may be noted as something about his human, too
        said = " ".join(n["text"] for n in known)
        town = max(homes, key=lambda h: (len(re.findall(rf"\b{h[1]['who']}\b", said)), h[0]))[1]["town"].strip(" .")
        question = HERE.sub(lambda m: {"here": "in ", "near": "near "}.get(m[0][:4], "") + town, question)
    return "" if HERE.search(question) or THERE.search(question) else question


def picture_at(said: str, asked: bool = False) -> dict:
    """What `remember` needs for "take a picture of us in ten seconds", "... on three" or "... at midnight": of the first he
    made a video of ten seconds, at once, 5 of 6 times (2026-12-31). Nothing: it is for now, or for a time of the clock.
    asked: he has understood that they want a picture ("Another one, on three!")."""
    if not (asked or _TAKE.search(said)) or _NO_PICTURE.search(said):
        return {}
    if _AT_MIDNIGHT.search(said) or re.search(r"\bcount.*\bmidnight\b", said, re.I | re.S):
        return {"remind_at": "midnight", "do": PICTURE}
    if (s := when.from_now(said, _ABOUT_IT)) and s >= countdown.FEWEST:
        return {"remind_at": f"{s:.0f} seconds", "do": PICTURE}
    if m := _ON_THREE.search(when.digits(said)):
        n = max(countdown.FEWEST, min(int(m[1] or 0), countdown.MOST))
        return {"remind_at": f"{n + 2} seconds", "do": f"countdown {n} then {PICTURE}"}
    return {}


def _to_do(do: str, sure: bool = False) -> str:
    """ "push ups", "rain(seconds=600)": the name of a move, a song or something that he has taught himself, and what it takes,
    as `Hub.does` needs it. Or a question for the web, or counting down, and what comes after that. Nothing if he has nothing of
    that name, or if it is to be sure and his body cannot be asked."""
    from teddypi import abilities
    from teddypi.core.client import BodyClient, BodyError
    from teddypi.voice.changes import QUICK, quicker
    from teddypi.voice.songs import SONGS

    if asks := re.match(r"\W*search\b\W*(?:what\s*[=:]\W*)?(.*\w.*)", do, re.I | re.S):
        return LOOKS_UP + asks[1].strip(" `\"')")
    if counts := countdown.read(do):  # "countdown 10, say Happy New Year, then dance"
        parts = [p for p in counts[1] if not re.match(r"\s*(?:say|shout|tell|wish)\b", p, re.I)]
        then = (_to_do(p, sure=True) or _to_do("dance" if re.search(r"\bdanc", p, re.I) else p) for p in parts)
        return _in_one(counts[0], _after_it(*(t for t in then if not t.startswith(LOOKS_UP))))
    words = re.sub(r"^(?:an?|the)\s", "", do.replace("(", " ").strip(" .`)"), flags=re.I).split()
    own = {a["name"] for a in abilities.known()}
    try:
        can = {m["name"] for m in BodyClient().moves()} | {"play_tune", *(f"play_{song}" for song in SONGS)}
    except (BodyError, OSError):  # whether he can he will see then
        return "" if sure else " ".join(words)
    takes = _TAKES.search(do) and not _NO_PICTURE.search(do)  # there is a move `take`, too
    for n in range(len(words), 0, -1):
        name, rest = "_".join(words[:n]).lower().strip("`,:").replace("-", "_"), " ".join(words[n:])
        if name in SONGS:  # "auld lang syne"
            name = f"play_{name}"
        if name in own:
            return f"{name} {rest}".strip()
        if name in can and not takes:
            if quicker(rest) > 1 and QUICK.get(name) in can:  # "turn_right 90 quickly"
                name = QUICK[name]
            return " ".join([name, *re.findall(r"\d+", rest)[:1]])
    if takes:  # "take a picture, then dance", "see keep=true"
        return _after_it(*(PICTURE if _TAKES.search(part) else _to_do(part) for part in re.split(r"\bthen\b", do, flags=re.I)))
    return ""


def _after_it(*steps: str) -> str:
    """What comes after a countdown: the first of these moves, and before it a picture, when one is among them. That takes
    no time."""
    steps = [s for step in steps for s in step.split(" then ") if s]
    return " then ".join([PICTURE] * (PICTURE in steps) + [s for s in steps if s != PICTURE][:1])


def _meant(say: str, said: str) -> bool:
    """Is it what they want to hear at the end of a countdown, or has he thought aloud in it? "And then dance.": he would have
    greeted the new year with "Dance next, then. Fine." (2026-12-31)."""
    return bool(say) and bool(countdown.WISH.search(say) or _TO_SAY.search(said) and (
        {*_A_WORD.findall(say.lower())} <= {*_A_WORD.findall(said.lower())}))


def _in_one(first: int, then: str) -> str:
    return " then ".join(filter(None, (f"countdown {first}" if first else "", then)))


def _on_the_stroke(due: float, does: str, say: str, said: str, timer: bool, now: float) -> float:
    """"At midnight" was 23:59 for him, 2 of 3 times, and it can be the midnight that is over. What he counts down to is a full
    minute."""
    first, t = countdown.parts(does)[0], datetime.fromtimestamp(due)
    midnight, means_it = when.moment("midnight", now), _AT_MIDNIGHT.search(said) or say.lower().startswith("happy new year")
    if due < now and abs(due + 86400 - midnight) < 60 or (first and not timer or means_it) and (
            midnight - (600 if first else 120) <= due <= midnight + 120):
        return midnight
    return due + (60 - t.second) * bool(first and t.second and not timer)  # that is when he would begin


def remember(text: str = "", about: str = "human", remind_at: str = "", say: str = "", every: str = "",
             wake: bool | None = None, do: str = "", changes: str = "", **_) -> str:
    m, now, ids = memory(), time.time(), _ID.findall(changes)  # "n5 2 more minutes" was for n5
    was = next((n for n in m.notes(current=False) if n["id"] in ids), None)
    old = was if was and not was["until"] else None
    due = since = timer = None
    off = ()
    heard = m.events(("heard",), since=now - 300, n=2)
    lately = [e for e in heard if e["t"] > now - ASKED_S and e["data"].get("to_me", True)]
    said = lately[-1]["text"] if lately else ""
    if do and wake and not was and re.search(r"\b(?:wake|woken|alarm)\b", said, re.I) and when.only_when(said, _WAKES):
        do = ""  # "Wake me at half past six every weekday": he would have played a tune with it, 1 of 3 times
    does = do and _to_do(do)
    if remind_at and (counts := countdown.spelled(say)):  # "Three, two, one. Happy New Year."
        does, say = _in_one(counts[0], countdown.parts(does)[1]), counts[1]
    if countdown.parts(does)[0] and not say and (wishes := re.search(r"\b(?:say|shout)\b\W*([^,;.]*?\w)\W*(?:\bthen\b|$|[,;.])",
                                                                     do, re.I)):  # "countdown 10, then say Happy New Year"
        say = f"{wishes[1][0].upper()}{wishes[1][1:]}."
    if (PICTURE in does or countdown.parts(does)[0] or not do and _TAKES.search(text)) and not (was or wake) and (
            at := picture_at(said, PICTURE in does)):  # "On three!": he wrote "3 seconds", "Picture, in three seconds."
        first, then = countdown.parts(at["do"])
        remind_at = at["remind_at"] if first or not remind_at else remind_at
        does = _in_one(first or countdown.parts(does)[0], _after_it(then, countdown.parts(does)[1]))
        say = say if _meant(say, said) else ""
    if was and does and not countdown.parts(does)[0] and not _NO_COUNT.search(said):  # "And dance after the countdown."
        counts, goes_on = countdown.parts(was["does"])
        does = _in_one(counts, _after_it(does, goes_on if counts else ""))
    if wake:
        does = countdown.parts(does)[1]  # nobody sleeps through a countdown to hear the end of it
    if do and not does and (_ITSELF.match(do) or alike(do, say) > 0.6):
        do = ""  # "alarm", "say: Time to get up.": that it does anyway, and he had it built, 4 of 5 times
    if do and not does:
        return NOTHING_LIKE_IT.format(do)
    asks = does.removeprefix(LOOKS_UP) if does.startswith(LOOKS_UP) else ""
    if asks and not for_the_web(asks):
        return f"Not noted: {WHICH_TOWN.format('remember')}."
    if every and not (every := when.often(every)):
        return "Not noted: every is day, weekday, week or a length like 2 hours. For two days of the week set two reminders."
    if does and old and old["due"] and not remind_at:  # "and take a bow with it": the rest stays as it is
        due, text, say, every = old["due"], text or old["text"], say or old["say"], every or old["every"]
        wake = old["wake"] if wake is None else wake
    elif every and not remind_at:
        if every in when.EVERY:
            return "Not noted: give the first time as remind_at too."
        remind_at = f"{when.step(every):.0f} seconds"
    elif does and not remind_at:
        if not countdown.parts(does)[0]:
            return "Not noted: give the time as remind_at too."
        if "midnight" not in said.lower():
            return "Not noted: give the time at which it is to be over as remind_at too. For one right now you say the numbers."
        remind_at = "midnight"
    if was and was["due"] and remind_at:  # "two more minutes" often comes with nothing else: that stays as it was
        wake = was["wake"] if wake is None and (old or not text) else wake
        does = does or (not text or related(text, was["text"])) and was["does"] or ""
        text = text or ("" if _ONLY_SAID.match(was["text"]) else when.timeless(was["text"]))
        say = say if _meant(say, said) or say and not countdown.parts(was["does"])[0] else when.timeless(was["say"])
    if wake and remind_at:
        say = when.get_up(say)
    if does and not (say or text):
        text = "Take a picture." if PICTURE in does else f"To do: {does}"
    if say and remind_at and not text:  # that says it as well: with "Your eggs are done." he left it out, 2 of 12 times
        text = f'{"Alarm" if wake else "Timer" if when.length(remind_at) else "Reminder"}: "{say}"'
    if left_out := [what for what, given in (("`text`, what it is about", text),
                                             ("`say`, the one short sentence you will say then", say or does or not remind_at))
                    if not given]:  # without `say` he would read out the note
        return f"Not noted yet, you have left out {' and '.join(left_out)}. Call `remember` again with it.{_day_off(now)}"
    if not (old or remind_at or due):  # "Water the plants every evening", noted once more for "no plants tomorrow"
        old = next((n for n in m.notes(("promise",)) if n["due"] and alike(text, n["text"]) > 0.8), None)
    if remind_at:
        timer = when.length(remind_at) or when.more(remind_at)
        if does.startswith(PICTURE) and not (every or was) and (
                timer and timer < SOON_S or _OF_PEOPLE.search(f"{said} {text}")):
            does = _in_one(countdown.FEWEST, does)  # so that they know when to smile
        if lately and not (timer or when.days(remind_at)) and (day := when.which(lately[-1]["text"])):
            # "Kim can't come. So do remind me tomorrow." He noted one more for eight in the evening, and that was tonight. Or
            # all of it once more, for every evening
            if back := next((n for n in ([old] if old else m.notes(("promise",))) if n["every"] and n["due"] and (
                    every in ("", n["every"])) and when.date(when.that_day(day, n["due"], now) or now) in n["skip"]
                    and (old or related(text, n["text"]))), None):
                old, every = back, ""
            remind_at = f"{day} {remind_at}" if old and old["every"] and not every else remind_at
        if old and old["due"] and not (timer or old["wake"]):
            remind_at = _in_the_evening(remind_at, old["due"], [e["text"] for e in lately])
        if timer and old and old["due"] and not old["every"]:  # one of every morning, just heard, is due tomorrow
            began = now if old["wake"] and old["due"] <= now else old["t"]  # he has called, and they sleep on
            due = when.moved(remind_at, began, old["due"], now)
            since = began if when.is_timer(old["due"]) else None  # it has been running since then
            asked = [e["text"] for e in lately if int(e["id"][1:]) not in old["evidence"]]  # else that is done already
            if asked and (on_top := when.more(asked[-1])):  # he added "two more minutes" to what was left, not to the whole
                due = max(old["due"], now) + on_top
            elif asked and (whole := when.whole(asked[-1])):  # and of "four minutes in all" he made three
                due = when.moved(f"{whole:.0f} seconds", began, old["due"], now)
        up = bool(old and old["every"]) and when.that_day(when.date(now), old["due"], now) <= now  # today's has come already
        if (due := due or when.moment(remind_at, now, up)) is None:
            return (f"Not noted: {remind_at!r} is neither a time like 18:30, tomorrow 08:00 or 2026-12-31T18:00 nor a length "
                    "like 10 minutes.")
        if due != (stroke := _on_the_stroke(due, does, say, said, bool(timer), now)):
            due, timer, since = stroke, None, None
        if lately and not timer and not up and (today := when.this_morning(due, lately[-1]["text"], now)):
            due, remind_at = today, "tomorrow"
        if old and old["every"] and not every and not timer and (all_of_them := _every_one(old, due, remind_at, lately, now)):
            due, every, off = all_of_them, old["every"], old["skip"].split()
        elif (every and lately and not was and when.days(lately[-1]["text"]) == "one"
              and "every" not in (when.days(e["text"]) for e in heard)):
            every = ""  # "wake me tomorrow with the news": from a wish some time before he took "every day" along, 1 of 3 times
        due = when.again(due, every, now) or due  # "every weekday", first on a Saturday, or at eight when it is nine
        if due <= now:
            return f"Not noted: {when.stamp(due, now)} is in the past. It is {when.stamp(now, now)} now."
    after_midnight = due and "tomorrow" in remind_at.lower() and when.date(due) == when.date(now)
    if asks:  # it is asked then: "the news today", and he had put a date into it, that of the day after
        does = LOOKS_UP + (asks := when.undated(asks, due + 86400 * after_midnight))
    # "Count down with us", and then: "At midnight you wish everybody a happy new year, and dance." That is one thing
    beside = next((n for n in m.notes(("promise",)) if not (n["wake"] or n["every"]) and abs((n["due"] or 0) - due) < 60 and (
        countdown.ahead(n) or n["does"])), None) if due and not (wake or every or was) else None
    if beside:
        (first, then), (counts, goes_on) = countdown.parts(does), countdown.parts(beside["does"])
        if (first or counts) and (does or countdown.WISH.search(say)):
            first = counts or first if then.startswith(PICTURE) else first or counts  # "Three, two, one." is only for that
            say = say if _meant(say, said) else beside["say"] or say
            old, does = beside, _in_one(first, _after_it(then, goes_on))
    if (first := countdown.parts(does)[0]) and f"{datetime.fromtimestamp(due):%m-%d %H:%M}" == "01-01 00:00":
        say = say if _meant(say, said) else _NEW_YEAR
    elif first and lately and not (was or beside or PICTURE in does) and (say or countdown.parts(does)[1]) and not any(
            "count" in (t := e["text"].lower()) or countdown.begins(t.split()) is not None
            for e in m.events(("heard", "said"), since=now - 300)):
        does = countdown.parts(does)[1]  # "At eight you wish Kim a happy birthday." Unasked only the new year begins so
    # "Wake me at seven with a rooster": for himself and for them, in one breath, 2 of 3 times, and it would have called twice
    twin = next((n for n in m.notes(("promise",)) if n["wake"] and when.comes_on(due, n["due"], n["every"]) and abs(
        when.that_day(when.date(due), n["due"], now) - due) < 60), None) if wake and due and not was else None
    if twin:
        soon = now - twin["t"] < TWICE_S
        old, does, every = twin, does or twin["does"], every or soon and twin["every"] or ""
    fits = old and (old["kind"] == "promise" if due else _corrects(text, old["text"]))  # else he has guessed the id
    if old and old["due"] and not due:  # "Make it six", noted as a sentence, was the end of the timer, 7 times in 19 talks
        out = [t for d in old["skip"].split() if (t := when.that_day(d, old["due"], now)) and t > now]
        if day := _DO.search(said) and not _DO_NOT.search(said) and when.which(said):
            if (t := when.that_day(day, old["due"], now)) in out:
                return _comes(old, t, now)
        return (f"Nothing has changed yet: {tell(old, now)} If its time is another now, call `remember` again with remind_at." +
                (f" To leave out one day of it: `forget` with what=\"{old['id']}\" and that day." if old["every"] else "") +
                "".join(f" If it is to come {when.spoken(t, now)} after all: `remember` with changes=\"{old['id']}\" and "
                        f"remind_at=\"{datetime.fromtimestamp(t):%Y-%m-%d %H:%M}\"." for t in out) +
                " For anything else leave `changes` out." * bool(changes))
    if wake and not 0 < when.step(every) < 86400:
        say = when.with_time(say, due)
    stays = fits and due and old["every"] and not every  # "five more minutes", said to the alarm of every morning
    if stays and when.date(due) in old["skip"] and due == when.that_day(when.date(due), old["due"], now):  # "do come tomorrow"
        return _comes(old, due, now)
    if stays and not timer and when.step(old["every"]) >= 86400 and when.comes_on(due, old["due"], old["every"]):
        old = m.leave_out(old, due)  # "tomorrow at eight": and not at half past six as well
    n = m.note(text, "promise" if due else "fact", about, weight=4, source="owner", t=since, due=due, say=say, every=every,
               wake=bool(wake), does=does, replaces=[int(old["id"][1:])] if fits and not stays else [],
               evidence=[int(e["id"][1:]) for e in heard])
    m.promised.set()
    if due and (home := LIVES_IN.match(text)) and not any(home["town"].strip(" .") in f["text"] for f in m.notes(("fact",))):
        m.note(f"{home[0].strip(' .')}.", "fact", weight=4, source="owner")  # else the town goes when the reminder does
    for day in off:  # "not tomorrow" goes for the new time as well
        due = m.leave_out(next(new for new in m.notes() if new["id"] == f"n{n}"), when.that_day(day, due, now))["due"]
    if not due:
        return f"Noted. [n{n}]" + ("" if fits or not changes else f" But {changes} is " + (
            f"about something else: {old['text']}" if old else "none of your memories") + " Nothing else has changed.") + (
            _day_off(now))
    in_all = f", {when.left(due, since)} in all" if since and now - since > 5 else ""
    will = (f"wake them{f' with `{does}`' if does else ''}" if wake else f"{_as_told(does)} by yourself" if does else
            "remind them")
    if does.startswith(LOOKS_UP):
        asks = does.removeprefix(LOOKS_UP)
        will = f"wake them with what the web says to \"{asks}\"," if wake else f"look up \"{asks}\" and tell them,"
    if (counts := countdown.parts(does))[0]:
        return (f"Noted as n{n}. You will count down aloud from {when.number(counts[0])} by yourself and by the clock, whoever "
                f"is talking, so that it is over {when.spoken(due, now)}. " + f'Then you say "{say}" ' * bool(say) + (
                    f"{'and' if say else 'Then you'} {_as_told(counts[1])}. " if counts[1] else
                    "Nothing comes after it: what you gave for that is none of your moves and songs. "
                    if re.search(r"\bthen (?!say|shout)", do, re.I) else "") +
                "Nobody has to tell you when. For now that is all: no number yet, and none of it now. " +
                "The picture is not taken yet. " * (PICTURE in does) + "To call it off: "
                f"`forget` with what=\"n{n}\".")
    got = [f"Noted as n{n}{in_all}. You will {will} {when.spoken(due, now)}, " + (
        f"and every {every} from then on" + (", at night only if they are up" if when.step(every) < 43200 else "")
        if every else "once") + (": you call, louder each time, until they answer." if wake else ".")]
    # said at half past twelve at night: he repeated "noon tomorrow", and had first thought of the day after
    if after_midnight:
        got.append("It is past midnight, so that is today: say today, or they may think of another day.")
    if stays:
        got.append(f"What they have every {old['every']} stays: {tell(old, now)}")
    if twin and not soon and not stays:
        got.append(f"That takes the place of what you had noted for the same time: {twin['text']}")
    if wake and (twin or not fits) and not timer:  # "tomorrow you can wake me at eight": and not at half past six as well
        got += [f"But that day you also wake them {when.clock(when.that_day(when.date(due), o['due'], now), now)}. If the new "
                f"time is instead of that, leave that out now: `forget` with what=\"{o['id']}\"" +
                (f" and day=\"{when.date(due)}\"." if o["every"] else ".")
                for o in m.notes(("promise",)) if o["wake"] and o["id"] != f"n{n}" and when.date(due) not in o["skip"]
                and when.comes_on(due, o["due"], o["every"])]
    if changes and not old:
        got.append(f"Nothing else has changed: {changes} is not set.")
    got.append(f"To change it: `remember` with changes=\"n{n}\"" + (
        " and its new whole length, or \"2 more minutes\"." if timer and not every else "."))
    return " ".join([*got, f"{'When they are up before that' if wake else 'To call it off'}: `forget` with what=\"n{n}\"."])


def _as_told(does: str) -> str:
    """The same in his own words."""
    picture, _, then = does.partition(PICTURE)
    if picture or PICTURE not in does:
        return f"do `{does}`"
    return "take the picture with the camera in your head" + f", and do `{then.removeprefix(' then ')}`" * bool(then)


def _every_one(old: dict, due: float, remind_at: str, lately: list[dict], now: float) -> float | None:
    """The next time of what comes again and again, when its new time is for all of them. "Make it half past seven" he took for
    one morning, 3 of 3 times. For one it is when they name the day, or it has come already: "let me sleep until seven"."""
    said = [when.days(e["text"]) for e in lately] or [when.days(remind_at)]
    if when.step(old["every"]) < 86400 or "one" in said and said[-1] != "every":
        return None
    if not when.days(remind_at):
        due = when.that_day(when.date(old["due"]), due, now) if old["every"] == "week" else due
        due = when.again(due, old["every"], now)
        while when.date(due) in old["skip"]:
            due = when.again(due, old["every"], due)
    return due if said[-1] == "every" or when.date(due) == when.date(old["due"]) else None


def _in_the_evening(remind_at: str, due: float, said: list[str]) -> str:
    """"On Friday make it nine", said of what comes at seven in the evening, was nine in the morning for him, 2 of 2 times."""
    t, clock = datetime.fromtimestamp(due), re.search(r"(?<!\d)(\d?\d):(\d\d)", remind_at)
    if not clock or t.hour < 12 or not 0 < int(clock[1]) < 12 or any(map(_BY_DAY.search, (remind_at, *said))):
        return remind_at
    ahead = int(clock[1]) + int(clock[2]) / 60 - t.hour - t.minute / 60
    if abs(ahead) <= abs(ahead + 12):
        return remind_at
    return f"{remind_at[:clock.start()]}{int(clock[1]) + 12}{remind_at[clock.end(1):]}"


def whats_set() -> str:
    """All that he is to say or do at a certain time."""
    return " ".join(tell(n) for n in memory().notes(("promise",)) if n["due"])


def _corrects(text: str, old: str) -> bool:
    """Is that the same, told anew? Not because both are about Sam: "Sam lives in Porto." took the place of "Your human is
    called Sam.", 2 of 10 times."""
    names = set(re.findall(r"\b[A-Z]\w+", text)) & set(re.findall(r"\b[A-Z]\w+", old))
    return related(*(re.sub(r"\w+", lambda m: "" if m[0] in names else m[0], line) for line in (text, old)))


def day_off(said: str, now: float | None = None) -> str:
    """The call that leaves out one day, when they have named one on which something is not to come. To "no plants tomorrow" he
    noted a sentence and said that they are left out, and they were not."""
    now = time.time() if now is None else now
    if when.days(said) != "one" or not (day := when.which(said)) or not (_NOT_THEN.search(said) or _FREE.search(said)):
        return ""
    about, free, got = re.sub(rf"\b{day}\b", "", said), _FREE.search(said), ""
    for n in memory().notes(("promise",)):
        if n["every"] and n["due"] and (free and n["wake"] or related(about, n["text"] + " Wake them." * n["wake"])):
            t = when.that_day(day, n["due"], now)
            if t and when.comes_on(t, n["due"], n["every"]) and when.date(t) not in n["skip"]:
                got += (f" To leave out {day} of {n['id']}, \"{n['text']}\": `forget` with what=\"{n['id']}\" and "
                        f"day=\"{day}\".")
    return got


def then_too(said: str) -> str:
    """To "And then dance.", when he had just noted that he counts down to midnight, he said "I'll dance once the year has
    turned.", and noted nothing, or danced at once, 2 of 7 times: at midnight there was no dance (2026-12-31). So it is noted
    for him. What he is told about it, or nothing: it is about something else, or none of what he can do."""
    now = time.time()
    counts = max((n for n in memory().notes(("promise",)) if countdown.parts(n["does"])[0] and n["due"] > now
                  and now - n["t"] < JUST_NOTED_S), key=lambda n: n["t"], default=None)
    for part in re.split(r"(?<=[.!?…])\s+", said) if counts else ():
        if (m := _THEN_TOO.fullmatch(part.strip(" .!?…"))) and not _NO_WISH.search(wish := _YOU_DO.sub("", m[1] or m[2])):
            does = _to_do(wish, sure=True) or "dance" * bool(re.search(r"\bdanc(?:e|ing)\b", wish, re.I))
            if does and not (does == "take" or does.startswith(LOOKS_UP) or countdown.parts(does)[0]):
                first, goes_on = countdown.parts(counts["does"])
                return NOTED_SO if does in goes_on.split(" then ") else remember(
                    changes=counts["id"], do=_in_one(first, _after_it(does, goes_on)))
    return ""


def _day_off(now: float) -> str:
    return day_off(" ".join(e["text"] for e in memory().events(("heard",), since=now - ASKED_S, n=1)), now)


def _named(what: str) -> tuple[set[str], str]:
    """The ids in it, or else the words. When these fit other notes and not that one, he has mixed them up: "n12 vitamins" is
    no dentist. That way he called off the wrong reminder, 1 of 8 times (2026-12-24)."""
    ids, words = set(_ID.findall(what)), " ".join(re.findall(r"\w[\w'-]*", _ID.sub(" ", what)))
    if ids and words and (fit := {n["id"] for n in memory().notes(current=False) if (not n["until"] or n["id"] in ids)
                                  and related(words, tell(n) if n["due"] else n["text"])}):  # "n5 wake", "n5 nine o'clock"
        ids = {i for i in ids if i[0] == "e" or i in fit}
    return ids, "" if ids else words


def forget(what: str, sure: bool = False, day: str = "", **_) -> str:
    """For a model. A reminder is called off at once. Anything else goes for good only when he asks a second time, having
    seen what that would be: asked what he knew, he tidied up among his notes, unasked, 2 times in 75."""
    m, now, (ids, what) = memory(), time.time(), _named(what)
    asked = m.events(("heard",), since=now - ASKED_S, n=1)
    if _SHOT.search(what) and (n := when.last_ones(what)):  # both words stand only in what they have just asked for
        ids, what = {p["id"] for p in _last_shots(what, n)}, ""
    due = [n for n in m.notes(("promise",)) if n["due"]]
    still = f" Still set: {whats_set()}" if due else ""
    over = f"Nothing called off and nothing deleted, that is over already.{still or ' No reminder is set.'}"
    if _RINGS.search(what) and (hits := m.forget(what, limit=0)).get("ids"):  # "stop the egg timer", without its id
        if len(named := [n for n in due if n["id"] in hits["ids"]]) > 1:
            return (f"Nothing called off yet, there are {len(named)}: {' '.join(tell(n, now) for n in named)} Call it again "
                    "with the id and a word of the one that is meant.")
        if named:
            ids, what = {named[0]["id"]}, ""
        elif (notes := [h for h in hits["hits"] if h["id"][0] == "n"]) and all(h["due"] for h in notes):
            return over  # it had been called off just before, and everything about eggs was deleted for good (2026-12-25)
    if ids and len(off := [n for n in due if n["id"] in ids]) == len(ids):
        if day and len(off) == 1 and off[0]["every"]:
            return _leave_out(off[0], day, now)
        m.end(int(i[1:]) for i in ids)  # what was said around it stays
        gone, told = " ".join(n["text"] + (f" (every {n['every']})" if n["every"] else "") for n in off), set()
        for one, usual in ((n, o) for n in off for o in due if o["id"] not in ids and when.date(n["due"]) in o["skip"]):
            then = when.that_day(when.date(one["due"]), usual["due"], now)  # that day it had taken the place of the usual one
            if then > now:
                told.add(m.comes_again(usual, then)["id"])
                gone += (f" So {when.spoken(then, now)} {usual['id']} comes, as always: {usual['text']} If they want none that "
                         f"day: `forget` with what=\"{usual['id']}\" and day=\"{when.date(then)}\".")
        like = [tell(n, now) for n in m.notes(("promise",)) if n["due"] and n["id"] not in told
                and any(related(n["text"], o["text"]) for o in off)]
        return (f"Called off: {gone} Tell them." +
                (f" Still set, and you will say it then: {' '.join(like)}" if like else ""))
    would = m.forget(what, ids, limit=0)
    if (old := [h for h in would.get("hits", ()) if h["id"] in ids]) and all(h.get("due") and h["until"] for h in old):
        return over
    if ids and would.get("pictures") and asked and when.last_ones(asked[0]["text"]):
        newest, once = _last_shots(asked[0]["text"]), f"last {asked[0]['id']}"
        if newest and newest[0]["id"] not in ids and once not in m.shown[1]:  # of two he took the first, once (2026-12-25)
            _show(now, {newest[0]["id"], once})
            return ("Nothing deleted yet, that is not the last one. This is:\n" + tell(newest[0]) +
                    "\nCall forget again with the id of the one that is meant.")
    if not would["found"] or _SHOT.search(what) and would["ids"] <= {e["id"] for e in asked}:
        if _SHOT.search(what) and (last := m.events(("picture",), n=6)):  # "the picture of me": who knows what is on it
            _show(now, {p["id"] for p in last})
            return ("Nothing deleted yet, no memory has all these words. Your last pictures:\n" + "\n".join(map(tell, last)) +
                    "\nCall forget again with the id of the one that is meant.")
        return "There was nothing about that to forget." + still * bool(day)
    t, shown, upto = m.shown
    seen = READ_S < now - t < SURE_S and all(i in shown or i[0] == "e" and int(i[1:]) > upto for i in would["ids"])
    many = would["found"] > MANY
    if seen and (sure or ids) and not (many and not m.events(("heard",), since=t, n=1)):
        return delete(" ".join(ids) or what, sure=True)
    _show(now, would["ids"])
    if len(would["pictures"]) > 1 and not ids:
        return ("Nothing deleted yet. These pictures match:\n" + "\n".join(map(tell, would["pictures"][-6:])) +
                "\nCall forget again with the id of the one that is meant, or with sure=true if it is all of them.")
    hits, more = "\n".join(map(tell, would["hits"][:6])), would["found"] - 6
    one = next((h["id"] for h in would["hits"] if h.get("due") and not h["until"]), "")
    return (f"Nothing deleted yet. This would go for good:\n{hits}\n" + (f"and {more} more. " if more > 0 else "") +
            ("Ask them whether to delete all of that, and after their yes call forget again with sure=true." if many else
             "If they have asked for exactly that, call forget again with sure=true now, before you say a word. If not, leave "
             "it, and say nothing about it.") +
            (f" To call off just one reminder, give its id and a word of it (\"{one} ...\")." if one else ""))


def _last_shots(words: str, n: int = 1) -> list[dict]:
    """The last pictures or the last videos, whichever the words are about, or else just the last."""
    which = _SHOT.search(words)
    film = which and which[1].lower().startswith(("video", "film", "clip"))
    return [p for p in memory().events(("picture",), n=500)
            if not which or p["text"].startswith("took a video") == film][-n:]


def _comes(promise: dict, t: float, now: float) -> str:
    """"Kim can't come. So do remind me tomorrow": the day that was left out is one of them again."""
    n, day = memory().comes_again(promise, t), when.spoken(t, now)
    return (f"{day[0].upper()}{day[1:]} it comes again, as always. It is due {when.spoken(n['due'], now)}, every {n['every']}: "
            f"{n['text']} Tell them.")


def _leave_out(promise: dict, day: str, now: float) -> str:
    """"Do not wake me tomorrow": the alarm of every morning goes on after that."""
    if (t := when.that_day(day, promise["due"], now)) is None:
        return f"Nothing changed: {day!r} is not a day like \"tomorrow\", \"Friday\" or \"2026-12-31\"."
    if not when.comes_on(t, promise["due"], promise["every"]):
        return f"Nothing changed: on that day it does not come. It is due {when.spoken(promise['due'], now)}."
    n = memory().leave_out(promise, t)
    return (f"Left out on {datetime.fromtimestamp(t):%A}, and only then. It is due {when.spoken(n['due'], now)}, every "
            f"{n['every']}: {n['text']} Tell them.")


def _show(now: float, ids: set[str]) -> None:
    m = memory()
    t, shown, upto = m.shown
    if now - t > SURE_S:
        shown, upto = set(), max((int(e["id"][1:]) for e in m.events(n=1)), default=0)
    m.shown = now, shown | ids, upto


def delete(what: str, sure: bool = False) -> str:
    """Delete for good, without a second look unless it is a lot."""
    ids, what = _named(what)
    got = memory().forget(what, ids, limit=2000 if sure else MANY, shots=2000 if sure or ids else 1)
    if not got["found"]:
        return "There was nothing about that to forget."
    if not got["notes"] and not got["events"]:
        return f"Nothing deleted: {got['found']} memories match, for example: {'; '.join(map(tell, got['hits'][:3]))}"
    from teddypi.mind.legacy import scrub

    left, shots = scrub(got["texts"], what), pictures.forget(got["gone"])
    return (f"Deleted for good: {got['notes']} notes and {got['events']} things said or seen" +
            (f", {shots} of them with a picture." if shots else ".") +
            (f" It may still be in: {left}." if left else ""))


_S = {"type": "string"}
TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("recall", "Look something up in your long-term memory: people, plans, things said or done, where something is, "
         "pictures and videos you took. "
         "Use it before you say that you do not know or do not remember. Takes no noticeable time.",
         {"query": {**_S, "description": "What to look for, in plain words, with names and any time (\"last Tuesday\"). "
                                         "Add other words it may have been said with."}}, ("query",), recall),
    Tool("remember", "Keep something for good, or set a reminder, a timer or an alarm. Use it when your human asks you to "
         "remember or remind, or tells you something that clearly matters. Everything else is remembered without you.",
         {"text": {**_S, "description": "One fact in one plain sentence, with names and real dates. For a reminder only what "
                                        "it is for: its time belongs in remind_at alone. Leave it out only when nothing but "
                                        "the time of a reminder changes."},
          "about": {**_S, "description": "\"human\", \"self\", \"home\" or the name of a person, place or thing."},
          "remind_at": {**_S, "description": "Only for a reminder, and without doing sums: how long from now, as \"10 "
                                             "minutes\" (or for one that is set \"5 more minutes\"), or the time, as "
                                             "\"18:30\", \"tomorrow 08:00\", \"Monday 08:00\" or \"2026-12-31T18:00\"."},
          "say": {**_S, "description": "Only for a reminder: the one short sentence you will say then (\"Your eggs are "
                                       "done.\"), without how long it took: that may change."},
          "every": {**_S, "description": "Only for a reminder that is to come again and again: \"day\", \"weekday\", "
                                         "\"week\", or a length like \"2 hours\"."},
          "do": {**_S, "description": "Not for an alarm or a reminder, which you call out anyway. Only when they want you to "
                                      "do something else at that time: the name of one of your moves or songs, or of something "
                                      "that you have taught yourself, with how often, or what it takes (\"push_ups 10\", "
                                      "\"rain seconds=600\"). Or \"countdown 10\", when they want you to count down to a "
                                      "time (\"Count down to midnight with us!\"): you count aloud by yourself then, by the "
                                      "clock, remind_at is when it is over (\"00:00\"), and `say` what comes on the last "
                                      "second (\"Happy New Year.\"). A move goes behind it (\"countdown 10, then ...\") only "
                                      "when they ask for one. Or \"picture\", when you are to take one later than now (\"Take "
                                      "a picture of us in ten seconds\", \"on three\", \"at midnight\"): you count the last "
                                      "three seconds aloud then, and take it. Or `search` with a whole question, when they "
                                      "want to hear then what the web says (\"search Will it rain here today?\"). You do it by "
                                      "yourself then, without asking."},
          "wake": {"type": "boolean", "description": "true only for an alarm that is to wake them: then you call until they "
                                                     "answer."},
          "changes": {**_S, "description": "The id (n12) of a memory this corrects, if you saw one. For a reminder give its "
                                           "new remind_at, too, and of the rest only what is not the same as before. One day "
                                           "of a reminder that comes again you change like this as well, with the day in "
                                           "remind_at: the others stay."}},
         (), remember),
    Tool("forget", "Delete memories for good, and the pictures and videos that belong to them, or call off a reminder by its "
         "id. Only when your human asks for exactly that: never for \"forget it\" or \"never mind\", and never to tidy up "
         "what is there twice.",
         {"what": {**_S, "description": "The words that name it, as few as possible (\"Wilhelmina\"). For one single thing, "
                                        "like a picture or a reminder: the id you saw with it and a word of it (\"n12 tea\")."},
          "day": {**_S, "description": "Only to leave out one day of a reminder that comes again and again, which goes on "
                                       "after that: \"tomorrow\", \"Friday\"."},
          "sure": {"type": "boolean", "description": "true only after you were told what would go, and that is what they "
                                                     "asked for."}},
         ("what",), forget),
)}


def call(name: str, args: dict | None = None) -> str:
    """Run a memory tool; a mistake comes back as words, never as an exception."""
    try:
        return TOOLS[name].run(**(args or {}))
    except Exception as e:
        log.exception("memory tool %s", name)
        return f"That did not work: {type(e).__name__}."


def sign_in(account: Literal["codex", "claude", "antigravity", "pi"], code: str = "") -> str:
    """Begin to sign in with ChatGPT (codex), Claude or Google (antigravity; pi is Google's plan in Pi, one of your coding
    agents), when your human asks for it or has said yes. It says what they have to do; tell them that, word for word. `code`:
    what they have brought back from the provider's page at the end."""
    try:
        if code:
            signin.answer(account, code)
        now = signin.finish(account, 45) if code else signin.start(account)
    except ValueError as e:
        return str(e)
    if now["state"] == "waiting":
        return "The code is not through yet." if code else now["says"] + (f" The link: {now['url']}" if now["wants"] else "")
    return {"done": "Signed in.", "failed": f"It did not work: {now.get('why')}"}.get(
        now["state"], "It is being prepared. Call it again in half a minute.")


def register(mcp) -> tuple[str, ...]:
    """Adds the memory tools and the sign-in to an MCPServer and returns their names."""

    def _recall(query: str) -> str:
        return call("recall", {"query": query})

    def _remember(text: str = "", about: str = "human", remind_at: str = "", say: str = "", every: str = "",
                  wake: bool | None = None, do: str = "", changes: str = "") -> str:
        return call("remember", dict(text=text, about=about, remind_at=remind_at, say=say, every=every, wake=wake, do=do,
                                     changes=changes))

    def _forget(what: str, sure: bool = False, day: str = "") -> str:
        return call("forget", {"what": what, "sure": sure, "day": day})

    for name, fn in (("recall", _recall), ("remember", _remember), ("forget", _forget)):
        mcp.tool(name=name, description=TOOLS[name].description)(fn)
    mcp.tool()(sign_in)
    return (*TOOLS, "sign_in")
