"""Model routing (src/teddypi/mind/models.py) with stand-ins for the Claude and Codex command line tools."""

import asyncio
import json
import os
import signal
import stat
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from teddypi.mind import accounts, models

SCHEMA = {"type": "object", "properties": {"fell": {"type": "boolean"}}, "required": ["fell"],
          "additionalProperties": False}
PNG = b"\x89PNG....."
FAKE_CLAUDE = """
import json, os, sys
a = sys.argv[1:]
got = json.loads(sys.stdin.readline())
json.dump({"args": a, "content": got["message"]["content"], "key": os.environ.get("ANTHROPIC_API_KEY"),
           "cwd": os.getcwd()}, open(LOG, "w"))
print(json.dumps({"type": "system", "subtype": "init"}))
if os.path.exists(LOG + ".down"):
    print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in"}))
    sys.exit(1)
r = {"type": "result", "subtype": "success", "is_error": False, "result": "No. "}
if "--json-schema" in a:
    r["structured_output"] = {"fell": False}
print(json.dumps(r))
"""
FAKE_CODEX = """
import json, os, sys
a = sys.argv[1:]
KNOWN = '''exec -c --config --enable --disable --strict-config -i --image -m --model -p --profile -s --sandbox -C --cd --add-dir
--skip-git-repo-check --ephemeral --ignore-user-config --ignore-rules --output-schema --color --json -o --output-last-message -'''
if strange := [x for x in a if x.startswith("-") and x not in KNOWN.split()]:  # as version 0.166.0 does, which the robot has
    sys.exit(f"error: unexpected argument '{strange[0]}' found")
out = a[a.index("--output-last-message") + 1]
json.dump({"args": a, "stdin": sys.stdin.read(), "key": os.environ.get("OPENAI_API_KEY"),
           "home": os.environ["CODEX_HOME"], "schema": "--output-schema" in a and json.load(open(a[a.index("--output-schema") + 1])),
           "images": [open(a[i + 1], "rb").read().decode("latin1") for i, x in enumerate(a) if x == "--image"]}, open(LOG, "w"))
open(out, "w").write('{"fell": true}' if "--output-schema" in a else "Yes.")
print("tokens used")
"""


@pytest.fixture
def tools(tmp_path, monkeypatch):
    """A PATH with fake `claude` and `codex`, both signed in, and API keys that must not leak into them."""
    bindir, home = tmp_path / "bin", tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude/.credentials.json").write_text("{}")
    (home / "codex").mkdir()
    (home / "codex/auth.json").write_text("{}")
    bindir.mkdir()
    for name, code in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
        p = bindir / name
        p.write_text(f"#!{sys.executable}\nLOG = {str(tmp_path / name)!r}\n{code}")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(models, "CODEX_HOME", home / "codex")
    monkeypatch.setattr(models, "health", models._Health())
    for k in ("GEMINI_API_KEY", "ELEVENLABS_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up")
    monkeypatch.setenv("OPENAI_API_KEY", "made-up")
    return lambda name: json.loads((tmp_path / name).read_text())


def test_claude_on_the_subscription(tools):
    assert models.ask("Did he fall?", images=[PNG], schema=SCHEMA, job="judge", system="You watch a robot.") == {"fell": False}
    ran = tools("claude")
    assert ran["key"] is None  # the plan pays, not the key
    assert [c["type"] for c in ran["content"]] == ["image", "text"] and ran["content"][1]["text"] == "Did he fall?"
    assert ran["content"][0]["source"]["media_type"] == "image/png"
    a = ran["args"]
    assert a[a.index("--model") + 1] == "claude-opus-5-6" and a[a.index("--tools") + 1] == ""
    assert a[a.index("--system-prompt") + 1] == "You watch a robot."
    assert models.ask("Did he fall?") == "No."


