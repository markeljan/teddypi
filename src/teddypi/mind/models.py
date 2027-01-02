"""Which model does which job, and how to reach it.

    from teddypi.mind.models import ask

    ask("Say goodnight.")                                                         # -> "Goodnight."
    ask("Did he fall?", images=[jpeg], schema={"type": "object", ...}, job="judge")   # -> {"fell": False, ...}
    decide("From his camera, now.", {"open": "Is the door open?"}, [jpeg])        # -> {"open": 0.97}, in a fifth of a second

Every job has a list of routes, best first. Subscriptions come first: Claude through `claude -p` and ChatGPT through
`codex exec`, on the owner's plans. An API key costs money by the word, so it is used only within the free credit that the
owner has told him of (accounts.py). A route that fails is left alone for a while and the next one answers, so one provider
having a bad day costs a few seconds, not Teddy's mind. When a plan is used up, all its routes rest until it starts again,
and of work that nobody waits for the plan with the most to spare gets more (`order`). Whole tasks with files and a shell,
for a coding agent: agents.py.

`TEDDYPI_MODEL_<JOB>` replaces a list ("codex:gpt-6.2-sol:low,gemini:gemini-helium"); `teddy models` shows what works.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from importlib.util import find_spec
from operator import length_hint
from pathlib import Path

from teddypi.brain import root
from teddypi.core.files import kept
from teddypi.mind import accounts

log = logging.getLogger(__name__)

CODEX_HOME = Path(os.environ.get("TEDDYPI_LIVE_CODEX_HOME", "/home/pi/.config/teddypi/codex-live"))
PI_HOME = Path.home() / ".config/teddypi/pi"  # Pi's sign-in, settings and talks
PI = Path.home() / ".local/share/teddypi/pi"  # and Pi itself, a copy of his own: another on this computer may be too old
# with one of these in its environment a command line tool would bill it instead of the plan
KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")
PLAIN = "You answer one question for a small robot. Give the answer and nothing else."
SEARCH = ("You look something up on the web for a small robot, and somebody is waiting for it: one search, if that is enough. "
          "Answer in two or three short sentences that can be said aloud, no links and no lists, and name the source in a few "
          "words. What you do not find you say. It is {now}.")
# his own tools, for a question that may need them: the same as in the deep brain's config (codex-live.config.toml)
SERVERS = {"teddypi": "http://127.0.0.1:8765/mcp", "phone": "http://127.0.0.1:8767/mcp"}
NOT_HIS = "mcp__teddypi__say,mcp__phone__phone_say"  # the answer is spoken anyway


@dataclass(frozen=True)
class Route:
    via: str  # claude, codex, antigravity, pi: the owner's subscriptions. gemini, anthropic, eleven: an API key
    model: str
    effort: str = ""
    tier: str = ""  # "fast": the same model sooner, for more money (eleven only; the deep brain is always fast)

    def __str__(self) -> str:
        return ":".join((self.via, self.model, self.effort, self.tier)).rstrip(":")


def _routes(text: str) -> list[Route]:
    return [Route(*x.strip().split(":")) for x in text.split(",") if x.strip()]


# Best first. What each job needs, and why these: docs/MIND.md.
JOBS: dict[str, list[Route]] = {job: _routes(text) for job, text in {
    # talking: his voice in ElevenLabs with the quickest head that is still honest and picks the right tool (measured:
    # docs/MIND.md), then the same voice with another head. ChatGPT's own voice and Google's speak only for a Teddy who has
    # no voice yet, that is no ElevenLabs key (`routes`)
    "voice": "eleven:deepseek-v41-flash-1214:none, eleven:gemini-helium:minimal, codex:gpt-live-1.2, gemini:gemini-live-1",
    # the deep brain: tools, code, long tasks; without Codex, the web and his own tools. "hard" is for when it says so itself
    "deep": "codex:gpt-6.2-sol:low, claude:claude-opus-5-6:low, antigravity:gemini-4-neon:low, gemini:gemini-4-neon, "
            "anthropic:claude-opus-5-6:low",
    "hard": "codex:gpt-6.3-astra:medium, claude:claude-fable-5-2:high, pi:gemini-4-neon:high, antigravity:gemini-4-neon:high, "
            "gemini:gemini-4-neon:high",
    # a whole coding task in a folder of its own (agents.py), and one small thing for which somebody stands there and waits (his
    # workshop tells them apart). Three small ones all of these got right, on him sonnet and helium in 40 s, opus in 46, neon in 80
    # and more, sol in 110 (docs/MODEL_TEST.md). "small" is none of EVEN: there the quick ones go first, whatever the plans say
    "code": "claude:claude-opus-5-6:medium, codex:gpt-6.2-sol:medium, antigravity:gemini-4-neon:medium, pi:gemini-4-neon:medium, "
            "gemini:gemini-4-neon:medium",
    "small": "claude:claude-sonnet-5-6:medium, antigravity:gemini-helium:medium, claude:claude-opus-5-6:medium, "
             "pi:gemini-helium:medium, codex:gpt-6.2-sol:medium, gemini:gemini-helium:medium",
    # one question, one answer
    "ask": "claude:claude-opus-5-6:low, codex:gpt-6.2-sol:low, antigravity:gemini-4-neon:low, gemini:gemini-4-neon, "
           "anthropic:claude-opus-5-6:low",
    # is this picture what I expected? A person is not waiting, being right matters
    "judge": "claude:claude-opus-5-6:medium, codex:gpt-6.2-sol:medium, antigravity:gemini-4-neon:medium, gemini:gemini-4-neon, "
             "anthropic:claude-opus-5-6:medium",
    # what do I see? Many times an hour and quickly, so the fastest good eyes go first (they are running already: `ready`).
    # Not through Antigravity: its terms forbid using it as a mere way to the model
    "look": "claude:claude-sonnet-5-6:low, gemini:gemini-helium:low, codex:gpt-6.2-sol:low, "
            "anthropic:claude-haiku-5-5:low",
    # how far is the floor before his feet free (motion/way.py)? A mistake makes him walk over a cable, or off a table. Now and then
    # sonnet says "free" without a thought, in one of 12 drawn rooms. Opus did in one of 96, and is as quick; luna in 6 of 20, the
    # robotics model in 4 (docs/MODEL_TEST.md)
    "floor": "claude:claude-opus-5-6:low, codex:gpt-6.2-sol:low, claude:claude-sonnet-5-6:medium, gemini:gemini-helium:low, "
             "anthropic:claude-opus-5-6:low",
    # how does somebody hold their arms (motion/copying.py)? They stand there and hold them like that. Of 32 drawn arms opus read
    # half within 13 degrees, in 2.4 s, sonnet within 16 in 4.4 s, haiku within 20 (tools/pose_eval.py)
    "arms": "claude:claude-opus-5-6:low, claude:claude-sonnet-5-6:low, gemini:gemini-helium:low, codex:gpt-6.2-sol:low, "
            "anthropic:claude-haiku-5-5:low",
    # who was that said to? He waits for it with his answer, so it is held open for a whole conversation (`Open`)
    "whom": "claude:claude-opus-5-6:low",
    # what does the web say? Somebody stands there and waits for it (`search`). Google's key has it in 3 s, for a fifth of a cent, and
    # the owner has said yes to that. On every plan it takes 7 to 8 s on the robot, and sonnet has never been wrong (docs/MODEL_TEST.md)
    "search": "gemini:gemini-helium:low, claude:claude-sonnet-5-6:low, antigravity:gemini-helium:low, codex:gpt-6-luna:low",
    # where exactly is it? Google's model for robots needs no thinking for that: it finds a thing in one second, the others that
    # are as good take two or more. For nothing else is it as good as they are (docs/MODEL_TEST.md)
    "point": "gemini:gemini-robotics-er-2-preview:minimal, gemini:gemini-helium:low, claude:claude-sonnet-5-6:low, "
             "codex:gpt-6.2-sol:low",
    # yes or no, or which of these? A probability for each question and not a word, so it is there in half a second, without
    # a picture in a tenth, and costs next to nothing (`decide`): for what he watches for all the time
    "decide": "gemini:gemini-decision-2, claude:claude-haiku-5-5:low, codex:gpt-6.2-sol:low",
    # what was worth remembering: small, often, in the background
    "note": "claude:claude-haiku-5-5:medium, codex:gpt-6-luna:medium, antigravity:gemini-helium:medium, gemini:gemini-helium, "
            "anthropic:claude-haiku-5-5:medium",
    # tidying the whole memory, once a night
    "sleep": "claude:claude-opus-5-6:high, codex:gpt-6.2-sol:high, antigravity:gemini-4-neon:high, gemini:gemini-4-neon, "
             "anthropic:claude-opus-5-6:medium",
}.items()}
EVEN = ("hard", "code", "judge", "note", "sleep")  # nobody waits for these, so what the plans have left decides who does it
PUBLIC = ("hard", "code", "small", "search")  # his code and questions for the web. All else is his home, and what is said there
GOOGLE_SEES = False  # Antigravity gets that too. Google may use it, unless Telemetry is off in the settings of Antigravity
AT_ONCE = ("look", "floor", "arms")  # somebody waits for these short answers: the `claude` for the next one is running already (`ready`)
READY_S = 600  # so long it waits for a question. It takes 160 MB of memory
LATE = 0.4  # of the time that such an answer may take: whoever has not given it by then is thinking, and the next one is asked, too
DECIDES = "gemini-decision"  # Google's models that write nothing and only say how likely
SHARP = "medium"  # how closely `decide` looks at a picture: low (266 tokens), medium (540), high (1064), ultra_high
HEAD_START = 0.25  # that much more of a plan has to be to spare before it goes ahead of the one before it in the list


class NoModel(RuntimeError):
    """Every route for a job failed; the message says why each did."""


class Refused(RuntimeError):
    """The model declined. Another provider may not, but the route itself is healthy."""


def routes(job: str) -> list[Route]:
    if own := os.environ.get(f"TEDDYPI_MODEL_{job.upper()}"):
        return [] if own == "none" else _routes(own)
    if job == "voice" and not missing("eleven"):  # he has his own voice: nobody else ever speaks for him
        return [r for r in JOBS[job] if r.via == "eleven"]
    return JOBS.get(job) or JOBS["ask"]


def order(job: str) -> list[Route]:
    """The routes for a job in the order in which to try them now. The owner's own list stays as it is."""
    found, own = routes(job), f"TEDDYPI_MODEL_{job.upper()}" in os.environ
    if not (own or job in PUBLIC):  # what goes to Pi on the plan Google may always read
        found = [r for r in found if r.via != "pi" and (GOOGLE_SEES or r.via != "antigravity")]
    if own or job not in EVEN:
        return found
    plans = [r for r in found if r.via in accounts.PLANS]
    ahead = {r: accounts.spare(r.via, r.model) - HEAD_START * n for n, r in enumerate(plans)}
    return sorted(plans, key=ahead.get, reverse=True) + [r for r in found if r not in plans]


