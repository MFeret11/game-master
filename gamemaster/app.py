"""The web server, put together: the pages here, each game's own routes, the WebSocket."""

from __future__ import annotations

import io
import re
from pathlib import Path

import segno
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import live, night
from .night.routes import routes as night_routes
from .paths import STATIC
from .peril.routes import routes as peril_routes
from .roulette.routes import routes as roulette_routes
from .server import Server, error
from .survey.routes import routes as survey_routes


def static_version() -> str:
    """Changes whenever any file in static/ changes (an update to the app)."""
    newest = max(f.stat().st_mtime_ns for f in STATIC.rglob("*") if f.is_file())
    return format(newest, "x")


def html_page(name: str, version: str) -> HTMLResponse:
    """A page, with ?v=version on its stylesheet and script, so a phone that kept
    last version's copies has to fetch the new ones (a normal reload doesn't
    re-check them)."""
    html = (STATIC / name).read_text(encoding="utf-8")
    html = re.sub(r'((?:href|src)="/static/[^"?]+\.(?:css|js))"', rf'\1?v={version}"', html)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


# Everything that reads the database is `async def`, here and in every routes.py, so it runs on
# the event loop one at a time. A plain `def` would run on a worker thread, alongside an
# action using the same SQLite connection, and could read half a transaction.


def create_app(data_dir: str | Path | None = None, port: int | None = None) -> FastAPI:
    server = Server(data_dir, port)
    version = static_version()   # read once: an update means a restart
    app = FastAPI(title="Game Master", docs_url=None, redoc_url=None, lifespan=server.running)
    app.state.server = server    # for the tests
    for routes in (night_routes, peril_routes, survey_routes, roulette_routes):
        app.include_router(routes(server))

    def page(name: str) -> HTMLResponse:
        return html_page(name, version)

    # What the TV shows. Opening a game there also turns the judge's phone to it.

    @app.get("/tv", include_in_schema=False)
    async def tv_page():
        if not night.current(server.conn, server.party_id()):
            night.start_new(server.conn, server.party_id(), server.games())
        await server.put_on_tv("night")
        return page("night/tv.html")

    @app.get("/peril", include_in_schema=False)
    async def peril_page():
        await server.put_on_tv("peril")
        return page("peril/peril.html")

    @app.get("/survey", include_in_schema=False)
    async def survey_page():
        await server.put_on_tv("survey")
        return page("survey/survey.html")

    @app.get("/roulette", include_in_schema=False)
    async def roulette_page():
        await server.put_on_tv("roulette")
        return page("roulette/roulette.html")

    # What people hold in their hands.

    @app.get("/", include_in_schema=False)
    def remote_page():   # the tablet by the TV, and any phone
        return page("night/remote.html")

    @app.get("/judge", include_in_schema=False)
    def judge_page():
        return page("judge/judge.html")

    @app.get("/card", include_in_schema=False)
    def old_judge_page():   # the judge's address before both games shared one page
        return RedirectResponse("/judge")

    @app.get("/buzz", include_in_schema=False)
    def buzz_page():
        return page("buzz/buzz.html")

    # Addresses to scan, and quitting.

    @app.get("/qr.svg", include_in_schema=False)
    async def qr_code(to: str = "join"):
        # Made locally, no web service.
        base = server.base_url()
        url = {"buzz": f"{base}/buzz", "survey-buzz": f"{base}/buzz?game=survey", "judge": f"{base}/judge"}.get(to) or f"{base}/"
        buf = io.BytesIO()
        segno.make(url, error="m").save(buf, kind="svg", scale=10, border=2, dark="#000", light="#fff")
        return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    @app.get("/api/info")
    async def info(request: Request):
        base = server.base_url()
        return {"join_url": f"{base}/", "buzz_url": f"{base}/buzz", "judge_url": f"{base}/judge",
                "survey_buzz_url": f"{base}/buzz?game=survey", "can_quit": server.can_quit(request)}

    @app.post("/api/quit")
    def quit_app(request: Request):
        if not server.can_quit(request):
            return error("no_quit", "Quit only works on the TV.", 403)
        Path(server.quit_file).touch()
        return {"ok": True}

    @app.websocket("/ws")
    async def websocket(ws: WebSocket):
        await live.serve(ws, server)

    # Phones keep old copies of the scripts and styles unless told to check: after
    # an update, a page would load the new HTML with last version's styles. With
    # no-cache the browser asks every time; an unchanged file is a quick "304".
    @app.middleware("http")
    async def check_for_updates(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
