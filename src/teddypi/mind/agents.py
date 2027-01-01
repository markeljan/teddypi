"""A coding agent for a whole task, on whichever of the owner's plans has the most to spare.

    from teddypi.mind import agents

    done = agents.work("Make his small wave slower, and test it.", cwd=worktree, on_step=print)
    done.text                                             # what the agent said at the end
    agents.work("Now the other hand too.", worktree, resume=done)   # the same agent, which remembers all of it

Codex, Claude Code and Antigravity are their makers' own command line tools, signed in to the owner's subscriptions and
never on a key. Pi (pi.dev) is one of the few other programs that Google lets work on its AI Ultra plan, with an allowance
of its own ("pi"), and it does what goes over Google's key ("gemini"). Each works in `cwd` by itself, with a shell, the
files, the web and the robot's tools: nobody is asked for permission. When a plan is used up in the middle of a task, the
next agent goes on in the same folder and is told what was asked and what has been done. models.py says who comes first
("code", "hard"), accounts.py what they have left.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from teddypi.core.files import keep, kept
from teddypi.mind import accounts, models
from teddypi.mind.models import NoModel, Route

log = logging.getLogger(__name__)

AT_ONCE = 2  # tasks nobody waits for. An agent and the tests it runs can take a few hundred MB each of the Pi's memory
KEEPS = 40  # so many of the last steps the next agent is told
# He has to stay quick while somebody works for him in the background, and if memory runs out, this goes first and not him
GENTLY = ["sh", "-c", '{ echo 300 >/proc/self/oom_score_adj; } 2>/dev/null; exec nice -n 10 "$@"', "sh"]
MARK = "TEDDYPI_WORK"  # in the environment of everything that an agent starts
SPEAKS = {"teddypi": ["say", "update_myself", "sign_in", "build"], "phone": ["phone_say"]}  # an agent talks to who gave it the task, not aloud
# ... and with body=False it leaves him alone altogether
MOVES = ["move", "turn", "go", "posture", "get_up", "gesture", "run_skill", "stop", "look", "look_around", "scan", "video",
         "play_frames", "set_pose", "set_torque", "trial", "compare", "body_sweep", "servo_calibrate", "calibration",
         "lab_try", "lab_save", "lab_run", "lab_practise", "change_move", "ability", "settings",
         "remember", "forget",  # a reminder makes him speak or move later, and what he knows is not for who builds something
         "see_myself", "home_camera", "home_set", "home_scan", "home_setup"]  # the last five: a room people live in, and what is in it
ALONE = ("Nobody can answer you or allow anything while you work: decide yourself, and finish what you were asked. Your last "
         "message is all that is read of you. End what you have started (servers, watchers) before you write it.")
GOOGLE_READS = ("People at Google may read what you see here. So keep to the code: leave alone his memory, what was said or "
                "heard, pictures and recordings of the home, logs of his days, and keys.")
TALK = re.compile(r"\s*<talk>.*?</talk>", re.S)  # in a task, what was said around it: that is not for Google
SEARCHES = 'You have no web search of your own. In the shell, `{} -m teddypi.brain.cli search "..."` answers a question from the web.'


@dataclass
class Done:
    """What has become of a task. `ok` is False when it was stopped or took too long (`why`)."""

    task: str
    cwd: str
    text: str = ""  # what the agent said last
    ok: bool = False
    why: str = ""
    route: Route | None = None  # who finished it
    session: str = ""  # its name for the conversation, for `resume`
    steps: list[str] = field(default_factory=list)  # what was said and done, by all of them
    handed_on: list[str] = field(default_factory=list)  # who had to give up before, and why


class _Over(Exception):
    """Not the agent's fault: somebody stopped it, or its time is up."""


