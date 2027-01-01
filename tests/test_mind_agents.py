"""Coding agents for whole tasks (src/teddypi/mind/agents.py), with stand-ins for Codex and Claude Code that print what the
real ones do."""

import json
import os
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

from teddypi.mind import accounts, agents, models

CODEX = """
say({"type": "thread.started", "thread_id": "t-1"})
say({"type": "turn.started"})
say({"type": "item.started", "item": {"id": "1", "type": "command_execution", "command": "git status", "status": "in_progress"}})
say({"type": "item.completed", "item": {"id": "1", "type": "command_execution", "command": "git status", "exit_code": 0}})
say({"type": "item.completed", "item": {"id": "2", "type": "file_change", "changes": [{"path": "/w/src/wave.py", "kind": "update"}]}})
"""
CODEX_ENDS = """
say({"type": "item.completed", "item": {"id": "3", "type": "agent_message", "text": "The wave is slower now."}})
say({"type": "turn.completed", "usage": {"input_tokens": 10}})
"""
CLAUDE = """
say({"type": "system", "subtype": "init", "session_id": "s-1"})
say({"type": "assistant", "message": {"content": [{"type": "text", "text": "I look at what is there."},
                                                  {"type": "tool_use", "name": "Bash", "input": {"command": "git diff"}}]}})
say({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": "/w/src/wave.py"}}]}})
say({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "utilization": 0.3,
                                                     "resetsAt": time.time() + 9000}})
say({"type": "result", "subtype": "success", "is_error": False, "result": "Done, and tested."})
"""


ANTIGRAVITY = """
step = lambda n, state, kind, **more: say({"event": "step_update", "step_update": {
    "conversation_id": "c-1", "step_index": n, "state": state, "step_type": kind, **more}})
say({"event": "init", "conversation_id": "c-1", "init": {"model": "gemini-4-neon-medium"}})
step(1, "DONE", "agent_response", usage={})
step(2, "ACTIVE", "tool", tool_name="write_file", tool_info={"parameters": {"Path": "/w/src/wave.py"}})
step(2, "DONE", "tool", tool_name="write_file", tool_info={"parameters": {"Path": "/w/src/wave.py"}})
step(3, "ACTIVE", "tool", tool_name="run_command", tool_info={"parameters": {"CommandLine": "pytest -q"}})
step(4, "ACTIVE", "agent_response", text_delta="The wave ")
step(4, "DONE", "agent_response", text_delta="is slower.\\n")
say({"event": "result", "result": {"conversation_id": "c-1", "status": "SUCCESS", "response": "The [wave](file:///tmp/x/wave.py) is slower.\\n"}})
"""
# what Pi 1.12 prints: its own tries after a bad moment, what each answer has cost, and at the end that it is settled
PI = """
def answers(*content, stop="stop", error=None):
    plan = "google-ai-ultra/" in " ".join(sys.argv)
    say({"type": "message_end", "message": {
        "role": "assistant", "content": list(content), "provider": "google-ai-ultra" if plan else "google", "model": "gemini-4-neon",
        "usage": {"input": 1000, "output": 100, "cacheRead": 0, "cost": {"total": 0 if plan else 0.3}}, "stopReason": stop,
        **({"errorMessage": error} if error else {})}})
say({"type": "session", "version": 3, "id": "p-1", "cwd": os.getcwd()})
say({"type": "message_end", "message": {"role": "user", "content": [{"type": "text", "text": "..."}]}})
answers(stop="error", error="503 The model is overloaded")
answers({"type": "thinking", "thinking": "hm"}, {"type": "text", "text": "I look first."},
        {"type": "toolCall", "id": "1", "name": "bash", "arguments": {"command": "git diff"}}, stop="toolUse")
say({"type": "tool_execution_start", "toolCallId": "1", "toolName": "bash", "args": {"command": "git diff"}})
answers({"type": "toolCall", "id": "2", "name": "edit", "arguments": {}}, stop="toolUse")
say({"type": "tool_execution_start", "toolCallId": "2", "toolName": "edit", "args": {"path": "/w/src/wave.py", "edits": []}})
answers({"type": "text", "text": "The wave is slower."})
say({"type": "agent_settled", "aborted": False})
"""


