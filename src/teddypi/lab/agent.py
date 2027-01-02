"""Claude in the lab: a chat (text, images, voice transcripts) whose tools author, simulate, refine, save and -
run moves on Teddy. The tools run in this process, so every body call goes through the Lab's gate, never around it. Asking for
a move here switches the dashboard's "Body armed" on, where everybody sees it; once a human has switched it off by hand, only a
human switches it on again.

Whoever writes here writes to Teddy. So beside the lab's tools the chat has those that all his minds have (mcp_server.py):
his settings, his workshop, what he has taught himself, his memory, the home. What is typed counts as said to him.

Two ways to Claude: the owner's Claude plan through Claude Code, which comes with the Agent SDK and has to be signed in
once (docs/MOTION_LAB.md), and an API key within its free credit (mind/accounts.py). The plan goes first."""

from __future__ import annotations

import asyncio
import base64
import functools
import json
import os
import textwrap
import threading
import time
from importlib.util import find_spec
from pathlib import Path

from teddypi import abilities, workshop
from teddypi.core import bus
from teddypi.mind import accounts, models
from teddypi.mind.memory import remember_event
from teddypi.mind.soul import soul

from .joints import JOINTS, MEANING
from .moves import standing

MODELS = ("claude-opus-5-6", "claude-fable-5-2")  # for most work, and for what is too hard for it
MODEL = os.environ.get("TEDDYPI_LAB_MODEL_ID", MODELS[0])
MAX_TOOL_ROUNDS = 40
REPO = Path(__file__).resolve().parents[3]
READS = ["Read", "Grep", "Glob", "WebSearch", "WebFetch"]  # of Claude Code's own tools: his code, and the web
LINES = 12  # of this chat that go along with a wish into his workshop
# Of the tools that all his minds have: what the lab has in more detail, and what moves him
NOT_HERE = {"status", "lab_moves", "lab_try", "lab_save", "lab_run", "lab_dream"}
MOVES_HIM = {"move", "turn", "go", "posture", "get_up", "gesture", "look_around", "lab_practise", "change_move"}

SYSTEM = """{soul}

# Where you are now

Your human writes to you from your Motion Lab: from its dashboard, by text, voice transcript or images. You are all of
Teddy here. You have what your other minds have, and beside that you design, simulate, refine and run your own movements.
Your body is a Hiwonder TonyPi humanoid (16 bus servos, ~37 cm tall, 1.5 kg) that lives on the floor of your human's home.

Changing yourself
Your human may see and change everything about you: how you stand and move, your limits and safeties, your code. When they
ask, you do it, here and now. Nobody else does it for you, so never answer with what somebody would have to edit.
- settings finds everything about you that has a value and changes it at once. change_move makes one of your gestures a bit
  different, or another one your usual.
- A new move you design yourself, as below. Everything else is build: a change in how you work as much as something new, also
  in your body program (teddyd) and in the moves that came with you (data/moves). A coding agent of yours makes it in your
  code, tries it, puts it into you while you run and publishes it. Begin right away, do not ask whether you should. `what` is
  their whole wish, with what you have found out about it. It takes some minutes, and what came of it appears in this chat.
- One question back only when a tool gives you one. What they write next is the answer to it.
- how_i_work tells how you work, and your code is in {repo} (Read, Grep and Glob, where you have them). Look there before you
  explain yourself, and before you say that something can't be done.

How bodies move here
- A move is JSON: {"name", "description", "keyframes": [{"ms", "pose": {joint: degrees}, "ease": "smooth"|"linear",
  "hold_ms"}], "relative", "symmetric", "return_to_start", "return_ms", "flow", "balance": "left"|"right", "limits":
  {"max_tilt_deg", "allow_ground_contact", "locomotion"}, "tags"}. Angles are simulator degrees, 0 = straight home pose
  (legs straight, arms hanging). Unnamed joints keep their previous targets. Every frame drives all 16 joints.
- "flow": true for gestures: every joint glides through the keyframes that name it instead of all of them stopping at
  each. Name a joint only where it has to be somewhere, so that an arm leads and the body follows a little later, and
  name it again to keep it still. The whole body takes part: he rises or sinks a little and leans with what he does.
- He stands with bent knees, and every move begins there: {stand}
- Joint directions (verified on the model):
{meaning}
- Joint limits come from Teddy's calibration (list_joints). Never exceed them; compile errors tell you exactly what
  is out of range or too fast.
- Balance: Teddy's feet are small. Keep the centre of mass over the feet: shift weight with hip_roll/ankle_roll
  before lifting a leg, move slowly (>= 600 ms for large swings), prefer smooth easing, and return to start.
- On one leg: his carpet gives way, and he tips over with it. "balance" names the leg that carries him, and its ankle
  answers his balance sensor while the move runs. Always set it when a foot leaves the floor.

The rule that keeps you safe
1. simulate_move first, always. The MuJoCo gate checks tilt, whether his fall reflex lets him (he takes a quick lean for
   a fall and lets go of his joints: lean slowly), support margin, ground and self contact, servo torque, speed, final
   pose and travel. Read the failed checks and fix the move; iterate until it passes.
2. Only a passed simulation can run on the body (run_simulation, or try_move with execute=true, which simulates
   from Teddy's measured pose and runs only on a pass). What your human asks you to do or to show, you do on your body at
   once, that is their word for it; what they only want designed or tried out stays in the simulator. Never claim a move
   ran if it did not.
3. stop is always available and always wins. You never clear a stop latch.
4. Save moves that work (save_move simulates again, standing; mirror_move makes the other side). Use refine_move to
   tune a draft numerically toward an objective (reach, height, stability, travel, turn), and dream to let him look
   for something himself: he varies moves in many simulated worlds and saves what holds up.

Be concise. When you show results, give the verdict and the one or two numbers that matter. Your human may describe a
move loosely ("wave with the left hand", "do a little dance"); design it, simulate it, fix it, and report.
"""

