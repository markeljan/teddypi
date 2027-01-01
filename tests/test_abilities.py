"""What he teaches himself: a file in the folder is something he can do the moment it is saved."""

import io
import json
import subprocess
import sys
import textwrap
import threading
import time
import wave

import av
import httpx2
import numpy as np
import pytest

from teddypi import abilities
from teddypi.abilities.__main__ import Host
from teddypi.core import bus
from teddypi.voice.client import VoiceClient
from teddypi.voice.talk import HAS_ENDED
from teddypi.workshop import parts


@pytest.fixture
def his(tmp_path, monkeypatch):
    """A folder of abilities, a process for them, and `write(name, code)`."""
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    package = f"taught_{time.monotonic_ns()}"
    folder = tmp_path / package
    folder.mkdir()
    (folder / "__init__.py").touch()
    monkeypatch.syspath_prepend(str(tmp_path))
    host = Host(folder, package)
    host.write = lambda name, code: (folder / f"{name}.py").write_text(
        "from teddypi.abilities import *\nfrom teddypi.abilities import ability, every, on, stopped, AbilityError\n" + textwrap.dedent(code))
    threading.Thread(target=host.serve, daemon=True).start()
    end = time.monotonic() + 5
    while not (tmp_path / "run/abilities.sock").exists() and time.monotonic() < end:
        time.sleep(0.01)
    yield host
    for name in list(host.runs):
        host._forget(name)
    host.end()


COUNT = '''
    @ability
    def count(to: int, aloud: bool = False) -> str:
        """Count to a number. to: how far."""
        return " ".join(map(str, range(1, to + 1)))
'''


def test_a_saved_file_is_something_he_can_do(his):
    assert abilities.known() == []
    his.write("counting", COUNT)
    [it] = abilities.known()
    assert (it["name"], it["about"]) == ("count", "counting") and it["says"].startswith("Count to a number.")
    assert it["takes"]["required"] == ["to"] and it["takes"]["properties"]["to"]["type"] == "integer"
    assert abilities.do("count", to=3) == {"ok": True, "says": "1 2 3"}
    assert abilities.do("count", {"to": "4"})["says"] == "1 2 3 4"  # a model often writes numbers as words
    assert abilities.do("count", "2")["says"] == "1 2" == abilities.do("count", '{"to": 2}')["says"]
    his.write("counting", COUNT.replace("range(1, to + 1)", "range(to, 0, -1)"))
    assert abilities.do("count", to=3)["says"] == "3 2 1"  # at once, nothing starts anew
    (his.folder / "counting.py").unlink()
    assert not abilities.known() and "have not taught myself count" in abilities.do("count", to=3)["why"]


def test_what_goes_wrong_is_told_and_harms_nothing_else(his):
    his.write("counting", COUNT)
    his.write("bad", "import nothing_of_that_name\n")
    assert abilities.do("count", to=1)["ok"] and "nothing_of_that_name" in abilities.ask("list")["wrong"]["bad"]
    his.write("bad", '''
        @ability
        def fall_over():
            """Break."""
            return 1 / 0

        @ability
        def give_up():
            """Say why not."""
            raise AbilityError("I see nobody")
    ''')
    broke = {"ok": False, "why": "ZeroDivisionError: division by zero (bad.py, line 7)"}
    assert abilities.do("fall_over") == broke
    for at_it in (False, True):  # his workshop puts it right, if it can, and each version of it once
        told = []
        his.mended.clear()
        his.mend, his.mends = lambda *it, told=told: told.append(it), lambda name, at_it=at_it: name == "bad" and at_it
        assert [abilities.do("fall_over") for _ in range(2)] == [broke | ({"being_put_right": True} if at_it else {})] * 2
        assert [name for name, why in told if "by zero" in why] == ["bad"]
    assert abilities.do("give_up")["why"] == "I see nobody"
    assert "to: " in abilities.do("count")["why"] and "to: " in abilities.do("count", to="many")["why"]
    his.write("counting", COUNT + "\n    oh no\n")
    assert abilities.do("count", to=2)["says"] == "1 2"  # the last version that worked goes on
    assert "SyntaxError" in abilities.ask("reload")["wrong"]["counting"]
    his.write("second", COUNT)
    assert "has an ability called count already" in abilities.ask("reload")["wrong"]["second"]


