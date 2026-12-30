"""/api/night: every tap on the tablet or a phone, and the TV saying its show is over (SPEC §5)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import night
from ..party import ActionError
from ..peril.clues import CluesMissing
from ..server import Server, error, refused
from . import our_games, people


class NightBody(BaseModel):
    action: str
    at: int | None = None            # the step of the night it was tapped on (actions.py)
    player: int | None = None        # an index into the night's players
    match: int | None = None         # an index into the round's matches
    side: int | None = None          # an index into a match's or a group game's sides
    team: int | None = None          # an index into the night's teams
    count: int | None = None         # how many teams, or rounds
    name: str | None = None          # a player's, a team's or a game's
    rule: str | None = None          # for add_game, like the next three
    play: list[str] | None = None
    judged: bool | None = None
    group: bool | None = None


class MyBody(BaseModel):
    """What a guest's own phone (/me) can say, and only about its own player."""
    action: Literal["join", "rename", "skip", "home", "vote"]
    id: str = ""
    name: str = ""
    on: bool = True                  # for skip and home
    at: int | None = None            # for vote, like the next two: as in NightBody
    match: int | None = None
    side: int | None = None


def routes(server: Server) -> APIRouter:
    router, conn = APIRouter(prefix="/api/night"), server.conn

    @router.post("")
    async def act(body: NightBody):
        party_id = server.party_id()
        args = body.model_dump(exclude={"action", "at"})
        try:
            if body.action == "new":
                night.start_new(conn, party_id, server.games())
            elif body.action == "open":
                await open_game(party_id, body.at, body.match)
            else:
                if body.action == "call_back" and server.own_song.exists():
                    args["song"] = night.SONG_SECONDS
                night.act(conn, party_id, body.action, body.at, **args)
        except CluesMissing as err:
            return error("no_clues", str(err), 503)
        except ActionError as err:
            return refused(err)
        except ValueError as err:   # the games list was edited, and has a mistake in it
            return error("bad_games", str(err), 409)
        await server.changed()
        return {"ok": True}

    @router.post("/me")
    async def my_phone(body: MyBody):
        party_id = server.party_id()
        try:
            my_id = tell_about_me(party_id, body)
        except ActionError as err:
            return refused(err)
        await server.changed()
        return {"ok": True, "id": my_id}

    def tell_about_me(party_id: int, body: MyBody) -> str:
        """Do what the phone asked, and give its player's id."""
        if body.action == "join":
            return night.act(conn, party_id, "add_player", name=body.name)["players"][-1]["id"]
        found = night.current(conn, party_id)
        if not found:
            raise ActionError("There's no night yet.", "no_night")
        player = people.with_id(found[1], body.id)
        if body.action == "rename":
            night.act(conn, party_id, "rename_player", player=player, name=body.name)
        elif body.action == "vote":
            night.act(conn, party_id, "vote", body.at, match=body.match, player=player, side=body.side)
        elif found[1]["players"][player][body.action] != body.on:      # a second tap must not take it back
            night.act(conn, party_id, {"skip": "skip_round", "home": "go_home"}[body.action], player=player)
        return body.id

    async def open_game(party_id: int, at: int | None, match: int | None) -> None:
        """Put one of our games on the TV, with the night's sides as its teams."""
        _, now = night.current(conn, party_id) or (None, None)
        if not now or (at is not None and at != now["at"]):
            raise ActionError("The night has moved on.", "moved_on")
        game = our_games.wants(now, match)
        clue_db = await server.clue_db() if game == "peril" else None
        game_id = our_games.set_up(conn, clue_db, party_id, game, now["sides"])
        night.act(conn, party_id, "opened", now["at"], game=game, game_id=game_id)

    @router.get("/secret")
    async def secret():
        """An answer, or a word to act out: only the tablet asks for it."""
        return {"secret": night.secret(conn, server.party_id())}

    @router.get("/ballots")
    async def ballots():
        """Who voted for whom, to settle an argument. Never in what the screens are sent."""
        return {"ballots": night.ballots(conn, server.party_id())}

    @router.get("/song")
    def song():
        if not server.own_song.exists():
            return error("no_song", "There's no song.", 404)
        return FileResponse(server.own_song, media_type="audio/mpeg")

    return router
