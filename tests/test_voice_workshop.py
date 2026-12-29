"""His voice and his workshop together: a pretend ElevenLabs on one end, a stand-in for the coding agent on the other, and all that
is between them as it is."""

import asyncio
import threading

from test_voice_talk import ask, house, soon  # noqa: F401
from test_workshop import SAYS, WHISTLE, World, connect

from teddypi.abilities.__main__ import Host


def test_from_a_wish_in_a_talk_to_something_he_can_do(house, monkeypatch, tmp_path):  # noqa: F811
    (tmp_path / "code").mkdir()
    code = World(tmp_path / "code")
    connect(code, monkeypatch)
    (tmp_path / "taught").symlink_to(code.his / "src/teddypi/abilities")
    monkeypatch.syspath_prepend(str(tmp_path))
    code.agent(({"src/teddypi/abilities/whistle.py": WHISTLE}, SAYS),
               ({"src/teddypi/teddyd/legs.py": "A = 1\n"}, SAYS | {"title": "my quicker way up", "says": "I get up quicker now.", "show": None}))

    async def run():
        async with house() as h:
            monkeypatch.setattr(h.teddy.d.touch, "feed", lambda *a: [])
            host = Host(tmp_path / "taught", "taught")
            threading.Thread(target=host.serve, daemon=True).start()

            def told(words):
                return [m for m in h.eleven.got if words in m.get("text", "")]

            def builds(says="All right.", **given):
                async def then(e):
                    got = await e.calls("build", **given)
                    await e.speaks(says, 0.3)
                    return got["result"]
                return then
            got = await ask(h, "Can you whistle?", builds("I am on it.", what="whistle when they ask for it"))
            assert got["ok"] and "They: Can you whistle?" in (await soon(lambda: code.told, 10))[0][0]
            news = (await soon(lambda: told("I can whistle now."), 20))[0]["text"]
            assert "You show it right after these words" in news and '`ability` with the name "whistle"' in news
            await h.eleven.speaks("I can whistle now. Listen.", 0.5)
            await soon(lambda: told("this has come of it: a happy one"), 5)

            assert (await ask(h, "Take that back.", builds(about_it="undo")))["says"] == "I take it back."
            await soon(lambda: told("I have taken my whistle back."), 10)
            assert not code.has("src/teddypi/abilities/whistle.py") and "whistle" not in h.hub.live.talk.taught
            again = await ask(h, "Take that back.", builds(about_it="undo"))
            assert again["why"] == "my whistle is out already, and nothing else that I have built is in me"
            assert (await ask(h, "No, put it back in.", builds(about_it="redo")))["says"] == "I put it back in."
            await soon(lambda: told("My whistle is back in me."), 20)
            assert "whistle" in h.hub.live.talk.taught

            await ask(h, "Get up quicker from now on.", builds(what="get up quicker"))
            asks = (await soon(lambda: told("Shall I use it?"), 20))[0]["text"]
            assert "It changes the part of me that moves my joints" in asks and "Ask them just that." in asks
            early = await h.eleven.calls("build", about_it="keep")  # his model answers for them
            assert early["is_error"] and "nobody has answered yet" in early["result"]["why"]
            await h.eleven.speaks("It changes the part that moves my joints. Shall I use it?", 0.4)
            before = (code.his / "src/teddypi/teddyd/legs.py").read_text()
            assert (await ask(h, "Yes.", builds("Good.", about_it="keep")))["ok"] and before != "A = 1\n"
            await soon(lambda: told("I get up quicker now."), 20)
            assert (code.his / "src/teddypi/teddyd/legs.py").read_text() == "A = 1\n"
            host.end()
    asyncio.run(run())