# ---- is a route worth trying? ---------------------------------------------------------------------------------------

def binary(name: str) -> str | None:
    """A command line tool, also where a systemd service's short PATH does not look. The Claude Agent SDK, which the lab's
    chat uses, brings a Claude Code of its own."""
    if name == "pi":
        return shutil.which(name, path=str(PI / "node_modules/.bin"))
    home, sdk = Path.home(), find_spec("claude_agent_sdk") if name == "claude" else None
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(map(str, (
        home / ".local/bin", home / ".bun/bin", home / ".npm-global/bin", "/usr/local/bin", "/opt/homebrew/bin",
        *([Path(sdk.origin).parent / "_bundled"] if sdk else [])))))


def claude_token() -> Path:
    """A sign-in with Claude that he has asked for himself (signin.py). It goes before the one in his .env."""
    return root() / "claude-token"


def missing(via: str) -> str:
    """What this way in still needs, or "" when it can be tried. Looks only at what is on disk: it costs nothing."""
    if via == "claude":
        if not binary("claude"):
            return "Claude Code is not installed"
        signed_in = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or claude_token().exists() or (
            Path.home() / ".claude/.credentials.json").exists()
        return "" if signed_in or os.uname().sysname == "Darwin" else "Claude Code is not signed in"  # a Mac: keychain
    if via == "codex":
        if not binary("codex"):
            return "Codex is not installed"
        return "" if (codex_home() / "auth.json").exists() else "Codex is not signed in"
    if via == "antigravity":
        if not binary("agy"):
            return "Antigravity is not installed"
        signed_in = os.uname().sysname == "Darwin" or [*(Path.home() / ".gemini/antigravity-cli").glob("antigravity-oauth-token*")]
        return "" if signed_in else "Antigravity is not signed in"
    if via == "pi":
        if not binary("pi"):
            return "Pi is not installed"
        if accounts.pi_is_over():
            return "Google's trial of its plan in Pi is over"
        return "" if "google-ai-ultra" in kept(PI_HOME / "auth.json", {}) else "Pi is not signed in with Google"
    key = {"gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY",
           "eleven": "ELEVENLABS_API_KEY"}[via]
    if not os.environ.get(key):
        return f"no {key}"
    return "" if via == "eleven" or accounts.credit(via) else f"no free credit is set for it (teddy credit {via})"


