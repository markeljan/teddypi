"""How a brain gets at himself: his settings, for any of them that speaks MCP."""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import StrictBool

from tonypi.core import settings as his


def settings(about: str = "", to: str = "", undo: StrictBool = False, why: str = "") -> dict:
    """Everything about yourself that can be set: limits, safeties, habits, every constant in your code. Your human may see
    and change all of it, safeties too. about: what it is about in a few words ("neck limit", "heat", "how long you listen"),
    or a setting's exact name; alone it shows what fits, with the value of now. Empty: what was changed. to: the new value of
    the setting with that name: "35", "off", "no limit", "default". Every program of yours has it at once, and an update
    keeps it. undo: true takes the last change back, or the last one of `about`.
    {"ask": ...}: nothing has changed yet. Put that question to your human; when they have said yes, call this again.
    `show` is a move or look that shows the difference: do it. `after`: these programs have it only after a new start."""
    try:
        if undo:
            return his.undo(about)
        if to:
            return his.change(about, to, why=why)
        return {"settings": his.find(about, 8)}
    except (ValueError, OSError) as e:
        raise ToolError(str(e)) from e


TOOLS = (settings,)


def register(mcp) -> list[str]:
    for tool in TOOLS:
        mcp.tool()(tool)
    return [tool.__name__ for tool in TOOLS]