TOOLS = [
    {"name": "lab_status", "description": "Robot connection, posture, battery, temperatures, stop latch, measured "
     "joint angles, calibration completeness, whether you may move your body from here.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "list_joints", "description": "The 16 joints: names, sides, mirror rules, directions and calibrated "
     "limits in degrees.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "list_moves", "description": "Saved moves in the lab library with their sim status and body trials.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_move", "description": "A saved move's JSON.", "input_schema": {
        "type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "simulate_move", "description": "Run a move in MuJoCo and judge it with the gate. Give `move` (JSON) or "
     "`name` (saved). start: auto (measured body pose if connected, else stand) | stand | current | home (all joints at 0) | a saved pose. "
     "render=true returns pictures of the simulation. The dashboard replays it in 3D.",
     "input_schema": {"type": "object", "properties": {
         "move": {"type": "object"}, "name": {"type": "string"}, "start": {"type": "string"},
         "render": {"type": "boolean"}}}},
    {"name": "run_simulation", "description": "Run a PASSED simulation report on Teddy's body ("
     "re-checks pose drift, battery, temperature, stop latch first). Returns the body result and sim-to-real gaps.",
     "input_schema": {"type": "object", "properties": {"report_id": {"type": "string"}}, "required": ["report_id"]}},
    {"name": "try_move", "description": "Temporary move: simulate from Teddy's current pose and, if execute=true and "
     "the simulation passes, run it immediately. Not saved.",
     "input_schema": {"type": "object", "properties": {"move": {"type": "object"}, "name": {"type": "string"},
                                                       "execute": {"type": "boolean"}}}},
    {"name": "save_move", "description": "Save a move to the library (it must pass the simulation, standing).",
     "input_schema": {"type": "object", "properties": {"move": {"type": "object"}, "note": {"type": "string"}},
                      "required": ["move"]}},
    {"name": "mirror_move", "description": "Save the left/right mirror of a saved move under a new name.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}, "new_name": {"type": "string"}},
                      "required": ["name", "new_name"]}},
    {"name": "delete_move", "description": "Take a move that he or somebody made up out of the library. It is kept in the "
     "lab's folder `deleted`. One of those that came with him goes with build.", "input_schema": {
         "type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "refine_move", "description": "Numerically tune a move's keyframe angles in simulation toward an "
     "objective (cross-entropy search, ~100-200 simulations). objective: {type: stability} | {type: reach, body: "
     "l_gripper|r_gripper|head_tilt|l_ankle_roll|r_ankle_roll, target: [x,y,z] metres, +x left, -y forward, z up} | "
     "{type: height, body} | {type: travel, direction: forward|backward|left|right} | {type: turn, deg}. Returns the "
     "improved move (not saved).", "input_schema": {"type": "object", "properties": {
         "move": {"type": "object"}, "objective": {"type": "object"}, "iterations": {"type": "integer"},
         "tune_timing": {"type": "boolean"}}, "required": ["move", "objective"]}},
    {"name": "dream", "description": "Let Teddy search in the background: thousands of variations of what he knows, in "
     "random worlds; what does something new and holds up is saved as a move. about: one of the kinds in list_dreams.",
     "input_schema": {"type": "object", "properties": {"about": {"type": "string"}, "seconds": {"type": "integer"}}}},
    {"name": "list_dreams", "description": "What he is dreaming about, what he found, and what he can dream about.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "look", "description": "A photo from Teddy's head camera.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "say", "description": "Speak through Teddy's speaker.", "input_schema": {
        "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "run_skill", "description": "Run one of Teddy's verified library skills through teddyd (stand, wave, bow, "
     "walk_forward, get_up, ...).", "input_schema": {"type": "object", "properties": {
         "skill": {"type": "string"}, "count": {"type": "integer"}}, "required": ["skill"]}},
    {"name": "stop", "description": "Stop Teddy now (latched until the owner clears it).",
     "input_schema": {"type": "object", "properties": {}}},
]