def work(task: str, cwd: str | os.PathLike, job: str = "code", system: str = "", on_step: Callable[[str], None] | None = None,
         stop: threading.Event | None = None, timeout: float = 3600, resume: Done | None = None,
         env: dict[str, str] | None = None, body: bool = True) -> Done:
    """Give `task` to the best agent there is and wait until it is done, so call it from a thread. `system` is added to what
    the agent knows, `env` to the environment of its tools, `on_step` hears line by line what it does. Setting `stop` ends
    it and everything it has started. `resume` goes on with an earlier task: the same agent if it can and still knows that
    conversation (Claude Code deletes them after a month), else whoever comes first with the story so far. Without `body` it
    gets none of the tools that move him. Raises NoModel when no agent can."""
    done, stop, end = Done(task, os.fspath(cwd)), stop or threading.Event(), time.monotonic() + timeout
    if job in models.EVEN:
        accounts.look("codex", "antigravity")
    todo, before, why = [(r, "") for r in models.order(job) if r.via in AGENTS], resume, []
    if resume and resume.route:
        todo.insert(0, (resume.route, resume.session))
    with _place(job, stop, end):
        for r, session in todo:
            if problem := models.missing(r.via) or models.health.resting(r):
                why.append(f"{r}: {problem}")
                continue
            log.info("%s works on %s in %s", r, " ".join(task.split())[:80], done.cwd)
            t0 = time.monotonic()
            try:
                _one(r, done, task if session or not (before or done.handed_on) else _story(task, before, done),
                     "\n\n".join(filter(None, (system, ALONE))), session, on_step, stop, end, env or {}, body)
            except _Over as e:
                done.route, done.why = r, str(e)
                return done
            except Exception as e:
                text = " ".join(str(e).split())[:300] or type(e).__name__
                if session and not done.steps and not accounts.refused(r.via, text, model=r.model):
                    log.info("%s does not go on with that conversation: %s", r, text)
                    continue
                log.warning("%s gave up after %.0f s: %s", r, time.monotonic() - t0, text)
                models.health.failed(r, text)
                why.append(f"{r}: {text}")
                done.handed_on.append(f"{r}: {text}")
                continue
            models.health.ok(r, time.monotonic() - t0)
            done.route, done.ok = r, True
            return done
    raise NoModel(f"no agent for {job}: " + "; ".join(dict.fromkeys(why)))


@contextlib.contextmanager
def _place(job: str, stop: threading.Event, end: float):
    """Only so many at a time, except when somebody waits for the answer."""
    if job not in models.EVEN:
        yield
        return
    while not _places.acquire(timeout=0.2):
        if stop.is_set() or time.monotonic() > end:
            raise NoModel("other tasks took all the time")
    try:
        yield
    finally:
        _places.release()


_places = threading.BoundedSemaphore(AT_ONCE)


def _story(task: str, before: Done | None, done: Done) -> str:
    """For an agent that goes on with what others have begun."""
    steps = [*(before.steps if before else []), *done.steps][-KEEPS:]
    asked = f"It was asked: {before.task}\n" if before else ""
    left = f"It had to stop: {done.handed_on[-1].partition(': ')[2]}\n" if done.handed_on else ""
    return (f"{task}\n\n<begun>\nAnother agent has already worked on this in the same folder. {asked}{left}What it said and did, "
            "the last at the end:\n" + "\n".join(f"- {s}" for s in steps) + "\nSee what is there (git status, git diff, git log) "
            "and go on from that instead of beginning again.\n</begun>")