FAKE_AGY = """
import json, os, sys
say = lambda **d: print(json.dumps({"jsonrpc": "2.0"} | d), flush=True)
now = lambda what, **more: say(method="session/update", params={"sessionId": "s-1", "update": {"sessionUpdate": what, **more}})
words = lambda text, what="agent_message_chunk": now(what, content={"type": "text", "text": text})
def may(i, name, kind, **raw):
    say(id=str(i), method="session/request_permission", params={"sessionId": "s-1", "toolCall": {
        "toolCallId": str(i), "name": name, "kind": kind, "title": name, "rawInput": raw}, "options": [
        {"optionId": "yes", "name": "Allow", "kind": "allow_once"}, {"optionId": "no", "name": "Deny", "kind": "reject_once"}]})
log = {"args": sys.argv[1:], "key": os.environ.get("GEMINI_API_KEY"), "answers": []}
for line in sys.stdin:
    d = json.loads(line)
    if "method" in d:
        log[d["method"]] = d["params"]
    else:
        log["answers"].append(d["result"]["outcome"])
    json.dump(log, open(LOG, "w"))
    if d.get("method") == "initialize":
        say(id=d["id"], result={"protocolVersion": 1, "agentCapabilities": {"promptCapabilities": {"image": True}}})
    elif d.get("method") == "session/new":
        say(id=d["id"], result={"sessionId": "s-1"})
    elif d.get("method") == "session/prompt":
        asked, text = d["id"], d["params"]["prompt"][-1]["text"]
        if os.path.exists(LOG + ".down"):
            say(id=asked, error={"code": -32603, "message": "Individual quota reached. Resets in 2h15m."})
            continue
        words("I should look.", "agent_thought_chunk")
        words("Let me see. ")
        now("tool_call", toolCallId="1", title="Run date", kind="execute", status="pending")
        may(1, "run_command", "execute", CommandLine="date")
    elif "method" in d:
        say(id=d["id"], result={})
    elif len(log["answers"]) < 3:
        may(2, "call_mcp_tool", "execute", ServerName="teddypi", ToolName=("status", "say")[len(log["answers"]) - 1], Arguments={})
    else:
        for piece in ('```json\\n{"fell": ', 'true}\\n```') if "schema" in text else ("No, he ", "stands."):
            words(piece)
        say(id=asked, result={"stopReason": "end_turn"})
"""


def test_antigravity_answers_too(tools, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "made-up")
    p, home = tmp_path / "bin/agy", tmp_path / "home/.gemini/antigravity-cli"
    monkeypatch.setattr(models, "binary", lambda name: str(p) if name == "agy" else None)
    p.write_text(f"#!{sys.executable}\nLOG = {str(tmp_path / 'agy')!r}\n{FAKE_AGY}")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    with pytest.raises(models.NoModel, match="Antigravity is not signed in"):
        models.search("Does he stand?")
    home.mkdir(parents=True)
    (home / "antigravity-oauth-token-unified").write_text("{}")
    assert models.search("Does he stand?") == "No, he stands."
    ran = tools("agy")
    assert ran["key"] is None and ran["session/new"]["mcpServers"] == []  # the plan pays, not the key
    assert ran["session/set_config_option"] == {"sessionId": "s-1", "configId": "model", "value": "gemini-helium-low"}
    assert [a["optionId"] for a in ran["answers"]] == ["no", "no", "no"]  # no shell, and nothing of the robot's
    with pytest.raises(models.NoModel, match="not open a page"):
        models.search("What does https://example.com say?")
    with pytest.raises(models.NoModel) as e:  # his home is nothing for Google to learn from
        models.ask("Did he fall?", images=[PNG], schema=SCHEMA, job="judge")
    assert "antigravity" not in str(e.value)
    monkeypatch.setattr(models, "GOOGLE_SEES", True)
    assert models.ask("Did he fall?", images=[PNG], schema=SCHEMA, job="judge", system="You watch a robot.") == {"fell": True}
    ran = tools("agy")
    assert [c["type"] for c in ran["session/prompt"]["prompt"]] == ["image", "text"]
    said = ran["session/prompt"]["prompt"][1]["text"]
    assert said.startswith("You watch a robot.\n\nYou have no shell") and "\n\nDid he fall?\n\n" in said
    assert models.ask("Does he stand?", job="deep", tools=True) == "No, he stands."
    ran = tools("agy")
    assert "teddypi" in [x["name"] for x in ran["session/new"]["mcpServers"]]
    assert [a["optionId"] for a in ran["answers"]] == ["no", "yes", "no"]  # his own tools, but he doesn't talk through it
    (tmp_path / "agy.down").touch()
    with pytest.raises(models.NoModel, match="Individual quota reached"):
        models.search("Does he stand?")
    assert models.health.resting(models.Route("antigravity", "gemini-4-neon", "medium"))  # all of it, until it starts again