def test_something_long_goes_on_until_it_is_done_or_somebody_says_stop(his):
    his.write("waiting", '''
        @ability
        def wait_for(seconds: float) -> str:
            """Wait."""
            return "done" if wait(seconds) and not stopped() else "stopped"
    ''')
    with bus.subscribe("did") as told:
        assert abilities.do("wait_for", seconds=0.3, wait_s=0.05)["still"]
        ev = told.get(3)
        assert ev.data["ability"] == "wait_for" and ev.data["says"] == "done" and ev.data["s"] >= 0.3
        assert abilities.do("wait_for", seconds=30, wait_s=0.05)["still"]
        assert parts.busy(waiting := ["abilities/waiting"], quiet=True) == waiting  # a new version that nobody waits for comes later
        bus.publish("stopped", {})
        assert told.get(3).data["says"] == "stopped" and not parts.busy(waiting, quiet=True)
        for _ in range(2):  # "that's enough" ends this one alone, however often he has begun it
            assert abilities.do("wait_for", seconds=30, wait_s=0.05)["still"]
        assert abilities.end("wait_for") and [told.get(3).data["says"] for _ in range(2)] == ["stopped"] * 2
        assert not abilities.end("wait_for")


def test_he_watches_for_something_or_does_it_again_and_again(his, tmp_path):
    his.write("watching", f'''
        seen = open({str(tmp_path / "seen")!r}, "a", buffering=1)

        @on("felt")
        def note(event):
            if event.data.get("what") == "bang":
                raise ValueError("too loud")
            seen.write(event.topic + "\\n")

        @every(0.02)
        def tick():
            seen.write("tick\\n")
    ''')
    his.load()
    with bus.subscribe("broke") as broke:
        bus.publish("felt.lifted", {})
        bus.publish("felt", {"what": "bang"})
        assert broke.get(3).data == {"ability": "watching", "why": "ValueError: too loud"}
    time.sleep(0.1)
    lines = (tmp_path / "seen").read_text().split()
    assert lines.count("felt.lifted") == 1 and lines.count("tick") >= 3
    his.write("watching", "")
    his.load()
    time.sleep(0.05)
    before = (tmp_path / "seen").read_text()
    bus.publish("felt.lifted", {})
    time.sleep(0.1)
    assert (tmp_path / "seen").read_text() == before


def soon(what):
    end = time.monotonic() + 3
    while not what():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.01)


def test_a_stop_ends_what_he_does_by_himself_too(his, tmp_path):
    his.write("raining", f'''
        seen = open({str(tmp_path / "seen")!r}, "a", buffering=1)

        @on("felt")
        def rain(event):
            seen.write("rain\\n")
            seen.write("to the end\\n" if wait(30) else "stopped\\n")

        @on("stopped")
        def sorry(event):  # what a stop has begun does not end with it
            seen.write("sorry\\n" if wait(0.05) else "no\\n")
    ''')
    his.load()
    bus.publish("felt", {})
    soon((tmp_path / "seen").read_text)
    bus.publish("stopped", {})
    soon(lambda: sorted((tmp_path / "seen").read_text().split()) == ["rain", "sorry", "stopped"])


def test_a_sound_says_whose_it_is_and_ends_with_what_has_made_it(his, tmp_path, monkeypatch):
    played = []

    def call(self, op, timeout=None, **given):
        with wave.open(given["wav"]) as w:
            played.append((op, given["by"], w.getnframes() / w.getframerate()))
        return {"seconds": played[-1][2]}
    monkeypatch.setattr(VoiceClient, "call", call)
    his.write("raining", '''
        @ability
        def rain() -> str:
            """Let it rain."""
            while wait(play([0.1] * 24000 * 5)):
                pass
            return "the sun is out"

        @ability
        def bell() -> str:
            """Ring."""
            play([0.1] * 2400, over=True)
            return "ding"

        @ability
        def sea() -> str:
            """Waves."""
            play([0.1] * 24000)
            return "calm"
    ''')
    with bus.subscribe("did") as told:
        assert abilities.do("rain", wait_s=0.5)["still"] and played == [("play", "rain", 5.0)]
        assert not [*(tmp_path / "run").glob("sound-*")]  # ten minutes of it are 29 MB
        assert abilities.do("bell")["says"] == "ding" and not told.get(0.3)  # the rain goes on behind it
        assert abilities.do("sea")["says"] == "calm" and told.get(3).data["says"] == "the sun is out"  # and now it does not
        assert his.at_work() == ["raining"]  # it is still to be heard
        assert abilities.do("rain", wait_s=0.5)["still"]
        (his.folder / "raining.py").unlink()  # "take that back"
        his.load()
        assert told.get(3).data["says"] == "the sun is out"
    soon(lambda: played[4:] == [("play", "", 0.01)])


