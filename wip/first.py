"""His first answer in each talk came after 1.4 s, the later ones after 0.6 to 0.9 (typed, runs 148 to 151). Is that the prompt, which
the model reads for the first time then? And what if it gets something to read as soon as the line is open, while they still talk?
Straight to a test copy of the agent, without the rest of him. Nothing is heard and nothing moves.

    uv run python wip/first.py FILE [N]       FILE: a signed address (wss://...), good for 15 minutes"""
import asyncio
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

from websockets.asyncio.client import connect

ADDRESS = Path(sys.argv[1]).read_text().strip()
N = int(sys.argv[2]) if len(sys.argv) > 2 else 6
PROMPT = json.loads((Path(__file__).parent / "first_prompt.json").read_text())  # with a made-up memory
WARM = "<senses>Somebody has just begun to talk to you, and what they say has not reached you yet. Call `skip_turn`.</senses>"
ASKS = ["What do you think of rain?", "Good morning, Teddy.", "Tell me when somebody comes in.", "How old are you?",
        "I had a long day at work.", "Wave at me, please."]
WAIT_S = 1.8  # as long as they talk
# way: is its prompt a new one for the model, and does it get something to read at once?
WAYS = {"new prompt": (True, False), "new prompt, warmed": (True, True), "old prompt": (False, False), "old prompt, warmed": (False, True)}


async def one(way: str, ask: str) -> dict:
    new, warm = WAYS[way]
    t = time.monotonic()
    async with connect(ADDRESS, open_timeout=8, max_size=None, compression=None) as ws:
        prompt = f"({uuid.uuid4().hex})\n\n{PROMPT}" if new else PROMPT
        await ws.send(json.dumps({"type": "conversation_initiation_client_data", "conversation_config_override": {
            "agent": {"prompt": {"prompt": prompt}}}}))
        while json.loads(await ws.recv()).get("type") != "conversation_initiation_metadata":
            pass
        got = {"way": way, "ask": ask, "open": time.monotonic() - t, "warm": [], "first": None, "says": ""}
        asked, began = None, time.monotonic()

        async def asks():
            nonlocal asked
            if warm:
                await ws.send(json.dumps({"type": "user_message", "text": WARM}))
            await asyncio.sleep(WAIT_S)
            asked = time.monotonic()
            await ws.send(json.dumps({"type": "user_message", "text": ask}))
        task = asyncio.create_task(asks())
        try:
            async with asyncio.timeout(12):
                async for raw in ws:
                    m, now = json.loads(raw), time.monotonic()
                    kind = m.get("type")
                    ev = next((v for k, v in m.items() if k != "type" and isinstance(v, dict)), {})
                    if kind == "ping":
                        await ws.send(json.dumps({"type": "pong", "event_id": ev["event_id"]}))
                    elif kind in ("audio", "agent_response", "client_tool_call", "agent_tool_response", "interruption"):
                        what = kind if kind == "audio" else f"{kind} {ev.get('agent_response') or ev.get('tool_name') or ''}".strip()
                        if asked is None:
                            if not got["warm"] or got["warm"][-1][1] != what:
                                got["warm"].append([round(now - began, 2), what])
                        elif kind in ("audio", "client_tool_call") and got["first"] is None:
                            got["first"] = now - asked
                            got["by"] = what
                        if asked is not None and kind == "agent_response":
                            got["says"] = ev.get("agent_response", "")
                        if got["first"] is not None and (got["says"] or kind == "client_tool_call"):
                            break
        except TimeoutError:
            got["says"] += " (nothing more after 12 s)"
        task.cancel()
    return got


async def main() -> None:
    rows, gate = [], asyncio.Semaphore(4)

    async def run(way, ask):
        async with gate:
            try:
                rows.append(await one(way, ask))
            except Exception as e:
                rows.append({"way": way, "ask": ask, "error": f"{type(e).__name__}: {str(e)[:200]}"})
    await one("old prompt", ASKS[0])  # so that it is an old one
    await asyncio.gather(*(run(way, ASKS[i % len(ASKS)]) for i in range(N) for way in WAYS))
    for way in WAYS:
        mine = [r for r in rows if r["way"] == way]
        s = sorted(r["first"] for r in mine if r.get("first"))
        print(f"## {way}: first sound or call after {statistics.median(s):.2f} s (median of {len(s)}), {s[0]:.2f} to {s[-1]:.2f}; "
              f"the line is open after {statistics.median(r['open'] for r in mine if 'open' in r):.2f} s" if s else f"## {way}: nothing")
        for r in mine:
            print("  ", r.get("error") or f"{r['first'] or 0:.2f} {r.get('by')} | {r['ask']} -> {r['says']!r}" + (
                f" | before: {r['warm']}" if r["warm"] else ""))


asyncio.run(main())