OPEN_CLAUDE = """
import json, os, sys
print(json.dumps({"type": "system", "subtype": "init", "args": sys.argv[1:]}), flush=True)
for n, line in enumerate(sys.stdin, 1):
    text = json.loads(line)["message"]["content"][-1]["text"]
    if text == "leave":
        sys.exit()
    print(json.dumps({"type": "assistant"}), flush=True)
    print(json.dumps({"type": "result", "subtype": "success", "is_error": text == "fail", "result":
                      f"{n} {text} {os.environ.get('ANTHROPIC_API_KEY')} {os.getcwd()} "}), flush=True)
"""


def test_a_claude_that_stays_open_answers_one_question_after_the_other(tools, tmp_path):
    p = tmp_path / "bin/claude"
    p.write_text(f"#!{sys.executable}\n{OPEN_CLAUDE}")

    async def run():
        r = models.pick("ask")
        one, two = models.Open(r, "You judge."), models.Open(r, "You judge.")
        await one.start()
        await two.start()
        where = os.path.realpath(one.dir.name)
        assert await one.ask("first", 5) == f"1 first None {where}"  # the plan pays, not the key
        assert await one.ask("second", 5) == f"2 second None {where}" and one.asked == 2
        with pytest.raises(RuntimeError, match="3 fail"):
            await one.ask("fail", 5)
        with pytest.raises(RuntimeError, match="without a result"):
            await two.ask("leave", 5)
        one.close(), two.close()
        assert await one.p.wait() == -signal.SIGTERM and await two.p.wait() == 0
        assert not os.path.exists(where)
    asyncio.run(run())


def test_the_next_one_is_running_before_he_looks(tools, tmp_path, monkeypatch):
    monkeypatch.setenv("TEDDYPI_MODEL_LOOK", "claude:claude-haiku-5-5:low")
    p, starts = tmp_path / "bin/claude", tmp_path / "starts"
    p.write_text(f"""#!{sys.executable}
import json, os, sys
open({str(starts)!r}, "a").write("x")
said = "".join(c.get("text", "+") for c in json.loads(sys.stdin.readline())["message"]["content"])
answer = '```json\\n{{"fell": true}}\\n```' if "JSON that fits this schema" in said else f"{{said}} {{os.environ.get('ANTHROPIC_API_KEY')}}"
print(json.dumps({{"type": "result", "subtype": "success", "result": answer}}), flush=True)
sys.stdin.read()  # it stays until it is sent away
""")

    def until(what):
        end = time.monotonic() + 5
        while not what() and time.monotonic() < end:
            time.sleep(0.01)
        assert what()
    models.ready("look")
    models.ready("look")
    until(lambda: starts.exists() and starts.read_text() == "x")  # one, and nobody has asked yet
    r = models.pick("look")
    first = models._Next.waiting[r]
    assert models.ask("What is there?", images=[PNG], job="look") == "+What is there? None"  # the plan pays, not the key
    assert first.p.returncode is not None and not os.path.exists(first.dir.name)
    until(lambda: r in models._Next.waiting)  # and the next one is there again
    assert models.ask("Did he fall?", schema=SCHEMA, job="look") == {"fell": True}
    until(lambda: r in models._Next.waiting)
    last = models._Next.waiting[r]
    last.left_alone(r)
    assert last.p.returncode is not None and not models._Next.waiting
    assert models.ask("And now?", job="look").startswith("And now?")  # then it takes as long as the program needs to start
    until(lambda: r in models._Next.waiting)
    models._Next.waiting[r].left_alone(r)
    other = models.pick("arms")
    assert models.ask("How do they hold their arms?", job="arms").startswith("How do they") and other != r
    until(lambda: other in models._Next.waiting)  # and then the one for that kind of question is there
    models._Next.waiting[other].left_alone(other)


@pytest.mark.parametrize("said, forgot", [
    ('{"fell": true, "over": []}', ""), ('{"over": []}', "fell"),
    ('```json\n{"fell": true, "over": [{"what": "a wire", "thick_mm": 4}, {"what": "a cord"}]}\n```', "thick_mm")])
def test_an_answer_that_leaves_something_out_is_for_the_next_one_to_give(said, forgot):
    wire = {"type": "object", "required": ["what", "thick_mm"], "properties": {"what": {"type": "string"}, "thick_mm": {"type": "integer"}}}
    schema = SCHEMA | {"required": ["fell", "over"], "properties": SCHEMA["properties"] | {"over": {"type": "array", "items": wire}}}
    if not forgot:
        assert models._got(said, schema) == json.loads(said)
        return
    with pytest.raises(models.Refused, match=f"leaves out {forgot}"):  # nobody has to rest for that
        models._got(said, schema)


