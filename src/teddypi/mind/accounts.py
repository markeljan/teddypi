"""What is left of the plans and credits that Teddy thinks with, for everything of his that asks a model.

    claude codex antigravity   the owner's subscriptions: windows of five hours and a week that fill up and start again
    pi                         the AI Ultra plan in Pi, a trial of Google's: so much a month, and nobody says how much is left
    anthropic openai gemini    API keys. They cost money by the word, so he uses one only within the free credit that the
                               owner has told him of (`teddy credit gemini 40`), counted here in dollars. None told: never
    eleven                     his voice: the characters of a month or a year

Finding out is free: Claude Code says with every answer how full its windows are, ChatGPT, Antigravity and ElevenLabs say
it when they are asked (`look`), and what a key has cost is added up from what it read and wrote. All of it lies in one
file, so when one of his programs runs into a limit, the others know.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import subprocess
import threading
import time
from calendar import monthrange
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from teddypi.brain import root
from teddypi.core import bus
from teddypi.core.files import jot, keep, kept

log = logging.getLogger(__name__)

PLANS = ("claude", "codex", "antigravity", "pi")
KEYS = ("anthropic", "openai", "gemini")
NAMES = {"claude": "Claude", "codex": "ChatGPT", "antigravity": "Antigravity", "pi": "Google AI Ultra in Pi",
         "anthropic": "Claude's API", "openai": "OpenAI's API", "gemini": "Google's API", "eleven": "ElevenLabs"}
# Dollars for a million tokens, read and written, as of 2026-12-28. The dearest is for what is not in the list
USD = {"claude-fable": (8, 40), "claude-opus": (4, 20), "gemini-4-neon": (3, 15), "claude-sonnet": (2, 10),
       "gemini-robotics": (2, 10), "gemini-decision": (0.1, 0), "gemini": (1.5, 7.5), "claude-haiku": (0.1, 0.5)}
SEARCH_USD, SEARCHES_FREE = 0.014, 5000  # what a Gemini model looks up at Google costs that much each time, after so many a month
PI_ENDS = "2027-01-09"  # the last day of Google's trial of its plan in other programs, unless it goes on with it
FULL = 0.995  # of a window: nothing more to be had
UNKNOWN_S = 1800  # a plan that is used up and does not say until when is tried again after half an hour
FRESH_S = 600  # a reading this young needs no new one
SHUT_OUT_S = 600  # a sign-in that was turned down is tried again after ten minutes
SOON_S = 3 * 86400  # so long before a sign-in ends he asks for a new one
CLAUDE = {"five_hour": ("five hours", 5), "seven_day": ("week", 168), "seven_day_opus": ("week of Opus", 168),
          "seven_day_sonnet": ("week of Sonnet", 168)}

LIMIT = re.compile(r"\bhit your\b.*\blimit|usage limit|\b(?:session|weekly|5-hour|spend(?:ing)?) limit reached|quota (?:reached|exceeded)|"
                   r"exceeded your (?:current )?quota|out of (?:extra )?(?:usage|credits)|credit balance|credit_balance|"
                   r"insufficient_quota|credits? (?:is|are|has been|have been) (?:depleted|exhausted|used up)|\b402\b|"
                   r"reached (?:your monthly|today's) .*?(?:allowance|limit)|allowance reached", re.I)
ONE_MODEL = re.compile(r"your (?:opus|sonnet|fable|haiku)\b.*limit|limit for (?!today|this)\S", re.I)
SIGNED_OUT = re.compile(r"not logged in|please run /login|\b401\b|unauthorized|authentication_error|invalid (?:bearer|auth)|"
                        r"token (?:has |is |was )?(?:expired|revoked|invalid)|log ?in again|sign(?:ed)? ?in again", re.I)
_IN = re.compile(r"\bin\s+((?:\d+(?:\.\d+)?\s*(?:days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)(?![a-z])[\s,]*(?:and\s+)?"
                 r"|\d+\s*[dhm](?=\d))+)", re.I)
_AT = re.compile(r"(?:resets?(?:\s+(?:at|on))?|again\s+(?:at|on)|back\s+(?:at|on)|until)\s+"
                 r"(?:(?P<weekday>mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+(?:at\s+)?)?"
                 r"(?:(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?P<date>\d{1,2})(?:st|nd|rd|th)?"
                 r",?\s+(?:(?P<year>\d{4}),?\s+)?(?:at\s+)?)?"
                 r"(?P<h>\d{1,2})(?::(?P<m>\d\d)(?::\d\d)?)?\s*(?P<half>[ap]\.?m\b)?(?:\s*\((?P<zone>[A-Za-z_]+(?:/[A-Za-z_]+)*)\))?",
                 re.I)


# ---- the file -------------------------------------------------------------------------------------------------------

_lock = threading.Lock()
_read: tuple = (None, {})


def known() -> dict[str, dict]:
    """What his programs have found out, by account."""
    global _read
    file = root() / "accounts.json"
    try:
        s = file.stat()
    except OSError:
        return {}
    if _read[0] != (now := (file, s.st_ino, s.st_mtime_ns)):
        _read = now, kept(file, {})
    return _read[1]


@contextmanager
def _change(account: str) -> Iterator[dict]:
    """Several programs write here, and the card of a robot should not be written to for nothing. Without room on it, or when it
    takes nothing any more, he goes on thinking all the same."""
    file = root() / "accounts.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    with _lock, ExitStack() as later:
        with suppress(OSError):
            fcntl.flock(later.enter_context(open(file.with_suffix(".lock"), "a")), fcntl.LOCK_EX)  # noqa: SIM115
        data = kept(file, {})
        before = json.dumps(data)
        yield data.setdefault(account, {})
        if json.dumps(data) != before:
            jot(file, data, 0o600)


# ---- how much is left -----------------------------------------------------------------------------------------------

def windows(account: str, model: str = "") -> dict[str, dict]:
    """Those that are running and count for this model. One whose time is over is empty again."""
    now, model = time.time(), model or ("gemini" if account == "antigravity" else "")  # there he uses only Google's own
    return {name: w for name, w in known().get(account, {}).get("windows", {}).items()
            if w["until"] > now and (" of " not in name or name.rsplit(" ", 1)[1].lower() in model)}


def spare(account: str, model: str = "") -> float:
    """How much more is left of a plan than of the time it has to last: with 0.2 he can be generous, with -0.2 he has been
    already. 0: nobody has told him."""
    now = time.time()
    return min((1 - w["used"] - min(1.0, (w["until"] - now) / (w["hours"] * 3600))
                for w in windows(account, model).values()), default=0.0)


def resting(account: str, model: str = "") -> str:
    """Why it can't be used now, or "" when it can."""
    if time.time() < known().get(account, {}).get("shut_out", 0):
        return "the sign-in is not accepted any more"
    outs = known().get(account, {}).get("out", {})
    for out in (outs.get(""), outs.get(model)):
        if out and time.time() < out["until"]:
            return out["why"]
    for name, w in windows(account, model).items():
        if w["used"] >= FULL:
            return f"the {name} {'are' if name.endswith('s') else 'is'} used up until {clock(w['until'])}"
    if account in KEYS and credit(account) and left(account) <= 0:
        return f"the free credit is used up until {clock(cycle(account)[1])}"
    return ""


