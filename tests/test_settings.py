"""His settings: found by the words people use, changed while he runs, asked about once where they keep him safe."""

import json
import os
import subprocess
import sys
import time
import types

import pytest

from teddypi.core import bus, overlay, settings


@pytest.fixture(autouse=True)
def his_own(tmp_path, monkeypatch):
    monkeypatch.setenv("TEDDYPI_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("TEDDYPI_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(overlay, "_own", {})
    monkeypatch.setattr(overlay, "_hooks", {at: [*hooks] for at, hooks in overlay._hooks.items()})  # a module hooks in once


def a_yes(name):
    """His human answers the question he has asked."""
    asked = json.loads(settings._asked().read_text())
    asked[name]["t"] -= 1
    settings._asked().write_text(json.dumps(asked))
    bus.publish("heard", {"text": "yes, do that", "to_me": True})


LISTED = settings._read_list(settings.LIST, 0)


@pytest.mark.parametrize("s", LISTED, ids=lambda s: s.name)
def test_every_setting_is_there_and_can_be_told(s):
    value, default = settings._values([s])[s.name]
    assert value == default and len(s.says) <= settings.SAYS_MAX and s.says.endswith(".")
    assert s.off(default, default) == 0
    if isinstance(s.usual, list):
        assert s.usual[0] <= default <= s.usual[1] and (not s.most or s.most[0] <= s.usual[0] and s.usual[1] <= s.most[1] or s.name in ())
    if s.risk:
        assert s.usual is not None and s.risk.endswith(".")
    if s.none is not None and s.most:
        assert s.none in s.most


@pytest.mark.parametrize("words, name", [
    ("neck limit", "neck sideways"), ("how hot may your servos get", "heat limit"), ("cable", "cable"), ("volume", "volume"),
    ("how long until your motors go off", "motors off"), ("how loud are you", "volume"), ("tether", "cable"),
    ("IDLE_RELAX_S", "motors off"), ("low battery", "battery limit"), ("get up by yourself after a fall", "getting up"),
    ("heat protection", "heat limit"), ("how far can you walk from your cable", "cable steps"),
    ("how close do you come to me", "distance to people"), ("safety limits", "heat limit"),
    ("default stand", "own stand"), ("how you stand when idle", "own stand"), ("your custom stance", "own stand")])
def test_he_finds_what_people_mean(words, name):
    assert name in [r["name"] for r in settings.find(words)][:3]


def test_a_constant_without_a_name_of_its_own_is_found_too():
    rows = settings.find("sleep at night")
    assert "SLEEP_AFTER_S" in [r["name"] for r in rows]
    assert settings.find("SLEEP_AFTER_S")[0]["at"] == "mind.loop:SLEEP_AFTER_S"


def test_how_he_stands_around(monkeypatch):
    """His body keeps that. In the evening of December 28, 2026 somebody wanted the pose gone that he had been shown."""
    from teddypi.core.client import BodyClient, BodyError
    from teddypi.core.paths import user_dir
    from teddypi.teddyd.stance import Pose, Stance

    stance = Stance(user_dir() / "stance.json")
    stance.take(Pose({i: 500 for i in range(1, 17)}, 2.0, time.time()))

    def own_stance(self, on):
        if on:
            raise BodyError("nobody has shown me yet how I should stand")
        stance.drop("not wanted any more")

    monkeypatch.setattr(BodyClient, "own_stance", own_stance, raising=False)
    assert settings.find("own stand")[0]["value"] is True
    assert settings.change("own stand", "off") == {"ok": True, "name": "own stand", "was": True, "is": False, "show": "stand"}
    with pytest.raises(ValueError, match="nobody has shown me"):
        settings.change("own stand", "on")
    assert settings.find("own stand")[0]["value"] is False and settings.lately()[0]["is"] is False


def test_changed_and_back():
    from teddypi.motion import neck

    n = neck.Neck(lambda ms, pulses: None, lambda: None)
    overlay.follow("body")
    got = settings.change("neck sideways", "35 degrees", why="somebody wants to see more")
    assert got == {"ok": True, "name": "neck sideways", "was": 20, "is": 35, "unit": "degrees", "show": "look_left"}
    assert neck.RANGE["pan"] == (-35, 35) == n.range["pan"] and neck.RANGE["tilt"] == (-40, 25)
    assert settings.find("neck limit")[0] | {"default": 20, "value": 35} == settings.find("neck limit")[0]
    assert [r["name"] for r in settings.find()] == ["neck sideways"]
    assert settings.lately()[0]["why"] == "somebody wants to see more"
    assert settings.undo()["is"] == 20 and n.range["pan"] == (-20, 20) and not settings.find()
    with pytest.raises(ValueError, match="nothing to take back"):
        settings.undo()


def test_what_can_hurt_him_he_asks_about_once():
    ask = settings.change("neck sideways", "no limit")
    assert not ask["ok"] and "90 degrees" in ask["ask"]
    assert not settings.change("neck sideways", "no limit")["ok"], "nobody has said a word since"
    a_yes("neck sideways")
    assert settings.change("neck sideways", "no limit")["is"] == 90
    assert settings.change("neck sideways", 60)["ok"], "less than he may do already"
    assert settings.change("neck sideways", "default")["is"] == 20


def test_a_yes_to_one_thing_is_no_yes_to_another():
    settings.change("heat limit", 80)
    a_yes("heat limit")
    assert not settings.change("neck sideways", 80)["ok"]
    assert not settings.change("heat limit", 84)["ok"], "asked about 80, and not about more than that"
    a_yes("heat limit")
    assert settings.change("heat limit", 84)["ok"]


def test_what_was_not_meant_for_him_is_no_yes():
    settings.change("heat limit", 80)
    asked = json.loads(settings._asked().read_text())
    asked["heat limit"]["t"] -= 1
    settings._asked().write_text(json.dumps(asked))
    bus.publish("heard", {"text": "yes, I will be there", "to_me": False})
    assert not settings.change("heat limit", 80)["ok"]


@pytest.mark.parametrize("name, value, says", [
    ("neck sideways", 120, "goes from 0 to 90 degrees"), ("neck sideways", "a bit", "is a number"),
    ("getting up", "perhaps", "on or off"), ("nek sidewais", 3, "no setting called"), ("talking hands", None, "needs a value")])
def test_what_makes_no_sense_he_says_so(name, value, says):
    with pytest.raises(ValueError, match=says):
        settings.change(name, value)


@pytest.mark.parametrize("name, value, code, now", [
    ("battery limit", 11.1, "teddyd.body:EVERYDAY_MV", 11100), ("battery limit", "11.1 volts", "teddyd.body:EVERYDAY_MV", 11100),
    ("distance to people", 60, "motion.going:NEAR_M", 0.6), ("getting up", "off", "teddyd.server:SELF_RIGHT", False),
    ("neck down", 45, "motion.neck:RANGE.tilt.0", -45), ("own moves hold up", 80, "lab.service:HOLDS_UP", 0.8)])
def test_the_code_has_it_in_its_own_units(name, value, code, now):
    assert settings.change(name, value)["ok"]
    assert overlay.now([code])[code][0] == now


PROGRAM = """
import sys, time
from teddypi.core import overlay
from teddypi.motion import neck
overlay.follow(sys.argv[1])
print("ready", flush=True)
for line in sys.stdin:
    print(neck.RANGE["pan"], neck.MS_PER_DEG, flush=True)
"""


def test_every_program_has_it_at_once_and_after_a_new_start(tmp_path):
    def start(name):
        p = subprocess.Popen([sys.executable, "-c", PROGRAM, name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                             env=os.environ | {"PYTHONPATH": str(overlay.SRC.parent)})
        assert p.stdout.readline() == "ready\n"
        return p

    def sees(p):
        p.stdin.write("\n")
        p.stdin.flush()
        return p.stdout.readline().strip()

    first = start("voice")
    try:
        assert sees(first) == "(-20.0, 20.0) 15"
        settings.change("neck sideways", 30)
        settings.change("neck speed", 30)
        assert sees(first) == "(-30.0, 30.0) 30"
        second = start("mcp")
        try:
            assert sees(second) == "(-30.0, 30.0) 30"
            settings.undo("neck sideways")
            assert sees(first) == sees(second) == "(-20.0, 20.0) 30"
        finally:
            second.kill()
    finally:
        first.kill()


def a_module(monkeypatch, name, text, tmp_path):
    path = tmp_path / f"{name}.py"
    path.write_text(text)
    module = types.ModuleType(f"teddypi.{name}")
    module.__file__, module.__package__ = str(path), "teddypi"
    exec(compile(text, str(path), "exec"), module.__dict__)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return module


def test_who_took_it_over_has_it_and_who_made_something_of_it_says_so(tmp_path, monkeypatch):
    one = a_module(monkeypatch, "one", "FAR = 3\nTWICE = 2\n\ndef far():\n    return FAR\n", tmp_path)
    two = a_module(monkeypatch, "two", "from teddypi.one import FAR as F, TWICE\n\ndef f(x=TWICE):\n    return x * F\n", tmp_path)
    monkeypatch.setattr(overlay, "saved", lambda: {"now": {"one:FAR": 5, "one:TWICE": 7}})
    monkeypatch.setattr(overlay, "path_of", lambda module: tmp_path / f"{module.rpartition('.')[2]}.py")
    told = lambda name: overlay.late([overlay._answer({"changed": [f"one:{name}"]}, "voice")])  # noqa: E731
    assert not told("FAR") and one.far() == 5 and two.F == 5
    assert told("TWICE") == ["voice"], "a default is made when the module is read"


def test_what_changes_while_a_program_starts_reaches_it_too(tmp_path, monkeypatch):
    """It has read that module already, and nobody can tell it anything yet."""
    one = a_module(monkeypatch, "one", "FAR = 3\n\ndef far():\n    return FAR\n", tmp_path)
    two = a_module(monkeypatch, "two", "from teddypi.one import FAR as F\n", tmp_path)
    monkeypatch.setattr(overlay, "path_of", lambda module: tmp_path / f"{module.rpartition('.')[2]}.py")
    with overlay.editing() as data:
        data["now"]["one:FAR"] = 5
    overlay.follow("voice")
    assert one.far() == two.F == 5 and overlay.tell(values=["one:FAR"])[0]["values"] == {"one:FAR": [5, 3]}


def test_a_value_he_cannot_start_with_goes_again(monkeypatch):
    warned = bus.subscribe("warn")
    settings.change("neck speed", 30)
    monkeypatch.setattr(overlay, "_unit", lambda: "teddypi-teddyd")
    for _ in range(overlay.TRIES):
        overlay._give_up("teddypi.motion.neck")
        assert settings.find()[0]["value"] == 30
    overlay._give_up("teddypi.motion.neck")
    assert not settings.find() and "neck speed" in warned.get(1).data["text"]
    warned.close()


def test_with_a_value_that_holds_he_may_start_as_often_as_he_likes(monkeypatch):
    settings.change("neck speed", 30)
    monkeypatch.setattr(overlay, "_unit", lambda: "teddypi-teddyd")
    from teddypi.motion import neck  # noqa: F401 - this program has it

    overlay._lasts()
    for _ in range(5):
        overlay._give_up("teddypi.motion.neck")
    assert settings.find()[0]["value"] == 30


def test_none_of_the_named_ones_needs_a_new_start():
    """What people ask him about he can show at once."""
    import teddypi.companion.engine
    import teddypi.lab.gate
    import teddypi.lab.practice
    import teddypi.lab.service
    import teddypi.teddyd.server
    import teddypi.voice.service  # noqa: F401
    from teddypi.companion import CompanionEngine
    from teddypi.teddyd.head import Head

    alive = Head(None), CompanionEngine(None)  # noqa: F841 - whoever has made something of them
    late = [path for s in LISTED for path in s.at if overlay.late([overlay._answer({"changed": [path.lstrip("-")]}, "all")])]
    assert not late


def test_he_answers_quickly():
    settings.find("neck limit")
    t = time.perf_counter()
    for _ in range(5):
        settings.find("neck limit")
    assert (time.perf_counter() - t) / 5 < 0.1


def test_from_a_shell_and_over_mcp(capsys):
    from mcp.server.mcpserver.exceptions import ToolError

    from teddypi.brain import cli
    from teddypi.workshop import tools

    def types(*words):
        cli.main([*words])
        return capsys.readouterr().out.strip()

    now = tools.settings("neck sideways")["settings"][0]["value"]
    assert types("settings", "neck", "sideways").startswith(f"neck sideways: {now} degrees. How far the head may turn")
    assert types("set", "neck sideways", str(now + 5)) == f"neck sideways: {now + 5} degrees, before it was {now}"
    assert types("settings").startswith(f"neck sideways: {now + 5} degrees (made as {now}).")
    assert types("set", "neck sideways", "no limit").endswith("Do you really want neck sideways to be 90 degrees?")  # nobody has said yes
    assert tools.settings("neck sideways", to="80")["ask"] and tools.settings("neck sideways")["settings"][0]["value"] == now + 5
    assert types("unset") == f"neck sideways: {now} degrees, before it was {now + 5}" and types("settings") == "nothing was changed"
    assert tools.settings("neck sideways", to=str(now + 1))["is"] == now + 1 and tools.settings(undo=True)["is"] == now
    with pytest.raises(ToolError):
        tools.settings("neck sideways", to="quite far")
