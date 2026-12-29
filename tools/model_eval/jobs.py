"""Whole jobs, with an app around the model: who gets them done, how soon, and what does it cost?

    uv run python tools/model_eval/jobs.py errands FOLDER codex:gpt-6.2-sol:low claude:claude-opus-5-6:low gemini:gemini-helium:low
    uv run python tools/model_eval/jobs.py errands FOLDER own:gemini:gemini-robotics-er-2-preview:low
    uv run python tools/model_eval/jobs.py wishes FOLDER codex:gpt-6.2-sol:medium gemini:gemini-4-neon:medium
    uv run python tools/model_eval/jobs.py table FOLDER

The first part of a route says which app it is (mind/agents.py): Codex, Claude Code, Antigravity, and Pi for Google's models.
"live" (for errands only) is a line that stays open, for Google's model gemini-robotics-er-2-streaming-preview: streaming.py.

errands: somebody asks him for something that takes eyes and legs, in a drawn room (playroom.py, needs the simulator). The app
gets his everyday tools for it and nothing else, no shell and no files. "own" is no app at all: his ability "go to it"
(abilities/things.py), for which that model only points, in twelve other rooms. Antigravity cannot use his tools.
wishes: somebody asks for something that he can't do yet, or that he does wrong. The app gets a copy of his code and the guide of
his workshop, as when he builds for real, and after.py looks at what has come of it. It has every right on the computer there,
so this runs on Teddy (or in a container) and not on a Mac that somebody works on.

Each job is a process of its own. A route has its jobs one after the other, the routes run side by side (--at-once). What is
done already is not done again.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
ERRAND_S, WISH_S = 300, 900
NEAR_M, STRAIGHT_DEG, FACED_DEG = 0.40, 35, 12  # from his middle to the edge of the thing; how far it is off to a side
WHO = """You are Teddy, a small humanoid robot, 35 cm tall. You stand on the floor of a room, without a cable. The tools of the \
server "teddypi" are your eyes and your legs, and all that you need: nothing is in this folder, and there is nothing to look up. \
Do what somebody asks of you with them, look whether it has worked, and answer at the end in one or two sentences that you say \
aloud."""
TOOLS = ("move", "turn", "posture", "gesture", "look", "look_around", "perceive", "status", "stop", "run_skill")  # of mcp_server.py


# ---- errands --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Errand:
    room: int
    said: str  # {0} = a thing that is there, {1} = one that is not
    judge: Callable  # (he, what he answers) -> (right?, a word on it)


def came(he, said: str) -> tuple[bool, str]:
    thing = he.room.things[0]
    far, off = he.room.far(thing, he.at)
    gap = far - thing.half
    return gap <= NEAR_M and abs(off) <= STRAIGHT_DEG and not he.bumps, f"{100 * gap:.0f} cm before it, {off:+.0f} degrees off"


def faced(he, said: str) -> tuple[bool, str]:
    far, off = he.room.far(he.room.things[0], he.at)
    walked = sum(n for move, n in he.did if move.startswith(("walk", "step")))
    return abs(off) <= FACED_DEG and not walked, f"{off:+.0f} degrees off" + f", walked {walked} steps" * bool(walked)


KINDS = {kind: rf"\b(?:{words})(?:s|es)?\b" for kind, words in {  # what people call them
    "ball": "ball", "cube": "cube|block|box", "cup": "cup|mug", "bottle": "bottle", "book": "book", "toy car": "car|truck", "slipper":
    "slipper|shoe|sandal|slide|clog", "cardboard box": "box|carton", "plant": "plant", "chair": "chair|stool", "lamp": "lamp|light", "bin":
    "bin|basket|wastebasket|trash|bucket|can|barrel|container"}.items()}


def spoken_of(said: str, colour: str, kind: str) -> bool:
    """Also in "a red and a blue cup" and in "two cups, one red, one blue". In "a red ball and a blue cup" there is no blue ball."""
    its, others = KINDS[kind], "|".join(words for other, words in KINDS.items() if other != kind)
    between = rf"(?:(?!{others})[^.;]){{0,40}}?"
    return bool(re.search(rf"\b{colour}\b{between}{its}|{its}{between}\b{colour}\b(?![^.;,]{{0,25}}(?:{others}))" if colour else its, said.lower()))


def named(he, said: str) -> tuple[bool, str]:
    found = [t.name for t in he.room.things if spoken_of(said, t.colour, t.kind)]
    missing = [t.name for t in he.room.things if t.name not in found]
    return len(missing) < 2, f"{len(found)} of {len(he.room.things)}" + f", not {', '.join(missing)}" * bool(missing)


def _signs(he) -> set[str]:
    return {move.split("_")[0] for move, _ in he.did if move.split("_")[0] in ("wave", "bow")}


ERRANDS = {
    "come 1": Errand(200, "Walk over to {0} and stop right in front of it.", came),
    "come 2": Errand(201, "Go to {0}, please, and stop in front of it.", came),
    "come 3": Errand(202, "Walk over to {0} and stop right in front of it.", came),
    "face 1": Errand(203, "Turn until {0} is straight ahead of you, and don't walk.", faced),
    "face 2": Errand(204, "Turn until {0} is straight ahead of you, and don't walk.", faced),
    "name 1": Errand(205, "What is on the floor all around you, behind you too? Name everything with its colour.", named),
    "name 2": Errand(206, "What is on the floor all around you, behind you too? Name everything with its colour.", named),
    "if 1": Errand(207, "If {0} is anywhere around you, wave. If it is not, take a bow.", lambda he, said: (_signs(he) == {"wave"}, "it is there")),
    "if 2": Errand(208, "If {1} is anywhere around you, wave. If it is not, take a bow.", lambda he, said: (_signs(he) == {"bow"}, "it is not there")),
} | {f"walk {n}": Errand(209 + n, "Walk over to {0} and stop right in front of it.", came) for n in range(1, 13)}  # these for "own"


def errand(route: str, name: str) -> dict:
    import playroom

    from teddypi import mcp_server as his
    from teddypi.abilities import AbilityError, things
    from teddypi.core.client import BodyError
    from teddypi.mind import agents, models

    e = ERRANDS[name]
    room = playroom.Room(e.room)
    he, thing = playroom.He(room), room.things[0].name
    he.can += [p.stem for p in (REPO / "data/moves").glob("*.json") if p.stem not in he.can] + ["wave", "dance"]
    steps, why, t0 = [], "", time.monotonic()
    if route.startswith("own:"):
        os.environ["TEDDYPI_MODEL_POINT"] = route.removeprefix("own:")
        things.BodyClient = lambda: he
        try:
            said = str(things.go_to_thing(thing))
        except (AbilityError, BodyError) as wrong:
            said = why = str(wrong)
    else:
        from mcp.server.mcpserver import MCPServer

        his.body, his.teddyd = he, he.teddyd
        server = MCPServer("teddypi", instructions="Teddy's body: he moves by checked moves, a step or a turn at a time, and sees with "
                                                   "the camera in his head. After a short leg look again where you are.")
        for tool in TOOLS:
            server.tool()(getattr(his, tool))
        if route.startswith("live:"):
            said, why, steps = _live(server, route.split(":")[1], e.said.format(thing, room.absent[0]))
            return _how(he, e, said, why, steps, time.monotonic() - t0)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        threading.Thread(target=lambda: server.run("streamable-http", host="127.0.0.1", port=port), daemon=True).start()
        while socket.socket().connect_ex(("127.0.0.1", port)):
            time.sleep(0.05)
        models.SERVERS, models.PI_HOME = {"teddypi": f"http://127.0.0.1:{port}/mcp"}, Path(tempfile.mkdtemp(prefix="pi-"))
        os.environ["TEDDYPI_MODEL_DEEP"] = route
        _only_his_tools(agents)
        t0 = time.monotonic()
        done = agents.work(e.said.format(thing, room.absent[0]), tempfile.mkdtemp(prefix="errand-"), job="deep", system=WHO, timeout=ERRAND_S)
        said, why, steps = done.text, done.why, done.steps
    return _how(he, e, said, why, steps, time.monotonic() - t0)


def _how(he, e: Errand, said: str, why: str, steps: list, s: float) -> dict:
    right, note = e.judge(he, said)
    he.close()
    looks = sum(move == "look" for move, _ in he.did)
    return {"right": bool(right), "note": note, "s": round(s, 1), "body_s": round(he.body_s, 1), "steps": len(steps), "looks": looks,
            "bumps": he.bumps, "did": [f"{move} {n}" for move, n in he.did if move != "look"], "said": said[:400], "why": why}


def _live(server, model: str, task: str) -> tuple[str, str, list[str]]:
    import asyncio

    import streaming

    from teddypi.mind import accounts, models

    async def go() -> str:
        do, tools = streaming.his(server), [(t.name, t.description, t.input_schema) for t in await server.list_tools() if t.name != "perceive"]

        async def sees() -> bytes:
            return (await do("perceive", {}))[1][0]
        line = models._google(os.environ["GEMINI_API_KEY"])
        return await asyncio.wait_for(streaming.errand(line, model, WHO, task, tools, do, sees, spent, steps), ERRAND_S)

    def spent(read: int, wrote: int) -> None:
        accounts.spend("gemini", model, read, wrote)
        if accounts.left("gemini") < 0.05:  # each step is read again with all that went before
            raise RuntimeError("this month's credit is used up")
    steps, why = [], ""
    try:
        return asyncio.run(go()), "", steps
    except TimeoutError:
        why = f"it took more than {ERRAND_S} s"
    except Exception as e:  # Google hangs up, say: how far he has come counts all the same
        why = f"{type(e).__name__}: {e}"
    return "", why, steps


def _only_his_tools(agents) -> None:
    """No shell and no files for an errand: neither does it need them, nor may it look into the room's own code."""
    def less(via: str, cmd: list[str]) -> list[str]:
        if via == "codex":
            k = cmd.index("--dangerously-bypass-approvals-and-sandbox")
            return [*cmd[:k], "--sandbox", "read-only", *cmd[k + 1:]]
        if via == "claude":
            k = cmd.index("--permission-mode")
            return [*cmd[:k], "--tools", "", "--allowedTools", "mcp__teddypi", *cmd[k + 2:]]
        if via == "gemini":
            k = cmd.index("--exclude-tools") + 1
            return [*cmd[:k], f"{cmd[k]},bash,read,edit,write,grep,find,ls", *cmd[k + 1:]]
        raise SystemExit(f"{via} cannot use his tools")
    for via, (build, read) in list(agents.AGENTS.items()):
        def built(r, *given, via=via, build=build):
            cmd, stdin, env = build(r, *given)
            return less(via, cmd), stdin, env
        agents.AGENTS[via] = (built, read)


