"""What Teddy wants and what he still has to say: the goal ledger, the skill ladder, the inbox and the autonomy state.

Small JSON files in the brain dir, written by the voice service, autonomy sessions and the `teddy` CLI, possibly at the same
time: every write holds an fcntl lock on its .lock and replaces the file atomically. ensure() creates and seeds the
directory on first use. What he remembers is next to them in memory.sqlite (teddypi.mind.memory).
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import re
import threading
import time
from pathlib import Path

from teddypi.brain import root
from teddypi.core.files import keep, kept
from teddypi.mind.memory import memory, remember_event

NOTES_MAX = 10  # notes kept per goal (the memory has them all)
STATES = ("proposed", "active", "paused", "blocked", "done", "dropped")
OPEN = ("proposed", "active", "paused", "blocked")
GOAL_FIELDS = {"title", "why", "origin", "priority", "state", "success", "next_step", "notes", "attempts",
               "last_worked", "blocked_on", "evidence", "needs_body", "rung", "kind", "tier", "created", "closed"}
WANDER_MIN = 30  # `teddy autonomy wander` without minutes
AUTONOMY_DEFAULTS = {"paused_until": 0, "body_paused_until": 0, "run_now": False, "wander_until": 0, "stop_at": 0,
                     "dream_mode": "auto", "day": "", "tokens_today": 0,
                     "sessions_today": 0, "last_session_end": 0, "goal_sessions": {}}


# ---- locking and files ----------------------------------------------------------------------------------------------

_rlock = threading.RLock()
_depth = 0


@contextlib.contextmanager
def locked():
    """Exclusive lock for read-modify-write; re-entrant within the process (flock on a second fd would deadlock)."""
    global _depth
    with _rlock:
        if _depth:
            _depth += 1
            try:
                yield
            finally:
                _depth -= 1
            return
        ensure()
        with open(root() / ".lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            _depth = 1
            try:
                yield
            finally:
                _depth = 0
                fcntl.flock(f, fcntl.LOCK_UN)


def _write_json(path: Path, data) -> None:
    keep(path, json.dumps(data, indent=1, ensure_ascii=False) + "\n")


_ensured: set[str] = set()


def ensure() -> Path:
    """Create the brain dir with its seed files (idempotent, cheap after the first call per directory)."""
    d = root()
    if str(d) in _ensured and (d / "goals.json").exists():
        return d
    (d / "learning").mkdir(parents=True, exist_ok=True)
    if not (d / "inbox.md").exists():
        keep(d / "inbox.md", "# Inbox: tell the owner next time they talk\n")
    for name, data in (("goals.json", {"next": len(SEED_GOALS) + 1, "goals": _seed_goals()}),
                       ("autonomy.json", dict(AUTONOMY_DEFAULTS)), ("curriculum.json", SEED_CURRICULUM)):
        if not (d / name).exists():
            _write_json(d / name, data)
    _ensured.add(str(d))
    if kept(d / "curriculum.json", {}).get("ladder") != LADDER:
        _new_ladder()
    return d


def _oneline(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def journal(kind: str, text: str, t: float | None = None) -> None:
    """Something he did or that went on inside him (goal, task, autonomy, learn, code, note): an event in his memory."""
    remember_event(re.sub(r"\W", "", str(kind or "note").lower()) or "note", text, t=t)


# ---- goals ---------------------------------------------------------------------------------------------------------

def _load() -> dict:
    data = kept(ensure() / "goals.json", None)
    if not isinstance(data, dict) or not isinstance(data.get("goals"), list):
        data = {"next": 1, "goals": []}
    return data


def _save(data: dict) -> None:
    _write_json(root() / "goals.json", data)


def list_goals(states=None) -> list[dict]:
    """All goals (or those in `states`, a state name or a list), in ledger order."""
    if isinstance(states, str):
        states = [states]
    return [g for g in _load()["goals"] if not states or g.get("state") in states]


def get_goal(gid: str) -> dict | None:
    gid = _gid(gid)
    return next((g for g in _load()["goals"] if g.get("id") == gid), None)


def _gid(gid) -> str:
    gid = str(gid).strip()
    return gid if gid.startswith("g") else f"g{gid}"


def _check(fields: dict) -> None:
    bad = set(fields) - GOAL_FIELDS
    if bad:
        raise ValueError(f"unknown goal field(s): {', '.join(sorted(bad))}")
    if "state" in fields and fields["state"] not in STATES:
        raise ValueError(f"state must be one of {', '.join(STATES)}")
    if "priority" in fields:
        fields["priority"] = min(5, max(1, int(fields["priority"])))
    if "origin" in fields and fields["origin"] not in ("owner", "self"):
        raise ValueError("origin must be owner or self")


def add_goal(title: str, why: str = "", origin: str = "self", priority: int = 3, success: str = "",
             next_step: str = "", needs_body: bool = False, state: str | None = None, **extra) -> str:
    """Add a goal and return its id ("g12"). Owner goals start active, self goals proposed. An open goal with the same
    title is returned instead of a duplicate."""
    title = _oneline(title)
    if not title:
        raise ValueError("a goal needs a title")
    fields = {"why": _oneline(why), "origin": origin, "priority": priority, "success": _oneline(success),
              "next_step": _oneline(next_step), "needs_body": bool(needs_body),
              "state": state or ("active" if origin == "owner" else "proposed"), **extra}
    _check(fields)
    with locked():
        data = _load()
        for g in data["goals"]:
            if g.get("state") in OPEN and g.get("title", "").lower() == title.lower():
                return g["id"]
        gid = f"g{data['next']}"
        data["next"] += 1
        data["goals"].append(_goal(gid, title, **fields))
        _save(data)
        journal("goal", f"new {gid} ({fields['origin']}, p{fields['priority']}, {fields['state']}): {title}")
    return gid


def _goal(gid: str, title: str, **fields) -> dict:
    g = {"id": gid, "title": title, "why": "", "origin": "self", "priority": 3, "state": "proposed", "success": "",
         "next_step": "", "notes": [], "attempts": 0, "last_worked": 0, "blocked_on": "", "evidence": [],
         "needs_body": False, "created": round(time.time())}
    g.update(fields)
    return g


def update_goal(gid: str, **fields) -> dict:
    """Change goal fields (see GOAL_FIELDS; `evidence` given as a string is appended). Returns the goal. Closing a
    goal that carries a curriculum `rung` marks that rung done."""
    _check(fields)
    gid = _gid(gid)
    with locked():
        data = _load()
        g = next((x for x in data["goals"] if x.get("id") == gid), None)
        if g is None:
            raise KeyError(f"no goal {gid}")
        if isinstance(fields.get("evidence"), str):
            fields["evidence"] = (g.get("evidence") or []) + [fields["evidence"]]
        old = g.get("state")
        g.update(fields)
        if g.get("state") in ("done", "dropped") and old not in ("done", "dropped"):
            g["closed"] = round(time.time())
        _save(data)
        if g.get("state") != old:
            why = f": {g['blocked_on']}" if g["state"] == "blocked" and g.get("blocked_on") else ""
            journal("goal", f"{gid} {old} -> {g['state']}{why} ({g['title']})")
            if g["state"] == "done" and g.get("rung"):
                _rung_done(g["rung"], gid)
    return g


def note_goal(gid: str, text: str) -> dict:
    """Add a progress note (last NOTES_MAX kept; all of them go to the journal) and stamp last_worked."""
    text = _oneline(text)
    gid = _gid(gid)
    with locked():
        data = _load()
        g = next((x for x in data["goals"] if x.get("id") == gid), None)
        if g is None:
            raise KeyError(f"no goal {gid}")
        now = round(time.time())
        g["notes"] = ((g.get("notes") or []) + [{"t": now, "text": text}])[-NOTES_MAX:]
        g["last_worked"] = now
        _save(data)
        journal("goal", f"{gid}: {text}")
    return g


def next_goal(body_ok: bool, exclude=()) -> dict | None:
    """What to work on: owner active goals by priority, then self active, then self proposed. Goals marked
    needs_body are skipped when the body can't be used; ids in `exclude` are skipped."""
    order = [("owner", "active"), ("self", "active"), ("self", "proposed")]
    goals = [g for g in list_goals(("active", "proposed")) if g.get("id") not in exclude
             and (body_ok or not g.get("needs_body")) and (g.get("origin", "self"), g.get("state")) in order]
    if not goals:
        return None
    return min(goals, key=lambda g: (order.index((g.get("origin", "self"), g["state"])), g.get("priority", 3),
                                     _num(g["id"])))