def _one(r: Route, done: Done, prompt: str, system: str, session: str, on_step, stop, end, env: dict, body: bool) -> None:
    if r.via == "pi" or r.via == "antigravity" and not models.GOOGLE_SEES:
        prompt, system = TALK.sub("", prompt), f"{system}\n\n{GOOGLE_READS}"
    hidden = {name: [*SPEAKS[name], *(MOVES if name == "teddypi" and not body else [])] for name in models.SERVERS}
    build, read = AGENTS[r.via]
    cmd, stdin, more = build(r, prompt, system, session, done.cwd, hidden, max(1.0, end - time.monotonic()))
    done.session, done.text, wrong, notes = session, "", [], {}

    def line(text: str) -> bool:
        try:
            d = json.loads(text)
        except ValueError:
            return False
        if not isinstance(d, dict):
            return False
        for kind, what in read(d, notes):
            what = LINK.sub(r"\1", what)
            if kind == "session":
                done.session = what
            elif kind == "failed":
                wrong.append(what)
                return True  # also when it would go on by itself
            elif kind == "over":
                done.text = what or done.text
                return True
            else:  # "said" or "did"
                if kind == "said":
                    done.text = what
                step = " ".join(what.split())[:600 if kind == "said" else 200]
                done.steps.append(step)
                if on_step:
                    on_step(step)
        return False

    code, err, finished = _run(cmd, stdin, done.cwd, models.on_the_plan(**more, **env), stop, end, line)
    if stop.is_set():
        raise _Over("stopped")
    if wrong or not finished:
        if not finished and time.monotonic() >= end:
            raise _Over("it took too long")
        raise RuntimeError(wrong[-1] if wrong else err or f"it stopped in the middle (exit code {code})")


# ---- the process ----------------------------------------------------------------------------------------------------