def saw(account: str, seen: dict[str, dict]) -> None:
    """How full its windows are: {"week": {"used": 0.4, "until": 1798700400, "hours": 168}}."""
    seen = {name: {"used": round(w["used"], 2), "until": round(w["until"]), "hours": w["hours"]} for name, w in seen.items()}
    with _change(account) as a:
        if a.get("windows") != (now := a.get("windows", {}) | seen) or time.time() - a.get("t", 0) > FRESH_S / 2:
            a["windows"], a["t"] = now, round(time.time())


def refused(account: str, why: str, until: float = 0.0, model: str = "") -> bool:
    """It said no. If that is because a plan or a credit is used up, or a sign-in is over, and not a bad moment, everything
    of his leaves it alone until it starts again."""
    now = time.time()
    if account in PLANS and SIGNED_OUT.search(why) and not LIMIT.search(why):
        _ask_for_sign_in(account, "does not accept my sign-in any more", shut_out=round(now + SHUT_OUT_S))
        return True
    if account not in (*PLANS, *KEYS) or not (until or LIMIT.search(why)):
        return False
    until = until or back_at(why, now) or (cycle(account)[1] if account in KEYS else now + UNKNOWN_S)
    with _change(account) as a:
        a.setdefault("out", {})[model if ONE_MODEL.search(why) else ""] = {"until": round(until), "why": why}
    log.warning("%s is used up until %s: %s", NAMES[account], time.strftime("%a %H:%M", time.localtime(until)), why)
    return True


def answered(account: str, model: str = "") -> None:
    """It works, whatever it said before."""
    a = known().get(account, {})
    if "shut_out" in a or not a.get("out", {}).keys().isdisjoint(("", model)):
        with _change(account) as a:
            a.pop("shut_out", None)
            for name in ("", model):
                a.get("out", {}).pop(name, None)