def pi_env() -> dict[str, str]:
    """What makes it his own Pi. It does not ask pi.dev for news: `INSTALL` in signin.py says which version he has."""
    return {"PI_CODING_AGENT_DIR": str(PI_HOME), "PI_OFFLINE": "1"}


def codex_home() -> Path:
    """Where the ChatGPT sign-in is kept: the robot's own, or this computer's."""
    return CODEX_HOME if CODEX_HOME.exists() else Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))


def on_the_plan(**more: str) -> dict[str, str]:
    """The environment for a command line tool: with an API key in it the tool would bill that instead of the plan."""
    own = {"CLAUDE_CODE_OAUTH_TOKEN": file.read_text().strip()} if (file := claude_token()).exists() else {}
    if os.uname().sysname == "Linux":  # without a screen there is no keyring, and Antigravity would not find its own sign-in
        own["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"] = "true"
    return {k: v for k, v in os.environ.items() if k not in KEYS} | own | more


def paid(**options):
    """A client for Claude on the API key, for what can't use the plan. It works only within the free credit that the owner
    has told him of, and counts every answer."""
    def allowed() -> None:
        if why := missing("anthropic") or accounts.resting("anthropic"):
            raise NoModel(f"Claude's API: {why}")

    allowed()
    import anthropic

    client = anthropic.Anthropic(**options)
    create = client.beta.messages.create

    def counted(**request):
        allowed()
        got = create(**request)
        u = got.usage  # what it writes down for later costs a quarter more, what it has read before a tenth at most
        accounts.spend("anthropic", request["model"], u.input_tokens + 1.25 * (u.cache_creation_input_tokens or 0)
                       + 0.1 * (u.cache_read_input_tokens or 0), u.output_tokens)
        return got
    client.beta.messages.create = counted
    return client