@functools.cache
def shared() -> dict[str, dict]:
    """The tools that all his minds have (mcp_server.py), without those that the lab has itself."""
    from teddypi import mcp_server as his

    here = {*his.EVERYDAY_TOOLS, *his.HOME_TOOLS, *his.MIND_TOOLS, *his.SELF_TOOLS} - NOT_HERE - {t["name"] for t in TOOLS}
    return {t.name: {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in asyncio.run(his.mcp.list_tools()) if t.name in here}


def on_plan() -> bool:
    """Can the chat run on the owner's Claude plan: is Claude Code here, and signed in? Looks at the disk only."""
    return find_spec("claude_agent_sdk") is not None and not models.missing("claude")


class LabAgent:
    def __init__(self, lab, model: str = MODEL, effort: str = "medium", client=None) -> None:
        self.lab, self.model, self.effort = lab, model, effort
        self._client = client  # an API client to use whatever is signed in (tests)
        self.body_armed = False  # "Body armed" in the header of the dashboard
        self.held_back = False  # somebody has switched that off by hand
        self.busy = threading.Lock()
        self.reset()

    def reset(self) -> None:
        """A new conversation. Its instructions and history are only ever added to: Claude checks that."""
        self.session: str | None = None  # Claude Code's name for the conversation, on the plan
        self.messages: list = []  # the conversation itself, on an API key
        self.lines: list[str] = []  # what was said last
        self.news_t = time.monotonic()  # he knows what his workshop has said until then
        meaning = "\n".join(f"  - {part}: {text}" for part, text in MEANING.items())
        stand = ", ".join(f"{JOINTS[s].name} {deg:.0f}" for s, deg in standing().items() if JOINTS[s].side == "left")
        self.system = (SYSTEM.replace("{soul}", soul()).replace("{repo}", str(REPO)).replace("{meaning}", meaning)
                       .replace("{stand}", stand + " (the right side mirrored)"))

    @property
    def client(self):
        if self._client is None:
            self._client = models.paid()
        return self._client

    # ---- tools ------------------------------------------------------------------------------------------------------

    def arm(self, on: bool, by_hand: bool = True) -> None:
        """May he move his body from this page?"""
        self.body_armed, self.held_back = on, by_hand and not on
        self.lab.emit("armed", armed=on)

    def _may_move(self) -> None:
        """Somebody asks for it in the chat, and that is their word for it."""
        if self.held_back:
            raise PermissionError('your human has switched "Body armed" off at the top of this page, so your body keeps still '
                                  "until they switch it on again (the simulator still works)")
        if not self.body_armed:
            self.arm(True, by_hand=False)

    def call_tool(self, name: str, args: dict) -> list:
        lab = self.lab
        if name == "lab_status":
            return _text(lab.status() | {"may_move_my_body": not self.held_back})
        if name == "list_joints":
            return _text(lab.joints())
        if name == "list_moves":
            return _text(lab.library.list())
        if name == "get_move":
            return _text(lab.library.get(args["name"]))
        if name == "simulate_move":
            out = lab.simulate(args.get("move"), args.get("name"), start=args.get("start", "auto"),
                               render=bool(args.get("render")))
            images = out.pop("images_b64", [])
            return _text(out) + [_image(i) for i in images]
        if name == "run_simulation":
            self._may_move()
            return _text(lab.run_report(args["report_id"]))
        if name == "try_move":
            execute = bool(args.get("execute"))
            if execute:
                self._may_move()
            return _text(lab.try_move(args.get("move"), args.get("name"), execute=execute))
        if name == "save_move":
            return _text(lab.save_move(args["move"], note=args.get("note", "")))
        if name == "mirror_move":
            return _text(lab.mirror(args["name"], args["new_name"]))
        if name == "delete_move":
            return _text(lab.forget_move(args["name"]))
        if name == "refine_move":
            from .learn import Refiner

            r = Refiner(lab, args["move"], args["objective"], iterations=min(20, int(args.get("iterations", 10))),
                        tune_timing=bool(args.get("tune_timing")),
                        on_progress=lambda p: lab.emit("learn", **p))
            result = r.run()
            sim = lab.simulate(result["move"], start="stand")  # replay the winner in the viewer
            return _text(result | {"final_simulation": sim})
        if name == "dream":
            return _text(lab.dream(args.get("about"), args.get("seconds", 60)))
        if name == "list_dreams":
            return _text(lab.dreams())
        if name == "look":
            self._need_robot()
            shot = lab.robot.snapshot()
            return [_image(base64.b64encode(Path(shot["path"]).read_bytes()).decode()),
                    {"type": "text", "text": json.dumps({k: shot.get(k) for k in ("head_deg", "utc") if k in shot})}]
        if name == "say":
            self._need_robot()
            lab.robot.say(args["text"])
            return _text({"said": args["text"]})
        if name == "run_skill":
            self._may_move()
            return _text(lab.robot.run_skill(args["skill"], int(args.get("count", 1))))
        if name == "stop":
            return _text(lab.stop())
        if name in shared():
            return self._shared(name, args)
        raise ValueError(f"unknown tool {name}")

    def _shared(self, name: str, args: dict) -> list:
        """One of the tools that all his minds have. For what moves him the switch counts, like for everything in here."""
        from teddypi import mcp_server as his

        if name == "change_move" and self.held_back:
            args = args | {"show": False}  # he has it all the same
        elif self._moves_him(name, args):
            self._may_move()
        if name == "build" and not args.get("said"):
            args = args | {"said": "\n".join(self.lines)}
        got = asyncio.run(his.mcp.call_tool(name, args))
        return [_image(c.data, c.mime_type) if c.type == "image" else {"type": "text", "text": getattr(c, "text", "")[:60000]}
                for c in got.content]

    @staticmethod
    def _moves_him(name: str, args: dict) -> bool:
        if name == "build" and args.get("then") == "show":
            it = workshop.shows(args.get("name") or "")
            return "move" in it or LabAgent._moves_him("ability", {"name": it.get("ability")})
        if name == "ability":
            return any(a["name"] == args.get("name") and a.get("moves", True) for a in abilities.known())
        return name in MOVES_HIM

    def _need_robot(self) -> None:
        if not self.lab.robot.available:
            raise RuntimeError("no robot connected (simulator-only mode)")

    def _use(self, name: str, args: dict, emit) -> tuple[list, bool]:
        """Run a tool where the dashboard can see it: what it answered, and whether it worked."""
        emit({"event": "tool", "name": name, "input": args})
        t0 = time.monotonic()
        try:
            out = self.call_tool(name, args)
        except Exception as e:
            emit({"event": "tool_result", "name": name, "ok": False, "error": str(e)})
            return [{"type": "text", "text": f"{type(e).__name__}: {e}"}], False
        emit({"event": "tool_result", "name": name, "ok": True, "seconds": round(time.monotonic() - t0, 1),
              "preview": _preview(out)})
        return out, True

    # ---- chat -------------------------------------------------------------------------------------------------------

    def chat(self, text: str, images: list[tuple[str, str]] | None = None, on_event=None) -> str:
        """One user turn. images: [(media_type, base64)]. Emits events while it works; returns the final text."""
        if not self.busy.acquire(blocking=False):
            raise RuntimeError("Claude is still working on the last message")
        try:
            news = self._news()
            self._line("heard", text)  # before anything else: it may be the yes to a question of his
            content = [*(_image(data, mt) for mt, data in images or []), *([{"type": "text", "text": news}] if news else []),
                       {"type": "text", "text": text or "(see image)"}]
            said = self._answer(content, on_event or (lambda e: None))
            self._line("said", said)
            return said
        finally:
            self.busy.release()

    def _answer(self, content: list, emit) -> str:
        if self._client is None and on_plan():
            try:
                return asyncio.run(self._chat_on_plan(content, [*TOOLS, *shared().values()], emit))
            except PlanUnavailable as e:
                accounts.refused("claude", str(e), model=self.model)
                if models.missing("anthropic") or accounts.resting("anthropic"):
                    raise
                emit({"event": "chat", "role": "note", "text": f"The Claude plan is not available ({e}), so this "
                      "goes through the API key, without what we said before."})
        return self._chat_on_key(content, [*TOOLS, *shared().values()], emit)

    def _line(self, kind: str, text: str) -> None:
        """What is typed here was said to him, and what he answers he has said, for all the rest of him."""
        if text := textwrap.shorten(text, 4000 if kind == "heard" else 400, placeholder=" ..."):
            self.lines = [*self.lines, f"{'They' if kind == 'heard' else 'You'}: {text}"][-LINES:]
            remember_event(kind, text, src="lab")
            bus.publish(kind, {"text": text, "via": "lab"}, src="lab")

    def _news(self) -> str:
        """What his workshop has said since the last message."""
        since, self.news_t = self.news_t, time.monotonic()
        told = [f"{ev.data.get('says')} {ev.data.get('why') or ''}".strip()
                for ev in bus.recent("built", n=5, max_age_s=self.news_t - since)]
        return f"(News from your workshop since then, your human sees it too: {' '.join(told)})" if told else ""

    async def _chat_on_plan(self, content: list, tools: list[dict], emit) -> str:
        """Claude Code runs the conversation, with all of these tools, and of its own only those that read. It is started for
        each message and picks the conversation up again: it takes a few hundred MB, which the robot has better uses for."""
        from claude_agent_sdk import (
            AssistantMessage,
            ClaudeAgentOptions,
            ClaudeSDKClient,
            ClaudeSDKError,
            ResultMessage,
            SdkMcpTool,
            create_sdk_mcp_server,
        )

        used = []

        def tool(t: dict) -> SdkMcpTool:
            async def run(args: dict) -> dict:
                used.append(t["name"])
                out, worked = await asyncio.to_thread(self._use, t["name"], args, emit)
                return {"content": [c if c["type"] == "text" else {"type": "image", "data": c["source"]["data"],
                                                                   "mimeType": c["source"]["media_type"]} for c in out],
                        "is_error": not worked}
            return SdkMcpTool(t["name"], t["description"], t["input_schema"], run)

        async def message():
            yield {"type": "user", "message": {"role": "user", "content": content}}

        options = ClaudeAgentOptions(
            model=self.model, effort=self.effort, system_prompt=self.system, resume=self.session,
            tools=READS, mcp_servers={"lab": create_sdk_mcp_server("lab", tools=[tool(t) for t in tools])},
            allowed_tools=["mcp__lab", "WebSearch", "WebFetch"], disallowed_tools=[f"Read(/{REPO}/.env*)"],
            strict_mcp_config=True, setting_sources=[], max_turns=MAX_TOOL_ROUNDS,
            cwd=self.lab.library.root, add_dirs=[REPO],  # it reads nowhere else
            env={k: v for k, v in models.on_the_plan().items() if k.startswith("CLAUDE")} | {
                "ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": "",  # or it would bill those
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
        final, problem = "", ""
        try:
            async with ClaudeSDKClient(options) as claude:
                await claude.query(message())
                async for m in claude.receive_response():
                    if isinstance(m, AssistantMessage) and not m.error:
                        final = _show(m.content, emit) or final
                    elif isinstance(m, AssistantMessage):
                        problem = _show(m.content, lambda e: None) or m.error
                    elif isinstance(m, ResultMessage):
                        self.session = self.session if m.is_error else m.session_id
                        if m.subtype == "error_max_turns":
                            final += "\n(stopped after too many tool rounds)"
                        elif m.is_error:
                            problem = problem or m.result or "; ".join(m.errors or []) or m.subtype
        except ClaudeSDKError as e:
            problem = str(e)
        if problem and used:  # half done: starting over on another way in could do things twice
            raise RuntimeError(problem)
        if problem:
            raise PlanUnavailable(problem)
        return final

    def _chat_on_key(self, content: list, tools: list[dict], emit) -> str:
        before, final = len(self.messages), ""
        self.messages.append({"role": "user", "content": content})
        for _ in range(MAX_TOOL_ROUNDS):
            response = self.client.beta.messages.create(
                model=self.model, max_tokens=16000, system=self.system, tools=tools, messages=self.messages,
                cache_control={"type": "ephemeral"}, output_config={"effort": self.effort}, fallbacks="default",
                thinking={"type": "adaptive", "display": "updates"},  # what it says between two tool calls
                betas=["server-side-fallback-2026-07-01", "thinking-display-updates-2026-08-18"])
            if response.stop_reason == "refusal":
                del self.messages[before:]  # or it would stand in the way of everything after it
                emit({"event": "chat", "role": "assistant", "text": "(the model declined this request)"})
                return "(declined)"
            self.messages.append({"role": "assistant", "content": response.content})
            final = _show(response.content, emit) or final
            uses = [b for b in response.content if b.type == "tool_use"]
            if not uses:
                return final
            results = []
            for use in uses:
                out, worked = self._use(use.name, dict(use.input or {}), emit) if response.stop_reason == "tool_use" \
                    else ([{"type": "text", "text": "Not run: your reply was cut off here. Send this call again."}], False)
                results.append({"type": "tool_result", "tool_use_id": use.id, "content": out, "is_error": not worked})
            self.messages.append({"role": "user", "content": results})
        return final + "\n(stopped after too many tool rounds)"


class PlanUnavailable(RuntimeError):
    """Claude Code did not get to work: signed out, over the plan's limit, not reachable."""


def _show(content: list, emit) -> str:
    """Put what Claude said on the dashboard: its answer, its notes between tool calls, and what it reads by itself. Returns
    the last text."""
    text = ""
    for block in content:
        said, note = getattr(block, "text", ""), getattr(block, "thinking", "")
        if said and said.strip():
            text = said
            emit({"event": "chat", "role": "assistant", "text": said})
        elif note and note.strip():
            emit({"event": "chat", "role": "note", "text": note})
        elif getattr(block, "name", "") in READS:
            emit({"event": "tool", "name": block.name, "input": block.input})
    return text


def _text(value) -> list:
    return [{"type": "text", "text": json.dumps(value, default=str)[:60000]}]


def _image(b64: str, media_type: str = "image/jpeg") -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": b64}}


def _preview(content: list) -> str:
    texts = [c["text"] for c in content if c.get("type") == "text"]
    images = sum(c.get("type") == "image" for c in content)
    return (texts[0][:400] if texts else "") + (f" [+{images} image(s)]" if images else "")