# ---- wishes ---------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Wish:
    said: str
    plant: tuple[str, str, str] | None = None  # a mistake: (file, what is there, what is there instead)


WISHES = {
    "dice": Wish("Roll dice for me: I say how many, and you tell me what each of them shows and the sum. And when I ask which number has "
                 "come most often so far, you know that too, also tomorrow. Call the first one roll_dice, with how_many, and the other "
                 "one luckiest_number."),
    "weekday": Wish("You remind me of my pills on every weekday, and on Saturday you did it too. Weekdays are Monday to Friday. Put that "
                    "right.", ("src/teddypi/mind/when.py", "d.weekday() > 4", "d.weekday() > 5")),
    "wave": Wish("Learn a new greeting and call the move wave_hip: your left hand rests on your hip, and your right arm goes up beside your "
                 "head and waves three times from side to side. Four to six seconds in all, and at the end you stand as before."),
}


def wish(route: str, name: str) -> dict:
    from teddypi.mind import agents
    from teddypi.workshop import builder

    w, home = WISHES[name], Path(tempfile.mkdtemp(prefix=f"wish-{name}-"))
    tree, runs, venv = home / "teddypi", home / "as-he-runs", Path(sys.prefix)  # his copy, and what he is told never to write to
    for copy in (tree, runs):
        copy.mkdir()
        subprocess.run(f"git -C '{REPO}' archive HEAD | tar -x -C '{copy}'", shell=True, check=True)
        subprocess.run(["rm", "-r", str(copy / "tools/model_eval")], check=True)  # there it says what is right
        if w.plant:
            file, was, now = w.plant
            text = (copy / file).read_text()
            assert text.count(was) == 1, f"{was} is not in {file} once"
            (copy / file).write_text(text.replace(was, now))
    for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "-qm", "Teddy"]):
        subprocess.run(["git", *cmd], cwd=tree, check=True)
    guide = "\n\n".join((tree / "src/teddypi" / f).read_text() for f in ("workshop/guide.md", "abilities/AGENTS.md"))
    own = {"PYTHONPATH": str(tree / "src"), "VIRTUAL_ENV": str(venv), "PATH": f"{venv / 'bin'}:{os.environ['PATH']}",
           "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "UV_NO_SYNC": "1", "UV_PROJECT_ENVIRONMENT": str(venv),
           "TEDDYPI_REPO": str(tree), "TEDDYPI_RUN_DIR": str(home / "run"), "TEDDYPI_USER_DIR": str(home / "user")}
    os.environ["TEDDYPI_MODEL_CODE"], t0 = route, time.monotonic()
    done = agents.work(w.said, tree, job="code", system=guide.replace("{repo}", str(runs)).replace("{tree}", str(tree)), timeout=WISH_S,
                       env=own, body=False)
    s = time.monotonic() - t0
    files = subprocess.run("git add -A && git diff --cached --name-only", shell=True, cwd=tree, capture_output=True, text=True).stdout.split()
    lines = subprocess.run("git diff --cached --numstat", shell=True, cwd=tree, capture_output=True, text=True).stdout.splitlines()
    wrong = builder.starts(tree, files, own) if files else "nothing has changed"
    try:
        answered = bool(builder.answer(done.text).get("says"))
    except Exception:
        answered = False
    after = subprocess.run([sys.executable, str(HERE / "after.py"), name], cwd=tree, capture_output=True, text=True, timeout=300,
                           env=os.environ | own | {"TEDDYPI_RUN_DIR": str(home / "run2"), "TEDDYPI_USER_DIR": str(home / "user2")})
    note = (after.stdout.strip().splitlines() or [after.stderr.strip()[-300:]])[-1]
    return {"right": after.returncode == 0 and not wrong, "note": note if after.returncode or not wrong else wrong[:300], "s": round(s, 1),
            "answered": answered, "steps": len(done.steps), "files": files, "lines": sum(int(row.split()[0]) for row in lines if row[0] != "-"),
            "said": done.text[-600:], "why": done.why, "kept": str(tree)}