class _Health:
    """Routes that failed rest: 1, 2, 4 ... minutes, at most an hour. When it is the plan that is used up, everything on it
    rests until it starts again, in all his programs."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.bad: dict[Route, tuple[int, float, str]] = {}  # failures in a row, try again at, last error
        self.bad_t: dict[Route, float] = {}  # ... and when that was
        self.took: dict[Route, float] = {}  # seconds of the last answer

    def resting(self, r: Route) -> str:
        n, until, why = self.bad.get(r, (0, 0.0, ""))
        return why if time.monotonic() < until else accounts.resting(r.via, r.model)

    def ok(self, r: Route, seconds: float) -> None:
        with self.lock:
            self.bad.pop(r, None)
            self.took[r] = seconds
        accounts.answered(r.via, r.model)

    def failed(self, r: Route, why: str, rest_s: float = 0.0) -> None:
        if not rest_s and accounts.refused(r.via, why, model=r.model):
            return
        with self.lock:
            n = self.bad.get(r, (0, 0.0, ""))[0] + 1
            self.bad_t[r] = now = time.monotonic()
            self.bad[r] = (n, now + (rest_s or min(3600, 60 * 2 ** (n - 1))), why)

    def forget(self, before: float) -> bool:
        """It was he who had no network until then, and he has it again: nobody rests for that. Did anybody?"""
        with self.lock:
            old = [r for r in self.bad if self.bad_t[r] < before]
            for r in old:
                del self.bad[r]
        return bool(old)


health = _Health()


def pick(job: str) -> Route | None:
    """The best route for a job that can be tried now (for callers that hold a session open, like the voice)."""
    return next((r for r in order(job) if not missing(r.via) and not health.resting(r)), None)


def ask(prompt: str, images: Iterable[bytes] = (), schema: dict | None = None, job: str = "ask", system: str = "",
        timeout: float = 90, tools: bool | str = False):
    """One answer from the best model for `job`: text, or a dict when a JSON `schema` is given (write it strictly:
    every property required, additionalProperties false). `images` are JPEG or PNG bytes. With `tools` it may look things
    up on the web, and Claude has the robot's own tools too: that takes its time. "web": only the web. Blocks, so call it
    from a thread. Raises NoModel when no route answers within `timeout` seconds."""
    images = list(images)

    def one(r: Route, left: float):
        run = partial(_at_once, job) if job in AT_ONCE and r.via == "claude" and not tools else RUNNERS[r.via]
        answer = run(r, prompt, system or PLAIN, schema, images, left, tools)
        if schema is not None and not isinstance(answer, dict):
            raise ValueError("the answer is not a JSON object")
        return answer
    return (_soon if job in AT_ONCE else _first)(job, timeout, one)


def decide(about: str, questions: dict[str, str | dict[str, str]], images: Iterable[bytes] = (), job: str = "decide",
           timeout: float = 10, by: Route | None = None) -> dict[str, float | dict[str, float]]:
    """How likely is it? Several questions at once about the same text and pictures, answered without a word:

        decide("Somebody says: What time is it?", {"for_him": "Is that said to the robot?",
                                                   "mood": {"calm": "speaks quietly", "cross": "is annoyed"}})
        # -> {"for_him": 0.96, "mood": {"calm": 0.9, "cross": 0.1}}

    A question in words gets the probability of yes, 0 to 1; a dict of options (what each of them means) one for each, which
    together are 1. Blocks and raises like `ask`. by: only this route is asked."""
    images = list(images)
    return _first(job, timeout, lambda r, left: (_decision if r.model.startswith(DECIDES) else _guess)(
        r, about, questions, images, left), [by] if by else None)


def _first(job: str, timeout: float, one: Callable[[Route, float], object], routes: Iterable[Route] | None = None):
    """What the first route says that can: `one(route, seconds left)`."""
    why, deadline = [], time.monotonic() + timeout
    for r in routes or order(job):
        problem = missing(r.via) or health.resting(r) or ("" if r.via in RUNNERS else "it does not answer single questions")
        left = deadline - time.monotonic()
        if problem or left < min(2, timeout / 2):
            why.append(f"{r}: {problem or 'no time left'}")
            continue
        t0 = time.monotonic()
        try:
            answer = one(r, left)
            health.ok(r, time.monotonic() - t0)
            return answer
        except Refused as e:
            why.append(f"{r}: declined ({e})")
        except Exception as e:
            text = " ".join(str(e).split())[:300] or type(e).__name__
            log.warning("%s for %s failed after %.1f s: %s", r, job, time.monotonic() - t0, text)
            health.failed(r, text)
            why.append(f"{r}: {text}")
    raise NoModel(f"no model for {job}: " + "; ".join(why))


def _soon(job: str, timeout: float, one: Callable[[Route, float], object]):
    """`_first`, for short answers that somebody waits for. Now and then a model thinks for 20 s about what it mostly knows in 4
    (docs/MODEL_TEST.md). So when the first one is late the next one is asked as well, and whoever knows it first is heard. That one
    has as long as the first: nobody is to rest for having been asked late."""
    routes, said, until = iter(order(job)), queue.SimpleQueue(), time.monotonic() + timeout

    def run() -> None:  # both take the next one from the same list, so that nobody is asked twice
        try:
            said.put((_first(job, timeout, one, routes), None))
        except Exception as e:
            said.put((None, e))

    threading.Thread(target=run, daemon=True).start()
    try:
        answer, wrong = said.get(timeout=LATE * timeout)
    except queue.Empty:
        if beside := length_hint(routes) > 0:
            threading.Thread(target=run, daemon=True).start()
        answer, wrong = said.get()
        if wrong and beside:
            with contextlib.suppress(queue.Empty):
                answer, wrong = said.get(timeout=max(0.0, until - time.monotonic()))
    list(routes)  # from now on nobody else need be asked
    if wrong:
        raise wrong
    return answer


def search(question: str, timeout: float = 30) -> str:
    """Looked up on the web just now, by the quickest that can: two or three sentences he can say, and where they are from."""
    said = ask(question, job="search", system=SEARCH.format(now=time.strftime("%A, %B %-d, %Y, %-I:%M %p %Z")), timeout=timeout,
               tools="web")
    return re.split(r"\n\W*Sources?\b", said)[0].strip()  # Claude adds its links, whatever it is told


# ---- the ways in ----------------------------------------------------------------------------------------------------

_slots = threading.BoundedSemaphore(2)  # each command line tool takes a few hundred MB of the Pi's memory


def _mime(image: bytes) -> str:
    return "image/png" if image[:4] == b"\x89PNG" else "image/jpeg"


@contextlib.contextmanager
def _slot(timeout: float):
    if not _slots.acquire(timeout=timeout):
        raise TimeoutError("two other questions are still running")
    try:
        yield
    finally:
        _slots.release()


def _command(cmd: list[str], stdin: str, timeout: float, cwd: str, **env: str) -> str:
    """Run a command line tool on the subscription."""
    try:
        with _slot(timeout):
            p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=on_the_plan(**env))
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"no answer in {timeout:.0f} s") from None
    if p.returncode and not p.stdout.strip():
        raise RuntimeError((p.stderr.strip() or f"exit code {p.returncode}")[-600:])
    return p.stdout


def _claude_cmd(r: Route, system: str, *more: str, tools: str = "") -> list[str]:
    return [binary("claude"), "-p", "--model", r.model, "--input-format", "stream-json", "--output-format",
            "stream-json", "--verbose", "--tools", tools, "--setting-sources", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence", "--system-prompt", system,
            *(["--effort", r.effort] if r.effort else []), *more]


def _claude_line(prompt: str, images: Iterable[bytes] = ()) -> str:
    content = [{"type": "image", "source": {"type": "base64", "media_type": _mime(i),
                                            "data": base64.b64encode(i).decode()}} for i in images]
    return json.dumps({"type": "user", "message": {"role": "user", "content": [*content, {"type": "text",
                                                                                         "text": prompt}]}}) + "\n"


def _claude_end(line: str | bytes) -> dict | None:
    """The answer, if this line of its output is the one that ends a question."""
    try:
        d = json.loads(line)
    except ValueError:
        return None
    if d.get("type") != "result":
        return None
    if d.get("is_error") or d.get("subtype") != "success":
        raise RuntimeError(str(d.get("result") or d.get("errors") or d.get("subtype")))
    d["result"] = str(d.get("result") or "").strip()
    if d.get("stop_reason") == "refusal":
        raise Refused(d["result"][:120])
    return d


def _claude(r: Route, prompt: str, system: str, schema: dict | None, images: list[bytes], timeout: float, tools: bool | str):
    web, servers = "WebSearch,WebFetch" if tools else "", SERVERS if tools is True else {}
    own = {"mcpServers": {name: {"type": "http", "url": url} for name, url in servers.items()}}
    cmd = _claude_cmd(
        r, system,
        *(["--mcp-config", json.dumps(own), "--disallowedTools", NOT_HIS] if servers else []),
        *(["--allowedTools", ",".join((web, *(f"mcp__{name}" for name in servers)))] if tools else []),
        *(["--json-schema", json.dumps(schema)] if schema else []), tools=web)
    with tempfile.TemporaryDirectory(prefix="ask-") as d:
        out = _command(cmd, _claude_line(prompt, images), timeout, d).splitlines()
    for text in out:
        accounts.heard(text)
    for text in reversed(out):
        if d := _claude_end(text):
            return d.get("structured_output") if schema else d["result"]
    raise RuntimeError("it stopped without a result")


class _Next:
    """The `claude` for the next question. It answers one, so that no picture gets mixed up with the one before."""

    waiting: dict[Route, "_Next"] = {}
    lock = threading.Lock()

    def __init__(self, r: Route) -> None:
        self.dir = tempfile.TemporaryDirectory(prefix="ask-")
        self.p = subprocess.Popen(_claude_cmd(r, PLAIN), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, cwd=self.dir.name, env=on_the_plan())
        self.over = threading.Timer(READY_S, self.left_alone, (r,))
        self.over.daemon = True
        self.over.start()

    def left_alone(self, r: Route) -> None:
        with self.lock:
            if self.waiting.get(r) is self:
                self.close()
                del self.waiting[r]

    @classmethod
    def take(cls, r: Route) -> "_Next":
        with cls.lock:
            c = cls.waiting.pop(r, None)
        if c and c.p.poll() is not None:  # it has ended by itself
            c.close()
        return c if c and c.p.returncode is None else cls(r)

    def ask(self, line: str, timeout: float) -> str:
        self.over.cancel()
        late = threading.Timer(timeout, self.p.kill)
        late.start()
        t0 = time.monotonic()
        try:
            self.p.stdin.write(line)
            self.p.stdin.flush()
            for out in self.p.stdout:
                accounts.heard(out)
                if d := _claude_end(out):
                    return d["result"]
            raise RuntimeError("it stopped without a result" if time.monotonic() - t0 < timeout else f"no answer in {timeout:.0f} s")
        finally:
            late.cancel()
            self.close()

    def close(self) -> None:
        self.over.cancel()
        self.p.kill()
        self.p.wait()
        self.p.stdout.close()
        with contextlib.suppress(OSError):
            self.p.stdin.close()
        self.dir.cleanup()


def ready(job: str = "look") -> None:
    """Have the `claude` for the next question of this kind running, if one is to answer it: on the robot it takes longer to
    start than to answer. Costs nothing but the memory. Google's library takes a second to load there, so that is done, too."""
    if (r := pick(job)) and r.via == "gemini":
        _google(os.environ["GEMINI_API_KEY"])
    if not r or r.via != "claude" or job not in AT_ONCE:
        return
    with _Next.lock:
        if c := _Next.waiting.get(r):
            if c.p.poll() is None:
                return
            c.close()
        _Next.waiting[r] = _Next(r)