def test_when_one_is_late_the_next_one_is_asked_too(tools, monkeypatch):
    opus, sol, said, took, who = *models._routes("claude:claude-opus-5-6:low, codex:gpt-6.2-sol:low"), {}, [], set()
    nobody, heard = threading.active_count(), threading.Event()

    def answers(r, prompt, system, schema, images, timeout, tools):
        took.append(r)
        who.add(threading.get_ident())
        seconds, answer = said[r]
        heard.wait(min(seconds, timeout))
        if seconds > timeout or not answer:
            raise TimeoutError(f"{r.via} knows nothing")
        return answer

    def asks(late, opus_says, sol_says, timeout=5.0):
        monkeypatch.setattr(models, "LATE", late / timeout)
        said.update({opus: opus_says, sol: sol_says})
        for what in (took, who, heard, models.health.bad):
            what.clear()
        try:
            return models.ask("How far is it free?", job="floor", timeout=timeout)
        except models.NoModel as e:
            return str(e)
        finally:
            heard.set()
            while threading.active_count() > nobody:  # also whoever was not heard
                time.sleep(0.01)

    monkeypatch.setenv("TEDDYPI_MODEL_FLOOR", f"{opus}, {sol}")
    monkeypatch.setattr(models, "_at_once", lambda job, *a: answers(*a))
    monkeypatch.setitem(models.RUNNERS, "codex", answers)
    assert asks(4, (0, "42"), (0, "80")) == "42" and took == [opus]
    assert asks(0.2, (9, "42"), (0, "80")) == "80" and took == [opus, sol] and len(who) == 2  # it thinks and thinks
    assert asks(0.2, (1, "42"), (4, "80")) == "42" and took == [opus, sol]  # a little late, and the other one later still
    assert asks(0.2, (1, "42"), (0, "")) == "42" and took == [opus, sol]  # the other one knows nothing
    assert asks(4, (0, ""), (0, "80")) == "80" and took == [opus, sol] and len(who) == 1  # who has given up is not waited for
    assert "nothing" in asks(1, (9, "42"), (1.4, "80"), timeout=1.5)  # nor is anybody longer than he was told to
    assert took == [opus, sol] and list(models.health.bad) == [opus]  # and who was only asked late need not rest
    monkeypatch.setenv("TEDDYPI_MODEL_FLOOR", str(opus))  # nobody else is there
    assert asks(0.2, (1, "42"), (0, "80")) == "42" and took == [opus]


def test_a_job_can_be_left_undone(monkeypatch):
    assert [str(r) for r in models.JOBS["whom"]] == ["claude:claude-opus-5-6:low"]
    monkeypatch.setenv("TEDDYPI_MODEL_WHOM", "none")
    assert models.routes("whom") == [] and models.pick("whom") is None


def test_it_may_look_things_up(tools, monkeypatch):
    monkeypatch.setenv("TEDDYPI_MODEL_DEEP", "claude:claude-opus-5-6:medium")
    models.ask("Will it rain tomorrow?", job="deep", tools=True)
    a = tools("claude")["args"]
    said = {flag: a[a.index(flag) + 1] for flag in ("--tools", "--mcp-config", "--allowedTools", "--disallowedTools")}
    assert said["--tools"] == "WebSearch,WebFetch"  # no shell and no files
    assert json.loads(said["--mcp-config"])["mcpServers"]["teddypi"] == {"type": "http", "url": "http://127.0.0.1:8765/mcp"}
    assert said["--allowedTools"] == "WebSearch,WebFetch,mcp__teddypi,mcp__phone" and "mcp__teddypi__say" in said["--disallowedTools"]
    assert "--strict-mcp-config" in a
    monkeypatch.setenv("TEDDYPI_MODEL_DEEP", "codex:gpt-6.2-sol:low")
    models.ask("Will it rain tomorrow?", job="deep", tools=True)
    assert 'web_search="live"' in tools("codex")["args"]
    models.ask("Did he fall?", job="deep")
    assert 'web_search="disabled"' in tools("codex")["args"]


