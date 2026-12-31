"""The web server, put together: the pages here, each game's own routes, the WebSocket."""

from __future__ import annotations

import io
from pathlib import Path
from urllib.parse import urlencode

import segno
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import live, night, problems, shelf
from .night.routes import routes as night_routes
from .pages import html_page
from .paths import STATIC
from .peril.routes import routes as peril_routes
from .roulette.routes import routes as roulette_routes
from .server import Server, error
from .shelf.routes import routes as shelf_routes
from .survey.routes import routes as survey_routes
from .team_names import TEAM_COLORS


# Everything that reads the database is `async def`, here and in every routes.py, so it runs on
# the event loop one at a time. A plain `def` would run on a worker thread, alongside an
# action using the same SQLite connection, and could read half a transaction.


def create_app(data_dir: str | Path | None = None, port: int | None = None) -> FastAPI:
    server = Server(data_dir, port)
    app = FastAPI(title="Game Master", docs_url=None, redoc_url=None, lifespan=server.running)
    app.state.server = server    # for the tests
    for routes in (shelf_routes, night_routes, peril_routes, survey_routes, roulette_routes):
        app.include_router(routes(server))
    app.include_router(problems.routes(server.problems))

    def page(name: str) -> Response:
        return html_page(name, server.app_version)

    # What the TV shows. Opening a game there also turns the judge's phone to it.

    @app.get("/tv", include_in_schema=False)
    async def tv_page():
        if not night.current(server.conn, server.party_id()):
            night.start_new(server.conn, server.party_id(), server.games())
        await server.put_on_tv("night")
        return page("night/tv.html")

    @app.get("/shelf", include_in_schema=False)
    async def shelf_page():
        shelf.open_page(server.conn, server.party_id())
        await server.put_on_tv("shelf")
        return page("shelf/tv.html")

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
    def remote_page():   # the tablet by the TV, which runs the night
        return page("night/remote.html")

    @app.get("/host", include_in_schema=False)
    async def host_page():   # the tablet by the TV, for the shelf
        return page("shelf/host.html")

    @app.get("/me", include_in_schema=False)
    def my_page():   # a guest's own phone
        return page("night/me.html")

    @app.get("/judge", include_in_schema=False)
    def judge_page():
        return page("judge/judge.html")

    @app.get("/card", include_in_schema=False)
    def old_judge_page():   # the judge's address before both games shared one page
        return RedirectResponse("/judge")

    @app.get("/buzz", include_in_schema=False)
    async def buzz_page(request: Request):
        if server.on_tv == "survey" and "game" not in request.query_params:   # typed in: the buzzer of the game that's on
            return RedirectResponse(f"/buzz?{urlencode({**request.query_params, 'game': 'survey'})}")
        return page("buzz/buzz.html")

    # A team's own address, /red, for typing: its buzzer with the team already picked.
    for number, color in enumerate(TEAM_COLORS, start=1):
        async def team_page(team: int = number):
            return RedirectResponse(f"/buzz?team={team}")
        for path in (f"/{color.lower()}", f"/{color}"):     # phones like to start with a capital
            app.add_api_route(path, team_page, include_in_schema=False)

    # Addresses to scan, and quitting.

    @app.get("/qr.svg", include_in_schema=False)
    async def qr_code(to: str = "me"):
        # Made locally, no web service.
        buf = io.BytesIO()
        segno.make(server.scan_url(to), error="m").save(buf, kind="svg", scale=10, border=2, dark="#000", light="#fff")
        return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    @app.get("/api/info")
    async def info(request: Request):
        base = server.typed_url()
        return {"join_url": f"{base}/me", "buzz_url": f"{base}/buzz", "judge_url": f"{base}/judge",
                "survey_buzz_url": f"{base}/buzz?game=survey", "can_quit": server.can_quit(request),
                # Do the guests' codes work anywhere? And a number that changes when the codes do.
                "internet": bool(server.tunnel and server.tunnel.url), "codes": server.tunnel.turn if server.tunnel else 0}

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

    @app.middleware("http")
    async def keep_the_log(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception as err:
            server.problems.crashed(request, err)
            raise
        if response.headers.get("content-type", "").startswith("text/html"):
            server.problems.note(f"{request.url.path} opened", request)
        return response

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
