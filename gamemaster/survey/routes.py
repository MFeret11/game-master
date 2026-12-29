"""/api/survey: every Household Quarrel control, from the TV or the judge's phone."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import survey
from ..party import ActionError
from ..server import Server, error, refused


class SurveyBody(BaseModel):
    action: str
    team: int | None = None          # 1 or 2
    name: str | None = None          # a team name, for rename_team
    rank: int | None = None          # an answer on the board, 1 is the top one
    rounds: int | None = None
    amount: int | None = None        # for fix_score
    fresh_names: bool = False        # for new: the teams start over with their colors' names


def routes(server: Server) -> APIRouter:
    router, conn, questions = APIRouter(prefix="/api/survey"), server.conn, server.questions

    @router.post("")
    async def act(b: SurveyBody):
        party_id = server.party_id()
        actions = {
            "new": lambda: survey.new_game(conn, party_id, b.rounds, b.fresh_names),
            "rounds": lambda: survey.set_rounds(conn, party_id, b.rounds),
            "rename_team": lambda: survey.rename_team(conn, party_id, b.team, b.name),
            "start": lambda: survey.start(conn, questions, party_id),
            "show_question": lambda: survey.show_question(conn, party_id),
            "buzz": lambda: survey.buzz(conn, party_id, b.team),
            "reveal": lambda: survey.reveal(conn, party_id, b.rank),
            "reveal_rest": lambda: survey.reveal_rest(conn, party_id),
            "strike": lambda: survey.strike(conn, party_id),
            "control": lambda: survey.take_control(conn, party_id, b.team),
            "swap": lambda: survey.swap_question(conn, questions, party_id),
            "next": lambda: survey.next_round(conn, questions, party_id),
            "finish": lambda: survey.finish_early(conn, questions, party_id),
            "undo": lambda: survey.undo(conn, party_id),
            "fix_score": lambda: survey.fix_score(conn, party_id, b.team, b.amount),
        }
        if b.action not in actions:
            return error("bad_action", f"Unknown action {b.action}.", 400)
        try:
            actions[b.action]()
        except ActionError as err:
            return refused(err)
        await server.changed()
        return {"ok": True}

    @router.get("/card")
    async def card():
        """The judge's card: every answer on the board, revealed or not. Never sent to the TV."""
        return {"card": survey.card(conn, server.party_id())}

    return router
