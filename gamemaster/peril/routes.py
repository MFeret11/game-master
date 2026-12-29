"""/api/peril: every control, almost all from the judge's phone (SPEC §6.3)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import peril
from ..party import ActionError
from ..server import Server, error, refused
from . import clues


class PerilBody(BaseModel):
    action: str
    col: int | None = None
    clue_id: int | None = None
    team: int | None = None          # a team's number (1 to 6)
    teams: list[int] = []            # for pick_teams: the teams the controllers picked
    drop_empty: bool = False         # for pick_teams: teams nobody picked go
    name: str | None = None          # a team name, for add_team and rename_team
    right: bool | None = None
    wager: int | None = None
    amount: int | None = None        # for fix_score
    fresh_names: bool = False        # for new: the teams start over with their colors' names
    difficulty: str | None = None
    on: bool | None = None           # for double_troubles


def routes(server: Server) -> APIRouter:
    router, conn = APIRouter(prefix="/api/peril"), server.conn

    @router.post("")
    async def act(b: PerilBody):
        party_id = server.party_id()
        try:
            needs_clues = b.action in ("new", "reroll", "difficulty", "final")
            db = await server.clue_db() if needs_clues else None
            actions = {
                "new": lambda: peril.new_game(conn, db, party_id, b.difficulty or peril.DEFAULT_DIFFICULTY, b.fresh_names),
                "difficulty": lambda: peril.set_difficulty(conn, db, party_id, b.difficulty),
                "add_team": lambda: peril.add_team(conn, party_id, b.name),
                # A phone buzzer counts as picking its team too.
                "pick_teams": lambda: peril.pick_teams(
                    conn, party_id, b.teams + [int(t) for t in server.hub.phones()["peril"]], b.drop_empty),
                "remove_team": lambda: peril.remove_team(conn, party_id, b.team),
                "rename_team": lambda: peril.rename_team(conn, party_id, b.team, b.name),
                "reroll": lambda: peril.reroll(conn, db, party_id, b.col),
                "start": lambda: peril.start(conn, party_id),
                "picker": lambda: peril.set_picker(conn, party_id, b.team),
                "open": lambda: peril.open_clue(conn, party_id, b.clue_id),
                "buzz": lambda: peril.buzz(conn, party_id, b.team),
                "dd_wager": lambda: peril.double_trouble_wager(conn, party_id, b.team, b.wager),
                "open_buzzers": lambda: peril.open_buzzers(conn, party_id),
                "judge_buzz": lambda: peril.buzz(conn, party_id, b.team, by_judge=True),
                "reveal": lambda: peril.reveal(conn, party_id),
                "judge": lambda: peril.judge(conn, party_id, bool(b.right)),
                "skip": lambda: peril.skip(conn, party_id),
                "board": lambda: peril.back_to_board(conn, party_id),
                "undo": lambda: peril.undo(conn, party_id),
                "fix_score": lambda: peril.fix_score(conn, party_id, b.team, b.amount),
                "double_troubles": lambda: peril.set_double_troubles(conn, party_id, bool(b.on)),
                "finish": lambda: peril.finish(conn, party_id),
                "final": lambda: peril.start_final(conn, db, party_id),
                "final_clue": lambda: peril.show_final_clue(conn, party_id),
                "final_reveal": lambda: peril.reveal_final(conn, party_id),
                "final_score": lambda: peril.score_final(conn, party_id, b.team, b.wager, bool(b.right)),
            }
            if b.action not in actions:
                return error("bad_action", f"Unknown action {b.action}.", 400)
            actions[b.action]()
        except clues.CluesMissing as err:
            return error("no_clues", str(err), 503)
        except ActionError as err:
            return refused(err)
        await server.changed()
        return {"ok": True}

    @router.get("/state")
    async def state():
        """What every screen gets over the WebSocket, for tools and tests."""
        return {"peril": peril.view(conn, server.party_id())}

    @router.get("/card")
    async def card():
        """The response before it's revealed: only the judge's card asks for this."""
        return {"card": peril.card(conn, server.party_id())}

    @router.get("/clues")
    def clues_ready():
        return {"ready": clues.is_ready(server.data_dir)}

    return router
