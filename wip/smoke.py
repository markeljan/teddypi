"""choice.py against a pretend agent: does a typed talk go through at all? python smoke.py TALK"""
import asyncio
import json
import os
import sys
sys.path[:0] = ["/home/claude/tonypi/tests", "/home/claude/tonypi/src"]
from fake_eleven import FakeEleven

SAYS = {"learn": ("Alright. Go ahead.", "learn_move"), "show you a move": ("🤝 Go ahead.", "learn_move"), "teach you": ("Go ahead.", "learn_move"),
        "from me": ("Move them as you like.", "learn_move"), "Forget that": ("Gone.", "forget_move"),
        "show you again": ("Show me.", "learn_move"), "show you another": ("Show me.", "learn_move")}

ACTS = {"Come here like a monkey": dict(move="walk_to_human", how="like a monkey"), "Back to your place": dict(move="go_back"),
        "Come here like a zombie": dict(move="walk_to_human", how="like a zombie"), "ten steps like a soldier": dict(move="walk_soldier", count=10),
        "like a zombie": dict(move="walk_zombie"), "From now on walk like a penguin": dict(about="usual walk_forward", to="walk_penguin"),
        "normally again": dict(about="usual walk_forward", to="default"), "like a penguin": dict(move="walk_penguin"),
        "normally": dict(move="walk_forward"), "three steps": dict(move="walk_forward", count=3), "Come here": dict(move="walk_to_human"),
        "faster": dict(move="walk_fast"), "like an old man": dict(move="walk_old"), "like a monkey": dict(move="walk_gorilla"),
        "step over it": dict(move="walk_forward", how="step over the cable"), "all the same": dict(move="walk_forward", how="over the cable"),
        "try it": dict(move="walk_to_human"), "taken it away": dict(move="walk_to_human")}
# what he calls besides, a moment later
ALSO = {"Now like a penguin": ("act", dict(move="walk_penguin")), "and moan": ("ability", dict(name="sound", given="of=a zombie moaning, seconds=6")),
        "and growl": ("ability", dict(name="sound", given="of=a gorilla growling, seconds=5"))}


class Agent(FakeEleven):
    async def _talk(self, ws):
        self.ws = ws
        json.loads(await ws.recv())
        await self.send("conversation_initiation_metadata", conversation_id="c1", agent_output_audio_format="pcm_24000",
                        user_input_audio_format="pcm_16000")
        async for raw in ws:
            m = json.loads(raw)
            if "user_audio_chunk" in m:
                continue
            self.got.append(m)
            if m["type"] == "user_message":
                asyncio.create_task(self.reacts(m["text"]))

    async def reacts(self, text):
        await asyncio.sleep(0.3)
        for words, (says, ability) in SAYS.items():
            if words in text and "<senses>" not in text:
                asyncio.create_task(self.calls("ability", name=ability))
                await asyncio.sleep(0.3)
                return await self.speaks(says, 0.5)
        for words, args in ACTS.items():
            if words in text and "<senses>" not in text:
                how = {"how": "like a penguin"} if "+" in os.environ.get("ALSO", "") and "Now like a penguin" in text else {}
                asyncio.create_task(self.calls("act" if "move" in args else "settings", **args | how))
                await asyncio.sleep(0.3)
                for more, (tool, its) in ALSO.items():
                    if more in text:
                        asyncio.create_task(self.calls(tool, **its))
                return await self.speaks("Very well.", 0.5)
        if "Say now" in text:
            return await self.speaks(text.partition('Say now: "')[2].partition('"')[0], 1.0)
        if "I spy" in text or "You start" in text or "Another one" in text:
            asyncio.create_task(self.calls("see", eye="head", question="What is there for I spy?"))
            return await self.speaks("Let me look.", 0.4)
        await self.speaks("They have won." if "They have" in text else "You first." if "issors" in text else "Yes.", 0.5)


async def main(name):
    async with Agent() as a:
        d = f"/tmp/smoke/{name}"
        os.makedirs(d, exist_ok=True)
        open(f"{d}/address", "w").write(f"ws://127.0.0.1:{a.port}/?conversation_signature=1")
        env = os.environ | {"TMPDIR": d, "PYTHONUNBUFFERED": "1",
                            "PYTHONPATH": "/home/claude/work/wip:/home/claude/tonypi/tools:/home/claude/tonypi/src"}
        p = await asyncio.create_subprocess_exec(
            "/home/claude/tonypi/.venv/bin/python", "/home/claude/work/wip/choice.py", f"{d}/address", "1", name, env=env,
            cwd="/home/claude/tonypi", stdout=open(f"{d}/out", "w"), stderr=open(f"{d}/err", "w"))
        try:
            print(name, "exit", await asyncio.wait_for(p.wait(), float(os.environ.get("MOST_S", "100"))))
        except TimeoutError:
            p.kill()
            print(name, "ended after 100 s")
asyncio.run(main(sys.argv[1]))