def test_a_sign_in_of_his_own_goes_before_the_one_in_his_settings(tools, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "old")
    assert models.on_the_plan()["CLAUDE_CODE_OAUTH_TOKEN"] == "old"
    models.claude_token().parent.mkdir(parents=True)
    models.claude_token().write_text("new\n")
    assert models.on_the_plan()["CLAUDE_CODE_OAUTH_TOKEN"] == "new"


def test_a_quick_look_at_the_web(tools, monkeypatch):
    monkeypatch.setenv("TEDDYPI_MODEL_SEARCH", "codex:gpt-6-luna:low")
    assert models.search("Who won last night?") == "Yes." and 'web_search="live"' in tools("codex")["args"]
    monkeypatch.delenv("TEDDYPI_MODEL_SEARCH")
    assert models.search("Who won last night?") == "No."
    a = tools("claude")["args"]
    assert a[a.index("--allowedTools") + 1] == "WebSearch,WebFetch" and "--mcp-config" not in a  # his own would take time
    assert "aloud" in a[a.index("--system-prompt") + 1]


def test_the_claude_code_inside_the_agent_sdk_will_do(tools, tmp_path, monkeypatch):
    monkeypatch.setattr(models, "find_spec", lambda name: SimpleNamespace(origin=str(tmp_path / "sdk/__init__.py")))
    (tmp_path / "sdk/_bundled").mkdir(parents=True)
    (tmp_path / "bin/claude").rename(tmp_path / "sdk/_bundled/claude")
    assert models.binary("claude") == str(tmp_path / "sdk/_bundled/claude")
    assert models.ask("Did he fall?") == "No."


def test_the_next_route_answers_when_one_is_down(tools, tmp_path):
    (tmp_path / "claude.down").touch()
    assert models.ask("Did he fall?", images=[b"\xff\xd8jpeg"], schema=SCHEMA, job="judge") == {"fell": True}
    ran = tools("codex")
    assert ran["key"] is None and ran["home"].endswith("codex") and ran["schema"] == SCHEMA
    assert ran["stdin"].endswith("Did he fall?") and ran["images"] == ["\xff\xd8jpeg"]
    assert {"read-only", "--ignore-user-config", "features.multi_agent=false"} <= set(ran["args"])
    # it was not logged in, so claude rests now: it is not tried again until its pause is over
    (tmp_path / "claude").unlink()
    models.ask("And now?", job="judge")
    assert not (tmp_path / "claude").exists()
    r = next(x for x in models.status() if x["job"] == "judge")["routes"]
    assert "sign-in" in r[0]["resting"] and r[1]["seconds"] >= 0 and r[2]["missing"] == "no GEMINI_API_KEY"


def test_everything_down_says_why(tools, monkeypatch):
    monkeypatch.setenv("TEDDYPI_MODEL_NOTE", "gemini:gemini-helium, eleven:agent")
    with pytest.raises(models.NoModel, match="no GEMINI_API_KEY.*no ELEVENLABS_API_KEY"):
        models.ask("hello", job="note")


def test_an_owner_can_choose_the_model(tools, monkeypatch):
    monkeypatch.setenv("TEDDYPI_MODEL_LOOK", "codex:gpt-6.2-sol:medium")
    assert models.pick("look") == models.Route("codex", "gpt-6.2-sol", "medium")
    assert models.ask("What is there?", job="look") == "Yes."
    assert 'model_reasoning_effort="medium"' in tools("codex")["args"]


def test_a_route_reads_back_as_it_was_written(monkeypatch):
    for text in ("codex:gpt-live-1.2", "eleven:gpt-6-sol:none:fast", "eleven:gemini-helium::fast"):
        monkeypatch.setenv("TEDDYPI_MODEL_VOICE", text)
        assert [str(r) for r in models.routes("voice")] == [text]
    assert models.routes("voice")[0].tier == "fast"


def test_with_a_voice_of_his_own_nobody_else_speaks_for_him(tools, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "x")
    assert len(models.routes("voice")) > 1 and {r.via for r in models.routes("voice")} == {"eleven"}
    monkeypatch.setenv("TEDDYPI_MODEL_VOICE", "codex:gpt-live-1.2")  # unless his owner says so
    assert [r.via for r in models.routes("voice")] == ["codex"]


def test_pick_skips_what_is_missing(tools):
    assert models.pick("voice").via == "codex"  # no ElevenLabs key in this test
    models.health.failed(models.Route("codex", "gpt-live-1.2"), "no network")
    assert models.pick("voice") is None