def _num(gid: str) -> int:
    try:
        return int(gid.lstrip("g"))
    except ValueError:
        return 1 << 30


def goal_line(g: dict) -> str:
    """One-line digest: "g3 [active owner p2 body] Walk 1 m ... | next: ...". """
    tags = " ".join(x for x in (g.get("state"), g.get("origin"), f"p{g.get('priority', 3)}",
                                "body" if g.get("needs_body") else "") if x)
    s = f"{g['id']} [{tags}] {g.get('title', '')}"
    if g.get("state") == "blocked" and g.get("blocked_on"):
        s += f" | blocked on: {g['blocked_on']}"
    elif g.get("next_step"):
        s += f" | next: {g['next_step']}"
    return s


# ---- curriculum ----------------------------------------------------------------------------------------------------

def curriculum() -> list[dict]:
    data = kept(ensure() / "curriculum.json", SEED_CURRICULUM)
    return data.get("rungs", []) if isinstance(data, dict) else []


def next_rung(body_ok: bool) -> dict | None:
    """First rung not done whose prerequisites are done and that has no open goal yet."""
    rungs = curriculum()
    done = {r["id"] for r in rungs if r.get("done")}
    taken = {g.get("rung") for g in list_goals(OPEN)}
    for r in rungs:
        if (not r.get("done") and r["id"] not in taken and set(r.get("prereq", [])) <= done
                and (body_ok or not r.get("needs_body", True))):
            return r
    return None


