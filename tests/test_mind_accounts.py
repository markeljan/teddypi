"""What is left of the plans and credits (src/teddypi/mind/accounts.py), and what the choice of a model makes of it."""

import json
import stat
import sys
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from teddypi.mind import accounts, models
from teddypi.mind.models import Route

HOUR = 3600
MISSING = models.missing
SOL, OPUS = Route("codex", "gpt-6.2-sol", "medium"), Route("claude", "claude-opus-5-6", "medium")
# as Claude Code 2.1.358 and Codex 0.180.0 say it (2026-12-28)
CLAUDE = {"type": "rate_limit_event", "rate_limit_info": {
    "status": "allowed", "rateLimitType": "seven_day", "overageStatus": "rejected", "isUsingOverage": False}}
CODEX = {"ordinaryUsageAllowed": True, "rateLimits": {
    "limitId": "codex", "secondary": None, "credits": {"hasCredits": False}, "rateLimitReachedType": None}}


@pytest.fixture(autouse=True)
def all_there(monkeypatch):
    monkeypatch.setattr(models, "missing", lambda via: "")
    monkeypatch.setattr(models, "health", models._Health())


def claude_says(used: float, hours_left: float, **info) -> None:
    until = time.time() + hours_left * HOUR
    accounts.heard(json.dumps(CLAUDE | {"rate_limit_info": CLAUDE["rate_limit_info"] | {
        "resetsAt": until, "unifiedWindows": {"seven_day": {"utilization": used, "resetsAt": until}}} | info}))


def codex_says(percent: float, hours_left: float, **more) -> None:
    accounts.codex(CODEX | {"rateLimits": CODEX["rateLimits"] | {"primary": {
        "usedPercent": percent, "windowDurationMins": 10080, "resetsAt": time.time() + hours_left * HOUR}}} | more)