def test_yes_or_no_in_a_moment_and_from_who_has_to_write_it(tools, monkeypatch):
    asked = {}
    questions = {"fell": "Did he fall?", "where": {"floor": "he lies on the floor", "chair": "he sits on the chair"}}

    def create(**request):
        asked.update(request)
        return SimpleNamespace(usage=SimpleNamespace(total_input_tokens=1_000_000), prompt_feedback=None, answers={
            "fell": SimpleNamespace(type="noul", noul=0.97),
            "where": SimpleNamespace(type="choice", probabilities={"floor": 0.9, "chair": 0.1})})
    monkeypatch.setattr(models, "_google", lambda key: SimpleNamespace(decisions=SimpleNamespace(create=create)))
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    accounts.allow("gemini", 1)
    assert models.decide("His camera.", questions, [PNG]) == {"fell": 0.97, "where": {"floor": 0.9, "chair": 0.1}}
    assert asked["questions"]["fell"] == {"type": "noul", "instructions": "Did he fall?"}
    assert asked["questions"]["where"]["criteria"] == questions["where"] and asked["input"][0]["text"] == "His camera."
    assert (asked["input"][1]["type"], asked["input"][1]["mime_type"]) == ("image", "image/png")
    assert accounts.left("gemini") == pytest.approx(0.9)  # a million tokens read, and nothing written
    models.ready("decide")
    quick = models.pick("decide")
    models.health.failed(quick, "no network")
    with pytest.raises(models.NoModel):
        models.decide("His camera.", questions, by=quick)  # whoever wants the quick one wants no other
    models.ready("decide")
    assert not models._Next.waiting  # nobody would ever ask the `claude` for that

    monkeypatch.delenv("GEMINI_API_KEY")
    seen = []
    monkeypatch.setitem(models.RUNNERS, "claude", lambda r, prompt, system, schema, images, timeout, tools:
                        seen.append(schema) or {"fell": 4, "where": {"floor": 60, "chair": 20}})
    assert models.decide("His camera.", questions) == {"fell": 0.04, "where": {"floor": 0.75, "chair": 0.25}}
    assert "Did he fall?" in seen[0]["properties"]["fell"]["description"] and seen[0]["required"] == ["fell", "where"]


def test_whoever_asks_google_first_shares_one_line_to_it(monkeypatch):
    """A client that nobody keeps hangs up in the middle of its question, and v1 does not know the model for robots."""
    from google import genai

    made = []
    monkeypatch.setattr(genai, "Client", lambda **how: time.sleep(0.05) or made.append(how) or SimpleNamespace())
    monkeypatch.setattr(models, "_lines", {})
    with ThreadPoolExecutor(4) as pool:
        lines = list(pool.map(models._google, ["x"] * 4))
    assert len(made) == 1 and len({id(line) for line in lines}) == 1 and made[0]["http_options"] == {"api_version": "v1beta"}


def test_every_job_has_a_subscription_or_needs_a_key():
    for job, routes in models.JOBS.items():
        assert routes and all(r.via in ("claude", "codex", "antigravity", "pi", "gemini", "anthropic", "eleven") for r in routes)
        vias = [r.via for r in routes]
        if "anthropic" in vias:
            assert vias.index("anthropic") == len(vias) - 1  # the paid key is the last way out


def test_the_paid_client_stays_within_the_free_credit(tools, monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    used = SimpleNamespace(input_tokens=100_000, output_tokens=0, cache_creation_input_tokens=80_000, cache_read_input_tokens=500_000)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    with pytest.raises(models.NoModel, match="no free credit"):
        models.paid()
    accounts.allow("anthropic", 1)
    client = models.paid(max_retries=0)
    assert isinstance(client, anthropic.Anthropic) and client.max_retries == 0
    monkeypatch.setattr(anthropic.resources.beta.messages.Messages, "create", lambda self, **_: SimpleNamespace(usage=used))
    client = models.paid()
    client.beta.messages.create(model="claude-opus-5-6")
    assert accounts.left("anthropic") == pytest.approx(1 - 0.25 * 4)  # 100,000 new, 80,000 to keep, 500,000 kept
    with pytest.raises(models.NoModel, match="used up"):
        client.beta.messages.create(model="claude-opus-5-6")