def _at_once(job: str, r: Route, prompt: str, system: str, schema: dict | None, images: list[bytes], timeout: float,
             tools: bool | str):
    """Like _claude, by the one that is running already. It was not told what the answer has to look like, so the question says it."""
    said = _Next.take(r).ask(_claude_line(_wants(prompt if system == PLAIN else f"{system}\n\n{prompt}", schema), images), timeout)
    threading.Thread(target=ready, args=(job,), daemon=True).start()
    return _got(said, schema)


def _wants(prompt: str, schema: dict | None) -> str:
    """For who can't be told in another way what the answer has to look like."""
    return prompt + (f"\n\nAnswer with nothing but JSON that fits this schema: {json.dumps(schema)}" if schema else "")


def _got(said: str, schema: dict | None):
    if not schema:
        return said
    answer = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", said))
    if lacks := _lacks(answer, schema):
        raise Refused(f"its answer leaves out {lacks}")
    return answer


def _lacks(answer, schema: dict) -> str:
    """What has to be in it and is not. Who was only told in words what the answer has to look like now and then forgets a part
    of it: 1 of 60 looks at the floor in front of him, 2027-01-01."""
    if isinstance(answer, list):
        inner = [(one, schema.get("items", {})) for one in answer]
    elif isinstance(answer, dict):
        if forgot := [name for name in schema.get("required", ()) if name not in answer]:
            return forgot[0]
        inner = [(answer[name], part) for name, part in schema.get("properties", {}).items() if name in answer]
    else:
        return ""
    return next(filter(None, (_lacks(*one) for one in inner)), "")


