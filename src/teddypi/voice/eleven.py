"""The Teddy voice: an ElevenLabs agent that hears, answers and speaks in one connection.

`Account` keeps the agent in the owner's workspace the way this file describes it (the voice, the model that thinks, the
tools, the settings) and says exact words in the same voice. `ElevenTalk` is one conversation with it. What he remembers and
how his body is goes along with each conversation; it is not stored in the agent. `read_along` is a second pair of ears for
the words while they are still being said, which the agent keeps to itself until the turn is over. What the agent makes of
words that were for somebody else (whom.py) is neither heard nor done.

It needs ELEVENLABS_API_KEY. His voice is the one called Teddy in that workspace, or ELEVENLABS_VOICE_ID.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import math
import os
import re
import time
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlencode

import httpx2
import numpy as np
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedError

from teddypi.brain import live_dir
from teddypi.companion.attention import FINISHED, NAME_FIRST, NOT_A_MOVE, STOP_ANY, WAIT_WORDS, commands
from teddypi.core.files import jot, kept
from teddypi.mind import soul
from teddypi.mind.models import Route
from teddypi.teddyd.pulse import LOOSE, STUCK, ports
from teddypi.voice import countdown, games
from teddypi.voice.audio import MIC_RATE, NEVER, Audio, Closer, Speaker
from teddypi.voice.changes import PARTS
from teddypi.voice.hands import SIGNS, about_signs
from teddypi.voice.lesson import LET_THEM
from teddypi.voice.line import port_of
from teddypi.voice.talk import A_QUESTION, COUNT_FIRST, COUNTING_NOW, LONG, PROMISE_S, TO_SAY, TOOLS, Talk, part_of, stems
from teddypi.voice.whom import LATE_S, Line, Whom, meant

log = logging.getLogger("teddypi.voice.eleven")

API = os.environ.get("ELEVENLABS_URL", "https://api.elevenlabs.io")
NAME, WAS = "Teddy (TeddyPi)", "Teddy (TonyPi)"  # the agent, in the owner's workspace; until December 2026
SPEECH = "eleven_v4_turbo"
EARS = "scribe_v3_live"
BACKUPS = ("gemini-helium", "deepseek-v41-flash-1214")  # one of them thinks when the voice's own model is silent for 2 s
OUT_RATE = 24_000
ADDRESS_S = 600  # the address of a conversation can be used for 15 minutes
HUSH_S = 3  # so long after he was interrupted the rest of what he wanted to say may still be coming in
QUIET_S = 7  # so long the agent waits at most for more after a single word
HELD_S = 1.5  # ... and mostly after a whole sentence
CANNOT = "I can't reach my mind right now."
# abilities/teaching.py has these
BY_HAND = "My arms are loose. Move them, and let go when that was all.", "My turn.", "What do you call that?"
ALWAYS = CANNOT, LOOSE, STUCK, *games.ALOUD, *BY_HAND  # recorded, for when nothing can be reached, or not soon enough
SILENT = "Stay silent. Use it whenever nothing needs saying: the words were not meant for you (a television, people talking " \
         "to each other), or silence is the better answer."
UNSAID = re.compile(r"\W*skip(_|\s?turn\b|\W*$)", re.I)  # now and then he writes that tool's name and does not call it
TAG = "<"  # what he is told in passing stands in his history between tags, and once he copied one into an answer (2026-12-25)
FIRST = re.compile(r"\s*(.*?(?:[.!?…](?=\s)|$))\s*(.*)", re.S)  # a sentence, and what comes after it
# "I'll call `act` with turn_left 180 and put the `see` into the `then` list", 1 of 45 times: that was a thought (2026-12-25)
THOUGHT = re.compile(rf"`(?:{'|'.join([*TOOLS, 'then', 'after', 'skip_turn'])})`")
LOOKS = re.compile(r"\b(?:look(?:s|ing|ed)?|moment|still|waiting|turning|I (?:can )?see)\b", re.I)
SEEN = re.compile(r"[^.!?…]*\bI (?:(?:can|could|only|still|now) )*see\b", re.I)  # a sentence of what he sees, up to there
AFTER_CALL_S = 3.0  # so soon after a call he may say once more what he has said before it
ENDS_IT_S = 8  # so long after he was told to stop in the middle of a sentence he may still end it
STILL_AT_IT = stems("now still am was say go on begin start move take try do done here there under way will can t m s re ll ve "
                    "nothing add more else")
# "Bowing. Deeper.", an empty line, and "I am back up. That was a rather low one.", when he was still on his way down. In 277
# trials he told of the end of a move before it 9 times, always like that (2027-01-01)
OVER_BY_THEN = re.compile(
    r"\W*(?:(?:and|well|so),? )?(?:(?:there|done|all done|finished)\b[.!]|back\b|(?:that|this)(?:['’]s| is| was)\b"
    r"|i(?:['’]m| am) (?:back|up|done|through|finished|standing|there|down)\b|i(?:['’]ve| have) (?:finished|done)\b"
    r"|i was (?:just )?(?:saying|about to say)\b)", re.I)
EMOJI = re.compile("[\u2600-\u27bf\u2b00-\u2bff\u200d\ufe0f\U0001f000-\U0001faff]+\\s*")  # the voice leaves them out by itself
WORD = re.compile(r"[\w'’]+")
DOUBT = "<senses>The words you hear now are not for you: people talk to each other. Then call `skip_turn`.</senses>"
TRUST = "<senses>The words you hear now are for you after all. Answer them.</senses>"
ONCE_MORE = "<senses>That was said to you, and you have not answered. You get the words once more.</senses>"
NOT_ALL = "<senses>You have heard only the beginning of that. Now you get all of it.</senses>"
SAY_NOTHING = re.compile(r"\b(?:nothing|quiet|silent)\b", re.I)
NOT_FOR_HIM = {"ok": False, "why": "nobody told you to: that was said to somebody else"}
UNHEARD = "<senses>That was said to somebody else, so nobody has heard your answer.</senses>"
# "Uh." They are still thinking
NO_WORD = {"ok": False, "why": "they have not said a word yet"}
UNHEARD_YET = "<senses>They have not said a word yet, so nobody has heard your answer.</senses>"
FOR: ContextVar[Sequence[Line]] = ContextVar("for", default=())  # the words for which he is doing something
# half a second is nothing
LASTING = {"remember", "forget", "keep_stance", "sleep", "volume", "practise", "daydream", "search", "think", "settings",
           "build", "ability"}
AFTER_ALL_S = 1.0  # so long after his turn began it is certain that he keeps silent
NO_ANSWER_S = 5  # ... and so long after a question or a wish that was for him nothing can be on its way any more
TWICE_S = 12  # so long after he got something in writing the agent may still find out that it has heard it as well
SCRAP_S = 3  # ... and so long after it a word or two without an end are its end, whatever it has made of them
EVENTS = ["conversation_initiation_metadata", "ping", "audio", "interruption", "user_transcript", "agent_response",
          "agent_response_correction", "client_tool_call", "client_error"]


class Gone(RuntimeError):
    """What we remember of the workspace is not there any more."""


def recording(text: str) -> Path:
    """Where the sound of a sentence is, once he has recorded it with the voice he has now."""
    voice = os.environ.get("ELEVENLABS_VOICE_ID") or kept(live_dir() / "eleven.json", {}).get("voice")
    return live_dir() / f"{hashlib.sha256(f'{voice} {text}'.encode()).hexdigest()[:16]}.pcm"


def recorded(text: str) -> bytes:
    """A sentence in his voice, without any network, or nothing when he has not recorded it."""
    try:
        return recording(text).read_bytes()
    except OSError:
        return b""


def asks_for_it(text: str) -> bool:
    """Is an answer wanted, or that he does something? To "stand still" and "say nothing" silence is the answer."""
    still = STOP_ANY.search(text) or WAIT_WORDS.match(text) or NOT_A_MOVE.search(text) or SAY_NOTHING.search(text)
    parts = [NAME_FIRST.sub("", text), *re.split(PARTS, text)]  # "Now close your eyes, and then look for me."
    return bool(A_QUESTION.search(text) or FINISHED.search(text) and any(map(commands, parts)) and not still)


def tool_configs() -> dict[str, dict]:
    """His tools in ElevenLabs' words. None makes anybody wait: what takes long answers when it has begun."""
    return {t.name: {"type": "client", "name": t.name, "description": t.description, "expects_response": True,
                     "response_timeout_secs": 30, "pre_tool_speech": "off", "tool_error_handling_mode": "passthrough",
                     **({"parameters": {"type": "object", "properties": {
                         k: {"description": k, **v} for k, v in t.properties.items()}, "required": list(t.required)}}
                        if t.properties else {})}
            for t in TOOLS.values()}