@pytest.fixture
def agent(tmp_path, monkeypatch):
    """`agent("codex", CODE)` makes a `codex` that does this; `.ran("codex")` is how it was called."""
    home = tmp_path / "home"
    for file in (home / ".claude/.credentials.json", home / "codex/auth.json",
                 home / ".gemini/antigravity-cli/antigravity-oauth-token-unified", home / "pi/auth.json"):
        file.parent.mkdir(parents=True)
        file.write_text('{"google-ai-ultra": {"type": "oauth"}}')
    (tmp_path / "bin").mkdir()
    (tmp_path / "work").mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(models, "CODEX_HOME", home / "codex")
    monkeypatch.setattr(models, "PI_HOME", home / "pi")
    monkeypatch.setattr(accounts, "PI_ENDS", "2999-12-31")
    monkeypatch.setattr(models, "health", models._Health())
    monkeypatch.setattr(models, "binary", lambda name: str(p) if (p := tmp_path / "bin" / name).exists() else None)
    monkeypatch.setattr(accounts, "LOOKS", {})
    monkeypatch.setitem(models.JOBS, "code", models._routes(  # whoever is the best today: here Codex begins and Claude goes on
        "codex:gpt-6.2-sol:medium, claude:claude-opus-5-6:medium, pi:gemini-4-neon:medium, antigravity:gemini-4-neon:medium, "
        "gemini:gemini-4-neon:medium"))
    for key in models.KEYS:
        monkeypatch.setenv(key, "made-up")

    def make(name: str, code: str) -> None:
        p = tmp_path / "bin" / name
        p.write_text(f"""#!{sys.executable}
import json, os, subprocess, sys, time
say = lambda d: print(json.dumps(d), flush=True)
json.dump({{"args": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(), "env": dict(os.environ)}},
          open({str(tmp_path / name)!r}, "w"))
{code}""")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    make.ran = lambda name: json.loads((tmp_path / name).read_text())
    make.cwd = str(tmp_path / "work")
    return make


def test_a_task_from_beginning_to_end(agent):
    agent("codex", CODEX + CODEX_ENDS)
    heard = []
    done = agents.work("Make the wave slower.", agent.cwd, system="You are quick.", on_step=heard.append, env={"PYTHONPATH": "/w/src"})
    assert (done.ok, done.text, done.session, str(done.route)) == (True, "The wave is slower now.", "t-1", "codex:gpt-6.2-sol:medium")
    assert heard == done.steps == ["$ git status", "changed src/wave.py", "The wave is slower now."]
    ran = agent.ran("codex")
    assert ran["cwd"] == os.path.realpath(agent.cwd) and ran["stdin"] == "Make the wave slower."
    assert ran["env"]["PYTHONPATH"] == "/w/src" and not set(models.KEYS) & set(ran["env"])  # the plan pays, not a key
    a = ran["args"]
    assert a[0] == "exec" and {"--ignore-user-config", "--dangerously-bypass-approvals-and-sandbox"} <= set(a)
    assert any(x.startswith('developer_instructions="You are quick.\\n\\nNobody can answer you') for x in a)
    assert 'mcp_servers.teddypi.url="http://127.0.0.1:8765/mcp"' in a
    assert 'mcp_servers.teddypi.disabled_tools=["say", "update_myself", "sign_in", "build"]' in a


def test_when_a_plan_is_used_up_the_next_agent_goes_on(agent):
    agent("codex", CODEX + """say({"type": "turn.failed", "error": {"message":
        "You've hit your usage limit. Upgrade to Pro or try again in 2 hours 10 minutes."}})""")
    agent("claude", CLAUDE)
    done = agents.work("Make the wave slower.", agent.cwd, body=False)
    assert done.ok and done.route.via == "claude" and done.text == "Done, and tested." and done.session == "s-1"
    assert len(done.handed_on) == 1 and "hit your usage limit" in done.handed_on[0]
    story = agent.ran("claude")["stdin"]
    assert story.startswith("Make the wave slower.\n\n<begun>") and "- changed src/wave.py" in story and "2 hours 10" in story
    assert done.steps[-4:] == ["changed src/wave.py", "I look at what is there.", "$ git diff", "Edit src/wave.py"]
    a = agent.ran("claude")["args"]
    hidden = a[a.index("--disallowedTools") + 1].split(",")
    assert {"mcp__teddypi__say", "mcp__phone__phone_say", "mcp__teddypi__move", "mcp__teddypi__lab_run"} <= set(hidden)
    assert "mcp__teddypi__status" not in hidden and a[a.index("--permission-mode") + 1] == "bypassPermissions"
    # Codex rests for the two hours now, for every job, and Claude has said how full its plan is
    assert models.pick("deep").via == "claude" and accounts.windows("claude")["five hours"]["used"] == 0.3


