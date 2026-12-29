"""The judge's Undo: the last thing they did, whatever it was."""

from __future__ import annotations

from ..db import transaction
from ..party import ActionError, log_event
from .store import current_round, game_before, moves_of, open_game

UNDO_NEW_GAME = "back to the game before"
UNDO_WORDS = {"buzz": "cancel the buzz", "reveal": "take that answer down",
              "strike": "that wasn't a miss", "control": "play or pass again"}


def undo(conn, party_id: int) -> None:
    """Take back the last thing the judge did."""
    game = open_game(conn, party_id)
    with transaction(conn):
        text = _undo_rounds(conn, game)
        log_event(conn, party_id, "survey_undo", f"Undo: {text}")


def _undo_rounds(conn, game) -> str:
    if game["status"] == "setup":
        if not game_before(conn, game):
            raise ActionError("Nothing to undo.", "nothing_to_undo")
        # A new game started by mistake: the last one comes back as it was.
        conn.execute("DELETE FROM survey_game WHERE id = ?", (game["id"],))
        return UNDO_NEW_GAME
    if game["status"] == "done":
        # Back to the last round. (After ending early, "End the game here" ends it again.)
        conn.execute("UPDATE survey_game SET status = 'rounds' WHERE id = ?", (game["id"],))
        return "back to the last round"
    rnd = current_round(conn, game["id"])
    last = conn.execute(
        "SELECT * FROM survey_move WHERE round_id = ? ORDER BY id DESC LIMIT 1", (rnd["id"],)
    ).fetchone()
    if last:
        conn.execute("DELETE FROM survey_move WHERE id = ?", (last["id"],))
        return last["kind"]
    conn.execute("DELETE FROM survey_round WHERE id = ?", (rnd["id"],))
    if rnd["number"] == 1:
        conn.execute("UPDATE survey_game SET status = 'setup' WHERE id = ?", (game["id"],))
        return "back to setup"
    return "back to the last round"


def undo_words(conn, game) -> str | None:
    if game["status"] == "setup":
        return UNDO_NEW_GAME if game_before(conn, game) else None
    if game["status"] == "done":
        return "back to the last round"
    rnd = current_round(conn, game["id"])
    moves = moves_of(conn, rnd["id"])
    if moves:
        return UNDO_WORDS[moves[-1]["kind"]]
    return "back to the last round" if rnd["number"] > 1 else "back to setup"