def agent_config(voice: str, route: Route, tool_ids: list[str]) -> dict:
    return {"name": NAME, "tags": ["teddypi"], "conversation_config": {
        "agent": {"first_message": "", "language": "en", "prompt": {
            "prompt": soul.prompt("voice"), "llm": route.model, "reasoning_effort": route.effort or None,
            "service_tier": route.tier or "standard",
            "backup_llm_config": {"preference": "override", "order": [m for m in BACKUPS if m != route.model][:1]},
            "cascade_timeout_seconds": 2,
            "temperature": None, "tool_ids": tool_ids, "ignore_default_personality": True, "built_in_tools": {
                "skip_turn": {"type": "system", "name": "skip_turn", "description": SILENT,
                              "params": {"system_tool_type": "skip_turn", "wait_timeout_secs": -1}}}}},
        # He never speaks up only because it is quiet. "eager" is no quicker and takes every third half-second pause for
        # the end; with "patient" a lone "Stop." can take 5 s (docs/MIND.md).
        "turn": {"turn_timeout": -1, "silence_end_call_timeout": -1, "turn_eagerness": "normal", "speculative_turn": True,
                 "spelling_patience": "off"},
        "asr": {"quality": "high", "provider": EARS, "user_input_audio_format": f"pcm_{MIC_RATE}",
                "keywords": ["Teddy", "Tony"]},
        "vad": {"background_voice_detection": False},  # people talk to him from across the room
        "tts": {"model_id": SPEECH, "voice_id": voice, "agent_output_audio_format": f"pcm_{OUT_RATE}",
                "expressive_mode": False},  # deadpan
        "conversation": {"max_duration_seconds": 7200, "client_events": EVENTS}},
        "platform_settings": {"auth": {"enable_auth": True}, "privacy": {"record_voice": False, "retention_days": 1},
                              "overrides": {"conversation_config_override": {"agent": {"prompt": {"prompt": True}}}}}}


def client() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(base_url=API, timeout=10, limits=httpx2.Limits(keepalive_expiry=120),
                              headers={"xi-api-key": os.environ.get("ELEVENLABS_API_KEY", "")})