@pytest.mark.parametrize("text, at", [
    ("You've hit your limit · resets 7:20pm (America/New_York)", "28 19:20"),
    ("You've hit your weekly limit · resets Dec 31, 8am", "31 08:00"),
    ("You've hit your Opus limit · resets Thu 12:00am", "31 00:00"),
    ("5-hour limit reached ∙ resets 3am", "29 03:00"),
    ("You've hit your usage limit. Upgrade to Pro or try again in 3 days 4 hours 12 minutes.", "31 23:02"),
    ("You've hit your usage limit for GPT-6-Luna, or try again at Jan 5th, 2027 3:45 PM.", "05 15:45"),
    ("Individual quota reached. Resets in 2h15m30s.", "28 21:05"),
    ("You exceeded your current quota. Please retry in 32.1s.", "28 18:50"),
    ("You've hit your limit · resets 6:49pm", "28 18:51"),  # a moment ago: not tomorrow
    ("429 You've reached your monthly Google AI Ultra allowance in third-party apps. Resets in 1d 4h. Learn more: https://x.y", "29 22:50"),
    ("Your credit balance is too low to access the Anthropic API.", ""),
])
def test_every_provider_says_in_its_own_words_when_it_comes_back(text, at, monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        got = accounts.back_at(text, datetime(2026, 12, 28, 18, 50).timestamp())
        assert (datetime.fromtimestamp(got).strftime("%d %H:%M") if got else "") == at and accounts.LIMIT.search(text)
    finally:
        monkeypatch.undo()
        time.tzset()


def test_he_thinks_also_when_nothing_of_it_can_be_written_down(full_card, caplog):
    claude_says(0.4, 24)
    accounts.spend("gemini", "gemini-3.6-flash", 1000, 10)
    assert accounts.known() == {} and len(caplog.messages) == 1


def test_a_bad_moment_is_not_a_limit():
    for text in ("connection reset", "Codex ran out of room in the model's context window",
                 "Rate limit reached for gpt-6 on tokens per min. Please try again in 1.2s"):
        assert not accounts.refused("codex", text)
    assert accounts.resting("codex") == ""


def test_a_plan_that_is_used_up_rests_for_every_job_until_it_starts_again(monkeypatch):
    models.health.failed(SOL, "You've hit your usage limit or try again in 2 hours.")
    other = models._Health()  # of another of his programs
    assert "usage limit" in other.resting(Route("codex", "gpt-6-luna", "low")) and not other.resting(OPUS)
    assert models.pick("code") == OPUS and models.pick("deep").via == "claude"
    monkeypatch.setattr(accounts.time, "time", lambda t=time.time() + 2.1 * HOUR: t)
    assert models.pick("deep").via == "codex"


def test_one_model_may_be_used_up_alone():
    models.health.failed(OPUS, "You've hit your Opus limit · resets 6pm")
    assert models.health.resting(OPUS) and not models.health.resting(Route("claude", "claude-haiku-5-5"))
    models.health.ok(OPUS, 1.0)  # it works after all
    assert not models.health.resting(OPUS)


def test_the_plan_with_the_most_to_spare_gets_the_work_that_nobody_waits_for(monkeypatch):
    vias = lambda job: [r.via for r in models.order(job)]  # noqa: E731
    assert vias("code") == ["claude", "codex", "antigravity", "pi", "gemini"]  # nothing known: as it is written there
    claude_says(0.8, 100)  # four fifths gone, and more than half of the week to go
    codex_says(24, 60)
    assert [accounts.spare(plan) for plan in ("claude", "codex")] == pytest.approx([0.2 - 100 / 168, 0.76 - 60 / 168], abs=1e-4)
    assert vias("code") == ["codex", "claude", "antigravity", "pi", "gemini"]
    assert vias("deep")[0] == "codex" and vias("small")[0] == "claude"  # somebody waits: the best first, as long as there is any
    assert vias("sleep") == ["codex", "claude", "gemini", "anthropic"]  # a key comes after every plan
    monkeypatch.setenv("TEDDYPI_MODEL_CODE", "codex:gpt-6.2-sol:high, claude:claude-opus-5-6")
    assert vias("code") == ["codex", "claude"]  # what the owner has chosen stays


def test_what_a_full_window_means():
    codex_says(100, 3)
    assert accounts.resting("codex").startswith("the week is used up until") and models.pick("deep").via == "claude"
    codex_says(2, 160)  # they have started it again before its time
    assert not accounts.resting("codex")
    codex_says(50, 100, ordinaryUsageAllowed=False)
    assert accounts.resting("codex") == "the ChatGPT plan is used up"
    claude_says(0.5, 60, isUsingOverage=True)  # it would go on, for money
    assert accounts.resting("claude") == "You've hit your limit"


def test_antigravity_has_two_groups(tmp_path, monkeypatch):
    soon = datetime.fromtimestamp(time.time() + 50 * HOUR).astimezone().isoformat()
    said = {"command": {"data": {"groups": [
        {"name": "Gemini Models", "buckets": [
            {"window": "weekly", "remaining_fraction": 0, "reset_time": soon}, {"window": "5h", "remaining_fraction": 1}]},
        {"name": "Claude and GPT models", "buckets": [{"window": "weekly", "remaining_fraction": 0.9, "reset_time": soon}]}]}}}
    agy = tmp_path / "agy"
    agy.write_text(f"#!{sys.executable}\nprint({json.dumps(json.dumps(said))})")
    agy.chmod(agy.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(models, "binary", lambda name: str(agy))
    accounts.look("antigravity")
    assert "the week of Gemini is used up" in accounts.resting("antigravity", "gemini-4-neon")
    assert not accounts.resting("antigravity", "claude-opus-5-5")
    assert accounts.says("antigravity").startswith("Antigravity is used up until")
    said["command"]["data"]["groups"][0]["buckets"][0]["remaining_fraction"] = 0.98
    agy.write_text(f"#!{sys.executable}\nprint({json.dumps(json.dumps(said))})")
    accounts._look_antigravity()
    assert accounts.says("antigravity").startswith("Antigravity has 98% of the week of Gemini left until")
    agy.unlink()
    accounts.look("antigravity")  # it has just told him


def test_a_key_is_used_only_within_its_free_credit(monkeypatch):
    monkeypatch.setattr(models, "missing", MISSING)
    monkeypatch.setenv("GEMINI_API_KEY", "made-up")
    assert "no free credit is set" in models.missing("gemini")
    accounts.allow("gemini", 10, day=5)
    helium = Route("gemini", "gemini-helium", "low")
    assert models.missing("gemini") == "" and models.health.resting(helium) == ""
    accounts.spend("gemini", "gemini-helium", 2_000_000, 100_000)
    assert accounts.left("gemini") == pytest.approx(10 - 3.75)
    accounts.spend("gemini", "one-nobody-knows", 1_000_000, 0)
    assert accounts.left("gemini") == pytest.approx(10 - 3.75 - 8)  # it counts as the dearest
    assert "the free credit is used up until" in models.health.resting(helium)
    start, end = accounts.cycle("gemini", datetime(2027, 1, 3).timestamp())
    assert (datetime.fromtimestamp(start), datetime.fromtimestamp(end)) == (datetime(2026, 12, 5), datetime(2027, 1, 5))
    monkeypatch.setattr(accounts.time, "time", lambda t=accounts.cycle("gemini")[1] + HOUR: t)
    assert accounts.left("gemini") == 10 and models.health.resting(helium) == ""  # a new month
    accounts.allow("gemini", 0)
    assert models.missing("gemini")
    with pytest.raises(ValueError):
        accounts.allow("claude", 100)  # a plan is no key


def test_a_month_without_a_31st():
    accounts.allow("anthropic", 100, day=31)
    start, end = accounts.cycle("anthropic", datetime(2027, 2, 28, 12).timestamp())
    assert (datetime.fromtimestamp(start), datetime.fromtimestamp(end)) == (datetime(2027, 2, 28), datetime(2027, 3, 31))


def test_the_answers_through_a_key_are_counted(monkeypatch):
    got = SimpleNamespace(text="A cat.", usage_metadata=SimpleNamespace(
        prompt_token_count=1000, candidates_token_count=100, thoughts_token_count=None))
    monkeypatch.setattr(models, "_google", lambda key: SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: got)))
    monkeypatch.setenv("TEDDYPI_MODEL_LOOK", "gemini:gemini-helium:low")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    accounts.allow("gemini", 10)
    assert models.ask("What is there?", job="look") == "A cat."
    assert accounts.left("gemini") == pytest.approx(10 - 0.00225)


