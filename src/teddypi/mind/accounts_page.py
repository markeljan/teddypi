"""His accounts as one page for a phone: what is left of each plan, and what his human has to do when he needs a sign-in.
app() is a small web app that the lab's dashboard mounts at /accounts, behind its token."""

from __future__ import annotations

from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from teddypi.mind import accounts, signin

PAGE = Path(__file__).with_name("accounts.html")
TOLD = ("state", "url", "code", "whose", "wants", "why")


def app() -> Starlette:
    def page(request: Request) -> Response:
        return FileResponse(PAGE)

    def now(request: Request) -> Response:
        """What he knows, or with ?look what the providers say this minute, which takes a second or two."""
        if "look" in request.query_params:
            accounts.look(old_s=60)
        return JSONResponse([row | {
            "windows": [{"name": name, "left": 1 - w["used"], "until": accounts.clock(w["until"])}
                        for name, w in accounts.windows(row["account"]).items()],
            "asks": {k: v for k, v in signin.state(row["account"]).items() if k in TOLD}
            if row["account"] in signin.FLOWS else None} for row in accounts.table()])

    async def sign_in(request: Request) -> Response:
        """{"account"} begins, {"account", "code"} hands on what the provider's page has shown."""
        got = await request.json()
        try:
            if code := str(got.get("code") or ""):
                await run_in_threadpool(signin.answer, got["account"], code)
            else:
                await run_in_threadpool(signin.start, got["account"], 0)
        except (KeyError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return JSONResponse({})

    return Starlette(routes=[Route("/", page), Route("/now", now), Route("/sign-in", sign_in, methods=["POST"])])
