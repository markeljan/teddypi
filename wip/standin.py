"""His settings for trials: the real names, sentences and questions, but the values belong to one conversation, and nothing
is written down."""
import math
import time
from contextvars import ContextVar

from teddypi.core import settings as real
from teddypi.motion import usual as usual_py

MINE: ContextVar[dict] = ContextVar("mine")
WAVES = ("wave_right", "wave_left", "wave_big", "wave_both", "wave_small")
if not real._moves():  # until motion/usual.py is there
    real._moves = lambda: [real.Setting("usual wave", "Which wave he does when nobody says which one.", options=WAVES, show="wave",
                                        also="move default always", has=(lambda: ("wave_right", "wave_right"), None))]
LISTED = {s.name: s for s in real._listed()}
START = {name: value[1] for name, value in real._values(LISTED.values()).items()}
START |= {name: True for name in ("neck turning", "head may turn") if name in LISTED}  # as it is on him
names, spoken, AS_MADE = real.names, real.spoken, real.AS_MADE


def fresh() -> None:
    MINE.set({"now": dict(START), "asked": {}, "log": [], "spoken_t": 0.0})


def heard() -> None:
    MINE.get()["spoken_t"] = time.monotonic()


def _told(row: dict) -> dict:
    now = MINE.get()["now"]
    if row["name"] not in now:
        return row
    row, made = {k: v for k, v in row.items() if k != "default"}, MINE.get().get("made", {}).get(row["name"], START[row["name"]])
    return row | {"value": now[row["name"]]} | ({"default": made} if made != now[row["name"]] else {})


def find(words: str = "", n: int = 5) -> list[dict]:
    if not words.strip():
        return [_told(real._tell(LISTED[k], v, START[k])) for k, v in MINE.get()["now"].items() if v != START[k]][:n]
    return [_told(row) for row in real.find(words, n)]


def change(name: str, value, why: str = "", by: str = "", default: bool = False) -> dict:
    said, me = " ".join(name.lower().split()), MINE.get()
    if said not in LISTED and said.startswith("usual ") and (own := real._moves(said[6:].replace(" ", "_"))):
        LISTED[own[0].name], START[own[0].name] = own[0], own[0].has[0]()[1]
    s = LISTED.get(said) or LISTED.get(said.replace(" ", "_").replace("usual_", "usual "))
    if s and s.name[6:] in usual_py.walks() and str(value) not in ("default", "normal"):
        usual_py.change(s.name[6:], value)  # it may refuse
    if s is None:
        raise ValueError(f"I have no setting called {name}")
    was = me["now"].get(s.name, START[s.name])
    new = real._wanted(s, value, was, START[s.name]) if not name.startswith("usual ") else (
        START[s.name] if str(value) in ("default", "normal") else str(value).replace(" ", "_"))
    told = {"name": s.name, "was": was, "is": new, "unit": s.unit}
    made = me.setdefault("made", {}).get(s.name, START[s.name])
    into = {"default": "It goes into my code as the default, and to GitHub once its tests are through." if new != made else
            "That is how I am made already."} if default else {}
    if default:
        me["made"][s.name] = new
    if new == was and not (default and new != made):
        return {"ok": True, **told, "note": "it was that already"} | into
    if s.off(new, START[s.name]) > max(s.off(was, START[s.name]), 0.0) and me["spoken_t"] <= me["asked"].get(s.name, math.inf):
        me["asked"][s.name] = time.monotonic()
        return {"ok": False, "ask": f"{s.risk} Do you really want {s.name} to be {spoken(new, s.unit)}?"}
    me["now"][s.name] = new
    if new in usual_py.walks():  # in a run dir of its own
        usual_py.change(s.name[6:], new)
    me["log"].append((s.name, was, new, why, time.time()))
    return {"ok": True, **told, **({"show": s.show} if s.show else {}), **into}


def undo(name: str = "") -> dict:
    me = MINE.get()
    if not me["log"]:
        raise ValueError("there is nothing to take back")
    if name and me["log"][-1][0] != name:  # he takes both back, the last one first
        me["log"].append(me["log"].pop(max(i for i, row in enumerate(me["log"]) if row[0] == name)))
    name, was, now, *_ = me["log"].pop()
    me["now"][name] = was
    if name[6:] in usual_py.walks():
        usual_py.change(name[6:], was)
    return {"ok": True, "name": name, "was": now, "is": was, "unit": LISTED[name].unit, "show": LISTED[name].show}


def walks(move: str, how: str) -> None:
    """He has found a way of his own to walk, and it has won on his carpet."""
    row = real._moves(move)[0]
    LISTED[row.name], START[row.name] = row, move
    MINE.get()["now"][row.name] = how
    usual_py.change(move, how)


def usual(name: str) -> str:
    return name


KEEP = 300


def lately(n: int = 10) -> list[dict]:
    return [{"name": name, "was": was, "is": new, "why": why, "t": t} for name, was, new, why, t in reversed(MINE.get()["log"][-n:])]