def test_what_it_looks_up_in_the_web_is_free_until_it_was_very_often(monkeypatch):
    looked = [SimpleNamespace(grounding_metadata=SimpleNamespace(web_search_queries=["who won", "who won last night"]))]
    got = SimpleNamespace(text="The Knicks.", candidates=looked, usage_metadata=SimpleNamespace(
        prompt_token_count=1000, candidates_token_count=100, thoughts_token_count=None))
    monkeypatch.setattr(models, "_google", lambda key: SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: got)))
    monkeypatch.setenv("TEDDYPI_MODEL_SEARCH", "gemini:gemini-helium:low")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    accounts.allow("gemini", 10)
    assert models.search("Who won last night?") == "The Knicks."
    assert accounts.left("gemini") == pytest.approx(10 - 0.00225)
    assert accounts.searched("gemini", accounts.SEARCHES_FREE - 3) == 0  # and those two were 4,999
    looked[0].grounding_metadata = None  # it does not say how often: once, then
    assert models.search("Who won last night?") and accounts.left("gemini") == pytest.approx(10 - 2 * 0.00225)
    assert accounts.searched("gemini", 2) == pytest.approx(2 * accounts.SEARCH_USD)
    monkeypatch.setattr(accounts.time, "time", lambda t=accounts.cycle("gemini")[1] + HOUR: t)
    assert accounts.searched("gemini", 2) == 0  # a new month


def test_he_can_say_how_much_is_left():
    assert "Nobody has told me" in accounts.says()
    claude_says(0.24, 60)
    codex_says(100, 100)
    accounts.allow("gemini", 40, day=5)
    said = accounts.says()
    assert said.startswith("Claude has 76% of the week left until ") and "ChatGPT is used up until " in said
    assert "Google's API has $40.00 of $40 free credit left until " in said and "ElevenLabs" not in said
    assert accounts.says("codex").startswith("ChatGPT is used up")
    rows = {row["account"]: row for row in accounts.table()}
    assert rows["codex"]["until"] > time.time() and rows["claude"]["resting"] == "" and rows["anthropic"]["left"] == ""


def test_he_asks_for_a_sign_in_once_a_day(monkeypatch):
    told = []
    monkeypatch.setattr(accounts.bus, "publish", lambda topic, data, **_: told.append((topic, data["kind"], data["text"])))
    said = "Failed to authenticate. API Error: 401 OAuth token has expired."
    assert accounts.refused("claude", said) and accounts.resting("claude") and not accounts.resting("codex")
    assert accounts.refused("claude", said) and len(told) == 1
    assert told[0][:2] == ("warn", "sign-in claude") and "open a link" in told[0][2]
    assert "Claude needs a new sign-in." in accounts.says("claude") and accounts.table()[0]["sign_in"]
    assert accounts.refused("codex", said) and accounts.resting("codex") and len(told) == 1  # that one he tries to renew himself

    now = time.time()
    monkeypatch.setattr(accounts.time, "time", lambda: now + 601)
    assert not accounts.resting("claude") and accounts.table()[0]["sign_in"]  # worth another try, and nothing has answered yet
    monkeypatch.setattr(accounts.time, "time", lambda: now + 90000)
    accounts.refused("claude", said)
    assert len(told) == 2
    accounts.answered("claude")
    assert not accounts.resting("claude") and not accounts.table()[0]["sign_in"]


def test_he_asks_before_a_sign_in_ends(monkeypatch):
    told = []
    monkeypatch.setattr(accounts.bus, "publish", lambda topic, data, **_: told.append(data["text"]))

    def ends(days):
        at = datetime.fromtimestamp(time.time() + days * 86400, UTC).isoformat()
        accounts.heard(json.dumps({"type": "result", "result": "Yes.", "credential_expires_at": at}))
    ends(200)
    assert not told
    ends(2)
    ends(2)
    assert len(told) == 1 and "will not accept my sign-in any more after" in told[0]
    assert not accounts.resting("claude")  # it still works