class Account:
    def __init__(self, route: Route, http: httpx2.AsyncClient | None = None) -> None:
        self.route = route  # the model that thinks for the voice
        self.http = http or client()
        self.file = live_dir() / "eleven.json"  # what was made: {"voice", "agent", "tools": ids, "want"}
        self._busy = asyncio.Lock()
        self._refused = ""  # a "want" that ElevenLabs did not accept
        self._next: tuple[str, float] = ("", 0.0)  # an address kept ready, and until when it is good

    def call_anew(self) -> None:
        """The connections that it keeps open go through a cable that is out: he would wait for an answer in vain."""
        self._closing = asyncio.create_task(self.http.aclose())  # kept, or it could vanish half done
        self.http = client()

    async def _call(self, method: str, path: str, **kw) -> dict:
        r = await self.http.request(method, path, **kw)
        if r.status_code == 404:
            raise Gone(f"{path}: {r.text[:200]}")
        if r.is_error:
            raise RuntimeError(f"ElevenLabs {method} {path}: {r.status_code} {r.text[:300]}")
        return r.json()

    # ---- the agent -----------------------------------------------------------------------------------------------

    async def voice(self) -> str:
        """The voice the owner made for him; a designed one before a clone."""
        if own := os.environ.get("ELEVENLABS_VOICE_ID") or self._made().get("voice"):
            return own
        rows = (await self._call("GET", "/v2/voices", params={"search": "Teddy", "page_size": 100}))["voices"]
        if not (rows := [v for v in rows if "teddy" in v["name"].lower()]):
            raise RuntimeError("there is no voice called Teddy in the ElevenLabs workspace")
        return min(rows, key=lambda v: v.get("category") != "generated")["voice_id"]

    def _made(self) -> dict:
        return kept(self.file, {})

    async def agent(self) -> str:
        """The id of his agent, made or brought up to date when it has to be. When ElevenLabs refuses a change, he goes on
        with the one he has: an old tool is better than no voice. The next start tries again."""
        async with self._busy:
            voice, made = await self.voice(), self._made()
            want = hashlib.sha256(json.dumps([tool_configs(), agent_config(voice, self.route, [])]).encode()).hexdigest()
            if want not in (made.get("want"), self._refused):
                tools = made.get("tools") or {}
                try:
                    agent, tools = await self._make(voice, made.get("agent", ""), tools)
                except Gone:  # somebody tidied up the workspace
                    agent, tools = await self._make(voice, "", {})
                except RuntimeError as e:
                    if not made.get("agent"):
                        raise
                    log.error("the agent %r stays as it was: %s", NAME, e)
                    self._refused, want, agent = want, made.get("want"), made["agent"]
                else:
                    log.info("the agent %r is up to date", NAME)
                made = {"agent": agent, "tools": tools, "voice": voice, "want": want}
                jot(self.file, made)
            return made["agent"]

    async def _make(self, voice: str, agent: str, tools: dict[str, str]) -> tuple[str, dict[str, str]]:
        if not agent:
            agent, tools = await self._find()
        for name, config in tool_configs().items():
            if name in tools:
                await self._call("PATCH", f"/v1/convai/tools/{tools[name]}", json={"tool_config": config})
            else:
                tools[name] = (await self._call("POST", "/v1/convai/tools", json={"tool_config": config}))["id"]
        body = agent_config(voice, self.route, [tools[name] for name in TOOLS])
        if agent:
            await self._call("PATCH", f"/v1/convai/agents/{agent}", json=body)
        else:
            agent = (await self._call("POST", "/v1/convai/agents/create", json=body))["agent_id"]
        return agent, tools

    async def _find(self) -> tuple[str, dict[str, str]]:
        """An agent and tools made from here before, by a robot that has forgotten it: the newest of that name. ElevenLabs'
        own search by name does not find it (2026-12-23)."""
        ask = {"page_size": 100, "archived": "false", "sort_by": "created_at", "sort_direction": "desc"}
        page = await self._call("GET", "/v1/convai/agents", params=ask)
        while not (agent := next((a["agent_id"] for a in page["agents"] if a["name"] in (NAME, WAS)), "")):
            if not page.get("has_more"):
                return "", {}
            page = await self._call("GET", "/v1/convai/agents", params={**ask, "cursor": page["next_cursor"]})
        prompt = (await self._call("GET", f"/v1/convai/agents/{agent}"))["conversation_config"]["agent"]["prompt"]
        tools = {}
        for tool_id in prompt.get("tool_ids") or []:
            name = (await self._call("GET", f"/v1/convai/tools/{tool_id}"))["tool_config"]["name"]
            if name in TOOLS:
                tools[name] = tool_id
        return agent, tools

    # ---- what it is for ------------------------------------------------------------------------------------------

    async def address(self) -> str:
        """Where the next conversation is held. The one kept ready saves half a second when somebody starts talking."""
        await self.agent()  # it may have to think with another model by now
        (url, until), self._next = self._next, ("", 0.0)
        return url if time.monotonic() < until else await self._sign()

    async def get_ready(self, promised: Iterable[str] = ()) -> None:
        """Called now and then: keep a fresh address, and the sound of what he has to be able to say without any network: that
        there is none, how they can help, and what he has promised to say. An alarm that needs the internet is none."""
        if time.monotonic() > self._next[1]:
            self._next = await self._sign(), time.monotonic() + ADDRESS_S
        files = {recording(text): text for text in (*ALWAYS, *promised)}
        for file, text in files.items():
            if not recorded(text):  # an empty one: he was switched off before it was on his card
                part = file.with_suffix(".part")
                with open(part, "wb") as f:
                    f.write(await self.sound(text))
                    f.flush()
                    os.fsync(f.fileno())
                part.replace(file)
        for old in set(live_dir().glob("*.pcm")) - set(files):
            old.unlink()

    async def _sign(self) -> str:
        ask = "/v1/convai/conversation/get-signed-url"
        try:
            return (await self._call("GET", ask, params={"agent_id": await self.agent()}))["signed_url"]
        except Gone:
            self.file.unlink(missing_ok=True)
            return (await self._call("GET", ask, params={"agent_id": await self.agent()}))["signed_url"]

    async def speak(self, text: str, speaker: Speaker) -> None:
        """Exactly these words, in his voice, with or without a conversation."""
        if pcm := recorded(text):
            return speaker.say(pcm, OUT_RATE)
        cuts = speaker.cuts
        async for pcm in self._speech(text):
            if speaker.cuts != cuts:  # somebody talked over him
                return
            speaker.say(pcm, OUT_RATE)

    async def sound(self, text: str) -> bytes:
        return recorded(text) or b"".join([pcm async for pcm in self._speech(text)])

    async def _speech(self, text: str) -> AsyncIterator[bytes]:
        async with self.http.stream("POST", f"/v1/text-to-speech/{await self.voice()}/stream",
                                    params={"output_format": f"pcm_{OUT_RATE}"},
                                    json={"text": text, "model_id": SPEECH}) as r:
            if r.is_error:
                raise RuntimeError(f"ElevenLabs speech: {r.status_code} {(await r.aread())[:300]!r}")
            half = b""  # of a sample
            async for piece in r.aiter_bytes():
                piece = half + piece
                half = piece[len(piece) & ~1:]
                yield piece[:len(piece) & ~1]


