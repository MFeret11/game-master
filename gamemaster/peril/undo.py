"""The judge's Undo: always back exactly one step, whatever that was."""

from __future__ import annotations

from .. import clock
from ..db import transaction
from ..party import ActionError, log_event
from .game import final_scored, game_before, missed, open_game, phase_of, team_name, teams

UNDO_NEW_GAME = "back to the game before"


def undo(conn, party_id: int) -> None:
    """Step back exactly one thing the judge did."""
    game = open_game(conn, party_id)
    if game["status"] == "setup" and game_before(conn, game):
        with transaction(conn):       # a new game started by mistake: the last one comes back as it was
            conn.execute("DELETE FROM peril_game WHERE id = ?", (game["id"],))
            log_event(conn, party_id, "peril_undo", f"Undo: {UNDO_NEW_GAME}")
        return
    step = undo_step(conn, game)
    if not step:
        raise ActionError("Nothing to undo.", "nothing_to_undo")
    label, changes, score = step
    with transaction(conn):
        if score is not None:
            conn.execute("UPDATE peril_score SET undone = 1 WHERE id = ?", (score,))
        if "clue_id" in changes and changes["clue_id"] is not None:
            conn.execute("UPDATE peril_clue SET done = 0 WHERE id = ?", (changes["clue_id"],))
        columns = ", ".join(f"{column} = ?" for column in changes)   # names from undo_step, never from a request
        conn.execute(f"UPDATE peril_game SET {columns} WHERE id = ?", (*changes.values(), game["id"]))
        log_event(conn, party_id, "peril_undo", f"Undo: {label}")


def undo_step(conn, game) -> tuple[str, dict, int | None] | None:
    """What undo would do now: (words for the judge's button, peril_game columns to set, the score to take back)."""
    def last_score(clue_id):
        return conn.execute(
            "SELECT * FROM peril_score WHERE game_id = ? AND clue_id IS ? AND undone = 0 AND fix = 0 ORDER BY id DESC LIMIT 1",
            (game["id"], clue_id)).fetchone()

    def answering_again(score):
        verdict = "right" if score["delta"] > 0 else "wrong"
        return (f"{team_name(conn, game['id'], score['team'])} wasn't {verdict}",
                {"clue_phase": "buzzed", "buzzed_team": score["team"], "buzzed_at": clock.now()}, score["id"])

    if game["status"] == "board" and game["clue_id"] is not None:
        phase = phase_of(game)
        if phase == "reading" and game["dd_wager"] is not None:
            return "change the team or wager", {"clue_phase": "wager", "buzzed_team": None, "dd_wager": None}, None
        if phase == "buzzed":
            if game["dd_wager"] is not None:
                return "stop the clock", {"buzzed_at": None}, None
            reopened = None if game["buzzers_opened_at"] is None else clock.now()
            return ("cancel the buzz", {"clue_phase": "open", "buzzed_team": None, "buzzed_at": None,
                                        "buzzers_opened_at": reopened}, None)
        score = last_score(game["clue_id"])
        # A miss with teams still able to steal, and the response up anyway: the judge
        # revealed it. That's the step to take back first.
        gave_up = (phase == "revealed" and score and score["delta"] <= 0 and game["dd_wager"] is None
                   and len(missed(conn, game)) < len(teams(conn, game["id"])))
        if score and not gave_up:
            return answering_again(score)
        if phase == "revealed":
            return "hide the answer", {"clue_phase": "open", "buzzers_opened_at": clock.now()}, None
        if phase == "open":
            return "close the buzzers", {"buzzers_opened_at": None}, None
        return "wrong square", {"clue_id": None, "clue_phase": None}, None       # reading, or a wager
    if game["status"] == "board":
        last = conn.execute(
            "SELECT q.id, q.double_trouble FROM peril_clue q JOIN peril_category c ON c.id = q.category_id"
            " WHERE c.game_id = ? AND q.done > 0 ORDER BY q.done DESC, q.id DESC LIMIT 1", (game["id"],)).fetchone()
        if not last:
            return "back to setup", {"status": "setup"}, None
        score = last_score(last["id"])
        if last["double_trouble"] and not score:      # it was skipped: back to its wager
            return "bring back the skipped clue", {"clue_id": last["id"], "clue_phase": "wager"}, None
        wager = abs(score["delta"]) if last["double_trouble"] else None
        return ("back to the last clue", {"clue_id": last["id"], "clue_phase": "revealed", "dd_wager": wager,
                                          "buzzers_opened_at": clock.now()}, None)
    if game["status"] == "done" and not all(final_scored(conn, game["id"], t["team"]) for t in teams(conn, game["id"])):
        return "keep playing", {"status": "final" if game["final_phase"] else "board"}, None      # see finish
    if game["status"] in ("final", "done"):
        score = last_score(None)
        if score:
            return (f"{team_name(conn, game['id'], score['team'])}'s wager",
                    {"status": "final", "final_phase": "revealed"}, score["id"])
        if game["final_phase"] == "revealed":
            return "hide the answer", {"final_phase": "clue"}, None
        if game["final_phase"] == "clue":
            return "hide the clue", {"final_phase": "category", "final_clue_at": None}, None
        return "back to the board", {"status": "board", "final_phase": None}, None
    return None