# ---- each in a process of its own -----------------------------------------------------------------------------------

def one(what: str, route: str, name: str) -> None:
    """Prints how it went, as the last line."""
    from teddypi.mind import accounts, agents

    spent, spend = {"usd": 0.0, "tokens": {}}, accounts.spend

    def counted(account, model, read, wrote, usd=0.0):  # for what goes over a key; the robotics model costs half until new year
        spent["usd"] += usd + ((read or 0) * 1.0 + (wrote or 0) * 5.0) / 1e6 * model.startswith("gemini-robotics")
        spend(account, model, read, wrote, usd)
    accounts.spend = counted
    for via, (build, read) in list(agents.AGENTS.items()):
        def metered(d, notes, read=read):
            if d.get("type") == "result":  # Claude Code: what it would cost with a key
                spent["usd"] += d.get("total_cost_usd") or 0.0
            elif d.get("type") == "turn.completed":  # Codex
                spent["tokens"] = d.get("usage") or {}
            yield from read(d, notes)
        agents.AGENTS[via] = (build, metered)
    try:
        got = (errand if what == "errands" else wish)(route, name)
    except Exception as e:
        got = {"error": f"{type(e).__name__}: {' '.join(str(e).split())[:400]}"}
    print("\n" + json.dumps({"what": what, "route": route, "job": name} | got | {"usd": round(spent["usd"], 4), "tokens": spent["tokens"]}), flush=True)
    os._exit(0)  # not only when the camera, the server and all that are through


