"""An app for Google's model that is made for robots in motion (gemini-robotics-er-2-streaming-preview, its Live API): one line
stays open for a whole errand. The model calls his tools on it, and after everything that he does the newest picture from his eyes
goes out by itself, so that it never has to ask for one. It answers in words, not with a voice.
https://ai.google.dev/gemini-api/docs/robotics-streaming
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress

from google.genai import types

SEES = " After everything that you do the newest picture from your eyes comes to you by itself. You don't have to ask for one."
EACH_S = 1.0  # Google takes one picture a second
STEPS = 60  # of one errand
SILENT_S, REMINDERS = 15.0, 3  # nothing for so long, or a turn that ends without a word: it is reminded, at most so often in a row
REMINDER = "Go on. Or if you are done, or can't do it, say how it went."


async def errand(client, model: str, system: str, task: str, tools: list[tuple[str, str, dict]], do: Callable[[str, dict], Awaitable],
                 sees: Callable[[], Awaitable[bytes]], spent: Callable[[int, int], None], steps: list[str]) -> str:
    """What he says at the end; what he has done comes into `steps`. tools: name, what it does, its arguments as a JSON schema.
    do(name, args) gives the words and the pictures that the tool answers with."""
    offered = [types.FunctionDeclaration(name=name, description=about, parameters_json_schema=schema, behavior=types.Behavior.BLOCKING)
               for name, about, schema in tools]
    config = types.LiveConnectConfig(response_modalities=[types.Modality.TEXT], system_instruction=system + SEES,
                                     tools=[types.Tool(function_declarations=offered)])
    said, shown, reminders = "", 0.0, 0
    async with client.aio.live.connect(model=model, config=config) as line:

        async def show(jpeg: bytes) -> None:
            nonlocal shown
            await asyncio.sleep(max(0.0, shown + EACH_S - time.monotonic()))
            await line.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))
            shown = time.monotonic()

        await line.send_client_content(turns=types.Content(role="user", parts=[
            types.Part(inline_data=types.Blob(data=await sees(), mime_type="image/jpeg")), types.Part(text=task)]), turn_complete=True)
        shown = time.monotonic()
        async def turn():
            """What comes, until it has nothing more to say or to do."""
            comes = aiter(line.receive())
            with suppress(StopAsyncIteration, TimeoutError):
                while True:
                    yield await asyncio.wait_for(anext(comes), SILENT_S)

        while len(steps) < STEPS:
            async for m in turn():
                if used := m.usage_metadata:
                    spent(used.prompt_token_count or 0, (used.response_token_count or 0) + (used.thoughts_token_count or 0))
                if m.tool_call:
                    said, answers, reminders = "", [], 0
                    for c in m.tool_call.function_calls or []:
                        steps.append(f"{c.name} {json.dumps(c.args or {})}")
                        try:
                            words, pictures = await do(c.name, c.args or {})
                            answer = {"result": words}
                        except Exception as e:  # a tool that can't: the model gets to know why
                            answer, pictures = {"error": str(e)[:500]}, []
                        for jpeg in pictures or [await sees()]:
                            await show(jpeg)
                        answers.append(types.FunctionResponse(id=c.id, name=c.name, response=answer))
                    await line.send_tool_response(function_responses=answers)
                elif m.server_content and m.server_content.model_turn:
                    said += "".join(p.text or "" for p in m.server_content.model_turn.parts or [] if not p.thought)
            if said.strip() or reminders == REMINDERS:
                break
            reminders += 1  # it often ends its turn after a look, and then each would wait for the other until Google hangs up
            await line.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=REMINDER)]), turn_complete=True)
    return said.strip()


def his(server) -> Callable[[str, dict], Awaitable]:
    """His tools, called directly instead of through a port: words, and pictures as JPEG."""
    async def do(name: str, args: dict) -> tuple[str, list[bytes]]:
        got = (await server.call_tool(name, args)).content
        return " ".join(b.text for b in got if b.type == "text"), [base64.b64decode(b.data) for b in got if b.type == "image"]
    return do
