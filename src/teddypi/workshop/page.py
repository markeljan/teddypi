"""What he has made of himself, as one page for a phone: what he is building, what he has built with the way back for each,
what his abilities have to show, and everything that can be set about him. app() is a small web app that the lab's dashboard
mounts at /made, behind its key. It needs neither his voice nor a coding agent, so it is the way back too when a change has
broken those."""

from __future__ import annotations

from html import escape
from pathlib import Path
from urllib.parse import quote

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from teddypi import abilities
from teddypi.core import settings as his
from teddypi.core.paths import user_dir
from teddypi.workshop import shop

PAGE = Path(__file__).with_name("page.html")
MOST = 20  # builds on the page
LIVE = {"Cache-Control": "no-cache"}  # a map changes while somebody looks at it
SEEN = {".jpg": "img", ".jpeg": "img", ".png": "img", ".gif": "img", ".svg": "img", ".webp": "img", ".mp4": "video", ".webm": "video",
        ".wav": "audio", ".mp3": "audio"}


def app() -> Starlette:
    async def page(request: Request) -> Response:
        return FileResponse(PAGE)

    async def now(request: Request) -> Response:
        return JSONResponse(await run_in_threadpool(_now))

    async def settings(request: Request) -> Response:
        return JSONResponse(await run_in_threadpool(_settings, request.query_params.get("about", "")))

    async def tell(request: Request) -> Response:
        """{"do", "name", "what"}: a wish, a further word, yes, take it out ... {"says"} is his answer."""
        return await _answer(_tell, await request.json())

    async def put(request: Request) -> Response:
        """{"name", "to", "sure"}: a setting. {"ask"}: he wants to know first whether they really mean it."""
        got = await request.json()
        return await _answer(his.change, got["name"], str(got["to"]), by="his page", sure=got.get("sure") is True)

    async def do(request: Request) -> Response:
        """What the page of an ability asks him to do: {"name", "given"}, as in `abilities.do`."""
        got = await request.json()
        return await _answer(abilities.do, str(got["name"]), got.get("given") or {})

    async def shown(request: Request) -> Response:
        root = _root(request.path_params["name"])
        path = (root / request.path_params["path"]).resolve()
        if not path.is_relative_to(root):
            return Response("not there", 404)
        if path.is_dir():
            if not (path / "index.html").is_file():
                return HTMLResponse(await run_in_threadpool(_gallery, path), headers=LIVE)
            path /= "index.html"
        return FileResponse(path, headers=LIVE) if path.is_file() else Response("not there", 404)

    return Starlette(routes=[
        Route("/", page), Route("/now", now), Route("/settings", settings), Route("/tell", tell, methods=["POST"]),
        Route("/set", put, methods=["POST"]), Route("/of/{name}/do", do, methods=["POST"]), Route("/of/{name}/{path:path}", shown)])


async def _answer(ask, *given, **more) -> Response:
    try:
        return JSONResponse(await run_in_threadpool(ask, *given, **more))
    except (KeyError, ValueError, OSError, RuntimeError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)


def _now() -> dict:
    made = []
    for b in shop.builds()[:MOST]:
        busy = b["state"] in shop.BUSY and shop.alive(b)
        can = (["stop"] if busy else {"asks": ["yes", "no"], "live": ["undo", "more"], "kept": ["undo", "more"]}.get(b["state"], ["more"]))
        if b["state"] == "undone" and b.get("taken"):
            can = ["redo", *can]
        if b.get("branch") or b.get("default"):
            can = [c for c in can if c != "more"] + ["keep"] * (b["state"] == "live" and b.get("branch", "main") != "main")
        made.append({"name": b["name"], "called": shop.sentence(shop.called(b)), "says": _says(b, busy), "t": shop.when(b), "can": can,
                     "busy": busy})
    pages = [p for p in (user_dir() / "abilities").glob("*/page") if any(p.iterdir())]
    return {"made": sorted(made, key=lambda b: (not b["busy"], -b["t"])), "changed": _settings(""),
            "shows": [{"name": p.parent.name, "called": _title(p.parent.name)} for p in sorted(pages, key=lambda p: -p.stat().st_mtime)]}


def _says(b: dict, busy: bool) -> str:
    """Under its name, so shorter than `shop.how_far`."""
    if b.get("lacks") and b["state"] not in shop.BUSY:
        return f"It has to wait. {shop.nobody() or 'I go on with it in a moment.'}"
    return {"waiting": "It is next.", "building": b.get("now") or "I am at work on it.", "testing": "It is written, and I am testing it.",
            "starting": f"It works, and waits for my {b['waits_for']} to be free." if b.get("waits_for") else "It works. I am just putting it into me.",
            "asks": b.get("ask", ""), "live": b.get("says") or "It works.", "kept": b.get("says") or "It works.",
            "failed": b.get("why") or "It did not work out.", "undone": "I have taken it back."}.get(
                b["state"] if busy or b["state"] not in shop.BUSY else "", "I have stopped work on it.")


def _settings(about: str) -> list[dict]:
    return [{"name": r["name"], "says": r["says"], "is": his.spoken(r["value"], r.get("unit", "")), "value": r["value"],
             "made": his.spoken(r["default"], r.get("unit", "")) if "default" in r else None,
             "options": r.get("options") or (["on", "off"] if isinstance(r["value"], bool) else None)}
            for r in his.find(about, 8 if about else 50)]


def _tell(got: dict) -> dict:
    name, what = str(got.get("name") or ""), str(got.get("what") or "")
    match got["do"]:
        case "start":
            return shop.start(what)
        case "more":
            return {"says": shop.more(what, name)}
        case "yes" | "keep":
            return {"says": shop.keep(name, sure=True)}
        case "no" | "stop" | "undo":
            return {"says": shop.undo(name)}
        case "redo":
            return {"says": shop.redo(name)}
    raise ValueError(f"{got['do']}?")


def _root(name: str) -> Path:
    return (user_dir() / "abilities" / Path(name).name / "page").resolve()


def _title(name: str) -> str:
    return shop.sentence(name.replace("_", " ").replace("-", " "))


def _gallery(folder: Path) -> str:
    """An ability that only puts pictures there has a page all the same: all of them, the newest first."""
    out = []
    for f in sorted((f for f in folder.iterdir() if f.is_file()), key=lambda f: -f.stat().st_mtime):
        name, at = escape(_title(f.stem)), f"{quote(f.name)}?{f.stat().st_mtime_ns}"
        kind = SEEN.get(f.suffix.lower())
        what = f'<img src="{at}" alt="{name}">' if kind == "img" else f'<{kind} src="{at}" controls playsinline></{kind}>' if kind else ""
        out.append(f'<figure>{what}<figcaption><a href="{at}">{name}</a></figcaption></figure>')
    title = escape(_title(folder.parent.name))
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>:root {{ color-scheme:light dark }} body {{ margin:0 auto; padding:28px 16px; max-width:60rem;
font:16px/1.45 ui-rounded, "SF Pro Rounded", "Nunito", system-ui, sans-serif; background:light-dark(#e8ecea, #161c1f); color:light-dark(#1c2629, #e6ecea) }}
h1 {{ font-size:26px; margin:0 0 20px }} figure {{ margin:0 0 24px }} img, video {{ max-width:100%; border-radius:18px; display:block }}
figcaption {{ margin-top:6px }} a {{ color:inherit; text-underline-offset:3px }}</style>
<h1>{title}</h1>{"".join(out) or "<p>Nothing here yet.</p>"}<p><a href="/made/">Back</a></p></html>"""
