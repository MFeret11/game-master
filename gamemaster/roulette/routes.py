"""/api/roulette: the cabinet's games and pictures, and playing one.

Playing hands off to batocera/gm-chain (GM_CHAIN). Like Quit, only the screen on the console
itself may start a game.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..netinfo import on_console
from ..server import HAND_OFF, Server, error
from . import games, played


class PlayBody(BaseModel):
    category: int   # index into the categories
    game: int       # index into that category's games
    version: int | None = None   # for a series: which of its games
    format: str | None = None    # the challenge it was picked for (games.FORMATS)


def routes(server: Server) -> APIRouter:
    router, data_dir = APIRouter(prefix="/api/roulette"), server.data_dir

    # The list the page was last sent. Its pictures and picks are places in that list, so they
    # must come from the same one, and reading the folder again for each picture is slow.
    on_the_page: list[games.Category] = []

    def read_games() -> list[games.Category]:
        on_the_page[:] = games.load(os.environ.get("GM_CHALLENGES"))
        return on_the_page

    @router.get("")
    def categories(request: Request):
        found = read_games()
        played.settle_play(data_dir, found)   # the last game handed off: did it start?
        return {"categories": games.as_json(found, played.load_played(data_dir)),
                "last_category": played.last_category(data_dir),
                "can_play": bool(os.environ.get("GM_CHAIN")) and server.can_quit(request)}

    def find(category: int, game: int | None, version: int | None):
        """A category, a game in it, or one of a series' games; None if there isn't one."""
        cats = on_the_page or read_games()
        try:
            item = cats[category] if game is None else cats[category].games[game]
            return item if version is None else item.versions[version]
        except (IndexError, AttributeError):
            return None

    def picture(path):
        if path is None:
            return error("no_image", "There is no such picture.", 404)
        return FileResponse(path, media_type=games.IMAGE_TYPES[path.suffix.lower()])

    @router.get("/image/{category}")
    @router.get("/image/{category}/{game}")
    @router.get("/image/{category}/{game}/{version}")
    def image(category: int, game: int | None = None, version: int | None = None):
        item = find(category, game, version)
        return picture(item.image if item else None)

    @router.get("/box/{category}/{game}")
    @router.get("/box/{category}/{game}/{version}")
    def box(category: int, game: int, version: int | None = None):
        item = find(category, game, version)
        return picture(getattr(item, "box", None))

    @router.get("/logo/{system}")
    def logo(system: str):
        path = games.logo_path(system)   # only consoles in games.CONSOLES
        if path is None:
            return error("no_logo", "There is no such picture.", 404)
        return FileResponse(path, media_type="image/svg+xml")

    @router.post("/play")
    def play(body: PlayBody, request: Request):
        chain = os.environ.get("GM_CHAIN")
        if not chain or not server.can_quit(request):
            return error("no_play", "Games start only from the console.", 403)
        cats = on_the_page or read_games()
        try:
            category = cats[body.category]
            game = category.games[body.game]
            picked = game.versions[body.version] if game.versions else game
        except (IndexError, TypeError):   # TypeError: a series with no version picked
            picked = None
        if picked is None or not picked.path.exists():
            return error("no_game", "That game is gone.", 404)
        # The last game may still be shutting down, out of sight, and this one can only start after it.
        waiting = os.environ.get("GM_WAITING_FILE")
        if server.away or (waiting and Path(waiting).exists()):
            return error("one_moment", "One moment…", 409)
        fmt = body.format if body.format in games.FORMATS else None
        started = played.begin_play(data_dir, category, game, picked, fmt)   # crossed off once it starts
        played.start_game(chain, picked, os.environ.get("GM_RETURN_ROM"), started)
        server.away = True
        # The launcher steps aside for the game, and leaves this server and the page running behind it.
        Path(server.quit_file).write_text(HAND_OFF)
        return {"ok": True, "name": picked.name}

    @router.post("/back")
    async def back(request: Request, here: bool = False):
        """From gm-chain and launch.sh. here: the game's window has closed, and the page is on
        the TV again. Otherwise the game has the TV: the page starts over behind it."""
        if not server.can_quit(request):
            return error("no_back", "Only the console can say so.", 403)
        server.away = not here
        if here:
            await server.hub.broadcast({"type": "here"})
            if server.pads:
                await server.hub.broadcast(server.pads.snapshot())
        else:
            await server.hub.broadcast({"type": "get_ready"})
        return {"ok": True}

    @router.post("/hold")
    async def hold(request: Request, on: bool = False):
        """From gm-chain, while the console's menu runs underneath: only the page hears the controllers."""
        if not server.can_quit(request):
            return error("no_hold", "Only the console can say so.", 403)
        if server.pads:
            server.pads.hold(on)
        return {"ok": True}

    @router.post("/reset")
    def reset(request: Request):
        if not on_console(request):
            return error("no_reset", "Only the console can start fresh.", 403)
        played.reset_played(data_dir)
        return {"ok": True}

    return router
