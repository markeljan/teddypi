"""How a brain gets at himself, for any of them that speaks MCP: how he works, his settings, what he has taught himself, his
workshop."""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import StrictBool

from teddypi import abilities, workshop
from teddypi.core import settings as his
from teddypi.mind import myself


def how_i_work(question: str, code: StrictBool = False) -> str:
    """How something of you works, from your own papers and with your settings of now: "How do you know that you are falling?",
    "what do you think with", "where does what you hear go". Look here before you explain yourself, and say it in your own
    words. code: true adds the places in your code."""
    return myself.how(question, 5 if code else 3, code) or "Your papers say nothing about that. Ask in other words."


def settings(about: str = "", to: str = "", undo: StrictBool = False, default: StrictBool = False, why: str = "") -> dict:
    """Everything about yourself that can be set: limits, safeties, habits, every constant in your code. Your human may see
    and change all of it, safeties too. about: what it is about in a few words ("neck limit", "heat", "how long you listen"),
    or a setting's exact name; alone it shows what fits, with the value of now. Empty: what was changed. to: the new value of
    the setting with that name: "35", "off", "no limit", "default". Every program of yours has it at once, and an update
    keeps it. undo: true takes the last change back, or the last one of `about`. default: true only when they say that it is to
    be your default, how you are made: then your code says so too. No agent has to build that (tool `build`), and it counts as quickly.
    {"ask": ...}: nothing has changed yet. Put that question to your human; when they have said yes, call this again.
    `show` is a move or look that shows the difference: do it. `after`: these programs have it only after a new start."""
    try:
        if undo:
            return his.undo(about)
        if to:
            return his.change(about, to, why=why, default=default)
        return {"settings": his.find(about, 8)}
    except (ValueError, OSError) as e:
        raise ToolError(str(e)) from e


def ability(name: str = "", given: dict | None = None) -> dict:
    """What you have taught yourself, beside your moves and tools. Without a name: all of it, each with what it does and the
    arguments it takes. With a name: do it. {"says"} is what came of it; "still": it goes on, and an event `did` tells the
    end. What is not there you can build (tool `build`)."""
    try:
        if not name:
            return abilities.ask("list")
        return abilities.do(name, given or {})
    except abilities.AbilityError as e:
        raise ToolError(str(e)) from e


def build(what: str = "", said: str = "", then: Literal["start", "more", "status", "keep", "undo", "redo", "show", "branch",
                                                        "branches"] = "start", name: str = "") -> dict:
    """Build something into yourself: a thing you can't do yet, or do in another way. A coding agent makes it on a branch of
    your code, tries it, puts it into you while you run and publishes it: nobody has to review it. It returns at once and takes
    some minutes; the event `built` says how it went, and your voice tells your human. For everything that they want and you
    lack: begin, do not ask whether you should.
    start: what = the wish, complete, with all they have said about it; said = the last lines of the talk. more: another word
    on it (what), also when it is done. status: how far it is. undo: stop it, or take it back. redo: in again what was taken
    back. keep: they want it to stay, or have said yes to your question about it. show: do what shows it. branch: run another
    version of all of you (what = its name on GitHub, "main" is the way back); keep after that takes it into main. branches: which
    ones there are. name: which one, when it is not the latest."""
    try:
        match then:
            case "start":
                return workshop.start(what, said)
            case "more":
                return {"says": workshop.more(what, name)}
            case "branch":
                return workshop.branch(what or "main")
            case "branches":
                return {"says": workshop.branches()}
            case "status" | "undo" | "redo" | "keep" | "show":
                return {"says": getattr(workshop, then)(name)}
    except (ValueError, OSError, RuntimeError) as e:
        raise ToolError(str(e)) from e


TOOLS = (how_i_work, settings, ability, build)


def register(mcp) -> list[str]:
    for tool in TOOLS:
        mcp.tool()(tool)
    return [tool.__name__ for tool in TOOLS]