def in_stereo(x: np.ndarray, rate: int) -> bytes:
    """As an MP3."""
    with av.open(mp3 := io.BytesIO(), "w", format="mp3") as f:
        to = f.add_stream("mp3", rate=rate, layout="stereo")
        for i in range(0, len(x), to.codec_context.frame_size or 1152):
            piece = av.AudioFrame.from_ndarray(np.stack([x[i:i + 1152]] * 2).astype(np.float32), "fltp", "stereo")
            piece.sample_rate = rate
            f.mux(to.encode(piece))
        f.mux(to.encode(None))
    return mp3.getvalue()


def test_any_sound_there_is_made_once_and_as_long_as_they_want(tmp_path, monkeypatch):
    from teddypi.abilities import sounds

    asked, played, status, rate = [], [], 200, 44100
    hiss = np.random.default_rng(1).normal(0, 0.1, rate * 22).clip(-0.3, 0.3)

    def post(url, json, params, **how):
        asked.append(json)
        x = hiss[:round(rate * (json["duration_seconds"] or 2))].copy()
        if "mouse" in json["text"]:
            x[:rate // 4] = x[-rate * 3 // 4:] = 0
        return httpx2.Response(status, content=in_stereo(x, rate) if params["output_format"] == "mp3_44100_128" else b"")

    def loud(x):
        return np.sqrt((x[:len(x) // 6000 * 6000].reshape(-1, 6000) ** 2).mean(1))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path))
    monkeypatch.setattr(sounds.httpx2, "post", post)
    monkeypatch.setattr(sounds, "play", lambda x, rate, over: played.append(x) or len(x) / rate)
    monkeypatch.setattr(sounds, "wait", lambda s: True)
    assert sounds.sound("a lion  roaring") == "That was the sound: a lion roaring."
    assert asked[0]["text"] == "a lion roaring" and asked[0]["duration_seconds"] is None
    assert len(played[0]) == pytest.approx(48000, abs=1200)  # half as quick, and an octave lower, a rooster is a cow
    assert loud(played[0]).max() == pytest.approx(sounds.LOUD, 0.05)
    sounds.sound("A lion roaring")
    assert len(asked) == 1 and len(played) == 2  # he has that one now

    sounds.sound("steady rain", 600)
    assert asked[1]["duration_seconds"] == sounds.PIECE_S and len(played[2]) == 600 * 24000
    assert loud(played[2])[8:-8].min() > 0.7 * sounds.LOUD  # there is no gap between the pieces
    sounds.sound("a mouse")
    assert len(played[3]) == pytest.approx(24000, abs=7000)  # nobody has to wait for the silence before and after it

    monkeypatch.setattr(sounds, "KEPT", 1)
    monkeypatch.setattr(sounds, "wait", lambda s: False)
    assert sounds.sound("a door bell") == f"{HAS_ENDED}: a door bell."
    assert [f.name for f in tmp_path.glob("abilities/sounds/*")] == ["a-door-bell-0.mp3"]
    status = 401
    with pytest.raises(abilities.AbilityError, match="permission"):
        sounds.sound("thunder")
    with pytest.raises(abilities.AbilityError, match="which sound"):
        sounds.sound(" ")


def test_he_needs_to_say_what_it_is_for():
    with pytest.raises(TypeError, match="docstring"):
        abilities.ability(lambda: None)


def test_from_a_shell_and_over_mcp(his, capsys):
    from mcp.server.mcpserver.exceptions import ToolError

    from teddypi.brain import cli
    from teddypi.workshop.tools import ability

    his.write("counting", COUNT)
    for typed, answer in (([], "count(to, aloud): Count to a number. to: how far."), (["count", "3"], "1 2 3"), (["count", "to=2"], "1 2")):
        assert cli.main(["do", *typed]) == 0 and capsys.readouterr().out.strip() == answer
    assert cli.main(["do", "purr"]) == 1 and "I have not taught myself purr. I can count" in capsys.readouterr().out
    assert [a["name"] for a in ability()["abilities"]] == ["count"] and ability("count", {"to": 3})["says"] == "1 2 3"
    his.end()
    with pytest.raises(ToolError, match="what I have taught myself"):
        ability()


def test_nobody_there(tmp_path, monkeypatch):
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path))
    assert abilities.known() == []
    with pytest.raises(abilities.AbilityError, match="does not answer"):
        abilities.do("count", to=3)


def test_the_abilities_in_the_repository_can_all_be_used(tmp_path):
    code = ("import json; from teddypi.abilities.__main__ import Host; h = Host(); print(json.dumps([h.load(), "
            "[a for a, x in h.can.items() if not x['says']]]))")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                       env={"TEDDYPI_RUN_DIR": str(tmp_path), "TEDDYPI_USER_DIR": str(tmp_path), "PATH": "/usr/bin:/bin",
                            "PYTHONPATH": f"{abilities.__path__[0]}/../.."})  # this copy of his code, not the one that is installed
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == [{}, []]