class ElevenTalk(Talk):
    MORE = about_signs()
    TELLS_TIMES = WAITS = True

    def __init__(self, brain, route: Route, account: Account) -> None:
        super().__init__(brain, route)
        self.account = account
        self.ws = None
        self.rate, self.closer = OUT_RATE, Closer()
        self.last = -1  # the number of the newest answer that he has begun to say
        self.dead = -1  # what was made before this event was talked over
        self.unsaid = -1  # ... and this one is no answer: he wanted to stay silent
        self.begins = NEVER  # when the newest answer is to be heard ...
        self.written = -1  # the newest one that has come as a text, which may be long after its first sound
        self.newest = -1  # ... or that has come as either. Of that one:
        self.words: list[list] = []  # each word and its time, as far as its sound has come
        self.spaced = True  # the next letter begins a word
        self.enough = math.inf  # nobody is to hear more words of it
        self.broken = -1, 0  # somebody talked over this answer before that, and has heard so many words of it
        self.hush_t = NEVER  # he was interrupted, and the agent does not know it yet ...
        self.fresh = math.inf  # ... but from this number on it answers what he has been told since then
        self.turn_t = NEVER  # when the agent last took somebody's words as finished
        self.wrote, self.wrote_t = "", NEVER  # what somebody said, and he got in writing
        self.whom = Whom(self)
        self.held: list[tuple[str, dict]] = []  # what he would say and do, until it is known whether he was meant
        self.came = False  # has he begun to answer the words that he has?
        self.took_it = False  # ... or has anything come at all, heard or not?
        self.copied: str | None = None  # the words that he had only a copy of such a line for
        self.played = ""  # ... and the last ones with which a round of a game could have begun

    async def _open(self, prompt: str) -> None:
        self.go(self.whom.open())
        # a dead line is noticed while they still wait for him. With 10 s for closing it, as usual, it took 14 (2026-12-29)
        self.ws = await connect(await self.account.address(), open_timeout=5, ping_interval=2, ping_timeout=4, close_timeout=1,
                                max_size=None, compression=None)
        await self._send(type="conversation_initiation_client_data",
                         conversation_config_override={"agent": {"prompt": {"prompt": prompt}}})
        while (m := json.loads(await self.ws.recv())).get("type") != "conversation_initiation_metadata":
            await self._on(m)
        self.rate = int(m["conversation_initiation_metadata_event"]["agent_output_audio_format"].removeprefix("pcm_"))
        self.go(self._read())
        self.go(self._watch_port())

    async def _watch_port(self) -> None:
        """His cable comes out in the middle of a talk, and he has his Wi-Fi. Over this line nothing comes any more, and nobody
        tells him. Without another way he waits: a Wi-Fi that is back in two seconds goes on with the same line."""
        if port := port_of(self.ws.local_address[0]):
            out = 0
            while out < 5:
                await asyncio.sleep(0.2)
                out = out + 1 if (up := ports()) and port not in up else 0
            self.account.call_anew()
            self.ws.transport.abort()  # there is nobody to say goodbye to
            raise ConnectionError(f"{port} is down")

    async def _close(self) -> None:
        self.whom.close()
        if self.ws is not None:
            await self.ws.close()

    async def _send(self, **event) -> None:
        await self.ws.send(json.dumps(event))

    async def _send_audio(self, pcm: bytes) -> None:
        await self._send(user_audio_chunk=base64.b64encode(self.closer(pcm)).decode())

    async def _tell(self, text: str, answer: bool, about: str = "") -> None:
        if answer:  # when it had nothing more to say, it tells of no interruption
            self.fresh = self.last + 1
            self.wrote, self.wrote_t = text, time.monotonic()
            if text != self.whom.turn_text:
                self.whom.leave()
        await self._send(type="user_message" if answer else "contextual_update", text=text,
                         **({"context_id": about} if about else {}))  # the line before it with that name is gone for the model

    async def _answer(self, call_id: str, name: str, result: dict) -> None:
        await self._send(type="client_tool_result", tool_call_id=call_id, result=json.dumps(result, ensure_ascii=False),
                         is_error=not result["ok"])

    async def say(self, text: str, sound: np.ndarray | None = None, percent: float | None = None) -> None:
        """Exactly this. `sound`: that is there already, and is to be so loud."""
        self._was_said()
        self.saying, self.words = text, []  # known before it is heard, or he might take it for somebody else's words
        try:
            if sound is None:
                await self.account.speak(text, self.audio.speaker)
            else:
                self.audio.speaker.say(sound, OUT_RATE, percent)
        except BaseException:
            self.saying = ""
            raise
        self.go(self._until_heard(text))
        await self._tell(f"<said>You just said aloud: {text}</said>", answer=False)

    def _begins_a_round(self) -> None:
        """Rock, paper, scissors, and it was said to him: what he has comes from his program (games.py), and at once."""
        if self.whom.mine and self.played is not self.request:
            self.played = self.request
            if games.ROUND.search(self.request) and not self.round:
                self.round = self.request
                self.their_hand = self.request, ""  # a look that he asks for himself is the same one
                self.took_it = self.came = True
                self._answers()
                self.go(self._plays_a_round())

    async def _plays_a_round(self) -> None:
        FOR.set(self.whom.turn)
        self.has_sign = games.drawn()
        await self.say(f"{self.has_sign.capitalize()}.")
        self.n_said += 1
        await self._sees_their_hand()

    def _in_a_round(self) -> bool:
        """Until he is told who has won nobody hears what he makes of it himself: "You first.", "Ready." or another sign."""
        return bool(self.round) and (self.request is self.round or bool(games.SHOWS.search(self.request)))

    async def word(self, text: str) -> None:
        await self.account.speak(text, self.audio.speaker)

    def hush(self) -> None:
        self.hush_t, self.fresh = time.monotonic(), math.inf

    def no_more(self, since: float, words: str) -> bool:
        """After "Stop." and some other single words the agent can wait up to 7 s for the rest of the sentence, by the clock
        of the sound that it gets. So it gets all of the quiet at once, and answers 1.1 s after the word (2026-12-23).
        After "Wait." it takes 5 s even so. After a whole sentence it has the answer ready and holds it back, up to 2.2 s: a
        little quiet ends that. While people talk to each other it may take its time (2026-12-24)."""
        alone = len(words.split()) < 3

        async def quiet() -> None:
            for _ in range(round((QUIET_S if alone else HELD_S) * 2)):
                await self._send_audio(bytes(MIC_RATE))  # half a second
        if tell := self.turn_t < since - 1 and (alone or not self.whom.others):
            log.info("nothing more after %r: quiet for the agent", words)
            self.go(quiet())
        return tell

    def not_taken(self) -> list[str] | None:
        return self.whom.missed()

    async def _read(self) -> None:
        async for raw in self.ws:
            await self._on(json.loads(raw))
        raise ConnectionError(f"ElevenLabs ended the conversation: {self.ws.close_code} {self.ws.close_reason}")

    async def _on(self, m: dict) -> None:
        kind = m.get("type")
        ev = next((v for k, v in m.items() if k != "type" and isinstance(v, dict)), {})
        if kind == "interruption" or kind == "user_transcript" and not self.audio.shut:  # it has noticed, and has heard it all
            self.hush_t = NEVER
        if kind == "user_transcript":
            self.turn_t = time.monotonic()
        if kind in ("audio", "agent_response", "client_tool_call"):
            self._makes(kind, ev)
        elif kind == "ping":
            await self._send(type="pong", event_id=ev["event_id"])
        elif kind == "user_transcript":
            if not self._has_it(text := ev["user_transcript"]):
                self.heard(whole := self._all_of_it(text))
                if whole != text:
                    log.info("of %r he has heard only %r", whole, text)
                    self.go(self._gets_it_again(whole, NOT_ALL))
        elif kind == "agent_response_correction":
            if self.saying:  # else he has noted himself how far he got
                self.cut_off(EMOJI.sub("", ev["corrected_agent_response"]))
        elif kind == "interruption":  # a line that was typed gives its own number, the one of the next answer
            self.dead = int(ev["event_id"])
            self.held = [x for x in self.held if x[0] == "client_tool_call"]
            self.cut_off()
        elif kind == "client_error":
            log.warning("ElevenLabs: %s", json.dumps(m)[:500])

    def _has_it(self, text: str) -> bool:
        """The agent has heard after all what he had to be told in writing, and nobody has said another word. That is no new
        wish: he does not do it twice. Of the end of a question it had made "Name is-" (2027-01-01)."""
        scrap = len(text.split()) < 4 and not (FINISHED.search(text) or STOP_ANY.search(text) or WAIT_WORDS.match(text))
        since = time.monotonic() - self.wrote_t
        return not self.whom.lines and since < TWICE_S and (scrap and since < SCRAP_S or part_of(text, self.wrote))

    def _all_of_it(self, text: str) -> str:
        """Beside the tune that he danced to his agent heard "What time is", and waited for the rest. They waited for 7 s
        (2027-01-01). The second pair of ears may have all of it."""
        read = " ".join(line.text for line in self.whom.lines)
        if FINISHED.search(text) or not FINISHED.search(read) or STOP_ANY.search(read) or WAIT_WORDS.match(read):
            return text
        has, words = WORD.findall(text.lower()), [*WORD.finditer(read.lower())]
        at = [i for i in range(len(words) - len(has)) if has and [m[0] for m in words[i:i + len(has)]] == has]
        return read[words[at[-1]].start():] if at else text

    def _makes(self, kind: str, ev: dict) -> None:
        """What he says and does. Nobody hears it when he was not meant, and as long as that is not known it waits. "Stop" is
        never held back."""
        number, wrote = int(ev.get("event_id", self.last)), EMOJI.sub("", ev.get("agent_response", ""))
        text, self.took_it = wrote.partition(TAG)[0], True
        self._begins_a_round()
        if kind == "audio" and number > self.last:
            self.last, self.begins = number, self.audio.voice_until
        ours = self._in_a_round() or time.monotonic() < self.first_word_t
        if kind != "client_tool_call" and (ours or time.monotonic() < self.hub.counts_until):
            # "Counting on my own. Nearly there.", heard when the new year was a second old (2026-12-31)
            self.dead = max(self.dead, number + 1)
            if ours:
                return
        over = number < self.dead or number < self.fresh and time.monotonic() - self.hush_t <= HUSH_S
        if kind == "audio" and over:  # somebody has talked over it
            if self.broken[0] < number:
                self.broken = number, 0
            return
        if kind == "agent_response" and (over or number <= self.broken[0]):
            self._is_left(text.split(), self.broken[1] if number == self.broken[0] else 0)
            return
        self.came = self.came or self.whom.mine is not False
        if self.whom.mine is None and ev.get("tool_name") != "stop":
            self.held.append((kind, ev))
        elif kind == "client_tool_call":
            if not self.only_a_word:
                if len(self.words) > self.enough:
                    self.unsaid = -1  # only the rest of that was not to be heard
                self.enough = math.inf
            self.words, self.spaced = [], True  # what he says after it can have the same number
            if self.whom.mine or ev["tool_name"] == "stop":
                self.go(self.call(ev["tool_call_id"], ev["tool_name"], ev.get("parameters")))
            else:
                self.go(self._answer(ev["tool_call_id"], ev["tool_name"], NO_WORD if self.whom.a_sound else NOT_FOR_HIM))
        elif not self.whom.mine:
            if kind == "audio":
                self.unsaid = number
            else:
                self.go(self.tell(UNHEARD_YET if self.whom.a_sound else UNHEARD, answer=False))
        else:
            if number > self.newest:  # after a call the words come before their sound, else after it
                self._was_said()
                self.newest, self.words, self.spaced, self.enough = number, [], True, math.inf
            if kind == "agent_response":
                self._writes(number, text)
                # "<clock> is nine fifty-three. In front of me is...": nobody heard a word of that (2026-12-25)
                if wrote.lstrip().startswith(TAG) and self.they_said and not (self.called or self.n_said) and (
                        self.they_said[-1] is not self.copied):
                    self.copied = self.they_said[-1]
                    self.go(self._gets_it_again(self.copied))
            elif number != self.unsaid:
                self.hands.begin(self.words)  # with its sound: the text of a long story comes up to 4 s later
                self._spells(ev.get("alignment"))
                self.audio.speaker.say(base64.b64decode(ev["audio_base_64"]), self.rate)
                self._no_further()

    def _writes(self, number: int, text: str) -> None:
        if self.written < number:
            self.saying = ""  # as far as it had come
        self.written = number
        if UNSAID.match(text):
            log.info("he stays silent")  # when the sound came first, an s of it can be heard
            self.unsaid = number
            if number == self.last:
                self.audio.speaker.cut(self.begins)
        else:
            self.says(self._a_word(text) if self.only_a_word else self._for_now(text))

    def _a_word(self, text: str) -> str:
        """Told to wait in the middle of a story he said "Waiting." and told the rest of it, 40 s long, 1 of 6 times
        (2026-12-25). That is not to be heard, but he is told where he has stopped. And "Stop." after "The picture is on my
        page, under" got "Under Pictures and clips.", twice (2027-01-01)."""
        first, rest = FIRST.match(text).groups()
        if (ends := stems(first)) and ends <= stems(self.cut[1]) and time.monotonic() - self.cut[0] < ENDS_IT_S:
            self.enough = 0
            self._no_further()
            return ""
        if self.n_said or len(first.split()) >= LONG:
            first, rest = "", text
        if len(rest.split()) < LONG:
            return text
        self.enough = len(first.split())
        self._no_further()
        if not self.rest:  # "Say the word when you want me to go on" is not his story
            self._is_left(rest.split(), 0)
        return first

    def _for_now(self, text: str) -> str:
        """What they want to hear when his body is through he said at once, in a paragraph of its own, and then once more:
        "Sitting down.", an empty line, and "Done. I am sitting now.", 5 of 30 times. When he was to look in the end he said
        "I've taken the steps. Looking now." as he began, beside "Two steps.", 2 of 45 times (2026-12-25)."""
        if (n := self._not_yet(words := EMOJI.sub(" ", text).split())) is not None:
            self.enough = n
            self._no_further()
            if self._frees_arms(" ".join(words)) == n and not self.counts_later:
                self.go(self._lets_them(self.request))
            elif not self.counts_later:
                self._begins_to_spy()
                if not (n or self.n_said):
                    self.n_said, self.unsaid = 1, self.newest
                    self.go(self.say(games.LET_ME_LOOK))
            return " ".join(words[:n])
        first, _, rest = EMOJI.sub(" ", text).strip().partition("\n")
        yet = self.will_see and not self.tells
        # "Looking.", then he asked how he felt, and with that he told them how far it is to the moon, before he had found it
        ahead = self.searching and self.n_said and not (self.tells or self.has_news) and (
            LOOKS.search(text) or stems(text) & stems(" ".join(self.searching)))
        # "Smaller ones, then.", the call, and "There. Smaller.": 6 of 9 times that he spoke before it (2026-12-29)
        again = not rest and (self._repeats(self.has_said, first, 0) if not self.has_news else not self.unheard and (
            # "My whistle works again.", the whistle, and "My whistle works again." (2027-01-01)
            self.called and time.monotonic() - self.called_t < AFTER_CALL_S and part_of(first, self.has_said)))
        # "Close your eyes, count to eight, and then look for me": he counted, called for the walk, and counted once more
        again = again or self.called and bool(COUNTING_NOW.search(text)) and self._has_counted() and (
            len(re.findall(r"\bcount\b", self.request, re.I)) == 1 and bool(COUNT_FIRST.search(self.request)))
        if THOUGHT.search(text) or yet and self.n_said and LOOKS.search(text) or ahead or again:
            first = ""
        elif yet and (seen := SEEN.search(first)):  # "Waving. I can only see somebody in a grey coat.", and nobody was there
            first = first[:seen.start()]
        elif not self._repeats(first, rest, len(first.split())) and (not rest or not self.comes_later):
            return text
        self.enough = len(first.split())
        self._no_further()
        return first

    def _not_yet(self, words: list[str]) -> int | None:
        """From which of these words on it is too early. He counts by the clock later. Or "I spy, with my little eye, something
        beginning with... let me have a proper look first.", 4 of 4 times. Or "I'm ready. Move my arms as you like.", and his
        motors were on for 5 s more (2027-01-01)."""
        if self.counts_later:
            return countdown.begins(words)
        said = " ".join(words)
        n = games.spies(said) if self.has_spied is not self.request else None
        if n is not None and self._is_to_spy(begins=True):
            return n
        return None if self.promised else self._frees_arms(said)

    async def _lets_them(self, asked: str) -> None:
        """He learns it with an ability, and his call of it may still be on its way."""
        await asyncio.sleep(PROMISE_S)
        if self.request is asked and self._may_learn() and not self.promised:
            self.promised = LET_THEM
            await self.tell(LET_THEM)

    def _repeats(self, said: str, rest: str, n: int) -> bool:
        """ "Five to the right.", an empty line, and "Five to the right. I am moving now.": 4 of 51 answers (2026-12-29). The
        first words were on their way when he was told that nobody has heard any yet. n: before the rest come so many words."""
        more, (once, twice) = stems(rest), (re.findall(r"[\w'’]+", s.lower()) for s in (said, rest))
        over = self.row[1] and self.used == {"act"} and not self.has_news and OVER_BY_THEN.match(rest)
        same = len(once) > 1 and twice[:len(once)] == once  # "Trying again.", and "Trying again. I'll see if I can."
        return bool(said and more) and self.called and len(rest.split()) < 2 * LONG and (
            not TO_SAY.search(self.request) and time.monotonic() - self.called_t < AFTER_CALL_S) and (
            bool(over) or same or len(more & (STILL_AT_IT | stems(f"{said} {self.row[1]}"))) >= 0.6 * len(more)) and (
            len(self.words) <= n or self.words[n][1] > time.monotonic())  # else they are hearing it already

    def _no_further(self) -> None:
        if len(self.words) > self.enough and self.unsaid != self.newest:
            self.unheard = True
            self.audio.speaker.cut(self.words[self.enough][1] - 0.05)
            self.unsaid = self.newest  # and whatever is still to come of it

    def _spells(self, letters: dict | None) -> None:
        """A piece of his voice tells the time of each letter, also of the signs, which it does not say. Beside a move that he
        was asked for a sign is one thing too many, and after it, too: "Nodding. 👍" were two nods, and "👋 The wave is done."
        another wave (2026-12-24). The text of a long story comes only when the model has written all of it, up to 4 s after
        its first sound: until then what he is saying is what has been spelled."""
        now = time.monotonic()
        from_now = max(0.0, self.audio.voice_until - now)
        for c, ms in zip(letters["chars"], letters["char_start_times_ms"]) if letters else ():
            if c in SIGNS and not self.acts:
                self.hands.show(c, from_now + ms / 1000)
            if c == TAG or c == "\n" and self.words and self.comes_later:
                self.spaced, self.enough = True, min(self.enough, len(self.words))
            if c.isspace() or EMOJI.match(c):
                self.spaced = True
            elif self.spaced:
                self.words.append([c, now + from_now + ms / 1000])
                if len(self.words) <= self.enough:
                    self.times.append(self.words[-1][1])
                self.spaced = False
            else:
                self.words[-1][0] += c
        # "Hold it up. Three. Two. One.", and a moment later he counted by the clock, 2 of 6 times (2026-12-31)
        n = self._not_yet([word for word, _ in self.words])
        if self.enough and THOUGHT.search(" ".join(word for word, _ in self.words)):
            n = 0
        if n is not None and n < self.enough:
            del self.times[len(self.times) - min(self.enough, len(self.words)) + n:]
            self.enough = n
        if self.written < self.newest:
            self.saying = " ".join(word for word, _ in self.words[:min(self.enough, len(self.words))])

    def timed(self, text: str) -> Sequence:
        return self.words

    def _n_heard(self) -> int:
        """The word that he is saying just now does not count."""
        return max(0, sum(t < time.monotonic() for _, t in self.words) - 1) if self.words else super()._n_heard()

    def cut_off(self, text: str | None = None) -> None:
        if self.written < self.last != self.broken[0]:
            self.broken = self.last, self._n_heard() if self.newest == self.last else 0
        super().cut_off(text)

    # ---- was he meant? ---------------------------------------------------------------------------------------------

    def reads(self, text: str, paused: bool) -> None:
        super().reads(text, paused)
        self.whom.reads(text, paused)

    def doubted(self) -> None:
        self.whom.doubted()

    def heard(self, text: str) -> None:
        super().heard(text)
        if text := text.strip():
            self.came = self.took_it = False
            self.held = [x for x in self.held if x[0] == "client_tool_call"]  # what he would have said, they have talked over
            self.whom.heard(text)
            self._begins_a_round()
            if asks_for_it(text):
                self.go(self._not_a_word(text))

    async def news(self, text: str, more: str = "", still: Callable[[], bool] = lambda: True) -> None:
        """Of what he began for words that were for somebody else he just knows the end. It can come before he knows that: a
        look can fail at once."""
        if await self._meant(FOR.get()):
            await super().news(text, more, still)
        elif still():
            await self.tell(f"<senses>{text}</senses>", answer=False)

    async def _meant(self, turn: Sequence[Line]) -> bool:
        """For what can wait until it is known."""
        t0 = time.monotonic()
        while turn and self.whom.tells and meant(turn) is None and time.monotonic() - t0 < LATE_S:
            await asyncio.sleep(0.05)
        return meant(turn) is not False

    async def call(self, call_id: str, name: str, args: dict | None) -> None:
        FOR.set(turn := self.whom.turn)  # and everything that he begins with it knows for whose words that was
        self.whom.note(f"Teddy: ({' '.join([name, *map(str, (args or {}).values())])})"[:200])
        if name in LASTING and not await self._meant(turn):  # else he keeps what others are to buy
            await self._answer(call_id, name, NOT_FOR_HIM)
        else:
            await super().call(call_id, name, args)

    def _was_said(self) -> None:
        if self.saying:
            self.whom.note(f"Teddy: {self.saying}")
        super()._was_said()

    def doubt(self, yes: bool) -> bool:
        """What is being said is not for him, or it is after all. Told that before he has the turn, he keeps silent by himself
        (17 of 17 times, 2026-12-23). False: he does not hear those words at all."""
        hears = bool(self.hub.over) or not self.audio.sounds
        if hears:
            self.go(self.tell(DOUBT if yes else TRUST, answer=False, about="whom"))
        return hears

    def whose(self, mine: bool) -> None:
        """It has turned out whether he was meant."""
        held, self.held = self.held, []
        if not mine:
            begun = self.came and not held and bool(self.saying or self.audio.talking)
            log.info("that was for somebody else%s", ", and he falls silent" if begun else "")
            if begun:
                if self.saying:
                    self.go(self.tell(UNHEARD, answer=False))
                self.unsaid, self.saying = self.last, ""
                self.audio.speaker.cut()
                self.hands.end()
            self.their_hand, self.round = ("", ""), ""
            self.brain.on_overheard()
        elif held:
            log.info("he waited %.2f s to know that he was meant", time.monotonic() - self.whom.turn_t)
        self._begins_a_round()
        for kind, ev in held:
            self._makes(kind, ev)
        self.came = self.came and mine  # else nobody has heard it, and it may turn out that he was meant after all

    def after_all(self) -> None:
        """He was told that he was not meant, or is used to it, but he was. If he keeps silent, he gets the words once more."""
        async def once_more(text: str) -> None:
            await asyncio.sleep(max(0.0, self.whom.turn_t + AFTER_ALL_S - time.monotonic()))
            if self.whom.turn_text is text and not self.came:
                self.came = True
                log.info("it was for him after all")
                await self._gets_it_again(text)
        self.go(once_more(self.whom.turn_text))

    async def _not_a_word(self, text: str) -> None:
        """Somebody asked for a story, and he neither said nor did anything for a minute, 1 of 80 times (2026-12-31). Told to
        kick somebody he refused without a word, 7 of 24 times (2027-01-01)."""
        await asyncio.sleep(NO_ANSWER_S)
        engine, for_him = self.hub.engine, self.whom.turn_text is text and self.whom.mine and self.sent[0] != text
        if for_him and not (self.took_it or engine.hearing.speaking) and (self.whom.tells or engine.seems_for_him(text)):
            self.took_it = True
            log.info("not a word from him on %r: he gets it once more", text)
            await self._gets_it_again(text)

    async def _gets_it_again(self, text: str, why: str = ONCE_MORE) -> None:
        await self.tell(why, answer=False)
        await self.tell(text)