def _run(cmd: list[str], stdin: str, cwd: str, env: dict[str, str], stop: threading.Event, end: float,
         on_line: Callable[[str], bool]) -> tuple[int | None, str, bool]:
    """Exit code, the end of what it complained about, and whether `on_line` said that it was done."""
    mark, over, finished = f"{os.getpid()}-{time.monotonic_ns()}", threading.Event(), False
    with tempfile.TemporaryFile("w+") as err:
        p = subprocess.Popen([*GENTLY, *cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True,
                             errors="replace", cwd=cwd, env=env | {MARK: mark}, start_new_session=True)

        def watch() -> None:
            while not over.wait(0.2):
                if stop.is_set() or time.monotonic() > end or p.poll() is not None and not over.wait(2):
                    return _end(p, mark)  # the last: it is gone, and something it has left behind holds its output open
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            with contextlib.suppress(BrokenPipeError):
                p.stdin.write(stdin)
                p.stdin.close()
            finished = any(on_line(line) for line in p.stdout)
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(5)
        finally:
            over.set()
            watcher.join()
            _end(p, mark)
            p.stdout.close()
        err.seek(0)
        return p.returncode, err.read().strip()[-600:], finished


def _end(p: subprocess.Popen, mark: str) -> None:
    """The agent and all that it has started, also what has gone into a group of its own: servers, test runs."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for _ in range(20):
            if not (left := _its(p, mark)):
                return
            for pid in left:
                with contextlib.suppress(OSError):
                    os.kill(pid, sig)
            time.sleep(0.15)


def _its(p: subprocess.Popen, mark: str) -> set[int]:
    left = {p.pid} if p.poll() is None else set()
    if not Path("/proc/self/environ").exists():  # a Mac: only its own group can be told
        said = subprocess.run(["pgrep", "-g", str(p.pid)], capture_output=True, text=True).stdout
        return left | {int(x) for x in said.split()}
    for file in Path("/proc").glob("[0-9]*/environ"):
        with contextlib.suppress(OSError):
            if f"{MARK}={mark}".encode() in file.read_bytes():
                left.add(int(file.parent.name))
    return left


# ---- the agents -----------------------------------------------------------------------------------------------------

LINK = re.compile(r"\[([^\]\n]+)\]\((?:file://)?/[^)\n]*\)")  # "[wave.py](file:///home/...)": he says this aloud


def _short(path: str) -> str:
    return "/".join(Path(path).parts[-2:])


def _codex(r: Route, prompt: str, system: str, session: str, cwd: str, hidden: dict, timeout: float):
    config = {"model_reasoning_effort": r.effort or "medium", "web_search": "live", "developer_instructions": system,
              "project_doc_max_bytes": 65536}
    for name, url in models.SERVERS.items():
        config |= {f"mcp_servers.{name}.{k}": v for k, v in {
            "url": url, "required": False, "startup_timeout_sec": 20, "tool_timeout_sec": 240,
            "default_tools_approval_mode": "approve", "disabled_tools": hidden[name]}.items()}
    # without the settings in his CODEX_HOME: those are for the deep half of his mind
    return ([models.binary("codex"), "exec", *(["resume"] if session else []), "--json", "--skip-git-repo-check",
             "--ignore-user-config", "--dangerously-bypass-approvals-and-sandbox", "--model", r.model,
             *(x for k, v in config.items() for x in ("--config", f"{k}={json.dumps(v)}")), *([session] if session else []), "-"],
            prompt, {"CODEX_HOME": str(models.codex_home())})


def _codex_says(d: dict, notes: dict):
    kind, item = d.get("type"), d.get("item") or {}
    if kind == "thread.started":
        yield "session", d["thread_id"]
    elif kind == "item.started" and item.get("type") == "command_execution":
        yield "did", f"$ {item.get('command')}"
    elif kind == "item.completed":
        what = item.get("type")
        if what == "agent_message":
            yield "said", item.get("text") or ""
        elif what == "file_change":
            yield "did", "changed " + ", ".join(_short(c["path"]) for c in item.get("changes") or [])
        elif what == "mcp_tool_call":
            yield "did", f"{item.get('server')}: {item.get('tool')} {json.dumps(item.get('arguments'), ensure_ascii=False)}"
        elif what == "web_search":
            yield "did", f"searched the web: {item.get('query')}"
    elif kind == "turn.failed":
        yield "failed", str((d.get("error") or {}).get("message") or d.get("error"))
    elif kind == "turn.completed":
        yield "over", ""


def _claude(r: Route, prompt: str, system: str, session: str, cwd: str, hidden: dict, timeout: float):
    own = {"mcpServers": {name: {"type": "http", "url": url} for name, url in models.SERVERS.items()}}
    return ([models.binary("claude"), "-p", "--model", r.model, *(["--effort", r.effort] if r.effort else []),
             "--output-format", "stream-json", "--verbose", "--permission-mode", "bypassPermissions",
             "--setting-sources", "project", "--strict-mcp-config", "--mcp-config", json.dumps(own),
             "--disallowedTools", ",".join(f"mcp__{name}__{tool}" for name, tools in hidden.items() for tool in tools),
             "--append-system-prompt", system, *(["--resume", session] if session else [])], prompt, {})


def _claude_says(d: dict, notes: dict):
    kind = d.get("type")
    if kind == "rate_limit_event":
        accounts.heard(json.dumps(d))
    elif kind == "system" and d.get("subtype") == "init":
        yield "session", d["session_id"]
    elif kind == "assistant" and not d.get("parent_tool_use_id"):  # not what a helper of its own does
        for c in d["message"]["content"]:
            if c["type"] == "text" and c["text"].strip():
                yield "said", c["text"].strip()
            elif c["type"] == "tool_use":
                a = c["input"]
                yield "did", f"$ {a['command']}" if "command" in a else (
                    f"{c['name'].removeprefix('mcp__').replace('__', ': ')} "
                    + str(_short(a["file_path"]) if "file_path" in a else next(iter(a.values()), "")))
    elif kind == "result":
        if d.get("is_error") or d.get("subtype") != "success":
            yield "failed", str(d.get("result") or d.get("errors") or d.get("subtype"))
        else:
            yield "over", str(d.get("result") or "").strip()


def _antigravity(r: Route, prompt: str, system: str, session: str, cwd: str, hidden: dict, timeout: float):
    """It knows nothing of the robot's tools: those it would only take from settings of its own, where none can be hidden."""
    return ([models.binary("agy"), "-p", f"{system}\n\n{prompt}", "--output-format", "stream-json",
             "--model", f"{r.model}-{r.effort or 'medium'}", "--dangerously-skip-permissions", "--add-dir", cwd,
             "--print-timeout", f"{timeout:.0f}s", *(["--conversation", session] if session else [])], "", {})


def _antigravity_says(d: dict, notes: dict):
    """What it says comes in bits, `notes` puts them together."""
    kind, step = d.get("event"), d.get("step_update") or {}
    if kind == "init":
        yield "session", d["conversation_id"]
    elif step.get("step_type") == "tool" and step.get("state") == "ACTIVE":
        a = (step.get("tool_info") or {}).get("parameters") or {}
        yield "did", f"$ {a['CommandLine']}" if "CommandLine" in a else (
            f"{step.get('tool_name')} " + str(_short(a["Path"]) if "Path" in a else next(iter(a.values()), "")))
    elif step.get("step_type") == "agent_response":
        notes["text"] = notes.get("text", "") + (step.get("text_delta") or "")
        if step.get("state") == "DONE" and (text := notes.pop("text").strip()):
            yield "said", text
    elif kind == "result":
        got = d["result"]
        yield ("over", (got.get("response") or "").strip()) if got.get("status") == "SUCCESS" else (
            "failed", str(got.get("error") or got.get("status")))


def _pi(r: Route, prompt: str, system: str, session: str, cwd: str, hidden: dict, timeout: float):
    """On the plan Google may read everything, so the robot's tools, which know his home, are only there on the key. "direct":
    as tools of their own. Otherwise the model gets one tool for them all, for which it has to write a script each time, and
    what he sees reaches it as 40,000 letters instead of a picture (Google's model for robots, 2026-12-28)."""
    if not (program := models.binary("pi")):
        raise RuntimeError("Pi is not installed")
    plan, system = r.via == "pi", f"{system}\n\n{SEARCHES.format(sys.executable)}"
    servers = {"mcpServers": {name: {"url": url, "timeout": 240, "exposure": "direct"} for name, url in models.SERVERS.items()}}
    if kept(models.PI_HOME / "mcp.json") != servers:
        keep(models.PI_HOME / "mcp.json", servers)
    return ([program, "--mode", "json", "--model", f"{'google-ai-ultra' if plan else 'google'}/{r.model}:{r.effort or 'medium'}",
             "--approve", "--append-system-prompt", system, *(["--no-mcp"] if plan else [
                 "--exclude-tools", ",".join(f"mcp__{name}__{tool}" for name, tools in hidden.items() for tool in tools)]),
             *(["--session", session] if session else [])], prompt,
            models.pi_env() | ({} if plan else {"GEMINI_API_KEY": os.environ["GEMINI_API_KEY"]}))


def _pi_says(d: dict, notes: dict):
    """It tries again by itself after a bad moment, so only what it says last counts as gone wrong."""
    kind, said = d.get("type"), d.get("message") or {}
    if kind == "session":
        yield "session", d["id"]
    elif kind == "tool_execution_start":
        a = d.get("args") or {}
        yield "did", f"$ {a['command']}" if "command" in a else (
            f"{d['toolName'].removeprefix('mcp__').replace('__', ': ')} "
            + str(_short(a["path"]) if "path" in a else next(iter(a.values()), "")))
    elif kind == "message_end" and said.get("role") == "assistant":
        if said["provider"] == "google":  # the key: Pi knows the prices, also of what was read before
            accounts.spend("gemini", said["model"], 0, 0, usd=said["usage"]["cost"]["total"])
        if text := "\n".join(c["text"] for c in said["content"] if c["type"] == "text").strip():
            yield "said", text
        notes["wrong"] = (said.get("errorMessage") or "it was interrupted") if said["stopReason"] in ("error", "aborted") else ""
        if said["provider"] == "google" and said["stopReason"] == "toolUse" and (why := accounts.resting("gemini", said["model"])):
            yield "failed", why
    elif kind == "agent_settled":
        yield ("failed", notes["wrong"]) if notes.get("wrong") else ("over", "")


AGENTS: dict[str, tuple[Callable, Callable]] = {
    "codex": (_codex, _codex_says), "claude": (_claude, _claude_says), "antigravity": (_antigravity, _antigravity_says),
    "pi": (_pi, _pi_says), "gemini": (_pi, _pi_says)}
