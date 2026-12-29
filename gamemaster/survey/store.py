"""Reading and writing a game's rows: which game is on, its teams, rounds, answers and moves."""

from __future__ import annotations

import sqlite3

from ..party import ActionError
from .round import Round, replay

def current_game(conn, party_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM survey_game WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)
    ).fetchone()


def open_game(conn, party_id: int, *statuses: str) -> sqlite3.Row:
    game = current_game(conn, party_id)
    if not game:
        raise ActionError("Start a Household Quarrel game first.", "no_game")
    if statuses and game["status"] not in statuses:
        raise ActionError("That doesn't work right now.", "wrong_step", status=game["status"])
    return game


def game_before(conn, game) -> bool:
    return conn.execute("SELECT 1 FROM survey_game WHERE party_id = ? AND id < ?",
                        (game["party_id"], game["id"])).fetchone() is not None


def teams(conn, game_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT team, name FROM survey_team WHERE game_id = ? ORDER BY team", (game_id,)).fetchall()


def team_name(conn, game_id: int, team) -> str:
    row = conn.execute("SELECT name FROM survey_team WHERE game_id = ? AND team = ?", (game_id, team)).fetchone()
    if not row:
        raise ActionError("There's no such team.", "bad_team")
    return row["name"]


def scores(conn, game_id: int) -> dict[int, int]:
    """Each team's points: every finished round's bank, times its multiplier, to its winner."""
    totals = {t["team"]: 0 for t in teams(conn, game_id)}
    for rnd in conn.execute("SELECT * FROM survey_round WHERE game_id = ? ORDER BY number", (game_id,)):
        state = state_of(conn, rnd)
        if state.winner:
            totals[state.winner] += state.bank * rnd["multiplier"]
    for fix in conn.execute("SELECT team, delta FROM survey_fix WHERE game_id = ?", (game_id,)):
        totals[fix["team"]] += fix["delta"]
    return totals


def playing(conn, party_id: int):
    """The game, its round on the board and that round's state, or an ActionError."""
    game = open_game(conn, party_id, "rounds")
    rnd = current_round(conn, game["id"])
    return game, rnd, state_of(conn, rnd)


def current_round(conn, game_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM survey_round WHERE game_id = ? ORDER BY number DESC LIMIT 1", (game_id,)
    ).fetchone()


def question_shown(rnd: sqlite3.Row, state: Round) -> bool:
    """Up once the judge shows it, or once the face-off is won, in case they forgot."""
    return bool(rnd["question_shown"]) or state.phase != "faceoff"


def answers_of(conn, round_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM survey_answer WHERE round_id = ? ORDER BY rank", (round_id,)).fetchall()


def moves_of(conn, round_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM survey_move WHERE round_id = ? ORDER BY id", (round_id,)).fetchall()


def add_move(conn, round_id: int, kind: str, team: int | None = None, rank: int | None = None) -> None:
    conn.execute("INSERT INTO survey_move (round_id, kind, team, rank) VALUES (?, ?, ?, ?)", (round_id, kind, team, rank))


def state_of(conn, rnd: sqlite3.Row, answers=None) -> Round:
    answers = answers if answers is not None else answers_of(conn, rnd["id"])
    return replay({a["rank"]: a["points"] for a in answers}, moves_of(conn, rnd["id"]), bool(rnd["sudden_death"]))