class Open:
    """A `claude` that stays open: it knows what it was asked before, and no question waits for the program to start. A number
    came after 0.7 s instead of 1.1 (on a Mac, 2026-12-24). As long as it is there it takes 160 MB of memory."""

    def __init__(self, r: Route, system: str) -> None:
        self.route, self.system = r, system
        self.asked = 0
        self.p: asyncio.subprocess.Process | None = None
        self.dir = tempfile.TemporaryDirectory(prefix="ask-")

    async def start(self) -> None:
        self.p = await asyncio.create_subprocess_exec(
            *_claude_cmd(self.route, self.system), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=self.dir.name, env=on_the_plan(), limit=2**20)

    async def ask(self, text: str, timeout: float) -> str:
        """One question at a time. After an error nothing more can be had from it: close it."""
        self.asked += 1
        self.p.stdin.write(_claude_line(text).encode())
        async with asyncio.timeout(timeout):
            async for line in self.p.stdout:
                accounts.heard(line)
                if d := _claude_end(line):
                    return d["result"]
        raise RuntimeError("it stopped without a result")

    def close(self) -> None:
        if self.p and self.p.returncode is None:
            self.p.terminate()
        self.dir.cleanup()


def _codex(r: Route, prompt: str, system: str, schema: dict | None, images: list[bytes], timeout: float, tools: bool | str):
    with tempfile.TemporaryDirectory(prefix="ask-") as d:
        out = Path(d, "answer.txt")
        cmd = [binary("codex"), "exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config",
               "--ignore-rules", "--sandbox", "read-only", "--color", "never", "--model", r.model,
               "--config", "features.multi_agent=false",  # not every version has an option for it
               "--config", f'model_reasoning_effort="{r.effort or "low"}"',
               "--config", f'web_search="{"live" if tools else "disabled"}"',
               "--output-last-message", str(out)]
        if schema:
            Path(d, "schema.json").write_text(json.dumps(schema))
            cmd += ["--output-schema", str(Path(d, "schema.json"))]
        for i, image in enumerate(images):
            Path(d, f"{i}.jpg").write_bytes(image)
            cmd += ["--image", str(Path(d, f"{i}.jpg"))]
        said = _command([*cmd, "-"], f"{system}\n\n{prompt}", timeout, d, CODEX_HOME=str(codex_home()))
        text = out.read_text().strip() if out.exists() else ""
    if not text:
        raise RuntimeError(said.strip()[-300:] or "it stopped without an answer")
    return json.loads(text) if schema else text