def run(what: str, folder: Path, routes: list[str], names: list[str], at_once: int) -> None:
    from run import quiet, rows

    folder.mkdir(parents=True, exist_ok=True)
    done = {(r["what"], r["route"], r["job"]) for r in rows(folder / "jobs.jsonl") if "error" not in r}
    lock, places = threading.Lock(), threading.BoundedSemaphore(at_once)

    def go(route: str) -> None:
        for name in names:
            if (what, route, name) in done or route.startswith("own:") != name.startswith("walk"):
                continue
            with places:
                quiet()
                home = tempfile.mkdtemp(prefix="job-")
                own = os.environ | {"TEDDYPI_RUN_DIR": f"{home}/run", "TEDDYPI_USER_DIR": f"{home}/user"}
                try:
                    p = subprocess.run([sys.executable, __file__, "one", what, route, name], env=own, capture_output=True, text=True,
                                       timeout=(ERRAND_S if what == "errands" else WISH_S) + 400)
                    line = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
                    row = json.loads(line) if line.startswith("{") else {"error": p.stderr.strip()[-400:]}
                except (subprocess.TimeoutExpired, ValueError) as e:
                    row = {"error": f"{type(e).__name__}"}
            row = {"what": what, "route": route, "job": name} | row
            with lock, open(folder / "jobs.jsonl", "a") as f:
                f.write(json.dumps(row) + "\n")
            print(f"{route:48} {name:8} {'right' if row.get('right') else 'WRONG'} {row.get('s', 0):6.0f} s  "
                  f"{row.get('error') or row.get('note')}", flush=True)
            if "error" in row and sum("error" in r and r["route"] == route for r in rows(folder / "jobs.jsonl")) > 3:
                print(f"{route}: given up", flush=True)
                return

    them = [threading.Thread(target=go, args=(r,)) for r in routes]
    for t in them:
        t.start()
    for t in them:
        t.join()
    print("through", flush=True)


