"""What the screens are sent: view() for all of them, card() for the judge only."""

from __future__ import annotations

from .. import clock
from .board import next_names
from .game import (ANSWER_SECONDS, BUZZ_SECONDS, DD_MIN_WAGER, FINAL_SECONDS, MAX_TEAMS, MIN_TEAMS, buzz_seconds_left,
                   current_game, final_scored, final_seconds_left, game_before, missed, most_to_wager, next_team, phase_of,
                   scores, teams, winner_of)
from .undo import UNDO_NEW_GAME, undo_step


def view(conn, party_id: int) -> dict | None:
    """What the screens draw. Responses are only included once revealed."""
    game = current_game(conn, party_id)
    if not game:
        return None
    totals = scores(conn, game["id"])
    categories = _categories(conn, game["id"])
    return {
        "id": game["id"],
        "status": game["status"],
        "difficulty": game["difficulty"],
        "double_troubles": bool(game["double_troubles"]),
        "next_names": next_names(conn, party_id),
        "teams": [
            {"team": t["team"], "name": t["name"], "score": totals[t["team"]],
             "max_wager": max(totals[t["team"]], 0)}
            for t in teams(conn, game["id"])
        ],
        "min_teams": MIN_TEAMS,
        "max_teams": MAX_TEAMS,
        # Once the game is over: the top team, or every team tied for the top.
        "winners": [t for t, score in totals.items() if score == max(totals.values())]
        if game["status"] == "done" else [],
        "categories": categories,
        "clue": _clue(conn, game) if game["clue_id"] is not None else None,
        "final": _final(conn, game, totals) if game["final_phase"] else None,
        "clues_left": sum(not clue["done"] for category in categories for clue in category["clues"]),
        "undo": _undo_words(conn, game),
        "next_team": next_team(conn, game),   # picks the next square
    }


def _categories(conn, game_id: int) -> list[dict]:
    """The board, column by column."""
    categories = []
    for cat in conn.execute("SELECT * FROM peril_category WHERE game_id = ? ORDER BY col", (game_id,)):
        # won_by: the team whose score went up on this clue (the latest change not
        # undone), so the board can mark a played clue in the winner's color.
        clues = conn.execute(
            "SELECT id, row, value, done,"
            " (SELECT team FROM peril_score s WHERE s.clue_id = peril_clue.id AND s.undone = 0 AND s.delta > 0"
            "  ORDER BY s.id DESC LIMIT 1) AS won_by"
            " FROM peril_clue WHERE category_id = ? ORDER BY row", (cat["id"],)
        ).fetchall()
        categories.append({
            "col": cat["col"], "name": cat["name"], "note": cat["note"],
            "clues": [{"id": c["id"], "value": c["value"], "done": bool(c["done"]), "won_by": c["won_by"]}
                      for c in clues],
        })
    return categories


def _clue(conn, game) -> dict:
    """The clue that's up."""
    row = conn.execute(
        "SELECT peril_clue.*, c.name AS category, c.note FROM peril_clue"
        " JOIN peril_category c ON c.id = category_id WHERE peril_clue.id = ?",
        (game["clue_id"],),
    ).fetchone()
    phase = phase_of(game)
    double_trouble = bool(row["double_trouble"])
    return {
        "id": row["id"], "category": row["category"], "note": row["note"], "value": row["value"],
        # The room hears it first: it's up once the judge has read it out.
        "text": row["text"] if phase not in ("wager", "reading") else None,
        "phase": phase, "buzzed": game["buzzed_team"],
        "missed": missed(conn, game),     # teams that already answered wrong: the others can steal
        "winner": winner_of(conn, game),     # the team that got it right
        "double_trouble": double_trouble,
        "wager": game["dd_wager"],
        # Wager limits for each team, and the team that picked the square: it plays alone.
        "wager_limits": [
            {"team": t["team"], "min": DD_MIN_WAGER, "max": most_to_wager(conn, game["id"], t["team"])}
            for t in teams(conn, game["id"])
        ] if phase == "wager" else None,
        "suggested_team": next_team(conn, game) if phase == "wager" else None,
        "response": row["response"] if game["clue_phase"] == "revealed" else None,
        # Timers, counted on the server so every screen agrees. Screens count down locally.
        "buzz_seconds": BUZZ_SECONDS,
        "buzz_left": buzz_seconds_left(game) if phase == "open" else None,
        "answer_seconds": ANSWER_SECONDS,
        "answer_left": max(ANSWER_SECONDS - (clock.now() - game["buzzed_at"]), 0)
        if game["clue_phase"] == "buzzed" and game["buzzed_at"] else None,
    }


def _final(conn, game, totals: dict) -> dict:
    """The last clue, which every team plays."""
    phase = game["final_phase"]
    return {
        "phase": phase,
        "category": game["final_category"],
        "text": game["final_text"] if phase in ("clue", "revealed") else None,
        "response": game["final_response"] if phase == "revealed" else None,
        "seconds": FINAL_SECONDS,
        # Counted on the server, so a refreshed TV shows the same countdown.
        "seconds_left": final_seconds_left(conn, game["final_clue_at"]) if phase == "clue" else None,
        "scored": [t for t in totals if final_scored(conn, game["id"], t)],   # team numbers
    }


def _undo_words(conn, game) -> str | None:
    """What the judge's Undo would do. A new game can be taken back too, until it starts."""
    step = undo_step(conn, game)
    if step:
        return step[0]
    return UNDO_NEW_GAME if game["status"] == "setup" and game_before(conn, game) else None


def card(conn, party_id: int) -> dict | None:
    """For the judge only: the clue to read out, and then the response, before anyone else sees it.

    The response waits until the clue has been read, so the judge can't let it slip. A Double
    Trouble's clue stays off it until the wager is in.
    """
    game = current_game(conn, party_id)
    if not game:
        return None
    if game["status"] == "final":
        return {"id": "final", "text": game["final_text"], "response": game["final_response"]}
    if game["clue_id"] is None or game["clue_phase"] == "wager":
        return None
    clue = dict(conn.execute("SELECT id, text, response FROM peril_clue WHERE id = ?", (game["clue_id"],)).fetchone())
    if phase_of(game) == "reading":
        clue["response"] = None
    return clue