def _antigravity(r: Route, prompt: str, system: str, schema: dict | None, images: list[bytes], timeout: float, tools: bool | str):
    """Google's own agent, by the way in that it has for other programs (agentclientprotocol.com): it is there in half a
    second, and pictures come along with the question. It has to ask before it does anything but search (`_may`), and when
    the answer is no it stops without a word, so it is told beforehand."""
    if tools == "web" and "://" in prompt:
        raise Refused("it can search the web, but not open a page of it")
    servers = [{"type": "http", "name": name, "url": url, "headers": []} for name, url in SERVERS.items() if tools is True]
    with _slot(timeout), tempfile.TemporaryDirectory(prefix="ask-") as d, tempfile.TemporaryFile("w+") as err:
        p = subprocess.Popen([binary("agy"), "acp", "--disable-telemetry"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=err, text=True, cwd=d, env=on_the_plan())
        late, t0, said, n = threading.Timer(timeout, p.kill), time.monotonic(), [], 0
        late.start()

        def tell(**line) -> None:
            p.stdin.write(json.dumps({"jsonrpc": "2.0"} | line) + "\n")
            p.stdin.flush()

        def call(method: str, **params) -> dict:
            nonlocal n
            tell(id=(n := n + 1), method=method, params=params)
            for line in p.stdout:
                got = json.loads(line)
                if got.get("method") == "session/update":
                    now = got["params"]["update"]
                    if now["sessionUpdate"] == "agent_message_chunk":
                        said.append(now["content"].get("text") or "")
                    elif now["sessionUpdate"] == "tool_call":
                        said.clear()  # what it says before it looks something up is not the answer yet
                elif got.get("method") == "session/request_permission":
                    kind = "allow_once" if _may(got["params"]["toolCall"], tools) else "reject_once"
                    pick = next((x["optionId"] for x in got["params"]["options"] if x["kind"] == kind), None)
                    tell(id=got["id"], result={"outcome": {"outcome": "selected", "optionId": pick} if pick else {
                        "outcome": "cancelled"}})
                elif "method" in got and "id" in got:
                    tell(id=got["id"], error={"code": -32601, "message": "there is no such thing here"})
                elif got.get("id") == n:
                    if wrong := got.get("error"):
                        raise RuntimeError(str(wrong.get("message") or wrong))
                    return got["result"]
            if time.monotonic() - t0 >= timeout:
                raise TimeoutError(f"no answer in {timeout:.0f} s")
            err.seek(0)
            raise RuntimeError(err.read().strip()[-300:] or "it stopped without an answer")

        try:
            call("initialize", protocolVersion=1, clientCapabilities={}, clientInfo={"name": "teddypi", "version": "1"})
            session = call("session/new", cwd=os.path.realpath(d), mcpServers=servers)["sessionId"]
            call("session/set_config_option", sessionId=session, configId="model", value=f"{r.model}-{r.effort or 'low'}")
            end = call("session/prompt", sessionId=session, prompt=[
                *({"type": "image", "mimeType": _mime(i), "data": base64.b64encode(i).decode()} for i in images),
                {"type": "text", "text": _wants("\n\n".join(filter(None, (system, ALONE[bool(tools)], prompt))), schema)}])[
                    "stopReason"]
        finally:
            late.cancel()
            p.kill()
            p.wait()
            p.stdout.close()
            with contextlib.suppress(OSError):
                p.stdin.close()
    if end == "refusal":
        raise Refused("".join(said)[:120])
    if end != "end_turn" or not (text := "".join(said).strip()):
        raise RuntimeError(f"it stopped without an answer ({end})")
    return _got(text, schema)


ALONE = ("You have no shell and no files here: answer from what you know and what you see.",
         "You have no shell and no files here. You can search the web, but not open a page by its address.")


def _may(wanted: dict, tools: bool | str) -> bool:
    """The robot's own tools, if the question came with them. No shell and no files."""
    tool = wanted.get("rawInput") or {}
    return tools is True and wanted.get("name") == "call_mcp_tool" and (
        f"mcp__{tool.get('ServerName')}__{tool.get('ToolName')}" not in NOT_HIS.split(","))


def _looked(got) -> int:
    """How often the model has searched the web for this answer. When it doesn't say: once."""
    return max(1, sum(len(c.grounding_metadata.web_search_queries or ()) for c in got.candidates or () if c.grounding_metadata))


def _gemini(r: Route, prompt: str, system: str, schema: dict | None, images: list[bytes], timeout: float, tools: bool | str):
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=system, http_options=types.HttpOptions(timeout=int(timeout * 1000)),
        **({"response_mime_type": "application/json", "response_json_schema": schema} if schema else {}),
        **({"tools": [types.Tool(google_search=types.GoogleSearch())]} if tools else {}),
        **({"thinking_config": types.ThinkingConfig(thinking_level=r.effort)} if r.effort else {}))
    got = _google(os.environ["GEMINI_API_KEY"]).models.generate_content(
        model=r.model, config=config,
        contents=[*(types.Part.from_bytes(data=i, mime_type=_mime(i)) for i in images), prompt])
    if used := got.usage_metadata:
        accounts.spend("gemini", r.model, used.prompt_token_count,
                       (used.candidates_token_count or 0) + (used.thoughts_token_count or 0),
                       accounts.searched("gemini", _looked(got)) if tools else 0.0)
    if not got.text:
        raise Refused(str(got.candidates and got.candidates[0].finish_reason or got.prompt_feedback))
    return json.loads(got.text) if schema else got.text.strip()