def test_it_goes_on_with_the_same_agent_which_remembers(agent):
    agent("codex", CODEX + CODEX_ENDS)
    agent("claude", CLAUDE)
    first = agents.work("Make the wave slower.", agent.cwd)
    second = agents.work("Now the other hand.", agent.cwd, resume=first)
    ran = agent.ran("codex")
    assert second.ok and ran["args"][:2] == ["exec", "resume"] and ran["args"][-2:] == ["t-1", "-"]
    assert ran["stdin"] == "Now the other hand."
    models.health.failed(first.route, "You've hit your usage limit")
    third = agents.work("Both hands.", agent.cwd, resume=second)
    story = agent.ran("claude")["stdin"]
    assert third.route.via == "claude" and "It was asked: Now the other hand." in story and "- The wave is slower now." in story
    assert "--resume" not in agent.ran("claude")["args"]


def test_a_conversation_that_is_gone_is_told_as_a_story(agent):
    agent("codex", """
if "resume" in sys.argv:
    sys.exit("Error: no rollout found for thread id t-0")
""" + CODEX + CODEX_ENDS)
    route = models.order("code")[0]
    first = agents.Done("Make the wave slower.", agent.cwd, route=route, session="t-0", steps=["changed src/wave.py"])
    done = agents.work("Now the other hand.", agent.cwd, resume=first)
    assert done.ok and done.route == route and done.session == "t-1" and not done.handed_on and not models.health.resting(route)
    story = agent.ran("codex")["stdin"]
    assert "resume" not in agent.ran("codex")["args"] and story.startswith("Now the other hand.") and "asked: Make the wave" in story


def test_stop_ends_everything_it_has_started(agent, tmp_path):
    """A server in a session of its own has left its group."""
    pid = tmp_path / "pid"
    agent("codex", CODEX + f"""
p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
open({str(pid)!r}, "w").write(str(p.pid))
time.sleep(60)""")
    stop, got = threading.Event(), []
    t = threading.Thread(target=lambda: got.append(agents.work("Go.", agent.cwd, stop=stop)))
    t.start()
    while not (pid.exists() and pid.read_text()):
        time.sleep(0.02)
    stop.set()
    t.join(8)
    assert got and not got[0].ok and got[0].why == "stopped" and got[0].steps[0] == "$ git status"
    alive = Path(f"/proc/{pid.read_text()}/stat")
    assert not alive.exists() or alive.read_text().split()[2] == "Z"  # nobody may have collected it here
    assert not models.health.resting(got[0].route)  # that was not its fault


def test_what_it_left_behind_does_not_keep_him_waiting(agent):
    agent("codex", CODEX + CODEX_ENDS.replace("say({\"type\": \"turn.completed\", \"usage\": {\"input_tokens\": 10}})", "") + """
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)""")  # it holds the output open
    agent("claude", CLAUDE)
    t0 = time.monotonic()
    done = agents.work("Go.", agent.cwd)
    assert time.monotonic() - t0 < 8 and done.route.via == "claude" and "stopped in the middle" in done.handed_on[0]


def test_a_task_has_its_time(agent):
    agent("codex", CODEX + "time.sleep(60)")
    done = agents.work("Go.", agent.cwd, timeout=1)
    assert not done.ok and done.why == "it took too long" and done.steps