async def read_along(audio: Audio, words: Callable[[str, bool], None], needed: Callable[[], bool],
                     ready: Callable[[bool], None] = lambda _: None) -> None:
    """Tell `words` what somebody has said so far, again and again while they talk, also while he does; every pause of
    0.3 s (True) begins a new utterance. Ends when it is not `needed` any more, and raises when ElevenLabs does. `ready` is
    told when it begins to hear and when it does not any more."""
    mic: asyncio.Queue[bytes] = asyncio.Queue()
    for chunk in list(audio.open_ring)[-25:]:  # what is being said just now, while the connection opens
        mic.put_nowait(chunk)
    audio.open_listeners.append(mic.put_nowait)
    how = urlencode({"model_id": EARS, "audio_format": f"pcm_{MIC_RATE}", "language_code": "en",
                     "commit_strategy": "vad", "vad_silence_threshold_secs": 0.3})
    over, closer = False, Closer()

    async def listen() -> None:
        nonlocal over
        while needed():
            pcm = closer(b"".join([await mic.get() for _ in range(3)]), audio.sounds)
            await ws.send(json.dumps({"message_type": "input_audio_chunk", "commit": False, "sample_rate": MIC_RATE,
                                      "audio_base_64": base64.b64encode(pcm).decode()}))
        over = True
        ready(False)  # nobody hears from now on, however long the goodbye takes
        await ws.close()

    try:
        async with connect(f"{API.replace('http', 'ws', 1)}/v1/speech-to-text/realtime?{how}",
                           additional_headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, open_timeout=5, close_timeout=1,
                           ping_interval=2, ping_timeout=2, compression=None) as ws:  # a lost "stop" is soon noticed
            listening = asyncio.create_task(listen())
            try:
                async for raw in ws:
                    m = json.loads(raw)
                    if m.get("error"):
                        raise RuntimeError(f"ElevenLabs {m.get('message_type')}: {m['error']}")
                    if m.get("message_type") == "session_started":
                        ready(True)
                    if text := (m.get("text") or "").strip():
                        words(text, m["message_type"].startswith("committed"))
            finally:
                listening.cancel()
                await asyncio.gather(listening, return_exceptions=True)
    except ConnectionClosedError:
        if not over:  # else it was he who hung up, and ElevenLabs does not always answer that
            raise
    finally:
        ready(False)
        audio.open_listeners.remove(mic.put_nowait)