def _decision(r: Route, about: str, questions: dict, images: list[bytes], timeout: float) -> dict:
    """Google's model for that: it does not write, so there is nothing to wait for."""
    got = _google(os.environ["GEMINI_API_KEY"]).decisions.create(
        model=r.model, timeout=timeout,
        input=[{"type": "text", "text": about}, *({"type": "image", "data": base64.b64encode(i).decode(), "mime_type": _mime(i),
                                                   "resolution": r.effort or SHARP} for i in images)],
        questions={name: {"type": "noul", "instructions": q} if isinstance(q, str) else
                   {"type": "choice", "instructions": "Which of these fits best?", "criteria": q} for name, q in questions.items()})
    if got.usage:
        accounts.spend("gemini", r.model, got.usage.total_input_tokens or 0, 0)
    if not got.answers:
        raise Refused(str(got.prompt_feedback))
    return {name: a.noul if a.type == "noul" else a.probabilities for name, a in got.answers.items()}


_lines, _line = {}, threading.Lock()


def _google(key: str):
    """The line to it stays open: a new one would take as long as a quick answer. One at a time makes it, because a client that
    nobody keeps hangs up in the middle of its question. v1beta: v1 does not know Google's previews, and the model for robots
    is one."""
    from google import genai

    with _line:
        if key not in _lines:
            _lines[key] = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
        return _lines[key]


def _guess(r: Route, about: str, questions: dict, images: list[bytes], timeout: float) -> dict:
    """The same from a model that writes its answer: how likely it finds each, in percent."""
    percent = {"type": "integer", "description": "how likely that is, 0 to 100"}
    shape = {name: percent | {"description": f"how likely the answer is yes, 0 to 100: {q}"} if isinstance(q, str) else {
        "type": "object", "additionalProperties": False, "required": list(q),
        "properties": {k: percent | {"description": f"how likely it is this one, 0 to 100: {v}"} for k, v in q.items()}}
        for name, q in questions.items()}
    said = RUNNERS[r.via](r, about, PLAIN, {"type": "object", "additionalProperties": False, "required": list(shape),
                                            "properties": shape}, images, timeout, False)
    out = {}
    for name, q in questions.items():
        if isinstance(q, str):
            out[name] = min(100, max(0, said[name])) / 100
        else:
            total = sum(said[name].values()) or 1
            out[name] = {k: v / total for k, v in said[name].items()}
    return out


def _anthropic(r: Route, prompt: str, system: str, schema: dict | None, images: list[bytes], timeout: float, tools: bool | str):
    got = paid(timeout=timeout, max_retries=1).beta.messages.create(  # the last way out: it answers from what it knows
        model=r.model, max_tokens=16_000, system=system,
        **({} if "haiku" in r.model else {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}),
        output_config={"effort": r.effort or "low",
                       **({"format": {"type": "json_schema", "schema": schema}} if schema else {})},
        messages=[{"role": "user", "content": [
            *({"type": "image", "source": {"type": "base64", "media_type": _mime(i),
                                           "data": base64.b64encode(i).decode()}} for i in images),
            {"type": "text", "text": prompt}]}])
    if got.stop_reason == "refusal":
        raise Refused("safety")
    if got.stop_reason not in ("end_turn", "stop_sequence"):
        raise RuntimeError(f"stopped early: {got.stop_reason}")
    text = "".join(b.text for b in got.content if b.type == "text").strip()
    return json.loads(text) if schema else text


RUNNERS: dict[str, Callable] = {"claude": _claude, "codex": _codex, "antigravity": _antigravity, "gemini": _gemini,
                                "anthropic": _anthropic}


# ---- teddy models ----------------------------------------------------------------------------------------------------

def status() -> list[dict]:
    """Every job with its routes in the order he would try them now, and what each of them lacks."""
    return [{"job": job, "routes": [{"route": str(r), "missing": missing(r.via), "resting": health.resting(r),
                                     "seconds": health.took.get(r)} for r in order(job)]} for job in JOBS]