def test_pi_works_on_the_google_plan_and_then_on_the_key(agent, tmp_path):
    agent("pi", PI)
    talk = "\n\n<talk>\nHow it came up:\nDinner is ready.\n</talk>"
    first = agents.work(f"Make the wave slower.{talk}", agent.cwd, system="You are quick.")
    assert first.ok and first.text == "The wave is slower." and first.session == "p-1" and first.route.via == "pi"
    assert first.steps == ["I look first.", "$ git diff", "edit src/wave.py", "The wave is slower."]
    ran = agent.ran("pi")
    a, system = ran["args"], ran["args"][ran["args"].index("--append-system-prompt") + 1]
    assert ran["stdin"] == "Make the wave slower." and a[a.index("--model") + 1] == "google-ai-ultra/gemini-4-neon:medium"
    assert "--no-mcp" in a and system.startswith("You are quick.") and "People at Google may read" in system
    assert ran["env"]["PI_CODING_AGENT_DIR"] == str(tmp_path / "home/pi") and not set(models.KEYS) & set(ran["env"])
    agents.work("Now the other hand.", agent.cwd, resume=first)
    a = agent.ran("pi")["args"]
    assert a[a.index("--session") + 1] == "p-1"
    # the allowance is used up: the same program goes on with the key, but only as far as the free credit goes
    models.health.failed(first.route, "429 You've reached your monthly Google AI Ultra allowance in third-party apps. Resets in 3d 4h.")
    accounts.allow("gemini", 20)
    done = agents.work(f"Again.{talk}", agent.cwd, body=False)
    assert done.ok and done.route.via == "gemini" and accounts.left("gemini") == pytest.approx(20 - 4 * 0.3)
    ran = agent.ran("pi")
    a = ran["args"]
    assert ran["stdin"] == f"Again.{talk}"  # Google does not use what comes over a key that is paid for
    assert ran["env"]["GEMINI_API_KEY"] == "made-up" and "ANTHROPIC_API_KEY" not in ran["env"] and "--no-mcp" not in a
    assert a[a.index("--model") + 1] == "google/gemini-4-neon:medium" and "People at Google" not in " ".join(a)
    assert {"mcp__teddypi__say", "mcp__teddypi__move"} <= set(a[a.index("--exclude-tools") + 1].split(","))
    his = json.loads((tmp_path / "home/pi/mcp.json").read_text())["mcpServers"]["teddypi"]
    assert "8765" in his["url"] and his["exposure"] == "direct"  # or he sees no pictures
    accounts.allow("gemini", 1.7)
    with pytest.raises(models.NoModel, match="gemini:gemini-4-neon:medium: the free credit is used up"):
        agents.work("And again.", agent.cwd)
    accounts.allow("gemini", 20)
    assert not accounts.resting("gemini")


def test_antigravity_comes_after_pi(agent):
    agent("agy", ANTIGRAVITY)
    first = agents.work("Make the wave slower.", agent.cwd, system="You are quick.")
    assert first.ok and first.text == "The wave is slower." and first.session == "c-1" and first.route.via == "antigravity"
    assert first.steps == ["write_file src/wave.py", "$ pytest -q", "The wave is slower."]
    a = agent.ran("agy")["args"]
    assert a[0] == "-p" and a[1].startswith("You are quick.") and a[1].endswith("\n\nMake the wave slower.")
    assert a[a.index("--model") + 1] == "gemini-4-neon-medium" and a[a.index("--add-dir") + 1] == agent.cwd
    agents.work("Now the other hand.", agent.cwd, resume=first)
    a = agent.ran("agy")["args"]
    assert a[a.index("--conversation") + 1] == "c-1"
    agent("agy", 'say({"event": "result", "result": {"status": "ERROR", "error": "Individual quota reached. Resets in 2h15m."}})')
    with pytest.raises(models.NoModel, match="Individual quota reached"):
        agents.work("Again.", agent.cwd)
    assert models.health.resting(first.route)


def test_nobody_there(agent):
    agent("codex", 'say({"type": "turn.failed", "error": {"message": "boom"}})')
    with pytest.raises(models.NoModel, match="codex:gpt-6.2-sol:medium: boom; claude:.*not installed; pi:.*not installed; "
                       "antigravity:.*not installed; gemini:.*no free credit"):
        agents.work("Go.", agent.cwd)


def test_somebody_who_waits_does_not_stand_in_line(agent, monkeypatch):
    agent("codex", CODEX + CODEX_ENDS)
    monkeypatch.setattr(agents, "_places", threading.BoundedSemaphore(1))
    with agents._places:
        assert agents.work("What is the neck limit?", agent.cwd, job="deep").ok
        with pytest.raises(models.NoModel, match="other tasks"):
            agents.work("Build it.", agent.cwd, timeout=0.3)
