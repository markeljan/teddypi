"""What breaks only when he gets there, and no start shows: a name or an argument that is not there.

A coding agent leaves such a slip in what it changes after its last try. With the first map that looked up he turned all around and
had none at the end, because a name was set in an `except` alone. `find` sees that in the blink of an eye, by ty, a checker of types.
It is asked about nothing else: what it says of types is wrong here too often, and each false alarm costs whoever waits a round.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

from teddypi.workshop import parts

RULES = ("unresolved-reference", "missing-argument", "too-many-positional-arguments", "unknown-argument", "parameter-already-assigned",
         "positional-only-parameter-as-kwarg",  # as ty calls them. Of what it finds by the others only some counts: `_sure`
         "import-not-found", "missing-module-member", "possibly-unresolved-reference", "missing-attribute")
LINE = re.compile(r"^(src/\S+?):(\d+):\d+: error\[([\w-]+)\] (.*)$", re.M)


def find(tree: Path, files: list[str]) -> str:
    """Those in these files of his copy, each with its place. "": there is none."""
    files = [f for f in files if f.startswith("src/") and f.endswith(".py") and (tree / f).exists()]
    if not files or not (ty := Path(parts.python()).with_name("ty")).exists():
        return ""
    said = parts.run(str(ty), "check", "--ignore", "all", *(word for rule in RULES for word in ("--error", rule)), "--python",
                     parts.python(), "--output-format", "concise", "--no-progress", *files, cwd=tree, check=False)
    out = [f"{file}:{line}: {what}" for file, line, rule, text in LINE.findall(said)
           if (what := _sure(tree, file, int(line), rule, text))]
    return "This breaks as soon as he gets there:\n" + "\n".join(dict.fromkeys(out)) if out else ""


def _sure(tree: Path, file: str, line: int, rule: str, text: str) -> str:
    """What it is, when it is surely one."""
    source = ast.parse(written := (tree / file).read_text())
    if rule in ("import-not-found", "missing-module-member"):  # in a `try` he gets along without it
        return "" if any(isinstance(t, ast.Try) and t.lineno < line <= t.body[-1].end_lineno for t in ast.walk(source)) else text
    if rule == "possibly-unresolved-reference":
        return (f"`{name}` is set in an `except` alone, so it is not there when all goes well"
                if _only_when_it_fails(source, line, name := text.split("`")[1]) else "")
    if rule != "missing-attribute":
        return text
    if module := re.match(r"Module `(\w+)", text):  # what is not written in Python it does not know
        return text if module[1] == parts.overlay.PACKAGE or module[1] in sys.stdlib_module_names else ""
    if not (it := re.match(r"Object of type `(.*)` has no attribute `(\w+)`", text)) or f'"{it[2]}"' in written:  # `hasattr`
        return ""
    of = set(re.findall(r"\b[A-Z]\w*", it[1])) - {"None"}
    his = {name for f in (tree / "src").rglob("*.py") for name in re.findall(r"^\s*class (\w+)", f.read_text(), re.M)} if of else set()
    return text if of and of <= his | {"Self"} else ""


def _only_when_it_fails(source: ast.Module, line: int, name: str) -> bool:
    """What is set in an `if` may well be there whenever it is read, but not what is set in an `except` alone."""
    around = [f for f in ast.walk(source) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.lineno <= line <= f.end_lineno]
    inner = max(around, key=lambda f: f.lineno, default=source)
    failed = {id(n) for part in ast.walk(inner) if isinstance(part, ast.ExceptHandler) for n in ast.walk(part)}
    made = [id(n) in failed for n in ast.walk(inner) if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store)]
    return bool(made) and all(made)
