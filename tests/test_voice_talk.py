"""Voices with a head of their own: ElevenLabs against a pretend one, Google's against a pretend client, and the whole
service from the microphone to the (simulated) body."""
import asyncio
import base64
import inspect
import json
import re
import subprocess
import sys
import threading
import time
import wave
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from conftest import until
from fake_eleven import FakeEleven, pcm
from google.genai import types
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedError

from teddypi import abilities
from teddypi.abilities import sounds, teaching
from teddypi.abilities.__main__ import Host
from teddypi.brain import cli, store
from teddypi.companion.hearing import Hearing
from teddypi.companion.sight import Percept
from teddypi.core import bus, settings
from teddypi.core.client import LIKE, WAYS, BodyClient, BodyError
from teddypi.core.feed import EyeWriter
from teddypi.core.files import keep
from teddypi.core.paths import run_dir, user_dir
from teddypi.home import desk
from teddypi.lab.calibration import Calibration
from teddypi.lab.dream import GIVEN
from teddypi.lab.moves import standing
from teddypi.mind import accounts, models, pictures, when
from teddypi.mind.memory import memory
from teddypi.mind.models import Route
from teddypi.motion import gait, usual
from teddypi.motion.around import measured
from teddypi.motion.beat import Beat, Ears
from teddypi.motion.grip import TOLD
from teddypi.motion.neck import RANGE, Look
from teddypi.motion.tunes import tune_to
from teddypi.voice import eleven, games, lesson, songs, talk
from teddypi.voice.audio import MIC_CHUNK, NEVER, OUT_RATE, SPEAKER_S, Audio, Speaker
from teddypi.voice.changes import (
    as_who, changes, enough_so_far, further, how_many, on_his_way, round_to, strides, which_ones)
from teddypi.voice.eleven import ONCE_MORE, Account, ElevenTalk
from teddypi.voice.gemini_live import GeminiTalk
from teddypi.voice.live import LiveBrain, aloud
from teddypi.voice.echo import SILENCE
from teddypi.voice.talk import (
    ABOUT_TO, ACROSS_IT, AFTER_THAT, AIM, ALL, ALONG_A_WALK_S, AND_THEN, ANEW, ASK_AGAIN, AS_BEFORE, AS_DEFAULT,
    AS_IT_PLAYS, AS_THEY_SAY, AT_HIS_BEST, AT_IT, AT_THAT, BEFORE_IT, BEGUN, BROKEN, BUILDING_IT, BUILDS, CANNOT,
    CHANGES_OVER, COUNTS,
    COUNTS_NOT, DANCE_ENDS, DANCING, DID, DO_CROSS, ENOUGH, FEET_TOGETHER, FINISH, FOUND_LATER, GO_ON, HANDS, HANDS_DEG,
    HANDS_FULL, HAS_BOTH, HAS_THAT, HEARD, HIS_WAY, HOLDS_IT, IF_SILENT, IF_SO, IN_HIS_WORDS, IS_QUIET, IS_SET,
    JUST_COUNT, KEEP_IT, LEARNING, LISTENING, LONGEST, LOOK_FIRST, MADE_SO, MOST_STRIDE, NOT_HIS_HEAD, NOT_IN_A_DREAM,
    NOT_IN_HANDS, NOT_TWICE, NOW_SET, NO_NEED, NUMBERS, OF_SUCH, ONE_WAY, OR_ACROSS, PLAYS_ON, PROMISE, PROMISED,
    PUTS_RIGHT, READY, REST, REST_OF_IT, RISKY, SAID, SAID_IT, SAYING, SAY_IT, SAY_NOW, SEEN_LATER, SEEN_NOW, SEES,
    SENTENCE_S, SET_OR_BUILD, SHOWS_IT, STAYS, STILL_LEARNING, STOPPED, TAKEN_BACK, TAKE_FIRST, TELL, TELL_AND_SEE,
    THERE, TOOLS, TOO_HIGH, TOO_THICK, UNDONE, UNSEEN, WAITING, WHICH, WISH, YOU_COUNT, Stroll, Talk, beat, in_goes, in_rows,
    learning, moves_text, sentences, spelled, stems, turned, turned_on, values,
)

ROUTE = Route("eleven", "deepseek-v41-flash-1214", "none")
PCM = base64.b64encode(pcm(0.2)).decode()
SOUND_CARD = """import sys, time
t = time.monotonic()
while sys.stdin.buffer.read(1920):
    t = max(t + 0.02, time.monotonic() - 0.1)
    time.sleep(max(0, t - time.monotonic()))"""


def chunk(level: int, noise=np.random.default_rng(0)) -> bytes:
    return (noise.choice([-1, 1], MIC_CHUNK) * level).astype(np.int16).tobytes()


async def soon(cond, timeout: float = 3.0):
    for _ in range(int(timeout / 0.005)):
        if got := cond():
            return got
        await asyncio.sleep(0.005)
    raise AssertionError("it did not happen in time")


def promise(say: str, every: str = "", wake: bool = False, late: float = 0, does: str = "") -> dict:
    return {"id": say, "text": "", "say": say, "every": every, "wake": wake, "does": does, "due": time.time() - late,
            "t": time.time() - 3600}


# ---- what he is told --------------------------------------------------------------------------------------------------

def test_he_knows_his_moves_by_name_and_not_how_they_were_made(teddy):
    body = BodyClient()
    text = moves_text(body, {})
    assert "get_up (from lying to standing)" in text and "get_up_" not in text  # the body picks the side
    assert "walk_forward (Walk forward, about 6 cm per count. Steers against leaning and pushes)" in text
    assert "squat (" in text and "knee_bends" not in text  # that one is for measuring his servos
    assert "play_lullaby (Brahms' lullaby, on your music box)" in text
    assert "kick_left (stand on the right foot, swing" in text and "kick_right (the other side)" in text
    assert "MuJoCo" not in text and "tools/" not in text
    can, learns = text.split("Not yet: your body is still learning these")
    assert "wave (" in can and "step_left (" in can and "never to show something" in learns and "kick" not in can  # he may fall
    assert LEARNING <= {m["name"] for m in body.moves()}
    assert body.call_tool("act", {"move": "get_up"})["ok"]
    body.close()


def test_what_he_is_told_about_his_moves_stays_short():
    rows = [{"name": n, "ok": True, "description": f"Do {n}"} for n in (
        "bow", "factory_twist", "lean_back_20deg", "crouch_4cm", "crouch_2cm", "crouch_3cm", "lean_back_35deg", "reach_8cm",
        "bob_2x", "bob_3x", "on_left_leg_5s", "on_left_leg_9s")]
    assert [(m["name"], m["description"]) for m in in_rows(rows)] == [
        ("bow", "Do bow"), ("lean_back_20deg/35deg", "Do lean_back_20deg"), ("crouch_2cm/3cm/4cm", "Do crouch_2cm"),
        ("reach_8cm", "Do reach_8cm"), ("bob_2x/3x", "Do bob_2x"), ("on_left_leg_5s/9s", "Do on_left_leg_5s")]
    own = [m | {"source": "lab" if m["name"] == "bow" else "self-made"} for m in rows]
    text = moves_text(SimpleNamespace(moves=lambda: own, tools=dict), {})  # he knows which ones he has dreamed up
    assert "smallest number first: lean_back_20deg/35deg (Do lean_back_20deg), crouch_2cm/3cm/4cm" in text
    assert text.index("bow (Do bow)") < text.index("Dreamed up")


def test_what_his_body_has_done_he_offers():
    def row(name: str, done: int = 0, fell: int = 0, source: str = "basic moves") -> dict:
        went = {"went": {"done": done, "fell": fell}} if done or fell else {}
        return {"name": name, "ok": True, "source": source, **went}
    dream = "self-made"
    rows = [row("bow"), row("wave", 3, 1), row("squat", 8, 2), row("turn_left", 3), row("turn_right", 2),
            row("kick_left", 9, 1), row("kick_right", 8, 1), row("crouch_2cm", 1, 0, dream), row("crouch_3cm", 2, 0, dream),
            row("crouch_4cm", 0, 0, dream), row("salute", 1, 1, dream),
            row("bow_2", source=dream) | {"like": {"move": "bow", "tempo": 0.8}},  # made out of a move that he knows
            row("royal_wave", 1, 0, dream) | {"tags": ["shown"]}]  # and somebody has shown him this one
    goes = {"face_human", "walk_to_human", "go_back"}
    assert learning(rows) == {"squat", "turn_right", *goes, "kick_right", "crouch_4cm", "salute"}
    walks = [row("turn_left", 3), row("walk_forward", 4), row("walk_backward", 1)]
    assert learning(walks) == {"walk_backward", "go_back"}  # and so he comes when he is called, and may say that he can
    turns = [row("turn_left", 3), row("turn_right", 12, 1), row("quick_right", 1)]
    assert learning(turns) == {"quick_right"}  # and so he turns to whoever is there, too, as well as ever
    rows.append(row("quick_right"))
    can, own, not_yet, dreams, _ = moves_text(SimpleNamespace(moves=lambda: rows, tools=dict), {}).splitlines()[2:]
    assert "bow, wave, turn_left" in can and "kick_left, bow_2, royal_wave" in can
    assert "crouch" not in can and "squat" not in can
    assert own.endswith("done them: crouch_2cm/3cm.") and dreams.endswith("first: crouch_4cm, salute.")
    assert not_yet.endswith("face_human (turn to whoever is there), walk_to_human (walk up to whoever is there and stop in "
                            "front of them), go_back (walk back to your place, where your cables are laid out), squat, "
                            "turn_right (turn right on the spot by `count` degrees), kick_right, quick_right (turn right "
                            "quickly on the spot by `count` degrees).")


# ---- the agent in the owner's workspace -------------------------------------------------------------------------------

def test_the_agent_is_made_once_kept_up_to_date_and_found_again():
    async def run():
        async with FakeEleven() as e:
            a = Account(ROUTE, e.http)
            agent = await a.agent()
            made = e.agents[agent]
            config = made["conversation_config"]
            assert made["name"] == eleven.NAME and config["tts"]["voice_id"] == "bear"  # the designed one, not the clone
            assert config["agent"]["prompt"]["llm"] == ROUTE.model and "Teddy" in config["agent"]["prompt"]["prompt"]
            assert config["agent"]["prompt"]["backup_llm_config"]["order"] not in ([], [ROUTE.model])
            assert [e.tools[t]["tool_config"]["name"] for t in config["agent"]["prompt"]["tool_ids"]] == list(TOOLS)
            assert made["platform_settings"]["auth"]["enable_auth"]
            e.requests.clear()
            assert await a.agent() == agent and await Account(ROUTE, e.http).agent() == agent
            assert not e.requests  # nothing changed: nothing asked

            def head() -> list[str]:
                prompt = e.agents[agent]["conversation_config"]["agent"]["prompt"]
                return [prompt[k] for k in ("llm", "reasoning_effort", "service_tier")]

            other = Route("eleven", "gpt-6-sol", "none", "fast")
            assert await Account(other, e.http).agent() == agent and head() == ["gpt-6-sol", "none", "fast"]
            assert await a.agent() == agent and head() == [ROUTE.model, "none", "standard"]  # and back again
            assert len(e.agents) == 1 and len(e.tools) == len(TOOLS)

            a.file.unlink()  # a robot that has forgotten it, made while he was called Tony, and the owner has other agents
            e.agents[agent]["name"] = eleven.WAS
            e.agents["strategist"] = {"name": "Strategist"}
            assert await a.agent() == agent and len(e.agents) == 2 and len(e.tools) == len(TOOLS)
            assert e.agents[agent]["name"] == eleven.NAME

            e.agents.clear(), e.tools.clear()  # somebody tidied up the workspace
            assert (await a.address()).startswith("ws://") and len(e.agents) == 1 and len(e.tools) == len(TOOLS)
    asyncio.run(run())


def test_a_change_that_is_refused_does_not_take_his_voice_away():
    async def run():
        async with FakeEleven() as e:
            agent = await Account(ROUTE, e.http).agent()
            other, e.refuses = Route("eleven", "gpt-6-sol", "none", "fast"), "PATCH"
            a = Account(other, e.http)
            assert (await a.address()).startswith("ws://") and await a.agent() == agent
            assert sum(r.startswith("PATCH") for r in e.requests) == 1  # tried once, not for every conversation
            e.refuses = "nothing"
            assert await Account(other, e.http).agent() == agent  # after a restart
            assert e.agents[agent]["conversation_config"]["agent"]["prompt"]["llm"] == "gpt-6-sol"
    asyncio.run(run())


def test_an_address_is_kept_ready_for_the_next_conversation_and_used_once():
    async def run():
        async with FakeEleven() as e:
            a, sign = Account(ROUTE, e.http), "GET /v1/convai/conversation/get-signed-url"
            await a.get_ready()
            await a.get_ready()
            assert e.requests.count(sign) == 1
            one, two = await a.address(), await a.address()
            assert one != two and e.requests.count(sign) == 2
            assert e.read_out == [*eleven.ALWAYS] and all(eleven.recorded(t) for t in eleven.ALWAYS)  # fetched once
    asyncio.run(run())


def test_what_he_has_promised_to_say_he_records_before(monkeypatch):
    def sounds():
        return {t for t in (*eleven.ALWAYS, "The tea.", "The bins.") if eleven.recorded(t)}

    async def run():
        async with FakeEleven() as e:
            a, speaker = Account(ROUTE, e.http), Speaker()
            await a.get_ready(["The tea.", "The bins."])
            (eleven.live_dir() / "cannot.pcm").write_bytes(b"from an older version")
            await a.get_ready(["The tea.", "The bins."])
            assert e.read_out == [*eleven.ALWAYS, "The tea.", "The bins."] and len(sounds()) == len(eleven.ALWAYS) + 2
            eleven.recording("The tea.").write_bytes(b"")  # he was switched off before it was on his card
            await a.get_ready(["The tea."])
            assert sounds() == {*eleven.ALWAYS, "The tea."} and len(list(eleven.live_dir().glob("*.p*"))) == len(sounds())
            e.down = True
            await a.speak("The tea.", speaker)
            assert len(speaker.queue) == 2 * len(eleven.recorded("The tea."))  # at twice the rate
            monkeypatch.setenv("ELEVENLABS_VOICE_ID", "another")
            assert not sounds()
    asyncio.run(run())


# ---- a conversation -------------------------------------------------------------------------------------------------

class Brain:
    """The part of live.py a conversation needs."""

    def __init__(self) -> None:
        self.audio, self.log = Audio(), []
        engine = SimpleNamespace(handled=lambda: False)
        self.hub = SimpleNamespace(wait_unlatched=lambda: self.log.append(("unlatched",)), pause=self.pause, last_stop_t=NEVER,
                                   counts_until=NEVER, talks=lambda: False, engine=engine, lately=lambda: "", noises={},
                                   music=Ears())

    async def pause(self, longest=8.0, unless=None):
        self.log.append(("pause",))

    def on_words(self, text, final):
        self.log.append(("heard" if final else "hearing", text))

    def on_answered(self):
        self.log.append(("answered",))

    def on_said(self, text):
        self.log.append(("said", text))

    async def think(self, task):
        self.log.append(("think", task))
        return {"ok": True, "started": True}

    def answering(self):
        return False


def test_a_conversation_from_words_to_move_to_answer(teddy, monkeypatch):
    memory().note("Likes tea without milk.", "fact", "human", source="owner")

    async def run():
        async with FakeEleven() as e:
            b = Brain()
            t = ElevenTalk(b, ROUTE, Account(ROUTE, e.http))
            await t.start("someone started talking")
            for part in ("You are Teddy", "Likes tea without milk", "wave", "Battery", "someone started talking"):
                assert part in e.prompt, part
            for _ in range(10):
                b.audio.on_chunk(chunk(5000))
            await soon(lambda: e.heard_s == pytest.approx(0.2))

            await e.hears("Teddy, wave.")
            got = await e.calls("act", move="wave")
            assert got["result"]["ok"] and not got["is_error"] and got["result"]["job"] in t.jobs
            assert got["result"]["finished"] is False
            assert await asyncio.to_thread(until, teddy.moves)
            await e.speaks("There. I waved.")
            await soon(lambda: b.audio.speaker.queue)
            assert ("said", "There. I waved.") not in b.log  # it has not been heard yet
            await soon(lambda: ("said", "There. I waved.") in b.log)
            assert b.log[:2] == [("heard", "Teddy, wave."), ("answered",)] and b.log.count(("answered",)) == 1

            got = await e.calls("act", move="fly")  # not a move of his: he is told why
            assert got["is_error"] and got["result"]["why"]
            assert (await e.calls("recall", query="tea"))["result"]["result"].count("milk") == 1
            assert "Battery" in (await e.calls("feel"))["result"]["body"]
            assert (await e.calls("think", task="Look up the weather."))["result"]["started"]
            assert ("think", "Look up the weather.") in b.log
            await t.tell("<senses>Somebody came in.</senses>", answer=False)
            await e.hears("Good.")
            await soon(lambda: ("heard", "Good.") in b.log)
            await t.tell("<message>Hello.</message>")
            await e.speaks("Somebody writes hello.")
            await soon(lambda: ("said", "Somebody writes hello.") in b.log)
            assert b.log.count(("answered",)) == 1  # that was about the message
            await e.send("ping", event_id=7)
            await soon(lambda: e.got[-1] == {"type": "pong", "event_id": 7})
            assert [m["type"] for m in e.got[-3:]] == ["contextual_update", "user_message", "pong"]
            await t.close()
            assert t.over.is_set()
    asyncio.run(run())


def test_when_somebody_talks_over_him_he_stops_and_knows_how_far_he_got():
    async def run():
        async with FakeEleven() as e:
            b = Brain()
            t = ElevenTalk(b, ROUTE, Account(ROUTE, e.http))
            await t.start()
            await e.speaks("I would like to tell you a very long story.", seconds=30, event_id=4)
            await soon(lambda: t.saying)
            await e.send("interruption", event_id=5)
            await soon(lambda: not b.audio.speaker.queue)
            await e.send("audio", audio_base_64="AAAA", event_id=4)  # the rest of it is still on its way
            await e.send("agent_response_correction", original_agent_response="I would like to tell you a very long story.",
                         corrected_agent_response="I would like...")
            await e.speaks("Yes?", event_id=6)
            await soon(lambda: ("said", "Yes?") in b.log)
            assert [x for x in b.log if x[0] == "said"] == [("said", "I would like..."), ("said", "Yes?")]

            await e.speaks("Where was I. There was a kettle.", seconds=30, event_id=7)
            await soon(lambda: t.saying)
            await t.tell("<message>What time is it?</message>")  # not said but written, into his sentence
            await e.send("interruption", event_id=8)
            await e.speaks("Four.", event_id=8)
            await soon(lambda: ("said", "Four.") in b.log)
            n = len(b.log)
            await e.speaks("On a rock in the sea there was a light.", seconds=30, event_id=9)
            await soon(lambda: t.saying and b.audio.speaker.queue)
            b.audio.voice_t = time.monotonic()
            t.interrupted()  # at the first sound: then he has said nothing
            assert not t.saying and not [x for x in b.log[n:] if x[0] == "said"]
            await t.close()
    asyncio.run(run())


def test_exact_words_are_read_out_and_the_conversation_knows_it():
    async def run():
        async with FakeEleven() as e:
            b = Brain()
            t = ElevenTalk(b, ROUTE, Account(ROUTE, e.http))
            await t.start()
            await t.say("The kettle is on.")
            await soon(lambda: ("said", "The kettle is on.") in b.log)
            assert e.read_out == ["The kettle is on."] and "The kettle is on." in e.got[-1]["text"]
            assert e.got[-1]["type"] == "contextual_update"
            await t.close()
    asyncio.run(run())


def test_a_conversation_that_breaks_off_is_over():
    async def run():
        async with FakeEleven() as e:
            t = ElevenTalk(Brain(), ROUTE, Account(ROUTE, e.http))
            await t.start()
            assert not t.over.is_set()
            await e.ws.close()
            await asyncio.wait_for(t.over.wait(), 2)
            await t.close()
    asyncio.run(run())


# ---- Google's -------------------------------------------------------------------------------------------------------

class FakeGemini:
    """The live part of Google's client: `messages` go to the robot, `sent` is what came back."""

    def __init__(self) -> None:
        self.messages: asyncio.Queue = asyncio.Queue()
        self.sent, self.asked = [], None
        self.aio = SimpleNamespace(live=SimpleNamespace(connect=self.connect))

    def connect(self, *, model, config):
        self.asked = model, config
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.sent.append(("closed",))

    async def send_realtime_input(self, **kw):
        self.sent.append(("realtime", kw))

    async def send_client_content(self, **kw):
        self.sent.append(("content", kw))

    async def send_tool_response(self, *, function_responses):
        self.sent.append(("answers", function_responses))

    async def receive(self):
        while True:
            m = await self.messages.get()
            yield m
            if m.server_content and m.server_content.turn_complete:
                return

    def says(self, **content):
        self.messages.put_nowait(types.LiveServerMessage(server_content=types.LiveServerContent(**content)))


def test_googles_voice_hears_acts_and_answers(teddy, monkeypatch):
    async def run():
        g, b = FakeGemini(), Brain()
        t = GeminiTalk(b, Route("gemini", "gemini-live-1"), client=g)
        await t.start()
        model, config = g.asked
        assert model == "gemini-live-1" and "You are Teddy" in config.system_instruction
        assert [f.name for f in config.tools[0].function_declarations] == list(TOOLS)
        for _ in range(2):
            b.audio.on_chunk(chunk(5000))
        await soon(lambda: g.sent)
        assert g.sent[0][1]["audio"].mime_type == "audio/pcm;rate=16000" and len(g.sent[0][1]["audio"].data) == 1280

        g.says(input_transcription=types.Transcription(text="Teddy, "))
        g.says(input_transcription=types.Transcription(text="wave."))
        g.messages.put_nowait(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
            types.FunctionCall(id="1", name="act", args={"move": "wave"})])))
        answer = (await soon(lambda: [x for x in g.sent if x[0] == "answers"]))[0][1][0]
        assert (answer.id, answer.name, answer.response["ok"]) == ("1", "act", True)
        assert b.log[:3] == [("hearing", "Teddy,"), ("hearing", "Teddy, wave."), ("heard", "Teddy, wave.")]

        sound = types.Content(parts=[types.Part(inline_data=types.Blob(data=pcm(0.1), mime_type="audio/pcm;rate=24000"))])
        g.says(model_turn=sound, output_transcription=types.Transcription(text="There. "))
        g.says(output_transcription=types.Transcription(text="I waved."))
        g.says(turn_complete=True)
        await soon(lambda: ("said", "There. I waved.") in b.log)
        monkeypatch.setattr(accounts, "spend", lambda *a: b.log.append(a))  # it goes off the free credit
        g.messages.put_nowait(types.LiveServerMessage(usage_metadata=types.UsageMetadata(prompt_token_count=900,
                                                                                       response_token_count=40)))
        await soon(lambda: ("gemini", "gemini-live-1", 900, 40) in b.log)

        g.says(model_turn=sound, output_transcription=types.Transcription(text="And another"))  # talked over
        g.says(interrupted=True)
        await soon(lambda: ("said", "And another") in b.log)
        assert not b.audio.speaker.queue

        await t.tell("<senses>Dark.</senses>", answer=False)
        assert g.sent[-1][0] == "content" and g.sent[-1][1]["turn_complete"] is False
        await t.say("Hello.")
        assert g.sent[-1][0] == "realtime" and "Hello." in g.sent[-1][1]["text"]
        g.messages.put_nowait(types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left="50s")))
        await asyncio.wait_for(t.over.wait(), 2)  # at the next pause; the voice service starts the next one
        await t.close()
        assert g.sent[-1] == ("closed",)
    asyncio.run(run())


# ---- the whole service ------------------------------------------------------------------------------------------------

@pytest.fixture
def house(teddy, monkeypatch):
    """The voice service on a simulated body, with a pretend ElevenLabs and no sound card, camera, Codex or Google."""
    from teddypi.mind import models
    from teddypi.voice import service

    monkeypatch.setattr("teddypi.voice.eleven.NO_ANSWER_S", 60)  # most of these tests leave some answer out
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test")
    for key in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "TEDDYPI_MODEL_VOICE", "TEDDYPI_LOCAL_MODELS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(models, "binary", lambda name: None)
    monkeypatch.setattr(models, "health", models._Health())
    monkeypatch.setattr(service.Mind, "start", lambda self: None)
    monkeypatch.setattr(service, "switched_on", lambda: False)
    monkeypatch.setattr(service.Audio, "_open_mic", lambda self: asyncio.sleep(0))
    monkeypatch.setattr(service.Audio, "_read_mic", lambda self: asyncio.sleep(0))
    cards: list[subprocess.Popen] = []
    monkeypatch.setattr(Speaker, "open", staticmethod(lambda: cards.append(
        subprocess.Popen([sys.executable, "-c", SOUND_CARD], stdin=subprocess.PIPE)) or cards[-1]))

    def plays(speaker: Speaker, run=Speaker.run) -> None:
        with suppress(SystemExit):
            run(speaker)
    monkeypatch.setattr(Speaker, "run", plays)
    monkeypatch.setattr("teddypi.voice.echo.Filter.KNOWS", 0)  # he has heard himself before
    monkeypatch.setattr("teddypi.voice.echo.Step.__call__", lambda self, seconds: 0.1)  # pretend voices are always as loud
    monkeypatch.setattr("teddypi.voice.talk.minute_s", lambda: 60)  # the clock does not change in the middle of a test
    monkeypatch.setattr(sounds, "GESTURES", {})  # they would be made at ElevenLabs

    class House:
        def __init__(self) -> None:
            self.teddy, self.now = teddy, teddy.d.feed
            self.level = 200  # what the microphone hears
            self.played: list[bytes] = []  # what went to the loudspeaker
            self.wrong: list[AssertionError] = []  # with what he was given for an answer

        async def __aenter__(self):
            self.eleven = await FakeEleven().__aenter__()
            monkeypatch.setattr(eleven, "API", f"http://127.0.0.1:{self.eleven.port}")
            self.hub = hub = service.Hub()
            hub.live._account = Account(ROUTE, self.eleven.http)
            say = hub.audio.speaker.say
            hub.audio.speaker.say = lambda pcm, rate, percent=None: (self.played.append(pcm), say(pcm, rate, percent))
            self.sock = str(teddy.d.run_dir / "voice.sock")
            monkeypatch.setattr(service.Hub, "serve", lambda self_, path=self.sock, serve=service.Hub.serve: serve(self_, path))
            self.tasks = [asyncio.create_task(hub.main()), asyncio.create_task(self.microphone())]
            await soon(lambda: hub.senses and eleven.recorded(NUMBERS[-1]))  # everything is ready before anybody talks
            self.eleven.read_out.clear()
            await asyncio.sleep(0.3)
            return self

        async def __aexit__(self, failed, *_):
            wrong = [*self.wrong]
            for t in self.tasks:
                t.cancel()
            await asyncio.gather(*self.tasks, return_exceptions=True)
            if self.hub.live.talk:
                await self.hub.live.talk.close()
            await self.eleven.__aexit__()
            # and his loudspeaker. 180 of them, playing on beside all the tests to come, made those late
            (speaker := self.hub.audio.speaker).next = sys.exit
            if speaker.is_alive():
                speaker.join(1)
            while cards:
                cards[-1].kill()
                cards.pop().wait()
            if wrong and not failed:  # nobody else waits for that
                raise wrong[0]

        async def microphone(self):
            while True:
                self.hub.audio.on_chunk(chunk(self.level))
                await asyncio.sleep(0.02)

        async def somebody_says(self, text, then=None, seconds=0.5):
            """Loud for a while; then ElevenLabs hears `text` and does `then`."""
            async def answer(e):
                await e.hears(text)
                try:
                    if then:
                        await then(e)
                except AssertionError as why:
                    self.wrong.append(why)
                    raise
            self.eleven.answers.append(answer)
            self.eleven.saying, self.level = text, 6000
            await asyncio.sleep(seconds)
            self.level = 200
    return House


def test_somebody_talks_to_him_asleep_and_he_does_it(house, caplog):
    caplog.set_level("INFO")

    async def run():
        async with house() as h:
            assert h.hub.voice == "off" and not h.eleven.prompt  # no conversation while nobody talks

            async def wave(e):
                assert (await e.calls("act", move="wave"))["result"]["ok"]
                await e.speaks("There.")
            t0 = time.monotonic()
            await h.somebody_says("Teddy, wave.", wave)
            await soon(h.teddy.moves)
            assert time.monotonic() - t0 < 2
            assert h.eleven.heard_s >= 0.4  # also what was said before the conversation was up
            await soon(lambda: [e["text"] for e in memory().events(("heard", "said"))] == ["Teddy, wave.", "There."])
            assert h.hub.status()["voice"] == str(ROUTE) and not h.hub.live.up
            moved = await soon(lambda: [m for m in h.eleven.got if "wave: done" in m.get("text", "")], 8)
            assert moved[0]["type"] == "contextual_update"  # he feels that it is over
            times, = [m for m in caplog.messages if m.endswith("after the last word")]
            assert 0 < float(times.split()[2]) < 2
    asyncio.run(run())


def test_several_moves_come_one_after_the_other_and_a_stop_ends_them_all(house):
    async def run():
        async with house() as h:
            def felt(what: str):
                return any(what in m.get("text", "") for m in h.eleven.got)

            async def three(e):
                assert "no such move: fly" in (await e.calls("act", move="shrug", then=["bow", "fly"]))["result"]["why"]
                got = (await e.calls("act", move="shrug", then=["turn_left 1"]))["result"]
                assert got["doing"] == "shrug" and got["then"] == ["turn_left 1"] and not got["finished"]
                assert "no such move: fly" in (await e.calls("act", move="fly", after=True))["result"]["why"]
                got = (await e.calls("act", move="bow", after=True))["result"]  # "... and then bow"
                assert got["doing"] == "shrug" and got["then"] == ["turn_left 1", "bow"]
            await h.somebody_says("Teddy, shrug, then turn left and bow.", three)
            await soon(lambda: felt("shrug: done"), 8)
            job = await soon(lambda: (s := h.hub.body_now()).busy and s.move == "turn_left" and s)
            assert job
            await h.somebody_says("Stop.", seconds=0.6)
            await soon(lambda: felt("You were told to stop") and not h.hub.live.talk.row[1])
            await asyncio.sleep(0.5)
            assert not h.hub.body_now().busy and not felt("bow") and not felt("turn left:")  # one of many turns

            async def bow(e):  # after nothing: behind his words, if any come
                assert (await e.calls("act", move="bow", after=True))["result"]["doing"] == SAYING
            await h.somebody_says("Teddy, bow.", bow)
            await soon(lambda: h.hub.body_now().move == "bow")
    asyncio.run(run())


def test_somebody_talks_to_him_while_he_moves_and_he_finishes_the_move(house, monkeypatch):
    async def run():
        async with house() as h:
            def felt(what: str):
                return any(what in m.get("text", "") for m in h.eleven.got)

            await h.somebody_says("Teddy, do a squat.", lambda e: e.calls("act", move="squat"))
            await soon(lambda: h.hub.body_now().move == "squat" and h.hub.reads_along())
            await h.somebody_says("And then bow.", lambda e: e.calls("act", move="bow", after=True), seconds=0.9)
            await soon(lambda: felt("squat: done") and h.hub.body_now().move == "bow", 8)
            await h.somebody_says("Hold on.", seconds=0.6)
            await soon(lambda: felt("bow: cancelled") and h.hub.body_now().latched)

            stands, tilt = h.hub.body_now(), [70]
            monkeypatch.setattr(h.hub, "body_now", lambda: replace(stands, tilt=tilt[0]))
            assert not h.hub.body()["gets_up"]
            h.hub.on_event(bus.Event("fell"))
            assert h.hub.body()["gets_up"]
            tilt[0] = 5
            await asyncio.sleep(0.2)
            tilt[0] = 40  # he bows, and has been up since
            assert not h.hub.body()["gets_up"]
    asyncio.run(run())


def test_he_moves_by_himself_and_only_words_open_a_conversation(house):
    """Not the noise of his motors."""
    async def run():
        async with house() as h:
            await asyncio.to_thread(h.teddy.c.act, "squat", wait=False)
            await soon(lambda: not h.hub.body_now().limp)  # as long as they are off they cannot be heard
            h.level = 6000
            await soon(lambda: h.hub.body_now().busy and h.hub.reads_along())
            await asyncio.sleep(1.5)
            assert h.hub.body_now().busy and h.hub.engine.hearing.speaking and not h.hub.talks()
            assert h.hub.voice == "off" and not h.eleven.prompt
            await h.somebody_says("Teddy, what are you doing?", lambda e: e.speaks("A squat."), seconds=1.0)
            await soon(lambda: said() == ["A squat."])
    asyncio.run(run())


def test_a_film_begins_when_the_desk_camera_is_open(house, monkeypatch):
    async def run():
        async with house() as h:
            asked, opened = [], threading.Event()
            monkeypatch.setattr(desk, "post", lambda what, **_: asked.append(what))
            monkeypatch.setattr(desk, "get", lambda what, **_: opened.wait(5))

            async def film(e):
                got = (await e.calls("act", move="bow", film=True))["result"]
                assert got["doing"] == "opening the desk camera" and got["then"] == ["bow"] and not got["finished"]
            await h.somebody_says("Teddy, make a video of you bowing.", film)
            await soon(lambda: asked == ["watch"])
            await asyncio.sleep(0.3)
            assert not h.hub.body_now().busy
            opened.set()
            await soon(lambda: h.hub.body_now().move == "bow")

            opened.clear()  # and when he is told to stop before that, he does not begin
            await h.somebody_says("Teddy, another one.", film)
            await soon(lambda: len(asked) == 2)
            await h.somebody_says("Stop.", seconds=0.6, then=lambda e: e.calls("stop"))
            opened.set()
            await asyncio.sleep(0.5)
            assert not h.hub.body_now().busy

            def dark(*_, **__):
                raise desk.HomeError("no_picture", "nobody knows why")
            monkeypatch.setattr(desk, "get", dark)
            await h.somebody_says("Teddy, a video of you bowing.", film)
            await soon(lambda: any("The desk camera does not open" in m.get("text", "") for m in h.eleven.got))
            assert not h.hub.body_now().busy
    asyncio.run(run())


def test_he_takes_a_picture_and_can_forget_it(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda *_, **__: "Somebody with a red hat at a desk.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            async def told(text):
                """He notices it a moment after the call was answered."""
                got = await soon(lambda: [m for m in h.eleven.got if text in m.get("text", "")])
                assert got[0]["type"] == "user_message"
                assert got[0]["text"].endswith(f"Somebody with a red hat at a desk.{TELL}</senses>")
                h.eleven.got.remove(got[0])

            async def shoot(e):
                assert (await e.calls("see", question="Who is there?"))["result"] == {
                    "ok": True, "doing": "looking", "finished": False, "now": IF_SILENT[SEEN_LATER]}
                await told("You have looked. ")
                assert not pictures.folder().exists()
                got = (await e.calls("see", question="Who is there?", keep=True))["result"]
                assert "just taken" in got["doing"] and "Pictures" in got["the_picture_will_be"]
                await told("The picture is on your page")
                about, = pictures.folder().glob("*.json")
                assert json.loads(about.read_text()).items() >= {
                    "eye": "head", "seen": "Somebody with a red hat at a desk."}.items()
                assert about.with_suffix(".jpg").read_bytes()[:2] == b"\xff\xd8"
                assert "red hat" in (await e.calls("recall", query="the picture you took"))["result"]["result"]
                await e.calls("see", question="And now?", keep=True)
                await told("The picture is on your page")
                asks = (await e.calls("forget", what="picture"))["result"]["result"]  # which one?
                ids = re.findall(r"e\d+", asks)
                assert "Nothing deleted" in asks and len(ids) == 2 and len(list(pictures.folder().iterdir())) == 4
                await asyncio.sleep(0.25)  # he reads that
                got = (await e.calls("forget", what=f"[{ids[0]}]"))["result"]["result"]
                assert "1 of them with a picture" in got and not about.exists()
                assert [f.suffix for f in sorted(pictures.folder().iterdir())] == [".jpg", ".json"]  # the other one
                assert "Nothing deleted" in (await e.calls("forget", what="red hat"))["result"]["result"]
                await asyncio.sleep(0.25)
                assert "with a picture" in (await e.calls("forget", what="red hat", sure=True))["result"]["result"]
                assert not list(pictures.folder().iterdir())
            await ask(h, "Teddy, take a picture of me.", shoot)
            sees.cancel()
    asyncio.run(run())


async def camera():
    eye = EyeWriter("head", 640, 480)
    while True:
        eye.write(np.full((480, 640, 3), 99, np.uint8))
        await asyncio.sleep(0.03)


def test_who_has_won_at_rock_paper_scissors_he_is_told(house, monkeypatch):
    """ "Rock." And when he had seen a flat hand: "Scissors. I win. Scissors cut paper." With a sign that was drawn for him he
    said that one in 5 of 13 rounds, and none in 6 (2027-01-01)."""
    hands, looked, slow = iter(["paper", "rock", "scissors", "none", "none", "paper", "none", "none", "none"]), [], []

    def eyes(prompt, images, schema=None, **_):
        looked.append(prompt)
        time.sleep(slow.pop() if slow else 0)
        return {"sign": next(hands)} if prompt == games.LOOK else "A cup, and a red door."
    monkeypatch.setattr("teddypi.voice.talk.models.ask", eyes)
    drawn = iter(["scissors", "paper", "rock", "rock", "paper"])
    monkeypatch.setattr(games, "drawn", lambda: next(drawn))

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(what="They have|no hand is held out"):
                return [m["text"] for m in h.eleven.got if re.search(what, m.get("text", ""))]

            async def plays(words, makes, call=True):
                """What he makes of it himself nobody hears: his program has said his sign by then."""
                async def throws(e):
                    await e.speaks(makes, 0.3)
                    if call:
                        got = (await e.calls("see", eye="head", question="What hand is that?"))["result"]
                        assert got["doing"] == "looking" and not got["finished"]
                n = len(told())
                await soon(lambda: not h.hub.audio.talking)
                await asyncio.sleep(1)  # else they talk over him, and he gets their words twice
                await ask(h, words, throws)
                return n

            async def ready(e):  # he looked already: "Your hand is not up yet. Show me, then I will say mine."
                await e.speaks("Ready.", 0.3)
                got = (await e.calls("see", eye="head", question="What hand shape is that?"))["result"]
                assert got["what_came_of_it"] == games.NOT_YET and not looked
            await ask(h, "Teddy, let's play rock, paper, scissors.", ready)
            await soon(lambda: "Ready." in said())
            assert not told("said aloud")
            n = await plays("Rock, paper, scissors!", "You first.")
            news = (await soon(lambda: told()[n:], 8))[0]
            assert "They have paper, and you have scissors. Scissors cut paper: you have won. Tell them." in news
            await soon(lambda: "Scissors." in said())
            assert told("said aloud: Scissors.") and not h.eleven.read_out  # he has it recorded
            await h.eleven.speaks("Scissors cut paper. I win.", 0.5)
            again = (await h.eleven.calls("see", eye="head"))["result"]  # he looked at the same hand once more
            assert again["finished"] and "you have won" in again["what_came_of_it"] and len(looked) == 1
            await soon(lambda: "Scissors cut paper. I win." in said())
            n = await plays("Again. Rock, paper, scissors!", "Looking.", call=False)
            assert "Paper covers rock: you have won" in (await soon(lambda: told()[n:], 8))[0] and len(looked) == 2
            slow.append(3)
            n = await plays("Once more: rock, paper, scissors!", "Paper beats all.")
            await ask(h, "So who has won?", lambda e: e.speaks("I am still looking.", 0.3))  # his own counts all the same
            assert "They have scissors, and you have rock. Rock breaks scissors: you have won" in (
                await soon(lambda: told()[n:], 8))[0]
            n = await plays("And now? Rock, paper, scissors!", "Let us see.")
            assert games.NO_HAND in (await soon(lambda: told()[n:], 8))[0]
            await h.eleven.speaks("Hold it up.", 0.5)
            news = (await soon(lambda: told()[n + 1:], 15))[0]  # he looks again by himself until he sees it
            assert "They have paper, and you have rock." in news and len(looked) == 6
            await ask(h, "And what is behind me?", lambda e: e.calls("see", eye="head", question="What is behind them?"))
            await soon(lambda: told("A cup, and a red door."), 8)
            assert len(told()) == n + 2 and looked[-1] != games.LOOK
            n = await plays("Rock, paper, scissors, rock!", "Nice.")  # where he cannot see it, their word counts
            assert "They have rock, and you have paper." in (news := (await soon(lambda: told()[n:], 8))[0])
            assert "So far it is four to one for you." in news  # he had got it wrong, 2 of 2 times
            assert not {"You first.", "Looking.", "Paper beats all.", "Let us see.", "Nice."} & set(said())
            his = [sign for m in told("said aloud") for sign in games.ALOUD if sign in m]
            assert his == ["Scissors.", "Paper.", "Rock.", "Rock.", "Paper."]
            sees.cancel()
    asyncio.run(run())


def test_what_he_spies_is_there(house, monkeypatch):
    """ "I spy, with my little eye, something beginning with S." And in the end it was "the stool", where there was none. Or he
    began with it before he had looked: "...something beginning with... window." (2027-01-01)."""
    looked = []

    def eyes(prompt, images, schema=None, **_):
        looked.append(prompt)
        return {"thing": "door" if "lamp" in prompt else "lamp" if "bookshelf" in prompt else "bookshelf",
                "colour": "brown", "where": "to your left"} if schema else "A yellow duck."
    monkeypatch.setattr("teddypi.voice.talk.models.ask", eyes)

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(what):
                return [m["text"] for m in h.eleven.got if what in m.get("text", "")]

            async def looks(e, says="Looking again.", question="What is there?"):
                await e.speaks(says, 0.5)
                got = (await e.calls("see", eye="around", question=question))["result"]
                assert got["doing"] == "looking" and "now" in got
            riddle = "I spy, with my little eye, something beginning with {}."
            await ask(h, "Teddy, let's play I spy. You start.", lambda e: looks(e, riddle.format("... window")))
            news = (await soon(lambda: told("What you spy is the bookshelf"), 8))[0]
            assert "something beginning with B." in news and len(looked) == 1
            await soon(lambda: games.LET_ME_LOOK in said())
            await h.eleven.speaks(riddle.format("B"), 0.5)
            await soon(lambda: riddle.format("B") in said())
            assert not any("window" in s for s in said()) and not h.eleven.read_out  # "Let me look." he has recorded
            await ask(h, "You start.", lambda e: e.speaks(f"I did. {riddle.format('B')}", 0.5))  # that is still the same one
            await ask(h, "Is it the shoes?", lambda e: e.speaks("No.", 0.3))
            await ask(h, "I give up.", lambda e: e.speaks("The bookshelf.", 0.3))
            await soon(lambda: "The bookshelf." in said())
            assert f"I did. {riddle.format('B')}" in said() and len(looked) == 1
            await ask(h, "Another one, please.", looks)  # he had looked in general, and chosen for himself
            assert "something beginning with L." in (await soon(lambda: told("What you spy is the lamp"), 8))[0]
            # "My turn": what they spy he looks for himself
            await ask(h, "I spy with my little eye something yellow.", lambda e: e.calls(
                "see", eye="head", question="What is yellow, for I spy?"))
            await soon(lambda: told("A yellow duck."), 8)
            # he names a letter and has not looked at all: his program does it
            await ask(h, "Let's play I spy again.", lambda e: e.speaks(f"Fine. {riddle.format('C')}", 0.6))
            assert "beginning with D." in (await soon(lambda: told("What you spy is the door"), 8))[0] and len(looked) == 4
            await soon(lambda: "Fine." in said())
            assert not any("with C." in s for s in said())
            sees.cancel()
    asyncio.run(run())


def test_through_his_camera_on_the_desk_he_sees_which_way_it_has_to_turn(house, monkeypatch):
    asked = []
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda prompt, *_, **__: asked.append(prompt) or
                        "Your feet are cut off at the bottom: it has to look a little lower.")

    async def run():
        async with house() as h:
            eyes = [EyeWriter(eye, 64, 48) for eye in ("head", "desk")]

            async def looks(question, eye, meanwhile, more, wants=None):
                async def look(e):
                    for eye_ in eyes:
                        eye_.write(np.full((48, 64, 3), 99, np.uint8))
                    got = await e.calls("see", question=question, eye=wants or eye)
                    assert got["result"] == {  # not "opening the camera"
                        "ok": True, "doing": "looking", "finished": False, "now": IF_SILENT[SEEN_LATER]}
                    if meanwhile:
                        await e.speaks(meanwhile)
                h.eleven.got.clear()
                await ask(h, question, look)
                news = await soon(lambda: [m["text"] for m in h.eleven.got if "You have looked" in m.get("text", "")])
                assert news[0].endswith(f"look a little lower.{more}</senses>")
                assert question in asked[-1] and (AIM in asked[-1]) == (eye == "desk")
            await looks("Can your other camera see all of you?", "desk", "", TELL)
            await looks("Is it better now, and how old are you?", "desk", "Let me see.", TELL)
            for tried in {"look": {"to": "up"}, "act": {"move": "look_up"}}.items():  # with his own head
                got = (await h.eleven.calls(tried[0], **tried[1]))["result"]
                assert not got["ok"] and got["why"] == NOT_HIS_HEAD
            await looks("Tell me what I am wearing.", "head", "", TELL, wants="desk")  # that one shows him and not them
            await looks("What is there, and tell me a joke.", "head", "A robot goes to the doctor. " * 3, NOT_TWICE)
            await looks("What is there, and tell me a story.", "head", "On a rock in the sea there was a light, and...", FINISH)
    asyncio.run(run())


def test_he_takes_a_video_of_whoever_asks_and_goes_on_talking(house, monkeypatch):
    av = pytest.importorskip("av")
    looked = []

    def look(prompt, images, **_):
        looked.append(len(images))
        if len(looked) > 1:
            raise models.NoModel("no model for look")
        return "Somebody dances."
    monkeypatch.setattr("teddypi.voice.talk.models.ask", look)
    monkeypatch.setattr("teddypi.voice.talk.VIDEO_S", (1, 2))

    async def run():
        async with house() as h:
            sees, films = asyncio.create_task(camera()), asyncio.Event()

            async def shoot(e):
                assert not (await e.calls("see", question="Am I there?", eye="desk", film=1))["result"]["ok"]
                got = (await e.calls("see", question="What is my human doing?", film=1))["result"]
                assert got["ok"] and "1 seconds" in got["doing"] and not got["finished"]
                await soon(lambda: h.hub.audio.open_listeners[2:])
                again = (await e.calls("see", question="My human, dancing", film=2))["result"]
                assert again["doing"] == got["doing"]  # one film at a time
                assert not await h.hub.live.talk.hands._gesture("wave_left")  # he holds still for it
                films.set()
            await h.somebody_says("Teddy, make a video of me dancing.", shoot)
            await films.wait()
            await h.somebody_says("Can you see me?", seconds=0.3)  # he listens on
            await soon(lambda: any("Your video is finished" in m.get("text", "") for m in h.eleven.got))
            about, = pictures.folder().glob("*.json")
            assert json.loads(about.read_text())["seen"] == "Somebody dances." and about.with_suffix(".jpg").exists()
            with av.open(about.with_suffix(".mp4")) as f:
                seconds = {s.type: float(s.duration * s.time_base) for s in f.streams}
                assert seconds == pytest.approx({"video": 1, "audio": 1}, abs=0.15)
                heard = np.concatenate([a.to_ndarray()[0] for a in f.decode(audio=0)])
                assert np.abs(heard).max() > 0.1  # the question is on it
            assert looked == [3] and not h.hub.audio.open_listeners[2:]
            assert await h.hub.live.talk.hands._gesture("wave_left")

            await h.somebody_says("Another one.", shoot)  # kept even if no model can have a look at it
            await soon(lambda: len(list(pictures.folder().glob("*.mp4"))) == 2)
            sees.cancel()
    asyncio.run(run())


def test_he_looks_around_and_goes_on_talking(house, monkeypatch):
    asked, why = [], [None, "you are too hot", "turn_left was cancelled"]

    def around(self):
        self.act("stand", wait=True)
        time.sleep(1)
        if (w := why.pop(0)) == "you are too hot":
            raise BodyError(w)
        return {"jpeg": b"wide", "shows": "the room from 85 degrees to the left to 85 to the right", "why": w}

    def look(prompt, images, **_):
        asked.append((prompt, images))
        return "The door is about 30 degrees to your left."
    monkeypatch.setattr(BodyClient, "look_around", around)
    monkeypatch.setattr("teddypi.voice.talk.models.ask", look)

    async def run():
        async with house() as h:
            def told(text):
                return any(text in m.get("text", "") for m in h.eleven.got)

            async def look_around(e):
                got = (await e.calls("see", question="Where is the door?", eye="around", keep=True))["result"]
                assert got["ok"] and not got["finished"] and "not taken yet" in got["the_picture"]
                got = (await e.calls("act", move="bow", after=True))["result"]
                assert got["ok"] and got["then"] == ["bow"]
                turns.set()
            turns = asyncio.Event()
            await h.somebody_says("Teddy, look around, where is the door? And then bow.", look_around)
            await turns.wait()
            assert not asked and h.hub.live.busy()  # the conversation stays open, however long nobody talks
            talk, during = h.hub.live.talk, []
            tell = talk.tell

            async def telling(text, answer=True, more="", about=""):
                during.append((text, h.hub.audio.talking))
                await tell(text, answer)
            monkeypatch.setattr(talk, "tell", telling)
            await soon(lambda: not h.hub.body_now().busy)
            await h.somebody_says("Can you hear me?", seconds=0.3,  # he listens on, and answers
                                  then=lambda e: e.speaks("Yes. I can hear you quite well while I turn.", 2))
            await soon(lambda: told("You have looked around. "), 5)
            (reminded, _), news = during
            assert reminded == AT_IT.format(", on your feet", "looking around", "")
            assert news == ("<senses>You have looked around. The wide picture is on your page, under Pictures and clips. "
                            "On it: The door is about 30 degrees to your left.</senses>", False)
            assert not told("stand") and not h.hub.live.busy()  # not of each turn, and not into his own sentence
            (prompt, images), = asked
            assert "85 to the right" in prompt and "Where is the door?" in prompt and images == [b"wide"]
            await soon(lambda: h.hub.body_now().move == "bow")
            about, = pictures.folder().glob("*.json")
            assert json.loads(about.read_text())["seen"].startswith("I looked around. The door")

            async def again(e):
                assert (await e.calls("see", question="", eye="around"))["result"]["ok"]
                turns.set()
            await soon(lambda: not h.hub.body_now().busy, 8)
            await h.somebody_says("Look around again.", again)
            await soon(lambda: told("You could not look around, so you have not seen anything: you are too hot"))
            turns.clear()
            await h.somebody_says("And once more.", again)
            await turns.wait()
            h.hub.live.talk.row = (None, "", [])  # he does something else meanwhile
            await asyncio.sleep(1)
            assert len(asked) == 1
    asyncio.run(run())


def test_a_move_is_known_by_its_words():
    for said, meant in {"turn_left 90": "turn_left 90", "turn left by 90 degrees": "turn_left 90", "Look left": "look_left",
                        "look_left -5": "look_left -5", "kick 2": "kick 2", "kick_2": "kick_2",
                        "one leg left 1": "one_leg_left 1", "stand on your head": None, "fly": None, "": None}.items():
        assert spelled(said, {"stand", "turn_left", "look_left", "kick", "kick_2", "one_leg_left"}) == meant


def test_he_turns_to_whoever_asks_and_by_degrees(house, monkeypatch):
    asked, looked = [], []

    def turns(body):
        body.act("stand", wait=True)  # one of the moves it is made of
        time.sleep(1)

    def to_human(body):
        turns(body)
        return {"found": True, "turned_deg": 40, "why": None}

    def by_degrees(body, deg):
        asked.append(deg)
        if deg > 100:
            return {"turned_deg": 0.0, "why": "my cable is too short"}
        turns(body)
        return {"turned_deg": deg, "why": None}
    monkeypatch.setattr(BodyClient, "face", to_human)
    monkeypatch.setattr(BodyClient, "turn", by_degrees)
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda prompt, *_, **__: looked.append(prompt) or "Somebody waves.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(text, kind="user_message"):
                return [m for m in h.eleven.got if text in m.get("text", "") and m["type"] == kind]

            async def look_at_me(e):
                assert (await e.calls("act", move="face_human", then=["bow"]))["result"] == {
                    "ok": True, "doing": "turning to your human", "finished": False, "then": ["bow"],
                    "now": STILL_LEARNING.format("face human")}  # and not of the bow, which he can do
                assert (await e.calls("see", question="What do I do?"))["result"]["then"] == ["see"]
                assert h.hub.live.busy() and not told("You have looked")  # first he turns
            await h.somebody_says("Teddy, look at me and bow. What do I do?", look_at_me)
            await soon(lambda: h.hub.body_now().move == "bow", 5)
            await soon(lambda: told("You have looked. Somebody waves."))
            assert told("Your human is in front of you now", "contextual_update")  # no news while there is more to do
            assert not told("stand", "contextual_update")  # not of every single one
            again = await ask(h, "Look at me again.", lambda e: e.calls("act", move="face_human"))
            assert again["result"]["now"] == IF_SILENT[SAID]  # that he is still learning it, once is enough
            await soon(lambda: told("Your human is in front of you now"), 5)
            back = await ask(h, "Turn back to me, please.", lambda e: e.calls("act", move="turn_left", count=90))
            assert back["result"]["doing"] == "turning to your human"  # wherever they are by now
            await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 5)

            async def turn(e):
                refused = (await e.calls("act", move="turn_left", count=120))["result"]
                assert refused == {"ok": False, "why": "You have not turned: my cable is too short"}
                got = (await e.calls("look", to="left"))["result"]  # his neck cannot, and he said that he does not look there
                assert got["doing"] == "turning left" and got["how"] == talk.ALL_OF_YOU
                await e.hears("No, right.")
                right = (await e.calls("act", move="turn_right"))["result"]
                assert right["doing"] == "turning right" and "still learning" not in right["now"]  # he has just said that
                h.hub.live.talk.owned_t -= talk.OWNS_UP_S  # of turning to them. Of another kind he says it once more later
                await e.hears("Two steps to the left, and then kick.")
                left = (await e.calls("act", move="turn_left", count=2, then=["kick_left"]))["result"]
                assert left["ok"] and left["now"] == STILL_LEARNING.format("turn left and kick left")
                h.hub.live.talk.row = (*h.hub.live.talk.row[:2], [])
            await h.somebody_says("Turn left.", turn)
            await soon(lambda: told("You have turned 30 degrees to the left.", "contextual_update"))
            assert asked == [120, 40, -45, 30]
            assert not told("40 degrees", "contextual_update") and not told("45 degrees", "contextual_update")  # overtaken

            sees.cancel()
    asyncio.run(run())


def test_what_he_sees_he_is_told_with_how_far_he_got(house, monkeypatch):
    def as_far_as_it_goes(body, deg):
        time.sleep(1)
        return {"turned_deg": 118.0, "why": "that is as far as my cable lets me turn"}
    monkeypatch.setattr(BodyClient, "turn", as_far_as_it_goes)
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda *_, **__: "A bookshelf.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told():
                return [(m["type"], m["text"]) for m in h.eleven.got if m.get("text", "").startswith("<senses>")]

            async def turns(e):
                assert (await e.calls("act", move="turn_left", count=180))["result"]["ok"]
                assert (await e.calls("see", question="What is there?"))["result"]["then"] == ["see"]
            await h.somebody_says("Teddy, turn around and tell me what you see.", turns)
            await soon(lambda: "A bookshelf." in str(told()), 6)
            (one, turned), (two, seen) = told()
            assert (one, two) == ("contextual_update", "user_message")  # once, and not twice, he has something to say
            assert "118 degrees" in turned and "as far as my cable" in turned and "A bookshelf." in seen
            sees.cancel()
    asyncio.run(run())


def test_a_question_for_the_web_he_answers_himself(house, monkeypatch):
    asked, found, handed_on = [], threading.Event(), []

    def search(what):
        asked.append(what)
        if "Mars" in what:
            raise models.NoModel("nobody could look it up")
        assert found.wait(5)
        return "Rain until noon, says <b>the weather service</b>."

    async def think(brain, task):
        handed_on.append(task)
        return {"ok": len(handed_on) > 1, "why": "your deeper mind is out of reach"}
    monkeypatch.setattr("teddypi.voice.talk.models.search", search)
    monkeypatch.setattr(LiveBrain, "think", think)

    async def run():
        async with house() as h:
            def told():
                return [(m["type"], m["text"]) for m in h.eleven.got if "looked up on the web" in m.get("text", "")]

            async def two_days(e):
                assert (await e.calls("search", what="What will the weather be in Oslo on Tuesday?"))["result"] == {
                    "ok": True, "doing": "looking it up", "finished": False, "now": IF_SILENT[FOUND_LATER]}
                again = (await e.calls("search", what="What will the weather be like in Oslo on Tuesday?"))["result"]
                assert "already" in again["now"] and len(asked) == 1
                assert (await e.calls("search", what="What will the weather be in Oslo on Thursday?"))["result"]["ok"]
            await ask(h, "Teddy, how will the weather be on Tuesday, and on Thursday?", two_days)
            await asyncio.sleep(0.3)
            assert len(asked) == 2 and not told()
            found.set()
            await soon(lambda: len(told()) == 2)
            assert {how for how, _ in told()} == {"user_message"}
            assert all("Rain until noon, says bthe weather service/b." in text for _, text in told())

            h.eleven.got.clear()
            found.clear()
            await ask(h, "And on Friday?", lambda e: e.calls("search"))  # without a question: then it is what they said
            assert asked[-1] == "And on Friday?"
            await h.somebody_says("Stop.")
            await soon(lambda: h.hub.last_stop_t > 0)
            found.set()
            (how, _), = await soon(told)
            assert how == "contextual_update"  # he knows it and is quiet

            h.eleven.got.clear()
            got = (await ask(h, "Teddy, will it rain?", lambda e: e.calls("search", what="Will it rain here?")))["result"]
            assert not got["ok"] and "do not know the town, ask them" in got["why"] and "`search` again" in got["why"]
            memory().note("Sam's sister lives in Oslo.", about="Sam's sister")
            memory().note("Sam lives in Porto, Portugal.")
            assert (await ask(h, "Teddy, and now?", lambda e: e.calls("search", what="Will it rain here?")))["result"]["ok"]
            assert asked[-1] == "Will it rain in Porto, Portugal?"
            await soon(told)
            h.eleven.got.clear()
            found.clear()

            async def says_it_twice(e):
                await e.calls("search", what="Do the trains run on Tuesday?")
                await e.calls("search", what="Do the trains in Sam's town of Oslo run on Tuesday?")  # in the same breath
                await e.speaks("Looking.", 0.3)
                await e.calls("feel")
                await e.speaks("The trains run every hour, I think.", 0.6)
            await ask(h, "Teddy, do the trains run on Tuesday?", says_it_twice)
            await asyncio.sleep(1)
            assert "Looking." in said()[-1] and "every hour" not in " ".join(said())
            found.set()
            (_, text), = await soon(told)
            assert "of Oslo" in text and "not heard a word of it" in text

            h.eleven.got.clear()
            await ask(h, "Teddy, is there life on Mars?", lambda e: e.calls("search", what="Is there life on Mars?"))
            (_, text), = await soon(told)
            assert "nothing, because your deeper mind is out of reach" in text
            h.eleven.got.clear()
            await ask(h, "Try it again, is there life on Mars?", lambda e: e.calls("search", what="Is there life on Mars?"))
            await soon(lambda: len(handed_on) == 2)
            await asyncio.sleep(0.2)
            assert "Is there life on Mars?" in handed_on[1] and not told()  # that answer he will hear himself say
    asyncio.run(run())


def test_quickly_he_goes_another_way(house, monkeypatch):
    went, faces, goes_on, now, anyway = [], [10.0], threading.Event(), BodyClient.now, [False]
    monkeypatch.setattr(talk, "turns_quickly", lambda: anyway[0])
    goes_on.set()

    def turn(body, deg, quick=None):
        went.append((deg, quick))
        if quick:
            goes_on.set()
        return {"turned_deg": deg, "why": None} if goes_on.wait(5) and (quick or faces[0] == 10) else {
            "turned_deg": faces[0] - 10, "why": "I was given something else to do"}
    monkeypatch.setattr(BodyClient, "turn", turn)
    monkeypatch.setattr(BodyClient, "now", lambda body: (s := now(body)) and replace(s, heading=faces[0]))

    async def run():
        async with house() as h:
            async def goes(words, **args):
                got = (await ask(h, words, lambda e: e.calls("act", **args)))["result"]
                await soon(lambda: not h.hub.live.talk.row[1], 8)
                return got
            got = await goes("Do a quick turn to your left, please.", move="turn_left", count=90)
            assert got["doing"] == "turning left quickly" and "to turn that quickly" in got["now"] and "but" not in got
            got = await goes("Faster!", move="turn_left", count=90, how="faster")
            assert got["but"] == AT_HIS_BEST
            got = await goes("Slower than that.", move="quick_left", count=90, how="slower")
            assert got["doing"] == "turning left" and "but" not in got
            await goes("No, do that quicker.", move="turn_left", how="quicker")
            assert went.pop() == (90, True)  # as far as he has just turned
            await goes("And now to the other side.", move="turn_right", count=45)
            assert went.pop() == (-45, True)  # the pace stays, until they want another
            await goes("Turn right, there is no rush.", move="turn_right", count=45)
            await goes("Wave quickly, and then turn left.", move="wave", then=["turn_left 60"])
            await goes("Wave, and then hurry up and turn around.", move="wave", then=["turn_left 180", "say something nice"])
            await soon(lambda: len(went) == 6, 5)  # between two of a row he does nothing for a moment
            assert went == [(90, True), (90, True), (90, False), (-45, False), (60, False), (180, True)]
            got = (await ask(h, "Walk one step forward, a bit faster.", lambda e: e.calls(
                "act", move="walk_forward", count=1, how="faster")))["result"]
            assert got["doing"] == "walk_fast" and "but" not in got

            assert not await asyncio.to_thread(h.hub.does, "quick_right 180") and went[-1] == (-180, True)  # at five o'clock

            await soon(lambda: not h.hub.live.talk.row[1], 8)
            goes_on.clear()
            await ask(h, "Turn to the right.", lambda e: e.calls("act", move="turn_right", count=90))
            faces[0], n = -20.0, len(h.eleven.got)  # after 30 degrees of it
            got = await goes("Faster!", move="turn_right", count=90, how="faster")
            assert got["doing"] == "turning right quickly" and went[-2:] == [(-90, None), (-60, True)]
            await soon(lambda: "You have turned 90 degrees to the right, quickly." in str(h.eleven.got[n:]), 5)

            anyway[0], faces[0] = True, 10.0  # and when he turns quickly without being told to
            h.hub.live.talk.pace = talk.Pace()
            goes_on.clear()
            await ask(h, "Turn left, and then wave.", lambda e: e.calls("act", move="turn_left", count=90, then=["wave"]))
            faces[0], n = 40.0, len(went)
            got = (await ask(h, "Faster!", lambda e: e.calls("act", move="turn_left", count=90, how="faster")))["result"]
            assert (got["doing"], got["then"], got["but"]) == ("turning left", ["wave"], AT_HIS_BEST) and len(went) == n
            faces[0] = 10.0
            goes_on.set()  # he has just gone on
            await soon(lambda: not h.hub.live.talk.row[1], 8)
            got = await goes("And now a bit slower.", move="turn_right", count=90, how="slower")
            assert went[n:] == [(-90, False)] and "but" not in got and got["doing"] == "turning right"
            await goes("And back.", move="turn_left", count=90)
            got = await goes("Even slower.", move="turn_left", count=90, how="even slower")
            assert went[n + 1:] == [(90, False), (90, False)] and got["but"] == ONE_WAY
            h.hub.live.talk.pace = talk.Pace()
            goes_on.clear()  # and when he is stopped in the middle of it
            await ask(h, "Turn left by ninety degrees.", lambda e: e.calls("act", move="turn_left", count=90))
            faces[0], n = 45.0, len(h.eleven.got)
            await h.somebody_says("Stop.", lambda e: e.calls("stop"), seconds=0.8)
            goes_on.set()
            so_far = (await soon(lambda: [m for m in h.eleven.got[n:] if "You have turned 35 degrees" in str(m)], 5))[0]
            assert so_far["type"] == "contextual_update"
            await goes("Turn back to where you were.", move="turn_right", count=90)
            assert went[-1] == (-35, None)
            for line, faces[0] in (("Turn left, please.", 0.0), ("Faster!", 90.0)):
                await goes(line, move="turn_left", count=90)
            faces[0] = 118.0  # there his cables end
            await goes("And back.", move="turn_right", count=90)
            assert went[-1][0] == -118  # all of it, and not only the last 28 (2026-12-29)
            anyway[0] = False
            monkeypatch.setattr(BodyClient, "turn", lambda *_: {"turned_deg": 0, "why": "my cable is too short"})
            assert await asyncio.to_thread(h.hub.does, "turn_left") == "You have not turned: my cable is too short"

            def way(name):  # to somebody, up to them, and back to his place
                def goes_there(body, quick=None):
                    ways.append((name, quick))
                    if quick:
                        goes_on.set()
                    assert goes_on.wait(5)
                    return {"found": True, "there": True, "walked_cm": 30, "person": None, "why": None}
                monkeypatch.setattr(BodyClient, name, goes_there)
            ways = []
            for name in ("face", "come", "go_back"):
                way(name)
            got = await goes("Turn to me, quickly!", move="face_human", how="quickly")
            assert got["doing"] == "turning to your human" and "but" not in got and ways.pop() == ("face", True)
            await soon(lambda: "You have turned quickly." in str(h.eleven.got[-3:]), 5)
            await goes("Now go home, there is no hurry.", move="go_back")
            assert ways.pop() == ("go_back", False)
            got = await goes("Now come back to me.", move="go_back")  # not to his own place
            assert got["doing"] == "walking to your human" and ways.pop() == ("come", None)
            await goes("Come here, and then go back to your place.", move="go_back")
            assert ways.pop() == ("go_back", None)
            goes_on.clear()
            await ask(h, "Teddy, come here.", lambda e: e.calls("act", move="walk_to_human"))
            got = await goes("Faster!", move="walk_fast", count=2)  # not two steps straight ahead
            assert got["doing"] == "walking to your human" and ways == [("come", None), ("come", True)]
            anyway[0] = True
            goes_on.clear()
            await ask(h, "Teddy, come over here.", lambda e: e.calls("act", move="walk_to_human"))
            got = await goes("Quicker!", move="walk_fast", count=2)  # he turns quickly by himself, but he does not walk fast
            assert "but" not in got and ways[2:] == [("come", None), ("come", True)]
            goes_on.clear()
            await ask(h, "Go back to your place.", lambda e: e.calls("act", move="go_back"))
            got = (await ask(h, "Quicker!", lambda e: e.calls("act", move="walk_fast", count=2)))["result"]
            assert (got["doing"], got["but"], ways[4:]) == ("walking back to your place", AT_HIS_BEST, [("go_back", None)])
            goes_on.set()
            await soon(lambda: not h.hub.live.talk.row[1], 8)
    asyncio.run(run())


def test_he_looks_from_where_his_moves_take_him(house, monkeypatch):
    did, turn_s = [], 0.5

    def turn(body, deg):
        did.append(f"turns {deg}")
        time.sleep(turn_s)
        return {"turned_deg": deg, "why": None}

    def around(body):
        did.append("looks around" if not body.now().busy else "stands up again")
        return {"jpeg": b"wide", "shows": "the room", "why": None}

    def ask_eyes(prompt, *_, **__):
        did.append("looks to one side" if "You have turned" in prompt else "looks")
        return "A bookshelf."
    monkeypatch.setattr(BodyClient, "turn", turn)
    monkeypatch.setattr(BodyClient, "look_around", around)
    monkeypatch.setattr("teddypi.voice.talk.models.ask", ask_eyes)

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(text, kind="user_message"):
                return [m for m in h.eleven.got if text in m.get("text", "") and m["type"] == kind]

            async def through():
                await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 12)
                await asyncio.sleep(0.1)  # what he was told last is on its way
                done, did[:] = [*did], []
                return done

            async def describes(e):
                assert (await e.calls("act", move="bow"))["result"]["ok"]
                assert (await e.calls("see", eye="around", question="What is there?"))["result"] == {
                    "ok": True, "doing": "bow", "finished": False, "then": ["see"], "now": IF_SILENT[SEEN_LATER]}
            await ask(h, "Teddy, bow, and then describe the room to me.", describes)
            assert await through() == ["looks around", "looks"] and told("You have looked around. A bookshelf.")

            async def turns(e):
                await e.calls("act", move="bow", then=["turn_left 90", "tell them what is there"])
                assert (await e.calls("see", eye="left", question="And there?"))["result"]["then"] == ["see"]
            await ask(h, "Bow, turn to the left and tell me what is there.", turns)
            assert await through() == ["turns 90", "looks"]  # what was to his left is ahead of him now
            assert told("tell them what is there", "contextual_update") and not told("tell them what is there")
            assert told("You have looked. A bookshelf.")

            async def waves(e):
                await e.calls("act", move="wave")
                assert (await e.calls("see", question="Who is there?"))["result"]["doing"] == "looking"
                await soon(lambda: did == ["looks"], 2)  # for that he need not wait
                assert h.hub.body_now().busy
            await ask(h, "Wave to me and tell me who is there.", waves)
            await through()

            async def stops(e):
                await e.calls("act", move="turn_right", count=90)
                await e.calls("see", question="What is there?")
                assert (await e.calls("stop"))["result"]["ok"]
            await ask(h, "Turn right, and what is there? No, better not.", stops)
            assert await through() == ["turns -90"]

            async def asks_again(e):
                await e.calls("act", move="turn_right", count=90, then=["bow"])
                await e.hears("And what do you see now?")
                await e.calls("see", question="What is there?")
                assert [s.split()[0] for s in h.hub.live.talk.row[2]] == ["see", "bow"]
            await ask(h, "Turn right, and then bow.", asks_again)
            assert await through() == ["turns -90", "looks"]
            sees.cancel()
    asyncio.run(run())


def test_what_he_asks_for_in_one_breath_comes_one_after_the_other(house, monkeypatch):
    """A step back and a look came as two calls at once: he looked while he walked, and never told what he saw."""
    did, act = [], Talk._act
    monkeypatch.setattr(Talk, "_act", lambda *a: time.sleep(0.3) or act(*a))  # his body is asked first
    monkeypatch.setattr(BodyClient, "turn",
                        lambda body, deg: did.append(deg) or time.sleep(1.0) or {"turned_deg": deg, "why": None})
    monkeypatch.setattr("teddypi.voice.talk.models.ask",
                        lambda *_, **__: did.append("looks") or time.sleep(0.5) or "A bookshelf.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            async def at_once(e):
                await e.speaks("Turning, and then I look.", 0.2)
                turn, look = await asyncio.gather(e.calls("act", move="turn_left", count=90),
                                                  e.calls("see", question="What is there?"))
                assert turn["result"]["doing"] == look["result"]["doing"] == "turning left"
                await soon(lambda: e.got[-1].get("text", "").startswith("<senses>You have looked. A bookshelf."))
                assert e.got[-2]["result"] == json.dumps(look["result"])  # first the answer, and then what he sees
            await ask(h, "Teddy, turn left and tell me what is there.", at_once)
            assert did == [90, "looks"]

            async def stops(e):  # that waits for nothing, and what waits for its turn he does not begin any more
                nod, bow = (asyncio.create_task(e.calls("act", move=move)) for move in ("nod", "bow"))
                await soon(lambda: h.hub.live.talk.calls == 2)
                assert (await e.calls("stop"))["result"]["ok"] and not nod.done()
                assert not (await nod)["result"]["ok"] and (await bow)["result"] == STOPPED
            await ask(h, "Nod, and then bow. No, stop.", stops)
            await soon(lambda: not h.hub.live.busy())
            assert h.teddy.d.latest is None or h.teddy.d.latest.skill != "bow"

            async def is_held(e):
                await e.speaks("I am turning.", 0.2)
                await e.calls("act", move="turn_left", count=45)
                look = asyncio.create_task(e.calls("see", question="What do you see?"))
                await soon(lambda: h.hub.live.talk.owed)
                h.hub.stop_body("a shout", latch=False)
                assert (await look)["result"] == STOPPED
            await ask(h, "Turn a little further, and tell me what you see.", is_held)
            sees.cancel()
    asyncio.run(run())


def test_what_he_has_seen_and_said_he_does_not_do_again(house, neck, monkeypatch):
    did = []

    def around(body):
        did.append("looks around")
        return {"jpeg": b"wide", "shows": "the room", "why": None}
    monkeypatch.setattr(BodyClient, "look_around", around)
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda prompt, *_, **__: did.append("looks at it") or "A bookshelf.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(text):
                return [m["text"] for m in h.eleven.got if text in m.get("text", "") and m["type"] == "user_message"]

            async def once_more(e):
                await e.calls("act", move="bow")
                await e.speaks("Bowing.", 0.3)
                look = asyncio.create_task(e.calls("see", timeout=15, eye="around"))
                await soon(lambda: told("You have looked around"), 12)
                return [a["result"] for a in (await look, await e.calls("act", move="bow", then=["see around"]),
                                              await e.calls("see", eye="around", question="What is around me?"))]
            look, bow, again = await ask(h, "Teddy, bow and have a look around.", once_more)
            assert look["finished"] and bow["finished"] and again["finished"]
            assert bow["now"] == again["now"] == ("You have looked around. A bookshelf. That was just now, so look no further. "
                                                  "Tell them.")
            assert did == ["looks around", "looks at it"] and h.teddy.d.latest.skill == "bow"
            assert len([m for m in h.eleven.got if "bow: done" in m.get("text", "")]) == 1

            async def closer(e):
                await e.calls("see")
                await soon(lambda: told("You have looked. A bookshelf."), 8)
                await e.speaks("A bookshelf.", 0.3)
                return (await e.calls("see"))["result"], (await e.calls("see", question="Is there a cat on it?"))["result"]
            same, cat = await ask(h, "And ahead of you? Is there a cat?", closer)
            assert same["now"] == SAID and cat["now"] == SEEN_LATER  # that he does not know yet
            await soon(lambda: len(told("You have looked. A bookshelf.")) == 2, 8)

            for words, heard in (("I am looking. It is Friday, by the way.", "It is Friday, by the way."),
                                 ("Turning is new to me, so I may stumble. I will look when I am there, and tell you.", ""),
                                 ("Up. My neck goes no further than this.", "")):
                n = len(told("You have looked. A bookshelf."))

                async def says(e):
                    await e.speaks(words, 0.5)
                    await e.calls("see", timeout=15)
                await ask(h, f"What is there, and what else, {n}?", says)
                last = (await soon(lambda: told("You have looked. A bookshelf.")[n:], 8))[0]
                assert last.endswith(f"A bookshelf.{HEARD.format(heard) if heard else TELL}</senses>")
            sees.cancel()
    asyncio.run(run())


def test_from_one_place_he_looks_only_once(house, neck, monkeypatch):
    slow, looks = [0.1], []

    def seen(prompt, pictures, *_, **__):
        looks.append("looks")
        time.sleep(slow[0])
        return {b"left": "A door.", b"right": "A window."}.get(pictures[0], "A bookshelf.")
    monkeypatch.setattr("teddypi.voice.talk.models.ask", seen)
    monkeypatch.setattr(Talk, "_from_the_side", lambda talk, side: time.sleep(0.3) or side.encode())

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(text):
                return [m["text"] for m in h.eleven.got if text in m.get("text", "") and m["type"] == "user_message"]

            async def takes(n, words, does):
                """Told that in one breath he looks so many times, and tells what he sees no more often."""
                h.eleven.got.clear()
                looks.clear()
                got = await ask(h, words, does)
                await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 12)
                await asyncio.sleep(0.3)
                assert len(looks) == len(told("You have looked")) == n
                return got

            async def in_other_words(e):
                await e.calls("see", question="Can I see their shoes, and what are they like?")
                await soon(lambda: told("You have looked."), 8)
                return (await e.calls("see", question="Can I see their shoes now?"))["result"]
            again = await takes(1, "Teddy, can you see my shoes?", in_other_words)
            assert again == {"ok": True, "finished": True, "now": SEEN_NOW.format("You have looked. A bookshelf.")}

            async def closer(e):  # that they have asked for, and he had not
                await e.calls("see", question="Are shoes visible?")
                await soon(lambda: told("You have looked."), 8)
                assert (await e.calls("see", question="Are the person's shoes in the picture?"))["result"]["finished"]
                return (await e.calls("see", question="Which color are the shoes?"))["result"]
            assert not (await takes(2, "Which color are the shoes that I have on?", closer))["finished"]

            async def promises(e):
                await e.calls("act", move="bow")
                await e.speaks("Bowing. When I am up again I will tell you.", 0.2)
            await takes(1, "Bow, and tell me what I am holding.", promises)

            async def sways(e):  # he stands still for a moment before he looks
                await e.calls("act", move="bow")
                await soon(lambda: h.hub.live.talk.row[1] == SEES, 8)
                await e.calls("see", question="What are they holding?")
            await takes(1, "Bow, and tell me what I am holding in my hand.", sways)

            async def left(e):
                await e.calls("act", move="bow", then=["look left"])  # as some models write it
                await soon(lambda: told("You have looked."), 8)
                assert (await e.calls("see", eye="left"))["result"]["finished"]
            await takes(1, "Bow, look to your left, and tell me what is there.", left)

            async def glances(e):  # and he is at it when he asks for it once more
                await e.calls("act", move="bow")
                await soon(lambda: h.hub.live.talk.row[1] == "looking to your left", 8)
                await e.calls("see", eye="left", question="What is there?")
            await takes(1, "Bow, look to your left, and tell me what is there.", glances)

            async def turns_his_head(e):  # there he has just glanced, and that he is up is no word about it
                await e.calls("see", eye="left")
                await soon(lambda: told("You have looked to your left."), 8)
                await e.speaks("I am up.", 0.2)
                got = (await e.calls("look", to="left"))["result"]
                await e.speaks("A door is there.", 0.2)
                return got, (await e.calls("see", eye="left"))["result"]
            got, again = await takes(1, "Get up, look to your left, and tell me what is there.", turns_his_head)
            assert got == {"ok": True, "finished": True, "now": SEEN_NOW.format("You have looked to your left. A door.")}
            assert again == {"ok": True, "finished": True, "now": SAID} and abs(h.hub.body_now().head[0]) < 1

            async def around(e):  # his head is back, and somebody with eyes has the picture
                await e.calls("act", move="bow", then=["look around", "tell them what you see"])
                await soon(lambda: told("You have done that."), 8)
                await e.calls("see", eye="around", timeout=15)
                await soon(lambda: told("You have looked around."), 12)
            slow[0] = 1
            monkeypatch.setattr(BodyClient, "look_around", lambda body: {"jpeg": b"wide", "shows": 100, "why": None})
            await takes(1, "Bow, have a look around, and tell me what you see.", around)
            assert not any("tell them what you see" in text for text in told("You have done that."))

            async def ahead_and_around(e):  # the one is not the other
                await e.calls("see")
                await e.calls("act", move="bow", then=["look around"])
                await soon(lambda: told("You have looked."), 8)
                await e.speaks("A bookshelf.", 0.2)
                await soon(lambda: any("look around" in text for text in told("You have done that.")), 8)
            await takes(1, "What do you see? Bow, and have a look around.", ahead_and_around)

            async def down(e):
                await e.calls("see", question="Can I see their shoes?")
                await soon(lambda: told("You have looked."), 8)
                await e.calls("look", to="down")
            await takes(2, "When you see my shoes, bow.", down)

            async def while_somebody_looks(e):  # when he has bowed he asks for it once more
                await e.calls("act", move="bow", then=["tell them what they are wearing"])
                await e.speaks("Bowing.", 0.2)
                first = asyncio.create_task(e.calls("see", timeout=15))
                await soon(lambda: not h.hub.live.talk.row[1], 8)
                assert (await e.calls("see", timeout=15))["result"]["finished"] and (await first)["result"]["ok"]
            slow[0] = 5
            await takes(1, "Bow, and then tell me what I am wearing.", while_somebody_looks)
            assert not told("You have done that.")

            async def at_once(e):  # by the time that he has bowed they have heard it
                await e.calls("act", move="bow", then=["tell them what they are wearing"])
                await e.calls("see")
                await soon(lambda: told("You have looked."), 2)
                await e.speaks("A grey hoodie.", 0.2)
            slow[0] = 0.1
            await takes(1, "Bow, and then tell me what I have on.", at_once)
            assert not told("You have done that.")

            async def to_the_side(e):  # he had forgotten to look, and his own program did it
                await e.calls("act", move="bow", then=["look_left"])
                await soon(lambda: told("You have looked."), 12)
                return (await e.calls("see", eye="left"))["result"]
            assert (await takes(1, "Bow and look to your left. What is there?", to_the_side))["finished"]

            async def both(e):
                await e.speaks("Let me see.", 0.2)
                sides = [asyncio.create_task(e.calls("see", eye=side, timeout=15)) for side in ("left", "right")]
                await soon(lambda: told("You have looked to your left. A door."), 8)
                await e.calls("see", eye="right", question="And on the right?", timeout=15)  # not the door once more
                await asyncio.gather(*sides)
                await soon(lambda: told("You have looked to your right. A window."), 2)
            await takes(2, "What is on your left, and on your right?", both)
            sees.cancel()
    asyncio.run(run())


def test_told_what_he_sees_he_does_not_take_the_same_way_again(house, neck, monkeypatch):
    did = []

    def turn(body, deg):
        did.append(f"turns {deg}")
        time.sleep(0.3)
        return {"turned_deg": deg, "why": None}
    monkeypatch.setattr(BodyClient, "turn", turn)
    monkeypatch.setattr(BodyClient, "face", lambda body: did.append("faces") or {"found": True, "turned_deg": 40, "why": None})
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda *_, **__: "A door. Nobody is there.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            async def goes(e):
                h.eleven.got.clear()
                did.clear()
                await e.calls("act", move="turn_right", count=45)
                await e.speaks("Turning right.", 0.2)
                look = asyncio.create_task(e.calls("see", timeout=15))
                news = await soon(lambda: [m["text"] for m in e.got if "You have looked." in m.get("text", "")], 12)
                return news[0], (await e.calls("act", move="turn_right", count=45, timeout=15))["result"], await look
            news, again, _ = await ask(h, "Teddy, turn right, and if somebody is there, wave.", goes)
            assert news.endswith(f"Nobody is there.{TELL.replace(' If', DID.format('`turn_right`') + ' If')}</senses>")
            assert again["finished"] and again["now"] == SEEN_NOW.format("You have looked. A door. Nobody is there.") + IF_SO
            assert did == ["turns -45"]
            await h.eleven.calls("act", move="turn_right", count=45, then=["wave"])  # that is new
            await soon(lambda: h.teddy.d.latest and h.teddy.d.latest.skill == "wave", 5)
            await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 8)
            assert did == ["turns -45"]

            for words in ("Go to the window, and tell me what you see.", "Turn right until you see the window."):
                news, again, _ = await ask(h, words, goes)  # there he may have to go on
                assert news.endswith(f"Nobody is there.{TELL}</senses>") and not again["finished"]
                await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 8)
                assert did == ["turns -45"] * 2

            async def to_them(e):  # and turned to them, he looks at them
                h.eleven.got.clear()
                did.clear()
                await e.calls("act", move="turn_left", count=90, then=["look_human"])
                await e.speaks("Turning back to you.", 0.2)
                look = asyncio.create_task(e.calls("see", timeout=15))
                await soon(lambda: any("You have looked." in m.get("text", "") for m in e.got), 12)
                again = (await e.calls("act", move="turn_left", count=90, then=["look_human"], timeout=15))["result"]
                return again, (await e.calls("look", to="human"))["result"], await look
            again, head, _ = await ask(h, "Turn back to me, and tell me what I have in my hand.", to_them)
            now = SEEN_NOW.format("You have looked. A door. Nobody is there.")
            assert again["finished"] and again["now"] == now and head == {"ok": True, "finished": True, "now": now}
            assert did == ["faces"]
            sees.cancel()
    asyncio.run(run())


def test_that_he_is_up_is_no_word_about_what_he_sees():
    for text in ("I am up.", "Up again.", "There.", "Sitting. And looking around now.", "I've stepped closer.",
                 "Turning back to you now.", "I am looking at you."):
        assert all(map(AT_THAT.search, sentences(text))), text
    for text in ("Nobody.", "Nothing.", "A rubber duck.", "There is a door.", "I'm looking at a white door.",
                 "You are holding a cup.", "Standing in front of me is a person."):
        assert not any(map(AT_THAT.search, sentences(text))), text


def test_what_depends_on_a_look_waits_for_it(house, neck, monkeypatch):
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda *_, **__: time.sleep(0.8) or "A door. Nobody is there.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            async def looks_and_waves(e):
                h.eleven.got.clear()
                await e.speaks("Looking.", 0.2)
                look = asyncio.create_task(e.calls("see", timeout=15))
                await asyncio.sleep(0.2)
                wave = (await e.calls("act", move="wave", timeout=15))["result"]
                return wave, any("You have looked." in m.get("text", "") for m in h.eleven.got), (await look)["result"]
            wave, _, look = await ask(h, "Teddy, if somebody is there, wave.", looks_and_waves)
            assert wave == UNSEEN and look["finished"] and not h.hub.body_now().busy
            await soon(lambda: any("Nobody is there." in m.get("text", "") for m in h.eleven.got))
            assert (await h.eleven.calls("act", move="wave"))["result"]["ok"]  # by now he knows
            await soon(lambda: not h.hub.live.busy(), 8)
            wave, knew, _ = await ask(h, "Who is there? And wave.", looks_and_waves)
            assert wave["ok"] and not knew  # that does not depend on it
            await soon(lambda: not h.hub.live.busy(), 8)
            for words, move, first in (
                    ("If I am holding something yellow, clap.", "clap", True), ("Whenever you see me, nod.", "nod", True),
                    ("If you can see the door, go there.", "turn_left", False), ("If it is Friday, wave.", "wave", False)):
                got = (await ask(h, words, lambda e: e.calls("act", move=move)))["result"]
                assert (got == LOOK_FIRST) == first
                h.hub.live.talk.row = (None, "", [])
            sees.cancel()
    asyncio.run(run())


def test_what_he_sees_they_hear_also_when_nobody_is_there(house, neck, monkeypatch):
    did = []
    monkeypatch.setattr("teddypi.voice.talk.SILENT_S", 0.5)
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda prompt, *_, **__: did.append("looks") or "A white door.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())
            look = BodyClient.look
            monkeypatch.setattr(BodyClient, "look", lambda *a, **k: did.append("turns his head") or look(*a, **k))

            def told(text):
                return [m["text"] for m in h.eleven.got if text in m.get("text", "") and m["type"] == "user_message"]

            for asked, says, waits in (
                    ("Is somebody there? Then wave.", "", True), ("What do you see now?", "A white door.", False),
                    ("And your eyes?", "", False), ("And who is there?", "And looking at it now.", True)):
                h.eleven.got.clear()
                await ask(h, asked, lambda e: e.calls("see"))
                await soon(lambda: told("You have looked. A white door."), 8)
                if says:
                    await h.eleven.speaks(says, 0.3)
                await asyncio.sleep(1.5)
                assert len(told(WAITING)) == waits

            async def looks_left(e):  # from there, and not before his head has turned
                await e.calls("act", move="bow", then=["look_left"])
                await e.calls("see", eye="left")
            did.clear()
            await ask(h, "Bow, and look to your left. What is there?", looks_left)
            await soon(lambda: told("You have looked. A white door.")[1:], 12)
            assert did == ["turns his head", "looks"]
            sees.cancel()
    asyncio.run(run())


def test_he_looks_even_when_he_has_forgotten_it(house, neck, monkeypatch):
    did, why = [], []

    def turn(body, deg):
        did.append(f"turns {deg}")
        time.sleep(0.3)
        return {"turned_deg": deg / 2, "why": why.pop()} if why else {"turned_deg": deg, "why": None}

    def around(body):
        did.append("looks around")
        return {"jpeg": b"wide", "shows": "the room", "why": None}
    monkeypatch.setattr(BodyClient, "turn", turn)
    monkeypatch.setattr(BodyClient, "face", lambda body: time.sleep(0.3) or {"found": True, "why": None})
    monkeypatch.setattr(BodyClient, "look_around", around)
    monkeypatch.setattr(Talk, "_from_the_side", lambda talk, side: time.sleep(0.3) or side.encode())
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda prompt, *_, **__: did.append(prompt) or "A bookshelf.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(text, kind="user_message"):
                return [m for m in h.eleven.got if text in m.get("text", "") and m["type"] == kind]

            async def through():
                await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 12)
                done, did[:] = [*did], []
                return done
            await ask(h, "Teddy, turn left and tell me what you see there.",
                      lambda e: e.calls("act", move="turn_left", count=90))
            turned, looked = await through()
            assert turned == "turns 90" and 'You have just been asked: "what you see there".' in looked
            await soon(lambda: told("You have looked. A bookshelf."))
            assert told("You have turned 90 degrees", "contextual_update")

            why.append("that is as far as my cable lets me turn")  # and he hears of it together with what he sees
            await ask(h, "Turn right and describe the room.", lambda e: e.calls("act", move="turn_right", count=90))
            assert [d[:12] for d in await through()] == ["turns -90", "looks around", "You have jus"]  # and only once
            await soon(lambda: told("You have looked around. A bookshelf."))
            assert told("as far as my cable", "contextual_update") and not told("as far as my cable")

            await ask(h, "Look up, and tell me what you see there.", lambda e: e.calls("look", to="up"))
            up, = await through()
            assert 'You have just been asked: "what you see there".' in up
            await ask(h, "Turn your head to the left, and if somebody is there, wave.", lambda e: e.calls("look", to="left"))
            left, = await through()
            assert 'You have just been asked: "if somebody is there, wave".' in left
            await ask(h, "Bow, and look to your right. What is there?", lambda e: e.calls("act", move="bow"))
            assert len(await through()) == 1  # and not at what is ahead of him
            await soon(lambda: told("You have looked to your right. A bookshelf."))

            async def aside(e):  # what is ahead does not help him, and he says no word about it
                n = len(told("You have looked. A bookshelf."))
                await e.calls("see", question="Is there a lamp?")
                await soon(lambda: len(told("You have looked. A bookshelf.")) > n, 8)
                await e.calls("look", to="left")
            await ask(h, "Can you tell me whether there is a lamp?", aside)
            assert len(await through()) == 2

            for no_look in "Turn left and tell me a story there.", "Turn left, and tell me what you saw on the way.":
                await ask(h, no_look, lambda e: e.calls("act", move="turn_left", count=90))
                assert await through() == ["turns 90"]

            for words, looks in ("Waving. That is you, and nobody else.", 0), ("I wave.", 1):
                async def waves(e):
                    await e.calls("act", move="wave_right")
                    await e.speaks(words, 0.5)
                await ask(h, "Wave, and tell me who is there.", waves)
                assert len(await through()) == looks  # unless he has told them what he saw before

            async def goes_on(e):  # and only once
                await e.calls("act", move="turn_left", count=90)
                await soon(lambda: did[1:], 8)
                await soon(lambda: told("You have looked. A bookshelf."), 8)
                await e.speaks("A bookshelf.", 0.2)
                await e.calls("act", move="turn_right", count=90)
            h.eleven.got.clear()
            await ask(h, "Turn left, tell me what is there, and turn right again.", goes_on)
            left, looked, right = await through()
            assert (left, right) == ("turns 90", "turns -90") and "what is there" in looked

            async def bows(e):  # he does not bow once more because he was told what he sees
                await e.calls("act", move="face_human", then=["bow"])
                await e.calls("see", question="What is it?")
                await soon(lambda: len(told("You have looked. A bookshelf.")) == 2, 8)
                assert (await e.calls("act", move="bow"))["result"]["doing"] == "bow"
                await soon(lambda: h.hub.body_now().move == "bow")
                assert h.hub.body_now().job == 4  # and the first three were a bow and two waves
            await ask(h, "Look at me, bow, and tell me what I am holding.", bows)
            await through()

            async def bows_and_looks(e):
                job = (await e.calls("act", move="bow"))["result"]["job"]
                await e.calls("see", question="What is it?")
                await soon(lambda: len(told("You have looked. A bookshelf.")) == n, 8)
                await through()
                once_more = (await e.calls("act", move="bow"))["result"]
                return once_more["finished"] and "job" not in once_more, h.teddy.d.latest.id - job
            n = 3
            assert await ask(h, "Bow, and tell me what I am wearing.", bows_and_looks) == (True, 0)  # that is done
            n = 4
            assert await ask(h, "Bow, tell me what you see, and bow again.", bows_and_looks) == (False, 1)
            await through()
            sees.cancel()
    asyncio.run(run())


def test_nobody_hears_what_he_only_thinks(house, monkeypatch):
    monkeypatch.setattr(BodyClient, "turn", lambda body, deg: time.sleep(1.5) or {"turned_deg": deg, "why": None})
    eyes = []
    monkeypatch.setattr("teddypi.voice.talk.models.ask",
                        lambda *_, **__: eyes.append(1) or time.sleep(0.5) or "A bookshelf.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())
            for words_first, thought in (
                    True, "I'll call `act` with turn_left 90, and `see` comes into `then`, so that I turn first."), (
                    False, "The `see` goes into `then`: I will turn to the left first, and I will look afterwards. Good."):
                async def thinks_aloud(e):
                    e.words_first = words_first
                    await e.speaks(thought, 4.0)
                    got = await e.calls("act", move="turn_left", count=90)
                    assert got["result"]["doing"] == "turning left"  # and he does not wait until that is over
                    e.words_first = True
                    await e.speaks("Turning left." if words_first else "Left it is.", 0.5)
                    look = asyncio.create_task(e.calls("see", question="What is there?", timeout=12))
                    await soon(lambda: h.hub.live.talk.will_see)
                    await e.speaks("I have turned. Looking now.", 1.0)
                    seen = len(eyes)
                    await soon(lambda: len(eyes) > seen, 5)
                    await e.speaks("Still at it. I can see somebody, or nobody, and soon I will know which of the two.", 1.0)
                    assert (await look)["result"]["now"] == SEEN_LATER
                await ask(h, "Teddy, turn left and tell me what is there.", thinks_aloud)
                await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 8)
                assert said()[-1] == ("Turning left." if words_first else "Left it is.")
                assert not any("call" in s or "goes into" in s or "have turned" in s or "Still" in s for s in said())

            async def too_soon(e):
                await e.calls("act", move="wave_right")
                await e.calls("see", question="Who is there?")
                await e.speaks("Waving. I can only see somebody with a green hat.", 1.0)
            await ask(h, "Wave, and tell me who is there.", too_soon)
            await soon(lambda: said()[-1] == "Waving.", 5)
            await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 8)

            async def in_two_parts(e):
                await e.calls("see", question="What is there?")
                await e.speaks("I look.\n\nThere is a room, and in it there is a bear who has not looked yet.", 1.0)
            await ask(h, "And what is there now?", in_two_parts)
            await soon(lambda: said()[-1] == "I look.", 5)
            await soon(lambda: not h.hub.live.busy(), 8)

            for joke in "Why do bears turn round? Because they can.", (
                    "There was once a lighthouse keeper who had never looked at the sea, because he only worked at night."):
                async def tells(e):
                    await e.speaks("Turning again.", 0.5)
                    await e.calls("act", move="turn_left", count=90)
                    await e.calls("see", question="What is there?")
                    await e.speaks(joke, 1.0)
                await ask(h, "Turn left, tell me a joke, and then what you see.", tells)
                await soon(lambda: said()[-1] == joke, 5)
                await soon(lambda: not h.hub.live.busy() and not h.hub.live.talk.row[1], 8)
            sees.cancel()
    asyncio.run(run())


def test_hide_and_seek_is_counted_before_he_comes(house, monkeypatch):
    """He counted twice, or said "Ready or not, here I come" and stayed where he was. And at "look for me" he was sent to look
    for a thing, and did not see it (2027-01-01)."""
    came = []
    monkeypatch.setattr(BodyClient, "come", lambda body, **_: came.append(time.monotonic()) or {
        "there": True, "walked_cm": 42.0, "person": None, "why": None})

    async def run():
        async with house() as h:
            async def seeks(e, count="One. Two. Three. Ready or not, here I come.", **more):
                got = (await e.calls("act", move="walk_to_human", after=True, **more))["result"]
                await e.speaks(count, 2.0)
                return got

            async def comes(n):
                await soon(lambda: len(came) == n, 8)
                await soon(lambda: len(told("You stand in front of your human")) == n, 5)
                await soon(lambda: not h.hub.live.talk.row[1] and not h.hub.live.busy(), 5)

            def told(text):
                return [m for m in h.eleven.got if text in m.get("text", "")]
            got = await ask(h, "Teddy, count to three, and then find me.", seeks)
            assert got["doing"] == SAYING and got["now"] == SAY_IT and not came  # no word of it that he is still learning that
            await comes(1)
            assert came[0] > h.hub.audio.voice_until - 2.5
            count = "One. Two. Ready or not, I come."  # once more as the next step, 2 of 2 times, and he did it twice
            await ask(h, "Hide, and I hide, too. Count to two first, and then come.",
                      lambda e: seeks(e, count, then=[f"say {count}"]))
            await comes(2)
            assert not told("do the rest of what they asked you for")
            assert len(told("you have found them, and that is done")) == 1  # in front of them he called for the way once more

            # he counts, or says that he comes, and that was all: his body does it
            await ask(h, "Now count to four, and then look for me.", lambda e: e.speaks("One. Two. Three. Four.", 1.0))
            await comes(3)
            await ask(h, "Once more, only to three!", lambda e: e.speaks("One. Two, three. Ready or not, here I come.", 1.0))
            await comes(4)

            async def sets_out_early(e):  # the rest of it was taken for a second count, and not heard
                await e.speaks("One. Two. Three.", 1.0)
                got = (await e.calls("act", move="walk_to_human", after=True))["result"]
                assert got["doing"] == SAYING and got["now"] == SAY_IT
                await e.speaks("Four. Five. Six. Here I come.", 1.5)
            await ask(h, "Your turn. Count to six this time, and then come and find me.", sets_out_early)
            await comes(5)
            await soon(lambda: "Four. Five. Six. Here I come." in said())
            assert came[4] > h.hub.audio.voice_until - 2.5

            async def waves(e):
                await e.calls("act", move="wave")
                await e.speaks("Seven. Eight.", 0.5)
            await ask(h, "Close your eyes, count from seven to eight, and then search for us.", waves)
            await comes(6)
            await ask(h, "Count to three, please.", lambda e: e.speaks("One, two, three.", 1.0))
            await ask(h, "You will never find me!", lambda e: e.speaks("I have. Twice. And thrice makes three.", 0.5))
            # what else was to come after it he has to do himself
            await ask(h, "Count to two, and then clap.", lambda e: e.speaks("One. Two.", 0.5))
            await soon(lambda: told("They have heard you count. They had said: \"Count to two, and then clap.\""), 5)
            assert len(came) == 6 and len(told("They have heard you count")) == 1

            h.hub.live.talk.taught = {"find_thing": {"name": "find_thing", "says": 'Look for something: "find my keys".'}}
            for words, here in (("Close your eyes, count to eight, and then look for me.", True), ("Find us!", True),
                                ("Look for her and wave.", True), ("Look for her keys.", False), ("Find me a pen.", False)):
                looks = (await ask(h, words, lambda e: e.calls("see", eye="around")))["result"]
                assert looks["ok"] == here and here == ("find_thing" not in looks.get("why", "")), words
    asyncio.run(run())


def test_nobody_is_sought_before_he_has_counted(house, monkeypatch):
    """He set out after "I'll count, and then I'll come looking.", counted on his way, and came once more. Or he only turned
    half round, or looked for them while he counted (2027-01-01)."""
    came = []
    monkeypatch.setattr(BodyClient, "come", lambda body, **_: came.append(time.monotonic()) or {
        "there": True, "walked_cm": 42.0, "person": None, "why": None})

    async def run():
        async with house() as h:
            async def comes(n, quiet_for=2.0):
                await soon(lambda: len(came) == n, 12)
                assert came[-1] > h.hub.audio.voice_until - 2.5  # as soon as he has counted
                await soon(lambda: not h.hub.live.talk.row[1] and not h.hub.live.busy(), 5)
                await asyncio.sleep(quiet_for)
                assert len(came) == n

            async def says_it_first(e):
                await e.speaks("I'll count, and then I'll come looking for you.", 0.5)
                got = (await e.calls("act", move="walk_to_human", after=True))["result"]
                assert got["doing"] == SAYING and got["now"] == SAY_IT
                once_more = (await e.calls("act", move="walk_to_human"))["result"]
                assert once_more["doing"] == SAYING and once_more["then"] == ["walk_to_human"]
                await e.speaks("One. Two. Three. Here I come.", 2.0)
                assert not came
            await ask(h, "Teddy, you count to three, and then you come and find me.", says_it_first)
            await comes(1)

            async def turns(e):
                got = (await e.calls("act", move="turn_left", count=180))["result"]
                assert got["doing"] == SAYING and got["then"] == ["walk_to_human"]
                await e.speaks("One. Two. Four. Ready or not, here I come.", 2.0)
            await ask(h, "I hide once more. Count to four, and then look for me.", turns)
            await comes(2)

            async def looks(e):
                got = (await e.calls("see", eye="around", question="Where is my human?"))["result"]
                assert got["then"] == ["walk_to_human"]
                await e.speaks("My eyes are shut. One. Two. Five. Looking now.", 2.0)
            await ask(h, "Now close your eyes, count to five, and then look for me.", looks)
            await comes(3, 0)

            async def both(e):  # he had counted, asked his body for two things at once, and counted again
                await e.speaks("I have no eyelids. One. Two. Six. I am looking for you now.", 2.0)
                got = await asyncio.gather(e.calls("act", move="look_human"), e.calls("see", eye="around", question="Where?"))
                for its in (m["result"] for m in got):
                    assert its["then"] == ["walk_to_human"] and "say it now" not in its["now"] and "besides" not in its["now"]
                await e.speaks("I cannot close my eyes. One. Two. Six. Looking now.", 2.0)
            await ask(h, "Shut your eyes, count up to six, and then search for me.", both)
            await comes(4, 0)
            assert h.hub.live.talk.has_said.count("Six") == 1

            tale = "He counted to two, and he was not tired at all. Here I come!"
            await ask(h, "Tell me a story about a bear.", lambda e: e.speaks(tale, 0.5))
            await ask(h, "Turn around, count to six, and then find me.", lambda e: e.calls("act", move="turn_right", count=180))
            assert h.hub.live.talk.row[1].startswith("turning") and len(came) == 4  # that they have asked him for
    asyncio.run(run())


def test_he_comes_when_he_is_called_and_goes_back(house, monkeypatch):
    def walks(there, cm, why=None, seconds=1.0):
        def walk(body):
            time.sleep(seconds)
            return {"there": there, "walked_cm": cm, "person": None, "why": why}
        return walk

    async def run():
        async with house() as h:
            def told(text, kind="user_message"):
                return [m for m in h.eleven.got if text in m.get("text", "") and m["type"] == kind]

            async def asked(words, move, body, **more):
                monkeypatch.setattr(BodyClient, "come" if move == "walk_to_human" else "go_back", body)
                return (await ask(h, words, lambda e: e.calls("act", move=move, **more)))["result"]
            got = await asked("Teddy, come here.", "walk_to_human", walks(True, 42.0))
            assert got == {"ok": True, "doing": "walking to your human", "finished": False,
                           "now": STILL_LEARNING.format("to walk to your human")}
            h.hub.looks_up = False
            h.hub.look_up()  # somebody talks to him, but he looks at the floor before his feet
            assert not h.hub.looks_up and not told("You stand")
            await soon(lambda: told("You stand in front of your human now."), 5)

            far = "a black cable is right in front of me"
            await asked("Closer, and then bow.", "walk_to_human", walks(True, 0.0, seconds=0.5), then=["bow"])
            await soon(lambda: told("Your human is right in front of you already", "contextual_update"))
            await soon(lambda: h.hub.body_now().move == "bow")
            assert await asked("Come here.", "walk_to_human", walks(False, 0.0, far, 0)) == {
                "ok": False, "why": f"You have not walked to your human: a black cable is right in front of you. {OR_ACROSS}"}
            assert (await asked("Come here.", "walk_to_human", walks(False, 15.4, far, 0.5)))["ok"]
            await soon(lambda: told("You have walked 15 cm to your human and are not there yet: a black cable is right in "
                                    f"front of you. {ASK_AGAIN}."))

            await asked("Come here, and then bow.", "walk_to_human", walks(False, 5.0, "I was given something else to do"),
                        then=["bow"])
            monkeypatch.setattr(talk, "turned", lambda *_: (True, ""))
            got = (await ask(h, "No, more to the left.", lambda e: e.calls("act", move="turn_left")))["result"]
            assert got["then"] == ["walk_forward 4", "walk_to_human", "bow"]  # and not only the turn (2027-01-01)
            monkeypatch.setattr(BodyClient, "come", walks(True, 30.0))
            await soon(lambda: len(told("You stand in front of your human now.")) + len(
                told("You stand in front of your human now.", "contextual_update")) > 1, 12)
            await soon(lambda: not (h.hub.body_now().busy or h.hub.live.talk.row[1]), 8)

            assert (await asked("Go home.", "go_back", walks(True, 30.0)))["doing"] == "walking back to your place"
            await soon(lambda: told("You are back at your place."), 5)
            await asked("Go home.", "go_back", walks(True, 0.0, seconds=0.5))
            await soon(lambda: told("You are at your place already. From here you can walk again as far as your cable goes."))
            await asked("Go home.", "go_back", walks(False, 5.0, "I was given something else to do", 1.5))
            await ask(h, "Wave.", lambda e: e.calls("act", move="wave"))
            await soon(lambda: h.hub.body_now().move == "wave_right")
            await asyncio.sleep(1.5)
            assert not told("something else to do")  # he knows that
    asyncio.run(run())


def test_on_his_way_to_somebody_his_arms_and_his_head_are_still(house, monkeypatch):
    """Between two short walks he looks at the floor. A nod beside "Coming." had ended that."""
    monkeypatch.setattr("teddypi.voice.hands.CHANCE", (1.0,))  # small gestures whenever he says something
    played = []
    monkeypatch.setattr("teddypi.voice.hands.Hands._play", lambda self, name: played.append(name) or 0.3)
    monkeypatch.setattr(BodyClient, "come", lambda self: time.sleep(2.5) or {
        "there": True, "walked_cm": 30.0, "person": None, "why": None})

    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])
            h.teddy.d.touch.held = False

            async def comes(e):
                await e.calls("act", move="walk_to_human")
                await e.speaks("👍 I am on my way to you, slowly and with great care.", 2.0)
            await h.somebody_says("Teddy, come here.", comes)
            await soon(lambda: h.hub.audio.talking)
            assert h.hub.live.talk.turning
            await asyncio.sleep(1.5)
            assert h.hub.audio.talking and h.hub.live.talk.turning and not played
            await soon(lambda: not h.hub.live.talk.turning, 3)
            await h.somebody_says("Thank you.", lambda e: e.speaks("👍 You are welcome. It was not very far to go.", 2.0))
            await soon(lambda: "nod" in played)
    asyncio.run(run())


def test_after_a_move_that_went_wrong_he_does_the_next_one(house, monkeypatch):
    """Not when it would lead somewhere else from there, nor after a stop, nor when he could not get up."""
    def turn(body, deg):
        time.sleep(0.5)
        return {"turned_deg": 28.0, "why": "my cable is too short"}
    monkeypatch.setattr(BodyClient, "turn", turn)

    async def run():
        async with house() as h:
            perform, did, late = h.teddy.d.body.perform, [], [0.0]

            def too_hot(move, *a, **k):
                if move == "bow":
                    time.sleep(late[0])
                    raise ValueError("my left knee is too hot")
                did.append(move)
                return perform(move, *a, **k)
            monkeypatch.setattr(h.teddy.d.body, "perform", too_hot)

            async def news(text, move, *then, does=(), joke=""):
                async def begins(e):
                    await e.calls("act", move=move, then=list(then))
                    if joke:
                        await e.speaks(joke)
                h.eleven.got.clear()
                did.clear()
                await ask(h, "Teddy, do this, and then that.", begins)
                await soon(lambda: any(text in m.get("text", "") and m["type"] == "user_message" for m in h.eleven.got), 8)
                await soon(lambda: [m for m in did if m != "stand"] == list(does) and not h.hub.live.talk.row[1], 8)
                assert len([m for m in h.eleven.got if m["type"] == "user_message"]) == 1  # all of it at once
            rest = ". You have gone on with: {}.</senses>"
            cable = "28 degrees to the left: my cable is too short"
            hot = "bow: did not begin. my left knee is too hot"
            await news(f"{cable}. {hot}{rest.format('wave')}", "turn_left", "bow", "bow", "wave", does=["wave"])
            await news(cable + rest.format("wave, shrug"), "turn_left", "wave", "shrug", does=("wave", "shrug"))
            await news(cable + rest.format("wave").replace("</senses>", NOT_TWICE + "</senses>"), "turn_left", "wave",
                       does=["wave"],
                       joke="A robot goes to the doctor. The doctor finds a loose screw. The robot says thank you.")
            astray = ". So you have left out {}: from here it would lead somewhere else"
            await news(cable + ".</senses>", "turn_left")
            await news(cable + ". Then do the rest of what they asked you for: say something nice.</senses>", "turn_left",
                       "say something nice")
            await news(cable + astray.format("walk_forward 3") + ".</senses>", "turn_left", "walk_forward 3")

            # and then he does not walk by himself, whatever he calls it
            async def refused(e, **args):
                got = (await e.calls("act", **args))["result"]
                return not got["ok"] and "Do it only when your human asks for it again" in got["why"]
            assert await refused(h.eleven, move="walk_forward", count=3)
            assert await refused(h.eleven, move="turn_left", count=60)
            assert await refused(h.eleven, move="wave", then=["bow", "step right 2"])
            assert not await refused(h.eleven, move="wave")
            await h.hub.live.talk.tell("<senses>It is getting dark.</senses>")
            assert await refused(h.eleven, move="walk_forward", count=3)
            assert not await ask(h, "Then walk three steps.", partial(refused, move="walk_forward", count=3))

            # his cable is at its end already: that is the answer to the call
            with monkeypatch.context() as m:
                m.setattr(BodyClient, "turn", lambda body, deg: {"turned_deg": 0.0, "why": "my cable is too short"})
                got = await ask(h, "Turn left, wave and turn right.", lambda e: e.calls(
                    "act", move="turn_left", then=["wave", "turn_right"]))
                assert got["result"] == {
                    "ok": False, "why": "You have not turned: my cable is too short", "and_then":
                    "So you have left out turn_right: from here it would lead somewhere else. You have gone on with: wave."}
                await soon(lambda: did[-1:] == ["wave"])
            await news(cable + astray.format("walk_forward 3, turn_right 90") + rest.format("shrug"),
                       "turn_left", "walk_forward 3", "shrug", "turn_right 90", does=["shrug"])
            await news(hot + ".</senses>", "wave", "bow", does=["wave"])

            async def refuses(and_then):  # nor when his body gives up at once
                h.eleven.got.clear()
                got = await ask(h, "Bow, and then wave.", lambda e: e.calls("act", move="bow", then=["wave"]))
                assert got["result"] == {"ok": False, "why": "my left knee is too hot", "and_then": and_then}
                return got["result"]
            n = did.count("wave")
            same = await refuses("You have gone on with: wave.")
            await soon(lambda: did.count("wave") == n + 1)
            assert (await h.eleven.calls("act", move="bow", then=["wave"]))["result"] == same  # and he does not wave twice
            assert (await h.eleven.calls("act", move="wave"))["result"] | {"finished": True} == {
                "ok": True, "doing": "wave", "finished": True, "now": IF_SILENT[SAID]}  # when it is over, too
            await soon(lambda: not h.hub.live.talk.row[1], 8)
            assert did.count("wave") == n + 1
            await ask(h, "Wave once more.", lambda e: e.calls("act", move="wave"))
            await soon(lambda: did.count("wave") == n + 2)
            with monkeypatch.context() as m:
                now = BodyClient.now
                m.setattr(BodyClient, "now", lambda body: (s := now(body)) and replace(s, flags=s.flags | 4))  # he lies
                await refuses("What was to come after that you have not done: wave.")
            await asyncio.sleep(0.3)
            assert not any("too hot" in m.get("text", "") for m in h.eleven.got)
            late[0] = 0.3  # it had begun
            await news(hot.replace("did not begin", "failed") + rest.format("wave"), "bow", "wave", does=["wave"])
            h.eleven.got.clear()  # and the joke does not depend on his knee
            await ask(h, "Bow, and then tell me a joke.", lambda e: e.calls("act", move="bow"))
            await soon(lambda: any(f"too hot.{AND_THEN}</senses>" in m.get("text", "") for m in h.eleven.got), 8)
            await h.eleven.speaks("👋 The wave is done.")
            await soon(lambda: said()[-1:] == ["The wave is done."])
            assert not h.hub.live.talk.hands._chosen  # and his arm does not do it again
            h.hub.live.talk.row = (None, "dance_6", [])  # one he has made up: nobody tells him its number
            bus.publish("moved", {"job": 99, "move": "dance_6", "result": "failed", "error": "my right hip is too hot"})
            await soon(lambda: any("hip" in m.get("text", "") and m["type"] == "user_message" for m in h.eleven.got))

            h.eleven.got.clear()
            await ask(h, "Nod, and then wave.", lambda e: e.calls("act", move="nod", then=["wave"]))
            await asyncio.sleep(0.2)
            h.hub.stop_body("a shout", latch=False)
            await soon(lambda: not h.hub.live.talk.row[1])
            await asyncio.sleep(0.7)
            assert not any("have not done" in m.get("text", "") or "did not work" in m.get("text", "") for m in h.eleven.got)
    asyncio.run(run())


def test_he_looks_aside_and_turns_back(house, monkeypatch):
    asked, looked, faces, now, startled = [], [], [0.0], BodyClient.now, []

    def turn(body, deg):
        asked.append(round(deg))
        body.act("stand", wait=True)  # one of the moves it is made of
        if startled:  # by a shout: he gets half the way
            faces[0] += deg / 2
            return {"turned_deg": deg / 2, "why": startled.pop()}
        faces[0] += deg
        return {"turned_deg": deg, "why": None}
    monkeypatch.setattr(BodyClient, "turn", turn)
    monkeypatch.setattr(BodyClient, "now", lambda body: (s := now(body)) and replace(s, heading=faces[0]))
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda prompt, *_, **__: looked.append(prompt) or "Somebody waves.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def told(text, kind="user_message"):
                return [m for m in h.eleven.got if text in m.get("text", "") and m["type"] == kind]

            async def right(e):
                assert (await e.calls("see", eye="right", question="What is there?"))["result"] == {
                    "ok": True, "doing": "looking to your right", "finished": False, "then": ["turn_back"],
                    "now": IF_SILENT[SEEN_LATER]}
                assert not told("to your right")
            await h.somebody_says("What is on your right?", right)
            await soon(lambda: told("You have looked to your right. Somebody waves."), 8)
            assert "You have turned to your right" in looked[-1]
            await soon(lambda: told("You look ahead again.", "contextual_update"), 8)
            assert asked == [-40, 40] and not told("turn")  # the rest he has only been told so that he knows it

            async def left(e):
                assert (await e.calls("see", eye="left", question="And there?"))["result"]["ok"]
                await soon(lambda: asked[2:] == [40, -40], 8)
                startled.append("turn_right was cancelled")
            await h.somebody_says("And on your left?", left)
            await soon(lambda: told("You still look aside: turn_right was cancelled", "contextual_update"), 8)
            await h.somebody_says("And on your right?", lambda e: e.calls("see", eye="right", question="And there?"))
            await soon(lambda: len(told("You have looked to your right.")) == 2, 8)
            await soon(lambda: asked[4:] == [-60, 40])  # from where he was half turned back
            await soon(lambda: len(told("You look ahead again.", "contextual_update")) == 2, 8)

            async def stay(e):  # nobody has asked what is there
                assert (await e.calls("look", to="left"))["result"]["doing"] == "turning left"
                await soon(lambda: not h.hub.live.talk.turning, 8)
                assert (await e.calls("look", to="left"))["result"] == {"ok": True, "looking": "left"}
                assert (await e.calls("look", to="right"))["result"]["doing"] == "turning right"
                await soon(lambda: not h.hub.live.talk.turning, 8)
                assert (await e.calls("look", to="ahead"))["result"]["doing"] == "turning back"
            await h.somebody_says("Look left, look right and look ahead.", stay)
            await soon(lambda: asked[6:] == [40, -80, 40], 8)
            await soon(lambda: not h.hub.live.busy(), 8)

            async def and_then(e):  # what he is to do after it is no reason not to tell what is there
                assert (await e.calls("see", eye="left", question="What is there?"))["result"]["ok"]
                assert (await e.calls("act", move="bow", after=True))["result"]["then"] == ["turn_back", "bow"]
            seen = len(told("to your left"))
            await ask(h, "What is on your left? And then bow.", and_then)
            await soon(lambda: len(told("to your left")) == seen + 1, 8)
            await soon(lambda: h.hub.body_now().move == "bow", 8)
            await soon(lambda: not h.hub.live.busy() and not h.hub.body_now().busy, 8)

            async def overtaken(e):
                assert (await e.calls("see", eye="left", question="What is there?"))["result"]["ok"]
                await e.hears("No, bow.")
                assert (await e.calls("act", move="bow"))["result"]["doing"] == "bow"
            seen = len(told("to your left"))
            await h.somebody_says("What is on your left?", overtaken)
            await soon(lambda: h.hub.body_now().move == "bow", 8)
            await soon(lambda: not h.hub.live.busy(), 8)
            assert len(told("to your left")) == seen  # he did not get there
            sees.cancel()
    asyncio.run(run())


async def ask(h, text, then):
    """Says it, and waits until `then` has got all its answers, or raises what was wrong with them."""
    over = asyncio.get_running_loop().create_future()

    async def answer(e):
        try:
            over.set_result(await then(e))
        except BaseException as why:
            over.set_exception(why)
    await h.somebody_says(text, answer)
    return await asyncio.wait_for(over, 20)


@pytest.fixture
def neck(narrow, teddy, monkeypatch):
    """His neck turns to the side as well, and gets wherever it is sent. Where it went."""
    head, went = teddy.d.head, []

    def aim(pan, tilt, ms=400, cancelled=lambda: False, stays=False):
        head.neck.moving = True
        try:
            for _ in range(10):
                if cancelled():
                    return Look(pan=head.neck.angle["pan"], tilt=head.neck.angle["tilt"], why="stopped")
                time.sleep(0.03)
            pan, tilt = (max(RANGE[k][0], min(RANGE[k][1], v)) for k, v in (("pan", pan), ("tilt", tilt)))
            head.neck.angle, head.neck.command, head._sent = ({"pan": pan, "tilt": tilt} for _ in range(3))
            time.sleep(0.15)  # it comes to rest
            went.append((round(pan), round(tilt)))
            return Look(ok=True, pan=pan, tilt=tilt, seen=True)
        finally:
            head.neck.moving = False
    head.goal, head.neck.command, head._sent = ({"pan": 0.0, "tilt": 0.0} for _ in range(3))
    head.pan_ok, head.neck.off = True, {}
    head.neck.range["pan"] = RANGE["pan"]
    monkeypatch.setattr(head.neck, "aim", aim)
    return went


def test_he_knows_how_far_his_head_goes(house, neck, monkeypatch):
    async def run():
        async with house() as h:
            def told(text):
                return [m for m in h.eleven.got if text in m.get("text", "")]

            async def is_over(timeout):  # between two moves of a row there is nothing in it for a moment
                await soon(lambda: not h.hub.live.talk.row[1] and not h.hub.body_now().busy, timeout)

            async def look(e, there=None, **args):
                got = (await e.calls("look", **args))["result"]
                if there:
                    assert got["ok"] and not got["finished"], got
                    await soon(lambda: neck[-1:] == [there] and not h.hub.live.talk.turning)
                return got.get("how_far") or got.get("why") or got["doing"]

            async def left(e):
                assert await look(e, (10, 30), to="left", further=10) == (  # up at whoever talks
                    "10 of the 20 degrees that your neck goes to the left")
            await ask(h, "Teddy, look to your left.", left)

            async def a_little_more(e):
                end = "20 degrees to the left, as far as your neck is set to go"
                assert await look(e, (20, 30), further=15) == end  # what goes without saying he may leave out
                went = list(neck)
                for more in ({"further": 5}, {}):
                    assert await look(e, to="left", **more) == f"your head is there already: {end}"
                assert (await e.calls("act", move="look_left"))["result"]["ok"] is False and neck == went
                assert await look(e, (15, 30), to="right", further=5) == (
                    "15 degrees to the left")
                up = round(RANGE["tilt"][1])
                assert await look(e, (15, up), to="up") == f"{up} degrees up, as far as your neck is set to go"
                assert await look(e, (0, 0), to="ahead") == "looking ahead"
            await ask(h, "A little more.", a_little_more)
            assert not told("Your head")  # he knows it by the answers

            async def row(e):  # each one when the one before it is over
                await e.calls("act", then=["look_left", "look_right 10", "nod", "wave"])
            await ask(h, "Look left, a bit to the right, nod and wave.", row)
            await soon(lambda: h.hub.body_now().move == "wave_right", 8)
            assert neck[-2:] == [(20, 0), (10, 0)]

            await is_over(8)

            async def calls(e):  # the same as calls of their own, which some models make of it
                assert (await e.calls("look", to="left"))["result"]["ok"]
                assert (await e.calls("look", to="right"))["result"]["then"] == ["look_right"]
                assert (await e.calls("look", to="left", further=5))["result"]["then"] == ["look_right", "look_left 5"]
                got = (await e.calls("act", move="nod", then=["look up", "turn left by 90", "moonwalk"]))["result"]
                assert got["why"] == "no such move: moonwalk"
                got = (await e.calls("act", move="wave", then=["look up"]))["result"]
                assert got["then"] == ["look_right", "look_left 5", "wave", "look_up"] and got["doing"].endswith("the left")
            await ask(h, "Look left, then right, then a little to the left, and then wave and look up.", calls)
            await soon(lambda: neck[-1] == (-15, 30), 12)
            assert neck[-4:] == [(20, 0), (-20, 0), (-15, 0), (-15, 30)]
            await is_over(5)  # also a look at the end of a row is over at some time

            async def beside(e):
                await e.calls("act", move="bow", then=["salute_left"])
                await soon(lambda: h.hub.body_now().move == "bow")
                assert (await e.calls("look", to="down"))["result"]["how_far"] == (
                    "45 of the 55 degrees that your neck goes down")
                assert h.hub.live.talk.row[1:] == ("bow", ["salute_left"])
            await ask(h, "Bow, then salute, and look down.", beside)
            await soon(lambda: h.hub.body_now().move == "salute_left", 12)
            assert neck[-1] == (-15, -45)
            await is_over(8)

            async def nods(e):  # its end is told by nobody, and what comes after it waited for ever
                assert (await e.calls("act", move="nod"))["result"]["doing"] == "nodding"
                assert (await e.calls("look", to="ahead"))["result"]["then"] == ["look_ahead"]
                assert (await e.calls("act", move="bow"))["result"]["then"] == ["look_ahead", "bow"]
            await ask(h, "Nod, look straight ahead, and then bow.", nods)
            await soon(lambda: h.hub.body_now().move == "bow", 8)
            assert neck[-1] == (0, 0)
            nodded, body = [], h.hub.live.talk.body
            act = body.act
            monkeypatch.setattr(body, "act", lambda *a, **how: nodded.append(a[0]) or act(*a, **how))
            await ask(h, "And nod three times.", lambda e: e.calls("act", move="nod", count=3))
            assert h.hub.live.talk.row[1:] == ("bow", [])  # beside it
            await soon(lambda: not h.hub.live.busy() and not h.hub.body_now().busy, 12)
            assert nodded == ["nod"] * 3

            h.teddy.d.head.neck.aim = lambda *_, **__: Look(why="I can't watch my neck now")
            async def refused(e):
                await e.calls("act", move="bow")
                await soon(lambda: h.hub.body_now().move == "bow")
                assert (await e.calls("look", to="ahead"))["result"] == {
                    "ok": False, "why": "Your head did not get there: I can't watch my neck now"}
                assert h.hub.live.talk.row[1] == "bow"
            await ask(h, "Bow and look ahead.", refused)
    asyncio.run(run())


def test_only_the_end_of_this_look_counts(house, neck):
    """Each turn to somebody ends with a look of its own, in which his eyes stayed on them."""
    async def run():
        async with house() as h:
            await ask(h, "Hello, Teddy.", lambda e: e.speaks("Hello.", 0.3))
            head = h.teddy.d.head
            for pan, stopped in ((15, False), (-15, True)):
                looks = asyncio.create_task(asyncio.to_thread(h.hub.live.talk._head_goes, pan, None))
                await soon(lambda: head.neck.moving)
                bus.publish("looked", {"ok": True, "why": "", "wish": head.wishes - 1})
                if stopped:
                    head.overrule()
                assert await looks == (not stopped, "") and neck[-1][0] == 15
    asyncio.run(run())


def test_he_looks_exactly_as_far_as_they_say(house, neck, monkeypatch):
    """Somebody lets his neck go further and wants to see it. He looked 30 degrees, and they believed that nothing had changed
    (2026-12-28)."""
    def lets(deg):
        monkeypatch.setitem(RANGE, "pan", (-deg, deg))

    async def run():
        async with house() as h:
            def goes(deg):
                lets(deg)
                h.teddy.d.head.neck.range = dict(RANGE)
            goes(60)

            async def look(words, there=None, tool="look", **args):
                got = (await ask(h, words, lambda e: e.calls(tool, **args)))["result"]
                if there is not None:
                    await soon(lambda: neck[-1:] and neck[-1][0] == there and not h.hub.live.talk.turning)
                return got
            got = await look("Look forty degrees to the right.", -40, to="right")
            assert got["how_far"] == "40 of the 60 degrees that your neck goes to the right"
            await look("Ten degrees more.", -50, to="right", degrees=10)
            got = await look("And now as far as you can.", -60, to="right", further=5)
            assert got["how_far"] == "60 degrees to the right, as far as your neck is set to go"
            assert "settings" not in got["now"] and 'about "neck sideways" and to "75"' in got["if_they_want_it_further"]
            got = await look("Can you turn it further?", to="right", further=10)
            assert not got["ok"] and got["why"].startswith(THERE) and 'about "neck sideways" and to "70"' in got["now"]
            assert (await look("How far is your head turned?", tool="feel"))["your_head"].startswith("60 degrees to the right")
            await look("That was only sixty degrees to the right. Look a little to the left.", -50, to="left", further=10)
            got = await look("Look 75 degrees to the left.", 60, to="left", degrees=75)
            assert 'and to "75"' in got["now"] and got["how_far"].startswith("60 degrees to the left")
            await look("Look twenty degrees to the left and then to the right.", -35, "act", move="look_left", count=20,
                       then=["look_right 35"])
            assert neck[-2][0] == 20
            monkeypatch.setattr(talk.overlay, "changed_at", lambda path: 1.0 if path == "motion.neck:RANGE" else 0.0)
            await look("Look to the right.", -60, to="right")  # they want to see what they have set

            def change(name, to, why, by, default):
                goes(float(to))
                return {"ok": True, "name": name, "was": 60, "is": int(to), "unit": "degrees", "show": "look_left"}
            monkeypatch.setattr(talk, "settings", SimpleNamespace(
                change=change, spoken=settings.spoken, AS_MADE=settings.AS_MADE, find=lambda words: [
                    {"name": "neck sideways", "value": 60, "unit": "degrees", "says": "How far his head turns."}]))
            for deg in (70, 40):  # to the side to which he has just looked, also when that is less than now
                got = await look(f"Let it go to {deg}.", -deg, "settings", about="neck sideways", to=str(deg))
                assert got["you_show_it"] == (
                    f"turning your head to the right, {deg} degrees to the right, as far as your neck is set to go")
            got = await look("Turn it quicker.", 0, "settings", about="neck sideways", to="40")
            assert got["you_show_it"] == "looking ahead"  # he is there already
            await look("Ten degrees further, and show me on the left.", 50, "settings", about="neck sideways", to="50")
            await look("Make it forty.", 40, "settings", about="neck sideways", to="40")
            for name, args in (("settings", {"about": "neck sideways", "to": "50"}), ("build", {"what": "a song"})):
                got = await look("Set it to f-", tool=name, **args)
                assert not got["ok"] and "`skip_turn`" in got["now"]
            assert RANGE["pan"] == (-40, 40)
    asyncio.run(run())


def test_a_neck_that_does_not_turn_shows_no_limit(house, monkeypatch):
    """Its turn to the side was switched off when somebody set how far it goes. To show that he turned all of himself, and only
    the end of his cable stopped him (2027-01-01)."""
    monkeypatch.setattr(talk, "settings", SimpleNamespace(
        change=lambda name, to, why, by, default: {
            "ok": True, "name": name, "was": 80, "is": int(to), "unit": "degrees", "show": "look_left"},
        spoken=settings.spoken, AS_MADE=settings.AS_MADE, find=lambda words: [
            {"name": "neck sideways", "value": 80, "unit": "degrees", "says": "How far his head turns."}]))
    turns = []
    monkeypatch.setattr(talk, "turned", lambda body, move, deg, *_: turns.append((move, deg)) or (True, ""))

    async def run():
        async with house() as h:
            got = (await ask(h, "Set the limit of your neck to fifty.", lambda e: e.calls(
                "settings", about="neck sideways", to="50")))["result"]
            assert got["neck sideways"] == "50 degrees" and "you_show_it" not in got and not turns
            assert got["you_cannot_show_it"] == "your neck does not turn there just now: switched off"
            await ask(h, "Look left, as far as you can.", lambda e: e.calls("look", to="left", degrees=90))
            await soon(lambda: turns)
            assert turns == [("turn_left", 90)]
    asyncio.run(run())


def test_which_of_his_changes_undo_that_is_about(monkeypatch):
    noon = time.mktime((2027, 1, 1, 12, 0, 0, 0, 0, -1))
    log = [{"name": name, "t": noon - ago, "why": why} for name, ago, why in (  # the newest first
        ("neck down (degrees)", 100, "Move your head less."), ("neck up (degrees)", 101, "Move your head less."),
        ("usual wave", 600, "Use the small one."), ("neck sideways (degrees)", 3000, "Fifty."), ("volume", 86400, "Louder."))]
    monkeypatch.setattr(talk.time, "localtime", lambda *_: time.struct_time((2027, 1, 1, 12, 0, 0, 4, 1, 0)))
    monkeypatch.setattr(talk.settings, "lately", lambda n: log)
    down, up, wave, side, _ = (e["name"] for e in log)
    for asks, about, done, back in (
            ("All right, undo that.", "", None, [down, up]), ("Undo that.", "", {down, up}, []),
            ("Undo what you have changed today.", "", None, [down, up, wave, side]), ("Undo both.", "", None, [down, up]),
            ("Take back the wave.", wave, None, [wave]),
            ("That's all I wanted. Undo it.", "", None, [down, up]), ("Undo the last three.", "", None, [down, up, wave]),
            ("Undo everything you've changed about your neck.", side, None, [down, up, side]),
            ("Undo everything.", wave, {down}, [up, wave, side])):
        assert Talk._to_take_back(SimpleNamespace(request=asks), about, done) == back, asks


def test_what_he_has_changed_today_he_takes_back_at_once(house):
    """It was only the last of two changes, and he did not say that the other one had stayed (2027-01-01)."""
    async def run():
        async with house() as h:
            async def sets(text, **args):
                return (await ask(h, text, lambda e: e.calls("settings", **args)))["result"]
            await sets("Use your small wave from now on.", about="usual wave", to="wave_small")
            await sets("Turn your head by fifty degrees at most.", about="neck sideways (degrees)", to="50")
            assert usual.of("wave") == "wave_small"
            got, again = await ask(h, "Undo what you have changed today.", lambda e: asyncio.gather(*(
                e.calls("settings", undo=True) for _ in range(2))))
            got, again = sorted((got["result"], again["result"]), key=len, reverse=True)
            assert (got["neck sideways"], got["it_was"]) == ("80 degrees", "50 degrees") and again["now"] == TAKEN_BACK
            assert got["also_taken_back"] == {"usual wave": "wave_right"} and usual.stands_for("wave") == "wave_right"
            # three limits at once are one wish
            limits = [("neck sideways", 60), ("neck up", 20), ("neck down", 30)]
            await ask(h, "Move your head less.", lambda e: asyncio.gather(*(
                e.calls("settings", about=name, to=str(to)) for name, to in limits)))
            await sets("And take the small wave.", about="usual wave", to="wave_small")
            got = await sets("The wave was better before. Take it back.", about="usual wave", undo=True)
            assert got["usual wave"] == "wave_right" and "also_taken_back" not in got
            got = await sets("Take that back, too.", undo=True)
            assert len(got["also_taken_back"]) == 2 and not [e for e in settings.lately(9) if not e.get("undone")]
            assert "nothing to take back" in (await sets("Undo that.", undo=True))["why"]
    asyncio.run(run())


def test_what_he_sets_stays_and_can_become_his_default(house, monkeypatch):
    """"Make it permanent" sent him into his workshop, and so did "make 80 degrees your default", for 18 minutes."""
    for words in ("Make that your default.", "Set the default to sixty.", "Can you make that the default?",
                  "Put that in your code.", "I want that to be your default.", "Go to sixty, and make that your default.",
                  "By default it should be sixty."):
        assert AS_DEFAULT.search(words), words
    for words in ("Go back to your default.", "Set it to the default.", "Make it the default again.", "What is your default?",
                  "Use the default.", "Show me your code.", "Set it to sixty for good."):
        assert not AS_DEFAULT.search(words), words
    for words in ("Make it permanent.", "Keep it that way.", "I want it to stay like that.", "Does it stay when you are off?"):
        assert KEEP_IT.search(words), words
    for words in ("Keep going.", "Stay there.", "Set it to sixty."):
        assert not KEEP_IT.search(words), words
    changed, built, now = [], [], {"neck sideways": 60, "usual wave": "wave_both"}

    def change(name, to, why, by, default):
        was, now[name] = now[name], int(to) if name == "neck sideways" else to
        changed.append((name, now[name], default))
        return {"ok": True, "name": name, "was": was, "is": now[name]} | (
            {"default": "It goes into my code."} if default else {})
    monkeypatch.setattr(talk, "settings", SimpleNamespace(
        change=change, spoken=settings.spoken, AS_MADE=settings.AS_MADE,
        find=lambda words: [{"name": k, "value": v, "says": "So far."} for k, v in now.items() if k == words.lower()]))
    monkeypatch.setattr(talk, "workshop", SimpleNamespace(
        start=lambda *given: built.append(given) or {"name": "it", "says": "I am on it."}, keep=lambda: built.append("keep")))

    async def run():
        async with house() as h:
            async def asks(words, tool="settings", **args):
                return (await ask(h, words, lambda e: e.calls(tool, **args)))["result"]
            await h.somebody_says("Nobody in particular.", lambda e: e.speaks("No.", 0.3))
            await soon(lambda: "No." in said())
            got = await asks("Let your neck go to seventy.", about="neck sideways", to="70")
            assert got["now"] == NOW_SET and changed == [("neck sideways", 70, False)]
            for words, tool, args in (
                    ("Make it permanent.", "settings", {"about": "neck sideways"}),
                    ("Make it permanent.", "settings", {"about": "neck sideways", "to": "70"}),
                    ("Keep it like that.", "build", {"about_it": "keep"}),
                    ("Is that permanent?", "settings", {"about": "neck sideways", "default": True})):
                assert (await asks(words, tool, **args))["now"] == STAYS, words
            assert not built and all(c == ("neck sideways", 70, False) for c in changed)
            for words, tool, args in (
                    ("Make that your default.", "settings", {"about": "neck sideways", "default": True}),
                    ("Make that your default.", "settings", {"to": "default"}),
                    ("Make that your default.", "build", {"what": "70 degrees are the default."}),
                    ("Make it permanent.", "build", {"what": "The neck limit is permanent."}),
                    ("Can you make that permanent?", "settings", {"about": "neck sideways", "default": True})):
                got = await asks(words, tool, **args)
                assert got["now"] == MADE_SO and got["about_your_default"] == "It goes into my code.", words
                assert changed.pop() == ("neck sideways", 70, True)
            await asks("Make sixty-five your default.", about="neck sideways", to="default", default=True)
            assert changed.pop() == ("neck sideways", 65, True)
            for words, lasts in (("Always go up to seventy.", True), ("Go up to seventy.", False)):
                await asks(words, about="neck sideways", to="70", default=True)
                assert changed.pop() == ("neck sideways", 70, lasts), words
            await asks("Go back to your default.", about="neck sideways", to="50")
            assert changed.pop() == ("neck sideways", 50, False)
            monkeypatch.setattr(h.hub.live.talk, "_lately", lambda move: ("wave_left", ""))
            got = await asks("Make that your default wave.", about="usual wave", to="default", default=True)
            assert changed.pop() == ("usual wave", "wave_left", False) and got["now"] == NOW_SET
            await asks("Build me a kite that stays up forever, so that I can keep it in the garden.", "build", what="a kite")
            assert len(built) == 1  # that is no word about a setting
            assert (await asks("Make it permanent.", "build", what="the kite")) == {
                "ok": True, "says": "I am on it.", "now": BUILDS}
    asyncio.run(run())


def test_further_than_his_neck_is_set_to_go_is_for_him_to_change(house, neck, monkeypatch):
    """"Can you turn it further than that?" was a no, a question for his deeper mind, or back to how he was made, 7 of 9 times
    (2026-12-28)."""
    changed, rows = [], [
        {"name": "neck sideways", "value": 40, "unit": "degrees", "says": "How far his head turns."},
        {"name": "neck speed", "value": 15, "unit": "milliseconds", "says": "How long it takes for a degree. Less is quicker."}]

    def change(name, to, why, by, default):
        changed.append((name, to))
        return {"ok": True, "name": name, "was": 15, "is": to, "unit": "milliseconds"}
    monkeypatch.setattr(talk, "settings", SimpleNamespace(change=change, spoken=settings.spoken, AS_MADE=settings.AS_MADE,
                                                          find=lambda words: [s for s in rows if s["name"] == words]))
    monkeypatch.setitem(RANGE, "pan", (-40, 40))

    async def run():
        async with house() as h:
            h.teddy.d.head.neck.range = dict(RANGE)

            def told():
                return [m for m in h.eleven.got if m.get("text", "").startswith("<senses>They want it further")]

            async def asks(words, tool, **args):
                return (await ask(h, words, lambda e: e.calls(tool, **args)))["result"]
            await ask(h, "How warm are you?", lambda e: e.speaks("Warm enough.", 0.3))
            await ask(h, "Can you go any further?", lambda e: e.speaks("Further than what?", 0.3))
            await asyncio.sleep(1)
            assert not told()  # he has not been at its end
            await asks("Look all the way to the right.", "look", to="right", degrees=90)
            await soon(lambda: neck[-1:] and neck[-1][0] == -40 and not h.hub.live.talk.turning)
            for tool, args in (("think", {"task": "How far does my neck go?"}), ("settings", {"about": "neck sideways"}),
                               ("settings", {"about": "neck sideways", "to": "default"})):
                got = await asks("Can you turn it further than that?", tool, **args)
                assert 'call `settings` now, with about "neck sideways" and to "55"' in got["now"], got
            await ask(h, "Can't you go further?", lambda e: e.speaks("Not as it is set.", 0.3))
            assert 'to "55"' in (await soon(told))[0]["text"]
            await asks("Look all the way to the left.", "look", to="left", degrees=90)
            await ask(h, "Tell me a story.", lambda e: e.speaks("Once there was a bear.", 0.3))
            await ask(h, "More!", lambda e: e.speaks("He could not whistle.", 0.3))
            await asyncio.sleep(1)
            assert not told()[1:]  # more of the story
            assert not changed
            await asks("Then make it fifty.", "settings", about="neck sideways", to="50")
            for words, to, ms in (
                    ("Turn your head quicker.", "150", 11), ("Not so fast.", "default", 21), ("Even faster!", "5", 11),
                    ("Ten milliseconds, that is quicker.", "10", "10"), ("Quicker, ten of them.", "100", 11),
                    ("As fast as before.", "15", "15"), ("Do that in one go.", "9", "9")):
                await asks(words, "settings", about="neck speed", to=to)
                assert changed[-1] == ("neck speed", ms), words
            assert changed[0] == ("neck sideways", "50")
    asyncio.run(run())


@pytest.mark.parametrize("words, back", [
    ("Can you turn it further than that?", 3), ("Go further.", 3), ("More!", 1), ("A tiny bit more", 1),
    ("Look a bit more to the left.", 3), ("Turn your head more than that.", 3), ("How much further can you go?", 0),
    ("Why can't you go further?", 0), ("Can you walk further than that?", 0), ("Go and get some more.", 0),
    ("Tell me more about it.", 0), ("Is there more?", 0)])
def test_whether_that_is_about_the_end_of_his_neck(words, back):
    assert further(words) == back


def test_to_look_aside_he_turns_his_head_alone(house, neck, monkeypatch):
    looked = []

    def look(prompt, images, **_):
        looked.append((prompt, cv2.imdecode(np.frombuffer(images[0], np.uint8), 1).shape[1]))
        return "A lamp."
    monkeypatch.setattr("teddypi.voice.talk.models.ask", look)
    monkeypatch.setattr(BodyClient, "turn", lambda *_: pytest.fail("all of him turned"))

    async def run():
        async with house() as h:
            sees, h.hub.looks_up = asyncio.create_task(camera()), True
            for side, other, wide in (("left", "right", 504), ("right", "left", 440)):
                async def aside(e, side=side):
                    got = (await e.calls("see", eye=side, question="What is there?"))["result"]
                    assert got["doing"] == f"looking to your {side}" and got["then"] == ["turn_back"]
                await ask(h, f"What is on your {side}?", aside)
                await soon(lambda: any(f"You have looked to your {side}. A lamp." in m.get("text", "") for m in h.eleven.got), 8)
                await soon(lambda: neck[-1][0] == 0)
                assert neck[-2][0] == (16 if side == "left" else -16)
                prompt, width = looked[-1]
                assert f"its {other} edge is straight ahead of you" in prompt and abs(width - wide) < 3
            sees.cancel()
    asyncio.run(run())


def test_asked_to_look_at_somebody_his_head_finds_them(house, neck, monkeypatch):
    there = []  # who is in the next pictures

    def look(jpeg):
        return Percept([{"facing": facing, "x": x, "distance_m": 2.0, "gesture": "none"} for x, facing in there.pop(0)], "")
    monkeypatch.setattr("teddypi.voice.talk.sight.look", look)
    monkeypatch.setattr(BodyClient, "turn", lambda *_: pytest.fail("all of him turned"))

    async def run():
        async with house() as h:
            sees, h.hub.looks_up = asyncio.create_task(camera()), True

            async def look_at_me(e):
                assert (await e.calls("look", to="human"))["result"]["doing"] == "looking for your human, not found yet"

            async def at_me(*pictures) -> str:
                """What he notices, asked to look at them."""
                there[:] = pictures
                before = len(h.eleven.got)
                await ask(h, "Teddy, look at me.", look_at_me)
                got = await soon(lambda: [m["text"] for m in h.eleven.got[before:] if "<senses>You" in m.get("text", "")], 8)
                return got[0].removeprefix("<senses>").removesuffix("</senses>")
            now = "You look at your human now."
            assert await at_me([(0.9, False), (0.53, True)]) == now  # the one who looks at him
            assert abs(neck[-1][0]) < 3
            assert await at_me([], [], [(0.35, True)]) == now  # on his right
            assert [round(pan) for pan, _ in neck[-3:-1]] == [16, -16] and -12 < neck[-1][0] < 0
            # where he has seen them last he looks first
            assert "further than your neck goes" in await at_me([], [(0.98, True)]) and neck[-1][0] == -20
            assert await at_me([], [], []) == ("You have looked ahead, left and right for your human, and nobody is there.")
            assert neck[-1][0] == 0

            async def and_a_joke(e):
                await e.calls("look", to="human")
                await e.speaks("A joke. A robot goes to the doctor. The doctor finds a loose screw. The robot says thank you.")
            there[:] = [[(0.5, True)]]
            await ask(h, "Look at me, and tell me a joke.", and_a_joke)
            await soon(lambda: h.eleven.got[-1].get("text") == f"<senses>{now}</senses>", 8)
            assert h.eleven.got[-1]["type"] == "contextual_update"  # else he tells another one

            async def and_wave(e):
                await e.calls("act", move="look_human", then=["wave"])
            there[:] = [[(0.5, True)]]
            await ask(h, "Look at me and wave.", and_wave)
            await soon(lambda: h.hub.body_now().move == "wave_right", 8)
            sees.cancel()
    asyncio.run(run())


def test_he_knows_what_he_hangs_on(house, monkeypatch):
    up = {"wlan0": "5"}
    monkeypatch.setattr("teddypi.voice.talk.ports", lambda: up)

    async def run():
        async with house() as h:
            async def feel(e):
                assert (await e.calls("feel"))["result"]["internet"].startswith("over Wi-Fi. It works")
                up["eth0"] = "7"
                assert (await e.calls("feel"))["result"]["internet"].startswith("over Wi-Fi and a network cable.")
            await ask(h, "Teddy, are you on the cable?", feel)
    asyncio.run(run())


def test_what_he_is_at_he_does_not_begin_again(house):
    async def run():
        async with house() as h:
            async def twice(e):
                first = (await e.calls("act", move="bow"))["result"]
                assert first["ok"] and not first["finished"]
                assert (await e.calls("act", move="bow"))["result"] == first  # before anybody has said a word
                assert (await e.calls("act", move="bow"))["result"] == first | {"finished": True}  # not a third time
                await soon(lambda: not h.hub.body_now().busy, 8)
                await soon(lambda: not h.hub.live.talk.row[1])
                assert (await e.calls("act", move="bow"))["result"]["job"] != first["job"]
            await h.somebody_says("Teddy, bow.", twice)
            await soon(lambda: h.teddy.d.latest and h.teddy.d.latest.skill == "bow" and len(h.eleven.got) > 3, 8)
            again = (await h.eleven.calls("act", move="bow"))["result"]
            await h.somebody_says("And again.")
            await soon(lambda: memory().events(("heard",))[-1]["text"] == "And again.")
            assert (await h.eleven.calls("act", move="bow"))["result"]["job"] != again["job"]  # now somebody has asked
    asyncio.run(run())


def test_who_asks_again_and_again_waits_until_it_is_over(house, monkeypatch):
    """A small model asked three times a second, up to 150 times, and said meanwhile that he could not sit down."""
    questions = []
    monkeypatch.setattr("teddypi.voice.talk.models.ask",
                        lambda prompt, *_, **__: questions.append(prompt) or time.sleep(0.5) or "A bookshelf.")

    async def run():
        async with house() as h:
            sees, held = asyncio.create_task(camera()), []

            def told(text):
                return [i for i, m in enumerate(h.eleven.got) if text in m.get("text", "") and m["type"] == "user_message"]

            async def asks_again(e, move, then=()):
                got = (await e.calls("act", move=move, then=list(then)))["result"]
                await e.speaks(f"One {move}.", 0.3)
                held.append(asyncio.create_task(e.calls("act", move=move, then=list(then), timeout=12)))
                await soon(lambda: h.hub.live.talk.owed)
                await asyncio.sleep(0.3)
                assert h.hub.live.talk.row[1] == move and not held[-1].done()
                return got

            async def bows(e):
                got = await asks_again(e, "bow")
                assert got["now"] == IF_SILENT[SAID]  # by then he has said a word
                assert (await held[-1])["result"] == got | {"finished": True, "now": SAID} and not h.hub.live.talk.row[1]
            await ask(h, "Teddy, bow.", bows)

            await ask(h, "Now bow, wave and bow again.", lambda e: asks_again(e, "bow", ["wave_right", "bow"]))
            got = (await ask(h, "How are you?", lambda e: held[-1]))["result"]  # there is something else to answer
            assert not got["finished"] and h.hub.live.talk.row[1]
            await soon(lambda: not h.hub.live.talk.row[1], 12)

            async def looks(e):
                await e.calls("see", question="Who is there?")
                await e.speaks("Let me look.", 0.2)
                await e.calls("see", question="And what do they hold?")
                at, = await soon(lambda: told("You have looked. A bookshelf."))
                assert e.got[at - 1]["type"] == "client_tool_result"  # first the answer, and then what he sees
            await ask(h, "Who is there, and what do they hold?", looks)
            assert len(questions) == 1  # one look

            async def fails(e):
                await asks_again(e, "wave_right")
                job = h.hub.live.talk.row[0]
                bus.publish("moved", {"job": job, "move": "wave_right", "result": "failed", "error": "too hot"})
                assert not (await held[-1])["result"]["finished"]  # nobody tells him that it is done
                await soon(lambda: told("too hot"))
            await ask(h, "And wave.", fails)
            sees.cancel()
    asyncio.run(run())


def test_he_finds_out_how_far_his_head_goes(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.talk.NECK_REST_S", 0.3)

    async def run():
        async with house() as h:
            async def tries(e, why=""):
                def explore(side):
                    sides.append(side)
                    time.sleep(0.2)
                    bus.publish("looked", {"ok": True, "why": "", "pan": 1.0})  # the look before it
                    bus.publish("looked", {"explored": side, "ok": not why, "why": why, "pan": 27.4 if side == "left" else -24.0})
                sides.clear()
                h.hub.live.talk.body.explore_neck = explore
                got = (await e.calls("act", move="test_neck", then=["wave"]))["result"]
                assert not got["finished"] and got["then"] == ["wave"]

            async def told(text):
                await soon(lambda: any(text in m.get("text", "") for m in h.eleven.got))
            sides = []
            await h.somebody_says("Test how far your head goes, and wave.", tries)
            await told("how far your head goes: 27 degrees to the left and 24 degrees to the right.")
            assert sides == ["left", "right"]
            await soon(lambda: h.hub.body_now().move == "wave_right" and h.hub.body_now().busy)
            await ask(h, "Once more.", lambda e: tries(e, "I see too little to try how far my neck goes"))
            await told("You could not find out how far your head goes to the left: I see too little")
            assert sides == ["left"]
            monkeypatch.setattr("teddypi.voice.talk.NECK_REST_S", 2)
            h.eleven.got.clear()
            await ask(h, "Again.", tries)
            await ask(h, "Stop.", lambda e: e.calls("stop"))
            await asyncio.sleep(2)
            assert sides == ["left"] and not any("how far your head goes" in m.get("text", "") for m in h.eleven.got)
    asyncio.run(run())


def test_his_neck_is_free_when_his_human_says_so(house):
    """Never by his own idea, and "look up" alone is no such word."""
    async def run():
        async with house() as h:
            def tried():
                asked.append(1)
                bus.publish("looked", {"ok": True, "why": "", "pan": 0.0})  # the look before it
                bus.publish("looked", {"ok": not still, "why": still, "freed": [] if still else ["tilt"]})
                if not still:
                    locked.clear()
                return ["tilt"]
            asked, still, locked = [], "tilt is locked: it did not follow", h.teddy.d.head.neck.locked
            h.teddy.d.head.neck.lock("tilt", "it did not follow")

            async def up(e):
                h.hub.live.talk.body.free_neck = tried
                got = (await e.calls("look", to="up"))["result"]
                assert not got["ok"] and "tell you that it is free" in got["why"] and "it did not follow" in got["why"]
                got = (await e.calls("act", move="free_neck"))["result"]
                assert not got["ok"] and "nobody has told you" in got["why"] and not asked

            async def free(e):
                return (await e.calls("act", move="free_neck", then=["look_up"]))["result"]
            await h.somebody_says("Hello, Teddy.")
            await soon(lambda: memory().events(("heard",)))
            await ask(h, "Look up.", up)
            got = await ask(h, "I have looked at your neck, and it is free.", free)
            assert asked == [1] and not got["ok"] and "still locked: tilt is locked" in got["why"]
            still = ""
            assert (await ask(h, "Now it is free.", free))["then"] == ["look_up"]
            await soon(lambda: h.teddy.d.head.goal["tilt"] > 0)
            assert asked == [1, 1] and "tilt" not in h.teddy.d.head.state()["locked"]
    asyncio.run(run())


def test_a_fall_that_he_made_up_does_not_break_off_his_walk(house):
    async def run():
        async with house() as h:
            async def ups(e):
                return (await e.calls("act", move="get_up"))["result"]

            async def does(move, *then):
                got = await ask(h, "Do it.", lambda e: e.calls("act", move=move, then=list(then)))
                assert got["result"]["ok"]
                await soon(lambda: h.hub.body_now().move == move.split()[0])
            await does("walk_forward 5")
            got = await ask(h, "How are you?", ups)
            assert not got["ok"] and got["why"].endswith("nothing to get up from. What you are doing goes on")
            assert h.hub.body_now().move == "walk_forward"
            await soon(lambda: not h.hub.body_now().busy, 10)
            got = await ask(h, "Get up, and wave.", lambda e: e.calls("act", move="get_up", then=["wave"]))
            assert got["result"]["why"].endswith("nothing to get up from") and "gone on with: wave" in got["result"]["and_then"]
            await soon(lambda: h.hub.body_now().move.startswith("wave"))
            await does("bow", "get_up", "shrug")
            await soon(lambda: h.hub.body_now().move == "shrug", 8)
            await does("lie_down")
            assert (await ask(h, "No, get up again.", ups))["ok"]  # they have changed their mind
    asyncio.run(run())


def test_in_the_middle_of_a_move_he_is_reminded_of_it(house):
    async def run():
        async with house() as h:
            def told():
                return [m["text"] for m in h.eleven.got if "in the middle of a move" in m.get("text", "")]
            assert (await ask(h, "Do some kung fu.", lambda e: e.calls("act", move="kung_fu")))["result"]["ok"]
            def quiet():
                return time.monotonic() - h.hub.live.talk.mid_t > SENTENCE_S
            await soon(lambda: h.hub.body_now().move == "kung_fu" and h.hub.reading and quiet())
            await asyncio.sleep(0.2)
            assert not told()
            fights = AT_IT.format(", on your feet", "kung fu", "")
            assert (await ask(h, "And then bow.", lambda e: e.calls("act", move="bow", after=True)))["result"]["ok"]
            assert told() == [fights]  # before he answered
            await ask(h, "How are you?", lambda e: e.speaks("Fighting."))
            assert told() == [fights]  # once is enough
            await soon(lambda: h.hub.body_now().move == "bow", 10)
            await h.somebody_says("Stop.")
            await soon(lambda: not h.hub.body_now().busy)
            await asyncio.sleep(0.5)
            assert told() == [fights]  # that goes on no longer
            assert [m["context_id"] for m in h.eleven.got if m.get("text") == fights] == ["move"]  # the next one replaces it

            async def counts(e):
                e.words_first = True
                await e.speaks("Five. Four. Three. Two. One.", 4.0)
                return (await e.calls("act", move="bow"))["result"]
            assert (await ask(h, "Count down, and then bow.", counts))["doing"] == SAYING
            await soon(quiet)
            assert h.hub.audio.talking
            await ask(h, "How are you?", lambda e: e.speaks("Fine."))
            assert ABOUT_TO.format("bow") in [m.get("text") for m in h.eleven.got]
    asyncio.run(run())


def test_he_answers_a_call_before_he_is_told_what_came_of_it(house, monkeypatch):
    """Else ElevenLabs puts what they have asked in front of their next words once more."""
    monkeypatch.setattr(BodyClient, "go_back", lambda body: {"there": True, "walked_cm": 0.0, "person": None, "why": None})

    async def run():
        async with house() as h:
            def told():
                return any("the rest of what they asked" in m.get("text", "") for m in h.eleven.got)

            async def is_there(e):
                await e.calls("act", move="go_back", then=["tell them a joke"])
                await asyncio.sleep(0.3)
                assert not told()
                await e.speaks("I am there already.", 1.0)
                await asyncio.sleep(0.6)
                assert not told()  # he has not finished
                await soon(told, 2)
            await ask(h, "Teddy, go back to your place, and then tell me a joke.", is_there)

            async def says_nothing(e):
                h.eleven.got.clear()
                await e.calls("act", move="go_back", then=["tell them a joke"])
                await soon(told, 1.5)
            await ask(h, "Go home, and then tell me a joke.", says_nothing)
    asyncio.run(run())


def test_asked_to_go_on_his_body_goes_on_as_well(house):
    async def run():
        async with house() as h:
            async def both(e):
                await e.calls("act", move="squat", count=3)
                await e.speaks("The old lighthouse stood on a rock, far out in the grey sea, and nobody came. " * 3, 9.0)
            await ask(h, "Teddy, do three squats and tell me a story meanwhile.", both)
            await soon(lambda: h.hub.live.talk.repeats and h.hub.live.talk.repeats.done == 1, 8)
            await h.somebody_says("Wait.", lambda e: e.speaks("Waiting."))
            text = (await soon(lambda: [m["text"] for m in h.eleven.got if "nobody has heard it" in m.get("text", "")], 8))[0]
            assert UNDONE[0].format("squat 2") in text and UNDONE[1] in text and not h.hub.body_now().busy
    asyncio.run(run())


def test_he_knows_what_time_it_is_an_hour_later(house, monkeypatch):
    async def run():
        async with house() as h:
            def told():
                return [m["text"] for m in h.eleven.got if m.get("context_id") == "clock"]  # he sees only the last one
            await ask(h, "How are you?", lambda e: e.speaks("Fine."))
            assert not told()  # his instructions have just said it
            h.hub.live.talk.clock_t -= 3600
            await ask(h, "What time is it?", lambda e: e.speaks("Late."))
            # before he answered, once
            assert re.fullmatch(r"<clock>It is \w+ \d+ \w+ \d{4}, \d\d:\d\d: [a-z -]+\.</clock>", *told())
            memory().note("The eggs.", "promise", due=time.time() + 130, say="Your eggs are done.")
            memory().note("The bins.", "promise", due=time.time() + 7200)
            await ask(h, "How long do my eggs need?", lambda e: e.speaks("Not long."))
            assert len(told()) == 1
            h.hub.live.talk.clock_t -= 10
            await ask(h, "How long is left?", lambda e: e.speaks("Two minutes."))
            assert len(told()) == 2
            assert re.search(r' Left until you say "Your eggs are done\." \[n1\] at [a-z -]+: 2 minutes( and 10 seconds)?\.<',
                             told()[1])
            changed = await ask(h, "Make it four.", lambda e: e.calls("remember", remind_at="4 minutes", changes="n1"))
            assert "in 4 minutes, once" in changed["result"]["result"] and len(told()) == 2
            await ask(h, "When is that?", lambda e: e.speaks("Soon."))  # at once
            assert len(told()) == 3 and re.search(r"\[n3\] at .*: (4 minutes|3 minutes and 50 seconds)\.<", told()[2])
            monkeypatch.setattr("teddypi.voice.talk.minute_s", lambda: 0)  # another minute has just begun
            await ask(h, "And now?", lambda e: e.speaks("Soon."))
            assert len(told()) == 4
    asyncio.run(run())


def test_what_goes_wrong_later_does_not_end_the_conversation(house):
    async def run():
        async with house() as h:
            async def two(e):
                body, act = h.hub.live.talk.body, h.hub.live.talk.body.call_tool
                body.call_tool = lambda name, args: act(name, args) if args.get("move") != "bow" else {}["bow"]
                await e.calls("act", move="nod", then=["bow"])
            await h.somebody_says("Teddy, nod and bow.", two)
            await soon(lambda: any("What you were at went wrong: KeyError: 'bow'" in m.get("text", "") for m in h.eleven.got), 8)
            assert not h.hub.live.talk.over.is_set()
    asyncio.run(run())


def test_he_turns_around_to_the_side_where_his_cable_is_longer():
    did, cable = [], {}
    talk = ElevenTalk(Brain(), ROUTE, Account(ROUTE))
    talk.body = SimpleNamespace(teddyd=SimpleNamespace(state=lambda: {"tether": cable}), now=lambda: None)
    talk._turns = lambda doing, then, turn: did.append(turn.args[1:3])
    for move, on, side, count in (("turn_left", True, 40, 180), ("quick_left", True, 40, 180), ("turn_right", True, -40, 180),
                                  ("turn_left", False, 40, 180), ("turn_left", True, 40, 90)):
        cable |= {"on": on, "turned_deg": side}
        talk._turn(move, count, [])
    assert did == [("turn_right", 180), ("quick_right", 180), ("turn_left", 180), ("turn_left", 180), ("turn_left", 90)]
    cable |= {"on": True, "turned_deg": 40}
    talk.they_said.append("Turn left, all the way round.")
    talk._turn("turn_left", 180, [])  # and not to the other side
    assert did.pop() == ("turn_left", 180)
    talk.body.turn = lambda deg: {"turned_deg": deg * got, "why": "my cables would wind around me. I can turn the other way"}
    got = 0.9  # told why it was not all of it, he turned back
    assert turned(talk.body, "turn_left", 180) == (True, "You have turned 162 degrees to the left.")
    got = 0.5
    assert turned(talk.body, "turn_right", 180) == (
        False, "You have turned 90 degrees to the right: my cables would wind around me")
    got = 0  # "turn back": the other way leads there
    assert turned(talk.body, "turn_right", 60) == (
        False, "You have not turned: my cables would wind around me. I can turn the other way")


def test_on_his_knees_his_arms_come_down_and_he_stays_there():
    did, state = [], SimpleNamespace(kneeling=True, sitting=False, lying=False, goals=())
    talk = ElevenTalk(Brain(), ROUTE, Account(ROUTE))
    done = SimpleNamespace(job=lambda job: {"state": "done"})
    talk.body = SimpleNamespace(teddyd=done, now=lambda: state, moves=lambda: [{"name": "bow"}], call_tool=lambda tool, args: (
        did.append(args["move"]), {"ok": True, "job": len(did), "doing": args["move"], "takes_about_s": 1.3})[1])
    assert talk._act("arms_down", 0, ["bow", "arms_down"]) == {
        "ok": True, "job": 1, "doing": "letting both arms hang", "takes_about_s": 1.3, "finished": False,
        "then": ["bow", "arms_down"], "now": SAID}
    state.kneeling = False
    talk._act("arms_down", 0, [])
    state.sitting = True
    talk._act("arms_down", 0, [])
    assert did == ["kneel", "stand", "sit_down"]


def test_he_counts_what_his_body_has_done(monkeypatch):
    """Twelve squats are three goes for his body. Each number comes when one more is done, and not while anybody talks."""
    quickly = replace(gait.WALK, rock=1.0, period=0.1)
    monkeypatch.setattr("teddypi.voice.talk.gait.made", lambda row: gait.Walk(50.0, gait=quickly))
    monkeypatch.setattr("teddypi.voice.talk.FEELS_S", 0.0)

    async def run():
        b, asked, words, talks = Brain(), [], [], [False]
        b.last_lines, b.hub.talks = [], lambda: talks[0]
        talk, state = ElevenTalk(b, ROUTE, Account(ROUTE)), SimpleNamespace(
            kneeling=False, sitting=False, lying=False, goals=())
        talk.loop = asyncio.get_running_loop()
        talk.body = SimpleNamespace(
            teddyd=SimpleNamespace(job=lambda job: {"state": "done"}), now=lambda: state,
            moves=lambda: [{"name": n} for n in ("squat", "bow", "lie_down", "push_ups", "walk_forward", "step_in_place")] + [
                {"name": "crouch_3cm", "source": "self-made"}],
            call_tool=lambda tool, args: (asked.append((args["move"], args.get("count", 1))), {
                "ok": True, "job": len(asked), "doing": args["move"], "takes_about_s": 3.0 * args.get("count", 1)})[1])

        async def word(text):
            words.append(text)
        talk.word = word

        async def body(topic, move="squat", **data):
            ev = bus.Event(topic=topic, src="teddyd", t=0.0, mono=0.0, data={"job": len(asked), "move": move, **data})
            talk.body_says(ev)
            often = ""
            if topic == "moved":
                often = talk.how_often(ev)
                talk.moved(ev.data["job"], move, data["result"])
            await asyncio.sleep(0.01)
            return often

        assert not talk._act("squat", 21, [])["ok"] and not asked
        got = talk._act("squat", 12, ["bow"], aloud=True)
        assert got["times"] == 12 and got["then"] == ["bow"] and got["takes_about_s"] == 36 and got["you_count"] == COUNTS
        for _ in range(5):
            await body("moving", "stand")  # some moves begin with it each time
            await body("moving")
        assert words == NUMBERS[:4] and await body("moved", result="done") == " (5 of 12 done)"
        await soon(lambda: len(asked) == 2)
        await body("moving")
        assert words == NUMBERS[:5]  # the sixth has only begun
        talks[0] = True
        await body("moving")
        talks[0] = False
        await body("fell")
        for part in ("get_up_front", "squat", "squat"):  # he does the seventh once more
            await body("moving", part)
        assert words == [*NUMBERS[:5], "Seven."]
        await body("moving")
        await body("moving")
        await body("moved", result="done")
        await soon(lambda: len(asked) == 3)
        await body("moving")
        await body("moving")
        assert await body("moved", result="done") == ", 12 times, and you have counted them aloud"
        assert ("said", " ".join(words)) in b.log and words[-2:] == ["Eleven.", "Twelve."] and talk.repeats is None
        await soon(lambda: asked[3:] == [("bow", 1)])
        assert asked[:3] == [("squat", 5), ("squat", 5), ("squat", 2)]

        words.clear()
        assert "you_count" not in talk._act("squat", 4, [])  # nobody has asked him to count
        await body("moving")
        await body("moving")
        assert await body("moved", result="cancelled") == " (1 of 4 done)" and not words
        assert talk._act("lie_down", 2, [], aloud=True)["you_count"] == COUNTS_NOT and asked[-1] == ("lie_down", 1)
        asked.clear()
        assert in_goes("push_ups 24", set()) == ["push_ups 10", "push_ups 10", "push_ups 4"] and in_goes("push_ups", set()) == [
            "push_ups 3"]
        assert in_goes("walk_forward 20", set()) == ["walk_forward 20"]  # beginning and stopping is what throws him
        assert in_goes("step_left 7", set()) == ["step_left 5", "step_left 2"]
        assert in_goes("step_in_place", set()) == ["step_in_place 8"] and talk._act("step_in_place", 5, [])["ok"]
        assert asked.pop() == ("step_in_place", 3)  # "March five steps": two of them are one for his body
        assert talk._act("push_ups", 4, [], aloud=True)["you_count"] == COUNTS and asked == [("push_ups", 4)]
        assert 4 < beat("push_ups")[0] < 6 and 1 < beat("push_ups")[1] < 2
        monkeypatch.setattr("teddypi.voice.talk.beat", lambda move: (0.05, 0.02))
        await body("moving", "push_ups")  # all of them are one part for his body
        await soon(lambda: words == NUMBERS[:4], 1)
        assert await body("moved", "push_ups", result="done") == ", 4 times, and you have counted them aloud"
        words.clear()
        asked.clear()
        talk._act("crouch_3cm", 3, [], aloud=True)  # one at a time is all his body does of what he has made up
        for n in range(1, 4):
            await body("moving", "crouch_3cm")
            await body("moved", "crouch_3cm", result="done")
            await soon(lambda: len(asked) == min(3, n + 1))
        assert words == NUMBERS[:3]

        words.clear()
        asked.clear()
        talk._act("walk_forward", 4, [], aloud=True)
        step = partial(body, "moving", "walk_forward", gait="walk_forward")
        await step(count=4)  # all of it is one part
        await soon(lambda: words == NUMBERS[:2])
        await body("fell")
        await asyncio.sleep(0.3)
        assert words == NUMBERS[:2]
        await body("moving", "get_up_back")
        await step(count=2)  # he walks what is left
        await soon(lambda: words == NUMBERS[:4])  # the last one, too, before he has come to rest
        assert await body("moved", "walk_forward", result="done", recoveries=1) == ", 4 steps, and you have counted them aloud"
        talk._act("walk_forward", 4, [], aloud=True)
        await step(count=4)
        await soon(lambda: len(words) == 5)
        assert await body("moved", "walk_forward", result="failed") == " (1 of 4 done)" and len(words) == 5
    asyncio.run(run())


def test_he_counts_aloud_as_his_body_goes(house):
    async def run():
        async with house() as h:
            got = (await ask(h, "Teddy, shrug three times and count them.", lambda e: e.calls(
                "act", move="shrug", count=3, aloud=True)))["result"]
            assert got["times"] == 3 and got["you_count"] == COUNTS and not h.played
            await soon(lambda: h.played, 5)
            assert h.hub.live.talk.repeats.done == 1 and h.hub.body_now().busy
            await h.somebody_says("How many are left?", lambda e: e.speaks("One after this one."))
            await soon(lambda: "One after this one." in said())
            assert any("shrug, number 2 of 3, and 1 more after it. It goes on" in m.get("text", "") for m in h.eleven.got)
            await soon(lambda: re.fullmatch(r"One\. (Two\. )?Three\.", said()[-1]), 8)
            await soon(lambda: any("3 times, and you have counted them aloud" in m.get("text", "") for m in h.eleven.got))
            assert not h.eleven.read_out  # he has them recorded
            h.hub.live.talk.they_said.clear()
            got = await ask(h, "Shrug twice and tell me a story.", lambda e: e.calls("act", move="shrug", count=2, aloud=True))
            assert got["result"]["times"] == 2 and "you_count" not in got["result"]
            await soon(lambda: not h.hub.body_now().busy, 9)
            got = await ask(h, "Let's see who can shrug more.", lambda e: e.calls("act", move="shrug", count=2, aloud=True))
            assert got["result"]["you_count"] == COUNTS  # "Counting them.", and no number came (2027-01-01)
    asyncio.run(run())


def test_he_owns_up_before_he_counts_his_steps(house):
    async def run():
        async with house() as h:
            async def walks(e):
                got = (await e.calls("act", move="walk_forward", count=2, aloud=True))["result"]
                await e.speaks("I am still learning to walk.", 1.5)
                return got
            got = await ask(h, "Teddy, walk two steps and count them.", walks)
            assert got["doing"] == SAYING and got["you_count"] == COUNTS and YOU_COUNT in got["now"]
            assert "You are still learning walk forward: say so" in got["now"] and not h.hub.body_now().busy
            await soon(lambda: h.hub.body_now().move == "walk_forward", 5)
            assert 0 < time.monotonic() - h.hub.audio.voice_until + 0.3 < 1
            await soon(lambda: any("2 steps, without a fall, and you" in m.get("text", "") for m in h.eleven.got), 9)
            assert "One. Two." in said()
            got = await ask(h, "Two more, and count them.", walks)
            assert got["doing"] == SAYING and got["you_count"] == COUNTS and got["now"] == JUST_COUNT  # they know the rest
    asyncio.run(run())


@pytest.mark.parametrize("words, wants", [
    ("A bit to the left.", {"side": "left", "deg": 20}), ("Left, just a bit.", {"side": "left", "deg": 20}),
    ("Thirty degrees to the right.", {"side": "right", "deg": 30}), ("Not to the left, to the right!", {"side": "right"}),
    ("Turn left, and a bit faster.", {"side": "left"}), ("A bit further to the left.", {"side": "left", "deg": 20}),
    ("Straight on now.", {"straight": True}), ("That's far enough to the left.", {"straight": True}),
    ("Right, ten more steps.", {"steps": 10}), ("One more step.", {"steps": 1}), ("Go right ahead.", {}),
    ("Go on a bit.", {"steps": 20}), ("Keep going until I say stop.", {"steps": 40}), ("Don't stop.", {"steps": 40}),
    ("A bit to the left, and then ten more steps.", {"side": "left", "deg": 20, "steps": 10}),
    ("That's far enough.", {"steps": 0}), ("That will do, thanks.", {"steps": 0}), ("How many steps are left?", {}),
    ("Turn a hundred and eighty degrees.", {"deg": 180}), ("Good enough!", {"steps": 0}),
    ("You are too far to the left.", {}), ("Stop there.", None), ("Wait, more to the left.", None), ("Stand still.", None),
    ("Turn left on the spot.", None), ("Faster!", None), ("Bigger steps.", None), ("Don't go on so fast.", None),
    ("Not far enough.", {}), ("If you go any further, you will fall.", {}), ("Don't go straight on.", {}),
    ("That's further than I wanted.", {}), ("No further than the door.", {}), ("Not ten, five more steps.", {"steps": 5}),
    ("No further to the left!", {"straight": True}), ("Don't stop walking on.", {"steps": 40}),
    ("Couldn't you go a bit to the left?", {"side": "left", "deg": 20}), ("Why don't you go on?", {"steps": 20}),
    ("Keep going until I say that's enough.", {"steps": 40}), ("Go on, and I tell you when that's enough.", {"steps": 20}),
    ("Ten more steps should be far enough.", {"steps": 10}), ("Tell me when you are far enough.", {}),
    ("Not another step until you have looked.", {"steps": 0}), ("That's enough, now turn left.", None)])
def test_what_they_want_who_say_this_while_he_walks(words, wants):
    assert on_his_way(words) == wants


@pytest.mark.parametrize("words", [
    "No further!", "Enough! No further!", "Don't go any further!", "Not further, please.", "Don't walk on.", "Don't go on.",
    "Do not continue.", "Not another step!", "Not one more step.", "Don't take another step!", "Don't keep going.",
    "You can't go further.", "That's too far, no further.", "Don't walk any more.", "That's as far as you can go."])
def test_no_further_is_the_end_and_no_wish_for_more(words):
    """It had sent him on for twenty more steps, by himself, before his voice had a word to say about it (2026-12-31)."""
    assert on_his_way(words) == {"steps": 0} and round_to(words, 90) == 0 and not further(words) and not stems(words) - HIS_WAY


@pytest.mark.parametrize("so_far, over", [
    ("That's enough", ""), ("That's enough, or", "That's enough,"), ("No further, there", "No further,"),
    ("Okay, that's far enough. You", "Okay, that's far enough."), ("No further than the", ""), ("Not far enough, go", ""),
    ("That's enough or you", "That's enough"), ("Not another step or", "Not another step"), ("A bit further or you", ""),
    ("Don't go on so fast, Teddy", ""), ("Keep going until I say that's enough, okay", ""),
    ("Two more steps, that's enough, thank", ""), ("That's enough to the left, now", ""), ("Stop, that's enough, or", "")])
def test_enough_is_enough_before_they_have_said_why(so_far, over):
    assert enough_so_far(so_far) == over


def test_he_ends_his_walk_before_they_have_said_why(house):
    """"That's enough, or you will knock over the lamp." Once they had said all of it, his voice did not stop him at once for
    that, 5 of 8 times (2026-12-31)."""
    async def run():
        async with house() as h:
            h.teddy.c.call("tether", on=False)

            def told():
                return [m["text"] for m in h.eleven.got if "does `stand` by itself" in m.get("text", "")]

            async def says(words, seconds, **args):
                over = asyncio.get_running_loop().create_future()

                async def answer(e):
                    over.set_result((await e.calls("act", **args))["result"])
                return asyncio.create_task(h.somebody_says(words, answer, seconds)), over
            await ask(h, "Teddy, walk ten steps, and then bow.",
                      lambda e: e.calls("act", move="walk_forward", count=10, then=["bow"]))
            await asyncio.sleep(1.8)
            at_it, over = await says("That's enough, or you will knock over the lamp.", 3, move="stand")
            await soon(told, 1.5)
            await soon(lambda: h.hub.body_now().move == "bow", 2.5)  # what was to come after his walk
            assert not at_it.done() and not over.done()  # they are still talking
            assert (await over)["without_a_stop"] == FEET_TOGETHER and len(told()) == 1
            assert h.hub.body_now().move == "bow" and not h.hub.body_now().latched
    asyncio.run(run())


def test_enough_on_his_last_step(house):
    """There his body is about to stop and takes no more wishes, so his voice was told nothing of it and did `stop`, 1 of 2
    times. With that the bow was lost (2026-12-31)."""
    async def run():
        async with house() as h:
            h.teddy.c.call("tether", on=False)
            await ask(h, "Teddy, walk three steps, and then bow.",
                      lambda e: e.calls("act", move="walk_forward", count=3, then=["bow"]))
            await soon(lambda: h.hub.live.talk.stroll and h.hub.live.talk.stroll.done > 2.5, 9)
            h.eleven.patience_s = 0.7  # as in his own ears, the second pair is the quicker one
            got = (await ask(h, "That's far enough.", lambda e: e.calls("act", move="stand")))["result"]
            assert got["without_a_stop"] == FEET_TOGETHER
            note = AS_THEY_SAY.format("`stand`", FEET_TOGETHER + AFTER_THAT.format("bow"))
            assert note in [m.get("text") for m in h.eleven.got]
            await soon(lambda: h.hub.body_now().move == "bow", 3)
            assert not h.hub.body_now().latched
    asyncio.run(run())


def test_sent_another_way_while_he_walks_he_does_not_stop(house):
    """He had broken off his walk, turned on the spot, and forgotten the rest of the way."""
    async def run():
        async with house() as h:
            h.teddy.c.call("tether", on=False)

            async def says(words, move, tool="act", **args):
                args["move" if tool == "act" else "to"] = move
                return (await ask(h, words, lambda e: e.calls(tool, **args)))["result"]

            def body():
                job = h.teddy.c.call("job", id=h.hub.live.talk.row[0])["job"]
                return job["id"], round((job.get("params") or {}).get("heading", 0)), job["count"]
            got = await says("Teddy, walk ten steps, and then bow.", "walk_forward", count=10, then=["bow"])
            assert got["doing"] == "walk_forward"
            got = await says("A bit to the left.", "turn_left", count=30)  # before his first step
            first = body()
            assert got["doing"] == "walk_forward" and got["then"] == ["bow"] and first[1:] == (20, 10), (got, first)
            assert got["without_a_stop"] == "20 degrees further to the left"
            await says("A bit to the left.", "left", "look")
            assert body() == (first[0], 40, 10)
            assert (await says("No, to the right!", "turn_right"))["ok"] and body() == (first[0], -45, 10)
            assert (await says("Straight on now.", "walk_forward"))["then"] == ["bow"] and body() == (first[0], 0, 10)
            done = h.hub.live.talk.stroll.done
            got = await says("Eight more steps.", "walk_forward", count=8)
            assert got["without_a_stop"] == "8 steps from now on" and 8.5 + done < body()[2] < 11 + done
            got = await says("That's far enough.", "stand")
            assert got["without_a_stop"] == FEET_TOGETHER and got["then"] == ["bow"]
            await soon(lambda: h.hub.body_now().move == "bow", 4)
            told = [m["text"] for m in h.eleven.got if "walk forward: done" in m.get("text", "")]
            assert len(told) == 1 and re.search(r", [2-9] steps", told[0]), told
    asyncio.run(run())


def test_what_he_does_for_it_without_a_stop_and_what_not(monkeypatch):
    monkeypatch.setattr("teddypi.voice.talk.Eye", lambda name: SimpleNamespace(latest=lambda: "his picture"))

    async def run():
        talk, sent = ElevenTalk(Brain(), ROUTE, Account(ROUTE)), []
        talk.loop, goes, looks = asyncio.get_running_loop(), [None], [True]
        talk.body = SimpleNamespace(
            teddyd=SimpleNamespace(job=lambda job: {"params": goes[0] and {"heading": goes[0]}}),
            steer=lambda heading, count, job, turn: sent.append({"heading": heading, "count": count, "turn": turn}) or {
                "count": 9, "looks": looks[0]},
            now=lambda: SimpleNamespace(heading=10.0),
            moves=lambda: [{"name": n} for n in (*WAYS, "bow", "wave", "stand", "turn_left", "turn_right")])

        def says(words, move, *then, walk="walk_forward", row=(), new=True, **args):
            """He has walked 2 steps of 8. What his body is told, and what comes after it."""
            sent.clear()
            talk.at_it.clear()
            talk.row, talk.stroll = (7, walk, [*row]), Stroll(7, walk, time.monotonic() - 2, 1.0, 8)
            if new:
                talk.set_out, talk.repeats = "Walk ten steps ahead.", None
                talk.they_said.append("".join(words))
            got = talk._on_the_way(move, [*then], args)
            assert got is None or got["doing"] == walk and got.get("then", []) == talk.row[2]
            return got and ({k: v for k, v in sent.pop().items() if v} if sent else {}, talk.row[2])

        for words, move, args in (
                ("Turn around.", "turn_left", {"count": 180}), ("Take a step to the left.", "step_left", {"count": 1}),
                ("Stop and turn left.", "turn_left", {}), ("Walk a bit faster.", "walk_fast", {}),
                ("And then turn left.", "turn_left", {"after": True}), ("Bow.", "bow", {}), ("Stand still.", "stand", {}),
                ("And film it.", "turn_left", {"film": True}), ("Walk back now.", "walk_backward", {"count": 5}),
                ("All the way to the left.", "turn_left", {})):
            assert says(words, move, **args) is None and not sent, words
        assert says("Go left.", "step_left", count=3) == ({"turn": 45}, [])
        assert says("Turn left by ninety degrees.", "turn_left 90") == ({"turn": 90, "count": 8}, [])  # so many it takes
        assert says("A bit to the right.", "turn_right", walk="walk_backward") == ({"turn": 20}, [])  # his back leads there
        assert says("Turn a bit to the right.", "turn_right", walk="walk_backward") == ({"turn": -20}, [])
        assert says("Keep going.", "walk_forward", walk="walk_backward") == ({"count": 40}, [])  # back, as he does
        assert says("Now walk ahead.", "walk_forward", walk="walk_backward") is None
        assert says("A bit to the left.", "walk_forward", "turn_left 20") == ({"turn": 20}, [])
        assert says("A bit to the left.", "walk_forward", new=False) == ({}, [])  # he has asked for the rest in another call
        assert says("A bit to the left.", "turn_left 20", new=False) == ({}, [])
        assert says("Left, then ten more steps, and then bow.", "turn_left", "walk_forward 10", "bow") == (
            {"turn": 45, "count": 10}, ["bow"])
        assert says("Ten more steps, and then to the left.", "walk_forward 10", "turn_left 45") == (
            {"count": 10}, ["turn_left 45"])
        assert says("Turn left, wave, and turn right.", "turn_left", "wave", "turn_right") is None  # that is another way
        assert says("And then ten more steps.", "walk_forward", count=10, after=True) == ({"count": 16}, [])
        assert says("And then ten more steps.", "walk_forward", count=10, after=True, row=["bow"]) is None
        assert says("Keep going.", "walk_forward", row=["walk_forward 10", "bow"]) == ({"count": 40}, ["bow"])
        assert talk.walked[2] == 9 and talk.repeats.n == 9
        looks[0] = False  # his head is turned aside: after five steps he looks at the floor, and goes on
        assert says("Keep going.", "walk_forward 3", row=["bow"]) == ({"count": 5}, ["walk_forward 15", "bow"])
        assert talk.repeats.n == 24 and says("Five more steps.", "walk_forward 5") == ({"count": 5}, [])
        assert says("Turn left by ninety degrees.", "turn_left 90") is None and [s["count"] for s in sent] == [8, 5]
        looks[0] = True
        assert says("Yes, like that.", "walk_forward", count=3) == ({}, [])  # he has more than that before him
        so = {"walk": "walk_zombie"}  # he walks like somebody else, and goes on so until they want it otherwise
        assert says("Keep going.", "walk_forward", **so) == ({"count": 40}, []) == says("Keep going.", "walk_zombie", **so)
        assert says("A bit to the left.", "turn_left", **so) == says("A bit to the left.", "walk_forward", **so) == (
            {"turn": 20}, [])
        for words, move, how in (("And now like a penguin.", "walk_penguin", so), ("Walk normally.", "walk_forward", so),
                                 ("Now walk like a zombie.", "walk_zombie", {})):
            assert says(words, move, **how) is None and not sent, words
        assert says("That's far enough to the left.", "stand") == ({"heading": 10.0}, [])
        goes[0] = 40.0
        assert says("Left.", "turn_left") == ({"turn": 45}, [])  # and once more
        assert says("No, to the right!", "turn_right") == ({"heading": -35.0}, [])
        talk.they_said.append("Walk to the window, and go around the chair.")
        talk.set_out = talk.request
        assert says("", "turn_left 30", new=False) == ({"turn": 30}, [])  # he has seen the chair, and goes around it
    asyncio.run(run())


def test_when_he_only_says_that_he_goes_left_he_does(monkeypatch):
    monkeypatch.setattr("teddypi.voice.talk.PROMISE_S", 0.0)

    async def run():
        talk, went, for_him = ElevenTalk(Brain(), ROUTE, Account(ROUTE)), [], [True]
        talk.loop, talk.row = asyncio.get_running_loop(), (7, "walk_forward", ["bow"])
        talk._on_the_way = lambda move, then, args, heard: went.append(move) or {"without_a_stop": "so"}
        talk.hub.engine.seems_for_him = lambda text: for_him[0]

        async def tell(text, answer=True, about=""):
            assert text == AS_THEY_SAY.format("it", "so") and not answer
        talk.tell = tell

        async def after(heard, says="Very well.", calls=False):
            went.clear()
            talk.they_said.append(heard)
            talk.called, talk.n_said = calls, 0
            talk.says(says)
            for _ in range(10):  # the computer may stand still for a moment in between
                await asyncio.sleep(0.01)
            return went and went[0]
        for heard, move in (("A bit to the left, please.", "turn_left"), ("No, to the right!", "turn_right"),
                            ("Teddy, straight on now.", "walk_forward"), ("Ten more steps.", "walk_forward"),
                            ("Keep going until I say stop.", "walk_forward"), ("That's far enough.", "stand"),
                            ("Can you go a bit further to the right?", "turn_right")):
            assert await after(heard) == move, heard
        for heard, says in (("Go on.", "And then the bear " * 4), ("Keep left of the chair.", "I see it."),
                            ("What is to the left?", "A wall."), ("I left my keys at work.", "Again."), ("Stop.", "Yes."),
                            ("How are you?", "Steady."), ("A bit.", "A bit."), ("To the left.", "No. The stairs are there."),
                            ("To the left.", "Which left?"), ("Not so fast.", "Slower, then.")):
            assert not await after(heard, says), heard
        assert not await after("To the left.", calls=True)

        async def reads(text):
            went.clear()
            await talk._goes_as_they_say(text)
            return went and went[0]
        talk.has_said = ""
        assert await reads("Keep going.") == "walk_forward" and await reads("That's far enough.") == "stand"
        assert not await reads("Stop.") and not await reads("Keep left of the chair.")
        for_him[0] = False
        assert not await reads("To the left.")
        for_him[0], talk.has_said = True, " Once there was a kettle." * 4
        assert not await reads("Go on.") and await reads("Go on walking.") == "walk_forward"  # the first is about his story
        talk.has_said, talk.sent = "", ("To the right!", NEVER)
        talk.they_said.append(talk.sent[0])
        talk.heard_t = time.monotonic()
        assert not await reads("To the right.")  # his voice was quicker and has done it
        talk.set_out = "Walk ahead until I say stop."
        talk.they_said.append("Hm.")
        assert not await after(talk.set_out)
        talk.row = None, "", []
        assert not await after("To the left.")
    asyncio.run(run())


def test_clear_words_about_his_way_his_body_has_before_he_answers(house):
    """"Keep going.": "Two more steps.", he had said, because he goes on anyway, and asked his body for nothing."""
    async def run():
        async with house() as h:
            h.teddy.c.call("tether", on=False)

            def body():
                job = h.teddy.c.call("job", id=h.hub.live.talk.row[0])["job"]
                return round((job.get("params") or {}).get("heading", 0)), job["count"]

            def told():
                note = AS_THEY_SAY.format("(?:it|`stand`)", "(.*)" + AFTER_THAT.format("bow"))
                return [got[1] for m in h.eleven.got if (got := re.match(note, m.get("text", "")))]

            async def talks(e):
                was = body()
                await e.speaks("Very well.")
                return was

            async def acts(e):
                return body(), (await e.calls("act", move="turn_left", count=30))["result"]
            await ask(h, "Teddy, walk ten steps, and then bow.",
                      lambda e: e.calls("act", move="walk_forward", count=10, then=["bow"]))
            await asyncio.sleep(1.8)
            h.eleven.patience_s = 0.7  # as in his own ears, the second pair is the quicker one
            was, got = await ask(h, "A bit to the left.", acts)
            assert was == (20, 10) == body() and told() == [got["without_a_stop"]] == ["20 degrees further to the left"]
            assert (await ask(h, "And a bit more to the left.", talks))[0] == 40
            was = await ask(h, "Keep going.", talks)
            await asyncio.sleep(0.7)
            assert was[0] == 40 and 40 < was[1] < 50 and body() == was
            assert told()[1:] == ["20 degrees further to the left", "40 steps from now on"]
            h.hub.engine.seems_for_him = lambda *_: False
            assert await ask(h, "Turn right.", lambda e: asyncio.sleep(0, body())) == was  # that is left to his voice
            h.hub.engine.seems_for_him = lambda *_: True

            async def tries(e, move):
                return (await e.calls("act", move=move))["result"]
            got = await ask(h, "Can you fly?", partial(tries, move="fly"))
            assert got["why"] == "no such move: fly. What you are doing goes on" and body() == was
            got = await ask(h, "That's far enough.", partial(tries, move="stop"))  # he has a tool of that name
            assert got["then"] == ["bow"] and told()[3:] == [got["without_a_stop"]] == [FEET_TOGETHER]
            assert any("does `stand` by itself" in m.get("text", "") for m in h.eleven.got)
            await soon(lambda: h.hub.body_now().move == "bow", 4)
            h.eleven.answers.clear()
            assert (await ask(h, "You can end that now.", partial(tries, move="stop")))["stopped"]
            await soon(lambda: h.hub.body_now().latched)
    asyncio.run(run())


@pytest.mark.parametrize("deg, words, wants", [
    (90, "A bit further.", 110), (-90, "A bit further.", -110), (90, "Further!", 135), (90, "Keep turning.", 450),
    (-90, "Don't stop.", -450), (90, "Ninety degrees more.", 180), (90, "Turn a bit further, say thirty degrees.", 120),
    (90, "Another quarter turn.", 180), (45, "Half a turn.", 180), (90, "All the way around.", 360),
    (180, "Only ninety degrees.", 90), (90, "Two more steps.", 120), (90, "A bit more to the left.", 110),
    (90, "That's enough, thank you.", 0), (-90, "Okay, that will do.", 0), (90, "Enough!", 0), (90, "Not far enough.", None),
    (90, "Stop.", None), (90, "Wait, a bit more.", None), (90, "Faster!", None), (90, "Turn left.", None),
    (90, "A bit to the right.", None), (-90, "To the left.", None), (90, "The other way around!", None),
    (90, "Turn back a bit.", None), (90, "Once more.", None), (90, "Straight on now.", None), (90, "Ten more steps.", None),
    (90, "Not that far.", None), (90, "How far have you turned?", None)])
def test_what_they_want_who_say_this_while_he_turns(deg, words, wants):
    assert round_to(words, deg) == wants


def test_what_he_does_about_a_turn_that_he_is_in_and_what_not(monkeypatch):
    async def run():
        talk, sent, does, steers = ElevenTalk(Brain(), ROUTE, Account(ROUTE)), [], [], [True]
        talk.loop = asyncio.get_running_loop()

        def call(op, job, **how):
            if not steers[0]:
                raise BodyError("I'm not walking")
            sent.append(how)
        talk.body = SimpleNamespace(teddyd=SimpleNamespace(call=call), now=lambda: SimpleNamespace(heading=40.0, job=12),
                                    moves=lambda: [{"name": n} for n in ("bow", "wave", "stand", "turn_left", "turn_right")])
        talk._begin = lambda move, count, then: does.append(move) or setattr(talk, "row", (13, move, then)) or {"ok": True}

        def turns(doing, then, turn, **more):
            does.append((turn.func, turn.args[1:]))
            talk.row = talk._whole(doing, then), doing, then
            return {"ok": True}
        talk._turns = turns

        def says(words, move, *then, doing="turning left", deg=90, new=True, **args):
            """He has turned 30 degrees to the left, from 10, and is to bow after it. What his body is told, what comes of it,
            and what he does then."""
            sent.clear()
            does.clear()
            talk.at_it.clear()
            if new:
                talk.row, talk.last_turn = (-1, doing, ["bow"]), (doing, deg, 10.0 + deg, time.monotonic(), -1)
                talk.they_said.append("".join(words))
            got = talk._on_the_way(move, [*then], args)
            return got and (sent[0] if sent else None, does[0] if does else None, talk.row[2], got["without_a_stop"])
        assert says("A bit further.", "turn_left") == (
            {"turn": 20}, (turned_on, (12, "turn_left", 10.0, 120.0, False)), ["bow"],
            "you turn on, 110 degrees in all instead of 90")
        assert talk.last_turn[1:3] == (110, 120.0)
        assert says("A bit further.", "turn_left 20", new=False) == (
            None, None, ["bow"], "you turn on, 110 degrees in all instead of 90")
        assert says("And a bit more, and then wave.", "turn_left", "wave", deg=110)[0::2] == ({"turn": 20}, ["bow", "wave"])
        assert says("Keep turning.", "turn_left")[0::3] == (
            {"turn": 360}, "you turn on, once all the way round, or until they say that it is enough")
        assert says("Only forty-five degrees.", "turn_left 45", deg=180)[:2] == (
            {"turn": -135}, (turned_on, (12, "turn_left", 10.0, 55.0, False)))
        assert says("That's enough.", "stand") == (
            {"count": 0}, (turned_on, (12, "turn_left", 10.0, None, False)), ["bow"], FEET_TOGETHER)
        assert says("That's enough.", "stand", new=False) == (None, None, ["bow"], FEET_TOGETHER)
        steers[0] = False  # before his first step, or as good as there
        assert says("A bit further.", "turn_left")[1] == (turned, ("turn_left", 80.0, 30.0, False))
        assert says("That's enough.", "stand")[1:] == ("stand", ["bow"], FEET_TOGETHER)
        assert says("That's close enough.", "stand", doing="walking to your human")[1:3] == ("stand", ["bow"])
        for words, move, args in (
                ("A bit further.", "turn_left", {"doing": "walking to your human"}), ("Bow.", "bow", {}),
                ("Stop.", "stand", {}), ("A bit to the right.", "turn_right", {}), ("Turn left.", "turn_left", {}),
                ("Faster!", "turn_left", {}), ("A bit further, and film it.", "turn_left", {"film": True}),
                ("And then turn another ninety degrees.", "turn_left 90", {"after": True}),
                ("Walk a bit further.", "walk_forward", {})):
            assert says(words, move, **args) is None and not does, words
        talk.last_turn = *talk.last_turn[:4], -7  # with a locked neck he looks aside like that, and that is no turn of theirs
        assert talk._on_the_way("turn_left", [], {}, "A bit further.") is None
    asyncio.run(run())


def test_sent_further_twice_only_the_last_word_counts():
    """Each time somebody waits for the end of the twist that he is in. The first of them turned him back 20 degrees then."""
    twists, went, ends = [True], [], []
    body = SimpleNamespace(
        now=lambda: SimpleNamespace(job=7 if twists[0] else 0, heading=105.0),
        teddyd=SimpleNamespace(job=lambda job: {"state": "done"}),
        turn=lambda deg, **how: went.append(deg) or {"turned_deg": deg, "why": None})

    def turns_on(end):
        try:
            ends.append(turned_on(body, 7, "turn_left", 0.0, end, False))
        except BodyError as e:
            ends.append(str(e))
    for wants, says in ((130.0, "You have turned 130 degrees to the left."), (None, "You have turned 105 degrees to the left.")):
        both = [threading.Thread(target=turns_on, args=(end,)) for end in (110.0, wants)]
        for one in both:
            one.start()
            time.sleep(0.1)
        twists[0] = False
        for one in both:
            one.join(3)
        assert sorted(ends, key=str) == [(True, says), "I was given something else to do"] and went.pop() == (wants or 105) - 105
        assert not went
        twists[0] = True
        ends.clear()


def test_told_to_turn_further_he_turns_on_and_then_does_the_rest(house, monkeypatch):
    """A new turn by so much had begun where he was just then, and what was to come after the first one was lost."""
    faces, now = [0.0], BodyClient.now
    monkeypatch.setattr(BodyClient, "now", lambda body: (s := now(body)) and replace(s, heading=faces[0]))

    async def run():
        async with house() as h:
            h.teddy.c.call("tether", on=False)
            h.eleven.patience_s = 0.7  # as in his own ears, the second pair is the quicker one

            def told():
                note = AS_THEY_SAY.format("(?:it|`stand`)", "(.*)" + AFTER_THAT.format("bow"))
                return [got[1] for m in h.eleven.got if (got := re.match(note, m.get("text", "")))]

            async def turns(words, **args):
                got = (await ask(h, words, lambda e: e.calls("act", **args)))["result"]
                assert got["doing"].startswith("turning") and got["then"] == ["bow"]
                await soon(lambda: (s := h.hub.body_now()).busy and s.move.startswith(("turn", "quick")), 5)
                await asyncio.sleep(1.8)
                h.eleven.answers.clear()
                return h.hub.body_now().job

            async def then_bows(job, text):
                await soon(lambda: h.hub.body_now().move == "bow", 15)
                assert h.hub.body_now().job == job + 1  # nobody has turned him back
                await soon(lambda: any(text in m.get("text", "") for m in h.eleven.got), 3)
                await soon(lambda: not h.hub.live.talk.row[1], 8)
            job = await turns("Turn left by ninety degrees, and then bow.", move="turn_left", count=90, then=["bow"])
            faces[0] = 40.0
            await ask(h, "A bit further.", lambda e: e.speaks("Very well."))
            assert told() == ["you turn on, 110 degrees in all instead of 90"] and h.hub.body_now().job == job
            assert h.teddy.c.call("job", id=job)["job"]["params"]["heading"] == 110
            faces[0] = 108.0
            await then_bows(job, "You have turned 108 degrees to the left.")

            job = await turns("Turn around, and then bow.", move="turn_right", count=180, then=["bow"])
            faces[0] = 60.0
            began = time.monotonic()
            await ask(h, "That's enough.", lambda e: e.speaks("Very well."))
            assert told()[1:] == [FEET_TOGETHER] and not h.hub.body_now().latched
            await then_bows(job, "You have turned 48 degrees to the right.")
            assert time.monotonic() - began < 12
    asyncio.run(run())


def test_told_to_go_further_he_goes_on_counting(house):
    async def run():
        async with house() as h:
            h.teddy.c.call("tether", on=False)

            async def walks(e, count, **args):
                got = (await e.calls("act", move="walk_forward", count=count, **args))["result"]
                if got["doing"] == SAYING:
                    await e.speaks("I am still learning to walk.", 1.0)
                return got
            await ask(h, "Teddy, walk three steps and count them.", lambda e: walks(e, 3, aloud=True))
            await soon(lambda: (its := h.hub.live.talk.repeats) and its.done == 1, 6)
            got = await ask(h, "Three more steps.", lambda e: walks(e, 3))
            assert got["without_a_stop"] == "3 steps from now on" and got["you_count"] == COUNTS
            await soon(lambda: any("counted them aloud" in m.get("text", "") for m in h.eleven.got), 8)
            assert re.search(r"One\. Two\. Three\. Four\.( Five\.)?$", " ".join(said())), said()
            assert any(re.search(r", [45] steps, without a fall, and you have", m.get("text", "")) for m in h.eleven.got)
            await ask(h, "Now walk two steps.", lambda e: walks(e, 2))
            got = await ask(h, "Three more, and count them.", lambda e: walks(e, 3, aloud=True))
            assert got["doing"] == "walk_forward" and got["you_count"] == COUNTS
            h.eleven.got.clear()
            await soon(lambda: any("3 steps, without a fall, and you have" in m.get("text", "") for m in h.eleven.got), 8)
            assert " ".join(said()).endswith("One. Two. Three.")
    asyncio.run(run())


def test_what_they_want_to_hear_after_a_move_he_says_then(house):
    async def run():
        async with house() as h:
            def told(what):
                return [m for m in h.eleven.got if what in (text := m.get("text", ""))
                        and "the rest of what they asked you for: say something nice." in text]

            async def does(e, *then):
                return (await e.calls("act", move="shrug", then=[*then]))["result"]
            row = "say something nice", "point_left"
            got = await ask(h, "Teddy, shrug, then say something nice, and then point left.", lambda e: does(e, *row))
            assert got["doing"] == "shrug" and got["then"] == [*row]
            await soon(lambda: h.hub.body_now().busy)
            assert not told("") and (await soon(partial(told, "You have done that."), 8))[0]["type"] == "user_message"
            await soon(lambda: not h.hub.body_now().busy, 1)
            before = [m for m in h.eleven.got if m.get("type") in ("user_message", "contextual_update")][-2]["text"]
            assert before.startswith("<senses>shrug: done")
            await h.eleven.speaks("You are good company.", 1.0)
            await soon(lambda: h.hub.body_now().move == "point_left", 4)
            assert 0 < time.monotonic() - h.hub.audio.voice_until + 0.3 < 1
            await soon(lambda: not h.hub.body_now().busy and not h.hub.live.talk.row[1], 8)
            assert len(told("")) == 1

            assert "no such move: moonwalk" in (await ask(h, "Shrug, then moonwalk.", lambda e: does(e, "moonwalk")))["why"]
            got = await ask(h, "Shrug, take two steps, and tell me when you are there.",
                            lambda e: does(e, "walk_forward 2", "tell them that you are there"))
            assert "still learning walk forward" in got["now"] and AND_THEN not in got["now"]
            await soon(lambda: not h.hub.body_now().busy and not h.hub.live.talk.row[1], 12)

            async def beside(e):  # while his body does it, although he has put it behind that
                got = await does(e, "tell the story")
                await e.speaks("Shrugging.\n\nThere once was a robot with a hat.", 1.0)
                return got
            h.eleven.got.clear()
            got = await ask(h, "Teddy, shrug, and tell me a story meanwhile.", beside)
            assert "then" not in got and got["now"] == SAY_NOW.format("tell the story")
            await soon(lambda: said()[-1].endswith("There once was a robot with a hat."))
            await soon(lambda: not h.hub.body_now().busy and not h.hub.live.talk.row[1], 8)
            assert not any("the rest of what they asked" in m.get("text", "") for m in h.eleven.got)

            # he does not say it yet, whether his voice comes first or his words
            for words_first, now, later in (False, "Shrugging.", "It is warm here."), (True, "Up they go.", "I like that hat."):
                async def too_soon(e):
                    await does(e, "say something nice")
                    e.words_first = words_first
                    await e.speaks(f"{now}\n\n{later}", 2.0)
                await h.somebody_says("Teddy, shrug, and then say something nice.", too_soon)
                await soon(lambda: said()[-1] == now)
                assert h.hub.audio.voice_until < time.monotonic()
                h.eleven.got.clear()
                assert (await soon(partial(told, ""), 8))[0]["text"].endswith(f"{ANEW}</senses>")
                await h.eleven.speaks(later, 0.5)
                await soon(lambda: said()[-1] == later)
    asyncio.run(run())


@pytest.mark.parametrize("words_first", [False, True])
def test_he_does_not_say_twice_what_he_is_doing(house, words_first):
    """The first words were on their way when he was told that nobody had heard any."""
    async def run():
        async with house() as h:
            for asks, first, rest, heard in (
                    ("Teddy, shrug", "Shrugging, then.", "Shrugging now. I am moving my shoulders.", ""),
                    ("Once more, please", "Once more, then.", "That was the shrug. Rather a low one.", ""),  # he is still at it
                    ("Shrug higher", "Trying again.", "Trying again. Let me see if they reach my ears this time.", ""),
                    ("Shrug, and what colour do you like?", "Shrugging, then.", "Brown, like a bear.", " Brown, like a bear.")):
                async def says(e, first=first, rest=rest):
                    await e.calls("act", move="shrug")
                    e.words_first = words_first
                    await e.speaks(f"{first}\n\n{rest}", 2.0)
                await h.somebody_says(asks, says)
                await soon(lambda heard=first + heard: said() and said()[-1] == heard, 5)
                await soon(lambda: not h.hub.body_now().busy and not h.hub.live.talk.row[1], 8)
    asyncio.run(run())


def test_nor_what_he_has_said_before_he_did_it(house):
    """ "Smaller ones, then." He asked his body for them, and said: "There. Smaller." (2026-12-29)"""
    async def run():
        async with house() as h:
            for first, after in ("Up they go, then.", "There. Up they go."), ("My shoulders it is.", "And I like brown best."):
                async def says(e, first=first, after=after):
                    e.words_first = True
                    await e.speaks(first, 0.6)
                    await e.calls("act", move="shrug")
                    await e.speaks(after, 0.6)
                await h.somebody_says("Teddy, shrug.", says)
                await soon(lambda: h.hub.body_now().move == "shrug" and h.hub.body_now().busy)
                await soon(lambda: not h.hub.body_now().busy, 8)
                await asyncio.sleep(1.8)
            assert said() == ["Up they go, then.", "My shoulders it is.", "And I like brown best."]

            async def tells(e):  # and news: "My whistle works again.", the whistle, and "My whistle works again." (2027-01-01)
                e.words_first = True
                await e.speaks("My shrug works again.", 0.6)
                await e.calls("act", move="shrug")
                await e.speaks("My shrug works again.", 0.6)
                await e.speaks("Rather a low one.", 0.6)
            await h.hub.live.talk.news("You have mended your shrug.")
            await tells(h.eleven)
            await soon(lambda: said()[3:] == ["My shrug works again.", "Rather a low one."], 5)
    asyncio.run(run())


def test_a_question_beside_a_move_does_not_wait_for_its_end(house):
    """He put the answer behind the turn, 3 of 8 times, and they waited 6 s for it (2026-12-29)."""
    async def run():
        async with house() as h:
            async def asks(text, then):
                return await ask(h, text, lambda e: e.calls("act", move="shrug", then=then))
            got = await asks("Shrug. What's your favourite colour?", ["say the answer"])
            assert "then" not in got["result"] and "say the answer" in got["result"]["now"]
            await soon(lambda: not h.hub.body_now().busy, 8)
            got = await asks("Shrug, and then tell me what your favourite colour is.", ["say the colour"])
            assert got["result"]["then"] == ["say the colour"]
    asyncio.run(run())


def test_what_he_says_first_comes_before_the_move(house):
    async def run():
        async with house() as h:
            async def does(e, text, seconds, **more):
                e.words_first = True
                await e.speaks(text, seconds)
                return (await e.calls("act", move="shrug", then=["point_left"], **more))["result"]
            three = partial(does, text="Three. Two. One.", seconds=1.5)
            got = await ask(h, "Teddy, count down from three, and then shrug.", three)
            assert got["doing"] == SAYING and got["then"] == ["shrug", "point_left"] and not h.hub.body_now().busy
            await soon(lambda: h.hub.body_now().move == "shrug", 4)
            assert 0 < time.monotonic() - h.hub.audio.voice_until + 0.3 < 1
            await soon(lambda: not h.hub.body_now().busy and not h.hub.live.talk.row[1], 8)
            async def both_are_done():
                await soon(lambda: h.hub.body_now().move == "point_left", 8)
                await soon(lambda: not h.hub.body_now().busy and not h.hub.live.talk.row[1], 8)
            line = "Up with my shoulders, then. I have seen people do it."
            assert (await ask(h, "Teddy, shrug.", partial(does, text=line, seconds=2.0)))["doing"] == "shrug"  # meanwhile
            await both_are_done()
            got = await ask(h, "Say something, and then shrug.", partial(does, text=line, seconds=2.0, after=True))
            assert got["doing"] == SAYING and got["now"] == SAID_IT
            await soon(lambda: h.hub.body_now().move == "shrug", 4)
            assert 0 < time.monotonic() - h.hub.audio.voice_until + 0.3 < 1
            await both_are_done()

            # he asks for the move before he says it
            async def before(e, text, seconds, **more):
                got = (await e.calls("act", move="shrug", after=True))["result"]
                e.words_first = not more  # all of a long story is written only when its beginning is to be heard already
                await e.speaks(text, seconds, **more)
                return got
            for what, how in (("Ready, steady, go.", {"seconds": 1.5}),
                              ("He waited all day, and nobody came. " * 3, {"seconds": 1.0, "rest_s": 1.5, "written_s": 1.6})):
                got = await ask(h, "Teddy, say something first, and then shrug.", partial(before, text=what, **how))
                assert got["now"] == SAY_IT and got["doing"] == SAYING and not h.hub.body_now().busy
                await soon(lambda: h.hub.body_now().move == "shrug", 5)
                assert 0 < time.monotonic() - h.hub.audio.voice_until + 0.3 < 1
                await soon(lambda: not h.hub.body_now().busy and not h.hub.live.talk.row[1], 8)

            # stopped before it has begun
            await ask(h, "Teddy, count down, and then shrug.", partial(does, text="Five. Four. Three. Two. One.", seconds=5.0))
            await h.somebody_says("Stop.", seconds=0.8)
            await soon(lambda: h.hub.body_now().latched)
            await soon(lambda: not h.hub.live.talk.row[1])
            await asyncio.sleep(0.5)
            assert not h.hub.body_now().busy and h.hub.live.talk.undone[1] == ["shrug", "point_left"]
    asyncio.run(run())


def test_he_does_not_only_say_that_he_looks(house):
    for text in ("Let me look", "I am looking at tomorrow", "I'll check the news", "One moment", "I will find out",
                 "I will try more", "I'll keep trying other ways"):
        assert PROMISE.search(text), text
    for text in ("I will look after you", "I am looking forward to it", "I'll see you in the morning", "Let me be",
                 "I am looking at you", "You are looking good", "I will try", "I will try again when you ask me to"):
        assert not PROMISE.search(text), text
    for text in ("I can go and look for it, if you like.", "If you want, I can look for it.",
                 "I could build that, if you tell me to.", "No, not yet. I can try it, once you say so. It may take a while."):
        assert talk.offer(text), text
    for text in ("I could look, if you turned the lights off.", "I can go there once you put me down.",
                 "I can try, if you hold me.", "I can find it, walk to it and kick it. I'd need you to put one down for me.",
                 "A little. I can find a ball on the floor and kick it. If you put a ball down, I will go and try."):
        assert not talk.offer(text), text  # they would have to do something first
    for text in ("Bow in one go.", "Teddy, go to the ball.", "Okay, then look for my keys.", "I want you to go to the door.",
                 "The ball is there. Go and get it.", "Let's go for a walk.", "Hello Teddy, walk to the door.",
                 "Be a chicken."):
        assert talk.tells_him_to(text), text
    for text in ("Hi Teddy!", "Hey Teddy, I'm back.", "Look who's back!", "Wake up, Teddy!", "Come on, Teddy!", "Take care.",
                 "Happy New Year, Teddy!", "Let me look at you.", "We walked all day.", "Don't go there.", "My turn.", "No."):
        assert not talk.tells_him_to(text), text
    for text in ("Put it between my hands.", "My hands are up. Put it between them.", "What is it? My hands are ready."):
        assert READY.search(text), text
    for text in ("No. A hot pan would hurt my hands.", "My hands do not close.", "It would go through my hands."):
        assert not READY.search(text), text

    async def run():
        async with house() as h:
            def told():
                return [m for m in h.eleven.got if "you have used no tool" in m.get("text", "")]
            await h.somebody_says("Teddy, will it rain?", lambda e: e.speaks("A moment. I am looking at tomorrow.", 0.4))
            assert (await soon(told))[0]["type"] == "user_message"
            await h.eleven.speaks("I am still looking.", 0.4)
            await soon(lambda: "I am still looking." in said())

            async def feels(e):
                await e.calls("feel")
                await e.speaks("Let me look.", 0.4)
            await ask(h, "And your battery?", feels)
            await soon(lambda: "Let me look." in said())
            await asyncio.sleep(1)
            asks = "I don't know your town. Tell me, and I'll look it up."
            await h.somebody_says("Is the library open?", lambda e: e.speaks(asks, 0.4))
            await soon(lambda: asks in said())
            await asyncio.sleep(1)
            assert len(told()) == 1
            await h.somebody_says("Can you hold this for a second?", lambda e: e.speaks("Put it between my hands.", 0.4))
            assert "between my hands" in (await soon(lambda: told()[1:]))[0]["text"]

            def left():
                return [m["text"] for m in h.eleven.got if "it still comes that day" in m.get("text", "")]
            memory().note("Wake Sam.", "promise", due=time.time() + 9000, say="Up.", every="day", wake=True)
            await h.somebody_says("Tomorrow is a holiday.", lambda e: e.speaks("Shall I leave out the alarm, then?", 0.4))
            await soon(lambda: "Shall I leave out the alarm, then?" in said())
            await asyncio.sleep(1)
            assert not left()
            await h.somebody_says("I'm off tomorrow.", lambda e: e.speaks("I'll leave tomorrow out of it, then.", 0.4))
            assert 'I\'ll leave tomorrow out of it, then.", but nothing has changed' in (await soon(left))[0]
            assert left()[0].count('and day="tomorrow"') == 1
    asyncio.run(run())


def test_he_does_not_change_an_alarm_forever(house):
    async def run():
        async with house() as h:
            memory().note("Wake Sam.", "promise", due=time.time() + 9000, say="Up.", wake=True)
            got = []

            async def again_and_again(e):
                for minute in range(10, 17):
                    got.append(await e.calls("remember", changes=memory().notes()[-1]["id"], remind_at=f"{minute} minutes"))
                await e.speaks("Sixteen minutes, or was it ten?", 0.4)
            await ask(h, "Wake me a little earlier.", again_and_again)
            assert ["enough for one breath" in str(answer) for answer in got] == [False] * 4 + [True] * 3
            assert "due in 13 minutes" in str(got[-1]) or "due in 12 minutes" in str(got[-1])
            await ask(h, "Fourteen.", lambda e: e.calls("remember", changes=memory().notes()[-1]["id"], remind_at="14 minutes"))
            assert 13 * 60 < memory().notes()[-1]["due"] - time.time() <= 14 * 60
    asyncio.run(run())


def test_what_he_has_announced_he_does(house, neck, monkeypatch):
    """"Looking straight. Now the turn." And there was no turn, because he had called for the look alone (2026-12-28)."""
    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])

            def told():
                return [m["text"] for m in h.eleven.got if "you have used no tool" in m.get("text", "")]

            async def only_looks(e):
                await e.calls("look", to="ahead")
                await e.speaks("Looking straight. Now the turn.", 0.4)
            await ask(h, "Look straight ahead, and then turn left.", only_looks)
            assert 'You have said "Now the turn"' in (await soon(told))[0]

            async def does_both(e):
                await e.calls("act", move="nod", then=["shrug"])
                await e.speaks("Yes. Then the shrug.", 0.4)
            await ask(h, "Nod, and then shrug.", does_both)
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            for words, says in (("Tell me about the sun.", "Then the day turns dark."),
                                ("Do you dance?", "Now the light is on."),
                                ("Let's talk about the sun.", "Shining on us as ever.")):
                await ask(h, words, lambda e, says=says: e.speaks(says, 0.3))  # nothing that they have asked his body for
                await soon(lambda says=says: says in said())
            await asyncio.sleep(1.2)
            assert not told()[1:]

            # "Wave." "The sideways one.", and no more. But when Simon has not said it, he is not told to (2027-01-01)
            can = "You can do that: call `act` now with the move that they have named"
            await ask(h, "Squat.", lambda e: e.speaks("No. My knees rest today.", 0.3))
            await ask(h, "Thank you.", lambda e: e.speaks("You are welcome.", 0.3))  # that is the name of a move, too ...
            await ask(h, "Listen to me.", lambda e: e.speaks("I am listening.", 0.3))  # ... and that
            await ask(h, "Listen.", lambda e: e.speaks("Go on, then.", 0.3))
            await ask(h, "Teddy, bow.", lambda e: e.speaks("The low one.", 0.3))
            assert len(await soon(lambda: [m for m in h.eleven.got if can in m.get("text", "")])) == 1
            moved = []
            moving = bus.subscribe("moving", on_event=lambda ev: moved.append(ev.data["move"]))
            # He agrees: his mind is not asked again, and he need not have said all of it before he begins
            await ask(h, "Wave.", lambda e: e.speaks("There. The usual one, and as slow as ever.", 3))
            await soon(lambda: [move for move in moved if move.startswith("wave")])
            assert not [s for s in said() if s.startswith("There. The usual one")]
            await soon(lambda: [s for s in said() if s.startswith("There. The usual one")])
            await ask(h, "Kick.", lambda e: e.speaks("Very well.", 0.3))  # but somebody may stand there
            await soon(lambda: [m for m in h.eleven.got if can in m.get("text", "")][1:])
            assert not [move for move in moved if move.startswith("kick")]
            moving.close()

            # "That seems fair. You will probably win.", and he stood on both legs (2027-01-01). He still waves here
            await ask(h, "Let's see which of us can stand on one leg longer.", lambda e: e.speaks("That seems fair.", 0.3))
            await soon(lambda: [m for m in h.eleven.got if can in m.get("text", "")][2:])

            # "Waving.", and his arm hung down. Or he was sure to fall (2027-01-01)
            await ask(h, "Simon says, take a bow.", lambda e: e.speaks("Simon did not say it. Standing still.", 0.3))
            await ask(h, "Nod.", lambda e: e.speaks("I stand.", 0.3))
            await ask(h, "No, Simon says, clap.", lambda e: e.speaks("Clapping. Listen.", 0.3))
            assert 'You have said "Clapping"' in (await soon(lambda: told()[1:]))[0]
            await ask(h, "Simon says, stand on one leg.", lambda e: e.speaks("I'm still learning that one. I would fall.", 0.3))
            await soon(lambda: [m for m in h.eleven.got if can in m.get("text", "")][3:])
            assert not told()[2:]
    asyncio.run(run())


def test_what_he_cannot_do_yet_he_builds(house, monkeypatch):
    for words in ("Can you whistle?", "You should play chess with me.", "Teach yourself to purr.", "I wish you could read it.",
                  "Would you tell me when it rains?", "Learn to do a handstand."):
        assert WISH.search(words), words
    for words in ("Can you see me?", "Would you like some tea?", "Will you be here tomorrow?", "What is the capital of Peru?"):
        assert not WISH.search(words), words
    for text in ("No. I have a speaker, not lips.", "Not yet. I can build it.", "I cannot do that.", "I don't have a purr."):
        assert CANNOT.search(text), text
    for text in ("Yes. I can dance, too.", "Whistling. Listen.", "I know five waves."):
        assert not CANNOT.search(text), text
    asked = []

    def shop(name, says):
        return lambda *given: asked.append((name, *given)) or says

    def undo(name):
        if name == "the flute":
            raise ValueError("I have built nothing called the flute, but neck, whistle")
        if asked[-1] == ("undo", name):
            raise ValueError("my whistle is out already. Only if they want \"My neck\" out as well: name='neck'")
        return shop("undo", "I take it back.")(name)

    def keep_it():
        asked.append(("keep",))
        raise ValueError("nobody has answered yet: Shall I use it?")

    def more(what, name):
        if name == "purr":
            raise ValueError("I have built nothing called purr, but whistle")
        return shop("more", "Good, I build it like that.")(what, name)
    monkeypatch.setattr(talk, "workshop", SimpleNamespace(
        start=shop("start", {"name": "whistle", "says": "I am on it."}), more=more,
        status=shop("status", "I have been at work on my whistle for two minutes."),
        undo=undo, redo=shop("redo", "I put it back in."), branch=shop("branch", {"name": "b", "says": "I change over."}),
        branches=lambda: "I run main. Beside main there are 2.", keep=keep_it))

    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])

            def told(words):
                return [m for m in h.eleven.got if words in m.get("text", "")]
            await h.somebody_says("Can you hold my hot coffee?", lambda e: e.speaks("No. It is hot.", 0.4))
            await soon(lambda: "No. It is hot." in said())
            await asyncio.sleep(1)
            assert not told("`build` it now")
            await h.somebody_says("Can you whistle?", lambda e: e.speaks("No. I have a speaker, not lips.", 0.4))
            assert (await soon(lambda: told("`build` it now")))[0]["type"] == "user_message"
            await h.eleven.speaks("No. Not yet.", 0.4)
            await soon(lambda: "No. Not yet." in said())
            await asyncio.sleep(1)
            assert len(told("`build` it now")) == 1  # once is enough

            async def builds(e):
                got = await e.calls("build", what="whistle a tune")
                assert got["result"] == {"ok": True, "says": "I am on it.", "now": BUILDS}
                assert "two minutes" in (await e.calls("build", about_it="how_far"))["result"]["you_work_on"]
                assert (await e.calls("build", about_it="more", what="louder"))["result"]["ok"]
                # once is enough, and something else his deeper mind gets all the same
                assert (await e.calls("think", task="Whistle a tune."))["result"] == {"ok": True, "now": BUILDING_IT}
                assert (await e.calls("think", task="Who invented the flute?"))["result"].get("now") != BUILDING_IT
                await e.speaks("I am building it.", 0.4)
            await ask(h, "Then teach yourself to whistle.", builds)
            (_, what, lately), *then = asked
            assert what == "whistle a tune"
            assert "They: Then teach yourself to whistle." in lately and "You: No. Not yet." in lately
            assert then == [("status",), ("more", "louder", "")]
            await soon(lambda: "I am building it." in said())
            await ask(h, "Can you whistle now?", lambda e: e.speaks("Not yet. I am still building it.", 0.4))
            await soon(lambda: "Not yet. I am still building it." in said())

            await ask(h, "Now learn to juggle.", lambda e: e.calls("build"))  # an empty call had built nothing
            assert asked[-1][:2] == ("start", "Now learn to juggle.")

            async def looks_it_up(e):  # that is no work yet
                assert (await e.calls("settings", about="get up"))["result"]["ok"]
                await e.speaks("I will build myself a quicker way up.", 0.4)
            await ask(h, "Get up quicker after a fall.", looks_it_up)
            assert await soon(lambda: told("I will build myself a quicker way up."))

            async def asks(e):  # he waits for their yes
                assert not (await e.calls("settings", about="neck", to="90"))["result"]["ok"]
                await e.speaks("Really? I can't feel when it is stuck.", 0.4)
            await ask(h, "Could you turn your neck further?", asks)
            await soon(lambda: any("feel when it is stuck" in t for t in said()))
            await asyncio.sleep(1)
            assert len(told("`build` it now")) == 1

            bus.publish("built", {"ok": True, "asks": True, "says": "It is ready. Shall I use it?", "show": {"move": "bow"}},
                        src="workshop")  # they have to say yes first
            assert "call `build` with about_it \"keep\"" in (await soon(lambda: told("Shall I use it?")))[0]["text"]
            await h.eleven.speaks("It is ready. Shall I use it?", 0.4)
            keeps = await ask(h, "Yes.", lambda e: e.calls("build", about_it="keep"))
            assert keeps["result"] == {"ok": False, "why": "nobody has answered yet: Shall I use it?"}
            did, moving = [], bus.subscribe("moving", on_event=lambda ev: did.append(ev.data["move"]))
            bus.publish("built", {"ok": True, "says": "I can whistle now.", "show": {"move": "shrug"}}, src="workshop")
            news = (await soon(lambda: told("I can whistle now.")))[0]["text"]
            assert "Tell them just that" in news and SHOWS_IT in news and "When they want it again: `act` with shrug." in news
            once = (await h.eleven.calls("act", move="shrug"))["result"]
            assert once["doing"] == SAYING and once["then"] == ["shrug"] and not once["finished"]  # once is enough
            await h.eleven.speaks("I can whistle now. Look.", 1.2)
            assert h.hub.body_now().move != "shrug"  # his words come first
            await soon(lambda: h.hub.body_now().move == "shrug", 5)
            await soon(lambda: not h.hub.body_now().busy, 12)
            await asyncio.sleep(0.3)
            assert did == ["shrug"] and not h.hub.live.talk.row[1]
            moving.close()
            await ask(h, "Take it back.", lambda e: e.calls("build", about_it="undo"))
            assert asked[-1] == ("undo", "")
            again = await ask(h, "Take it back.", lambda e: e.calls("build", about_it="undo"))
            assert again["result"] == {
                "ok": False, "why": "my whistle is out already. Only if they want \"My neck\" out as well: what='neck'"}
            strange = await ask(h, "And the flute.", lambda e: e.calls("build", about_it="undo", what="the flute"))
            assert strange["result"]["why"].endswith("but neck, whistle")
            there = await ask(h, "Which branches are there?", lambda e: e.calls("build", about_it="branches"))
            assert there["result"]["there_are"].startswith("I run main.")
            back = await ask(h, "No, put it back in.", lambda e: e.calls("build", about_it="redo"))
            assert back["result"] == {"ok": True, "says": "I put it back in.", "now": SAID} and asked[-1] == ("redo", "")
            h.hub.live.talk.taught = {"whistle": {}, "purr": {}}
            await ask(h, "Your whistle should be louder.", lambda e: e.calls("build", about_it="more", what="louder"))
            assert asked[-1] == ("more", "louder", "whistle")  # the one that they name
            await ask(h, "And the purr deeper.", lambda e: e.calls("build", about_it="more"))
            assert asked[-1][:2] == ("start", "And the purr deeper.")  # one that he has not built here
            for given in ({"what": "other ears"}, {}):
                over = await ask(h, "Now that branch.", lambda e, given=given: e.calls("build", about_it="branch", **given))
                assert over["result"] == {"ok": True, "says": "I change over.", "now": CHANGES_OVER}
                assert asked[-1] == ("branch", given.get("what", "main"))
            bus.publish("built", {"ok": False, "says": "My whistle did not work out.", "why": "The sound is missing."},
                        src="workshop")
            assert await soon(lambda: told("My whistle did not work out. The sound is missing."))
            bus.publish("built", {"ok": False, "waits": True, "says": "My whistle has to wait.",
                                  "why": "ChatGPT needs a sign-in."}, src="workshop")
            waits = (await soon(lambda: told("My whistle has to wait. ChatGPT needs a sign-in.")))[0]["text"]
            assert "`think`" in waits and "come to nothing" not in waits

            async def looks_it_up(e):  # a wish about himself that no setting can do
                await e.calls("settings", about="toes")
                await e.speaks("I walk on my feet. There is no setting for that.", 0.4)
            await ask(h, "Walk on your toes from now on.", looks_it_up)
            await soon(lambda: told("`build` it now")[1:], 6)

            for n, words in enumerate(("Bow in one go.", "Can you bow in one go?")):  # and they have asked him for it already
                await ask(h, words, lambda e: e.speaks("I bow in two parts. Shall I change that?", 0.4))
                await soon(lambda: len(told("have asked you for it already")) > n, 6)

            async def asks_back(e):
                await e.calls("settings", about="neck", to="90")
                await e.speaks("It may get stuck. Shall I set it to ninety?", 0.4)
            await ask(h, "Let your neck go to ninety.", asks_back)
            for n, (words, says) in enumerate((
                    ("Go to the red ball.", "I still see no ball. I can go and look for it, if you like."),
                    ("Where is the sofa?", "I can't say, I have no map yet. Say the word, and I'll look around."))):
                await ask(h, words, lambda e, says=says: e.speaks(says, 0.4))
                await soon(lambda n=n: len(told("have asked you for it already")) > n + 2, 6)
            noes = len(told("you cannot do that"))
            for words, says in (("How deep do you bow?", "Thirty degrees. Shall I make it more?"),
                                ("Where is Oslo?", "In Norway. I can look up the way there."),
                                ("Happy New Year, Teddy!", "And to you. I can find things behind my back now, and walk like "
                                 "a zombie. I can't promise that it is steady."),
                                ("How fast can you walk?", "Slowly. The faster walk is not yet something I do."),
                                ("Can you do the dishes?", "No. My hands do not close.")):
                await ask(h, words, lambda e, says=says: e.speaks(says, 0.4))
                await asyncio.sleep(1.5)
            assert len(told("have asked you for it already")) == 4
            assert noes and len(told("you cannot do that")) == noes  # neither of these two is one that a program could change
    asyncio.run(run())


def test_what_he_has_taught_himself_he_does_not_build_once_more(house, monkeypatch):
    """"Tell me when somebody comes in" went to his workshop, although he has `watch_for` (2026-12-29)."""
    built = []
    monkeypatch.setattr(talk, "workshop", SimpleNamespace(
        start=lambda what, lines: built.append(what) or {"name": "it", "says": "I am on it."}))

    async def run():
        async with house() as h:
            await ask(h, "Teddy, hello.", lambda e: e.speaks("Hello.", 0.3))
            h.hub.live.talk.taught = {name: {"name": name, "says": says} for name, says in (
                ("find_thing", 'Look for something: "find my keys".'), ("which_room", 'Say which one: "which room is this?".'),
                ("watch_for", 'Keep an eye out: "tell me when somebody comes in", "keep an eye on the door".'))}
            for words, own, name, args in (
                    ("Tell me when somebody comes in, please.", "watch_for", "build", {"what": "Say when somebody comes in."}),
                    ("Shout if the postman comes.", "watch_for", "build", {"what": "A watch_for that sees the postman."}),
                    ("Do you see my red ball?", "find_thing", "see", {"eye": "around"}),
                    ("I have carried you. Which room is this?", "which_room", "see", {"eye": "around"})):
                got = await ask(h, words, lambda e, name=name, args=args: e.calls(name, **args))
                assert f"you have taught yourself `{own}`" in got["result"]["why"] and not built, words

            async def twice(e):
                await e.calls("build", what="A better watch_for.")
                return await e.calls("build", what="A better watch_for.")
            assert (await ask(h, "Get better at watching.", twice))["result"]["ok"] and built == ["A better watch_for."]
            looks = await ask(h, "Look around. Where is the door?", lambda e: e.calls("see", eye="around"))
            assert looks["result"]["ok"]
    asyncio.run(run())


def test_he_lets_them_show_him_a_move(house, monkeypatch):
    """ "I'll show you a move." "Alright. Go ahead.", and his arms were as stiff as before, 1 of 5 times. Else he said that they
    are loose 3 to 5 s before they were (2027-01-01)."""
    for words in ("Teddy, I'll show you a move.", "Let me teach you a wave.", "I want to teach you a new greeting.",
                  "Can I show you a move?", "I move your arm, and you remember it.", "I'd like to teach you my own wave.",
                  "Can you learn a new wave from me?", "Teddy, learn this!", "I want you to learn this move."):
        assert talk.TEACHES.search(words), words
    for words in ("Show me a move.", "I won't show you a move.", "I will never teach you a wave.", "I'll show you my cat.",
                  "I showed you a move yesterday.", "If I move your arms, does it hurt?", "Can you show me a wave?",
                  "Where did you learn that?", "Learn this poem by heart.", "I have to learn this.", "Learn to juggle."):
        assert not talk.TEACHES.search(words), words
    for words in ("Move my arms as you like.", "My arms are loose.", "Hold my arms still.", "You may take my left arm."):
        assert talk.ARMS_FREE.search(f"I'm ready. {words}"), words
    for words in ("I can move my arms.", "I hold my arms still.", "Shall I raise my arms?", "I stand up and move my arms."):
        assert not talk.ARMS_FREE.search(f"I'm ready. {words}"), words
    asked = []

    def do(name, given, **_):
        asked.append((name, given))
        return {"ok": True, "still": name == "learn_move"}
    monkeypatch.setattr(talk, "abilities", SimpleNamespace(do=do, AbilityError=abilities.AbilityError, known=abilities.known))

    async def run():
        async with house() as h:
            await ask(h, "Teddy, hello.", lambda e: e.speaks("Hello.", 0.3))
            h.hub.live.talk.taught = {fn.__name__: {"name": fn.__name__, "says": inspect.cleandoc(fn.__doc__)}
                                      for fn in (teaching.learn_move, teaching.name_move)}
            await ask(h, "I'll show you a move.", lambda e: e.speaks("Alright. Go ahead.", 0.3))
            await soon(lambda: [m for m in h.eleven.got if m.get("text") == talk.LET_THEM])

            async def lets(e):
                got = (await e.calls("ability", name="learn_move"))["result"]
                assert got["doing"] == "learn move" and got["now"] == talk.HE_TELLS_THEM
                await e.speaks("👋 My arms are yours.", 0.4)
            await ask(h, "No, I want to show you a move myself.", lets)
            await h.hub.live.talk.say(teaching.BEGIN)
            await h.eleven.speaks("My arms are loose. Move them as you like.", 0.4)  # 7 of 7 times he said it once more
            await soon(lambda: teaching.BEGIN in said())
            await ask(h, "I move your arm, and you remember it.", lambda e: e.speaks("Go on, I am holding still.", 0.4))
            await soon(lambda: "Go on, I am holding still." in said())
            assert not [s for s in said() if "My arms are yours" in s or "as you like" in s]
            assert "wave" not in str(h.hub.live.talk.gestures)

            # In the middle of it there is no second one: his arms would become stiff in their hands (2027-01-01)
            async def once_more(e):
                await e.speaks("My arms are loose, as I said. Show me.", 0.4)
                assert (await e.calls("ability", name="learn_move"))["result"]["now"] == talk.STILL_IN_IT
            await ask(h, "See, I move your arm up, and you remember it.", once_more)
            await ask(h, "That one is the royal wave.", lambda e: e.calls("ability", name="learn_move", given="royal wave"))
            await asyncio.sleep(1)
            assert asked == [("learn_move", {}), ("name_move", {"name": "royal wave"})]
            assert len([m for m in h.eleven.got if m.get("text") == talk.LET_THEM]) == 1
            over = {"ability": "learn_move", "ok": True, "says": "I have it.", "s": 0.0}
            h.hub.live.talk.did(bus.Event("did", over, mono=time.monotonic()))
            await soon(lambda: [m for m in h.eleven.got if "I have it." in m.get("text", "")])
            await h.eleven.speaks("That was it. What do you call it?", 0.4)
            await soon(lambda: "That was it. What do you call it?" in said())
            await asyncio.sleep(1)
            assert len([m for m in h.eleven.got if m.get("text") == talk.LET_THEM]) == 1  # the lesson is over

            # They may not hear "Move my arms" before he can, and when he begins with it by himself, he is not told to
            await ask(h, "Now learn this.", lambda e: e.speaks("I'll be still. Move my arms as you like.", 0.4))
            await soon(lambda: [m for m in h.eleven.got if m.get("text") == talk.LET_THEM][1:])

            async def says_it_and_does(e):
                await e.speaks("Here they are. Hold my arms where you want them.", 0.4)
                await e.calls("ability", name="learn_move")
            await ask(h, "Remember one more wave.", says_it_and_does)
            await asyncio.sleep(1)
            assert not [s for s in said() if "Move my arms" in s or "Hold my arms" in s]
            assert len([m for m in h.eleven.got if m.get("text") == talk.LET_THEM]) == 2

            # "What do you call that?" "What would you call it?" "The duck wave.", and it stayed "shown 1" (2027-01-01)
            over["says"] = {"learned": "shown_1", "but": "What do you call that?"}
            h.hub.live.talk.did(bus.Event("did", over, mono=time.monotonic()))
            await ask(h, "That was fun.", lambda e: e.speaks("It was. My elbow agrees.", 0.3))
            await ask(h, "No idea. What would you call it?", lambda e: e.speaks("The duck wave, then.", 0.3))
            await soon(lambda: [m for m in h.eleven.got if m.get("text") == talk.KEEPS_NAME])
            got = await ask(h, "Call it the propeller.", lambda e: e.calls("ability", name="name_move", given="name=propeller"))
            assert got["result"]["now"] == talk.SAID  # any other he may speak of
            await ask(h, "Whatever you say.", lambda e: e.speaks("The propeller it is.", 0.3))
            await asyncio.sleep(1)
            assert len([m for m in h.eleven.got if m.get("text") == talk.KEEPS_NAME]) == 1
    asyncio.run(run())


def test_they_begin_a_lesson_anew(house, monkeypatch):
    """ "No, wrong. Let me start over." He stopped it for good, 2 of 3 times, or went on with what was wrong, and their name for
    the move went to another one (2027-01-01)."""
    asked = []

    def do(name, given, **_):
        asked.append((name, given))
        return {"ok": True, "still": name == "learn_move"}
    monkeypatch.setattr(talk, "abilities", SimpleNamespace(do=do, AbilityError=abilities.AbilityError, known=abilities.known))
    monkeypatch.setattr(lesson, "ANEW_S", 1.5)

    async def run():
        async with house() as h:
            await ask(h, "Teddy, hello.", lambda e: e.speaks("Hello.", 0.3))
            his = h.hub.live.talk
            his.taught = {fn.__name__: {"name": fn.__name__, "says": inspect.cleandoc(fn.__doc__)}
                          for fn in (teaching.learn_move, teaching.name_move)}
            await ask(h, "I'll show you a move.", lambda e: e.calls("ability", name="learn_move"))
            await his.say(teaching.BEGIN)
            await asyncio.sleep(1)

            async def both(e):  # his program is quicker, and it is one lesson
                await soon(lambda: asked == [("learn_move", {}), ("learn_move", "")])
                await e.speaks("From the top, then.", 0.4)
                assert (await e.calls("ability", name="learn_move"))["result"]["now"] == lesson.STILL_IN_IT
            await ask(h, "No, wrong. Let me start over.", both)
            assert [m for m in h.eleven.got if m.get("text") == lesson.SHOWN]

            async def misheard(e):
                e.saying = "That one is the propeller."  # so has the second pair of ears read it
                await asyncio.sleep(0.4)
                await e.calls("ability", name="name_move", given="name=propellor move=shown_1")
            await ask(h, "That one is the propellor.", misheard)
            await asyncio.sleep(1.5)
            await ask(h, "Sorry, my hand slipped. Once more from the beginning.", lambda e: e.speaks("Go on.", 0.3))
            await asyncio.sleep(0.5)
            assert asked[2:] == [("name_move", {"name": "propeller"}), ("learn_move", {"name": "propeller"})]
            assert not {"From the top, then.", "Go on."} & {*said()}

            # "My turn.", and it is his program that asks for a name
            over = {"ability": "learn_move", "ok": True, "s": 0.0, "says": {"learned": "shown_1", "but": teaching.ASKS}}
            his.did(bus.Event("did", over, mono=time.monotonic()))
            await soon(lambda: teaching.ASKS in said())
            await ask(h, "This one is the helicopter.", lambda e: e.calls("ability", name="learn_move", given="helicopter"))
            assert asked[4:] == [("name_move", {"name": "helicopter"})]
            await ask(h, "Hm, that was wrong. Let me show you again.", lambda e: e.calls("ability", name="learn_move"))
            assert asked[5:] == [("learn_move", {"again": True})]
            his.did(bus.Event("did", over, mono=time.monotonic()))
            await soon(lambda: str(h.eleven.got).count(f"You just said aloud: {teaching.ASKS}") == 2)
            await ask(h, "It's the windmill.", lambda e: e.speaks("The windmill. I like it.", 0.3))
            await soon(lambda: [m for m in h.eleven.got if m.get("text") == lesson.KEEPS_NAME])
    asyncio.run(run())


def test_another_move_is_not_the_same_once_more(house, monkeypatch):
    """ "Let me show you another one." That was learned in the place of the good one before it, 2 of 3 times. "That's the royal
    wave.", while they showed it, was lost, 1 of 2 times, and "Up like this, and down." was a name (2027-01-02)."""
    asked = []

    def do(name, given, **_):
        asked.append((name, given))
        return {"ok": True, "still": name == "learn_move"}
    monkeypatch.setattr(talk, "abilities", SimpleNamespace(do=do, AbilityError=abilities.AbilityError, known=abilities.known))

    async def run():
        async with house() as h:
            await ask(h, "Teddy, hello.", lambda e: e.speaks("Hello.", 0.3))
            his = h.hub.live.talk
            his.taught = {fn.__name__: {"name": fn.__name__, "says": inspect.cleandoc(fn.__doc__)}
                          for fn in (teaching.learn_move, teaching.name_move)}

            def over(name):
                asked.clear()
                his.did(bus.Event("did", {"ability": "learn_move", "ok": True, "s": 0.0, "says": {"learned": name}},
                                  mono=time.monotonic()))
            await ask(h, "I want to teach you something.", lambda e: e.speaks("I am listening.", 0.3))
            await soon(lambda: [m for m in h.eleven.got if m.get("text") == lesson.LET_THEM])
            await ask(h, "With my hands.", lambda e: e.calls("ability", name="learn_move"))
            await his.say(teaching.BEGIN)
            await asyncio.sleep(1)

            async def makes_one_up(e):
                got = await e.calls("ability", name="name_move", given="name=arms up and down")
                assert got["result"]["now"] == lesson.STILL_IN_IT
            await ask(h, "Up like this, and down.", makes_one_up)
            await ask(h, "And up again. That's the royal wave.", lambda e: e.speaks("Up again.", 0.3))
            await soon(lambda: len(asked) > 1)
            assert asked == [("learn_move", {}), ("name_move", {"name": "royal wave"})]

            over("royal_wave")
            await ask(h, "Now let me teach you another one.", lambda e: e.calls(
                "ability", name="learn_move", given="again=true"))
            assert asked == [("learn_move", {})]
            over("shown_1")
            await ask(h, "Good. I'll show you one more.", lambda e: e.speaks("I'm listening.", 0.3))
            await soon(lambda: len([m for m in h.eleven.got if m.get("text") == lesson.LET_THEM]) == 2)
            await ask(h, "No, wrong. Let me start over.", lambda e: e.calls("ability", name="learn_move", given="again=true"))
            assert asked == [("learn_move", {})]  # he has not begun with the new one, and the one before it was good
            over("shown_2")
            await ask(h, "I have to correct that one.", lambda e: e.calls("ability", name="learn_move", given="again=true"))
            assert asked == [("learn_move", {"again": "true"})]
    asyncio.run(run())


TAUGHT = '''
from teddypi.abilities import ability
import time

@ability
def roll(sides: int = 6) -> str:
    """Roll a die. sides: how many it has."""
    return f"It is a {sides}."

@ability
def hum(seconds: float = 1.5) -> str:
    """Hum for a while."""
    time.sleep(seconds)
    return "That was my new song."

@ability
def fail():
    """Never works."""
    time.sleep(1.2)
    raise RuntimeError("no string")


@ability
def whistle(tune="", slowly: bool = False):
    """Whistle a tune."""
    time.sleep(1.2 * slowly)
    return {}[tune]
'''


def test_what_he_has_taught_himself(house, monkeypatch, tmp_path):
    """What comes of it at once is the answer to his call, and what takes longer he is told when it is over."""
    (tmp_path / "taught").mkdir()
    (tmp_path / "taught" / "__init__.py").touch()
    (tmp_path / "taught" / "games.py").write_text(TAUGHT)
    monkeypatch.syspath_prepend(str(tmp_path))
    assert values("sides=8, loud = 'yes'") == {"sides": "8", "loud": "yes"} and values("8") == "8"
    assert values("https://example.com/?a=b") == "https://example.com/?a=b"
    can = {"takes": {"properties": {"of": {}, "seconds": {}}}}
    for given, meant in {"of a flock of birds, singing": {"of": "a flock of birds, singing"}, "a lion": "a lion", "": "",
                         "of=birds singing seconds=600": {"of": "birds singing", "seconds": "600"}, "offal": "offal"}.items():
        assert values(given, can) == meant
    for says, reads in (("Hum. " + "la " * 180 + "la.", None), ("Hum. " + "la " * 300, "Hum."), ("la" * 400, "la" * 300 + ".")):
        assert talk.taught_text([{"name": "hum", "says": says}]).endswith(f"\n- `hum`: {reads or says}")

    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])
            host = Host(tmp_path / "taught", "taught")
            threading.Thread(target=host.serve, daemon=True).start()
            did, moving = [], bus.subscribe("moving", on_event=lambda ev: did.append(ev.data["move"]))

            def told(words):
                return [m for m in h.eleven.got if words in m.get("text", "")]

            def does(name, **more):
                async def then(e):
                    got = await e.calls("ability", name=name, **more)
                    await e.speaks("There.", 0.3)
                    return got["result"]
                return then
            await soon(lambda: abilities.known())
            got = await ask(h, "Roll a die.", does("roll", given="sides=8"))
            prompt = h.eleven.prompt
            assert "- `roll` (sides): Roll a die." in prompt and "- `fail`: Never works." in prompt
            assert "which talks, is the model " in prompt and "the deep half is gpt-6.2-sol (ChatGPT) or claude-" in prompt
            assert got["came_of_it"] == "It is a 8." and "Tell them" in got["now"]
            got = await ask(h, "Roll a sword.", does("sword"))
            assert not got["ok"] and "hum, roll" in got["why"] and "`build`" in got["why"]
            assert (await ask(h, "Shrug.", does("shrug")))["doing"].startswith("shrug")  # one of his moves

            async def hums(e):  # as one of his moves, and then something else
                got = await e.calls("act", move="hum", then=["bow"])
                await e.speaks("Listen.", 0.3)
                return got["result"]
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            got = await ask(h, "Hum something, and then bow.", hums)
            assert (got["doing"], got["then"], got["finished"]) == ("hum", ["bow"], False) and "bow" not in did
            assert (await soon(lambda: told("That was my new song.")))[0]["type"] == "user_message"
            await soon(lambda: "bow" in did, 5)
            await soon(lambda: h.hub.body_now().busy)
            await soon(lambda: not (h.hub.body_now().busy or h.hub.live.talk.row[1]), 12)

            async def two_calls(e):  # as his model does it, sometimes the wrong way round
                got = await asyncio.gather(e.calls("act", move="bow", after=True), e.calls("ability", name="hum", given="2"))
                await e.speaks("Listen.", 0.3)
                return got[0]["result"]
            t = h.hub.live.talk
            assert (await ask(h, "Hum, and then bow.", two_calls))["then"] == ["bow"]
            assert t.at_work and t.row[1] == "hum" and not t.turning and did.count("bow") == 1  # not before it is over
            await soon(lambda: did.count("bow") == 2, 5)
            assert not t.at_work
            await soon(lambda: not (h.hub.body_now().busy or t.row[1]), 12)

            def ends(says, after_s):  # one that he began 8 s before this one
                t.did(bus.Event("did", {"ability": "hum", "s": 8 + after_s, "ok": True, "says": says}, mono=now + after_s))
                return t.at_work and t.row[0]
            now = t.at_work["hum"] = time.monotonic()
            t.row = 98, "hum", ["bow"]
            assert ends("Another tempo took its place.", 0.1) == 98 == ends("Those were the first eggs.", 4)
            await soon(lambda: told("Those were the first eggs."))
            ends("The sound has ended: a crackling fire.", 5)  # the rain has taken its place, and nobody needs to hear that
            assert (await soon(lambda: told("a crackling fire")))[0]["type"] == "contextual_update"
            assert not told("Another tempo") and t.at_work.pop("hum")
            t.at_work["go"] = time.monotonic()  # "Go to the ball." And on his way: "Sit down." Nothing has gone wrong
            t.did(bus.Event("did", {"ability": "go", "s": 1, "ok": False, "why": "I was given something else to do"},
                            mono=time.monotonic() + 1))
            assert not (t.at_work or t.wrong)
            t.row, watch = (None, "", []), {"watching_for": "the cat jumps down", "goes_on": True}
            for words in (0, 3):  # "Watching the cat." He has said so already, and it has not jumped
                t.at_work["watch"], t.n_said = time.monotonic(), words
                t.did(bus.Event("did", {"ability": "watch", "s": 1, "ok": True, "says": watch}, mono=time.monotonic() + 1))
                await soon(lambda words=words: len(told("nothing has happened yet")) > (words > 0))
            assert [m["type"] for m in told("nothing has happened yet")] == ["user_message", "contextual_update"]
            t.at_work["watch"] = time.monotonic()  # but from here he does not see the bowl, and that he has not said
            watch["but"] = "I can't see the bowl from here"
            t.did(bus.Event("did", {"ability": "watch", "s": 1, "ok": True, "says": watch}, mono=time.monotonic() + 1))
            only = (await soon(lambda: told("Tell them only this")))[0]
            assert only["type"] == "user_message" and watch["but"] in only["text"] and "watching_for" not in only["text"]
            t.did(bus.Event("did", {"ability": "watch", "ok": False, "why": "I see nothing any more."}, mono=time.monotonic()))
            assert (await soon(lambda: told("can't go on, so tell them: I see nothing")))[0]["type"] == "user_message"
            t.row = 97, "hum", ["bow"]
            await asyncio.to_thread(h.hub.play_sound, wav(tmp_path, 20, 100), "hum")  # that goes on in the background
            await soon(lambda: did.count("bow") == 3, 3)
            await soon(lambda: not (h.hub.body_now().busy or t.row[1]), 12)
            h.hub._end_sound()
            row = t.row = 99, "walk_forward", ["wave"]  # his feet go on while he rolls a die
            assert (await asyncio.to_thread(t._does, "roll", []))["came_of_it"] == "It is a 6." and t.row == row
            t.row = None, "", []
            assert t._gives(["roll sides 6", "bow", "roll 8", "hum"], False) == ["roll", "bow", "roll", "hum"]
            assert t.given["roll"] == [{"sides": "6"}, "8"] and t.given["hum"] == [""]
            t.row, t.given["roll"] = (7, "roll", ["bow", "roll"]), ["8"]  # the first of the two has begun
            assert t._gives(["Roll 4"], True) == ["roll"] and t.given["roll"] == ["8", "4"]
            assert t._gives(["roll", "say a word"], False) == ["roll", "say a word"] and t.given["roll"] == [""]
            t.row = None, "", []
            await soon(lambda: not h.hub.body_now().busy, 12)

            async def longer(e):
                got = await e.calls("act", move="hum 4", then=["bow"])
                await e.speaks("Listen.", 0.3)
                return got["result"]
            assert (await ask(h, "Once more, and then bow.", longer))["doing"] == "hum"
            await h.somebody_says("Stop.", seconds=0.8)
            await soon(lambda: not h.hub.live.talk.at_work)
            await asyncio.sleep(0.3)  # nothing comes after a stop, no bow and no word
            assert did.count("bow") == 3 and not h.hub.live.talk.row[1]
            assert [m["type"] for m in told("That was my new song.")] == ["user_message"] * 2 + ["contextual_update"]
            async def bow_first(e):  # and the other one only when the bow waits for the end of his sentence
                assert (await e.calls("act", move="bow", after=True))["result"]["doing"] == talk.SAYING
                got = await e.calls("ability", name="hum", given="2")
                await e.speaks("Humming, and then the bow.", 0.5)
                return got["result"]
            bows = did.count("bow")
            assert (await ask(h, "Hum something, and take a bow after it.", bow_first))["then"] == ["hum", "bow"]
            await soon(lambda: t.at_work)
            assert t.row[1:] == ("hum", ["bow"]) and did.count("bow") == bows
            await soon(lambda: did.count("bow") > bows, 5)
            await soon(lambda: not (h.hub.body_now().busy or t.row[1] or t.at_work), 12)

            async def and_says(e):  # his model put that between the two, and nobody had asked for it
                return (await e.calls("act", move="bow", then=["say something"]))["result"]
            assert "then" not in await ask(h, "Another bow, and then hum.", and_says)
            await soon(lambda: did.count("bow") > bows + 1, 5)
            await soon(lambda: not (h.hub.body_now().busy or t.row[1]), 12)
            await ask(h, "Now the other one.", does("fail"))
            assert "no string" in (await soon(lambda: told("fail did not work")))[0]["text"]

            # a mistake of his own his workshop puts right, and he says so (2027-01-01)
            async def whistles(e, **more):
                return (await e.calls("ability", name="whistle", **more))["result"]
            assert "KeyError" in (await ask(h, "Whistle.", whistles))["why"]  # nobody is there to put it right
            host.mend = lambda name, why: None
            assert (await ask(h, "Please whistle something.", whistles))["why"] == PUTS_RIGHT
            await ask(h, "Whistle slowly, then.", partial(whistles, given="slowly=yes"))
            assert await soon(lambda: told(f"whistle did not work: {PUTS_RIGHT}"))
            bus.publish("broke", {"ability": "watch", "why": "KeyError"}, src="abilities")
            bus.publish("broke", {"ability": "watch", "why": "KeyError"}, src="abilities")
            await soon(lambda: told("`watch`, does not work just now"))
            await asyncio.sleep(0.2)
            assert len(told("`watch`, does not work just now")) == 1 and not h.hub.news
            moving.close()
            host.end()
    asyncio.run(run())


FOLLOWS = '''
from teddypi.abilities import ability, stopped, wait
from teddypi.core.client import BodyClient, BodyError

@ability
def follow_human(steps: int = 20) -> str:
    """Walk after the person who asks."""
    try:
        BodyClient().act("walk_forward", steps, wait=True, looks=False)
    except BodyError:
        pass
    while wait(0.05):
        pass  # they stand still, and may go on
    return "I have followed you for a metre."
'''


def test_enough_of_following_somebody(house, monkeypatch, tmp_path):
    """His voice had only `stop` for that, which froze him in the middle of a step. And after "stay here" he stood up straight
    and went on following them."""
    (tmp_path / "learnt").mkdir()
    (tmp_path / "learnt" / "__init__.py").touch()
    (tmp_path / "learnt" / "following.py").write_text(FOLLOWS)
    monkeypatch.syspath_prepend(str(tmp_path))

    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])
            h.teddy.c.call("tether", on=False)
            host = Host(tmp_path / "learnt", "learnt")
            threading.Thread(target=host.serve, daemon=True).start()
            await soon(lambda: abilities.known())
            h.eleven.patience_s = 0.7  # as in his own ears, the second pair is the quicker one

            def told(words):
                return [m for m in h.eleven.got if words in m.get("text", "")]

            async def follows(e, tool="act", **how):
                got = await e.calls(tool, **how)
                await e.speaks("Coming.", 0.3)
                return got["result"]
            got = await ask(h, "Follow me, and then bow.", partial(follows, move="follow_human", then=["bow"]))
            assert got["then"] == ["bow"]
            t = h.hub.live.talk
            await soon(lambda: h.hub.body_now().busy)
            got = await ask(h, "That's enough.", partial(follows, move="stand"))  # he does, and his voice asks for it, too
            assert got["then"] == ["bow"] and got["without_a_stop"] == FEET_TOGETHER
            assert told("does `stand` by itself: " + FEET_TOGETHER + AFTER_THAT.format("bow")) and not t.at_work
            await soon(lambda: h.hub.body_now().move == "bow", 5)
            await soon(lambda: not host.calls)
            assert not h.hub.body_now().latched
            assert [m["type"] for m in told("followed you for a metre")] == ["contextual_update"]  # he need not say so
            await soon(lambda: not (h.hub.body_now().busy or t.row[1]), 12)

            await ask(h, "Follow me.", partial(follows, tool="ability", name="follow_human", given="1"))
            await soon(lambda: t.at_work and not h.hub.body_now().busy, 12)
            assert host.calls  # he stands beside them and waits
            await ask(h, "Stay here now.", lambda e: e.calls("act", move="stand"))
            await soon(lambda: not host.calls)
            assert not t.at_work and not abilities.end("follow_human")

            # "A bit to the left": a few steps that way, and then he follows them on
            monkeypatch.setattr(talk, "turned", lambda *_: (True, ""))  # this body has no compass
            await soon(lambda: not (h.hub.body_now().busy or t.row[1]), 12)
            await ask(h, "Follow me.", partial(follows, tool="ability", name="follow_human", given="7"))
            await soon(lambda: h.hub.body_now().move == "walk_forward", 5)
            got = await ask(h, "A bit to the left.", partial(
                follows, move="turn_left", count=15, how="a bit to the left, while still following my human"))
            assert got["doing"] == "turning left" and got["then"] == ["walk_forward 4", "follow_human"]
            await soon(lambda: t.at_work and h.hub.body_now().move == "walk_forward", 15)
            assert t.led_by["follow_human"] == "7" and len(host.calls) == 1
            host.end()
    asyncio.run(run())


def test_what_is_built_while_nobody_talks_he_tells_whoever_is_there(house, monkeypatch):
    async def run():
        async with house() as h:
            spoken = []

            async def say(text):
                spoken.append(text)
            monkeypatch.setattr(h.hub.live, "say", say)
            here = [False]
            for asks in ("someone_near", "stirred"):  # by day and by night
                monkeypatch.setattr(h.hub.engine, asks, lambda s: here[0])
            bus.publish("built", {"ok": True, "what": "my whistle", "says": "I can whistle now."}, src="workshop")
            await soon(lambda: h.hub.news)
            here[0] = True
            bus.publish("built", {"ok": True, "asks": True, "what": "my stop", "says": "Shall I use it?"}, src="workshop")
            await soon(lambda: h.hub.news[1:])
            assert spoken == ["Shall I use it?"]
            assert "my whistle: \"I can whistle now.\" Nobody was there to hear it, so tell them." in h.hub.news[0]
            assert "You have told them. When they say yes, call `build` with about_it \"keep\"." in h.hub.news[1]

            waits = []

            async def pause(**_):
                waits.append(True)
                await asyncio.sleep(20)
            await h.somebody_says("Good evening.", lambda e: e.speaks("Good evening.", 0.3))
            monkeypatch.setattr(h.hub, "pause", pause)
            bus.publish("built", {"ok": True, "what": "my purr", "says": "I can purr now."}, src="workshop")
            await soon(lambda: waits)
            told = len(h.hub.news)
            await h.hub.live.talk.close()  # and it ends before he could tell it
            await soon(lambda: "I can purr now." in "".join(h.hub.news[told:]))
    asyncio.run(run())


def test_all_your_waves_are_all_of_them(house, monkeypatch):
    """He left one out, 1 of 3 times, and then they could not choose it (2027-01-01)."""
    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])

            async def shows(e, move="wave", then=("wave_small", "wave_both", "wave_right", "bow"), **more):
                got = [(await e.calls("act", move=move, then=[*then], **more))["result"]]
                if "then" in got[0] and not more:  # and what he had left out he asks for now
                    got.append((await e.calls("act", move="wave_big", then=["wave_left"], after=True))["result"])
                return got
            asked, again = await ask(h, "Show me all your waves, and then take a bow.", shows)
            six = ["wave", "wave_small", "wave_both", "wave_big", "wave_left", "goodbye", "bow"]  # the first: "wave_right"
            assert [asked["doing"], *asked["then"]] == [again["doing"], *again["then"]] == six and asked["in_all"] == "six"
            talk = h.hub.live.talk
            await soon(lambda: talk.showing[1])
            bus.publish("moving", {"move": "wave_small", "job": 0})
            bus.publish("moving", {"move": "wave_both", "job": 0})
            assert await soon(lambda: talk.saw[2:]) and talk.saw == ["wave_right", "wave_small", "wave_both"]
            # he had counted in a list of his own, and made the big one his usual wave (2027-01-01)
            await ask(h, "I like the second one. Use that one from now on.", lambda e: e.calls(
                "settings", about="usual wave", to="wave_both"))
            assert usual.of("wave") == "wave_small"
            await ask(h, "Now the third one again, please.", lambda e: e.calls("act", move="wave_right"))
            assert talk.row[1] == "wave_both"
            await ask(h, "Now every wave but the small one, please.", lambda e: e.calls(
                "act", move="wave_left", then=["wave_big", "wave_both"]))
            assert h.hub.live.talk.row[1:] == ("wave_left", ["wave_big", "wave_both"])

            async def one_by_one(e):  # so he did it once: three times the first, and then a call for each
                await e.speaks("Left first.", 0.2)
                assert not (await e.calls("act", move="kick_left", then=["kick_sideways"]))["result"]["ok"]
                got = (await e.calls("act", move="kick_left", count=3, after=True))["result"]
                return got, (await e.calls("act", move="kick_right", after=True))["result"]
            await ask(h, "That will do for now.", lambda e: e.calls("act", move="stand"))
            await soon(lambda: not talk.row[1])
            waves = talk.saw
            got, more = await ask(h, "Show me all your kicks!", one_by_one)
            assert got["in_all"] == "four" and got["then"][-3:] == more["then"][-3:] == [
                "kick_left_hard", "kick_right", "kick_right_hard"] and "kick_left 3" not in got["then"]
            assert await soon(lambda: talk.showing[1] == ["kick_left"]) and talk.saw is waves  # of one there is no choice
            bus.publish("moving", {"move": "kick_left_hard", "job": 0})
            assert await soon(lambda: talk.saw == ["kick_left", "kick_left_hard"])
            await ask(h, "Do the first one again, please.", lambda e: e.calls("act", move="kick_left"))
            assert talk.row[1] == "kick_left"  # that had been a wave
    asyncio.run(run())


def test_a_bit_slower_and_with_the_other_hand(house, monkeypatch):
    """He makes a new move out of the one they have seen and does it, and "always like that" makes it his usual one."""
    asked = []

    def vary(move, **how):  # the lab's part, and there is no lab here
        asked.append((move, how))
        if move == "bow" and "swings" in how:
            raise BodyError("he cannot do that: nothing goes to and fro in it")
        time.sleep(0.3)
        if how.get("tempo", 1) > 3:
            raise BodyError("he cannot do that: his joints go no further")
        made, of = {"wave": "wave_left", "clap": "shrug"}.get(move, "wave_small"), "clap" if move == "clap" else "wave_right"
        return {"move": made, "description": "with the right hand, slower", "like": {"move": of, "tempo": 0.8}, "seconds": 3}

    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])
            did, moving = [], bus.subscribe("moving", on_event=lambda ev: did.append(ev.data["move"]))

            def told(words):
                return [m for m in h.eleven.got if words in m.get("text", "")]

            async def slower(e, how="a bit slower", **more):
                got = await e.calls("act", move="wave", how=how, **more)
                await e.speaks("Slower, then.", 0.4)
                return got["result"]
            await h.somebody_says("Nobody in particular.", lambda e: e.speaks("No.", 0.3))
            await soon(lambda: "No." in said())
            body = h.hub.live.talk.body
            rows, like = body.moves(), {"like": {"move": "wave_right", "tempo": 0.8}}
            monkeypatch.setattr(body, "vary", vary)
            monkeypatch.setattr(body, "moves", lambda: [m | like if m["name"] == "wave_left" else m for m in rows])
            t = time.monotonic()
            got = await ask(h, "Wave at me, a bit slower.", slower)
            assert got["doing"] == "wave, a bit slower" and not got["finished"] and time.monotonic() - t < 1.5
            await soon(lambda: "wave_left" in did, 8)
            assert asked == [("wave", {"tempo": 0.8})]
            assert told("call `settings` with about \"usual wave\" and to \"wave_left\"")
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            # than what they have just seen, and not bigger once more because he says all that they have ever wished
            await ask(h, "Even slower.", lambda e: slower(
                e, "slower and bigger, though faster than usual", then=["bow"]))
            assert await soon(lambda: asked[1:]) == [("wave_left", {"tempo": 0.71})]
            # his joints go no slower: he is told, and bows all the same
            assert await soon(lambda: told("no different from before"), 5)
            await soon(lambda: "bow" in did, 8)
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            assert "wave_small" not in did

            async def always(e):
                got = await e.calls("settings", about="usual wave", to="like that")
                await e.speaks("From now on.", 0.4)
                return got["result"]
            assert (await ask(h, "Always wave like that.", always))["usual wave"] == "wave_left"
            await soon(lambda: did.count("wave_left") == 2, 8)
            await soon(lambda: not h.hub.live.talk.row[1], 12)  # a name that stands for another move ends, too
            back = await ask(h, "Back to the normal one.", lambda e: e.calls("settings", about="usual wave", to="default"))
            assert back["result"]["usual wave"] == "wave_right" and not asked[2:]
            await soon(lambda: "wave_right" in did, 8)
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            await ask(h, "The other hand, please.", lambda e: slower(e, "slower, with the left hand"))
            assert await soon(lambda: asked[2:]) == [("wave_left", {"other_hand": True})]
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            await ask(h, "Even slower, and with both arms.", lambda e: e.calls("act", move="wave_both", how="even slower"))
            assert await soon(lambda: asked[3:]) == [("wave_both", {"tempo": 0.57})]  # than that one, and not than usual
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            await ask(h, "Clap three times.", lambda e: e.calls("act", move="clap", count=3))  # and not all of it three times
            assert await soon(lambda: asked[4:]) == [("clap", {"swings": 3})]
            await soon(lambda: not h.hub.live.talk.row[1], 12)

            async def no_way(e):
                got = await e.calls("act", move="wave", how="upside down")
                await e.speaks("Not like that.", 0.4)
                return got["result"]
            assert "`build` it" in (await ask(h, "Wave upside down.", no_way))["why"]
            got = await ask(h, "Do your drum roll upside down, and then bow.", lambda e: e.calls(
                "act", move="drums", how="upside down", then=["bow"]))
            assert "`build` it" in got["result"]["why"] and got["result"]["and_all_the_same"] == "bow"
            h.hub.noises["drums"] = "a drum roll on a snare drum", np.zeros(OUT_RATE, np.int16)
            got = await ask(h, "Give me a drum roll, and then bow.", lambda e: e.calls(
                "act", move="drums", how="a drum roll", then=["bow"]))
            assert got["result"]["ok"] and got["result"]["then"] == ["bow"]
            await soon(lambda: not h.hub.live.talk.row[1], 25)
            assert "but" in (await ask(h, "Nod slowly.", lambda e: e.calls("act", move="nod", how="slowly")))["result"]
            await soon(lambda: not h.hub.live.talk.row[1], 12)
            await ask(h, "Bow twice.", lambda e: e.calls("act", move="bow", how="twice"))
            assert (await soon(lambda: h.hub.live.talk.row[1] == "bow" and h.hub.live.talk.repeats)).n == 2
            await soon(lambda: not h.hub.live.talk.row[1], 25)
            n = len(asked)  # of a move that somebody has shown him, three swings long, they would have seen two
            monkeypatch.setattr(body, "moves", lambda: [m | {"tags": ["shown"]} if m["name"] == "shrug" else m for m in rows])
            await ask(h, "Do that shrug twice.", lambda e: e.calls("act", move="shrug", how="twice"))
            assert (await soon(lambda: h.hub.live.talk.row[1] == "shrug" and h.hub.live.talk.repeats)).n == 2
            assert len(asked) == n
            moving.close()
    asyncio.run(run())


@pytest.mark.parametrize("words, numbers", [
    ("slower", {"tempo": 0.71}), ("a tiny bit slower", {"tempo": 0.8}), ("much slower", {"tempo": 0.5}),
    ("faster", {"tempo": 1.4}),
    ("half as fast", {"tempo": 0.5}), ("not so fast", {"tempo": 0.71}), ("that was too big", {"size": 0.71}),
    ("don't move that fast", {"tempo": 0.71}), ("there is no need to hurry", {"tempo": 0.71}),
    ("no rush, take your time", {"tempo": 0.71}),
    ("don't you want to do that faster", {"tempo": 1.4}),
    ("a little bigger, and slower", {"size": 1.25, "tempo": 0.71}), ("twice as big", {"size": 2.0}), ("deeper", {"size": 1.4}),
    ("smaller, and with the other hand", {"size": 0.71, "other_hand": True}), ("with your left hand", {"other_hand": True}),
    ("with your right hand", {}), ("five times to and fro", {"swings": 5}), ("only twice", {"swings": 2}),
    ("99 times", {"swings": 12}),
    ("like a queen", {"tempo": 0.71}), ("a bit livelier", {"tempo": 1.25, "size": 1.25}), ("upside down", {}), ("once", {})])
def test_their_words_in_numbers(words, numbers):
    assert changes(words, "wave hello with the right hand") == numbers


def test_he_says_how_he_is_set_and_changes_it(house, monkeypatch):
    row = {"name": "neck sideways", "value": 20, "unit": "degrees", "says": "How far his head turns."}
    asked, changed = [], []

    def change(name, to, why, by, default):
        if to == "warm":
            raise ValueError("neck sideways needs a number")
        if to == "20":
            return {"ok": True, "name": name, "was": 20, "is": 20, "unit": "degrees", "note": "it was that already"}
        if not asked:
            asked.append(name)
            return {"ok": False, "ask": "It broke there once. Really 50 degrees?"}
        changed.append((name, to, why))
        return {"ok": True, "name": name, "was": 20, "is": 50, "unit": "degrees", "show": "shrug", "after": ["teddyd"]}
    monkeypatch.setattr(talk, "settings", SimpleNamespace(
        find=lambda words: [row] if "neck" in words.lower() else [], change=change, spoken=settings.spoken,
        undo=lambda: {"ok": True, "name": "neck sideways", "was": 50, "is": 20, "unit": "degrees"}, lately=lambda n: [],
        KEEP=9))
    monkeypatch.setattr(talk, "accounts", SimpleNamespace(look=lambda: None, says=lambda: "Claude has half of the week left."))

    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])

            async def sets(words, **args):
                return (await ask(h, words, lambda e: e.calls("settings", **args)))["result"]
            got = await sets("How far does your neck go?", about="neck limit")
            assert got["settings"] == [{"name": "neck sideways", "is": "20 degrees", "what": "How far his head turns."}]
            got = await sets("Let it go to fifty.", about="neck limit", to="50")
            assert not got["ok"] and got["settings"][0]["name"] == "neck sideways" and got["now"] == WHICH and not asked
            got = await sets("Make it warm.", about="Neck sideways", to="warm")
            assert got["why"] == "neck sideways needs a number" and "`build` it" in got["now"]
            got = await sets("Turn it in one go.", about="neck sideways", to="20")
            assert got["it_was"] == "20 degrees" and got["now"] == AS_BEFORE and "`build` it" in AS_BEFORE
            got = await sets("Fifty, I said.", about="neck sideways (degrees)", to="50")
            assert not got["ok"] and got["why"].endswith("Really 50 degrees?") and 'to "50"' in got["now"] and not changed
            got = await sets("Yes.", about="neck sideways", to="50")
            assert got["neck sideways"] == "50 degrees" and got["it_was"] == "20 degrees" and changed == [
                ("neck sideways", "50", "Yes.")] and got["but_only_after_a_new_start_of"] == ["teddyd"]
            await soon(lambda: h.hub.body_now().move == "shrug", 5)  # and he shows it at once
            assert (await sets("Take that back.", undo=True))["neck sideways"] == "20 degrees"
            assert "you were made" in (await sets("What have you changed?"))["settings"]
            assert (await sets("How much of your plans is left?", about="plans"))["is_left"].startswith("Claude has half")
            got = await sets("How do you know that you are falling?", about="falling")  # and how he works
            assert "fall" in got["how_you_work"] and not got["how_you_work"].startswith("[") and got["now"] == IN_HIS_WORDS
            got = await sets("Which model are you?", about="which model")  # and not the first setting that has one in it
            assert "quick half" in got["how_you_work"] and got["now"] == IN_HIS_WORDS
            got = await sets("Where is your neck set?", about="neck limit")
            assert "how_you_work" not in got and got["now"] == IS_SET
            assert (await sets("Turn your head quicker, please.", about="neck limit"))["now"] == SET_OR_BUILD
    asyncio.run(run())


def test_what_he_plays_lasts_until_it_is_over_or_somebody_says_stop(house, monkeypatch):
    """Without a conversation, too: then one begins with what somebody says beside it. After three minutes without a word his
    metronome fell silent, and after half a minute a "Stop." did not end it."""
    from teddypi.voice import service

    async def run():
        async with house() as h:
            hub, speaker = h.hub, h.hub.audio.speaker

            async def plays():
                assert (await asyncio.to_thread(hub.play_music, "lullaby"))[0] > 20
                await asyncio.sleep(service.READ_LATE_S + 0.1)

            async def says(text):
                h.eleven.saying, h.level = text, 6000
                await asyncio.sleep(0.3 * len(text.split()) + 0.4)
                h.level = 200

            def nobody_talks(seconds):
                s = hub.engine.social
                for t in ("addressed_t", "teddy_spoke_t", "gesture_t", "handled_t", "typed_t"):
                    setattr(s, t, getattr(s, t) - seconds)
            await plays()
            assert hub.voice == "off" and hub.reading and len(speaker.tune)
            await says("What are you playing?")
            await soon(lambda: h.eleven.got and h.eleven.got[-1] == {"type": "user_message", "text": "What are you playing?"})
            assert "you are playing \"Brahms' lullaby\"." in h.eleven.prompt and len(speaker.tune)
            nobody_talks(100)
            await says("Stop.")
            await soon(lambda: not len(speaker.tune))
            await soon(lambda: h.eleven.got[-1].get("text", "").startswith("Stop. <senses>You are quiet now"))
            assert not hub.body_now().latched  # nobody knows whom that was for

            await soon(lambda: not hub.audio.sounds)
            await plays()
            left = len(speaker.tune)
            await h.eleven.ears[-1].close()  # the line breaks, and is back
            await soon(lambda: len(h.eleven.ears) == 2 and 48_000 < len(speaker.tune) < left)
            monkeypatch.setattr(service, "TALK_IDLE_S", 0.5)
            await asyncio.sleep(2.2)
            assert hub.voice == "on" and len(speaker.tune)
            speaker.end_tune()
            await soon(lambda: hub.voice == "off")

            await plays()
            hub.fall_asleep()
            await says("That is a nice one.")
            await asyncio.sleep(1)
            assert hub.voice == "off" and len(speaker.tune)  # nobody has called him
            await says("Stop.")
            await soon(lambda: not len(speaker.tune) and not hub.sound)
    asyncio.run(run())


def test_he_dances_to_the_music_in_the_room(house, monkeypatch):
    """When he hears its beat, or when they speak of it. Else to a tune of his own, and nothing waits (2026-12-29)."""
    began, over, plays = [], threading.Event(), {"beat": None, "why": "the music is over"}

    def dance(self, ears, enough_s=45.0):
        began.append(enough_s)
        while not over.wait(0.02):
            ears.beat()  # he would do another one only if this hears something
        if plays["why"] == "none":
            time.sleep(0.3)
            raise BodyError("I hear no music with a beat")
        return {"danced": ["dance_5_in_time", "dance_disco_in_time", "dance_5_in_time"], "a_minute": 118, "why": plays["why"]}
    monkeypatch.setattr(BodyClient, "dance", dance)

    async def run():
        async with house() as h:
            try:
                await dances(h)
            finally:
                over.set()  # or his thread would never end

    async def dances(h):
        monkeypatch.setattr(h.hub.music, "beat", lambda: plays["beat"])

        def told(words):
            return [m for m in h.eleven.got if words in m.get("text", "")]

        async def asks(text, tool="act", **args):
            got = {}

            async def does(e):
                got.update((await e.calls(tool, **args or {"move": "dance"}))["result"])
                await e.speaks("All right.", 0.2)
            await ask(h, text, does)
            return got

        def lasts():
            return talk.dances_until - time.monotonic()
        await soon(lambda: h.hub.music.loud() > 0)  # the microphone feeds his ears

        # "I can't yet, my body is still learning that. I can build it": to him it was something that he has not (2026-12-29)
        got = await asks("Dance to this!", "build", what="Dance in time with the music that is playing in the room.")
        talk = h.hub.live.talk
        assert got["doing"] == LISTENING and "listen for the beat" in got["now"] and "to dance to music" in got["now"]
        got = await asks("For two minutes, and then bow.", move="dance", then=["bow"])
        assert got["doing"] == LISTENING and got["then"] == ["bow"] and len(began) == 1  # he goes on listening
        plays["beat"] = Beat(0.5, 0.0)
        await soon(lambda: talk.row[1] == DANCING)
        assert 115 < lasts() < 125
        over.set()
        await soon(lambda: h.hub.body_now().move == "bow")
        assert not [m for m in told("You have danced") if m["type"] == "user_message"]  # the bow comes first
        await soon(lambda: not h.hub.body_now().busy and not talk.row[1], 10)

        over.clear()
        got = await asks("Dance!", move="dance_5")
        assert got["doing"] == DANCING and len(began) == 2 and 40 < lasts() < 46
        over.set()
        await soon(lambda: len(told("You have danced to the music, 118 beats a minute: dance 5, dance disco.")) == 2)
        note = told("You have danced")[1]
        assert note["type"] == "contextual_update" and "the music was over" in note["text"]

        over.clear()
        got = await asks("Dance for ten seconds.", move="dance_to_music", how="for ten seconds")
        assert got["doing"] == DANCING and len(began) == 3 and 5 < lasts() < 11 and "but" not in got
        got = await asks("Faster, and don't stop!", move="dance_to_music", how="faster")
        assert got["doing"] == DANCING and len(began) == 3 and lasts() > 590 and got["but"] == AS_IT_PLAYS
        assert (await asks("Now wave.", move="wave", after=True))["but"] == DANCE_ENDS  # not when it is over
        await soon(lambda: h.hub.body_now().move == "wave_right")
        await asyncio.sleep(0.2)
        assert not told("something else came first") and talk.row[1] == "wave"  # and he dances no further
        await soon(lambda: not h.hub.body_now().busy, 10)

        plays.update(beat=None, why="none")
        over.set()
        await asks("Dance to that song!")
        note, = await soon(lambda: told("hear no music with a beat"))
        assert note["type"] == "user_message"  # that he says
        for text, move in ("Dance with me.", "dance"), ("Show me how you dance.", "dance_to_music"), (
                "Dance to your own music.", "dance"):
            assert (await asks(text, move=move))["doing"] == "dance"
        assert (await asks("Can you dance to music?", "build", what="Hear music and dance to its beat."))["doing"] == "dance"
        plays["beat"] = Beat(0.5, 0.0)
        assert (await asks("Dance the disco.", move="dance_disco"))["doing"] == "dance_disco"  # that one they have named
        assert len(began) == 4
    asyncio.run(run())


def test_he_knows_whether_music_plays(house, monkeypatch):
    """ "Do you hear the music?" He looked for it with his eyes, and said that there is none. And when it was over he said that
    he still hears it (2026-12-29)."""
    plays = {"beat": Beat(0.5, 0.0), "loud": 1.0}
    monkeypatch.setattr("teddypi.voice.talk.HEARS_S", (60.0, 0.0))
    monkeypatch.setattr("teddypi.voice.talk.MUSIC_S", 0.05)

    async def run():
        async with house() as h:
            for name, does in {"beat": lambda: plays["beat"], "loud": lambda lately_s=0: plays["loud"],
                               "forget": lambda: plays.update(beat=None)}.items():
                monkeypatch.setattr(h.hub.music, name, does)

            def told():
                return [m["text"] for m in h.eleven.got if m["type"] == "contextual_update" and "music" in m["text"]]
            await ask(h, "Do you hear the music?", lambda e: e.speaks("Hm.", 0.2))
            assert "You hear music in the room, about 120 beats a minute." in h.eleven.prompt
            plays["beat"] = Beat(0.51, 0.0)
            await asyncio.sleep(1)
            assert not told()
            plays["beat"] = Beat(0.7, 0.0)
            await soon(told)
            plays["beat"] = None  # he has just talked himself: that says nothing
            await asyncio.sleep(0.5)
            talk = h.hub.live.talk
            talk.they_said.append("Dance with me.")
            assert talk._to_what(["dance"]) == ["dance_to_music"]
            plays.update(beat=Beat(0.7, 0.0), loud=0.2)  # what he has heard before still has a beat
            await soon(lambda: len(told()) == 2)
            assert "about 86 beats a minute" in told()[0] and told()[1] == "<senses>You hear no music any more.</senses>"
            await asyncio.sleep(0.3)
            assert len(told()) == 2 and talk._to_what(["dance"]) == ["dance"]
            for text, told_ in ("But I'll dance alongside you.", PROMISED), ("I'll dance when the music is on.", ""):
                assert talk._leaves_it(text) == told_
            talk.they_said.append("Can you dance to music?")
            assert talk._leaves_it("I can try. It leads, and I follow.") == ""
            assert "`dance_to_music`" in talk._leaves_it("Not yet. I could build it.")
    asyncio.run(run())


def test_he_dances_to_his_own_music_box(house, monkeypatch):
    heard = []

    def dance(self, ears, enough_s=45.0):
        heard.append((ears.beat(), ears.loud(0.4)))
        while beat := ears.beat():
            time.sleep(0.02)
        heard.append((beat, ears.loud(0.4)))
        return {"danced": ["dance_5_in_time"], "a_minute": 184, "why": "the music is over"}
    monkeypatch.setattr(BodyClient, "dance", dance)

    async def run():
        async with house() as h:
            async def plays(e):  # "And the dance goes with it", he said, and stood there (2026-12-29)
                got = (await e.calls("act", move="play_jingle_bells"))["result"]
                assert got["then"] == ["dance_to_music"]
                await e.speaks("Bells.", 0.2)
            await ask(h, "Play Jingle Bells and dance.", plays)
            await soon(lambda: heard)
            beat, loud = heard[0]
            assert beat.period_s == pytest.approx(60 / 184) and loud == 1 and h.hub.sound
            assert abs(beat.off(h.hub.sound[1] + SPEAKER_S)) < 1e-6 and not h.teddy.moves()
            h.hub._end_sound()  # "stop"
            assert await soon(lambda: heard[1:]) == [(None, 0.0)]

            for i, (text, args) in enumerate([
                    ("Put on a song and dance with me.", {"move": "dance"}),  # and the song came after the dance
                    ("Now play something else, and dance to that.", {"move": "dance_little", "then": ["play_tune"]})], 1):
                async def puts_on(e, args=args):
                    got = (await e.calls("act", **args))["result"]
                    assert got["doing"].startswith("playing") and got["then"] == ["dance_to_music"]
                    await e.speaks("There.", 0.2)
                await ask(h, text, puts_on)
                await soon(lambda i=i: heard[2 * i:])
                assert heard[2 * i][0] and h.hub.box.plays()
                h.hub._end_sound()
                await soon(lambda i=i: heard[2 * i + 1:])
    asyncio.run(run())


def test_he_plays_a_tune_without_the_dance(house, monkeypatch):
    async def run():
        async with house() as h:
            speaker, tunes = h.hub.audio.speaker, h.hub.tunes
            await soon(lambda: tunes.get("dance_disco") is not None)
            await ask(h, "Teddy, hello.", lambda e: e.speaks("Good morning."))
            await soon(lambda: h.hub.reading)
            got = [(await asyncio.to_thread(h.hub.play_music, name))[1] for name in ("", "", "lullaby")]
            assert got[0] in {f'"{s.says}"' for s in songs.SONGS.values()} and got[1:] == [
                "the tune of a dance of yours", '"Brahms\' lullaby"']  # in turns, or what he is asked for
            got = (await ask(h, "Teddy, play some music and shrug.", lambda e: e.calls(
                "act", move="play_tune", then=["shrug"])))["result"]
            assert got["doing"].startswith('playing "') and got["takes_about_s"] > 10 and got["then"] == ["shrug"]
            assert len(speaker.tune)
            await soon(lambda: h.hub.body_now().busy)
            await soon(lambda: not h.hub.body_now().busy, 8)
            assert len(speaker.tune)  # the music goes on
            h.eleven.answers.clear()
            await h.somebody_says("That is enough of that.", lambda e: e.speaks("The music has stopped.", 0.5))
            await soon(lambda: h.eleven.got[-1].get("text") == PLAYS_ON.format("The music has stopped."))
            assert len(speaker.tune)
            await h.somebody_says("Stop.", seconds=0.8)
            await soon(lambda: not len(speaker.tune))
            await asyncio.sleep(1.8)
            await asyncio.to_thread(h.hub.play_music, "lullaby")
            monkeypatch.setattr(abilities, "known", lambda: [
                {"name": "sound", "says": "Any sound.", "takes": {"properties": {"of": {}, "seconds": {}}}}])
            h.eleven.answers.clear()
            got = (await ask(h, "Okay, quiet now, please.", lambda e: e.calls(
                "ability", name="sound", given="of=a lullaby, seconds=1")))["result"]
            assert got["now"] == ENOUGH  # one second of it over the rest would end nothing
            await soon(lambda: not len(speaker.tune))
    for says in ("Quiet.", "Off.", "The birds have gone.", "The sea has stopped.", "It's quiet now.", "The fire is out."):
        assert IS_QUIET.search(says.rstrip(".")), says
    for says in ("Something quiet, then.", "A quiet rain.", "Turning it off.", "The sea, then."):
        assert not IS_QUIET.search(says.rstrip(".")), says
    asyncio.run(run())


def test_his_drums_are_heard(house, monkeypatch):
    made = []

    async def run():
        async with house() as h:
            speaker = h.hub.audio.speaker
            monkeypatch.setattr(sounds, "GESTURES", {"drums": ("a drum solo", 9)})  # longer than the move
            monkeypatch.setattr(sounds, "made", lambda of, s: made.append(of) or np.full(int(s * sounds.RATE), 0.2, np.float32))
            await ask(h, "Teddy, hello.", lambda e: e.speaks("Good morning."))
            h.hub.new_dance.set()
            await soon(lambda: "drums" in h.hub.noises)
            assert "what they hear is a drum solo)" in moves_text(h.hub.live.talk.body, h.hub.noises)
            await ask(h, "Play the drums.", lambda e: e.calls("act", move="drums"))
            await soon(lambda: len(speaker.tune))
            assert h.hub.body_now().move == "drums" and made == ["a drum solo"]
            await soon(lambda: not h.hub.body_now().busy, 9)
            await soon(lambda: not len(speaker.tune), 0.5)  # it ends with the move
            h.hub.play_along(bus.Event("moving", {"move": "drums_2"}, mono=time.monotonic()))  # the same, but quicker
            assert len(speaker.tune)
            h.hub.play_along(bus.Event("moved", {"move": "drums_2"}, mono=time.monotonic()))
            monkeypatch.setattr(sounds, "GESTURES", {"swim": ("a splash", 1)})
            monkeypatch.setattr(sounds, "made", lambda *_: 1 / 0)
            h.hub.new_dance.set()
            await ask(h, "Now the drums once more.", lambda e: e.calls("act", move="drums"))
            await soon(lambda: len(speaker.tune))
            await h.somebody_says("Stop.", seconds=0.8)
            await soon(lambda: not len(speaker.tune))
    asyncio.run(run())


def wav(folder, seconds, loud):
    with wave.open(str(path := folder / f"{loud}.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(np.full(int(seconds * 24000), loud, "<i2").tobytes())
    return str(path)


def test_a_door_bell_is_heard_over_the_rain_and_his_drums_too(house, tmp_path):
    async def run():
        async with house() as h:
            hub, speaker = h.hub, h.hub.audio.speaker

            async def plays(seconds, loud, *how):
                assert await asyncio.to_thread(hub.play_sound, wav(tmp_path, seconds, loud), *how) == seconds
                return len(speaker.tune) / OUT_RATE, speaker.tune.max(), hub.sound[2]
            assert (await plays(60, 1000, "rain"))[1:] == (1000, "`rain`")
            left, loud, what = await plays(1, 3000, "bell", True)
            assert left > 58 and loud == 3500 and speaker.tune[-1] == 1000 and what == "`rain`"
            assert hub.ears_until > time.monotonic() + 55  # "Stop" ends the rain too
            hub.noises["drums"] = "a drum roll", np.full(OUT_RATE, 5000, np.int16)
            for topic in "moving", "moved":
                hub.play_along(bus.Event(topic, {"move": "drums"}, mono=time.monotonic()))
                assert len(speaker.tune) > 57 * OUT_RATE and speaker.tune.max() == 5000 + loud // 2
            assert await plays(5, 2000, "sea") == (pytest.approx(5, abs=0.2), 2000, "`sea`")  # that takes its place
    asyncio.run(run())


def test_the_songs_of_his_music_box(monkeypatch):
    for name, s in songs.SONGS.items():
        beats, bars = [b for _, b in songs.notes(s.melody)], s.chords.split()
        assert sum(beats) == s.bar * len(bars), name  # no note is missing
        sound = songs.song(name)
        assert sound.dtype == np.int16 and 10 < len(sound) / 48000 < 60 and np.abs(sound).max() < 20000
    for month, day, first in ((12, 24, "jingle_bells"), (12, 31, "auld_lang_syne"), (1, 1, "auld_lang_syne"),
                              (7, 4, "ode_to_joy")):
        monkeypatch.setattr(songs.time, "localtime", lambda: SimpleNamespace(tm_mon=month, tm_mday=day))
        assert songs.lately()[0] == first and "birthday" not in songs.lately()


def test_a_move_that_goes_wrong_leaves_his_story_alone():
    """Both had one name: he was told that he had gone on with t, h, e ..."""
    async def run():
        talk = ElevenTalk(Brain(), ROUTE, Account(ROUTE))
        told, talk.loop, talk.rest = [], asyncio.get_running_loop(), "the kettle sang all night"
        talk.body = SimpleNamespace(now=lambda: None)
        talk.hub.last_stop_t = NEVER
        talk._tell = lambda text, answer, about="": asyncio.sleep(0, told.append(text))
        talk._begin = lambda move, count, then: {"ok": True}
        talk.went_wrong("bow: did not begin. my left knee is too hot", "bow", ["bow", "wave"])
        await soon(lambda: told)
        assert told[-1].endswith("too hot. You have gone on with: wave.</senses>") and talk.rest == "the kettle sang all night"
    asyncio.run(run())


def test_from_the_floor_he_gets_up_first_and_knows_it():
    """He said "Up." after two seconds and stood after fifteen (2026-12-23)."""
    state = SimpleNamespace(kneeling=False, sitting=True, lying=False, goals=())
    talk = ElevenTalk(Brain(), ROUTE, Account(ROUTE))
    talk.body = SimpleNamespace(teddyd=SimpleNamespace(job=lambda job: {"state": "done"}), now=lambda: state,
                                moves=lambda: [{"name": n} for n in ("stand", "bow", "lie_down")],
                                call_tool=lambda tool, args: {
        "ok": True, "job": 7, "doing": args["move"], "takes_about_s": 1.3})
    for state.lying in (False, True):
        state.sitting = not state.lying
        got = talk._act("stand", 0, [])
        assert got["doing"] == "getting up from the floor" and "takes_about_s" not in got
        assert talk._act("bow", 0, [])["doing"] == "getting up from the floor, and then bow"
    assert talk._act("lie_down", 0, [])["takes_about_s"] == 1.3  # he lies already
    state.lying = False
    assert talk._act("bow", 0, [])["doing"] == "bow"


def test_he_says_what_came_of_a_daydream(house, monkeypatch):
    """The first move that came of it, or that none did. He used to keep quiet then, and his human waited."""
    kinds = {"crouch": "crouch N cm down", "sway": "sway N cm to both sides"}

    def lab(self, op, about=None, **_):
        if op == "dream" and about not in kinds:
            raise BodyError(f"he can dream about: {', '.join(kinds)}")
        return {"moves": {"moves": []}, "dreams": {"about": kinds}, "dream": {"asked": True}}[op]
    monkeypatch.setattr("teddypi.core.client.LabClient.call", lab)

    async def run():
        async with house() as h:
            async def dream(e, meanwhile="Very well.", about="crouch"):
                h.eleven.got.clear()
                assert (await e.calls("daydream", about=about))["result"]["thinking_about"] == "crouch"
                await e.speaks(meanwhile)

            async def news(*came: str, over: list[str] | None) -> list[tuple[str, str]]:
                for name in came:
                    effect, _, far = name.rpartition("_")
                    bus.publish("dreamed", {"name": name, "effect": effect, "value": float(far[0]), "says": ""}, src="lab")
                bus.publish("dreaming", {"state": "thinking", "about": "crouch"}, src="lab")
                if over is not None:
                    for about in ("left_foot_up", "crouch"):  # somebody else has asked for the one
                        bus.publish("dreaming", {"state": "over", "about": about, "found": over}, src="lab")
                bus.publish("home", {"text": "The door opened."})
                await soon(lambda: any("door" in m.get("text", "") for m in h.eleven.got))
                await h.hub.pause()  # he does not speak up in the middle of a sentence
                await asyncio.sleep(0.1)
                return [(m["type"], m["text"]) for m in h.eleven.got if "daydream" in m.get("text", "")]

            async def had(e):
                assert "`act`" in (await e.calls("daydream", about="wave_left"))["result"]["why"]
                assert "crouch, sway" in (await e.calls("daydream", about="crouch, then sway"))["result"]["why"]  # which one?
            await ask(h, "Teddy, dream up a wave.", had)
            assert "For `daydream`: crouch, sway." in h.eleven.prompt and not h.hub.live.busy()

            await ask(h, "Then a new way to crouch.", partial(dream, about="a new crouch"))
            told = await news("left_foot_up_7cm", "crouch_4cm", "crouch_3cm", over=None)
            assert sorted(kind for kind, _ in told) == ["contextual_update", "user_message"]  # he speaks up once ...
            assert all(("crouch_4cm" in text) == ("offer" in text) == (kind == "user_message") for kind, text in told)
            assert h.hub.live.busy()  # ... and the conversation stays open until he is through with it
            assert {"left_foot_up_7cm", "crouch_4cm"} <= h.hub.live.talk.learns  # his body has never done them
            h.eleven.got.clear()
            (kind, text), = await news("crouch_5cm", over=["crouch_4cm", "crouch_3cm", "crouch_5cm"])
            assert kind == "user_message" and "crouch_5cm" in text and not h.hub.live.busy()  # and once more for a better one

            await ask(h, "Try again.", dream)
            (kind, text), = await news(over=[])
            assert kind == "user_message" and "Nothing came of it" in text and NOT_TWICE not in text
            for _ in range(2):  # reminded of it once: he would dream, find nothing and promise more all night
                await h.eleven.speaks("I will try more.", 0.3)
                await asyncio.sleep(1.5)
                assert sum("nothing has begun" in m.get("text", "") for m in h.eleven.got) == 1
            await ask(h, "Again, and a joke.", partial(dream, meanwhile="A robot goes to the doctor. " * 3))
            (kind, text), = await news(over=[])
            # else he tells the joke once more
            assert text.endswith(f"what I can do already{NOT_IN_A_DREAM}.{NOT_TWICE}</senses>")
            await ask(h, "Again, and a story.", partial(dream, meanwhile="On a rock in the sea there was a light, and..."))
            (kind, text), = await news(over=[])
            assert text.endswith(f"what I can do already{NOT_IN_A_DREAM}.{FINISH}</senses>")
            await ask(h, "And again.", dream)
            (kind, text), = await news(over=["crouch_4cm"])  # not new, but better
            assert kind == "user_message" and "better than before: crouch_4cm" in text
            h.eleven.got.clear()
            assert not await news("crouch_6cm", over=["crouch_6cm"])  # nobody has asked

            async def two(e):
                h.eleven.got.clear()
                assert "instead_of" not in (await e.calls("daydream", about="crouch"))["result"]
                assert (await e.calls("daydream", about="sway"))["result"]["instead_of"] == "crouch"
            await ask(h, "Think about crouching and about swaying.", two)
            assert not await news(over=[])  # the one he has dropped
    asyncio.run(run())


def test_a_pose_set_by_hand_is_kept_at_once_and_nothing_moves(house, monkeypatch):
    def keep(self):
        if self.now().tilt > 90:
            raise BodyError("I am not on my feet")
        return {"tilt_deg": 2.7, "changed": {"joint": "left_knee", "deg": 38}}
    monkeypatch.setattr(BodyClient, "keep_stance", keep, raising=False)
    monkeypatch.setattr(BodyClient, "forget_stance", lambda self: {}, raising=False)

    async def run():
        async with house() as h:
            bus.publish("felt.limb_moved", {"text": "Someone is moving my left leg."}, src="teddyd")
            await soon(lambda: h.hub.engine.handled())

            async def save(e):
                moved = h.teddy.moves()
                assert (await e.calls("keep_stance"))["result"] == {
                    "ok": True, "tilt_deg": 2.7, "changed": {"joint": "left_knee", "deg": 38},
                    "you_stand": "like this from now on, after every move",
                    "now": "If they want no answer, end your turn without a word. Else one word. When they say it again, "
                           "save it again: their hands may have moved you by then."}
                bus.publish("felt.limb_moved", {"text": "Someone is moving my right leg."}, src="teddyd")
                again = await soon(lambda: [m for m in h.eleven.got if "another pose" in m.get("text", "")])
                assert len(again) == 1 and again[0]["type"] == "contextual_update"  # he knows it, and says nothing
                assert (await e.calls("keep_stance", undo=True))["result"]["you_stand"].endswith("before")
                hands = h.hub.live.talk.hands
                assert not await hands._gesture("wave_left") and h.teddy.moves() == moved  # no gesture undoes it
                monkeypatch.setattr(BodyClient, "now", lambda self: SimpleNamespace(tilt=100))
                assert (await e.calls("keep_stance"))["result"] == {"ok": False, "why": "I am not on my feet"}
                done.set()
            done = asyncio.Event()
            await h.somebody_says("Fine. Keep this one, please.", save)
            await asyncio.wait_for(done.wait(), 5)
    asyncio.run(run())


def test_he_talks_as_loud_as_he_is_told_to(house, capsys):
    async def run():
        async with house() as h:
            async def softer(e):
                async def volume(**how):
                    return (await e.calls("volume", **how))["result"]
                assert await volume(to="softer") == {
                    "ok": True, "you_talk_at": "30 percent", "now": "A word, so that they hear it."}
                assert (await volume(to="whisper"))["you_talk_at"] == "10 percent"
                assert (await volume(percent=1))["you_talk_at"] == "5 percent"
                assert await volume(to="softer") == {
                    "ok": False, "why": "you talk at 5 percent already, softer nobody would hear you"}
                assert "stop" in (await volume(percent=100))["music"]
                assert "louder you cannot" in (await volume(to="louder"))["why"]
                assert (await volume(to="normal"))["you_talk_at"] == "50 percent, as loud as usual"
                assert (await volume(percent=60))["you_talk_at"] == "60 percent"
            await ask(h, "Not so loud, please.", softer)

        async with house() as h:  # he was switched off and on again
            assert h.hub.audio.speaker.percent == 60
            assert [await asyncio.to_thread(cli.main, ["volume", how]) for how in ("normal", "20%", "quiet")] == [0, 0, 1]
            assert h.hub.audio.speaker.percent == 20
            assert capsys.readouterr().out == "50 percent, before 60\n20 percent, before 50\n"
    asyncio.run(run())


@pytest.mark.parametrize("about, kind", [
    ("walk", "walk"), ("a quicker way to walk", "walk"), ("walk_forward", "walk"), ("walking backwards", "walk_back"),
    ("walk fast", "walk_fast"), ("turn_left", "turn"), ("a quicker way to turn left", "turn"), ("turn slowly", "slow_turn"),
    ("step sideways", "side_step"), ("a dance with a turn", "dance"), ("dance, then crouch", ""), ("wave_left", ""),
    ("you walk too slowly", "walk"), ("step_left", "side_step"), ("come back quicker", "")])
def test_what_kind_of_dream_somebody_means(about, kind):
    from teddypi.lab.steps import KINDS
    from teddypi.voice.talk import WAY_TO

    assert WAY_TO.keys() == KINDS.keys()
    assert talk.dream_of(about, ["crouch", "dance", *KINDS]) == kind


def test_better_steps_take_him_longer_than_a_talk(house, monkeypatch):
    """What he had found before he was asked is his answer. What comes later he tells by himself, also when the talk is over."""
    found, text = [], "Worked out a better way to walk ahead in a daydream: 40 percent quicker. My body has not tried it yet"
    kinds = {"crouch": "crouch N cm down", "walk": "a better, quicker way to walk ahead", "turn": "", "slow_turn": "",
             "walk_fast": ""}

    def lab(self, op, about=None, **_):
        for quicker in found if op == "dream" else ():
            bus.publish("dreamed", {"name": "new_walk_forward", "effect": about, "value": quicker, "text": text})
        return {"moves": {"moves": []}, "dreams": {"about": kinds}, "dream": {"asked": True},
                "practise": {"moves": ["walk", "crouch_4cm"], "minutes": 5}}[op]
    monkeypatch.setattr("teddypi.core.client.LabClient.call", lab)

    async def run():
        async with house() as h:
            async def dream(e, about="a quicker way to walk"):
                got.append((await e.calls("daydream", about=about))["result"])
                await e.speaks("I will think about it.", 0.4)
            got, says = [], []
            await ask(h, "Teddy, dream up a quicker way to walk.", dream)
            assert "than you do now: turn, walk." in h.eleven.prompt and got[0]["thinking_about"] == "walk"
            assert "five to ten minutes" in got[0]["it_takes"] and got[0]["finished"] is False
            assert not h.hub.live.busy() and "better steps (walk)" in h.hub.lately()  # the talk may end meanwhile
            h.eleven.got.clear()
            bus.publish("dreamed", {"name": "new_walk_forward", "effect": "walk", "value": 40, "text": text})
            told = (await soon(lambda: [m for m in h.eleven.got if "40 percent" in m.get("text", "")]))[0]
            assert told["type"] == "user_message" and "Ask them whether you shall" in told["text"]
            assert "ask them first" in (await h.eleven.calls("practise"))["result"]["why"]  # he had walked off, 1 of 7 times
            assert "nobody has asked" in (await h.eleven.calls("act", move="turn_left", count=180))["result"]["why"]
            h.hub.live.talk.go(h.hub.live.talk.tell("Yes, try it."))  # typed. Spoken it is the same
            await soon(lambda: "Yes, try it." in str(h.eleven.got))
            assert (await h.eleven.calls("practise"))["result"]["will_try"]

            found[:] = [40]
            await ask(h, "And a quicker one still?", dream)
            assert got[-1]["you_have_found_already"] == text and got[-1]["now"] == talk.THEN_TRY[False]
            for line, kind in (("Make your fast walk better, and show me.", "walk_fast"), ("Learn to walk faster.", "walk")):
                await ask(h, line, partial(dream, about="walk_fast"))
                assert got[-1]["thinking_about"] == kind and got[-1]["now"] == talk.THEN_TRY[True]
            await ask(h, "Dream up a quicker walk, maybe with your knees bent.", partial(dream, about="walk"))
            assert got[-1]["now"] == talk.THEIR_IDEA  # no daydream does that
            nothing = h.hub.live.talk.came_of(bus.Event("dreaming", {"state": "over", "about": "walk"}))
            assert talk.LOOKS_ON in nothing and "that is what you build" in nothing
            h.eleven.got.clear()
            for quicker, kind in ((30, "contextual_update"), (55, "user_message")):  # only a better one is worth a word
                bus.publish("dreamed", {"name": "new_walk_forward", "effect": "walk", "value": quicker, "text": f"{quicker} %"})
                assert (await soon(lambda: [m for m in h.eleven.got if f"{quicker} %" in m.get("text", "")]))[0]["type"] == kind

            await ask(h, "Can you get up any faster after a fall?", partial(dream, about="walk"))
            assert "`build` it" in got[-1]["why"]  # he had dreamed about walking then
            monkeypatch.setattr(talk, "turns_quickly", lambda: False)
            await ask(h, "Learn to turn better.", partial(dream, about="turn"))
            assert got[-1]["thinking_about"] == "slow_turn" and got[-1]["instead_of"] == "walk"

            async def show(e):
                trying = (await e.calls("act", move="new_walk_forward", count=3))["result"]
                assert trying["doing"] == "practising" and trying["will_try"] == [talk.ON_CARPET.format("walk"), "crouch_4cm"]
            await ask(h, "Show me your new way to walk.", show)
            t, compared = h.hub.live.talk, {"what": "walk", "legs": []}
            for topic, data, news in (
                    ("practising", {"state": "begins", "moves": 2}, True), ("learned", compared, True),
                    ("practising", {"state": "over", "tried": 1}, False), ("learned", compared, True),
                    ("practising", {"state": "over", "tried": 2}, True), ("practising", {"state": "over", "tried": 1}, True),
                    ("learned", {"what": "walk", "better": False}, True),  # his own way has thrown him too often since
                    ("practising", {"state": "over", "tried": 1}, True), ("learned", compared, True),
                    ("practising", {"state": "over", "tried": 1, "why": "I could not try my new way to turn here"}, True)):
                assert t.practised(bus.Event(topic, data)) is news  # which way is better he has told already
            assert "`act` with walk_forward" in t.came_of(bus.Event("learned", {"what": "walk", "better": True}))
            assert not t.came_of(bus.Event("learned", {"what": "walk", "better": False}))

            found.clear()
            await ask(h, "One more try with your walk.", dream)
            await h.hub.sleep_voice("quiet")
            monkeypatch.setattr(type(h.hub.live), "say", lambda self, text: says.append(text) or asyncio.sleep(0))
            monkeypatch.setattr(h.hub.engine, "someone_near", lambda s: True)
            monkeypatch.setattr(h.hub.engine, "stirred", lambda s: True)
            bus.publish("dreamed", {"effect": "walk", "value": 40, "says": "a better way to walk ahead"})
            await soon(lambda: says)
            assert says == ["In my head I have found a better way to walk ahead. It is 40 percent quicker. Shall I try it on "
                            "the carpet?"]
            assert "You have told them. When they say yes, call `practise`." in h.hub.news[-1]
            bus.publish("dreaming", {"state": "over", "about": "walk", "found": ["new_walk_forward"]})
            await soon(lambda: not h.hub.dream.about)
            assert len(says) == 1 and "better steps (walk)" not in h.hub.lately().replace(h.hub.news[-1], "")
    asyncio.run(run())


def test_too_slow_for_them_he_looks_for_a_better_way(house, monkeypatch):
    """"Can you walk any faster?" "No." But he can look for a way in his head. And what he says he will build, he builds."""
    async def run():
        async with house() as h:
            def told(words):
                return [m for m in h.eleven.got if m.get("type") == "user_message" and words in m.get("text", "")]
            await ask(h, "Teddy, can you walk any faster than that?", lambda e: e.speaks("No. That is as fast as I go.", 0.4))
            assert await soon(lambda: told('`daydream` about "walk" now'))
            h.eleven.got.clear()
            await ask(h, "You walk too slowly.", lambda e: e.speaks("Which part of it is too slow?", 0.4))
            assert await soon(lambda: told('`daydream` about "walk" now'))
            h.hub.live.talk.pace = talk.Pace(True, True, True, t=time.monotonic())  # he has just turned
            await ask(h, "Faster!", lambda e: e.speaks("I can try, but I may fall.", 0.4))
            assert await soon(lambda: told('`daydream` about "turn" now'))

            async def thinks(e):  # "make them faster in my programs"
                got.append((await e.calls("think", task="How to turn quicker?"))["result"])
                await e.speaks("I will look for one.", 0.4)
            got = []
            await ask(h, "Can you turn any quicker?", thinks)
            assert not got[0]["ok"] and '`daydream` about "turn" now' in got[0]["why"]
            await ask(h, "How do you find a better way to walk?", lambda e: e.speaks("In my head, and I can't tell more.", 0.4))
            h.hub.dream = talk.Dream("walk", time.monotonic() + 60)  # he is looking for just that already
            await ask(h, "Can you walk any quicker?", lambda e: e.speaks("No, I have not found it.", 0.4))
            await ask(h, "Can you whistle?", lambda e: e.speaks("No. Not yet.", 0.4))
            assert await soon(lambda: told("`build` it now")) and len(told("`daydream`")) == 2
            await h.eleven.speaks("Then I will build it.", 0.4)
            assert await soon(lambda: told('said "Then I will build it."'))
            monkeypatch.setattr(talk.workshop, "running", lambda: at_work)
            at_work = [{"name": "purr"}]
            await ask(h, "Can you purr, too?", lambda e: e.speaks("I am building it.", 0.4))
            at_work = []
            await ask(h, "And can you hum?", lambda e: e.speaks("I am building that, too.", 0.4))
            assert await soon(lambda: told('said "I am building that, too."')) and not told('said "I am building it."')
            only = "They are short. If you have an idea, I will build it."
            await ask(h, "Tell me about your legs.", lambda e: e.speaks(only, 0.4))
            await soon(lambda: only in said())
            await asyncio.sleep(1.2)
            assert not told("They are short")
    asyncio.run(run())


def test_his_own_way_to_walk_is_how_he_walks(house, monkeypatch, tmp_path):
    """It has won on his carpet, so he is not learning it. "Walk like before", and he does, until they want it back."""
    from teddypi.core.files import keep
    from teddypi.lab.moves import file_digest, read_file

    def found(name: str, says: str) -> None:
        row = read_file(usual.MOVES / "walk_forward.json") | {"numbers": {"stride": 1.3}, "description": says}
        for folder in user_dir(), tmp_path / "user":  # his body program has its own in tests
            keep(path := folder / "moves" / f"{name}.json", row)
            keep(path, row | {"verified": row["verified"] | {"digest": file_digest(path)}})

    def vary(move, **how):
        assert (move, how) == ("walk_forward", {"tempo": 1.4})
        raise BodyError("his steps get no longer than that")

    async def run():
        found("my_walk_forward", "walk ahead my own way, 1.5 times as quickly as I was made to")
        found("new_walk_forward", "walk ahead my own way, twice as quickly as I was made to")
        usual.change("walk_forward", "my_walk_forward")
        async with house() as h:
            async def set_to(e, to):
                got.append((await e.calls("settings", about="usual walk_forward", to=to))["result"])
            got = []
            h.teddy.c.call("tether", on=False)  # three steps each time
            await ask(h, "Teddy, are you there?", lambda e: e.speaks("Yes."))
            assert "walk_forward (walk ahead my own way, 1.5 times" in h.eleven.prompt
            assert "my_walk_forward" not in h.eleven.prompt and "new_walk_forward" not in h.eleven.prompt
            assert "how to walk ahead my own way, twice as quickly as I was made to. `practise`" in h.eleven.prompt
            assert not h.hub.live.talk.learns & {"walk_forward", "my_walk_forward"}
            await ask(h, "Walk like before.", partial(set_to, to="default"))
            assert got[-1]["usual walk_forward"] == "walk_forward" and "you_show_it" in got[-1]
            await soon(lambda: not h.hub.body_now().busy, 30)
            await ask(h, "No, your own way is better.", partial(set_to, to="my_walk_forward"))
            assert got[-1]["usual walk_forward"] == "my_walk_forward" == usual.of("walk_forward")
            monkeypatch.setattr(h.hub.live.talk.body, "vary", vary)
            await ask(h, "Always walk quickly from now on.", partial(set_to, to="walk_fast"))
            assert not got[-1]["ok"] and '`daydream` about "walk" now' in got[-1]["why"]  # his steps get no longer
            await ask(h, "Like you did in your dream.", partial(set_to, to="new_walk_forward"))  # his carpet decides that
            assert usual.of("walk_forward") == "my_walk_forward"
            usual.change("walk_forward")
            await ask(h, "I liked your own way better.", partial(set_to, to="own"))
            assert got[-1]["usual walk_forward"] == "my_walk_forward" == usual.of("walk_forward")
            await ask(h, "Walk like you used to.", lambda e: e.calls("settings", to="default"))  # which one he leaves out
            assert usual.of("walk_forward") == "walk_forward"
            await soon(lambda: not h.hub.body_now().busy, 30)
            await ask(h, "From now on walk like a penguin.", partial(set_to, to="walk_penguin"))
            assert got[-1]["usual walk_forward"] == "walk_penguin" == usual.of("walk_forward") and "you_show_it" in got[-1]
            await ask(h, "Walk normally again.", partial(set_to, to="default"))
            assert got[-1]["usual walk_forward"] == "walk_forward" == usual.of("walk_forward")
    asyncio.run(run())


@pytest.fixture
def stretched(monkeypatch, tmp_path):
    """Longer and shorter steps as the lab makes them, in a moment and without a check. What it was asked for."""
    from teddypi.lab.moves import file_digest, read_file

    def vary(move, **how):
        asked.append((move, how))
        time.sleep(2 if how == {"size": 0.5} else 0.3)  # tiny ones take him longer
        plain, was = re.fullmatch(r"(\D+?)(?:_(\d+))?", move).groups()
        stride = round(min(1.6, int(was or 100) / 100 * [*how.values()][0]), 1)
        if was == f"{100 * stride:.0f}":
            raise BodyError("his steps get no longer than that")
        name = plain if stride == 1 else f"{plain}_{100 * stride:.0f}"
        row = read_file(usual.MOVES / f"{plain}.json") | {"numbers": {"stride": stride}, "description": "Walk another way."}
        row["like"] = {"move": plain} | ({"tempo": stride, "size": stride} if stride != 1 else {})
        went = {k: v * stride if k.endswith("_m") else v for k, v in row["verified"]["travel"].items()}
        for folder in (user_dir(), tmp_path / "user") * (stride != 1):  # his body program has its own in tests
            keep(path := folder / "moves" / f"{name}.json", row)
            keep(path, row | {"verified": row["verified"] | {"digest": file_digest(path), "travel": went}})
        bus.publish("skill_saved", {"name": name})
        return {"move": name, "description": "Walk with other steps.", "seconds": 1, "like": row["like"]}
    asked = []
    monkeypatch.setattr(BodyClient, "vary", lambda self, move, **how: vary(move, **how))
    return asked


@pytest.fixture
def walks(house, stretched):
    """He is told to walk, and this is what his body did: `await go(line, "walk_forward_140", move=...)`. Only the first walk
    is a real one of his simulated body, because that takes some seconds."""
    @asynccontextmanager
    async def talking():
        async with house() as h:
            def pretends(move, count=1):
                done = {"job": next(jobs), "move": move, "result": "done"}
                threading.Timer(0.1, bus.publish, ["moved", done]).start()
                return {"id": done["job"]}

            async def go(line, *does, tool="act", **args):
                went.clear()
                stretched.clear()
                args = args if tool != "act" else {"move": "walk_forward"} | args
                got = (await ask(h, line, lambda e: e.calls(tool, **args)))["result"]
                assert await soon(lambda: went[len(does) - 1:] or not does, 20) and went == [*does], line
                talk = h.hub.live.talk
                talk.body.act, talk._gives_up = pretends, lambda *a: ""
                return got
            went, jobs = [], iter(range(9000, 9999))
            moved = bus.subscribe("moved", on_event=lambda ev: went.append(ev.data["move"]))
            await ask(h, "Teddy, are you there?", lambda e: e.speaks("Yes."))
            h.hub.live.talk.body.teddyd.call("tether", on=False)
            yield SimpleNamespace(h=h, go=go, talk=h.hub.live.talk, went=went)
            moved.close()
    return talking


@pytest.mark.parametrize("heard, wants", [
    ("Take bigger steps.", {"size": 1.4}), ("Not such big steps.", {"size": 0.71}), ("Ten tiny steps, please.", {"size": 0.5}),
    ("Take a tiny bit bigger steps.", {"size": 1.25}), ("Turn left, and then walk two steps, small ones.", {"size": 0.71}),
    ("Can you take a giant step?", {"size": 2.0}), ("Walk to me with long strides.", {"size": 1.4}),
    ("Slower!", {"tempo": 0.71}), ("Walk a bit faster.", {"tempo": 1.25}), ("Walk slowly.", {}), ("Take three steps.", {}),
    ("Take a small step back.", {}), ("Walk a bit longer.", {}), ("Take a short walk.", {}), ("No more big steps.", {})])
def test_which_steps_they_want(heard, wants):
    assert strides("", heard) == wants


@pytest.mark.parametrize("heard, walk", [
    ("Come here like a zombie", "zombie"), ("Come to me like penguins do", "penguin"), ("Walk to me like an old man", "old"),
    ("Come here, old friend", ""), ("Sneak up to me", "sneak"), ("come here like a burglar", "sneak"),
    ("Walk to me as if you were on a catwalk", "model"), ("Don't come here like a zombie", ""), ("Come here like a monkey", ""),
    ("Come to me as fast as you can", ""), ("Come over here in your zombie walk", "zombie")])
def test_like_whom_he_is_to_come(heard, walk):
    moves = Path(__file__).parents[1] / "data" / "moves"
    his = {m: json.loads((moves / f"{m}.json").read_text())["description"] for m in LIKE}
    assert as_who(heard, his, heard=True) == (f"walk_{walk}" if walk else "")
    assert as_who("walk_gorilla", his) == as_who("like a gorilla", his) == "walk_gorilla"


@pytest.mark.parametrize("heard, n", [
    ("Two big steps to the left.", 2), ("Can you take a giant step?", 1), ("In two minutes, take three steps.", 3),
    ("March twelve steps on the spot.", 12), ("Take a few steps.", 0), ("Take two steps back, no, three steps.", 0),
    ("Three more like that.", 3), ("Three more push-ups, and then walk.", 0)])
def test_how_many_steps_they_name(heard, n):
    assert how_many(heard) == n


@pytest.mark.parametrize("heard, ones", [
    ("I like the second one. Use that one from now on.", [2]), ("I don't like the second one. Use the third.", [3]),
    ("The third was better than the first.", [3]), ("Why don't we take the last one?", [0]), ("Number three, please.", [3]),
    ("Do the first one again, and then the fifth wave.", [1, 5]), ("The fourth one. Yes, the fourth one!", [4]),
    ("Wait a second.", []), ("Do it a second time.", []), ("Look at the second door.", []), ("I like the first two.", []),
    ("The second you see Kim, wave.", []), ("The last but one.", []), ("All but the first one.", []),
    ("Wave at the first one who comes in.", []), ("The first one you did, please.", [1])])
def test_which_of_those_they_have_seen_they_mean(heard, ones):
    assert which_ones(heard) == ones


def test_he_knows_how_long_his_steps_get():
    from teddypi.lab.steps import KINDS
    longest = {m: k.longest for k in KINDS.values() for m in k.moves if m in WAYS}
    assert longest | dict.fromkeys(LIKE, longest["walk_forward"]) == MOST_STRIDE


def test_he_takes_bigger_steps_and_goes_on_so(walks, stretched):
    """Of a walk only how long his steps are can change. He tries them in his head first, and that takes some seconds."""
    async def run():
        async with walks() as w:
            def told(words):
                return [m for m in w.h.eleven.got if words in m.get("text", "")]
            await w.go("Walk slowly, one step.", "walk_forward", count=1, how="slowly")  # so he always walks
            assert not stretched
            got = await w.go("Take bigger steps.", "walk_forward_140", count=1, how="bigger steps")
            assert got["doing"] == "walk forward, bigger steps" and "in your head first" in got["now"]
            assert stretched == [("walk_forward", {"size": 1.4})] and told("call `settings` with about \"usual walk_forward\"")
            await w.go("One more like that.", "walk_forward_140", count=1, how="bigger steps")  # he says it only once more
            assert not stretched
            await w.go("Bigger still!", "walk_forward_160", count=1, how="even bigger")
            assert stretched == [("walk_forward_140", {"size": 1.4})]
            got = await w.go("And even bigger!", count=1, how="even bigger")
            assert "now" not in got or "in your head first" not in got["now"]  # that far he has gone already
            assert await soon(lambda: told("your steps get no longer"), 5)
            got = await w.go("Slower!", "walk_forward_110", count=1)  # and how he leaves out
            assert stretched == [("walk_forward_160", {"tempo": 0.71})] and "You try shorter steps in your head" in got["now"]
            await w.go("Bow, and then walk normally, one step.", "bow", "walk_forward", move="bow", then=["walk_forward 1"])
            assert not stretched and not w.talk.strides
            await w.go("Bow, and then take one big step.", "bow", "walk_forward_140", move="bow", then=["walk_forward 6"],
                       how="big steps")
            assert stretched == [("walk_forward", {"size": 1.4})] and w.talk.walked[2] == 1 and not told("Now comes")
            w.went.clear()
            await ask(w.h, "Bow, and then take two tiny steps.", says_so)
            assert await soon(lambda: w.went == ["bow", "walk_forward_50"], 10) and w.talk.walked[2] == 2
            assert told("Now comes: walk forward, smaller steps. You try such steps in your head")
            await w.go("Not such tiny ones.", "walk_forward_70", count=1, how="not so tiny, a little shorter than usual")
            await w.go("Walk quickly, one step.", "walk_fast", count=1)
            await w.go("Take one big step.", "walk_forward_140", how="one big step")  # not one more of the quick ones
            assert "but" not in await w.go("Walk normally again.", "walk_forward", count=1, how="normally, as you were made to")
            await w.go("Now one with smaller steps.", "walk_forward_70", move="walk_forward_80", count=1)  # no such walk
            got = await w.go("Two big steps to the left.", "step_left", move="step_left", count=10, how="big steps")
            assert got["but"] == LONGEST and w.talk.walked == ("step_left", "step_left", 2) and not stretched
            await w.go("Two small steps to the left.", "step_left_70", move="step_left", count=10)
            assert w.talk.walked == ("step_left", "step_left_70", 2)
            await w.go("And back.", "step_right", move="step_right", count=30)
            assert w.talk.walked[1:] == ("step_right", 1)  # that is as far as two small ones
            got = await w.go("Can you take a giant step?", "walk_forward_160", tool="daydream", about="walk")
            assert got["doing"] == "walk forward, bigger steps"
            await w.go("Now walk normally. One step.", "walk_forward", count=3)
            await w.go("Can you take a giant step?", "walk_forward_160", move="step_left")  # nobody has said to the left
            assert "walk_forward_140" not in moves_text(w.talk.body, {}) and "walk_forward (" in moves_text(w.talk.body, {})

    async def says_so(e):
        await e.calls("act", move="bow", then=["walk_forward"])
        await e.speaks("A bow first.", 0.3)
    asyncio.run(run())


def test_he_always_takes_such_steps_when_they_say_so(walks, stretched):
    """... and else he does so until they want it otherwise."""
    async def run():
        async with walks() as w:
            sets = partial(w.go, tool="settings", about="usual walk_forward")
            got = await sets("Walk a bit slower, please.", "walk_forward_80", to="a bit slower")
            assert "from_now_on" not in got and usual.of("walk_forward") == "walk_forward"
            got = await sets("Always walk like that.", to="default")  # that was no word of theirs
            assert got["usual walk_forward"] == "walk_forward_80" == usual.of("walk_forward") and "you_show_it" not in got
            got = await sets("Back to normal.", "walk_forward", to="default")
            assert usual.of("walk_forward") == "walk_forward" and not w.talk.strides
            got = await sets("From now on take small steps.", "walk_forward_70", to="default")  # nor was that
            assert got["from_now_on"] == "always" and "in your head first" in got["now"]
            assert usual.of("walk_forward") == "walk_forward_70"
            back = await sets("Undo that.", "walk_forward", about="", undo=True)
            assert back["usual walk_forward"] == "walk_forward" == usual.of("walk_forward") and not w.talk.strides
            got = await w.go("Always take big steps from now on.", "walk_forward_140", how="big steps")
            assert got["from_now_on"] == "always" and usual.of("walk_forward") == "walk_forward_140"
            await sets("Always take small steps from now on.", "walk_forward_70", to="walk_forward_140")
            assert usual.of("walk_forward") == "walk_forward_70"
            await sets("Walk like you used to.", "walk_forward", to="default")
            await w.go("Walk quickly, one step.", "walk_fast", count=1)
            got = await sets("Walk like you used to.", "walk_forward", to="default")  # he had not set anything
            assert got["now"] == NOW_SET
            assert not w.talk._has_made("walk_backward", {"size": 1.4})
            keep(user_dir() / "lab" / "strides" / "walk_backward_140.json", {})  # what he has tried on idle time
            assert w.talk._has_made("walk_backward", {"size": 1.4})
    asyncio.run(run())


def test_he_comes_to_them_like_somebody_else(walks):
    """He has nine such walks. "Come here like a zombie" was his usual way to them, or five steps ahead like one."""
    async def run():
        async with walks() as w:
            def there(**goes):
                ways.append(goes.get("walks", {}).get("walk_forward", ""))
                over.wait(5)
                return {"there": True, "walked_cm": 40.0, "person": None, "why": None}

            async def comes(line, as_who, move="walk_to_human", **args):
                n = len(ways)
                got = await w.go(line, move=move, **args)
                assert await soon(lambda: len(ways) > n, 5) and ways[n:] == [as_who], (line, got)
                assert got["doing"] == "walking to your human" and "but" not in got and got.get("in_the_walk", "") == as_who
                return got
            async def like_a_monkey(e):
                no = (await e.calls("act", move="walk_to_human", how="like a monkey"))["result"]
                assert not no["ok"] and "walk_gorilla" in no["why"]
                got = (await e.calls("act", move="walk_to_human", how="walk_gorilla"))["result"]
                assert got["ok"] and await soon(lambda: ways[-1] == "walk_gorilla", 5)

            async def twice(e):
                """He came all the way as a zombie, and was right in front of them already as a penguin (2027-01-02)."""
                for args in {"move": "walk_zombie", "how": "like a penguin"}, {"move": "walk_penguin", "count": 5}:
                    got = (await e.calls("act", **args))["result"]
                    assert got["doing"] == "walking to your human" and not got.get("then")
            ways, over = [], threading.Event()
            w.talk.body.come = there
            await comes("Come here like a zombie.", "walk_zombie", how="like a zombie")
            await comes("Now like a penguin.", "walk_penguin", "walk_penguin", count=5)  # he goes on to them
            await comes("And now like a soldier.", "walk_soldier", "walk_soldier", count=5, after=True)
            await ask(w.h, "No, like a penguin.", twice)
            assert ways[-2:] == ["walk_soldier", "walk_penguin"]
            await comes("Now walk normally.", "", "stand")
            await comes("No, walk like a zombie!", "walk_zombie", "walk_zombie")
            await comes("Walk properly, please.", "", "walk_forward", count=5)
            over.set()
            await comes("Walk to me like an old man.", "walk_old")
            await comes("Come here.", "")
            await comes("Walk like a cowboy over to me.", "walk_cowboy", "walk_cowboy")
            await comes("Come to me like a soldier.", "walk_soldier", then=["walk_soldier"])
            await ask(w.h, "Come here like a monkey.", like_a_monkey)
    asyncio.run(run())


def test_from_now_on_like_somebody_else(walks):
    """He set his usual penguin to the penguin, or a "walking place", said "From now on, penguin it is.", and walked as before,
    2 of 2 times. "Walk normally." was to stand still, 1 of 2 times (2027-01-02)."""
    async def run():
        async with walks() as w:
            await w.go("Walk a bit.", "walk_forward", count=2)
            for line, walk, tool, args in (
                    ("From now on walk like a penguin.", "walk_penguin", "settings", {
                        "about": "usual walk_penguin", "to": "walk_penguin"}),
                    ("Always walk like a zombie.", "walk_zombie", "settings", {"about": "walking place", "to": "zombie"}),
                    ("Walk like a soldier from now on.", "walk_soldier", "act", {"move": "walk_soldier", "count": 5})):
                got = await w.go(line, "walk_forward", tool=tool, **args)
                assert got["usual walk_forward"] == walk == usual.of("walk_forward") and "you_show_it" in got, line
            got = await w.go("Be louder, and always walk like a penguin.", tool="settings", about="loudness", to="80")
            assert "usual walk_forward" not in got and usual.of("walk_forward") == "walk_soldier"
            got = await w.go("Walk normally again.", "walk_forward", move="stand")
            assert got["usual walk_forward"] == "walk_forward" == usual.of("walk_forward")
            await w.go("Now walk properly.", "walk_forward", move="stand")
            assert w.talk.walked[2] == 3
            await w.go("Stand as usual.", "stand", move="stand")

            async def of_ten(e):  # one step, and there he stood, 3 of 4 times (2027-01-02)
                w.talk.row, w.talk.repeats = (77, "walk_zombie", []), talk.Repeats("walk_zombie", 10, False, 2)
                await e.calls("act", move="walk_forward")
            await ask(w.h, "Walk as you normally do.", of_ten)
            assert w.talk.walked == ("walk_forward", "walk_forward", 8)

            async def in_the_middle(e):
                w.talk.row = (77, "walk_zombie", [])
                return (await e.calls("act", move="walk_penguin", count=5, after=True))["result"]
            assert (await ask(w.h, "And like a penguin?", in_the_middle))["doing"] == "walk_zombie"
            assert (await ask(w.h, "Now like a penguin!", in_the_middle))["doing"] == "walk_penguin"
    asyncio.run(run())


def test_all_his_funny_walks_and_back_each_time(walks):
    """Thirty steps ahead in one row, almost two metres, and he had not looked at the floor once (2027-01-02)."""
    async def run():
        async with walks() as w:
            await w.go("Walk a bit.", "walk_forward", count=2)
            rows = []
            real = w.talk._begin
            w.talk._begin = lambda move, count, then: rows.append((move, count)) or real(move, count, then)
            got = await w.go("Show me all your funny walks.", move="walk_penguin", count=5, then=[
                "walk_zombie 3", "walk_gorilla"])
            assert got["in_all"] == "nine" and got["between_them"] == talk.WALKS_BACK
            assert got["then"][:2] == ["walk_zombie 4", "walk_gorilla 4"] and len(got["then"]) == 8
            assert await soon(lambda: len(rows) == 17, 20) and {m for m, _ in rows[::2]} == {*LIKE}
            at = [0.0]
            for move, count in rows:
                at.append(at[-1] + count * measured(move) * (-1 if move == "walk_backward" else 1))
            assert max(at) < 0.35 and min(at) > -0.1
            assert await soon(lambda: not w.talk.row[1], 20)
            await w.go("I like the third one. Walk like that from now on.", "walk_gorilla", tool="settings",
                       about="usual walk_forward", to="walk_soldier")
            assert usual.of("walk_forward") == "walk_gorilla"
            got = await w.go("Walk like a zombie, and then like a penguin.", move="walk_zombie", then=["walk_penguin"])
            assert got["then"] == ["walk_penguin 5"] and "between_them" not in got
    asyncio.run(run())


def test_he_says_what_lies_in_his_way(walks):
    """He stood before a cable for 10 to 15 s, looked to both sides and turned away from whoever had called him, without a word
    (2027-01-02)."""
    async def run():
        async with walks() as w:
            past, aloud = threading.Event(), w.h.eleven.read_out

            def comes(**goes):
                time.sleep(0.3)
                bus.publish("blocked", {"what": "a black cable"})
                past.wait(5)
                why = no_way and "a black cable is in my way, and I see no way past it"
                return {"there": not why, "walked_cm": 40.0, "person": None, "why": why}
            no_way = None
            w.talk.body.come = comes
            await w.go("Come here.", move="walk_to_human")
            assert await soon(lambda: aloud == ["I see a black cable in my way. Let me find a way past."])
            assert await soon(lambda: "said aloud: I see a black cable" in str(w.h.eleven.got))  # should they ask him about it
            # "My body stops itself where the cable ends.": he took it for his own (2027-01-02)
            await ask(w.h, "Why did you stop?", lambda e: e.speaks("There is a cable in front of me.", 0.3))
            assert await soon(lambda: BEFORE_IT.format("a black cable") + OF_SUCH[True] in str(w.h.eleven.got))
            past.set()
            assert await soon(lambda: not w.talk.row[1])
            bus.publish("blocked", {"what": "a chair"})  # on his way to where somebody has sent him from his page
            await asyncio.sleep(0.5)
            assert len(aloud) == 1
            no_way = "none"
            await w.go("Come over here.", move="walk_to_human")
            assert await soon(lambda: "a black cable is in your way, and you see no way past it. You have given up for now. "
                              f"{OR_ACROSS}" in str(w.h.eleven.got))
    asyncio.run(run())


@pytest.mark.parametrize("calls", [dict(move="walk_forward"), dict(move="walk_to_human", how="over the cable"),
                                   dict(move="walk_zombie", count=3, then=["walk_to_human"])])
def test_told_to_step_over_it_he_does_and_on_his_way_back_too(walks, calls):
    """"Then just step over it.": five steps like a zombie straight at the cable, and he said that his legs cannot do that
    (2027-01-02)."""
    async def run():
        async with walks() as w:
            way, ways = threading.Event(), []

            def there(which, **goes):
                ways.append((which, goes))
                if len(ways) == 1:
                    bus.publish("blocked", {"what": "a black cable"})
                    way.wait(10)
                why = "a black cable is in my way, and I see no way past it" if len(ways) == 1 else None
                return {"there": not why, "walked_cm": 40.0, "person": None, "why": why}
            w.talk.body.come, w.talk.body.go_back = partial(there, "comes"), partial(there, "goes back")

            async def asked(line, **act):
                got = (await ask(w.h, line, lambda e: e.calls("act", **act)))["result"]
                way.set()
                assert await soon(lambda: not w.talk.row[1])
                return got
            await w.go("Come here like a zombie.", move="walk_to_human")
            assert await soon(lambda: w.talk.before_it[1])
            got = await asked("Then just step over it.", **calls)
            assert got["ok"] and (got["doing"], got["but"]) == (talk.COMING, ACROSS_IT) and "then" not in got
            assert ways[1] == ("comes", {"walks": {"walk_forward": "walk_zombie"}, "over": True})
            for line, move, *goes in (("Back to your place.", "go_back", "goes back", {"over": True}),
                                      ("Come here.", "walk_to_human", "comes", {"over": True}),
                                      ("Go back around it.", "go_back", "goes back", {}),
                                      ("Come to me, but not over the cable.", "walk_to_human", "comes", {})):
                assert "but" not in await asked(line, move=move) and ways[-1] == (*goes,), line
    asyncio.run(run())


def test_a_yes_is_for_a_cable_and_not_for_the_leg_of_a_chair(walks):
    """And after a no it is none. "Okay, come here again." would have been five steps straight at it, without a look
    (2027-01-02)."""
    async def run():
        async with walks() as w:
            lies, ways, home = ["a chair leg"], [], []

            def comes(**goes):
                ways.append(goes)
                return {"there": False, "walked_cm": 12.0, "person": None, "why": lies[-1] + (
                    " with a red box behind it is right in front of me" if goes else " is in my way, and I see no way past it")}
            w.talk.body.come = comes

            async def asked(line):
                return (await ask(w.h, line, lambda e: e.calls("act", move="walk_to_human")))["result"]
            for line in "Come here.", "Okay, try it once more.":
                assert (await asked(line))["why"].endswith("a chair leg is in your way, and you see no way past it. You have "
                                                           "given up for now"), line
            assert (await asked("Then just step over it."))["why"] == TOO_HIGH.format("a chair leg")
            lies.append("a black cable")
            assert (await asked("Come to me again, please."))["why"].endswith(f". {OR_ACROSS}")
            await ask(w.h, "No.", lambda e: e.speaks("Then I wait here."))
            assert (await asked("Okay, come here again."))["why"].endswith(f". {ASK_AGAIN}") and not any(ways)
            w.talk.body.go_back = lambda **goes: home.append(goes) or {"there": True, "walked_cm": 12.0, "person": None,
                                                                       "why": None}
            await ask(w.h, "Okay, then go back to your place.", lambda e: e.calls("act", move="go_back"))
            await asked("Alright, you can come now.")
            assert home == [{}] and not any(ways)
            got = await asked("Yes, you may try.")  # and there is no room for his feet
            assert ways[-1] == {"over": True}
            assert got["why"].endswith("a black cable with a red box behind it is right in front of you. You have given up for "
                                       "now")
            await asked("Not over it this time, come round it.")
            lies.append("a thick black cable")  # he would fall more often than not, and does not offer it
            assert (await asked("Come here once more."))["why"].endswith("no way past it. You have given up for now")
            n = len(ways)
            assert (await asked("Step over it, then."))["why"] == TOO_THICK.format(lies[-1]) and len(ways) == n
            await ask(w.h, "Okay, one moment.", lambda e: e.speaks("I wait."))
            assert await asked("No, just do it anyway.") and ways[n:] == [{"over": True}]
    asyncio.run(run())


def test_told_to_step_over_it_he_does_not_only_say_no(walks):
    """ "I do not step over cables. I would fall. I will go round it." And when he offers it himself, a yes is enough
    (2027-01-02)."""
    async def run():
        async with walks() as w:
            ways, w.talk.before_it = [], (None, "a black cable", "walk_to_human")
            w.talk.body.come = lambda **goes: ways.append(goes) or {"there": False, "walked_cm": 9.0, "person": None,
                                                                   "why": "I was told to stop"}
            told = lambda: [m for m in w.h.eleven.got if m.get("text") == DO_CROSS.format("walk_to_human")]
            await ask(w.h, "I have to step over it every morning.", lambda e: e.speaks("Then mind your feet.", 0.3))
            await asyncio.sleep(1.5)
            assert not told() and not ways
            await ask(w.h, "Then just step over it.", lambda e: e.speaks("I do not step over cables. I would fall."))
            assert await soon(told, 5)
            await ask(w.h, "Do it anyway.", lambda e: e.calls("act", move="walk_to_human"))
            await ask(w.h, "Why did you stop now?", lambda e: e.calls("act", move="walk_to_human"))
            assert ways == [{"over": True}] * 2
            w.talk.crosses = ""
            await ask(w.h, "What is there?", lambda e: e.speaks("A black cable. Shall I walk across it?", 0.3))
            await asyncio.sleep(1)
            await ask(w.h, "Yes, please.", lambda e: e.calls("act", move="walk_to_human"))
            assert ways[2:] == [{"over": True}]
            w.talk.crosses = ""
            await ask(w.h, "Can you get over it?", lambda e: e.calls("act", move="walk_to_human"))
            assert ways[3:] == [{"over": True}]
    asyncio.run(run())


@pytest.mark.parametrize("what, flat", [
    ("a black cable", True), ("a white charging cable on the carpet", True), ("two thin wires", True), ("a wire basket", False),
    ("that cable there", True), ("a sheet of paper", True), ("a chair leg", False), ("a bundle of cables", False),
    ("a ball of string", False), ("the edge of the table", False), ("a book", False)])
def test_what_he_walks_across(what, flat):
    assert bool(talk.FLAT.search(what)) is flat


def test_what_he_remembers_there_keeps_him_from_walking(walks):
    """ "Take three steps." His body looks first where it remembers something, and refuses. Then it is for them to decide, but
    not at the edge of a table."""
    async def run():
        async with walks() as w:
            await w.go("Take two steps.", "walk_forward", count=2)
            does, there, crossed = w.talk.body.act, "a black cable", []

            def minds(move, n=1, over=False):
                if there and not over:
                    raise BodyError(f"{there} is right in front of me")
                crossed.extend([n] * over)
                return does(move, n)

            async def go(line, *went):
                w.talk.body.act = minds
                return await w.go(line, *went, count=3)
            assert await go("Take three steps.") == {"ok": False, "why": f"a black cable is right in front of you. {OR_ACROSS}"}
            (x, y, _), far = w.talk.body.now().place, 0.055 + 0.2  # the tips of his feet, and from there 20 cm
            keep(run_dir() / "floor.json", {"what": there, "drop": False, "ends": [x + far, y, 0]})
            await go("Yes, go ahead.", "walk_forward")
            assert crossed == [9]  # until his feet are well behind it
            assert (await go("Three more."))["why"] == f"a black cable is right in front of you. {ASK_AGAIN}"
            there = ""
            await go("I have taken it away. Try it now.", "walk_forward")
            there = "the edge of the table"
            keep(run_dir() / "floor.json", {"what": there, "drop": True})
            assert await go("And now three steps again.") == {"ok": False, "why": f"{there} is right in front of you"}
    asyncio.run(run())


@pytest.mark.parametrize("words, wants", [
    ("Yes, try it.", True), ("I know. Do it anyway.", True), ("Go ahead.", True), ("I don't mind, go on.", True),
    ("Okay.", True), ("Sure, I'll catch you.", True), ("I'll take it away, okay?", False), ("Walk like a zombie.", False),
    ("I have taken it away, try it now.", False), ("Yes, but walk around it.", False), ("No, don't try it.", False),
    ("Come here.", False), ("Try the left side.", False), ("Okay, no, leave it. Go back.", False), ("No, just try it.", True),
    ("No, it's okay. Go back to your place.", False), ("All right, do it.", True), ("No, go ahead.", True), ("Alright.", True),
    ("Okay, wait.", False)])
def test_when_they_want_it_all_the_same(words, wants):
    assert talk.all_the_same(words) is wants


def test_an_okay_counts_only_right_after_his_question():
    assert talk.all_the_same("Okay, now try it.", at_once=False) and not talk.all_the_same("Okay, come here.", at_once=False)


@pytest.mark.parametrize("words, over", [
    ("Just walk over it.", True), ("Climb over that book.", True), ("Go over the cable and come to me.", True),
    ("Don't step over it!", False), ("Why don't you just step over it?", True), ("Why not walk over it?", True),
    ("Come here without walking over the cable.", False), ("Don't worry, just walk over it.", True),
    ("Don't worry just walk over it.", True), ("Go round it instead of stepping over it.", False),
    ("Can you step over my foot?", True), ("Walk over to me.", False), ("Walk over there.", False),
    ("Walk over that way a bit.", False), ("Step over to the left.", False), ("Walk across the living room.", False),
    ("Walk across the finish line.", False), ("Go over to the other side.", False), ("Can you get over it?", True),
    ("Cross it.", True), ("Don't cross it.", False), ("Cross your arms.", False), ("Come here over the cable.", True),
    ("Walk to me across the cable.", True), ("Just ignore the cable and come here.", True), ("Ignore it.", False),
    ("Walk across this room.", False), ("Step over that, please.", True), ("Come over this evening.", False),
    ("Come to me and step over it.", True), ("I want you to step over it.", True), ("I said step over it!", True),
    ("I have to step over it every morning.", False), ("Be careful, people step over it.", False),
    ("Yesterday I had to climb over it.", False), ("The dog has to jump over it.", False), ("Watch me step over it.", False)])
def test_what_he_is_to_step_over(words, over):
    assert talk.Talk._to_cross(SimpleNamespace(request=words)) is over


def test_he_moans_while_he_walks_like_a_zombie(walks, monkeypatch):
    """He had said "Moaning included.", and it came when he stood again. Its end was news in the next answer, 2 of 2 times
    (2027-01-02)."""
    plays, lasts = [], 20
    monkeypatch.setattr(talk, "abilities", SimpleNamespace(
        do=lambda name, given, **_: plays.append((given["of"], given["seconds"], talking.row[1])) or {
            "ok": True, "still": True},
        AbilityError=abilities.AbilityError, known=abilities.known))

    async def run():
        nonlocal talking
        async with walks() as w:
            talking = w.talk
            await w.go("Walk a bit.", "walk_forward", count=2)
            w.talk.taught = {"sound": {"name": "sound", "says": inspect.cleandoc(sounds.sound.__doc__),
                                       "takes": {"properties": {"of": {}, "seconds": {}}}}}

            def both(move, doing):
                async def calls(e):
                    await e.calls("act", move=move)
                    w.talk.row = (77, doing, [])  # it takes him some seconds
                    got = (await e.calls("ability", name="sound", given=f"of=a moan, seconds={lasts}"))["result"]
                    await e.speaks("Arms out.", 0.3)
                    return got
                return calls
            await ask(w.h, "Walk like a zombie and moan.", both("walk_zombie", "walk_zombie"))
            assert plays == [("a moan", ALONG_A_WALK_S, "walk_zombie")] and w.talk.row == (77, "walk_zombie", [])
            assert await soon(lambda: "Arms out." in said())
            over = {"ability": "sound", "ok": True, "says": "That was the sound: a moan.", "s": 0.0}
            w.talk.did(bus.Event("did", over, mono=time.monotonic()))
            assert await soon(lambda: any("That was the sound" in str(m) and m["type"] == "contextual_update"
                                          for m in w.h.eleven.got))
            got = await ask(w.h, "Bow, and then moan.", both("bow", "bow"))
            assert got["then"] == ["sound"] and len(plays) == 1
            got = await ask(w.h, "Take three steps and ring a bell.", both("walk_forward", "walk_forward"))
            assert got["then"] == ["sound"] and len(plays) == 1
            await ask(w.h, "Walk like a zombie and moan for twenty seconds.", both("walk_zombie", "walk_zombie"))
            assert int(plays[1][1]) == lasts
            w.talk.row = None, "", []
            for line, what, why in (  # "I'm building the moan. One moment.", and not a step (2027-01-02)
                    ("Walk like a zombie and groan.", "Groan aloud while walk_zombie goes on", HAS_BOTH.format(
                        "walk_zombie", "build")),
                    ("Growl like a gorilla.", "A low growl from the loudspeaker", HAS_THAT.format("sound", "build"))):
                got = (await ask(w.h, line, lambda e: e.calls("build", what=what)))["result"]
                assert got == {"ok": False, "why": why}
            await ask(w.h, "Groan whenever you walk like a zombie.", lambda e: e.speaks("Good."))
            assert await soon(lambda: "whenever" in w.talk.request)
            assert not w.talk._has_that("build", {"what": "Groan aloud while walk_zombie goes on"})  # that is something new
    talking = None
    asyncio.run(run())


def test_he_goes_to_them_with_such_steps_and_back_no_further(walks, stretched):
    """What went wrong in ten talks with his real voice (2026-12-29)."""
    async def run():
        async with walks() as w:
            def there(how, **goes):
                ways.append((how, goes))
                return {"there": True, "walked_cm": 40.0, "person": None, "why": None}

            async def comes(line, how, **args):
                ways.clear()
                got = await w.go(line, how=how, **args)
                assert await soon(lambda: ways, 5), line
                return got
            ways, small = [], {"walk_forward": "walk_forward_70", "walk_backward": "walk_backward_70"}
            sets = partial(w.go, tool="settings", about="usual walk_forward")
            await w.go("Take a small step, only one.", "walk_forward", count=1)
            w.talk.body.come, w.talk.body.go_back = partial(there, "comes"), partial(there, "goes back")
            await w.go("Take tiny steps.", "walk_forward_50", count=1, how="tiny steps")
            got = await comes("Walk to me with long strides.", "long strides", move="walk_to_human")
            assert got["doing"] == "walking to your human, long strides" and "but" not in got
            assert ways == [("comes", {"walks": {"walk_forward": "walk_forward_140"}})]
            got = await w.go("From now on walk like that.", tool="settings", about="usual walk_to_human", to="long strides")
            assert got["usual walk_forward"] == "walk_forward_140" == usual.of("walk_forward") and "you_show_it" not in got
            await comes("Back to your place, with small steps.", "small steps", move="go_back")
            assert ways == [("goes back", {"walks": small})]
            assert (await comes("Come here with a big smile.", "with a big smile", move="walk_to_human"))["but"] == ONE_WAY
            assert ways == [("comes", {"walks": small})]
            await comes("Come here, quick!", "quickly", move="walk_to_human")
            assert ways == [("comes", {"quick": True})]  # and no longer with small steps
            await sets("Walk like before.", "walk_forward", to="default")
            # he set it for both of his walks at once, and "undo that" is for both
            w.went.clear()
            await ask(w.h, "Always take small steps from now on.", lambda e: asyncio.gather(*(
                e.calls("settings", about=f"usual {walk}", to=f"{walk}_80") for walk in small)))
            assert await soon(lambda: w.went and [*map(usual.of, small)] == [*small.values()], 10), [*map(usual.of, small)]
            assert len(w.went) == 1  # he shows one of them
            undone = await ask(w.h, "Undo that.", lambda e: twice(e, "settings", undo=True))
            assert undone[1]["result"] == {"ok": True, "now": TAKEN_BACK} and [*map(usual.of, small)] == [*small]
            assert await soon(lambda: len(w.went) == 2, 5) and w.went[1] in small
            await sets("Always take small steps from now on.", "walk_forward_70", about="usual walk_fast", to="a bit smaller")
            assert usual.of("walk_forward") == "walk_forward_70" and usual.of("walk_fast") == "walk_fast"
            await sets("Walk like you used to.", "walk_forward", to="default")
            await w.go("Take three big steps.", "walk_forward_140", count=3, how="big steps")
            await w.go("And back.", "walk_backward_140", move="walk_backward", how="big steps", then=["walk_backward"] * 2)
            assert w.talk.walked == ("walk_backward", "walk_backward_140", 4)  # as far back, and not 3, and one, and one
            await w.go("Not such big ones.", "walk_backward", move="step_right", how="no, go back, the normal size")
            await w.go("Two more like that.", "walk_backward", move="walk_backward", how="two more, smaller steps")
            assert w.talk.walked[2] == 2
            w.talk.body.turn = lambda deg, **how: ways.append(deg) or {"turned_deg": deg, "why": None}
            got = await w.go("Turn left, and then walk two steps, small ones.", "walk_forward_70", move="turn_left",
                             how="90 degrees", then=["walk_forward 2"])
            assert ways[-1] == 90 and got["then"] == ["walk forward 2, smaller steps"]
            await w.go("Take a step to the left, and then two big steps forward.", "step_left", "walk_forward_140",
                       move="step_left", count=1, then=["walk_forward 3"], how="big steps")
            assert w.talk.walked == ("walk_forward", "walk_forward_140", 2)
            got = await w.go("Bow, then two small steps back, and then two big ones.", "bow", "walk_backward_70",
                             "walk_backward_140", move="bow", how="small steps", then=["walk_backward 4", "walk_backward"])
            assert got["then"] == ["walk backward 2, smaller steps", "walk backward 2, bigger steps"]
            assert w.talk.walked == ("walk_backward", "walk_backward_140", 2)
            await w.go("Two small steps back, and then two big ones.", "walk_backward_70", "walk_backward_140",
                       move="walk_backward", count=4, how="small steps", then=["walk_backward"])
            assert w.talk.walked == ("walk_backward", "walk_backward_140", 2)
            await w.go("Before you take two steps back, one step to the left.", "step_left", "walk_backward_140",
                       move="step_left", count=1, then=["walk_backward 2"])  # each keeps the number that he has given it
            assert w.talk.walked[2] == 2
            w.went.clear()
            await ask(w.h, "Bow, and then take a giant step.", talks_on)
            assert await soon(lambda: w.went == ["bow", "walk_forward_160"], 10), w.went
            assert not [m for m in w.h.eleven.got if "Now comes" in m.get("text", "")]  # he has walked already by then
    async def twice(e, tool, **args):
        return [await e.calls(tool, **args) for _ in range(2)]

    async def talks_on(e):
        await e.calls("act", move="bow", then=["walk_forward"], how="a giant step")
        await e.speaks("A bow first, and then one giant step, as far as my short legs will carry me.", 3)
    asyncio.run(run())


def test_he_says_what_his_steps_cannot_do_and_shows_a_setting_once(walks, stretched):
    """And this in ten more of them."""
    async def run():
        async with walks() as w:
            async def both(line, to):
                w.went.clear()
                stretched.clear()
                await ask(w.h, line, lambda e: asyncio.gather(*(e.calls("settings", about=f"usual {walk}", to=to.format(walk))
                                                                for walk in back_and_forth)))
                assert await soon(lambda: w.went, 5), line
                await asyncio.sleep(0.6)
                assert len(w.went) == 1 and not stretched, (line, w.went)
                return [*map(usual.of, back_and_forth)]
            back_and_forth = "walk_backward", "walk_forward"
            sets = partial(w.go, tool="settings")
            await w.go("Take one step.", "walk_forward", count=1)
            assert (await w.go("Two big steps to the left.", "step_left", move="step_left", count=2))["but"] == LONGEST
            got = await w.go("Wave, and then take three big steps.", "wave", "walk_forward_140", move="wave",
                             then=["walk_fast 3"])
            assert got["then"] == ["walk forward 3, bigger steps"]  # and no quick ones
            await w.go("Two small steps back.", "walk_backward_70", move="walk_backward", count=2)
            await w.go("Two small steps ahead.", "walk_forward_70", count=2)
            await w.go("Walk normally, one step.", "walk_forward", count=1)
            assert await both("Always take small steps, back and forward.", "{}_70") == ["walk_backward_70", "walk_forward_70"]
            assert await both("Undo that.", "default") == ["walk_backward", "walk_forward"]
            await w.go("March ten steps.", "step_in_place", move="step_in_place", count=10)
            await w.go("Walk quickly.", "walk_fast", move="step_in_place", count=10, how="quickly")
            await w.go("Three steps on the spot.", "step_in_place", move="step_in_place", count=3)
            got = await sets("Always take small steps from now on.", "walk_forward_70", about="usual dance", to="step_in_place")
            assert got["from_now_on"] == "always" and got["now"] == IF_SILENT[SAID]  # nobody has heard a word of him yet
            assert usual.of("dance") != "step_in_place" and usual.of("walk_forward") == "walk_forward_70"
            await sets("Walk like before.", "walk_forward", about="usual walk_forward", to="default")
            assert "but" not in await w.go("Walk the way you were made to.", "walk_forward", how="the way I was made to")
            got = await ask(w.h, "Can you walk back any faster?", says_first)
            assert (got["doing"], got["then"]) == (SAYING, ["walk backward 4, faster"])  # as far as three ahead

    async def says_first(e):
        e.words_first = True
        await e.speaks("Not backward, I have only the one speed for that. But I can try it with longer steps.", 1.5)
        return (await e.calls("act", move="walk_backward", count=1, how="faster", after=True))["result"]
    asyncio.run(run())


def test_steps_that_he_has_he_does_not_build(walks, stretched):
    """Whatever he picks for it: he wanted to dream about them, to build them, or to look for a setting (2026-12-29)."""
    async def run():
        async with walks() as w:
            def told(words):
                return [m for m in w.h.eleven.got if words in m.get("text", "")]

            async def both_ways(e):
                await e.calls("act", move="walk_forward", count=2, then=["walk_backward 2"])
                await e.speaks("Two ahead. Then back.", 0.3)

            async def refuses(e):
                await e.speaks("I can't change how long my steps are.", 0.3)
            await w.go("Take one step to the left.", "step_left", move="step_left", count=1)
            got = await w.go("Not such big ones.", "step_left_70", tool="settings", about="steps at once")
            assert got["doing"] == "step left, smaller steps"
            got = await w.go("Two steps backward, with longer steps.", "walk_backward_140", tool="build", what="Longer steps.")
            assert got["doing"] == "walk backward, bigger steps" and w.talk.walked[2] == 2
            got = await w.go("Take a giant step.", "walk_forward_160", tool="build", what="One very long step forward.")
            assert got["now"].startswith("You try such steps in your head first")
            await w.go("Walk normally again.", "walk_forward", count=1)
            got = await w.go("Can you take a giant step?", "walk_forward_160", tool="daydream", about="walk")
            assert got["now"] == NO_NEED + IF_SILENT[SAID] and w.talk.walked[2] == 1
            await w.go("Walk normally, one step to the right.", "step_right", move="step_right", count=1)
            got = await w.go("And now a giant step.", "walk_forward_160", move="step_right", how="as big as you can", count=1)
            assert got["doing"].startswith("walk forward")  # to the side he has none
            await w.go("Walk normally, one step.", "walk_forward", count=1)
            got = await w.go("Smaller steps, please.", "walk_forward_70", tool="think", task="Take smaller steps.")
            assert got["doing"] == "walk forward, smaller steps"
            got = await w.go("Take a big step, and show me your neck limit.", tool="settings", about="neck sideways")
            assert got["settings"] and "doing" not in got  # the step he has yet to ask for
            for words in "How big are your steps?", "Could you tell me how big your steps are?":
                got = await w.go(words, tool="settings", about="usual walk_forward")
                assert got["settings"] and "doing" not in got
            await ask(w.h, "Can you take bigger steps?", refuses)
            assert await soon(lambda: told("You can do that: call `act`"), 5) and not told("`build` it now")
            await w.go("Walk normally, one step.", "walk_forward", count=1)
            got = await w.go("From now on, walk faster.", "walk_forward_140", tool="settings", about="usual walk",
                             to="walk_fast")
            assert got["from_now_on"] == "always" and usual.of("walk_forward") == "walk_forward_140"
            w.went.clear()
            await ask(w.h, "Take two steps ahead, and then two steps back.", both_ways)
            assert await soon(lambda: w.went == ["walk_forward_140", "walk_backward"], 5), w.went
            await asyncio.sleep(1.2)
            assert not told("you have used no tool")
    asyncio.run(run())


def test_he_practises_and_tells_how_it_went(house, monkeypatch):
    dreamed = []
    monkeypatch.setattr("teddypi.core.client.LabClient.call", lambda self, op, **a: {
        "moves": {"moves": []}, "dreams": {"about": {"crouch": "crouch N cm down"}},
        "practise": {"moves": [*dreamed], "minutes": a.get("minutes")}}[op])

    async def run():
        async with house() as h:
            async def nothing(e):
                assert "daydream" in (await e.calls("practise"))["result"]["why"]
                dreamed.append("crouch_4cm")
                got = (await e.calls("practise", minutes=3))["result"]
                assert (got["ok"], got["will_try"], got["for_minutes_at_most"], got["finished"]) == (True, dreamed, 3, False)
                asked.set()
            asked = asyncio.Event()
            await h.somebody_says("Teddy, practise a little.", nothing)
            await asyncio.wait_for(asked.wait(), 5)
            await asyncio.sleep(0.1)
            assert h.hub.live.busy()  # the conversation stays open meanwhile
            bus.publish("practising", {"state": "begins", "moves": 1})
            bus.publish("practised", {"name": "crouch_4cm", "says": "", "worked": True, "why": "", "gone": False, "n": 1, "of": 1})
            await soon(lambda: any("crouch 4cm: it worked" in m.get("text", "") for m in h.eleven.got))
            bus.publish("practising", {"state": "over", "worked": 1, "tried": 1, "why": "that was all of it"})
            told = await soon(lambda: [m for m in h.eleven.got if "1 of 1 new moves worked" in m.get("text", "")])
            assert told[0]["type"] == "user_message" and not h.hub.live.busy()  # now he speaks up
    asyncio.run(run())


def test_stop_does_not_wait_for_a_model_and_a_new_request_lifts_it(house):
    async def run():
        async with house() as h:
            async def wave(e):
                assert (await e.calls("act", move="wave", count=5))["result"]["ok"]
            await h.somebody_says("Teddy, wave.", wave)
            await soon(lambda: h.hub.body_now().busy)
            await asyncio.sleep(0.6)

            async def wave_again(e):  # whatever the model thinks
                assert "stopped" in (await e.calls("act", move="wave"))["result"]["why"].lower()
                refused.set()
            refused, t0 = asyncio.Event(), time.monotonic()
            said = asyncio.create_task(h.somebody_says("Stop that right now, please.", wave_again, seconds=1.5))
            await soon(lambda: h.hub.body_now().latched and not h.hub.body_now().busy)
            assert time.monotonic() - t0 < 0.8 and not said.done()  # in the middle of the sentence
            await soon(lambda: any("You were told to stop" in m.get("text", "") for m in h.eleven.got))
            await asyncio.wait_for(refused.wait(), 5)
            assert h.hub.body_now().latched

            h.hub.engine.stop_t -= 40  # long after the first words were replayed
            await h.eleven.hears("Teddy, wave again.")
            assert (await h.eleven.calls("act", move="wave"))["result"]["ok"]
    asyncio.run(run())


@pytest.mark.parametrize("stop, ago_s", [("Hold on.", 0), ("Stop.", 0), ("Stop.", 6)])
def test_what_is_said_so_long_after_a_stop_is_a_sentence_of_its_own(house, stop, ago_s):
    """ElevenLabs can wait for more after "Hold on.", and takes whatever comes for the rest of it."""
    async def run():
        async with house() as h:
            async def says(text, seconds=0.8):
                h.eleven.saying, h.level = text, 6000
                await asyncio.sleep(seconds)
                h.level = 200

            async def squats(text):
                h.eleven.patience_s = 0.4
                assert (await ask(h, text, lambda e: e.calls("act", move="squat", count=5)))["result"]["ok"]
                h.eleven.patience_s = 99
                await soon(lambda: h.hub.body_now().busy and time.monotonic() - h.hub.words_t > 2)
            await squats("Teddy, do five squats.")
            await says(stop)
            await soon(lambda: h.hub.body_now().latched)
            await asyncio.sleep(2.5)
            await says("Go on.")
            await soon(lambda: len(h.hub.read) == 2 and not h.hub.read_t)
            for t in ("stop_t", "early_stop_t"):  # it was a while ago
                setattr(h.hub.engine, t, getattr(h.hub.engine, t) - ago_s)
            h.hub.read[0] = (h.hub.read[0][0] - ago_s, h.hub.read[0][1])
            t = h.hub.last_stop_t
            await h.eleven.hears(f"{stop} Go on.")
            await soon(lambda: not h.hub.body_now().latched)
            assert h.hub.last_stop_t == t and not h.hub.read

            await squats("Do five more.")
            await says("Stop.", 0.6)
            await asyncio.sleep(0.4)
            await says("Go home.")
            await soon(lambda: len(h.hub.read) == 2 and not h.hub.read_t)
            await h.eleven.hears("Stop. Go home.")  # that was one breath, and he stays where he is
            await asyncio.sleep(0.5)
            assert h.hub.body_now().latched
    asyncio.run(run())


def said() -> list[str]:
    return [e["text"] for e in memory().events(("said",))]


def test_he_takes_what_somebody_gives_him(house, neck, monkeypatch):
    """His hands do not open: he presses it between them, and with any other move it would fall."""
    monkeypatch.setattr("teddypi.voice.talk.models.ask", lambda *_, **__: "A blue tin.")

    async def run():
        async with house() as h:
            sees = asyncio.create_task(camera())

            def feels(what):
                bus.publish("felt.hands", {"job": 1, "text": TOLD[what]}, src="teddyd")

            def tilts():
                return [tilt for _, tilt in neck]

            async def told(text, since=0):
                return (await soon(lambda: [m for m in h.eleven.got[since:] if text in m.get("text", "")]))[-1]

            async def takes(e):  # he sees it best when he has it
                assert (await e.calls("see", question="What are they holding out to me?"))["result"] == TAKE_FIRST
                got = (await e.calls("act", move="take", then=["tell them what it is", "a joke", "bow"]))["result"]
                assert got["ok"] and got["now"].startswith(HANDS["take"]) and "learning to take things" in got["now"]
                await e.speaks("Hold it between my hands.", 0.4)
            await ask(h, "Teddy, take this, tell me what it is and a joke, and then bow.", takes)
            talk = h.hub.live.talk
            job = talk.row[0]

            feels("offered")  # what they want to know about it they want to know now, and not when it is gone
            line = await told(TOLD["offered"])
            assert line["type"] == "user_message" and "for 12 seconds" in line["text"]
            assert REST_OF_IT.format("a joke") in line["text"]
            assert talk.row == (job, "take", ["bow"]) and h.hub.body_now().job == job
            assert "A blue tin." in (await told("You have looked."))["text"] and HANDS_DEG in tilts()
            neck.clear()

            async def more(e):
                assert (await e.calls("see", question="What is it?"))["result"]["ok"]
                await soon(lambda: HANDS_DEG in tilts()[:-1])  # and back up
                assert (await e.calls("act", move="nod"))["result"]["ok"]
                assert (await e.calls("act", move="arms_down"))["result"] == {"ok": False, "why": HOLDS_IT}
                got = (await e.calls("act", move="wave_right"))["result"]
                assert got == {"ok": True, "doing": "take", "finished": False, "then": ["bow", "wave_right"], "now": HANDS_FULL}
                await e.speaks("My hands are full.", 0.4)
            await ask(h, "What is it? And wave.", more)
            assert h.hub.body_now().job == job
            feels("put down")
            feels("taken")  # and what was so a moment ago nobody has to hear
            assert (await told(TOLD["taken"]))["type"] == "contextual_update"
            assert not any(TOLD["put down"] in m.get("text", "") for m in h.eleven.got) and not talk.holds
            bus.publish("moved", {"job": job, "move": "take", "result": "done"}, src="teddyd")
            await soon(lambda: h.hub.body_now().move == "bow")
            await soon(lambda: not talk.row[1], 20)

            async def in_one_breath(e):  # his hands are empty yet, and there is nothing to see in them
                assert (await e.calls("act", move="take"))["result"]["ok"]
                got = (await e.calls("see", question="What is between my hands?"))["result"]
                assert got["doing"] == "take" and got["then"] == ["see"]
                await e.speaks("Between my hands, please.", 0.4)
            neck.clear()
            await ask(h, "Hold this. What is it?", in_one_breath)
            assert HANDS_DEG not in tilts()
            n = len(h.eleven.got)
            feels("offered")
            assert (await told(TOLD["offered"], n))["text"] == f"<senses>{TOLD['offered']}{TELL_AND_SEE}</senses>"
            assert (await told("A blue tin.", n))["type"] == "user_message"
            await soon(lambda: HANDS_DEG in tilts()[:-1])
            bus.publish("moved", {"job": talk.row[0], "move": "take", "result": "done"}, src="teddyd")
            for text in ("Hold my coffee, it is hot.", "Could you take this knife?"):
                got = await ask(h, text, lambda e: e.calls("act", move="get_up", then=["take"]))
                assert got["result"] == NOT_IN_HANDS and not talk.row[1], text
            assert not RISKY.search("My hands are full. Take this empty beer can. It is not hot, and be careful.")
            sees.cancel()
    asyncio.run(run())


def test_a_single_word_does_not_make_him_wait(house):
    async def run():
        async with house() as h:
            h.eleven.patience_s = 6

            async def waits(e):
                await e.speaks("I am waiting.")
            await h.somebody_says("Wait.", waits)
            t0 = time.monotonic()
            await soon(said)
            assert time.monotonic() - t0 > 0.7  # there might have been more
            await h.somebody_says("Teddy, could you please", waits, seconds=1.2)
            await asyncio.sleep(2)
            assert len(said()) == 1
    asyncio.run(run())


def test_a_whole_sentence_does_not_make_him_wait(house):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Evening."))
            await soon(said)
            h.eleven.patience_s = 1.9

            async def waits(text: str) -> float:
                t0, n = time.monotonic(), len(said())
                await soon(lambda: len(said()) > n, 5)
                return time.monotonic() - t0
            await h.somebody_says("That looks better.", lambda e: e.speaks("Good."), seconds=1.2)
            assert 0.7 < await waits("Good.") < 1.7  # there might have been more
            await h.somebody_says("Can you see the", lambda e: e.speaks("See what?"), seconds=1.4)
            assert await waits("See what?") > 1.9  # something is to come
            h.hub.live.talk.whom.others = True
            await h.somebody_says("That looks better.", lambda e: e.speaks("Does it?"), seconds=1.2)
            assert await waits("Does it?") > 1.9  # they talk to each other
    asyncio.run(run())


@pytest.mark.parametrize("then", ["it is over", "it is his arms"])
def test_a_noise_does_not_keep_a_single_word_from_him(house, monkeypatch, then):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Evening.", 0.3))
            await soon(lambda: said() == ["Evening."])
            h.eleven.patience_s, noise = 6, True
            monkeypatch.setattr(Hearing, "speaking", property(lambda _: noise))
            await h.somebody_says("Wait.", lambda e: e.speaks("I am waiting."))
            await asyncio.sleep(1.5)
            assert len(said()) == 1  # somebody may be going on
            if then == "it is over":
                noise = False
            else:
                monkeypatch.setattr(h.hub, "_whirrs", lambda: True)
            await soon(lambda: len(said()) == 2, 2)
    asyncio.run(run())


def test_told_to_sleep_he_wakes_for_nothing_but_his_name(house, monkeypatch):
    from teddypi.voice import service

    monkeypatch.setattr(service, "GOODNIGHT_S", 0.6)
    monkeypatch.setattr(service, "NAME_S", 0.8)

    async def run():
        async with house() as h:
            store.set_autonomy(wander_until=time.time() + 600)

            async def goodnight(e):
                follows = time.monotonic()
                assert "asleep" in (await e.calls("sleep"))["result"]["now"]
                assert bus.recent("errand", n=1, max_age_s=time.monotonic() - follows)  # and nobody any more
                await e.speaks("Goodnight.", 0.5)
            await h.somebody_says("Teddy, go to sleep until I call you.", goodnight)
            await soon(lambda: said() == ["Goodnight."] and h.hub.voice == "off", 5)
            assert store.autonomy_state()["wander_until"] == 0  # nor does he work on something of his own

            bus.publish("warn", {"text": "My battery is low. Please charge me."})
            for words in ("Sarah, did you take the keys?", "Tony is asleep now.", "Goodnight, Teddy."):
                heard = len(h.eleven.ears)
                await h.somebody_says(words, seconds=len(words.split()) * 0.3 + 0.3)
                await soon(lambda: len(h.eleven.ears) > heard)
                await soon(h.hub._listens.done)
            h.hub.engine.fx.notice("Somebody came in.")
            await asyncio.sleep(0.3)
            assert h.hub.voice == "off" and h.hub.untold and said() == ["Goodnight."]

        async with house() as h:  # he was switched off and on again
            assert h.hub.status()["asleep_since"] and not h.eleven.prompt
            await h.somebody_says("Hey, Teddy.", lambda e: e.speaks("Yes?"), 0.8)
            await soon(lambda: said() == ["Goodnight.", "Yes?"])
            assert "called you by your name. You slept since" in h.eleven.prompt
            assert not h.hub.asleep
        async with house() as h:
            assert not h.hub.asleep
    asyncio.run(run())


def test_what_he_dreamed_and_found_out_he_knows_at_the_next_talk(house, monkeypatch):
    from teddypi.voice import service

    monkeypatch.setattr(service.LabClient, "dreams", lambda self, since=None: {"lately": {"tried": 1200, "new": [
        {"name": "one_leg", "says": "stand on one leg", "holds_up": 0.97}]}})

    async def run():
        async with house() as h:
            bus.publish("learned", {"text": "My left knee is softer than my right one."})
            await soon(lambda: h.hub.news and h.hub.dreamed)
            await h.somebody_says("Teddy, is there any news from your knees?")
            await soon(lambda: h.hub.voice == "on" and h.eleven.prompt)
            for words in ("tried out 1,200 movements", "one_leg (stand on one leg)", "My left knee is softer"):
                assert words in h.eleven.prompt
            assert not h.hub.news
    asyncio.run(run())


def test_he_looks_up_at_whoever_talks_to_him(house):
    async def run():
        async with house() as h:
            def tilt() -> float:
                return h.hub.body_now().head[1]

            async def looks_up():
                await soon(lambda: tilt() > 25 and not h.teddy.d.head.neck.moving, 6)
                await asyncio.sleep(0.2)
            await h.somebody_says("Teddy, hello.")
            await looks_up()
            await h.hub.sleep_voice("a test")
            await soon(lambda: abs(tilt()) < 1, 8)

            await h.somebody_says("Teddy, hello.")
            await looks_up()
            h.teddy.d.head.neck.angle["tilt"] = -30.0  # he was asked to look down
            await h.somebody_says("Teddy, what is there?")
            await h.hub.sleep_voice("a test")
            await soon(lambda: not h.hub.looks_up)
            await asyncio.sleep(1)
            assert tilt() == -30
    asyncio.run(run())


def test_what_is_wrong_with_him_waits_until_somebody_is_there(house):
    async def run():
        async with house() as h:
            for volts in (10.9, 10.8):
                bus.publish("warn", {"text": f"My battery is low, at {volts} volts. Please charge me."})
            bus.publish("warn", {"text": "I am plugged in, but it goes down.", "kind": "charger"})
            await soon(lambda: len(h.hub.untold) == 2)
            await asyncio.sleep(0.3)
            assert h.hub.voice == "off" and not h.eleven.prompt  # nothing is said into an empty room

            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Evening.", 0.4))
            await soon(lambda: h.hub.live.talk and h.hub.live.talk.saying)
            assert h.hub.untold  # not into the greeting
            told = await soon(lambda: [m["text"] for m in h.eleven.got if m["type"] == "user_message"], 5)
            low, plugged = told[0].splitlines()  # each by itself, and who is to hear it
            assert "10.8 volts" in low and "10.9" not in told[0] and 'tell your human: "I am plugged in' in plugged
            assert not h.hub.untold

            bus.publish("warn", {"text": "Camera disconnected.", "kind": "camera"})  # somebody is there now
            await soon(lambda: "Camera" in h.eleven.got[-1].get("text", ""), 4)
    asyncio.run(run())


def test_a_sign_in_his_words_is_for_his_arms(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.hands.CHANCE", (0.0,))  # no small gestures

    async def run():
        async with house() as h:
            body = h.teddy.d
            monkeypatch.setattr(body.touch, "feed", lambda *a: [])
            body.touch.held = False
            t0 = []

            async def answer(e):
                await e.speaks("Good. You rather need it. 👋 Goodnight.", 2.0)
                t0.append(time.monotonic())
            await h.somebody_says("Teddy, I am going to bed.", answer)
            await soon(lambda: body.current)
            assert body.latest.skill == "goodbye"  # that is what he says with it
            assert 1.0 < time.monotonic() - t0[0] < 2.0  # not before he gets there
            await soon(lambda: said() == ["Good. You rather need it. Goodnight."])
            assert "👋 hello" in h.eleven.prompt

            await soon(h.hub.live.talk.hands._chosen.done, 8)
            nods, act = [], body.head.gesture
            monkeypatch.setattr(body.head, "gesture", lambda name, *a, **k: nods.append(name) or act(name, *a, **k))
            await h.somebody_says("Teddy, are you there?", lambda e: e.speaks("👍 Yes.", 0.5))
            await soon(lambda: nods == ["nod"])

            async def asked(e):
                await e.calls("act", move="nod")
                await e.speaks("Nodding. 👍 There.", 2.0)
            await h.somebody_says("Nod for me.", asked)
            await soon(lambda: said()[-1] == "Nodding. There.", 6)
            assert nods == ["nod"] * 2  # the sign beside it would have been another one
    asyncio.run(run())


async def tells_a_story(h, seconds: float = 8.0) -> str:
    """He is in the middle of a long sentence, and nobody answers him any more."""
    story = "I would like to tell you a very long story about a kettle and a bear who lived in a small house by the sea"
    await h.somebody_says("Teddy, hello.", lambda e: e.speaks(story, seconds))
    await soon(lambda: h.hub.live.talk and h.hub.live.talk.saying and h.hub.audio.talking)
    await soon(lambda: h.eleven.ears)
    await asyncio.sleep(1.2)
    assert h.hub.audio.talking and h.hub.audio.speaker.queue and h.eleven.heard_s < 1
    return story


def test_a_story_without_an_end_goes_on(house):
    async def run():
        async with house() as h:
            def told():
                return sum(m.get("text", "").startswith(GO_ON) for m in h.eleven.got)
            await h.somebody_says("Teddy, tell me a story.", lambda e: e.speaks(
                "There was a bear who lived on a hill, and every morning he walked down to...", 1.0))
            await soon(lambda: h.hub.live.talk and h.hub.live.talk.saying)
            assert not told()  # not before he has said it
            await soon(told)
            assert 'The last they heard of you was "hill, and every morning he walked down to".' in h.eleven.got[-1]["text"]
            await h.eleven.speaks("the river, and there...", 0.5)
            await soon(lambda: told() == 2)
            await h.eleven.speaks("he fished. That is all.", 0.5)
            await soon(lambda: said()[-1] == "he fished. That is all.")
            await h.somebody_says("And then?", lambda e: e.speaks("Well...", 0.5))
            await soon(lambda: said()[-1] == "Well...")
            await asyncio.sleep(0.5)
            assert told() == 2  # that was all he had to say
            wait = "I am looking around the whole room for your shoes, and that takes me a while..."

            async def looks(e):
                await e.calls("look", to="up")
                await e.speaks(wait, 0.5)
            await h.somebody_says("Where are my shoes?", looks)
            await soon(lambda: said()[-1] == wait)
            await asyncio.sleep(0.5)
            await h.hub.live.talk.news("A picture of a shelf.")
            seen = "There is a shelf with ten books, a cactus, a photo frame and..."
            await h.eleven.speaks(seen, 0.5)
            await soon(lambda: said()[-1] == seen)
            await asyncio.sleep(0.5)
            assert told() == 2  # more he would have to make up

            async def nods(e):
                await e.calls("act", move="nod")
                await e.speaks(f"{seen[:-4]} one day the shelf fell over, and everybody in the house woke up and...", 0.5)
            await h.somebody_says("Nod, and tell me about it.", nods)
            await soon(lambda: told() == 3)  # that is a story, whatever he does beside it
    asyncio.run(run())


def test_somebody_talks_over_him_and_he_listens(house):
    async def run():
        async with house() as h:
            story = await tells_a_story(h)
            before, t0 = h.eleven.heard_s, time.monotonic()
            question = asyncio.create_task(h.somebody_says("Teddy, what time is it?", lambda e: e.speaks("Late."), 1.5))
            await soon(lambda: not h.hub.audio.speaker.queue)
            assert time.monotonic() - t0 < 1.2 and not question.done()  # two words are enough
            await h.eleven.send("audio", audio_base_64=PCM, event_id=1)  # of the story, still on its way
            await soon(lambda: said()[1:] == ["Late."])
            assert h.eleven.got[-1] == {"type": "user_message", "text": "Teddy, what time is it?"}
            assert h.eleven.heard_s - before < 0.1  # in words, and not once more as a sound
            await question
            await h.somebody_says("And the day?", lambda e: e.speaks("Wednesday."))  # his ears are open again
            await soon(lambda: said()[2:] == ["Wednesday."] and h.eleven.heard_s - before > 0.4)
            assert [e["text"] for e in memory().events(("heard",))][1:] == ["Teddy, what time is it?", "And the day?"]
            assert said()[0].endswith("...") and story.startswith(said()[0][:-4]) and len(said()[0]) < 40
            assert len(h.played) == 3  # the story, "Late." and "Wednesday."
    asyncio.run(run())


def test_a_scrap_of_his_own_voice_is_nobody_who_talks_over_him(house, monkeypatch, caplog):
    """The noise of his hands lets it through, and his ears make other words of it. "Stop" counts, whoever it was."""
    caplog.set_level("INFO")

    async def run():
        async with house() as h:
            await tells_a_story(h)
            monkeypatch.setattr("teddypi.voice.echo.Echo.himself", lambda self, seconds: (0.5, 20.0))  # in step with him
            got = len(h.eleven.got)
            h.eleven.saying, h.level = "It is so heavy.", 6000
            await asyncio.sleep(1.5)
            h.level = 200
            await soon(lambda: "his own voice, by 0.50, 20 dB: 'It is so heavy.'" in caplog.messages)
            assert h.hub.audio.talking and not h.hub.over and h.eleven.got[got:] == []
            assert h.hub._himself("No, it is", 0, False) and not h.hub._himself("No, stop!", 0, False)
            await h.somebody_says("Teddy, stop.", lambda e: e.speaks("Stopped."))
            await soon(lambda: said()[1:] == ["Stopped."])
    asyncio.run(run())


def test_what_may_be_a_scrap_of_his_own_voice_has_to_be_read_twice(house, monkeypatch):
    async def run():
        async with house() as h:
            await tells_a_story(h)
            monkeypatch.setattr("teddypi.voice.echo.Gate.louder", lambda self, seconds: 5.0)  # than what he leaves behind
            for words in "There was a", "That is":  # read once, and then never again
                h.hub.reads(words, False)
                assert h.hub.audio.talking and not h.hub.over
                await asyncio.sleep(1.6)
            for words in "Which", "Which lamp":
                h.hub.reads(words, False)
                assert not h.hub.over
                await asyncio.sleep(0.2)
            h.hub.reads("Which lamp is", False)
            assert h.hub.over == ["Which lamp is"]
            await soon(lambda: not h.hub.audio.talking)
            h.hub.reads("Which lamp is that?", True)
            await soon(lambda: [m.get("text") for m in h.eleven.got][-1:] == ["Which lamp is that?"])
    asyncio.run(run())


@pytest.mark.parametrize("words_first", [False, True])
def test_told_to_stop_in_a_story_he_knows_how_far_he_got(house, words_first):
    async def run():
        async with house() as h:
            h.eleven.words_first = words_first
            story = await tells_a_story(h)
            await h.somebody_says("Teddy, stop.", lambda e: e.speaks("Stopped."))
            await soon(lambda: said()[1:] == ["Stopped."])
            last = " ".join(said()[0].split()[-9:-1])
            assert h.eleven.got[-1] == {"type": "user_message", "text": "Teddy, stop. <senses>You are quiet now: a word, or none. "
                                                                        f'The last they heard of you was "{last}".</senses>'}
            assert not any("You were told to stop" in m.get("text", "") for m in h.eleven.got)
            assert [e["text"] for e in memory().events(("heard",))][-1] == "Teddy, stop."
            rest = " ".join(story.split()[len(said()[0].split()) - 1:])  # that he had not said yet, for "go on"
            await soon(lambda: f'nobody has heard it: "{rest}"' in h.eleven.got[-1].get("text", ""))
            assert h.eleven.got[-1]["type"] == "contextual_update"  # and he does not begin with it by himself
            await h.somebody_says("Go on.", lambda e: e.speaks("The kettle was..."))
            await soon(lambda: GO_ON in h.eleven.got[-1].get("text", ""))  # such a short piece is no story
    asyncio.run(run())


def test_asked_to_go_on_at_once_he_knows_what_is_left_and_when_that_is_over(house):
    async def run():
        async with house() as h:
            def told(what):
                return [m["text"] for m in h.eleven.got if what in m.get("text", "")]
            await tells_a_story(h)
            await h.somebody_says("Wait.", lambda e: e.speaks("Waiting.", 0.5))
            await soon(lambda: said()[1:] == ["Waiting."] and not h.hub.audio.talking)
            assert not told("nobody has heard it")  # with that he might have gone on

            async def goes_on(e):
                rest, = told("nobody has heard it")
                await e.speaks(f"...{rest.split('"')[1]}", 1.0)
            await ask(h, "Go on.", goes_on)
            await soon(lambda: said()[-1].endswith("by the sea"))
            await asyncio.sleep(1)
            assert not told(GO_ON)  # there is no more of it
    asyncio.run(run())


def test_he_is_told_all_that_was_left_of_his_story_and_nothing_of_an_older_one(monkeypatch):
    monkeypatch.setattr("teddypi.voice.talk.REST_S", 0.1)
    line, told, quiet = "The old lighthouse stood on a rock, far out in the grey sea.", [], True
    audio = SimpleNamespace(speaker=SimpleNamespace(cut=lambda: None), talking=False)
    hub = SimpleNamespace(audio=audio, talks=lambda: not quiet, engine=SimpleNamespace(on_teddy_spoke=lambda text: None),
                          last_stop_t=0.0)

    async def run():
        nonlocal quiet
        talk = Talk(LiveBrain(hub), ROUTE)

        async def tell(text, answer=True, about=""):
            told.append((text, answer, about))
        talk.tell = tell

        def tells(text, heard):
            talk.saying = text
            talk.cut_off(" ".join([*text.split()[:heard], "..."]))
        story = " ".join([line] * 30)
        rest, mine = " ".join(story.split()[3:]), "There was once a bear who counted all of the..."
        for text, n, (was, go_on), left in ((story, 3, ALL, rest), (f"{story} And one", 3, BEGUN, f"{rest} And one"),
                                            (mine, 3, BROKEN, "There was once"),  # he had left that one like this himself
                                            (mine, 0, BEGUN, mine)):
            tells(text, n)
            await soon(lambda: told)
            assert told == [(REST.format(was.format(left), "", "", go_on), False, "rest")]
            told.clear()
        for hub.last_stop_t, body in ((time.monotonic() - 9, ("", "")),  # he has begun another move instead
                                      (time.monotonic(), (UNDONE[0].format("squat 4, bow"), UNDONE[1]))):
            talk.undone = time.monotonic(), ["squat 4", "bow"]
            tells(story, 3)
            await soon(lambda: told)
            assert told == [(REST.format(ALL[0].format(rest), *body, ALL[1]), False, "rest")]
            told.clear()
        quiet = False
        tells(" ".join([line] * 9), 3)
        tells("Waiting.", 1)  # that is no story
        await asyncio.sleep(0)
        assert talk.rest
        tells(f"{line} {line}", 20)
        quiet = True
        await asyncio.sleep(0.4)
        assert not told
    asyncio.run(run())


@pytest.mark.parametrize("first, words_first, over", [
    ("", False, True), ("", True, False), ("Waiting.", False, False), ("Waiting.", True, True),
    ("I am waiting right here, until you ask me.", False, True)])
def test_told_to_wait_he_does_not_tell_on(house, first, words_first, over):
    more = "Its keeper was a quiet man who painted the tower white every spring, and he kept the lamp turning all winter."

    async def run():
        async with house() as h:
            story = await tells_a_story(h)
            h.eleven.words_first = words_first

            async def tells_on(e):
                if over:  # nothing was left of the story that they have talked over
                    h.hub.live.talk.rest = ""
                await e.speaks(f"{first}\n{more}".strip(), 0.8, rest_s=6)
            await h.somebody_says("Hold on.", tells_on)
            await soon(lambda: h.eleven.number > 1)
            t0 = time.monotonic()
            await soon(lambda: not h.hub.audio.talking, 4)  # and not for 7 s
            assert (len(first) > 20) == (1.5 < time.monotonic() - t0 < 3)  # a longer sentence is not cut off
            await h.eleven.send("audio", audio_base_64=PCM, event_id=h.eleven.number)  # more of it
            rest = more if over else " ".join(story.split()[len(said()[0].split()) - 1:])
            await soon(lambda: any(f'nobody has heard it: "{rest}"' in m.get("text", "") for m in h.eleven.got))
            assert not h.hub.audio.talking and said()[1:] == [first] * bool(first)
            story = f"{more} That is all."
            await h.somebody_says("Okay, go on.", lambda e: e.speaks(story, 0.5))
            await soon(lambda: said()[-1] == story)  # now they want to hear it
    asyncio.run(run())


@pytest.mark.parametrize("words_first", [False, True])
def test_what_he_says_after_a_call_is_counted_by_itself(house, words_first):
    seen = "There is a shelf with ten books on it, and a cactus, and beside them stands a photo of somebody with a hat."

    async def looks(e):
        await e.speaks("Let me have a look at it.", 0.3, event_id=7)
        await e.calls("feel")
        await e.speaks(seen, 7, event_id=7)

    async def run():
        async with house() as h:
            h.eleven.words_first = words_first
            await h.somebody_says("Teddy, what is there?", looks)
            talk = h.hub.live.talk
            await soon(lambda: talk.saying == seen and talk._n_heard() == 4, 4)
            await h.somebody_says("Wait.", lambda e: e.speaks("Waiting."))
            await soon(lambda: said()[2:] == ["Waiting."], 4)
            n = len(said()[1].split()) - 1
            assert 4 <= n < 8 and seen.startswith(said()[1][:-4])
            rest = " ".join(seen.split()[n:])
            await soon(lambda: any(f'nobody has heard it: "{rest}"' in m.get("text", "") for m in h.eleven.got))
    asyncio.run(run())


@pytest.mark.parametrize("words_first", [False, True])
def test_what_he_is_told_in_passing_he_does_not_read_out(house, words_first):
    told = "<contextual_update>\n<context_id>clock</context_id>\n</contextual_update>"

    async def run():
        async with house() as h:
            h.eleven.words_first = words_first
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks(f"Hello there.\n\n{told}\n\nIt is late.", 1.0, rest_s=7))
            await soon(lambda: h.hub.audio.talking)
            t0 = time.monotonic()
            await soon(lambda: said() == ["Hello there."])
            assert not h.hub.audio.talking and time.monotonic() - t0 < 2
    asyncio.run(run())


@pytest.mark.parametrize("words_first", [False, True])
def test_when_he_has_only_copied_a_line_he_gets_the_words_once_more(house, words_first):
    async def run():
        async with house() as h:
            h.eleven.words_first = words_first

            def got(text):
                return sum(m.get("text") == text for m in h.eleven.got)
            await h.somebody_says("Teddy, what time is it?", lambda e: e.speaks("<clock> is nine fifty-three.", 0.5))
            await soon(lambda: got(ONCE_MORE) == got("Teddy, what time is it?") == 1)
            await h.eleven.speaks("<clock> is nine fifty-three.", 0.5)
            await asyncio.sleep(1)
            assert got("Teddy, what time is it?") == 1 and not said()  # not for ever
            await h.somebody_says("What time is it?", lambda e: e.speaks("It is nine fifty-three.", 0.5))
            await soon(lambda: said() == ["It is nine fifty-three."])
            assert not got("What time is it?")
    asyncio.run(run())


def test_a_question_that_he_says_not_a_word_to_he_gets_once_more(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.eleven.NO_ANSWER_S", 0.8)

    async def run():
        async with house() as h:
            def again():
                return [m["text"] for m in h.eleven.got if m.get("text") == ONCE_MORE or m["type"] == "user_message"]
            await h.somebody_says("Teddy, tell me a story about a clock.")
            assert await soon(lambda: len(again()) > 1 and again()) == [ONCE_MORE, "Teddy, tell me a story about a clock."]
            await h.eleven.speaks("There was a clock that went backwards.", 0.3)
            await soon(said)
            await h.somebody_says("How old was it?", lambda e: e.speaks("Nobody knew.", 0.3))
            await h.somebody_says("That is a sad story.")  # to that he need not say anything
            await asyncio.sleep(1)
            assert len(again()) == 2
    asyncio.run(run())


def test_of_half_a_sentence_he_gets_the_whole(house):
    """Beside the tune of his dance his agent heard "What time is", and waited 5 s for more (2027-01-01)."""
    async def run():
        async with house() as h:
            def told():
                return [m["text"] for m in h.eleven.got if m.get("text") == eleven.NOT_ALL or m["type"] == "user_message"]

            async def hears(text, read):
                h.eleven.saying = ""
                h.hub.reads(read, paused=True)
                h.eleven.told = None
                await h.eleven.hears(text)
                await soon(lambda: h.hub.live.talk.they_said[-1].startswith(text))
            await h.somebody_says("Hello, Teddy.", lambda e: e.speaks("Hello.", 0.3))
            await soon(lambda: said() == ["Hello."])
            await asyncio.sleep(1.8)
            await hears("What time is", "What time is it?")
            assert await soon(lambda: told()[1:]) and told() == [eleven.NOT_ALL, "What time is it?"]
            assert h.hub.live.talk.request == "What time is it?"
            for text, read in (("Walk over to the", "Walk over to the"), ("Look left.", "Look left. And then up."),
                               ("Don't", "Don't stop."), ("Turn", "He is at the table.")):
                await hears(text, read)
            await asyncio.sleep(0.3)
            assert len(told()) == 2
    asyncio.run(run())


def test_told_to_do_something_he_does_not_just_keep_silent(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.eleven.NO_ANSWER_S", 0.8)

    async def run():
        async with house() as h:
            def again():
                return [m["text"] for m in h.eleven.got if m["type"] == "user_message"]
            for silence_is_right in "Stand still.", "Say nothing until I am back.", "Go to the...", "Turn left.":
                await h.somebody_says(silence_is_right)
                h.hub.live.talk.sent = "Turn left.", NEVER  # that his body has had before him
                await asyncio.sleep(1)
                assert not again(), silence_is_right
            await h.somebody_says("Teddy, kick Kim in the shin.")
            assert await soon(again) == ["Teddy, kick Kim in the shin."]
            await h.eleven.speaks("No.", 0.2)
            assert await soon(said) == ["No."]
    asyncio.run(run())


def test_told_to_wait_he_may_say_a_little_more_than_a_word(house):
    async def run():
        async with house() as h:
            await tells_a_story(h)
            await h.somebody_says("Wait.", lambda e: e.speaks("I stopped. Go on when you're ready.", 0.4))
            await soon(lambda: said()[1:] == ["I stopped. Go on when you're ready."])
    asyncio.run(run())


def test_a_question_that_begins_with_wait_gets_an_answer(house):
    async def run():
        async with house() as h:
            await tells_a_story(h)
            await h.somebody_says("Wait, why?", lambda e: e.speaks("The sea was too loud."))
            await soon(lambda: said()[1:] == ["The sea was too loud."])
            assert {"type": "user_message", "text": "Wait, why?"} in h.eleven.got
    asyncio.run(run())


def test_told_to_stop_he_does_not_end_his_sentence(house):
    """ "The picture is on my page, under" "Stop." "Under Pictures and clips.", twice (2027-01-01)."""
    async def run():
        async with house() as h:
            for asks, says, ends, heard in (
                    ("Where is the picture?", "The picture is on my page, under Pictures and clips.",
                     "Under Pictures and clips.", []),
                    ("How late is it?", "It is a quarter past nine already, in the evening.", "...the evening. Stopped.", []),
                    ("What is next to you?", "Beside me stands a tall lamp with a yellow shade.", "Stopped.", ["Stopped."])):
                n, ahead = len(said()), 0
                await h.somebody_says(asks, lambda e, says=says: e.speaks(says, 5))
                await soon(lambda: h.hub.audio.talking)
                await asyncio.sleep(2.6)
                await h.somebody_says("Teddy, stop.", lambda e, ends=ends: e.speaks(ends, 0.6))
                await soon(lambda: len(said()) > n and said()[n].endswith("..."))
                for _ in range(40):
                    await asyncio.sleep(0.05)
                    ahead = max(ahead, h.hub.audio.speaker.until - time.monotonic())
                assert said()[n + 1:] == heard and (ahead > 0.3) == bool(heard), (said(), ahead)
    asyncio.run(run())


def test_asked_to_go_on_he_does_not_only_end_the_sentence(house):
    async def run():
        async with house() as h:
            def told():
                return sum(m.get("text", "").startswith(GO_ON) for m in h.eleven.got)
            await tells_a_story(h)
            await h.somebody_says("Wait.", lambda e: e.speaks("Waiting."))
            await soon(lambda: said()[1:] == ["Waiting."])
            await h.somebody_says("Go on, please.", lambda e: e.speaks("...by its sound, before it came into view.", 0.4))
            await soon(told)
            await h.eleven.speaks("...One night it did not come at all.", 0.4)
            await soon(lambda: said()[-1].endswith("at all."))
            await asyncio.sleep(0.5)
            assert told() == 1
    asyncio.run(run())


def test_talked_over_before_his_story_is_written_he_knows_how_far_he_got(house):
    story = "The kettle had been on the stove since the morning, and the bear waited for it to boil, because the whole house " \
            "was cold and he had promised everybody some tea. Nobody came."

    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, a story.", lambda e: e.speaks(story, 7.0, rest_s=2, written_s=2.5))
            await soon(lambda: h.hub.audio.talking)
            talk = h.hub.live.talk
            await soon(lambda: talk._n_heard() == 5, 3)
            begun = talk.saying
            assert story.startswith(begun) and begun.endswith("he had pro") and talk.near().startswith("The kettle")
            await h.somebody_says("Wait.", lambda e: e.speaks("Waiting."))
            await soon(lambda: said()[1:] == ["Waiting."], 4)  # and not all of the story, when its words come
            n = len(said()[0].split()) - 1
            assert 5 <= n < 9 and story.startswith(said()[0][:-4])
            assert any(f'The last they heard of you was "{" ".join(story.split()[:n][-8:])}"' in m.get("text", "")
                       for m in h.eleven.got)
            rest = " ".join(story.split()[n:])
            await soon(lambda: [m["text"].split('"')[1] for m in h.eleven.got if "nobody has heard it" in m.get("text", "")]
                       == [rest], 4)
    asyncio.run(run())


def test_one_word_waits_until_he_has_finished(house):
    async def run():
        async with house() as h:
            story = await tells_a_story(h, 2.2)
            before, h.eleven.patience_s = h.eleven.heard_s, 6
            await h.somebody_says("Yes.", lambda e: e.speaks("Good."))
            assert h.hub.audio.speaker.queue and h.eleven.heard_s == before
            await soon(lambda: said() == [story, "Good."])  # he was not interrupted, and does not wait for more
            assert h.eleven.got[-1] == {"type": "user_message", "text": "Yes."} and h.eleven.heard_s == before
    asyncio.run(run())


def test_a_quick_answer_is_told_to_him(house):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Shall I wave?", 1.5))
            await soon(lambda: h.hub.reading and h.hub.audio.talking and time.monotonic() > h.hub.audio.voice_until)
            before = h.eleven.heard_s
            await h.somebody_says("Yes, please.", lambda e: e.speaks("Good."), 0.8)  # before the microphone is open again
            await soon(lambda: h.eleven.got[-1:] == [{"type": "user_message", "text": "Yes, please."}])
            assert h.eleven.heard_s - before < 0.1
            await h.eleven.send("audio", audio_base_64=PCM, event_id=1)  # a rest of the question
            await soon(lambda: said() == ["Shall I wave?", "Good."])
            assert len(h.played) == 2  # and that is heard, although nothing was interrupted
    asyncio.run(run())


@pytest.mark.parametrize("words, seconds, before_s, late_s", [
    ("Can you wave at me?", 1.6, 0.55, 0), ("Why?", 0.4, 0.3, 0.7),  # begun over his last word, and read long after it
    ("Why?", 0.4, -0.1, 0), ("Why?", 0.4, -0.3, 0)])  # begun after it: his microphone opens in the middle of the word
def test_a_quick_answer_reaches_him_whole(house, words, seconds, before_s, late_s):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Shall I wave?", 2.0))
            audio, h.eleven.reads_after_s, h.eleven.patience_s = h.hub.audio, late_s, 1
            await soon(lambda: h.hub.reading and audio.talking and audio.voice_until - time.monotonic() < before_s, 5)
            await h.somebody_says(words, lambda e: e.speaks("Good."), seconds)
            await soon(lambda: [m["text"] for m in h.eleven.got if m["type"] == "user_message"] == [words])
            await soon(lambda: said() == ["Shall I wave?", "Good."])
    asyncio.run(run())


def test_what_his_agent_never_takes_he_gets_in_writing(house):
    """A soft voice from across the room: the second pair of ears reads it, and he did nothing."""
    async def run():
        async with house() as h:
            turns: list = []

            async def turn(e):
                turns.append((await e.calls("act", move="turn_left", count=1))["result"]["ok"])
                await e.speaks("Turning left.")
            wrote = lambda: [m["text"] for m in h.eleven.got if m["type"] == "user_message"]  # noqa: E731
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Hello.", 0.3))
            await soon(lambda: said() == ["Hello."] and not h.hub.audio.sounds)
            await asyncio.sleep(1.8)
            h.eleven.hears_from = 30_000
            await h.somebody_says("Stop.", seconds=0.5)  # what stops him has done so already
            await asyncio.sleep(1.6)
            assert not wrote()
            h.eleven.answers.clear()
            await h.somebody_says("Turn to your left.", turn, 1.4)
            t0 = time.monotonic()
            await soon(lambda: turns)
            assert 1 < time.monotonic() - t0 < 2.2 and turns == [True] and wrote() == ["Turn to your left."]
            await h.eleven.send("user_transcript", user_transcript="Left is-")  # of its end it makes something else
            await h.eleven.send("user_transcript", user_transcript="Turn to your left.")  # and then it does, after all
            await soon(lambda: said() == ["Hello.", "Turning left."])
            assert [e["text"] for e in memory().events(("heard",))] == ["Teddy, hello.", "Turn to your left."]
            await asyncio.sleep(1)
            assert len(wrote()) == 1
    asyncio.run(run())


def test_half_a_sentence_waits_for_its_other_half(house):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Shall I wave?", 1.5))
            await soon(lambda: h.hub.reading and h.hub.audio.talking and time.monotonic() > h.hub.audio.voice_until)
            await h.somebody_says("Yes, and after that", seconds=1.4)
            await asyncio.sleep(0.6)
            await h.somebody_says("bow.", seconds=0.6)
            await soon(lambda: [m["text"] for m in h.eleven.got if m["type"] == "user_message"])
            assert h.eleven.got[-1]["text"] == "Yes, and after that bow."
    asyncio.run(run())


@pytest.mark.parametrize("words, after_s, in_words", [("Go on.", 0.05, True), ("Why?", 0.3, True),
                                                      ("Can you wave at me?", 1.2, False)])
def test_while_his_motors_run_no_scrap_of_a_quick_answer_reaches_him(house, monkeypatch, words, after_s, in_words):
    """The end of a word makes the agent wait 7 s for the rest of it, whatever it is told meanwhile."""
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Shall I wave?", 1.5))
            audio = h.hub.audio
            await soon(lambda: h.hub.reading and audio.talking)
            monkeypatch.setattr(h.hub, "_whirrs", lambda: True)
            await soon(lambda: time.monotonic() > audio.voice_until + after_s)
            before = h.eleven.heard_s
            await h.somebody_says(words, lambda e: e.speaks("Good."), 0.5 if in_words else 1.6)
            await soon(lambda: said() == ["Shall I wave?", "Good."])
            told = [m["text"] for m in h.eleven.got if m["type"] == "user_message"]
            assert told == ([words] if in_words else [])
            assert h.eleven.heard_s - before < 0.05 if in_words else h.eleven.heard_s - before > 1.4
    asyncio.run(run())


@pytest.mark.parametrize("stopped", [False, True])
def test_without_the_second_pair_of_ears_he_hears_a_quick_answer_from_its_first_word(house, stopped):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Shall I wave?", 1.5))
            await soon(lambda: h.hub.audio.talking and time.monotonic() > h.hub.audio.voice_until)
            h.hub.reading = False
            if stopped:  # what was said before a stop must not come after it, and lift its latch
                h.hub.engine.stop_t = time.monotonic()
            before = h.eleven.heard_s
            # over before the room has been quiet for long, also on a busy computer
            await h.somebody_says("Yes.", lambda e: e.speaks("Good."), 0.25 if stopped else 0.4)
            await asyncio.sleep(0.3)
            heard = h.eleven.heard_s - before
            assert heard < 0.1 if stopped else 0.35 < heard < 0.6
            if not stopped:
                await soon(lambda: said() == ["Shall I wave?", "Good."])
    asyncio.run(run())


@pytest.mark.parametrize("name", ["skip_turn", "`skip_turn`", "Skip turn.", "skip_..."])
def test_the_name_of_his_silence_is_not_said_aloud(house, name):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Hello.", 0.3))
            await soon(lambda: said() == ["Hello."])
            await h.somebody_says("And the yellow one is for Anna.", lambda e: e.speaks(name, 0.5, rest_s=2))
            await soon(lambda: h.eleven.number == 2)
            await asyncio.sleep(0.1)
            assert not h.hub.audio.speaker.queue and not h.hub.live.talk.saying and len(h.played) == 2
            await h.somebody_says("Teddy, what time is it?", lambda e: e.speaks("Skip the small hand. It is late.", 0.3))
            await soon(lambda: said()[1:] == ["Skip the small hand. It is late."])
            assert len(h.played) == 3
    asyncio.run(run())


def test_a_short_answer_does_not_bring_the_question_back(house):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, are you there?", lambda e: e.speaks("Yes.", 0.3))
            await soon(lambda: h.hub.audio.talking)
            before = h.eleven.heard_s
            await soon(lambda: said() == ["Yes."])
            await asyncio.sleep(1)
            assert h.eleven.heard_s == before
    asyncio.run(run())


@pytest.mark.parametrize("before", ["his ears", "his answer", "his next word"])
def test_his_line_breaks_and_nobody_has_to_ask_twice(house, before):
    async def run():
        async with house() as h:
            async def breaks(e):
                if before == "his next word":  # he has done what they wanted
                    await e.calls("act", move="wave")
                await e.ws.close()

            async def answers(e):
                await e.hears("Wave, please.")
                await e.speaks("There.")
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Hello."))
            await soon(lambda: h.hub.audio.voice_until > 0 and not h.hub.talks())
            await asyncio.sleep(0.5)
            if before == "his ears":  # nobody knows what was said
                h.eleven.answers.append(lambda e: e.ws.close())
                h.level = 6000
                await asyncio.sleep(0.5)
                h.level = 200
            else:
                await h.somebody_says("Wave, please.", breaks)
            await soon(lambda: not h.hub.live.voice_on)
            h.eleven.heard_s = 0.0
            h.eleven.answers.append(answers)
            await soon(lambda: h.hub.live.voice_on, 5)
            if before == "his next word":
                await asyncio.sleep(1)
                return [h.eleven.heard_s, *h.eleven.answers] == [0, answers] or pytest.fail("he was asked again")
            await soon(lambda: [e["text"] for e in memory().events(("said",))] == ["Hello.", "There."])
            assert 0.4 < h.eleven.heard_s < 0.7  # that alone, and not the hello before it
    asyncio.run(run())


def test_his_line_breaks_for_longer_and_he_says_so(house):
    async def run():
        async with house() as h:
            async def breaks(e):
                e.down, h.hub.last_wake_t = True, NEVER  # they began to talk a while ago
                await e.ws.close()

            async def answers(e):
                await e.hears("Wave, please.")
                await e.speaks("There.")
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Hello."))
            await soon(lambda: h.hub.audio.voice_until > 0 and not h.hub.talks())
            await h.somebody_says("Wave, please.", breaks)
            await soon(lambda: h.played.count(eleven.recorded(eleven.CANNOT)) == 1, 5)
            h.eleven.heard_s, h.eleven.down, h.hub.next_retry_t = 0.0, False, NEVER
            h.eleven.answers.append(answers)
            await soon(lambda: [e["text"] for e in memory().events(("said",))] == ["Hello.", "There."], 5)
            assert 0.4 < h.eleven.heard_s < 0.7
    asyncio.run(run())


def test_which_words_are_his_own():
    talk = LiveBrain(SimpleNamespace(audio=SimpleNamespace(voice_until=time.monotonic() + 9)))
    talk.last_lines.append("The captain waited for forty years, and then the clock on the wall stopped.")
    for text, whole in ("The captain waited", False), ("For 40 years.", True), ("and the clock on the w", False):
        assert talk.own_words(text, whole)
    for text, whole in ("And then bow.", False), ("and the clock bow", True), ("Hello.", True), ("Stop.", False):
        assert not talk.own_words(text, whole)
    assert talk.own_words("And then")
    talk.audio.voice_until = time.monotonic() - 0.5  # now somebody else can say that, but not what he said last
    assert not talk.own_words("And then") and talk.own_words("the wall") and talk.own_words("for forty years")
    talk.last_lines.append("I do not know where they were.")
    assert not talk.own_words("There?") and talk.own_words("They were.")


def test_what_he_is_saying_just_now_is_recognised_when_his_ears_make_something_else_of_it():
    now = time.monotonic()
    audio = SimpleNamespace(voice_t=now - 10, voice_until=now + 10)
    brain = LiveBrain(SimpleNamespace(audio=audio))
    brain.talk = Talk(brain, Route("eleven", "m"))
    story = " ".join(f"word{i}" for i in range(20)) + " and the captain reduced the wind by one half " + " ".join(["more"] * 20)
    brain.talk.saying = story
    assert brain.talk.near().startswith("word15") and brain.talk.near().endswith("by one half")
    assert brain.own_words("the kept in produce the win", True) and not brain.own_words("can you sit down please", True)
    audio.voice_t, audio.voice_until = now - 1, now + 19  # he comes to that only later
    assert not brain.own_words("the kept in produce the win", True)
    brain.talk.saying = f"{story} And on the hill the bear still waits."
    assert not brain.own_words("Wait.")
    audio.voice_t, audio.voice_until = now - 19, now + 1
    assert brain.own_words("Wait.") and not brain.own_words("Hold on.")


@pytest.mark.parametrize("written, said", [
    ("It is a pan and tilt camera. [Maker's page](https://example.com/a_(b)/faq)", "It is a pan and tilt camera."),
    ("It costs 30 euros. ([Shop](https://example.com/1), [Test](https://example.com/2)).", "It costs 30 euros."),
    ("The [guide](https://example.com) says **no**.", "The guide says no."),
    ("Look at https://www.example.com/page then. It is new (https://a.com/new).", "Look at example.com then. It is new."),
    ("It is at https://example.com/a/b.", "It is at example.com."),
    ("# Two things\n- The `turn_left` move.\n- 3 * 4 is _twelve_.", "Two things\nThe turn left move.\n3 * 4 is twelve."),
    ("Nothing [sic] to see (yet).", "Nothing [sic] to see (yet).")])
def test_a_printed_page_is_not_read_aloud(written, said):
    assert aloud(written) == said


@pytest.mark.parametrize("words", ["Sarah, did you take the keys?",  # to somebody else
                                   "tell you a fairy long story"])  # himself, as his own ears make it out
def test_what_does_not_interrupt_him(house, words):
    async def run():
        async with house() as h:
            await tells_a_story(h, 5)
            h.hub.engine.social = type(h.hub.engine.social)()
            before = h.eleven.heard_s
            await h.somebody_says(words, seconds=1.8)
            await asyncio.sleep(0.5)
            assert h.hub.audio.speaker.queue and h.eleven.heard_s == before and not h.hub.audio.replaying
    asyncio.run(run())


def test_he_talks_with_his_hands_and_they_come_down_when_he_is_interrupted(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.hands.CHANCE", (1.0,))
    monkeypatch.setattr(BodyClient, "asides", lambda self: ["talk_beat_left", "talk_beat_right"])  # the longest: 2.1 s

    async def run():
        async with house() as h:
            body = h.teddy.d
            monkeypatch.setattr(body.touch, "feed", lambda *a: [])  # joints that jump to their place feel like hands
            body.touch.held = False
            await tells_a_story(h)
            await soon(lambda: body.current is None)
            await soon(lambda: body.current)  # the next gesture begins
            await soon(lambda: h.hub.audio.whirrs)  # that noise is his own
            assert not h.hub.body_now().busy  # it is by the way: he can be asked for a move at any time
            await h.somebody_says("Teddy, what time is it?", lambda e: e.speaks("Late."), 1.5)
            await soon(lambda: said()[1:] == ["Late."] and body.current is None)
            arms = {sid: Calibration().to_pulse(sid, deg) for sid, deg in standing().items() if sid in (8, 16)}
            assert body.latest.skill == "stand" and {s: goal for s, goal, _ in h.teddy.moves() if s in arms} == arms
            assert not any("stand" in m.get("text", "") for m in h.eleven.got)  # and nobody makes words about it
    asyncio.run(run())


@pytest.mark.parametrize("word", ["Stop.", "Wait."])
def test_stop_and_wait_are_heard_while_he_talks(house, word):
    async def run():
        async with house() as h:
            await tells_a_story(h)
            await asyncio.to_thread(h.teddy.c.call, "act", move="wave", count=5)
            await soon(lambda: h.hub.body_now().busy)
            t0, said = time.monotonic(), asyncio.create_task(h.somebody_says(word, seconds=0.8))
            await soon(lambda: h.hub.body_now().latched and not h.hub.audio.speaker.queue)
            assert time.monotonic() - t0 < 0.8 and not said.done()
            await said
            await soon(lambda: h.eleven.got[-1].get("text", "").startswith(f"{word} <senses>You are quiet now"))
            await asyncio.sleep(0.3)
            assert h.hub.body_now().latched
            await h.somebody_says("Teddy, go on with that.")
            await soon(lambda: not h.hub.body_now().latched)  # the next thing that is said lifts it
    asyncio.run(run())


def test_a_shout_pauses_him_while_he_talks(house):
    async def run():
        async with house() as h:
            await tells_a_story(h)
            await asyncio.to_thread(h.teddy.c.call, "act", move="wave", count=5)
            await soon(lambda: h.hub.body_now().busy)
            h.hub.engine.hearing.floor, h.level = 20.0, 9000
            await soon(lambda: not h.hub.body_now().busy, 1)
            h.level = 200
            assert not h.hub.body_now().latched
    asyncio.run(run())


def test_he_plays_the_tune_of_a_dance(house):
    """He hears remarks and a stop through it, and it is over with the move. Each dance that he makes up has its own."""
    async def run():
        async with house() as h:
            speaker, played, tunes = h.hub.audio.speaker, [SILENCE], h.hub.tunes
            following, speaker.next = speaker.next, lambda: played.append(following()) or played[-1]
            await soon(lambda: tunes.get("dance_disco") is not None)
            h.hub.tunes = {"wave_right": np.full(60 * 48_000, 8000, np.int16)}
            for count, word in ((2, ""), (5, "Stop.")):
                await h.somebody_says("Teddy, wave.", lambda e, n=count: e.calls("act", move="wave", count=n))
                await soon(lambda: len(speaker.tune) and h.hub.body_now().busy)
                assert len(speaker.tune) < 60 * 48_000  # from where he is by now
                await soon(lambda: 2400 in np.frombuffer(played[-1], np.int16))
                before = h.eleven.heard_s
                if not word:
                    for text in ("That looks very nice.", "And who taught you that?"):
                        await h.somebody_says(text, lambda e, text=text: e.speaks(f"{len(text)} letters.", 0.3), 1.3)
                        await soon(lambda: said()[-1:] == [f"{len(text)} letters."])
                        assert h.eleven.got[-1] == {"type": "user_message", "text": text}
                    assert any(1190 < x < 2390 for x in np.frombuffer(b"".join(played), np.int16)[::480])  # softer beside words
                else:
                    await h.somebody_says(word, seconds=0.8)
                    assert h.hub.body_now().latched
                await soon(lambda: not len(speaker.tune), 20)
                assert h.eleven.heard_s - before < 0.25 and h.hub.body_now().latched == bool(word)
                await soon(lambda: not h.hub.audio.sounds and not h.hub.body_now().busy)
            async def dances(move):
                bus.publish("moving", {"move": move, "job": 9})
                await asyncio.sleep(0.2)
                return len(speaker.tune)
            assert not await dances("bow")

            h.hub.tunes, dreams = tunes, json.loads(GIVEN.read_text())["dreams"]
            for move in [d["move"] for d in dreams if d["effect"] == "dance"][:2]:  # the second is livelier, say
                keep(user_dir() / "lab/moves/dance_6.json", {"move": move})
                assert not await dances("dance_6")
                bus.publish("dreamed", {"name": "dance_6", "effect": "dance"})
                await soon(lambda: tunes.get("dance_6") is not None)
                assert await dances("dance_6") and np.array_equal(speaker.tune[-9600:], tune_to(move)[-9600:])
    asyncio.run(run())


def test_a_quick_word_after_a_stop_is_told_to_him(house):
    async def run():
        async with house() as h:
            await tells_a_story(h)
            await asyncio.to_thread(h.teddy.c.call, "act", move="wave", count=5)
            await soon(lambda: h.hub.body_now().busy)

            async def obeys(e):
                await e.send("interruption", event_id=2)
                await e.speaks("Very well.", 1.2, 2)
            await h.somebody_says("Stop.", obeys, 0.8)
            await soon(lambda: h.eleven.got[-1].get("text", "").startswith("Stop. <senses>You are quiet now"))
            await soon(lambda: h.hub.live.talk.saying == "Very well." and time.monotonic() > h.hub.audio.voice_until)
            before = h.eleven.heard_s
            await h.somebody_says("And then bow.", seconds=0.6)
            assert h.hub.body_now().latched
            await soon(lambda: h.eleven.got[-1] == {"type": "user_message", "text": "And then bow."})
            assert h.eleven.heard_s - before < 0.1
            await soon(lambda: not h.hub.body_now().latched)
            await soon(lambda: not h.hub.audio.talking)
            await h.somebody_says("Thank you.")
            await soon(lambda: h.eleven.heard_s - before > 0.3)  # and he hears again
    asyncio.run(run())


def test_words_for_somebody_else_are_doubted_while_they_are_said(house):
    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.")
            await soon(lambda: h.hub.voice == "on" and memory().events(("heard",)))
            h.hub.engine.social = type(h.hub.engine.social)()
            await asyncio.sleep(0.6)
            said = asyncio.create_task(h.somebody_says("Sarah, did you take the keys?", seconds=1.8))
            doubt = await soon(lambda: [m for m in h.eleven.got if "probably not for you" in m.get("text", "")])
            assert doubt[0]["type"] == "contextual_update" and "talking to Sarah" in doubt[0]["text"] and not said.done()
            await soon(lambda: memory().events(("heard",))[-1]["data"] == {"to_me": False})
    asyncio.run(run())


def test_the_second_pair_of_ears_is_there_when_he_moves_without_a_conversation(house, monkeypatch):
    from teddypi.voice import service

    monkeypatch.setattr(service, "EARS_STAY_S", 0.5)

    async def run():
        async with house() as h:
            await asyncio.sleep(0.3)
            assert not h.eleven.ears  # nobody listens in while he sits still and nobody talks to him
            await asyncio.to_thread(h.teddy.c.call, "act", move="wave", count=5)
            await soon(lambda: h.eleven.ears)
            await h.eleven.ears[0].close(1011)  # they break off ...
            await soon(lambda: len(h.eleven.ears) == 2)  # ... and come back
    asyncio.run(run())


def test_when_his_cable_comes_out_in_a_talk_he_goes_on_over_his_wifi(house, monkeypatch):
    """What comes over a line through a port that is down is only silence. His computer goes on sending there for a while."""
    from teddypi.voice import service

    up, way, renewed = {"eth0": "9", "wlan0": "5"}, "eth0", []
    monkeypatch.setattr(eleven, "port_of", lambda address: "eth0")
    monkeypatch.setattr(eleven, "ports", lambda: up)
    monkeypatch.setattr(service, "ports", lambda: up)
    monkeypatch.setattr(service, "way_out", lambda: way)
    monkeypatch.setattr(Account, "call_anew", lambda self: renewed.append(self))

    async def run():
        nonlocal up, way
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Hello."))
            await soon(lambda: said() == ["Hello."])
            talk, up = h.hub.live.talk, {}
            await asyncio.sleep(1.5)
            assert h.hub.live.talk is talk and not talk.over.is_set()  # nothing else is there: it may be back in a moment
            up, way = {"wlan0": "5"}, ""
            await soon(lambda: talk.over.is_set() and h.hub.voice == "off")
            await asyncio.sleep(1.2)
            assert h.hub.voice == "off" and renewed  # no new line over a dead cable
            way = "wlan0"
            await soon(lambda: h.hub.voice == "on" and h.hub.live.talk not in (talk, None))
            await h.somebody_says("Are you still there?", lambda e: e.speaks("Yes."))
            await soon(lambda: said() == ["Hello.", "Yes."])
    asyncio.run(run())


@pytest.mark.parametrize("needed_s", [0.2, 9])
def test_his_second_pair_of_ears_hangs_up_and_gets_no_goodbye(monkeypatch, needed_s):
    """ElevenLabs does not always answer it. That is no failure, unless he still needs them."""
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")

    async def run():
        async def ears(ws):
            await ws.send(json.dumps({"message_type": "session_started"}))
            ws.transport.pause_reading()  # whatever comes, there is no answer
            await asyncio.sleep(0.4 if needed_s > 1 else 5)
            ws.transport.abort()

        async with serve(ears, "127.0.0.1", 0) as server:
            monkeypatch.setattr(eleven, "API", f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
            audio, hears, t0 = SimpleNamespace(open_ring=[], open_listeners=[], sounds=False), [], time.monotonic()
            reading = asyncio.create_task(eleven.read_along(
                audio, print, lambda: time.monotonic() < t0 + needed_s, lambda yes: hears.append((yes, time.monotonic() - t0))))
            while not reading.done():
                for listener in audio.open_listeners:
                    listener(bytes(2 * MIC_CHUNK))
                await asyncio.sleep(0.02)
            assert hears[0][0] and not hears[1][0] and hears[1][1] < 0.7 and time.monotonic() - t0 < 2
            assert isinstance(reading.exception(), ConnectionClosedError) == (needed_s > 1)
    asyncio.run(run())


def test_he_feels_a_hand_and_says_so(house):
    async def run():
        async with house() as h:
            bus.publish("felt.lifted", {"text": "Someone picked me up or is shaking me."}, src="teddyd")
            felt = await soon(lambda: [m for m in h.eleven.got if "picked me up" in m.get("text", "")])
            assert felt[0]["type"] == "user_message" and h.hub.voice == "on"  # it woke him, and he may answer
    asyncio.run(run())


def test_requests_and_words_through_the_socket(house):
    from teddypi.voice.client import VoiceClient

    async def run():
        async with house() as h:
            c = VoiceClient(h.sock)
            await asyncio.to_thread(c.say, "Dinner is ready.")
            await soon(lambda: h.eleven.read_out == ["Dinner is ready."])  # in his voice, without a conversation
            assert h.hub.voice == "off"
            assert "eleven" in (await asyncio.to_thread(c.text, "What is new?"))["told"]
            got = await soon(lambda: [m for m in h.eleven.got if m["type"] == "user_message"])
            assert "What is new?" in got[0]["text"] and "written to you" in got[0]["text"]
            said = [e["text"] for e in memory().events(("said", "heard"))]
            assert said == ["Dinner is ready.", "What is new?"]
            st = await asyncio.to_thread(c.status)
            assert st["session"] == "on" and st["deep_brain"] is False and json.dumps(st)
    asyncio.run(run())


def test_he_only_claims_to_have_said_what_he_said(house, monkeypatch):
    from teddypi.voice import live
    from teddypi.voice.client import VoiceClient

    async def run():
        async with house() as h:
            c, hub = VoiceClient(h.sock), h.hub
            assert await asyncio.to_thread(c.say, "Good morning.") is True
            with monkeypatch.context() as m:
                m.setattr(live, "SAY_ANSWER_S", 0.2)
                hub.audio.speaker.until = time.monotonic() + 0.6  # he is still talking
                assert await asyncio.to_thread(c.say, "Breakfast.") is False  # not yet
            await soon(lambda: h.eleven.read_out == ["Good morning.", "Breakfast."])

            with monkeypatch.context() as m, pytest.raises(RuntimeError, match="loudspeaker is gone"):
                m.setattr("teddypi.voice.audio.Speaker.gone", True)
                await asyncio.to_thread(c.say, "Unplugged.")

            h.eleven.down, hub.live._account._next = True, ("", NEVER)
            monkeypatch.setattr(hub.engine, "someone_near", lambda s: True)
            with pytest.raises(RuntimeError, match="no voice works"):
                await asyncio.to_thread(c.say, "Offline.")
            assert not await asyncio.to_thread(hub.remind, promise("Your tea."))  # the mind keeps it ...
            h.eleven.down, hub.no_voice_until = False, NEVER
            assert await asyncio.to_thread(hub.remind, promise("Your tea."))  # ... until he could say it
            said = ["Good morning.", "Breakfast.", "Your tea."]
            await soon(lambda: [e["text"] for e in memory().events(("said",))] == said)
    asyncio.run(run())


def test_a_reminder_that_nobody_seems_to_hear(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.service.HEARD_S", 0.4)

    async def run():
        async with house() as h:
            hub, noticed = h.hub, [False]
            monkeypatch.setattr(hub.engine, "someone_near", lambda s: noticed[0])

            async def asked(seconds, every=""):  # the mind asks him again and again
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    if await asyncio.to_thread(hub.remind, promise("It is seven.", every)):
                        return True
                    await asyncio.sleep(0.02)
                return False

            assert not await asked(1.0) and h.eleven.read_out == ["It is seven."] * 2  # at once, after 1 and after 3 "minutes"
            assert not await asked(0.6) and len(h.eleven.read_out) == 3
            noticed[0] = True  # somebody stirs right after the call: they have heard it
            assert await asked(0.2) and len(h.eleven.read_out) == 3
            assert await asked(0.2) and len(h.eleven.read_out) == 4 and not hub.calls  # and whoever is there hears it once
            for day, up, said in (range(24), False, 5), ((), False, 5), ((), True, 6):  # that one is said once, and at night
                monkeypatch.setattr("teddypi.voice.service.DAY", day)  # only to somebody who is up
                noticed[0] = up
                assert await asked(0.2, "2 hours") and len(h.eleven.read_out) == said and not hub.calls
    asyncio.run(run())


def test_what_he_has_promised_to_do_he_does_by_himself(house, monkeypatch):
    """ "Bow at five", "play the rain every evening at ten"."""
    did, plays, asked = [], [], []

    async def run():
        async with house() as h:
            hub, moving = h.hub, bus.subscribe("moving", on_event=lambda ev: did.append(ev.data["move"]))
            monkeypatch.setattr(abilities, "known", lambda: [{"name": "rain", "says": "Rain falls."}])
            monkeypatch.setattr(abilities, "do", lambda name, given, wait_s: plays.append((name, given)) or {"ok": True})
            monkeypatch.setattr(models, "search", lambda question: asked.append(question) or "Rain until 9:30.")
            monkeypatch.setattr(hub.engine, "someone_near", lambda s: False)

            async def at_its_time(does, say="", **more):
                return await asyncio.to_thread(hub.remind, promise(say, does=does, **more))
            assert await at_its_time("rain seconds=600", "It is ten. Here is your rain.")  # once, whoever is there
            assert plays == [("rain", {"seconds": "600"})] and h.eleven.read_out == ["It is ten. Here is your rain."]
            assert "`rain seconds=600`, as promised. You have begun it by yourself" in hub.lately()
            assert await at_its_time("bow") and len(h.eleven.read_out) == 1  # without a word
            await soon(lambda: did == ["bow"])
            await soon(lambda: hub.body_now().busy)
            await soon(lambda: not hub.body_now().busy, 12)
            assert not await at_its_time("rain", late=3700) and len(plays) == 1  # nobody wants it any more
            monkeypatch.setattr("teddypi.voice.service.DAY", ())
            assert await at_its_time("rain", every="2 hours") and len(plays) == 1  # nobody is up
            assert not await at_its_time("search Will it rain in Oslo today?", "Good morning.")
            assert not await at_its_time("search Will it rain in Oslo today?", "Good morning.")  # a second later: not yet again
            assert h.eleven.read_out[1:] == ["Good morning. Rain until 9:30."] and asked == ["Will it rain in Oslo today?"]
            assert 'you reminded them: "Good morning. Rain until 9:30."' in hub.lately()  # "And tomorrow?"
            assert not await at_its_time("search What is in the news?", "It is six.", wake=True, late=300)
            assert re.fullmatch(r"It is .+\. Time to get up\. Rain until 9:30\.", h.eleven.read_out[-1])
            assert not await at_its_time("play_lullaby", "It is seven.", wake=True)  # he calls until they stir
            assert hub.sound[2] == '"Brahms\' lullaby"' and h.eleven.read_out[-1] == "It is seven."
            hub._end_sound()
            await asyncio.sleep(1)  # until what he hears is no longer said over his music
            await ask(h, "Teddy, hello.", lambda e: e.speaks("Good evening."))
            hub.stop_body("a test")  # latched: his body does nothing then, and he knows it
            assert await at_its_time("bow") and did == ["bow"]
            assert (await soon(lambda: [m for m in h.eleven.got if "It did not work: " in m.get("text", "")]))[0]["type"] == (
                "user_message")
            moving.close()
    asyncio.run(run())


def test_ten_more_minutes_said_to_an_alarm_mean_that_alarm(house):
    async def run():
        async with house() as h:
            hub = h.hub
            await asyncio.to_thread(hub.remind, promise("It is seven.", wake=True))
            await soon(lambda: not hub.talks())
            await h.somebody_says("Teddy, ten more minutes.")  # their words open the conversation
            await soon(lambda: hub.voice == "on")
            now = h.eleven.prompt.partition("# Now")[2]
            assert 'you woke them: "It is seven." That is over now.' in now and "`remember` and wake=true before" in now
            await asyncio.to_thread(hub.remind, promise("Your eggs are done."))  # in the middle of one he is told in passing
            await soon(lambda: [m["type"] for m in h.eleven.got if 'you reminded them: "Your eggs' in m.get("text", "")] == [
                "contextual_update"])
            hub.rang = time.monotonic() - 3600, hub.rang[1]
            assert "Your eggs" not in hub.lately()  # an hour later nobody means that one
    asyncio.run(run())


def test_he_wakes_somebody(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.service.WAKE_S", 0.2)

    async def run():
        async with house() as h:
            hub, loud = h.hub, []
            monkeypatch.setattr(hub.engine, "someone_near", lambda s: True)  # he sees them lie there
            say = hub.live.say
            monkeypatch.setattr(hub.live, "say", lambda text: loud.append(hub.audio.speaker.percent) or say(text))
            hub.volume("whisper")
            hub.asleep = time.time()
            p, t0 = promise("It is seven.", "day", wake=True), time.monotonic()
            while len(loud) < 4:
                assert not await asyncio.to_thread(hub.remind, p) and time.monotonic() - t0 < 5
                await asyncio.sleep(0.02)
            assert loud == [50, 65, 80, 95] and time.monotonic() - t0 > 1.4 and hub.audio.speaker.percent == 10
            assert not hub.asleep  # nor need they call him by his name
            hub.engine.social.typed_t = hub.engine.clock()  # they do something
            assert await asyncio.to_thread(hub.remind, p) and len(loud) == 4 and not hub.calls
            assert await asyncio.to_thread(hub.remind, promise("Half past.", wake=True)) and len(loud) == 5  # up already: once
            again = promise("One more minute is up.", wake=True) | {"t": time.time() - 5}
            assert not await asyncio.to_thread(hub.remind, again) and len(loud) == 6  # that they asked for it is no sign of it
            before = time.time()
            await asyncio.to_thread(hub.remind, promise("It is seven. Up you get.", wake=True, late=600))
            up = {when.with_time("Up you get.", t) for t in (before, time.time())}
            assert h.eleven.read_out[-1] in up  # not seven any more
    asyncio.run(run())


def test_when_a_model_is_gone_the_next_one_thinks_in_the_same_voice(house, monkeypatch):
    monkeypatch.setenv("TEDDYPI_MODEL_VOICE", "eleven:gone, eleven:gemini-helium:minimal")

    async def run():
        async with house() as h:  # found out before anybody talks
            await h.somebody_says("Teddy, hello.")
            await soon(lambda: h.hub.voice == "on")
            assert h.hub.status()["voice"] == "eleven:gemini-helium:minimal" and h.hub.wake_failures == 0
            assert [a["conversation_config"]["agent"]["prompt"]["llm"] for a in h.eleven.agents.values()] == ["gemini-helium"]
    asyncio.run(run())


def test_a_conversation_goes_on_while_his_deep_half_cannot_start(house, monkeypatch):
    monkeypatch.setattr("teddypi.voice.service.RETRY_S", 0.2)

    async def run():
        async with house() as h:
            await h.somebody_says("Teddy, hello.", lambda e: e.speaks("Hello."))
            await soon(lambda: said() == ["Hello."])
            talk, failures = h.hub.live.talk, h.hub.brain_failures
            await soon(lambda: h.hub.brain_failures > failures + 1)
            assert h.hub.live.voice_on and h.hub.live.talk is talk
    asyncio.run(run())


def test_an_alarm_rings_without_the_internet(house):
    memory().note("Wake Sam at seven.", "promise", due=time.time() + 3600, say="It is seven.", wake=True)

    async def run():
        async with house() as h:
            sound = eleven.recorded("It is seven.")
            assert sound and not h.played
            h.eleven.down = True
            models.health.failed(ROUTE, "no internet")
            assert not await asyncio.to_thread(h.hub.remind, promise("It is seven.", wake=True))  # nobody has stirred yet
            assert h.played == [sound] and not h.eleven.read_out
            hub, hub.calls = h.hub, {}
            assert not await asyncio.to_thread(hub.remind, promise("It is seven.", wake=True, late=600))
            assert h.played == [sound] * 2 and not h.eleven.read_out  # better the wrong time than none
    asyncio.run(run())


def test_without_any_voice_he_does_not_break(house):
    async def run():
        async with house() as h:
            h.eleven.down = True
            h.hub.live._account._next = ("", NEVER)
            for failed in (1, 2):
                await h.somebody_says("Teddy, are you there?")
                await soon(lambda n=failed: h.hub.wake_failures == n)
                assert h.hub.voice == "off" and not h.hub.audio.replaying
                await asyncio.sleep(0.8)  # until these words count as over
            assert h.played.count(eleven.recorded(eleven.CANNOT)) == 1  # he says so, and does not go on about it
            h.eleven.down = False
            await h.somebody_says("Teddy, hello?")
            await soon(lambda: h.hub.voice == "on")
    asyncio.run(run())
