"""What every part of Peril asks about a game: which one is on, its teams, their scores, the clue's step.

Nothing here changes anything.
"""

from __future__ import annotations

import sqlite3

from .. import clock
from ..party import ActionError
from ..team_names import TEAM_COLORS

MIN_TEAMS = 2
MAX_TEAMS = 6                             # six colors, six laptop keys (1-6)
ROW_VALUES = (200, 400, 600, 800)         # what the board shows, whatever it was on air
FINAL_SECONDS = 30                        # think music length
READING_WORDS_PER_SECOND = 2              # a Double Trouble's answer clock allows for reading it out
BUZZ_SECONDS = 15                         # once the judge opens the buzzers (the show gives about 5; friends asked for more)
ANSWER_SECONDS = 16                       # after a buzz (the show gives about 5; friends asked for more)
DD_ALWAYS_ALLOWED = 1000                  # a team with less than this can still wager this much
DD_MIN_WAGER = 5


# The game and its teams ---------------------------------------------------------------


def current_game(conn, party_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM peril_game WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)
    ).fetchone()


def open_game(conn, party_id: int, *statuses: str) -> sqlite3.Row:
    game = current_game(conn, party_id)
    if not game:
        raise ActionError("Start a Peril board first.", "no_game")
    if statuses and game["status"] not in statuses:
        raise ActionError("That doesn't work right now.", "wrong_step", status=game["status"])
    return game


def game_before(conn, game) -> bool:
    return conn.execute("SELECT 1 FROM peril_game WHERE party_id = ? AND id < ?",
                        (game["party_id"], game["id"])).fetchone() is not None


def teams(conn, game_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT team, name FROM peril_team WHERE game_id = ? ORDER BY team", (game_id,)
    ).fetchall()


def team_name(conn, game_id: int, team) -> str:
    """The team's name, or an ActionError if this game has no such team."""
    row = conn.execute(
        "SELECT name FROM peril_team WHERE game_id = ? AND team = ?", (game_id, team)
    ).fetchone()
    if not row:
        raise ActionError("There's no such team.", "bad_team")
    return row["name"]


def default_name(number: int) -> str:
    """Team 1 is "Blue", team 2 "Red" and so on, matching their colors."""
    return TEAM_COLORS[number - 1] if number <= len(TEAM_COLORS) else f"Team {number}"


def scores(conn, game_id: int) -> dict[int, int]:
    """Each team's score, by team number."""
    totals = {t["team"]: 0 for t in teams(conn, game_id)}
    for row in conn.execute(
        "SELECT team, SUM(delta) AS total FROM peril_score WHERE game_id = ? AND undone = 0 GROUP BY team",
        (game_id,),
    ):
        totals[row["team"]] = row["total"]
    return totals


def next_team(conn, game: sqlite3.Row) -> int | None:
    """Who picks the next square: the last team to get one right, or the one the judge said since then."""
    row = conn.execute(
        "SELECT team FROM peril_score WHERE game_id = ? AND undone = 0 AND delta > 0 AND clue_id IS NOT NULL AND id > ?"
        " ORDER BY id DESC LIMIT 1", (game["id"], game["picker_since"])).fetchone()
    return row["team"] if row else game["picker"]


# The clue on screen -------------------------------------------------------------------


def phase_of(game: sqlite3.Row) -> str | None:
    """The clue's phase. "reading" is stored as open buzzers that haven't been opened yet."""
    if game["clue_phase"] == "open" and game["buzzers_opened_at"] is None:
        return "reading"
    return game["clue_phase"]


def missed(conn, game: sqlite3.Row) -> list[int]:
    """The teams that already answered the clue on screen wrong."""
    return [r["team"] for r in conn.execute(
        "SELECT team FROM peril_score WHERE game_id = ? AND clue_id = ? AND undone = 0 AND delta <= 0 ORDER BY id",
        (game["id"], game["clue_id"]))]


def winner_of(conn, game: sqlite3.Row) -> int | None:
    row = conn.execute(
        "SELECT team FROM peril_score WHERE game_id = ? AND clue_id = ? AND undone = 0 AND delta > 0",
        (game["id"], game["clue_id"])).fetchone()
    return row["team"] if row else None


def most_to_wager(conn, game_id: int, team: int) -> int:
    """Up to the team's score, or DD_ALWAYS_ALLOWED if that's more."""
    return max(scores(conn, game_id).get(team, 0), DD_ALWAYS_ALLOWED)


def reading_seconds(conn, clue_id: int) -> float:
    """Roughly how long the room takes to read the clue out loud."""
    text = conn.execute("SELECT text FROM peril_clue WHERE id = ?", (clue_id,)).fetchone()["text"]
    return round(len(text.split()) / READING_WORDS_PER_SECOND, 1)


def buzz_seconds_left(game: sqlite3.Row, clamp: bool = True) -> float:
    """Seconds until the buzz window closes. Unclamped, it goes negative once closed."""
    left = BUZZ_SECONDS - (clock.now() - game["buzzers_opened_at"])
    return max(left, 0.0) if clamp else left


# Final Peril --------------------------------------------------------------------------


def final_scored(conn, game_id: int, team: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM peril_score WHERE game_id = ? AND team = ? AND clue_id IS NULL AND undone = 0 AND fix = 0",
        (game_id, team),
    ).fetchone() is not None


def final_seconds_left(conn, started_at: str | None) -> int:
    if not started_at:
        return FINAL_SECONDS
    elapsed = conn.execute("SELECT strftime('%s', 'now') - strftime('%s', ?)", (started_at,)).fetchone()[0]
    return max(FINAL_SECONDS - int(elapsed), 0)
