"""/api/shelf: every tap on the tablet, or on the TV with a controller."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import shelf
from ..party import ActionError
from ..server import Server, refused


class ShelfBody(BaseModel):
    action: str
    at: int | None = None            # the step it was tapped on (tonight.act)
    name: str | None = None          # a new player's
    player: str | None = None        # a player's id, like other
    other: str | None = None
    game: str | None = None          # a game's name
    scene: str | None = None
    per_side: int | None = None
    judges: bool | None = None
    on: bool | None = None
    team: str | None = None          # the side that won a match
    won: str | None = None           # the team that won the round
    red: int | None = None           # the score, put right by hand
    blue: int | None = None


class GameBody(BaseModel):
    game: dict                       # as in the games file (games.Game)
    old_name: str | None = None      # the game it changes; without one, it's new


class RemoveBody(BaseModel):
    name: str


def routes(server: Server) -> APIRouter:
    router, conn, games = APIRouter(prefix="/api/shelf"), server.conn, server.shelf_games

    @router.post("")
    async def act(body: ShelfBody):
        try:
            shelf.act(conn, server.party_id(), games.all(), **body.model_dump())
        except ActionError as err:
            return refused(err)
        await server.changed()
        return {"ok": True}

    @router.post("/game")
    async def save_game(body: GameBody):
        try:
            game = games.save(body.game, body.old_name)
        except ActionError as err:
            return refused(err)
        shelf.rename_game(conn, server.party_id(), body.old_name, game["name"])
        await server.changed()
        return {"ok": True}

    @router.post("/game/remove")
    async def remove_game(body: RemoveBody):
        try:
            games.remove(body.name)
        except ActionError as err:
            return refused(err)
        shelf.forget_game(conn, server.party_id(), body.name)
        await server.changed()
        return {"ok": True}

    return router