def _rung_done(rid: str, gid: str) -> None:
    path = root() / "curriculum.json"
    data = kept(path, SEED_CURRICULUM)
    for r in data.get("rungs", []):
        if r["id"] == rid and not r.get("done"):
            r["done"], r["done_by"], r["done_t"] = True, gid, round(time.time())
            _write_json(path, data)
            journal("learn", f"curriculum rung {rid} done ({gid})")


# ---- inbox ---------------------------------------------------------------------------------------------------------

def _inbox_items(text: str) -> list[str]:
    return [x[2:].strip() for x in text.splitlines() if x.startswith("- ")]


def inbox_add(text: str) -> int:
    """Queue something to tell the owner next time he talks; returns the number of queued items."""
    text = _oneline(text)
    path = ensure() / "inbox.md"
    with locked():
        cur = path.read_text() if path.exists() else "# Inbox\n"
        if text and text not in _inbox_items(cur):
            cur = cur.rstrip("\n") + f"\n- {text}\n"
            keep(path, cur)
        return len(_inbox_items(cur))


def inbox_list() -> list[str]:
    try:
        return _inbox_items((ensure() / "inbox.md").read_text())
    except OSError:
        return []


def inbox_take() -> list[str]:
    """Return and clear the inbox."""
    path = ensure() / "inbox.md"
    with locked():
        text = path.read_text() if path.exists() else ""
        items = _inbox_items(text)
        if items:
            keep(path, "\n".join(x for x in text.splitlines() if not x.startswith("- ")).rstrip("\n") + "\n")
    return items


# ---- autonomy state ------------------------------------------------------------------------------------------------

def _today() -> str:
    return time.strftime("%Y-%m-%d")


def autonomy_state() -> dict:
    """autonomy.json with defaults; the per-day counters read as zero on a new day."""
    st = {**AUTONOMY_DEFAULTS, **kept(ensure() / "autonomy.json", {})}
    if st.get("day") != _today():
        st.update(day=_today(), tokens_today=0, sessions_today=0, goal_sessions={})
    return st


def set_autonomy(**kw) -> dict:
    """Merge fields into autonomy.json (unknown keys allowed, for the scheduler's own bookkeeping); returns it."""
    with locked():
        st = autonomy_state()
        st.update(kw)
        _write_json(root() / "autonomy.json", st)
    return st


# ---- snapshot ------------------------------------------------------------------------------------------------------

def memory_snapshot(max_chars: int = 8000) -> str:
    """What a fresh thread should know: what matters now from his memory, the top open goals and the inbox count."""
    goals = sorted(list_goals(("active", "proposed")),
                   key=lambda g: (g.get("origin") != "owner", g.get("priority", 3), g["state"] != "active",
                                  _num(g["id"])))
    tail = ["## Goals (teddy goal list)"] + [f"- {goal_line(g)}" for g in goals[:6]]
    if len(goals) > 6:
        tail.append(f"- (+{len(goals) - 6} more)")
    if n := len(inbox_list()):
        tail.append(f"\nInbox: {n} thing(s) to tell your human (teddy inbox).")
    goals_text = "\n".join(tail)
    return (memory().working(max(1000, max_chars - len(goals_text))) + "\n\n" + goals_text).strip()


# ---- seeds ---------------------------------------------------------------------------------------------------------

def _rung(rid, title, why, prereq, target, how, needs_body=True) -> dict:
    return {"id": rid, "title": title, "why": why, "prereq": prereq, "target": target, "how": how, "needs_body": needs_body,
            "done": False}