def _ask_for_sign_in(account: str, what: str, **now) -> None:
    """Once a day he says so himself. With ChatGPT he can often do without his human: that is for the voice to try first
    (LiveBrain.watch_login)."""
    with _change(account) as a:
        a.update(now)
        ask = account != "codex" and time.time() - a.get("asked", 0) > 86400
        if ask:
            a["asked"] = round(time.time())
    if ask:
        tell(account, f"{NAMES[account]} {what}. Shall we renew it? You only have to open a link and sign in there.")


def tell(account: str, text: str) -> None:
    """For his voice, about a sign-in. What is new about one takes the place of what he has not said yet."""
    bus.publish("warn", {"kind": f"sign-in {account}", "text": text}, src="mind")


def back_at(text: str, now: float) -> float:
    """When it can be used again, in any of the ways they write it: "resets 6:20pm (America/New_York)", "try again in 3 hours
    12 minutes", "try again at Dec 31st, 2026 8:00 AM". 0: it does not say."""
    if m := re.search(r"\|(\d{10})\b", text):
        return float(m[1])
    if m := _IN.search(text):
        return now + sum(float(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[unit.lower()]
                         for n, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([a-z])", m[1], re.I))
    if not (m := _AT.search(text)) or not (m["m"] or m["half"]) or int(m["h"]) > 23:
        return 0.0
    try:
        zone = ZoneInfo(m["zone"]) if m["zone"] else None
    except (KeyError, ValueError, OSError):  # a computer without the list of time zones
        zone = None
    today = datetime.fromtimestamp(now, zone)
    h = int(m["h"]) % 12 + 12 * (m["half"][0].lower() == "p") if m["half"] else int(m["h"])
    at = today.replace(hour=h, minute=int(m["m"] or 0), second=0, microsecond=0)
    if m["month"]:
        month = "janfebmaraprmayjunjulaugsepoctnovdec".index(m["month"].lower()) // 3 + 1
        at = at.replace(year=int(m["year"] or today.year), month=month, day=int(m["date"]))
        if not m["year"] and at < today - timedelta(days=2):  # said in December about January
            at = at.replace(year=at.year + 1)
    elif m["weekday"]:
        at += timedelta(days=("montuewedthufrisatsun".index(m["weekday"].lower()) // 3 - at.weekday()) % 7)
        at += timedelta(days=7 * (at <= today))
    elif at <= today:  # "resets 6 PM", read at six
        at = today + timedelta(minutes=1) if today - at < timedelta(minutes=10) else at + timedelta(days=1)
    return at.timestamp()


# ---- what the providers say -----------------------------------------------------------------------------------------

def heard(line: str | bytes) -> None:
    """A line of what Claude Code prints (stream-json). With every answer comes one that says how full the plan is, and the
    last one says when the sign-in ends."""
    line = line.decode(errors="replace") if isinstance(line, bytes) else line
    if "credential_expires_at" not in line and "rate_limit_event" not in line:
        return
    try:
        d = json.loads(line)
        if at := d.get("credential_expires_at"):
            _ends(datetime.fromisoformat(at).timestamp())
        info = d["rate_limit_info"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    kind = info.get("rateLimitType")
    seen = dict(info.get("unifiedWindows") or {}) | ({kind: info} if info.get("utilization") is not None else {})
    saw("claude", {CLAUDE[k][0]: {"used": w["utilization"], "until": w["resetsAt"], "hours": CLAUDE[k][1]}
                   for k, w in seen.items() if k in CLAUDE and w.get("utilization") is not None and w.get("resetsAt")})
    if info.get("status") == "rejected" or info.get("isUsingOverage"):  # what goes beyond the plan costs extra
        model = {"seven_day_opus": "your Opus limit", "seven_day_sonnet": "your Sonnet limit"}.get(kind, "your limit")
        refused("claude", f"You've hit {model}", info.get("resetsAt") or time.time() + UNKNOWN_S)


def _ends(at: float) -> None:
    """Claude Code does not renew every sign-in, and one for a year is over some day."""
    if at - time.time() < SOON_S:
        _ask_for_sign_in("claude", f"will not accept my sign-in any more after {clock(at)}", ends=round(at))
    elif known().get("claude", {}).get("ends") != round(at):
        with _change("claude") as a:
            a["ends"] = round(at)


def codex(got: dict) -> None:
    """What ChatGPT says about the plan: the answer to account/rateLimits/read, or one snapshot of it."""
    snap = got.get("rateLimits") or got
    seen = {}
    for w in (snap.get("primary"), snap.get("secondary")):
        if w and w.get("usedPercent") is not None and w.get("resetsAt") and w.get("windowDurationMins"):
            hours = w["windowDurationMins"] / 60
            seen["five hours" if round(hours) == 5 else "week" if round(hours) == 168 else f"{hours:.0f} hours"] = {
                "used": w["usedPercent"] / 100, "until": w["resetsAt"], "hours": hours}
    if seen:
        saw("codex", seen)
    if snap.get("rateLimitReachedType") or got.get("ordinaryUsageAllowed") is False:
        refused("codex", "the ChatGPT plan is used up", max(
            (w["until"] for w in seen.values() if w["used"] >= FULL), default=time.time() + UNKNOWN_S))
    elif seen:
        answered("codex")


def look(*accounts: str, old_s: float = FRESH_S) -> None:
    """Ask those who tell without being given work. Takes a second or two, so not while somebody waits."""
    for account in accounts or tuple(LOOKS):
        if account not in LOOKS or time.time() - known().get(account, {}).get("t", 0) < old_s:
            continue
        try:
            LOOKS[account]()
        except Exception as e:
            log.info("%s does not say how much is left: %s", NAMES[account], " ".join(str(e).split())[:200] or type(e).__name__)


def _look_codex() -> None:
    """A Codex server only for this question, with the sign-in that is there: it renews and changes nothing."""
    from teddypi.mind import models

    if models.missing("codex"):
        return
    ask = [{"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "teddypi", "version": "1"}}},
           {"method": "initialized"}, {"id": 2, "method": "account/rateLimits/read"}]
    p = subprocess.Popen([models.binary("codex"), "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, env=models.on_the_plan(CODEX_HOME=str(models.codex_home())))
    late = threading.Timer(20, p.kill)
    late.start()
    try:
        p.stdin.write("".join(json.dumps(x) + "\n" for x in ask))
        p.stdin.flush()
        for line in p.stdout:
            if (d := json.loads(line)).get("id") == 2:
                if "error" in d:
                    raise RuntimeError(str(d["error"].get("message") or d["error"]))
                return codex(d["result"])
        raise RuntimeError("it stopped without an answer")
    finally:
        late.cancel()
        p.kill()
        p.wait()


def _look_antigravity() -> None:
    """Its models are in two groups, Google's own and the others, and each has windows of its own."""
    from teddypi.mind import models

    if models.missing("antigravity"):
        return
    p = subprocess.run([models.binary("agy"), "usage", "--json"], capture_output=True, text=True, timeout=30,
                       env=models.on_the_plan())
    seen = {}
    for group in json.loads(p.stdout)["command"]["data"]["groups"]:
        whose = "Gemini" if "gemini" in group["name"].lower() else "Claude"
        for b in group["buckets"]:
            name, hours = {"weekly": ("week", 168), "5h": ("five hours", 5)}.get(b["window"], ("", 0))
            if hours and b.get("reset_time"):  # without one nothing has been used of it yet
                seen[f"{name} of {whose}"] = {"used": 1 - b["remaining_fraction"], "hours": hours,
                                              "until": datetime.fromisoformat(b["reset_time"]).timestamp()}
    saw("antigravity", seen)


def _look_eleven() -> None:
    import httpx2

    if not (key := os.environ.get("ELEVENLABS_API_KEY")):
        return
    r = httpx2.get("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": key}, timeout=8)
    r.raise_for_status()
    got, now = r.json(), time.time()
    if (until := got.get("next_character_count_reset_unix")) and got.get("character_limit"):
        saw("eleven", {"month" if until - now < 32 * 86400 else "year": {
            "used": got["character_count"] / got["character_limit"], "until": until,
            "hours": 730 if until - now < 32 * 86400 else 8766}})


LOOKS = {"codex": _look_codex, "antigravity": _look_antigravity, "eleven": _look_eleven}


# ---- the free credit of a key ---------------------------------------------------------------------------------------

def credit(account: str) -> dict | None:
    """What the owner has told him: {"usd": 100, "day": 5} is a hundred dollars a month, new on every fifth."""
    return got if (got := kept(root() / "credits.json", {}).get(account)) and got.get("usd", 0) > 0 else None


def allow(account: str, usd: float, day: int = 1) -> None:
    """Only the owner's word for it may come here: beyond the free credit a key costs money. 0 dollars: never use it."""
    if account not in KEYS or not 1 <= day <= 31 or usd < 0:
        raise ValueError(f"one of {', '.join(KEYS)}, dollars, and a day of the month")
    keep(root() / "credits.json", kept(root() / "credits.json", {}) | {account: {"usd": float(usd), "day": day}}, 0o600)
    answered(account)  # there may be more of it now


def cycle(account: str, now: float | None = None) -> tuple[float, float]:
    """From when to when this month's credit goes."""
    day, t = (credit(account) or {}).get("day", 1), datetime.fromtimestamp(now or time.time())

    def on(month: int) -> datetime:
        year, month = t.year + (month - 1) // 12, (month - 1) % 12 + 1
        return datetime(year, month, min(day, monthrange(year, month)[1]))
    first = t.month - (t < on(t.month))
    return on(first).timestamp(), on(first + 1).timestamp()


def left(account: str) -> float:
    """Dollars of this month's free credit."""
    a, since = known().get(account, {}), cycle(account)[0]
    return (credit(account) or {}).get("usd", 0.0) - (a.get("usd", 0.0) if a.get("since") == since else 0.0)


def spend(account: str, model: str, read: float, wrote: float, usd: float = 0.0) -> None:
    """Every answer that came through a key is counted here."""
    per = next((p for name, p in USD.items() if model.startswith(name)), max(USD.values()))
    since = cycle(account)[0]
    with _change(account) as a:
        a["usd"] = round((a.get("usd", 0.0) if a.get("since") == since else 0.0) + usd
                         + ((read or 0) * per[0] + (wrote or 0) * per[1]) / 1e6, 6)
        a["since"] = since


def searched(account: str, times: int) -> float:
    """A model has looked that often into the web for an answer. What that costs in dollars, which goes into `spend`: Google gives
    away the first ones of a month."""
    since = cycle(account)[0]
    with _change(account) as a:
        month, before = a.get("searched", (since, 0))
        before = before if month == since else 0
        a["searched"] = [since, before + times]
    return max(0, before + times - max(before, SEARCHES_FREE)) * SEARCH_USD


def pi_is_over() -> bool:
    return time.strftime("%Y-%m-%d") > PI_ENDS


# ---- in words -------------------------------------------------------------------------------------------------------

def clock(t: float) -> str:
    """'6:20 PM', 'Thursday 8 AM', 'January 5'"""
    at, now = datetime.fromtimestamp(t), datetime.now()
    clock = at.strftime("%-I:%M %p" if at.minute else "%-I %p")
    if at.date() == now.date():
        return clock
    return at.strftime("%A ") + clock if at - now < timedelta(days=6) else at.strftime("%B %-d")


def _until(account: str) -> float:
    """When what is used up starts again."""
    outs = [o["until"] for o in known().get(account, {}).get("out", {}).values()]
    full = [w["until"] for w in windows(account).values() if w["used"] >= FULL]
    return max((t for t in (*outs, *full) if t > time.time()), default=cycle(account)[1])


def _rest(account: str, all_of_it: bool = True) -> str:
    """"60% of the five hours left until 6:20 PM, 30% of the week left until Thursday 8 AM", or only the one that ends him first."""
    if account in KEYS:
        if not (c := credit(account)):
            return ""
        return f"${left(account):.2f} of ${c['usd']:.0f} free credit left until {clock(cycle(account)[1])}"
    rows = sorted(windows(account).items(), key=lambda x: x[1]["used"], reverse=True)[:None if all_of_it else 1]
    return ", ".join(f"{1 - w['used']:.0%} of the {name} left until {clock(w['until'])}" for name, w in rows)


def table() -> list[dict]:
    """Every account and what he knows of it, in words."""
    from teddypi.mind import models

    return [{"account": name, "name": NAMES[name], "missing": models.missing(name), "resting": (rests := resting(name)),
             "left": _rest(name) or ("Ready. Google does not say how much is left." if name == "pi" and not rests else ""),
             "until": _until(name) if rests else None, "sign_in": "shut_out" in known().get(name, {})}
            for name in _all()]


def _all() -> list[str]:
    return [name for name in (*PLANS, *KEYS, "eleven") if name != "pi" or not pi_is_over()]


def says(*names: str) -> str:
    """How much is left, in sentences he can say. `look` first for the newest."""
    said = []
    for name in names or _all():
        if "shut_out" in known().get(name, {}):
            said.append(f"{NAMES[name]} needs a new sign-in.")
        elif resting(name):
            said.append(f"{NAMES[name]} is used up until {clock(_until(name))}.")
        elif rest := _rest(name, all_of_it=False):
            said.append(f"{NAMES[name]} has {rest}.")
    return " ".join(said) or "Nobody has told me yet how much is left."