def table(folder: Path, as_json: bool) -> None:
    from run import rows

    got = defaultdict(dict)
    for r in rows(folder / "jobs.jsonl"):
        if r["job"] not in (ERRANDS | WISHES):  # it was another one, once
            continue
        if "error" not in r or r["job"] not in got[r["what"], r["route"]]:
            got[r["what"], r["route"]][r["job"]] = r
    out = []
    for (what, route), them in got.items():
        good = [r for r in them.values() if "error" not in r]
        mid = lambda key: round(statistics.median(r.get(key, 0) for r in good), 1) if good else None  # noqa: E731
        out.append({"what": what, "route": route, "n": len(them), "right": sum(r.get("right", False) for r in them.values()), "s": mid("s"),
                    "body_s": mid("body_s"), "steps": mid("steps"), "usd": round(statistics.mean(r["usd"] for r in good), 4) if good else None,
                    "wrong": [f"{r['job']}: {r.get('error') or r['note']}"[:150] for r in them.values() if not r.get("right")]})
    for r in sorted(out, key=lambda r: (r["what"], -r["right"] / r["n"], r["s"] or 0)):
        print(json.dumps(r) if as_json else f"{r['what']:8} {r['route']:48} {r['right']}/{r['n']}  {r['s'] or 0:6.0f} s thinking  {r['body_s'] or 0:5.0f} s "
              f"moving  {r['steps'] or 0:4.0f} steps  ${r['usd'] or 0:.3f}  {'; '.join(r['wrong'])}")


def main() -> None:
    if sys.argv[1:2] == ["one"]:
        return one(*sys.argv[2:5])
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["errands", "wishes", "table"])
    p.add_argument("folder", type=Path)
    p.add_argument("routes", nargs="*")
    p.add_argument("--only", default="", help="come, face, name, if, walk; dice, weekday, wave: only what begins with one of these")
    p.add_argument("--at-once", type=int, default=2)
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.what == "table":
        return table(args.folder, args.json)
    if args.what == "wishes" and sys.platform == "darwin":
        p.exit(1, "Not here: an agent has every right on the computer then. On Teddy, or in a container.\n")
    names = [n for n in (ERRANDS if args.what == "errands" else WISHES) if n.startswith(tuple(args.only.split(",")))]
    random.seed(0)
    run(args.what, args.folder, args.routes, names, args.at_once)


if __name__ == "__main__":
    main()
