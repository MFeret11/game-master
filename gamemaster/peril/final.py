"""Final Peril: the category, the clue, the answer, then each team's written wager."""

from __future__ import annotations

from ..db import transaction
from ..party import ActionError, log_event
from .clues import EASY, shuffled
from .game import final_scored, open_game, scores, team_name, teams


def start_final(conn, clues, party_id: int) -> None:
    """Show the Final Peril category. Allowed any time on the board (parties run late)."""
    game = open_game(conn, party_id, "board")
    if game["clue_id"] is not None:
        raise ActionError("Finish the clue on screen first.", "clue_open")
    used = {r[0] for r in conn.execute("SELECT final_key FROM peril_game WHERE final_key IS NOT NULL")}
    final = next((r for r in shuffled(clues, "final", EASY if game["difficulty"] == "easier" else None) if r["key"] not in used), None)
    if not final:
        raise ActionError("Couldn't find a Final Peril clue.", "no_final")
    with transaction(conn):
        conn.execute(
            "UPDATE peril_game SET status = 'final', final_phase = 'category', final_key = ?,"
            " final_category = ?, final_text = ?, final_response = ? WHERE id = ?",
            (final["key"], final["category"], final["text"], final["response"], game["id"]),
        )
        log_event(conn, party_id, "peril_final", "Final Peril! Write down your wagers")


def show_final_clue(conn, party_id: int) -> None:
    game = open_game(conn, party_id, "final")
    if game["final_phase"] != "category":
        raise ActionError("The clue is already up.", "wrong_step")
    with transaction(conn):
        conn.execute(
            "UPDATE peril_game SET final_phase = 'clue', final_clue_at = datetime('now') WHERE id = ?",
            (game["id"],),
        )
        log_event(conn, party_id, "peril_final_clue", "Final Peril: write your answers")


def reveal_final(conn, party_id: int) -> None:
    game = open_game(conn, party_id, "final")
    if game["final_phase"] != "clue":
        raise ActionError("Show the clue first.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET final_phase = 'revealed' WHERE id = ?", (game["id"],))
        log_event(conn, party_id, "peril_final_reveal", "Final Peril: the answer is up")


def score_final(conn, party_id: int, team: int, wager: int, right: bool) -> None:
    """Enter one team's written wager and whether their written answer was right."""
    game = open_game(conn, party_id, "final")
    name = team_name(conn, game["id"], team)
    if game["final_phase"] != "revealed":
        raise ActionError("Reveal the answer first.", "wrong_step")
    if final_scored(conn, game["id"], team):
        raise ActionError("That team is already scored. Undo to change it.", "already_scored")
    most = max(scores(conn, game["id"])[team], 0)
    if not isinstance(wager, int) or wager < 0 or wager > most:
        raise ActionError(f"{name} can wager $0 to ${most}.", "bad_wager", most=most)
    delta = wager if right else -wager
    with transaction(conn):
        conn.execute(
            "INSERT INTO peril_score (game_id, team, delta) VALUES (?, ?, ?)", (game["id"], team, delta)
        )
        if all(final_scored(conn, game["id"], t["team"]) for t in teams(conn, game["id"])):
            conn.execute("UPDATE peril_game SET status = 'done' WHERE id = ?", (game["id"],))
        sign = "+" if delta >= 0 else "−"
        log_event(conn, party_id, "peril_final_score", f"Final Peril: {name} {sign}${abs(delta)}")