LADDER = 2  # of these rungs. One more with every change of them: every Teddy takes over the new ones (`_new_ladder`)
SEED_CURRICULUM: dict = {"ladder": LADDER, "note": "Skill ladder (docs/BODY_LEARNING.md). A rung unlocks when its prereqs "
                                                   "are done; closing its goal marks it done.", "rungs": [
    _rung("new_moves", "Try every move that my body has never done",
          "My simulator says that they hold up. Whether they do only my body can say.", [],
          "`teddypi-lab practise` ends with \"I have tried them all\", and a note names those that tipped me over",
          "`uv run teddypi-lab practise --minutes 10` says of each one how it went. Once my joints are below 50 C again: the "
          "next ten minutes"),
    _rung("quarter_turns", "Turn a quarter round, to the left and to the right",
          "Whoever calls me often stands beside or behind me.", [],
          "five times each way 90 degrees, give or take 12, without a fall, and a note with the degrees and seconds of each",
          'turn({to: "left", degrees: 90}) and turn({to: "right", degrees: 90}) by turns; turned_deg in the answer says how far'),
    _rung("there_and_back", "Go five steps ahead and find back to my place", "Every errand ends with the way back.", [],
          "five times within 10 cm and 12 degrees of my place (away_cm and turned_deg of `tether` in status), without a fall",
          'look whether the floor ahead is free, move({direction: "forward", steps: 5}), then go({to: "my_place"})'),
    _rung("hiwonder", "Try the moves that Hiwonder recorded",
          "They were made on a body like mine, and mine has not done them yet.", ["new_moves"],
          "each of the 73 that hold in my simulator tried once, and a note names those that tipped me over",
          "`uv run python tools/try_moves.py --original`: ten minutes, the gentlest first; with names behind it only these"),
    _rung("own_chest", "Find out how much of my own chest stands before my eyes",
          "It hides what lies right before my toes, and nobody has measured it on me.", [],
          "one lesson with the share of the picture that my own body takes up, my head straight ahead and told to look down "
          "35, 41, 45, 51 and 55 degrees, and how many cm before my toes the floor begins",
          "look({tilt_deg: -35}) and so on, each with a snapshot; something that lies at my feet says how far away it is"),
    _rung("better_steps", "Find better steps, and let the carpet decide",
          "What I find in my simulator counts only when my carpet agrees.", ["there_and_back"],
          "one comparison is over, and a note says which steps won",
          'lab_dream({about: "walk", seconds: 600}) looks for them (also turn, side_step, walk_back, walk_fast), and '
          "`uv run teddypi-lab practise` walks with them and with my usual ones by turns"),
    _rung("own_dance", "Make up a dance and dance it to its end", "Somebody might like it.", ["new_moves"],
          "danced once to its end on my body without a fall, and its name is in the inbox",
          'lab_dream({about: "dance", seconds: 300}), then lab_moves() and lab_run() with the one I like best'),
    _rung("own_gesture", "Invent a gesture that nobody gave me", "Then something I do is only mine.", ["own_dance"],
          "three times on my body without a fall, saved with a name and a sentence about it, and its name is in the inbox",
          "lab_moves() for the directions and limits of my joints, lab_try() until it passes, lab_save(), lab_run()"),
]}


SEED_GOALS: list[dict] = [
    *({"title": r["title"], "why": r["why"], "success": r["target"], "next_step": r["how"], "needs_body": True,
       "priority": n, "rung": r["id"]} for r, n in zip(SEED_CURRICULUM["rungs"], (1, 1, 2, 2))),
    dict(title="Know the home: map rooms and objects", priority=4, needs_body=True,
         why="To go places and fetch things I must know where they are.",
         success="teddy recall home gives the rooms, their connections and the main objects with where they are",
         next_step="look around from my place, note what I see (teddy remember --kind home)"),
    dict(title="Answer faster and never miss a request", priority=3, needs_body=False,
         why="A companion who is slow or has to be told twice is not much of a companion.",
         success="teddy history shows >= 9/10 spoken requests handled exactly once and the first motion after 'wave' < 2 s",
         next_step="compare what was heard with what was done (teddy history --days 1); fix the top cause with a tested "
                   "commit"),
]


def _seed_goals() -> list[dict]:
    return [_goal(f"g{i}", g["title"], origin="owner", state="active",
                  **{k: v for k, v in g.items() if k != "title"}) for i, g in enumerate(SEED_GOALS, 1)]


def _new_ladder() -> None:
    """The newest ladder takes the place of the one he has. What he has done of it stays done, and goals from rungs that are
    gone are dropped. Its first rungs are goals at once: else they would wait until all his others are through."""
    with locked():
        path = root() / "curriculum.json"
        old = kept(path, {})
        if old.get("ladder") == LADDER:  # another of his programs was quicker
            return
        done = {r["id"]: {k: v for k, v in r.items() if k.startswith("done")} for r in old.get("rungs", []) if r.get("done")}
        rungs = [r | done.get(r["id"], {}) for r in SEED_CURRICULUM["rungs"]]
        _write_json(path, SEED_CURRICULUM | {"rungs": rungs})
        now, data = round(time.time()), _load()
        for g in data["goals"]:
            if g.get("state") in OPEN and g.get("rung") and g["rung"] not in {r["id"] for r in rungs}:
                note = {"t": now, "text": "There is a new ladder, without this rung."}
                g.update(state="dropped", closed=now, notes=[*(g.get("notes") or []), note][-NOTES_MAX:])
        _save(data)
        for g in SEED_GOALS:
            if "rung" in g and g["rung"] not in done:
                add_goal(**g, origin="owner")
